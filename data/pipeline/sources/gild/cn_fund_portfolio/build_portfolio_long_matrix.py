"""Build full long-form matrix for Gild key fund portfolio raw."""

from __future__ import annotations

import argparse
from datetime import UTC, datetime
from pathlib import Path

import pandas as pd

from quant_core.data.matrix import MatrixBuilder


ROOT = Path(__file__).resolve().parents[5]
RAW_DIR = ROOT / ".data" / "raw" / "gild" / "cn_fund_portfolio"
MATRIX_ROOT = ROOT / ".data" / "matrix"
MATRIX_NAME = "gild_cn_fund_portfolio_ootv_long"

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
    paths = [path for path in sorted(RAW_DIR.glob("*.parquet")) if path.stem.isdigit()]
    if not paths:
        raise FileNotFoundError(f"missing parquet files: {RAW_DIR}")
    return paths


def _load_raw() -> pd.DataFrame:
    frames: list[pd.DataFrame] = []
    for path in _raw_paths():
        part = pd.read_parquet(path, columns=RAW_FIELDS)
        if not part.empty:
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


def _matrix_meta(today: str) -> dict[str, object]:
    return {
        "matrix_source": "gild.cn_fund_portfolio — MF_KeyStockPortfolio",
        "matrix_class": "raw_state",
        "transform_desc": (
            "OOTV-long: all raw rows retained; index=MultiIndex(ann_date=infopubldate, "
            "biz_date=reportdate); columns keep the 13 local raw fields"
        ),
        "initialized_at": today,
        "updated_at": today,
        "initialized_by": "agent",
        "update_reason": "full raw-state matrix for key fund holding consumer-side filtering",
        "raw_path": ".data/raw/gild/cn_fund_portfolio/",
        "raw_fields": RAW_FIELDS,
        "extract_snippet": (
            "read all yearly partitions; normalize infopubldate/reportdate; "
            "set MultiIndex(ann_date,biz_date); no fund-type, topN, or stock filtering"
        ),
        "scope": "A 股公募基金 x A 股股票季报前十大持仓披露",
        "adjusted": "不复权",
        "frequency": "quarterly/PIT",
        "known_limitations": [
            "长表型 matrix，不适合 MatrixAdapter.get_matrix 的普通宽表读取路径",
            "Q1/Q3 与 Q2/Q4 均为季报前十大重仓披露，不是半年报/年报全持仓",
            "基金类型、主动权益筛选、初始基金筛选、topN、聚合、季度均价乘法均在消费侧实现",
            "未披露股票不能在 matrix 层解释为 0；消费侧自行处理持仓缺失语义",
        ],
        "same_type_diff_source": [
            {
                "path": ".data/matrix/gild_cn_fund_portfolio_detail_ootv_long.parquet",
                "diff_desc": "Gild 半年报/年报全持仓明细长表",
            },
            {
                "path": ".data/matrix/wind_cn_fund_stock_portfolio_ootv_long.parquet",
                "diff_desc": "Wind 公募基金股票持仓长表",
            },
        ],
        "same_source_other": [],
    }


def write_matrix(raw: pd.DataFrame) -> Path:
    today = datetime.now(UTC).date().isoformat()
    out = raw.copy()
    out.index = pd.MultiIndex.from_arrays(
        [out.pop("infopubldate"), out.pop("reportdate")],
        names=["ann_date", "biz_date"],
    )
    out = out.sort_index()
    return MatrixBuilder(MATRIX_ROOT).build_base_frame(
        matrix_df=out,
        matrix_name=MATRIX_NAME,
        md_meta=_matrix_meta(today),
        user="agent",
        version="v1",
    )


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
