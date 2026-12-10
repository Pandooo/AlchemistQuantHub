"""grid_search_r6r7.py — 因子动量快速网格搜索 (panel-level).

用因子月收益面板 (553×N) 做 panel-level 评估:
  portfolio_return_t = mean(top-K factor returns at t)
  excess = portfolio - benchmark index

近似: 假设 consensus 选股收益 ≈ top-K 因子收益均值.
对初始筛选足够, top 配置后续做 full consensus 回测验证.

用法:
    .venv/bin/python3 exploration/grid_search_r6r7.py --universe csi300
    .venv/bin/python3 exploration/grid_search_r6r7.py --universe csi800
"""
from __future__ import annotations

import argparse
import sys
import time
from itertools import product
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[4]
sys.path.insert(0, str(ROOT))

STRATEGY_DIR = Path(__file__).resolve().parents[1]

BENCHMARK = {
    "csi300": "000300.XSHG",
    "csi800": "000906.XSHG",
}

TIER_SPEC = {
    "aggressive":   {"min_excess": 0.25, "max_excess_dd": 0.20},
    "balanced":     {"min_excess": 0.20, "max_excess_dd": 0.15},
    "low_dd":       {"min_excess": 0.10, "max_excess_dd": 0.05},
}


def load_benchmark_monthly(code: str, month_ends: pd.DatetimeIndex) -> pd.Series:
    from quant_core.data.adapter import MatrixAdapter
    ma = MatrixAdapter(str(ROOT / ".data" / "matrix"))
    idx = ma.load_panel("ricequant_cn_eq_index_quote_1d_close", start="2014-01-01")
    if idx.index.nlevels > 1:
        idx.index = idx.index.get_level_values(0)
    close = idx[code].dropna()
    bmk_me = close.reindex(month_ends, method="ffill")
    return bmk_me.pct_change().dropna()


def score_factors_return_sharpe(ret: pd.DataFrame, T_idx: int,
                                lookback: int, halflife: float) -> pd.Series:
    """EWM Sharpe of factor returns over trailing lookback months."""
    if T_idx < lookback:
        return pd.Series(dtype=float)
    window = ret.iloc[T_idx - lookback + 1: T_idx + 1]
    ewm = window.ewm(halflife=halflife)
    mu = ewm.mean().iloc[-1]
    sigma = ewm.std().iloc[-1].clip(lower=0.005)
    sharpe = (mu / sigma).replace([np.inf, -np.inf], np.nan)
    return sharpe.dropna()


def score_factors_cum_return(ret: pd.DataFrame, T_idx: int,
                             lookback: int) -> pd.Series:
    """Cumulative return over trailing lookback months."""
    if T_idx < lookback:
        return pd.Series(dtype=float)
    window = ret.iloc[T_idx - lookback + 1: T_idx + 1]
    cum = (1 + window).prod() - 1
    return cum.dropna()


def score_factors_ic_mean(ic_panel: pd.DataFrame, T_idx: int,
                          lookback: int) -> pd.Series:
    """Rolling mean IC over trailing lookback months."""
    if ic_panel is None or T_idx < lookback:
        return pd.Series(dtype=float)
    window = ic_panel.iloc[T_idx - lookback + 1: T_idx + 1]
    enough = window.notna().sum() >= max(lookback // 2, 3)
    mu = window.mean()
    mu[~enough] = np.nan
    return mu.dropna()


def score_factors_ic_ir(ic_panel: pd.DataFrame, T_idx: int,
                        lookback: int) -> pd.Series:
    """IC Information Ratio = mean(IC) / std(IC) over lookback."""
    if ic_panel is None or T_idx < lookback:
        return pd.Series(dtype=float)
    window = ic_panel.iloc[T_idx - lookback + 1: T_idx + 1]
    enough = window.notna().sum() >= max(lookback // 2, 3)
    mu = window.mean()
    sigma = window.std().clip(lower=0.01)
    ir = (mu / sigma).replace([np.inf, -np.inf], np.nan)
    ir[~enough] = np.nan
    return ir.dropna()


def score_factors_composite(ret: pd.DataFrame, ic_panel: pd.DataFrame,
                            T_idx: int, lookback: int,
                            halflife: float, ic_weight: float) -> pd.Series:
    """Weighted rank composite: ret_sharpe + IC mean."""
    rs = score_factors_return_sharpe(ret, T_idx, lookback, halflife)
    icm = score_factors_ic_mean(ic_panel, T_idx, lookback)
    if rs.empty:
        return icm
    if icm.empty:
        return rs
    common = rs.index.intersection(icm.index)
    if len(common) < 5:
        return rs
    rk_ret = rs[common].rank(pct=True)
    rk_ic = icm[common].rank(pct=True)
    return (1 - ic_weight) * rk_ret + ic_weight * rk_ic


SCORING_FN = {
    "ret_sharpe": lambda ret, ic, t, lb, hl, **kw: score_factors_return_sharpe(ret, t, lb, hl),
    "cum_return": lambda ret, ic, t, lb, **kw: score_factors_cum_return(ret, t, lb),
    "ic_mean":    lambda ret, ic, t, lb, **kw: score_factors_ic_mean(ic, t, lb),
    "ic_ir":      lambda ret, ic, t, lb, **kw: score_factors_ic_ir(ic, t, lb),
    "composite":  lambda ret, ic, t, lb, hl, ic_w=0.5, **kw: score_factors_composite(ret, ic, t, lb, hl, ic_w),
}


def select_topk(scores: pd.Series, k: int, min_coverage: int = 3) -> list[str]:
    """Select top-K factors by score."""
    if len(scores) < min_coverage:
        return []
    return list(scores.nlargest(k).index)


def simulate_strategy(ret: pd.DataFrame, bmk_ret: pd.Series,
                      ic_panel: pd.DataFrame | None,
                      scoring: str, k: int, lookback: int,
                      halflife: float = 4.0, ic_weight: float = 0.5,
                      start_year: int = 2015) -> dict | None:
    """Panel-level simulation: monthly rebalance, equal-weight top-K factors."""
    signal_start = pd.Timestamp(f"{start_year - 1}-01-01")
    common_idx = ret.index.intersection(bmk_ret.index)
    common_idx = common_idx[common_idx >= signal_start]
    if len(common_idx) < 24:
        return None

    ret_aligned = ret.reindex(common_idx)
    bmk_aligned = bmk_ret.reindex(common_idx)

    score_fn = SCORING_FN.get(scoring)
    if score_fn is None:
        return None

    # Signal at month T → hold next month → capture ret[T+1]
    hold_dates = []
    portfolio_rets = []
    for i in range(len(common_idx) - 1):
        signal_date = common_idx[i]
        hold_date = common_idx[i + 1]
        full_idx = ret.index.get_loc(signal_date)
        kw = {"hl": halflife, "ic_w": ic_weight}
        scores = score_fn(ret, ic_panel, full_idx, lookback, **kw)
        if scores.empty:
            hold_dates.append(hold_date)
            portfolio_rets.append(np.nan)
            continue
        selected = select_topk(scores, k)
        if not selected:
            hold_dates.append(hold_date)
            portfolio_rets.append(np.nan)
            continue
        month_ret = ret_aligned.loc[hold_date, selected].mean()
        hold_dates.append(hold_date)
        portfolio_rets.append(month_ret)

    port_ret = pd.Series(portfolio_rets, index=pd.DatetimeIndex(hold_dates))
    if port_ret.isna().sum() > len(port_ret) * 0.3:
        return None

    port_ret_eval = port_ret[port_ret.index.year >= start_year]
    if len(port_ret_eval) < 12:
        return None
    bmk_eval = bmk_aligned.reindex(port_ret_eval.index)

    port_ret_eval = port_ret_eval.fillna(0)
    port_nav = (1 + port_ret_eval).cumprod()
    bmk_nav = (1 + bmk_eval.fillna(0)).cumprod()
    excess_nav = port_nav / bmk_nav

    years = sorted(set(port_ret_eval.index.year))
    yr_excess = {}
    all_positive = True
    for yr in years:
        yr_mask = port_ret_eval.index.year == yr
        if yr_mask.sum() < 6:
            continue
        yr_port = port_ret_eval[yr_mask]
        yr_bmk = bmk_eval[yr_mask]
        yr_port_total = (1 + yr_port).prod() - 1
        yr_bmk_total = (1 + yr_bmk).prod() - 1
        yr_excess[yr] = yr_port_total - yr_bmk_total
        if yr_excess[yr] <= 0:
            all_positive = False

    if not yr_excess:
        return None

    n_years = (port_ret_eval.index[-1] - port_ret_eval.index[0]).days / 365.25
    if n_years < 1:
        return None
    ann_port = float(port_nav.iloc[-1] ** (1 / n_years) - 1)
    ann_bmk = float(bmk_nav.iloc[-1] ** (1 / n_years) - 1)
    ann_excess = ann_port - ann_bmk

    excess_dd = float((excess_nav / excess_nav.cummax() - 1).min())
    abs_dd = float((port_nav / port_nav.cummax() - 1).min())

    port_monthly = port_ret_eval.dropna()
    sharpe = float(port_monthly.mean() / port_monthly.std() * np.sqrt(12)) if port_monthly.std() > 0 else 0

    n_pos = sum(1 for v in yr_excess.values() if v > 0)
    n_neg = sum(1 for v in yr_excess.values() if v <= 0)
    worst_yr = min(yr_excess.values())
    best_yr = max(yr_excess.values())

    tier = "none"
    for t, spec in TIER_SPEC.items():
        if ann_excess >= spec["min_excess"] and abs(excess_dd) <= spec["max_excess_dd"] and all_positive:
            tier = t
            break

    return {
        "ann_return": ann_port,
        "ann_excess": ann_excess,
        "abs_dd": abs_dd,
        "excess_dd": excess_dd,
        "sharpe": sharpe,
        "n_pos": n_pos, "n_neg": n_neg,
        "all_positive": all_positive,
        "worst_yr_excess": worst_yr,
        "best_yr_excess": best_yr,
        "tier": tier,
        "yr_excess": yr_excess,
    }


def run_grid(ret: pd.DataFrame, bmk_ret: pd.Series,
             ic_panel: pd.DataFrame | None,
             start_year: int = 2015) -> pd.DataFrame:
    """Run grid search over parameter space."""
    PARAM_GRID = {
        "scoring": ["ret_sharpe", "cum_return"],
        "k": [1, 2, 3, 5, 7, 10, 15, 20, 30, 50],
        "lookback": [1, 2, 3, 6, 9, 12, 18, 24],
        "halflife": [2.0, 4.0, 6.0],
    }
    if ic_panel is not None:
        PARAM_GRID["scoring"] += ["ic_mean", "ic_ir", "composite"]

    combos = list(product(
        PARAM_GRID["scoring"],
        PARAM_GRID["k"],
        PARAM_GRID["lookback"],
        PARAM_GRID["halflife"],
    ))
    print(f"Grid: {len(combos)} combinations", flush=True)

    results = []
    t0 = time.time()
    for i, (scoring, k, lb, hl) in enumerate(combos):
        if scoring in ("cum_return", "ic_mean", "ic_ir") and hl != PARAM_GRID["halflife"][0]:
            continue
        if scoring == "ret_sharpe" and lb < 3:
            continue

        res = simulate_strategy(ret, bmk_ret, ic_panel,
                                scoring=scoring, k=k, lookback=lb,
                                halflife=hl, start_year=start_year)
        if res is None:
            continue
        res.update({"scoring": scoring, "k": k, "lookback": lb, "halflife": hl})
        results.append(res)

        if (i + 1) % 100 == 0:
            elapsed = time.time() - t0
            print(f"  {i+1}/{len(combos)} ({elapsed:.1f}s)", flush=True)

    df = pd.DataFrame(results)
    print(f"Grid search complete: {len(df)} valid results ({time.time()-t0:.1f}s)", flush=True)
    return df


def print_report(df: pd.DataFrame, universe: str):
    """Print summary of grid search results."""
    print(f"\n{'='*100}")
    print(f"GRID SEARCH REPORT — {universe.upper()}")
    print(f"{'='*100}")

    all_pos = df[df["all_positive"]]
    print(f"\nTotal configurations: {len(df)}")
    print(f"All-years-positive: {len(all_pos)} ({len(all_pos)/len(df)*100:.1f}%)")

    for tier_name in ["aggressive", "balanced", "low_dd"]:
        tier_df = df[df["tier"] == tier_name]
        print(f"\n--- TIER: {tier_name.upper()} ({len(tier_df)} configs) ---")
        if tier_df.empty:
            all_pos_tier = all_pos.copy()
            spec = TIER_SPEC[tier_name]
            near = all_pos_tier[all_pos_tier["ann_excess"] >= spec["min_excess"] * 0.8]
            if not near.empty:
                print(f"  (No exact match, {len(near)} near-miss with ≥{spec['min_excess']*0.8:.0%} excess)")
                top = near.sort_values("ann_excess", ascending=False).head(3)
                for _, r in top.iterrows():
                    print(f"    {r['scoring']:12s} K={r['k']:2.0f} LB={r['lookback']:2.0f} HL={r['halflife']:.0f} "
                          f"| excess={r['ann_excess']:+.1%} dd={r['excess_dd']:+.1%} "
                          f"worst={r['worst_yr_excess']:+.1%} {r['n_pos']:.0f}/{r['n_neg']:.0f}")
            continue

        top = tier_df.sort_values("ann_excess", ascending=False).head(10)
        for _, r in top.iterrows():
            print(f"  {r['scoring']:12s} K={r['k']:2.0f} LB={r['lookback']:2.0f} HL={r['halflife']:.0f} "
                  f"| excess={r['ann_excess']:+.1%} dd={r['excess_dd']:+.1%} "
                  f"sharpe={r['sharpe']:.2f} worst={r['worst_yr_excess']:+.1%} {r['n_pos']:.0f}/{r['n_neg']:.0f}")

    print(f"\n--- ALL-YEARS-POSITIVE, SORTED BY EXCESS ---")
    if all_pos.empty:
        print("  None found!")
        best = df.sort_values("n_neg").head(10)
        print(f"\n  Best by fewest negative years:")
        for _, r in best.iterrows():
            print(f"    {r['scoring']:12s} K={r['k']:2.0f} LB={r['lookback']:2.0f} "
                  f"| excess={r['ann_excess']:+.1%} dd={r['excess_dd']:+.1%} "
                  f"worst={r['worst_yr_excess']:+.1%} {r['n_pos']:.0f}/{r['n_neg']:.0f}")
    else:
        top = all_pos.sort_values("ann_excess", ascending=False).head(20)
        for _, r in top.iterrows():
            print(f"  {r['scoring']:12s} K={r['k']:2.0f} LB={r['lookback']:2.0f} HL={r['halflife']:.0f} "
                  f"| excess={r['ann_excess']:+.1%} dd={r['excess_dd']:+.1%} "
                  f"sharpe={r['sharpe']:.2f} worst={r['worst_yr_excess']:+.1%}")

    # Year-by-year for top-3 all-positive
    if not all_pos.empty:
        print(f"\n--- YEAR-BY-YEAR EXCESS (top-3 all-positive) ---")
        top3 = all_pos.sort_values("ann_excess", ascending=False).head(3)
        for _, r in top3.iterrows():
            label = f"{r['scoring']} K={r['k']:.0f} LB={r['lookback']:.0f}"
            yr_ex = r["yr_excess"]
            yr_str = "  ".join(f"{yr}:{v:+.1%}" for yr, v in sorted(yr_ex.items()))
            print(f"  {label:30s} | {yr_str}")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--universe", choices=["csi300", "csi800"], default="csi300")
    ap.add_argument("--round", default=None)
    ap.add_argument("--start-year", type=int, default=2015)
    ap.add_argument("--ic-panel", default=None, help="Path to precomputed IC panel parquet")
    args = ap.parse_args()

    rd = args.round or ("r6" if args.universe == "csi300" else "r7")
    round_dir = STRATEGY_DIR / "rounds" / rd
    panel_dir = round_dir / "results" / "panel"
    panel_dir.mkdir(parents=True, exist_ok=True)

    # Load factor returns panel
    if args.universe == "csi300":
        src = STRATEGY_DIR / "rounds" / "r5" / "results" / "panel" / "factor_monthly_returns_csi300.parquet"
        if not src.exists():
            src = round_dir / "results" / "panel" / "factor_monthly_returns.parquet"
    else:
        src = round_dir / "results" / "panel" / "factor_monthly_returns.parquet"

    if not src.exists():
        print(f"ERROR: factor returns panel not found at {src}")
        print(f"  Run precompute first to generate factor returns panel")
        return 1

    ret = pd.read_parquet(src)
    ret.index = pd.to_datetime(ret.index)
    non_nan_factors = ret.columns[ret.notna().sum() >= 24]
    ret = ret[non_nan_factors]
    print(f"Factor returns: {ret.shape}, range: {ret.index.min().date()} ~ {ret.index.max().date()}")
    print(f"  (dropped {len(ret.columns) - len(non_nan_factors)} factors with <24 months data)" if len(non_nan_factors) < len(ret.columns) else "")

    # Load IC panel if available
    ic_panel = None
    if args.ic_panel:
        ic_panel = pd.read_parquet(args.ic_panel)
        ic_panel.index = pd.to_datetime(ic_panel.index)
        print(f"IC panel: {ic_panel.shape}")
    else:
        ic_path = panel_dir / "factor_monthly_ic.parquet"
        if ic_path.exists():
            ic_panel = pd.read_parquet(ic_path)
            ic_panel.index = pd.to_datetime(ic_panel.index)
            print(f"IC panel: {ic_panel.shape}")

    # Load benchmark
    bmk_code = BENCHMARK[args.universe]
    month_ends = ret.index
    bmk_ret = load_benchmark_monthly(bmk_code, month_ends)
    print(f"Benchmark: {bmk_code}, {len(bmk_ret)} months")

    # Run grid search
    grid_df = run_grid(ret, bmk_ret, ic_panel, start_year=args.start_year)

    # Save results
    out_path = panel_dir / "grid_search_results.parquet"
    save_cols = [c for c in grid_df.columns if c != "yr_excess"]
    grid_df[save_cols].to_parquet(out_path)
    print(f"Saved: {out_path}")

    # Print report
    print_report(grid_df, args.universe)

    return 0


if __name__ == "__main__":
    sys.exit(main())
