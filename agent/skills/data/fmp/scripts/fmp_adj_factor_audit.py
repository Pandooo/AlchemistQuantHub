#!/usr/bin/env python3
"""Audit FMP adjusted/nominal OHLCV against the local split factors."""

from __future__ import annotations

import argparse
import json
from dataclasses import dataclass

import numpy as np
import pandas as pd

from quant_core.matrix import MatrixAdapter


@dataclass(frozen=True)
class PairSpec:
    label: str
    adjusted: str
    nominal: str
    factor: str


EVENT_PAIR_SPECS = (
    PairSpec(
        label="price",
        adjusted="fmp_us_acs_eod_1d_close",
        nominal="fmp_us_acs_eod_nominal_1d_close",
        factor="fmp_us_acs_eod_1d_adj_factor",
    ),
    PairSpec(
        label="volume",
        adjusted="fmp_us_acs_eod_1d_volume",
        nominal="fmp_us_acs_eod_nominal_1d_volume",
        factor="fmp_us_acs_eod_1d_volume_adj_factor",
    ),
)

PRICE_IMPLIED_PAIR_SPECS = (
    PairSpec(
        label="price",
        adjusted="fmp_us_acs_eod_1d_close",
        nominal="fmp_us_acs_eod_nominal_1d_close",
        factor="fmp_us_acs_eod_1d_adj_factor_price_implied",
    ),
    PairSpec(
        label="volume",
        adjusted="fmp_us_acs_eod_1d_volume",
        nominal="fmp_us_acs_eod_nominal_1d_volume",
        factor="fmp_us_acs_eod_1d_volume_adj_factor_price_implied",
    ),
)


def _finite_positive(frame: pd.DataFrame) -> pd.DataFrame:
    if all(pd.api.types.is_numeric_dtype(dtype) for dtype in frame.dtypes):
        numeric = frame
    else:
        numeric = frame.apply(pd.to_numeric, errors="coerce")
    return numeric.where(np.isfinite(numeric) & numeric.gt(0))


def _summarize(
    errors: list[np.ndarray],
    event_errors: list[np.ndarray],
    symbol_max: pd.Series,
    observations: int,
) -> dict[str, object]:
    values = np.concatenate(errors) if errors else np.array([], dtype="float64")
    events = np.concatenate(event_errors) if event_errors else np.array([], dtype="float64")
    if values.size == 0:
        raise RuntimeError("no finite adjusted/nominal observations were comparable")
    thresholds = (1e-6, 1e-4, 1e-3, 1e-2)
    ranked = symbol_max.sort_values(ascending=False).head(20)
    return {
        "observations": int(observations),
        "finite_log_errors": int(values.size),
        "symbols": int(symbol_max.notna().sum()),
        "median_abs_log_error": float(np.quantile(values, 0.5)),
        "p99_abs_log_error": float(np.quantile(values, 0.99)),
        "p999_abs_log_error": float(np.quantile(values, 0.999)),
        "max_abs_log_error": float(values.max()),
        "within_tolerance_pct": {
            f"{threshold:.0e}": float(np.mean(values <= threshold) * 100.0)
            for threshold in thresholds
        },
        "factor_change_cells": int(events.size),
        "factor_change_median_abs_log_error": (
            float(np.quantile(events, 0.5)) if events.size else None
        ),
        "factor_change_p99_abs_log_error": (
            float(np.quantile(events, 0.99)) if events.size else None
        ),
        "factor_change_max_abs_log_error": float(events.max()) if events.size else None,
        "largest_symbol_errors": {
            str(symbol): float(value) for symbol, value in ranked.items()
        },
    }


def audit_pair(
    adapter: MatrixAdapter,
    spec: PairSpec,
    *,
    start_year: int,
    end_year: int,
) -> dict[str, object]:
    factor_full = _finite_positive(
        adapter.get_matrix(
            spec.factor,
            start=f"{start_year}-01-01",
            end=f"{end_year}-12-31",
            warn_stale=False,
        )
    )
    anchors = factor_full.ffill().iloc[-1]
    errors: list[np.ndarray] = []
    event_errors: list[np.ndarray] = []
    symbol_max = pd.Series(dtype="float64")
    observations = 0

    for year in range(start_year, end_year + 1):
        start = f"{year}-01-01"
        end = f"{year}-12-31"
        adjusted = _finite_positive(
            adapter.get_matrix(spec.adjusted, start=start, end=end, warn_stale=False)
        )
        nominal = _finite_positive(
            adapter.get_matrix(spec.nominal, start=start, end=end, warn_stale=False)
        )
        factor = factor_full.loc[
            (factor_full.index >= pd.Timestamp(start))
            & (factor_full.index <= pd.Timestamp(end))
        ]
        index = adjusted.index.intersection(nominal.index).intersection(factor.index)
        columns = adjusted.columns.intersection(nominal.columns).intersection(factor.columns)
        if index.empty or columns.empty:
            continue
        adjusted = adjusted.loc[index, columns]
        nominal = nominal.loc[index, columns]
        factor = factor.loc[index, columns]
        expected = factor.divide(anchors.reindex(columns), axis="columns")
        observed = adjusted.divide(nominal)
        log_error = np.log(observed.divide(expected)).abs()
        log_error = log_error.where(np.isfinite(log_error))
        values = log_error.to_numpy(dtype="float64", na_value=np.nan)
        finite = values[np.isfinite(values)]
        if finite.size:
            errors.append(finite)
            observations += int(finite.size)
        current_symbol_max = log_error.max(axis=0, skipna=True)
        symbol_max = pd.concat([symbol_max, current_symbol_max], axis=1).max(axis=1)

        previous = factor.shift(1)
        changed = factor.ne(previous) & factor.notna() & previous.notna()
        changed_values = log_error.where(changed).to_numpy(dtype="float64", na_value=np.nan)
        changed_finite = changed_values[np.isfinite(changed_values)]
        if changed_finite.size:
            event_errors.append(changed_finite)

    return _summarize(errors, event_errors, symbol_max, observations)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--start-year", type=int, default=2005)
    parser.add_argument("--end-year", type=int, default=pd.Timestamp.utcnow().year)
    parser.add_argument("--gate-tolerance", type=float, default=1e-3)
    parser.add_argument("--gate-minimum-pct", type=float, default=99.0)
    parser.add_argument(
        "--factor-source",
        choices=("event", "price-implied"),
        default="event",
    )
    parser.add_argument("--fail-on-gate", action="store_true")
    args = parser.parse_args()
    if args.end_year < args.start_year:
        parser.error("--end-year must be >= --start-year")

    adapter = MatrixAdapter()
    pair_specs = (
        EVENT_PAIR_SPECS
        if args.factor_source == "event"
        else PRICE_IMPLIED_PAIR_SPECS
    )
    results = {
        spec.label: audit_pair(
            adapter,
            spec,
            start_year=args.start_year,
            end_year=args.end_year,
        )
        for spec in pair_specs
    }
    gate_key = f"{args.gate_tolerance:.0e}"
    gate = {
        label: float(result["within_tolerance_pct"].get(gate_key, 0.0))
        >= args.gate_minimum_pct
        for label, result in results.items()
    }
    payload = {
        "contract": "adjusted / nominal == local_factor / terminal_local_factor",
        "start_year": args.start_year,
        "end_year": args.end_year,
        "factor_source": args.factor_source,
        "gate_tolerance": args.gate_tolerance,
        "gate_minimum_pct": args.gate_minimum_pct,
        "gate": gate,
        "status": "PASS" if all(gate.values()) else "FAIL",
        "results": results,
    }
    print(json.dumps(payload, ensure_ascii=False, indent=2))
    return 2 if args.fail_on_gate and payload["status"] != "PASS" else 0


if __name__ == "__main__":
    raise SystemExit(main())
