"""Build per-universe daily membership matrices.

Each output is an OTV matrix (date × symbol, value=0/1). The builder keeps
one universe per matrix so sparse index-member intervals never become a wide
OOTV table with columns=(index, symbol).
"""

from __future__ import annotations

import argparse
from pathlib import Path

import pandas as pd

from quant_core.data.adapter.catalog_builder import rebuild as rebuild_catalog
from quant_core.data.adapter.raw_to_matrix import convert
from quant_core.data.raw_layer import ParquetPartitionLoader, RawCatalog


ROOT = Path(__file__).resolve().parents[5]
MATRIX_ROOT = ROOT / ".data/matrix"
PIPELINE_REL_PATH = "data/pipeline/sources/internal/cn_eq_universe_membership/build_universe_matrices.py"
CALENDAR_MATRIX = "ricequant_cn_eq_stock_quote_1d_close"

INDEX_POOLS: dict[str, tuple[str, str]] = {
    "csi_all": ("000985", "中证全指"),
    "hs300": ("000300", "沪深300"),
    "csi500": ("000905", "中证500"),
    "csi1000": ("000852", "中证1000"),
}
ALL_MARKET_POOL = "all_market"
DEFAULT_POOLS = (ALL_MARKET_POOL, *INDEX_POOLS)


def _matrix_name(pool: str) -> str:
    if pool == ALL_MARKET_POOL:
        return "ricequant_cn_eq_stock_universe_1d_all_market_member"
    return f"gild_cn_eq_stock_universe_1d_{pool}_member"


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


def _index_member_events(raw: pd.DataFrame, index_code: str) -> pd.DataFrame:
    required = {"indexcode", "stockcode", "indate", "outdate"}
    missing = required - set(raw.columns)
    if missing:
        raise ValueError(f"gild_cn_eq_index_members 缺字段: {sorted(missing)}")

    frame = raw.loc[:, ["indexcode", "stockcode", "indate", "outdate"]].copy()
    frame["indexcode"] = frame["indexcode"].astype(str).str.split(".").str[0].str.zfill(6)
    frame = frame[frame["indexcode"] == str(index_code).zfill(6)]
    frame["indate"] = pd.to_datetime(frame["indate"], errors="coerce").dt.normalize()
    frame["outdate"] = pd.to_datetime(frame["outdate"], errors="coerce").dt.normalize()
    frame = frame.dropna(subset=["indate", "stockcode"])
    if frame.empty:
        raise ValueError(f"指数 {index_code} 在 cn_eq_index_members 中无成分记录")

    add = frame.loc[:, ["indate", "stockcode"]].rename(columns={"indate": "date"})
    add["member"] = 1.0
    remove = (
        frame.dropna(subset=["outdate"])
        .loc[:, ["outdate", "stockcode"]]
        .rename(columns={"outdate": "date"})
    )
    remove["member"] = 0.0
    events = pd.concat([remove, add], ignore_index=True)
    events["date"] = pd.to_datetime(events["date"]).dt.strftime("%Y-%m-%d")
    events = events.sort_values(["date", "stockcode", "member"], kind="mergesort")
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


def build_index_pool(pool: str, raw: pd.DataFrame, calendar: pd.DatetimeIndex, force: bool) -> None:
    index_code, index_name = INDEX_POOLS[pool]
    matrix_name = _matrix_name(pool)
    events = _index_member_events(raw, index_code)
    _convert_events(
        raw_df=events,
        matrix_name=matrix_name,
        symbol_col="stockcode",
        calendar=calendar,
        force=force,
        md_meta={
            "matrix_source": f"gild.cn_eq_index_members — {index_name} {index_code}",
            "update_reason": "区间 membership 改为 as-of 构建并切换到 ricequant 日历锚",
            "transform_desc": (
                "per-universe OTV membership: interval events "
                "(indate=1, outdate=0) → trading-calendar as-of → date × symbol 0/1"
            ),
            "raw_path": ".data/raw/gild/cn_eq_index_members",
            "raw_fields": ["indexcode", "stockcode", "indate", "outdate", "flag"],
            "extract_snippet": PIPELINE_REL_PATH,
            "scope": f"A股 {index_name} 历史成分",
            "frequency": "1d",
            "adjusted": "不复权",
            "known_limitations": [
                "成分区间按 indate <= T < outdate 解释",
                f"日历锚使用 {CALENDAR_MATRIX}",
                "每个 universe 单独落 matrix, 不生成 index × symbol OOTV 超宽表",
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
        nargs="+",
        default=list(DEFAULT_POOLS),
        choices=list(DEFAULT_POOLS),
        help="要构建的 universe 列表",
    )
    parser.add_argument("--force", action="store_true", help="覆盖已有 matrix")
    args = parser.parse_args()

    calendar = _load_calendar()
    pools = list(dict.fromkeys(args.pools))

    index_raw: pd.DataFrame | None = None
    all_market_raw: pd.DataFrame | None = None
    for pool in pools:
        if pool == ALL_MARKET_POOL:
            if all_market_raw is None:
                all_market_raw = _load_raw("rq_cn_cs_instrument")
            build_all_market(all_market_raw, calendar, args.force)
            continue
        if index_raw is None:
            index_raw = _load_raw("gild_cn_eq_index_members")
        build_index_pool(pool, index_raw, calendar, args.force)

    print(f"[catalog] {rebuild_catalog(MATRIX_ROOT)}", flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
