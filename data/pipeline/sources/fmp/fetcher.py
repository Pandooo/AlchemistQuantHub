"""FMP 数据拉取引擎 — 3 种 fetch 模式。

模式:
  snapshot      — 全量快照 (us_acs_info: company-screener + delisted-companies)
  symbol_eod    — 逐标的 EOD 行情 (us_acs_eod: historical-price-eod/full, 窗口分片)
  symbol_mkt_cap — 逐标的市值 (us_acs_mkt_cap: historical-market-capitalization)
"""

from __future__ import annotations

import logging
import re
import time
from dataclasses import dataclass, field
from datetime import date
from pathlib import Path
from typing import Any, Iterator

import pandas as pd

from data.pipeline.clients.fmp_client import mask_key, request

logger = logging.getLogger(__name__)

_CACHE_ROOT = Path(__file__).resolve().parents[4] / ".data" / "raw" / "fmp"

EOD_NUMERIC_COLUMNS = ("open", "high", "low", "close", "volume", "change", "changePercent", "vwap")


@dataclass
class FetchResult:
    df: pd.DataFrame
    year: int | None
    dataset: str
    metadata: dict[str, Any] = field(default_factory=dict)


# ── 工具函数 ──────────────────────────────────────────────────

def _text_col(df: pd.DataFrame, column: str) -> pd.Series:
    if column not in df.columns:
        return pd.Series("", index=df.index, dtype="string")
    return df[column].fillna("").astype(str)


def _bool_col(df: pd.DataFrame, column: str) -> pd.Series:
    if column not in df.columns:
        return pd.Series(False, index=df.index, dtype=bool)
    return df[column].fillna(False).astype(bool)


def filter_us_acs_common_stocks(info: pd.DataFrame) -> tuple[pd.DataFrame, dict[str, Any]]:
    """Filter FMP's loose equity universe down to common-stock-like US listings."""
    if info.empty:
        return info.copy(), {"input_rows": 0, "kept_rows": 0, "excluded_rows": 0, "exclude_reasons": {}}

    out = info.copy()
    symbol = _text_col(out, "symbol").str.upper()
    name = _text_col(out, "companyName").str.upper()
    normalized_name = name.str.replace(r"[^A-Z0-9]+", "", regex=True)
    reason = pd.Series("", index=out.index, dtype=object)

    def mark(mask: pd.Series, label: str) -> None:
        reason.loc[mask.fillna(False) & reason.eq("")] = label

    mark(_bool_col(out, "isEtf"), "isEtf")
    mark(_bool_col(out, "isFund"), "isFund")
    mark(symbol.str.contains(r"-(?:P[A-Z0-9]*|PR[A-Z0-9]*|UN|U|WT|WS|W|RT|R)$", regex=True), "symbol_suffix_non_common")
    mark(name.str.contains(r"\bWARRANTS?\b|\bWTS?\b|\bRIGHTS?\b|\bUNITS?\b", regex=True), "name_unit_warrant_right")
    mark(
        name.str.contains(
            r"\bPREFERRED\s+(?:STOCK|SHARES?|SECURIT(?:Y|IES))\b"
            r"|\bPREFERENCE\s+SHARES?\b"
            r"|\bDEPOSITARY\s+SHARES?\b",
            regex=True,
        ),
        "name_preferred_security",
    )
    mark(
        name.str.contains(r"\b(?:SENIOR|SUBORDINATED)?\s*NOTES?\b|\bDEBENTURES?\b|\bBONDS?\b", regex=True),
        "name_debt",
    )
    mark(name.str.contains(r"\bFUND\b|\bETF\b|EXCHANGE TRADED FUND", regex=True), "name_fund")
    mark(
        symbol.str.endswith(("U", "W", "R"))
        & name.str.contains(r"\b(?:ACQUISITION|ACQUIR|SPAC|BLANK CHECK)\b", regex=True),
        "spac_suffix_unit_warrant_right",
    )
    name_by_symbol = dict(zip(symbol, normalized_name, strict=False))
    root_symbol = symbol.str[:-1]
    root_name = root_symbol.map(name_by_symbol)
    mark(
        symbol.str.endswith(("U", "W", "R", "P")) & root_name.notna() & normalized_name.eq(root_name),
        "same_name_suffix_non_common",
    )

    excluded = reason.ne("")
    filtered = out.loc[~excluded].sort_values("symbol").reset_index(drop=True)
    audit = {
        "input_rows": int(len(out)),
        "kept_rows": int(len(filtered)),
        "excluded_rows": int(excluded.sum()),
        "exclude_reasons": {str(k): int(v) for k, v in reason.loc[excluded].value_counts().sort_index().items()},
    }
    return filtered, audit


def normalize_eod_frame(df: pd.DataFrame) -> pd.DataFrame:
    out = df.copy()
    if "date" in out.columns:
        out["date"] = pd.to_datetime(out["date"]).dt.normalize()
    if "symbol" in out.columns:
        out["symbol"] = out["symbol"].astype(str)
    for column in EOD_NUMERIC_COLUMNS:
        if column in out.columns:
            out[column] = pd.to_numeric(out[column], errors="coerce").astype("float64")
    return out


def _iter_date_windows(start: str, end: str, *, window_years: int) -> list[tuple[str, str]]:
    start_ts = pd.Timestamp(start).normalize()
    end_ts = pd.Timestamp(end).normalize()
    if start_ts > end_ts:
        raise ValueError(f"开始日期晚于结束日期: {start} > {end}")
    windows: list[tuple[str, str]] = []
    cursor = start_ts
    while cursor <= end_ts:
        window_end = min(cursor + pd.DateOffset(years=window_years) - pd.Timedelta(days=1), end_ts)
        windows.append((cursor.date().isoformat(), window_end.date().isoformat()))
        cursor = window_end + pd.Timedelta(days=1)
    return windows


# ── Fetcher ──────────────────────────────────────────────────

class FmpFetcher:
    """FMP 数据拉取引擎。

    用法:
        fetcher = FmpFetcher()
        for result in fetcher.fetch("us_acs_eod", ds_cfg):
            storage.save_by_year(result.df, "us_acs_eod", "date", ["symbol", "date"])
    """

    def __init__(self, cache_root: Path | None = None):
        self.cache_root = cache_root or _CACHE_ROOT

    def fetch(
        self,
        name: str,
        ds_cfg: dict,
        *,
        years: list[int] | None = None,
        skip_check=None,
        incremental_start: str | None = None,
    ) -> Iterator[FetchResult]:
        mode = ds_cfg.get("mode", "snapshot")
        if mode == "snapshot":
            yield from self._fetch_snapshot(name, ds_cfg)
        elif mode == "symbol_eod":
            yield from self._fetch_symbol_eod(name, ds_cfg, skip_check, incremental_start)
        elif mode == "symbol_mkt_cap":
            yield from self._fetch_symbol_mkt_cap(name, ds_cfg, skip_check, incremental_start)
        else:
            raise ValueError(f"未知 mode: {mode}")

    # ── snapshot: us_acs_info ──────────────────────────────

    def _fetch_snapshot(self, name: str, ds_cfg: dict) -> Iterator[FetchResult]:
        exchanges = ds_cfg.get("exchanges", ["NASDAQ", "NYSE", "AMEX"])
        include_etf = ds_cfg.get("include_etf", False)
        include_fund = ds_cfg.get("include_fund", False)
        include_non_common = ds_cfg.get("include_non_common", False)
        include_delisted = ds_cfg.get("include_delisted", True)
        screener_limit = ds_cfg.get("screener_limit", 10000)
        delisted_max_pages = ds_cfg.get("delisted_max_pages", 1000)
        delisted_page_limit = ds_cfg.get("delisted_page_limit", 100)
        sleep = ds_cfg.get("sleep", 0.15)

        screener = self._fetch_screener_universe(
            exchanges, include_etf=include_etf, include_fund=include_fund,
            limit=screener_limit, sleep=sleep,
        )
        if screener.empty:
            raise RuntimeError("company-screener universe 为空")
        screener = screener.drop_duplicates("symbol").copy()
        screener["universe_source"] = "company-screener"
        screener["as_of_date"] = pd.Timestamp(date.today())

        frames = [screener]
        if include_delisted:
            delisted = self._fetch_delisted_universe(
                set(exchanges), max_pages=delisted_max_pages,
                page_limit=delisted_page_limit, sleep=sleep,
            )
            if not delisted.empty:
                delisted = delisted.drop_duplicates("symbol").copy()
                delisted["universe_source"] = "delisted-companies"
                delisted["country"] = "US"
                delisted["exchangeShortName"] = delisted.get("exchange")
                delisted["isEtf"] = False
                delisted["isFund"] = False
                delisted["isActivelyTrading"] = False
                delisted["as_of_date"] = pd.Timestamp(date.today())
                frames.append(delisted)

        info = pd.concat(frames, ignore_index=True, sort=False)
        info["_rank"] = info["universe_source"].map({"company-screener": 0, "delisted-companies": 1}).fillna(9)
        info = info.sort_values(["symbol", "_rank"]).drop_duplicates("symbol", keep="first").drop(columns=["_rank"])
        info = info.sort_values("symbol").reset_index(drop=True)

        if not include_non_common:
            info, audit = filter_us_acs_common_stocks(info)
            logger.info("us_acs_info common filter: %s", audit)

        yield FetchResult(info, year=None, dataset=name, metadata={"snapshot": True, "filter_audit": audit if not include_non_common else None})

    def _fetch_screener_universe(
        self, exchanges: list[str], *, include_etf: bool, include_fund: bool,
        limit: int, sleep: float,
    ) -> pd.DataFrame:
        rows: list[dict[str, Any]] = []
        for i, exchange in enumerate(exchanges):
            params: dict[str, Any] = {"exchange": exchange, "country": "US", "limit": limit}
            if not include_etf:
                params["isEtf"] = "false"
            if not include_fund:
                params["isFund"] = "false"
            data = request("company-screener", params, max_retries=8)
            if not isinstance(data, list):
                raise RuntimeError(f"company-screener 返回非 list: {type(data).__name__}")
            rows.extend(data)
            logger.info("screener %s: %d rows", exchange, len(data))
            if sleep and i < len(exchanges) - 1:
                time.sleep(sleep)
        return pd.json_normalize(rows) if rows else pd.DataFrame()

    def _fetch_delisted_universe(
        self, exchanges: set[str], *, max_pages: int, page_limit: int, sleep: float,
    ) -> pd.DataFrame:
        rows: list[dict[str, Any]] = []
        for page in range(max_pages):
            data = request("delisted-companies", {"page": page, "limit": page_limit}, max_retries=8)
            if not isinstance(data, list):
                raise RuntimeError(f"delisted-companies 返回非 list: {type(data).__name__}")
            if not data:
                break
            page_df = pd.json_normalize(data)
            if "delistedDate" in page_df.columns:
                page_df["delistedDate"] = pd.to_datetime(page_df["delistedDate"], errors="coerce")
            filtered = page_df[
                page_df.get("exchange", pd.Series(dtype=object)).isin(exchanges)
            ].copy()
            if not filtered.empty:
                rows.extend(filtered.to_dict("records"))
            if sleep:
                time.sleep(sleep)
        return pd.json_normalize(rows) if rows else pd.DataFrame()

    # ── symbol_eod: us_acs_eod ─────────────────────────────

    def _fetch_symbol_eod(
        self, name: str, ds_cfg: dict, skip_check, incremental_start: str | None,
    ) -> Iterator[FetchResult]:
        symbols = self._load_universe()
        window_years = ds_cfg.get("symbol_window_years", 12)
        workers = ds_cfg.get("symbol_workers", 1)
        sleep = ds_cfg.get("sleep", 0.15)
        date_from, date_to = self._resolve_date_range(ds_cfg, incremental_start)

        todo = self._filter_pending(symbols, name, skip_check)
        logger.info("%s: universe=%d todo=%d from=%s to=%s", name, len(symbols), len(todo), date_from, date_to)

        yield from self._iter_symbols(
            todo, name, workers, sleep,
            fetch_fn=lambda sym: self._fetch_one_eod(sym, date_from, date_to, window_years),
        )

    def _fetch_one_eod(self, symbol: str, date_from: str, date_to: str, window_years: int) -> pd.DataFrame:
        frames: list[pd.DataFrame] = []
        for window_start, window_end in _iter_date_windows(date_from, date_to, window_years=window_years):
            data = request(
                "historical-price-eod/full",
                {"symbol": symbol, "from": window_start, "to": window_end},
                max_retries=8, timeout=90,
            )
            if isinstance(data, str):
                raise RuntimeError(f"{symbol} historical-price-eod/full 返回 CSV 文本")
            rows = data if isinstance(data, list) else [data]
            if not rows:
                continue
            if len(rows) >= 5000:
                raise RuntimeError(
                    f"{symbol} {window_start}..{window_end} 返回 {len(rows)} 行, "
                    "疑似触发 FMP 单次上限; 请调小 symbol_window_years"
                )
            chunk = pd.json_normalize(rows)
            if "symbol" not in chunk.columns:
                chunk["symbol"] = symbol
            frames.append(chunk)

        if not frames:
            return pd.DataFrame()
        df = pd.concat(frames, ignore_index=True, sort=False)
        if "symbol" not in df.columns:
            df["symbol"] = symbol
        df = normalize_eod_frame(df)
        df = df.drop_duplicates(subset=["symbol", "date"], keep="last")
        return df.sort_values(["symbol", "date"]).reset_index(drop=True)

    # ── symbol_mkt_cap: us_acs_mkt_cap ─────────────────────

    def _fetch_symbol_mkt_cap(
        self, name: str, ds_cfg: dict, skip_check, incremental_start: str | None,
    ) -> Iterator[FetchResult]:
        symbols = self._load_universe()
        workers = ds_cfg.get("symbol_workers", 1)
        sleep = ds_cfg.get("sleep", 0.15)
        date_from, date_to = self._resolve_date_range(ds_cfg, incremental_start)

        todo = self._filter_pending(symbols, name, skip_check)
        logger.info("%s: universe=%d todo=%d from=%s to=%s", name, len(symbols), len(todo), date_from, date_to)

        yield from self._iter_symbols(
            todo, name, workers, sleep,
            fetch_fn=lambda sym: self._fetch_one_mkt_cap(sym, date_from, date_to),
        )

    def _fetch_one_mkt_cap(self, symbol: str, date_from: str, date_to: str) -> pd.DataFrame:
        resp = request("historical-market-capitalization",
                       {"symbol": symbol, "from": date_from, "to": date_to})
        rows = resp if isinstance(resp, list) else []
        if not rows:
            return pd.DataFrame()
        df = pd.DataFrame(rows)
        if "date" in df.columns:
            df["date"] = pd.to_datetime(df["date"], errors="coerce")
            df = df.dropna(subset=["date"])
        if "symbol" not in df.columns:
            df["symbol"] = symbol
        return df

    # ── 共用工具 ───────────────────────────────────────────

    def _load_universe(self) -> list[str]:
        info_path = self.cache_root / "us_acs_info" / "snapshot.parquet"
        if not info_path.exists():
            raise RuntimeError(f"universe 文件不存在: {info_path}，请先运行 us_acs_info")
        df = pd.read_parquet(info_path)
        return sorted(df["symbol"].dropna().str.upper().unique().tolist())

    def _resolve_date_range(self, ds_cfg: dict, incremental_start: str | None) -> tuple[str, str]:
        date_to = ds_cfg.get("end_date") or date.today().isoformat()
        if incremental_start:
            date_from = incremental_start
        else:
            date_from = ds_cfg.get("start_date") or f"{ds_cfg.get('start_year', 2005)}-01-01"
        return date_from, date_to

    def _filter_pending(self, symbols: list[str], dataset: str, skip_check) -> list[str]:
        if skip_check is None:
            return symbols
        return [s for s in symbols if not skip_check(dataset, s)]

    def _iter_symbols(
        self, todo: list[str], dataset: str, workers: int, sleep: float, *, fetch_fn,
    ) -> Iterator[FetchResult]:
        if not todo:
            return
        if workers > 1:
            from concurrent.futures import ThreadPoolExecutor, as_completed
            with ThreadPoolExecutor(max_workers=workers) as pool:
                futures = {pool.submit(fetch_fn, sym): sym for sym in todo}
                for future in as_completed(futures):
                    sym = futures[future]
                    try:
                        df = future.result()
                        yield FetchResult(df, year=None, dataset=dataset, metadata={"symbol": sym})
                    except Exception as e:
                        logger.error("%s: %s", sym, mask_key(str(e)))
                        yield FetchResult(pd.DataFrame(), year=None, dataset=dataset,
                                          metadata={"symbol": sym, "error": mask_key(str(e))})
        else:
            for i, sym in enumerate(todo):
                try:
                    df = fetch_fn(sym)
                    yield FetchResult(df, year=None, dataset=dataset, metadata={"symbol": sym})
                except Exception as e:
                    logger.error("%s: %s", sym, mask_key(str(e)))
                    yield FetchResult(pd.DataFrame(), year=None, dataset=dataset,
                                      metadata={"symbol": sym, "error": mask_key(str(e))})
                if sleep and i < len(todo) - 1:
                    time.sleep(sleep)
