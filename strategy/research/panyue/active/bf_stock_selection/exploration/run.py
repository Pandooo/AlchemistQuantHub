"""
Run: BF_STOCK_SELECTION_V1
SPEC §4 回测区间 + §6 约束 + §7 集成 → RQAlphaPlusRunner.run() 参数.
"""

from __future__ import annotations

import pandas as pd

from quant_core.strategy import RQAlphaPlusRunner, BacktestResult

from .strategy import Strategy
from .factor_engine import compute_factor

FACTOR_DIRECTIONS = {
    "anchor_long_growth_1y": 1, "anchor_long_growth_2y": 1, "anchor_long_growth_3y": 1,
    "anchor_short_growth_qoq": 1, "anchor_short_growth_tsrank": 1,
    "anchor_caf_ep": 1, "anchor_caf_bp": 1,
    "prospect_ptv_20m": -1, "prospect_ptv_40m": -1, "prospect_ptv_60m": -1,
    "prospect_ptv_20d": -1, "prospect_ptv_40d": -1, "prospect_ptv_60d": -1,
    "herding_slsv_all": -1, "herding_slsv_top10": -1, "herding_slsv_top20": -1,
    "herding_slsv_top50": -1, "herding_slsv_top100": -1,
}

START_DATE = "2010-01-01"
END_DATE = "2023-01-31"


def _load_universe() -> list[str]:
    close = pd.read_parquet(
        ".data/matrix/gild_cn_eq_stock_quote_1d_close_price.parquet",
    )
    secucodes = list(close.columns)
    return [f"{c}.XSHG" if c.startswith("6") else f"{c}.XSHE" for c in secucodes]


def _get_rebal_dates(start: str, end: str) -> list[pd.Timestamp]:
    close = pd.read_parquet(
        ".data/matrix/gild_cn_eq_stock_quote_1d_close_price.parquet",
    )
    idx = pd.DatetimeIndex(close.index)
    dates = idx[(idx >= start) & (idx <= end)]
    ds = pd.Series(dates, index=dates)
    monthly_last = ds.resample("ME").last().dropna()
    return [pd.Timestamp(v) for v in monthly_last.values]


def run_factor(factor_name: str, **overrides) -> BacktestResult:
    start = overrides.pop("start_date", START_DATE)
    end = overrides.pop("end_date", END_DATE)

    print(f"  Pre-computing factor values for {factor_name}...")
    rebal_dates = _get_rebal_dates(start, end)
    factor_data = compute_factor(factor_name, rebal_dates)
    print(f"  Factor data: {factor_data.shape}")

    universe = _load_universe()
    direction = FACTOR_DIRECTIONS[factor_name]

    strategy = Strategy(
        factor_name=factor_name,
        factor_data=factor_data,
        direction=direction,
        universe_obids=universe,
    )

    runner = RQAlphaPlusRunner()
    return runner.run(
        strategy,
        start_date=start,
        end_date=end,
        initial_cash=10_000_000,
        benchmark="000985.XSHG",
        universe=universe,
        frequency="1d",
        commission_multiplier=1.0,
        log_level="error",
        constraints=None,
        **overrides,
    )


def main(**overrides) -> dict[str, BacktestResult]:
    results = {}
    for name in FACTOR_DIRECTIONS:
        print(f"\nRunning {name}...")
        try:
            results[name] = run_factor(name, **overrides)
            s = results[name].summary
            print(f"  sharpe={s.get('sharpe', 'N/A'):.3f}, "
                  f"total_returns={s.get('total_returns', 'N/A'):.4f}")
        except Exception as e:
            print(f"  FAILED: {e}")
            results[name] = None
    return results


if __name__ == "__main__":
    import sys
    if len(sys.argv) > 1:
        name = sys.argv[1]
        result = run_factor(name)
        s = result.summary
        print(f"\n{name}: sharpe={s.get('sharpe', 'N/A'):.3f}, "
              f"total_returns={s.get('total_returns', 'N/A'):.4f}, "
              f"max_drawdown={s.get('max_drawdown', 'N/A'):.4f}")
    else:
        main()
