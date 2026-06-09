"""Build GoGoal stock forecast-adjust count matrices from landed raw partitions."""

from __future__ import annotations

import argparse
import json
from datetime import UTC, datetime
from pathlib import Path

import pandas as pd

from quant_core.data.matrix import MatrixBuilder, rebuild_catalog


ROOT = Path(__file__).resolve().parents[5]
RAW_DIR = ROOT / ".data" / "raw" / "gogoal" / "stat_forecast_adjust_num"
MATRIX_ROOT = ROOT / ".data" / "matrix"
MATRIX_PREFIX = "gogoal_cn_eq_stock_forecast_adjust_num"
BASE_COLS = ("stock_code", "con_date", "con_year")
DEFAULT_FIELDS = ("up_num_q", "down_num_q")
ALL_FIELDS = (
    "up_num_w",
    "up_num_m",
    "up_num_q",
    "down_num_w",
    "down_num_m",
    "down_num_q",
)


def _raw_paths() -> list[Path]:
    paths = [path for path in sorted(RAW_DIR.glob("*.parquet")) if path.stem.isdigit()]
    if not paths:
        raise FileNotFoundError(f"missing GoGoal stat_forecast_adjust_num partitions: {RAW_DIR}")
    return paths


def _matrix_name(field: str) -> str:
    return f"{MATRIX_PREFIX}_{field}"


def _matrix_exists(field: str) -> bool:
    return (MATRIX_ROOT / f"{_matrix_name(field)}.parquet").exists()


def _select_fields(requested: list[str] | None) -> list[str]:
    fields = list(requested or DEFAULT_FIELDS)
    unknown = sorted(set(fields) - set(ALL_FIELDS))
    if unknown:
        raise ValueError(f"unsupported fields: {unknown}; supported={list(ALL_FIELDS)}")
    return list(dict.fromkeys(fields))


def _load_raw_for_field(field: str) -> pd.DataFrame:
    cols = list(BASE_COLS) + [field]
    frames: list[pd.DataFrame] = []
    for path in _raw_paths():
        part = pd.read_parquet(path, columns=cols)
        if not part.empty:
            frames.append(part)
    if not frames:
        return pd.DataFrame(columns=cols)
    raw = pd.concat(frames, ignore_index=True)
    raw["stock_code"] = raw["stock_code"].astype(str).str.strip()
    raw["con_date"] = pd.to_datetime(raw["con_date"], errors="coerce").dt.normalize()
    raw["con_year"] = pd.to_numeric(raw["con_year"], errors="coerce")
    raw[field] = pd.to_numeric(raw[field], errors="coerce")
    raw = raw.dropna(subset=["stock_code", "con_date", "con_year"])
    raw = raw[raw["stock_code"].ne("")]
    raw = raw.drop_duplicates(["stock_code", "con_year", "con_date"], keep="last")
    return raw.sort_values(["stock_code", "con_year", "con_date"]).reset_index(drop=True)


def _md_meta(field: str, today: str) -> dict[str, object]:
    return {
        "matrix_source": f"gogoal.stat_forecast_adjust_num by con_year - {field}",
        "transform_desc": (
            "OTV PIT event: ann=con_date, biz=con_year-12-31; "
            f"direct forecast adjust count field={field}"
        ),
        "initialized_at": today,
        "updated_at": today,
        "initialized_by": "agent",
        "update_reason": "legacy WHF PEPS adjustment factor candidate smoke validation",
        "raw_path": ".data/raw/gogoal/stat_forecast_adjust_num/",
        "raw_fields": ["stock_code", "con_date", "con_year", field],
        "extract_snippet": (
            "read all yearly partitions; sort by stock_code,con_year,con_date; "
            f"pivot field={field}, ann_date=con_date, biz_date=con_year-12-31"
        ),
        "scope": "A 股全市场 GoGoal forecast adjust count",
        "time_range": "",
        "adjusted": "不复权",
        "frequency": "1d/by_year",
        "known_limitations": [
            "matrix 保留 con_year 业务期；具体 FY 选择由消费端按复现公式处理。",
            "该表为 GoGoal 派生统计报告数，不等同于 rpt_earnings_adjust 明细。",
            "不在 matrix 层做报告期过滤、机构去重或因子聚合。",
        ],
    }


def build_matrices(fields: list[str], *, force: bool = False) -> list[Path]:
    today = datetime.now(UTC).date().isoformat()
    builder = MatrixBuilder(MATRIX_ROOT)
    paths: list[Path] = []
    skipped: list[str] = []
    for field in fields:
        matrix_name = _matrix_name(field)
        if _matrix_exists(field) and not force:
            skipped.append(matrix_name)
            continue
        raw = _load_raw_for_field(field)
        if raw.empty:
            raise ValueError(f"empty raw after load for field={field}")
        symbols = sorted(raw["stock_code"].drop_duplicates().astype(str))
        paths.extend(
            builder.build_from_raw(
                raw_df=raw,
                matrix_name=matrix_name,
                form="OTV",
                fields_spec={
                    "date_col": "con_date",
                    "ann_date_col": "con_date",
                    "biz_date_col": "con_year",
                    "biz_date_is_year": True,
                    "symbol_col": "stock_code",
                    "field": field,
                    "symbols": symbols,
                },
                md_meta=_md_meta(field, today),
                user="agent",
                version="v1",
            )
        )
        print(f"built: {matrix_name} rows={len(raw)} symbols={len(symbols)}")
    if skipped:
        print(json.dumps({"skipped_existing": skipped}, ensure_ascii=False, indent=2))
    if paths:
        rebuild_catalog(MATRIX_ROOT)
    return paths


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--fields", nargs="+")
    parser.add_argument("--force", action="store_true")
    args = parser.parse_args()
    fields = _select_fields(args.fields)
    for path in build_matrices(fields, force=args.force):
        print(f"wrote: {path}")


if __name__ == "__main__":
    main()
