#!/usr/bin/env python3
"""us_abcm r6 —— alpha/risk 头的市值暴露解剖。

## 要回答的问题 (用户 2026-09-08 提出的机制假说)

「模型在量价中没有学出市值这个共性因素, 反而因为其影响太大, 将其自认为是 alpha。」

ABCM 本身就是双头结构 (16 alpha 头 + 16 risk 头), risk 头的职责恰恰是吸收共性因素。
若假说成立, 应当看到: **r3 基线的 alpha 头与 log(市值) 截面相关偏高, 而 risk 头偏低** ——
即市值这个最大的 beta 漏进了 alpha 通道。而标签市值中性化 (变体 A) 应当把它压下去。

本脚本在三个层次上量化市值暴露, 逐日截面 Spearman(对量纲与异常值稳健, 规避
[[us-abcm-fmp-scale-contamination]] 那类数量级问题), 再对时间取均值:

  ① score  与 log(市值) —— 最终因子的市值暴露 (决定能不能落地)
  ② alpha 头与 log(市值) —— 模型内部 alpha 通道的暴露 (假说的直接检验)
  ③ risk  头与 log(市值) —— risk 通道有没有把市值吸收掉

用法: python eval_r6_size_exposure.py [--year 2020]
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

import numpy as np
import pandas as pd

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import eval_r6_diag2019 as EV  # noqa: E402  复用装载/域/panel, 与主评价同源

MX_MKTCAP = "gild_us_eq_stock_1d_market_cap"
VARIANTS = ("A", "B", "C", "D", "E")
DESC = {
    "r3": "r3 基线(原始收益率标签)",
    "A": "A 市值残差", "B": "B 事前Sharpe", "C": "C 事前波动率残差",
    "D": "D 未来Sharpe", "E": "E 未来波动率残差",
}


def load_weak(round_name: str, variant: str, year: int, stage: str) -> tuple[np.ndarray, pd.DatetimeIndex, list[str], int]:
    f = (EV.RESEARCH / "rounds" / round_name / "results" / stage / variant / str(year)
         / f"seed_{EV.SEED}_weak.npz")
    if not f.is_file():
        raise FileNotFoundError(f"weak 不存在: {f}")
    z = np.load(f, allow_pickle=True)
    return (z["weak"], pd.DatetimeIndex(pd.to_datetime(z["dates"])),
            [str(s) for s in z["symbols"]], int(z["alpha_dim"]))


def cs_spearman(a: np.ndarray, b: np.ndarray, dom: np.ndarray) -> np.ndarray:
    """逐日截面 Spearman(a[t], b[t]), 只在 dom 内。返回长度 T 的数组。"""
    T = a.shape[0]
    out = np.full(T, np.nan)
    for t in range(T):
        m = dom[t] & np.isfinite(a[t]) & np.isfinite(b[t])
        if int(m.sum()) < 30:
            continue
        x = pd.Series(a[t][m]).rank().to_numpy()
        y = pd.Series(b[t][m]).rank().to_numpy()
        sx, sy = x.std(), y.std()
        if sx > 0 and sy > 0:
            out[t] = float(((x - x.mean()) * (y - y.mean())).mean() / (sx * sy))
    return out


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--year", type=int, default=2020)
    a = ap.parse_args()
    year = a.year

    EV._log(f"=== alpha/risk 头的市值暴露 ({year}) ===")
    # 以 r3 的轴为基准 (r6 各变体同轴)
    w3, dates, syms, adim = load_weak("r3", "us_abcm_weekly_r3_ohlcv_ohlc4_ex_atri",
                                      year, "stage1_serving")
    EV._log(f"  weak {w3.shape}  alpha_dim={adim}  {dates[0].date()}->{dates[-1].date()}")

    panel = EV.load_panel(dates, syms)
    from quant_core.matrix import MatrixAdapter
    cap = MatrixAdapter().get_matrix(MX_MKTCAP).reindex(index=dates, columns=syms)
    capv = cap.to_numpy(dtype="float64")
    logcap = np.where(np.isfinite(capv) & (capv > 0), np.log(np.maximum(capv, 1e-9)), np.nan)
    EV._log(f"  市值覆盖率 {np.isfinite(logcap).mean():.3f}")

    scores = {"r3": EV.load_scores("r3", "us_abcm_weekly_r3_ohlcv_ohlc4_ex_atri",
                                   stage="stage1_serving", years=(year,))}
    weaks: dict[str, tuple[np.ndarray, int]] = {"r3": (w3, adim)}
    for v in VARIANTS:
        try:
            scores[v] = EV.load_scores("r6", f"us_abcm_weekly_r6_label_{v}",
                                       stage="stage1_serving", years=(year,))
            wv, _, _, av = load_weak("r6", f"us_abcm_weekly_r6_label_{v}", year, "stage1_serving")
            weaks[v] = (wv, av)
        except FileNotFoundError as e:
            EV._log(f"  [{v}] 缺失: {e}")

    rows = []
    for dom_name in ("宽域(全可建模池)", "S&P500"):
        dom = panel["doms"][dom_name]
        for v in ("r3", *VARIANTS):
            if v not in weaks:
                continue
            w, ad = weaks[v]
            sc = scores[v].reindex(index=dates, columns=syms).to_numpy("float64")
            r_score = np.nanmean(cs_spearman(sc, logcap, dom))
            # 逐头算, 再对头取均值/最大 (取 |ρ|: 头的符号无规范, 见 abcm-heads-unaligned-across-seeds)
            a_rho = [np.nanmean(np.abs(cs_spearman(w[:, :, h], logcap, dom))) for h in range(ad)]
            r_rho = [np.nanmean(np.abs(cs_spearman(w[:, :, h], logcap, dom))) for h in range(ad, w.shape[2])]
            rows.append({
                "域": dom_name, "变体": DESC[v],
                "score与市值ρ": round(float(r_score), 4),
                "alpha头|ρ|均值": round(float(np.mean(a_rho)), 4),
                "alpha头|ρ|最大": round(float(np.max(a_rho)), 4),
                "risk头|ρ|均值": round(float(np.mean(r_rho)), 4),
                "risk头|ρ|最大": round(float(np.max(r_rho)), 4),
                "alpha减risk": round(float(np.mean(a_rho) - np.mean(r_rho)), 4),
            })
            EV._log(f"  [{dom_name:14s}] {DESC[v]:22s} score {r_score:+.4f} | "
                    f"alpha {np.mean(a_rho):.4f} risk {np.mean(r_rho):.4f}")

    tab = pd.DataFrame(rows)
    out = EV.RESEARCH / "rounds" / "r6" / "eval"
    out.mkdir(parents=True, exist_ok=True)
    (out / f"size_exposure_{year}.json").write_text(
        json.dumps(tab.to_dict("records"), ensure_ascii=False, indent=2), encoding="utf-8")
    EV._log("\n" + tab.to_string(index=False))
    EV._log(f"\n产物: {out}/size_exposure_{year}.json")
    EV._log("\n★ 头的符号跨 seed 无规范顺序, 故取 |ρ| 后再对头平均 —— 只看暴露强度, 不看方向。")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
