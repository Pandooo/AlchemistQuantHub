"""FMP 美股现金分派 matrix。

SPEC 0.3.37 (2026-09-03): 现金分红改 **as-traded 名义口径** —— 金额取 raw ``dividend``
(原始每股金额), 轴与掩码取清洗名义 close。

原 ``fmp_us_acs_distribution_1d_adj_cash_dividend`` 取 provider ``adjDividend`` 并挂在
provider full close 轴上, 靠"分子分母同为 split-adjusted、比值是尺度不变量"成立; 但
provider 的 split 判断出错时会**同时放大分子** (实测 ``adjDividend`` 最大 4.8e8), 复权因子
里的 ``D/P`` 最大冲到 132,456。改 as-traded 同尺度后 ``D/P`` 最大降到 50.23、q0.9999 由
32.4 降到 20.9, 中位数不变 (0.00633 -> 0.00632)。该矩阵与 ``us_acs_total_return.py``
一并退役, 逻辑搬到本文件并泛化。
"""

from __future__ import annotations

import numpy as np
import pandas as pd

from quant_core.matrix import BaseMatrix, MatrixDependency
from quant_core.matrix.raw_loader import MatrixBuildError

_CALENDAR_MATRIX = "fmp_us_all_market_trading_calendar_1d_is_open"
_CLEAN_CLOSE_MATRIX = "fmp_us_acs_eod_clean_1d_close"
_DIVIDEND_RAW = ".data/raw/fmp/us_acs_dividend_event"

_RAW_FIELDS = (
    "symbol",
    "date",
    "recordDate",
    "paymentDate",
    "declarationDate",
    "adjDividend",
    "dividend",
    "yield",
    "frequency",
)
_ECONOMIC_EVENT_KEY = (
    "symbol",
    "date",
    "recordDate",
    "paymentDate",
    "declarationDate",
    "frequency",
)
_RAW_UNIQUE_KEY = (*_ECONOMIC_EVENT_KEY, "adjDividend", "dividend")
_DIVIDEND_LOADER = {
    "type": "ParquetPartitionLoader",
    "mode": "full_history",
    "select_columns": list(_RAW_FIELDS),
}


def _wide_axes(
    frame: pd.DataFrame,
    name: str,
) -> tuple[pd.DatetimeIndex, pd.Index, np.ndarray]:
    if not isinstance(frame.index, pd.MultiIndex) or frame.index.nlevels != 2:
        raise MatrixBuildError(f"{name} 必须是双 index matrix")
    ann_dates = pd.DatetimeIndex(frame.index.get_level_values("ann_date")).normalize()
    biz_dates = pd.DatetimeIndex(frame.index.get_level_values("biz_date")).normalize()
    if (
        not ann_dates.equals(biz_dates)
        or biz_dates.has_duplicates
        or not biz_dates.is_monotonic_increasing
    ):
        raise MatrixBuildError(f"{name} 必须满足 ann_date==biz_date、唯一且单调")
    symbols = pd.Index(
        [str(value).strip().upper() for value in frame.columns],
        name="symbol",
    )
    if symbols.has_duplicates or (symbols == "").any():
        raise MatrixBuildError(f"{name} 证券轴规范化后为空或重复")
    if biz_dates.empty or symbols.empty:
        raise MatrixBuildError(f"{name} 日期或证券轴为空")
    return biz_dates, symbols, frame.to_numpy(dtype="float64")


def _calendar_dates(calendar: pd.DataFrame) -> pd.DatetimeIndex:
    dates, symbols, values = _wide_axes(calendar, _CALENDAR_MATRIX)
    if len(symbols) != 1 or values.shape[1] != 1:
        raise MatrixBuildError(f"{_CALENDAR_MATRIX} 必须只有一个市场列")
    return dates


def _as_frame(
    values: np.ndarray,
    dates: pd.DatetimeIndex,
    symbols: pd.Index,
) -> pd.DataFrame:
    index = pd.MultiIndex.from_arrays([dates, dates], names=["ann_date", "biz_date"])
    return pd.DataFrame(values, index=index, columns=symbols)


def build_cash_dividend_view(
    raw: pd.DataFrame,
    axis_close: pd.DataFrame,
    calendar: pd.DataFrame,
    *,
    amount_col: str,
    axis_name: str,
) -> pd.DataFrame:
    """把 provider ex-date 现金事件映射成与 ``axis_close`` 同轴的每股金额矩阵。

    ``amount_col`` 选 ``dividend`` (as-traded 原始金额) 或 ``adjDividend``
    (provider split-adjusted)。非正金额直接丢弃 —— raw ``dividend`` 实测有 39 条 0 值,
    它们不是分红事件, 不应让整轮 build 失败。
    """
    missing = sorted(set(_RAW_FIELDS) - set(raw.columns))
    if missing:
        raise MatrixBuildError(f"FMP dividend raw 缺字段: {missing}")
    if raw.empty:
        raise MatrixBuildError("FMP dividend raw 为空")

    axis_dates, symbols, axis_values = _wide_axes(axis_close, axis_name)
    calendar_dates = _calendar_dates(calendar)
    if not axis_dates.isin(calendar_dates).all():
        raise MatrixBuildError(f"{axis_name} 含非官方 US session")

    frame = raw.loc[:, _RAW_FIELDS].copy()
    frame["symbol"] = frame["symbol"].astype("string").str.strip().str.upper()
    if frame["symbol"].isna().any() or frame["symbol"].eq("").any():
        raise MatrixBuildError("FMP dividend raw 含空 symbol")
    frame["date"] = pd.to_datetime(frame["date"], errors="coerce").dt.normalize()
    if frame["date"].isna().any():
        raise MatrixBuildError("FMP dividend raw 含无效 ex-date")
    frame[amount_col] = pd.to_numeric(frame[amount_col], errors="coerce")
    if frame.duplicated(list(_RAW_UNIQUE_KEY)).any():
        raise MatrixBuildError("FMP dividend raw 完整事件键重复")

    amounts = frame[amount_col].to_numpy(dtype="float64")
    positive = np.isfinite(amounts) & (amounts > 0)
    if not positive.any():
        raise MatrixBuildError(f"FMP dividend raw 无正 {amount_col} 事件")
    frame = frame.loc[positive].copy()

    # 同一经济事件出现多个不同金额时无法判断哪个为准 —— 事件日置 NaN, 不猜不重复计入。
    duplicate_economic_key = frame.duplicated(list(_ECONOMIC_EVENT_KEY), keep=False)
    ambiguous_economic_key = duplicate_economic_key & frame.groupby(
        list(_ECONOMIC_EVENT_KEY), dropna=False
    )[amount_col].transform("nunique").gt(1)
    ambiguous_events = frame.loc[ambiguous_economic_key].copy()
    frame = frame.loc[~ambiguous_economic_key].drop_duplicates(
        list(_ECONOMIC_EVENT_KEY), keep="last"
    )

    # 非官方 session 的 ex-date 向后映射到首个官方 session。
    provider_dates = pd.DatetimeIndex(frame["date"])
    calendar_positions = calendar_dates.searchsorted(provider_dates, side="left")
    within_calendar = (
        (provider_dates >= calendar_dates.min())
        & (calendar_positions < len(calendar_dates))
    )
    frame = frame.loc[within_calendar].copy()
    calendar_positions = calendar_positions[within_calendar]
    frame["effective_date"] = calendar_dates.take(calendar_positions).to_numpy()

    in_scope = (
        frame["symbol"].isin(symbols)
        & frame["effective_date"].between(axis_dates.min(), axis_dates.max())
    )
    events = frame.loc[in_scope, ["symbol", "effective_date", amount_col]]
    events = (
        events.groupby(["symbol", "effective_date"], as_index=False, sort=True)
        .agg(**{amount_col: (amount_col, "sum")})
    )

    if not ambiguous_events.empty:
        ambiguous_provider_dates = pd.DatetimeIndex(ambiguous_events["date"])
        ambiguous_positions = calendar_dates.searchsorted(
            ambiguous_provider_dates, side="left"
        )
        ambiguous_within_calendar = (
            (ambiguous_provider_dates >= calendar_dates.min())
            & (ambiguous_positions < len(calendar_dates))
        )
        ambiguous_events = ambiguous_events.loc[
            ambiguous_within_calendar, ["symbol"]
        ].copy()
        ambiguous_events["effective_date"] = calendar_dates.take(
            ambiguous_positions[ambiguous_within_calendar]
        ).to_numpy()
        ambiguous_events = ambiguous_events.loc[
            ambiguous_events["symbol"].isin(symbols)
            & ambiguous_events["effective_date"].between(
                axis_dates.min(), axis_dates.max()
            )
        ].drop_duplicates(["symbol", "effective_date"])

    finite_axis = np.isfinite(axis_values) & (axis_values > 0)
    cash_values = np.full(axis_values.shape, np.nan, dtype="float64")
    cash_values[finite_axis] = 0.0
    if not events.empty:
        row_positions = axis_dates.get_indexer(
            pd.DatetimeIndex(events["effective_date"])
        )
        column_positions = symbols.get_indexer(events["symbol"].astype(str))
        if (row_positions < 0).any() or (column_positions < 0).any():
            raise MatrixBuildError(f"FMP dividend event 无法映射到 {axis_name} 轴")
        cash_values[row_positions, column_positions] = events[
            amount_col
        ].to_numpy(dtype="float64")
    if not ambiguous_events.empty:
        ambiguous_rows = axis_dates.get_indexer(
            pd.DatetimeIndex(ambiguous_events["effective_date"])
        )
        ambiguous_columns = symbols.get_indexer(
            ambiguous_events["symbol"].astype(str)
        )
        cash_values[ambiguous_rows, ambiguous_columns] = np.nan
    return _as_frame(cash_values, axis_dates, symbols)


class FmpUsAcsCashDividend1dMatrix(BaseMatrix):
    """as-traded 名义现金分红, 挂在清洗名义 close 轴上。"""

    matrix_name = "fmp_us_acs_distribution_1d_cash_dividend"
    source = "fmp"
    author = "panyue"
    form = "OTV"
    raw_cache_dir = "fmp/us_acs_dividend_event"
    matrix_source = (
        "FMP stable/dividends 原始 dividend + 清洗名义 close + official US calendar"
    )
    transform_desc = (
        "gross as-traded cash dividend per share; provider ex-date on session, "
        "otherwise first following official US session; same symbol/effective-date sum"
    )
    derivation = "source_normalized"
    owner_code = "data/matrix/fmp/us_acs_distribution.py"
    rebuild_hint = (
        "先重建 fmp_us_acs_eod_clean_1d_close 与 US calendar, 再 build 本矩阵"
    )
    scope = "FMP US 清洗名义 EOD 证券轴"
    adjusted = "未复权 (as-traded); 与清洗名义价同尺度, 可直接做 D/P"
    frequency = "1d"
    known_limitations = (
        "SPEC 0.3.37: 金额取 raw `dividend` 而非 `adjDividend` —— 后者是 provider "
        "split-adjusted 口径, provider 拆股判断出错时会被同步放大 (实测最大 4.8e8)。"
        "本矩阵与清洗名义价同为 as-traded, 两者相除才是同尺度的 D/P。",
        "只覆盖 FMP 提供的税前现金分红 (含 special/irregular), 不覆盖退市收益、换股对价"
        "或缺失的非现金分配。",
        "provider ex-date 非官方 session 时向后映射首个官方 US session, raw 原日期保留供审计。",
        "raw `dividend` 实测有 39 条非正值, 按非分红事件直接丢弃。",
        "清洗名义 close 被 bar 层清洗置空的事件日取不到轴位置, 实测约 2,000 条事件 "
        "(占 1.4%) 因此不进入本矩阵 —— 这是 bar 层清洗的连带代价, 不在本层补插值。",
        "FMP 以 ticker 而非永久证券 ID 标识事件, ticker 复用仍需 security master 隔离。",
        "同一经济事件若存在多个不同金额, 事件日置 NaN, 禁止重复计入或猜测保留版本。",
    )
    loader = _DIVIDEND_LOADER
    dependencies = (
        MatrixDependency(
            ref=_DIVIDEND_RAW,
            ref_type="raw",
            fields=_RAW_FIELDS,
        ),
        MatrixDependency(
            ref=_CLEAN_CLOSE_MATRIX,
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
            loader=_DIVIDEND_LOADER,
            date_col="date",
            unique_key=_RAW_UNIQUE_KEY,
        )
        axis_close = ctx.load_matrix(_CLEAN_CLOSE_MATRIX, keep_ann=True)
        calendar = ctx.load_matrix(_CALENDAR_MATRIX, keep_ann=True)
        return build_cash_dividend_view(
            raw,
            axis_close,
            calendar,
            amount_col="dividend",
            axis_name=_CLEAN_CLOSE_MATRIX,
        )
