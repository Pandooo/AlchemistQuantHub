#!/usr/bin/env python3
"""从 ALL 表重建 4 个财务 matrix，修正 ann_date 为首次公告日 (非 MRQ 最终修订日)."""
from __future__ import annotations

import sys
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[7]
sys.path.insert(0, str(ROOT))

MATRIX_DIR = ROOT / ".data" / "matrix"

# quarter string → biz_date mapping
def quarter_to_bizdate(q: str) -> pd.Timestamp:
    """'2019q1' → Timestamp('2019-03-31')."""
    year = int(q[:4])
    qn = int(q[-1])
    month = qn * 3
    return pd.Timestamp(year=year, month=month, day={3: 31, 6: 30, 9: 30, 12: 31}[month])


def load_all_partitions(raw_dir: str, field: str) -> pd.DataFrame:
    """Load all yearly parquet files from ALL table, return (secu_code, quarter, info_date, value)."""
    p = ROOT / raw_dir
    frames = []
    for f in sorted(p.iterdir()):
        if not f.name.endswith(".parquet"):
            continue
        try:
            df = pd.read_parquet(f, columns=["secu_code", "quarter", "info_date", field])
        except Exception:
            continue
        df = df.dropna(subset=[field])
        frames.append(df)
    out = pd.concat(frames, ignore_index=True)
    out.rename(columns={field: "value"}, inplace=True)
    return out


def build_matrix(raw_dir: str, field: str, matrix_name: str) -> Path:
    """Build PIT matrix from ALL table using min(info_date) per (secu_code, quarter)."""
    print(f"\n=== Building {matrix_name} from {raw_dir} field={field} ===")
    raw = load_all_partitions(raw_dir, field)
    print(f"  Raw rows: {len(raw)}")

    # For each (secu_code, quarter), take the row with min(info_date)
    # This gives us the first publication date as ann_date
    idx = raw.groupby(["secu_code", "quarter"])["info_date"].idxmin()
    first_pub = raw.loc[idx].copy()
    print(f"  Unique (secu_code, quarter) pairs: {len(first_pub)}")

    # Convert quarter to biz_date
    first_pub["biz_date"] = first_pub["quarter"].apply(quarter_to_bizdate)
    first_pub["ann_date"] = pd.to_datetime(first_pub["info_date"])

    # Standardize secu_code: .SH/.SZ already in raw
    # Pivot to matrix form: MultiIndex(ann_date, biz_date) × secu_code
    pivoted = first_pub.pivot_table(
        index=["ann_date", "biz_date"],
        columns="secu_code",
        values="value",
        aggfunc="first",
    )
    pivoted.index.names = ["ann_date", "biz_date"]
    pivoted.sort_index(inplace=True)

    # Convert to float32 for space efficiency
    pivoted = pivoted.astype("float32")

    out_path = MATRIX_DIR / f"{matrix_name}.parquet"
    pivoted.to_parquet(out_path)
    print(f"  Output shape: {pivoted.shape}")
    print(f"  ann_date range: {pivoted.index.get_level_values(0).min()} ~ {pivoted.index.get_level_values(0).max()}")
    print(f"  biz_date range: {pivoted.index.get_level_values(1).min()} ~ {pivoted.index.get_level_values(1).max()}")
    print(f"  Written: {out_path}")

    # Verify: check 茅台 2019-Q1 ann_date
    moutai = [c for c in pivoted.columns if "600519" in c]
    if moutai:
        mc = moutai[0]
        target_biz = pd.Timestamp("2019-03-31")
        rows = pivoted.xs(target_biz, level="biz_date")
        if mc in rows.columns and not rows[mc].isna().all():
            ann = rows[mc].dropna().index[0]
            val = rows[mc].dropna().iloc[0]
            print(f"  VERIFY: 茅台 2019-Q1: ann_date={ann.date()}, value={val:,.0f}")

    return out_path


def main():
    matrices = [
        {
            "raw_dir": ".data/raw/ricequant/cn_cs_fin/is/ALL",
            "field": "net_profit_parent_company",
            "name": "ricequant_cn_eq_stock_fin_is_q_np_parent",
        },
        {
            "raw_dir": ".data/raw/ricequant/cn_cs_fin/is/ALL",
            "field": "np_parent_company_ownersTTM",
            "name": "ricequant_cn_eq_stock_fin_is_pit_net_profit_ttm",
        },
        {
            "raw_dir": ".data/raw/ricequant/cn_cs_fin/bs/ALL",
            "field": "equity_parent_company",
            "name": "ricequant_cn_eq_stock_fin_bs_pit_sewithoutmi",
        },
        {
            "raw_dir": ".data/raw/ricequant/cn_cs_fin/bs/ALL",
            "field": "undistributed_profit",
            "name": "ricequant_cn_eq_stock_fin_bs_pit_undistributed_profit",
        },
    ]

    for spec in matrices:
        try:
            build_matrix(spec["raw_dir"], spec["field"], spec["name"])
        except Exception as e:
            print(f"  ERROR building {spec['name']}: {e}")
            import traceback
            traceback.print_exc()

    print("\n=== All done ===")


if __name__ == "__main__":
    main()
