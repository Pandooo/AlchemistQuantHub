"""米筐取数引擎 — 7 种标准模式 + custom handler。"""

from __future__ import annotations

import inspect
import logging
from calendar import monthrange
from collections.abc import Iterator
from dataclasses import dataclass, field
from datetime import date, datetime

import pandas as pd

from data.pipeline.sources.ricequant.quota import QuotaManager
from data.pipeline.sources.ricequant.structurer import RqStructurer

logger = logging.getLogger(__name__)

MAJOR_INDICES = [
    "000300.XSHG", "000905.XSHG", "000852.XSHG",
    "000016.XSHG", "399006.XSHE", "000001.XSHG", "399001.XSHE",
]


@dataclass
class FetchResult:
    df: pd.DataFrame
    year: int | None = None
    dataset: str = ""
    metadata: dict = field(default_factory=dict)


def _today_str() -> str:
    return date.today().strftime("%Y-%m-%d")


def _end_date_for_year(year: int) -> str:
    return f"{year}-12-31" if year < date.today().year else _today_str()


def _chunk_list(lst: list, size: int) -> list[list]:
    return [lst[i: i + size] for i in range(0, len(lst), size)]


def _supports_date_range(api_func) -> bool:
    """保守判断 API 是否支持 start_date/end_date。"""
    try:
        params = inspect.signature(api_func).parameters
    except Exception:
        return False
    return "start_date" in params and "end_date" in params


def _incremental_year_start(year: int, incremental_start: str | None) -> str:
    if incremental_start and str(year) == incremental_start[:4]:
        return incremental_start
    return f"{year}-01-01"


def _quarter_num(d: date) -> int:
    return (d.month - 1) // 3 + 1


def _quarter_range_for_year(year: int, incremental_start: str | None) -> tuple[str, str]:
    """把日期增量窗口近似压缩到相关财报季度。"""
    today = date.today()
    start_q = 1
    end_q = 4 if year < today.year else _quarter_num(today)
    if incremental_start:
        try:
            inc = datetime.strptime(incremental_start[:10], "%Y-%m-%d").date()
            if year == inc.year - 1:
                start_q, end_q = 4, 4
            elif year == inc.year:
                start_q = max(1, _quarter_num(inc) - 1)
                end_q = max(start_q, end_q)
        except ValueError:
            pass
    return f"{year}q{start_q}", f"{year}q{end_q}"


def _filter_incremental_rows(df: pd.DataFrame, cfg: dict, incremental_start: str | None) -> pd.DataFrame:
    """API 不支持日级 PIT 过滤时，落盘前仍按可见日期截掉旧行。"""
    if not incremental_start or df.empty:
        return df
    date_col = cfg.get("date_col")
    if not date_col and cfg.get("mode") in {"E", "Eq"}:
        date_col = "info_date"
    if not date_col or date_col not in df.columns:
        return df
    dt = pd.to_datetime(df[date_col], errors="coerce")
    return df[dt >= pd.Timestamp(incremental_start)].copy()


class RqFetcher:
    """配置驱动的米筐取数引擎。

    支持 7 种标准模式 + custom handler:
      A: year_batched      — 按年+按标的分批 (时序)
      B: snapshot           — 一次性快照
      C: boolean_year       — 布尔宽转长 (停牌/ST)
      D: per_code           — 逐标的全历史
      E: quarterly          — PIT 季度
      F: index_daily        — 指数成分/权重采样
      G: market_year        — 市场级无标的
      Eq: quarterly_generic — 通用季度 (audit/dividend_amount)
      custom: 自定义 handler
    """

    def __init__(self, quota: QuotaManager, structurer: RqStructurer):
        self.quota = quota
        self.structurer = structurer
        # 仅 A/C/E 可选启用：任一批次失败都不产出不完整年度。
        self.strict_batches = False

    def _call_strict_batch(self, dataset, year, api_name, *args, **kwargs):
        """严格批次：配额接力后重试原请求，不把失败批次当作已完成。"""
        for attempt in range(5):
            if self.quota.should_stop():
                raise RuntimeError(f"{dataset} {year}: quota_stop ({api_name})")
            try:
                # should_stop / handle_api_quota_error 都可能切换连接。
                api_func = self._resolve_api(self.quota.rq, api_name)
                return api_func(*args, **kwargs)
            except Exception as exc:
                self.quota.check_network_error(exc)
                if not self.quota.is_quota_error(exc):
                    raise
                can_retry = self.quota.handle_api_quota_error()
                if not can_retry or attempt == 4:
                    reason = "账号耗尽" if not can_retry else "同批次配额重试次数耗尽"
                    raise RuntimeError(
                        f"{dataset} {year}: quota_stop ({api_name}, {reason})"
                    ) from exc

    def _structure(self, df: pd.DataFrame | None, cfg: dict) -> pd.DataFrame:
        structured = self.structurer.structure(df, rename_columns=cfg.get("rename_columns"))
        if cfg.get("ensure_date_datetime_pair") and not structured.empty:
            if "datetime" in structured.columns and "date" not in structured.columns:
                structured["date"] = pd.to_datetime(structured["datetime"], errors="coerce")
            if "date" in structured.columns and "datetime" not in structured.columns:
                structured["datetime"] = pd.to_datetime(structured["date"], errors="coerce")
            if {"date", "datetime"}.issubset(structured.columns):
                dt = pd.to_datetime(structured["datetime"], errors="coerce")
                date_dt = pd.to_datetime(structured["date"], errors="coerce")
                structured["datetime"] = dt.where(dt.notna(), date_dt)
                structured["date"] = date_dt.where(date_dt.notna(), structured["datetime"])
        return structured

    def fetch(self, dataset: str, cfg: dict,
              years: list[int] | None = None,
              skip_check=None,
              incremental_start: str | None = None) -> Iterator[FetchResult]:
        """按模式分发取数，yield FetchResult 实现一取一落。

        Args:
            dataset: 数据集名称
            cfg: 数据集配置 (mode, api, api_kwargs, start_year, ...)
            years: 限定年份列表 (None=全量)
            skip_check: callable(dataset, year) -> bool，用于跳过已完成年份
            incremental_start: 增量起始日期 (如 "2026-04-28")，仅对年度分区模式生效。
                设置后，当前年份的 start_date 使用此值而非 1月1日，
                拉取的增量数据与已有数据 merge+dedup，不会丢失已有数据。
        """
        mode = cfg.get("mode", "A")

        dispatch = {
            "A": self._fetch_year_batched,
            "B": self._fetch_snapshot,
            "C": self._fetch_boolean_year,
            "D": self._fetch_per_code,
            "E": self._fetch_quarterly,
            "Eq": self._fetch_quarterly_generic,
            "F": self._fetch_index_daily,
            "G": self._fetch_market_year,
            "custom": self._fetch_custom,
        }

        handler = dispatch.get(mode)
        if handler is None:
            logger.error("未知的取数模式: %s", mode)
            return

        yield from handler(dataset, cfg, years=years, skip_check=skip_check,
                           incremental_start=incremental_start)

    # ── Mode A: 按年+按标的分批 ─────────────────────────────────────

    def _fetch_year_batched(self, dataset, cfg, years=None, skip_check=None,
                            incremental_start=None):
        rq = self.quota.rq
        start_year = cfg.get("start_year", 2005)
        end_year = cfg.get("end_year", date.today().year)
        batch_size = cfg.get("batch_size", 200)
        asset_type = cfg.get("asset_type", "CS")
        api_name = cfg["api"]
        api_kwargs = dict(cfg.get("api_kwargs") or {})
        if api_name == "get_factor" and cfg.get("fields") and "factor" not in api_kwargs:
            api_kwargs["factor"] = cfg["fields"]
        if api_name == "consensus.get_factor" and cfg.get("fields") and "factors" not in api_kwargs:
            api_kwargs["factors"] = cfg["fields"]

        if years is None:
            years = list(range(start_year, end_year + 1))

        codes = cfg.get("_codes") or self.quota.get_all_codes(asset_type)
        if not codes:
            if self.strict_batches:
                raise RuntimeError(f"{dataset}: no_codes，未取得标的列表")
            return

        api_func = self._resolve_api(rq, api_name)

        for year in years:
            if skip_check and skip_check(dataset, year):
                continue
            if self.quota.should_stop():
                if self.strict_batches:
                    raise RuntimeError(f"{dataset} {year}: quota_stop")
                return

            # 增量模式: 当年使用 incremental_start 而非 1月1日
            if incremental_start and str(year) == incremental_start[:4]:
                sd = incremental_start
            else:
                sd = f"{year}-01-01"
            ed = _end_date_for_year(year)

            year_parts = []
            quota_stopped = False

            for batch in _chunk_list(codes, batch_size):
                if self.quota.should_stop():
                    if self.strict_batches:
                        raise RuntimeError(f"{dataset} {year}: quota_stop")
                    quota_stopped = True
                    break
                try:
                    if self.strict_batches:
                        df = self._call_strict_batch(
                            dataset, year, api_name, batch,
                            start_date=sd, end_date=ed, **api_kwargs)
                    else:
                        df = api_func(batch, start_date=sd, end_date=ed, **api_kwargs)
                    if df is None or (hasattr(df, "empty") and df.empty):
                        if self.strict_batches:
                            raise RuntimeError(f"{dataset} {year}: empty_batch ({api_name})")
                        continue
                    df = self._structure(df, cfg)
                    if df.empty:
                        continue
                    df_bytes = df.memory_usage(deep=True).sum()
                    self.quota.record(api_name, dataset, len(batch), len(df), int(df_bytes))
                    year_parts.append(df)
                except Exception as e:
                    if self.strict_batches:
                        raise
                    self.quota.check_network_error(e)
                    if self.quota.is_quota_error(e):
                        if not self.quota.handle_api_quota_error():
                            quota_stopped = True
                            break
                    else:
                        logger.warning("%s %d batch error: %s", dataset, year, e)

            # 按年聚合后一次性 yield，避免每 batch 都触发 storage 读写
            if year_parts:
                combined = pd.concat(year_parts, ignore_index=True)
                is_incremental = incremental_start and str(year) == incremental_start[:4]
                yield FetchResult(df=combined, year=year, dataset=dataset,
                                  metadata={"rows": len(combined), "incremental": is_incremental})
            elif not quota_stopped:
                yield FetchResult(df=pd.DataFrame(), year=year, dataset=dataset,
                                  metadata={"rows": 0, "empty_year": True})

            if quota_stopped:
                return

    # ── Mode B: 快照 ────────────────────────────────────────────────

    def _fetch_snapshot(self, dataset, cfg, years=None, skip_check=None, incremental_start=None):
        if skip_check and skip_check(dataset, None):
            return

        rq = self.quota.rq
        api_name = cfg["api"]
        api_kwargs = cfg.get("api_kwargs", {})

        try:
            api_func = self._resolve_api(rq, api_name)
            needs_codes = cfg.get("needs_codes", False)
            if needs_codes:
                code_source = cfg.get("code_source")
                if code_source == "fund":
                    codes = rq.fund.all_instruments()["order_book_id"].tolist()
                else:
                    codes = self.quota.get_all_codes(cfg.get("asset_type", "CS"))
                df = api_func(codes, **api_kwargs)
            else:
                df = api_func(**api_kwargs)

            if isinstance(df, (list, tuple, set)):
                df = pd.DataFrame({"order_book_id": list(df)})
            df = self._structure(df, cfg)
            if df.empty:
                return
            df_bytes = df.memory_usage(deep=True).sum()
            self.quota.record(api_name, dataset, len(df), len(df), int(df_bytes))
            yield FetchResult(df=df, year=None, dataset=dataset,
                              metadata={"rows": len(df), "snapshot": True})
        except Exception as e:
            self.quota.check_network_error(e)
            logger.warning("%s snapshot error: %s", dataset, e)

    # ── Mode C: 布尔宽转长 ──────────────────────────────────────────

    def _fetch_boolean_year(self, dataset, cfg, years=None, skip_check=None, incremental_start=None):
        rq = self.quota.rq
        start_year = cfg.get("start_year", 2005)
        end_year = cfg.get("end_year", date.today().year)
        batch_size = cfg.get("batch_size", 300)
        asset_type = cfg.get("asset_type", "CS")
        api_name = cfg["api"]

        if years is None:
            years = list(range(start_year, end_year + 1))

        codes = self.quota.get_all_codes(asset_type)
        if not codes:
            if self.strict_batches:
                raise RuntimeError(f"{dataset}: no_codes，未取得标的列表")
            return
        api_func = self._resolve_api(rq, api_name)

        for year in years:
            if skip_check and skip_check(dataset, year):
                continue
            if self.quota.should_stop():
                if self.strict_batches:
                    raise RuntimeError(f"{dataset} {year}: quota_stop")
                return

            sd, ed = _incremental_year_start(year, incremental_start), _end_date_for_year(year)
            year_parts = []

            for batch in _chunk_list(codes, batch_size):
                if self.quota.should_stop():
                    if self.strict_batches:
                        raise RuntimeError(f"{dataset} {year}: quota_stop")
                    return
                try:
                    if self.strict_batches:
                        df = self._call_strict_batch(
                            dataset, year, api_name, batch, start_date=sd, end_date=ed)
                    else:
                        df = api_func(batch, start_date=sd, end_date=ed)
                    if df is None or df.empty:
                        if self.strict_batches:
                            raise RuntimeError(f"{dataset} {year}: empty_batch ({api_name})")
                        continue
                    long = self.structurer.structure_boolean(df)
                    if not long.empty:
                        year_parts.append(long)
                    df_bytes = df.memory_usage(deep=True).sum()
                    self.quota.record(api_name, dataset, len(batch), len(df), int(df_bytes))
                except Exception as e:
                    if self.strict_batches:
                        raise
                    self.quota.check_network_error(e)
                    if self.quota.is_quota_error(e):
                        if not self.quota.handle_api_quota_error():
                            return

            if year_parts:
                combined = pd.concat(year_parts, ignore_index=True)
                combined = combined.drop_duplicates(subset=["secu_code", "date"], keep="last")
                yield FetchResult(df=combined, year=year, dataset=dataset,
                                  metadata={"rows": len(combined)})
            else:
                yield FetchResult(df=pd.DataFrame(), year=year, dataset=dataset,
                                  metadata={"rows": 0, "empty_year": True})

    # ── Mode D: 逐标的全历史 ────────────────────────────────────────

    def _fetch_per_code(self, dataset, cfg, years=None, skip_check=None, incremental_start=None):
        if skip_check and skip_check(dataset, None):
            return

        rq = self.quota.rq
        api_name = cfg["api"]
        api_kwargs = dict(cfg.get("api_kwargs", {}))
        asset_type = cfg.get("asset_type", "CS")
        batch_size = cfg.get("batch_size", 50)
        date_col = cfg.get("date_col")

        code_source = cfg.get("code_source")
        if code_source == "fund":
            codes = rq.fund.all_instruments()["order_book_id"].tolist()
        elif code_source == "future_underlying":
            instruments = rq.all_instruments(type="Future")
            if instruments is None or instruments.empty or "underlying_symbol" not in instruments.columns:
                codes = []
            else:
                codes = sorted(
                    str(x) for x in instruments["underlying_symbol"].dropna().unique().tolist()
                    if str(x) and str(x).lower() != "nan"
                )
        else:
            codes = cfg.get("_codes") or self.quota.get_all_codes(asset_type)
        if not codes:
            return

        api_func = self._resolve_api(rq, api_name)

        # PIT 滚动日期增量: 按交易日逐日调用 API(codes, info_date=date)
        if cfg.get("pit_rolling_backfill") and incremental_start and date_col:
            yield from self._fetch_per_code_pit_rolling(
                dataset, cfg, codes, api_func, api_name, api_kwargs,
                code_source, batch_size, date_col, incremental_start)
            return

        supports_date_range = bool(incremental_start and date_col and _supports_date_range(api_func))
        date_kwargs = {}
        if supports_date_range:
            date_kwargs = {"start_date": incremental_start, "end_date": _today_str()}

        if cfg.get("batch_call"):
            for batch_idx, batch in enumerate(_chunk_list(codes, batch_size)):
                if self.quota.should_stop():
                    return
                try:
                    try:
                        df = api_func(batch, **date_kwargs, **api_kwargs)
                    except TypeError as e:
                        if date_kwargs and ("start_date" in str(e) or "end_date" in str(e)):
                            date_kwargs = {}
                            df = api_func(batch, **api_kwargs)
                        else:
                            raise
                    if df is None or (hasattr(df, "empty") and df.empty):
                        continue
                    df = df.reset_index() if getattr(df, "index", None) is not None and df.index.names != [None] else df
                    combined = self._structure(df, cfg)
                    if code_source == "future_underlying" and {"secu_code", "underlying_symbol"}.issubset(combined.columns):
                        combined["secu_code"] = combined["secu_code"].where(
                            combined["secu_code"].notna(),
                            combined["underlying_symbol"],
                        )
                    combined = _filter_incremental_rows(combined, cfg, incremental_start)
                    if combined.empty:
                        continue
                    df_bytes = combined.memory_usage(deep=True).sum()
                    self.quota.record(api_name, dataset, len(batch), len(combined), int(df_bytes))
                    yield FetchResult(df=combined, year=None, dataset=dataset,
                                      metadata={"rows": len(combined), "batch_idx": batch_idx,
                                                 "date_col": date_col})
                except Exception as e:
                    self.quota.check_network_error(e)
                    if self.quota.is_quota_error(e):
                        if not self.quota.handle_api_quota_error():
                            return
                    else:
                        logger.warning("%s batch_%04d error: %s", dataset, batch_idx, e)
            return

        batch_dfs = []
        flush_every = batch_size

        for i, code in enumerate(codes):
            if self.quota.should_stop():
                break
            try:
                try:
                    df = api_func(code, **date_kwargs, **api_kwargs)
                except TypeError as e:
                    if date_kwargs and ("start_date" in str(e) or "end_date" in str(e)):
                        supports_date_range = False
                        date_kwargs = {}
                        df = api_func(code, **api_kwargs)
                    else:
                        raise
                if df is not None and not df.empty:
                    df = df.reset_index() if df.index.names != [None] else df
                    if "order_book_id" not in df.columns:
                        df["order_book_id"] = code
                    batch_dfs.append(df)
            except Exception:
                pass

            if len(batch_dfs) >= flush_every or i == len(codes) - 1:
                if batch_dfs:
                    combined = pd.concat(batch_dfs, ignore_index=True)
                    combined = self._structure(combined, cfg)
                    if code_source == "future_underlying" and {"secu_code", "underlying_symbol"}.issubset(combined.columns):
                        combined["secu_code"] = combined["secu_code"].where(
                            combined["secu_code"].notna(),
                            combined["underlying_symbol"],
                        )
                    combined = _filter_incremental_rows(combined, cfg, incremental_start)
                    if combined.empty:
                        batch_dfs = []
                        continue
                    df_bytes = combined.memory_usage(deep=True).sum()
                    self.quota.record(api_name, dataset, len(batch_dfs), len(combined), int(df_bytes))
                    yield FetchResult(df=combined, year=None, dataset=dataset,
                                      metadata={"rows": len(combined), "batch_idx": i // flush_every,
                                                 "date_col": date_col})
                    batch_dfs = []

        # 配额中断或遍历结束后，flush 残留数据（防丢失）
        if batch_dfs:
            combined = pd.concat(batch_dfs, ignore_index=True)
            combined = self._structure(combined, cfg)
            if code_source == "future_underlying" and {"secu_code", "underlying_symbol"}.issubset(combined.columns):
                combined["secu_code"] = combined["secu_code"].where(
                    combined["secu_code"].notna(),
                    combined["underlying_symbol"],
                )
            combined = _filter_incremental_rows(combined, cfg, incremental_start)
            if combined.empty:
                return
            yield FetchResult(df=combined, year=None, dataset=dataset,
                              metadata={"rows": len(combined), "date_col": date_col, "tail_flush": True})

    # ── Mode D 辅助: PIT 滚动日期增量 ──────────────────────────────

    def _fetch_per_code_pit_rolling(
        self, dataset, cfg, codes, api_func, api_name, api_kwargs,
        code_source, batch_size, date_col, incremental_start,
    ):
        """PIT 滚动日期增量: 按交易日逐日调用 API(codes, date_col=date)。

        用于 current_performance / performance_forecast 等 API——
        它们不支持 start_date/end_date, 只接受单日 info_date 参数。
        不传 info_date 时仅返回最新快照, 无法捕获增量窗口内的全部发布。
        """
        rq = self.quota.rq
        try:
            trading_dates = rq.get_trading_dates(incremental_start, _today_str())
        except Exception:
            trading_dates = pd.date_range(incremental_start, _today_str(), freq="B")

        if not hasattr(trading_dates, "__len__") or len(trading_dates) == 0:
            return

        logger.info(
            "%s: PIT 滚动增量 %s → %s (%d 交易日)",
            dataset, incremental_start, _today_str(), len(trading_dates),
        )

        day_parts = []
        for td in trading_dates:
            if self.quota.should_stop():
                break
            td_str = td.strftime("%Y-%m-%d") if hasattr(td, "strftime") else str(td)[:10]

            for batch in _chunk_list(codes, batch_size):
                if self.quota.should_stop():
                    break
                try:
                    df = api_func(batch, **{date_col: td_str}, **api_kwargs)
                    if df is None or (hasattr(df, "empty") and df.empty):
                        continue
                    df = df.reset_index() if getattr(df, "index", None) is not None and df.index.names != [None] else df
                    structured = self._structure(df, cfg)
                    if structured.empty:
                        continue
                    df_bytes = structured.memory_usage(deep=True).sum()
                    self.quota.record(api_name, dataset, len(batch), len(structured), int(df_bytes))
                    day_parts.append(structured)
                except Exception as e:
                    self.quota.check_network_error(e)
                    if self.quota.is_quota_error(e):
                        if not self.quota.handle_api_quota_error():
                            if day_parts:
                                combined = pd.concat(day_parts, ignore_index=True)
                                yield FetchResult(df=combined, year=None, dataset=dataset,
                                                  metadata={"rows": len(combined), "date_col": date_col,
                                                            "pit_rolling": True})
                            return
                    else:
                        logger.warning("%s %s batch error: %s", dataset, td_str, e)

        if day_parts:
            combined = pd.concat(day_parts, ignore_index=True)
            yield FetchResult(df=combined, year=None, dataset=dataset,
                              metadata={"rows": len(combined), "date_col": date_col,
                                        "pit_rolling": True})

    # ── Mode E: PIT 季度 ────────────────────────────────────────────

    def _fetch_quarterly(self, dataset, cfg, years=None, skip_check=None, incremental_start=None):
        rq = self.quota.rq
        start_year = cfg.get("start_year", 2005)
        end_year = cfg.get("end_year", date.today().year)
        batch_size = cfg.get("batch_size", 100)
        asset_type = cfg.get("asset_type", "CS")
        fields = list(cfg.get("fields", []))
        api_kwargs = cfg.get("api_kwargs", {})

        if years is None:
            years = list(range(start_year, end_year + 1))

        codes = self.quota.get_all_codes(asset_type)
        if not codes:
            if self.strict_batches:
                raise RuntimeError(f"{dataset}: no_codes，未取得标的列表")
            return

        # 旧模式首批试探并移除无效字段；严格模式不允许改变字段合约。
        validated = False
        invalid_fields: set = set()

        for year in years:
            if skip_check and skip_check(dataset, year):
                continue
            if self.quota.should_stop():
                if self.strict_batches:
                    raise RuntimeError(f"{dataset} {year}: quota_stop")
                return

            start_q, end_q = _quarter_range_for_year(year, incremental_start)
            year_rows = 0
            year_bytes = 0

            year_parts = []
            quota_stopped = False

            for batch in _chunk_list(codes, batch_size):
                if self.quota.should_stop():
                    if self.strict_batches:
                        raise RuntimeError(f"{dataset} {year}: quota_stop")
                    quota_stopped = True
                    break
                try:
                    active_fields = [f for f in fields if f not in invalid_fields]
                    extra = {}
                    if "statements" in api_kwargs:
                        extra["statements"] = api_kwargs["statements"]
                    if self.strict_batches:
                        df = self._call_strict_batch(
                            dataset, year, "get_pit_financials_ex", batch, active_fields,
                            start_quarter=start_q, end_quarter=end_q, **extra)
                    else:
                        df = rq.get_pit_financials_ex(
                            batch, active_fields, start_quarter=start_q, end_quarter=end_q, **extra)
                    if df is None or df.empty:
                        continue
                    validated = True
                    df = self._structure(df, cfg)
                    if df.empty:
                        continue
                    df = _filter_incremental_rows(df, cfg, incremental_start)
                    if df.empty:
                        continue
                    df_bytes = df.memory_usage(deep=True).sum()
                    year_rows += len(df)
                    year_bytes += df_bytes
                    self.quota.record("get_pit_financials_ex", dataset, len(batch), len(df), int(df_bytes))
                    year_parts.append(df)
                except Exception as e:
                    if self.strict_batches:
                        raise
                    self.quota.check_network_error(e)
                    if self.quota.is_quota_error(e):
                        if not self.quota.handle_api_quota_error():
                            quota_stopped = True
                            break
                    elif not validated and self._is_invalid_field_error(e):
                        bad = self._detect_invalid_field(rq, batch, fields, invalid_fields, start_q, end_q, api_kwargs)
                        if bad:
                            invalid_fields.update(bad)
                            logger.warning(f"[{dataset}] 无效字段已移除: {bad}")
                        else:
                            logger.error(f"[{dataset}] 未知错误: {e}")
                    else:
                        logger.warning(f"[{dataset}] {year} batch error: {e}")

            # 按年聚合后一次性 yield
            if year_parts:
                combined = pd.concat(year_parts, ignore_index=True)
                yield FetchResult(df=combined, year=year, dataset=dataset,
                                  metadata={"rows": len(combined)})
            elif not quota_stopped:
                yield FetchResult(df=pd.DataFrame(), year=year, dataset=dataset,
                                  metadata={"rows": 0, "empty_year": True})

            if quota_stopped:
                return

        if invalid_fields:
            logger.warning(f"[{dataset}] 本次运行已排除的无效字段: {sorted(invalid_fields)}")

    @staticmethod
    def _is_invalid_field_error(e: Exception) -> bool:
        """精确判断是否为"字段名无效"错误，排除配额/网络/其他错误的误匹配。"""
        s = str(e)
        return "got invalided value" in s or "invalided value" in s.lower()

    @staticmethod
    def _detect_invalid_field(rq, codes, fields, known_bad, start_q, end_q, api_kwargs=None) -> set:
        """二分法定位哪些字段名 API 不认识。"""
        active = [f for f in fields if f not in known_bad]
        if len(active) <= 1:
            return set(active)
        mid = len(active) // 2
        bad = set()
        extra = {}
        if api_kwargs and "statements" in api_kwargs:
            extra["statements"] = api_kwargs["statements"]
        for half in [active[:mid], active[mid:]]:
            try:
                rq.get_pit_financials_ex(codes[:3], half, start_quarter=start_q, end_quarter=end_q, **extra)
            except Exception as e:
                if RqFetcher._is_invalid_field_error(e):
                    if len(half) == 1:
                        bad.add(half[0])
                    else:
                        bad.update(RqFetcher._detect_invalid_field(rq, codes, half, known_bad, start_q, end_q, api_kwargs))
        return bad

    # ── Mode Eq: 通用季度 ───────────────────────────────────────────

    def _fetch_quarterly_generic(self, dataset, cfg, years=None, skip_check=None, incremental_start=None):
        rq = self.quota.rq
        start_year = cfg.get("start_year", 2005)
        end_year = cfg.get("end_year", date.today().year)
        batch_size = cfg.get("batch_size", 200)
        asset_type = cfg.get("asset_type", "CS")
        api_name = cfg["api"]

        if years is None:
            years = list(range(start_year, end_year + 1))

        codes = self.quota.get_all_codes(asset_type)
        if not codes:
            return

        api_func = self._resolve_api(rq, api_name)

        for year in years:
            if skip_check and skip_check(dataset, year):
                continue
            if self.quota.should_stop():
                return

            start_q, end_q = _quarter_range_for_year(year, incremental_start)
            year_parts = []
            quota_stopped = False

            for batch in _chunk_list(codes, batch_size):
                if self.quota.should_stop():
                    quota_stopped = True
                    break
                try:
                    df = api_func(batch, start_q, end_q)
                    if df is None or df.empty:
                        continue
                    df = self._structure(df, cfg)
                    if df.empty:
                        continue
                    df = _filter_incremental_rows(df, cfg, incremental_start)
                    if df.empty:
                        continue
                    df_bytes = df.memory_usage(deep=True).sum()
                    self.quota.record(api_name, dataset, len(batch), len(df), int(df_bytes))
                    year_parts.append(df)
                except Exception as e:
                    self.quota.check_network_error(e)
                    if self.quota.is_quota_error(e):
                        if not self.quota.handle_api_quota_error():
                            quota_stopped = True
                            break

            if year_parts:
                combined = pd.concat(year_parts, ignore_index=True)
                yield FetchResult(df=combined, year=year, dataset=dataset,
                                  metadata={"rows": len(combined)})
            elif not quota_stopped:
                yield FetchResult(df=pd.DataFrame(), year=year, dataset=dataset,
                                  metadata={"rows": 0, "empty_year": True})

            if quota_stopped:
                return

    # ── Mode F: 指数成分/权重采样 ───────────────────────────────────

    def _resolve_indices(self, cfg):
        """解析指数列表: 列表 / "all" / 默认 MAJOR_INDICES。"""
        indices = cfg.get("indices", MAJOR_INDICES)
        if indices == "all":
            rq = self.quota.rq
            df = rq.all_instruments(type="INDX")
            indices = df["order_book_id"].tolist()
            logger.info(f"indices=all → {len(indices)} 只指数")
        return indices

    def _fetch_index_daily(self, dataset, cfg, years=None, skip_check=None, incremental_start=None):
        rq = self.quota.rq
        start_year = cfg.get("start_year", 2005)
        end_year = cfg.get("end_year", date.today().year)
        indices = self._resolve_indices(cfg)
        sample_freq = cfg.get("sample_freq", "monthly")
        api_name = cfg["api"]
        api_kwargs = dict(cfg.get("api_kwargs") or {})
        event_mode = bool(cfg.get("event_mode"))
        watermark_snapshot = bool(cfg.get("watermark_snapshot"))

        if years is None:
            years = list(range(start_year, end_year + 1))

        api_func = getattr(rq, api_name)

        for year in years:
            if skip_check and skip_check(dataset, year):
                continue
            if self.quota.should_stop():
                return

            sd, ed = _incremental_year_start(year, incremental_start), _end_date_for_year(year)

            # 预计算月末日期用于过滤
            month_end_dates = set()
            if sample_freq == "monthly":
                try:
                    trading_dates = rq.get_trading_dates(sd, ed)
                except Exception:
                    trading_dates = []
                if not trading_dates:
                    yield FetchResult(df=pd.DataFrame(), year=year, dataset=dataset,
                                      metadata={"rows": 0, "empty_year": True})
                    continue
                td_df = pd.DataFrame({"date": trading_dates})
                td_df["month"] = pd.to_datetime(td_df["date"]).dt.to_period("M")
                month_end_dates = set(td_df.groupby("month")["date"].last().tolist())

            year_parts = []
            api_calls = 0
            for idx_code in indices:
                if self.quota.should_stop():
                    break
                try:
                    result = api_func(idx_code, start_date=sd, end_date=ed, **api_kwargs)
                    api_calls += 1
                    dfs = self.structurer.structure_index_range_result(
                        result,
                        idx_code,
                        month_end_dates if sample_freq == "monthly" else None,
                        event_only=event_mode,
                        include_terminal_snapshot=watermark_snapshot,
                    )
                    if dfs:
                        year_parts.extend(dfs)
                except Exception as e:
                    self.quota.check_network_error(e)
                    if self.quota.is_quota_error(e):
                        if not self.quota.handle_api_quota_error():
                            return

            if year_parts:
                combined = pd.concat(year_parts, ignore_index=True)
                dedup = cfg.get("dedup_keys")
                if dedup and all(k in combined.columns for k in dedup):
                    combined = combined.drop_duplicates(subset=dedup, keep="last")
                df_bytes = combined.memory_usage(deep=True).sum()
                self.quota.record(api_name, dataset, api_calls, len(combined), int(df_bytes))
                yield FetchResult(df=combined, year=year, dataset=dataset,
                                  metadata={"rows": len(combined), "event_mode": event_mode,
                                            "watermark_snapshot": watermark_snapshot})
            else:
                yield FetchResult(df=pd.DataFrame(), year=year, dataset=dataset,
                                  metadata={"rows": 0, "empty_year": True})

    # ── Mode G: 市场级无标的 ────────────────────────────────────────

    def _fetch_market_year(self, dataset, cfg, years=None, skip_check=None, incremental_start=None):
        rq = self.quota.rq
        start_year = cfg.get("start_year", 2005)
        end_year = cfg.get("end_year", date.today().year)
        api_name = cfg["api"]
        api_kwargs = cfg.get("api_kwargs", {})

        if years is None:
            years = list(range(start_year, end_year + 1))

        api_func = self._resolve_api(rq, api_name)

        for year in years:
            if skip_check and skip_check(dataset, year):
                continue
            if self.quota.should_stop():
                return
            try:
                if incremental_start and str(year) == incremental_start[:4]:
                    sd = incremental_start
                else:
                    sd = f"{year}-01-01"
                ed = _end_date_for_year(year)
                df = api_func(start_date=sd, end_date=ed, **api_kwargs)
                df = self._structure(df, cfg)
                if df.empty:
                    yield FetchResult(df=pd.DataFrame(), year=year, dataset=dataset,
                                      metadata={"rows": 0, "empty_year": True})
                    continue
                df_bytes = df.memory_usage(deep=True).sum()
                self.quota.record(api_name, dataset, 1, len(df), int(df_bytes))
                yield FetchResult(df=df, year=year, dataset=dataset,
                                  metadata={"rows": len(df)})
            except Exception as e:
                self.quota.check_network_error(e)
                if self.quota.is_quota_error(e):
                    if not self.quota.handle_api_quota_error():
                        return
                else:
                    logger.warning("%s %d error: %s", dataset, year, e)
                    yield FetchResult(df=pd.DataFrame(), year=year, dataset=dataset,
                                      metadata={"rows": 0, "error": str(e)})

    # ── Custom handler ──────────────────────────────────────────────

    def _fetch_custom(self, dataset, cfg, years=None, skip_check=None, incremental_start=None):
        handler_name = cfg.get("custom_handler")
        if not handler_name:
            logger.error("%s: custom mode 需要 custom_handler 字段", dataset)
            return
        handler = CUSTOM_HANDLERS.get(handler_name)
        if not handler:
            logger.error("%s: 未注册的 custom_handler: %s", dataset, handler_name)
            return
        yield from handler(self, dataset, cfg, years=years, skip_check=skip_check,
                           incremental_start=incremental_start)

    # ── API 解析 ────────────────────────────────────────────────────

    def _resolve_api(self, rq, api_name: str):
        """解析 API 名称为可调用对象。支持 dotted path: consensus.get_factor。"""
        parts = api_name.split(".")
        obj = rq
        for p in parts:
            obj = getattr(obj, p)
        return obj


# ═══════════════════════════════════════════════════════════════════
# Custom Handlers — 特殊数据集的专用取数逻辑
# ═══════════════════════════════════════════════════════════════════

def _fetch_industry_change(fetcher: RqFetcher, dataset, cfg, years=None, skip_check=None, incremental_start=None):
    """行业变更: 遍历申万行业 → get_industry_change。"""
    if skip_check and skip_check(dataset, None):
        return
    rq = fetcher.quota.rq
    try:
        mapping = rq.get_industry_mapping(source="sws")
        if mapping is None or mapping.empty:
            return
        name_col = "first_industry_name" if "first_industry_name" in mapping.columns else "index_name"
        industries = mapping[name_col].unique().tolist()
        all_dfs = []
        for ind_name in industries:
            try:
                df = rq.get_industry_change(ind_name, source="sws")
                if df is not None and not df.empty:
                    df = df.reset_index() if df.index.names != [None] else df
                    df["industry"] = ind_name
                    all_dfs.append(df)
            except Exception as e:
                if fetcher.quota.is_quota_error(e):
                    if not fetcher.quota.handle_api_quota_error():
                        return
        if all_dfs:
            from data.pipeline.sources.ricequant.structurer import normalize_df
            combined = pd.concat(all_dfs, ignore_index=True)
            combined = normalize_df(combined)
            yield FetchResult(df=combined, year=None, dataset=dataset,
                              metadata={"rows": len(combined), "snapshot": True})
    except Exception as e:
        fetcher.quota.check_network_error(e)
        logger.warning("%s error: %s", dataset, e)


def _fetch_consensus_indicator(fetcher: RqFetcher, dataset, cfg, years=None, skip_check=None, incremental_start=None):
    """一致预期指标: 按 fiscal_year 循环。"""
    rq = fetcher.quota.rq
    start_year = cfg.get("start_year", 2010)
    end_year = cfg.get("end_year", date.today().year + 1)
    batch_size = cfg.get("batch_size", 200)

    if years is None:
        years = list(range(start_year, end_year + 1))

    codes = fetcher.quota.get_all_codes("CS")
    if not codes:
        return

    for fy in years:
        if skip_check and skip_check(dataset, fy):
            continue
        if fetcher.quota.should_stop():
            return
        year_rows = 0
        for batch in _chunk_list(codes, batch_size):
            if fetcher.quota.should_stop():
                return
            try:
                df = rq.get_consensus_indicator(batch, fiscal_year=fy)
                if df is not None and not df.empty:
                    df = fetcher.structurer.structure(df)
                    df_bytes = df.memory_usage(deep=True).sum()
                    year_rows += len(df)
                    fetcher.quota.record("get_consensus_indicator", dataset, len(batch), len(df), int(df_bytes))
                    yield FetchResult(df=df, year=fy, dataset=dataset,
                                      metadata={"rows": len(df)})
            except Exception as e:
                fetcher.quota.check_network_error(e)
                if fetcher.quota.is_quota_error(e):
                    if not fetcher.quota.handle_api_quota_error():
                        return
        if year_rows == 0:
            yield FetchResult(df=pd.DataFrame(), year=fy, dataset=dataset,
                              metadata={"rows": 0, "empty_year": True})


def _fetch_consensus_momentum(fetcher: RqFetcher, dataset, cfg, years=None, skip_check=None, incremental_start=None):
    """分析师动量: 按 fiscal_year 循环。"""
    rq = fetcher.quota.rq
    start_year = cfg.get("start_year", 2010)
    end_year = cfg.get("end_year", date.today().year + 1)
    batch_size = cfg.get("batch_size", 200)

    if years is None:
        years = list(range(start_year, end_year + 1))

    codes = fetcher.quota.get_all_codes("CS")
    if not codes:
        return

    for fy in years:
        if skip_check and skip_check(dataset, fy):
            continue
        if fetcher.quota.should_stop():
            return
        year_rows = 0
        for batch in _chunk_list(codes, batch_size):
            if fetcher.quota.should_stop():
                return
            try:
                df = rq.consensus.get_analyst_momentum(batch, fiscal_year=fy)
                if df is not None and not df.empty:
                    df = fetcher.structurer.structure(df)
                    df_bytes = df.memory_usage(deep=True).sum()
                    year_rows += len(df)
                    fetcher.quota.record("consensus.get_analyst_momentum", dataset, len(batch), len(df), int(df_bytes))
                    yield FetchResult(df=df, year=fy, dataset=dataset,
                                      metadata={"rows": len(df)})
            except Exception as e:
                fetcher.quota.check_network_error(e)
                if fetcher.quota.is_quota_error(e):
                    if not fetcher.quota.handle_api_quota_error():
                        return
        if year_rows == 0:
            yield FetchResult(df=pd.DataFrame(), year=fy, dataset=dataset,
                              metadata={"rows": 0, "empty_year": True})


def _fetch_consensus_industry_rating(fetcher: RqFetcher, dataset, cfg, years=None, skip_check=None, incremental_start=None):
    """行业评级: 获取行业列表后按年拉取。"""
    rq = fetcher.quota.rq
    start_year = cfg.get("start_year", 2010)
    end_year = cfg.get("end_year", date.today().year)

    if years is None:
        years = list(range(start_year, end_year + 1))

    try:
        industries = rq.consensus.all_industries()
        if industries is None or industries.empty:
            return
        if isinstance(industries, pd.DataFrame):
            industries = industries.index.astype(str).tolist()
    except Exception as e:
        logger.warning("%s: 无法获取行业列表: %s", dataset, e)
        return

    for year in years:
        if skip_check and skip_check(dataset, year):
            continue
        if fetcher.quota.should_stop():
            return
        try:
            sd, ed = _incremental_year_start(year, incremental_start), _end_date_for_year(year)
            df = rq.consensus.get_industry_rating(industries, start_date=sd, end_date=ed)
            if df is not None and not df.empty:
                df = df.reset_index() if df.index.names != [None] else df
                df_bytes = df.memory_usage(deep=True).sum()
                fetcher.quota.record("consensus.get_industry_rating", dataset, 1, len(df), int(df_bytes))
                yield FetchResult(df=df, year=year, dataset=dataset,
                                  metadata={"rows": len(df)})
            else:
                yield FetchResult(df=pd.DataFrame(), year=year, dataset=dataset,
                                  metadata={"rows": 0, "empty_year": True})
        except Exception as e:
            fetcher.quota.check_network_error(e)
            if fetcher.quota.is_quota_error(e):
                if not fetcher.quota.handle_api_quota_error():
                    return
            else:
                logger.warning("%s %d error: %s", dataset, year, e)


def _fetch_factor_covariance(fetcher: RqFetcher, dataset, cfg, years=None, skip_check=None, incremental_start=None):
    """因子协方差矩阵: 按月末采样。"""
    rq = fetcher.quota.rq
    start_year = cfg.get("start_year", 2005)
    end_year = cfg.get("end_year", date.today().year)

    if years is None:
        years = list(range(start_year, end_year + 1))

    for year in years:
        if skip_check and skip_check(dataset, year):
            continue
        if fetcher.quota.should_stop():
            return
        try:
            sd = _incremental_year_start(year, incremental_start)
            trading_dates = rq.get_trading_dates(sd, _end_date_for_year(year))
            td_df = pd.DataFrame({"date": trading_dates})
            td_df["month"] = pd.to_datetime(td_df["date"]).dt.to_period("M")
            monthly_dates = td_df.groupby("month")["date"].last().tolist()
            year_parts = []
            for d in monthly_dates:
                d_str = d.strftime("%Y-%m-%d") if hasattr(d, "strftime") else str(d)[:10]
                try:
                    df = rq.get_factor_covariance(date=d_str)
                    if df is not None and not df.empty:
                        df = df.reset_index() if df.index.names != [None] else df
                        df["date"] = d_str
                        year_parts.append(df)
                except Exception:
                    pass
            if year_parts:
                combined = pd.concat(year_parts, ignore_index=True)
                df_bytes = combined.memory_usage(deep=True).sum()
                fetcher.quota.record("get_factor_covariance", dataset, len(monthly_dates), len(combined), int(df_bytes))
                yield FetchResult(df=combined, year=year, dataset=dataset,
                                  metadata={"rows": len(combined)})
            else:
                yield FetchResult(df=pd.DataFrame(), year=year, dataset=dataset,
                                  metadata={"rows": 0, "empty_year": True})
        except Exception as e:
            fetcher.quota.check_network_error(e)
            if fetcher.quota.is_quota_error(e):
                if not fetcher.quota.handle_api_quota_error():
                    return


def _fetch_fut_continuous(fetcher: RqFetcher, dataset, cfg, years=None, skip_check=None, incremental_start=None):
    """期货连续合约: 按品种拉取日频连续合约映射。"""
    rq = fetcher.quota.rq
    start_year = cfg.get("start_year", 2000)
    end_year = cfg.get("end_year", date.today().year)

    if years is None:
        years = list(range(start_year, end_year + 1))

    try:
        instruments = rq.all_instruments(type="Future")
        if instruments is None or instruments.empty or "underlying_symbol" not in instruments.columns:
            return
        underlyings = sorted(
            str(x) for x in instruments["underlying_symbol"].dropna().unique().tolist()
            if str(x) and str(x).lower() != "nan"
        )
    except Exception as e:
        fetcher.quota.check_network_error(e)
        logger.warning("%s: 无法获取期货品种列表: %s", dataset, e)
        return

    for year in years:
        if skip_check and skip_check(dataset, year):
            continue
        if fetcher.quota.should_stop():
            return

        sd, ed = _incremental_year_start(year, incremental_start), _end_date_for_year(year)
        year_parts = []
        for underlying in underlyings:
            if fetcher.quota.should_stop():
                return
            try:
                series = rq.futures.get_continuous_contracts(underlying, start_date=sd, end_date=ed)
                if series is None or series.empty:
                    continue
                df = series.rename("continuous_contract").reset_index()
                if "date" not in df.columns:
                    df = df.rename(columns={df.columns[0]: "date"})
                df["underlying_symbol"] = underlying
                year_parts.append(df)
            except Exception as e:
                fetcher.quota.check_network_error(e)
                if fetcher.quota.is_quota_error(e):
                    if not fetcher.quota.handle_api_quota_error():
                        return
                else:
                    logger.warning("%s %d %s error: %s", dataset, year, underlying, e)

        if year_parts:
            combined = pd.concat(year_parts, ignore_index=True)
            combined = fetcher.structurer.structure(combined)
            df_bytes = combined.memory_usage(deep=True).sum()
            fetcher.quota.record(
                "futures.get_continuous_contracts", dataset,
                len(underlyings), len(combined), int(df_bytes)
            )
            yield FetchResult(df=combined, year=year, dataset=dataset,
                              metadata={"rows": len(combined), "date_col": "date"})
        else:
            yield FetchResult(df=pd.DataFrame(), year=year, dataset=dataset,
                              metadata={"rows": 0, "empty_year": True})


def _option_underlyings(fetcher: RqFetcher, dataset: str) -> list[str]:
    rq = fetcher.quota.rq
    try:
        instruments = rq.all_instruments(type="Option")
        if instruments is None or instruments.empty or "underlying_symbol" not in instruments.columns:
            return []
        return sorted(
            str(x) for x in instruments["underlying_symbol"].dropna().unique().tolist()
            if str(x) and str(x).lower() != "nan"
        )
    except Exception as e:
        fetcher.quota.check_network_error(e)
        logger.warning("%s: 无法获取期权标的列表: %s", dataset, e)
        return []


def _fetch_opt_commission(fetcher: RqFetcher, dataset, cfg, years=None, skip_check=None, incremental_start=None):
    """期权手续费: 按 underlying_symbol 批量拉取快照。"""
    if skip_check and skip_check(dataset, None):
        return
    if fetcher.quota.should_stop():
        return

    rq = fetcher.quota.rq
    underlyings = _option_underlyings(fetcher, dataset)
    if not underlyings:
        return

    try:
        df = rq.options.get_commission(underlyings)
        if df is None or df.empty:
            yield FetchResult(df=pd.DataFrame(), year=None, dataset=dataset,
                              metadata={"rows": 0, "empty_snapshot": True})
            return
        df = df.reset_index() if df.index.names != [None] else df
        df = fetcher.structurer.structure(df)
        df_bytes = df.memory_usage(deep=True).sum()
        fetcher.quota.record("options.get_commission", dataset, len(underlyings), len(df), int(df_bytes))
        yield FetchResult(df=df, year=None, dataset=dataset,
                          metadata={"rows": len(df), "snapshot": True})
    except Exception as e:
        fetcher.quota.check_network_error(e)
        if fetcher.quota.is_quota_error(e):
            fetcher.quota.handle_api_quota_error()
        else:
            logger.warning("%s error: %s", dataset, e)


def _fetch_opt_dominant_month(fetcher: RqFetcher, dataset, cfg, years=None, skip_check=None, incremental_start=None):
    """期权主力月份: 按商品 underlying 拉取日频主力合约。"""
    rq = fetcher.quota.rq
    start_year = cfg.get("start_year", 2015)
    end_year = cfg.get("end_year", date.today().year)

    if years is None:
        years = list(range(start_year, end_year + 1))

    underlyings = _option_underlyings(fetcher, dataset)
    if not underlyings:
        return

    for year in years:
        if skip_check and skip_check(dataset, year):
            continue
        if fetcher.quota.should_stop():
            return

        sd, ed = _incremental_year_start(year, incremental_start), _end_date_for_year(year)
        year_parts = []
        for underlying in underlyings:
            if fetcher.quota.should_stop():
                return
            try:
                series = rq.options.get_dominant_month(underlying, start_date=sd, end_date=ed)
                if series is None or series.empty:
                    continue
                df = series.rename("dominant_month").reset_index()
                if "date" not in df.columns:
                    df = df.rename(columns={df.columns[0]: "date"})
                df["underlying_symbol"] = underlying
                year_parts.append(df)
            except Exception as e:
                fetcher.quota.check_network_error(e)
                if fetcher.quota.is_quota_error(e):
                    if not fetcher.quota.handle_api_quota_error():
                        return
                else:
                    logger.warning("%s %d %s error: %s", dataset, year, underlying, e)

        if year_parts:
            combined = pd.concat(year_parts, ignore_index=True)
            combined = fetcher.structurer.structure(combined)
            df_bytes = combined.memory_usage(deep=True).sum()
            fetcher.quota.record(
                "options.get_dominant_month", dataset,
                len(underlyings), len(combined), int(df_bytes)
            )
            yield FetchResult(df=combined, year=year, dataset=dataset,
                              metadata={"rows": len(combined), "date_col": "date"})
        else:
            yield FetchResult(df=pd.DataFrame(), year=year, dataset=dataset,
                              metadata={"rows": 0, "empty_year": True})


def _fetch_etf_components_snapshot(fetcher: RqFetcher, dataset, cfg, years=None, skip_check=None, incremental_start=None):
    """ETF 成分券: 拉取最近交易日快照。"""
    if skip_check and skip_check(dataset, None):
        return
    if fetcher.quota.should_stop():
        return

    rq = fetcher.quota.rq
    batch_size = cfg.get("batch_size", 100)

    try:
        instruments = rq.all_instruments(type="ETF")
        if instruments is None or instruments.empty or "order_book_id" not in instruments.columns:
            return
        codes = instruments["order_book_id"].dropna().astype(str).tolist()
        dates = rq.get_trading_dates(f"{date.today().year}-01-01", _today_str(), market="cn")
        if not dates:
            return
        snap_dates = [
            d.strftime("%Y-%m-%d") if hasattr(d, "strftime") else str(d)[:10]
            for d in dates[-20:]
        ]
    except Exception as e:
        fetcher.quota.check_network_error(e)
        logger.warning("%s: 无法准备 ETF 代码或交易日: %s", dataset, e)
        return

    parts = []
    used_date = None
    for snap_date in reversed(snap_dates):
        parts = []
        for batch in _chunk_list(codes, batch_size):
            if fetcher.quota.should_stop():
                return
            try:
                df = rq.etf.get_components(batch, date=snap_date)
                if df is None or df.empty:
                    continue
                df = df.reset_index() if df.index.names != [None] else df
                if "trading_date" in df.columns and "date" not in df.columns:
                    df = df.rename(columns={"trading_date": "date"})
                if "stock_code" in df.columns:
                    from data.pipeline.sources.ricequant.structurer import normalize_code

                    df = df.rename(columns={"stock_code": "component_code"})
                    df["component_code"] = df["component_code"].apply(normalize_code)
                df = fetcher.structurer.structure(df)
                parts.append(df)
            except Exception as e:
                fetcher.quota.check_network_error(e)
                if fetcher.quota.is_quota_error(e):
                    if not fetcher.quota.handle_api_quota_error():
                        return
                else:
                    logger.warning("%s %s batch error: %s", dataset, snap_date, e)
        if parts:
            used_date = snap_date
            break

    if not parts:
        yield FetchResult(df=pd.DataFrame(), year=None, dataset=dataset,
                          metadata={"rows": 0, "empty_snapshot": True})
        return

    combined = pd.concat(parts, ignore_index=True)
    dedup = cfg.get("dedup_keys")
    if dedup and all(k in combined.columns for k in dedup):
        combined = combined.drop_duplicates(subset=dedup, keep="last")
    df_bytes = combined.memory_usage(deep=True).sum()
    fetcher.quota.record("etf.get_components", dataset, len(codes), len(combined), int(df_bytes))
    yield FetchResult(df=combined, year=None, dataset=dataset,
                      metadata={"rows": len(combined), "snapshot": True, "snapshot_date": used_date})


def _fetch_trading_calendar(fetcher: RqFetcher, dataset, cfg, years=None, skip_check=None, incremental_start=None):
    """全市场交易日历: 按 market 循环拉取 get_trading_dates。"""
    if skip_check and skip_check(dataset, None):
        return
    if fetcher.quota.should_stop():
        return

    rq = fetcher.quota.rq
    api_kwargs = dict(cfg.get("api_kwargs", {}))
    start_date = api_kwargs.pop("start_date", cfg.get("start_date", "1990-01-01"))
    end_date = api_kwargs.pop("end_date", cfg.get("end_date", f"{date.today().year}-12-31"))
    markets = cfg.get("markets") or [api_kwargs.pop("market", "cn")]

    parts = []
    empty_markets = []
    for market in markets:
        if fetcher.quota.should_stop():
            return
        try:
            dates = rq.get_trading_dates(start_date, end_date, market=market, **api_kwargs)
        except Exception as e:
            fetcher.quota.check_network_error(e)
            if fetcher.quota.is_quota_error(e):
                if not fetcher.quota.handle_api_quota_error():
                    return
            logger.warning("%s market=%s error: %s", dataset, market, e)
            continue

        if not dates:
            empty_markets.append(market)
            continue

        part = pd.DataFrame({
            "market": market,
            "trading_date": [
                d.strftime("%Y-%m-%d") if hasattr(d, "strftime") else str(d)[:10]
                for d in dates
            ],
        })
        parts.append(part)
        fetcher.quota.record("get_trading_dates", dataset, 1, len(part), int(part.memory_usage(deep=True).sum()))

    if not parts:
        yield FetchResult(df=pd.DataFrame(), year=None, dataset=dataset,
                          metadata={"rows": 0, "empty_snapshot": True})
        return

    combined = pd.concat(parts, ignore_index=True)
    dedup = cfg.get("dedup_keys")
    if dedup and all(k in combined.columns for k in dedup):
        combined = combined.drop_duplicates(subset=dedup, keep="last")
    combined = combined.sort_values(["market", "trading_date"]).reset_index(drop=True)
    if empty_markets:
        logger.warning("%s empty markets: %s", dataset, empty_markets)
    yield FetchResult(df=combined, year=None, dataset=dataset,
                      metadata={"rows": len(combined), "snapshot": True, "filename": "calendar.parquet"})


def _fetch_stock_news_monthly(
    fetcher: RqFetcher,
    dataset,
    cfg,
    years=None,
    skip_check=None,
    incremental_start=None,
):
    """个股新闻舆情：按完整自然月、分股票批次拉取。

    API 的年数据预计约 470 万行。这里仅在内存中聚合一个自然月，并让
    pipeline 将完整月分区原子替换，避免 Mode A 的全年 concat 峰值。当前
    开放月份每次都从月初重拉；已完成月份默认复用，``--force`` 才重拉。
    """

    rq = fetcher.quota.rq
    api_name = str(cfg.get("api", "news.get_stock_news"))
    api_func = fetcher._resolve_api(rq, api_name)
    batch_size = int(cfg.get("batch_size", 100))
    if batch_size <= 0:
        raise ValueError(f"{dataset}: batch_size 必须为正整数")

    today = date.today()
    start_year = int(cfg.get("start_year", 2017))
    end_year = min(int(cfg.get("end_year", today.year)), today.year)
    selected_years = sorted(
        int(year)
        for year in (years if years is not None else range(start_year, end_year + 1))
        if start_year <= int(year) <= end_year
    )
    if not selected_years:
        return

    requested_start = pd.Timestamp(
        incremental_start or cfg.get("start_date") or f"{selected_years[0]}-01-01"
    ).date()
    configured_end = cfg.get("end_date")
    requested_end = min(
        pd.Timestamp(configured_end).date() if configured_end else today,
        today,
    )
    if requested_start > requested_end:
        raise ValueError(
            f"{dataset}: start_date 晚于 end_date: "
            f"{requested_start} > {requested_end}"
        )

    codes = cfg.get("_codes") or fetcher.quota.get_all_codes(
        str(cfg.get("asset_type", "CS"))
    )
    codes = sorted({str(code) for code in codes if str(code).strip()})
    if not codes:
        raise RuntimeError(f"{dataset}: 未取得股票 universe")

    fields = list(cfg.get("fields") or ())
    dedup_keys = list(cfg.get("dedup_keys") or ())
    existing = set(cfg.get("_existing_partition_files") or ())
    force = bool(cfg.get("_force"))
    refresh_open_month = bool(cfg.get("refresh_open_month", True))
    fail_on_empty_partition = bool(cfg.get("fail_on_empty_partition", True))
    required = {
        "secu_code",
        "datetime",
        "news_id",
        "original_time",
        *fields,
    }

    for year in selected_years:
        for month in range(1, 13):
            month_start = date(year, month, 1)
            month_end = date(year, month, monthrange(year, month)[1])
            if month_end < requested_start or month_start > requested_end:
                continue
            query_start = month_start
            query_end = min(month_end, requested_end)
            partition_name = f"{year:04d}-{month:02d}.parquet"
            is_open_month = (year, month) == (today.year, today.month)
            if (
                partition_name in existing
                and not force
                and not (refresh_open_month and is_open_month)
            ):
                continue

            parts: list[pd.DataFrame] = []
            capture_ts = pd.Timestamp.now(tz="UTC")
            for batch in _chunk_list(codes, batch_size):
                if fetcher.quota.should_stop():
                    raise RuntimeError(f"{dataset}: 全部 RiceQuant 账号配额耗尽")
                retries = 0
                while True:
                    try:
                        kwargs = {"fields": fields} if fields else {}
                        frame = api_func(
                            batch,
                            start_date=query_start.isoformat(),
                            end_date=query_end.isoformat(),
                            **kwargs,
                        )
                        break
                    except Exception as exc:
                        fetcher.quota.check_network_error(exc)
                        if (
                            fetcher.quota.is_quota_error(exc)
                            and retries < 4
                            and fetcher.quota.handle_api_quota_error()
                        ):
                            retries += 1
                            rq = fetcher.quota.rq
                            api_func = fetcher._resolve_api(rq, api_name)
                            continue
                        raise RuntimeError(
                            f"{dataset} {year:04d}-{month:02d} "
                            f"batch 拉取失败"
                        ) from exc

                if frame is None or frame.empty:
                    continue
                frame = fetcher.structurer.structure(frame)
                missing = sorted(required - set(frame.columns))
                if missing:
                    raise ValueError(
                        f"{dataset} {year:04d}-{month:02d}: API 缺字段 {missing}"
                    )
                frame["datetime"] = pd.to_datetime(
                    frame["datetime"], errors="raise"
                )
                frame["original_time"] = pd.to_datetime(
                    frame["original_time"], errors="coerce"
                )
                frame["news_id"] = pd.to_numeric(
                    frame["news_id"], errors="raise"
                ).astype("Int64")
                indicator_fields = (
                    "news_emotion_indicator",
                    "company_emotion_indicator",
                )
                for column in indicator_fields:
                    frame[column] = pd.to_numeric(
                        frame[column], errors="coerce"
                    ).astype("Int64")
                weight_fields = (
                    "news_neutral_weight",
                    "news_positive_weight",
                    "news_negative_weight",
                    "company_relevance",
                    "company_neutral_weight",
                    "company_positive_weight",
                    "company_negative_weight",
                )
                for column in weight_fields:
                    frame[column] = pd.to_numeric(
                        frame[column], errors="coerce"
                    ).astype("Float64")
                for column in ("secu_code", "title", "url", "source"):
                    frame[column] = frame[column].astype("string")
                frame["pit_valid"] = (
                    frame["original_time"].isna()
                    | (frame["datetime"] >= frame["original_time"])
                )
                frame["capture_ts"] = capture_ts
                frame["source_api"] = api_name
                frame["query_start"] = query_start.isoformat()
                frame["query_end"] = query_end.isoformat()
                if dedup_keys:
                    frame = frame.drop_duplicates(
                        subset=dedup_keys,
                        keep="last",
                    )
                df_bytes = int(frame.memory_usage(deep=True).sum())
                fetcher.quota.record(
                    api_name,
                    dataset,
                    len(batch),
                    len(frame),
                    df_bytes,
                )
                parts.append(frame)

            if not parts:
                if fail_on_empty_partition:
                    raise RuntimeError(
                        f"{dataset} {partition_name}: 全市场月份返回空结果，"
                        "拒绝把异常响应标记为已完成"
                    )
                yield FetchResult(
                    df=pd.DataFrame(),
                    year=year,
                    dataset=dataset,
                    metadata={
                        "partition_filename": partition_name,
                        "query_start": query_start.isoformat(),
                        "query_end": query_end.isoformat(),
                        "empty_partition": True,
                    },
                )
                continue

            combined = pd.concat(parts, ignore_index=True)
            if dedup_keys:
                combined = combined.drop_duplicates(
                    subset=dedup_keys,
                    keep="last",
                )
                combined = combined.sort_values(dedup_keys).reset_index(drop=True)
            pit_violations = int((~combined["pit_valid"]).sum())
            yield FetchResult(
                df=combined,
                year=year,
                dataset=dataset,
                metadata={
                    "rows": len(combined),
                    "partition_filename": partition_name,
                    "full_partition": True,
                    "query_start": query_start.isoformat(),
                    "query_end": query_end.isoformat(),
                    "universe_size": len(codes),
                    "pit_violation_count": pit_violations,
                },
            )


# ── Custom Handler 注册表 ───────────────────────────────────────────

CUSTOM_HANDLERS = {
    "fetch_industry_change": _fetch_industry_change,
    "fetch_consensus_indicator": _fetch_consensus_indicator,
    "fetch_consensus_momentum": _fetch_consensus_momentum,
    "fetch_consensus_industry_rating": _fetch_consensus_industry_rating,
    "fetch_factor_covariance": _fetch_factor_covariance,
    "fetch_fut_continuous": _fetch_fut_continuous,
    "fetch_etf_components_snapshot": _fetch_etf_components_snapshot,
    "fetch_opt_commission": _fetch_opt_commission,
    "fetch_opt_dominant_month": _fetch_opt_dominant_month,
    "fetch_stock_news_monthly": _fetch_stock_news_monthly,
    "fetch_trading_calendar": _fetch_trading_calendar,
}
