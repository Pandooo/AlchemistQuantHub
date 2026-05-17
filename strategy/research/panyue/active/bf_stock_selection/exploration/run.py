"""
Run: BF_STOCK_SELECTION_V1
SPEC §4 回测区间 + §6 约束 + §7 集成 → RQAlphaPlusRunner.run() 参数.
"""

from __future__ import annotations

from quant_core.strategy import RQAlphaPlusRunner, BacktestResult

import pandas as pd

from .strategy import Strategy, FACTOR_CONFIGS


def _load_universe() -> list[str]:
    close = pd.read_parquet(
        ".data/matrix/gild_cn_eq_stock_quote_1d_close_price.parquet",
        columns=None,
    )
    secucodes = list(close.columns)
    return [f"{c}.XSHG" if c.startswith("6") else f"{c}.XSHE" for c in secucodes]


# stock_fields mapping for custom matrix data
CUSTOM_STOCK_FIELDS = {
    "np_q": "gild_cn_eq_stock_fininfo_is_q_npparentcompanyowners",
    "con_pe": "gogoal_cn_eq_stock_consensus_1d_con_pe_fy1",
    "con_pb": "gogoal_cn_eq_stock_consensus_1d_con_pb_fy1",
    "industry": "gild_cn_eq_stock_industry_sw1_firstindustrycode",
    "slsv_all": "bf_slsv_all",
    "slsv_top10": "bf_slsv_top10",
    "slsv_top20": "bf_slsv_top20",
    "slsv_top50": "bf_slsv_top50",
    "slsv_top100": "bf_slsv_top100",
}


_UNIVERSE_CACHE: list[str] | None = None


def run_factor(factor_name: str, **overrides) -> BacktestResult:
    global _UNIVERSE_CACHE
    if _UNIVERSE_CACHE is None:
        _UNIVERSE_CACHE = _load_universe()

    runner = RQAlphaPlusRunner()
    kwargs = dict(
        start_date="2010-01-01",
        end_date="2023-01-31",
        initial_cash=10_000_000,
        benchmark="000985.XSHG",
        universe=_UNIVERSE_CACHE,
        frequency="1d",
        commission_multiplier=1.0,
        log_level="error",
        stock_fields=CUSTOM_STOCK_FIELDS,
        constraints=None,
    )
    kwargs.update(overrides)
    return runner.run(
        Strategy(factor_name=factor_name, universe_obids=_UNIVERSE_CACHE),
        **kwargs,
    )


def main(**overrides) -> dict[str, BacktestResult]:
    results = {}
    for name in FACTOR_CONFIGS:
        print(f"Running {name}...")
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
