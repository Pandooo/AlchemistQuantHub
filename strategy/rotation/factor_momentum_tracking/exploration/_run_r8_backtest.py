"""Run r8 full backtest for all strategy configs.

Usage: .venv/bin/python3 strategy/panyue/rotation/factor_momentum_tracking/exploration/_run_r8_backtest.py
"""
from __future__ import annotations

import json
import sys
import time
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[4]
sys.path.insert(0, str(PROJECT_ROOT))
import importlib.util
spec = importlib.util.spec_from_file_location(
    "r8_strategy",
    PROJECT_ROOT / "strategy/panyue/rotation/factor_momentum_tracking/exploration/strategy.py",
)
mod = importlib.util.module_from_spec(spec)
spec.loader.exec_module(mod)

R8_IC_K30 = mod.R8_IC_K30
R8_ICIR_K30 = mod.R8_ICIR_K30
R8_ICIR_WGT_K30 = mod.R8_ICIR_WGT_K30
R8_EWM_WGT_K30 = mod.R8_EWM_WGT_K30
R8_COMP_WGT_K30 = mod.R8_COMP_WGT_K30
R8_COMP_WGT_K50 = mod.R8_COMP_WGT_K50
R8_EWMIR_WGT_K30 = mod.R8_EWMIR_WGT_K30
R8_ADAPT_WGT = mod.R8_ADAPT_WGT

CONFIGS = [
    R8_IC_K30,
    R8_ICIR_K30,
    R8_ICIR_WGT_K30,
    R8_EWM_WGT_K30,
    R8_COMP_WGT_K30,
    R8_COMP_WGT_K50,
    R8_EWMIR_WGT_K30,
    R8_ADAPT_WGT,
]

START = "2015-02-01"
END = "2026-06-11"
CASH = 1_000_000
BMK = "000300.XSHG"

OUT_DIR = Path(__file__).resolve().parents[1] / "rounds" / "r8" / "results"


def main():
    from quant_core.strategy import StrategyRunner

    runner = StrategyRunner()
    summary_rows = []

    for i, cls in enumerate(CONFIGS):
        code = cls.strategy_code
        print(f"\n{'='*60}")
        print(f"[{i+1}/{len(CONFIGS)}] Running {code} ...")
        print(f"{'='*60}")

        t0 = time.time()
        try:
            result = runner.run(
                cls,
                start_date=START,
                end_date=END,
                initial_cash=CASH,
                benchmark=BMK,
            )

            s = result.summary
            elapsed = time.time() - t0

            row = {
                "strategy_code": code,
                "annual_return": round(s.get("annualized_returns", 0), 4),
                "benchmark_ann": round(s.get("benchmark_annualized_returns", 0), 4),
                "excess_ann": round(s.get("excess_annual_returns", 0), 4),
                "sharpe": round(s.get("sharpe", 0) or 0, 4),
                "excess_sharpe": round(s.get("excess_sharpe", 0) or 0, 4),
                "max_drawdown": round(s.get("max_drawdown", 0), 4),
                "excess_max_drawdown": round(s.get("excess_max_drawdown", 0), 4),
                "trades": len(result.trades) if result.trades is not None else 0,
                "elapsed_s": round(elapsed, 1),
            }
            summary_rows.append(row)

            # Save NAV
            nav_dir = OUT_DIR / "nav"
            nav_dir.mkdir(parents=True, exist_ok=True)
            if result.portfolio is not None:
                result.portfolio.to_csv(str(nav_dir / f"{code}_portfolio.csv"))

            print(f"  Annual: {row['annual_return']:.2%}  Excess: {row['excess_ann']:.2%}  "
                  f"Sharpe: {row['sharpe']}  MDD: {row['max_drawdown']:.2%}  "
                  f"ExMDD: {row['excess_max_drawdown']:.2%}  ({elapsed:.0f}s)")

        except Exception as e:
            elapsed = time.time() - t0
            print(f"  FAILED ({elapsed:.0f}s): {e}")
            summary_rows.append({"strategy_code": code, "error": str(e)})

    # Save summary
    summary_path = OUT_DIR / "r8_summary.json"
    with open(summary_path, "w") as f:
        json.dump(summary_rows, f, indent=2, ensure_ascii=False)

    print(f"\n{'='*60}")
    print("R8 BACKTEST SUMMARY")
    print(f"{'='*60}")
    print(f"{'Code':<22} {'AnnRet':>8} {'Excess':>8} {'Sharpe':>8} {'ExSharpe':>8} {'MDD':>8} {'ExMDD':>8}")
    print("-" * 82)
    for r in summary_rows:
        if "error" in r:
            print(f"{r['strategy_code']:<22} FAILED: {r['error'][:40]}")
        else:
            print(f"{r['strategy_code']:<22} {r['annual_return']:>7.2%} {r['excess_ann']:>7.2%} "
                  f"{r['sharpe']:>8.3f} {r['excess_sharpe']:>8.3f} "
                  f"{r['max_drawdown']:>7.2%} {r['excess_max_drawdown']:>7.2%}")

    print(f"\nSaved to: {summary_path}")


if __name__ == "__main__":
    main()
