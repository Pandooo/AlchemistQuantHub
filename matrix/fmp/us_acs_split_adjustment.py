"""FMP 拆股/股票股利事件派生的美股日度价格与量股复权乘数。

价格乘数沿 AQH 既有后复权口径：名义价格乘以 ``adj_factor``。成交量和股数
乘以其倒数，使拆股前后的量价尺度连续。FMP 当前 ``us_acs_eod`` 已经拆股复权，
不得再乘本因子；本矩阵服务于后续未复权行情与 CRSP 归一化对照。
"""

from __future__ import annotations

import numpy as np
import pandas as pd

from quant_core.matrix import BaseMatrix, MatrixDependency, MatrixOutput
from quant_core.matrix.raw_loader import MatrixBuildError

_CLOSE_MATRIX = "fmp_us_acs_eod_1d_close"
_CALENDAR_MATRIX = "fmp_us_all_market_trading_calendar_1d_is_open"
_RAW_FIELDS = ("symbol", "date", "numerator", "denominator", "splitType")
_EVENT_KEY = _RAW_FIELDS
_ALLOWED_SPLIT_TYPES = frozenset(
    {
        "stock-split",
        "stock-dividend",
        "spin-off",
        "rights-issue",
        "bonus-issue",
        "adr-change",
        "provider-unspecified",
    }
)
_LOADER = {
    "type": "ParquetPartitionLoader",
    "mode": "full_history",
    "select_columns": list(_RAW_FIELDS),
}


def _factor_output(matrix_name: str, field: str, description: str) -> MatrixOutput:
    return MatrixOutput(
        matrix_name,
        fields_spec={
            "date_col": "date",
            "ann_date_col": "date",
            "biz_date_col": "date",
            "symbol_col": "symbol",
            "field": field,
        },
        md_overrides={
            "matrix_source": "FMP stable/splits-calendar + FMP US exchange calendar",
            "transform_desc": description,
            "raw_fields": list(_RAW_FIELDS),
            "extract_snippet": (
                "split ratio=numerator/denominator; on-session event date included; "
                "off-session event takes effect on first following official US session; "
                "per-symbol first finite close anchors price factor to 1"
            ),
        },
    )


def _close_axes(close: pd.DataFrame) -> tuple[pd.DatetimeIndex, pd.Index, np.ndarray]:
    if not isinstance(close.index, pd.MultiIndex) or close.index.nlevels != 2:
        raise MatrixBuildError(f"{_CLOSE_MATRIX} 必须是双 index matrix")
    ann_dates = pd.DatetimeIndex(close.index.get_level_values("ann_date")).normalize()
    biz_dates = pd.DatetimeIndex(close.index.get_level_values("biz_date")).normalize()
    if not ann_dates.equals(biz_dates) or biz_dates.has_duplicates or not biz_dates.is_monotonic_increasing:
        raise MatrixBuildError(f"{_CLOSE_MATRIX} 必须满足 ann_date==biz_date、唯一且单调")
    if biz_dates.empty or close.columns.empty:
        raise MatrixBuildError(f"{_CLOSE_MATRIX} 日期或证券轴为空")
    normalized_symbols = pd.Index(
        [str(value).strip().upper() for value in close.columns],
        name="symbol",
    )
    if normalized_symbols.has_duplicates or (normalized_symbols == "").any():
        raise MatrixBuildError(f"{_CLOSE_MATRIX} 证券轴规范化后为空或重复")
    close_values = close.to_numpy(dtype="float64", copy=False)
    finite_close = np.isfinite(close_values) & (close_values > 0)
    return biz_dates, normalized_symbols, finite_close


def _calendar_dates(calendar: pd.DataFrame) -> pd.DatetimeIndex:
    if not isinstance(calendar.index, pd.MultiIndex) or calendar.index.nlevels != 2:
        raise MatrixBuildError(f"{_CALENDAR_MATRIX} 必须是双 index matrix")
    ann_dates = pd.DatetimeIndex(calendar.index.get_level_values("ann_date")).normalize()
    biz_dates = pd.DatetimeIndex(calendar.index.get_level_values("biz_date")).normalize()
    if not ann_dates.equals(biz_dates) or biz_dates.has_duplicates or not biz_dates.is_monotonic_increasing:
        raise MatrixBuildError(f"{_CALENDAR_MATRIX} 必须满足 ann_date==biz_date、唯一且单调")
    if biz_dates.empty:
        raise MatrixBuildError(f"{_CALENDAR_MATRIX} 日期轴为空")
    return biz_dates


def build_split_adjustment_views(
    raw: pd.DataFrame,
    close: pd.DataFrame,
    calendar: pd.DataFrame,
) -> dict[str, pd.DataFrame]:
    """一次矢量化生成价格与量股两个互为倒数的后复权乘数。"""
    missing = sorted(set(_RAW_FIELDS) - set(raw.columns))
    if missing:
        raise MatrixBuildError(f"FMP global_split_event raw 缺字段: {missing}")
    if raw.empty:
        raise MatrixBuildError("FMP global_split_event raw 为空")

    close_dates, symbols, finite_close = _close_axes(close)
    dates = _calendar_dates(calendar)
    frame = raw.loc[:, _RAW_FIELDS].copy()
    frame["symbol"] = frame["symbol"].astype("string").str.strip().str.upper()
    if frame["symbol"].isna().any() or frame["symbol"].eq("").any():
        raise MatrixBuildError("FMP split raw 含空 symbol")
    frame["date"] = pd.to_datetime(frame["date"], errors="coerce").dt.normalize()
    if frame["date"].isna().any():
        raise MatrixBuildError("FMP split raw 含无效 date")
    for field in ("numerator", "denominator"):
        frame[field] = pd.to_numeric(frame[field], errors="coerce")
    numerator = frame["numerator"].to_numpy(dtype="float64")
    denominator = frame["denominator"].to_numpy(dtype="float64")
    if (
        not np.isfinite(numerator).all()
        or not np.isfinite(denominator).all()
        or (numerator <= 0).any()
        or (denominator <= 0).any()
    ):
        raise MatrixBuildError("FMP split raw numerator/denominator 必须有限且为正")
    split_type = frame["splitType"].astype("string").str.strip().str.lower()
    frame["normalizedSplitType"] = split_type.fillna("provider-unspecified").replace("", "provider-unspecified")
    if frame.duplicated(list(_EVENT_KEY)).any():
        raise MatrixBuildError("FMP split raw 完整事件键重复")

    frame["ratio"] = frame["numerator"] / frame["denominator"]
    symbol_set = set(symbols.astype(str))
    in_scope = frame["symbol"].isin(symbol_set) & frame["date"].between(dates.min(), dates.max())
    events = frame.loc[in_scope, ["symbol", "date", "ratio", "normalizedSplitType"]].copy()
    unknown_types = sorted(set(events["normalizedSplitType"].astype(str)) - _ALLOWED_SPLIT_TYPES)
    if unknown_types:
        raise MatrixBuildError(f"FMP US split raw 含未知 splitType: {unknown_types}")
    changes = np.ones((len(dates), len(symbols)), dtype="float64")
    if not events.empty:
        date_positions = dates.searchsorted(
            pd.DatetimeIndex(events["date"]),
            side="left",
        )
        symbol_positions = symbols.get_indexer(events["symbol"].astype(str))
        ratios = events["ratio"].to_numpy(dtype="float64")
        if (date_positions >= len(dates)).any() or (symbol_positions < 0).any():
            raise MatrixBuildError("FMP split event 无法映射到 US EOD 轴")
        np.multiply.at(changes, (date_positions, symbol_positions), ratios)
    np.cumprod(changes, axis=0, out=changes)
    if not np.isfinite(changes).all() or (changes <= 0).any():
        raise MatrixBuildError("FMP split 累计价格因子溢出或非正")

    has_valid_close = finite_close.any(axis=0)
    first_valid_close_positions = finite_close.argmax(axis=0)
    first_valid_close_dates = close_dates[first_valid_close_positions]
    anchor_positions = dates.searchsorted(first_valid_close_dates, side="left")
    if (anchor_positions[has_valid_close] >= len(dates)).any():
        raise MatrixBuildError("FMP EOD 首个有效 bar 无法映射到官方 US session 轴")
    anchors = changes[np.minimum(anchor_positions, len(dates) - 1), np.arange(len(symbols))]
    changes[:, has_valid_close] /= anchors[has_valid_close]
    changes[:, ~has_valid_close] = np.nan
    volume_factors = np.reciprocal(changes)
    if not np.isfinite(changes[:, has_valid_close]).all():
        raise MatrixBuildError("FMP split 价格复权因子含非有限值")
    if not np.isfinite(volume_factors[:, has_valid_close]).all():
        raise MatrixBuildError("FMP split 量股复权因子含非有限值")

    index = pd.MultiIndex.from_arrays([dates, dates], names=["ann_date", "biz_date"])
    price = pd.DataFrame(
        changes.astype("float32"),
        index=index,
        columns=symbols,
    )
    volume = pd.DataFrame(
        volume_factors.astype("float32"),
        index=index,
        columns=symbols,
    )
    return {
        "fmp_us_acs_eod_1d_adj_factor": price,
        "fmp_us_acs_eod_1d_volume_adj_factor": volume,
    }


class FmpUsAcsSplitAdjustmentMatrix(BaseMatrix):
    """用 FMP 全市场拆股事件在官方 US session 轴上生成两张日度因子。"""

    matrix_name = "fmp_us_acs_eod_1d_adj_factor"
    source = "fmp"
    author = "panyue"
    form = "OTV"
    raw_cache_dir = "fmp/global_split_event"
    matrix_source = "FMP stable/splits-calendar + FMP NASDAQ/NYSE/AMEX calendar"
    transform_desc = (
        "split/stock-dividend ratio cumulative product; off-session event becomes effective on next official US session; first finite close=1; "
        "price multiplier and reciprocal volume/share multiplier"
    )
    derivation = "source_normalized"
    owner_code = "matrix/fmp/us_acs_split_adjustment.py"
    rebuild_hint = (
        "先增量更新 fmp/global_split_event 与 fmp/us_exchange_calendar，"
        "再 class-first build 任一声明产出名；累计因子必须全历史重建"
    )
    scope = "FMP US EOD 证券轴（当前 NYSE/NASDAQ/AMEX common-stock candidates）"
    adjusted = "后复权乘数；nominal price × adj_factor；nominal volume/shares × reciprocal"
    frequency = "1d"
    known_limitations = (
        "覆盖 FMP splits-calendar 明确给出比例的 split、stock dividend、spin-off、rights、bonus issue 与 ADR change；现金分红和换股对价不进入本因子。",
        "provider splitType 为空时保留为 provider-unspecified；只使用 endpoint 给出的正 numerator/denominator，不猜事件子类型。",
        "事件日不是官方 US session 时，从其后首个 session 生效；HUN 2014-07-04 的 10:1 拆股已用 FMP 名义/复权行情对验证。",
        "FMP 以 ticker 而非永久证券 ID 标识事件；ticker 复用需后续 security master 对照。",
        "现有 fmp_us_acs_eod 已经 split-adjusted，禁止再次乘本价格因子。",
        "新拆股会改变 provider 前复权历史，但本矩阵采用首个有效 bar=1 的后复权锚，历史已发布值不因未来事件整体改写。",
    )
    loader = _LOADER
    outputs = (
        _factor_output(
            "fmp_us_acs_eod_1d_adj_factor",
            "adj_factor",
            "AQH 后复权价格乘数；事件日若是官方 US session 则当日生效，否则从其后首个 session 生效",
        ),
        _factor_output(
            "fmp_us_acs_eod_1d_volume_adj_factor",
            "volume_adj_factor",
            "AQH 后复权成交量/股数乘数；逐点等于价格乘数倒数",
        ),
    )
    dependencies = (
        MatrixDependency(
            ref=".data/raw/fmp/global_split_event",
            ref_type="raw",
            fields=_RAW_FIELDS,
        ),
        MatrixDependency(
            ref=_CLOSE_MATRIX,
            ref_type="matrix",
            fields=("close",),
        ),
        MatrixDependency(
            ref=_CALENDAR_MATRIX,
            ref_type="matrix",
            fields=("is_open",),
        ),
    )

    def build(self, ctx):
        raw = ctx.load_raw(
            self.dependencies[0],
            loader=_LOADER,
            date_col="date",
            unique_key=_EVENT_KEY,
        )
        close = ctx.load_matrix(_CLOSE_MATRIX, keep_ann=True)
        calendar = ctx.load_matrix(_CALENDAR_MATRIX, keep_ann=True)
        return build_split_adjustment_views(raw, close, calendar)


__all__ = [
    "FmpUsAcsSplitAdjustmentMatrix",
    "build_split_adjustment_views",
]
