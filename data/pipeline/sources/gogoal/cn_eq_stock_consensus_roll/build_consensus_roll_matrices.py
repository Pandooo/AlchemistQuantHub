"""Build GoGoal stock rolling consensus raw-direct matrices."""

from __future__ import annotations

import argparse
import json
from datetime import UTC, datetime
from pathlib import Path

import pandas as pd

from quant_core.data.matrix import MatrixBuilder, rebuild_catalog


ROOT = Path(__file__).resolve().parents[5]
RAW_DIR = ROOT / ".data" / "raw" / "gogoal" / "consensus_roll"
MATRIX_ROOT = ROOT / ".data" / "matrix"

MATRIX_PREFIX = "gogoal_cn_eq_stock_consensus_roll_raw_1d"
BASE_COLS = ("stock_code", "con_date")

EXISTING_FIELDS = ("con_np_roll",)
DEFAULT_FIELDS = ("con_eps_roll",)
OPTIONAL_FIELDS = (
    "con_or_roll",
    "con_na_roll",
    "con_pb_roll",
    "con_ps_roll",
    "con_pe_roll",
    "con_peg_roll",
    "con_roe_roll",
    "con_npcgrate_2y_roll",
    "con_or_yoy_roll",
    "con_np_yoy_roll",
)
ALL_FIELDS = EXISTING_FIELDS + DEFAULT_FIELDS + OPTIONAL_FIELDS


def _raw_paths() -> list[Path]:
    paths = [p for p in sorted(RAW_DIR.glob("*.parquet")) if p.stem.isdigit()]
    if not paths:
        raise FileNotFoundError(f"missing GoGoal consensus_roll parquet partitions: {RAW_DIR}")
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


def _select_fields(requested: list[str] | None, *, include_existing: bool) -> list[str]:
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
        if not part.empty:
            frames.append(part)
    if not frames:
        return pd.DataFrame(columns=cols)

    raw = pd.concat(frames, ignore_index=True)
    raw["stock_code"] = raw["stock_code"].astype(str).str.strip()
    raw["con_date"] = pd.to_datetime(raw["con_date"], errors="coerce").dt.normalize()
    raw[field] = pd.to_numeric(raw[field], errors="coerce")
    raw = raw.dropna(subset=["stock_code", "con_date"])
    raw = raw[raw["stock_code"].ne("")]
    return raw.sort_values(["stock_code", "con_date"]).reset_index(drop=True)


def build_summary(fields: list[str]) -> dict[str, object]:
    summary: dict[str, object] = {
        "raw_dir": str(RAW_DIR.relative_to(ROOT)),
        "parts": 0,
        "rows": 0,
        "stocks": 0,
        "con_date_start": None,
        "con_date_end": None,
        "fields": {},
        "targets": {},
    }
    stocks: set[str] = set()
    date_min = None
    date_max = None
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
        if dates.notna().any():
            part_min = dates.min().normalize()
            part_max = dates.max().normalize()
            date_min = part_min if date_min is None else min(date_min, part_min)
            date_max = part_max if date_max is None else max(date_max, part_max)
        for field in fields:
            field_stats[field]["non_null"] += int(part[field].notna().sum())

    summary["stocks"] = len(stocks)
    summary["con_date_start"] = str(date_min.date()) if date_min is not None else None
    summary["con_date_end"] = str(date_max.date()) if date_max is not None else None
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
        "matrix_source": f"gogoal.consensus_roll raw-direct - {field}",
        "transform_desc": "OTV dual index (ann==biz=con_date); direct supplier rolling consensus field",
        "initialized_at": today,
        "updated_at": today,
        "initialized_by": "agent",
        "update_reason": "enable legacy_whf_factors_daily rolling consensus factor replication",
        "raw_path": ".data/raw/gogoal/consensus_roll/",
        "raw_fields": ["stock_code", "con_date", field],
        "extract_snippet": (
            f"read all yearly partitions; pivot field={field}, "
            "ann_date=con_date, biz_date=con_date"
        ),
        "scope": "A 股全市场 GoGoal 滚动一致预期",
        "time_range": "",
        "adjusted": "不复权",
        "frequency": "1d",
        "known_limitations": [
            "字段本身是供应商 consensus_roll 结果；消费端若需滚动变化率，在因子层实现。",
            "同一 con_date/symbol 多条记录按 raw 排序后的最后一条保留。",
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
                    "biz_date_col": "con_date",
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
