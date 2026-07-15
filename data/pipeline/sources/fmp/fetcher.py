"""FMP 数据拉取引擎 — 4 种 fetch 模式。

模式:
  snapshot      — 全量快照 (us_acs_info: company-screener + delisted-companies)
  exchange_calendar — 交易所休市/早收市事实 (us_exchange_calendar)
  symbol_eod    — 逐标的 EOD 行情 (us_acs_eod: historical-price-eod/full, 窗口分片)
  symbol_mkt_cap — 逐标的市值 (us_acs_mkt_cap: historical-market-capitalization)
"""

from __future__ import annotations

import hashlib
import logging
import re
import time
from collections.abc import Collection, Iterator, Mapping
from dataclasses import dataclass, field
from datetime import UTC, date, datetime
from numbers import Number
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd

logger = logging.getLogger(__name__)

_CACHE_ROOT = Path(__file__).resolve().parents[4] / ".data" / "raw" / "fmp"

EOD_NUMERIC_COLUMNS = ("open", "high", "low", "close", "volume", "change", "changePercent", "vwap")
US_ACS_COMMON_FILTER_VERSION = "2026-07-14.v2"


def request(*args: Any, **kwargs: Any):
    """延迟装载 HTTP client，使离线 classifier/refilter 不依赖远端凭证模块。"""
    from data.pipeline.clients.fmp_client import request as fmp_request

    return fmp_request(*args, **kwargs)


def mask_key(text: str) -> str:
    """延迟装载脱敏器；仅网络 fetch 错误路径会调用。"""
    from data.pipeline.clients.fmp_client import mask_key as fmp_mask_key

    return fmp_mask_key(text)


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
    values = df[column]
    if pd.api.types.is_bool_dtype(values.dtype):
        return values.fillna(False).astype(bool)
    normalized = values.fillna("").astype(str).str.strip().str.lower()
    return normalized.isin({"1", "true", "t", "yes", "y"})


def _normalize_security_name(value: Any) -> str:
    return re.sub(r"[^A-Z0-9]+", "", str(value or "").upper())


def fetch_fmp_etf_reference() -> dict[str, tuple[str, ...]]:
    """读取 FMP ETF/ETN 参考表；symbol 与名称复合匹配可防 ticker 复用误杀。"""
    data = request("etf-list", {}, max_retries=8)
    if not isinstance(data, list):
        raise RuntimeError(f"etf-list 返回非 list: {type(data).__name__}")
    names_by_symbol: dict[str, set[str]] = {}
    for row in data:
        if not isinstance(row, dict):
            continue
        symbol = str(row.get("symbol", "")).strip().upper()
        name = _normalize_security_name(row.get("name") or row.get("companyName"))
        if symbol and name:
            names_by_symbol.setdefault(symbol, set()).add(name)
    if not names_by_symbol:
        raise RuntimeError("etf-list 返回空 symbol 集，拒绝降低普通股过滤口径")
    reference = {symbol: tuple(sorted(names)) for symbol, names in names_by_symbol.items()}
    logger.info("FMP etf-list reference: %d symbols", len(reference))
    return reference


def fetch_fmp_etf_symbols() -> set[str]:
    """兼容只需要 symbol 集的调用；正式普通股分类应使用复合参考表。"""
    return set(fetch_fmp_etf_reference())


def filter_us_acs_common_stocks(
    info: pd.DataFrame,
    *,
    known_non_common_symbols: Collection[str] = (),
    known_non_common_reference: Mapping[str, Collection[str]] | None = None,
) -> tuple[pd.DataFrame, dict[str, Any]]:
    """把 FMP 宽松证券列表收敛为可审计的美股普通股候选集。"""
    if info.empty:
        return info.copy(), {
            "filter_version": US_ACS_COMMON_FILTER_VERSION,
            "input_rows": 0,
            "kept_rows": 0,
            "excluded_rows": 0,
            "exclude_reasons": {},
            "excluded_records": [],
        }

    out = info.copy()
    symbol = _text_col(out, "symbol").str.upper()
    name = _text_col(out, "companyName").str.upper()
    exchange_short = _text_col(out, "exchangeShortName").str.upper()
    exchange = exchange_short.where(exchange_short.ne(""), _text_col(out, "exchange").str.upper())
    normalized_name = name.str.replace(r"[^A-Z0-9]+", "", regex=True)
    reason = pd.Series("", index=out.index, dtype=object)
    reference_symbols = {str(value).strip().upper() for value in known_non_common_symbols if str(value).strip()}
    reference_names = {
        str(key).strip().upper(): {_normalize_security_name(name) for name in names if _normalize_security_name(name)}
        for key, names in (known_non_common_reference or {}).items()
        if str(key).strip()
    }
    composite_reference_match = pd.Series(
        [normalized_name.loc[idx] in reference_names.get(symbol.loc[idx], set()) for idx in out.index],
        index=out.index,
        dtype=bool,
    )

    def mark(mask: pd.Series, label: str) -> None:
        reason.loc[mask.fillna(False) & reason.eq("")] = label

    mark(_bool_col(out, "isEtf"), "isEtf")
    mark(_bool_col(out, "isFund"), "isFund")
    mark(symbol.isin(reference_symbols) | composite_reference_match, "fmp_etf_list")
    mark(symbol.str.contains(r"-(?:P[A-Z0-9]*|PR[A-Z0-9]*|UN|U|WT|WS|W|RT|R)$", regex=True), "symbol_suffix_non_common")
    # NASDAQ 第五字符 W 是权证标记；必须限定为恰好 5 个字母，避免误杀 ACIW/DOW 等普通股。
    mark(exchange.eq("NASDAQ") & symbol.str.fullmatch(r"[A-Z]{4}W"), "nasdaq_fifth_letter_warrant")
    mark(
        name.str.contains(r"^(?:IEX|NASDAQ|NYSE|AMEX|SUPERMONTAGE)\s+TEST\b", regex=True),
        "exchange_test_security",
    )
    mark(name.str.contains(r"\bWARRANTS?\b|\bWTS?\b|\bRIGHTS?\b|\bUNITS?\b", regex=True), "name_unit_warrant_right")
    mark(
        name.str.contains(
            r"\bPREFERRED\s+(?:STOCK|SHARES?|SECURIT(?:Y|IES))\b"
            r"|\bPREFERENCE\s+SHARES?\b"
            r"|\bDEPOSITARY\s+SHARES?\b.*\b(?:PREFERRED|PREFERENCE|PERPETUAL|SERIES)\b"
            r"|\b(?:PREFERRED|PREFERENCE|PERPETUAL|SERIES)\b.*\bDEPOSITARY\s+SHARES?\b",
            regex=True,
        ),
        "name_preferred_security",
    )
    mark(name.str.contains(r"\bETNS?\b|EXCHANGE[- ]TRADED NOTES?", regex=True), "name_exchange_traded_note")
    mark(
        name.str.contains(
            r"\b(?:SENIOR|SUBORDINATED)?\s*NOTES?\b|\bDEBENTURES?\b|\bBONDS?\b"
            r"|\b(?:SR|SUB|JR)\s+(?:NT|NTS|DB|DEB)\b|\b(?:NT|NTS)\s+(?:DUE|DE)\b",
            regex=True,
        ),
        "name_debt",
    )
    mark(name.str.contains(r"\bFUND\b|\bETF\b|EXCHANGE TRADED FUND", regex=True), "name_fund")
    mark(
        name.str.contains(
            r"^(?:DIREXION|PROSHARES|ISHARES|IPATH|ETRACS|VELOCITYSHARES|MICROSECTORS|ELEMENTS)\b",
            regex=True,
        ),
        "name_fund_brand",
    )
    mark(
        symbol.str.endswith(("U", "W", "R"))
        & name.str.contains(r"\b(?:ACQUISITION|ACQUIR|SPAC|BLANK CHECK)\b", regex=True),
        "spac_suffix_unit_warrant_right",
    )
    name_by_symbol = dict(zip(symbol, normalized_name, strict=False))
    root_symbol = symbol.str[:-1]
    root_name = root_symbol.map(name_by_symbol)
    mark(
        symbol.str.endswith(("U", "W", "R")) & root_name.notna() & normalized_name.eq(root_name),
        "same_name_suffix_non_common",
    )

    excluded = reason.ne("")
    filtered = out.loc[~excluded].sort_values("symbol").reset_index(drop=True)
    excluded_records = []
    for idx in out.index[excluded]:
        excluded_records.append(
            {
                "symbol": str(symbol.loc[idx]),
                "companyName": str(out.at[idx, "companyName"]) if "companyName" in out.columns else "",
                "universe_source": (str(out.at[idx, "universe_source"]) if "universe_source" in out.columns else ""),
                "reason": str(reason.loc[idx]),
            }
        )
    excluded_records.sort(key=lambda record: record["symbol"])
    audit = {
        "filter_version": US_ACS_COMMON_FILTER_VERSION,
        "input_rows": int(len(out)),
        "kept_rows": int(len(filtered)),
        "excluded_rows": int(excluded.sum()),
        "reference_symbol_count": len(reference_symbols or reference_names),
        "exclude_reasons": {str(k): int(v) for k, v in reason.loc[excluded].value_counts().sort_index().items()},
        "excluded_records": excluded_records,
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


def _stable_source_rows(df: pd.DataFrame, *, source: str) -> pd.DataFrame:
    """确定性地把 endpoint 内重复 symbol 收敛为一行。"""
    if df is None or df.empty:
        return pd.DataFrame(columns=["symbol"])
    if "symbol" not in df.columns:
        raise ValueError(f"{source} 缺少 symbol 字段")

    out = df.copy()
    out["symbol"] = out["symbol"].fillna("").astype(str).str.strip().str.upper()
    out = out.loc[out["symbol"].ne("")].copy()
    for column in ("ipoDate", "delistedDate"):
        if column in out.columns:
            out[column] = pd.to_datetime(out[column], errors="coerce").dt.normalize()

    value_columns = sorted(column for column in out.columns if column != "symbol")
    out["_completeness"] = out[value_columns].notna().sum(axis=1) if value_columns else 0
    if value_columns:
        signature = out[value_columns].astype("string").fillna("")
        out["_signature"] = signature.agg("\x1f".join, axis=1)
    else:
        out["_signature"] = ""

    if source == "delisted-companies":
        for column in ("delistedDate", "ipoDate"):
            if column not in out.columns:
                out[column] = pd.NaT
        sort_columns = ["symbol", "delistedDate", "ipoDate", "_completeness", "_signature"]
        ascending = [True, False, False, False, True]
    else:
        sort_columns = ["symbol", "_completeness", "_signature"]
        ascending = [True, False, True]

    return (
        out.sort_values(sort_columns, ascending=ascending, na_position="last", kind="mergesort")
        .drop_duplicates("symbol", keep="first")
        .drop(columns=["_completeness", "_signature"])
        .reset_index(drop=True)
    )


def merge_us_acs_info_sources(
    screener: pd.DataFrame,
    delisted: pd.DataFrame,
    *,
    as_of_date: pd.Timestamp | date | str,
) -> pd.DataFrame:
    """按字段合并 FMP screener 与 delisted endpoint，并保留字段来源。

    重叠 symbol 的身份/分类字段以 company-screener 为准；``ipoDate`` 与
    ``delistedDate`` 优先采用 delisted-companies 的非空值。这里记录的日期仅代表
    FMP provider-reported 状态，不等同于交易所正式停牌/退市生效日。
    """
    screener_rows = _stable_source_rows(screener, source="company-screener")
    delisted_rows = _stable_source_rows(delisted, source="delisted-companies")
    as_of = pd.Timestamp(as_of_date).normalize()

    screener_columns = [column for column in screener_rows.columns if column != "symbol"]
    delisted_columns = [column for column in delisted_rows.columns if column != "symbol"]
    value_columns = list(dict.fromkeys([*screener_columns, *delisted_columns]))

    left = screener_rows.rename(columns={column: f"{column}__screener" for column in screener_columns})
    right = delisted_rows.rename(columns={column: f"{column}__delisted" for column in delisted_columns})
    joined = left.merge(right, on="symbol", how="outer", validate="one_to_one", indicator=True)
    joined = joined.sort_values("symbol", kind="mergesort").reset_index(drop=True)
    has_screener = joined["_merge"].isin(("left_only", "both"))
    has_delisted = joined["_merge"].isin(("right_only", "both"))

    result = pd.DataFrame({"symbol": joined["symbol"].astype(str)})
    for column in value_columns:
        screener_column = f"{column}__screener"
        delisted_column = f"{column}__delisted"
        screener_values = (
            joined[screener_column]
            if screener_column in joined.columns
            else pd.Series(pd.NA, index=joined.index, dtype=object)
        )
        delisted_values = (
            joined[delisted_column]
            if delisted_column in joined.columns
            else pd.Series(pd.NA, index=joined.index, dtype=object)
        )
        if column in {"ipoDate", "delistedDate"}:
            result[column] = delisted_values.where(has_delisted & delisted_values.notna(), screener_values)
            result[column] = pd.to_datetime(result[column], errors="coerce").dt.normalize()
        elif column not in screener_columns:
            result[column] = delisted_values
        else:
            result[column] = screener_values.where(has_screener, delisted_values)

    result["universe_source"] = "company-screener+delisted-companies"
    result.loc[has_screener & ~has_delisted, "universe_source"] = "company-screener"
    result.loc[has_delisted & ~has_screener, "universe_source"] = "delisted-companies"

    for column in ("ipoDate", "delistedDate"):
        if column not in result.columns:
            result[column] = pd.NaT
        screener_column = f"{column}__screener"
        delisted_column = f"{column}__delisted"
        screener_values = (
            joined[screener_column]
            if screener_column in joined.columns
            else pd.Series(pd.NA, index=joined.index, dtype=object)
        )
        delisted_values = (
            joined[delisted_column]
            if delisted_column in joined.columns
            else pd.Series(pd.NA, index=joined.index, dtype=object)
        )
        source_values = pd.Series(pd.NA, index=joined.index, dtype="string")
        source_values.loc[has_screener & screener_values.notna()] = "fmp:company-screener"
        source_values.loc[has_delisted & delisted_values.notna()] = "fmp:delisted-companies"
        result[f"{column}_source"] = source_values

    delisted_only = has_delisted & ~has_screener
    if "country" not in result.columns:
        result["country"] = pd.NA
    result.loc[delisted_only & result["country"].isna(), "country"] = "US"
    if "exchangeShortName" not in result.columns:
        result["exchangeShortName"] = pd.NA
    if "exchange" in result.columns:
        missing_short = delisted_only & result["exchangeShortName"].isna()
        result.loc[missing_short, "exchangeShortName"] = result.loc[missing_short, "exchange"]
    for column in ("isEtf", "isFund", "isActivelyTrading"):
        if column not in result.columns:
            result[column] = pd.NA
        result.loc[delisted_only & result[column].isna(), column] = False

    result["as_of_date"] = as_of
    return result.sort_values("symbol", kind="mergesort").reset_index(drop=True)


def _canonical_day_datetime(values: pd.Series, *, column: str) -> pd.Series:
    """把 provider/legacy 日期严格收敛为无时区的日级 datetime64[ns]。"""
    parsed: list[pd.Timestamp | Any] = []
    for index, value in values.items():
        missing = pd.isna(value)
        if isinstance(missing, (bool, np.bool_)) and bool(missing):
            parsed.append(pd.NaT)
            continue
        if isinstance(value, str):
            iso_value = value.strip()
            if not iso_value:
                parsed.append(pd.NaT)
                continue
            try:
                parsed_value = datetime.fromisoformat(
                    f"{iso_value[:-1]}+00:00" if iso_value.endswith("Z") else iso_value
                )
            except ValueError as exc:
                raise ValueError(
                    f"us_acs_info universe freeze {column} 含非 ISO 日期: "
                    f"index={index!r} value={value!r}"
                ) from exc
            day = parsed_value.date()
        elif isinstance(value, Number) and not isinstance(value, (bool, np.bool_)):
            raise ValueError(
                f"us_acs_info universe freeze {column} 含数值日期，"
                f"拒绝猜测 epoch: index={index!r} value={value!r}"
            )
        elif isinstance(value, pd.Timestamp):
            day = value.date()
        elif isinstance(value, datetime):
            day = value.date()
        elif isinstance(value, date):
            day = value
        elif isinstance(value, np.datetime64):
            day = pd.Timestamp(value).date()
        else:
            raise ValueError(
                f"us_acs_info universe freeze {column} 含非日期类型: "
                f"index={index!r} value={value!r} type={type(value).__name__}"
            )
        parsed.append(pd.Timestamp(day))

    try:
        return pd.Series(parsed, index=values.index, dtype="datetime64[ns]")
    except (OverflowError, TypeError, ValueError) as exc:
        raise ValueError(
            f"us_acs_info universe freeze {column} 无法规范化为 datetime64[ns]"
        ) from exc


def restrict_us_acs_info_to_existing_symbols(
    info: pd.DataFrame,
    snapshot_path: Path,
    *,
    current_unfiltered: pd.DataFrame | None = None,
) -> tuple[pd.DataFrame, dict[str, Any]]:
    """刷新 provider 字段时冻结既有候选 symbol 集，禁止静默扩张/收缩。

    当前 classifier 已保留的行优先；classifier 排除但仍属于既有 universe 的
    endpoint 当前行次之；当前 endpoints 完全缺失的既有行最后从旧 snapshot
    原样中继。三类来源只写入审计元数据，不污染 provider raw 字段。
    """
    if not snapshot_path.is_file():
        return info.copy(), {"applied": False, "reason": "existing_snapshot_missing"}

    def normalize(frame: pd.DataFrame, *, label: str) -> pd.DataFrame:
        if "symbol" not in frame.columns:
            raise ValueError(f"us_acs_info universe freeze 需要 {label} 含 symbol")
        normalized = frame.copy()
        normalized["symbol"] = normalized["symbol"].fillna("").astype(str).str.strip().str.upper()
        if normalized["symbol"].eq("").any() or normalized["symbol"].duplicated().any():
            raise ValueError(f"{label} symbol 为空或重复，拒绝 universe freeze")
        return normalized

    existing = normalize(pd.read_parquet(snapshot_path), label="既有 us_acs_info snapshot")
    current_filtered = normalize(info, label="当前 filtered snapshot")
    current_all = normalize(
        info if current_unfiltered is None else current_unfiltered,
        label="当前 unfiltered snapshot",
    )

    old_set = set(existing["symbol"])
    filtered_set = set(current_filtered["symbol"])
    unfiltered_set = set(current_all["symbol"])
    if not old_set:
        raise ValueError("既有 us_acs_info snapshot symbol 集为空，拒绝 universe freeze")
    if not filtered_set.issubset(unfiltered_set):
        inconsistent = sorted(filtered_set - unfiltered_set)
        raise ValueError(
            "当前 filtered snapshot 含 unfiltered snapshot 不存在的 symbol: "
            f"count={len(inconsistent)} symbols={inconsistent}"
        )

    current_filtered_symbols = sorted(old_set & filtered_set)
    current_unfiltered_preserved_symbols = sorted((old_set & unfiltered_set) - filtered_set)
    existing_snapshot_carry_forward_symbols = sorted(old_set - unfiltered_set)
    existing_symbols_sha256 = hashlib.sha256(
        "\n".join(sorted(old_set)).encode("utf-8")
    ).hexdigest()

    filtered_by_symbol = current_filtered.set_index("symbol", drop=False)
    unfiltered_by_symbol = current_all.set_index("symbol", drop=False)
    existing_by_symbol = existing.set_index("symbol", drop=False)
    output_columns = list(
        dict.fromkeys(
            [*current_all.columns, *current_filtered.columns, *existing.columns]
        )
    )
    selected_frames = []
    if current_filtered_symbols:
        selected_frames.append(
            filtered_by_symbol.loc[current_filtered_symbols].reindex(columns=output_columns)
        )
    if current_unfiltered_preserved_symbols:
        selected_frames.append(
            unfiltered_by_symbol.loc[current_unfiltered_preserved_symbols].reindex(
                columns=output_columns
            )
        )
    if existing_snapshot_carry_forward_symbols:
        selected_frames.append(
            existing_by_symbol.loc[existing_snapshot_carry_forward_symbols].reindex(
                columns=output_columns
            )
        )
    restricted = pd.concat(selected_frames, ignore_index=True, sort=False)
    restricted = restricted.sort_values("symbol", kind="mergesort").reset_index(drop=True)
    if set(restricted["symbol"]) != old_set or len(restricted) != len(old_set):
        raise RuntimeError("us_acs_info universe freeze 后 symbol 集不精确")
    for date_field in ("ipoDate", "delistedDate"):
        if date_field in restricted.columns:
            restricted[date_field] = _canonical_day_datetime(
                restricted[date_field],
                column=date_field,
            )

    legacy_provenance_gaps = []
    for symbol in existing_snapshot_carry_forward_symbols:
        row = existing_by_symbol.loc[symbol]
        for date_field in ("ipoDate", "delistedDate"):
            source_field = f"{date_field}_source"
            if date_field not in existing.columns:
                continue
            date_value = row[date_field]
            date_missing = pd.isna(date_value) or (
                isinstance(date_value, str) and not date_value.strip()
            )
            if date_missing:
                continue
            source_value = row[source_field] if source_field in existing.columns else pd.NA
            source_missing = pd.isna(source_value) or (
                isinstance(source_value, str) and not source_value.strip()
            )
            if source_missing:
                legacy_provenance_gaps.append(
                    {
                        "symbol": symbol,
                        "date_field": date_field,
                        "source_field": source_field,
                        "reason": "pre_provenance_snapshot",
                    }
                )
    legacy_provenance_gaps.sort(
        key=lambda item: (item["symbol"], item["date_field"], item["source_field"])
    )

    dropped_new = sorted(filtered_set - old_set)
    return restricted, {
        "applied": True,
        "existing_symbols": len(old_set),
        "existing_symbols_sha256": existing_symbols_sha256,
        "provider_symbols": len(filtered_set),
        "current_filtered_provider_symbols": len(filtered_set),
        "current_unfiltered_provider_symbols": len(unfiltered_set),
        "dropped_new_symbols": len(dropped_new),
        "dropped_new_symbol_sample": dropped_new[:20],
        "dropped_new_symbol_symbols": dropped_new,
        "legacy_provenance_gaps": legacy_provenance_gaps,
        "selection_sources": {
            "current_filtered": {
                "count": len(current_filtered_symbols),
                "symbols": current_filtered_symbols,
            },
            "current_unfiltered_preserved": {
                "count": len(current_unfiltered_preserved_symbols),
                "symbols": current_unfiltered_preserved_symbols,
            },
            "existing_snapshot_carry_forward": {
                "count": len(existing_snapshot_carry_forward_symbols),
                "symbols": existing_snapshot_carry_forward_symbols,
            },
        },
    }


def _nullable_boolean(values: pd.Series, *, column: str) -> pd.Series:
    """严格解析 FMP 三态布尔值，未知非空值直接失败。"""
    truthy = {True, "1", "true", "t", "yes", "y"}
    falsy = {False, "0", "false", "f", "no", "n"}
    parsed: list[Any] = []
    invalid: list[str] = []
    for value in values:
        if pd.isna(value):
            parsed.append(pd.NA)
            continue
        normalized = value.strip().lower() if isinstance(value, str) else value
        if normalized in truthy:
            parsed.append(True)
        elif normalized in falsy:
            parsed.append(False)
        else:
            invalid.append(repr(value))
            parsed.append(pd.NA)
    if invalid:
        raise ValueError(f"FMP calendar {column} 含未知布尔值: {sorted(set(invalid))}")
    return pd.Series(parsed, index=values.index, dtype="boolean")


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
        elif mode == "exchange_calendar":
            yield from self._fetch_exchange_calendar(name, ds_cfg)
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
            exchanges,
            include_etf=include_etf,
            include_fund=include_fund,
            limit=screener_limit,
            sleep=sleep,
        )
        if screener.empty:
            raise RuntimeError("company-screener universe 为空")
        delisted = pd.DataFrame(columns=["symbol"])
        if include_delisted:
            delisted = self._fetch_delisted_universe(
                set(exchanges),
                max_pages=delisted_max_pages,
                page_limit=delisted_page_limit,
                sleep=sleep,
            )
        current_unfiltered = merge_us_acs_info_sources(
            screener,
            delisted,
            as_of_date=pd.Timestamp(date.today()),
        )
        info = current_unfiltered

        if not include_non_common:
            reference = fetch_fmp_etf_reference() if ds_cfg.get("exclude_fmp_etf_list", True) else {}
            info, audit = filter_us_acs_common_stocks(
                info,
                known_non_common_reference=reference,
            )
            logger.info("us_acs_info common filter: %s", audit)

        universe_freeze = {"applied": False, "reason": "disabled"}
        if ds_cfg.get("preserve_existing_symbols", False):
            snapshot_path = self.cache_root / name / str(ds_cfg.get("storage_filename", "snapshot.parquet"))
            info, universe_freeze = restrict_us_acs_info_to_existing_symbols(
                info,
                snapshot_path,
                current_unfiltered=current_unfiltered,
            )
            logger.info("us_acs_info universe freeze: %s", universe_freeze)

        snapshot_meta = {
            "dataset": name,
            "source": "fmp",
            "asOfDate": date.today().isoformat(),
            "rows": int(len(info)),
            "symbols": int(info["symbol"].nunique()),
            "mergeContract": "company-screener identity + delisted date-field priority",
            "providerDateSemantics": "provider-reported; not official exchange/SEC status",
            "filterAudit": audit if not include_non_common else None,
            "universeFreeze": universe_freeze,
        }
        yield FetchResult(
            info,
            year=None,
            dataset=name,
            metadata={
                "snapshot": True,
                "filter_audit": audit if not include_non_common else None,
                "universe_freeze": universe_freeze,
                "sidecars": {"snapshot_meta.json": snapshot_meta},
            },
        )

    # ── exchange_calendar: us_exchange_calendar ───────────

    def _fetch_exchange_calendar(self, name: str, ds_cfg: dict) -> Iterator[FetchResult]:
        exchanges = [str(value).strip().upper() for value in ds_cfg.get("exchanges", ())]
        if not exchanges or len(exchanges) != len(set(exchanges)):
            raise ValueError("exchange_calendar exchanges 必须是非空且不重复的列表")
        date_from = str(ds_cfg.get("start_date", "2005-01-01"))
        date_to = str(ds_cfg.get("end_date") or date.today().isoformat())
        start_ts = pd.Timestamp(date_from).normalize()
        end_ts = pd.Timestamp(date_to).normalize()
        if start_ts > end_ts:
            raise ValueError(f"exchange_calendar 开始日期晚于结束日期: {date_from} > {date_to}")

        holidays_endpoint = str(ds_cfg.get("holidays_endpoint", "holidays-by-exchange"))
        market_hours_endpoint = str(ds_cfg.get("market_hours_endpoint", "exchange-market-hours"))
        sleep = float(ds_cfg.get("sleep", 0.15))
        fetched_at = datetime.now(UTC).isoformat()

        chunks: list[pd.DataFrame] = []
        for index, exchange in enumerate(exchanges):
            payload = request(
                holidays_endpoint,
                {"exchange": exchange, "from": date_from, "to": date_to},
                max_retries=8,
            )
            chunk = self._normalize_exchange_calendar_chunk(
                payload,
                query_exchange=exchange,
                query_from=date_from,
                query_to=date_to,
                fetched_at=fetched_at,
                provenance=f"fmp:stable/{holidays_endpoint}",
            )
            chunks.append(chunk)
            if sleep and index < len(exchanges) - 1:
                time.sleep(sleep)

        market_hours: dict[str, Any] = {}
        for index, exchange in enumerate(exchanges):
            payload = request(
                market_hours_endpoint,
                {"exchange": exchange},
                max_retries=8,
            )
            if not isinstance(payload, (list, dict)):
                raise RuntimeError(f"{market_hours_endpoint} {exchange} 返回非 list/dict: {type(payload).__name__}")
            rows = payload if isinstance(payload, list) else [payload]
            for row in rows:
                if not isinstance(row, dict):
                    raise RuntimeError(f"{market_hours_endpoint} {exchange} 含非对象记录")
                provider_exchange = str(row.get("exchange", exchange)).strip().upper()
                if provider_exchange != exchange:
                    raise ValueError(
                        f"{market_hours_endpoint} exchange 不匹配: query={exchange} provider={provider_exchange}"
                    )
            market_hours[exchange] = payload
            if sleep and index < len(exchanges) - 1:
                time.sleep(sleep)

        calendar = pd.concat(chunks, ignore_index=True, sort=False)
        calendar = calendar.sort_values(["queryExchange", "date"], kind="mergesort")
        if calendar.duplicated(["queryExchange", "date"]).any():
            duplicates = calendar.loc[
                calendar.duplicated(["queryExchange", "date"], keep=False),
                ["queryExchange", "date"],
            ]
            raise ValueError(f"exchange_calendar 跨响应主键重复: {duplicates.head(10).to_dict('records')}")

        manifest = {
            "dataset": name,
            "source": "fmp",
            "holidaysEndpoint": holidays_endpoint,
            "marketHoursEndpoint": market_hours_endpoint,
            "queryFrom": date_from,
            "queryTo": date_to,
            "exchanges": exchanges,
            "rows": int(len(calendar)),
            "rowsByExchange": {exchange: int((calendar["queryExchange"] == exchange).sum()) for exchange in exchanges},
            "providerSchema": list(calendar.columns),
            "fetchedAtUtc": fetched_at,
        }
        market_hours_sidecar = {
            "dataset": name,
            "source": "fmp",
            "endpoint": market_hours_endpoint,
            "queryExchanges": exchanges,
            "fetchedAtUtc": fetched_at,
            "responses": market_hours,
        }
        yield FetchResult(
            calendar.reset_index(drop=True),
            year=None,
            dataset=name,
            metadata={
                "sidecars": {
                    "market_hours.json": market_hours_sidecar,
                    "fetch_manifest.json": manifest,
                }
            },
        )

    @staticmethod
    def _normalize_exchange_calendar_chunk(
        payload: Any,
        *,
        query_exchange: str,
        query_from: str,
        query_to: str,
        fetched_at: str,
        provenance: str,
    ) -> pd.DataFrame:
        if not isinstance(payload, list):
            raise RuntimeError(f"holidays-by-exchange {query_exchange} 返回非 list: {type(payload).__name__}")
        if not payload:
            raise RuntimeError(f"holidays-by-exchange {query_exchange} 返回空列表")
        if any(not isinstance(row, dict) for row in payload):
            raise RuntimeError(f"holidays-by-exchange {query_exchange} 含非对象记录")

        chunk = pd.json_normalize(payload)
        required = {"exchange", "date"}
        missing = sorted(required - set(chunk.columns))
        if missing:
            raise ValueError(f"holidays-by-exchange {query_exchange} 缺字段: {missing}")
        parsed_dates = pd.to_datetime(chunk["date"], errors="coerce").dt.normalize()
        if parsed_dates.isna().any():
            bad = chunk.loc[parsed_dates.isna(), "date"].astype(str).head(10).tolist()
            raise ValueError(f"holidays-by-exchange {query_exchange} 含无效日期: {bad}")
        start_ts = pd.Timestamp(query_from).normalize()
        end_ts = pd.Timestamp(query_to).normalize()
        outside = ~parsed_dates.between(start_ts, end_ts)
        if outside.any():
            raise ValueError(
                f"holidays-by-exchange {query_exchange} 日期越界: "
                f"{parsed_dates.loc[outside].dt.date.astype(str).head(10).tolist()}"
            )
        provider_exchange = chunk["exchange"].fillna("").astype(str).str.strip().str.upper()
        if provider_exchange.ne(query_exchange).any():
            bad = sorted(provider_exchange.loc[provider_exchange.ne(query_exchange)].unique())
            raise ValueError(f"holidays-by-exchange exchange 不匹配: query={query_exchange} provider={bad}")

        chunk["date"] = parsed_dates
        for column in ("isClosed", "isFullyClosed"):
            if column not in chunk.columns:
                chunk[column] = pd.Series(pd.NA, index=chunk.index, dtype="boolean")
            else:
                chunk[column] = _nullable_boolean(chunk[column], column=column)
        if chunk.duplicated(["date"]).any():
            duplicate_dates = (
                chunk.loc[chunk.duplicated(["date"], keep=False), "date"].dt.date.astype(str).unique().tolist()
            )
            raise ValueError(f"holidays-by-exchange {query_exchange} 日期重复: {duplicate_dates[:10]}")

        chunk["queryExchange"] = query_exchange
        chunk["queryFrom"] = query_from
        chunk["queryTo"] = query_to
        chunk["provenance"] = provenance
        chunk["fetchedAtUtc"] = fetched_at
        return chunk

    def _fetch_screener_universe(
        self,
        exchanges: list[str],
        *,
        include_etf: bool,
        include_fund: bool,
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
            data = request("company-screener", params, max_retries=8)
            if not isinstance(data, list):
                raise RuntimeError(f"company-screener 返回非 list: {type(data).__name__}")
            rows.extend(data)
            logger.info("screener %s: %d rows", exchange, len(data))
            if sleep and i < len(exchanges) - 1:
                time.sleep(sleep)
        return pd.json_normalize(rows) if rows else pd.DataFrame()

    def _fetch_delisted_universe(
        self,
        exchanges: set[str],
        *,
        max_pages: int,
        page_limit: int,
        sleep: float,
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
            filtered = page_df[page_df.get("exchange", pd.Series(dtype=object)).isin(exchanges)].copy()
            if not filtered.empty:
                rows.extend(filtered.to_dict("records"))
            if sleep:
                time.sleep(sleep)
        return pd.json_normalize(rows) if rows else pd.DataFrame()

    # ── symbol_eod: us_acs_eod ─────────────────────────────

    def _fetch_symbol_eod(
        self,
        name: str,
        ds_cfg: dict,
        skip_check,
        incremental_start: str | None,
    ) -> Iterator[FetchResult]:
        symbols = self._load_universe()
        window_years = ds_cfg.get("symbol_window_years", 12)
        workers = ds_cfg.get("symbol_workers", 1)
        sleep = ds_cfg.get("sleep", 0.15)
        date_from, date_to = self._resolve_date_range(ds_cfg, incremental_start)

        todo = self._filter_pending(symbols, name, skip_check)
        logger.info("%s: universe=%d todo=%d from=%s to=%s", name, len(symbols), len(todo), date_from, date_to)

        yield from self._iter_symbols(
            todo,
            name,
            workers,
            sleep,
            fetch_fn=lambda sym: self._fetch_one_eod(sym, date_from, date_to, window_years),
        )

    def _fetch_one_eod(self, symbol: str, date_from: str, date_to: str, window_years: int) -> pd.DataFrame:
        frames: list[pd.DataFrame] = []
        for window_start, window_end in _iter_date_windows(date_from, date_to, window_years=window_years):
            data = request(
                "historical-price-eod/full",
                {"symbol": symbol, "from": window_start, "to": window_end},
                max_retries=8,
                timeout=90,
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
        self,
        name: str,
        ds_cfg: dict,
        skip_check,
        incremental_start: str | None,
    ) -> Iterator[FetchResult]:
        symbols = self._load_universe()
        workers = ds_cfg.get("symbol_workers", 1)
        sleep = ds_cfg.get("sleep", 0.15)
        date_from, date_to = self._resolve_date_range(ds_cfg, incremental_start)

        todo = self._filter_pending(symbols, name, skip_check)
        logger.info("%s: universe=%d todo=%d from=%s to=%s", name, len(symbols), len(todo), date_from, date_to)

        yield from self._iter_symbols(
            todo,
            name,
            workers,
            sleep,
            fetch_fn=lambda sym: self._fetch_one_mkt_cap(sym, date_from, date_to),
        )

    def _fetch_one_mkt_cap(self, symbol: str, date_from: str, date_to: str) -> pd.DataFrame:
        resp = request("historical-market-capitalization", {"symbol": symbol, "from": date_from, "to": date_to})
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
        self,
        todo: list[str],
        dataset: str,
        workers: int,
        sleep: float,
        *,
        fetch_fn,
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
                        yield FetchResult(
                            pd.DataFrame(),
                            year=None,
                            dataset=dataset,
                            metadata={"symbol": sym, "error": mask_key(str(e))},
                        )
        else:
            for i, sym in enumerate(todo):
                try:
                    df = fetch_fn(sym)
                    yield FetchResult(df, year=None, dataset=dataset, metadata={"symbol": sym})
                except Exception as e:
                    logger.error("%s: %s", sym, mask_key(str(e)))
                    yield FetchResult(
                        pd.DataFrame(), year=None, dataset=dataset, metadata={"symbol": sym, "error": mask_key(str(e))}
                    )
                if sleep and i < len(todo) - 1:
                    time.sleep(sleep)
