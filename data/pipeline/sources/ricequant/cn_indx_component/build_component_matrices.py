"""Build RiceQuant index component event-state matrices."""

from __future__ import annotations

import argparse
from datetime import UTC, datetime
from pathlib import Path

import pandas as pd

from quant_core.data.matrix import MatrixBuilder
from quant_core.data.raw_layer import ParquetPartitionLoader, RawCatalog
from quant_core.data.universe import normalize_index_order_book_id
from quant_core.data.universe_membership import index_display_name


ROOT = Path(__file__).resolve().parents[5]
RAW_ROOT = ROOT / ".data" / "raw"
MATRIX_ROOT = ROOT / ".data" / "matrix"
RAW_DATASET = "rq_cn_indx_component"
INSTRUMENT_DATASET = "rq_cn_indx_instrument"
CS_INSTRUMENT_DATASET = "rq_cn_cs_instrument"
RAW_PATH = ".data/raw/ricequant/cn_indx_component/"
PIPELINE_REL_PATH = "data/pipeline/sources/ricequant/cn_indx_component/build_component_matrices.py"

MAJOR_INDICES = (
    "000300.XSHG",  # 沪深300
    "000905.XSHG",  # 中证500
    "000852.XSHG",  # 中证1000
    "000016.XSHG",  # 上证50
    "000510.XSHG",  # 中证A500
    "000906.XSHG",  # 中证800
    "000985.XSHG",  # 中证全指
    "932000.INDX",  # 中证2000
    "000001.XSHG",  # 上证综指
    "399001.XSHE",  # 深证成指
    "399006.XSHE",  # 创业板指
)

SW1_INDUSTRY_MATRIX = "ricequant_cn_eq_stock_industry_sw1_firstindustrycode"
SW1_INDEX_CODES = tuple(
    f"801{code:03d}.INDX"
    for code in list(range(10, 240, 10))
    + [710, 720, 730, 740, 750, 760, 770, 780, 790, 880, 890, 950, 960, 970, 980]
)


def _load_dataset(name: str) -> pd.DataFrame:
    catalog = RawCatalog(registry_path=ROOT / "data" / "registry.yaml", raw_root=RAW_ROOT)
    spec = catalog.get(name)
    loader = ParquetPartitionLoader(RAW_ROOT)
    return loader.load_range(spec)


def _matrix_slug(order_book_id: str) -> str:
    code, exchange = order_book_id.lower().split(".", 1)
    return f"{code}_{exchange}"


def matrix_name_for_index(order_book_id: str) -> str:
    return f"ricequant_cn_eq_stock_index_component_event_{_matrix_slug(order_book_id)}_member"


def _normalize_raw_index_ids(raw: pd.DataFrame, instruments: pd.DataFrame) -> pd.Series:
    mapping = {
        value: normalize_index_order_book_id(value, instrument_frame=instruments)
        for value in raw["index_id"].dropna().astype(str).unique()
    }
    return raw["index_id"].astype(str).map(mapping)


def _index_component_long(
    raw: pd.DataFrame,
    order_book_id: str,
    *,
    instruments: pd.DataFrame,
    symbols: list[str],
    watermark_date: pd.Timestamp | None = None,
) -> pd.DataFrame:
    required = {"index_id", "secu_code", "date"}
    missing = required - set(raw.columns)
    if missing:
        raise ValueError(f"{RAW_DATASET} 缺字段: {sorted(missing)}")

    frame = raw.loc[:, ["index_id", "secu_code", "date"]].copy()
    frame["_index_obid"] = _normalize_raw_index_ids(frame, instruments)
    frame = frame[frame["_index_obid"] == order_book_id]
    if frame.empty:
        raise ValueError(f"{order_book_id} 在 {RAW_DATASET} 中无成分记录")

    frame["date"] = pd.to_datetime(frame["date"], errors="coerce").dt.normalize()
    frame["secu_code"] = frame["secu_code"].astype(str)
    frame = frame.dropna(subset=["date", "secu_code"])
    if frame.empty:
        raise ValueError(f"{order_book_id} 成分记录日期或代码为空")

    rows: list[pd.DataFrame] = []
    symbol_set = set(symbols)
    for dt, sub in frame.sort_values("date").groupby("date", sort=True):
        members = pd.Index(sorted(set(sub["secu_code"]) & symbol_set), name="secu_code")
        if members.empty:
            continue
        rows.append(
            pd.DataFrame(
                {
                    "date": dt,
                    "secu_code": members.astype(str),
                    "member": 1.0,
                }
            )
        )
    if not rows:
        raise ValueError(f"{order_book_id} 无有效成分快照")
    out = pd.concat(rows, ignore_index=True).sort_values(["date", "secu_code"])
    if watermark_date is not None:
        watermark = pd.Timestamp(watermark_date).normalize()
        last_date = pd.Timestamp(out["date"].max()).normalize()
        if watermark > last_date:
            latest_members = out.loc[out["date"] == last_date, "secu_code"]
            terminal = pd.DataFrame(
                {
                    "date": watermark,
                    "secu_code": latest_members.astype(str).to_numpy(),
                    "member": 1.0,
                }
            )
            out = pd.concat([out, terminal], ignore_index=True)
    return out.sort_values(["date", "secu_code"]).reset_index(drop=True)


def _stock_symbols(cs_instruments: pd.DataFrame) -> list[str]:
    if "secu_code" not in cs_instruments.columns:
        raise ValueError(f"{CS_INSTRUMENT_DATASET} 缺字段: secu_code")
    return sorted(str(v) for v in cs_instruments["secu_code"].dropna().unique())


def _sw1_index_meta(instruments: pd.DataFrame) -> pd.DataFrame:
    required = {"order_book_id", "symbol", "listed_date", "de_listed_date"}
    missing = required - set(instruments.columns)
    if missing:
        raise ValueError(f"{INSTRUMENT_DATASET} 缺字段: {sorted(missing)}")

    meta = instruments.loc[
        instruments["order_book_id"].isin(SW1_INDEX_CODES),
        ["order_book_id", "symbol", "listed_date", "de_listed_date"],
    ].copy()
    if len(meta) != len(SW1_INDEX_CODES):
        found = set(meta["order_book_id"].astype(str))
        missing_codes = sorted(set(SW1_INDEX_CODES) - found)
        raise ValueError(f"RQ 指数基础信息缺少申万一级指数: {missing_codes}")
    meta["listed_date"] = pd.to_datetime(meta["listed_date"], errors="coerce").dt.normalize()
    meta["de_listed_date"] = meta["de_listed_date"].replace("0000-00-00", pd.NA)
    meta["de_listed_date"] = pd.to_datetime(meta["de_listed_date"], errors="coerce").dt.normalize()
    meta["industry_code"] = meta["order_book_id"].astype(str).str.slice(0, 6).astype("int64")
    return meta.set_index("order_book_id").sort_index()


def _active_sw1_codes(meta: pd.DataFrame, date: pd.Timestamp) -> list[str]:
    dt = pd.Timestamp(date).normalize()
    active = meta[
        (meta["listed_date"].isna() | (meta["listed_date"] <= dt))
        & (meta["de_listed_date"].isna() | (dt < meta["de_listed_date"]))
    ].copy()
    if active.empty:
        return []
    active["_priority_date"] = active["listed_date"].fillna(pd.Timestamp("1900-01-01"))
    active = active.sort_values(["_priority_date", "industry_code"])
    return [str(idx) for idx in active.index]


def _sw1_industry_snapshots(
    raw: pd.DataFrame,
    instruments: pd.DataFrame,
    symbols: list[str],
) -> tuple[pd.DataFrame, dict[str, object]]:
    required = {"index_id", "secu_code", "date"}
    missing = required - set(raw.columns)
    if missing:
        raise ValueError(f"{RAW_DATASET} 缺字段: {sorted(missing)}")

    meta = _sw1_index_meta(instruments)
    symbol_index = pd.Index([str(v) for v in symbols], name="symbol")
    symbol_set = set(symbol_index)

    frame = raw.loc[:, ["index_id", "secu_code", "date"]].copy()
    frame["_index_obid"] = _normalize_raw_index_ids(frame, instruments)
    frame = frame[frame["_index_obid"].isin(SW1_INDEX_CODES)]
    frame["date"] = pd.to_datetime(frame["date"], errors="coerce").dt.normalize()
    frame["secu_code"] = frame["secu_code"].astype(str)
    frame = frame.dropna(subset=["date", "secu_code", "_index_obid"])
    if frame.empty:
        raise ValueError(f"{RAW_DATASET} 中没有申万一级 801xxx.INDX 成分记录")

    current_members: dict[str, set[str]] = {}
    rows: list[pd.Series] = []
    duplicate_assignments = 0
    active_index_counts: list[int] = []

    for dt, day in frame.sort_values(["date", "_index_obid", "secu_code"]).groupby("date", sort=True):
        for code, sub in day.groupby("_index_obid", sort=True):
            current_members[str(code)] = set(sub["secu_code"]).intersection(symbol_set)

        assignments: dict[str, float] = {}
        active_codes = _active_sw1_codes(meta, pd.Timestamp(dt))
        active_index_counts.append(len(active_codes))
        for code in active_codes:
            members = current_members.get(code)
            if not members:
                continue
            value = float(meta.loc[code, "industry_code"])
            overlapping = set(assignments).intersection(members)
            duplicate_assignments += len(overlapping)
            for symbol in members:
                assignments[symbol] = value

        if not assignments:
            continue
        row = pd.Series(index=symbol_index, dtype="float32", name=pd.Timestamp(dt))
        row.loc[list(assignments)] = pd.Series(assignments, dtype="float32")
        rows.append(row)

    if not rows:
        raise ValueError("申万一级行业成分未生成任何有效状态快照")

    snapshots = pd.DataFrame(rows)
    snapshots.index = pd.DatetimeIndex(snapshots.index, name="date")
    snapshots = snapshots.sort_index()
    matrix = snapshots.copy()
    matrix.index = pd.MultiIndex.from_arrays(
        [matrix.index, matrix.index],
        names=["ann_date", "biz_date"],
    )
    nonnull = snapshots.notna().sum(axis=1)
    summary = {
        "matrix_name": SW1_INDUSTRY_MATRIX,
        "sw1_index_count": int(len(SW1_INDEX_CODES)),
        "event_dates": int(snapshots.index.nunique()),
        "symbols": int(len(symbol_index)),
        "start": str(snapshots.index.min().date()),
        "end": str(snapshots.index.max().date()),
        "snapshot_nonnull_min": int(nonnull.min()) if len(nonnull) else 0,
        "snapshot_nonnull_median": float(nonnull.median()) if len(nonnull) else 0.0,
        "snapshot_nonnull_max": int(nonnull.max()) if len(nonnull) else 0,
        "duplicate_assignments": int(duplicate_assignments),
        "active_index_count_min": int(min(active_index_counts)) if active_index_counts else 0,
        "active_index_count_max": int(max(active_index_counts)) if active_index_counts else 0,
    }
    return matrix, summary


def build_index_matrix(
    index_code: str,
    *,
    raw: pd.DataFrame | None = None,
    instruments: pd.DataFrame | None = None,
    symbols: list[str] | None = None,
    dry_run: bool = False,
) -> dict[str, object]:
    raw = raw if raw is not None else _load_dataset(RAW_DATASET)
    instruments = instruments if instruments is not None else _load_dataset(INSTRUMENT_DATASET)
    if symbols is None:
        symbols = _stock_symbols(_load_dataset(CS_INSTRUMENT_DATASET))

    order_book_id = normalize_index_order_book_id(index_code, strict=True, instrument_frame=instruments)
    display_name = index_display_name(order_book_id, instruments)
    matrix_name = matrix_name_for_index(order_book_id)
    watermark_date = pd.to_datetime(raw["date"], errors="coerce").max()
    long_df = _index_component_long(
        raw,
        order_book_id,
        instruments=instruments,
        symbols=symbols,
        watermark_date=watermark_date,
    )
    dates = pd.to_datetime(long_df["date"])
    summary = {
        "index": order_book_id,
        "display_name": display_name,
        "matrix_name": matrix_name,
        "event_dates": int(dates.nunique()),
        "long_rows": int(len(long_df)),
        "symbols": int(len(symbols)),
        "start": str(dates.min().date()),
        "end": str(dates.max().date()),
        "watermark": str(pd.Timestamp(watermark_date).date()) if pd.notna(watermark_date) else None,
    }
    if dry_run:
        return summary

    today = datetime.now(UTC).date().isoformat()
    MatrixBuilder(MATRIX_ROOT).build_from_raw(
        raw_df=long_df,
        matrix_name=matrix_name,
        form="OTV",
        fields_spec={
            "date_col": "date",
            "ann_date_col": "date",
            "biz_date_col": "date",
            "symbol_col": "secu_code",
            "field": "member",
            "symbols": symbols,
        },
        md_meta={
            "matrix_source": f"ricequant.index_components — {display_name} {order_book_id}",
            "transform_desc": (
                "event_state_snapshot: per-index complete component snapshots "
                "-> event-date stock membership state"
            ),
            "initialized_at": today,
            "updated_at": today,
            "initialized_by": "agent",
            "update_reason": "RiceQuant index_components 事件型 raw 构建主要指数成分变动 matrix",
            "raw_path": RAW_PATH,
            "raw_fields": ["index_id", "secu_code", "date", "event_type", "create_tm"],
            "extract_snippet": PIPELINE_REL_PATH,
            "scope": f"A股 {display_name} ({order_book_id}) 历史成分；列为 RiceQuant A 股股票全集",
            "time_range": f"{summary['start']} - {summary['end']}",
            "adjusted": "不复权",
            "frequency": "event_state_snapshot",
            "known_limitations": [
                "每个事件日来自 RiceQuant index_components 的完整成分集合",
                "若指数最后成分变化早于 raw 水位日, matrix 在 raw 水位日重复最新完整快照以避免 stale 误报",
                "matrix 值 1 表示成员；NaN 表示该事件日显式非成员",
                "index 为成分事件日期, 不是日频交易日",
                "消费端应使用 MatrixAdapter.load_state_panel 或 state_at 做 row-level as-of 展开",
            ],
        },
        user="agent",
        version="v1",
    )
    return summary


def build_sw1_industry_matrix(
    *,
    raw: pd.DataFrame | None = None,
    instruments: pd.DataFrame | None = None,
    symbols: list[str] | None = None,
    dry_run: bool = False,
) -> dict[str, object]:
    raw = raw if raw is not None else _load_dataset(RAW_DATASET)
    instruments = instruments if instruments is not None else _load_dataset(INSTRUMENT_DATASET)
    if symbols is None:
        symbols = _stock_symbols(_load_dataset(CS_INSTRUMENT_DATASET))

    matrix_df, summary = _sw1_industry_snapshots(raw, instruments, symbols)
    if dry_run:
        return summary

    today = datetime.now(UTC).date().isoformat()
    MatrixBuilder(MATRIX_ROOT).build_base_frame(
        matrix_df=matrix_df,
        matrix_name=SW1_INDUSTRY_MATRIX,
        md_meta={
            "matrix_source": "ricequant.index_components — 申万一级行业指数 801xxx.INDX",
            "matrix_class": "source_normalized",
            "derivation": (
                "source_normalized: filter RiceQuant cn_indx_component to SW1 first-level "
                "industry indices; maintain each industry index complete component state; "
                "combine active SW1 indices by event date into stock -> 801xxx industry code."
            ),
            "transform_desc": (
                "event_state_snapshot: SW1 industry-index component snapshots "
                "-> event-date stock firstindustrycode state"
            ),
            "initialized_at": today,
            "updated_at": today,
            "initialized_by": "agent",
            "update_reason": "使用 RiceQuant index_components 替换 Gild 申万一级行业成分",
            "raw_path": RAW_PATH,
            "raw_fields": ["index_id", "secu_code", "date", "event_type", "create_tm"],
            "extract_snippet": PIPELINE_REL_PATH,
            "scope": "A股全市场申万一级行业归属；列为 RiceQuant A 股股票全集",
            "time_range": f"{summary['start']} - {summary['end']}",
            "adjusted": "not applicable",
            "frequency": "event_state_snapshot",
            "known_limitations": [
                "ann_date=biz_date=RiceQuant index_components 快照日期；供应商未提供独立公告日。",
                "只使用 801010-801230、801710-801790、801880、801890、801950-801980 等申万一级行业指数。",
                "同一股票若在同一事件日落入多个 active 一级行业，按较新发布行业指数代码覆盖；summary 记录 duplicate_assignments。",
                "matrix 值为申万一级行业指数数字代码，如 801010.0；NaN 表示该事件日无 active 行业状态。",
                "消费端应使用 MatrixAdapter.load_state_panel/state_at 做 row-level as-of 展开。",
            ],
        },
        user="agent",
        version="v1",
    )
    return summary


def build_many(indices: list[str], *, dry_run: bool = False) -> list[dict[str, object]]:
    raw = _load_dataset(RAW_DATASET)
    instruments = _load_dataset(INSTRUMENT_DATASET)
    symbols = _stock_symbols(_load_dataset(CS_INSTRUMENT_DATASET))
    return [
        build_index_matrix(
            index_code,
            raw=raw,
            instruments=instruments,
            symbols=symbols,
            dry_run=dry_run,
        )
        for index_code in indices
    ]


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--index", action="append", dest="indices", help="RiceQuant index order_book_id; 可重复")
    parser.add_argument("--sw1-industry", action="store_true", help="构建申万一级行业成分归属 matrix")
    parser.add_argument("--dry-run", action="store_true")
    args = parser.parse_args()

    if args.sw1_industry:
        summary = build_sw1_industry_matrix(dry_run=args.dry_run)
        for key, value in summary.items():
            print(f"{key}: {value}")
        return

    indices = args.indices or list(MAJOR_INDICES)
    summaries = build_many(indices, dry_run=args.dry_run)
    for idx, summary in enumerate(summaries):
        for key, value in summary.items():
            print(f"{key}: {value}")
        if idx != len(summaries) - 1:
            print("")


if __name__ == "__main__":
    main()
