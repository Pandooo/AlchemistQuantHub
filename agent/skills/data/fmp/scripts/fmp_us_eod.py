"""FMP 美股基础信息与日度行情 raw 管线。

默认口径:
- source: fmp
- info dataset: us_acs_info
- EOD dataset: us_acs_eod
- universe: NASDAQ/NYSE/AMEX, country=US, 非 ETF/Fund, 排除明显非普通股候选,
  包含 inactive + delisted
- 路由: 区间交易日数 > 250*15 时按 symbol 拉历史; 否则按 date 拉 eod-bulk
"""

from __future__ import annotations

import argparse
import io
import json
import os
import re
import shutil
import sys
import time
from concurrent.futures import FIRST_COMPLETED, ThreadPoolExecutor, wait
from datetime import date
from pathlib import Path
from typing import Any

import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parents[5]))
from data.pipeline.clients.fmp_client import mask_key, request  # noqa: E402
from data.pipeline.sources.fmp.fetcher import (  # noqa: E402
    fetch_fmp_etf_reference,
    filter_us_acs_common_stocks,
    merge_us_acs_info_sources,
)

DEFAULT_EXCHANGES = ("NASDAQ", "NYSE", "AMEX")
INFO_DATASET = "us_acs_info"
EOD_DATASET = "us_acs_eod"
EOD_NUMERIC_COLUMNS = ("open", "high", "low", "close", "volume", "change", "changePercent", "vwap")
NOMINAL_EOD_DATASET = "us_acs_eod_non_split_adjusted"
NOMINAL_EOD_NUMERIC_COLUMNS = ("adjOpen", "adjHigh", "adjLow", "adjClose", "volume")
PRICE_CONTRACTS: dict[str, dict[str, Any]] = {
    "adjusted": {
        "dataset": EOD_DATASET,
        "endpoint": "historical-price-eod/full",
        "numeric_columns": EOD_NUMERIC_COLUMNS,
    },
    "nominal": {
        "dataset": NOMINAL_EOD_DATASET,
        "endpoint": "historical-price-eod/non-split-adjusted",
        "numeric_columns": NOMINAL_EOD_NUMERIC_COLUMNS,
    },
}


def parse_csv(value: str) -> list[str]:
    return [item.strip() for item in value.split(",") if item.strip()]


def atomic_write_json(path: Path, payload: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + f".{os.getpid()}.tmp")
    tmp.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    tmp.replace(path)


def load_json(path: Path, default: dict[str, Any]) -> dict[str, Any]:
    if not path.exists():
        return default
    return json.loads(path.read_text(encoding="utf-8"))


def safe_symbol_filename(symbol: str) -> str:
    return re.sub(r"[^A-Za-z0-9._-]+", "_", symbol)


def normalize_dates(df: pd.DataFrame, column: str = "date") -> pd.DataFrame:
    out = df.copy()
    out[column] = pd.to_datetime(out[column]).dt.normalize()
    return out


def normalize_eod_frame(
    df: pd.DataFrame,
    *,
    numeric_columns: tuple[str, ...] = EOD_NUMERIC_COLUMNS,
) -> pd.DataFrame:
    out = normalize_dates(df, "date")
    if "symbol" in out.columns:
        out["symbol"] = out["symbol"].astype(str)
    for column in numeric_columns:
        if column in out.columns:
            out[column] = pd.to_numeric(out[column], errors="coerce").astype("float64")
    return out


def fetch_screener_universe(
    exchanges: list[str],
    *,
    include_etf: bool,
    include_fund: bool,
    active_only: bool,
    limit: int,
    sleep: float,
) -> pd.DataFrame:
    rows: list[dict[str, Any]] = []
    for i, exchange in enumerate(exchanges):
        params: dict[str, Any] = {"exchange": exchange, "country": "US", "limit": limit}
        if not include_etf:
            params["isEtf"] = "false"
        if not include_fund:
            params["isFund"] = "false"
        if active_only:
            params["isActivelyTrading"] = "true"
        data = request("company-screener", params, max_retries=8)
        if not isinstance(data, list):
            raise RuntimeError(f"company-screener 返回非 list: {type(data).__name__}")
        rows.extend(data)
        print(f"[fmp-us-eod] screener {exchange}: {len(data)} rows", file=sys.stderr)
        if len(data) >= limit:
            print(f"[fmp-us-eod] WARN {exchange} 命中 limit={limit}, universe 可能被截断", file=sys.stderr)
        if sleep and i < len(exchanges) - 1:
            time.sleep(sleep)
    return pd.json_normalize(rows) if rows else pd.DataFrame()


def fetch_delisted_universe(
    exchanges: set[str],
    *,
    start: str,
    max_pages: int,
    page_limit: int,
    sleep: float,
) -> pd.DataFrame:
    start_ts = pd.Timestamp(start)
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
            & page_df.get("delistedDate", pd.Series(dtype="datetime64[ns]")).ge(start_ts)
        ].copy()
        if not filtered.empty:
            rows.extend(filtered.to_dict("records"))

        min_delisted = page_df["delistedDate"].min() if "delistedDate" in page_df.columns else pd.NaT
        print(
            f"[fmp-us-eod] delisted page={page}: rows={len(data)} matched={len(filtered)} "
            f"min_delisted={min_delisted.date() if pd.notna(min_delisted) else 'NA'}",
            file=sys.stderr,
        )
        if pd.notna(min_delisted) and min_delisted < start_ts:
            break
        if sleep:
            time.sleep(sleep)
    return pd.json_normalize(rows) if rows else pd.DataFrame()


def build_info(
    raw_root: Path,
    *,
    start: str,
    exchanges: list[str],
    include_etf: bool,
    include_fund: bool,
    active_only: bool,
    include_delisted: bool,
    screener_limit: int,
    delisted_max_pages: int,
    delisted_page_limit: int,
    sleep: float,
    include_non_common: bool,
) -> pd.DataFrame:
    screener = fetch_screener_universe(
        exchanges,
        include_etf=include_etf,
        include_fund=include_fund,
        active_only=active_only,
        limit=screener_limit,
        sleep=sleep,
    )
    if screener.empty:
        raise RuntimeError("company-screener universe 为空")
    delisted = pd.DataFrame(columns=["symbol"])
    if include_delisted:
        delisted = fetch_delisted_universe(
            set(exchanges),
            start=start,
            max_pages=delisted_max_pages,
            page_limit=delisted_page_limit,
            sleep=sleep,
        )
    info = merge_us_acs_info_sources(
        screener,
        delisted,
        as_of_date=pd.Timestamp(date.today()),
    )
    candidate_rows = int(len(info))
    common_filter: dict[str, Any] | None = None
    if not include_non_common:
        info, common_filter = filter_us_acs_common_stocks(
            info,
            known_non_common_reference=fetch_fmp_etf_reference(),
        )
        print(
            f"[fmp-us-eod] us_acs common filter: {common_filter['kept_rows']}/{common_filter['input_rows']} kept, "
            f"excluded={common_filter['excluded_rows']}"
        )

    out_dir = raw_root / INFO_DATASET
    out_dir.mkdir(parents=True, exist_ok=True)
    info.to_parquet(out_dir / "snapshot.parquet", index=False, compression="snappy")
    atomic_write_json(
        out_dir / "snapshot_meta.json",
        {
            "dataset": INFO_DATASET,
            "source": "fmp",
            "created_at": pd.Timestamp.utcnow().isoformat(),
            "exchanges": exchanges,
            "include_etf": include_etf,
            "include_fund": include_fund,
            "active_only": active_only,
            "include_delisted": include_delisted,
            "include_non_common": include_non_common,
            "candidate_rows": candidate_rows,
            "common_stock_filter": common_filter,
            "rows": int(len(info)),
            "symbols": int(info["symbol"].nunique()),
        },
    )
    print(f"[fmp-us-eod] info -> {out_dir / 'snapshot.parquet'} ({len(info)} rows)")
    return info


def load_or_build_info(args: argparse.Namespace, raw_root: Path) -> pd.DataFrame:
    info_path = raw_root / INFO_DATASET / "snapshot.parquet"
    if info_path.exists() and not args.refresh_info:
        info = pd.read_parquet(info_path)
        if not args.include_non_common:
            filtered, audit = filter_us_acs_common_stocks(
                info,
                known_non_common_reference=fetch_fmp_etf_reference(),
            )
            if audit["excluded_rows"]:
                print(
                    f"[fmp-us-eod] info loaded {info_path} ({len(info)} rows), "
                    f"common filter kept {audit['kept_rows']} rows"
                )
                return filtered
        print(f"[fmp-us-eod] info loaded {info_path} ({len(info)} rows)")
        return info
    return build_info(
        raw_root,
        start=args.start,
        exchanges=parse_csv(args.exchanges),
        include_etf=args.include_etf,
        include_fund=args.include_fund,
        active_only=args.active_only,
        include_delisted=not args.no_delisted,
        screener_limit=args.screener_limit,
        delisted_max_pages=args.delisted_max_pages,
        delisted_page_limit=args.delisted_page_limit,
        sleep=args.sleep,
        include_non_common=args.include_non_common,
    )


def get_trading_dates(start: str, end: str, ref_symbol: str) -> list[str]:
    data = request("historical-price-eod/light", {"symbol": ref_symbol, "from": start, "to": end}, max_retries=8)
    if not isinstance(data, list):
        raise RuntimeError(f"historical-price-eod/light 返回非 list: {type(data).__name__}")
    dates = sorted({str(row["date"]) for row in data if row.get("date")})
    if not dates:
        raise RuntimeError(f"{ref_symbol} 在 {start}..{end} 无交易日")
    return dates


def choose_mode(requested: str, trading_dates: list[str], threshold_years: int) -> str:
    if requested != "auto":
        return requested
    return "symbol" if len(trading_dates) > threshold_years * 250 else "date"


def iter_date_windows(start: str, end: str, *, window_years: int) -> list[tuple[str, str]]:
    if window_years <= 0:
        raise ValueError("window_years 必须为正数")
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


def fetch_symbol_history(
    symbol: str,
    start: str,
    end: str,
    *,
    window_years: int,
    endpoint: str = "historical-price-eod/full",
    numeric_columns: tuple[str, ...] = EOD_NUMERIC_COLUMNS,
) -> pd.DataFrame:
    frames: list[pd.DataFrame] = []
    for window_start, window_end in iter_date_windows(start, end, window_years=window_years):
        data = request(
            endpoint,
            {"symbol": symbol, "from": window_start, "to": window_end},
            max_retries=8,
            timeout=90,
        )
        if isinstance(data, str):
            raise RuntimeError(f"{symbol} {endpoint} 返回 CSV 文本")
        rows = data if isinstance(data, list) else [data]
        if not rows:
            continue
        if len(rows) >= 5000:
            raise RuntimeError(
                f"{symbol} {window_start}..{window_end} 返回 {len(rows)} 行, "
                "疑似触发 FMP 单次上限; 请调小 --symbol-window-years"
            )
        chunk = pd.json_normalize(rows)
        if "symbol" not in chunk.columns:
            chunk["symbol"] = symbol
        if "date" not in chunk.columns:
            raise RuntimeError(f"{symbol} 缺少 date 列: {list(chunk.columns)}")
        frames.append(chunk)

    if not frames:
        return pd.DataFrame()
    df = pd.concat(frames, ignore_index=True, sort=False)
    if "symbol" not in df.columns:
        df["symbol"] = symbol
    if "date" not in df.columns:
        raise RuntimeError(f"{symbol} 缺少 date 列: {list(df.columns)}")
    df = normalize_eod_frame(df, numeric_columns=numeric_columns)
    df = df.drop_duplicates(subset=["symbol", "date"], keep="last")
    return df.sort_values(["symbol", "date"]).reset_index(drop=True)


def pull_one_symbol_cache(
    *,
    symbol: str,
    cache_path: Path,
    start: str,
    end: str,
    symbol_window_years: int,
    endpoint: str = "historical-price-eod/full",
    numeric_columns: tuple[str, ...] = EOD_NUMERIC_COLUMNS,
    incremental_overlap_days: int = 10,
) -> tuple[str, int, str | None]:
    existing = pd.DataFrame()
    fetch_start = pd.Timestamp(start).normalize()
    end_ts = pd.Timestamp(end).normalize()
    cache_meta_path = cache_path.with_suffix(".meta.json")
    cache_meta = load_json(cache_meta_path, {})
    if cache_path.exists():
        existing = normalize_eod_frame(
            pd.read_parquet(cache_path),
            numeric_columns=numeric_columns,
        )
        if not existing.empty:
            cached_min = existing["date"].min()
            cached_max = existing["date"].max()
            coverage_start = pd.to_datetime(
                cache_meta.get("requested_start"),
                errors="coerce",
            )
            has_start_coverage = (
                pd.notna(coverage_start) and coverage_start <= fetch_start
            ) or cached_min <= fetch_start + pd.Timedelta(days=7)
            if has_start_coverage and cached_max >= end_ts:
                return "completed", int(len(existing)), None
            if has_start_coverage:
                fetch_start = max(
                    fetch_start,
                    cached_max - pd.Timedelta(days=max(0, incremental_overlap_days)),
                )

    fetched = fetch_symbol_history(
        symbol,
        fetch_start.date().isoformat(),
        end,
        window_years=symbol_window_years,
        endpoint=endpoint,
        numeric_columns=numeric_columns,
    )
    if fetched.empty and existing.empty:
        atomic_write_json(
            cache_meta_path,
            {
                "symbol": symbol,
                "requested_start": start,
                "requested_end": end,
                "endpoint": endpoint,
                "rows": 0,
                "updated_at": pd.Timestamp.utcnow().isoformat(),
            },
        )
        return "empty", 0, None
    frames = [frame for frame in (existing, fetched) if not frame.empty]
    df = pd.concat(frames, ignore_index=True, sort=False)
    df = normalize_eod_frame(df, numeric_columns=numeric_columns)
    df = df.drop_duplicates(subset=["symbol", "date"], keep="last")
    df = df.sort_values(["symbol", "date"]).reset_index(drop=True)
    tmp = cache_path.with_suffix(cache_path.suffix + f".{os.getpid()}.tmp")
    df.to_parquet(tmp, index=False, compression="snappy")
    tmp.replace(cache_path)
    prior_start = cache_meta.get("requested_start")
    atomic_write_json(
        cache_meta_path,
        {
            "symbol": symbol,
            "requested_start": min(
                [value for value in (prior_start, start) if value],
                default=start,
            ),
            "requested_end": max(
                [value for value in (cache_meta.get("requested_end"), end) if value],
                default=end,
            ),
            "endpoint": endpoint,
            "rows": int(len(df)),
            "date_min": df["date"].min().date().isoformat(),
            "date_max": df["date"].max().date().isoformat(),
            "updated_at": pd.Timestamp.utcnow().isoformat(),
        },
    )
    return "completed", int(len(df)), None


def state_path_for(output_dir: Path, start: str, end: str) -> Path:
    safe_start = start.replace("-", "")
    safe_end = end.replace("-", "")
    return output_dir / f"_state_symbol_{safe_start}_{safe_end}.json"


def pull_by_symbol(
    info: pd.DataFrame,
    output_dir: Path,
    *,
    start: str,
    end: str,
    sleep: float,
    symbols_limit: int | None,
    resume: bool,
    force_symbols: bool,
    symbol_window_years: int,
    symbol_workers: int,
    dataset: str = EOD_DATASET,
    endpoint: str = "historical-price-eod/full",
    numeric_columns: tuple[str, ...] = EOD_NUMERIC_COLUMNS,
    incremental_overlap_days: int = 10,
) -> dict[str, Any]:
    if "symbol" not in info.columns:
        raise RuntimeError("info 缺少 symbol 列")
    symbols = [str(s) for s in info["symbol"].dropna().drop_duplicates().sort_values()]
    if symbols_limit is not None:
        symbols = symbols[:symbols_limit]

    cache_dir = output_dir / "_symbol_cache"
    cache_dir.mkdir(parents=True, exist_ok=True)
    state_path = state_path_for(output_dir, start, end)
    state = load_json(
        state_path,
        {
            "dataset": dataset,
            "mode": "symbol",
            "start": start,
            "end": end,
            "completed": [],
            "empty": [],
            "errors": {},
        },
    )
    if (
        state.get("fetch_strategy") != "symbol_windowed_incremental_v2"
        or int(state.get("symbol_window_years") or 0) != symbol_window_years
        or state.get("dataset") != dataset
        or state.get("endpoint") != endpoint
        or tuple(state.get("numeric_columns") or ()) != tuple(numeric_columns)
    ):
        state["migrated_from"] = {
            "fetch_strategy": state.get("fetch_strategy", "single_request"),
            "symbol_window_years": state.get("symbol_window_years"),
            "completed": len(state.get("completed", [])),
            "empty": len(state.get("empty", [])),
            "errors": len(state.get("errors", {})),
            "migrated_at": pd.Timestamp.utcnow().isoformat(),
        }
        state["completed"] = []
        state["empty"] = []
        state["errors"] = {}
    state["fetch_strategy"] = "symbol_windowed_incremental_v2"
    state["dataset"] = dataset
    state["endpoint"] = endpoint
    state["numeric_columns"] = list(numeric_columns)
    state["symbol_window_years"] = symbol_window_years
    state["incremental_overlap_days"] = incremental_overlap_days
    state["symbol_workers_last"] = symbol_workers
    state["start"] = start
    state["end"] = end
    symbol_set = set(symbols)
    raw_completed = set(state.get("completed", []))
    raw_empty = set(state.get("empty", []))
    raw_errors = dict(state.get("errors", {}))
    completed = raw_completed & symbol_set
    empty = raw_empty & symbol_set
    state["completed"] = sorted(completed)
    state["empty"] = sorted(empty)
    state["errors"] = {symbol: raw_errors[symbol] for symbol in sorted(raw_errors) if symbol in symbol_set}
    state["universe_symbols"] = len(symbols)
    state["pruned_from_state"] = {
        "completed": int(len(raw_completed) - len(completed)),
        "empty": int(len(raw_empty) - len(empty)),
        "errors": int(len(raw_errors) - len(state["errors"])),
    }

    pending: list[tuple[int, str, Path]] = []
    for i, symbol in enumerate(symbols, start=1):
        cache_path = cache_dir / f"{safe_symbol_filename(symbol)}.parquet"
        if resume and not force_symbols and (symbol in completed or symbol in empty):
            if i % 200 == 0:
                print(f"[fmp-us-eod] skip/resume {i}/{len(symbols)} {symbol}")
            continue
        pending.append((i, symbol, cache_path))

    if not pending:
        state["updated_at"] = pd.Timestamp.utcnow().isoformat()
        atomic_write_json(state_path, state)
        return state

    workers = max(1, int(symbol_workers))
    def handle_symbol_result(i: int, symbol: str, future: Any) -> None:
        try:
            status, rows, _ = future.result()
            if status == "empty":
                empty.add(symbol)
                completed.discard(symbol)
                state["empty"] = sorted(empty)
                state["completed"] = sorted(completed)
                print(f"[fmp-us-eod] {i}/{len(symbols)} {symbol}: empty")
            else:
                completed.add(symbol)
                empty.discard(symbol)
                state["completed"] = sorted(completed)
                state["empty"] = sorted(empty)
                print(f"[fmp-us-eod] {i}/{len(symbols)} {symbol}: {rows} rows")
            state.setdefault("errors", {}).pop(symbol, None)
        except Exception as exc:  # noqa: BLE001 - continue long pull and record symbol-level errors
            state.setdefault("errors", {})[symbol] = mask_key(str(exc))
            print(f"[fmp-us-eod] ERROR {i}/{len(symbols)} {symbol}: {mask_key(str(exc))}", file=sys.stderr)
        state["updated_at"] = pd.Timestamp.utcnow().isoformat()
        atomic_write_json(state_path, state)

    pending_iter = iter(pending)

    with ThreadPoolExecutor(max_workers=workers) as executor:
        futures: dict[Any, tuple[int, str]] = {}

        def submit_next() -> bool:
            try:
                i, symbol, cache_path = next(pending_iter)
            except StopIteration:
                return False
            future = executor.submit(
                pull_one_symbol_cache,
                symbol=symbol,
                cache_path=cache_path,
                start=start,
                end=end,
                symbol_window_years=symbol_window_years,
                endpoint=endpoint,
                numeric_columns=numeric_columns,
                incremental_overlap_days=incremental_overlap_days,
            )
            futures[future] = (i, symbol)
            if sleep and i < len(symbols):
                time.sleep(sleep)
            return True

        for _ in range(min(workers, len(pending))):
            submit_next()

        while futures:
            done, _ = wait(futures, return_when=FIRST_COMPLETED)
            for future in done:
                i, symbol = futures.pop(future)
                handle_symbol_result(i, symbol, future)
                submit_next()

    return state


def fetch_eod_bulk(date_value: str) -> pd.DataFrame:
    body = request("eod-bulk", {"date": date_value}, max_retries=8, timeout=90)
    if not isinstance(body, str):
        raise RuntimeError(f"eod-bulk {date_value} 返回非 CSV 文本: {type(body).__name__}")
    df = pd.read_csv(io.StringIO(body))
    if "symbol" not in df.columns or "date" not in df.columns:
        raise RuntimeError(f"eod-bulk {date_value} 缺少 symbol/date 列: {list(df.columns)}")
    return normalize_eod_frame(df)


def write_year_partition_parts(
    df: pd.DataFrame,
    parts_dir: Path,
    *,
    part_prefix: str,
    numeric_columns: tuple[str, ...] = EOD_NUMERIC_COLUMNS,
) -> int:
    if df.empty:
        return 0
    df = normalize_eod_frame(df, numeric_columns=numeric_columns)
    written = 0
    for year, chunk in df.groupby(df["date"].dt.year):
        year_dir = parts_dir / str(int(year))
        year_dir.mkdir(parents=True, exist_ok=True)
        part_path = year_dir / f"{part_prefix}.parquet"
        chunk.sort_values(["symbol", "date"]).to_parquet(part_path, index=False, compression="snappy")
        written += len(chunk)
    return written


def pull_by_date(
    info: pd.DataFrame,
    output_dir: Path,
    *,
    trading_dates: list[str],
    sleep: float,
    symbols_limit: int | None,
) -> None:
    symbols = set(str(s) for s in info["symbol"].dropna().drop_duplicates())
    if symbols_limit is not None:
        symbols = set(sorted(symbols)[:symbols_limit])
    parts_dir = output_dir / "_year_parts_date"
    if parts_dir.exists():
        shutil.rmtree(parts_dir)
    for i, date_value in enumerate(trading_dates, start=1):
        bulk = fetch_eod_bulk(date_value)
        filtered = bulk[bulk["symbol"].isin(symbols)].copy()
        write_year_partition_parts(filtered, parts_dir, part_prefix=f"date_{date_value}")
        print(f"[fmp-us-eod] date {i}/{len(trading_dates)} {date_value}: {len(filtered)} rows")
        if sleep and i < len(trading_dates):
            time.sleep(sleep)


def stitch_symbol_cache(
    output_dir: Path,
    *,
    start: str,
    end: str,
    allowed_symbols: set[str] | None = None,
    dataset: str = EOD_DATASET,
    numeric_columns: tuple[str, ...] = EOD_NUMERIC_COLUMNS,
    batch_symbols: int = 200,
) -> dict[str, Any]:
    cache_dir = output_dir / "_symbol_cache"
    if not cache_dir.exists():
        raise RuntimeError(f"symbol cache 不存在: {cache_dir}")
    parts_dir = output_dir / "_year_parts_symbol"
    if parts_dir.exists():
        shutil.rmtree(parts_dir)
    parts_dir.mkdir(parents=True, exist_ok=True)

    if batch_symbols <= 0:
        raise ValueError("batch_symbols 必须为正整数")
    cache_files = sorted(cache_dir.glob("*.parquet"))
    staged: dict[int, list[pd.DataFrame]] = {}

    def flush(batch_id: int) -> None:
        for year, frames in staged.items():
            if not frames:
                continue
            year_dir = parts_dir / str(year)
            year_dir.mkdir(parents=True, exist_ok=True)
            chunk = pd.concat(frames, ignore_index=True, sort=False)
            chunk = normalize_eod_frame(chunk, numeric_columns=numeric_columns)
            chunk = chunk.drop_duplicates(["symbol", "date"], keep="last")
            chunk = chunk.sort_values(["symbol", "date"], kind="mergesort")
            chunk.to_parquet(
                year_dir / f"batch_{batch_id:06d}.parquet",
                index=False,
                compression="snappy",
            )
        staged.clear()

    for i, path in enumerate(cache_files, start=1):
        df = pd.read_parquet(path)
        if df.empty:
            continue
        if allowed_symbols is not None:
            df = df[df["symbol"].astype(str).isin(allowed_symbols)].copy()
            if df.empty:
                continue
        df = normalize_eod_frame(df, numeric_columns=numeric_columns)
        for year, chunk in df.groupby(df["date"].dt.year):
            staged.setdefault(int(year), []).append(chunk)
        if i % batch_symbols == 0:
            flush(i // batch_symbols)
        if i % 200 == 0:
            print(f"[fmp-us-eod] staged {i}/{len(cache_files)} symbol files")
    flush((len(cache_files) + batch_symbols - 1) // batch_symbols)
    summary = finalize_year_partitions(
        output_dir,
        parts_dir,
        start=start,
        end=end,
        dataset=dataset,
        numeric_columns=numeric_columns,
    )
    summary["stitch_symbol_filter"] = {
        "allowed_symbols": int(len(allowed_symbols)) if allowed_symbols is not None else None,
    }
    atomic_write_json(output_dir / "run_summary.json", summary)
    return summary


def finalize_year_partitions(
    output_dir: Path,
    parts_dir: Path,
    *,
    start: str,
    end: str,
    merge_existing: bool = False,
    dataset: str = EOD_DATASET,
    numeric_columns: tuple[str, ...] = EOD_NUMERIC_COLUMNS,
) -> dict[str, Any]:
    prior_summary = load_json(output_dir / "run_summary.json", {})
    year_stats: dict[str, dict[str, Any]] = (
        dict(prior_summary.get("years", {})) if merge_existing else {}
    )
    for year_dir in sorted(parts_dir.iterdir()):
        if not year_dir.is_dir():
            continue
        part_files = sorted(year_dir.glob("*.parquet"))
        if not part_files:
            continue
        out = output_dir / f"{year_dir.name}.parquet"
        chunks = [pd.read_parquet(path) for path in part_files]
        if merge_existing and out.exists():
            chunks.insert(0, pd.read_parquet(out))
        df = pd.concat(chunks, ignore_index=True, sort=False)
        df = normalize_eod_frame(df, numeric_columns=numeric_columns)
        df = df.drop_duplicates(subset=["symbol", "date"], keep="last")
        df = df.sort_values(["symbol", "date"]).reset_index(drop=True)
        tmp = out.with_suffix(out.suffix + f".{os.getpid()}.tmp")
        df.to_parquet(tmp, index=False, compression="snappy")
        tmp.replace(out)
        year_stats[year_dir.name] = {
            "rows": int(len(df)),
            "symbols": int(df["symbol"].nunique()),
            "date_min": str(df["date"].min().date()) if len(df) else None,
            "date_max": str(df["date"].max().date()) if len(df) else None,
            "file": str(out),
        }
        print(f"[fmp-us-eod] year {year_dir.name}: {len(df)} rows -> {out}")
    shutil.rmtree(parts_dir)
    prior_start = prior_summary.get("start") if merge_existing else None
    prior_end = prior_summary.get("end") if merge_existing else None
    summary_start = min(
        [value for value in (prior_start, start) if value],
        default=start,
    )
    summary_end = max(
        [value for value in (prior_end, end) if value],
        default=end,
    )
    summary = {
        "dataset": dataset,
        "source": "fmp",
        "start": summary_start,
        "end": summary_end,
        "generated_at": pd.Timestamp.utcnow().isoformat(),
        "merge_existing": bool(merge_existing),
        "years": year_stats,
        "rows": int(sum(item["rows"] for item in year_stats.values())),
    }
    atomic_write_json(output_dir / "run_summary.json", summary)
    return summary


def main() -> int:
    parser = argparse.ArgumentParser(description="FMP us_acs_info/us_acs_eod raw 管线")
    parser.add_argument("--from", dest="start", default="2005-01-01", help="开始日期 YYYY-MM-DD")
    parser.add_argument("--to", dest="end", default=date.today().isoformat(), help="结束日期 YYYY-MM-DD")
    parser.add_argument("--raw-root", default=".data/raw/fmp", help="FMP raw source 根目录")
    parser.add_argument("--exchanges", default=",".join(DEFAULT_EXCHANGES))
    parser.add_argument("--mode", choices=["auto", "symbol", "date"], default="auto")
    parser.add_argument(
        "--price-basis",
        choices=sorted(PRICE_CONTRACTS),
        default="adjusted",
        help="adjusted=FMP full 复权行情; nominal=non-split-adjusted 原始价量",
    )
    parser.add_argument("--threshold-years", type=int, default=15)
    parser.add_argument("--include-etf", action="store_true")
    parser.add_argument("--include-fund", action="store_true")
    parser.add_argument("--include-non-common", action="store_true", help="保留 ETF/Fund/单位/权证/优先股/债券/基金等非普通股候选")
    parser.add_argument("--active-only", action="store_true", help="只保留 active 标的; 默认包含 inactive")
    parser.add_argument("--no-delisted", action="store_true", help="不补 delisted-companies")
    parser.add_argument("--refresh-info", action="store_true")
    parser.add_argument("--info-only", action="store_true")
    parser.add_argument("--eod-only", action="store_true")
    parser.add_argument("--stitch-only", action="store_true")
    parser.add_argument("--no-stitch", action="store_true")
    parser.add_argument("--screener-limit", type=int, default=10000)
    parser.add_argument("--delisted-max-pages", type=int, default=1000)
    parser.add_argument("--delisted-page-limit", type=int, default=100)
    parser.add_argument("--ref-symbol", default="AAPL")
    parser.add_argument("--symbols-limit", type=int, default=None, help="调试: 只处理前 N 个 symbol")
    parser.add_argument("--symbol-window-years", type=int, default=12, help="symbol 路由内部日期窗口年数, 避免 FMP 单次 5000 行上限")
    parser.add_argument("--symbol-workers", type=int, default=1, help="symbol 路由并发 worker 数; 默认 1")
    parser.add_argument("--incremental-overlap-days", type=int, default=10, help="symbol 缓存日更时回看并覆盖的自然日数")
    parser.add_argument("--sleep", type=float, default=0.15)
    parser.add_argument("--no-resume", action="store_true")
    parser.add_argument("--force-symbols", action="store_true")
    args = parser.parse_args()

    raw_root = Path(args.raw_root)
    price_contract = PRICE_CONTRACTS[args.price_basis]
    eod_dataset = str(price_contract["dataset"])
    eod_endpoint = str(price_contract["endpoint"])
    eod_numeric_columns = tuple(price_contract["numeric_columns"])
    output_dir = raw_root / eod_dataset
    output_dir.mkdir(parents=True, exist_ok=True)

    if args.stitch_only:
        info = load_or_build_info(args, raw_root)
        allowed_symbols = set(str(s) for s in info["symbol"].dropna().drop_duplicates())
        summary = stitch_symbol_cache(
            output_dir,
            start=args.start,
            end=args.end,
            allowed_symbols=allowed_symbols,
            dataset=eod_dataset,
            numeric_columns=eod_numeric_columns,
        )
        print(json.dumps(summary, ensure_ascii=False, indent=2))
        return 0

    info = load_or_build_info(args, raw_root)
    allowed_symbols = set(str(s) for s in info["symbol"].dropna().drop_duplicates())
    if args.info_only:
        return 0
    if not args.eod_only and args.info_only:
        return 0

    trading_dates = get_trading_dates(args.start, args.end, args.ref_symbol)
    selected_mode = choose_mode(args.mode, trading_dates, args.threshold_years)
    if args.price_basis == "nominal" and selected_mode == "date":
        raise RuntimeError("nominal 口径没有可用的按日批量端点，请使用 --mode symbol 或 --mode auto 的长历史路由")
    print(
        f"[fmp-us-eod] route mode={selected_mode} trading_dates={len(trading_dates)} "
        f"threshold={args.threshold_years * 250} symbols={info['symbol'].nunique()}"
    )

    if selected_mode == "symbol":
        state = pull_by_symbol(
            info,
            output_dir,
            start=args.start,
            end=args.end,
            sleep=args.sleep,
            symbols_limit=args.symbols_limit,
            resume=not args.no_resume,
            force_symbols=args.force_symbols,
            symbol_window_years=args.symbol_window_years,
            symbol_workers=args.symbol_workers,
            dataset=eod_dataset,
            endpoint=eod_endpoint,
            numeric_columns=eod_numeric_columns,
            incremental_overlap_days=args.incremental_overlap_days,
        )
        if not args.no_stitch and not state.get("errors"):
            summary = stitch_symbol_cache(
                output_dir,
                start=args.start,
                end=args.end,
                allowed_symbols=allowed_symbols,
                dataset=eod_dataset,
                numeric_columns=eod_numeric_columns,
            )
            print(json.dumps(summary, ensure_ascii=False, indent=2))
        elif state.get("errors"):
            print(f"[fmp-us-eod] 有 {len(state['errors'])} 个 symbol 错误; 修复/重跑后再 stitch", file=sys.stderr)
    else:
        pull_by_date(info, output_dir, trading_dates=trading_dates, sleep=args.sleep, symbols_limit=args.symbols_limit)
        if not args.no_stitch:
            summary = finalize_year_partitions(
                output_dir,
                output_dir / "_year_parts_date",
                start=args.start,
                end=args.end,
                merge_existing=True,
                dataset=eod_dataset,
                numeric_columns=eod_numeric_columns,
            )
            print(json.dumps(summary, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except RuntimeError as exc:
        print(mask_key(str(exc)), file=sys.stderr)
        raise SystemExit(1) from exc
