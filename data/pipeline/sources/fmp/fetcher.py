"""FMP 数据拉取引擎 — 9 种 fetch 模式。

模式:
  snapshot      — 全量快照 (us_acs_info: company-screener + delisted-companies)
  asset_list_snapshot — 资产目录快照 (global_index_info: index-list)
  reference_snapshot — 历史参考事件快照 (global_symbol_change_event)
  sec_lifecycle — SEC 原文驱动的 PIT 生命周期事件 (us_acs_lifecycle_event)
  exchange_calendar — 交易所休市/早收市事实 (us_exchange_calendar)
  symbol_eod    — 逐标的 EOD 行情 (us_acs_eod: historical-price-eod/full, 窗口分片)
  symbol_mkt_cap — 逐标的市值 (us_acs_mkt_cap: historical-market-capitalization)
  symbol_event  — 逐标的稀疏事件（兼容旧数据集）
  calendar_event — 全市场日期窗事件（splits-calendar / dividends-calendar）
"""

from __future__ import annotations

import hashlib
import http.client
import io
import json
import logging
import os
import posixpath
import re
import threading
import time
import urllib.error
import urllib.request
from collections.abc import Collection, Iterator, Mapping
from dataclasses import dataclass, field
from datetime import UTC, date, datetime
from html.parser import HTMLParser
from numbers import Number
from pathlib import Path
from typing import Any
from urllib.parse import parse_qs, unquote, urljoin, urlparse

import numpy as np
import pandas as pd

logger = logging.getLogger(__name__)

_CACHE_ROOT = Path(__file__).resolve().parents[4] / ".data" / "raw" / "fmp"

EOD_NUMERIC_COLUMNS = ("open", "high", "low", "close", "volume", "change", "changePercent", "vwap")
US_ACS_COMMON_FILTER_VERSION = "2026-08-31.v3"
_SEC_ACCESSION_RE = re.compile(r"(?<!\d)(\d{10})-?(\d{2})-?(\d{6})(?!\d)")
_SEC_DISCOVERY_NAME_RE = re.compile(
    r"\b(?:WARRANTS?|RIGHTS?|UNITS?|PREFERRED|PREFERENCE|NOTES?|BONDS?|"
    r"DEBENTURES?|ETF|ETN)\b",
    re.IGNORECASE,
)
_SEC_REQUEST_LOCK = threading.Lock()
_SEC_NEXT_REQUEST_AT = 0.0
_DEFAULT_DOCUMENT_URL_RESOLVER_VERSION = "sec-filing-index-primary-v2"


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


def _symbol_set_sha256(symbols: Collection[str]) -> str:
    payload = "\n".join(sorted({str(symbol).strip().upper() for symbol in symbols if str(symbol).strip()}))
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()


def _json_sha256(payload: object) -> str:
    encoded = json.dumps(
        payload,
        ensure_ascii=False,
        sort_keys=True,
        separators=(",", ":"),
        default=str,
    ).encode("utf-8")
    return hashlib.sha256(encoded).hexdigest()


def _is_sec_https_url(value: str) -> bool:
    parsed = urlparse(value)
    host = (parsed.hostname or "").lower()
    return parsed.scheme == "https" and (host == "sec.gov" or host.endswith(".sec.gov"))


def _canonical_sec_primary_url(value: str) -> str:
    """把 SEC 官方 ix wrapper 收敛为同 host 的 exact Archive 文档 URL。"""
    source_url = str(value).strip()
    parsed = urlparse(source_url)
    if parsed.path != "/ix":
        return source_url
    if (
        not _is_sec_https_url(source_url)
        or parsed.username is not None
        or parsed.password is not None
        or parsed.port not in {None, 443}
        or parsed.params
    ):
        raise RuntimeError(f"SEC ix wrapper URL 非法: {value!r}")
    try:
        query = parse_qs(
            parsed.query,
            keep_blank_values=True,
            strict_parsing=True,
        )
    except ValueError:
        raise RuntimeError(f"SEC ix wrapper query 非法: {value!r}") from None
    if set(query) != {"doc"} or len(query["doc"]) != 1 or not query["doc"][0]:
        raise RuntimeError(f"SEC ix wrapper 缺唯一 exact doc 参数: {value!r}")
    doc_value = query["doc"][0]
    parsed_doc = urlparse(doc_value)
    if (
        parsed_doc.scheme
        or parsed_doc.netloc
        or parsed_doc.params
        or parsed_doc.query
        or parsed_doc.fragment
        or not parsed_doc.path.startswith("/")
        or unquote(parsed_doc.path) != parsed_doc.path
    ):
        raise RuntimeError(f"SEC ix wrapper doc 参数越权: {value!r}")
    canonical = urljoin(
        f"{parsed.scheme}://{parsed.netloc}/",
        parsed_doc.path,
    )
    # 复用 direct Archive 的完整 accession/path 安全门；页面 fragment 不进入文档身份。
    _sec_archive_document_identity(canonical)
    return canonical


def _sec_archive_document_identity(value: str) -> tuple[str, str, str, str]:
    """严格拆解 SEC Archive accession 根及其安全相对文档路径。"""
    parsed = urlparse(str(value).strip())
    if (
        not _is_sec_https_url(str(value).strip())
        or parsed.username is not None
        or parsed.password is not None
        or parsed.port not in {None, 443}
        or parsed.query
        or parsed.fragment
        or unquote(parsed.path) != parsed.path
    ):
        raise RuntimeError(f"SEC Archive URL 非法: {value!r}")
    parts = parsed.path.split("/")
    if len(parts) < 7 or parts[:4] != ["", "Archives", "edgar", "data"]:
        raise RuntimeError(f"SEC Archive URL 路径结构非法: {parsed.path!r}")
    archive_cik, compact_accession = parts[4:6]
    relative_parts = parts[6:]
    if (
        not re.fullmatch(r"\d{1,10}", archive_cik)
        or int(archive_cik) <= 0
        or not re.fullmatch(r"\d{18}", compact_accession)
        or not relative_parts
        or any(
            not part or part in {".", ".."} or "\\" in part or any(ord(char) < 0x20 for char in part)
            for part in relative_parts
        )
    ):
        raise RuntimeError(f"SEC Archive accession 内路径非法: {parsed.path!r}")
    return (
        str(parsed.hostname or "").lower(),
        archive_cik,
        compact_accession,
        "/".join(relative_parts),
    )


def _assert_same_sec_archive_root(source_url: str, final_url: str) -> None:
    """拒绝 SEC redirect 离开原 host 或 accession 根。"""
    source_host, source_cik, source_accession, _ = _sec_archive_document_identity(source_url)
    final_host, final_cik, final_accession, _ = _sec_archive_document_identity(final_url)
    if (final_host, final_cik, final_accession) != (
        source_host,
        source_cik,
        source_accession,
    ):
        raise RuntimeError(f"SEC redirect 跨 host/archive CIK/accession 根: {source_url!r} -> {final_url!r}")


def _normalized_html_text(parts: Collection[str]) -> str:
    return " ".join(" ".join(str(value).split()) for value in parts if str(value).strip()).strip()


class _SecFilingIndexHtmlParser(HTMLParser):
    """只提取 SEC filing index 的可见文本与 document table 行。"""

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.visible_text_parts: list[str] = []
        self.rows: list[list[dict[str, Any]]] = []
        self.errors: list[str] = []
        self._row: list[dict[str, Any]] | None = None
        self._cell: dict[str, Any] | None = None
        self._anchor: dict[str, Any] | None = None

    def handle_starttag(
        self,
        tag: str,
        attrs: list[tuple[str, str | None]],
    ) -> None:
        normalized_tag = tag.lower()
        attr_map = {str(key).lower(): value for key, value in attrs}
        if normalized_tag == "tr":
            if self._row is not None:
                self.errors.append("nested_tr")
            self._row = []
            self._cell = None
            self._anchor = None
        elif normalized_tag == "td" and self._row is not None:
            if self._cell is not None:
                self.errors.append("nested_td")
            self._cell = {"textParts": [], "anchors": []}
            self._anchor = None
        elif normalized_tag == "a" and self._cell is not None:
            if self._anchor is not None:
                self.errors.append("nested_anchor")
            self._anchor = {
                "href": str(attr_map.get("href") or "").strip(),
                "textParts": [],
            }

    def handle_endtag(self, tag: str) -> None:
        normalized_tag = tag.lower()
        if normalized_tag == "a" and self._anchor is not None:
            if self._cell is None:
                self.errors.append("anchor_without_cell")
            else:
                self._cell["anchors"].append(
                    {
                        "href": self._anchor["href"],
                        "text": _normalized_html_text(self._anchor["textParts"]),
                    }
                )
            self._anchor = None
        elif normalized_tag == "td" and self._cell is not None:
            if self._anchor is not None:
                self.errors.append("unclosed_anchor")
                self._anchor = None
            if self._row is None:
                self.errors.append("cell_without_row")
            else:
                self._row.append(
                    {
                        "text": _normalized_html_text(self._cell["textParts"]),
                        "anchors": list(self._cell["anchors"]),
                    }
                )
            self._cell = None
        elif normalized_tag == "tr" and self._row is not None:
            if self._cell is not None:
                self.errors.append("unclosed_cell")
                self._cell = None
            self.rows.append(self._row)
            self._row = None
            self._anchor = None

    def handle_data(self, data: str) -> None:
        if data.strip():
            self.visible_text_parts.append(data)
        if self._cell is not None:
            self._cell["textParts"].append(data)
        if self._anchor is not None:
            self._anchor["textParts"].append(data)


def _normalize_sec_cik(value: Any) -> str:
    text = str(value or "").strip()
    if not re.fullmatch(r"\d{1,10}", text):
        raise RuntimeError(f"SEC filing index resolver CIK 非法: {value!r}")
    numeric = int(text)
    if numeric <= 0:
        raise RuntimeError(f"SEC filing index resolver CIK 非法: {value!r}")
    return f"{numeric:010d}"


def _single_index_value(
    values: Collection[str],
    *,
    expected: str,
    label: str,
) -> str:
    normalized = {str(value).strip() for value in values if str(value).strip()}
    if normalized != {expected}:
        raise RuntimeError(
            f"SEC filing index {label} 不唯一或不匹配: expected={expected!r} actual={sorted(normalized)!r}"
        )
    return expected


def _resolve_sec_primary_document_from_index(
    filing: Mapping[str, Any],
    provider_index_url: str,
    index_bytes: bytes,
) -> dict[str, Any]:
    """从同 accession 的 SEC filing index 严格解析唯一 Seq=1 主文档。"""
    if not isinstance(index_bytes, bytes) or not index_bytes:
        raise RuntimeError("SEC filing index resolver 收到空 index bytes")
    accession_match = next(
        (
            match
            for value in (
                filing.get("accessionNumber"),
                filing.get("accession_number"),
                filing.get("finalLink"),
                filing.get("link"),
            )
            if (match := _SEC_ACCESSION_RE.search(str(value or ""))) is not None
        ),
        None,
    )
    if accession_match is None:
        raise RuntimeError("SEC filing index resolver provider row 缺合法 accession")
    accession = "-".join(accession_match.groups())
    compact_accession = accession.replace("-", "")
    official_cik = _normalize_sec_cik(filing.get("cik"))
    cik_path = str(int(official_cik))
    expected_form = str(filing.get("formType") or "").strip().upper()
    if not expected_form:
        raise RuntimeError("SEC filing index resolver provider row 缺 formType")
    filing_date = pd.to_datetime(filing.get("filingDate"), errors="coerce")
    if pd.isna(filing_date):
        raise RuntimeError("SEC filing index resolver provider row 缺合法 filingDate")
    expected_filing_date = pd.Timestamp(filing_date).normalize().date().isoformat()

    index_url = str(provider_index_url).strip()
    parsed_index = urlparse(index_url)
    if (
        not _is_sec_https_url(index_url)
        or parsed_index.username is not None
        or parsed_index.password is not None
        or parsed_index.port not in {None, 443}
        or parsed_index.query
        or parsed_index.fragment
    ):
        raise RuntimeError(f"SEC filing index URL 非法: {index_url!r}")
    expected_directory = f"/Archives/edgar/data/{cik_path}/{compact_accession}"
    if posixpath.dirname(parsed_index.path) != expected_directory:
        raise RuntimeError(f"SEC filing index URL CIK/accession 目录不匹配: {parsed_index.path!r}")
    allowed_index_names = {
        f"{accession}-index.htm",
        f"{accession}-index.html",
    }
    if posixpath.basename(parsed_index.path) not in allowed_index_names:
        raise RuntimeError(f"SEC filing index URL basename 非 exact accession index: {parsed_index.path!r}")

    parser = _SecFilingIndexHtmlParser()
    try:
        parser.feed(index_bytes.decode("utf-8", errors="strict"))
        parser.close()
    except (UnicodeDecodeError, ValueError) as exc:
        raise RuntimeError(f"SEC filing index HTML 不可严格解析: {type(exc).__name__}") from None
    if parser.errors:
        raise RuntimeError(f"SEC filing index HTML 结构错误: {sorted(set(parser.errors))}")
    visible_text = _normalized_html_text(parser.visible_text_parts)
    official_accessions = {"-".join(match) for match in _SEC_ACCESSION_RE.findall(visible_text)}
    official_ciks = {
        f"{int(value):010d}" for value in re.findall(r"\bCIK\s*:\s*(\d{1,10})\b", visible_text) if int(value) > 0
    }
    official_forms = {
        value.strip().upper()
        for value in re.findall(
            r"\bForm\s+([A-Za-z0-9-]+(?:/A)?)\b",
            visible_text,
        )
    }
    official_filing_dates = set(re.findall(r"\bFiling\s+Date\s+(\d{4}-\d{2}-\d{2})\b", visible_text))
    _single_index_value(
        official_accessions,
        expected=accession,
        label="accession",
    )
    _single_index_value(official_ciks, expected=official_cik, label="CIK")
    _single_index_value(official_forms, expected=expected_form, label="form")
    _single_index_value(
        official_filing_dates,
        expected=expected_filing_date,
        label="filingDate",
    )

    seq_one_rows = [row for row in parser.rows if row and str(row[0].get("text") or "").strip() == "1"]
    if len(seq_one_rows) != 1:
        raise RuntimeError(f"SEC filing index Seq=1 行不唯一: count={len(seq_one_rows)}")
    row = seq_one_rows[0]
    if len(row) < 4:
        raise RuntimeError("SEC filing index Seq=1 行列数不足")
    official_type = str(row[3].get("text") or "").strip().upper()
    if official_type != expected_form:
        raise RuntimeError(
            f"SEC filing index Seq=1 Type 与 provider form 不匹配: {official_type!r} != {expected_form!r}"
        )
    anchors = list(row[2].get("anchors") or [])
    if len(anchors) != 1:
        raise RuntimeError(f"SEC filing index Seq=1 document href 不唯一: count={len(anchors)}")
    href = str(anchors[0].get("href") or "").strip()
    document_name = str(anchors[0].get("text") or "").strip()
    if not href or not document_name or "/" in document_name:
        raise RuntimeError("SEC filing index Seq=1 document/href 非法")

    parsed_href = urlparse(href)
    if parsed_href.path == "/ix":
        try:
            query = parse_qs(
                parsed_href.query,
                keep_blank_values=True,
                strict_parsing=True,
            )
        except ValueError:
            raise RuntimeError("SEC filing index /ix href query 非法") from None
        if set(query) != {"doc"} or len(query["doc"]) != 1 or not query["doc"][0]:
            raise RuntimeError("SEC filing index /ix href 缺唯一 exact doc 参数")
        doc_value = query["doc"][0]
        parsed_doc = urlparse(doc_value)
        if parsed_doc.scheme or parsed_doc.netloc or parsed_doc.query or parsed_doc.fragment:
            raise RuntimeError("SEC filing index /ix doc 参数越权")
        resolved_url = urljoin(index_url, doc_value)
    else:
        resolved_url = urljoin(index_url, href)

    parsed_resolved = urlparse(resolved_url)
    if (
        not _is_sec_https_url(resolved_url)
        or parsed_resolved.hostname != parsed_index.hostname
        or parsed_resolved.username is not None
        or parsed_resolved.password is not None
        or parsed_resolved.port not in {None, 443}
        or parsed_resolved.query
        or parsed_resolved.fragment
        or unquote(parsed_resolved.path) != parsed_resolved.path
    ):
        raise RuntimeError(f"SEC resolved primary URL 非法: {resolved_url!r}")
    if posixpath.dirname(parsed_resolved.path) != expected_directory:
        raise RuntimeError(f"SEC resolved primary URL 跨 CIK/accession 目录: {parsed_resolved.path!r}")
    if posixpath.basename(parsed_resolved.path) != document_name:
        raise RuntimeError(
            "SEC resolved primary basename 与 index document 不一致: "
            f"{posixpath.basename(parsed_resolved.path)!r} != {document_name!r}"
        )

    return {
        "officialCik": official_cik,
        "archiveCik": cik_path,
        "officialAccession": accession,
        "officialFilingDate": expected_filing_date,
        "seq": 1,
        "type": official_type,
        "documentName": document_name,
        "resolvedPrimaryUrl": resolved_url,
    }


def _audit_direct_sec_document(
    filing: Mapping[str, Any],
    final_link: str,
) -> dict[str, Any]:
    """验证 FMP direct finalLink 的 accession-scoped SEC 身份，不发 resolver 请求。"""
    accession = next(
        (
            "-".join(match.groups())
            for value in (
                filing.get("accessionNumber"),
                filing.get("accession_number"),
                filing.get("finalLink"),
                filing.get("link"),
            )
            if (match := _SEC_ACCESSION_RE.search(str(value or ""))) is not None
        ),
        None,
    )
    if accession is None:
        raise RuntimeError("SEC direct finalLink provider row 缺合法 accession")
    official_cik = _normalize_sec_cik(filing.get("cik"))
    filing_date = pd.to_datetime(filing.get("filingDate"), errors="coerce")
    if pd.isna(filing_date):
        raise RuntimeError("SEC direct finalLink provider row 缺合法 filingDate")
    official_filing_date = pd.Timestamp(filing_date).normalize().date().isoformat()
    official_form = str(filing.get("formType") or "").strip().upper()
    if not official_form:
        raise RuntimeError("SEC direct finalLink provider row 缺 formType")
    canonical_link = _canonical_sec_primary_url(final_link)
    _, archive_cik, archive_accession, relative_document_path = _sec_archive_document_identity(
        canonical_link
    )
    if archive_accession != accession.replace("-", ""):
        raise RuntimeError(
            f"SEC direct finalLink accession 目录不匹配: {archive_accession!r} != {accession.replace('-', '')!r}"
        )
    document_name = posixpath.basename(relative_document_path)
    return {
        "officialCik": official_cik,
        "archiveCik": archive_cik,
        "officialAccession": accession,
        "officialFilingDate": official_filing_date,
        "seq": None,
        "type": official_form,
        "documentName": document_name,
        "resolvedPrimaryUrl": canonical_link,
    }


def fetch_sec_submission_bytes(
    url: str,
    *,
    user_agent_env: str = "SEC_USER_AGENT",
    max_retries: int = 6,
    timeout: int = 90,
    max_bytes: int = 64 * 1024 * 1024,
    min_request_interval: float = 0.0,
    required_archive_root_url: str | None = None,
) -> bytes:
    """下载 SEC ``finalLink`` 的精确 bytes，严格要求可联系的 User-Agent。

    返回值不做解码、换行或 HTML 规范化；调用方据此计算并保存原文 SHA。
    """
    source_url = str(url).strip()
    if not _is_sec_https_url(source_url):
        raise ValueError(f"SEC finalLink 必须是 sec.gov HTTPS URL: {source_url!r}")
    env_name = str(user_agent_env).strip() or "SEC_USER_AGENT"
    user_agent = os.environ.get(env_name, "").strip()
    if not user_agent:
        raise RuntimeError(f"SEC 原文下载要求环境变量 {env_name} 提供 User-Agent")
    if max_retries < 0 or timeout <= 0 or max_bytes <= 0 or min_request_interval < 0:
        raise ValueError("SEC 下载 retry/timeout/max_bytes 配置非法")
    archive_root_url = str(required_archive_root_url or "").strip()
    if archive_root_url:
        _assert_same_sec_archive_root(archive_root_url, source_url)

    retryable = (
        urllib.error.URLError,
        TimeoutError,
        http.client.IncompleteRead,
        http.client.RemoteDisconnected,
        ConnectionResetError,
    )
    last_error: Exception | None = None
    for attempt in range(max_retries + 1):
        if min_request_interval:
            global _SEC_NEXT_REQUEST_AT
            with _SEC_REQUEST_LOCK:
                now = time.monotonic()
                delay = max(0.0, _SEC_NEXT_REQUEST_AT - now)
                if delay:
                    time.sleep(delay)
                _SEC_NEXT_REQUEST_AT = time.monotonic() + min_request_interval
        request_obj = urllib.request.Request(
            source_url,
            headers={
                "User-Agent": user_agent,
                "Accept-Encoding": "identity",
                "Accept": "text/plain,text/html,application/xml;q=0.9,*/*;q=0.1",
            },
        )
        try:
            with urllib.request.urlopen(request_obj, timeout=timeout) as response:
                final_url = str(response.geturl()) if hasattr(response, "geturl") else source_url
                if not _is_sec_https_url(final_url):
                    raise RuntimeError(f"SEC finalLink 被重定向到非 SEC HTTPS 地址: {final_url!r}")
                if archive_root_url:
                    _assert_same_sec_archive_root(archive_root_url, final_url)
                body = response.read(max_bytes + 1)
            if len(body) > max_bytes:
                raise RuntimeError(f"SEC 原文超过 sec_max_bytes={max_bytes}: {source_url!r}")
            if not body:
                raise RuntimeError(f"SEC 原文为空: {source_url!r}")
            return body
        except urllib.error.HTTPError as exc:
            last_error = exc
            if exc.code not in {429, 500, 502, 503, 504} or attempt >= max_retries:
                raise RuntimeError(f"SEC HTTP {exc.code}: {source_url!r}") from None
        except retryable as exc:
            last_error = exc
            if attempt >= max_retries:
                raise RuntimeError(f"SEC 网络错误 {type(exc).__name__}: {source_url!r}") from None
        if attempt < max_retries:
            time.sleep(min(2 ** (attempt + 1), 30))
    raise RuntimeError(f"SEC 原文下载失败: {source_url!r}: {last_error}")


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
    mark(_bool_col(out, "isAdr"), "isAdr")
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
            r"|\b(?:SR|SUB|JR)\s+(?:NT|NTS|DB|DEB)\b|\b(?:NT|NTS)\s+(?:DUE|DE)\b"
            r"|\b(?:NT|NTS)\s+\d{2,4}\b|\b\d+(?:\.\d+)?%\s+.*\b(?:19|20)\d{2}\b",
            regex=True,
        ),
        "name_debt",
    )
    mark(
        name.str.contains(
            r"\b(?:AMERICAN\s+)?DEPOSITARY\s+(?:SHARES?|RECEIPTS?)\b",
            regex=True,
        ),
        "name_depositary_security",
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


def annotate_us_acs_security_classification(
    info: pd.DataFrame,
    *,
    known_non_common_reference: Mapping[str, Collection[str]] | None = None,
) -> tuple[pd.DataFrame, dict[str, Any]]:
    """在宽证券快照上保留同一过滤器的理由，并对无法判定的退市证券输出未知。"""
    out = info.copy()
    _, audit = filter_us_acs_common_stocks(
        out,
        known_non_common_reference=known_non_common_reference,
    )
    reason_by_symbol = {
        str(record["symbol"]).strip().upper(): str(record["reason"])
        for record in audit["excluded_records"]
    }
    symbols = _text_col(out, "symbol").str.upper()
    reasons = symbols.map(reason_by_symbol).fillna("").astype("string")
    candidate = reasons.eq("").astype("boolean")
    delisted_only = _text_col(out, "universe_source").eq("delisted-companies")
    provider_type_unknown = (
        ~_bool_col(out, "isEtf")
        & ~_bool_col(out, "isAdr")
        & ~_bool_col(out, "isFund")
        & out.get("isEtf", pd.Series(pd.NA, index=out.index)).isna()
        & out.get("isAdr", pd.Series(pd.NA, index=out.index)).isna()
        & out.get("isFund", pd.Series(pd.NA, index=out.index)).isna()
    )
    candidate = candidate.mask(delisted_only & provider_type_unknown & reasons.eq(""), pd.NA)
    out["common_stock_filter_reason"] = reasons
    out["isCommonStockCandidate"] = candidate
    out["common_stock_filter_version"] = US_ACS_COMMON_FILTER_VERSION
    return out, audit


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


def _iter_day_windows(start: str, end: str, *, window_days: int) -> list[tuple[str, str]]:
    """把闭区间切成连续、互不重叠的自然日窗口。"""
    if window_days <= 0:
        raise ValueError("window_days 必须为正整数")
    start_ts = pd.Timestamp(start).normalize()
    end_ts = pd.Timestamp(end).normalize()
    if start_ts > end_ts:
        raise ValueError(f"开始日期晚于结束日期: {start} > {end}")
    windows: list[tuple[str, str]] = []
    cursor = start_ts
    while cursor <= end_ts:
        window_end = min(cursor + pd.Timedelta(days=window_days - 1), end_ts)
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
    fill_delisted_boolean_false: bool = True,
    current_source: str = "company-screener",
) -> pd.DataFrame:
    """按字段合并 FMP 当前证券目录与 delisted endpoint，并保留字段来源。

    重叠 symbol 的身份/分类字段以 company-screener 为准；``ipoDate`` 与
    ``delistedDate`` 优先采用 delisted-companies 的非空值。这里记录的日期仅代表
    FMP provider-reported 状态，不等同于交易所正式停牌/退市生效日。
    """
    current_source = str(current_source).strip()
    if not current_source:
        raise ValueError("current_source 不得为空")
    screener_rows = _stable_source_rows(screener, source=current_source)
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

    result["universe_source"] = f"{current_source}+delisted-companies"
    result.loc[has_screener & ~has_delisted, "universe_source"] = current_source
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
        source_values.loc[has_screener & screener_values.notna()] = f"fmp:{current_source}"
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
        if fill_delisted_boolean_false:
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
                    f"us_acs_info universe freeze {column} 含非 ISO 日期: index={index!r} value={value!r}"
                ) from exc
            day = parsed_value.date()
        elif isinstance(value, Number) and not isinstance(value, (bool, np.bool_)):
            raise ValueError(
                f"us_acs_info universe freeze {column} 含数值日期，拒绝猜测 epoch: index={index!r} value={value!r}"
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
        raise ValueError(f"us_acs_info universe freeze {column} 无法规范化为 datetime64[ns]") from exc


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
    existing_symbols_sha256 = hashlib.sha256("\n".join(sorted(old_set)).encode("utf-8")).hexdigest()

    filtered_by_symbol = current_filtered.set_index("symbol", drop=False)
    unfiltered_by_symbol = current_all.set_index("symbol", drop=False)
    existing_by_symbol = existing.set_index("symbol", drop=False)
    output_columns = list(dict.fromkeys([*current_all.columns, *current_filtered.columns, *existing.columns]))
    selected_frames = []
    if current_filtered_symbols:
        selected_frames.append(filtered_by_symbol.loc[current_filtered_symbols].reindex(columns=output_columns))
    if current_unfiltered_preserved_symbols:
        selected_frames.append(
            unfiltered_by_symbol.loc[current_unfiltered_preserved_symbols].reindex(columns=output_columns)
        )
    if existing_snapshot_carry_forward_symbols:
        selected_frames.append(
            existing_by_symbol.loc[existing_snapshot_carry_forward_symbols].reindex(columns=output_columns)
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
            date_missing = pd.isna(date_value) or (isinstance(date_value, str) and not date_value.strip())
            if date_missing:
                continue
            source_value = row[source_field] if source_field in existing.columns else pd.NA
            source_missing = pd.isna(source_value) or (isinstance(source_value, str) and not source_value.strip())
            if source_missing:
                legacy_provenance_gaps.append(
                    {
                        "symbol": symbol,
                        "date_field": date_field,
                        "source_field": source_field,
                        "reason": "pre_provenance_snapshot",
                    }
                )
    legacy_provenance_gaps.sort(key=lambda item: (item["symbol"], item["date_field"], item["source_field"]))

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
        incremental_starts: Mapping[str, str] | None = None,
        existing_symbols: Collection[str] = (),
    ) -> Iterator[FetchResult]:
        mode = ds_cfg.get("mode", "snapshot")
        if mode == "snapshot":
            yield from self._fetch_snapshot(name, ds_cfg)
        elif mode == "reference_snapshot":
            yield from self._fetch_reference_snapshot(name, ds_cfg)
        elif mode == "paginated_reference_snapshot":
            yield from self._fetch_paginated_reference_snapshot(name, ds_cfg)
        elif mode == "sec_registration_class":
            yield from self._fetch_sec_registration_class(name, ds_cfg)
        elif mode == "security_master_snapshot":
            yield from self._fetch_security_master_snapshot(name, ds_cfg)
        elif mode == "asset_list_snapshot":
            yield from self._fetch_asset_list_snapshot(name, ds_cfg)
        elif mode == "profile_bulk_snapshot":
            yield from self._fetch_profile_bulk_snapshot(name, ds_cfg)
        elif mode == "sec_lifecycle":
            yield from self._fetch_sec_lifecycle(name, ds_cfg, skip_check)
        elif mode == "exchange_calendar":
            yield from self._fetch_exchange_calendar(name, ds_cfg)
        elif mode == "symbol_eod":
            yield from self._fetch_symbol_eod(
                name,
                ds_cfg,
                skip_check,
                incremental_start,
                incremental_starts=incremental_starts,
                existing_symbols=existing_symbols,
            )
        elif mode == "symbol_mkt_cap":
            yield from self._fetch_symbol_mkt_cap(
                name,
                ds_cfg,
                skip_check,
                incremental_start,
                incremental_starts=incremental_starts,
            )
        elif mode == "symbol_event":
            yield from self._fetch_symbol_event(
                name,
                ds_cfg,
                skip_check,
                incremental_start,
            )
        elif mode == "calendar_event":
            yield from self._fetch_calendar_event(
                name,
                ds_cfg,
                incremental_start,
            )
        else:
            raise ValueError(f"未知 mode: {mode}")


    # ── sec_registration_class: 8-A12B 注册证券类别 (从 SEC 正文提取) ──────

    def _fetch_sec_registration_class(
        self,
        name: str,
        ds_cfg: dict,
    ) -> Iterator[FetchResult]:
        """抓取 8-A12B 申报正文, 提取"注册的证券类别"与"上市交易所"。

        为什么必须读正文: FMP 的 SEC 索引只给 symbol/cik/filingDate/formType/link,
        没有证券类别。而 8-A12B 是**按证券类别**注册的 —— AAPL 2014-11-12 那份注册的是
        "1.000% Notes due 2022 / 1.625% Notes due 2026" (债券), APEN 2012-10-18 那份注册的
        是 "Class A Common Stock, $0.001 par value" (股权)。不读正文就只能靠启发式
        ("该证券是否只有一份申报"/"申报前是否仙股价"), 两者都有误判。

        raw 只存提取到的原文片段, 不做"是否股权"的判定 —— 那是 matrix 层的派生。
        """
        source_dir = str(ds_cfg.get("source_raw_dir", "")).strip()
        if not source_dir:
            raise ValueError("sec_registration_class 缺 source_raw_dir")
        root = self.cache_root / source_dir
        files = sorted(root.rglob("*.parquet"))
        if not files:
            raise RuntimeError(f"{source_dir} 无 parquet, 请先拉取 8-A12B 索引")
        index = pd.concat([pd.read_parquet(f) for f in files], ignore_index=True)
        base_form = str(ds_cfg.get("base_form", "8-A12B")).strip().upper()
        index = index[index["formType"].astype("string").str.strip().str.upper().eq(base_form)]
        universe = set(self._load_universe(ds_cfg)) if bool(ds_cfg.get("filter_to_universe", True)) else None
        if universe is not None:
            index = index[index["symbol"].astype("string").str.strip().str.upper().isin(universe)]
        index = index.dropna(subset=["link"]).drop_duplicates(subset=["link"])
        if index.empty:
            raise RuntimeError(f"{name}: 过滤后无待抓取申报")
        agent = str(ds_cfg.get("sec_user_agent", "")).strip()
        if not agent:
            raise ValueError("sec_registration_class 必须声明 sec_user_agent (SEC 要求)")
        min_interval = float(ds_cfg.get("sec_min_interval_seconds", 0.2))
        max_failures = int(ds_cfg.get("max_document_failures", 200))
        total = len(index)
        logger.info("%s: 待抓取 8-A12B 申报 %d 份", name, total)

        records: list[dict[str, Any]] = []
        failures = 0
        last_call = 0.0
        for position, row in enumerate(index.itertuples(index=False), start=1):
            for _ in range(2):
                wait = min_interval - (time.monotonic() - last_call)
                if wait > 0:
                    time.sleep(wait)
                last_call = time.monotonic()
                break
            try:
                document_url = _sec_primary_document(str(row.link), agent)
                wait = min_interval - (time.monotonic() - last_call)
                if wait > 0:
                    time.sleep(wait)
                last_call = time.monotonic()
                class_text, exchange_text = _sec_registration_fields(document_url, agent)
            except Exception as exc:                      # noqa: BLE001
                failures += 1
                if failures > max_failures:
                    raise RuntimeError(
                        f"{name}: 文档抓取失败累计 {failures} 份, 超过上限 {max_failures}"
                    ) from exc
                logger.warning("%s: %s 抓取失败 (%s)", name, row.link, str(exc)[:120])
                continue
            records.append(
                {
                    "symbol": str(row.symbol),
                    "cik": str(row.cik),
                    "filingDate": pd.Timestamp(row.filingDate).normalize(),
                    "formType": str(row.formType),
                    "link": str(row.link),
                    "documentUrl": document_url or "",
                    "registeredClassText": class_text or "",
                    "exchangeText": exchange_text or "",
                }
            )
            if position % 250 == 0:
                logger.info("%s: 进度 %d/%d (失败 %d)", name, position, total, failures)

        if not records:
            raise RuntimeError(f"{name}: 未取到任何申报正文")
        frame = pd.DataFrame.from_records(records)
        empty_class = int(frame["registeredClassText"].eq("").sum())
        logger.info(
            "%s: 完成 %d 份, 抓取失败 %d 份, 类别为空 %d 份",
            name, len(frame), failures, empty_class,
        )
        meta = {
            "dataset": name,
            "source": "sec",
            "requestedFilings": int(total),
            "fetchedFilings": int(len(frame)),
            "documentFailures": int(failures),
            "emptyClassText": empty_class,
            "asOfDate": date.today().isoformat(),
            "providerScope": (
                "SEC EDGAR 8-A12B primary document; registered class text is verbatim, "
                "equity/non-equity classification is a matrix-layer derivation"
            ),
        }
        yield FetchResult(
            frame,
            year=None,
            dataset=name,
            metadata={"snapshot": True, "sidecars": {"snapshot_meta.json": meta}},
        )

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
            fail_on_limit=bool(ds_cfg.get("fail_on_screener_limit", False)),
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
                fail_on_page_cap=bool(ds_cfg.get("fail_on_delisted_page_cap", False)),
            )
        current_unfiltered = merge_us_acs_info_sources(
            screener,
            delisted,
            as_of_date=pd.Timestamp(date.today()),
            fill_delisted_boolean_false=bool(
                ds_cfg.get("fill_delisted_boolean_false", True)
            ),
        )
        info = current_unfiltered
        classification_audit = None

        if ds_cfg.get("emit_classification_labels", False):
            classification_reference = (
                fetch_fmp_etf_reference()
                if ds_cfg.get("exclude_fmp_etf_list", True)
                else {}
            )
            info, classification_audit = annotate_us_acs_security_classification(
                info,
                known_non_common_reference=classification_reference,
            )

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
            "classificationAudit": classification_audit,
            "universeFreeze": universe_freeze,
        }
        yield FetchResult(
            info,
            year=None,
            dataset=name,
            metadata={
                "snapshot": True,
                "filter_audit": audit if not include_non_common else None,
                "classification_audit": classification_audit,
                "universe_freeze": universe_freeze,
                "sidecars": {"snapshot_meta.json": snapshot_meta},
            },
        )

    # ── asset_list_snapshot: global_index_info ─────────────

    def _fetch_reference_snapshot(
        self,
        name: str,
        ds_cfg: dict,
        payload: list | None = None,
    ) -> Iterator[FetchResult]:
        """获取有历史事件日期、但由 provider 整体返回的参考快照。"""
        endpoint = str(ds_cfg.get("endpoint", "")).strip()
        if not endpoint:
            raise ValueError("reference_snapshot 缺 endpoint")
        params = dict(ds_cfg.get("params", {}))
        payload_was_paginated = payload is not None
        if payload is None:
            payload = request(endpoint, params, max_retries=8, timeout=90)
        if not isinstance(payload, list):
            raise RuntimeError(
                f"{endpoint} 必须返回 list，实际 {type(payload).__name__}"
            )
        if not payload:
            raise RuntimeError(f"{endpoint} 返回空快照")
        if any(not isinstance(row, Mapping) for row in payload):
            raise RuntimeError(f"{endpoint} 含非对象记录")
        configured_limit = int(params.get("limit", 0) or 0)
        if (
            payload_was_paginated is False
            and configured_limit > 0
            and bool(ds_cfg.get("fail_on_limit", False))
            and len(payload) >= configured_limit
        ):
            raise RuntimeError(
                f"{endpoint} 返回 {len(payload)} 行，触及 limit={configured_limit}，"
                "无法证明历史完整"
            )

        frame = pd.json_normalize(payload)
        required_fields = tuple(
            str(field)
            for field in ds_cfg.get("required_raw_fields", ())
        )
        missing = sorted(set(required_fields).difference(frame.columns))
        if missing:
            raise RuntimeError(f"{endpoint} 缺必要字段: {missing}")
        for column in ds_cfg.get("symbol_fields", ()):
            if column not in frame.columns:
                raise RuntimeError(f"{endpoint} 缺 symbol 字段: {column}")
            frame[column] = (
                frame[column].astype("string").str.strip().str.upper()
            )
            if frame[column].isna().any() or frame[column].eq("").any():
                raise RuntimeError(f"{endpoint} 含空 {column}")
        for column in ds_cfg.get("date_fields", ()):
            if column not in frame.columns:
                raise RuntimeError(f"{endpoint} 缺日期字段: {column}")
            parsed = pd.to_datetime(frame[column], errors="coerce").dt.normalize()
            if parsed.isna().any():
                raise RuntimeError(f"{endpoint} 含非法 {column}")
            frame[column] = parsed

        dedup_keys = tuple(str(key) for key in ds_cfg.get("dedup_keys", ()))
        if dedup_keys:
            missing_keys = sorted(set(dedup_keys).difference(frame.columns))
            if missing_keys:
                raise RuntimeError(f"{endpoint} 缺去重键字段: {missing_keys}")
            duplicate = frame.duplicated(list(dedup_keys), keep=False)
            if duplicate.any():
                # 供应商偶发把**同一条记录**返回两次 (实测 mergers-acquisitions-latest
                # 的 CFG-PD / 2021-09-16 就是逐字段一模一样的两行)。这种重复去掉是
                # 无损的; 但"键相同而内容不同"是真冲突 —— 去重会丢掉其中一条真实记录,
                # 必须继续 fail-closed。所以只允许**整行完全相同**的那一类去重。
                #
                # 用 astype(str) 比对整行而不是 drop_duplicates(): 列里可能有 list /
                # dict 这类不可哈希的值, 直接 drop_duplicates 会抛 TypeError;
                # 字符串化后比对同样是"逐字段相同才算相同", 不会放宽判据。
                before = len(frame)
                exact_dup = frame.astype(str).duplicated(keep="first")
                if exact_dup.any():
                    frame = frame.loc[~exact_dup].reset_index(drop=True)
                    logger.warning(
                        "%s: 供应商返回了 %d 行逐字段完全相同的重复记录, 已去重 (无损)",
                        endpoint, int(before - len(frame)),
                    )
                duplicate = frame.duplicated(list(dedup_keys), keep=False)
                if duplicate.any():
                    sample = frame.loc[duplicate, list(dedup_keys)].head(20)
                    raise RuntimeError(
                        f"{endpoint} 事件键重复**且内容不同** (不可去重, 去了会丢真实记录): "
                        f"{sample.to_dict(orient='records')}"
                    )

        frame["source_endpoint"] = f"fmp:stable/{endpoint}"
        frame["snapshot_as_of_date"] = pd.Timestamp(date.today())
        sort_keys = [
            key
            for key in ("date", "oldSymbol", "newSymbol", "companyName")
            if key in frame.columns
        ]
        if sort_keys:
            frame = frame.sort_values(sort_keys, kind="mergesort")
        frame = frame.reset_index(drop=True)
        event_date = frame["date"] if "date" in frame.columns else None
        meta = {
            "dataset": name,
            "source": "fmp",
            "endpoint": endpoint,
            "params": params,
            "asOfDate": date.today().isoformat(),
            "rows": int(len(frame)),
            "eventDateMin": (
                pd.Timestamp(event_date.min()).strftime("%Y-%m-%d")
                if event_date is not None
                else None
            ),
            "eventDateMax": (
                pd.Timestamp(event_date.max()).strftime("%Y-%m-%d")
                if event_date is not None
                else None
            ),
            "providerScope": (
                "current full-history reference snapshot; event date is historical, "
                "snapshot itself is not versioned PIT"
            ),
        }
        yield FetchResult(
            frame,
            year=None,
            dataset=name,
            metadata={
                "snapshot": True,
                "sidecars": {"snapshot_meta.json": meta},
            },
        )

    def _fetch_paginated_reference_snapshot(
        self,
        name: str,
        ds_cfg: dict,
    ) -> Iterator[FetchResult]:
        """分页拉取整体参考快照 (provider 按 page/limit 切分, 无日期窗口)。

        fail-closed: 必须读到一页短于 page_limit 才认定历史完整; 触及 max_pages
        仍是满页则报错, 不接受可能被截断的快照。
        """
        endpoint = str(ds_cfg.get("endpoint", "")).strip()
        if not endpoint:
            raise ValueError("paginated_reference_snapshot 缺 endpoint")
        page_limit = int(ds_cfg.get("page_limit", 1000) or 1000)
        max_pages = int(ds_cfg.get("max_pages", 100) or 100)
        base_params = dict(ds_cfg.get("params", {}))
        rows: list[Mapping] = []
        pages = 0
        complete = False
        for page in range(max_pages):
            params = dict(base_params)
            params["page"] = page
            params["limit"] = page_limit
            chunk = request(endpoint, params, max_retries=8, timeout=90)
            if not isinstance(chunk, list):
                raise RuntimeError(
                    f"{endpoint} page={page} 必须返回 list，"
                    f"实际 {type(chunk).__name__}"
                )
            pages += 1
            rows.extend(chunk)
            if len(chunk) < page_limit:
                complete = True
                break
        if not complete:
            raise RuntimeError(
                f"{endpoint} 连续 {pages} 页均为满页 (page_limit={page_limit})，"
                f"触及 max_pages={max_pages}，无法证明历史完整"
            )
        if not rows:
            raise RuntimeError(f"{endpoint} 返回空快照")
        yield from self._fetch_reference_snapshot(name, ds_cfg, payload=rows)

    def _fetch_asset_list_snapshot(
        self,
        name: str,
        ds_cfg: dict,
    ) -> Iterator[FetchResult]:
        endpoint = str(ds_cfg.get("endpoint", "")).strip()
        if not endpoint:
            raise ValueError("asset_list_snapshot 缺 endpoint")
        payload = request(endpoint, {}, max_retries=8, timeout=90)
        if not isinstance(payload, list):
            raise RuntimeError(f"{endpoint} 必须返回 list，实际 {type(payload).__name__}")
        if not payload:
            raise RuntimeError(f"{endpoint} 返回空目录")
        if any(not isinstance(row, Mapping) for row in payload):
            raise RuntimeError(f"{endpoint} 含非对象记录")

        frame = pd.json_normalize(payload)
        if "symbol" not in frame.columns:
            raise RuntimeError(f"{endpoint} 缺 symbol 字段")
        frame["symbol"] = frame["symbol"].astype("string").str.strip().str.upper()
        if frame["symbol"].isna().any() or frame["symbol"].eq("").any():
            raise RuntimeError(f"{endpoint} 含空 symbol")
        duplicates = frame.loc[frame["symbol"].duplicated(keep=False), "symbol"].astype(str)
        if not duplicates.empty:
            raise RuntimeError(f"{endpoint} symbol 重复: {sorted(duplicates.unique())[:20]}")
        asset_type = str(ds_cfg.get("asset_type", "")).strip()
        if asset_type:
            frame["asset_type"] = asset_type
        frame["source_endpoint"] = f"fmp:stable/{endpoint}"
        frame["as_of_date"] = pd.Timestamp(date.today())
        frame = frame.sort_values("symbol", kind="mergesort").reset_index(drop=True)
        symbols = frame["symbol"].astype(str).tolist()
        snapshot_meta = {
            "dataset": name,
            "source": "fmp",
            "endpoint": endpoint,
            "asOfDate": date.today().isoformat(),
            "rows": int(len(frame)),
            "symbols": int(len(symbols)),
            "symbolSha256": _symbol_set_sha256(symbols),
            "assetType": asset_type or None,
            "providerScope": (
                "current FMP asset list snapshot; historical removals are not current "
                "catalog members, while previously committed EOD raw remains preserved"
            ),
        }
        yield FetchResult(
            frame,
            year=None,
            dataset=name,
            metadata={
                "snapshot": True,
                "sidecars": {"snapshot_meta.json": snapshot_meta},
            },
        )

    def _fetch_profile_bulk_parts(
        self,
        endpoint: str,
        parts: list[int],
    ) -> tuple[pd.DataFrame, list[dict[str, Any]]]:
        frames: list[pd.DataFrame] = []
        part_stats: list[dict[str, Any]] = []
        for part in parts:
            payload = request(endpoint, {"part": part}, max_retries=8, timeout=180)
            if not isinstance(payload, str):
                raise RuntimeError(
                    f"{endpoint} part={part} 必须返回 CSV 文本，实际 {type(payload).__name__}"
                )
            frame = pd.read_csv(
                io.StringIO(payload),
                low_memory=False,
                dtype={
                    "symbol": "string",
                    "cik": "string",
                    "isin": "string",
                    "cusip": "string",
                },
            )
            if "symbol" not in frame.columns:
                raise RuntimeError(f"{endpoint} part={part} 缺 symbol 字段")
            frames.append(frame)
            part_stats.append({"part": part, "rows": int(len(frame))})
        return pd.concat(frames, ignore_index=True, sort=False), part_stats

    def _fetch_profile_bulk_snapshot(
        self,
        name: str,
        ds_cfg: dict,
    ) -> Iterator[FetchResult]:
        """落地 Profile 身份快照；可复用已抓取的全证券主表避免重复下载。"""
        endpoint = str(ds_cfg.get("endpoint", "profile-bulk")).strip()
        parts = [int(value) for value in ds_cfg.get("parts", [0, 1, 2, 3])]
        if not parts or len(parts) != len(set(parts)) or min(parts) < 0:
            raise ValueError("profile_bulk_snapshot parts 必须是非负且不重复的整数列表")
        source_dataset = str(ds_cfg.get("source_dataset", "")).strip()
        if source_dataset:
            source_filename = str(ds_cfg.get("source_filename", "snapshot.parquet"))
            source_path = self.cache_root / source_dataset / source_filename
            if not source_path.is_file():
                raise RuntimeError(f"profile bulk source dataset 不存在: {source_path}")
            profile = pd.read_parquet(source_path)
            part_stats: list[dict[str, Any]] = []
            source_stats: dict[str, Any] | None = {
                "dataset": source_dataset,
                "file": source_filename,
                "rows": int(len(profile)),
            }
        else:
            profile, part_stats = self._fetch_profile_bulk_parts(endpoint, parts)
            source_stats = None
        profile = _stable_source_rows(profile, source="profile-bulk")
        required_fields = tuple(
            str(field) for field in ds_cfg.get(
                "required_raw_fields",
                ("symbol", "cik", "isin", "cusip", "isEtf", "isAdr", "isFund"),
            )
        )
        missing = [field for field in required_fields if field not in profile.columns]
        if missing:
            raise RuntimeError(f"{endpoint} 缺必要字段: {missing}")
        profile["symbol"] = profile["symbol"].astype("string").str.strip().str.upper()
        for column in ("isEtf", "isAdr", "isFund"):
            if column in profile.columns:
                profile[column] = _nullable_boolean(profile[column], column=column)

        universe_dataset = str(ds_cfg.get("universe_dataset", "")).strip()
        if universe_dataset:
            universe_filename = str(ds_cfg.get("universe_filename", "snapshot.parquet"))
            universe_path = self.cache_root / universe_dataset / universe_filename
            if not universe_path.is_file():
                raise RuntimeError(f"profile bulk universe 不存在: {universe_path}")
            universe = pd.read_parquet(universe_path, columns=["symbol"])
            allowed = set(
                universe["symbol"].dropna().astype(str).str.strip().str.upper()
            )
            before = len(profile)
            profile = profile.loc[profile["symbol"].isin(allowed)].copy()
            universe_stats = {
                "dataset": universe_dataset,
                "symbols": len(allowed),
                "profileRowsBeforeFilter": before,
                "profileRowsAfterFilter": int(len(profile)),
                "missingProfileSymbols": int(len(allowed - set(profile["symbol"].astype(str)))),
            }
        else:
            universe_stats = None
        if "source_endpoint" not in profile.columns:
            profile["source_endpoint"] = f"fmp:stable/{endpoint}"
        else:
            profile["source_endpoint"] = profile["source_endpoint"].fillna(
                f"fmp:stable/{endpoint}"
            )
        profile["as_of_date"] = pd.Timestamp(date.today())
        profile = profile.sort_values("symbol", kind="mergesort").reset_index(drop=True)
        meta = {
            "dataset": name,
            "source": "fmp",
            "endpoint": endpoint,
            "parts": part_stats,
            "asOfDate": date.today().isoformat(),
            "rows": int(len(profile)),
            "symbols": int(profile["symbol"].nunique()),
            "universe": universe_stats,
            "sourceDataset": source_stats,
            "providerScope": "current profile bulk snapshot; not historical security identity",
        }
        yield FetchResult(
            profile,
            year=None,
            dataset=name,
            metadata={
                "snapshot": True,
                "sidecars": {"snapshot_meta.json": meta},
            },
        )

    def _fetch_security_master_snapshot(
        self,
        name: str,
        ds_cfg: dict,
    ) -> Iterator[FetchResult]:
        """以完整 Profile Bulk 当前目录加 delisted-companies 构建宽证券主表。"""
        endpoint = str(ds_cfg.get("endpoint", "profile-bulk")).strip()
        parts = [int(value) for value in ds_cfg.get("parts", [0, 1, 2, 3])]
        if not parts or len(parts) != len(set(parts)) or min(parts) < 0:
            raise ValueError("security_master_snapshot parts 必须是非负且不重复的整数列表")
        profile, part_stats = self._fetch_profile_bulk_parts(endpoint, parts)
        profile = _stable_source_rows(profile, source="profile-bulk")
        required = {"symbol", "exchange", "isEtf", "isAdr", "isFund", "isActivelyTrading"}
        missing = sorted(required - set(profile.columns))
        if missing:
            raise RuntimeError(f"{endpoint} 构建证券主表缺字段: {missing}")
        profile["symbol"] = profile["symbol"].astype("string").str.strip().str.upper()
        profile["exchange"] = profile["exchange"].astype("string").str.strip().str.upper()
        for column in ("isEtf", "isAdr", "isFund", "isActivelyTrading"):
            profile[column] = _nullable_boolean(profile[column], column=column)
        exchanges = {
            str(value).strip().upper()
            for value in ds_cfg.get("exchanges", ["NASDAQ", "NYSE", "AMEX"])
        }
        if not exchanges:
            raise ValueError("security_master_snapshot exchanges 不得为空")
        current = profile.loc[profile["exchange"].isin(exchanges)].copy()
        if current.empty:
            raise RuntimeError(f"{endpoint} 在目标交易所 {sorted(exchanges)} 上无证券")
        current["exchangeShortName"] = current["exchange"]
        current["source_endpoint"] = f"fmp:stable/{endpoint}"

        delisted = self._fetch_delisted_universe(
            exchanges,
            max_pages=int(ds_cfg.get("delisted_max_pages", 1000)),
            page_limit=int(ds_cfg.get("delisted_page_limit", 100)),
            sleep=float(ds_cfg.get("sleep", 0.15)),
            fail_on_page_cap=bool(ds_cfg.get("fail_on_delisted_page_cap", False)),
        )
        info = merge_us_acs_info_sources(
            current,
            delisted,
            as_of_date=pd.Timestamp(date.today()),
            fill_delisted_boolean_false=False,
            current_source="profile-bulk",
        )
        reference = (
            fetch_fmp_etf_reference()
            if ds_cfg.get("exclude_fmp_etf_list", True)
            else {}
        )
        info, classification_audit = annotate_us_acs_security_classification(
            info,
            known_non_common_reference=reference,
        )
        meta = {
            "dataset": name,
            "source": "fmp",
            "endpoint": endpoint,
            "parts": part_stats,
            "asOfDate": date.today().isoformat(),
            "rows": int(len(info)),
            "symbols": int(info["symbol"].nunique()),
            "currentRowsOnTargetExchanges": int(len(current)),
            "delistedRowsOnTargetExchanges": int(len(delisted)),
            "mergeContract": "profile-bulk current identity + delisted date-field priority",
            "classificationAudit": classification_audit,
            "providerScope": "current profile identity plus provider delisted history; NON_PIT",
        }
        yield FetchResult(
            info,
            year=None,
            dataset=name,
            metadata={"snapshot": True, "sidecars": {"snapshot_meta.json": meta}},
        )

    # ── exchange_calendar: us_exchange_calendar ───────────

    def _fetch_exchange_calendar(self, name: str, ds_cfg: dict) -> Iterator[FetchResult]:
        exchanges = [str(value).strip().upper() for value in ds_cfg.get("exchanges", ())]
        if not exchanges or len(exchanges) != len(set(exchanges)):
            raise ValueError("exchange_calendar exchanges 必须是非空且不重复的列表")
        date_from = str(ds_cfg.get("start_date", "2005-01-01"))
        future_days = int(ds_cfg.get("future_days", 0))
        if future_days < 0:
            raise ValueError("exchange_calendar future_days 不得为负")
        default_end = (
            pd.Timestamp(date.today()) + pd.Timedelta(days=future_days)
        ).date().isoformat()
        date_to = str(ds_cfg.get("end_date") or default_end)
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
        fail_on_limit: bool = False,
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
            if fail_on_limit and len(data) >= limit:
                raise RuntimeError(
                    f"company-screener {exchange} 命中 limit={limit}，拒绝发布可能截断的 universe"
                )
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
        fail_on_page_cap: bool = False,
    ) -> pd.DataFrame:
        rows: list[dict[str, Any]] = []
        exhausted = False
        for page in range(max_pages):
            data = request("delisted-companies", {"page": page, "limit": page_limit}, max_retries=8)
            if not isinstance(data, list):
                raise RuntimeError(f"delisted-companies 返回非 list: {type(data).__name__}")
            if not data:
                exhausted = True
                break
            page_df = pd.json_normalize(data)
            if "delistedDate" in page_df.columns:
                page_df["delistedDate"] = pd.to_datetime(page_df["delistedDate"], errors="coerce")
            filtered = page_df[page_df.get("exchange", pd.Series(dtype=object)).isin(exchanges)].copy()
            if not filtered.empty:
                rows.extend(filtered.to_dict("records"))
            if sleep:
                time.sleep(sleep)
        if fail_on_page_cap and not exhausted:
            raise RuntimeError(
                f"delisted-companies 命中 max_pages={max_pages}，拒绝发布可能截断的 universe"
            )
        return pd.json_normalize(rows) if rows else pd.DataFrame()

    # ── sec_lifecycle: us_acs_lifecycle_event ───────────────

    @staticmethod
    def _configured_symbols(values: Collection[Any]) -> set[str]:
        symbols: set[str] = set()
        for value in values:
            if isinstance(value, Mapping):
                symbol = str(value.get("symbol", "")).strip().upper()
            else:
                symbol = str(value).strip().upper()
            if not symbol:
                raise ValueError("SEC lifecycle 显式候选含空 symbol")
            symbols.add(symbol)
        return symbols

    def _load_sec_lifecycle_candidates(
        self,
        ds_cfg: dict,
    ) -> tuple[list[str], dict[str, Any]]:
        """由静态 provider 线索发现文档候选，但不把线索写成事件事实。"""
        universe_dataset = str(ds_cfg.get("universe_dataset", "us_acs_info")).strip()
        universe_filename = str(ds_cfg.get("universe_filename", "snapshot.parquet")).strip()
        universe_path = self.cache_root / universe_dataset / universe_filename
        if not universe_path.is_file():
            raise RuntimeError(f"SEC lifecycle universe 不存在: {universe_path}，请先运行 {universe_dataset}")
        info = pd.read_parquet(universe_path)
        if "symbol" not in info.columns:
            raise RuntimeError(f"SEC lifecycle universe 缺 symbol: {universe_path}")
        info = info.copy()
        info["symbol"] = info["symbol"].fillna("").astype(str).str.strip().str.upper()
        if info["symbol"].eq("").any() or info["symbol"].duplicated().any():
            raise RuntimeError("SEC lifecycle universe symbol 为空或重复")

        start_date = pd.Timestamp(ds_cfg.get("start_date", "2010-01-01")).normalize()
        end_date = pd.Timestamp(ds_cfg.get("end_date") or date.today()).normalize()
        discovery = ds_cfg.get("candidate_discovery", {}) or {}
        reasons: dict[str, set[str]] = {}

        def mark(mask: pd.Series, reason: str) -> None:
            for symbol in info.loc[mask.fillna(False), "symbol"]:
                reasons.setdefault(str(symbol), set()).add(reason)

        if bool(discovery.get("static_delisted_date", True)):
            if "delistedDate" in info.columns:
                static_delisted = pd.to_datetime(info["delistedDate"], errors="coerce").dt.normalize()
                mark(
                    static_delisted.between(start_date, end_date),
                    "static_delistedDate_document_discovery_only",
                )
        if bool(discovery.get("provider_name", True)):
            name = (
                info["companyName"]
                if "companyName" in info.columns
                else info.get("name", pd.Series("", index=info.index))
            )
            mark(
                name.fillna("").astype(str).str.contains(_SEC_DISCOVERY_NAME_RE),
                "provider_name_document_discovery_only",
            )
        if bool(discovery.get("five_letter_symbol", True)):
            symbols = info["symbol"].astype(str)
            mark(
                symbols.str.fullmatch(r"[A-Z]{5}")
                | symbols.str.contains(r"-(?:W|WT|WS|R|RT|U|UN|P[A-Z0-9]*)$", regex=True),
                "symbol_shape_document_discovery_only",
            )

        explicit = self._configured_symbols(ds_cfg.get("explicit_candidates", ()))
        required_statuses = {
            str(symbol).strip().upper(): str(status).strip()
            for symbol, status in (ds_cfg.get("required_candidate_statuses", {}) or {}).items()
            if str(symbol).strip() and str(status).strip()
        }
        required = self._configured_symbols(ds_cfg.get("required_symbols", ()))
        explicit.update(required)
        explicit.update(required_statuses)
        for symbol in explicit:
            reasons.setdefault(symbol, set()).add("explicit_candidate")

        candidates = sorted(reasons)
        if not candidates:
            raise RuntimeError("SEC lifecycle candidate universe 为空")
        source_symbols = sorted(info["symbol"].astype(str).unique())
        indexed_info = info.set_index("symbol", drop=False)
        candidate_hints: dict[str, dict[str, Any]] = {}

        def discovery_date(source_row: pd.Series | None, column: str) -> str | None:
            if source_row is None or column not in indexed_info.columns:
                return None
            value = pd.to_datetime(source_row.get(column), errors="coerce")
            if pd.isna(value):
                return None
            return pd.Timestamp(value).normalize().date().isoformat()

        for symbol in candidates:
            row = indexed_info.loc[symbol] if symbol in indexed_info.index else None
            if isinstance(row, pd.DataFrame):
                raise RuntimeError(f"SEC lifecycle universe symbol 重复: {symbol}")
            candidate_hints[symbol] = {
                "providerDelistedDateDiscoveryOnly": discovery_date(row, "delistedDate"),
                "providerIpoDateDiscoveryOnly": discovery_date(row, "ipoDate"),
            }
        reason_counts: dict[str, int] = {}
        for values in reasons.values():
            for reason in values:
                reason_counts[reason] = reason_counts.get(reason, 0) + 1
        audit = {
            "sourceUniverseDataset": universe_dataset,
            "sourceUniverseFilename": universe_filename,
            "sourceUniverseSymbolCount": len(source_symbols),
            "sourceUniverseSha256": _symbol_set_sha256(source_symbols),
            "candidateCount": len(candidates),
            "candidateSha256": _symbol_set_sha256(candidates),
            "candidateReasons": {symbol: sorted(values) for symbol, values in sorted(reasons.items())},
            "candidateDiscoveryHints": candidate_hints,
            "candidateReasonCounts": dict(sorted(reason_counts.items())),
            "discoveryOnlyFields": [
                "delistedDate",
                "companyName/name",
                "symbol shape",
            ],
            "eventFactBoundary": (
                "candidate hints select SEC documents only; they never become ann_date, "
                "effective date, exchange status, or security classification"
            ),
        }
        return candidates, audit

    @staticmethod
    def _filing_accession(row: Mapping[str, Any]) -> str | None:
        for value in (
            row.get("accessionNumber"),
            row.get("accession_number"),
            row.get("finalLink"),
            row.get("link"),
        ):
            match = _SEC_ACCESSION_RE.search(str(value or ""))
            if match is not None:
                return "-".join(match.groups())
        return None

    def _build_sec_symbol_query_plans(
        self,
        ds_cfg: dict,
        candidates: Collection[str],
        candidate_audit: Mapping[str, Any],
        *,
        date_from: str,
        date_to: str,
    ) -> dict[str, dict[str, Any]]:
        """冻结 selector v2 的逐 symbol 查询计划；静态日期仅留在计划审计。"""
        start = pd.Timestamp(date_from).normalize()
        end = pd.Timestamp(date_to).normalize()
        if start > end:
            raise ValueError(f"SEC lifecycle queryFrom={date_from} 晚于 queryTo={date_to}")

        numeric_keys = {
            "discovery_anchor_pre_days": 366,
            "discovery_anchor_post_days": 91,
            "identity_recent_days": 800,
        }
        values = {key: int(ds_cfg.get(key, default)) for key, default in numeric_keys.items()}
        if any(value < 0 for value in values.values()):
            raise ValueError("SEC lifecycle selector 日期窗口不得为负")

        reasons = candidate_audit.get("candidateReasons", {})
        hints = candidate_audit.get("candidateDiscoveryHints", {})
        statuses = {
            str(symbol).strip().upper(): str(status).strip()
            for symbol, status in (ds_cfg.get("required_candidate_statuses", {}) or {}).items()
        }
        explicit_anchors = {
            str(symbol).strip().upper(): str(value).strip()
            for symbol, value in (ds_cfg.get("required_discovery_anchors", {}) or {}).items()
            if str(symbol).strip() and str(value).strip()
        }
        required_accessions = {
            str(symbol).strip().upper(): sorted(
                {str(value).strip() for value in accession_values if str(value).strip()}
            )
            for symbol, accession_values in (ds_cfg.get("required_accessions", {}) or {}).items()
        }
        external_by_symbol = ds_cfg.get("required_external_sec_filings", {}) or {}
        required_symbols = self._configured_symbols(ds_cfg.get("required_symbols", ())) | set(statuses)

        def parse_discovery_date(value: Any, *, label: str) -> pd.Timestamp | None:
            if value is None or str(value).strip() in {"", "None", "NaT"}:
                return None
            parsed = pd.to_datetime(value, errors="coerce")
            if pd.isna(parsed):
                raise ValueError(f"{label} 不是合法日期: {value!r}")
            return pd.Timestamp(parsed).normalize()

        def bounded_window(
            anchor: pd.Timestamp,
            pre: int,
            post: int,
        ) -> tuple[str, str] | None:
            left = max(start, anchor - pd.Timedelta(days=pre))
            right = min(end, anchor + pd.Timedelta(days=post))
            if left > right:
                return None
            return left.date().isoformat(), right.date().isoformat()

        plans: dict[str, dict[str, Any]] = {}
        for raw_symbol in sorted(candidates):
            symbol = str(raw_symbol).strip().upper()
            symbol_reasons = sorted(str(value) for value in reasons.get(symbol, ()))
            symbol_hints = dict(hints.get(symbol, {}))
            delisted = parse_discovery_date(
                symbol_hints.get("providerDelistedDateDiscoveryOnly"),
                label=f"{symbol} provider delistedDate",
            )
            ipo = parse_discovery_date(
                symbol_hints.get("providerIpoDateDiscoveryOnly"),
                label=f"{symbol} provider ipoDate",
            )
            explicit_anchor = parse_discovery_date(
                explicit_anchors.get(symbol),
                label=f"{symbol} required discovery anchor",
            )
            anchor = explicit_anchor or delisted
            anchor_source = (
                "required_discovery_anchor_only"
                if explicit_anchor is not None
                else "provider_delistedDate_document_discovery_only"
                if delisted is not None
                else None
            )
            needs_identity = statuses.get(symbol) == "non_common" or any(
                value in symbol_reasons
                for value in (
                    "provider_name_document_discovery_only",
                    "symbol_shape_document_discovery_only",
                )
            )

            external_rows: list[dict[str, Any]] = []
            for configured in external_by_symbol.get(symbol, ()):
                if symbol not in required_symbols:
                    raise ValueError(f"{symbol} 非 required symbol，不允许 required_external_sec_filings")
                row = dict(configured)
                row_symbol = str(row.get("symbol") or symbol).strip().upper()
                if row_symbol != symbol:
                    raise ValueError(f"{symbol} external SEC filing symbol 不匹配: {row_symbol}")
                row["symbol"] = symbol
                accession = self._filing_accession(row)
                final_link = str(row.get("finalLink") or "").strip()
                link_accession = self._filing_accession({"finalLink": final_link})
                filing_day = parse_discovery_date(
                    row.get("filingDate"),
                    label=f"{symbol} external SEC filingDate",
                )
                required_metadata = {
                    "cik": str(row.get("cik") or "").strip(),
                    "acceptedDate": str(row.get("acceptedDate") or "").strip(),
                    "formType": str(row.get("formType") or "").strip(),
                }
                if (
                    accession is None
                    or link_accession != accession
                    or filing_day is None
                    or not _is_sec_https_url(final_link)
                    or any(not value for value in required_metadata.values())
                ):
                    raise ValueError(f"{symbol} external SEC filing metadata/URL 不完整")
                if not start <= filing_day <= end:
                    raise ValueError(f"{symbol} external SEC filingDate 越界")
                row["accessionNumber"] = accession
                external_rows.append(row)

            queries: list[dict[str, str]] = []
            if anchor is not None:
                window = bounded_window(
                    anchor,
                    values["discovery_anchor_pre_days"],
                    values["discovery_anchor_post_days"],
                )
                if window is not None:
                    left, right = window
                    queries.append({"purpose": "lifecycle_anchor", "from": left, "to": right})
            if needs_identity and not external_rows:
                if ipo is not None:
                    window = bounded_window(ipo, 366, 366)
                    if window is not None:
                        left, right = window
                        queries.append({"purpose": "identity_ipo", "from": left, "to": right})
                identity_to = min(end, anchor) if anchor is not None else end
                identity_from = max(
                    start,
                    identity_to - pd.Timedelta(days=values["identity_recent_days"]),
                )
                if identity_from <= identity_to:
                    queries.append(
                        {
                            "purpose": "identity_recent",
                            "from": identity_from.date().isoformat(),
                            "to": identity_to.date().isoformat(),
                        }
                    )
            if not queries and not external_rows:
                raise RuntimeError(f"{symbol} 无 bounded query plan；显式候选必须提供 discovery anchor")
            unique_queries = {(item["purpose"], item["from"], item["to"]): item for item in queries}
            plan = {
                "symbol": symbol,
                "route": (
                    "anchored_lifecycle_identity"
                    if anchor is not None and needs_identity
                    else "anchored_lifecycle"
                    if anchor is not None
                    else "identity_only"
                ),
                "candidateReasons": symbol_reasons,
                "requiredStatus": statuses.get(symbol),
                "requiredAccessions": required_accessions.get(symbol, []),
                "anchorSource": anchor_source,
                "anchorDateDiscoveryOnly": (anchor.date().isoformat() if anchor is not None else None),
                "providerDelistedDateDiscoveryOnly": (delisted.date().isoformat() if delisted is not None else None),
                "providerIpoDateDiscoveryOnly": (ipo.date().isoformat() if ipo is not None else None),
                "needsIdentityEvidence": needs_identity,
                "indexQueries": [unique_queries[key] for key in sorted(unique_queries)],
                "requiredExternalSecFilings": sorted(
                    external_rows,
                    key=lambda row: (
                        str(row.get("filingDate") or ""),
                        self._filing_accession(row) or "",
                    ),
                ),
            }
            plan["planSha256"] = _json_sha256(plan)
            plans[symbol] = plan
        return plans

    def _fetch_sec_filing_rows(
        self,
        symbol: str,
        ds_cfg: dict,
        *,
        date_from: str,
        date_to: str,
        purpose: str,
    ) -> tuple[list[dict[str, Any]], dict[str, Any]]:
        endpoint = str(ds_cfg.get("endpoint", "sec-filings-search/symbol")).strip()
        page_limit = int(ds_cfg.get("filing_page_limit", 1000))
        max_pages = int(ds_cfg.get("filing_max_pages", 50))
        sleep = float(ds_cfg.get("sleep", 0.15))
        if page_limit <= 0 or max_pages <= 0:
            raise ValueError("SEC lifecycle filing_page_limit/filing_max_pages 必须为正数")

        all_rows: list[dict[str, Any]] = []
        out_of_window_rows: list[dict[str, Any]] = []
        out_of_window_dates: list[pd.Timestamp] = []
        seen_page_shas: set[str] = set()
        request_count = 0
        exhausted = False
        for page in range(max_pages):
            payload = request(
                endpoint,
                {
                    "symbol": symbol,
                    "from": date_from,
                    "to": date_to,
                    "page": page,
                    "limit": page_limit,
                },
                max_retries=8,
                timeout=90,
            )
            request_count += 1
            if not isinstance(payload, list):
                raise RuntimeError(f"{symbol} {endpoint} page={page} 必须返回 list，实际 {type(payload).__name__}")
            if not payload:
                exhausted = True
                break
            if any(not isinstance(row, Mapping) for row in payload):
                raise RuntimeError(f"{symbol} {endpoint} page={page} 含非对象记录")
            page_rows = [dict(row) for row in payload]
            page_sha = _json_sha256(page_rows)
            if page_sha in seen_page_shas:
                raise RuntimeError(f"{symbol} {endpoint} page={page} 与历史页完全重复，拒绝错误分页")
            seen_page_shas.add(page_sha)
            for row in page_rows:
                provider_row = {key: value for key, value in row.items() if not key.startswith("_")}
                provider_symbol = str(row.get("symbol") or symbol).strip().upper()
                if provider_symbol != symbol:
                    raise RuntimeError(f"{symbol} SEC filing provider symbol 不匹配: {provider_symbol}")
                row["symbol"] = symbol
                filing_date = pd.to_datetime(row.get("filingDate"), errors="coerce")
                if pd.isna(filing_date):
                    raise RuntimeError(f"{symbol} SEC filing 缺合法 filingDate")
                filing_day = pd.Timestamp(filing_date).normalize()
                if not pd.Timestamp(date_from) <= filing_day <= pd.Timestamp(date_to):
                    out_of_window_rows.append(provider_row)
                    out_of_window_dates.append(filing_day)
                    continue
                row["_discoveryPurpose"] = purpose
                all_rows.append(row)
            if len(page_rows) < page_limit:
                exhausted = True
                break
            if sleep:
                time.sleep(sleep)
        if not exhausted:
            raise RuntimeError(f"{symbol} {endpoint} 达到 filing_max_pages={max_pages} 仍未结束")
        canonical_out_of_window_rows = sorted(
            out_of_window_rows,
            key=lambda row: json.dumps(
                row,
                ensure_ascii=False,
                sort_keys=True,
                separators=(",", ":"),
                default=str,
            ),
        )
        audit = {
            "purpose": purpose,
            "from": date_from,
            "to": date_to,
            "indexRequestCount": request_count,
            "indexRowCount": len(all_rows),
            "indexRowsSha256": _json_sha256(
                [{key: value for key, value in row.items() if not key.startswith("_")} for row in all_rows]
            ),
            "outOfWindowRowCount": len(canonical_out_of_window_rows),
            "outOfWindowMinDate": (min(out_of_window_dates).date().isoformat() if out_of_window_dates else None),
            "outOfWindowMaxDate": (max(out_of_window_dates).date().isoformat() if out_of_window_dates else None),
            "outOfWindowRowsSha256": _json_sha256(canonical_out_of_window_rows),
        }
        return all_rows, audit

    def _select_sec_filing_rows(
        self,
        symbol: str,
        rows: Collection[Mapping[str, Any]],
        plan: Mapping[str, Any],
        ds_cfg: dict,
    ) -> tuple[list[dict[str, Any]], dict[str, Any]]:
        """按 selector v2 从索引元数据选出有界 SEC 原文集合。"""
        selector_version = str(ds_cfg.get("selector_version", "sec-lifecycle-selector-v2"))
        status_max = int(ds_cfg.get("status_filings_max", 2))
        k_max = int(ds_cfg.get("k_filings_max", 3))
        identity_max = int(ds_cfg.get("identity_filings_max", 2))
        pre_days = int(ds_cfg.get("k_anchor_pre_days", 183))
        post_days = int(ds_cfg.get("k_anchor_post_days", 31))
        pre_per_anchor = int(ds_cfg.get("k_pre_per_anchor", 2))
        post_per_anchor = int(ds_cfg.get("k_post_per_anchor", 1))
        limits = (
            status_max,
            k_max,
            identity_max,
            pre_days,
            post_days,
            pre_per_anchor,
            post_per_anchor,
        )
        if any(value < 0 for value in limits):
            raise ValueError("SEC lifecycle selector cap/window 不得为负")

        deduped: dict[str, dict[str, Any]] = {}
        for original in rows:
            row = dict(original)
            accession = self._filing_accession(row)
            key = accession or str(row.get("finalLink") or row.get("link") or "").strip()
            if not key:
                key = _json_sha256(row)
            previous = deduped.get(key)
            purposes = {str(value) for value in row.get("_discoveryPurposes", ()) if str(value)}
            if row.get("_discoveryPurpose"):
                purposes.add(str(row["_discoveryPurpose"]))
            if previous is not None:
                purposes.update(str(value) for value in previous.get("_discoveryPurposes", ()) if str(value))
                if previous.get("_discoveryPurpose"):
                    purposes.add(str(previous["_discoveryPurpose"]))
            provider_row = {name: value for name, value in row.items() if not name.startswith("_")}
            previous_provider = (
                {name: value for name, value in previous.items() if not name.startswith("_")}
                if previous is not None
                else None
            )
            if previous_provider is not None and provider_row != previous_provider:
                raise RuntimeError(f"{symbol} same accession provider metadata conflict: {key}")
            chosen = row if previous_provider is None else dict(previous)
            chosen.pop("_discoveryPurpose", None)
            chosen["_discoveryPurposes"] = sorted(purposes)
            deduped[key] = chosen
        for external in plan.get("requiredExternalSecFilings", ()):
            row = dict(external)
            external_purposes = {"required_external_sec_filing"}
            if str(row.get("formType") or "").strip().upper() in {
                "25",
                "25-NSE",
                "8-K",
                "8-K/A",
                "6-K",
                "6-K/A",
            } and plan.get("anchorDateDiscoveryOnly"):
                external_purposes.add("lifecycle_anchor")
            row["_discoveryPurposes"] = sorted(external_purposes)
            row["_externalFallback"] = True
            accession = self._filing_accession(row)
            if accession is None:
                raise RuntimeError(f"{symbol} required external SEC filing 缺 accession")
            if accession not in deduped:
                deduped[accession] = row

        def accession(row: Mapping[str, Any]) -> str:
            value = self._filing_accession(row)
            if value is None:
                raise RuntimeError(f"{symbol} selected SEC filing 缺 accession")
            return value

        def filing_day(row: Mapping[str, Any]) -> pd.Timestamp:
            value = pd.to_datetime(row.get("filingDate"), errors="coerce")
            if pd.isna(value):
                raise RuntimeError(f"{symbol} selected SEC filing 缺 filingDate")
            return pd.Timestamp(value).normalize()

        def form(row: Mapping[str, Any]) -> str:
            return str(row.get("formType") or "").strip().upper()

        def purposes(row: Mapping[str, Any]) -> set[str]:
            return {str(value) for value in row.get("_discoveryPurposes", ()) if str(value)}

        def prefer_base(candidates: Collection[dict[str, Any]]) -> list[dict[str, Any]]:
            by_family: dict[str, list[dict[str, Any]]] = {}
            for row in candidates:
                by_family.setdefault(form(row).removesuffix("/A"), []).append(row)
            selected: list[dict[str, Any]] = []
            for family in sorted(by_family):
                family_rows = by_family[family]
                base = [row for row in family_rows if form(row) == family]
                selected.extend(base or family_rows)
            return selected

        all_rows = list(deduped.values())
        primary_anchor = pd.to_datetime(plan.get("anchorDateDiscoveryOnly"), errors="coerce")
        anchor_ts = None if pd.isna(primary_anchor) else pd.Timestamp(primary_anchor).normalize()
        required_accessions = set(plan.get("requiredAccessions", ()))
        available_by_accession = {accession(row): row for row in all_rows}
        missing_required = sorted(required_accessions - set(available_by_accession))
        if missing_required:
            raise RuntimeError(f"{symbol} required SEC accessions 缺失: {missing_required}")

        status_candidates = [
            row for row in all_rows if form(row) in {"25", "25-NSE"} and "lifecycle_anchor" in purposes(row)
        ]
        if anchor_ts is not None:
            status_candidates.sort(
                key=lambda row: (
                    abs((filing_day(row) - anchor_ts).days),
                    filing_day(row),
                    accession(row),
                )
            )
        else:
            status_candidates.sort(key=lambda row: (filing_day(row), accession(row)), reverse=True)
        required_status_rows = [
            available_by_accession[value]
            for value in sorted(required_accessions)
            if form(available_by_accession[value]) in {"25", "25-NSE"}
            and "lifecycle_anchor" in purposes(available_by_accession[value])
        ]
        required_status_accessions = {accession(row) for row in required_status_rows}
        if len(required_status_accessions) > status_max:
            raise RuntimeError(f"{symbol} required status filings 超过 status_filings_max={status_max}")
        status_selected = [*required_status_rows]
        status_selected.extend(row for row in status_candidates if accession(row) not in required_status_accessions)
        status_selected = status_selected[:status_max]

        k_forms = {"8-K", "8-K/A", "6-K", "6-K/A"}
        k_candidates = [row for row in all_rows if form(row) in k_forms and "lifecycle_anchor" in purposes(row)]
        anchors: list[pd.Timestamp] = []
        if anchor_ts is not None:
            anchors.append(anchor_ts)
        anchors.extend(filing_day(row) for row in status_selected)
        anchors = sorted(set(anchors))
        k_planned: dict[str, dict[str, Any]] = {}
        for anchor in anchors:
            before = prefer_base(
                [row for row in k_candidates if anchor - pd.Timedelta(days=pre_days) <= filing_day(row) <= anchor]
            )
            before.sort(
                key=lambda row: (
                    (anchor - filing_day(row)).days,
                    -filing_day(row).value,
                    accession(row),
                )
            )
            after = prefer_base(
                [row for row in k_candidates if anchor < filing_day(row) <= anchor + pd.Timedelta(days=post_days)]
            )
            after.sort(key=lambda row: (filing_day(row), accession(row)))
            for row in [*before[:pre_per_anchor], *after[:post_per_anchor]]:
                k_planned[accession(row)] = row
        required_k = [
            available_by_accession[value]
            for value in sorted(required_accessions)
            if form(available_by_accession[value]) in k_forms
            and "lifecycle_anchor" in purposes(available_by_accession[value])
        ]
        for row in required_k:
            k_planned[accession(row)] = row

        def nearest_anchor_key(row: Mapping[str, Any]) -> tuple[int, pd.Timestamp, str]:
            distance = min(
                (abs((filing_day(row) - anchor).days) for anchor in anchors),
                default=10**9,
            )
            return distance, filing_day(row), accession(row)

        required_k_accessions = {accession(row) for row in required_k}
        if len(required_k_accessions) > k_max:
            raise RuntimeError(f"{symbol} required K filings 超过 k_filings_max={k_max}")
        k_selected = sorted(required_k, key=nearest_anchor_key)
        k_selected.extend(
            row
            for row in sorted(k_planned.values(), key=nearest_anchor_key)
            if accession(row) not in required_k_accessions
        )
        k_selected = k_selected[:k_max]

        identity_selected: list[dict[str, Any]] = []
        if bool(plan.get("needsIdentityEvidence")):
            external_rows = [row for row in all_rows if "required_external_sec_filing" in purposes(row)]
            external_rows.sort(key=lambda row: (filing_day(row), accession(row)))
            if external_rows and plan.get("requiredStatus") == "non_common":
                identity_selected = external_rows[:identity_max]
            else:
                identity_forms = {
                    str(value).strip().upper() for value in ds_cfg.get("identity_forms", ()) if str(value).strip()
                }
                identity_candidates = prefer_base(
                    [
                        row
                        for row in all_rows
                        if form(row) in identity_forms
                        and purposes(row) & {"identity_ipo", "identity_recent", "required_external_sec_filing"}
                    ]
                )
                registration_forms = {"S-1", "F-1", "424B4"}
                annual_forms = {"10-K", "20-F", "40-F"}
                fallback_forms = {"S-3", "F-3"}
                registration = [
                    row
                    for row in identity_candidates
                    if form(row).removesuffix("/A") in registration_forms and "identity_ipo" in purposes(row)
                ]
                ipo = pd.to_datetime(plan.get("providerIpoDateDiscoveryOnly"), errors="coerce")
                if pd.isna(ipo):
                    registration.sort(key=lambda row: (filing_day(row), accession(row)))
                else:
                    ipo_ts = pd.Timestamp(ipo).normalize()
                    registration.sort(
                        key=lambda row: (
                            abs((filing_day(row) - ipo_ts).days),
                            filing_day(row),
                            accession(row),
                        )
                    )
                annual = [
                    row
                    for row in identity_candidates
                    if form(row).removesuffix("/A") in annual_forms and "identity_recent" in purposes(row)
                ]
                annual.sort(key=lambda row: (filing_day(row), accession(row)), reverse=True)
                identity_selected = [*external_rows, *registration[:1], *annual[:1]]
                if not registration and not annual:
                    fallback = [
                        row
                        for row in identity_candidates
                        if form(row).removesuffix("/A") in fallback_forms and "identity_recent" in purposes(row)
                    ]
                    fallback.sort(key=lambda row: (filing_day(row), accession(row)), reverse=True)
                    identity_selected.extend(fallback[:1])
                unique_identity = {accession(row): row for row in identity_selected}
                identity_selected = [unique_identity[key] for key in sorted(unique_identity)]
                identity_selected = identity_selected[:identity_max]

        tiers = (
            ("status", status_selected, status_max),
            ("issuer_notice", k_selected, k_max),
            ("identity", identity_selected, identity_max),
        )
        selected: list[dict[str, Any]] = []
        selection_counts: dict[str, int] = {}
        for tier, tier_rows, cap in tiers:
            if len(tier_rows) > cap:
                raise RuntimeError(f"{symbol} {tier} selected={len(tier_rows)} > cap={cap}")
            for rank, original in enumerate(tier_rows, start=1):
                row = dict(original)
                row["_selectionTier"] = tier
                row["_selectionRank"] = rank
                row["_selectionPlanSha256"] = plan.get("planSha256")
                selected.append(row)
            selection_counts[tier] = len(tier_rows)
        unique_selected: dict[str, dict[str, Any]] = {}
        for row in selected:
            unique_selected.setdefault(accession(row), row)
        selected = list(unique_selected.values())
        tier_order = {"status": 0, "issuer_notice": 1, "identity": 2}
        selected.sort(
            key=lambda row: (
                tier_order[str(row["_selectionTier"])],
                int(row["_selectionRank"]),
                accession(row),
            )
        )
        selected_accessions = {accession(row) for row in selected}
        missing_required_selected = sorted(required_accessions - selected_accessions)
        if missing_required_selected:
            raise RuntimeError(f"{symbol} required SEC accessions 未被 selector 选中: {missing_required_selected}")
        fmp_index_rows = [row for row in all_rows if not bool(row.get("_externalFallback"))]
        form_counts: dict[str, int] = {}
        for row in fmp_index_rows:
            form_counts[form(row)] = form_counts.get(form(row), 0) + 1
        fmp_index_accessions = {accession(row) for row in fmp_index_rows}
        skipped_accessions = sorted(fmp_index_accessions - selected_accessions)
        audit = {
            "selectorVersion": selector_version,
            "planSha256": plan.get("planSha256"),
            "indexUniqueRowCount": len(fmp_index_rows),
            "indexFormCounts": dict(sorted(form_counts.items())),
            "selectionCounts": selection_counts,
            "plannedAccessions": [accession(row) for row in selected],
            "plannedFilings": [
                {
                    "accession": accession(row),
                    "filingDate": filing_day(row).date().isoformat(),
                    "formType": form(row),
                    "tier": row["_selectionTier"],
                    "rank": row["_selectionRank"],
                    "discoveryPurposes": sorted(purposes(row)),
                }
                for row in selected
            ],
            "skippedIndexRowCount": len(skipped_accessions),
            "skippedAccessions": skipped_accessions,
            "capViolationCount": 0,
        }
        return selected, audit

    def _fetch_one_sec_lifecycle(
        self,
        symbol: str,
        ds_cfg: dict,
        *,
        plan: Mapping[str, Any],
    ) -> tuple[pd.DataFrame, dict[str, bytes], dict[str, Any]]:
        from data.pipeline.sources.fmp.lifecycle import parse_sec_lifecycle_events

        index_rows: list[dict[str, Any]] = []
        index_audits: list[dict[str, Any]] = []
        for query_plan in plan.get("indexQueries", ()):
            rows, query_audit = self._fetch_sec_filing_rows(
                symbol,
                ds_cfg,
                date_from=str(query_plan["from"]),
                date_to=str(query_plan["to"]),
                purpose=str(query_plan["purpose"]),
            )
            index_rows.extend(rows)
            index_audits.append(query_audit)
        filings, selection_audit = self._select_sec_filing_rows(
            symbol,
            index_rows,
            plan,
            ds_cfg,
        )
        selection_audit["indexQueries"] = index_audits
        selection_audit["indexRequestCount"] = sum(int(value.get("indexRequestCount", 0)) for value in index_audits)
        selection_audit["indexRowCount"] = sum(int(value.get("indexRowCount", 0)) for value in index_audits)
        selection_audit["downloadedAccessions"] = []
        selection_audit["downloadedSourceSha256"] = {}
        selection_audit["downloadedFilingMetadataSha256"] = {}
        selection_audit["documentResolutionAudit"] = {}
        selection_audit["emittedEventKeys"] = []
        selection_audit["secPrimaryDocumentRequestCount"] = 0
        selection_audit["secResolverIndexRequestCount"] = 0
        selection_audit["secBytesRequestCount"] = 0
        if not filings:
            selection_audit["stopReason"] = "empty_evidence"
            return pd.DataFrame(), {}, selection_audit

        records: list[dict[str, Any]] = []
        source_bytes: dict[str, bytes] = {}
        sec_sleep = float(ds_cfg.get("sec_sleep", 0.12))
        sec_min_interval = float(ds_cfg.get("sec_min_request_interval", 0.125))
        source_bytes_dir = str(ds_cfg.get("source_bytes_dir", "source_bytes")).strip()
        resolver_version = str(
            ds_cfg.get(
                "document_url_resolver_version",
                _DEFAULT_DOCUMENT_URL_RESOLVER_VERSION,
            )
        ).strip()
        if not resolver_version:
            raise RuntimeError("SEC document_url_resolver_version 为空")
        fetched_at = datetime.now(UTC).isoformat()
        for index, filing in enumerate(filings):
            provider_metadata = {key: value for key, value in filing.items() if not key.startswith("_")}
            metadata_sha = _json_sha256(provider_metadata)
            filing_accession = self._filing_accession(filing)
            if filing_accession is None:
                raise RuntimeError(f"{symbol} selected filing 缺 accession")
            final_link = str(filing.get("finalLink") or "").strip()
            resolution_audit: dict[str, Any]
            if not final_link:
                provider_index_url = str(filing.get("link") or "").strip()
                link_accession = self._filing_accession({"link": provider_index_url})
                if (
                    not provider_index_url
                    or not _is_sec_https_url(provider_index_url)
                    or link_accession != filing_accession
                ):
                    raise RuntimeError(
                        f"{symbol} filing {filing_accession} 缺 exact SEC finalLink，"
                        "且 provider link 不是同 accession SEC filing index"
                    )
                resolver_index_bytes = fetch_sec_submission_bytes(
                    provider_index_url,
                    user_agent_env=str(ds_cfg.get("sec_user_agent_env", "SEC_USER_AGENT")),
                    max_retries=int(ds_cfg.get("sec_max_retries", 6)),
                    timeout=int(ds_cfg.get("sec_timeout", 90)),
                    max_bytes=int(ds_cfg.get("sec_max_bytes", 64 * 1024 * 1024)),
                    min_request_interval=sec_min_interval,
                    required_archive_root_url=provider_index_url,
                )
                selection_audit["secResolverIndexRequestCount"] += 1
                selection_audit["secBytesRequestCount"] += 1
                resolved = _resolve_sec_primary_document_from_index(
                    filing,
                    provider_index_url,
                    resolver_index_bytes,
                )
                resolver_index_sha = hashlib.sha256(resolver_index_bytes).hexdigest()
                source_bytes[resolver_index_sha] = resolver_index_bytes
                final_link = str(resolved["resolvedPrimaryUrl"])
                resolution_audit = {
                    "resolutionMethod": "sec_filing_index_seq1",
                    "documentUrlResolverVersion": resolver_version,
                    "providerIndexUrl": provider_index_url,
                    "providerMetadataSha256": metadata_sha,
                    "resolverIndexSha256": resolver_index_sha,
                    "resolverIndexBytesRelpath": (f"{source_bytes_dir}/{resolver_index_sha}.txt"),
                    "resolverIndexByteCount": len(resolver_index_bytes),
                    **resolved,
                }
            else:
                direct_audit = _audit_direct_sec_document(filing, final_link)
                final_link = str(direct_audit["resolvedPrimaryUrl"])
                resolution_audit = {
                    "resolutionMethod": "fmp_final_link",
                    "documentUrlResolverVersion": resolver_version,
                    "providerIndexUrl": str(filing.get("link") or "").strip() or None,
                    "providerMetadataSha256": metadata_sha,
                    "resolverIndexSha256": None,
                    "resolverIndexBytesRelpath": None,
                    "resolverIndexByteCount": 0,
                    **direct_audit,
                }
            submission = fetch_sec_submission_bytes(
                final_link,
                user_agent_env=str(ds_cfg.get("sec_user_agent_env", "SEC_USER_AGENT")),
                max_retries=int(ds_cfg.get("sec_max_retries", 6)),
                timeout=int(ds_cfg.get("sec_timeout", 90)),
                max_bytes=int(ds_cfg.get("sec_max_bytes", 64 * 1024 * 1024)),
                min_request_interval=sec_min_interval,
                required_archive_root_url=final_link,
            )
            selection_audit["secPrimaryDocumentRequestCount"] += 1
            selection_audit["secBytesRequestCount"] += 1
            filing_for_parser = dict(filing)
            filing_for_parser["symbol"] = symbol
            filing_for_parser["finalLink"] = final_link
            parsed = parse_sec_lifecycle_events(filing_for_parser, submission)
            selection_tier = str(filing.get("_selectionTier") or "")
            if selection_tier == "identity":
                parsed = [event for event in parsed if event.event_type == "security_classification"]
            elif not parsed:
                raise RuntimeError(f"{symbol} filing {self._filing_accession(filing)} parser 返回空")
            evidence_sha = hashlib.sha256(submission).hexdigest()
            source_bytes[evidence_sha] = submission
            resolution_audit.update(
                {
                    "primarySha256": evidence_sha,
                    "primaryBytesRelpath": (f"{source_bytes_dir}/{evidence_sha}.txt"),
                    "primaryByteCount": len(submission),
                }
            )
            selection_audit["downloadedAccessions"].append(filing_accession)
            selection_audit["downloadedSourceSha256"][filing_accession] = evidence_sha
            selection_audit["downloadedFilingMetadataSha256"][filing_accession] = metadata_sha
            selection_audit["documentResolutionAudit"][filing_accession] = resolution_audit
            for event in parsed:
                record = event.to_record()
                if record.get("source_sha256") != evidence_sha:
                    raise RuntimeError(f"{symbol} filing {self._filing_accession(filing)} parser SHA 不一致")
                record["source_bytes_relpath"] = f"{source_bytes_dir}/{evidence_sha}.txt"
                record["filing_metadata_sha256"] = metadata_sha
                record["source_fetched_at_utc"] = fetched_at
                record["document_selection_rule_version"] = str(
                    ds_cfg.get("selector_version", "sec-lifecycle-selector-v2")
                )
                record["document_selection_plan_sha256"] = str(
                    filing.get("_selectionPlanSha256") or plan.get("planSha256") or ""
                )
                record["selection_tier"] = str(filing.get("_selectionTier") or "")
                record["selection_rank"] = int(filing.get("_selectionRank") or 0)
                records.append(record)
            if sec_sleep and index < len(filings) - 1:
                time.sleep(sec_sleep)

        frame = pd.DataFrame.from_records(records)
        if frame.empty:
            selection_audit["stopReason"] = "parser_empty"
            return frame, source_bytes, selection_audit
        required = {str(value).strip() for value in ds_cfg.get("required_raw_fields", ()) if str(value).strip()}
        missing = sorted(required - set(frame.columns))
        if missing:
            raise RuntimeError(f"{symbol} SEC lifecycle parser 缺字段: {missing}")
        frame["symbol"] = frame["symbol"].astype("string").str.strip().str.upper()
        frame["ann_date"] = pd.to_datetime(frame["ann_date"], errors="coerce").dt.normalize()
        if frame["ann_date"].isna().any():
            raise RuntimeError(f"{symbol} SEC lifecycle 含不可分区的空 ann_date")
        if frame["symbol"].ne(symbol).any():
            raise RuntimeError(f"{symbol} SEC lifecycle parser symbol 不一致")
        dedup_keys = ["symbol", "source_accession", "event_type"]
        frame = frame.sort_values(
            ["ann_date", "source_accession", "event_type"],
            kind="mergesort",
        )
        frame = frame.drop_duplicates(dedup_keys, keep="last").reset_index(drop=True)
        selection_audit["emittedEventKeys"] = [
            {
                "symbol": str(row.symbol),
                "source_accession": str(row.source_accession),
                "event_type": str(row.event_type),
            }
            for row in frame[dedup_keys].sort_values(dedup_keys, kind="mergesort").itertuples(index=False)
        ]
        selection_audit["stopReason"] = "selected_documents_complete"
        selection_audit["rawRecordCount"] = len(frame)
        return frame, source_bytes, selection_audit

    def _fetch_sec_lifecycle(
        self,
        name: str,
        ds_cfg: dict,
        skip_check,
    ) -> Iterator[FetchResult]:
        from data.pipeline.sources.fmp.lifecycle import EXTRACTION_RULE_VERSION

        user_agent_env = str(ds_cfg.get("sec_user_agent_env", "SEC_USER_AGENT")).strip()
        if not os.environ.get(user_agent_env, "").strip():
            raise RuntimeError(f"SEC lifecycle 要求环境变量 {user_agent_env} 提供 User-Agent")
        workers = int(ds_cfg.get("symbol_workers", 1))
        if not 1 <= workers <= 4:
            raise ValueError("SEC lifecycle symbol_workers 必须在 1..4")
        if float(ds_cfg.get("sec_min_request_interval", 0.125)) < 0.125:
            raise ValueError("SEC lifecycle sec_min_request_interval 不得小于 0.125 秒")

        date_from, date_to = self._resolve_date_range(ds_cfg, None)
        candidates, candidate_audit = self._load_sec_lifecycle_candidates(ds_cfg)
        query_plans = self._build_sec_symbol_query_plans(
            ds_cfg,
            candidates,
            candidate_audit,
            date_from=date_from,
            date_to=date_to,
        )
        required_statuses = {
            str(symbol).strip().upper(): str(status).strip()
            for symbol, status in (ds_cfg.get("required_candidate_statuses", {}) or {}).items()
        }
        required_symbols = sorted(self._configured_symbols(ds_cfg.get("required_symbols", ())) | set(required_statuses))
        selector_keys = (
            "selector_version",
            "document_url_resolver_version",
            "discovery_anchor_pre_days",
            "discovery_anchor_post_days",
            "status_filings_max",
            "k_anchor_pre_days",
            "k_anchor_post_days",
            "k_pre_per_anchor",
            "k_post_per_anchor",
            "k_filings_max",
            "identity_filings_max",
            "identity_recent_days",
            "required_discovery_anchors",
            "required_accessions",
            "required_external_sec_filings",
            "filing_page_limit",
            "filing_max_pages",
            "symbol_workers",
            "sec_min_request_interval",
        )
        selector_config = {key: ds_cfg.get(key) for key in selector_keys}
        symbol_query_from = {
            symbol: min(
                (str(value["from"]) for value in plan.get("indexQueries", ())),
                default=date_from,
            )
            for symbol, plan in query_plans.items()
        }
        manifest = {
            "status": "RUNNING",
            "qualityStatus": "RUNNING",
            "dataset": name,
            "source": "fmp+sec",
            "endpoint": str(ds_cfg.get("endpoint", "sec-filings-search/symbol")),
            "queryFrom": date_from,
            "queryTo": date_to,
            "universeDataset": ds_cfg.get("universe_dataset", "us_acs_info"),
            "universeSymbols": candidates,
            "universeSymbolCount": len(candidates),
            "universeSha256": _symbol_set_sha256(candidates),
            "candidateCount": candidate_audit["candidateCount"],
            "candidateSha256": candidate_audit["candidateSha256"],
            "sourceUniverseSymbolCount": candidate_audit["sourceUniverseSymbolCount"],
            "sourceUniverseSha256": candidate_audit["sourceUniverseSha256"],
            "candidateDiscovery": candidate_audit,
            "requiredSymbols": required_symbols,
            "requiredCandidateStatuses": required_statuses,
            "requiredRawFields": [
                str(value).strip() for value in ds_cfg.get("required_raw_fields", ()) if str(value).strip()
            ],
            "lifecycleForms": sorted({str(value).strip().upper() for value in ds_cfg.get("lifecycle_forms", ())}),
            "identityForms": sorted({str(value).strip().upper() for value in ds_cfg.get("identity_forms", ())}),
            "identityFilingsPerForm": int(ds_cfg.get("identity_filings_per_form", 1)),
            "extractionRuleVersion": EXTRACTION_RULE_VERSION,
            "selectorVersion": str(ds_cfg.get("selector_version", "sec-lifecycle-selector-v2")),
            "documentUrlResolverVersion": str(
                ds_cfg.get(
                    "document_url_resolver_version",
                    _DEFAULT_DOCUMENT_URL_RESOLVER_VERSION,
                )
            ),
            "selectorConfig": selector_config,
            "selectorConfigSha256": _json_sha256(selector_config),
            "symbolQueryPlans": query_plans,
            "symbolQueryPlansSha256": _json_sha256(query_plans),
            "sourceBytesDir": str(ds_cfg.get("source_bytes_dir", "source_bytes")),
            "startedAt": datetime.now(UTC).isoformat(),
            "symbolQueryFrom": symbol_query_from,
            "symbolFetchAudit": {},
        }
        yield FetchResult(
            pd.DataFrame(),
            year=None,
            dataset=name,
            metadata={
                "universe_manifest": manifest,
                "sidecars": {"fetch_manifest.json": manifest},
            },
        )

        todo = self._filter_pending(candidates, name, skip_check)
        existing_symbols: set[str] = set()
        dataset_dir = self.cache_root / name
        if dataset_dir.is_dir():
            for path in sorted(dataset_dir.glob("*.parquet")):
                try:
                    int(path.stem)
                except ValueError:
                    continue
                frame = pd.read_parquet(path, columns=["symbol"])
                existing_symbols.update(
                    str(value).strip().upper() for value in frame["symbol"].dropna() if str(value).strip()
                )
        logger.info(
            "%s: candidates=%d todo=%d workers=%d from=%s to=%s",
            name,
            len(candidates),
            len(todo),
            workers,
            date_from,
            date_to,
        )

        def fetch_symbol(symbol: str) -> FetchResult:
            try:
                frame, evidence, selection_audit = self._fetch_one_sec_lifecycle(
                    symbol,
                    ds_cfg,
                    plan=query_plans[symbol],
                )
                return FetchResult(
                    frame,
                    year=None,
                    dataset=name,
                    metadata={
                        "symbol": symbol,
                        "empty": bool(frame.empty),
                        "had_existing_data": symbol in existing_symbols,
                        "source_bytes": evidence,
                        "selection_audit": selection_audit,
                    },
                )
            except Exception as exc:
                message = mask_key(str(exc))
                logger.error("%s: %s", symbol, message)
                return FetchResult(
                    pd.DataFrame(),
                    year=None,
                    dataset=name,
                    metadata={"symbol": symbol, "error": message},
                )

        if workers == 1:
            for symbol in todo:
                yield fetch_symbol(symbol)
            return

        from concurrent.futures import ThreadPoolExecutor, as_completed

        pool = ThreadPoolExecutor(max_workers=workers)
        futures = {pool.submit(fetch_symbol, symbol): symbol for symbol in todo}
        try:
            for future in as_completed(futures):
                yield future.result()
        finally:
            pool.shutdown(wait=True, cancel_futures=True)

    # ── symbol_eod: us_acs_eod ─────────────────────────────

    def _fetch_symbol_eod(
        self,
        name: str,
        ds_cfg: dict,
        skip_check,
        incremental_start: str | None,
        *,
        incremental_starts: Mapping[str, str] | None = None,
        existing_symbols: Collection[str] = (),
    ) -> Iterator[FetchResult]:
        symbols = self._load_universe(ds_cfg)
        endpoint = str(ds_cfg.get("endpoint", "historical-price-eod/full")).strip()
        if not endpoint:
            raise ValueError("symbol_eod 缺 endpoint")
        window_years = ds_cfg.get("symbol_window_years", 12)
        workers = ds_cfg.get("symbol_workers", 1)
        sleep = ds_cfg.get("sleep", 0.15)
        date_from, date_to = self._resolve_date_range(ds_cfg, incremental_start)
        required_raw_fields = tuple(
            dict.fromkeys(str(field).strip() for field in ds_cfg.get("required_raw_fields", []) if str(field).strip())
        )
        required_finite_fields = tuple(
            dict.fromkeys(
                str(field).strip() for field in ds_cfg.get("required_finite_fields", []) if str(field).strip()
            )
        )

        symbol_starts = {
            str(symbol).strip().upper(): str(value)
            for symbol, value in (incremental_starts or {}).items()
            if str(symbol).strip() and str(value).strip()
        }
        explicit_universe = self._explicit_universe(ds_cfg)
        manifest = {
            "status": "RUNNING",
            "dataset": name,
            "source": "fmp",
            "endpoint": endpoint,
            "queryFrom": date_from,
            "queryTo": date_to,
            "universeDataset": ds_cfg.get("universe_dataset", "us_acs_info"),
            "universeSymbols": symbols,
            "universeSymbolCount": int(len(symbols)),
            "universeSha256": _symbol_set_sha256(symbols),
            "explicitUniverse": explicit_universe,
            "requiredSymbols": [str(symbol).strip().upper() for symbol in ds_cfg.get("required_symbols", [])],
            "requiredRawFields": list(required_raw_fields),
            "requiredFiniteFields": list(required_finite_fields),
            "startedAt": datetime.now(UTC).isoformat(),
            "symbolWindowYears": int(window_years),
            "perSymbolIncremental": bool(symbol_starts),
            "symbolQueryFrom": {symbol: symbol_starts.get(symbol, date_from) for symbol in symbols},
        }
        if ds_cfg.get("emit_fetch_manifest") or ds_cfg.get("require_complete_universe"):
            yield FetchResult(
                pd.DataFrame(),
                year=None,
                dataset=name,
                metadata={
                    "universe_manifest": manifest,
                    "sidecars": {"fetch_manifest.json": manifest},
                },
            )

        todo = self._filter_pending(symbols, name, skip_check)
        logger.info("%s: universe=%d todo=%d from=%s to=%s", name, len(symbols), len(todo), date_from, date_to)

        yield from self._iter_symbols(
            todo,
            name,
            workers,
            sleep,
            fetch_fn=lambda sym: self._fetch_one_eod(
                sym,
                symbol_starts.get(sym, date_from),
                date_to,
                window_years,
                endpoint=endpoint,
                required_fields=required_raw_fields,
            ),
            existing_symbols=existing_symbols,
        )

    def _fetch_one_eod(
        self,
        symbol: str,
        date_from: str,
        date_to: str,
        window_years: int,
        *,
        endpoint: str = "historical-price-eod/full",
        required_fields: Collection[str] = (),
    ) -> pd.DataFrame:
        request_symbol = str(symbol).strip().upper()
        if not request_symbol:
            raise ValueError("EOD 请求 symbol 为空")
        frames: list[pd.DataFrame] = []
        for window_start, window_end in _iter_date_windows(date_from, date_to, window_years=window_years):
            data = request(
                endpoint,
                {"symbol": symbol, "from": window_start, "to": window_end},
                max_retries=8,
                timeout=90,
            )
            if not isinstance(data, list):
                raise RuntimeError(f"{request_symbol} {endpoint} 必须返回 list，实际 {type(data).__name__}")
            rows = data
            if not rows:
                continue
            if any(not isinstance(row, Mapping) for row in rows):
                raise RuntimeError(f"{request_symbol} {endpoint} 含非对象记录")
            if len(rows) >= 5000:
                raise RuntimeError(
                    f"{request_symbol} {window_start}..{window_end} 返回 {len(rows)} 行, "
                    "疑似触发 FMP 单次上限; 请调小 symbol_window_years"
                )
            chunk = pd.json_normalize(rows)
            missing_required = sorted(set(required_fields) - set(chunk.columns))
            if missing_required:
                raise RuntimeError(
                    f"{request_symbol} {endpoint} {window_start}..{window_end} 缺必需 raw 字段: {missing_required}"
                )
            if "date" not in chunk.columns:
                raise RuntimeError(f"{request_symbol} {endpoint} {window_start}..{window_end} 缺 date")
            parsed_dates = pd.to_datetime(chunk["date"], errors="raise").dt.normalize()
            outside = ~parsed_dates.between(
                pd.Timestamp(window_start),
                pd.Timestamp(window_end),
            )
            if outside.any():
                bad_dates = parsed_dates.loc[outside].dt.date.astype(str).head(20).tolist()
                raise RuntimeError(f"{request_symbol} {endpoint} provider 日期越界: {bad_dates}")
            chunk["date"] = parsed_dates
            if "symbol" not in chunk.columns:
                chunk["symbol"] = request_symbol
            provider_symbols = chunk["symbol"].astype("string").str.strip().str.upper()
            if provider_symbols.isna().any() or provider_symbols.ne(request_symbol).any():
                bad = sorted(provider_symbols.dropna().astype(str).unique())[:20]
                raise RuntimeError(f"{request_symbol} {endpoint} provider symbol 不匹配: {bad}")
            chunk["symbol"] = request_symbol
            frames.append(chunk)

        if not frames:
            return pd.DataFrame()
        df = pd.concat(frames, ignore_index=True, sort=False)
        if "symbol" not in df.columns:
            df["symbol"] = request_symbol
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
        *,
        incremental_starts: Mapping[str, str] | None = None,
    ) -> Iterator[FetchResult]:
        symbols = self._load_universe()
        workers = ds_cfg.get("symbol_workers", 1)
        sleep = ds_cfg.get("sleep", 0.15)
        date_from, date_to = self._resolve_date_range(ds_cfg, incremental_start)
        # 逐标的起点 (pipeline.per_symbol_heal_starts); 不在其中的 symbol (无数据的新增) 用 date_from
        symbol_starts = {
            str(symbol).strip().upper(): str(value)
            for symbol, value in (incremental_starts or {}).items()
            if str(symbol).strip() and str(value).strip()
        }

        todo = self._filter_pending(symbols, name, skip_check)
        logger.info(
            "%s: universe=%d todo=%d from=%s to=%s per_symbol_starts=%d",
            name, len(symbols), len(todo), date_from, date_to, len(symbol_starts),
        )

        # historical-market-capitalization 单次最多返回 row_cap 条 (实测 5000), 超出部分
        # **静默丢弃最早的那些**, 不报错也不给游标。实测全库 7,865 只标的无一超过 5,000 行,
        # 其中 1,917 只恰好 5,000 行、1,664 只起点同为 2006-08-22 —— 全是被这个上限削掉的
        # 历史。因此必须按日期窗分段拉, 每窗行数远小于上限。
        window_days = int(ds_cfg.get("symbol_window_days", 0))
        row_cap = int(ds_cfg.get("symbol_row_cap", 5000))
        if row_cap <= 0:
            raise ValueError("symbol_row_cap 必须为正整数")

        yield from self._iter_symbols(
            todo,
            name,
            workers,
            sleep,
            fetch_fn=lambda sym: self._fetch_one_mkt_cap(
                sym,
                symbol_starts.get(str(sym).strip().upper(), date_from),
                date_to,
                window_days=window_days,
                row_cap=row_cap,
            ),
        )

    def _fetch_one_mkt_cap(
        self,
        symbol: str,
        date_from: str,
        date_to: str,
        *,
        window_days: int = 0,
        row_cap: int = 5000,
    ) -> pd.DataFrame:
        """逐标的市值; window_days > 0 时按日期窗分段, 规避 provider 的静默行数截断。"""
        windows = (
            _iter_day_windows(date_from, date_to, window_days=window_days)
            if window_days > 0
            else [(date_from, date_to)]
        )
        frames: list[pd.DataFrame] = []
        for window_from, window_to in windows:
            resp = request(
                "historical-market-capitalization",
                {"symbol": symbol, "from": window_from, "to": window_to},
            )
            rows = resp if isinstance(resp, list) else []
            if not rows:
                continue
            if len(rows) >= row_cap:
                # 窗内仍撞上限 = 窗口太宽, 早段已被静默丢弃。宁可失败也不落残缺数据。
                raise RuntimeError(
                    f"us_acs_mkt_cap {symbol} 窗口 {window_from}..{window_to} 返回 "
                    f"{len(rows)} 行 >= row_cap {row_cap}, 早段已被 provider 静默截断; "
                    f"请调小 symbol_window_days"
                )
            frames.append(pd.DataFrame(rows))
        if not frames:
            return pd.DataFrame()
        df = pd.concat(frames, ignore_index=True)
        if "date" in df.columns:
            df["date"] = pd.to_datetime(df["date"], errors="coerce")
            df = df.dropna(subset=["date"])
        if "symbol" not in df.columns:
            df["symbol"] = symbol
        # 相邻窗边界可能重叠, 同 (symbol, date) 去重后再交给上层
        if {"symbol", "date"} <= set(df.columns):
            df = df.drop_duplicates(subset=["symbol", "date"], keep="last")
        return df

    # ── symbol_event: us_acs_dividend_event ────────────────

    def _fetch_calendar_event(
        self,
        name: str,
        ds_cfg: dict,
        incremental_start: str | None,
    ) -> Iterator[FetchResult]:
        """按短日期窗拉取全市场稀疏事件，避免 provider 长区间静默截断。"""
        endpoint = str(ds_cfg.get("endpoint", "")).strip()
        if not endpoint:
            raise ValueError("calendar_event 缺 endpoint")
        date_from, date_to = self._resolve_date_range(ds_cfg, incremental_start)
        window_days = int(ds_cfg.get("calendar_window_days", 30))
        row_cap = int(ds_cfg.get("calendar_window_row_cap", 950))
        if row_cap <= 0:
            raise ValueError("calendar_window_row_cap 必须为正整数")
        windows = _iter_day_windows(date_from, date_to, window_days=window_days)
        required_fields = tuple(
            dict.fromkeys(str(field).strip() for field in ds_cfg.get("required_raw_fields", ()) if str(field).strip())
        )
        date_col = str(ds_cfg.get("date_col", "date")).strip()
        date_fields = tuple(
            dict.fromkeys(str(field).strip() for field in ds_cfg.get("date_fields", (date_col,)) if str(field).strip())
        )
        numeric_fields = tuple(
            dict.fromkeys(str(field).strip() for field in ds_cfg.get("numeric_fields", ()) if str(field).strip())
        )
        filter_to_universe = bool(ds_cfg.get("filter_to_universe", False))
        universe_symbols = set(self._load_universe(ds_cfg)) if filter_to_universe else set()

        workers = int(ds_cfg.get("calendar_workers", 1))
        if workers <= 0 or workers > 8:
            raise ValueError("calendar_workers 必须在 1..8")

        extra_params = dict(ds_cfg.get("extra_params", {}))

        window_max_pages = int(ds_cfg.get("calendar_window_max_pages", 0))

        def fetch_window(window: tuple[str, str]) -> tuple[pd.DataFrame, dict[str, object]]:
            window_from, window_to = window
            base_window_params = dict(extra_params)
            base_window_params["from"] = window_from
            base_window_params["to"] = window_to
            if window_max_pages <= 0:
                rows = request(
                    endpoint,
                    base_window_params,
                    max_retries=8,
                    timeout=90,
                )
                if not isinstance(rows, list):
                    raise RuntimeError(f"{endpoint} {window_from}..{window_to} 必须返回 list，实际 {type(rows).__name__}")
                if len(rows) >= row_cap:
                    raise RuntimeError(
                        f"{endpoint} {window_from}..{window_to} 返回 {len(rows)} 行，"
                        f"达到安全上限 {row_cap}，拒绝可能被截断的窗口"
                    )
            else:
                # 窗内分页: 单窗容量可能超过 provider 的 limit 上限 (实测某些日期
                # 单日 8-A12B 就超 1000 份), 必须翻到短页才能证明该窗完整。
                page_size = int(base_window_params.get("limit", row_cap) or row_cap)
                rows = []
                page_complete = False
                for page_index in range(window_max_pages):
                    page_params = dict(base_window_params)
                    page_params["page"] = page_index
                    chunk = request(
                        endpoint,
                        page_params,
                        max_retries=8,
                        timeout=90,
                    )
                    if not isinstance(chunk, list):
                        raise RuntimeError(
                            f"{endpoint} {window_from}..{window_to} page={page_index} "
                            f"必须返回 list，实际 {type(chunk).__name__}"
                        )
                    rows.extend(chunk)
                    if len(chunk) < page_size:
                        page_complete = True
                        break
                if not page_complete:
                    raise RuntimeError(
                        f"{endpoint} {window_from}..{window_to} 连续 {window_max_pages} 页"
                        f"均为满页 (page_size={page_size})，无法证明该窗完整"
                    )
            if any(not isinstance(row, Mapping) for row in rows):
                raise RuntimeError(f"{endpoint} {window_from}..{window_to} 含非对象记录")
            stats: dict[str, object] = {
                "from": window_from,
                "to": window_to,
                "rows": len(rows),
                "providerRows": len(rows),
            }
            if not rows:
                stats.update({"universeRows": 0, "excludedRows": 0})
                return pd.DataFrame(columns=list(required_fields)), stats
            frame = pd.json_normalize(rows)
            missing = sorted(set(required_fields) - set(frame.columns))
            if missing:
                raise RuntimeError(f"{endpoint} {window_from}..{window_to} 缺必需 raw 字段: {missing}")
            if date_col not in frame.columns:
                raise RuntimeError(f"{endpoint} {window_from}..{window_to} 缺 date_col={date_col}")
            for field_name in date_fields:
                if field_name not in frame.columns:
                    continue
                source = frame[field_name]
                nonblank = source.notna() & source.astype("string").str.strip().ne("")
                parsed = pd.to_datetime(source.where(nonblank), errors="coerce").dt.normalize()
                invalid_nonblank = nonblank & parsed.isna()
                missing_required = parsed.isna() if field_name == date_col else pd.Series(False, index=source.index)
                if invalid_nonblank.any() or missing_required.any():
                    examples = source.loc[invalid_nonblank | missing_required].astype(str).head(20).tolist()
                    raise RuntimeError(f"{endpoint} {window_from}..{window_to} {field_name} 含无效/空日期: {examples}")
                frame[field_name] = parsed
            # provider 的 to 边界行为分两种: 窗内有记录时 to 生效但有 +1 日溢出;
            # 窗内无记录时该 endpoint 不返回空, 而是返回其后首批可用记录 (溢出无界)。
            # window_filter_out_of_range 显式声明后按窗口裁剪 —— 窗口连续 + 主键去重
            # 使裁剪无损 (被裁掉的记录必然落在它自己的窗口内), 且行数上限守卫仍然
            # 保护"窗内记录被 limit 截断"这一真正的完整性风险。
            slack = int(ds_cfg.get("window_overflow_tolerance_days", 0))
            if slack < 0:
                raise ValueError("window_overflow_tolerance_days 不得为负")
            outside = ~frame[date_col].between(
                pd.Timestamp(window_from),
                pd.Timestamp(window_to) + pd.Timedelta(days=slack),
            )
            if outside.any():
                if bool(ds_cfg.get("window_filter_out_of_range", False)):
                    stats["outOfWindowRowsDropped"] = int(outside.sum())
                    frame = frame.loc[~outside].copy()
                else:
                    examples = frame.loc[outside, date_col].dt.date.astype(str).head(20).tolist()
                    raise RuntimeError(f"{endpoint} provider 日期越界: {examples}")
            if "symbol" in frame.columns:
                frame["symbol"] = frame["symbol"].astype("string").str.strip().str.upper()
                if frame["symbol"].isna().any() or frame["symbol"].eq("").any():
                    raise RuntimeError(f"{endpoint} 含空 symbol")
            elif filter_to_universe:
                raise RuntimeError(f"{endpoint} 开启 filter_to_universe 但缺 symbol")
            if filter_to_universe:
                frame = frame.loc[frame["symbol"].isin(universe_symbols)].copy()
            stats["universeRows"] = int(len(frame))
            stats["excludedRows"] = int(len(rows) - len(frame))
            for field_name in numeric_fields:
                if field_name not in frame.columns:
                    continue
                source = frame[field_name]
                nonblank = source.notna() & source.astype("string").str.strip().ne("")
                numeric = pd.to_numeric(source, errors="coerce")
                if numeric.loc[nonblank].isna().any() or numeric.isna().any():
                    examples = source.loc[numeric.isna()].astype(str).head(20).tolist()
                    raise RuntimeError(f"{endpoint} {field_name} 含非数值/空值: {examples}")
                frame[field_name] = numeric.astype("float64")
            return frame, stats

        if workers == 1:
            fetched = map(fetch_window, windows)
            pool = None
        else:
            from concurrent.futures import ThreadPoolExecutor

            pool = ThreadPoolExecutor(max_workers=workers)
            fetched = pool.map(fetch_window, windows)
        frames: list[pd.DataFrame] = []
        window_stats: list[dict[str, object]] = []
        try:
            for index, (frame, stats) in enumerate(fetched, start=1):
                window_stats.append(stats)
                if not frame.empty:
                    frames.append(frame)
                logger.info(
                    "%s: window %d/%d %s..%s rows=%d",
                    name,
                    index,
                    len(windows),
                    stats["from"],
                    stats["to"],
                    stats["rows"],
                )
        finally:
            if pool is not None:
                pool.shutdown(wait=True, cancel_futures=True)

        if frames:
            combined = pd.concat(frames, ignore_index=True, sort=False)
        else:
            combined = pd.DataFrame(columns=list(required_fields))
        dedup_keys = list(ds_cfg.get("dedup_keys") or ())
        if bool(ds_cfg.get("drop_exact_duplicates", False)):
            # 窗内分页会让同一条记录跨页重复返回 (provider 排序不稳定)。整行完全
            # 相同即同一事实, 去重无损; 键相同但其他字段不同的仍然 fail-closed。
            before_exact = len(combined)
            combined = combined.drop_duplicates(ignore_index=True)
            dropped_exact_rows = before_exact - len(combined)
            if dropped_exact_rows:
                logger.info(
                    "%s: 丢弃跨页完全重复行 %d 条",
                    name,
                    dropped_exact_rows,
                )
        if dedup_keys and combined.duplicated(dedup_keys).any():
            sample = combined.loc[combined.duplicated(dedup_keys, keep=False), dedup_keys].head(20)
            raise RuntimeError(f"{endpoint} 跨窗口事件键重复: {sample.to_dict('records')}")
        if bool(ds_cfg.get("require_nonempty", False)) and combined.empty:
            raise RuntimeError(f"{endpoint} {date_from}..{date_to} 返回空历史")
        symbol_count = int(combined["symbol"].nunique()) if "symbol" in combined.columns else 0
        type_counts = {
            str(key): int(value)
            for key, value in combined.get("splitType", pd.Series(dtype="string")).value_counts().sort_index().items()
        }
        manifest = {
            "status": "PASS",
            "qualityStatus": "PASS",
            "dataset": name,
            "source": "fmp",
            "endpoint": endpoint,
            "queryFrom": date_from,
            "queryTo": date_to,
            "requestShape": "contiguous non-overlapping calendar windows",
            "calendarWindowDays": window_days,
            "calendarWindowRowCap": row_cap,
            "calendarWorkers": workers,
            "windowCount": len(windows),
            "windowStats": window_stats,
            "providerRecordCount": int(sum(int(item["providerRows"]) for item in window_stats)),
            "rawRecordCount": int(len(combined)),
            "rawSymbolCount": symbol_count,
            "filterToUniverse": filter_to_universe,
            "universeCount": len(universe_symbols) if filter_to_universe else None,
            "universeSha256": _symbol_set_sha256(universe_symbols) if filter_to_universe else None,
            "excludedRecordCount": int(sum(int(item["excludedRows"]) for item in window_stats)),
            "eventTypeCounts": type_counts,
            "completedAt": datetime.now(UTC).isoformat(),
        }
        sort_columns = [column for column in (date_col, "symbol") if column in combined.columns]
        if sort_columns:
            combined = combined.sort_values(sort_columns).reset_index(drop=True)
        yield FetchResult(
            combined,
            year=None,
            dataset=name,
            metadata={"sidecars": {"fetch_manifest.json": manifest}},
        )

    def _fetch_symbol_event(
        self,
        name: str,
        ds_cfg: dict,
        skip_check,
        incremental_start: str | None,
    ) -> Iterator[FetchResult]:
        symbols = self._load_universe(ds_cfg)
        endpoint = str(ds_cfg.get("endpoint", "")).strip()
        if not endpoint:
            raise ValueError("symbol_event 缺 endpoint")
        workers = int(ds_cfg.get("symbol_workers", 1))
        sleep = float(ds_cfg.get("sleep", 0.15))
        date_from, date_to = self._resolve_date_range(ds_cfg, incremental_start)
        required_raw_fields = tuple(
            dict.fromkeys(str(field).strip() for field in ds_cfg.get("required_raw_fields", ()) if str(field).strip())
        )
        date_fields = tuple(
            dict.fromkeys(
                str(field).strip()
                for field in ds_cfg.get("date_fields", (ds_cfg.get("date_col", "date"),))
                if str(field).strip()
            )
        )
        numeric_fields = tuple(
            dict.fromkeys(str(field).strip() for field in ds_cfg.get("numeric_fields", ()) if str(field).strip())
        )
        manifest = {
            "status": "RUNNING",
            "dataset": name,
            "source": "fmp",
            "endpoint": endpoint,
            "queryFrom": date_from,
            "queryTo": date_to,
            "universeDataset": ds_cfg.get("universe_dataset", "us_acs_info"),
            "universeSymbols": symbols,
            "universeSymbolCount": int(len(symbols)),
            "universeSha256": _symbol_set_sha256(symbols),
            "requiredSymbols": [str(symbol).strip().upper() for symbol in ds_cfg.get("required_symbols", ())],
            "requiredRawFields": list(required_raw_fields),
            "requiredFiniteFields": [
                str(field).strip() for field in ds_cfg.get("required_finite_fields", ()) if str(field).strip()
            ],
            "dateFields": list(date_fields),
            "numericFields": list(numeric_fields),
            "startedAt": datetime.now(UTC).isoformat(),
            "requestShape": "one full-history request per symbol; filter locally to query range",
        }
        if ds_cfg.get("emit_fetch_manifest") or ds_cfg.get("require_complete_universe"):
            yield FetchResult(
                pd.DataFrame(),
                year=None,
                dataset=name,
                metadata={
                    "universe_manifest": manifest,
                    "sidecars": {"fetch_manifest.json": manifest},
                },
            )

        todo = self._filter_pending(symbols, name, skip_check)
        logger.info(
            "%s: universe=%d todo=%d workers=%d from=%s to=%s",
            name,
            len(symbols),
            len(todo),
            workers,
            date_from,
            date_to,
        )
        yield from self._iter_symbols(
            todo,
            name,
            workers,
            sleep,
            fetch_fn=lambda sym: self._fetch_one_symbol_event(
                symbol=sym,
                endpoint=endpoint,
                date_from=date_from,
                date_to=date_to,
                date_col=str(ds_cfg.get("date_col", "date")),
                date_fields=date_fields,
                numeric_fields=numeric_fields,
                required_fields=required_raw_fields,
            ),
        )

    def _fetch_one_symbol_event(
        self,
        *,
        symbol: str,
        endpoint: str,
        date_from: str,
        date_to: str,
        date_col: str,
        date_fields: Collection[str],
        numeric_fields: Collection[str],
        required_fields: Collection[str],
    ) -> pd.DataFrame:
        request_symbol = str(symbol).strip().upper()
        if not request_symbol:
            raise ValueError("symbol_event 请求 symbol 为空")
        rows = request(
            endpoint,
            {"symbol": request_symbol},
            max_retries=8,
            timeout=90,
        )
        if not isinstance(rows, list):
            raise RuntimeError(f"{request_symbol} {endpoint} 必须返回 list，实际 {type(rows).__name__}")
        if not rows:
            return pd.DataFrame()
        if any(not isinstance(row, Mapping) for row in rows):
            raise RuntimeError(f"{request_symbol} {endpoint} 含非对象记录")
        frame = pd.json_normalize(rows)
        if "symbol" not in frame.columns:
            frame["symbol"] = request_symbol
        provider_symbols = frame["symbol"].astype("string").str.strip().str.upper()
        if provider_symbols.isna().any() or provider_symbols.ne(request_symbol).any():
            bad = sorted(provider_symbols.dropna().astype(str).unique())[:20]
            raise RuntimeError(f"{request_symbol} {endpoint} provider symbol 不匹配: {bad}")
        frame["symbol"] = request_symbol
        missing = sorted(set(required_fields) - set(frame.columns))
        if missing:
            raise RuntimeError(f"{request_symbol} {endpoint} 缺必需 raw 字段: {missing}")
        if date_col not in frame.columns:
            raise RuntimeError(f"{request_symbol} {endpoint} 缺 date_col={date_col}")

        for field_name in date_fields:
            if field_name not in frame.columns:
                continue
            source = frame[field_name]
            nonblank = source.notna() & source.astype("string").str.strip().ne("")
            if field_name != date_col:
                # FMP 用 year=1/全零日期表达可选日期“未知”。它们不是公告、
                # 登记或支付事实，raw 统一规范化为缺失；主事件日期仍严格拒绝。
                provider_missing = source.astype("string").str.strip().isin({"0001-01-01", "0000-00-00"})
                nonblank &= ~provider_missing
            parsed = pd.to_datetime(source.where(nonblank), errors="coerce").dt.normalize()
            if parsed.loc[nonblank].isna().any():
                examples = source.loc[nonblank & parsed.isna()].astype(str).head(20).tolist()
                raise RuntimeError(f"{request_symbol} {endpoint} {field_name} 含无效日期: {examples}")
            frame[field_name] = parsed
        event_dates = frame[date_col]
        if event_dates.isna().any():
            raise RuntimeError(f"{request_symbol} {endpoint} 主事件日期含空值")
        in_range = event_dates.between(
            pd.Timestamp(date_from),
            pd.Timestamp(date_to),
        )
        frame = frame.loc[in_range].copy()
        if frame.empty:
            return frame

        for field_name in numeric_fields:
            if field_name not in frame.columns:
                continue
            source = frame[field_name]
            nonblank = source.notna() & source.astype("string").str.strip().ne("")
            numeric = pd.to_numeric(source, errors="coerce")
            if numeric.loc[nonblank].isna().any():
                examples = source.loc[nonblank & numeric.isna()].astype(str).head(20).tolist()
                raise RuntimeError(f"{request_symbol} {endpoint} {field_name} 含非数值: {examples}")
            frame[field_name] = numeric.astype("float64")
        return frame.sort_values([date_col, "symbol"]).reset_index(drop=True)

    # ── 共用工具 ───────────────────────────────────────────

    @staticmethod
    def _explicit_universe(ds_cfg: dict) -> list[dict[str, str]]:
        records: list[dict[str, str]] = []
        for value in ds_cfg.get("explicit_universe", []):
            if isinstance(value, Mapping):
                symbol = str(value.get("symbol", "")).strip().upper()
                if not symbol:
                    raise ValueError("explicit_universe 含空 symbol")
                records.append({str(key): str(item) for key, item in value.items() if item is not None})
                records[-1]["symbol"] = symbol
            else:
                symbol = str(value).strip().upper()
                if not symbol:
                    raise ValueError("explicit_universe 含空 symbol")
                records.append({"symbol": symbol})
        return records

    def _load_universe(self, ds_cfg: dict | None = None) -> list[str]:
        ds_cfg = ds_cfg or {}
        explicit_symbols = {record["symbol"] for record in self._explicit_universe(ds_cfg)}
        configured_symbols = {
            str(symbol).strip().upper() for symbol in ds_cfg.get("symbols", []) if str(symbol).strip()
        }
        if configured_symbols:
            symbols = configured_symbols | explicit_symbols
            return sorted(symbols)

        universe_dataset = str(ds_cfg.get("universe_dataset", "us_acs_info")).strip()
        universe_filename = str(ds_cfg.get("universe_filename", "snapshot.parquet")).strip()
        symbol_col = str(ds_cfg.get("universe_symbol_col", "symbol")).strip()
        info_path = self.cache_root / universe_dataset / universe_filename
        if not info_path.exists():
            raise RuntimeError(f"universe 文件不存在: {info_path}，请先运行 {universe_dataset}")
        df = pd.read_parquet(info_path)
        if symbol_col not in df.columns:
            raise RuntimeError(f"universe 文件缺 {symbol_col}: {info_path}")
        symbols = {str(symbol).strip().upper() for symbol in df[symbol_col].dropna() if str(symbol).strip()}
        symbols.update(explicit_symbols)
        if not symbols:
            raise RuntimeError(f"universe 为空: {info_path}")
        return sorted(symbols)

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
        existing_symbols: Collection[str] = (),
    ) -> Iterator[FetchResult]:
        if not todo:
            return
        existing = {str(symbol).strip().upper() for symbol in existing_symbols if str(symbol).strip()}
        if workers > 1:
            from concurrent.futures import ThreadPoolExecutor, as_completed

            with ThreadPoolExecutor(max_workers=workers) as pool:
                futures = {}
                for index, sym in enumerate(todo):
                    futures[pool.submit(fetch_fn, sym)] = sym
                    if sleep and index < len(todo) - 1:
                        time.sleep(sleep)
                for future in as_completed(futures):
                    sym = futures[future]
                    try:
                        df = future.result()
                        yield FetchResult(
                            df,
                            year=None,
                            dataset=dataset,
                            metadata={
                                "symbol": sym,
                                "empty": bool(df.empty),
                                "had_existing_data": sym in existing,
                            },
                        )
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
                    yield FetchResult(
                        df,
                        year=None,
                        dataset=dataset,
                        metadata={
                            "symbol": sym,
                            "empty": bool(df.empty),
                            "had_existing_data": sym in existing,
                        },
                    )
                except Exception as e:
                    logger.error("%s: %s", sym, mask_key(str(e)))
                    yield FetchResult(
                        pd.DataFrame(), year=None, dataset=dataset, metadata={"symbol": sym, "error": mask_key(str(e))}
                    )
                if sleep and i < len(todo) - 1:
                    time.sleep(sleep)


_SEC_HEADERS_BASE = {
    "Accept": "text/html,application/xhtml+xml",
    "Accept-Encoding": "gzip, deflate",
}


def _sec_http_text(url: str, agent: str, timeout: int = 45, tries: int = 4) -> str:
    """SEC 文档抓取; 对 503/403/429 退避重试 (实测无重试时 503 率达 33%)。"""
    headers = dict(_SEC_HEADERS_BASE)
    headers["User-Agent"] = agent
    last: Exception | None = None
    for attempt in range(tries):
        try:
            request_obj = urllib.request.Request(url, headers=headers)
            with urllib.request.urlopen(request_obj, timeout=timeout) as response:
                raw = response.read()
                if response.headers.get("Content-Encoding") == "gzip":
                    import gzip

                    raw = gzip.decompress(raw)
                return raw.decode("utf-8", "ignore")
        except urllib.error.HTTPError as exc:
            last = exc
            if exc.code in (503, 403, 429):
                time.sleep(1.2 * (attempt + 1))
                continue
            raise
        except Exception as exc:                          # noqa: BLE001
            last = exc
            time.sleep(0.8 * (attempt + 1))
    raise last if last else RuntimeError(f"SEC 抓取失败: {url}")


def _sec_primary_document(index_url: str, agent: str) -> str | None:
    """从 SEC 申报索引页定位主文档 URL。"""
    html = _sec_http_text(index_url, agent)
    candidates = [
        href
        for href in re.findall(r'href="(/Archives/[^"]+?\.(?:htm|txt))"', html, re.I)
        if "-index" not in href.lower()
    ]
    return "https://www.sec.gov" + candidates[0] if candidates else None


def _sec_registration_fields(
    document_url: str | None, agent: str
) -> tuple[str | None, str | None]:
    """提取 8-A12B 正文 "Title of each class to be so registered" 栏的原文。

    8-A12B 是**按证券类别**注册的法律文件, 该栏写明注册标的是普通股还是债券/优先股/
    权证。实测同一家公司会为不同证券类别多次申报 —— AAPL 有 6 份 (全是 Notes)、
    KO 有 10 份, 而 APEN 借 Lpath 壳转板那份写的是 "Class A Common Stock"。
    只有该栏为 common/ordinary shares 的申报才是股权上市事件。

    版式差异较大 (两栏表头会交错出现), 所以先定位 "Title of each class", 再剥掉
    紧随的表头短语与另一栏标题, 最后在 "If this form relates" 处截断。
    """
    if not document_url:
        return None, None
    text = _sec_http_text(document_url, agent)
    text = re.sub(r"<[^>]+>", " ", text)
    text = re.sub(r"&(?:nbsp|#160);", " ", text)
    text = re.sub(r"&amp;", "&", text)
    text = re.sub(r"\s+", " ", text).strip()
    anchor = re.search(r"Title of\s+each\s+class", text, re.I)
    if not anchor:
        return None, None
    segment = text[anchor.end() : anchor.end() + 700]
    segment = re.sub(r"^[\s\W]*(?:to be so registered)?[\s\W]*", "", segment, flags=re.I)
    exchange = None
    exchange_match = re.search(
        r"Name of each exchange[^A-Za-z]{0,120}(?:each class is )?(?:to be registered\)?)?(.{0,200})",
        segment,
        re.I,
    )
    if exchange_match:
        exchange = re.sub(r"\s+", " ", exchange_match.group(1)).strip()[:200] or None
    segment = re.sub(
        r"Name of each exchange[^A-Za-z]{0,120}(?:each class is )?(?:to be registered\)?)?",
        "|",
        segment,
        flags=re.I,
    )
    segment = re.sub(r"^\s*\|\s*", "", segment)
    segment = re.split(
        r"If this form relates|Securities Act registration|"
        r"Securities to be registered pursuant",
        segment,
        flags=re.I,
    )[0]
    segment = re.sub(r"\s+", " ", segment).strip()[:400]
    return (segment or None), exchange
