"""Build Gild stock holding statistic matrices."""

from __future__ import annotations

import argparse
from datetime import UTC, datetime
from pathlib import Path

import pandas as pd

from quant_core.data.adapter import raw_to_matrix
from quant_core.data.adapter.catalog_builder import rebuild as rebuild_catalog


ROOT = Path(__file__).resolve().parents[5]
RAW_DIR = ROOT / ".data" / "raw" / "gild" / "cn_eq_stock_holding_stat"
MATRIX_ROOT = ROOT / ".data" / "matrix"

QFII_FIELDS = [
    "qfiiholdings",
    "qfiiholdprop",
    "qfiiholdingsa",
    "qfiiholdpropa",
    "qfiiholdingst",
    "qfiiholdpropt",
    "qfiiholdtnumber",
    "qfiiholdanum",
    "qfiiholdingsnum",
]


def _raw_paths() -> list[Path]:
    paths = [p for p in sorted(RAW_DIR.glob("*.parquet")) if p.stem.isdigit()]
    if not paths:
        raise FileNotFoundError(f"missing parquet files: {RAW_DIR}")
    return paths


def _load_raw() -> pd.DataFrame:
    base_cols = ["secu_code", "ann_date", "enddate", "source_jsid", "jsid"]
    cols = base_cols + QFII_FIELDS
    frames: list[pd.DataFrame] = []
    for path in _raw_paths():
        part = pd.read_parquet(path, columns=cols)
        if part.empty:
            continue
        frames.append(part)
    if not frames:
        return pd.DataFrame(columns=cols)
    df = pd.concat(frames, ignore_index=True)
    df["secu_code"] = df["secu_code"].astype(str).str.zfill(6)
    df["ann_date"] = pd.to_datetime(df["ann_date"], errors="coerce").dt.normalize()
    df["enddate"] = pd.to_datetime(df["enddate"], errors="coerce").dt.normalize()
    for field in QFII_FIELDS:
        df[field] = pd.to_numeric(df[field], errors="coerce")
    df["source_jsid"] = pd.to_numeric(df["source_jsid"], errors="coerce")
    df["jsid"] = pd.to_numeric(df["jsid"], errors="coerce")
    df = df.dropna(subset=["secu_code", "ann_date", "enddate"])
    return df.sort_values(["secu_code", "enddate", "ann_date", "source_jsid", "jsid"])


def build_summary(raw: pd.DataFrame) -> dict[str, object]:
    return {
        "rows": int(len(raw)),
        "stocks": int(raw["secu_code"].nunique()) if len(raw) else 0,
        "ann_start": str(raw["ann_date"].min().date()) if len(raw) else None,
        "ann_end": str(raw["ann_date"].max().date()) if len(raw) else None,
        "biz_start": str(raw["enddate"].min().date()) if len(raw) else None,
        "biz_end": str(raw["enddate"].max().date()) if len(raw) else None,
        "fields": list(QFII_FIELDS),
    }


def _md_meta(field: str, today: str) -> dict[str, object]:
    return {
        "matrix_source": f"gild.cn_eq_stock_holding_stat — {field}",
        "transform_desc": (
            "OTV: pivot MultiIndex(ann_date,enddate) x secu_code -> supplier QFII statistic field"
        ),
        "initialized_at": today,
        "updated_at": today,
        "initialized_by": "agent",
        "update_reason": "enable legacy_single_factors_daily QFII_MKTCAP replication",
        "raw_path": ".data/raw/gild/cn_eq_stock_holding_stat/",
        "raw_fields": ["secu_code", "ann_date", "enddate", "source_jsid", "jsid", field],
        "extract_snippet": (
            f"read all yearly partitions; sort by secu_code,enddate,ann_date,source_jsid,jsid; "
            f"pivot field={field}"
        ),
        "scope": "A 股全市场",
        "time_range": "",
        "adjusted": "不复权",
        "frequency": "quarterly/PIT",
        "known_limitations": [
            "raw 来源为 LC_StockHoldingSt 主表-only，科创板 688/689 覆盖不完整",
            "字段为聚源供应商统计口径，不是逐持有人明细二次聚合",
            "不在 matrix 层乘价格；消费端决定使用数量、比例或金额口径",
        ],
    }


def write_matrices(raw: pd.DataFrame) -> list[Path]:
    today = datetime.now(UTC).date().isoformat()
    symbols = sorted(raw["secu_code"].drop_duplicates().astype(str))
    paths: list[Path] = []
    for field in QFII_FIELDS:
        matrix_name = f"gild_cn_eq_stock_holding_stat_{field}"
        paths.extend(
            raw_to_matrix(
                raw_df=raw,
                matrix_name=matrix_name,
                form="OTV",
                fields_spec={
                    "date_col": "ann_date",
                    "ann_date_col": "ann_date",
                    "biz_date_col": "enddate",
                    "symbol_col": "secu_code",
                    "field": field,
                    "symbols": symbols,
                },
                md_meta=_md_meta(field, today),
                matrix_root=MATRIX_ROOT,
                user="agent",
                version="v1",
            )
        )
    rebuild_catalog(MATRIX_ROOT)
    return paths


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--dry-run", action="store_true")
    args = parser.parse_args()

    raw = _load_raw()
    for key, value in build_summary(raw).items():
        print(f"{key}: {value}")
    if args.dry_run:
        return
    for path in write_matrices(raw):
        print(f"wrote: {path}")


if __name__ == "__main__":
    main()
