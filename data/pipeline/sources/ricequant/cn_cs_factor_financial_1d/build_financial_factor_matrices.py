"""Build matrices from RiceQuant cn_cs_factor_financial_1d raw fields."""

from __future__ import annotations

import argparse
import json
from datetime import UTC, datetime
from pathlib import Path

import pandas as pd

from quant_core.data.matrix import MatrixBuilder


ROOT = Path(__file__).resolve().parents[5]
RAW_DIR = ROOT / ".data" / "raw" / "ricequant" / "cn_cs_factor_financial_1d"
MATRIX_ROOT = ROOT / ".data" / "matrix"
MATRIX_PREFIX = "ricequant_cn_eq_stock_financial_1d"

TARGET_FIELDS = (
    "net_profit_parent_company_mrq_0",
    "net_profit_parent_company_ttm_0",
    "operating_revenue_mrq_0",
    "cash_flow_from_operating_activities_mrq_0",
    "cash_equivalent_mrq_0",
    "dividend_amount_ttm0",
    "ebit",
    "ebitda",
    "ev_to_ebitda",
    "adjusted_earnings_per_share",
    "adjusted_fully_diluted_earnings_per_share",
    "return_on_invested_capital",
    "return_on_invested_capital_lyr",
    "return_on_invested_capital_ttm",
)


def _raw_files() -> list[Path]:
    files = sorted(RAW_DIR.glob("20*.parquet"))
    if not files:
        raise FileNotFoundError(f"missing RiceQuant raw partitions: {RAW_DIR}")
    return files


def _load_field(field: str) -> pd.DataFrame:
    frames: list[pd.DataFrame] = []
    for path in _raw_files():
        frame = pd.read_parquet(path, columns=["secu_code", "date", field])
        frames.append(frame)
    raw = pd.concat(frames, ignore_index=True)
    raw["date"] = pd.to_datetime(raw["date"], errors="coerce").dt.normalize()
    raw["secu_code"] = raw["secu_code"].astype(str)
    raw = raw.dropna(subset=["secu_code", "date"])
    return raw


def _build_one(field: str, *, dry_run: bool = False) -> dict[str, object]:
    raw = _load_field(field)
    if field not in raw.columns:
        raise ValueError(f"field not found in raw: {field}")

    duplicate_keys = int(raw.duplicated(["secu_code", "date"]).sum())
    non_null = int(raw[field].notna().sum())
    matrix_name = f"{MATRIX_PREFIX}_{field}"
    start = str(raw["date"].min().date())
    end = str(raw["date"].max().date())
    summary: dict[str, object] = {
        "field": field,
        "matrix_name": matrix_name,
        "raw_rows": int(len(raw)),
        "duplicate_keys": duplicate_keys,
        "non_null": non_null,
        "coverage": round(non_null / len(raw), 6) if len(raw) else 0.0,
        "start": start,
        "end": end,
    }
    if dry_run:
        return summary

    today = datetime.now(UTC).date().isoformat()
    MatrixBuilder(MATRIX_ROOT).build_from_raw(
        raw_df=raw,
        matrix_name=matrix_name,
        form="OTV",
        fields_spec={
            "date_col": "date",
            "ann_date_col": "date",
            "biz_date_col": "date",
            "symbol_col": "secu_code",
            "field": field,
        },
        md_meta={
            "matrix_source": "ricequant.get_factor(cn_cs_factor_financial_1d)",
            "transform_desc": "RiceQuant daily financial factor field -> OTV matrix",
            "initialized_at": today,
            "updated_at": today,
            "initialized_by": "agent",
            "update_reason": "fundamental_factor_recon RiceQuant source replacement",
            "raw_path": ".data/raw/ricequant/cn_cs_factor_financial_1d/",
            "raw_fields": ["secu_code", "date", field],
            "extract_snippet": (
                "data/pipeline/sources/ricequant/cn_cs_factor_financial_1d/"
                "build_financial_factor_matrices.py --fields "
                f"{field}"
            ),
            "scope": "A stock full market",
            "time_range": f"{start} - {end}",
            "adjusted": "not adjusted",
            "frequency": "1d",
            "known_limitations": [
                "Daily precomputed financial factors; PIT semantics follow RiceQuant get_factor implementation",
                "ann_date and biz_date both use RiceQuant factor date because this raw has no report announcement date column",
                "Units and cleaning rules follow RiceQuant factor library source fields",
            ],
        },
        user="agent",
        version="v1",
    )
    return summary


def build_matrices(fields: tuple[str, ...], *, dry_run: bool = False) -> list[dict[str, object]]:
    invalid = sorted(set(fields) - set(TARGET_FIELDS))
    if invalid:
        raise ValueError(f"unsupported fields: {invalid}")
    return [_build_one(field, dry_run=dry_run) for field in fields]


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--dry-run", action="store_true")
    parser.add_argument(
        "--fields",
        default=",".join(TARGET_FIELDS),
        help="Comma-separated field list. Defaults to all target fields.",
    )
    args = parser.parse_args()
    fields = tuple(field.strip() for field in args.fields.split(",") if field.strip())
    result = build_matrices(fields, dry_run=args.dry_run)
    print(json.dumps(result, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
