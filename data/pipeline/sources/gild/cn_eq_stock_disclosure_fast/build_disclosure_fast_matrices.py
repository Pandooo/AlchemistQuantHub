"""Build Gild disclosure event matrices for WHF FAST factor replication."""

from __future__ import annotations

import argparse
import json
from datetime import UTC, datetime
from pathlib import Path

import pandas as pd

from quant_core.data.matrix import MatrixBuilder, rebuild_catalog


ROOT = Path(__file__).resolve().parents[5]
RAW_ROOT = ROOT / ".data" / "raw" / "gild"
MATRIX_ROOT = ROOT / ".data" / "matrix"

EXPRESS_DIR = RAW_ROOT / "cn_eq_stock_express"
FORECAST_DIR = RAW_ROOT / "cn_eq_stock_forecast"

EXPRESS_FIELDS = {
    "express_npparentcompanyowners": {
        "field": "npparentcompanyowners",
        "matrix": "gild_cn_eq_stock_express_event_npparentcompanyowners",
        "desc": "Gild performance express parent-company net profit event value",
    },
    "express_operatingrevenue": {
        "field": "operatingrevenue",
        "matrix": "gild_cn_eq_stock_express_event_operatingrevenue",
        "desc": "Gild performance express operating revenue event value",
    },
    "express_operatingprofit": {
        "field": "operatingprofit",
        "matrix": "gild_cn_eq_stock_express_event_operatingprofit",
        "desc": "Gild performance express operating profit event value",
    },
}

FORECAST_FIELDS = {
    "forecast_object10_eprofitfloor": {
        "field": "eprofitfloor",
        "matrix": "gild_cn_eq_stock_forecast_object10_eprofitfloor",
        "desc": "Gild performance forecast object=10 cumulative profit lower bound",
    },
}

ALL_FIELDS = {**EXPRESS_FIELDS, **FORECAST_FIELDS}


def _raw_paths(raw_dir: Path) -> list[Path]:
    paths = [p for p in sorted(raw_dir.glob("*.parquet")) if p.stem.isdigit()]
    if not paths:
        raise FileNotFoundError(f"missing parquet partitions: {raw_dir}")
    return paths


def _stock_suffix_from_market(secumarket: object, code: str) -> str:
    market = str(secumarket).strip()
    if market in {"83", "83.0"}:
        return "SH"
    if market in {"90", "90.0"}:
        return "SZ"
    return "SH" if code.startswith(("6", "9")) else "SZ"


def _stock_suffix_from_exchange(exchange: object, code: str) -> str:
    value = str(exchange).strip().upper()
    if value in {"SH", "SZ"}:
        return value
    return "SH" if code.startswith(("6", "9")) else "SZ"


def _format_symbol(code: object, suffix: str) -> str:
    return f"{str(code).strip().zfill(6)}.{suffix}"


def _load_express_field(field: str) -> pd.DataFrame:
    cols = ["secucode", "secumarket", "infopubldate", "enddate", "ifnew", "jsid", field]
    frames: list[pd.DataFrame] = []
    for path in _raw_paths(EXPRESS_DIR):
        part = pd.read_parquet(path, columns=cols)
        if part.empty:
            continue
        frames.append(part)
    if not frames:
        return pd.DataFrame(columns=["symbol", "infopubldate", "enddate", field])

    raw = pd.concat(frames, ignore_index=True)
    raw["secucode"] = raw["secucode"].astype(str).str.strip().str.zfill(6)
    raw["symbol"] = [
        _format_symbol(code, _stock_suffix_from_market(market, code))
        for code, market in zip(raw["secucode"], raw["secumarket"], strict=False)
    ]
    raw["infopubldate"] = pd.to_datetime(raw["infopubldate"], errors="coerce").dt.normalize()
    raw["enddate"] = pd.to_datetime(raw["enddate"], errors="coerce").dt.normalize()
    raw["ifnew"] = pd.to_numeric(raw["ifnew"], errors="coerce")
    raw["jsid"] = pd.to_numeric(raw["jsid"], errors="coerce")
    raw[field] = pd.to_numeric(raw[field], errors="coerce")
    raw = raw.dropna(subset=["symbol", "infopubldate", "enddate"])
    return raw.sort_values(["symbol", "enddate", "infopubldate", "ifnew", "jsid"]).reset_index(drop=True)


def _load_forecast_object10_field(field: str) -> pd.DataFrame:
    cols = ["secucode", "exchange", "infopubldate", "enddate", "forecastobject", field]
    frames: list[pd.DataFrame] = []
    for path in _raw_paths(FORECAST_DIR):
        part = pd.read_parquet(path, columns=cols)
        if part.empty:
            continue
        frames.append(part)
    if not frames:
        return pd.DataFrame(columns=["symbol", "infopubldate", "enddate", "forecastobject", field])

    raw = pd.concat(frames, ignore_index=True)
    raw["forecastobject"] = pd.to_numeric(raw["forecastobject"], errors="coerce")
    raw = raw[raw["forecastobject"].eq(10.0)].copy()
    raw["secucode"] = raw["secucode"].astype(str).str.strip().str.zfill(6)
    raw["symbol"] = [
        _format_symbol(code, _stock_suffix_from_exchange(exchange, code))
        for code, exchange in zip(raw["secucode"], raw["exchange"], strict=False)
    ]
    raw["infopubldate"] = pd.to_datetime(raw["infopubldate"], errors="coerce").dt.normalize()
    raw["enddate"] = pd.to_datetime(raw["enddate"], errors="coerce").dt.normalize()
    raw[field] = pd.to_numeric(raw[field], errors="coerce")
    raw = raw.dropna(subset=["symbol", "infopubldate", "enddate"])
    return raw.sort_values(["symbol", "enddate", "infopubldate"]).reset_index(drop=True)


def _load_field(alias: str) -> pd.DataFrame:
    spec = ALL_FIELDS[alias]
    if alias.startswith("express_"):
        return _load_express_field(str(spec["field"]))
    return _load_forecast_object10_field(str(spec["field"]))


def _matrix_exists(alias: str) -> bool:
    return (MATRIX_ROOT / f"{ALL_FIELDS[alias]['matrix']}.parquet").exists()


def _md_meta(alias: str, today: str) -> dict[str, object]:
    spec = ALL_FIELDS[alias]
    field = str(spec["field"])
    if alias.startswith("express_"):
        return {
            "matrix_source": f"gild.cn_eq_stock_express — {field}",
            "transform_desc": "OTV PIT event: ann=infopubldate, biz=enddate, direct express disclosure field",
            "initialized_at": today,
            "updated_at": today,
            "initialized_by": "agent",
            "update_reason": "enable legacy_whf_factors_daily FAST factor smoke replication",
            "raw_path": ".data/raw/gild/cn_eq_stock_express/",
            "raw_fields": ["secucode", "secumarket", "infopubldate", "enddate", "ifnew", "jsid", field],
            "extract_snippet": (
                "read all yearly partitions; convert secucode/secumarket to ticker suffix; "
                f"sort by symbol,enddate,infopubldate,ifnew,jsid; pivot field={field}"
            ),
            "scope": "A 股全市场业绩快报披露股票",
            "time_range": "",
            "adjusted": "不复权",
            "frequency": "event/PIT",
            "known_limitations": [
                "业绩快报为自愿披露事件，非全市场完整截面",
                "不在 matrix 层与正式财报合并；消费端按复现公式决定报告期选择和缺失处理",
                "同一 ann_date/biz_date/symbol 多条记录按排序后的最后一条保留",
            ],
        }
    return {
        "matrix_source": f"gild.cn_eq_stock_forecast — forecastobject=10 {field}",
        "transform_desc": (
            "OTV PIT event: ann=infopubldate, biz=enddate, filter forecastobject=10 cumulative profit"
        ),
        "initialized_at": today,
        "updated_at": today,
        "initialized_by": "agent",
        "update_reason": "enable legacy_whf_factors_daily NoticeNPMin factor smoke replication",
        "raw_path": ".data/raw/gild/cn_eq_stock_forecast/",
        "raw_fields": ["secucode", "exchange", "infopubldate", "enddate", "forecastobject", field],
        "extract_snippet": (
            "read all yearly partitions; keep forecastobject=10; convert secucode/exchange to ticker suffix; "
            f"sort by symbol,enddate,infopubldate; pivot field={field}"
        ),
        "scope": "A 股全市场业绩预告 forecastobject=10",
        "time_range": "",
        "adjusted": "不复权",
        "frequency": "event/PIT",
        "known_limitations": [
            "业绩预告为事件披露，非全市场完整截面",
            "仅保留 forecastobject=10 累计利润，未混入季度利润、收入、EPS 或扣非对象",
            "不在 matrix 层与正式财报或业绩快报合并；消费端按复现公式决定报告期选择和缺失处理",
        ],
    }


def build_summary(aliases: list[str]) -> dict[str, object]:
    summary: dict[str, object] = {"fields": {}, "targets": {}}
    for alias in aliases:
        field = str(ALL_FIELDS[alias]["field"])
        raw = _load_field(alias)
        non_null = int(raw[field].notna().sum()) if field in raw else 0
        summary["fields"][alias] = {
            "raw_rows": int(len(raw)),
            "non_null": non_null,
            "symbols": int(raw["symbol"].nunique()) if len(raw) else 0,
            "ann_start": str(raw["infopubldate"].min().date()) if len(raw) else None,
            "ann_end": str(raw["infopubldate"].max().date()) if len(raw) else None,
            "biz_start": str(raw["enddate"].min().date()) if len(raw) else None,
            "biz_end": str(raw["enddate"].max().date()) if len(raw) else None,
        }
        summary["targets"][alias] = {
            "matrix": ALL_FIELDS[alias]["matrix"],
            "exists": _matrix_exists(alias),
            "default_action": "skip_existing" if _matrix_exists(alias) else "build",
        }
    return summary


def build_matrices(aliases: list[str], *, force: bool = False) -> list[Path]:
    today = datetime.now(UTC).date().isoformat()
    builder = MatrixBuilder(MATRIX_ROOT)
    paths: list[Path] = []
    skipped: list[str] = []

    for alias in aliases:
        matrix_name = str(ALL_FIELDS[alias]["matrix"])
        if _matrix_exists(alias) and not force:
            skipped.append(matrix_name)
            continue
        field = str(ALL_FIELDS[alias]["field"])
        raw = _load_field(alias)
        if raw.empty:
            raise ValueError(f"empty raw after load for alias={alias}")
        symbols = sorted(raw["symbol"].drop_duplicates().astype(str))
        paths.extend(
            builder.build_from_raw(
                raw_df=raw,
                matrix_name=matrix_name,
                form="OTV",
                fields_spec={
                    "date_col": "infopubldate",
                    "ann_date_col": "infopubldate",
                    "biz_date_col": "enddate",
                    "symbol_col": "symbol",
                    "field": field,
                    "symbols": symbols,
                },
                md_meta=_md_meta(alias, today),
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


def _parse_aliases(raw: str | None) -> list[str]:
    if not raw:
        return list(ALL_FIELDS)
    aliases = [item.strip() for item in raw.split(",") if item.strip()]
    unknown = sorted(set(aliases) - set(ALL_FIELDS))
    if unknown:
        raise ValueError(f"unsupported fields: {unknown}; supported={sorted(ALL_FIELDS)}")
    return list(dict.fromkeys(aliases))


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--dry-run", action="store_true")
    parser.add_argument("--force", action="store_true")
    parser.add_argument("--fields", help="Comma-separated field aliases. Defaults to all fields.")
    args = parser.parse_args()

    aliases = _parse_aliases(args.fields)
    summary = build_summary(aliases)
    print(json.dumps(summary, ensure_ascii=False, indent=2))
    if args.dry_run:
        return
    for path in build_matrices(aliases, force=args.force):
        print(f"wrote: {path}")


if __name__ == "__main__":
    main()
