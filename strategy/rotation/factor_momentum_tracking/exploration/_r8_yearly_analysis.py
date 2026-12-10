"""R8 year-by-year excess return analysis + re-run missing portfolio CSVs."""
from __future__ import annotations

import json
import sys
import time
from pathlib import Path

import pandas as pd
import numpy as np

PROJECT_ROOT = Path(__file__).resolve().parents[4]
sys.path.insert(0, str(PROJECT_ROOT))

NAV_DIR = Path(__file__).resolve().parents[1] / "rounds" / "r8" / "results" / "nav"
OUT_DIR = Path(__file__).resolve().parents[1] / "rounds" / "r8" / "results"


def rerun_missing():
    """Re-run wave1 top strategies to get portfolio CSVs."""
    import importlib.util
    spec = importlib.util.spec_from_file_location(
        "r8_strategy",
        PROJECT_ROOT / "strategy/panyue/rotation/factor_momentum_tracking/exploration/strategy.py",
    )
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)

    from quant_core.strategy import StrategyRunner
    runner = StrategyRunner()

    missing = [
        mod.R8_ICIR_WGT_K30,
        mod.R8_COMP_WGT_K30,
        mod.R8_ICIR_K30,
        mod.R8_IC_K30,
    ]

    for cls in missing:
        code = cls.strategy_code
        csv_path = NAV_DIR / f"{code}_portfolio.csv"
        if csv_path.exists():
            print(f"  {code}: already exists, skip")
            continue

        print(f"  Re-running {code} ...")
        t0 = time.time()
        result = runner.run(cls, start_date="2015-02-01", end_date="2026-06-11",
                            initial_cash=1_000_000, benchmark="000300.XSHG")
        NAV_DIR.mkdir(parents=True, exist_ok=True)
        result.portfolio.to_csv(str(csv_path))
        print(f"    saved ({time.time()-t0:.0f}s)")


def yearly_excess(csv_path: Path) -> dict:
    """Compute year-by-year excess returns from portfolio CSV."""
    df = pd.read_csv(csv_path, parse_dates=["date"], index_col="date")
    df = df.sort_index()

    strat_nav = df["unit_net_value"]
    bmk_nav = df["benchmark_unit_net_value"]

    years = sorted(set(strat_nav.index.year))
    results = {}

    for y in years:
        mask = strat_nav.index.year == y
        s = strat_nav[mask]
        b = bmk_nav[mask]

        if len(s) < 10:
            continue

        prev_year = y - 1
        prev_mask = strat_nav.index.year == prev_year
        if prev_mask.any():
            s_start = strat_nav[prev_mask].iloc[-1]
            b_start = bmk_nav[prev_mask].iloc[-1]
        else:
            s_start = s.iloc[0]
            b_start = b.iloc[0]

        s_ret = s.iloc[-1] / s_start - 1
        b_ret = b.iloc[-1] / b_start - 1
        excess = s_ret - b_ret

        results[y] = {
            "strategy": round(float(s_ret), 4),
            "benchmark": round(float(b_ret), 4),
            "excess": round(float(excess), 4),
        }

    return results


def main():
    print("=" * 70)
    print("R8 YEAR-BY-YEAR EXCESS RETURN ANALYSIS")
    print("=" * 70)

    print("\n[1] Re-running missing wave1 strategies...")
    rerun_missing()

    print("\n[2] Computing year-by-year excess returns...")
    all_csvs = sorted(NAV_DIR.glob("*_portfolio.csv"))
    print(f"  Found {len(all_csvs)} portfolio CSVs")

    all_yearly = {}
    for csv_path in all_csvs:
        code = csv_path.stem.replace("_portfolio", "")
        try:
            yr = yearly_excess(csv_path)
            all_yearly[code] = yr
        except Exception as e:
            print(f"  WARN: {code}: {e}")

    years = sorted(set(y for d in all_yearly.values() for y in d.keys()))

    header = f"{'Strategy':<28}" + "".join(f"{y:>8}" for y in years) + "  AllPos?"
    print(f"\n{'='*len(header)}")
    print("YEAR-BY-YEAR EXCESS RETURNS (%)")
    print(f"{'='*len(header)}")
    print(header)
    print("-" * len(header))

    rank_by_excess_ann = [
        "R8_ICIR_WGT_K30", "R8_COMP_WGT_K20", "R8_ICIR_WGT_K30_N20",
        "R8_COMP_WGT_K30", "R8_ICIR_WGT_K20", "R8_ICIR_K30",
        "R8_ICIR_WGT_K15", "R8_COMP_WGT_K50", "R8_ICIR_WGT_K40",
        "R8_EWMIR_WGT_K30", "R8_EWM_WGT_K30", "R8_IC_K30",
        "R8_ADAPT_WGT", "R8_ICIR_WGT_K30_LB6",
    ]

    ordered = [c for c in rank_by_excess_ann if c in all_yearly]
    ordered += [c for c in all_yearly if c not in ordered]

    yearly_data = {}
    for code in ordered:
        yr = all_yearly[code]
        excesses = [yr.get(y, {}).get("excess", None) for y in years]
        all_positive = all(e is not None and e > 0 for e in excesses)
        neg_years = [y for y, e in zip(years, excesses) if e is not None and e <= 0]

        row = f"{code:<28}"
        for y in years:
            if y in yr:
                ex = yr[y]["excess"] * 100
                marker = "!" if ex < 0 else " "
                row += f"{ex:>7.1f}{marker}"
            else:
                row += "     N/A"
        row += f"  {'YES' if all_positive else 'NO ' + str(neg_years)}"
        print(row)
        yearly_data[code] = {"yearly": yr, "all_positive": all_positive, "neg_years": neg_years}

    print(f"\n{'='*70}")
    print("BEST STRATEGY: DETAILED VIEW (R8_ICIR_WGT_K30)")
    print(f"{'='*70}")
    if "R8_ICIR_WGT_K30" in all_yearly:
        yr = all_yearly["R8_ICIR_WGT_K30"]
        print(f"{'Year':<6} {'Strategy':>10} {'Benchmark':>10} {'Excess':>10} {'Status':>8}")
        print("-" * 50)
        for y in sorted(yr.keys()):
            d = yr[y]
            status = "PASS" if d["excess"] > 0 else "FAIL"
            print(f"{y:<6} {d['strategy']*100:>9.1f}% {d['benchmark']*100:>9.1f}% "
                  f"{d['excess']*100:>9.1f}% {status:>8}")

    with open(OUT_DIR / "r8_yearly_analysis.json", "w") as f:
        json.dump(yearly_data, f, indent=2, ensure_ascii=False)

    print(f"\nSaved: {OUT_DIR / 'r8_yearly_analysis.json'}")


if __name__ == "__main__":
    main()
