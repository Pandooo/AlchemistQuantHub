"""Build full long-form matrix for Gild fund portfolio detail raw."""

from __future__ import annotations

import argparse
from datetime import UTC, datetime
from pathlib import Path

import pandas as pd

from quant_core.data.adapter.catalog_builder import rebuild as rebuild_catalog
from quant_core.data.adapter.md_generator import (
    AlternativeRefs,
    Limits,
    MatrixMd,
    RawUsage,
    SourceInfo,
)


ROOT = Path(__file__).resolve().parents[5]
RAW_DIR = ROOT / ".data" / "raw" / "gild" / "cn_fund_portfolio_detail"
MATRIX_ROOT = ROOT / ".data" / "matrix"
MATRIX_NAME = "gild_cn_fund_portfolio_detail_ootv_long"

RAW_FIELDS = [
    "fundcode",
    "fundabbr",
    "infopubldate",
    "reportdate",
    "serialnumber",
    "investtype",
    "stockcode",
    "stockabbr",
    "stockexchange",
    "sharesholding",
    "changeofsharesholding",
    "marketvalue",
    "ratioinnv",
]


def _raw_paths() -> list[Path]:
    paths = [p for p in sorted(RAW_DIR.glob("*.parquet")) if p.stem.isdigit()]
    if not paths:
        raise FileNotFoundError(f"missing parquet files: {RAW_DIR}")
    return paths


def _load_raw() -> pd.DataFrame:
    frames: list[pd.DataFrame] = []
    for path in _raw_paths():
        part = pd.read_parquet(path, columns=RAW_FIELDS)
        if part.empty:
            continue
        frames.append(part)
    if not frames:
        return pd.DataFrame(columns=RAW_FIELDS)
    df = pd.concat(frames, ignore_index=True)
    df["infopubldate"] = pd.to_datetime(df["infopubldate"], errors="coerce").dt.normalize()
    df["reportdate"] = pd.to_datetime(df["reportdate"], errors="coerce").dt.normalize()
    df["fundcode"] = df["fundcode"].astype(str).str.zfill(6)
    df["stockcode"] = df["stockcode"].astype(str).str.zfill(6)
    for col in ["serialnumber", "investtype"]:
        df[col] = pd.to_numeric(df[col], errors="coerce").astype("Int64")
    for col in ["sharesholding", "changeofsharesholding", "marketvalue", "ratioinnv"]:
        df[col] = pd.to_numeric(df[col], errors="coerce")
    df = df.dropna(subset=["infopubldate", "reportdate", "fundcode", "stockcode"])
    return df.sort_values(["infopubldate", "reportdate", "fundcode", "investtype", "stockcode", "serialnumber"])


def build_summary(raw: pd.DataFrame) -> dict[str, object]:
    return {
        "rows": int(len(raw)),
        "funds": int(raw["fundcode"].nunique()) if len(raw) else 0,
        "stocks": int(raw["stockcode"].nunique()) if len(raw) else 0,
        "ann_start": str(raw["infopubldate"].min().date()) if len(raw) else None,
        "ann_end": str(raw["infopubldate"].max().date()) if len(raw) else None,
        "biz_start": str(raw["reportdate"].min().date()) if len(raw) else None,
        "biz_end": str(raw["reportdate"].max().date()) if len(raw) else None,
        "fields": list(RAW_FIELDS),
    }


def _matrix_md(today: str) -> MatrixMd:
    return MatrixMd(
        matrix_name=MATRIX_NAME,
        source_info=SourceInfo(
            matrix_source="gild.cn_fund_portfolio_detail — MF_StockPortfolioDetail",
            transform_desc=(
                "OOTV-long: all raw rows retained; index=MultiIndex(ann_date=infopubldate,"
                " biz_date=reportdate); columns keep the 13 local raw fields"
            ),
            initialized_at=today,
            updated_at=today,
            initialized_by="agent",
            version="v1",
            update_reason="full raw-state matrix for fund holding consumer-side filtering",
        ),
        raw_usage=RawUsage(
            raw_path=".data/raw/gild/cn_fund_portfolio_detail/",
            raw_fields=RAW_FIELDS,
            extract_snippet=(
                "read all yearly partitions; normalize infopubldate/reportdate; "
                "set MultiIndex(ann_date,biz_date); no fund-type or topN filtering"
            ),
        ),
        limits=Limits(
            scope="A 股公募基金 x A 股股票全量持仓明细",
            time_range="2001-12-31 - 2025-12-31",
            adjusted="不复权",
            frequency="half-year/PIT",
            known_limitations=[
                "长表型 matrix，不适合 MatrixAdapter.get_matrix 的普通宽表读取路径",
                "Q2/Q4 为半年报/年报全持仓；Q1/Q3 前十大重仓需使用 cn_fund_portfolio",
                "未披露股票不能在 matrix 层解释为 0；消费侧自行处理持仓缺失语义",
            ],
        ),
        alternatives=AlternativeRefs(
            same_type_diff_source=[],
            same_source_other=[
                {
                    "path": ".data/matrix/gild_cn_fund_portfolio_quarterly_t_leading_score.parquet",
                    "diff_desc": "研究型聚合产物，已筛主动权益并计算 T score，不是 raw-state matrix",
                },
            ],
        ),
    )


def write_matrix(raw: pd.DataFrame) -> Path:
    today = datetime.now(UTC).date().isoformat()
    out = raw.copy()
    out.index = pd.MultiIndex.from_arrays(
        [out.pop("infopubldate"), out.pop("reportdate")],
        names=["ann_date", "biz_date"],
    )
    out = out.sort_index()
    MATRIX_ROOT.mkdir(parents=True, exist_ok=True)
    path = MATRIX_ROOT / f"{MATRIX_NAME}.parquet"
    out.to_parquet(path)
    _matrix_md(today).write(MATRIX_ROOT)
    rebuild_catalog(MATRIX_ROOT)
    return path


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--dry-run", action="store_true")
    args = parser.parse_args()

    raw = _load_raw()
    for key, value in build_summary(raw).items():
        print(f"{key}: {value}")
    if args.dry_run:
        return
    print(f"wrote: {write_matrix(raw)}")


if __name__ == "__main__":
    main()
