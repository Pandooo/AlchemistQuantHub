"""MatrixDataSource — rqalpha AbstractDataSource 适配器.

数据访问:
- 统一走 quant_core.data.matrix.MatrixAdapter (与 factor.runner 一致)
- 字段映射通过 mod_config 注入, 不写死 Python 常量

★ 符号格式假设
- matrix 物理列名 = 项目标准 Wind 格式 ``.SH/.SZ/.BJ``
- **MatrixAdapter 出口已按 ``data.code_style='ricequant'`` 默认翻译到 obid**
  (.XSHG/.XSHE/.BJSE), 故本类内部直接 ``df[obid]`` / ``obid in df.columns`` 即可,
  不再做"内部翻译"双层兜底.
- dividend / split 等事件流 (列=业务字段名而非 secucode) MatrixAdapter 的
  ``translate_columns`` 对非 symbol 列名是幂等的 (translate 看出来不是 6 位数字+后缀
  会原样返回), 故事件流走相同的 ``_load_matrix_by_name`` 入口安全.
- 若使用方显式构造 ``MatrixAdapter(code_style='wind')``, 本类需要的"出口=obid" 假设
  会被打破 — 这是配置错配, 不在本类兼容范围内.

约束按需启用:
- 通过 BacktestConstraints 配置每种约束 (off/matrix/derived); 用户给数据则该约束生效, 不给则降级
- 详见 quant_core.data.rqalpha_bridge.constraints

P11 (项目独立性): 仅依赖 quant_core + rqalpha (pip 三方包), 0 外部仓库依赖.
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

from quant_core.data.matrix import MatrixAdapter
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

# 基础 bar dtype (OHLCV); limit_up/limit_down 在 price_limit 启用时动态拼到结构数组
_BAR_BASE_FIELDS = ("open", "high", "low", "close", "volume", "total_turnover")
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
    ("announcement_date", np.uint64),
    ("ex_dividend_date", np.uint64),
    ("book_closure_date", np.uint64),
    ("payable_date", np.uint64),
    ("dividend_cash_before_tax", np.float64),
    ("round_lot", np.uint32),
])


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
    """

    def __init__(
        self,
        *,
        matrix_adapter: Optional[MatrixAdapter] = None,
        stock_fields: Optional[dict[str, str]] = None,
        index_fields: Optional[dict[str, str]] = None,
        universe: Optional[list[str]] = None,
        listed_date_mapping: Optional[dict] = None,
        constraints: Optional[BacktestConstraints] = None,
    ) -> None:
        self.adapter = matrix_adapter or MatrixAdapter()
        self.stock_fields = {**default_field_mapping("CS"), **(stock_fields or {})}
        self.index_fields = {**default_field_mapping("INDX"), **(index_fields or {})}
        self._listed_cfg = listed_date_mapping or default_listed_date_mapping()
        self.constraints = constraints or BacktestConstraints()
        # universe 输入归一化到 obid (兼容用户传 .SZ/.SH/.XSHE/.XSHG 任意格式);
        # RQAlphaPlusRunner 的前置位已转过, 这里再过一遍当二次兜底.
        self._universe_obid: Optional[set[str]] = (
            {to_obid(s) for s in universe} if universe else None
        )
        self._field_cache: dict[tuple[str, str], pd.DataFrame] = {}
        self._extra_matrix_cache: dict[str, pd.DataFrame] = {}
        self._trading_calendar: Optional[pd.DatetimeIndex] = None
        self._listed_dates: Optional[pd.Series] = None
        self._delist_dates: Optional[pd.Series] = None
        self._dividend_events: Optional[pd.DataFrame] = None
        self._split_events: Optional[pd.DataFrame] = None
        self._instruments: dict[str, Instrument] = {}

    # ---- 字段加载 ------------------------------------------------
    def _load_matrix_by_name(self, matrix_name: str) -> Optional[pd.DataFrame]:
        """从 MatrixAdapter 加载 matrix.

        secucode 宽表 (close/listed_date/limit_up/...) 出口列名已是 obid
        (MatrixAdapter 默认 code_style='ricequant'); 事件流 (dividend/split)
        列名是业务字段名, translate_columns 对非 symbol 列名是幂等的, 不动.
        """
        if matrix_name in self._extra_matrix_cache:
            return self._extra_matrix_cache[matrix_name]
        try:
            df = self.adapter.get_matrix(matrix_name, warn_stale=False)
        except FileNotFoundError:
            return None
        df.index = pd.to_datetime(df.index) if not isinstance(df.index, pd.RangeIndex) else df.index
        self._extra_matrix_cache[matrix_name] = df
        return df

    def _load_field(self, instrument_type: str, field: str) -> Optional[pd.DataFrame]:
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
        if instrument_type == "CS" and self._universe_obid is not None:
            keep = [c for c in df.columns if c in self._universe_obid]
            df = df.loc[:, keep]
        self._field_cache[cache_key] = df
        return df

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
        nan_arr = lambda: np.full(n, np.nan)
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
        elif cfg.mode == "derived":
            if prev_close is None:
                return nan_arr(), nan_arr()
            board = infer_board_type(obid_to_secucode(order_book_id))
            up_pct, down_pct = cfg.board_pcts.get(board, (0.10, 0.10))
            pc = prev_close.reindex(idx).to_numpy(dtype=float)
            up, down = pc * (1 + up_pct), pc * (1 - down_pct)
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
                for obid in stk_close.columns:  # 列已归一化到 obid
                    if self._universe_obid is None or obid in self._universe_obid:
                        out.append(self._build_stock_instrument(obid))
        if INSTRUMENT_TYPE.INDX in types:
            out.extend(v for v in self._instruments.values() if v.type == "INDX")
        return out

    def _resolve_instrument(self, sym: str) -> Optional[Instrument]:
        if sym in self._instruments:
            return self._instruments[sym]
        # 入参可能是 obid (.XSHE/.XSHG) 或项目标准 (.SZ/.SH) 或纯数字; 统一归一化
        obid = to_obid(sym) if sym else sym
        if obid in self._instruments:
            return self._instruments[obid]
        idx_close = self._load_field("INDX", "close")
        if idx_close is not None and obid in idx_close.columns:
            return self._build_index_instrument(obid)
        stk_close = self._load_field("CS", "close")
        if stk_close is not None and obid in stk_close.columns:
            return self._build_stock_instrument(obid)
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

    @lru_cache(maxsize=4096)
    def _structured_bars(self, order_book_id: str) -> np.ndarray:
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
                ).fillna(0).to_numpy(dtype=np.uint64)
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
    def is_suspended(self, order_book_id: str, dates: Sequence[DateLike]):
        date_list = list(dates)
        n = len(date_list)
        cfg = self.constraints.suspension
        if cfg.mode == "off":
            return [False] * n
        if cfg.mode == "matrix":
            df = self._load_matrix_by_name(cfg.field) if cfg.field else None
            if df is None or order_book_id not in df.columns:
                return [False] * n
            idx = pd.DatetimeIndex([pd.Timestamp(d) for d in date_list])
            s = df[order_book_id].reindex(idx)
            return [bool(v) and not pd.isna(v) for v in s]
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
            df = self._load_matrix_by_name(cfg.field) if cfg.field else None
            if df is None or order_book_id not in df.columns:
                return [False] * n
            idx = pd.DatetimeIndex([pd.Timestamp(d) for d in date_list])
            s = df[order_book_id].reindex(idx)
            return [bool(v) and not pd.isna(v) for v in s]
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
