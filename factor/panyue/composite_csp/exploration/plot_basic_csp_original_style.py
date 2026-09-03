#!/usr/bin/env python3
"""Plot BASIC_CSP_WEEKLY in the original report style.

The standard AQH chart shows compounded Long / Benchmark / Excess NAV.  The
report's Figure 23 is different: it combines monthly IC bars with arithmetic
cumulative long-short and long excess returns on the right axis.  This script
rebuilds that view from the standard r5 artifacts so the report chart can be
compared directly.
"""

from __future__ import annotations

import argparse
import os
from pathlib import Path

os.environ.setdefault("MPLCONFIGDIR", "/private/tmp/matplotlib")

import matplotlib

matplotlib.use("Agg")

import matplotlib.dates as mdates
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd


PROJECT_ROOT = Path(__file__).resolve().parents[5]
DEFAULT_FACTOR_DIR = (
    PROJECT_ROOT
    / "factor/research/panyue/composite_csp/rounds/r5/factors/BASIC_CSP_WEEKLY"
)

BLUE = "#4472C4"
BAR_BLUE = "#2F70D0"
YELLOW = "#F4B000"
GREY = "#A6A6A6"
REPORT_BLUE = "#0046A3"
GRID = "#D9D9D9"


def _annualized_from_nav(nav: pd.Series) -> float:
    nav = nav.dropna().astype(float)
    if len(nav) < 2 or float(nav.iloc[0]) == 0.0:
        return float("nan")
    total = float(nav.iloc[-1] / nav.iloc[0] - 1.0)
    if total <= -1.0:
        return float("nan")
    return (1.0 + total) ** (252.0 / max(len(nav) - 1, 1)) - 1.0


def _load_series(factor_dir: Path) -> tuple[pd.DataFrame, pd.DataFrame]:
    ic = pd.read_parquet(factor_dir / "ic_series.parquet")
    nav = pd.read_parquet(factor_dir / "long_nav.parquet")
    ls_ret = pd.read_parquet(factor_dir / "long_short_returns.parquet")

    ic_col = next((c for c in ic.columns if str(c).startswith("ic_")), ic.columns[0])
    ic_series = ic[ic_col].dropna().astype(float)

    out = pd.DataFrame(index=nav.index)
    out["long_excess_return"] = (
        nav["long_relative_nav"].pct_change(fill_method=None).fillna(0.0)
    )
    long_short = ls_ret.get("long_short_return")
    if long_short is None:
        long_short = nav["long_short_nav"].pct_change(fill_method=None)
    out["long_short_return"] = long_short.reindex(nav.index).fillna(0.0)
    out["long_cumulative"] = out["long_excess_return"].cumsum()
    out["long_short_cumulative"] = out["long_short_return"].cumsum()

    ic_frame = pd.DataFrame({"ic": ic_series})
    return ic_frame, out


def _load_group_returns(factor_dir: Path) -> pd.DataFrame:
    group_nav = pd.read_parquet(factor_dir / "group_nav.parquet")
    long_nav = pd.read_parquet(factor_dir / "long_nav.parquet")
    benchmark = long_nav["benchmark_nav"].reindex(group_nav.index).ffill()

    rows = []
    for col in group_nav.columns:
        label = str(col)
        relative_nav = group_nav[col].astype(float) / benchmark
        rows.append(
            {
                "group": label,
                "annualized_excess_return": _annualized_from_nav(relative_nav),
            }
        )
    out = pd.DataFrame(rows)
    out["group_num"] = out["group"].str.extract(r"(\d+)").astype(int)
    return out.sort_values("group_num").drop(columns=["group_num"]).reset_index(drop=True)


def _format_date_axis(ax: plt.Axes, dates: pd.DatetimeIndex) -> None:
    tick_dates = pd.DatetimeIndex(dates).drop_duplicates().sort_values()
    if len(tick_dates) > 18:
        tick_dates = tick_dates[::6]
    ax.set_xticks(tick_dates)
    ax.xaxis.set_major_formatter(mdates.DateFormatter("%Y%m%d"))
    for label in ax.get_xticklabels():
        label.set_rotation(50)
        label.set_ha("right")


def _style_report_axis(ax: plt.Axes) -> None:
    ax.grid(axis="y", linestyle=(0, (6, 4)), color=GRID, linewidth=1.0)
    ax.spines["top"].set_visible(False)
    ax.spines["right"].set_visible(False)
    ax.spines["left"].set_visible(False)
    ax.spines["bottom"].set_color(GRID)
    ax.tick_params(axis="both", colors="#555555", labelsize=10)


def plot_figure23(
    ic_frame: pd.DataFrame,
    cumulative: pd.DataFrame,
    output_path: Path,
    *,
    title: str = "图表23: CSP因子IC和多空净值",
) -> None:
    plt.rcParams["font.sans-serif"] = [
        "Arial Unicode MS",
        "PingFang SC",
        "Heiti SC",
        "SimHei",
        "DejaVu Sans",
    ]
    plt.rcParams["axes.unicode_minus"] = False

    fig, ax = plt.subplots(figsize=(11.2, 5.9), dpi=180)
    ax.bar(ic_frame.index, ic_frame["ic"], width=18, color=BAR_BLUE, label="IC")
    ax.set_ylim(-0.15, 0.25)
    ax.yaxis.set_major_formatter(lambda x, _: f"{x * 100:.0f}%")
    _format_date_axis(ax, ic_frame.index)
    _style_report_axis(ax)

    ax2 = ax.twinx()
    ax2.plot(
        cumulative.index,
        cumulative["long_short_cumulative"],
        color=YELLOW,
        linewidth=2.2,
        label="多空累计(右轴)",
    )
    ax2.plot(
        cumulative.index,
        cumulative["long_cumulative"],
        color=GREY,
        linewidth=2.2,
        label="多头累计(右轴)",
    )
    ax2.set_ylim(-0.2, 1.85)
    ax2.tick_params(axis="y", colors="#555555", labelsize=10)
    ax2.spines["top"].set_visible(False)
    ax2.spines["left"].set_visible(False)
    ax2.spines["right"].set_visible(False)

    handles1, labels1 = ax.get_legend_handles_labels()
    handles2, labels2 = ax2.get_legend_handles_labels()
    ax.legend(
        handles1 + handles2,
        labels1 + labels2,
        loc="lower center",
        bbox_to_anchor=(0.52, -0.23),
        ncol=3,
        frameon=False,
        fontsize=10,
    )
    ax.set_title(title, loc="left", color=REPORT_BLUE, fontsize=16, fontstyle="italic")
    fig.tight_layout(rect=(0, 0.05, 1, 0.98))
    output_path.parent.mkdir(parents=True, exist_ok=True)
    fig.savefig(output_path, bbox_inches="tight")
    plt.close(fig)


def plot_figure24(
    group_returns: pd.DataFrame,
    output_path: Path,
    *,
    title: str = "图表24: CSP因子分组收益",
) -> None:
    plt.rcParams["font.sans-serif"] = [
        "Arial Unicode MS",
        "PingFang SC",
        "Heiti SC",
        "SimHei",
        "DejaVu Sans",
    ]
    plt.rcParams["axes.unicode_minus"] = False

    fig, ax = plt.subplots(figsize=(8.8, 5.9), dpi=180)
    ax.bar(
        group_returns["group"],
        group_returns["annualized_excess_return"],
        color="#0070C0",
        width=0.48,
    )
    ax.set_ylim(-0.12, 0.09)
    ax.yaxis.set_major_formatter(lambda x, _: f"{x * 100:.1f}%")
    _style_report_axis(ax)
    ax.set_title(title, loc="left", color=REPORT_BLUE, fontsize=16, fontstyle="italic")
    fig.tight_layout(rect=(0, 0.05, 1, 0.98))
    output_path.parent.mkdir(parents=True, exist_ok=True)
    fig.savefig(output_path, bbox_inches="tight")
    plt.close(fig)


def plot_combined(
    ic_frame: pd.DataFrame,
    cumulative: pd.DataFrame,
    group_returns: pd.DataFrame,
    output_path: Path,
) -> None:
    plt.rcParams["font.sans-serif"] = [
        "Arial Unicode MS",
        "PingFang SC",
        "Heiti SC",
        "SimHei",
        "DejaVu Sans",
    ]
    plt.rcParams["axes.unicode_minus"] = False

    fig = plt.figure(figsize=(19.2, 7.0), dpi=180)
    gs = fig.add_gridspec(1, 2, width_ratios=[1.05, 1.0], wspace=0.18)

    ax = fig.add_subplot(gs[0, 0])
    ax.bar(ic_frame.index, ic_frame["ic"], width=18, color=BAR_BLUE, label="IC")
    ax.set_ylim(-0.15, 0.25)
    ax.yaxis.set_major_formatter(lambda x, _: f"{x * 100:.0f}%")
    _format_date_axis(ax, ic_frame.index)
    _style_report_axis(ax)

    ax2 = ax.twinx()
    ax2.plot(cumulative.index, cumulative["long_short_cumulative"], color=YELLOW, linewidth=2.2, label="多空累计(右轴)")
    ax2.plot(cumulative.index, cumulative["long_cumulative"], color=GREY, linewidth=2.2, label="多头累计(右轴)")
    ax2.set_ylim(-0.2, 1.85)
    ax2.tick_params(axis="y", colors="#555555", labelsize=10)
    ax2.spines["top"].set_visible(False)
    ax2.spines["left"].set_visible(False)
    ax2.spines["right"].set_visible(False)
    handles1, labels1 = ax.get_legend_handles_labels()
    handles2, labels2 = ax2.get_legend_handles_labels()
    ax.legend(
        handles1 + handles2,
        labels1 + labels2,
        loc="lower center",
        bbox_to_anchor=(0.53, -0.20),
        ncol=3,
        frameon=False,
        fontsize=10,
    )
    ax.set_title("图表23: CSP因子IC和多空净值", loc="left", color=REPORT_BLUE, fontsize=16, fontstyle="italic")

    axg = fig.add_subplot(gs[0, 1])
    axg.bar(group_returns["group"], group_returns["annualized_excess_return"], color="#0070C0", width=0.48)
    axg.set_ylim(-0.12, 0.09)
    axg.yaxis.set_major_formatter(lambda x, _: f"{x * 100:.1f}%")
    _style_report_axis(axg)
    axg.set_title("图表24: CSP因子分组收益", loc="left", color=REPORT_BLUE, fontsize=16, fontstyle="italic")

    fig.tight_layout(rect=(0, 0.06, 1, 0.98))
    output_path.parent.mkdir(parents=True, exist_ok=True)
    fig.savefig(output_path, bbox_inches="tight")
    plt.close(fig)


def main() -> int:
    parser = argparse.ArgumentParser(description="Plot BASIC_CSP_WEEKLY in original report style")
    parser.add_argument("--factor-dir", default=str(DEFAULT_FACTOR_DIR))
    parser.add_argument("--output-dir", default="")
    args = parser.parse_args()

    factor_dir = Path(args.factor_dir).resolve()
    output_dir = Path(args.output_dir).resolve() if args.output_dir else factor_dir / "charts" / "original_style"

    ic_frame, cumulative = _load_series(factor_dir)
    group_returns = _load_group_returns(factor_dir)

    figure23 = output_dir / "figure23_basic_csp_ic_long_short_long_cumulative.png"
    figure24 = output_dir / "figure24_basic_csp_group_excess_returns.png"
    combined = output_dir / "figure23_24_basic_csp_original_style.png"
    series_csv = output_dir / "figure23_basic_csp_series.csv"
    groups_csv = output_dir / "figure24_basic_csp_group_returns.csv"

    plot_figure23(ic_frame, cumulative, figure23)
    plot_figure24(group_returns, figure24)
    plot_combined(ic_frame, cumulative, group_returns, combined)

    output_dir.mkdir(parents=True, exist_ok=True)
    ic_out = ic_frame.join(
        cumulative[["long_short_cumulative", "long_cumulative"]],
        how="outer",
    )
    ic_out.to_csv(series_csv, index_label="date")
    group_returns.to_csv(groups_csv, index=False)

    print(f"figure23={figure23}")
    print(f"figure24={figure24}")
    print(f"combined={combined}")
    print(f"series_csv={series_csv}")
    print(f"groups_csv={groups_csv}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
