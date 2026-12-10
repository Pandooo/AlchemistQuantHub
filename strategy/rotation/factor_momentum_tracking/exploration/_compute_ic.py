"""compute_ic_panel.py — Compute monthly rank IC for all factors within CSI300/CSI800.

IC (Information Coefficient) = Spearman rank correlation between factor cross-section
scores and forward monthly stock returns, computed within the specified universe.

Output: factor_monthly_ic_{universe}.parquet — shape (months × factors), same structure
as the factor returns panel.

用法:
    .venv/bin/python3 exploration/compute_ic_panel.py --universe csi300
    .venv/bin/python3 exploration/compute_ic_panel.py --universe csi800
"""
from __future__ import annotations

import sys
import time
from pathlib import Path

import numpy as np
import pandas as pd
from scipy import stats

_HERE = Path(__file__).resolve()
ROOT = _HERE.parents[4]
sys.path.insert(0, str(ROOT))

from quant_core.data.adapter import MatrixAdapter
from quant_core.data.rqalpha_bridge.field_mapping import to_obid

STRATEGY_DIR = _HERE.parents[1]
M_CLOSE_ADJ = "ricequant_cn_eq_stock_quote_1d_close_adj"
M_MEMBER = {
    "csi300": ["ricequant_cn_eq_stock_universe_1d_index_000300_xshg_member"],
    "csi800": [
        "ricequant_cn_eq_stock_universe_1d_index_000300_xshg_member",
        "ricequant_cn_eq_stock_universe_1d_index_000905_xshg_member",
    ],
}
FACTOR_RESULT_ROOT = ROOT / ".data" / "factor" / "result"
STALE_DAYS = 15
MIN_STOCKS = 30


def load_factor_pool() -> list[dict]:
    pool = []
    for cat_dir in sorted(FACTOR_RESULT_ROOT.iterdir()):
        if not cat_dir.is_dir() or cat_dir.name.startswith("."):
            continue
        for f_dir in sorted(cat_dir.iterdir()):
            if not f_dir.is_dir():
                continue
            sp = f_dir / "score.parquet"
            if not sp.exists():
                continue
            pool.append({"cat": cat_dir.name, "name": f_dir.name, "path": sp})
    return pool


def load_score(path: Path) -> pd.DataFrame | None:
    try:
        sc = pd.read_parquet(path)
        if sc.index.nlevels > 1:
            sc.index = sc.index.get_level_values(0)
        sc.index = pd.to_datetime(sc.index)
        return sc.sort_index()
    except Exception:
        return None


def cross_section(sc: pd.DataFrame, date: pd.Timestamp) -> pd.Series | None:
    sub = sc.loc[:date]
    if sub.empty:
        return None
    last = sub.index[-1]
    if (date - last).days > STALE_DAYS:
        return None
    return sub.iloc[-1]


def main():
    import argparse
    ap = argparse.ArgumentParser()
    ap.add_argument("--universe", choices=["csi300", "csi800"], default="csi300")
    ap.add_argument("--round", default=None)
    args = ap.parse_args()

    rd = args.round or ("r6" if args.universe == "csi300" else "r7")
    round_dir = STRATEGY_DIR / "rounds" / rd
    panel_dir = round_dir / "results" / "panel"
    panel_dir.mkdir(parents=True, exist_ok=True)

    t0 = time.time()
    ma = MatrixAdapter(str(ROOT / ".data" / "matrix"))

    close = ma.load_panel(M_CLOSE_ADJ, start="2014-01-01")
    close.columns = [to_obid(str(c)) or str(c) for c in close.columns]
    close = close.T.groupby(level=0, sort=False).last().T
    if close.index.nlevels > 1:
        close.index = close.index.get_level_values(0)
    cal = pd.DatetimeIndex(close.index)
    print(f"Close: {close.shape} ({time.time()-t0:.0f}s)", flush=True)

    member_frames = []
    for mname in M_MEMBER[args.universe]:
        m = ma.load_panel(mname, start="2014-01-01")
        m.columns = [to_obid(str(c)) or str(c) for c in m.columns]
        member_frames.append(m)

    def get_members(date: pd.Timestamp) -> set[str]:
        members = set()
        for mf in member_frames:
            sub = mf.loc[:date]
            if not sub.empty:
                row = sub.iloc[-1]
                members |= set(row[row > 0].index)
        return members & set(close.columns)

    month_ends = pd.DatetimeIndex(
        cal.to_series().groupby([cal.year, cal.month]).last().values
    )
    if cal.max().day < 25 and month_ends[-1] == cal.max():
        month_ends = month_ends[:-1]
    print(f"Month-ends: {len(month_ends)} ({time.time()-t0:.0f}s)", flush=True)

    pool = load_factor_pool()
    print(f"Factor pool: {len(pool)} factors", flush=True)

    # Precompute forward returns for each month pair
    fwd_returns: dict[pd.Timestamp, pd.Series] = {}
    for i in range(len(month_ends) - 1):
        t_now = month_ends[i]
        t_next = month_ends[i + 1]
        try:
            r = (close.loc[t_next] / close.loc[t_now] - 1).dropna()
            fwd_returns[t_now] = r
        except KeyError:
            pass
    print(f"Forward returns computed: {len(fwd_returns)} months ({time.time()-t0:.0f}s)", flush=True)

    # Compute IC for each factor
    ic_data: dict[str, dict[pd.Timestamp, float]] = {}
    n_factors = len(pool)

    for fi, fm in enumerate(pool):
        fname = fm["name"]
        sc = load_score(fm["path"])
        if sc is None:
            continue

        factor_ic: dict[pd.Timestamp, float] = {}
        for t_signal, fwd_ret in fwd_returns.items():
            members = get_members(t_signal)
            cs = cross_section(sc, t_signal)
            if cs is None:
                continue

            common = [c for c in cs.index if c in members and c in fwd_ret.index]
            if len(common) < MIN_STOCKS:
                continue

            f_vals = cs[common].astype(float)
            r_vals = fwd_ret[common].astype(float)
            mask = f_vals.notna() & r_vals.notna()
            f_clean = f_vals[mask]
            r_clean = r_vals[mask]
            if len(f_clean) < MIN_STOCKS:
                continue

            corr, _ = stats.spearmanr(f_clean.values, r_clean.values)
            if not np.isnan(corr):
                factor_ic[t_signal] = corr

        if factor_ic:
            ic_data[fname] = factor_ic

        if (fi + 1) % 50 == 0 or fi == n_factors - 1:
            print(f"  {fi+1}/{n_factors} factors processed ({time.time()-t0:.0f}s)", flush=True)

    ic_panel = pd.DataFrame(ic_data)
    ic_panel.index = pd.to_datetime(ic_panel.index)
    ic_panel = ic_panel.sort_index()

    out_path = panel_dir / f"factor_monthly_ic_{args.universe}.parquet"
    ic_panel.to_parquet(out_path)

    non_nan = ic_panel.columns[ic_panel.notna().sum() >= 24]
    print(f"\nIC panel: {ic_panel.shape}")
    print(f"  Factors with ≥24 months: {len(non_nan)}")
    print(f"  Date range: {ic_panel.index[0].date()} to {ic_panel.index[-1].date()}")

    avg_ic = ic_panel[non_nan].mean()
    print(f"  Mean IC (positive): {(avg_ic > 0).sum()}")
    print(f"  Mean IC (negative): {(avg_ic < 0).sum()}")
    print(f"  Mean IC range: [{avg_ic.min():.4f}, {avg_ic.max():.4f}]")
    print(f"  Top 10 by mean IC:")
    for name in avg_ic.nlargest(10).index:
        print(f"    {name}: {avg_ic[name]:.4f}")

    print(f"\nSaved: {out_path}")
    print(f"Total time: {time.time()-t0:.0f}s")
    return 0


if __name__ == "__main__":
    sys.exit(main())
