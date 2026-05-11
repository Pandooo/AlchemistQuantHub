"""MatrixDataSource — rqalpha AbstractDataSource 适配器.

数据访问:
- 统一走 quant_core.data.adapter.matrix_query.MatrixAdapter (与 factor.runner 一致)
- 字段映射通过 mod_config (覆盖 default_mapping.yaml) 注入, 不写死 Python 常量
- 上市日由 listed_date_mapping 配置解码 (encoding + epoch), 不内嵌

P11 (项目独立性): 仅依赖 quant_core + rqalpha (pip 三方包), 0 外部仓库依赖.

最小可行 (M2):
- 1d 频率 CS / INDX
- 静态 listed_date
- 跳过 dividend / split / 停牌 / ST (返回空 / False) — matrix 接入后再补
"""

from __future__ import annotations

from datetime import date, datetime
from functools import lru_cache
from typing import Iterable, Optional, Sequence

import numpy as np
import pandas as pd

from rqalpha.const import INSTRUMENT_TYPE, TRADING_CALENDAR_TYPE
from rqalpha.interface import AbstractDataSource
from rqalpha.model.instrument import Instrument
from rqalpha.utils.datetime_func import convert_date_to_int
from rqalpha.utils.typing import DateLike

from quant_core.data.adapter.matrix_query import MatrixAdapter
from quant_core.data.rqalpha_bridge.field_mapping import (
    default_field_mapping,
    default_listed_date_mapping,
    obid_to_secucode,
    secucode_to_obid,
)

_BAR_DTYPE = np.dtype([
    ("datetime", np.uint64),
    ("open", np.float64),
    ("high", np.float64),
    ("low", np.float64),
    ("close", np.float64),
    ("volume", np.float64),
    ("total_turnover", np.float64),
])


class MatrixDataSource(AbstractDataSource):
    """读 matrix 宽表给 rqalpha 用的 DataSource.

    Parameters
    ----------
    matrix_adapter : MatrixAdapter | None
        统一查询接口; 默认 MatrixAdapter() (用 .data/matrix 根目录).
    stock_fields : dict[str, str] | None
        rqalpha 字段名 → matrix unique_name 映射; None = 用 default_field_mapping("CS").
        可只覆盖部分键, 未覆盖键回退默认.
    index_fields : dict[str, str] | None
        指数同上; None = default_field_mapping("INDX").
    universe : list[str] | None
        限定 order_book_id; None = 全市场 (内存大).
    listed_date_mapping : dict | None
        上市日数据合约; None = default_listed_date_mapping().
    """

    def __init__(
        self,
        *,
        matrix_adapter: Optional[MatrixAdapter] = None,
        stock_fields: Optional[dict[str, str]] = None,
        index_fields: Optional[dict[str, str]] = None,
        universe: Optional[list[str]] = None,
        listed_date_mapping: Optional[dict] = None,
    ) -> None:
        self.adapter = matrix_adapter or MatrixAdapter()
        self.stock_fields = {**default_field_mapping("CS"), **(stock_fields or {})}
        self.index_fields = {**default_field_mapping("INDX"), **(index_fields or {})}
        self._listed_cfg = listed_date_mapping or default_listed_date_mapping()
        self._universe_obid: Optional[set[str]] = set(universe) if universe else None
        self._universe_secucode: Optional[set[str]] = (
            {obid_to_secucode(o) for o in universe} if universe else None
        )
        self._field_cache: dict[tuple[str, str], pd.DataFrame] = {}
        self._trading_calendar: Optional[pd.DatetimeIndex] = None
        self._listed_dates: Optional[pd.Series] = None
        self._instruments: dict[str, Instrument] = {}

    # ---- 字段加载 (统一 MatrixAdapter) ----------------------------
    def _load_field(self, instrument_type: str, field: str) -> Optional[pd.DataFrame]:
        cache_key = (instrument_type, field)
        if cache_key in self._field_cache:
            return self._field_cache[cache_key]
        mapping = self.stock_fields if instrument_type == "CS" else self.index_fields
        matrix_name = mapping.get(field)
        if not matrix_name:
            return None
        try:
            df = self.adapter.get_matrix(matrix_name, warn_stale=False)
        except FileNotFoundError:
            return None
        df.index = pd.to_datetime(df.index)
        if instrument_type == "CS" and self._universe_secucode is not None:
            keep = [c for c in df.columns if c in self._universe_secucode]
            df = df.loc[:, keep]
        self._field_cache[cache_key] = df
        return df

    def _load_listed_dates(self) -> pd.Series:
        if self._listed_dates is not None:
            return self._listed_dates
        matrix_name = self._listed_cfg.get("matrix_name")
        if not matrix_name:
            self._listed_dates = pd.Series(dtype="datetime64[ns]")
            return self._listed_dates
        try:
            df = self.adapter.get_matrix(matrix_name, warn_stale=False)
        except FileNotFoundError:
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

    def _build_stock_instrument(self, secucode: str) -> Instrument:
        obid = secucode_to_obid(secucode, "CS")
        if obid in self._instruments:
            return self._instruments[obid]
        listed = self._load_listed_dates().get(secucode)
        if listed is None or pd.isna(listed):
            listed = pd.Timestamp("1990-01-01")
        ins_dict = {
            "order_book_id": obid,
            "symbol": secucode,
            "abbrev_symbol": secucode,
            "round_lot": 100,
            "listed_date": listed.to_pydatetime() if isinstance(listed, pd.Timestamp) else listed,
            "de_listed_date": datetime(2099, 1, 1),
            "type": "CS",
            "status": "Active",
            "exchange": "XSHE" if obid.endswith(".XSHE") else ("XSHG" if obid.endswith(".XSHG") else "XBEI"),
            "industry_code": "",
            "industry_name": "",
            "concept_names": "",
            "board_type": "MainBoard",
            "trading_hours": "09:31-11:30,13:01-15:00",
        }
        ins = Instrument(ins_dict, lambda i: 0.01)
        self._instruments[obid] = ins
        return ins

    def _build_index_instrument(self, secucode: str) -> Instrument:
        obid = secucode_to_obid(secucode, "INDX")
        if obid in self._instruments:
            return self._instruments[obid]
        ins_dict = {
            "order_book_id": obid,
            "symbol": secucode,
            "abbrev_symbol": secucode,
            "round_lot": 1,
            "listed_date": datetime(1990, 12, 19),
            "de_listed_date": datetime(2099, 1, 1),
            "type": "INDX",
            "status": "Active",
            "exchange": "XSHG" if obid.endswith(".XSHG") else "XSHE",
            "industry_code": "",
            "industry_name": "",
            "concept_names": "",
            "board_type": "Index",
            "trading_hours": "09:31-11:30,13:01-15:00",
        }
        ins = Instrument(ins_dict, lambda i: 0.01)
        self._instruments[obid] = ins
        return ins

    def get_instruments(
        self,
        id_or_syms: Optional[Iterable[str]] = None,
        types: Optional[Iterable[INSTRUMENT_TYPE]] = None,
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
                for secucode in stk_close.columns:
                    if self._universe_obid is None or secucode_to_obid(secucode, "CS") in self._universe_obid:
                        out.append(self._build_stock_instrument(secucode))
        if INSTRUMENT_TYPE.INDX in types:
            out.extend(v for v in self._instruments.values() if v.type == "INDX")
        return out

    def _resolve_instrument(self, sym: str) -> Optional[Instrument]:
        if sym in self._instruments:
            return self._instruments[sym]
        secucode = obid_to_secucode(sym) if "." in sym else sym
        idx_close = self._load_field("INDX", "close")
        if idx_close is not None and secucode in idx_close.columns:
            return self._build_index_instrument(secucode)
        stk_close = self._load_field("CS", "close")
        if stk_close is not None and secucode in stk_close.columns:
            return self._build_stock_instrument(secucode)
        return None

    # ---- AbstractDataSource: bar / history ------------------------
    def _bar_frames(self, instrument: Instrument) -> dict[str, pd.Series]:
        secucode = obid_to_secucode(instrument.order_book_id)
        out: dict[str, pd.Series] = {}
        for f in ("open", "high", "low", "close", "volume", "total_turnover"):
            df = self._load_field(instrument.type, f)
            if df is None or secucode not in df.columns:
                continue
            out[f] = df[secucode]
        return out

    @lru_cache(maxsize=4096)
    def _structured_bars(self, order_book_id: str) -> np.ndarray:
        ins = self._resolve_instrument(order_book_id)
        if ins is None:
            return np.array([], dtype=_BAR_DTYPE)
        frames = self._bar_frames(ins)
        if "close" not in frames:
            return np.array([], dtype=_BAR_DTYPE)
        close = frames["close"]
        mask = close.notna()
        if not mask.any():
            return np.array([], dtype=_BAR_DTYPE)
        idx = close.index[mask]
        arr = np.empty(len(idx), dtype=_BAR_DTYPE)
        arr["datetime"] = np.array(
            [convert_date_to_int(d.to_pydatetime()) for d in idx], dtype=np.uint64
        )
        for f in ("open", "high", "low", "close", "volume", "total_turnover"):
            s = frames.get(f)
            arr[f] = (s.reindex(idx).to_numpy(dtype=float)
                      if s is not None else np.nan)
        return arr

    def get_bar(self, instrument: Instrument, dt, frequency: str):
        if frequency != "1d":
            raise NotImplementedError(f"MatrixDataSource 暂只支持 1d, 收到 {frequency}")
        bars = self._structured_bars(instrument.order_book_id)
        if not len(bars):
            return None
        dt_int = np.uint64(convert_date_to_int(dt))
        pos = bars["datetime"].searchsorted(dt_int)
        if pos >= len(bars) or bars["datetime"][pos] != dt_int:
            return None
        return bars[pos]

    def get_open_auction_bar(self, instrument: Instrument, dt):
        bar = self.get_bar(instrument, dt, "1d")
        if bar is None:
            return None
        return {
            "datetime": bar["datetime"],
            "open": float(bar["open"]),
            "limit_up": np.nan,
            "limit_down": np.nan,
            "volume": float(bar["volume"]),
            "total_turnover": float(bar["total_turnover"]),
        }

    def get_open_auction_volume(self, instrument: Instrument, dt):
        bar = self.get_bar(instrument, dt, "1d")
        return float(bar["volume"]) if bar is not None else 0.0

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
        bars = self._structured_bars(instrument.order_book_id)
        if not len(bars):
            return bars
        dt_int = np.uint64(convert_date_to_int(dt))
        # 与 BaseDataSource 一致: 1d 总用 side='right' (含当日)
        i = bars["datetime"].searchsorted(dt_int, side="right")
        left = max(i - bar_count, 0)
        window = bars[left:i]
        if fields is None:
            return window
        if isinstance(fields, str):
            return window[fields]
        return window[list(fields)]

    def available_data_range(self, frequency: str):
        if frequency != "1d":
            return None, None
        cal = self.get_trading_calendar()
        if not len(cal):
            return None, None
        return cal[0].date(), cal[-1].date()

    # ---- 复权 / 分红 / 停牌 / ST (M2 占位) -----------------------
    def get_ex_cum_factor(self, order_book_id: str) -> np.ndarray:
        secucode = obid_to_secucode(order_book_id)
        df = self._load_field("CS", "adj_factor")
        if df is None or secucode not in df.columns:
            cal = self.get_trading_calendar()
            arr = np.empty(len(cal), dtype=[("start_date", np.uint64), ("ex_cum_factor", np.float64)])
            arr["start_date"] = [convert_date_to_int(d.to_pydatetime()) for d in cal]
            arr["ex_cum_factor"] = 1.0
            return arr
        s = df[secucode].dropna()
        arr = np.empty(len(s), dtype=[("start_date", np.uint64), ("ex_cum_factor", np.float64)])
        arr["start_date"] = [convert_date_to_int(d.to_pydatetime()) for d in s.index]
        arr["ex_cum_factor"] = s.to_numpy(dtype=float)
        return arr

    def get_dividend(self, instrument: Instrument):
        return None

    def get_split(self, instrument: Instrument):
        return None

    def get_yield_curve(self, start_date, end_date, tenor=None):
        return pd.DataFrame()

    def is_suspended(self, order_book_id: str, dates: Sequence[DateLike]):
        return [False] * len(list(dates))

    def is_st_stock(self, order_book_id: str, dates: Sequence[DateLike]):
        return [False] * len(list(dates))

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
