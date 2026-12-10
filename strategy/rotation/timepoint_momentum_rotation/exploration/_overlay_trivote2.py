#!/usr/bin/env python3
"""r2 overlay 澄清: TRI_VOTE2 (选股基础) × TPM 时点信号仓位 (择时腿) — NAV 层合成快验.

设计 (研究澄清型, 类比 factor_momentum_tracking r10/r11 纯回测澄清轮):
  - 基础: FSR_300_TRI_VOTE2_K15_W20 日收益 (r5 nav, 自身调仓成本已含)
  - 择时: TPM_300_TPWT 实际日仓位 w[t] (portfolio 市值占比, 已含 T+1 建仓时点纪律)
  - 合成: overlay_ret[t] = w[t-1] × base_ret[t] − |w[t]−w[t-1]| × 单边成本
    单边成本 = P13 千1.5 + 滑点 5bp = 0.002 (择时进出的增量成本)
  - 对照: TRI_VOTE2 原版 / overlay 择时版 / TPM_300_TPWT / 沪深300

产物: rounds/r2/results/overlay/{overlay_nav.csv, overlay_metrics.csv, overlay_nav.png}
"""

from __future__ import annotations

import sys
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd

PROJECT_ROOT = Path(__file__).resolve().parents[4]
SDIR = Path(__file__).resolve().parents[1]
FSR = PROJECT_ROOT / "strategy/panyue/rotation/factor_swing_reversal/rounds/r5/strategies/FSR_300_TRI_VOTE2_K15_W20"
TPM = SDIR / "rounds/r1/strategies/TPM_300_TPWT"
OUT = SDIR / "rounds/r2/results/overlay"

SIDE_COST = 0.0015 + 0.0005          # P13 单边千1.5 + 滑点 5bp
TRADING_DAYS = 245

plt.rcParams["font.sans-serif"] = ["PingFang HK", "Arial Unicode MS", "Hiragino Sans GB"]
plt.rcParams["axes.unicode_minus"] = False


def _metrics(ret: pd.Series, label: str) -> dict:
    ret = ret.fillna(0.0)
    nav = (1 + ret).cumprod()
    n = len(ret)
    ann = nav.iloc[-1] ** (TRADING_DAYS / n) - 1
    vol = ret.std() * np.sqrt(TRADING_DAYS)
    dd = (nav / nav.cummax() - 1).min()
    sharpe = ann / vol if vol > 0 else np.nan
    return {"策略": label, "年化收益": f"{ann:.2%}", "年化波动": f"{vol:.2%}",
            "夏普": f"{sharpe:.3f}", "最大回撤": f"{dd:.2%}",
            "Calmar": f"{ann / abs(dd):.3f}" if dd < 0 else "—",
            "_nav": nav, "_ann": ann, "_dd": dd, "_sharpe": sharpe}


def main() -> None:
    base = pd.read_csv(FSR / "nav.csv", parse_dates=["date"]).set_index("date")
    tpm_nav = pd.read_csv(TPM / "nav.csv", parse_dates=["date"]).set_index("date")
    pf = pd.read_parquet(TPM / "portfolio.parquet")
    pf.index = pd.to_datetime(pf.index)
    bench = pd.read_csv(TPM / "benchmark_nav.csv", parse_dates=["date"]).set_index("date")

    idx = base.index.intersection(pf.index)
    base_ret = base.loc[idx, "daily_return"].fillna(0.0)
    w = (pf.loc[idx, "market_value"] / pf.loc[idx, "total_value"]).clip(0, 1).fillna(0.0)
    w_lag = w.shift(1).fillna(0.0)
    switch_cost = (w - w_lag).abs() * SIDE_COST
    overlay_ret = w_lag * base_ret - switch_cost

    bench_ret = bench.loc[idx, "benchmark_nav"].pct_change().fillna(0.0)
    tpm_ret = tpm_nav.loc[idx, "daily_return"].fillna(0.0)

    rows = [
        _metrics(base_ret, "TRI_VOTE2 原策略 (满仓)"),
        _metrics(overlay_ret, "TRI_VOTE2 × 时点信号择时 (overlay)"),
        _metrics(tpm_ret, "TPM_300_TPWT (时点动量原版)"),
        _metrics(bench_ret, "沪深300"),
    ]
    n_switch = int(((w > 0.5) != (w > 0.5).shift(1).fillna(False)).sum())
    total_cost = switch_cost.sum()

    OUT.mkdir(parents=True, exist_ok=True)
    metrics_df = pd.DataFrame([{k: v for k, v in r.items() if not k.startswith("_")} for r in rows])
    metrics_df.to_csv(OUT / "overlay_metrics.csv", index=False)
    pd.DataFrame({
        "tri_vote2": rows[0]["_nav"], "overlay": rows[1]["_nav"],
        "tpm_tpwt": rows[2]["_nav"], "hs300": rows[3]["_nav"], "position": w,
    }).to_csv(OUT / "overlay_nav.csv")

    fig, (ax, ax2) = plt.subplots(
        2, 1, figsize=(12, 7.5), sharex=True,
        gridspec_kw={"height_ratios": [4, 1]}, constrained_layout=True,
    )
    colors = {"TRI_VOTE2 原策略 (满仓)": "#C0392B", "TRI_VOTE2 × 时点信号择时 (overlay)": "#2471A3",
              "TPM_300_TPWT (时点动量原版)": "#7F8C8D", "沪深300": "#B3B6B7"}
    styles = {"TPM_300_TPWT (时点动量原版)": "--", "沪深300": ":"}
    for r in rows:
        ax.plot(r["_nav"].index, r["_nav"].values,
                label=f'{r["策略"]}  (年化 {r["_ann"]:.1%} / 夏普 {r["_sharpe"]:.2f} / 回撤 {r["_dd"]:.1%})',
                color=colors[r["策略"]], linestyle=styles.get(r["策略"], "-"),
                linewidth=1.8 if "overlay" in r["策略"] or "原策略" in r["策略"] else 1.2)
    ax.set_title("TRI_VOTE2 × 时点信号择时 overlay — 净值对比 (2020-01 ~ 2026-06, 费率P13+滑点5bp, 含择时切换成本)")
    ax.set_ylabel("净值")
    ax.legend(loc="upper left", fontsize=9)
    ax.grid(alpha=0.3)
    ax2.fill_between(w.index, w.values, step="mid", alpha=0.4, color="#2471A3")
    ax2.set_ylabel("时点信号仓位")
    ax2.set_ylim(0, 1.05)
    ax2.grid(alpha=0.3)
    fig.savefig(OUT / "overlay_nav.png", dpi=150)

    print(metrics_df.to_string(index=False))
    print(f"\n择时切换 {n_switch} 次, 累计增量成本 {total_cost:.2%} "
          f"(年均 {total_cost / (len(idx) / TRADING_DAYS):.2%})")
    print(f"产物 → {OUT}")


if __name__ == "__main__":
    main()
