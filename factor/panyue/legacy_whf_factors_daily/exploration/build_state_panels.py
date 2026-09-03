#!/usr/bin/env python3
"""Build dense daily state panels for legacy_whf_factors_daily heavy factors.

Two panel families, both PIT-safe by construction (per calendar date T only
ann_date <= T observations contribute):

1. BS "latest report period value" panels — replicate factor.py
   ``_nth_latest_by_column(frame, 0)`` semantics: per (T, symbol) the most
   recent visible value of the LARGEST biz_date (report period), where
   within one biz_date later announcements override earlier ones (ffill).
   Built as a staircase: iterate biz periods ascending, as-of each to the
   calendar, overwrite cells where the newer period has visible data.

2. Consensus per-q panels — replicate ``_consensus_pick(frame, T, q)``:
   target forecast year = base_year(T) + q with base_year = T.year-1 if
   T month >= May else T.year-2; value = latest visible observation of
   biz = Dec-31 of target year.

NOT covered (semantics not representable as latest-value panels):
- JOR / JOR_NEUTRAL (announcement-event timing logic).

Usage:
    .venv/bin/python3 factor/panyue/legacy_whf_factors_daily/exploration/build_state_panels.py
    .venv/bin/python3 ... --groups bs
    .venv/bin/python3 ... --groups con --force
"""

from __future__ import annotations

import argparse
import gc
import sys
from pathlib import Path

import numpy as np
import pandas as pd

PROJECT_ROOT = Path(__file__).resolve().parents[4]
assert (PROJECT_ROOT / ".data" / "matrix").is_dir(), f"bad PROJECT_ROOT {PROJECT_ROOT}"
sys.path.insert(0, str(PROJECT_ROOT))

from quant_core.data.matrix import MatrixBuilder  # noqa: E402

MATRIX_ROOT = PROJECT_ROOT / ".data" / "matrix"
OWNER_CODE = "legacy_whf_factors_daily"
REBUILD_HINT = (
    ".venv/bin/python3 factor/panyue/legacy_whf_factors_daily/"
    "exploration/build_state_panels.py"
)

_M_CLOSE = "ricequant_cn_eq_stock_quote_1d_close"
CAL_START = "2009-06-01"

# ── Panel specs ──────────────────────────────────────────────────────────

BS_ITEMS = [
    # EV debt components (_calc_ev_debt_no_cash)
    "short_term_loans",
    "borrowings_from_central_banks",
    "non_current_liability_due_one_year",
    "long_term_loans",
    "bond_payable",
    "minority_interest",
    # REC_TO_PAY components (_calc_rec_to_pay)
    "bill_receivable",
    "net_accts_receivable",
    "prepayment",
    "notes_payable",
    "accts_payable",
    "advance_from_customers",
]

CON_FIELDS: dict[str, list[int]] = {
    # gating type flags (_calc_consensus_select / _calc_pnpg_yoy / PEGP*)
    "np_type": [1, 2],
    "eps_type": [1, 2],
    "or_type": [1, 2],
    # q1..q3 value fields
    "np": [1, 2, 3],          # PNP / PEGP3 / PEP_ROLL_ZSCORE
    "np_yoy": [1, 2, 3],      # PNPG_YOY(_NEXT) / PEGP_1Y / PEGP2_1Y
    # q1..q2 value fields (_calc_consensus_select)
    "pe": [1, 2],             # PEP / PEGP_1Y
    "eps": [1, 2],            # PEPS
    "na": [1, 2],             # PEQUITY
    "or": [1, 2],             # PSALE
    "or_yoy": [1, 2],         # PSALEG_YOY
    "pb": [1, 2],             # PBP
    "ps": [1, 2],             # PSP
    "roe": [1, 2],            # PROE
    "peg": [1, 2],            # PEGP_2Y
    "npcgrate_2y": [1, 2],    # PNP_CAG_2Y / PEGP2_2Y / PEGP3_2Y
    "npgrate_1w": [1, 2],     # PNP_REVISION_1W
    "npgrate_4w": [1, 2],     # PNP_REVISION_1M
    "npgrate_13w": [1, 2],    # PNP_REVISION_3M
    "npgrate_26w": [1, 2],    # PNP_REVISION_6M
    "npgrate_52w": [1, 2],    # PNP_REVISION_1Y
}


def _bs_source(item: str) -> str:
    return f"ricequant_cn_eq_stock_fin_bs_all_{item}"


def _bs_output(item: str) -> str:
    return f"whf_cn_eq_stock_bs_1d_{item}_latest"


def _con_source(field: str) -> str:
    return f"gogoal_cn_eq_stock_consensus_by_year_con_{field}"


def _con_output(field: str, q: int) -> str:
    return f"whf_cn_eq_stock_con_1d_{field}_q{q}"


# ── Core as-of helpers ───────────────────────────────────────────────────

def _load_calendar() -> pd.DatetimeIndex:
    close = pd.read_parquet(MATRIX_ROOT / f"{_M_CLOSE}.parquet", columns=[])
    idx = close.index
    if isinstance(idx, pd.MultiIndex):
        idx = idx.get_level_values("ann_date")
    cal = pd.DatetimeIndex(pd.to_datetime(idx)).unique().sort_values()
    return cal[cal >= pd.Timestamp(CAL_START)]


def _biz_slice_asof(sub: pd.DataFrame, cal: pd.DatetimeIndex) -> pd.DataFrame:
    """Fixed-biz slice (index=ann_date) → as-of values on calendar.

    Replicates groupby(biz).ffill().tail(1) under an ann_date <= T cut:
    value at T = last non-null observation with ann_date <= T (ffill carries
    earlier values over later-NaN announcement rows, matching pandas ffill).
    """
    sub = sub.sort_index()
    # dedup identical ann rows: last non-null per ann (mirrors stable-sort ffill)
    if sub.index.has_duplicates:
        sub = sub.groupby(level=0).last()
    union = sub.index.union(cal)
    return sub.reindex(union).ffill().reindex(cal)


def _read_pit(name: str) -> pd.DataFrame:
    df = pd.read_parquet(MATRIX_ROOT / f"{name}.parquet")
    if not (isinstance(df.index, pd.MultiIndex) and df.index.nlevels == 2):
        raise ValueError(f"{name}: expected MultiIndex(ann_date, biz_date)")
    return df.apply(pd.to_numeric, errors="coerce").astype("float64")


# ── BS staircase build ───────────────────────────────────────────────────

def build_bs_panel(item: str, cal: pd.DatetimeIndex) -> pd.DataFrame:
    df = _read_pit(_bs_source(item))
    biz_values = df.index.get_level_values("biz_date")
    panel = pd.DataFrame(np.nan, index=cal, columns=df.columns, dtype="float64")
    for b in sorted(biz_values.unique()):
        sub = df.xs(b, level="biz_date")
        first_ann = sub.index.min()
        seg = cal[cal >= first_ann]
        if len(seg) == 0:
            continue
        stepped = _biz_slice_asof(sub, seg)
        mask = stepped.notna()
        region = panel.loc[seg]
        panel.loc[seg] = region.where(~mask, stepped)
    return panel


# ── Consensus per-q build ────────────────────────────────────────────────

def build_con_panel(field: str, q: int, cal: pd.DatetimeIndex,
                    df: pd.DataFrame) -> pd.DataFrame:
    base_year = np.where(cal.month >= 5, cal.year - 1, cal.year - 2)
    target_year = base_year + q
    panel = pd.DataFrame(np.nan, index=cal, columns=df.columns, dtype="float64")
    biz_values = df.index.get_level_values("biz_date")
    for y in np.unique(target_year):
        seg = cal[target_year == y]
        b = pd.Timestamp(f"{y}-12-31")
        if b not in biz_values:
            continue
        sub = df.xs(b, level="biz_date")
        stepped = _biz_slice_asof(sub, seg)
        panel.loc[seg] = stepped
    return panel


# ── Write through sanctioned gate ────────────────────────────────────────

def _write(panel: pd.DataFrame, name: str, upstream: list[str], desc: str) -> str:
    panel = panel.dropna(how="all")
    out = panel.copy()
    out.index = pd.MultiIndex.from_arrays([out.index, out.index],
                                          names=["ann_date", "biz_date"])
    builder = MatrixBuilder(matrix_root=MATRIX_ROOT)
    path = builder.build_factor_frame(
        matrix_df=out,
        matrix_name=name,
        md_meta={
            "matrix_source": f"state-panel derived from {', '.join(upstream)}",
            "transform_desc": desc,
            "source_type": "factor",
            "raw_fields": upstream,
            "extract_snippet": f"build_state_panels.py::{name}",
            "scope": "A 股全市场",
            "frequency": "日频 dense panel (ann==biz)",
            "known_limitations": [
                "PIT as-of 展开: 每日值仅由 ann_date<=T 的观测构成",
                "BS 口径为最新报告期最新可见值 (旧报告期晚修订不回溯覆盖新报告期)",
            ],
        },
        owner_code=OWNER_CODE,
        rebuild_hint=REBUILD_HINT,
        upstream_matrices=upstream,
        user="agent",
        version="v1",
        rebuild_catalog_after=False,
    )
    return str(path)


def main() -> None:
    parser = argparse.ArgumentParser(description="Build WHF state panels")
    parser.add_argument("--groups", nargs="*", default=["bs", "con"],
                        choices=["bs", "con"])
    parser.add_argument("--force", action="store_true",
                        help="rebuild even if parquet exists")
    args = parser.parse_args()

    cal = _load_calendar()
    print(f"calendar: {cal[0].date()} .. {cal[-1].date()} ({len(cal)} days)", flush=True)

    if "bs" in args.groups:
        for item in BS_ITEMS:
            name = _bs_output(item)
            if not args.force and (MATRIX_ROOT / f"{name}.parquet").exists():
                print(f"skip {name} (exists)", flush=True)
                continue
            panel = build_bs_panel(item, cal)
            path = _write(panel, name, [_bs_source(item)],
                          f"最新报告期最新可见值 as-of 日频展开: {item}")
            nn = float(panel.notna().mean().mean())
            print(f"built {name} shape={panel.shape} nonnull={nn:.3f} -> {path}", flush=True)
            del panel
            gc.collect()

    if "con" in args.groups:
        for field, qs in CON_FIELDS.items():
            src = _con_source(field)
            todo = [q for q in qs if args.force
                    or not (MATRIX_ROOT / f"{_con_output(field, q)}.parquet").exists()]
            if not todo:
                print(f"skip con_{field} (all exist)", flush=True)
                continue
            df = _read_pit(src)
            for q in todo:
                name = _con_output(field, q)
                panel = build_con_panel(field, q, cal, df)
                path = _write(panel, name, [src],
                              f"一致预期 {field} 预测年偏移 q{q} (5月1日 base year 切换) as-of 日频展开")
                nn = float(panel.notna().mean().mean())
                print(f"built {name} shape={panel.shape} nonnull={nn:.3f} -> {path}", flush=True)
                del panel
                gc.collect()
            del df
            gc.collect()


if __name__ == "__main__":
    main()
