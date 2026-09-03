"""FMP full/nominal 量价 + 调整后现金分红 → 现金全收益与 ABCM OHLCVA。

本模块只闭合 FMP 能直接提供的现金分红链：
- RETX: C_t / C_{t-1} - 1
- RET: (C_t + D_t) / C_{t-1} - 1
- total-return price: C_t * product(1 + D_e / C_e)
- cash total-return adjfactor: total-return price / C_t
- adjusted OHLC: FMP full OHLC * cash total-return adjfactor
- actual volume: FMP non-split-adjusted volume，按 full close 主轴对齐
- adjusted amount proxy: adjusted OHLC4 * actual volume
- local VWAP proxy: adjusted amount proxy / actual volume
- ABCM turnover: nominal OHLC4 * actual volume / economic marketCap

其中 C 是 FMP historical-price-eod/full 的 provider split-adjusted close，D 是
与其价格尺度配对的 adjDividend。FMP full volume 也被拆并股回溯调整，不能冒充
当日实际成交股数；V 固定取 non-split-adjusted endpoint。FMP 日线没有真实 amount，
所以 A/VWAP 明确保留 OHLC4 proxy 身份，且 active 路径禁止消费 provider VWAP。
marketCap 是拆并股不改变的经济总值，不乘价格或现金复权因子。退市收益、终止
对价和无法定价的非现金分配不在本模块中伪造，产物保持 cash-total-return-partial。
"""

from __future__ import annotations

import numpy as np
import pandas as pd

from quant_core.matrix import BaseMatrix, MatrixDependency
from quant_core.matrix.raw_loader import MatrixBuildError

_CLOSE_MATRIX = "fmp_us_acs_eod_1d_close"
_CALENDAR_MATRIX = "fmp_us_all_market_trading_calendar_1d_is_open"
_CASH_MATRIX = "fmp_us_acs_distribution_1d_adj_cash_dividend"
_TOTAL_RETURN_PRICE_MATRIX = "fmp_us_acs_stock_return_1d_total_return_price"
_CASH_TOTAL_RETURN_ADJ_FACTOR_MATRIX = (
    "fmp_us_acs_eod_1d_cash_total_return_adj_factor"
)
_OPEN_MATRIX = "fmp_us_acs_eod_1d_open"
_HIGH_MATRIX = "fmp_us_acs_eod_1d_high"
_LOW_MATRIX = "fmp_us_acs_eod_1d_low"
_VWAP_MATRIX = "fmp_us_acs_eod_1d_vwap"
_NOMINAL_OPEN_MATRIX = "fmp_us_acs_eod_nominal_1d_open"
_NOMINAL_HIGH_MATRIX = "fmp_us_acs_eod_nominal_1d_high"
_NOMINAL_LOW_MATRIX = "fmp_us_acs_eod_nominal_1d_low"
_NOMINAL_CLOSE_MATRIX = "fmp_us_acs_eod_nominal_1d_close"
_NOMINAL_VOLUME_MATRIX = "fmp_us_acs_eod_nominal_1d_volume"
_ACTUAL_VOLUME_MATRIX = "fmp_us_acs_eod_1d_volume_actual"
_ADJUSTED_OPEN_MATRIX = "fmp_us_acs_eod_1d_open_cash_total_return_adj"
_ADJUSTED_HIGH_MATRIX = "fmp_us_acs_eod_1d_high_cash_total_return_adj"
_ADJUSTED_LOW_MATRIX = "fmp_us_acs_eod_1d_low_cash_total_return_adj"
_ADJUSTED_CLOSE_MATRIX = "fmp_us_acs_eod_1d_close_cash_total_return_adj"
_AMOUNT_PROXY_MATRIX = (
    "fmp_us_acs_eod_1d_amount_ohlc4_cash_total_return_adj_proxy"
)
_MARKET_CAP_MATRIX = "fmp_us_acs_mkt_cap_1d_market_cap"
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
    return (
        biz_dates,
        symbols,
        frame.to_numpy(dtype="float64", copy=False),
    )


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


def _assert_same_axes(
    left: pd.DataFrame,
    left_name: str,
    right: pd.DataFrame,
    right_name: str,
) -> tuple[pd.DatetimeIndex, pd.Index, np.ndarray, np.ndarray]:
    dates, symbols, left_values = _wide_axes(left, left_name)
    right_dates, right_symbols, right_values = _wide_axes(right, right_name)
    if not dates.equals(right_dates) or not symbols.equals(right_symbols):
        raise MatrixBuildError(f"{left_name} 与 {right_name} 日期/证券轴不一致")
    return dates, symbols, left_values, right_values


def _align_values(
    frame: pd.DataFrame,
    name: str,
    dates: pd.DatetimeIndex,
    symbols: pd.Index,
) -> np.ndarray:
    """把允许覆盖较窄的上游确定性对齐到主价格轴，不填充任何数值。"""
    source_dates, source_symbols, source_values = _wide_axes(frame, name)
    return pd.DataFrame(
        source_values,
        index=source_dates,
        columns=source_symbols,
    ).reindex(index=dates, columns=symbols).to_numpy(dtype="float64", copy=False)


def _ohlc4_values(
    open_: pd.DataFrame,
    high: pd.DataFrame,
    low: pd.DataFrame,
    close: pd.DataFrame,
    *,
    names: tuple[str, str, str, str],
) -> tuple[pd.DatetimeIndex, pd.Index, np.ndarray]:
    """校验同轴 OHLC，并返回有限、结构合法的 OHLC4。"""
    dates, symbols, open_values, high_values = _assert_same_axes(
        open_, names[0], high, names[1]
    )
    low_dates, low_symbols, low_values = _wide_axes(low, names[2])
    close_dates, close_symbols, close_values = _wide_axes(close, names[3])
    if (
        not dates.equals(low_dates)
        or not dates.equals(close_dates)
        or not symbols.equals(low_symbols)
        or not symbols.equals(close_symbols)
    ):
        raise MatrixBuildError("OHLC 日期/证券轴不一致")

    valid = (
        np.isfinite(open_values)
        & (open_values > 0)
        & np.isfinite(high_values)
        & (high_values > 0)
        & np.isfinite(low_values)
        & (low_values > 0)
        & np.isfinite(close_values)
        & (close_values > 0)
        & (high_values >= open_values)
        & (high_values >= low_values)
        & (high_values >= close_values)
        & (low_values <= open_values)
        & (low_values <= close_values)
    )
    output = np.full(open_values.shape, np.nan, dtype="float64")
    output[valid] = (
        open_values[valid]
        + high_values[valid]
        + low_values[valid]
        + close_values[valid]
    ) / 4.0
    return dates, symbols, output


def build_adjusted_cash_dividend_view(
    raw: pd.DataFrame,
    close: pd.DataFrame,
    calendar: pd.DataFrame,
) -> pd.DataFrame:
    """把 provider ex-date 现金事件映射成与 full close 同轴的每股金额矩阵。"""
    missing = sorted(set(_RAW_FIELDS) - set(raw.columns))
    if missing:
        raise MatrixBuildError(f"FMP dividend raw 缺字段: {missing}")
    if raw.empty:
        raise MatrixBuildError("FMP dividend raw 为空")

    close_dates, symbols, close_values = _wide_axes(close, _CLOSE_MATRIX)
    calendar_dates = _calendar_dates(calendar)
    if not close_dates.isin(calendar_dates).all():
        raise MatrixBuildError(f"{_CLOSE_MATRIX} 含非官方 US session")

    frame = raw.loc[:, _RAW_FIELDS].copy()
    frame["symbol"] = frame["symbol"].astype("string").str.strip().str.upper()
    if frame["symbol"].isna().any() or frame["symbol"].eq("").any():
        raise MatrixBuildError("FMP dividend raw 含空 symbol")
    frame["date"] = pd.to_datetime(frame["date"], errors="coerce").dt.normalize()
    if frame["date"].isna().any():
        raise MatrixBuildError("FMP dividend raw 含无效 ex-date")
    frame["adjDividend"] = pd.to_numeric(frame["adjDividend"], errors="coerce")
    amounts = frame["adjDividend"].to_numpy(dtype="float64")
    if (
        not np.isfinite(amounts).all()
        or (amounts <= 0).any()
    ):
        raise MatrixBuildError("FMP dividend raw adjDividend 必须有限且为正")
    if frame.duplicated(list(_RAW_UNIQUE_KEY)).any():
        raise MatrixBuildError("FMP dividend raw 完整事件键重复")
    duplicate_economic_key = frame.duplicated(
        list(_ECONOMIC_EVENT_KEY), keep=False
    )
    ambiguous_economic_key = duplicate_economic_key & frame.groupby(
        list(_ECONOMIC_EVENT_KEY), dropna=False
    )["adjDividend"].transform("nunique").gt(1)
    ambiguous_events = frame.loc[ambiguous_economic_key].copy()
    frame = frame.loc[~ambiguous_economic_key].drop_duplicates(
        list(_ECONOMIC_EVENT_KEY), keep="last"
    )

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
        & frame["effective_date"].between(close_dates.min(), close_dates.max())
    )
    events = frame.loc[
        in_scope,
        ["symbol", "effective_date", "adjDividend"],
    ]
    events = (
        events.groupby(["symbol", "effective_date"], as_index=False, sort=True)
        .agg(adjDividend=("adjDividend", "sum"))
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
                close_dates.min(), close_dates.max()
            )
        ].drop_duplicates(["symbol", "effective_date"])

    finite_close = np.isfinite(close_values) & (close_values > 0)
    cash_values = np.full(close_values.shape, np.nan, dtype="float64")
    cash_values[finite_close] = 0.0
    if not events.empty:
        row_positions = close_dates.get_indexer(
            pd.DatetimeIndex(events["effective_date"])
        )
        column_positions = symbols.get_indexer(events["symbol"].astype(str))
        if (row_positions < 0).any() or (column_positions < 0).any():
            raise MatrixBuildError("FMP dividend event 无法映射到 full close 轴")
        cash_values[row_positions, column_positions] = events[
            "adjDividend"
        ].to_numpy(dtype="float64")
    if not ambiguous_events.empty:
        ambiguous_rows = close_dates.get_indexer(
            pd.DatetimeIndex(ambiguous_events["effective_date"])
        )
        ambiguous_columns = symbols.get_indexer(
            ambiguous_events["symbol"].astype(str)
        )
        cash_values[ambiguous_rows, ambiguous_columns] = np.nan
    return _as_frame(cash_values, close_dates, symbols)


def build_retx_view(close: pd.DataFrame) -> pd.DataFrame:
    """相邻官方 session 的除息收益；任何一端缺价都保持 NaN。"""
    dates, symbols, values = _wide_axes(close, _CLOSE_MATRIX)
    finite = np.isfinite(values) & (values > 0)
    output = np.full(values.shape, np.nan, dtype="float64")
    valid = finite[1:] & finite[:-1]
    current = values[1:]
    previous = values[:-1]
    target = output[1:]
    target[valid] = current[valid] / previous[valid] - 1.0
    if np.isinf(output).any() or (output[np.isfinite(output)] <= -1.0).any():
        raise MatrixBuildError("FMP RETX 含无穷或 <= -1")
    return _as_frame(output, dates, symbols)


def build_total_return_view(
    close: pd.DataFrame,
    cash_dividend: pd.DataFrame,
) -> pd.DataFrame:
    """CRSP cash-return 公式：(C_t + D_t) / C_{t-1} - 1。"""
    dates, symbols, close_values, cash_values = _assert_same_axes(
        close,
        _CLOSE_MATRIX,
        cash_dividend,
        _CASH_MATRIX,
    )
    finite_close = np.isfinite(close_values) & (close_values > 0)
    finite_cash = np.isfinite(cash_values) & (cash_values >= 0)
    output = np.full(close_values.shape, np.nan, dtype="float64")
    valid = finite_close[1:] & finite_close[:-1] & finite_cash[1:]
    current_wealth = close_values[1:] + cash_values[1:]
    previous = close_values[:-1]
    target = output[1:]
    target[valid] = current_wealth[valid] / previous[valid] - 1.0
    if np.isinf(output).any() or (output[np.isfinite(output)] <= -1.0).any():
        raise MatrixBuildError("FMP cash total return 含无穷或 <= -1")
    return _as_frame(output, dates, symbols)


def build_total_return_price_view(
    close: pd.DataFrame,
    cash_dividend: pd.DataFrame,
) -> pd.DataFrame:
    """累计现金全收益价格；事件日无价时从该事件起对该证券 fail-closed。"""
    dates, symbols, close_values, cash_values = _assert_same_axes(
        close,
        _CLOSE_MATRIX,
        cash_dividend,
        _CASH_MATRIX,
    )
    finite_close = np.isfinite(close_values) & (close_values > 0)
    has_close = finite_close.any(axis=0)
    first_close_positions = finite_close.argmax(axis=0)
    row_positions = np.arange(len(dates), dtype="int64")[:, None]
    after_anchor = has_close[None, :] & (
        row_positions > first_close_positions[None, :]
    )

    positive_cash = np.isfinite(cash_values) & (cash_values > 0)
    priced_events = positive_cash & finite_close & after_anchor
    unresolved_events = (
        (positive_cash & ~finite_close)
        | (np.isnan(cash_values) & finite_close)
    ) & after_anchor

    reinvestment = np.ones(close_values.shape, dtype="float64")
    reinvestment[priced_events] += (
        cash_values[priced_events] / close_values[priced_events]
    )
    np.cumprod(reinvestment, axis=0, out=reinvestment)
    unresolved_from_event = np.maximum.accumulate(unresolved_events, axis=0)

    output = close_values * reinvestment
    output[~finite_close | unresolved_from_event] = np.nan
    finite_output = output[np.isfinite(output)]
    if (
        np.isinf(output).any()
        or (finite_output <= 0).any()
    ):
        raise MatrixBuildError("FMP cash total-return price 含无穷或非正值")
    return _as_frame(output, dates, symbols)


def build_cash_total_return_adj_factor_view(
    close: pd.DataFrame,
    total_return_price: pd.DataFrame,
) -> pd.DataFrame:
    """现金全收益后复权乘数 A_t = TRP_t / C_t。"""
    dates, symbols, close_values, total_price_values = _assert_same_axes(
        close,
        _CLOSE_MATRIX,
        total_return_price,
        _TOTAL_RETURN_PRICE_MATRIX,
    )
    valid = (
        np.isfinite(close_values)
        & (close_values > 0)
        & np.isfinite(total_price_values)
        & (total_price_values > 0)
    )
    output = np.full(close_values.shape, np.nan, dtype="float64")
    output[valid] = total_price_values[valid] / close_values[valid]
    finite_output = output[np.isfinite(output)]
    if np.isinf(output).any() or (finite_output <= 0).any():
        raise MatrixBuildError("FMP cash total-return adjfactor 含无穷或非正值")

    has_value = valid.any(axis=0)
    first_positions = valid.argmax(axis=0)
    first_factors = output[first_positions, np.arange(len(symbols))]
    if has_value.any() and not np.allclose(
        first_factors[has_value],
        1.0,
        rtol=1e-12,
        atol=1e-12,
    ):
        raise MatrixBuildError("FMP cash total-return adjfactor 首个可定价 bar 未锚定为 1")
    return _as_frame(output, dates, symbols)


def build_cash_total_return_adjusted_price_view(
    price: pd.DataFrame,
    adj_factor: pd.DataFrame,
    *,
    price_name: str,
) -> pd.DataFrame:
    """把同轴 FMP full 价格字段乘现金全收益 adjfactor。"""
    dates, symbols, price_values, factor_values = _assert_same_axes(
        price,
        price_name,
        adj_factor,
        _CASH_TOTAL_RETURN_ADJ_FACTOR_MATRIX,
    )
    valid = (
        np.isfinite(price_values)
        & (price_values > 0)
        & np.isfinite(factor_values)
        & (factor_values > 0)
    )
    output = np.full(price_values.shape, np.nan, dtype="float64")
    output[valid] = price_values[valid] * factor_values[valid]
    finite_output = output[np.isfinite(output)]
    if np.isinf(output).any() or (finite_output <= 0).any():
        raise MatrixBuildError(
            f"FMP cash total-return adjusted {price_name} 含无穷或非正值"
        )
    return _as_frame(output, dates, symbols)


def build_actual_volume_view(
    nominal_volume: pd.DataFrame,
    full_close_axis: pd.DataFrame,
) -> pd.DataFrame:
    """把 non-split-adjusted 原始成交股数无填充地对齐到 full close 主轴。"""
    dates, symbols, _ = _wide_axes(full_close_axis, _CLOSE_MATRIX)
    values = _align_values(
        nominal_volume,
        _NOMINAL_VOLUME_MATRIX,
        dates,
        symbols,
    )
    output = np.where(np.isfinite(values) & (values >= 0), values, np.nan)
    if np.isinf(output).any() or (output[np.isfinite(output)] < 0).any():
        raise MatrixBuildError("FMP actual volume 含无穷或负值")
    return _as_frame(output, dates, symbols)


def build_cash_adjusted_ohlc4_amount_proxy_view(
    open_: pd.DataFrame,
    high: pd.DataFrame,
    low: pd.DataFrame,
    close: pd.DataFrame,
    actual_volume: pd.DataFrame,
) -> pd.DataFrame:
    """A_proxy = cash-total-return-adjusted OHLC4 × actual traded volume。"""
    dates, symbols, ohlc4 = _ohlc4_values(
        open_,
        high,
        low,
        close,
        names=(
            _ADJUSTED_OPEN_MATRIX,
            _ADJUSTED_HIGH_MATRIX,
            _ADJUSTED_LOW_MATRIX,
            _ADJUSTED_CLOSE_MATRIX,
        ),
    )
    volume = _align_values(
        actual_volume,
        _ACTUAL_VOLUME_MATRIX,
        dates,
        symbols,
    )
    valid = np.isfinite(ohlc4) & np.isfinite(volume) & (volume >= 0)
    output = np.full(ohlc4.shape, np.nan, dtype="float64")
    output[valid] = ohlc4[valid] * volume[valid]
    finite_output = output[np.isfinite(output)]
    if np.isinf(output).any() or (finite_output < 0).any():
        raise MatrixBuildError("FMP adjusted OHLC4 amount proxy 含无穷或负值")
    return _as_frame(output, dates, symbols)


def build_cash_adjusted_ohlc4_vwap_proxy_view(
    amount_proxy: pd.DataFrame,
    actual_volume: pd.DataFrame,
) -> pd.DataFrame:
    """VWAP_proxy = A_proxy / V_actual；零成交量时未定义并保持 NaN。"""
    dates, symbols, amount_values = _wide_axes(
        amount_proxy,
        _AMOUNT_PROXY_MATRIX,
    )
    volume = _align_values(
        actual_volume,
        _ACTUAL_VOLUME_MATRIX,
        dates,
        symbols,
    )
    valid = (
        np.isfinite(amount_values)
        & (amount_values >= 0)
        & np.isfinite(volume)
        & (volume > 0)
    )
    output = np.full(amount_values.shape, np.nan, dtype="float64")
    output[valid] = amount_values[valid] / volume[valid]
    finite_output = output[np.isfinite(output)]
    if np.isinf(output).any() or (finite_output <= 0).any():
        raise MatrixBuildError("FMP adjusted OHLC4 VWAP proxy 含无穷或非正值")
    return _as_frame(output, dates, symbols)


def build_total_market_cap_turnover_view(
    nominal_open: pd.DataFrame,
    nominal_high: pd.DataFrame,
    nominal_low: pd.DataFrame,
    nominal_close: pd.DataFrame,
    actual_volume: pd.DataFrame,
    market_cap: pd.DataFrame,
) -> pd.DataFrame:
    """ABCM turnover proxy = nominal OHLC4 × actual volume / total marketCap。"""
    dates, symbols, volume_values = _wide_axes(
        actual_volume,
        _ACTUAL_VOLUME_MATRIX,
    )
    _, _, nominal_ohlc4_narrow = _ohlc4_values(
        nominal_open,
        nominal_high,
        nominal_low,
        nominal_close,
        names=(
            _NOMINAL_OPEN_MATRIX,
            _NOMINAL_HIGH_MATRIX,
            _NOMINAL_LOW_MATRIX,
            _NOMINAL_CLOSE_MATRIX,
        ),
    )
    nominal_dates, nominal_symbols, _ = _wide_axes(
        nominal_close,
        _NOMINAL_CLOSE_MATRIX,
    )
    nominal_ohlc4 = pd.DataFrame(
        nominal_ohlc4_narrow,
        index=nominal_dates,
        columns=nominal_symbols,
    ).reindex(index=dates, columns=symbols).to_numpy(dtype="float64", copy=False)
    market_aligned = _align_values(
        market_cap,
        _MARKET_CAP_MATRIX,
        dates,
        symbols,
    )

    valid = (
        np.isfinite(volume_values)
        & (volume_values >= 0)
        & np.isfinite(nominal_ohlc4)
        & (nominal_ohlc4 > 0)
        & np.isfinite(market_aligned)
        & (market_aligned > 0)
    )
    output = np.full(volume_values.shape, np.nan, dtype="float64")
    output[valid] = (
        volume_values[valid] * nominal_ohlc4[valid] / market_aligned[valid]
    )
    finite_output = output[np.isfinite(output)]
    if np.isinf(output).any() or (finite_output < 0).any():
        raise MatrixBuildError("FMP total-market-cap turnover 含无穷或负值")
    return _as_frame(output, dates, symbols)


class FmpUsAcsAdjustedCashDividend1dMatrix(BaseMatrix):
    matrix_name = "fmp_us_acs_distribution_1d_adj_cash_dividend"
    source = "fmp"
    author = "panyue"
    form = "OTV"
    raw_cache_dir = "fmp/us_acs_dividend_event"
    matrix_source = "FMP stable/dividends adjDividend + FMP full close + official US calendar"
    transform_desc = (
        "gross split-adjusted cash dividend per share; provider ex-date on session, "
        "otherwise first following official US session; same symbol/effective-date sum"
    )
    derivation = "source_normalized"
    owner_code = "matrix/fmp/us_acs_total_return.py"
    rebuild_hint = (
        "更新 FMP us_acs_dividend_event、us_acs_eod 与 US calendar 后全历史重建；"
        "provider adjusted history 可能因后续公司行为改写"
    )
    scope = "FMP US full EOD 证券轴"
    adjusted = "FMP adjDividend; same scale as historical-price-eod/full close"
    frequency = "1d"
    known_limitations = (
        "只覆盖 FMP 提供的税前现金分红（含 special/irregular），不覆盖退市收益、换股对价或缺失非现金分配。",
        "provider ex-date 非官方 session 时向后映射首个官方 US session，并保留 raw 原日期用于上游审计。",
        "FMP 以 ticker 而非永久证券 ID 标识事件，ticker 复用仍需 security master 隔离。",
        "超出 full close 日期/证券轴的事件不进入日度矩阵。",
        "同一经济事件若存在多个不同 adjDividend，事件日置 NaN，禁止重复计入或猜测保留版本。",
    )
    loader = _DIVIDEND_LOADER
    dependencies = (
        MatrixDependency(
            ref=".data/raw/fmp/us_acs_dividend_event",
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
            loader=_DIVIDEND_LOADER,
            date_col="date",
            unique_key=_RAW_UNIQUE_KEY,
        )
        close = ctx.load_matrix(_CLOSE_MATRIX, keep_ann=True)
        calendar = ctx.load_matrix(_CALENDAR_MATRIX, keep_ann=True)
        return build_adjusted_cash_dividend_view(raw, close, calendar)


class FmpUsAcsRetx1dMatrix(BaseMatrix):
    matrix_name = "fmp_us_acs_stock_return_1d_retx"
    source = "fmp"
    author = "panyue"
    form = "OTV"
    matrix_source = "FMP historical-price-eod/full close"
    transform_desc = "RETX_t = C_t / C_(t-1) - 1 on adjacent official US sessions"
    derivation = "source_normalized"
    owner_code = "matrix/fmp/us_acs_total_return.py"
    rebuild_hint = "重建 FMP full close 后全历史重建"
    scope = "FMP US full EOD 证券轴"
    adjusted = "provider-adjusted ex-distribution return"
    frequency = "1d"
    known_limitations = (
        "相邻 session 任一端缺有效 close 时为 NaN，不跨缺口猜日收益。",
        "FMP full close 的历史尺度可能因后续公司行为改写；收益比例应保持不变但必须重跑 DQ。",
        "不含现金分红、退市收益或终止对价。",
    )
    dependencies = (
        MatrixDependency(ref=_CLOSE_MATRIX, ref_type="matrix", fields=("close",)),
    )

    def build(self, ctx):
        return build_retx_view(ctx.load_matrix(_CLOSE_MATRIX, keep_ann=True))


class FmpUsAcsCashTotalReturn1dMatrix(BaseMatrix):
    matrix_name = "fmp_us_acs_stock_return_1d_total_return"
    source = "fmp"
    author = "panyue"
    form = "OTV"
    matrix_source = "FMP full close + FMP adjusted cash dividend"
    transform_desc = "cash RET_t = (C_t + D_t) / C_(t-1) - 1"
    derivation = "source_normalized"
    owner_code = "matrix/fmp/us_acs_total_return.py"
    rebuild_hint = "先重建 full close 与 adjusted cash dividend，再全历史重建"
    scope = "FMP US full EOD 证券轴"
    adjusted = "cash-total-return-partial"
    frequency = "1d"
    known_limitations = (
        "只含 FMP adjDividend 现金分配；退市收益、终止对价和缺失非现金分配尚未加入。",
        "相邻 session 任一端缺有效 close 时为 NaN，不跨缺口猜日收益。",
        "不用于退市前信号；未来事件不得回填为历史可见信息。",
    )
    dependencies = (
        MatrixDependency(ref=_CLOSE_MATRIX, ref_type="matrix", fields=("close",)),
        MatrixDependency(ref=_CASH_MATRIX, ref_type="matrix", fields=("adjDividend",)),
    )

    def build(self, ctx):
        close = ctx.load_matrix(_CLOSE_MATRIX, keep_ann=True)
        cash = ctx.load_matrix(_CASH_MATRIX, keep_ann=True)
        return build_total_return_view(close, cash)


class FmpUsAcsCashTotalReturnPrice1dMatrix(BaseMatrix):
    matrix_name = "fmp_us_acs_stock_return_1d_total_return_price"
    source = "fmp"
    author = "panyue"
    form = "OTV"
    matrix_source = "FMP full close + FMP adjusted cash dividend"
    transform_desc = "TRP_t = C_t * cumulative_product(1 + D_e / C_e)"
    derivation = "source_normalized"
    owner_code = "matrix/fmp/us_acs_total_return.py"
    rebuild_hint = "先重建 full close 与 adjusted cash dividend，再全历史重建"
    scope = "FMP US full EOD 证券轴"
    adjusted = "cash-total-return-price-partial"
    frequency = "1d"
    known_limitations = (
        "这是以每股首个有效 FMP full close 为锚的研究价格，不是名义可交易价。",
        "事件日无有效 close 时无法确定 CRSP 式再投资价，从该事件起对该证券 fail-closed。",
        "只含 FMP adjDividend 现金分配；退市收益、终止对价和缺失非现金分配尚未加入。",
        "FMP 以 ticker 而非永久证券 ID 标识历史，ticker 复用仍需 security master 隔离。",
    )
    dependencies = (
        MatrixDependency(ref=_CLOSE_MATRIX, ref_type="matrix", fields=("close",)),
        MatrixDependency(ref=_CASH_MATRIX, ref_type="matrix", fields=("adjDividend",)),
    )

    def build(self, ctx):
        close = ctx.load_matrix(_CLOSE_MATRIX, keep_ann=True)
        cash = ctx.load_matrix(_CASH_MATRIX, keep_ann=True)
        return build_total_return_price_view(close, cash)


class FmpUsAcsCashTotalReturnAdjFactor1dMatrix(BaseMatrix):
    matrix_name = "fmp_us_acs_eod_1d_cash_total_return_adj_factor"
    source = "fmp"
    author = "panyue"
    form = "OTV"
    matrix_source = "FMP cash total-return price / FMP full close"
    transform_desc = "A_t = TRP_t / C_t = cumulative_product(1 + D_e / C_e)"
    derivation = "source_normalized"
    owner_code = "matrix/fmp/us_acs_total_return.py"
    rebuild_hint = "先重建 full close、adjusted cash dividend 与 total-return price，再全历史重建"
    scope = "FMP US full EOD 证券轴"
    adjusted = "cash-total-return-adjfactor-partial"
    frequency = "1d"
    known_limitations = (
        "只加入 FMP adjDividend 现金分配，不含退市收益、终止对价或缺失非现金分配。",
        "这是研究用后复权乘数，不是当时可成交价格；首个可定价 bar 锚定为 1。",
        "事件日无有效 close 或现金金额歧义时，沿用 total-return price 的 fail-closed NaN。",
        "FMP 以 ticker 而非永久证券 ID 标识历史，ticker 复用仍需后续身份层隔离。",
    )
    dependencies = (
        MatrixDependency(ref=_CLOSE_MATRIX, ref_type="matrix", fields=("close",)),
        MatrixDependency(
            ref=_TOTAL_RETURN_PRICE_MATRIX,
            ref_type="matrix",
            fields=("total_return_price",),
        ),
    )

    def build(self, ctx):
        close = ctx.load_matrix(_CLOSE_MATRIX, keep_ann=True)
        total_return_price = ctx.load_matrix(
            _TOTAL_RETURN_PRICE_MATRIX,
            keep_ann=True,
        )
        return build_cash_total_return_adj_factor_view(
            close,
            total_return_price,
        )


class _FmpUsAcsCashTotalReturnAdjustedPriceBase(BaseMatrix):
    source = "fmp"
    author = "panyue"
    form = "OTV"
    matrix_source = "FMP full price field × FMP cash total-return adjfactor"
    transform_desc = "P_cash_tr_adj_t = P_full_t * cash_total_return_adj_factor_t"
    derivation = "source_normalized"
    owner_code = "matrix/fmp/us_acs_total_return.py"
    rebuild_hint = "先重建 FMP full OHLCV、cash total-return price 与 adjfactor，再重建本价格字段"
    scope = "FMP US full EOD 证券轴"
    adjusted = "split-and-cash-total-return-adjusted-partial"
    frequency = "1d"
    price_matrix = ""
    known_limitations = (
        "这是以现金分红再投资构造的研究价格，不是名义可交易价。",
        "只加入 FMP adjDividend 现金分配，不含退市收益、终止对价或缺失非现金分配。",
        "现金分红不改变成交量；实际成交股数另取 fmp_us_acs_eod_1d_volume_actual。",
        "事件日无有效 close 或现金金额歧义时，沿用 adjfactor 的 fail-closed NaN。",
    )

    def build(self, ctx):
        price = ctx.load_matrix(self.price_matrix, keep_ann=True)
        factor = ctx.load_matrix(
            _CASH_TOTAL_RETURN_ADJ_FACTOR_MATRIX,
            keep_ann=True,
        )
        return build_cash_total_return_adjusted_price_view(
            price,
            factor,
            price_name=self.price_matrix,
        )


class FmpUsAcsCashTotalReturnAdjustedOpen1dMatrix(
    _FmpUsAcsCashTotalReturnAdjustedPriceBase
):
    matrix_name = "fmp_us_acs_eod_1d_open_cash_total_return_adj"
    price_matrix = _OPEN_MATRIX
    dependencies = (
        MatrixDependency(ref=_OPEN_MATRIX, ref_type="matrix", fields=("open",)),
        MatrixDependency(
            ref=_CASH_TOTAL_RETURN_ADJ_FACTOR_MATRIX,
            ref_type="matrix",
            fields=("adj_factor",),
        ),
    )


class FmpUsAcsCashTotalReturnAdjustedHigh1dMatrix(
    _FmpUsAcsCashTotalReturnAdjustedPriceBase
):
    matrix_name = "fmp_us_acs_eod_1d_high_cash_total_return_adj"
    price_matrix = _HIGH_MATRIX
    dependencies = (
        MatrixDependency(ref=_HIGH_MATRIX, ref_type="matrix", fields=("high",)),
        MatrixDependency(
            ref=_CASH_TOTAL_RETURN_ADJ_FACTOR_MATRIX,
            ref_type="matrix",
            fields=("adj_factor",),
        ),
    )


class FmpUsAcsCashTotalReturnAdjustedLow1dMatrix(
    _FmpUsAcsCashTotalReturnAdjustedPriceBase
):
    matrix_name = "fmp_us_acs_eod_1d_low_cash_total_return_adj"
    price_matrix = _LOW_MATRIX
    dependencies = (
        MatrixDependency(ref=_LOW_MATRIX, ref_type="matrix", fields=("low",)),
        MatrixDependency(
            ref=_CASH_TOTAL_RETURN_ADJ_FACTOR_MATRIX,
            ref_type="matrix",
            fields=("adj_factor",),
        ),
    )


class FmpUsAcsCashTotalReturnAdjustedClose1dMatrix(
    _FmpUsAcsCashTotalReturnAdjustedPriceBase
):
    matrix_name = "fmp_us_acs_eod_1d_close_cash_total_return_adj"
    price_matrix = _CLOSE_MATRIX
    dependencies = (
        MatrixDependency(ref=_CLOSE_MATRIX, ref_type="matrix", fields=("close",)),
        MatrixDependency(
            ref=_CASH_TOTAL_RETURN_ADJ_FACTOR_MATRIX,
            ref_type="matrix",
            fields=("adj_factor",),
        ),
    )


class FmpUsAcsCashTotalReturnAdjustedVwap1dMatrix(
    _FmpUsAcsCashTotalReturnAdjustedPriceBase
):
    """0.3.11 legacy provider-VWAP 产物；0.3.12 新特征禁止消费。"""

    matrix_name = "fmp_us_acs_eod_1d_vwap_cash_total_return_adj"
    price_matrix = _VWAP_MATRIX
    adjusted = "legacy-provider-vwap-cash-adjusted; forbidden-for-us-abcm-0.3.12"
    known_limitations = (
        "FMP provider VWAP 与 full OHLC 的拆并股价格尺度并不稳定，本类仅保留历史审计。",
        "US ABCM 0.3.12 及后续新特征严禁消费本矩阵，应使用显式 OHLC4 A/V proxy。",
    )
    dependencies = (
        MatrixDependency(ref=_VWAP_MATRIX, ref_type="matrix", fields=("vwap",)),
        MatrixDependency(
            ref=_CASH_TOTAL_RETURN_ADJ_FACTOR_MATRIX,
            ref_type="matrix",
            fields=("adj_factor",),
        ),
    )


class FmpUsAcsActualVolume1dMatrix(BaseMatrix):
    matrix_name = "fmp_us_acs_eod_1d_volume_actual"
    source = "fmp"
    author = "panyue"
    form = "OTV"
    matrix_source = "FMP non-split-adjusted volume aligned to FMP full close axes"
    transform_desc = "V_actual = nominal/as-traded volume; deterministic reindex, no fill"
    derivation = "source_normalized"
    owner_code = "matrix/fmp/us_acs_total_return.py"
    rebuild_hint = "先重建 nominal volume 与 full close，再重建本矩阵"
    scope = "FMP US full EOD 主轴"
    adjusted = "actual/as-traded volume; no cash or split back-adjustment"
    frequency = "1d"
    known_limitations = (
        "只覆盖 non-split-adjusted endpoint 有值的证券；缺失保持 NaN，不用 full volume 回填。",
        "volume=0 保留为真实零成交量；现金分红不改变 V。",
        "FMP 以 ticker 而非永久证券 ID 标识历史，ticker 复用仍需身份层隔离。",
    )
    dependencies = (
        MatrixDependency(
            ref=_NOMINAL_VOLUME_MATRIX,
            ref_type="matrix",
            fields=("volume",),
        ),
        MatrixDependency(ref=_CLOSE_MATRIX, ref_type="matrix", fields=("close",)),
    )

    def build(self, ctx):
        nominal_volume = ctx.load_matrix(_NOMINAL_VOLUME_MATRIX, keep_ann=True)
        close = ctx.load_matrix(_CLOSE_MATRIX, keep_ann=True)
        return build_actual_volume_view(nominal_volume, close)


class FmpUsAcsCashAdjustedOhlc4AmountProxy1dMatrix(BaseMatrix):
    matrix_name = "fmp_us_acs_eod_1d_amount_ohlc4_cash_total_return_adj_proxy"
    source = "fmp"
    author = "panyue"
    form = "OTV"
    matrix_source = "cash-adjusted OHLC4 × FMP actual/as-traded volume"
    transform_desc = "A_proxy_t = mean(O_adj,H_adj,L_adj,C_adj) * V_actual_t"
    derivation = "source_normalized"
    owner_code = "matrix/fmp/us_acs_total_return.py"
    rebuild_hint = "先重建四个 cash-adjusted OHLC 与 actual volume，再重建本矩阵"
    scope = "FMP US full EOD 主轴"
    adjusted = "split-and-cash-total-return-adjusted OHLC4 amount proxy"
    frequency = "1d"
    known_limitations = (
        "FMP 日线没有真实成交额，本矩阵是 ABCM OHLC4×volume 代理，不是逐笔成交额。",
        "价格使用研究型现金全收益调整价，因此金额也不是当时可结算的名义美元成交额。",
        "actual volume=0 时代理成交额为 0；输入缺失或 OHLC 结构非法时为 NaN。",
    )
    dependencies = (
        MatrixDependency(ref=_ADJUSTED_OPEN_MATRIX, ref_type="matrix", fields=("open",)),
        MatrixDependency(ref=_ADJUSTED_HIGH_MATRIX, ref_type="matrix", fields=("high",)),
        MatrixDependency(ref=_ADJUSTED_LOW_MATRIX, ref_type="matrix", fields=("low",)),
        MatrixDependency(ref=_ADJUSTED_CLOSE_MATRIX, ref_type="matrix", fields=("close",)),
        MatrixDependency(ref=_ACTUAL_VOLUME_MATRIX, ref_type="matrix", fields=("volume",)),
    )

    def build(self, ctx):
        return build_cash_adjusted_ohlc4_amount_proxy_view(
            ctx.load_matrix(_ADJUSTED_OPEN_MATRIX, keep_ann=True),
            ctx.load_matrix(_ADJUSTED_HIGH_MATRIX, keep_ann=True),
            ctx.load_matrix(_ADJUSTED_LOW_MATRIX, keep_ann=True),
            ctx.load_matrix(_ADJUSTED_CLOSE_MATRIX, keep_ann=True),
            ctx.load_matrix(_ACTUAL_VOLUME_MATRIX, keep_ann=True),
        )


class FmpUsAcsCashAdjustedOhlc4VwapProxy1dMatrix(BaseMatrix):
    matrix_name = "fmp_us_acs_eod_1d_vwap_ohlc4_cash_total_return_adj_proxy"
    source = "fmp"
    author = "panyue"
    form = "OTV"
    matrix_source = "local adjusted OHLC4 amount proxy / FMP actual volume"
    transform_desc = "VWAP_proxy_t = A_proxy_t / V_actual_t"
    derivation = "source_normalized"
    owner_code = "matrix/fmp/us_acs_total_return.py"
    rebuild_hint = "先重建 adjusted OHLC4 amount proxy 与 actual volume，再重建本矩阵"
    scope = "FMP US full EOD 主轴"
    adjusted = "split-and-cash-total-return-adjusted OHLC4 VWAP proxy"
    frequency = "1d"
    known_limitations = (
        "该值由 A_proxy/V_actual 得到，等于 adjusted OHLC4，不是逐笔真实 VWAP。",
        "严禁使用或回填 FMP provider VWAP；actual volume<=0 时保持 NaN。",
    )
    dependencies = (
        MatrixDependency(ref=_AMOUNT_PROXY_MATRIX, ref_type="matrix", fields=("amount",)),
        MatrixDependency(ref=_ACTUAL_VOLUME_MATRIX, ref_type="matrix", fields=("volume",)),
    )

    def build(self, ctx):
        return build_cash_adjusted_ohlc4_vwap_proxy_view(
            ctx.load_matrix(_AMOUNT_PROXY_MATRIX, keep_ann=True),
            ctx.load_matrix(_ACTUAL_VOLUME_MATRIX, keep_ann=True),
        )


class FmpUsAcsTotalMarketCapTurnover1dMatrix(BaseMatrix):
    matrix_name = "fmp_us_acs_eod_1d_turnover_total_market_cap"
    source = "fmp"
    author = "panyue"
    form = "OTV"
    matrix_source = "FMP nominal OHLC4 + actual volume + historical marketCap"
    transform_desc = "turnover_t = nominal_OHLC4_t * V_actual_t / marketCap_t"
    derivation = "source_normalized"
    owner_code = "matrix/fmp/us_acs_total_return.py"
    rebuild_hint = "更新 FMP nominal OHLCV、actual volume 或 historical marketCap 后重建"
    scope = "FMP US full EOD 证券轴"
    adjusted = "nominal/as-traded amount proxy; economic total-market-cap denominator"
    frequency = "1d"
    known_limitations = (
        "分母是总市值而非流通市值，因此数值通常低于以自由流通市值计算的 turnover。",
        "marketCap 缺失、非正或受 FMP 5000 行历史上限影响时保持 NaN，不回填或猜测。",
        "marketCap 是经济总值，不乘 split/cash adjfactor；公式使用 nominal OHLC4 与 actual volume。",
        "FMP 没有真实日度成交额，因此分子是 nominal OHLC4×actual volume 的成交额代理；actual volume 本身不是代理。",
    )
    dependencies = (
        MatrixDependency(ref=_NOMINAL_OPEN_MATRIX, ref_type="matrix", fields=("open",)),
        MatrixDependency(ref=_NOMINAL_HIGH_MATRIX, ref_type="matrix", fields=("high",)),
        MatrixDependency(ref=_NOMINAL_LOW_MATRIX, ref_type="matrix", fields=("low",)),
        MatrixDependency(ref=_NOMINAL_CLOSE_MATRIX, ref_type="matrix", fields=("close",)),
        MatrixDependency(ref=_ACTUAL_VOLUME_MATRIX, ref_type="matrix", fields=("volume",)),
        MatrixDependency(
            ref=_MARKET_CAP_MATRIX,
            ref_type="matrix",
            fields=("marketCap",),
        ),
    )

    def build(self, ctx):
        return build_total_market_cap_turnover_view(
            ctx.load_matrix(_NOMINAL_OPEN_MATRIX, keep_ann=True),
            ctx.load_matrix(_NOMINAL_HIGH_MATRIX, keep_ann=True),
            ctx.load_matrix(_NOMINAL_LOW_MATRIX, keep_ann=True),
            ctx.load_matrix(_NOMINAL_CLOSE_MATRIX, keep_ann=True),
            ctx.load_matrix(_ACTUAL_VOLUME_MATRIX, keep_ann=True),
            ctx.load_matrix(_MARKET_CAP_MATRIX, keep_ann=True),
        )


__all__ = [
    "FmpUsAcsActualVolume1dMatrix",
    "FmpUsAcsAdjustedCashDividend1dMatrix",
    "FmpUsAcsCashAdjustedOhlc4AmountProxy1dMatrix",
    "FmpUsAcsCashAdjustedOhlc4VwapProxy1dMatrix",
    "FmpUsAcsCashTotalReturnAdjFactor1dMatrix",
    "FmpUsAcsCashTotalReturnAdjustedClose1dMatrix",
    "FmpUsAcsCashTotalReturnAdjustedHigh1dMatrix",
    "FmpUsAcsCashTotalReturnAdjustedLow1dMatrix",
    "FmpUsAcsCashTotalReturnAdjustedOpen1dMatrix",
    "FmpUsAcsCashTotalReturnAdjustedVwap1dMatrix",
    "FmpUsAcsCashTotalReturn1dMatrix",
    "FmpUsAcsCashTotalReturnPrice1dMatrix",
    "FmpUsAcsRetx1dMatrix",
    "FmpUsAcsTotalMarketCapTurnover1dMatrix",
    "build_adjusted_cash_dividend_view",
    "build_actual_volume_view",
    "build_cash_adjusted_ohlc4_amount_proxy_view",
    "build_cash_adjusted_ohlc4_vwap_proxy_view",
    "build_cash_total_return_adj_factor_view",
    "build_cash_total_return_adjusted_price_view",
    "build_retx_view",
    "build_total_market_cap_turnover_view",
    "build_total_return_price_view",
    "build_total_return_view",
]
