#!/usr/bin/env python3
"""多域回测图表: 镜像 quant_core.factor.charts 的风格与布局。

每个池出三张 PNG (与 /auto-factor-replicate:backtest 的 charts/ 命名对齐):
  {key}__long_nav.png    多头 / 基准 / 相对净值 + 回撤面板   (对应 long_nav.png 的双面板布局)
  {key}__groups_nav.png  10 组净值曲线 + 累计收益柱状图       (对应 groups_nav.png)
  {key}__annual.png      逐年多头 / 基准 / 超额柱状          (对应 annual_table_actual.png 的柱状形态)

用法: python render_multi_universe_charts.py --input-dir <dir>
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
import matplotlib.ticker as mticker  # noqa: E402
import numpy as np  # noqa: E402
import pandas as pd  # noqa: E402

from quant_core.factor.charts import (  # noqa: E402
    BLUE, GRAY, LIGHT_GRID, RED, _group_colors, _setup_plot_style, _style_axis,
)


def _finish(fig: plt.Figure, path: Path) -> None:
    fig.autofmt_xdate()
    try:
        fig.tight_layout()
    except Exception:  # noqa: BLE001
        pass
    fig.savefig(path, dpi=150, bbox_inches="tight")
    plt.close(fig)


def plot_long_nav(nav: pd.DataFrame, path: Path, title: str, bench_label: str, top_n: int = 20) -> None:
    fig, (ax, ax_dd) = plt.subplots(2, 1, figsize=(18, 9.5), sharex=True,
                                    gridspec_kw={"height_ratios": [3.15, 1.0], "hspace": 0.08})
    for col, label, color, width in (("long_nav", f"Long NAV (Top{top_n})", BLUE, 1.45),
                                      ("bench_nav", f"Benchmark ({bench_label})", GRAY, 1.25),
                                      ("relative_nav", "Relative NAV (Long / Bench)", RED, 1.35)):
        s = nav[col].dropna()
        if len(s):
            ax.plot(s.index, s.values, color=color, linewidth=width, label=label)
    ax.set_title(title, pad=10)
    ax.set_ylabel("NAV")
    ax.legend(loc="upper left", frameon=False, ncol=3)
    _style_axis(ax)
    min_dd = 0.0
    for col, label, color in (("long_nav", "Long DD", BLUE), ("relative_nav", "Relative DD", RED)):
        s = nav[col].dropna().astype(float)
        dd = s / s.cummax() - 1.0
        min_dd = min(min_dd, float(dd.min()))
        ax_dd.fill_between(dd.index, dd.to_numpy(), 0.0, color=color, alpha=0.17, label=label)
        ax_dd.plot(dd.index, dd.values, color=color, linewidth=0.9)
    ax_dd.axhline(0.0, color="#9a9a9a", linewidth=0.8)
    ax_dd.set_ylabel("Drawdown")
    ax_dd.set_ylim(min(min_dd * 1.12, -0.02), 0.02)
    ax_dd.legend(loc="lower left", frameon=False, ncol=2)
    _style_axis(ax_dd, percent_y=True)
    _finish(fig, path)


def plot_groups_nav(group_nav: pd.DataFrame, path: Path, title_prefix: str) -> None:
    group_nav = group_nav.dropna(how="all").astype(float)
    colors = _group_colors(len(group_nav.columns))
    fig, (ax_nav, ax_bar) = plt.subplots(1, 2, figsize=(18, 6.2),
                                         gridspec_kw={"width_ratios": [2.7, 1.0], "wspace": 0.14})
    for color, col in zip(colors, group_nav.columns, strict=False):
        s = group_nav[col].dropna()
        if len(s):
            ax_nav.plot(s.index, s.values, linewidth=1.05, color=color, label=str(col))
    ax_nav.set_title(f"{title_prefix} Group NAV (10 groups, G01 low → G10 high)", pad=8)
    ax_nav.set_ylabel("NAV")
    ax_nav.legend(loc="upper left", frameon=False, ncol=2, fontsize=8)
    _style_axis(ax_nav)
    cum, labels, bar_colors = [], [], []
    for color, col in zip(colors, group_nav.columns, strict=False):
        s = group_nav[col].dropna().astype(float)
        if len(s) >= 2 and float(s.iloc[0]) != 0.0:
            cum.append(float(s.iloc[-1] / s.iloc[0] - 1.0)); labels.append(str(col)); bar_colors.append(color)
    x = np.arange(len(labels), dtype=float)
    ax_bar.bar(x, cum, color=bar_colors, width=0.72)
    ax_bar.set_xticks(x); ax_bar.set_xticklabels(labels, rotation=0)
    ax_bar.axhline(0.0, color="#9a9a9a", linewidth=0.8)
    ax_bar.set_title("Cumulative Return", pad=8)
    ax_bar.set_ylabel("Return")
    _style_axis(ax_bar, percent_y=True)
    _finish(fig, path)


def plot_annual(yearly: dict, path: Path, title: str, bench_label: str, top_n: int = 20) -> None:
    years = sorted(yearly)
    long_ = [yearly[y]["long"] for y in years]
    bench = [yearly[y]["bench"] for y in years]
    excess = [yearly[y]["excess"] for y in years]
    x = np.arange(len(years), dtype=float)
    w = 0.27
    fig, ax = plt.subplots(figsize=(13.5, 5.6))
    ax.bar(x - w, long_, width=w, color=BLUE, label=f"Long (Top{top_n})")
    ax.bar(x, bench, width=w, color=GRAY, label=f"Benchmark ({bench_label})")
    ax.bar(x + w, excess, width=w, color=[RED if v > 0 else "#4a4a4a" for v in excess], label="Excess")
    ax.axhline(0.0, color="#9a9a9a", linewidth=0.8)
    ax.set_xticks(x); ax.set_xticklabels(years)
    ax.set_title(title, pad=10)
    ax.set_ylabel("Return")
    ax.legend(loc="upper left", frameon=False, ncol=3)
    _style_axis(ax, percent_y=True)
    _finish(fig, path)


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--input-dir", required=True)
    a = ap.parse_args()
    d = Path(a.input_dir)
    _setup_plot_style()
    payload = json.loads((d / "multi_universe.json").read_text(encoding="utf-8"))
    charts = d / "charts"
    charts.mkdir(exist_ok=True)
    cfg = payload.get("config", {})
    top_n = int(cfg.get("top_n", 20))
    reb = cfg.get("rebalance_desc") or f"{cfg.get('step', 20)}d rebalance"
    for key, u in payload["universes"].items():
        nav = pd.read_parquet(d / f"{key}__nav.parquet")
        gn = pd.read_parquet(d / f"{key}__group_nav.parquet")
        t = f"{u['label']} · Top{top_n} / {reb}"
        plot_long_nav(nav, charts / f"{key}__long_nav.png", t, u["bench_label"], top_n)
        plot_groups_nav(gn, charts / f"{key}__groups_nav.png", u["label"])
        plot_annual(u["yearly"], charts / f"{key}__annual.png", f"{u['label']} · Annual", u["bench_label"], top_n)
        print(f"  {key}: 3 charts")
    print(f"写出 {charts}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
