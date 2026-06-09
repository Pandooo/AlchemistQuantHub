"""Build Gild stock valuation daily matrices."""

from __future__ import annotations

import argparse
from datetime import UTC, datetime
from pathlib import Path

import pandas as pd

from quant_core.data.matrix import MatrixBuilder


ROOT = Path(__file__).resolve().parents[5]
RAW_DIR = ROOT / ".data" / "raw" / "gild" / "cn_eq_stock_valuation_1d"
MATRIX_ROOT = ROOT / ".data" / "matrix"

FIELDS = {
    "totalmv": "gild_cn_eq_stock_valuation_1d_totalmv",
    "negotiablemv": "gild_cn_eq_stock_valuation_1d_negotiablemv",
    "pe": "gild_cn_eq_stock_valuation_1d_pe",
    "pb": "gild_cn_eq_stock_valuation_1d_pb",
    "dividendratio": "gild_cn_eq_stock_valuation_1d_dividendratio",
}


def _load_raw() -> pd.DataFrame:
    paths = [
        p
        for p in sorted(RAW_DIR.glob("*.parquet"))
        if p.stem.isdigit() and int(p.stem) <= 2026
    ]
    if not paths:
        raise FileNotFoundError(f"missing parquet files: {RAW_DIR}")
    cols = ["secucode", "tradingday", *FIELDS.keys()]
    frames = []
    for path in paths:
        part = pd.read_parquet(path, columns=cols)
        if not part.empty:
            frames.append(part)
    if not frames:
        return pd.DataFrame(columns=cols)
    df = pd.concat(frames, ignore_index=True)
    df["secucode"] = df["secucode"].astype(str).str.zfill(6)
    df["tradingday"] = pd.to_datetime(df["tradingday"], errors="coerce").dt.normalize()
    for field in FIELDS:
        df[field] = pd.to_numeric(df[field], errors="coerce")
    return df.dropna(subset=["secucode", "tradingday"])


def build_summary(raw: pd.DataFrame) -> dict[str, object]:
    return {
        "rows": int(len(raw)),
        "stocks": int(raw["secucode"].nunique()) if len(raw) else 0,
        "start": str(raw["tradingday"].min().date()) if len(raw) else None,
        "end": str(raw["tradingday"].max().date()) if len(raw) else None,
        "fields": list(FIELDS),
    }


def _md_meta(field: str, today: str) -> dict[str, object]:
    return {
        "matrix_source": f"gild.cn_eq_stock_valuation_1d — {field}",
        "transform_desc": f"OTV dual-index pivot tradingday x secucode -> {field}",
        "initialized_at": today,
        "updated_at": today,
        "initialized_by": "agent",
        "update_reason": "refresh stale valuation matrix for TEAM fund T factor",
        "raw_path": ".data/raw/gild/cn_eq_stock_valuation_1d/",
        "raw_fields": ["secucode", "tradingday", field],
        "extract_snippet": f"read all yearly partitions <= 2026; pivot field={field}",
        "scope": "A 股全市场",
        "time_range": "",
        "adjusted": "不复权",
        "frequency": "1d",
        "known_limitations": [
            "聚源原始单位为元",
            "2027 future placeholder partition excluded",
            "双 index (ann_date,biz_date), 行情类 ann==biz",
        ],
    }


def write_matrices(raw: pd.DataFrame) -> list[Path]:
    today = datetime.now(UTC).date().isoformat()
    paths: list[Path] = []
    symbols = sorted(raw["secucode"].drop_duplicates().astype(str))
    for field, matrix_name in FIELDS.items():
        paths.extend(
            MatrixBuilder(MATRIX_ROOT).build_from_raw(
                raw_df=raw,
                matrix_name=matrix_name,
                form="OTV",
                fields_spec={
                    "date_col": "tradingday",
                    "ann_date_col": "tradingday",
                    "biz_date_col": "tradingday",
                    "symbol_col": "secucode",
                    "field": field,
                    "symbols": symbols,
                },
                md_meta=_md_meta(field, today),
                user="agent",
                version="v2",
            )
        )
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
