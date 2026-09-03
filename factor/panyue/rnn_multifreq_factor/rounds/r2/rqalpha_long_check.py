"""Temporary strict RQAlpha long-only check for RNN_DAY_MULTI.

Purpose:
- Use the research factor score directly.
- Trade only on T+1 open/close after a signal date T.
- Buy the top 1 / n_groups names by score, equal weighted.
- Run through RQAlphaPlusRunner and the matrix data source instead of the
  research vectorized analysis path.

This script is intentionally kept under rounds/r2, not standard package code.
"""

from __future__ import annotations

import warnings

warnings.warn(
    "AQH matrix治理警告: 本 research 文件仍使用旧 matrix 入口或直接 matrix parquet 路径。"
    " 单独维护、调整或跑通前必须迁移到 quant_core.data.matrix.MatrixAdapter/MatrixBuilder "
    "或 /auto-data:matrix CLI。",
    RuntimeWarning,
    stacklevel=2,
)
# TODO(matrix-governance): 旧入口仅作历史 research 兼容；维护时必须迁移到 quant_core.data.matrix。

import argparse
import json
from pathlib import Path
from typing import Any

import matplotlib

matplotlib.use("Agg")

import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
from rqalpha.apis import order_target_percent, update_universe

from quant_core.data.adapter import MatrixAdapter
from quant_core.data.rqalpha_bridge import (
    BacktestConstraints,
    DividendConfig,
    PriceLimitConfig,
    STConfig,
    SplitConfig,
    SuspensionConfig,
)
from quant_core.strategy import RQAlphaPlusRunner, StrategyBase


DEFAULT_SCORE = (
    "factor/research/panyue/rnn_multifreq_factor/rounds/r2/"
    "factors/RNN_DAY_MULTI/score.parquet"
)
DEFAULT_EXISTING_NAV = (
    "factor/research/panyue/rnn_multifreq_factor/rounds/r2/"
    "factors/RNN_DAY_MULTI/low_frequency_nav_10d.parquet"
)
DEFAULT_OUTPUT_DIR = (
    "factor/research/panyue/rnn_multifreq_factor/rounds/r2/rqalpha_long_check"
)

STOCK_FIELDS = {
    "open": "ricequant_cn_eq_stock_quote_1d_open",
    "high": "ricequant_cn_eq_stock_quote_1d_high",
    "low": "ricequant_cn_eq_stock_quote_1d_low",
    "close": "ricequant_cn_eq_stock_quote_1d_close",
    "volume": "ricequant_cn_eq_stock_quote_1d_volume",
    "total_turnover": "ricequant_cn_eq_stock_quote_1d_total_turnover",
    "prev_close": "ricequant_cn_eq_stock_quote_1d_prev_close",
    "adj_factor": "ricequant_cn_eq_stock_quote_1d_adj_factor",
}

LISTED_DATE_MAPPING = {
    "matrix_name": "ricequant_cn_cs_basicinfo_listed_date",
    "encoding": "iso",
}


class FactorTopGroupLongOnly(StrategyBase):
    strategy_code = "RNN_DAY_MULTI_RQALPHA_LONG_CHECK"
    strategy_name = "RNN_DAY_MULTI strict RQAlpha long check"
    author = "panyue"
    version = "0.1.0"
    category = "validation"
    market = "CN_STOCK"
    frequency = "1d"
    description = "Top group long-only RQAlpha validation using T signal and T+1 execution."
    origin = "research_validation"

    def __init__(
        self,
        *,
        score_path: Path,
        n_groups: int,
        target_gross: float,
        matrix_root: str,
        execution_price: str,
        execution_schedule: str,
    ) -> None:
        self.score_path = score_path
        self.n_groups = n_groups
        self.target_gross = target_gross
        self.matrix_root = matrix_root
        self.execution_price = execution_price
        self.execution_schedule = execution_schedule
        self.score: pd.DataFrame = pd.DataFrame()
        self.entry_price: pd.DataFrame = pd.DataFrame()
        self.close_price: pd.DataFrame = pd.DataFrame()
        self.entry_to_signal: dict[pd.Timestamp, pd.Timestamp] = {}
        self.signal_to_entry: dict[pd.Timestamp, pd.Timestamp] = {}
        self.pending_buys: dict[pd.Timestamp, dict[str, Any]] = {}
        self.rebalance_records: list[dict[str, Any]] = []

    def prepare(self, context: dict) -> None:
        score = pd.read_parquet(self.score_path)
        score.index = pd.to_datetime(score.index)
        score = score.sort_index()
        score = score.loc[~score.index.duplicated(keep="last")]
        score = score.replace([np.inf, -np.inf], np.nan)
        self.score = score

        adapter = MatrixAdapter(self.matrix_root)
        close = adapter.get_matrix(STOCK_FIELDS["close"], warn_stale=False)
        close.index = pd.to_datetime(close.index)
        calendar = pd.DatetimeIndex(close.dropna(how="all").index).sort_values()
        if calendar.empty:
            raise RuntimeError("empty trading calendar from close matrix")

        entry_to_signal: dict[pd.Timestamp, pd.Timestamp] = {}
        for signal_date in score.index:
            pos = calendar.searchsorted(signal_date, side="right")
            if pos < len(calendar):
                entry = pd.Timestamp(calendar[pos]).normalize()
                entry_to_signal[entry] = pd.Timestamp(signal_date).normalize()
        if not entry_to_signal:
            raise RuntimeError("no entry dates can be mapped from factor dates")
        price_field = STOCK_FIELDS["open"] if self.execution_price == "open" else STOCK_FIELDS["close"]
        price = adapter.get_matrix(price_field, warn_stale=False)
        price.index = pd.to_datetime(price.index)
        self.entry_price = price.sort_index().reindex(columns=score.columns)
        self.close_price = close.sort_index().reindex(columns=score.columns)
        self.entry_to_signal = entry_to_signal
        self.signal_to_entry = {v: k for k, v in entry_to_signal.items()}

    def init(self, context) -> None:
        context.last_entry_date = None
        context.last_signal_sell_date = None

    def open_auction(self, context, bar_dict) -> None:
        if self.execution_schedule == "close_sell_open_buy":
            self._buy_pending_at_open(context)
            return
        if self.execution_price != "open":
            return
        self._maybe_rebalance(context)

    def handle_bar(self, context, bar_dict) -> None:
        if self.execution_schedule == "close_sell_open_buy":
            self._sell_at_signal_close(context)
            return
        if self.execution_price != "close":
            return
        self._maybe_rebalance(context)

    def _maybe_rebalance(self, context) -> None:
        entry_date = pd.Timestamp(context.now).normalize()
        signal_date = self.entry_to_signal.get(entry_date)
        if signal_date is None or context.last_entry_date == entry_date:
            return
        context.last_entry_date = entry_date
        self._rebalance(context, signal_date, entry_date)

    def _select_for_entry(self, signal_date: pd.Timestamp, entry_date: pd.Timestamp) -> dict[str, Any]:
        row = self.score.loc[signal_date].dropna()
        score_valid_count = int(len(row))
        if score_valid_count == 0:
            return {
                "selected": [],
                "score_valid_count": 0,
                "entry_price_valid_count": 0,
                "raw_top_count": 0,
                "dropped_untradable": 0,
                "note": "empty factor row",
            }

        entry_prices_all = None
        if entry_date in self.entry_price.index:
            entry_prices_all = self.entry_price.loc[entry_date]
            entry_prices = entry_prices_all.reindex(row.index)
            row = row[entry_prices.notna()]
        else:
            row = row.iloc[0:0]
        entry_price_valid_count = int(len(row))
        if entry_price_valid_count == 0:
            return {
                "selected": [],
                "score_valid_count": score_valid_count,
                "entry_price_valid_count": 0,
                "raw_top_count": 0,
                "dropped_untradable": 0,
                "note": "no entry-date prices for scored names",
            }

        top_n = max(1, int(np.ceil(entry_price_valid_count / self.n_groups)))
        raw_selected = row.sort_values(ascending=False).head(top_n).index.tolist()
        selected = self.filter_tradable(raw_selected)
        return {
            "selected": selected,
            "score_valid_count": score_valid_count,
            "entry_price_valid_count": entry_price_valid_count,
            "raw_top_count": len(raw_selected),
            "dropped_untradable": len(raw_selected) - len(selected),
            "note": "",
        }

    def _rebalance(self, context, signal_date: pd.Timestamp, entry_date: pd.Timestamp) -> None:
        selection = self._select_for_entry(signal_date, entry_date)
        selected = selection["selected"]
        if not selected:
            self.rebalance_records.append(
                {
                    "entry_date": entry_date.strftime("%Y-%m-%d"),
                    "signal_date": signal_date.strftime("%Y-%m-%d"),
                    "score_valid_count": selection["score_valid_count"],
                    "entry_price_valid_count": selection["entry_price_valid_count"],
                    "raw_top_count": selection["raw_top_count"],
                    "selected_count": 0,
                    "note": selection["note"],
                    "execution_schedule": self.execution_schedule,
                }
            )
            return

        # Subscribe selected names for current/future bars; order API also uses
        # the matrix data source, but update_universe keeps RQAlpha state explicit.
        if selected:
            update_universe(selected)

        target = set(selected)
        current = set(context.portfolio.positions.keys())
        if target or current:
            update_universe(sorted(target | current))
        for obid in sorted(current - target):
            if entry_prices_all is not None and pd.isna(entry_prices_all.get(obid, np.nan)):
                continue
            order_target_percent(obid, 0.0)

        if selected:
            weight = self.target_gross / len(selected)
            for obid in selected:
                order_target_percent(obid, weight)

        self.rebalance_records.append(
            {
                "entry_date": entry_date.strftime("%Y-%m-%d"),
                "signal_date": signal_date.strftime("%Y-%m-%d"),
                "score_valid_count": selection["score_valid_count"],
                "entry_price_valid_count": selection["entry_price_valid_count"],
                "raw_top_count": selection["raw_top_count"],
                "selected_count": len(selected),
                "dropped_untradable": selection["dropped_untradable"],
                "target_gross": self.target_gross,
                "execution_price": self.execution_price,
                "execution_schedule": self.execution_schedule,
            }
        )

    def _sell_at_signal_close(self, context) -> None:
        signal_date = pd.Timestamp(context.now).normalize()
        entry_date = self.signal_to_entry.get(signal_date)
        if entry_date is None or context.last_signal_sell_date == signal_date:
            return
        context.last_signal_sell_date = signal_date
        selection = self._select_for_entry(signal_date, entry_date)
        self.pending_buys[entry_date] = {
            "signal_date": signal_date,
            "selection": selection,
        }

        current = set(context.portfolio.positions.keys())
        sellable = []
        skipped = []
        if signal_date in self.close_price.index:
            close_row = self.close_price.loc[signal_date]
            for obid in sorted(current):
                if pd.isna(close_row.get(obid, np.nan)):
                    skipped.append(obid)
                else:
                    sellable.append(obid)
        else:
            skipped = sorted(current)
        if sellable:
            update_universe(sellable)
            for obid in sellable:
                order_target_percent(obid, 0.0)
        self.rebalance_records.append(
            {
                "entry_date": entry_date.strftime("%Y-%m-%d"),
                "signal_date": signal_date.strftime("%Y-%m-%d"),
                "event": "sell_close",
                "score_valid_count": selection["score_valid_count"],
                "entry_price_valid_count": selection["entry_price_valid_count"],
                "raw_top_count": selection["raw_top_count"],
                "selected_count": len(selection["selected"]),
                "sellable_old_count": len(sellable),
                "skipped_old_no_close_count": len(skipped),
                "target_gross": 0.0,
                "execution_price": "close",
                "execution_schedule": self.execution_schedule,
            }
        )

    def _buy_pending_at_open(self, context) -> None:
        entry_date = pd.Timestamp(context.now).normalize()
        pending = self.pending_buys.pop(entry_date, None)
        if pending is None or context.last_entry_date == entry_date:
            return
        context.last_entry_date = entry_date
        signal_date = pending["signal_date"]
        selection = pending["selection"]
        selected = selection["selected"]
        if not selected:
            self.rebalance_records.append(
                {
                    "entry_date": entry_date.strftime("%Y-%m-%d"),
                    "signal_date": signal_date.strftime("%Y-%m-%d"),
                    "event": "buy_open",
                    "score_valid_count": selection["score_valid_count"],
                    "entry_price_valid_count": selection["entry_price_valid_count"],
                    "raw_top_count": selection["raw_top_count"],
                    "selected_count": 0,
                    "note": selection["note"],
                    "execution_price": "open",
                    "execution_schedule": self.execution_schedule,
                }
            )
            return

        current = set(context.portfolio.positions.keys())
        target = set(selected)
        if entry_date in self.entry_price.index:
            open_row = self.entry_price.loc[entry_date]
        else:
            open_row = pd.Series(dtype=float)
        fallback_sells = []
        for obid in sorted(current - target):
            if pd.isna(open_row.get(obid, np.nan)):
                continue
            fallback_sells.append(obid)
        if fallback_sells:
            update_universe(fallback_sells)
            for obid in fallback_sells:
                order_target_percent(obid, 0.0)

        update_universe(sorted(target | set(fallback_sells)))
        weight = self.target_gross / len(selected)
        for obid in selected:
            order_target_percent(obid, weight)

        self.rebalance_records.append(
            {
                "entry_date": entry_date.strftime("%Y-%m-%d"),
                "signal_date": signal_date.strftime("%Y-%m-%d"),
                "event": "buy_open",
                "score_valid_count": selection["score_valid_count"],
                "entry_price_valid_count": selection["entry_price_valid_count"],
                "raw_top_count": selection["raw_top_count"],
                "selected_count": len(selected),
                "fallback_open_sells": len(fallback_sells),
                "target_gross": self.target_gross,
                "execution_price": "open",
                "execution_schedule": self.execution_schedule,
            }
        )


def _nav_stats(nav: pd.Series) -> dict[str, float | None]:
    nav = nav.dropna().astype(float)
    if nav.empty:
        return {
            "start_nav": None,
            "end_nav": None,
            "total_return": None,
            "annual_return": None,
            "max_drawdown": None,
        }
    ret = nav.pct_change().dropna()
    years = max((nav.index[-1] - nav.index[0]).days / 365.25, 1e-9)
    peak = nav.cummax()
    drawdown = nav / peak - 1.0
    return {
        "start_nav": float(nav.iloc[0]),
        "end_nav": float(nav.iloc[-1]),
        "total_return": float(nav.iloc[-1] / nav.iloc[0] - 1.0),
        "annual_return": float((nav.iloc[-1] / nav.iloc[0]) ** (1.0 / years) - 1.0),
        "max_drawdown": float(drawdown.min()),
        "daily_vol": float(ret.std() * np.sqrt(252)) if len(ret) else None,
        "sharpe_0rf": float(ret.mean() / ret.std() * np.sqrt(252)) if len(ret) and ret.std() else None,
    }


def _plot_nav(nav: pd.Series, drawdown: pd.Series, out: Path) -> None:
    fig, axes = plt.subplots(
        2,
        1,
        figsize=(14, 7),
        sharex=True,
        gridspec_kw={"height_ratios": [3, 1]},
    )
    axes[0].plot(nav.index, nav.values, color="#0f5bd8", lw=1.6, label="RQAlpha long nav")
    axes[0].set_ylabel("NAV")
    axes[0].grid(alpha=0.25)
    axes[0].legend(loc="upper left")
    axes[1].fill_between(drawdown.index, drawdown.values, 0.0, color="#d94b45", alpha=0.25)
    axes[1].plot(drawdown.index, drawdown.values, color="#d94b45", lw=1.1, label="drawdown")
    axes[1].set_ylabel("Drawdown")
    axes[1].grid(alpha=0.25)
    axes[1].legend(loc="lower left")
    fig.suptitle("RNN_DAY_MULTI RQAlpha strict long-only daily NAV")
    fig.tight_layout()
    fig.savefig(out, dpi=160)
    plt.close(fig)


def _plot_compare(rq_nav: pd.Series, existing_nav_path: Path, out: Path) -> dict[str, Any]:
    if not existing_nav_path.exists():
        return {"existing_nav_found": False}
    existing = pd.read_parquet(existing_nav_path)
    existing.index = pd.to_datetime(existing.index)
    if "long_nav" not in existing.columns:
        return {"existing_nav_found": True, "existing_long_nav_found": False}

    base = existing["long_nav"].astype(float).dropna()
    base = base / base.iloc[0]
    rq_reb = rq_nav.reindex(base.index, method="ffill").dropna()
    common = base.index.intersection(rq_reb.index)
    stats: dict[str, Any] = {
        "existing_nav_found": True,
        "existing_long_nav_found": True,
        "common_points": int(len(common)),
    }
    if len(common):
        aligned = pd.DataFrame(
            {
                "rqalpha_nav_rebased": rq_reb.loc[common] / rq_reb.loc[common].iloc[0],
                "analysis_long_nav_rebased": base.loc[common],
            }
        )
        stats["rqalpha_end_rebased_on_analysis_dates"] = float(aligned.iloc[-1, 0])
        stats["analysis_end_rebased"] = float(aligned.iloc[-1, 1])
        stats["end_ratio_analysis_over_rqalpha"] = float(aligned.iloc[-1, 1] / aligned.iloc[-1, 0])

        fig, ax = plt.subplots(figsize=(14, 5.5))
        ax.plot(aligned.index, aligned["rqalpha_nav_rebased"], label="RQAlpha daily long (rebased)")
        ax.plot(aligned.index, aligned["analysis_long_nav_rebased"], label="analysis low_frequency long (rebased)")
        ax.set_ylabel("Rebased NAV")
        ax.grid(alpha=0.25)
        ax.legend(loc="upper left")
        fig.suptitle("RNN_DAY_MULTI long NAV comparison on rebalance dates")
        fig.tight_layout()
        fig.savefig(out, dpi=160)
        plt.close(fig)
        aligned.to_parquet(out.with_suffix(".parquet"))
    return stats


def _write_report(out_dir: Path, summary: dict[str, Any]) -> None:
    lines = [
        "# RNN_DAY_MULTI RQAlpha Long-Only Check",
        "",
        "## Protocol",
        "- Signal: RNN_DAY_MULTI score.parquet.",
        "- Ranking: descending score, top 1 / n_groups long-only.",
        f"- Execution: signal date T maps to the next trading day; execution_price={summary.get('execution_price')}.",
        "- Weighting: equal weight with a cash buffer target_gross.",
        "- Engine: quant_core.strategy.RQAlphaPlusRunner with matrix data source.",
        f"- Constraints: {summary.get('constraint_mode')}.",
        "",
        "## Summary",
    ]
    for key, value in summary.items():
        lines.append(f"- {key}: {value}")
    lines.append("")
    (out_dir / "REPORT.md").write_text("\n".join(lines), encoding="utf-8")


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--score", default=DEFAULT_SCORE)
    parser.add_argument("--existing-nav", default=DEFAULT_EXISTING_NAV)
    parser.add_argument("--output-dir", default=DEFAULT_OUTPUT_DIR)
    parser.add_argument("--matrix-root", default=".data/matrix")
    parser.add_argument("--n-groups", type=int, default=20)
    parser.add_argument("--target-gross", type=float, default=0.98)
    parser.add_argument("--initial-cash", type=float, default=100_000_000.0)
    parser.add_argument(
        "--execution-price",
        choices=["close", "open"],
        default="close",
        help="close = T+1 close handle_bar; open = T+1 open_auction open price",
    )
    parser.add_argument(
        "--execution-schedule",
        choices=["same_bar_rebalance", "close_sell_open_buy"],
        default="same_bar_rebalance",
        help="same_bar_rebalance trades sells/buys together; close_sell_open_buy sells at T close then buys at T+1 open",
    )
    parser.add_argument(
        "--constraint-mode",
        choices=["strict", "timing_only"],
        default="strict",
        help=(
            "strict = realistic trading constraints; timing_only = RQAlpha "
            "event timing/costless fills, useful for checking vectorized NAV logic"
        ),
    )
    args = parser.parse_args()

    score_path = Path(args.score)
    out_dir = Path(args.output_dir)
    out_dir.mkdir(parents=True, exist_ok=True)

    strategy = FactorTopGroupLongOnly(
        score_path=score_path,
        n_groups=args.n_groups,
        target_gross=args.target_gross,
        matrix_root=args.matrix_root,
        execution_price=args.execution_price,
        execution_schedule=args.execution_schedule,
    )
    strategy.prepare({"matrix_root": args.matrix_root})

    if args.constraint_mode == "strict":
        constraints = BacktestConstraints(
            price_limit=PriceLimitConfig(mode="derived"),
            suspension=SuspensionConfig(
                mode="matrix",
                field="ricequant_cn_eq_stock_quote_1d_suspended",
            ),
            st=STConfig(mode="matrix", field="ricequant_cn_cs_st"),
            dividend=DividendConfig(
                mode="matrix",
                matrix_name="ricequant_cn_eq_stock_dividend_event",
            ),
            split=SplitConfig(
                mode="matrix",
                matrix_name="ricequant_cn_eq_stock_split_event",
            ),
            volume_limit_pct=0.05,
            slippage_bps=2.0,
        )
        commission_multiplier = 1.0
        tax_multiplier = 1.0
    else:
        constraints = BacktestConstraints.optimistic()
        commission_multiplier = 0.0
        tax_multiplier = 0.0

    start_date = min(strategy.entry_to_signal.keys())
    # End at the last factor date + one holding interval if available. RQAlpha
    # data source clips to its trading calendar if the matrix has no later bars.
    end_date = max(strategy.entry_to_signal.keys()) + pd.Timedelta(days=21)
    universe = strategy.score.columns.tolist()

    runner = RQAlphaPlusRunner()
    result = runner.run(
        strategy,
        start_date=start_date,
        end_date=end_date,
        initial_cash=args.initial_cash,
        benchmark=None,
        universe=universe,
        matching_type="current_bar",
        stock_fields=STOCK_FIELDS,
        listed_date_mapping=LISTED_DATE_MAPPING,
        constraints=constraints,
        commission_multiplier=commission_multiplier,
        tax_multiplier=tax_multiplier,
        log_level="error",
        validate_cash=True,
        report_save_path=str(out_dir / "rqalpha_report"),
        output_file=str(out_dir / "rqalpha_result.pkl"),
    )

    nav = result.nav.nav.dropna().astype(float)
    drawdown = nav / nav.cummax() - 1.0
    portfolio = result.portfolio.copy()
    trades = result.trades.copy()
    positions = result.positions.copy()
    records = pd.DataFrame(strategy.rebalance_records)

    nav_frame = pd.DataFrame({"nav": nav, "drawdown": drawdown})
    nav_frame.to_parquet(out_dir / "rqalpha_long_nav.parquet")
    portfolio.to_parquet(out_dir / "rqalpha_portfolio.parquet")
    trades.to_parquet(out_dir / "rqalpha_trades.parquet")
    positions.to_parquet(out_dir / "rqalpha_positions.parquet")
    records.to_parquet(out_dir / "rebalance_records.parquet")

    _plot_nav(nav, drawdown, out_dir / "rqalpha_long_nav.png")
    compare_stats = _plot_compare(
        nav,
        Path(args.existing_nav),
        out_dir / "rqalpha_vs_analysis_nav.png",
    )

    summary: dict[str, Any] = {
        "score_path": str(score_path),
        "start_date": str(pd.Timestamp(start_date).date()),
        "end_date": str(pd.Timestamp(end_date).date()),
        "n_groups": args.n_groups,
        "target_gross": args.target_gross,
        "constraint_mode": args.constraint_mode,
        "execution_price": args.execution_price,
        "execution_schedule": args.execution_schedule,
        "rebalance_count": int(len(records)),
        "trade_count": int(len(trades)),
        "portfolio_rows": int(len(portfolio)),
        "rqalpha_summary": result.summary,
        "nav_stats": _nav_stats(nav),
        "compare_to_existing_analysis": compare_stats,
    }
    (out_dir / "summary.json").write_text(
        json.dumps(summary, ensure_ascii=False, indent=2, default=str),
        encoding="utf-8",
    )
    _write_report(out_dir, summary)

    print(json.dumps(summary, ensure_ascii=False, indent=2, default=str))


if __name__ == "__main__":
    main()
