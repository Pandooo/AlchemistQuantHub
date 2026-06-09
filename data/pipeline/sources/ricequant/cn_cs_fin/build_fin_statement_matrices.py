"""Build raw-direct matrices from RiceQuant cn_cs_fin statement fields."""

from __future__ import annotations

import argparse
import json
from datetime import UTC, datetime
from pathlib import Path

import pandas as pd

from quant_core.data.matrix import MatrixBuilder, rebuild_catalog


ROOT = Path(__file__).resolve().parents[5]
RAW_ROOT = ROOT / ".data" / "raw" / "ricequant" / "cn_cs_fin"
MATRIX_ROOT = ROOT / ".data" / "matrix"

STATEMENT_LABELS = {
    "bs": "balance sheet",
    "is": "income statement",
    "cf": "cash flow statement",
}


def _raw_dir(statement: str) -> Path:
    if statement not in STATEMENT_LABELS:
        raise ValueError(f"unsupported statement={statement!r}; choose from {sorted(STATEMENT_LABELS)}")
    return RAW_ROOT / statement / "ALL"


def _raw_files(statement: str) -> list[Path]:
    files = sorted(_raw_dir(statement).glob("20*.parquet"))
    if not files:
        raise FileNotFoundError(f"missing RiceQuant cn_cs_fin raw partitions: {_raw_dir(statement)}")
    return files


def _quarter_to_end(series: pd.Series) -> pd.Series:
    text = series.astype(str).str.lower()
    year = text.str.extract(r"(\d{4})", expand=False).astype("Int64")
    qnum = text.str.extract(r"q([1-4])", expand=False).astype("Int64")
    month = qnum.map({1: 3, 2: 6, 3: 9, 4: 12}).astype("Int64")
    dates = pd.to_datetime(
        pd.DataFrame({"year": year, "month": month, "day": 1}),
        errors="coerce",
    )
    return dates + pd.offsets.MonthEnd(0)


def _available_columns(statement: str) -> set[str]:
    first = _raw_files(statement)[0]
    return set(pd.read_parquet(first).columns)


def _load_field(statement: str, field: str) -> pd.DataFrame:
    required = ["secu_code", "quarter", "info_date", field]
    available = _available_columns(statement)
    missing = [col for col in required if col not in available]
    if missing:
        raise ValueError(f"{statement}/ALL missing columns {missing}; field={field!r}")

    frames: list[pd.DataFrame] = []
    for path in _raw_files(statement):
        frames.append(pd.read_parquet(path, columns=required))
    raw = pd.concat(frames, ignore_index=True)
    raw["info_date"] = pd.to_datetime(raw["info_date"], errors="coerce").dt.normalize()
    raw["quarter_end"] = _quarter_to_end(raw["quarter"])
    raw["secu_code"] = raw["secu_code"].astype(str)
    raw = raw.dropna(subset=["secu_code", "info_date", "quarter_end"])
    raw = raw.drop_duplicates(["secu_code", "quarter_end", "info_date"], keep="last")
    return raw[["secu_code", "info_date", "quarter_end", field]]


def _matrix_name(statement: str, field: str) -> str:
    return f"ricequant_cn_eq_stock_fin_{statement}_all_{field}"


def build_matrix(statement: str, field: str, *, force: bool = False) -> dict[str, object]:
    matrix_name = _matrix_name(statement, field)
    parquet_path = MATRIX_ROOT / f"{matrix_name}.parquet"
    if parquet_path.exists() and not force:
        return {
            "field": field,
            "statement": statement,
            "matrix_name": matrix_name,
            "skipped": True,
            "reason": "exists",
        }

    raw = _load_field(statement, field)
    non_null = int(raw[field].notna().sum())
    today = datetime.now(UTC).date().isoformat()
    start = str(raw["quarter_end"].min().date()) if not raw.empty else ""
    end = str(raw["quarter_end"].max().date()) if not raw.empty else ""
    MatrixBuilder(MATRIX_ROOT).build_from_raw(
        raw_df=raw,
        matrix_name=matrix_name,
        form="OTV",
        fields_spec={
            "date_col": "info_date",
            "ann_date_col": "info_date",
            "biz_date_col": "quarter_end",
            "symbol_col": "secu_code",
            "field": field,
        },
        md_meta={
            "matrix_source": f"ricequant.cn_cs_fin/{statement}/ALL - {field}",
            "transform_desc": (
                "OTV dual index PIT: ann=info_date, biz=quarter-end, "
                f"value={field}"
            ),
            "initialized_at": today,
            "updated_at": today,
            "initialized_by": "agent",
            "update_reason": "legacy WHF factor reconstruction field coverage",
            "raw_path": f".data/raw/ricequant/cn_cs_fin/{statement}/ALL/",
            "raw_fields": ["secu_code", "quarter", "info_date", field],
            "extract_snippet": (
                "data/pipeline/sources/ricequant/cn_cs_fin/"
                f"build_fin_statement_matrices.py --statement {statement} --fields {field}"
            ),
            "scope": "A stock full market financial statement PIT events",
            "time_range": f"{start} - {end}",
            "adjusted": "not adjusted",
            "frequency": "1q",
            "known_limitations": [
                "保留 RiceQuant cn_cs_fin ALL 全版本 PIT；info_date 为可见日期。",
                "quarter 字段按季度末沉淀为 biz_date。",
                "matrix 只保存供应商 raw 字段状态；TTM、单季差分、同比和组合公式必须在消费端计算。",
            ],
        },
        user="agent",
        version="v1",
    )
    return {
        "field": field,
        "statement": statement,
        "matrix_name": matrix_name,
        "raw_rows": int(len(raw)),
        "non_null": non_null,
        "coverage": round(non_null / len(raw), 6) if len(raw) else 0.0,
        "start": start,
        "end": end,
        "skipped": False,
    }


def build_matrices(statement: str, fields: list[str], *, force: bool = False) -> list[dict[str, object]]:
    if not fields:
        raise ValueError("fields cannot be empty")
    result = [build_matrix(statement, field, force=force) for field in fields]
    rebuild_catalog(MATRIX_ROOT)
    return result


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--statement", choices=sorted(STATEMENT_LABELS), required=True)
    parser.add_argument("--fields", nargs="+", required=True)
    parser.add_argument("--force", action="store_true")
    args = parser.parse_args()
    result = build_matrices(args.statement, args.fields, force=args.force)
    print(json.dumps(result, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
