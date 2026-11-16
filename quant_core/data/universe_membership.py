"""Universe membership 事件生成 helpers。

deterministic ``raw -> 事件长表`` 转换, 供 ``matrix/<source>/cn_eq_stock_universe_membership.py``
的 ``BaseMatrix`` 类 (ricequant / gild) 复用: matrix 构建落盘统一走 class-base
``MatrixRunner``, 本模块不再持有落盘 / build 入口 —— 原
``build_*_membership_matrix`` / ``convert_membership_events`` 已随 class 化退役
(2026-07-03), 逻辑真搬进各 BaseMatrix 类的 ``build()``。

本模块不 fetch raw; raw 更新仍由各 ``data/pipeline/sources/*`` 源管线负责。
Index universe key 保持 RiceQuant ``order_book_id`` 格式。
"""

from __future__ import annotations

from pathlib import Path

import pandas as pd

from quant_core.data.matrix import MatrixAdapter, rebuild_catalog
from quant_core.data.raw_layer import ParquetPartitionLoader, RawCatalog
from quant_core.data.universe import normalize_index_order_book_id

CALENDAR_MATRIX = "ricequant_cn_eq_stock_quote_1d_close"


def default_project_root() -> Path:
    return Path(__file__).resolve().parents[2]


def load_raw_dataset(dataset: str, *, project_root: Path | None = None) -> pd.DataFrame:
    root = Path(project_root) if project_root is not None else default_project_root()
    catalog = RawCatalog(
        raw_root=root / ".data/raw",
    )
    spec = catalog.get(dataset)
    loader = ParquetPartitionLoader(root / ".data/raw")
    return loader.load_range(spec)


def load_calendar(
    *,
    project_root: Path | None = None,
    matrix_root: Path | None = None,
) -> pd.DatetimeIndex:
    root = Path(project_root) if project_root is not None else default_project_root()
    mroot = Path(matrix_root) if matrix_root is not None else root / ".data/matrix"
    df = MatrixAdapter(mroot, code_style="wind", auto_update=False).get_matrix(
        CALENDAR_MATRIX,
        warn_stale=False,
    )
    idx = df.index
    if isinstance(idx, pd.MultiIndex):
        level = "biz_date" if "biz_date" in idx.names else idx.names[-1]
        idx = idx.get_level_values(level)
    calendar = pd.DatetimeIndex(pd.to_datetime(idx)).drop_duplicates().sort_values()
    if calendar.empty:
        raise ValueError(f"calendar matrix 为空: {CALENDAR_MATRIX}")
    return calendar


def index_display_name(order_book_id: str, instruments: pd.DataFrame | None) -> str:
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


def available_component_indices(raw: pd.DataFrame, instruments: pd.DataFrame | None = None) -> list[str]:
    if "index_id" not in raw.columns:
        raise ValueError("rq_cn_indx_component 缺字段: index_id")
    values = raw["index_id"].dropna().astype(str).unique()
    normalized = {
        normalize_index_order_book_id(value, instrument_frame=instruments)
        for value in values
        if str(value).strip()
    }
    return sorted(normalized)


def index_component_events(
    raw: pd.DataFrame,
    index_code: str,
    *,
    instruments: pd.DataFrame | None = None,
) -> pd.DataFrame:
    required = {"index_id", "secu_code", "date"}
    missing = required - set(raw.columns)
    if missing:
        raise ValueError(f"rq_cn_indx_component 缺字段: {sorted(missing)}")

    order_book_id = normalize_index_order_book_id(index_code, strict=True, instrument_frame=instruments)
    target_code = order_book_id.split(".", 1)[0].zfill(6)
    frame = raw.loc[:, ["index_id", "secu_code", "date"]].copy()
    raw_index = frame["index_id"].astype(str).str.strip()
    raw_code = raw_index.str.split(".", n=1).str[0].str.zfill(6)
    frame = frame[raw_code == target_code]
    if not frame.empty:
        normalized = {
            value: normalize_index_order_book_id(value, instrument_frame=instruments)
            for value in frame["index_id"].dropna().astype(str).unique()
        }
        frame["index_id"] = frame["index_id"].astype(str).map(normalized)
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
    return events.sort_values(["date", "secu_code", "member"], kind="mergesort").reset_index(drop=True)


def all_market_events(raw: pd.DataFrame) -> pd.DataFrame:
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

    add = frame.loc[:, ["listed_date", "secu_code"]].rename(columns={"listed_date": "date"})
    add["member"] = 1.0
    remove = (
        frame.dropna(subset=["de_listed_date"])
        .loc[:, ["de_listed_date", "secu_code"]]
        .rename(columns={"de_listed_date": "date"})
    )
    remove["member"] = 0.0
    events = pd.concat([remove, add], ignore_index=True)
    events["date"] = pd.to_datetime(events["date"]).dt.strftime("%Y-%m-%d")
    return events.sort_values(["date", "secu_code", "member"], kind="mergesort").reset_index(drop=True)


def gild_index_membership_events(
    raw: pd.DataFrame,
    index_code: str,
) -> pd.DataFrame:
    required = {"indexcode", "stockcode", "indate", "outdate"}
    missing = required - set(raw.columns)
    if missing:
        raise ValueError(f"gild_cn_eq_index_members 缺字段: {sorted(missing)}")

    order_book_id = normalize_index_order_book_id(index_code)
    raw_code = order_book_id.split(".", 1)[0].zfill(6)
    columns = ["indexcode", "stockcode", "indate", "outdate"]
    if "stockexchange" in raw.columns:
        columns.append("stockexchange")
    frame = raw.loc[:, columns].copy()
    frame["indexcode"] = frame["indexcode"].astype(str).str.split(".").str[0].str.zfill(6)
    frame = frame[frame["indexcode"] == raw_code]
    if frame.empty:
        raise ValueError(f"指数 {order_book_id} 在 gild_cn_eq_index_members 中无成分记录")

    stock = frame["stockcode"].astype(str).str.zfill(6)
    if "stockexchange" in frame.columns:
        exchange = frame["stockexchange"].astype(str).str.upper().str.strip()
        suffix = exchange.map({"SH": ".SH", "SZ": ".SZ", "BJ": ".BJ"}).fillna("")
        frame["secu_code"] = stock + suffix
    else:
        frame["secu_code"] = stock

    add = frame.loc[:, ["indate", "secu_code"]].rename(columns={"indate": "date"})
    add["member"] = 1.0
    remove = (
        frame.dropna(subset=["outdate"])
        .loc[:, ["outdate", "secu_code"]]
        .rename(columns={"outdate": "date"})
    )
    remove["member"] = 0.0
    events = pd.concat([remove, add], ignore_index=True)
    events["date"] = pd.to_datetime(events["date"], errors="coerce").dt.normalize()
    events = events.dropna(subset=["date", "secu_code"])
    if events.empty:
        raise ValueError(f"指数 {order_book_id} 无 GILD 成分变更事件")
    events["date"] = events["date"].dt.strftime("%Y-%m-%d")
    return events.sort_values(["date", "secu_code", "member"], kind="mergesort").reset_index(drop=True)


def rebuild_matrix_catalog(*, matrix_root: Path | None = None, project_root: Path | None = None) -> Path:
    root = Path(project_root) if project_root is not None else default_project_root()
    mroot = Path(matrix_root) if matrix_root is not None else root / ".data/matrix"
    return rebuild_catalog(mroot)
