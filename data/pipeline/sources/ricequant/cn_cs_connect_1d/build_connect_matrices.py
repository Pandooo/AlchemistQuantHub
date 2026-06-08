"""Build RiceQuant stock connect raw-direct matrices."""

from __future__ import annotations

import argparse
import json
from datetime import UTC, datetime
from pathlib import Path

import pandas as pd

from quant_core.data.matrix import MatrixBuilder, rebuild_catalog


ROOT = Path(__file__).resolve().parents[5]
RAW_DIR = ROOT / ".data" / "raw" / "ricequant" / "cn_cs_connect_1d"
MATRIX_ROOT = ROOT / ".data" / "matrix"

MATRIX_PREFIX = "ricequant_cn_eq_stock_connect_1d"
BASE_COLS = ("secu_code", "trading_date")
TARGET_FIELDS = ("shares_holding", "holding_ratio", "adjusted_holding_ratio")


def _raw_paths() -> list[Path]:
    paths = [p for p in sorted(RAW_DIR.glob("*.parquet")) if p.stem.isdigit()]
    if not paths:
        raise FileNotFoundError(f"missing RiceQuant cn_cs_connect_1d parquet partitions: {RAW_DIR}")
    return paths


def _matrix_name(field: str) -> str:
    return f"{MATRIX_PREFIX}_{field}"


def _matrix_exists(field: str) -> bool:
    return (MATRIX_ROOT / f"{_matrix_name(field)}.parquet").exists()


def _validate_fields(fields: list[str]) -> list[str]:
    unknown = sorted(set(fields) - set(TARGET_FIELDS))
    if unknown:
        raise ValueError(f"unsupported fields: {unknown}; supported={list(TARGET_FIELDS)}")
    return list(dict.fromkeys(fields))


def _select_fields(requested: list[str] | None) -> list[str]:
    return _validate_fields(requested or list(TARGET_FIELDS))


def _load_raw_for_field(field: str) -> pd.DataFrame:
    frames: list[pd.DataFrame] = []
    for path in _raw_paths():
        part = pd.read_parquet(path, columns=[*BASE_COLS, field])
        if not part.empty:
            frames.append(part)
    if not frames:
        return pd.DataFrame(columns=[*BASE_COLS, field])

    raw = pd.concat(frames, ignore_index=True)
    raw["secu_code"] = raw["secu_code"].astype(str).str.strip()
    raw["trading_date"] = pd.to_datetime(raw["trading_date"], errors="coerce").dt.normalize()
    raw[field] = pd.to_numeric(raw[field], errors="coerce")
    raw = raw.dropna(subset=["secu_code", "trading_date"])
    raw = raw[raw["secu_code"].ne("")]
    raw = raw.sort_values(["secu_code", "trading_date"])
    raw = raw.drop_duplicates(["secu_code", "trading_date"], keep="last")
    return raw.reset_index(drop=True)


def build_summary(fields: list[str]) -> dict[str, object]:
    summary: dict[str, object] = {
        "raw_dir": str(RAW_DIR.relative_to(ROOT)),
        "parts": 0,
        "rows": 0,
        "stocks": 0,
        "date_start": None,
        "date_end": None,
        "fields": {},
        "targets": {},
    }
    stocks: set[str] = set()
    date_min = None
    date_max = None
    field_stats = {field: {"non_null": 0, "target": _matrix_name(field)} for field in fields}
    cols = [*BASE_COLS, *fields]

    for path in _raw_paths():
        part = pd.read_parquet(path, columns=cols)
        if part.empty:
            continue
        summary["parts"] = int(summary["parts"]) + 1
        summary["rows"] = int(summary["rows"]) + int(len(part))
        stocks.update(part["secu_code"].dropna().astype(str))
        dates = pd.to_datetime(part["trading_date"], errors="coerce")
        if dates.notna().any():
            part_min = dates.min().normalize()
            part_max = dates.max().normalize()
            date_min = part_min if date_min is None else min(date_min, part_min)
            date_max = part_max if date_max is None else max(date_max, part_max)
        for field in fields:
            field_stats[field]["non_null"] += int(part[field].notna().sum())

    summary["stocks"] = len(stocks)
    summary["date_start"] = str(date_min.date()) if date_min is not None else None
    summary["date_end"] = str(date_max.date()) if date_max is not None else None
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
        "matrix_source": f"ricequant.cn_cs_connect_1d raw-direct - {field}",
        "transform_desc": "OTV dual index (ann==biz=trading_date); direct RiceQuant stock connect field",
        "initialized_at": today,
        "updated_at": today,
        "initialized_by": "agent",
        "update_reason": "enable legacy_whf_factors_daily northbound factor replication",
        "raw_path": ".data/raw/ricequant/cn_cs_connect_1d/",
        "raw_fields": ["secu_code", "trading_date", field],
        "extract_snippet": (
            "read all yearly partitions; pivot field="
            f"{field}, ann_date=trading_date, biz_date=trading_date"
        ),
        "scope": "A 股陆股通持股汇总",
        "time_range": "",
        "adjusted": "not adjusted",
        "frequency": "1d",
        "known_limitations": [
            "RiceQuant get_stock_connect starts after stock-connect launch dates; early dates may only cover Shanghai connect names.",
            "holding_ratio fields keep RiceQuant source units and denominator definitions.",
            "This builder only creates raw-direct matrices; rolling northbound factors are computed in factor layer.",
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
        symbols = sorted(raw["secu_code"].drop_duplicates().astype(str))
        paths.extend(
            builder.build_from_raw(
                raw_df=raw,
                matrix_name=matrix_name,
                form="OTV",
                fields_spec={
                    "date_col": "trading_date",
                    "ann_date_col": "trading_date",
                    "biz_date_col": "trading_date",
                    "symbol_col": "secu_code",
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
    parser.add_argument("--force", action="store_true")
    parser.add_argument("--fields", nargs="+")
    args = parser.parse_args()

    fields = _select_fields(args.fields)
    summary = build_summary(fields)
    print(json.dumps(summary, ensure_ascii=False, indent=2))
    if args.dry_run:
        return
    for path in build_matrices(fields, force=args.force):
        print(f"wrote: {path}")


if __name__ == "__main__":
    main()

