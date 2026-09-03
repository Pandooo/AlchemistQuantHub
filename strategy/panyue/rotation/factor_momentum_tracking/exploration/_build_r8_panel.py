"""Build compact factor panel for r8 strategy research (monthly or weekly).

Pure data ETL — samples period-end cross-sections from 500+ standard factor
score parquets and saves per-factor parquets for fast loading in prepare().

freq='M' (default): rounds/r8/results/panel/factors/<cat>__<name>.parquet
freq='W' (W9 weekly fine-tune): rounds/r8/results/panel_weekly/factors/...
  Each: DataFrame(period_end_dates × stock_codes), float32
Also:  <panel_dir>/factor_list.json  (list of loaded factor keys + period count)

Usage: python _build_r8_panel.py [M|W]
"""

from __future__ import annotations

import json
import sys
import time
from pathlib import Path

import numpy as np
import pandas as pd

PROJECT_ROOT = Path(__file__).resolve().parents[5]
sys.path.insert(0, str(PROJECT_ROOT))

RESULT_DIR = PROJECT_ROOT / ".data" / "factor" / "result"
ROUND_DIR = Path(__file__).resolve().parents[1] / "rounds" / "r8"

MIN_START = pd.Timestamp("2014-01-01")
MAX_END = pd.Timestamp("2026-12-31")


def _get_period_ends(close_path: Path, freq: str = "M") -> pd.DatetimeIndex:
    """Period-end dates from close matrix. freq='M' (month) or 'W' (week)."""
    import pyarrow.parquet as pq
    pf = pq.ParquetFile(close_path)
    col0 = pf.schema.names[0]
    close = pd.read_parquet(close_path, columns=[col0])
    idx = close.index
    if isinstance(idx, pd.MultiIndex):
        idx = idx.get_level_values(-1)
    idx = pd.DatetimeIndex(idx)
    pe = idx.to_series().groupby(idx.to_period(freq)).transform("max")
    return pd.DatetimeIndex(sorted(set(pe.values)))


def build_panel(freq: str = "M"):
    out_sub = "panel" if freq == "M" else "panel_weekly"
    out_dir = ROUND_DIR / "results" / out_sub / "factors"
    period_name = "month" if freq == "M" else "week"
    min_avail = 12 if freq == "M" else 50

    close_path = PROJECT_ROOT / ".data" / "matrix" / "ricequant_cn_eq_stock_quote_1d_close_adj.parquet"
    if not close_path.exists():
        close_path = PROJECT_ROOT / ".data" / "matrix" / "ricequant_cn_eq_stock_quote_1d_close.parquet"

    print(f"Loading {period_name}-end dates from close matrix (freq={freq})...")
    period_ends = _get_period_ends(close_path, freq)
    period_ends = period_ends[(period_ends >= MIN_START) & (period_ends <= MAX_END)]
    print(f"  {len(period_ends)} {period_name}-end dates: {period_ends[0].date()} ~ {period_ends[-1].date()}")

    cat_dirs = sorted(d for d in RESULT_DIR.iterdir() if d.is_dir())
    factor_paths = []
    for cat_dir in cat_dirs:
        for fdir in sorted(cat_dir.iterdir()):
            if fdir.is_dir() and (fdir / "score.parquet").exists():
                factor_paths.append((f"{cat_dir.name}/{fdir.name}", fdir / "score.parquet"))

    print(f"Found {len(factor_paths)} factors with score.parquet")

    out_dir.mkdir(parents=True, exist_ok=True)

    loaded = 0
    skipped = 0
    factor_keys = []
    t0 = time.time()

    for i, (fname, fpath) in enumerate(factor_paths):
        try:
            df = pd.read_parquet(fpath)
            if isinstance(df.index, pd.MultiIndex):
                df = df.droplevel(0)
            df.index = pd.DatetimeIndex(df.index)

            avail = df.index.intersection(period_ends)
            if len(avail) < min_avail:
                skipped += 1
                continue

            sampled = df.loc[avail].astype(np.float32)
            key = fname.replace("/", "__")
            sampled.to_parquet(out_dir / f"{key}.parquet")
            factor_keys.append(fname)
            loaded += 1

            if (i + 1) % 100 == 0:
                elapsed = time.time() - t0
                print(f"  [{i+1}/{len(factor_paths)}] loaded={loaded} skipped={skipped} ({elapsed:.0f}s)")

        except Exception as e:
            skipped += 1
            if skipped <= 5:
                print(f"  WARN: {fname}: {e}")

    meta_path = out_dir.parent / "factor_list.json"
    with open(meta_path, "w") as f:
        json.dump({"factors": factor_keys, "count": loaded,
                   "period_ends": len(period_ends), "freq": freq,
                   # back-compat key for monthly consumers
                   "month_ends": len(period_ends)}, f, indent=2)

    elapsed = time.time() - t0
    total_mb = sum(p.stat().st_size for p in out_dir.glob("*.parquet")) / 1024 / 1024
    print(f"\nDone: {loaded} factors loaded, {skipped} skipped in {elapsed:.0f}s")
    print(f"Output: {out_dir} ({total_mb:.1f} MB total)")


if __name__ == "__main__":
    freq = sys.argv[1] if len(sys.argv) > 1 else "M"
    build_panel(freq)
