#!/usr/bin/env python3
"""r1 结果分析 (research 用): 六件套汇总 (10 组主档 + 20 组附加档, CMM vs SM) + 论文锚点 A3/A4 的中间产物。

只读标准回测产物 (rounds/r1/factors/*/ 与 rounds/r1/eval/n20/factors/*/) 与 pack/checkpoint, 不重跑回测。
输出: rounds/r1/eval/analysis_r1.md (+ anchors_a3_a4.parquet)

用法: .venv/bin/python3 exploration/analysis_r1.py
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

import numpy as np
import pandas as pd
import torch
from scipy import stats

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import factor_r1 as FM  # noqa: E402
from feature_r1 import load_pack  # noqa: E402
from train_r1 import DEFAULT_PACK, DEFAULT_ROUND_DIR, ckpt_root_for, load_models  # noqa: E402

ROUND = DEFAULT_ROUND_DIR
CODES = ("US_CMM_MA", "US_CMM_MKT", "US_SM_12_2")   # 0.3.0: 主线 MA + 同日程对照 MKT + SM
A34_VARIANT = "ma"


def _ann(nav: pd.Series) -> tuple[float, float]:
    nav = nav.dropna()
    if len(nav) < 2:
        return np.nan, np.nan
    years = (nav.index[-1] - nav.index[0]).days / 365.25
    ratio = float(nav.iloc[-1] / nav.iloc[0])
    ann = (ratio ** (1 / years) - 1) if (years > 0 and ratio > 0) else np.nan   # 净值归零/转负 (多空腿) 不定义年化
    dd = float((nav / nav.cummax() - 1).min())
    return ann, dd


def summarize(factor_dir: Path, n_groups: int) -> dict:
    qc = json.loads((factor_dir / "factor_quick_check.json").read_text())
    ln = pd.read_parquet(factor_dir / "long_nav.parquet")
    ln.index = pd.to_datetime(ln.index)
    gn = pd.read_parquet(factor_dir / "group_nav.parquet")
    gn.index = pd.to_datetime(gn.index)
    gs = pd.read_parquet(factor_dir / "group_summary.parquet")
    ic = pd.read_parquet(factor_dir / "ic_series.parquet")
    ic_col = [c for c in ic.columns if "ic" in c.lower()][0] if len(ic.columns) else None
    ic_s = ic[ic_col].dropna() if ic_col else pd.Series(dtype=float)
    top = f"G{n_groups}"
    long_ann, long_dd = _ann(ln["long_nav"])
    bench_ann, _ = _ann(ln["benchmark_nav"])
    rel_ann, rel_dd = _ann(ln["long_relative_nav"])
    ls_ann, ls_dd = _ann(ln["long_short_nav"])
    short_ann, _ = _ann(ln["short_nav"])
    ann_by_group = gs.set_index("group")["annualized_return"]
    rho = stats.spearmanr(np.arange(len(ann_by_group)), ann_by_group.values).correlation
    return {
        "n_groups": n_groups, "long_group": top,
        "ic_mean": float(ic_s.mean()), "ic_win": float((ic_s > 0).mean()), "icir_m": float(ic_s.mean() / ic_s.std()) if ic_s.std() else np.nan,
        "n_ic": int(len(ic_s)),
        "long_ann": long_ann, "long_dd": long_dd, "bench_ann": bench_ann, "rel_ann": rel_ann, "rel_dd": rel_dd,
        "short_ann": short_ann, "ls_ann": ls_ann, "ls_dd": ls_dd,
        "mono_rho": float(rho), "g1_ann": float(ann_by_group.iloc[0]), "gtop_ann": float(ann_by_group.iloc[-1]),
        "leakage": qc.get("checks", {}).get("leakage_audit_status"), "suspect": qc.get("checks", {}).get("suspect"),
        "period": f"{ln.index[0].date()}~{ln.index[-1].date()}",
    }


def anchors_a3_a4(sample_months: int = 24, variant: str = A34_VARIANT) -> tuple[dict, pd.DataFrame]:
    """A3 权重稀疏性 / A4 权重-|r| 相关 (1% 显著性分桶), 在 pack 上每 N 月抽样一次算 (全量 200 月太慢)。variant 决定 checkpoint 根与特征列。"""
    pack = load_pack(DEFAULT_PACK)
    ckpt_root = ckpt_root_for(variant)
    cols = FM.variant_column_index(pack.get("char_names", FM.CHAR_NAMES), variant)
    cutoffs = sorted(c for c in (FM.parse_vintage_dirname(p.name) for p in ckpt_root.glob("vintage_*")) if c is not None)
    months = pd.to_datetime(pack["months"])
    mid = pack["month_id"].numpy()
    served = [k for k, T in enumerate(months) if FM.select_vintage(T, cutoffs) is not None]
    step = max(1, len(served) // sample_months)
    rows = []
    cache: dict[str, list] = {}
    with torch.no_grad():
        for k in served[::step]:
            T = months[k]; c = str(FM.select_vintage(T, cutoffs))
            if c not in cache:
                cache[c] = load_models(ckpt_root, FM.select_vintage(T, cutoffs), torch.device("cpu"))
            idx = np.where(mid == k)[0]
            x, r, m = pack["x"][idx][:, cols].contiguous(), pack["r"][idx].numpy(), pack["mask"][idx].numpy()
            zhat = torch.stack([mod(x) for mod in cache[c]]).mean(0).numpy()
            score = np.where(m, zhat[:, None] * r, -np.inf)
            e = np.exp(score - score.max(1, keepdims=True)); e = np.where(m, e, 0.0)
            w = e / e.sum(1, keepdims=True)
            ws = -np.sort(-w, axis=1); cum = np.cumsum(ws, axis=1)
            n_valid = m.sum(1)
            # A4: corr(w, |r|) over valid days per firm, 1% significance
            pos = neg = und = 0
            for i in range(len(idx)):
                v = m[i]
                if v.sum() < 30:
                    continue
                rho, p = stats.pearsonr(w[i, v], np.abs(r[i, v]))
                if p < 0.01 and rho > 0: pos += 1
                elif p < 0.01 and rho < 0: neg += 1
                else: und += 1
            tot = max(pos + neg + und, 1)
            rows.append({"T": T, "vintage": c, "n": len(idx), "w_top1pct": float(cum[:, 1].mean()), "w_top2days": float(cum[:, 1].mean()),
                         "w_top15pct": float(cum[:, int(round(0.15 * FM.N_FORMATION)) - 1].mean()), "w_top35days": float(cum[:, 34].mean()),
                         "share_underreact": pos / tot, "share_overreact": neg / tot, "share_undecided": und / tot,
                         "zhat_std": float(zhat.std()), "zhat_abs_p95": float(np.percentile(np.abs(zhat), 95))})
    df = pd.DataFrame(rows).set_index("T")
    agg = {"months_sampled": len(df), "w_top2days_mean": df.w_top2days.mean(), "w_top35days_mean": df.w_top35days.mean(),
           "w_top15pct_mean": df.w_top15pct.mean(), "share_underreact_mean": df.share_underreact.mean(),
           "share_overreact_mean": df.share_overreact.mean(), "zhat_std_median": df.zhat_std.median(), "zhat_abs_p95_median": df.zhat_abs_p95.median()}
    return agg, df


CONV_COLS = ("ic_mean", "ic_win", "icir_m", "long_ann", "rel_ann", "short_ann", "ls_ann", "ls_dd", "mono_rho")
CONV_PCT = {"ic_mean", "ic_win", "long_ann", "rel_ann", "short_ann", "ls_ann", "ls_dd"}


def convergence_lines(current: pd.DataFrame, current_round: Path, n_groups: int = 10) -> list[str]:
    """align SKILL §8 (r{N>1}): 轮次收敛轨迹 — 逐因子列出更早轮次 (eval/analysis_r1_summary.parquet) 与本轮的六件套核心列及 Δ。
    只读各轮次 eval/ 下的汇总产物 (由本脚本在该轮生成), 不重算。"""
    priors = [p for p in FM._numbered_rounds(current_round.parent.parent) if p.name != current_round.name
              and int(p.name[1:]) < int(current_round.name[1:]) and (p / "eval" / "analysis_r1_summary.parquet").exists()]
    if not priors:
        return []
    lines = [f"## 轮次收敛轨迹 ({' → '.join(p.name for p in priors)} → {current_round.name}, {n_groups} 组主档, 同管线同窗口)", ""]
    hdr = ["因子", "指标", *[p.name for p in priors], current_round.name, f"Δ({current_round.name} vs {priors[0].name})"]
    lines += ["| " + " | ".join(hdr) + " |", "|" + "---|" * len(hdr)]
    summaries = {p.name: pd.read_parquet(p / "eval" / "analysis_r1_summary.parquet") for p in priors}

    def _fmt(col: str, v: float) -> str:
        if v is None or not np.isfinite(v):
            return "—"
        return f"{v * 100:.2f}%" if col in CONV_PCT else f"{v:.3f}"

    for code in CODES:
        if (n_groups, code) not in current.index:
            continue
        for col in CONV_COLS:
            vals = []
            for p in priors:
                s = summaries[p.name]
                vals.append(float(s.loc[(n_groups, code), col]) if (n_groups, code) in s.index and col in s.columns else np.nan)
            cur = float(current.loc[(n_groups, code), col])
            delta = cur - vals[0] if np.isfinite(vals[0]) else np.nan
            d_txt = "—" if not np.isfinite(delta) else (f"{delta * 100:+.2f}pp" if col in CONV_PCT else f"{delta:+.3f}")
            lines.append("| " + " | ".join([code, col, *[_fmt(col, v) for v in vals], _fmt(col, cur), d_txt]) + " |")
    # A3/A4 中间产物 (权重稀疏性 / 反应不足占比) 的轮次对照
    a34 = {}
    for p in priors + [current_round]:
        f = p / "eval" / "anchors_a3_a4.parquet"
        if f.exists():
            d = pd.read_parquet(f)
            a34[p.name] = {"前2天权重": d.w_top2days.mean(), "前15%天权重": d.w_top15pct.mean(), "反应不足占比": d.share_underreact.mean(),
                           "过度反应占比": d.share_overreact.mean(), "ẑ截面std中位": d.zhat_std.median()}
    if a34:
        lines += ["", "| 中间产物 (论文 A3/A4) | " + " | ".join(a34.keys()) + " | 论文 |", "|---|" + "---|" * (len(a34) + 1)]
        paper = {"前2天权重": "30%", "前15%天权重": "≈50%", "反应不足占比": "63%–87%", "过度反应占比": "<10%", "ẑ截面std中位": "Fig.5 ±50 量级"}
        for k in paper:
            row = [f"{a34[r][k] * 100:.1f}%" if k != "ẑ截面std中位" else f"{a34[r][k]:.3f}" for r in a34]
            lines.append(f"| {k} | " + " | ".join(row) + f" | {paper[k]} |")
    lines.append("")
    return lines


def main() -> None:
    out_dir = ROUND / "eval"; out_dir.mkdir(parents=True, exist_ok=True)
    lines = [f"# us_cmm_research {ROUND.name} — 结果分析 (research 汇总, 标准产物只读)", ""]
    table = []
    for n_groups, base in ((10, ROUND / "factors"), (20, ROUND / "eval" / "n20" / "factors")):
        for code in CODES:
            d = base / code
            if not (d / "group_summary.parquet").exists():
                lines.append(f"- 缺产物: {d}"); continue
            s = summarize(d, n_groups); s["factor"] = code; table.append(s)
    df = pd.DataFrame(table).set_index(["n_groups", "factor"])
    show = df[["period", "ic_mean", "ic_win", "icir_m", "long_ann", "long_dd", "bench_ann", "rel_ann", "rel_dd", "short_ann", "ls_ann", "ls_dd", "mono_rho", "g1_ann", "gtop_ann", "leakage", "suspect"]]
    pct = ["ic_mean", "ic_win", "long_ann", "long_dd", "bench_ann", "rel_ann", "rel_dd", "short_ann", "ls_ann", "ls_dd", "g1_ann", "gtop_ann"]
    fmt = show.copy()
    for c in pct: fmt[c] = (fmt[c] * 100).round(2).astype(str) + "%"
    fmt["icir_m"] = fmt["icir_m"].round(2); fmt["mono_rho"] = fmt["mono_rho"].round(3)
    lines += ["## 六件套汇总 (NET 千 1.5, 等权分组, 多头=最高组, 基准=^IXIC 全收益)", "", fmt.to_markdown(), ""]
    lines += ["列说明: ic_* = 月频 RankIC 均值/胜率/月度 ICIR; long_ann/dd = 多头组绝对年化/最大回撤; rel_* = 相对基准净值的年化/回撤; ls_* = 多空 (最高组−最低组); mono_rho = 分组年化 vs 组序 Spearman。", ""]
    try:
        agg, a34 = anchors_a3_a4()
        a34.to_parquet(out_dir / "anchors_a3_a4.parquet")
        lines += [f"## 论文锚点 A3 (权重稀疏性) / A4 (反应不足占比) — pack 路径抽样 (变体 {A34_VARIANT})", "",
                  f"- 抽样月数 {agg['months_sampled']}; 前 2 天权重 {agg['w_top2days_mean']:.1%} (📖 p5: 30%); 前 35 天 {agg['w_top35days_mean']:.1%} (📖 p5: >50%); 前 15% 天 {agg['w_top15pct_mean']:.1%} (📖 Fig.2: 50%)",
                  f"- 权重与 |r| 在 1% 水平显著正相关 (反应不足) 的公司占 {agg['share_underreact_mean']:.1%} (📖 Fig.3: 63%–87%); 显著负相关 (过度反应) {agg['share_overreact_mean']:.1%} (📖 <10%)",
                  f"- ẑ 截面 std 中位 {agg['zhat_std_median']:.3f}, |ẑ| p95 中位 {agg['zhat_abs_p95_median']:.2f} (📖 Fig.5 探索范围 ±50)", ""]
    except Exception as exc:  # noqa: BLE001
        lines += [f"- A3/A4 计算失败: {exc}", ""]
    try:
        lines += convergence_lines(df, ROUND)
    except Exception as exc:  # noqa: BLE001
        lines += [f"- 轮次收敛轨迹计算失败: {exc}", ""]
    (out_dir / "analysis_r1.md").write_text("\n".join(lines), encoding="utf-8")
    df.to_parquet(out_dir / "analysis_r1_summary.parquet")
    print("\n".join(lines))


if __name__ == "__main__":
    main()
