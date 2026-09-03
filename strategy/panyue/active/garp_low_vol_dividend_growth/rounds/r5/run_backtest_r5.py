#!/usr/bin/env python3
"""r5 backtest — 三处算法修复:
  1. Step6: DPS/Close 替代 NP×payout/MV 间接推算
  2. Step7: ROE 同比差分 (roe_now - roe_prev) 替代比率
  3. Step2&5: 时间窗口排除 T 日 + 精确交易日计数 + 波动率有效数据过滤
"""
from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[7]
sys.path.insert(0, str(ROOT))

from quant_core.strategy import StrategyRunner
from quant_core.strategy.registry import load_strategy_classes
from quant_core.data.rqalpha_bridge.constraints import (
    BacktestConstraints,
    PriceLimitConfig,
    SuspensionConfig,
    STConfig,
    DelistConfig,
    DividendConfig,
    SplitConfig,
)

STRATEGY_DIR = ROOT / "strategy/research/panyue/active/garp_low_vol_dividend_growth"
STRATEGY_PY = STRATEGY_DIR / "exploration" / "strategy.py"
ROUND_DIR = STRATEGY_DIR / "rounds" / "r5"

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

CONSTRAINTS = BacktestConstraints(
    price_limit=PriceLimitConfig(mode="derived"),
    suspension=SuspensionConfig(mode="matrix", field="ricequant_cn_eq_stock_quote_1d_suspended"),
    st=STConfig(mode="matrix", field="ricequant_cn_cs_st"),
    delist=DelistConfig(mode="off"),
    dividend=DividendConfig(mode="off"),
    split=SplitConfig(mode="off"),
    volume_limit_pct=0.10,
    slippage_bps=0,
)


def main() -> int:
    from agent.skills.strategy.backtest.scripts.run_backtest import (
        save_strategy_artifacts,
        render_charts,
        write_single_report,
        write_summary_csv,
        write_round_report,
        update_round_metadata,
    )
    from agent.skills.strategy.backtest.scripts.sanity_check import run_all_checks

    ROUND_DIR.mkdir(parents=True, exist_ok=True)

    strategy_classes = load_strategy_classes(STRATEGY_PY)
    runner = StrategyRunner()

    print(f"=== Backtest r5 — strategies: {[c.strategy_code for c in strategy_classes]} ===")
    import time

    results = []
    for cls in strategy_classes:
        strat_dir = ROUND_DIR / "strategies" / cls.strategy_code
        strat_dir.mkdir(parents=True, exist_ok=True)
        (strat_dir / "charts").mkdir(exist_ok=True)

        print(f"\n[{cls.strategy_code}] running ...")
        t0 = time.time()
        try:
            result = runner.run(
                cls,
                start_date="2010-01-01",
                end_date="2022-11-25",
                initial_cash=100_000_000,
                benchmark=None,
                constraints=CONSTRAINTS,
                commission_multiplier=1.875,
                stock_fields=STOCK_FIELDS,
                log_level="warning",
            )

            stat_all = save_strategy_artifacts(result, strat_dir)
            render_charts(result, strat_dir)
            sanity_report = run_all_checks(result)
            write_single_report(cls.strategy_code, stat_all, sanity_report, strat_dir)

            elapsed = time.time() - t0
            r = {
                "strategy_code": cls.strategy_code,
                "status": "PASS",
                "elapsed": elapsed,
                "stat_all": stat_all,
                "has_suspect": sanity_report["has_suspect"],
                "has_warn": sanity_report["has_warn"],
                "suspect_breaches": sanity_report["suspect_breaches"],
                "warn_breaches": sanity_report["warn_breaches"],
                "error": None,
            }
            print(f"  PASS  elapsed={elapsed:.1f}s  suspect={r['has_suspect']}  warn={r['has_warn']}")
            for k in ("cum_return", "annualized_return", "sharpe", "max_drawdown", "calmar", "trades"):
                print(f"    {k}: {stat_all.get(k)}")
        except Exception as e:
            elapsed = time.time() - t0
            r = {
                "strategy_code": cls.strategy_code,
                "status": "FAIL",
                "elapsed": elapsed,
                "stat_all": {},
                "has_suspect": False,
                "has_warn": False,
                "suspect_breaches": [],
                "warn_breaches": [],
                "error": f"{type(e).__name__}: {e}",
            }
            import traceback
            traceback.print_exc()
            print(f"  FAIL  elapsed={elapsed:.1f}s  error: {r['error']}")
        results.append(r)

    write_summary_csv(results, ROUND_DIR)
    write_round_report(results, ROUND_DIR, STRATEGY_DIR / "SPEC.md")
    update_round_metadata(ROUND_DIR, results)

    print(f"\n=== Done ===")
    if any(r["status"] == "FAIL" for r in results):
        return 3
    if any(r["has_suspect"] for r in results):
        return 4
    return 0


if __name__ == "__main__":
    sys.exit(main())
