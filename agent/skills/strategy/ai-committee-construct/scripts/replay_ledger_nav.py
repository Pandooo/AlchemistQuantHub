#!/usr/bin/env python3
from __future__ import annotations

import argparse
import json
import math
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import pandas as pd


@dataclass(frozen=True)
class NavReplayResult:
    nav: pd.DataFrame
    metrics: dict[str, Any]


def _read_metadata_gate(path: str | Path) -> None:
    md_path = Path(path)
    if not md_path.exists():
        raise FileNotFoundError(f"matrix metadata md not found: {path}")
    md_path.read_text(encoding="utf-8")


def _read_json(path: str | Path) -> dict[str, Any]:
    return json.loads(Path(path).read_text(encoding="utf-8"))


def _write_json(path: str | Path, data: dict[str, Any]) -> None:
    out = Path(path)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(data, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")


def _newer_ledger_path(left: str | Path, right: str | Path) -> Path:
    left_path = Path(left)
    right_path = Path(right)
    left_key = (left_path.stat().st_mtime_ns, left_path.name)
    right_key = (right_path.stat().st_mtime_ns, right_path.name)
    return left_path if left_key >= right_key else right_path


def _normalise_weights(raw: dict[str, Any]) -> pd.Series:
    weights = pd.Series({str(k): float(v) for k, v in raw.items()}, dtype=float)
    weights = weights.replace([math.inf, -math.inf], 0.0).fillna(0.0).clip(lower=0.0)
    total = float(weights.sum())
    if total <= 0:
        return weights
    return weights / total


def load_ledger_records(ledger_dir: str | Path) -> list[dict[str, Any]]:
    latest_paths_by_date: dict[str, Path] = {}
    for path in sorted(Path(ledger_dir).glob("*.json")):
        record = _read_json(path)
        target_weights = (record.get("manager_decision") or {}).get("target_weights") or {}
        if not target_weights:
            continue
        rebalance_date = str(record.get("rebalance_date") or "")
        if not rebalance_date:
            continue
        previous = latest_paths_by_date.get(rebalance_date)
        latest_paths_by_date[rebalance_date] = path if previous is None else _newer_ledger_path(previous, path)

    records_by_date: dict[str, dict[str, Any]] = {}
    for rebalance_date, path in latest_paths_by_date.items():
        record = _read_json(path)
        record = dict(record)
        record["_ledger_path"] = str(path)
        records_by_date[rebalance_date] = record
    return [records_by_date[key] for key in sorted(records_by_date)]


def _records_in_range(records: list[dict[str, Any]], start_date: str, end_date: str) -> list[dict[str, Any]]:
    start = pd.Timestamp(start_date).normalize()
    end = pd.Timestamp(end_date).normalize()
    out: list[dict[str, Any]] = []
    for record in records:
        rebalance_date = pd.Timestamp(record["rebalance_date"]).normalize()
        if start <= rebalance_date <= end:
            out.append(record)
    return out


def ledger_weight_schedule(
    records: list[dict[str, Any]],
    *,
    trading_dates: pd.DatetimeIndex | None = None,
) -> tuple[dict[pd.Timestamp, pd.Series], dict[str, Any]]:
    schedule: dict[pd.Timestamp, pd.Series] = {}
    shifted = 0
    dropped = 0
    if trading_dates is not None:
        trading_dates = pd.DatetimeIndex(pd.to_datetime(trading_dates).normalize()).sort_values()
    for record in records:
        rebalance_date = pd.Timestamp(record["rebalance_date"]).normalize()
        effective_date = rebalance_date
        if trading_dates is not None and effective_date not in trading_dates:
            candidates = trading_dates[trading_dates >= effective_date]
            if candidates.empty:
                dropped += 1
                continue
            effective_date = pd.Timestamp(candidates[0]).normalize()
            shifted += 1
        target_weights = (record.get("manager_decision") or {}).get("target_weights") or {}
        weights = _normalise_weights(target_weights)
        if not weights.empty:
            schedule[effective_date] = weights
    return schedule, {
        "n_rebalances_shifted_to_trading_dates": shifted,
        "n_rebalances_dropped_after_price_end": dropped,
    }


def replay_nav_from_prices(
    *,
    close: pd.DataFrame,
    records: list[dict[str, Any]],
    start_date: str,
    end_date: str,
) -> NavReplayResult:
    if close.empty:
        raise ValueError("stock close panel is empty")
    close = close.copy()
    close.index = pd.to_datetime(close.index).normalize()
    close = close.sort_index()
    close = close.loc[(close.index >= pd.Timestamp(start_date)) & (close.index <= pd.Timestamp(end_date))]
    if close.empty:
        raise ValueError(f"stock close panel has no rows in {start_date} - {end_date}")

    records = _records_in_range(records, start_date, end_date)
    returns = close.pct_change(fill_method=None).replace([math.inf, -math.inf], pd.NA).fillna(0.0)
    schedule, schedule_meta = ledger_weight_schedule(records, trading_dates=returns.index)
    weights = pd.Series(dtype=float)
    nav = 1.0
    rows: list[dict[str, Any]] = []
    rebalance_count = 0
    missing_weight_symbols: set[str] = set()

    for trade_date, daily_returns in returns.iterrows():
        daily_returns = pd.to_numeric(daily_returns, errors="coerce").fillna(0.0)
        if weights.empty:
            portfolio_return = 0.0
        else:
            aligned_returns = daily_returns.reindex(weights.index).fillna(0.0)
            missing_weight_symbols.update(str(sym) for sym in weights.index.difference(daily_returns.index))
            portfolio_return = float((weights * aligned_returns).sum())
            nav *= 1.0 + portfolio_return
            denom = 1.0 + portfolio_return
            if denom > 0:
                weights = (weights * (1.0 + aligned_returns)) / denom
                weights = weights[weights.abs() > 1e-14]

        rebalanced = False
        if trade_date in schedule:
            weights = schedule[trade_date]
            rebalance_count += 1
            rebalanced = True

        rows.append(
            {
                "date": trade_date,
                "strategy_nav": nav,
                "strategy_return": portfolio_return,
                "is_rebalance": rebalanced,
                "n_holdings": int((weights > 0).sum()) if not weights.empty else 0,
            }
        )

    nav_frame = pd.DataFrame(rows).set_index("date")
    metrics = {
        "start_date": str(nav_frame.index.min().date()),
        "end_date": str(nav_frame.index.max().date()),
        "n_trading_days": int(len(nav_frame)),
        "n_ledger_records": int(len(records)),
        "n_rebalances_applied": int(rebalance_count),
        "first_rebalance_date": min((str(k.date()) for k in schedule), default=None),
        "last_rebalance_date": max((str(k.date()) for k in schedule), default=None),
        "missing_weight_symbol_count": int(len(missing_weight_symbols)),
        **schedule_meta,
    }
    metrics.update(_series_metrics(nav_frame["strategy_nav"], nav_frame["strategy_return"], prefix="strategy"))
    return NavReplayResult(nav=nav_frame, metrics=metrics)


def add_benchmark_nav(
    *,
    nav: pd.DataFrame,
    benchmark_close: pd.Series,
    benchmark_name: str,
) -> pd.DataFrame:
    out = nav.copy()
    benchmark_close = pd.to_numeric(benchmark_close, errors="coerce")
    benchmark_close.index = pd.to_datetime(benchmark_close.index).normalize()
    benchmark_close = benchmark_close.sort_index().reindex(out.index).ffill()
    benchmark_return = benchmark_close.pct_change(fill_method=None).fillna(0.0)
    out["benchmark_nav"] = (1.0 + benchmark_return).cumprod()
    out["benchmark_return"] = benchmark_return
    out["excess_nav"] = out["strategy_nav"] / out["benchmark_nav"]
    out["excess_return"] = out["strategy_return"] - out["benchmark_return"]
    out.attrs["benchmark_name"] = benchmark_name
    return out


def metrics_with_benchmark(nav: pd.DataFrame, base_metrics: dict[str, Any]) -> dict[str, Any]:
    metrics = dict(base_metrics)
    if "benchmark_nav" not in nav:
        return metrics
    metrics.update(_series_metrics(nav["benchmark_nav"], nav["benchmark_return"], prefix="benchmark"))
    metrics.update(_series_metrics(nav["excess_nav"], nav["excess_return"], prefix="excess"))
    active = pd.to_numeric(nav["excess_return"], errors="coerce").fillna(0.0)
    tracking_error = float(active.std(ddof=0) * math.sqrt(252))
    annual_excess = float(metrics["strategy_annual_return"] - metrics["benchmark_annual_return"])
    metrics.update(
        {
            "annual_excess_return_arithmetic": annual_excess,
            "tracking_error": tracking_error,
            "information_ratio": annual_excess / tracking_error if tracking_error > 0 else None,
            "final_benchmark_nav": float(nav["benchmark_nav"].iloc[-1]),
            "final_excess_nav": float(nav["excess_nav"].iloc[-1]),
        }
    )
    return metrics


def _series_metrics(nav: pd.Series, returns: pd.Series, *, prefix: str) -> dict[str, Any]:
    nav = pd.to_numeric(nav, errors="coerce").dropna()
    returns = pd.to_numeric(returns, errors="coerce").reindex(nav.index).fillna(0.0)
    if nav.empty:
        return {
            f"{prefix}_final_nav": None,
            f"{prefix}_total_return": None,
            f"{prefix}_annual_return": None,
            f"{prefix}_max_drawdown": None,
            f"{prefix}_annual_vol": None,
        }
    n_days = max(int(len(nav)), 1)
    final_nav = float(nav.iloc[-1])
    annual_return = final_nav ** (252.0 / n_days) - 1.0 if final_nav > 0 else None
    drawdown = nav / nav.cummax() - 1.0
    return {
        f"{prefix}_final_nav": final_nav,
        f"{prefix}_total_return": final_nav - 1.0,
        f"{prefix}_annual_return": annual_return,
        f"{prefix}_max_drawdown": float(drawdown.min()),
        f"{prefix}_annual_vol": float(returns.std(ddof=0) * math.sqrt(252)),
    }


def _load_stock_close(
    *,
    matrix_name: str,
    metadata_md: str,
    start_date: str,
    end_date: str,
    symbols: list[str],
) -> pd.DataFrame:
    _read_metadata_gate(metadata_md)
    from quant_core.data.adapter import MatrixAdapter

    return MatrixAdapter(auto_update=False).load_panel(
        matrix_name,
        start=start_date,
        end=end_date,
        universe=symbols,
    )


def _load_benchmark_close(
    *,
    matrix_name: str,
    metadata_md: str,
    start_date: str,
    end_date: str,
    benchmark_symbol: str,
) -> pd.Series:
    _read_metadata_gate(metadata_md)
    from quant_core.data.adapter import MatrixAdapter

    panel = MatrixAdapter(auto_update=False).load_panel(
        matrix_name,
        start=start_date,
        end=end_date,
        universe=[benchmark_symbol],
    )
    if benchmark_symbol not in panel.columns:
        raise KeyError(f"benchmark symbol not found in {matrix_name}: {benchmark_symbol}")
    return panel[benchmark_symbol]


def main() -> int:
    parser = argparse.ArgumentParser(description="Replay AI committee decision ledger into deterministic NAV")
    parser.add_argument("--ledger-dir", required=True)
    parser.add_argument("--start-date", required=True)
    parser.add_argument("--end-date", required=True)
    parser.add_argument("--stock-close-matrix", default="ricequant_cn_eq_stock_quote_1d_close")
    parser.add_argument("--stock-close-metadata-md", default=".data/matrix/ricequant_cn_eq_stock_quote_1d_close.md")
    parser.add_argument("--benchmark-close-matrix", default="ricequant_cn_eq_index_quote_1d_close")
    parser.add_argument("--benchmark-close-metadata-md", default=".data/matrix/ricequant_cn_eq_index_quote_1d_close.md")
    parser.add_argument("--benchmark-symbol", default="000906.XSHG")
    parser.add_argument("--output-csv", required=True)
    parser.add_argument("--output-json", required=True)
    args = parser.parse_args()

    records = load_ledger_records(args.ledger_dir)
    if not records:
        raise ValueError(f"no replayable ledger records with target_weights in {args.ledger_dir}")
    records = _records_in_range(records, args.start_date, args.end_date)
    if not records:
        raise ValueError(
            f"no replayable ledger records with target_weights in {args.ledger_dir} "
            f"for {args.start_date} - {args.end_date}"
        )
    symbols = sorted(
        {
            str(symbol)
            for record in records
            for symbol in ((record.get("manager_decision") or {}).get("target_weights") or {}).keys()
        }
    )
    close = _load_stock_close(
        matrix_name=args.stock_close_matrix,
        metadata_md=args.stock_close_metadata_md,
        start_date=args.start_date,
        end_date=args.end_date,
        symbols=symbols,
    )
    result = replay_nav_from_prices(
        close=close,
        records=records,
        start_date=args.start_date,
        end_date=args.end_date,
    )
    benchmark = _load_benchmark_close(
        matrix_name=args.benchmark_close_matrix,
        metadata_md=args.benchmark_close_metadata_md,
        start_date=args.start_date,
        end_date=args.end_date,
        benchmark_symbol=args.benchmark_symbol,
    )
    nav = add_benchmark_nav(
        nav=result.nav,
        benchmark_close=benchmark,
        benchmark_name=args.benchmark_symbol,
    )
    metrics = metrics_with_benchmark(nav, result.metrics)
    metrics.update(
        {
            "ledger_dir": str(args.ledger_dir),
            "stock_close_matrix": args.stock_close_matrix,
            "benchmark_close_matrix": args.benchmark_close_matrix,
            "benchmark_symbol": args.benchmark_symbol,
            "nav_policy": "close_to_close_replay__rebalance_at_close_effective_next_bar",
        }
    )

    out_csv = Path(args.output_csv)
    out_csv.parent.mkdir(parents=True, exist_ok=True)
    nav.to_csv(out_csv, index_label="date")
    _write_json(args.output_json, metrics)
    print(json.dumps({"nav_csv": str(out_csv), "metrics_json": str(args.output_json), **metrics}, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
