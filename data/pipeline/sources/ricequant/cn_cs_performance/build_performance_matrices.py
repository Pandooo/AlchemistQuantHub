"""Build RiceQuant performance express raw-direct matrices."""

from __future__ import annotations

import argparse
import json
from datetime import UTC, datetime
from pathlib import Path

import pandas as pd

from quant_core.data.matrix import MatrixBuilder, rebuild_catalog


ROOT = Path(__file__).resolve().parents[5]
RAW_DIR = ROOT / ".data" / "raw" / "ricequant" / "cn_cs_performance"
MATRIX_ROOT = ROOT / ".data" / "matrix"

FIELD_SPECS = {
    "np_parent_owners": {
        "matrix": "ricequant_cn_eq_stock_performance_event_np_parent_owners",
        "desc": "RiceQuant performance express parent-company net profit",
    },
    "operating_revenue": {
        "matrix": "ricequant_cn_eq_stock_performance_event_operating_revenue",
        "desc": "RiceQuant performance express operating revenue",
    },
    "operating_profit": {
        "matrix": "ricequant_cn_eq_stock_performance_event_operating_profit",
        "desc": "RiceQuant performance express operating profit",
    },
}


def _raw_paths() -> list[Path]:
    paths = [p for p in sorted(RAW_DIR.glob("*.parquet")) if p.stem.isdigit()]
    if not paths:
        raise FileNotFoundError(f"missing RiceQuant cn_cs_performance parquet partitions: {RAW_DIR}")
    return paths


def _select_fields(fields: list[str] | None) -> list[str]:
    selected = fields or list(FIELD_SPECS)
    unknown = sorted(set(selected) - set(FIELD_SPECS))
    if unknown:
        raise ValueError(f"unsupported fields: {unknown}; supported={list(FIELD_SPECS)}")
    return list(dict.fromkeys(selected))


def _load_field(field: str) -> pd.DataFrame:
    cols = ["secu_code", "info_date", "end_date", "rice_create_tm", field]
    frames: list[pd.DataFrame] = []
    for path in _raw_paths():
        part = pd.read_parquet(path, columns=cols)
        if not part.empty:
            frames.append(part)
    if not frames:
        return pd.DataFrame(columns=cols)

    raw = pd.concat(frames, ignore_index=True)
    raw["secu_code"] = raw["secu_code"].astype(str).str.strip()
    raw["info_date"] = pd.to_datetime(raw["info_date"], errors="coerce").dt.normalize()
    raw["end_date"] = pd.to_datetime(raw["end_date"], errors="coerce").dt.normalize()
    raw["rice_create_tm"] = pd.to_datetime(raw["rice_create_tm"], errors="coerce")
    raw[field] = pd.to_numeric(raw[field], errors="coerce")
    raw = raw.dropna(subset=["secu_code", "info_date", "end_date"])
    raw = raw[raw["secu_code"].ne("")]
    return raw.sort_values(["secu_code", "end_date", "info_date", "rice_create_tm"]).reset_index(drop=True)


def _matrix_exists(field: str) -> bool:
    return (MATRIX_ROOT / f"{FIELD_SPECS[field]['matrix']}.parquet").exists()


def _md_meta(field: str, today: str) -> dict[str, object]:
    return {
        "matrix_source": f"ricequant.cn_cs_performance — {field}",
        "transform_desc": "OTV PIT event: ann=info_date, biz=end_date, direct performance express field",
        "initialized_at": today,
        "updated_at": today,
        "initialized_by": "agent",
        "update_reason": "replace WHF FAST factor temporary Gild fallback with RiceQuant primary source",
        "raw_path": ".data/raw/ricequant/cn_cs_performance/",
        "raw_fields": ["secu_code", "info_date", "end_date", "rice_create_tm", field],
        "extract_snippet": (
            "read all yearly partitions; sort by secu_code,end_date,info_date,rice_create_tm; "
            f"pivot field={field}"
        ),
        "scope": "A 股财务快报披露股票",
        "time_range": "",
        "adjusted": "not adjusted",
        "frequency": "event/PIT",
        "known_limitations": [
            "财务快报为披露事件，非全市场完整截面。",
            "不在 matrix 层与正式财报或业绩预告合并；消费端按复现公式决定覆盖顺序。",
            "同一 ann_date/biz_date/symbol 多条记录按排序后的最后一条保留。",
        ],
    }


def build_summary(fields: list[str]) -> dict[str, object]:
    summary: dict[str, object] = {"fields": {}, "targets": {}}
    for field in fields:
        raw = _load_field(field)
        summary["fields"][field] = {
            "raw_rows": int(len(raw)),
            "non_null": int(raw[field].notna().sum()) if field in raw else 0,
            "symbols": int(raw["secu_code"].nunique()) if len(raw) else 0,
            "ann_start": str(raw["info_date"].min().date()) if len(raw) else None,
            "ann_end": str(raw["info_date"].max().date()) if len(raw) else None,
            "biz_start": str(raw["end_date"].min().date()) if len(raw) else None,
            "biz_end": str(raw["end_date"].max().date()) if len(raw) else None,
        }
        summary["targets"][field] = {
            "matrix": FIELD_SPECS[field]["matrix"],
            "exists": _matrix_exists(field),
            "default_action": "skip_existing" if _matrix_exists(field) else "build",
        }
    return summary


def build_matrices(fields: list[str], *, force: bool = False) -> list[Path]:
    today = datetime.now(UTC).date().isoformat()
    builder = MatrixBuilder(MATRIX_ROOT)
    paths: list[Path] = []
    skipped: list[str] = []
    for field in fields:
        matrix_name = str(FIELD_SPECS[field]["matrix"])
        if _matrix_exists(field) and not force:
            skipped.append(matrix_name)
            continue
        raw = _load_field(field)
        if raw.empty:
            raise ValueError(f"empty raw after load for field={field}")
        symbols = sorted(raw["secu_code"].drop_duplicates().astype(str))
        paths.extend(
            builder.build_from_raw(
                raw_df=raw,
                matrix_name=matrix_name,
                form="OTV",
                fields_spec={
                    "date_col": "info_date",
                    "ann_date_col": "info_date",
                    "biz_date_col": "end_date",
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
    print(json.dumps(build_summary(fields), ensure_ascii=False, indent=2))
    if args.dry_run:
        return
    for path in build_matrices(fields, force=args.force):
        print(f"wrote: {path}")


if __name__ == "__main__":
    main()

