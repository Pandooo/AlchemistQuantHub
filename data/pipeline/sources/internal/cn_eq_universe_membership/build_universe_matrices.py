"""Build per-universe daily membership matrices.

Each output is an OTV matrix (date × symbol, value=0/1).  Index universes are
keyed by RiceQuant ``order_book_id``.  The default source is GILD
``cn_eq_index_members``; RiceQuant ``rq_cn_indx_component`` remains available
as an explicit supplemental source.  Legacy pool aliases are accepted only as
input convenience and are normalized before matrix naming.
"""

from __future__ import annotations

import argparse
from pathlib import Path

import pandas as pd

from quant_core.data.adapter.catalog_builder import rebuild as rebuild_catalog
from quant_core.data.adapter.raw_to_matrix import convert
from quant_core.data.raw_layer import ParquetPartitionLoader, RawCatalog
from quant_core.data.universe import (
    RICEQUANT_ALL_MARKET_MATRIX,
    RICEQUANT_INDEX_COMPONENT_DATASET,
    RICEQUANT_INDEX_INSTRUMENT_DATASET,
    normalize_index_order_book_id,
    ricequant_index_membership_matrix_name,
)
from quant_core.data.universe_membership import build_gild_index_membership_matrix


ROOT = Path(__file__).resolve().parents[5]
MATRIX_ROOT = ROOT / ".data/matrix"
PIPELINE_REL_PATH = "data/pipeline/sources/internal/cn_eq_universe_membership/build_universe_matrices.py"
CALENDAR_MATRIX = "ricequant_cn_eq_stock_quote_1d_close"
ALL_MARKET_POOL = "all_market"
DEFAULT_GILD_POOLS = (
    "000985.XSHG",
    "932000.INDX",
    "000852.XSHG",
    "000906.XSHG",
    "000905.XSHG",
    "000300.XSHG",
    "000016.XSHG",
    "000510.XSHG",
)


def _matrix_name(pool: str) -> str:
    if pool == ALL_MARKET_POOL:
        return RICEQUANT_ALL_MARKET_MATRIX
    return ricequant_index_membership_matrix_name(pool)


def _load_calendar() -> pd.DatetimeIndex:
    path = MATRIX_ROOT / f"{CALENDAR_MATRIX}.parquet"
    if not path.exists():
        raise FileNotFoundError(f"calendar matrix 不存在: {path}")
    df = pd.read_parquet(path)
    idx = df.index
    if isinstance(idx, pd.MultiIndex):
        level = "biz_date" if "biz_date" in idx.names else idx.names[-1]
        idx = idx.get_level_values(level)
    calendar = pd.DatetimeIndex(pd.to_datetime(idx)).drop_duplicates().sort_values()
    if calendar.empty:
        raise ValueError(f"calendar matrix 为空: {CALENDAR_MATRIX}")
    return calendar


def _load_raw(dataset: str) -> pd.DataFrame:
    catalog = RawCatalog(
        registry_path=ROOT / "data/registry.yaml",
        raw_root=ROOT / ".data/raw",
    )
    spec = catalog.get(dataset)
    loader = ParquetPartitionLoader(ROOT / ".data/raw")
    return loader.load_range(spec)


def _index_display_name(order_book_id: str, instruments: pd.DataFrame | None) -> str:
    if instruments is None or instruments.empty or "order_book_id" not in instruments.columns:
        return order_book_id
    matched = instruments[instruments["order_book_id"].astype(str).str.upper() == str(order_book_id).upper()]
    if matched.empty:
        return order_book_id
    row = matched.iloc[0]
    for col in ("symbol", "abbrev_symbol"):
        if col in row and pd.notna(row[col]) and str(row[col]).strip():
            return str(row[col]).strip()
    return order_book_id


def _available_component_indices(raw: pd.DataFrame, instruments: pd.DataFrame | None = None) -> list[str]:
    if "index_id" not in raw.columns:
        raise ValueError("rq_cn_indx_component 缺字段: index_id")
    values = raw["index_id"].dropna().astype(str).unique()
    normalized = {
        normalize_index_order_book_id(value, instrument_frame=instruments)
        for value in values
        if str(value).strip()
    }
    return sorted(normalized)


def _index_component_events(raw: pd.DataFrame, index_code: str, instruments: pd.DataFrame | None = None) -> pd.DataFrame:
    required = {"index_id", "secu_code", "date"}
    missing = required - set(raw.columns)
    if missing:
        raise ValueError(f"rq_cn_indx_component 缺字段: {sorted(missing)}")

    order_book_id = normalize_index_order_book_id(index_code, strict=True, instrument_frame=instruments)
    frame = raw.loc[:, ["index_id", "secu_code", "date"]].copy()
    raw_index_ids = frame["index_id"].dropna().astype(str).unique()
    normalized_index_ids = {
        value: normalize_index_order_book_id(value, instrument_frame=instruments)
        for value in raw_index_ids
        if str(value).strip()
    }
    frame["index_id"] = frame["index_id"].astype(str).map(normalized_index_ids)
    frame = frame[frame["index_id"] == order_book_id]
    frame["date"] = pd.to_datetime(frame["date"], errors="coerce").dt.normalize()
    frame = frame.dropna(subset=["date", "secu_code"])
    if frame.empty:
        raise ValueError(f"指数 {order_book_id} 在 rq_cn_indx_component 中无成分记录")

    rows: list[dict[str, object]] = []
    previous: set[str] = set()
    for dt, sub in frame.sort_values("date").groupby("date", sort=True):
        current = {str(code) for code in sub["secu_code"].dropna()}
        for code in sorted(previous - current):
            rows.append({"date": dt, "secu_code": code, "member": 0.0})
        for code in sorted(current - previous):
            rows.append({"date": dt, "secu_code": code, "member": 1.0})
        previous = current
    events = pd.DataFrame(rows, columns=["date", "secu_code", "member"])
    if events.empty:
        raise ValueError(f"指数 {order_book_id} 无成分变更事件")
    events["date"] = pd.to_datetime(events["date"]).dt.strftime("%Y-%m-%d")
    events = events.sort_values(["date", "secu_code", "member"], kind="mergesort")
    return events.reset_index(drop=True)


def _all_market_events(raw: pd.DataFrame) -> pd.DataFrame:
    required = {"secu_code", "listed_date", "de_listed_date"}
    missing = required - set(raw.columns)
    if missing:
        raise ValueError(f"rq_cn_cs_instrument 缺字段: {sorted(missing)}")

    frame = raw.loc[:, ["secu_code", "listed_date", "de_listed_date"]].copy()
    frame["listed_date"] = pd.to_datetime(frame["listed_date"], errors="coerce").dt.normalize()
    frame["de_listed_date"] = frame["de_listed_date"].replace("0000-00-00", pd.NA)
    frame["de_listed_date"] = pd.to_datetime(frame["de_listed_date"], errors="coerce").dt.normalize()
    frame = frame.dropna(subset=["listed_date", "secu_code"])
    if frame.empty:
        raise ValueError("rq_cn_cs_instrument 中无 listed_date 记录")

    add = frame.loc[:, ["listed_date", "secu_code"]].rename(
        columns={"listed_date": "date"}
    )
    add["member"] = 1.0
    remove = (
        frame.dropna(subset=["de_listed_date"])
        .loc[:, ["de_listed_date", "secu_code"]]
        .rename(columns={"de_listed_date": "date"})
    )
    remove["member"] = 0.0
    events = pd.concat([remove, add], ignore_index=True)
    events["date"] = pd.to_datetime(events["date"]).dt.strftime("%Y-%m-%d")
    events = events.sort_values(["date", "secu_code", "member"], kind="mergesort")
    return events.reset_index(drop=True)


def _patch_md(md_path: Path) -> None:
    if not md_path.exists():
        return
    lines = md_path.read_text(encoding="utf-8").splitlines()
    for i, line in enumerate(lines):
        if line.startswith("> 上游:") and "下游:" not in line:
            lines[i] = line + " · 下游: [[matrix/catalog|Matrix catalog]]"
            break
    md_path.write_text("\n".join(lines) + "\n", encoding="utf-8")


def _convert_events(
    *,
    raw_df: pd.DataFrame,
    matrix_name: str,
    symbol_col: str,
    calendar: pd.DatetimeIndex,
    md_meta: dict[str, object],
    force: bool,
) -> None:
    matrix_path = MATRIX_ROOT / f"{matrix_name}.parquet"
    if matrix_path.exists() and not force:
        print(f"[skip] matrix exists: {matrix_name}", flush=True)
        return
    print(f"[convert] {matrix_name} events={len(raw_df):,}", flush=True)
    convert(
        raw_df=raw_df,
        matrix_name=matrix_name,
        form="OTV",
        fields_spec={
            "date_col": "date",
            "ann_date_col": "date",
            "biz_date_col": "date",
            "symbol_col": symbol_col,
            "field": "member",
            "calendar_dates": calendar,
            "fill_value": 0.0,
        },
        md_meta=md_meta,
        matrix_root=MATRIX_ROOT,
        user="codex",
        version="v2",
    )
    _patch_md(MATRIX_ROOT / f"{matrix_name}.md")


def build_index_pool(
    index_code: str,
    raw: pd.DataFrame,
    calendar: pd.DatetimeIndex,
    force: bool,
    *,
    instruments: pd.DataFrame | None = None,
) -> None:
    order_book_id = normalize_index_order_book_id(index_code, strict=True, instrument_frame=instruments)
    index_name = _index_display_name(order_book_id, instruments)
    matrix_name = _matrix_name(order_book_id)
    events = _index_component_events(raw, order_book_id, instruments=instruments)
    _convert_events(
        raw_df=events,
        matrix_name=matrix_name,
        symbol_col="secu_code",
        calendar=calendar,
        force=force,
        md_meta={
            "matrix_source": f"ricequant.cn_indx_component — {index_name} {order_book_id}",
            "update_reason": "指数池成分事实源切换到 RiceQuant index_components",
            "transform_desc": (
                "per-index OTV membership: component snapshots "
                "→ diff events (enter=1, exit=0) → trading-calendar as-of → date × symbol 0/1"
            ),
            "raw_path": ".data/raw/ricequant/cn_indx_component",
            "raw_fields": ["index_id", "secu_code", "date"],
            "extract_snippet": PIPELINE_REL_PATH,
            "scope": f"A股 {index_name} ({order_book_id}) 历史成分",
            "frequency": "1d",
            "adjusted": "不复权",
            "known_limitations": [
                "每个 RiceQuant index_components 采样日按完整成分截面解释",
                "若 raw 采样不是日频, 调仓日内变更以最近一次可见快照为准",
                f"日历锚使用 {CALENDAR_MATRIX}",
                "每个 RiceQuant 指数代码单独落 matrix, 不生成 index × symbol OOTV 超宽表",
            ],
        },
    )


def build_all_market(raw: pd.DataFrame, calendar: pd.DatetimeIndex, force: bool) -> None:
    matrix_name = _matrix_name(ALL_MARKET_POOL)
    events = _all_market_events(raw)
    _convert_events(
        raw_df=events,
        matrix_name=matrix_name,
        symbol_col="secu_code",
        calendar=calendar,
        force=force,
        md_meta={
            "matrix_source": "ricequant.cn_cs_instrument — listed_date/de_listed_date",
            "update_reason": "区间 membership 改为 as-of 构建并切换到 ricequant 日历锚",
            "transform_desc": (
                "all-market OTV membership: listed_date=1, de_listed_date=0 "
                "→ trading-calendar as-of → date × symbol 0/1"
            ),
            "raw_path": ".data/raw/ricequant/cn_cs_instrument",
            "raw_fields": ["secu_code", "listed_date", "de_listed_date", "status"],
            "extract_snippet": PIPELINE_REL_PATH,
            "scope": "A股全市场",
            "frequency": "1d",
            "adjusted": "不复权",
            "known_limitations": [
                "米筐 cn_cs_instrument 不含北交所",
                f"日历锚使用 {CALENDAR_MATRIX}",
                "de_listed_date=0000-00-00 按仍在市处理",
            ],
        },
    )


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Build per-universe A-share membership matrices."
    )
    parser.add_argument(
        "--pools",
        "--indices",
        nargs="+",
        default=None,
        help="要构建的 universe/index 列表；支持 all_market、RiceQuant 指数代码、旧别名。GILD 默认标准宽基池；RiceQuant 默认 all_market + raw 中已有全部 index_id",
    )
    parser.add_argument("--source", choices=["gild", "ricequant"], default="gild", help="membership 事实源，默认 gild")
    parser.add_argument("--force", action="store_true", help="覆盖已有 matrix")
    args = parser.parse_args()

    calendar = _load_calendar()
    requested = list(dict.fromkeys(args.pools or []))

    if args.source == "gild":
        requested = requested or list(DEFAULT_GILD_POOLS)
        for pool in requested:
            pool_key = str(pool).strip()
            if pool_key.lower() == ALL_MARKET_POOL:
                print("[skip] all_market has no GILD membership builder yet", flush=True)
                continue
            paths = build_gild_index_membership_matrix(
                pool_key,
                project_root=ROOT,
                matrix_root=MATRIX_ROOT,
                force=args.force,
                calendar=calendar,
            )
            for path in paths or []:
                print(f"[gild] {path.name}", flush=True)
        print(f"[catalog] {rebuild_catalog(MATRIX_ROOT)}", flush=True)
        return 0

    index_raw: pd.DataFrame | None = None
    instruments: pd.DataFrame | None = None
    all_market_raw: pd.DataFrame | None = None
    if not requested:
        requested = [ALL_MARKET_POOL]
        index_raw = _load_raw(RICEQUANT_INDEX_COMPONENT_DATASET)
        instruments = _load_raw(RICEQUANT_INDEX_INSTRUMENT_DATASET)
        requested.extend(_available_component_indices(index_raw, instruments))

    for pool in requested:
        pool_key = str(pool).strip()
        if pool_key.lower() == ALL_MARKET_POOL:
            if all_market_raw is None:
                all_market_raw = _load_raw("rq_cn_cs_instrument")
            build_all_market(all_market_raw, calendar, args.force)
            continue
        if index_raw is None:
            index_raw = _load_raw(RICEQUANT_INDEX_COMPONENT_DATASET)
        if instruments is None:
            instruments = _load_raw(RICEQUANT_INDEX_INSTRUMENT_DATASET)
        build_index_pool(pool_key, index_raw, calendar, args.force, instruments=instruments)

    print(f"[catalog] {rebuild_catalog(MATRIX_ROOT)}", flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
