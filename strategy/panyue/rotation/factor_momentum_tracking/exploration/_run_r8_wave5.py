"""Run r8 wave5: cross-pollination of best dimensions.

W5 design rationale:
- COMP scoring (fewest neg years) × SW (consistent +1-2%) × K15-25 sweet spot
- N=40 broader holding for rally-year tracking (2019 fix)
- LB=6 faster regime detection
- EWM_HL=2 quicker decay for rapid adaptation
"""
from __future__ import annotations

import json
import sys
import time
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[5]
sys.path.insert(0, str(PROJECT_ROOT))
import importlib.util
spec = importlib.util.spec_from_file_location(
    "r8_strategy",
    PROJECT_ROOT / "strategy/panyue/rotation/factor_momentum_tracking/exploration/strategy.py",
)
mod = importlib.util.module_from_spec(spec)
spec.loader.exec_module(mod)

CONFIGS = [
    mod.R8_COMP_SW_K25,
    mod.R8_COMP_SW_K15,
    mod.R8_ICIR_SW_K20,
    mod.R8_COMP_SW_K20_N40,
    mod.R8_COMP_WGT_K20_N40,
    mod.R8_COMP_SW_K20_LB6,
    mod.R8_BLEND30_SW_K25,
    mod.R8_COMP_SW_K20_EWM2,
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
        print(f"\n[{i+1}/{len(CONFIGS)}] Running {code} ...")
        t0 = time.time()
        try:
            result = runner.run(cls, start_date=START, end_date=END,
                                initial_cash=CASH, benchmark=BMK)
            s = result.summary
            elapsed = time.time() - t0

            row = {
                "strategy_code": code,
                "annual_return": round(s.get("annualized_returns", 0), 4),
                "excess_ann": round(s.get("excess_annual_returns", 0), 4),
                "excess_sharpe": round(s.get("excess_sharpe", 0) or 0, 4),
                "max_drawdown": round(s.get("max_drawdown", 0), 4),
                "excess_max_drawdown": round(s.get("excess_max_drawdown", 0), 4),
                "trades": len(result.trades) if result.trades is not None else 0,
            }
            summary_rows.append(row)

            nav_dir = OUT_DIR / "nav"
            nav_dir.mkdir(parents=True, exist_ok=True)
            if result.portfolio is not None:
                result.portfolio.to_csv(str(nav_dir / f"{code}_portfolio.csv"))

            print(f"  Ann: {row['annual_return']:.2%}  Excess: {row['excess_ann']:.2%}  "
                  f"ExSharpe: {row['excess_sharpe']:.3f}  MDD: {row['max_drawdown']:.2%}  "
                  f"ExMDD: {row['excess_max_drawdown']:.2%}  ({elapsed:.0f}s)")

        except Exception as e:
            import traceback
            traceback.print_exc()
            print(f"  FAILED: {e}")
            summary_rows.append({"strategy_code": code, "error": str(e)})

    print("\n" + "="*80)
    print(f"{'Code':<30} {'Excess':>8} {'ExSharpe':>10} {'MDD':>8} {'ExMDD':>8}")
    print("-" * 74)
    for r in summary_rows:
        if "error" not in r:
            print(f"{r['strategy_code']:<30} {r['excess_ann']:>7.2%} {r['excess_sharpe']:>10.3f} "
                  f"{r['max_drawdown']:>7.2%} {r['excess_max_drawdown']:>7.2%}")

    with open(OUT_DIR / "r8_wave5_summary.json", "w") as f:
        json.dump(summary_rows, f, indent=2, ensure_ascii=False)


if __name__ == "__main__":
    main()
