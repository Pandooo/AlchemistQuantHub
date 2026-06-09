"""Build Wind stock valuation daily matrices."""

from __future__ import annotations

import argparse
from datetime import UTC, datetime
from pathlib import Path

import pandas as pd

from quant_core.data.matrix import MatrixBuilder


ROOT = Path(__file__).resolve().parents[5]
RAW_DIR = ROOT / ".data" / "raw" / "wind" / "cn_eq_stock_valinfo"
MATRIX_ROOT = ROOT / ".data" / "matrix"

FIELDS = {
    "s_val_mv": "wind_cn_eq_stock_valinfo_1d_s_val_mv",
    "s_dq_mv": "wind_cn_eq_stock_valinfo_1d_s_dq_mv",
    "s_val_pe_ttm": "wind_cn_eq_stock_valinfo_1d_s_val_pe_ttm",
    "s_val_pb_new": "wind_cn_eq_stock_valinfo_1d_s_val_pb_new",
    "s_price_div_dps": "wind_cn_eq_stock_valinfo_1d_s_price_div_dps",
    "net_incr_cash_cash_equ_ttm": "wind_cn_eq_stock_valinfo_1d_net_incr_cash_cash_equ_ttm",
    "net_profit_parent_comp_ttm": "wind_cn_eq_stock_valinfo_1d_net_profit_parent_comp_ttm",
    "oper_rev_ttm": "wind_cn_eq_stock_valinfo_1d_oper_rev_ttm",
}


def _raw_paths() -> list[Path]:
    paths = [
        path
        for path in sorted(RAW_DIR.glob("*.parquet"))
        if path.stem.isdigit() and int(path.stem) <= datetime.now(UTC).year
    ]
    if not paths:
        raise FileNotFoundError(f"missing parquet files: {RAW_DIR}")
    return paths


def _load_raw() -> pd.DataFrame:
    cols = ["wind_code", "trade_dt", *FIELDS.keys()]
    frames: list[pd.DataFrame] = []
    for path in _raw_paths():
        part = pd.read_parquet(path, columns=cols)
        if not part.empty:
            frames.append(part)
    if not frames:
        return pd.DataFrame(columns=cols)

    df = pd.concat(frames, ignore_index=True)
    df["wind_code"] = df["wind_code"].astype(str).str.upper()
    df["trade_dt"] = pd.to_datetime(df["trade_dt"], errors="coerce").dt.normalize()
    for field in FIELDS:
        df[field] = pd.to_numeric(df[field], errors="coerce")
    return df.dropna(subset=["wind_code", "trade_dt"])


def build_summary(raw: pd.DataFrame) -> dict[str, object]:
    return {
        "rows": int(len(raw)),
        "stocks": int(raw["wind_code"].nunique()) if len(raw) else 0,
        "start": str(raw["trade_dt"].min().date()) if len(raw) else None,
        "end": str(raw["trade_dt"].max().date()) if len(raw) else None,
        "fields": list(FIELDS),
    }


def _md_meta(field: str, today: str) -> dict[str, object]:
    return {
        "matrix_source": f"wind.cn_eq_stock_valinfo — {field}",
        "transform_desc": f"OTV dual-index pivot trade_dt x wind_code -> {field}",
        "initialized_at": today,
        "updated_at": today,
        "initialized_by": "agent",
        "update_reason": "TEAM strict Wind data repair",
        "raw_path": ".data/raw/wind/cn_eq_stock_valinfo/",
        "raw_fields": ["wind_code", "trade_dt", field],
        "extract_snippet": f"read all yearly partitions <= current year; pivot field={field}",
        "scope": "A 股全市场",
        "time_range": "",
        "adjusted": "不复权",
        "frequency": "1d",
        "known_limitations": [
            "Wind 供应商估值衍生字段直落, 不做跨源融合或业务筛选",
            "行情估值类双 index 为 ann_date == biz_date == trade_dt",
            "Wind 个股估值不是新研究默认主源, 主要用于严格复现和供应商口径对齐",
        ],
        "same_type_diff_source": [
            {
                "path": ".data/matrix/gild_cn_eq_stock_valuation_1d_totalmv.parquet",
                "diff_desc": "Gild 总市值字段, 供应商口径不同",
            },
            {
                "path": ".data/matrix/ricequant_cn_eq_stock_valuation_1d_market_cap.parquet",
                "diff_desc": "RiceQuant 总市值字段, 平台默认 A 股估值源",
            },
        ],
    }


def write_matrices(raw: pd.DataFrame) -> list[Path]:
    today = datetime.now(UTC).date().isoformat()
    paths: list[Path] = []
    symbols = sorted(raw["wind_code"].drop_duplicates().astype(str))
    for field, matrix_name in FIELDS.items():
        paths.extend(
            MatrixBuilder(MATRIX_ROOT).build_from_raw(
                raw_df=raw,
                matrix_name=matrix_name,
                form="OTV",
                fields_spec={
                    "date_col": "trade_dt",
                    "ann_date_col": "trade_dt",
                    "biz_date_col": "trade_dt",
                    "symbol_col": "wind_code",
                    "field": field,
                    "symbols": symbols,
                },
                md_meta=_md_meta(field, today),
                user="agent",
                version="v1",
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
