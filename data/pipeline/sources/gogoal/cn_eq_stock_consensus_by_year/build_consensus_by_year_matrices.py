"""Build GoGoal stock consensus by-year matrices from landed raw partitions."""

from __future__ import annotations

import argparse
import json
from datetime import UTC, datetime
from pathlib import Path

import pandas as pd

from quant_core.data.matrix import MatrixBuilder, rebuild_catalog


ROOT = Path(__file__).resolve().parents[5]
RAW_DIR = ROOT / ".data" / "raw" / "gogoal" / "consensus"
MATRIX_ROOT = ROOT / ".data" / "matrix"

MATRIX_PREFIX = "gogoal_cn_eq_stock_consensus_by_year"
BASE_COLS = ("stock_code", "con_date", "con_year")

EXISTING_FIELDS = (
    "con_np_type",
    "con_np_yoy",
    "con_or_yoy",
)

DEFAULT_FIELDS = (
    "con_np",
    "con_eps",
    "con_or",
    "con_na",
    "con_pe",
    "con_pb",
    "con_ps",
    "con_roe",
    "con_peg",
    "con_npcgrate_2y",
    "con_npgrate_1w",
    "con_npgrate_4w",
    "con_npgrate_13w",
    "con_npgrate_26w",
    "con_npgrate_52w",
    "con_or_type",
    "con_eps_type",
)

ALL_FIELDS = EXISTING_FIELDS + DEFAULT_FIELDS


def _raw_paths() -> list[Path]:
    paths = [p for p in sorted(RAW_DIR.glob("*.parquet")) if p.stem.isdigit()]
    if not paths:
        raise FileNotFoundError(f"missing GoGoal consensus parquet partitions: {RAW_DIR}")
    return paths


def _matrix_name(field: str) -> str:
    return f"{MATRIX_PREFIX}_{field}"


def _matrix_exists(field: str) -> bool:
    return (MATRIX_ROOT / f"{_matrix_name(field)}.parquet").exists()


def _validate_fields(fields: list[str]) -> list[str]:
    unknown = sorted(set(fields) - set(ALL_FIELDS))
    if unknown:
        raise ValueError(f"unsupported fields: {unknown}; supported={list(ALL_FIELDS)}")
    return fields


def _select_fields(
    requested: list[str] | None,
    *,
    include_existing: bool,
) -> list[str]:
    if requested:
        fields = requested
    elif include_existing:
        fields = list(ALL_FIELDS)
    else:
        fields = list(DEFAULT_FIELDS)
    return _validate_fields(list(dict.fromkeys(fields)))


def _load_raw_for_field(field: str) -> pd.DataFrame:
    cols = list(BASE_COLS) + [field]
    frames: list[pd.DataFrame] = []
    for path in _raw_paths():
        part = pd.read_parquet(path, columns=cols)
        if part.empty:
            continue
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
    return raw.sort_values(["stock_code", "con_year", "con_date"]).reset_index(drop=True)


def build_summary(fields: list[str]) -> dict[str, object]:
    summary: dict[str, object] = {
        "raw_dir": str(RAW_DIR.relative_to(ROOT)),
        "parts": 0,
        "rows": 0,
        "stocks": 0,
        "con_date_start": None,
        "con_date_end": None,
        "con_year_start": None,
        "con_year_end": None,
        "fields": {},
        "targets": {},
    }
    stocks: set[str] = set()
    con_date_min = None
    con_date_max = None
    con_year_min = None
    con_year_max = None
    field_stats = {field: {"non_null": 0, "target": _matrix_name(field)} for field in fields}
    cols = list(BASE_COLS) + fields

    for path in _raw_paths():
        part = pd.read_parquet(path, columns=cols)
        if part.empty:
            continue
        summary["parts"] = int(summary["parts"]) + 1
        summary["rows"] = int(summary["rows"]) + int(len(part))
        stocks.update(part["stock_code"].dropna().astype(str))
        dates = pd.to_datetime(part["con_date"], errors="coerce")
        years = pd.to_numeric(part["con_year"], errors="coerce")
        if dates.notna().any():
            part_min = dates.min().normalize()
            part_max = dates.max().normalize()
            con_date_min = part_min if con_date_min is None else min(con_date_min, part_min)
            con_date_max = part_max if con_date_max is None else max(con_date_max, part_max)
        if years.notna().any():
            year_min = int(years.min())
            year_max = int(years.max())
            con_year_min = year_min if con_year_min is None else min(con_year_min, year_min)
            con_year_max = year_max if con_year_max is None else max(con_year_max, year_max)
        for field in fields:
            field_stats[field]["non_null"] += int(part[field].notna().sum())

    summary["stocks"] = len(stocks)
    summary["con_date_start"] = str(con_date_min.date()) if con_date_min is not None else None
    summary["con_date_end"] = str(con_date_max.date()) if con_date_max is not None else None
    summary["con_year_start"] = con_year_min
    summary["con_year_end"] = con_year_max
    summary["fields"] = field_stats
    summary["targets"] = {
        field: {
            "matrix": _matrix_name(field),
            "exists": _matrix_exists(field),
            "default_action": "skip_existing" if _matrix_exists(field) else "build",
        }
        for field in fields
    }
    return summary


def _md_meta(field: str, today: str) -> dict[str, object]:
    return {
        "matrix_source": f"gogoal.consensus raw-state by con_year - {field}",
        "transform_desc": (
            "OTV PIT event: ann=con_date, biz=con_year-12-31; "
            "direct consensus field, no FY0/FY1/FY2 filtering"
        ),
        "initialized_at": today,
        "updated_at": today,
        "initialized_by": "agent",
        "update_reason": "enable legacy_whf_factors_daily consensus factor replication",
        "raw_path": ".data/raw/gogoal/consensus/",
        "raw_fields": ["stock_code", "con_date", "con_year", field],
        "extract_snippet": (
            "read all yearly partitions; sort by stock_code,con_year,con_date; "
            f"pivot field={field}, ann_date=con_date, biz_date=con_year-12-31"
        ),
        "scope": "A 股全市场 GoGoal 一致预期",
        "time_range": "",
        "adjusted": "不复权",
        "frequency": "1d/by_year",
        "known_limitations": [
            "matrix 保留 con_year 业务期；FY0/FY1/FY2 选择由消费端按旧公式处理",
            "同一 ann_date/biz_date/symbol 多条记录按 raw 排序后的最后一条保留",
            "不在 matrix 层做财报实际值或 Wind/RQ 一致预期替代",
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
    parser.add_argument("--dry-run", action="store_true")
    parser.add_argument("--include-existing", action="store_true")
    parser.add_argument("--force", action="store_true")
    parser.add_argument("--fields", nargs="+")
    args = parser.parse_args()

    fields = _select_fields(args.fields, include_existing=args.include_existing)
    summary = build_summary(fields)
    print(json.dumps(summary, ensure_ascii=False, indent=2))
    if args.dry_run:
        return
    for path in build_matrices(fields, force=args.force):
        print(f"wrote: {path}")


if __name__ == "__main__":
    main()
