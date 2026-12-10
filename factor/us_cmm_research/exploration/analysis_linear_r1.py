#!/usr/bin/env python3
"""SPEC.8.2 A10 线性对照 (research 用, 非标准产物; [历史经验] style_channels_into_nn_judged_negative):
用与 CMM 完全相同的信息集 (同 pack 的排名特征 x、同 rank-normal 标签 y、同扩窗批次日程) 拟合**线性**截面预测
(岭回归, 极小 λ 只为数值稳定), 在同一批次服务月上算样本外月度 RankIC, 与 CMM 变体的 pack 路径 IC 并列 —
回答"FFN + softmax 加权结构是否比同特征的线性组合多赚到排序能力"。

用法: .venv/bin/python3 exploration/analysis_linear_r1.py [--pack ...] [--out rounds/rN/eval/linear_baseline.md]
"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

import numpy as np
import pandas as pd
import torch
from scipy.stats import spearmanr

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import factor_r1 as FM  # noqa: E402
from feature_r1 import load_pack  # noqa: E402
from train_r1 import DEFAULT_PACK, DEFAULT_ROUND_DIR, rank_normal_labels  # noqa: E402

RIDGE_LAMBDA = 1e-3


def _fit_ridge(X: np.ndarray, y: np.ndarray, lam: float = RIDGE_LAMBDA) -> np.ndarray:
    Xb = np.column_stack([np.ones(len(X)), X])
    A = Xb.T @ Xb + lam * np.eye(Xb.shape[1]); A[0, 0] -= lam
    return np.linalg.solve(A, Xb.T @ y)


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--pack", default=str(DEFAULT_PACK))
    ap.add_argument("--out", default=str(DEFAULT_ROUND_DIR / "eval" / "linear_baseline.md"))
    args = ap.parse_args()
    pack = load_pack(Path(args.pack))
    months = pd.to_datetime(pack["months"])
    periods = months.to_period("M")
    mid = pack["month_id"].numpy()
    y_all = rank_normal_labels(pack["y"], pack["month_id"]).numpy()
    X_all = pack["x"].numpy()
    names = list(pack["char_names"])
    cutoffs = FM.vintage_cutoffs(str(periods[-1]))
    results: dict[str, pd.Series] = {}
    betas: dict[str, dict[str, np.ndarray]] = {}
    for variant in ("mkt", "ma"):
        cols = FM.variant_column_index(names, variant)
        ics = {}
        betas[variant] = {}
        for c in cutoffs:
            lo, hi = FM.training_month_range(c)
            tr_months = {i for i, p in enumerate(periods) if lo <= p <= hi}
            tr = np.isin(mid, list(tr_months)) & np.isfinite(y_all)
            beta = _fit_ridge(X_all[tr][:, cols].astype(np.float64), y_all[tr].astype(np.float64))
            betas[variant][str(c)] = beta
            for k, T in enumerate(months):
                if FM.select_vintage(T, cutoffs) != c:
                    continue
                idx = np.where(mid == k)[0]
                yk = y_all[idx]; fin = np.isfinite(yk)
                if fin.sum() < 30:
                    continue
                pred = np.column_stack([np.ones(idx.size), X_all[idx][:, cols]]) @ beta
                ics[T] = spearmanr(pred[fin], yk[fin]).correlation
        results[variant] = pd.Series(ics).sort_index()

    lines = [f"# {DEFAULT_ROUND_DIR.name} A10 线性对照 (同 pack / 同 rank-normal 标签 / 同批次日程, 岭回归 λ={RIDGE_LAMBDA})", ""]
    # 与 CMM 变体 pack 路径 IC 并列 (eval_pack_r1 输出)
    cmm = {}
    for variant in ("ma", "mkt"):
        f = DEFAULT_ROUND_DIR / "eval" / f"pack_eval_{variant}.parquet"
        if f.exists():
            d = pd.read_parquet(f); cmm[variant] = d["ic_cmm"].dropna(); cmm.setdefault("sm", d["ic_sm"].dropna())
    lines += ["| 信号 | 特征数 | 样本外月数 | 月 RankIC 均值 | 胜率 | ICIR (月) |", "|---|---:|---:|---:|---:|---:|"]

    def _row(label, n, s):
        s = s.dropna()
        lines.append(f"| {label} | {n} | {len(s)} | {s.mean():+.4f} | {np.mean(s > 0):.1%} | {s.mean() / s.std():.2f} |")

    _row("线性 (26 市场特征)", 26, results["mkt"])
    _row("线性 (26 市场 + 50 会计)", 76, results["ma"])
    if "mkt" in cmm: _row("CMM US_CMM_MKT (FFN+softmax, 26)", 26, cmm["mkt"])
    if "ma" in cmm: _row("CMM US_CMM_MA (FFN+softmax, 76)", 76, cmm["ma"])
    if "sm" in cmm: _row("SM 标准动量 (等权)", 0, cmm["sm"])
    lines.append("")
    if "ma" in cmm:
        both = pd.concat([results["ma"].rename("lin_ma"), cmm["ma"].rename("cmm_ma"), results["mkt"].rename("lin_mkt"),
                          cmm.get("mkt", pd.Series(dtype=float)).rename("cmm_mkt")], axis=1).dropna()
        lines += [f"- 逐月对比 ({len(both)} 月): CMM_MA > 线性_MA 占比 {np.mean(both.cmm_ma > both.lin_ma):.1%}, 均值差 {(both.cmm_ma - both.lin_ma).mean():+.4f}; "
                  f"CMM_MKT > 线性_MKT 占比 {np.mean(both.cmm_mkt > both.lin_mkt):.1%}, 均值差 {(both.cmm_mkt - both.lin_mkt).mean():+.4f}", ""]
    lines += ["## 分年 (月 RankIC 均值)", pd.DataFrame({"lin_mkt": results["mkt"], "lin_ma": results["ma"], **{f"cmm_{k}": v for k, v in cmm.items() if k != "sm"}, "sm": cmm.get("sm")})
              .groupby(lambda t: t.year).mean().round(4).to_string(), ""]
    # 线性系数里最大的几个特征 (最后一个批次): 看会计特征是否被用上
    beta = betas["ma"][str(cutoffs[-1])][1:]
    top = sorted(zip(FM.ALL_CHAR_NAMES, beta), key=lambda t: -abs(t[1]))[:12]
    lines += [f"## 线性 (76) 最后批次 {cutoffs[-1]} 的系数绝对值前 12 (特征已排名到 [−1, 1], 系数可直接比较)",
              "| 特征 | 系数 |", "|---|---:|", *[f"| {n} | {b:+.4f} |" for n, b in top], ""]
    out = Path(args.out); out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text("\n".join(lines), encoding="utf-8")
    pd.DataFrame(results).to_parquet(out.with_suffix(".parquet"))
    print("\n".join(lines))


if __name__ == "__main__":
    main()
