"""MatrixDataSource — rqalpha AbstractDataSource 适配器.

数据访问:
- 统一走 quant_core.matrix.MatrixAdapter (与 factor.runner 一致)
- 字段映射通过 mod_config 注入, 不写死 Python 常量

★ 符号格式边界
- matrix / pools / features 物理与全局默认风格统一为 Wind 格式 ``.SH/.SZ/.BJ``
- **rqalpha 引擎内部使用 obid (``.XSHG/.XSHE/.BJSE``)**，因此本类在未传入
  ``matrix_adapter`` 时显式构造 ``MatrixAdapter(code_style='ricequant')``；若调用方
  传入了 ``code_style != 'ricequant'``（如全局默认 ``'wind'``）的 adapter，本类在
  ``_adapter_get_matrix`` 边界自动完成零拷贝列名翻译，保障全局 Wind 风格与 rqalpha
  完全解耦兼容。

约束按需启用:
- 通过 BacktestConstraints 配置每种约束 (off/matrix/derived); 用户给数据则该约束生效, 不给则降级
- 详见 quant_core.data.rqalpha_bridge.constraints

P11 (项目独立性): 仅依赖 quant_core + rqalpha (pip 三方包), 0 外部仓库依赖.
"""

from __future__ import annotations

from collections import OrderedDict
from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from datetime import datetime
from numbers import Integral

import numpy as np
import pandas as pd
from rqalpha.const import INSTRUMENT_TYPE, TRADING_CALENDAR_TYPE
from rqalpha.interface import AbstractDataSource
from rqalpha.model.instrument import Instrument
from rqalpha.utils.datetime_func import convert_date_to_int
from rqalpha.utils.typing import DateLike

from quant_core.data.rqalpha_bridge.constraints import (
    BacktestConstraints,
    infer_board_type,
)
from quant_core.data.rqalpha_bridge.field_mapping import (
    default_field_mapping,
    default_listed_date_mapping,
    obid_to_secucode,
    to_obid,
)
from quant_core.matrix import MatrixAdapter
from quant_core.matrix.code_style import translate, translate_columns

# 基础 bar dtype (OHLCV); limit_up/limit_down 在 price_limit 启用时动态拼到结构数组
_BAR_BASE_FIELDS = ("open", "high", "low", "close", "volume", "total_turnover")
_DEFAULT_BAR_CACHE_DATES = 8
# A single-market full-universe RQAlpha run currently reaches roughly five to
# six thousand instruments.  8192 keeps that ordinary-disk working set hot
# without allowing the per-datasource structured-history cache to grow without
# bound.  Larger multi-market universes can raise the constructor parameter.
_DEFAULT_STRUCTURED_BAR_CACHE_SIZE = 8_192
_BAR_DTYPE_BASE = np.dtype([
    ("datetime", np.uint64),
    ("open", np.float64),
    ("high", np.float64),
    ("low", np.float64),
    ("close", np.float64),
    ("volume", np.float64),
    ("total_turnover", np.float64),
])
_BAR_DTYPE_WITH_LIMIT = np.dtype([
    ("datetime", np.uint64),
    ("open", np.float64),
    ("high", np.float64),
    ("low", np.float64),
    ("close", np.float64),
    ("volume", np.float64),
    ("total_turnover", np.float64),
    ("limit_up", np.float64),
    ("limit_down", np.float64),
])

# rqalpha dividend ndarray 期望字段 (见 sys_accounts position_model._handle_dividend_book_closure)
_DIVIDEND_DTYPE = np.dtype([
    # Keep 8-digit dates signed.  NumPy 1.26 promotes divmod(uint64, int)
    # to float64, while RQAlpha's _int_to_date passes the divmod results
    # directly to datetime.date and therefore crashes.  int64 remains an
    # exact integer on both NumPy 1.x and 2.x.
    ("announcement_date", np.int64),
    ("ex_dividend_date", np.int64),
    ("book_closure_date", np.int64),
    ("payable_date", np.int64),
    ("dividend_cash_before_tax", np.float64),
    ("round_lot", np.uint32),
])


@dataclass(frozen=True)
class _BarCrossSection:
    """One immutable, PIT-safe structured-bar cross-section."""

    positions: dict[str, int]
    values: np.ndarray


class MatrixDataSource(AbstractDataSource):
    """读 matrix 宽表给 rqalpha 用的 DataSource.

    Parameters
    ----------
    matrix_adapter : MatrixAdapter | None
        统一查询接口; 默认 MatrixAdapter().
    stock_fields / index_fields : dict[str, str] | None
        rqalpha 字段名 → matrix unique_name 映射; None=用 default_field_mapping().
    universe : list[str] | None
        限定 order_book_id; None=全市场 (内存大).
    listed_date_mapping : dict | None
        上市日数据合约; None=default_listed_date_mapping().
    constraints : BacktestConstraints | None
        回测约束配置 (price_limit/suspension/st/delist/dividend/split); None=全关 (兼容).
    bar_cache_dates : int
        每个 worker 保留的最近 PIT bar/history 截面日期数。缓存有界且按日期
        淘汰；同一日期、同一 matrix 只调用一次 ``get_matrix(T=该日)``。
    structured_bar_cache_size : int
        普通 matrix-store 路径每个 DataSource 最多缓存的股票完整结构化 bar
        数组数。默认 8192，可覆盖典型单市场全量股票工作集；更大的跨市场
        universe 可显式调大。缓存按 LRU 淘汰且随 DataSource 生命周期释放。
    """

    def __init__(
        self,
        *,
        matrix_adapter: MatrixAdapter | None = None,
        stock_fields: dict[str, str] | None = None,
        index_fields: dict[str, str] | None = None,
        universe: list[str] | None = None,
        listed_date_mapping: dict | None = None,
        constraints: BacktestConstraints | None = None,
        bar_cache_dates: int = _DEFAULT_BAR_CACHE_DATES,
        structured_bar_cache_size: int = _DEFAULT_STRUCTURED_BAR_CACHE_SIZE,
    ) -> None:
        self.adapter = matrix_adapter or MatrixAdapter(code_style="ricequant")
        self.stock_fields = {**default_field_mapping("CS"), **(stock_fields or {})}
        self.index_fields = {**default_field_mapping("INDX"), **(index_fields or {})}
        self._listed_cfg = listed_date_mapping or default_listed_date_mapping()
        self.constraints = constraints or BacktestConstraints()
        # universe 输入归一化到 obid (兼容用户传 .SZ/.SH/.XSHE/.XSHG 任意格式);
        # RQAlphaPlusRunner 的前置位已转过, 这里再过一遍当二次兜底.
        self._universe_obid: set[str] | None = (
            {to_obid(s) for s in universe} if universe else None
        )
        self._field_cache: dict[tuple[str, str], pd.DataFrame] = {}
        self._extra_matrix_cache: dict[str, pd.DataFrame] = {}
        self._missing_matrices: set[str] = set()
        if isinstance(bar_cache_dates, bool) or int(bar_cache_dates) < 1:
            raise ValueError("bar_cache_dates must be a positive integer")
        if (
            isinstance(structured_bar_cache_size, bool)
            or not isinstance(structured_bar_cache_size, Integral)
            or structured_bar_cache_size < 1
        ):
            raise ValueError(
                "structured_bar_cache_size must be a positive integer"
            )
        self._bar_cache_dates = int(bar_cache_dates)
        self._structured_bar_cache_size = int(structured_bar_cache_size)
        self._bar_date_lru: OrderedDict[pd.Timestamp, None] = OrderedDict()
        self._bar_snapshot_cache: dict[
            tuple[pd.Timestamp, str, str], pd.Series
        ] = {}
        self._bar_cross_section_cache: dict[
            tuple[pd.Timestamp, str, int], _BarCrossSection
        ] = {}
        self._history_panel_cache: dict[tuple[pd.Timestamp, str], pd.DataFrame] = {}
        self._trading_calendar: pd.DatetimeIndex | None = None
        self._listed_dates: pd.Series | None = None
        self._delist_dates: pd.Series | None = None
        self._dividend_events: pd.DataFrame | None = None
        self._split_events: pd.DataFrame | None = None
        self._instruments: dict[str, Instrument] = {}
        # Per-run bounded LRU: 4096 was smaller than a typical all-market
        # working set and caused cyclic eviction; an unbounded dict retained
        # every symbol ever probed.  The configurable 8192 default covers a
        # normal single-market run while preserving a hard memory ceiling.
        self._structured_bars_cache: OrderedDict[str, np.ndarray] = OrderedDict()

    def _adapter_get_matrix(self, matrix_name: str, **kwargs) -> pd.DataFrame:
        """经 MatrixAdapter 读取 matrix，并保证出口列名始终为 rqalpha obid。"""
        adapter_style = getattr(self.adapter, "code_style", "ricequant")
        if adapter_style != "ricequant" and "columns" in kwargs and kwargs["columns"] is not None:
            kwargs = {
                **kwargs,
                "columns": [
                    translate(str(c), adapter_style) for c in kwargs["columns"]
                ],
            }
        frame = self.adapter.get_matrix(matrix_name, **kwargs)
        if adapter_style != "ricequant" and not frame.empty:
            frame = translate_columns(frame, "ricequant")
        return frame

    # ---- 字段加载 ------------------------------------------------
    def _load_matrix_by_name(self, matrix_name: str) -> pd.DataFrame | None:
        """从 MatrixAdapter 加载 matrix，保证出口列名为 rqalpha obid。"""
        if matrix_name in self._extra_matrix_cache:
            return self._extra_matrix_cache[matrix_name]
        if matrix_name in self._missing_matrices:
            return None
        try:
            df = self._adapter_get_matrix(matrix_name, warn_stale=False)
        except FileNotFoundError:
            if getattr(self.adapter, "strict_preload", False):
                # A strict worker must never turn an incomplete preload bundle
                # into a silently degraded backtest.  Missing optional disk
                # mappings remain backward-compatible below, while every
                # matrix reached by a strict preload contract is mandatory.
                raise
            # Missing optional mappings (most notably INDX close in stock-only
            # backtests) must not probe the backing matrix store once per instrument.
            self._missing_matrices.add(matrix_name)
            return None
        df.index = pd.to_datetime(df.index) if not isinstance(df.index, pd.RangeIndex) else df.index
        self._extra_matrix_cache[matrix_name] = df
        return df

    def _load_field(self, instrument_type: str, field: str) -> pd.DataFrame | None:
        cache_key = (instrument_type, field)
        if cache_key in self._field_cache:
            return self._field_cache[cache_key]
        mapping = self.stock_fields if instrument_type == "CS" else self.index_fields
        matrix_name = mapping.get(field)
        if not matrix_name:
            return None
        df = self._load_matrix_by_name(matrix_name)
        if df is None:
            return None
        if (
            instrument_type == "CS"
            and self._universe_obid is not None
            and not getattr(self.adapter, "is_preloaded", False)
        ):
            keep = [c for c in df.columns if c in self._universe_obid]
            if len(keep) != len(df.columns):
                df = df.loc[:, keep]
        self._field_cache[cache_key] = df
        return df

    def _load_bar_snapshot(self, instrument_type: str, field: str, dt) -> pd.Series:
        """Return one PIT-safe bar cross-section for ``dt``.

        RQAlpha asks ``get_bar`` once per instrument.  The first request on a
        trading day consumes the physical matrix through
        ``MatrixAdapter.get_matrix(T=dt, start=dt, end=dt)``; all remaining
        instruments reuse that date-local Series.  Only the current date is
        retained, so a full-market run does not accumulate thousands of daily
        snapshots per worker.
        """
        date_key = self._touch_bar_cache_date(dt)
        cache_key = (date_key, instrument_type, field)
        cached = self._bar_snapshot_cache.get(cache_key)
        if cached is not None:
            return cached

        mapping = self.stock_fields if instrument_type == "CS" else self.index_fields
        matrix_name = mapping.get(field)
        if not matrix_name or matrix_name in self._missing_matrices:
            result = pd.Series(dtype=float, name=date_key)
        else:
            date_text = date_key.strftime("%Y-%m-%d")
            try:
                frame = self._adapter_get_matrix(
                    matrix_name,
                    T=date_key,
                    start=date_text,
                    end=date_text,
                    warn_stale=False,
                )
            except FileNotFoundError:
                if getattr(self.adapter, "strict_preload", False):
                    raise
                self._missing_matrices.add(matrix_name)
                frame = pd.DataFrame()
            if frame.empty:
                result = pd.Series(dtype=float, name=date_key)
            else:
                result = frame.iloc[-1]
                result.name = date_key
        self._bar_snapshot_cache[cache_key] = result
        return result

    def _touch_bar_cache_date(self, dt) -> pd.Timestamp:
        """Retain a bounded LRU of complete PIT-safe trading-date snapshots.

        RQAlpha may alternate current-day and previous-day lookups while
        processing one event.  A single-active-date cache therefore rebuilds
        the same all-market cross-sections once per instrument.  Keeping a
        small configurable date LRU preserves the once-per-field/date contract
        without allowing a long backtest to retain its full history per
        worker.
        """
        date_key = pd.Timestamp(dt).normalize()
        self._bar_date_lru.pop(date_key, None)
        self._bar_date_lru[date_key] = None
        while len(self._bar_date_lru) > self._bar_cache_dates:
            evicted, _ = self._bar_date_lru.popitem(last=False)
            snapshot_keys = [
                key for key in self._bar_snapshot_cache if key[0] == evicted
            ]
            for key in snapshot_keys:
                del self._bar_snapshot_cache[key]
            cross_section_keys = [
                key for key in self._bar_cross_section_cache if key[0] == evicted
            ]
            for key in cross_section_keys:
                del self._bar_cross_section_cache[key]
            history_keys = [
                key for key in self._history_panel_cache if key[0] == evicted
            ]
            for key in history_keys:
                del self._history_panel_cache[key]
        return date_key

    def _matrix_snapshot(self, matrix_name: str | None, dt) -> pd.Series:
        """PIT-safe one-date snapshot for a constraint matrix unique name."""
        if not matrix_name:
            return pd.Series(dtype=float, name=pd.Timestamp(dt).normalize())
        if matrix_name in self._missing_matrices:
            return pd.Series(dtype=float, name=pd.Timestamp(dt).normalize())
        date_key = self._touch_bar_cache_date(dt)
        cache_key = (date_key, "MATRIX", matrix_name)
        cached = self._bar_snapshot_cache.get(cache_key)
        if cached is not None:
            return cached
        date_text = date_key.strftime("%Y-%m-%d")
        try:
            frame = self._adapter_get_matrix(
                matrix_name,
                T=date_key,
                start=date_text,
                end=date_text,
                warn_stale=False,
            )
        except FileNotFoundError:
            if getattr(self.adapter, "strict_preload", False):
                raise
            self._missing_matrices.add(matrix_name)
            frame = pd.DataFrame()
        result = (
            frame.iloc[-1]
            if not frame.empty
            else pd.Series(dtype=float, name=date_key)
        )
        result.name = date_key
        self._bar_snapshot_cache[cache_key] = result
        return result

    def _preloaded_bar_cross_section(
        self,
        instrument_type: str,
        dt,
    ) -> _BarCrossSection:
        """Build one reusable structured cross-section from PIT snapshots.

        The first request for an asset type on a trading date consumes every
        required field through :meth:`MatrixAdapter.get_matrix` with
        ``T=start=end=dt``.  The resulting structured array is immutable and
        shared by all instruments requested on that date, avoiding millions
        of per-symbol ``np.empty`` allocations without weakening PIT
        semantics.
        """

        date_key = self._touch_bar_cache_date(dt)
        bar_datetime = int(convert_date_to_int(pd.Timestamp(dt).to_pydatetime()))
        cache_key = (date_key, instrument_type, bar_datetime)
        cached = self._bar_cross_section_cache.get(cache_key)
        if cached is not None:
            return cached

        snapshots = {
            field: self._load_bar_snapshot(instrument_type, field, date_key)
            for field in _BAR_BASE_FIELDS
        }
        close = snapshots["close"]
        columns = pd.Index(close.index)
        if instrument_type == "CS" and self._universe_obid is not None:
            columns = pd.Index(
                [column for column in columns if column in self._universe_obid]
            )

        with_limit = (
            instrument_type == "CS"
            and self.constraints.price_limit.mode != "off"
        )
        dtype = _BAR_DTYPE_WITH_LIMIT if with_limit else _BAR_DTYPE_BASE
        values = np.empty(len(columns), dtype=dtype)
        values["datetime"] = np.uint64(bar_datetime)
        for field in _BAR_BASE_FIELDS:
            values[field] = pd.to_numeric(
                snapshots[field].reindex(columns),
                errors="coerce",
            ).to_numpy(dtype=float)

        if with_limit:
            cfg = self.constraints.price_limit
            if cfg.mode == "matrix":
                limit_up = self._matrix_snapshot(cfg.limit_up_field, date_key)
                limit_down = self._matrix_snapshot(cfg.limit_down_field, date_key)
                up_values = pd.to_numeric(
                    limit_up.reindex(columns),
                    errors="coerce",
                ).to_numpy(dtype=float)
                down_values = pd.to_numeric(
                    limit_down.reindex(columns),
                    errors="coerce",
                ).to_numpy(dtype=float)
                # 米筐把"无涨跌停" (新股前 5 日等) 编码为 0: 0/负值视为无限价, 否则 `deal_price >= 0` 恒真拒买
                up_values = np.where(up_values > 0, up_values, np.nan)
                down_values = np.where(down_values > 0, down_values, np.nan)
            elif cfg.mode == "derived":
                previous = self._load_bar_snapshot("CS", "prev_close", date_key)
                previous_values = pd.to_numeric(
                    previous.reindex(columns),
                    errors="coerce",
                ).to_numpy(dtype=float)
                board_limits = np.array(
                    [
                        cfg.board_pcts.get(
                            infer_board_type(obid_to_secucode(str(order_book_id))),
                            (0.10, 0.10),
                        )
                        for order_book_id in columns
                    ],
                    dtype=float,
                ).reshape((-1, 2))
                up_values = np.round(previous_values * (1.0 + board_limits[:, 0]), 2)
                down_values = np.round(previous_values * (1.0 - board_limits[:, 1]), 2)
            else:
                raise ValueError(f"price_limit.mode 未知: {cfg.mode!r}")
            values["limit_up"] = up_values if cfg.buy_check else np.nan
            values["limit_down"] = down_values if cfg.sell_check else np.nan

        values.flags.writeable = False
        result = _BarCrossSection(
            positions={str(column): position for position, column in enumerate(columns)},
            values=values,
        )
        self._bar_cross_section_cache[cache_key] = result
        return result

    def _load_listed_dates(self) -> pd.Series:
        """上市日 Series, index = rqalpha obid (由 MatrixAdapter 出口翻译)."""
        if self._listed_dates is not None:
            return self._listed_dates
        matrix_name = self._listed_cfg.get("matrix_name")
        if not matrix_name:
            self._listed_dates = pd.Series(dtype="datetime64[ns]")
            return self._listed_dates
        df = self._load_matrix_by_name(matrix_name)
        if df is None or df.empty:
            self._listed_dates = pd.Series(dtype="datetime64[ns]")
            return self._listed_dates
        row = df.iloc[0]
        encoding = self._listed_cfg.get("encoding", "days_since_epoch")
        if encoding == "days_since_epoch":
            epoch = pd.Timestamp(self._listed_cfg.get("epoch", "1990-01-01"))
            self._listed_dates = row.dropna().apply(
                lambda v: epoch + pd.Timedelta(days=int(v))
            )
        elif encoding == "iso":
            self._listed_dates = row.dropna().apply(pd.Timestamp)
        else:
            raise ValueError(f"listed_date.encoding 未知: {encoding!r}")
        return self._listed_dates

    def _load_delist_dates(self) -> pd.Series:
        """退市日 Series, index = rqalpha obid."""
        if self._delist_dates is not None:
            return self._delist_dates
        cfg = self.constraints.delist
        if cfg.mode == "off" or not cfg.field:
            self._delist_dates = pd.Series(dtype="datetime64[ns]")
            return self._delist_dates
        df = self._load_matrix_by_name(cfg.field)
        if df is None or df.empty:
            self._delist_dates = pd.Series(dtype="datetime64[ns]")
            return self._delist_dates
        row = df.iloc[0]
        if cfg.encoding == "days_since_epoch":
            epoch = pd.Timestamp(cfg.epoch)
            self._delist_dates = row.dropna().apply(
                lambda v: epoch + pd.Timedelta(days=int(v))
            )
        elif cfg.encoding == "iso":
            self._delist_dates = row.dropna().apply(pd.Timestamp)
        else:
            raise ValueError(f"delist.encoding 未知: {cfg.encoding!r}")
        return self._delist_dates

    # ---- 约束辅助 ------------------------------------------------
    def _resolve_limit_prices(
        self,
        order_book_id: str,
        instrument: Instrument,
        idx: pd.DatetimeIndex,
        prev_close: pd.Series | None,
    ) -> tuple[np.ndarray, np.ndarray]:
        """计算 idx 上每一天的 (limit_up, limit_down) 序列.

        - mode='off' 或缺数据 → 全 NaN (撮合不触发限价)
        - mode='matrix' → 从 matrix 字段读 (列已归一化到 obid)
        - mode='derived' → prev_close × board_pcts (board 推断走纯数字 secucode)
        """
        cfg = self.constraints.price_limit
        n = len(idx)

        def nan_arr() -> np.ndarray:
            return np.full(n, np.nan)

        if cfg.mode == "off":
            return nan_arr(), nan_arr()
        if cfg.mode == "matrix":
            up_df = self._load_matrix_by_name(cfg.limit_up_field) if cfg.limit_up_field else None
            down_df = self._load_matrix_by_name(cfg.limit_down_field) if cfg.limit_down_field else None
            up = (
                up_df[order_book_id].reindex(idx).to_numpy(dtype=float)
                if (up_df is not None and order_book_id in up_df.columns) else nan_arr()
            )
            down = (
                down_df[order_book_id].reindex(idx).to_numpy(dtype=float)
                if (down_df is not None and order_book_id in down_df.columns) else nan_arr()
            )
            up = np.where(up > 0, up, np.nan)
            down = np.where(down > 0, down, np.nan)
        elif cfg.mode == "derived":
            if prev_close is None:
                return nan_arr(), nan_arr()
            board = infer_board_type(obid_to_secucode(order_book_id))
            up_pct, down_pct = cfg.board_pcts.get(board, (0.10, 0.10))
            pc = prev_close.reindex(idx).to_numpy(dtype=float)
            # 交易所涨跌停价四舍五入到分 (与 lightbacktest derive_price_limits 同规则)
            up, down = np.round(pc * (1 + up_pct), 2), np.round(pc * (1 - down_pct), 2)
        else:
            raise ValueError(f"price_limit.mode 未知: {cfg.mode!r}")

        # ★ 非对称限价: buy_check=False → limit_up 置 NaN; sell_check=False → limit_down 置 NaN
        if not cfg.buy_check:
            up = nan_arr()
        if not cfg.sell_check:
            down = nan_arr()
        return up, down

    # ---- AbstractDataSource: instruments & calendar ---------------
    def get_trading_calendars(self) -> dict:
        if self._trading_calendar is None:
            close = self._load_field("CS", "close")
            if close is None or close.empty:
                close = self._load_field("INDX", "close")
            if close is None:
                self._trading_calendar = pd.DatetimeIndex([])
            else:
                self._trading_calendar = pd.DatetimeIndex(sorted(close.dropna(how="all").index))
        return {TRADING_CALENDAR_TYPE.EXCHANGE: self._trading_calendar}

    def get_trading_calendar(self) -> pd.DatetimeIndex:
        return self.get_trading_calendars()[TRADING_CALENDAR_TYPE.EXCHANGE]

    def _build_stock_instrument(self, order_book_id: str) -> Instrument:
        if order_book_id in self._instruments:
            return self._instruments[order_book_id]
        listed = self._load_listed_dates().get(order_book_id)
        if listed is None or pd.isna(listed):
            listed = pd.Timestamp("1990-01-01")
        # 退市日: 启用且数据可得 → 使用; 否则 2099-01-01
        delist = (
            self._load_delist_dates().get(order_book_id)
            if self.constraints.delist.mode != "off" else None
        )
        if delist is None or pd.isna(delist):
            delist_dt = datetime(2099, 1, 1)
        else:
            delist_dt = delist.to_pydatetime() if isinstance(delist, pd.Timestamp) else delist
        secucode_digit = obid_to_secucode(order_book_id)
        board_type = infer_board_type(secucode_digit)
        rqalpha_board = {
            "ChiNext": "ChiNext",
            "STAR": "KSH",
            "BJ": "BSE",
        }.get(board_type, "MainBoard")
        if order_book_id.endswith(".XSHE"):
            exchange = "XSHE"
        elif order_book_id.endswith(".XSHG"):
            exchange = "XSHG"
        else:
            exchange = "XBEI"
        ins_dict = {
            "order_book_id": order_book_id,
            "symbol": secucode_digit,
            "abbrev_symbol": secucode_digit,
            "round_lot": 100,
            "listed_date": listed.to_pydatetime() if isinstance(listed, pd.Timestamp) else listed,
            "de_listed_date": delist_dt,
            "type": "CS",
            "status": "Active",
            "exchange": exchange,
            "industry_code": "",
            "industry_name": "",
            "concept_names": "",
            "board_type": rqalpha_board,
            "trading_hours": "09:31-11:30,13:01-15:00",
        }
        ins = Instrument(ins_dict, lambda i: 0.01)
        self._instruments[order_book_id] = ins
        return ins

    def _build_index_instrument(self, order_book_id: str) -> Instrument:
        if order_book_id in self._instruments:
            return self._instruments[order_book_id]
        secucode_digit = obid_to_secucode(order_book_id)
        ins_dict = {
            "order_book_id": order_book_id,
            "symbol": secucode_digit,
            "abbrev_symbol": secucode_digit,
            "round_lot": 1,
            "listed_date": datetime(1990, 12, 19),
            "de_listed_date": datetime(2099, 1, 1),
            "type": "INDX",
            "status": "Active",
            "exchange": "XSHG" if order_book_id.endswith(".XSHG") else "XSHE",
            "industry_code": "",
            "industry_name": "",
            "concept_names": "",
            "board_type": "Index",
            "trading_hours": "09:31-11:30,13:01-15:00",
        }
        ins = Instrument(ins_dict, lambda i: 0.01)
        self._instruments[order_book_id] = ins
        return ins

    def get_instruments(
        self,
        id_or_syms: Iterable[str] | None = None,
        types: Iterable[INSTRUMENT_TYPE] | None = None,
    ) -> Iterable[Instrument]:
        if id_or_syms is not None:
            out = []
            for s in id_or_syms:
                ins = self._resolve_instrument(s)
                if ins is not None:
                    out.append(ins)
            return out
        types = set(types or [INSTRUMENT_TYPE.CS, INSTRUMENT_TYPE.INDX])
        out = []
        if INSTRUMENT_TYPE.CS in types:
            stk_close = self._load_field("CS", "close")
            if stk_close is not None:
                for obid in stk_close.columns:  # 列已归一化到 obid
                    if self._universe_obid is None or obid in self._universe_obid:
                        out.append(self._build_stock_instrument(obid))
        if INSTRUMENT_TYPE.INDX in types:
            out.extend(v for v in self._instruments.values() if v.type == "INDX")
        return out

    def _resolve_instrument(self, sym: str) -> Instrument | None:
        if sym in self._instruments:
            return self._instruments[sym]
        # 入参可能是 obid (.XSHE/.XSHG) 或项目标准 (.SZ/.SH) 或纯数字; 统一归一化
        obid = to_obid(sym) if sym else sym
        if obid in self._instruments:
            return self._instruments[obid]
        # Stock-only factor backtests dominate this bridge.  Resolve CS first
        # so an optional INDX mapping does not load/probe an unrelated wide
        # index matrix for every A-share symbol.
        stk_close = self._load_field("CS", "close")
        if stk_close is not None and obid in stk_close.columns:
            return self._build_stock_instrument(obid)
        idx_close = self._load_field("INDX", "close")
        if idx_close is not None and obid in idx_close.columns:
            return self._build_index_instrument(obid)
        return None

    # ---- AbstractDataSource: bar / history ------------------------
    def _bar_frames(self, instrument: Instrument) -> dict[str, pd.Series]:
        obid = instrument.order_book_id
        out: dict[str, pd.Series] = {}
        for f in _BAR_BASE_FIELDS:
            df = self._load_field(instrument.type, f)
            if df is None or obid not in df.columns:
                continue
            out[f] = df[obid]
        return out

    def _structured_bars(self, order_book_id: str) -> np.ndarray:
        try:
            bars = self._structured_bars_cache[order_book_id]
        except KeyError:
            bars = self._build_structured_bars(order_book_id)
            self._structured_bars_cache[order_book_id] = bars
            while (
                len(self._structured_bars_cache)
                > self._structured_bar_cache_size
            ):
                self._structured_bars_cache.popitem(last=False)
        else:
            self._structured_bars_cache.move_to_end(order_book_id)
        return bars

    def _build_structured_bars(self, order_book_id: str) -> np.ndarray:
        ins = self._resolve_instrument(order_book_id)
        if ins is None:
            return np.array([], dtype=_BAR_DTYPE_BASE)
        frames = self._bar_frames(ins)
        if "close" not in frames:
            return np.array([], dtype=_BAR_DTYPE_BASE)
        close = frames["close"]
        mask = close.notna()
        if not mask.any():
            return np.array([], dtype=_BAR_DTYPE_BASE)
        idx = close.index[mask]
        # 是否启用 price_limit 决定 dtype
        with_limit = (
            ins.type == "CS"
            and self.constraints.price_limit.mode != "off"
        )
        dtype = _BAR_DTYPE_WITH_LIMIT if with_limit else _BAR_DTYPE_BASE
        arr = np.empty(len(idx), dtype=dtype)
        arr["datetime"] = np.array(
            [convert_date_to_int(d.to_pydatetime()) for d in idx], dtype=np.uint64
        )
        for f in _BAR_BASE_FIELDS:
            s = frames.get(f)
            arr[f] = s.reindex(idx).to_numpy(dtype=float) if s is not None else np.nan
        if with_limit:
            obid = ins.order_book_id
            prev_close_df = self._load_field("CS", "prev_close")
            prev_close = (
                prev_close_df[obid]
                if prev_close_df is not None and obid in prev_close_df.columns else None
            )
            up, down = self._resolve_limit_prices(obid, ins, idx, prev_close)
            arr["limit_up"] = up
            arr["limit_down"] = down
        return arr

    def get_bar(self, instrument: Instrument, dt, frequency: str):
        if frequency != "1d":
            raise NotImplementedError(f"MatrixDataSource 暂只支持 1d, 收到 {frequency}")
        if not getattr(self.adapter, "is_preloaded", False):
            # Backward-compatible disk path: each field is loaded once into
            # this datasource and each instrument's structured bars are built
            # once.  Calling get_matrix(T=dt) here would reread six parquet
            # matrices on every bar and is an unacceptable regression.  The
            # strict mmap path below is the path that needs per-bar PIT views.
            bars = self._structured_bars(instrument.order_book_id)
            if not len(bars):
                return None
            dt_int = np.uint64(convert_date_to_int(dt))
            pos = bars["datetime"].searchsorted(dt_int)
            if pos >= len(bars) or bars["datetime"][pos] != dt_int:
                return None
            return bars[pos]

        obid = instrument.order_book_id
        cross_section = self._preloaded_bar_cross_section(instrument.type, dt)
        position = cross_section.positions.get(obid)
        if position is None:
            return None
        bar = cross_section.values[position]
        return None if pd.isna(bar["close"]) else bar

    def get_open_auction_bar(self, instrument: Instrument, dt):
        bar = self.get_bar(instrument, dt, "1d")
        if bar is None:
            return None
        names = bar.dtype.names
        limit_up = float(bar["limit_up"]) if "limit_up" in names else np.nan
        limit_down = float(bar["limit_down"]) if "limit_down" in names else np.nan
        return {
            "datetime": bar["datetime"],
            "open": float(bar["open"]),
            "last": float(bar["open"]),       # ★ open_auction 阶段最新价 = 开盘价 (供 order API 内部 get_last_price 验证)
            "limit_up": limit_up,
            "limit_down": limit_down,
            "volume": float(bar["volume"]),
            "total_turnover": float(bar["total_turnover"]),
        }

    def get_open_auction_volume(self, instrument: Instrument, dt):
        bar = self.get_bar(instrument, dt, "1d")
        return float(bar["volume"]) if bar is not None else 0.0

    def _preloaded_history_panel(
        self,
        matrix_name: str | None,
        cutoff,
    ) -> pd.DataFrame:
        """Return one shared, PIT-cut panel for a matrix and cutoff date."""

        if not matrix_name:
            return pd.DataFrame()
        date_key = self._touch_bar_cache_date(cutoff)
        cache_key = (date_key, matrix_name)
        cached = self._history_panel_cache.get(cache_key)
        if cached is not None:
            return cached
        if matrix_name in self._missing_matrices:
            result = pd.DataFrame()
        else:
            try:
                result = self._adapter_get_matrix(
                    matrix_name,
                    T=date_key,
                    end=date_key.strftime("%Y-%m-%d"),
                    warn_stale=False,
                )
            except FileNotFoundError:
                if getattr(self.adapter, "strict_preload", False):
                    raise
                self._missing_matrices.add(matrix_name)
                result = pd.DataFrame()
        self._history_panel_cache[cache_key] = result
        return result

    def _preloaded_history_field(
        self,
        instrument_type: str,
        field: str,
        cutoff,
    ) -> pd.DataFrame:
        mapping = self.stock_fields if instrument_type == "CS" else self.index_fields
        return self._preloaded_history_panel(mapping.get(field), cutoff)

    @staticmethod
    def _recent_valid_positions(values: np.ndarray, bar_count: int) -> list[int]:
        """Find the last ``bar_count`` finite observations without a full scan."""

        if bar_count <= 0:
            return []
        positions: list[int] = []
        position = len(values) - 1
        while position >= 0 and len(positions) < bar_count:
            if not pd.isna(values[position]):
                positions.append(position)
            position -= 1
        positions.reverse()
        return positions

    @staticmethod
    def _take_history_values(
        panel: pd.DataFrame,
        order_book_id: str,
        index: pd.DatetimeIndex,
        positions: list[int],
        *,
        anchor_panel: pd.DataFrame,
    ) -> np.ndarray:
        if panel.empty or order_book_id not in panel.columns:
            return np.full(len(index), np.nan)
        values = panel[order_book_id].to_numpy(copy=False)
        if panel is anchor_panel and positions:
            start = positions[0]
            stop = positions[-1] + 1
            if stop - start == len(positions):
                return values[start:stop]
        return panel[order_book_id].reindex(index).to_numpy(dtype=float)

    def history_bars(
        self,
        instrument: Instrument,
        bar_count: int,
        frequency: str,
        fields,
        dt,
        skip_suspended: bool = True,
        include_now: bool = False,
        adjust_type: str = "pre",
        adjust_orig=None,
    ):
        if frequency != "1d":
            raise NotImplementedError(f"MatrixDataSource 暂只支持 1d, 收到 {frequency}")
        if not getattr(self.adapter, "is_preloaded", False):
            # Preserve the ordinary matrix-store behaviour: the full per-stock
            # structured array is assembled once from the per-field cache.
            bars = self._structured_bars(instrument.order_book_id)
            if not len(bars):
                return bars
            dt_int = np.uint64(convert_date_to_int(dt))
            stop = bars["datetime"].searchsorted(dt_int, side="right")
            window = bars[max(stop - bar_count, 0):stop]
            if fields is None:
                return window
            if isinstance(fields, str):
                return window[fields]
            return window[list(fields)]

        obid = instrument.order_book_id
        cutoff = pd.Timestamp(dt).normalize()
        with_limit = instrument.type == "CS" and self.constraints.price_limit.mode != "off"
        dtype = _BAR_DTYPE_WITH_LIMIT if with_limit else _BAR_DTYPE_BASE
        if fields is None:
            requested = list(dtype.names or ())
        elif isinstance(fields, str):
            requested = [fields]
        else:
            requested = list(fields)
        unknown = [field for field in requested if field not in (dtype.names or ())]
        if unknown:
            raise ValueError(f"unknown history fields: {unknown}")

        needed_base = [
            "close",
            *[
                field
                for field in _BAR_BASE_FIELDS
                if field != "close" and field in requested
            ],
        ]
        panels = {
            field: self._preloaded_history_field(instrument.type, field, cutoff)
            for field in needed_base
        }
        close_panel = panels["close"]
        if close_panel.empty or obid not in close_panel.columns:
            return np.array([], dtype=_BAR_DTYPE_BASE)
        close_values = close_panel[obid].to_numpy(copy=False)
        positions = self._recent_valid_positions(close_values, bar_count)
        if not positions:
            return np.array([], dtype=_BAR_DTYPE_BASE)
        idx = pd.DatetimeIndex(close_panel.index.take(positions))

        values_by_field = {
            field: self._take_history_values(
                panel,
                obid,
                idx,
                positions,
                anchor_panel=close_panel,
            )
            for field, panel in panels.items()
        }

        limit_values: dict[str, np.ndarray] = {}
        requested_limits = {field for field in requested if field in {"limit_up", "limit_down"}}
        if requested_limits:
            cfg = self.constraints.price_limit
            if cfg.mode == "matrix":
                up_panel = self._preloaded_history_panel(cfg.limit_up_field, cutoff)
                down_panel = self._preloaded_history_panel(cfg.limit_down_field, cutoff)
                limit_values["limit_up"] = (
                    self._take_history_values(
                        up_panel,
                        obid,
                        idx,
                        positions,
                        anchor_panel=close_panel,
                    )
                    if cfg.buy_check else np.full(len(idx), np.nan)
                )
                limit_values["limit_down"] = (
                    self._take_history_values(
                        down_panel,
                        obid,
                        idx,
                        positions,
                        anchor_panel=close_panel,
                    )
                    if cfg.sell_check else np.full(len(idx), np.nan)
                )
            elif cfg.mode == "derived":
                previous_panel = self._preloaded_history_field("CS", "prev_close", cutoff)
                previous_values = self._take_history_values(
                    previous_panel,
                    obid,
                    idx,
                    positions,
                    anchor_panel=close_panel,
                )
                board = infer_board_type(obid_to_secucode(obid))
                up_pct, down_pct = cfg.board_pcts.get(board, (0.10, 0.10))
                limit_values["limit_up"] = (
                    previous_values * (1.0 + up_pct)
                    if cfg.buy_check else np.full(len(idx), np.nan)
                )
                limit_values["limit_down"] = (
                    previous_values * (1.0 - down_pct)
                    if cfg.sell_check else np.full(len(idx), np.nan)
                )
            else:
                raise ValueError(f"price_limit.mode 未知: {cfg.mode!r}")

        if isinstance(fields, str):
            if fields == "datetime":
                return np.array(
                    [convert_date_to_int(date.to_pydatetime()) for date in idx],
                    dtype=np.uint64,
                )
            if fields in values_by_field:
                return values_by_field[fields]
            return limit_values[fields]

        window = np.empty(len(idx), dtype=dtype)
        if "datetime" in requested:
            window["datetime"] = np.array(
                [convert_date_to_int(date.to_pydatetime()) for date in idx],
                dtype=np.uint64,
            )
        requested_set = set(requested)
        for field in needed_base:
            if field in requested_set:
                window[field] = values_by_field[field]
        for field in requested_limits:
            window[field] = limit_values[field]
        if fields is None:
            return window
        return window[requested]

    def available_data_range(self, frequency: str):
        if frequency != "1d":
            return None, None
        cal = self.get_trading_calendar()
        if not len(cal):
            return None, None
        return cal[0].date(), cal[-1].date()

    # ---- 复权因子 (matrix 字段) -----------------------------------
    def get_ex_cum_factor(self, order_book_id: str) -> np.ndarray:
        df = self._load_field("CS", "adj_factor")
        if df is None or order_book_id not in df.columns:
            cal = self.get_trading_calendar()
            arr = np.empty(len(cal), dtype=[("start_date", np.uint64), ("ex_cum_factor", np.float64)])
            arr["start_date"] = [convert_date_to_int(d.to_pydatetime()) for d in cal]
            arr["ex_cum_factor"] = 1.0
            return arr
        s = df[order_book_id].dropna()
        arr = np.empty(len(s), dtype=[("start_date", np.uint64), ("ex_cum_factor", np.float64)])
        arr["start_date"] = [convert_date_to_int(d.to_pydatetime()) for d in s.index]
        arr["ex_cum_factor"] = s.to_numpy(dtype=float)
        return arr

    # ---- 分红 / 拆股 (事件流, matrix 模式) -----------------------
    def _load_dividend_events(self) -> pd.DataFrame:
        if self._dividend_events is not None:
            return self._dividend_events
        cfg = self.constraints.dividend
        if cfg.mode == "off" or not cfg.matrix_name:
            self._dividend_events = pd.DataFrame()
            return self._dividend_events
        df = self._load_matrix_by_name(cfg.matrix_name)
        if df is not None and not df.empty and "order_book_id" in df.columns:
            df = df.copy()
            df["order_book_id"] = df["order_book_id"].map(to_obid)
        self._dividend_events = df if df is not None else pd.DataFrame()
        return self._dividend_events

    def _load_split_events(self) -> pd.DataFrame:
        if self._split_events is not None:
            return self._split_events
        cfg = self.constraints.split
        if cfg.mode == "off" or not cfg.matrix_name:
            self._split_events = pd.DataFrame()
            return self._split_events
        df = self._load_matrix_by_name(cfg.matrix_name)
        if df is not None and not df.empty and "order_book_id" in df.columns:
            df = df.copy()
            df["order_book_id"] = df["order_book_id"].map(to_obid)
        self._split_events = df if df is not None else pd.DataFrame()
        return self._split_events

    def get_dividend(self, instrument: Instrument):
        df = self._load_dividend_events()
        if df.empty or "order_book_id" not in df.columns:
            return None
        sub = df[df["order_book_id"] == instrument.order_book_id]
        if sub.empty:
            return None
        sub = sub.sort_values("book_closure_date")  # searchsorted 要求单调
        arr = np.empty(len(sub), dtype=_DIVIDEND_DTYPE)
        # ★ DataProxy.get_dividend_by_book_date 用 8 位 yyyymmdd (y*10000+m*100+d) 做
        #   searchsorted 匹配 — 不可用 convert_date_to_int (14 位分钟时间戳, 永远匹配不上,
        #   导致分红全程不入账; 2026-06-10 修复). get_split 消费端用 14 位, 不受影响.
        for col in ("announcement_date", "ex_dividend_date", "book_closure_date", "payable_date"):
            if col in sub.columns:
                ts = pd.to_datetime(sub[col])
                arr[col] = (
                    ts.dt.year * 10000 + ts.dt.month * 100 + ts.dt.day
                ).fillna(0).to_numpy(dtype=np.int64)
            else:
                arr[col] = 0
        arr["dividend_cash_before_tax"] = sub.get(
            "dividend_cash_before_tax", pd.Series(0.0, index=sub.index)
        ).to_numpy(dtype=float)
        arr["round_lot"] = sub.get(
            "round_lot", pd.Series(1, index=sub.index)
        ).to_numpy(dtype=np.uint32)
        return arr

    def get_split(self, instrument: Instrument):
        df = self._load_split_events()
        if df.empty or "order_book_id" not in df.columns:
            return None
        sub = df[df["order_book_id"] == instrument.order_book_id]
        if sub.empty:
            return None
        dtype = np.dtype([("ex_date", np.uint64), ("split_factor", np.float64)])
        arr = np.empty(len(sub), dtype=dtype)
        if "ex_date" in sub.columns:
            arr["ex_date"] = sub["ex_date"].apply(
                lambda d: convert_date_to_int(pd.Timestamp(d).to_pydatetime())
            ).to_numpy(dtype=np.uint64)
        else:
            arr["ex_date"] = 0
        arr["split_factor"] = sub.get(
            "split_factor", pd.Series(1.0, index=sub.index)
        ).to_numpy(dtype=float)
        return arr

    # ---- 停牌 / ST (按 constraints 路由) -------------------------
    def _constraint_matrix_flags(
        self,
        matrix_name: str,
        order_book_id: str,
        date_list: Sequence[DateLike],
    ) -> list[bool]:
        """Return matrix-backed boolean flags without repeated daily I/O.

        The ordinary disk adapter already materializes full matrices for the
        bar path, so keep one full constraint panel in the datasource cache
        and slice it in memory.  Strict preload workers retain the per-date
        PIT snapshot path because their physical bundle contract must be
        projected with the current cutoff.  Multi-date strict calls keep one
        bounded range query instead of expanding into one read per date.
        """
        idx = pd.DatetimeIndex(
            [pd.Timestamp(date).normalize() for date in date_list]
        )
        if not getattr(self.adapter, "is_preloaded", False):
            frame = self._load_matrix_by_name(matrix_name)
            if frame is None or order_book_id not in frame.columns:
                return [False] * len(idx)
            values = frame[order_book_id].reindex(idx)
            return [not pd.isna(value) and bool(value) for value in values]

        if idx.nunique() == 1:
            snapshot = self._matrix_snapshot(matrix_name, idx[0])
            value = snapshot.get(order_book_id, np.nan)
            flag = not pd.isna(value) and bool(value)
            return [flag] * len(idx)

        try:
            frame = self._adapter_get_matrix(
                matrix_name,
                T=idx.max(),
                start=idx.min().strftime("%Y-%m-%d"),
                end=idx.max().strftime("%Y-%m-%d"),
                columns=[order_book_id],
                warn_stale=False,
            )
        except FileNotFoundError:
            if getattr(self.adapter, "strict_preload", False):
                raise
            self._missing_matrices.add(matrix_name)
            return [False] * len(idx)
        if order_book_id not in frame.columns:
            return [False] * len(idx)
        values = frame[order_book_id].reindex(idx)
        return [not pd.isna(value) and bool(value) for value in values]

    def is_suspended(self, order_book_id: str, dates: Sequence[DateLike]):
        date_list = list(dates)
        n = len(date_list)
        cfg = self.constraints.suspension
        if cfg.mode == "off":
            return [False] * n
        if cfg.mode == "matrix":
            if not cfg.field or not date_list:
                return [False] * n
            return self._constraint_matrix_flags(cfg.field, order_book_id, date_list)
        if cfg.mode == "derived_zero_volume":
            df = self._load_field("CS", "volume")
            if df is None or order_book_id not in df.columns:
                return [False] * n
            idx = pd.DatetimeIndex([pd.Timestamp(d) for d in date_list])
            s = df[order_book_id].reindex(idx)
            return [(pd.isna(v) or v == 0) for v in s]
        raise ValueError(f"suspension.mode 未知: {cfg.mode!r}")

    def is_st_stock(self, order_book_id: str, dates: Sequence[DateLike]):
        date_list = list(dates)
        n = len(date_list)
        cfg = self.constraints.st
        if cfg.mode == "off":
            return [False] * n
        if cfg.mode == "matrix":
            if not cfg.field or not date_list:
                return [False] * n
            return self._constraint_matrix_flags(cfg.field, order_book_id, date_list)
        raise ValueError(f"st.mode 未知: {cfg.mode!r}")

    # ---- 其他 (低优先级) -----------------------------------------
    def get_yield_curve(self, start_date, end_date, tenor=None):
        return pd.DataFrame()

    def get_share_transformation(self, order_book_id: str):
        return None

    def get_merge_ticks(self, order_book_id_list, trading_date, last_dt=None):
        return iter([])

    def history_ticks(self, instrument, count, dt):
        return []

    def current_snapshot(self, instrument, frequency, dt):
        return None

    def get_trading_minutes_for(self, instrument, trading_dt):
        return []

    def get_settle_price(self, instrument, date):
        return None

    def get_futures_trading_parameters(self, instrument, dt):
        return None

    def get_algo_bar(self, id_or_ins, start_min, end_min, dt):
        return None
