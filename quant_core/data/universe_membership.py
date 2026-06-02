"""Universe membership matrix builders.

This module contains deterministic raw -> matrix transforms shared by the
internal pipeline and MatrixAdapter use-time refresh.  It does not fetch raw
data; raw updates remain owned by each ``data/pipeline/sources/*`` source
pipeline.  Index universe keys stay in RiceQuant order_book_id format, while
the default index membership source is currently GILD.
"""

from __future__ import annotations

import re
from pathlib import Path

import pandas as pd

from quant_core.data.adapter.catalog_builder import rebuild as rebuild_catalog
from quant_core.data.adapter.raw_to_matrix import convert
from quant_core.data.raw_layer import ParquetPartitionLoader, RawCatalog
from quant_core.data.universe import (
    GILD_INDEX_MEMBERS_DATASET,
    GILD_MEMBERSHIP_SLUG_BY_INDEX,
    RICEQUANT_ALL_MARKET_MATRIX,
    RICEQUANT_INDEX_COMPONENT_DATASET,
    RICEQUANT_INDEX_INSTRUMENT_DATASET,
    gild_index_membership_matrix_name,
    normalize_index_order_book_id,
    ricequant_index_membership_matrix_name,
)

CALENDAR_MATRIX = "ricequant_cn_eq_stock_quote_1d_close"
PIPELINE_REL_PATH = "quant_core/data/universe_membership.py"


def default_project_root() -> Path:
    return Path(__file__).resolve().parents[2]


def load_raw_dataset(dataset: str, *, project_root: Path | None = None) -> pd.DataFrame:
    root = Path(project_root) if project_root is not None else default_project_root()
    catalog = RawCatalog(
        registry_path=root / "data/registry.yaml",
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
    path = mroot / f"{CALENDAR_MATRIX}.parquet"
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


def _patch_md(md_path: Path) -> None:
    if not md_path.exists():
        return
    lines = md_path.read_text(encoding="utf-8").splitlines()
    for i, line in enumerate(lines):
        if line.startswith("> 上游:") and "下游:" not in line:
            lines[i] = line + " · 下游: [[matrix/catalog|Matrix catalog]]"
            break
    md_path.write_text("\n".join(lines) + "\n", encoding="utf-8")


def convert_membership_events(
    *,
    raw_df: pd.DataFrame,
    matrix_name: str,
    symbol_col: str,
    calendar: pd.DatetimeIndex,
    md_meta: dict[str, object],
    force: bool,
    matrix_root: Path,
) -> list[Path]:
    matrix_path = matrix_root / f"{matrix_name}.parquet"
    if matrix_path.exists() and not force:
        return [matrix_path]
    paths = convert(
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
        matrix_root=matrix_root,
        user="codex",
        version="v3",
    )
    _patch_md(matrix_root / f"{matrix_name}.md")
    return paths


def build_index_membership_matrix(
    index_code: str,
    *,
    project_root: Path | None = None,
    matrix_root: Path | None = None,
    force: bool = False,
    component_raw: pd.DataFrame | None = None,
    instruments: pd.DataFrame | None = None,
    calendar: pd.DatetimeIndex | None = None,
) -> list[Path]:
    root = Path(project_root) if project_root is not None else default_project_root()
    mroot = Path(matrix_root) if matrix_root is not None else root / ".data/matrix"
    component_raw = component_raw if component_raw is not None else load_raw_dataset(RICEQUANT_INDEX_COMPONENT_DATASET, project_root=root)
    instruments = instruments if instruments is not None else load_raw_dataset(RICEQUANT_INDEX_INSTRUMENT_DATASET, project_root=root)
    calendar = calendar if calendar is not None else load_calendar(project_root=root, matrix_root=mroot)

    order_book_id = normalize_index_order_book_id(index_code, strict=True, instrument_frame=instruments)
    display_name = index_display_name(order_book_id, instruments)
    matrix_name = ricequant_index_membership_matrix_name(order_book_id)
    events = index_component_events(component_raw, order_book_id, instruments=instruments)
    return convert_membership_events(
        raw_df=events,
        matrix_name=matrix_name,
        symbol_col="secu_code",
        calendar=calendar,
        force=force,
        matrix_root=mroot,
        md_meta={
            "matrix_source": f"ricequant.cn_indx_component — {display_name} {order_book_id}",
            "update_reason": "指数池成分事实源切换到 RiceQuant index_components",
            "transform_desc": (
                "per-index OTV membership: component snapshots → diff events "
                "(enter=1, exit=0) → trading-calendar as-of → date × symbol 0/1"
            ),
            "raw_path": ".data/raw/ricequant/cn_indx_component",
            "raw_fields": ["index_id", "secu_code", "date"],
            "extract_snippet": PIPELINE_REL_PATH,
            "scope": f"A股 {display_name} ({order_book_id}) 历史成分",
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
        suffix = exchange.map({"SH": ".SH", "SZ": ".SZ"}).fillna("")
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


def build_gild_index_membership_matrix(
    index_code: str,
    *,
    project_root: Path | None = None,
    matrix_root: Path | None = None,
    force: bool = False,
    members_raw: pd.DataFrame | None = None,
    calendar: pd.DatetimeIndex | None = None,
) -> list[Path]:
    root = Path(project_root) if project_root is not None else default_project_root()
    mroot = Path(matrix_root) if matrix_root is not None else root / ".data/matrix"
    members_raw = members_raw if members_raw is not None else load_raw_dataset(GILD_INDEX_MEMBERS_DATASET, project_root=root)
    calendar = calendar if calendar is not None else load_calendar(project_root=root, matrix_root=mroot)

    order_book_id = normalize_index_order_book_id(index_code)
    matrix_name = gild_index_membership_matrix_name(order_book_id)
    slug = GILD_MEMBERSHIP_SLUG_BY_INDEX.get(order_book_id, order_book_id.split(".", 1)[0].lower())
    events = gild_index_membership_events(members_raw, order_book_id)
    return convert_membership_events(
        raw_df=events,
        matrix_name=matrix_name,
        symbol_col="secu_code",
        calendar=calendar,
        force=force,
        matrix_root=mroot,
        md_meta={
            "matrix_source": f"gild.cn_eq_index_members — {slug} {order_book_id}",
            "update_reason": "指数池成分事实源回切到 GILD cn_eq_index_members",
            "transform_desc": (
                "per-index OTV membership: interval rows "
                "(indate=1, outdate=0) → trading-calendar as-of → date × symbol 0/1"
            ),
            "raw_path": ".data/raw/gild/cn_eq_index_members",
            "raw_fields": ["indexcode", "stockcode", "indate", "outdate", "flag"],
            "extract_snippet": PIPELINE_REL_PATH,
            "scope": f"A股指数 {slug} ({order_book_id}) 历史成分",
            "frequency": "1d",
            "adjusted": "不复权",
            "known_limitations": [
                "GILD cn_eq_index_members 按 indate <= T < outdate 解释成分区间",
                f"日历锚使用 {CALENDAR_MATRIX}",
                "matrix 物理列为 Wind 格式, MatrixAdapter 出口按 code_style 自动翻译",
            ],
        },
    )


def build_all_market_membership_matrix(
    *,
    project_root: Path | None = None,
    matrix_root: Path | None = None,
    force: bool = False,
    instrument_raw: pd.DataFrame | None = None,
    calendar: pd.DatetimeIndex | None = None,
) -> list[Path]:
    root = Path(project_root) if project_root is not None else default_project_root()
    mroot = Path(matrix_root) if matrix_root is not None else root / ".data/matrix"
    instrument_raw = instrument_raw if instrument_raw is not None else load_raw_dataset("rq_cn_cs_instrument", project_root=root)
    calendar = calendar if calendar is not None else load_calendar(project_root=root, matrix_root=mroot)
    events = all_market_events(instrument_raw)
    return convert_membership_events(
        raw_df=events,
        matrix_name=RICEQUANT_ALL_MARKET_MATRIX,
        symbol_col="secu_code",
        calendar=calendar,
        force=force,
        matrix_root=mroot,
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


def build_membership_matrix_by_name(
    matrix_name: str,
    *,
    project_root: Path | None = None,
    matrix_root: Path | None = None,
    force: bool = True,
) -> list[Path] | None:
    name = str(matrix_name)
    if name == RICEQUANT_ALL_MARKET_MATRIX:
        return build_all_market_membership_matrix(
            project_root=project_root,
            matrix_root=matrix_root,
            force=force,
        )
    gild_match = re.fullmatch(
        r"gild_cn_eq_stock_universe_1d_(.+)_member",
        name,
    )
    if gild_match:
        slug = gild_match.group(1)
        inverse = {value: key for key, value in GILD_MEMBERSHIP_SLUG_BY_INDEX.items()}
        index_code = inverse.get(slug)
        if index_code is None and slug.startswith("index_"):
            index_code = slug.removeprefix("index_")
        if index_code is None:
            return None
        return build_gild_index_membership_matrix(
            index_code,
            project_root=project_root,
            matrix_root=matrix_root,
            force=force,
        )
    match = re.fullmatch(
        r"ricequant_cn_eq_stock_universe_1d_index_(\d{6})_([a-z0-9]+)_member",
        name,
    )
    if not match:
        return None
    code, exchange = match.groups()
    return build_index_membership_matrix(
        f"{code}.{exchange.upper()}",
        project_root=project_root,
        matrix_root=matrix_root,
        force=force,
    )


def rebuild_matrix_catalog(*, matrix_root: Path | None = None, project_root: Path | None = None) -> Path:
    root = Path(project_root) if project_root is not None else default_project_root()
    mroot = Path(matrix_root) if matrix_root is not None else root / ".data/matrix"
    return rebuild_catalog(mroot)
