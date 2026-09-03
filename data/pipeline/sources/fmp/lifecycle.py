"""FMP SEC filing 的 PIT 生命周期事件确定性解析。

本模块只把可复核的 SEC 原始证据转成事件事实，不读取或推断 FMP 的
``delistedDate`` / ``isActivelyTrading`` 等当前快照字段。公开可见日严格取
FMP SEC filing 行的 ``filingDate``；``acceptedDate`` 仅保留为审计字段。
"""

from __future__ import annotations

import hashlib
import html
import json
import re
from collections.abc import Iterable, Mapping
from dataclasses import asdict, dataclass
from datetime import UTC, date, datetime
from typing import Any, Literal
from urllib.parse import urlparse
from zoneinfo import ZoneInfo

EXTRACTION_RULE_VERSION = "sec_lifecycle.2026-08-26.v2"
REVIEW_LEDGER_VERSION = "sec_lifecycle_review.2026-07-16.v1"

ExtractionStatus = Literal[
    "exit_candidate",
    "no_exit",
    "pit_warning",
    "review_required",
    "non_common",
]
EventType = Literal["primary_listing_suspension", "security_classification"]
ReviewDecision = Literal["exit_candidate", "no_exit", "pit_warning", "non_common"]

PARSER_AUDIT_FIELDS: tuple[str, ...] = (
    "parser_extraction_status",
    "parser_extraction_reason",
    "parser_effective_suspend_date",
    "parser_security_title",
    "parser_security_type",
    "parser_extraction_rule_version",
)
REVIEW_AUDIT_FIELDS: tuple[str, ...] = (
    "review_decision",
    "review_reviewer",
    "review_reviewed_at_utc",
    "review_rationale",
    "review_ledger_entry_sha256",
    "review_ledger_sha256",
)

_REVIEW_KEY_FIELDS: tuple[str, ...] = (
    "symbol",
    "source_accession",
    "event_type",
    "source_sha256",
)
_REVIEW_ENTRY_FIELDS: frozenset[str] = frozenset(
    {
        "ledger_version",
        *_REVIEW_KEY_FIELDS,
        "decision",
        "reviewer",
        "reviewed_at_utc",
        "rationale",
        "effective_suspend_date",
        "security_title",
        "security_type",
        *PARSER_AUDIT_FIELDS,
        "entry_sha256",
    }
)

_ET = ZoneInfo("America/New_York")
_SPACE_RE = re.compile(r"\s+")
_ACCESSION_RE = re.compile(r"(?<!\d)(\d{10})-?(\d{2})-?(\d{6})(?!\d)")
_ITEM_301_RE = re.compile(
    r"\bITEM\s+3\.01\b|"
    r"NOTICE\s+OF\s+DELISTING\s+OR\s+FAILURE\s+TO\s+SATISFY\s+A\s+CONTINUED\s+LISTING",
    re.IGNORECASE,
)
_CONCLUSIVE_SUSPENSION_RE = re.compile(
    r"(?:"
    r"\btrading\s+(?:in|of)\b.{0,160}?\bwill\s+be\s+suspended\b|"
    r"\b(?:nasdaq|nyse|nyse\s+american|amex)\b.{0,120}?\bwill\s+suspend\s+trading\b|"
    r"\btrading\s+(?:suspension|suspensions)\b.{0,80}?\b(?:is|will\s+be)\s+effective\b|"
    r"\b(?:the\s+)?(?:company(?:'s)?\s+)?securities\b.{0,120}?\bwill\s+be\s+delisted\b|"
    r"\bdelisting\b.{0,80}?\b(?:is|will\s+be)\s+effective\b"
    r")",
    re.IGNORECASE,
)
_CONDITIONAL_APPEAL_RE = re.compile(
    r"(?:"
    r"\bunless\b.{0,100}?\bappeal(?:s|ed)?\b|"
    r"\b(?:has|had)\s+(?:timely\s+)?(?:requested|filed)\s+(?:an?\s+)?(?:appeal|hearing)\b|"
    r"\b(?:the\s+company\s+)?(?:requested|filed)\s+(?:an?\s+)?(?:appeal|hearing)\b|"
    r"\b(?:has|had)\s+appealed\b|"
    r"\b(?:requested|requests|intends?|plans?)\s+to\s+appeal\b|"
    r"\b(?:appeal|hearing|hearing\s+request)\b.{0,100}?\b(?:stay|stays|stayed)\b.{0,80}?\bsuspension\b|"
    r"\b(?:stay|stays|stayed)\b.{0,80}?\bsuspension\b|"
    r"\bsuspension\b.{0,80}?\b(?:stay|stays|stayed)\b.{0,80}?\b(?:appeal|hearing)\b"
    r")",
    re.IGNORECASE,
)
_FINAL_APPEAL_RESOLUTION_RE = re.compile(
    r"(?:"
    r"\b(?:will\s+not|does\s+not\s+intend\s+to|has\s+elected\s+not\s+to|"
    r"(?:has\s+)?decided\s+not\s+to|declined\s+to)\s+appeal\b|"
    r"\bno\s+appeal\s+(?:was|will\s+be)\s+filed\b|"
    r"\bappeal\s+period\b.{0,100}?\bexpired\b.{0,100}?\b(?:without|no)\b.{0,40}?\bappeal\b|"
    r"\bfinal\s+(?:written\s+)?decision\b.{0,120}?\b(?:hearings?\s+panel|listing\s+council)\b|"
    r"\b(?:hearings?\s+panel|listing\s+council)\b.{0,120}?\bfinal\s+(?:written\s+)?decision\b|"
    r"\b(?:hearings?\s+panel|listing\s+council)(?:'s)?\b.{0,80}?\bdecision\b.{0,30}?\b(?:is|was)\s+final\b"
    r")",
    re.IGNORECASE,
)

# Security title extraction is deliberately narrow. The legal title must be
# immediately tied to a trade/listed verb and an explicit symbol list; arbitrary
# prose mentioning warrants is not classification evidence.
_SYMBOL_BOUND_LISTED_TITLE_RE = re.compile(
    r"(?P<title>"
    r"(?:(?:the|our|company(?:'s)?)\s+)?"
    r"(?:"
    r"(?:class\s+[A-Z0-9-]+\s+)?common\s+stock\s+(?:purchase\s+)?warrants?|"
    r"common\s+stock\s+warrants?|"
    r"warrants?\s+to\s+purchase(?:\s+shares?\s+of)?\s+"
    r"(?:class\s+[A-Z0-9-]+\s+)?common\s+stock"
    r")"
    r")\s*,?\s*(?:that\s+|which\s+)?(?:are\s+|is\s+)?"
    r"(?:trade|trades|traded|listed|quoted)\b"
    r"(?P<context>[^.;\n]{0,240}?\bunder\s+(?:the\s+)?(?:trading\s+)?symbols?\b"
    r"(?P<symbols>[^.;\n]{1,120}))",
    re.IGNORECASE,
)

_MONTHS = {
    "january": 1,
    "jan": 1,
    "february": 2,
    "feb": 2,
    "march": 3,
    "mar": 3,
    "april": 4,
    "apr": 4,
    "may": 5,
    "june": 6,
    "jun": 6,
    "july": 7,
    "jul": 7,
    "august": 8,
    "aug": 8,
    "september": 9,
    "sept": 9,
    "sep": 9,
    "october": 10,
    "oct": 10,
    "november": 11,
    "nov": 11,
    "december": 12,
    "dec": 12,
}
_MONTH_TOKEN = "|".join(sorted(_MONTHS, key=len, reverse=True))
_WEEKDAY_TOKEN = r"(?:Monday|Tuesday|Wednesday|Thursday|Friday|Saturday|Sunday)"
_LONG_DATE_RE = re.compile(
    rf"(?:{_WEEKDAY_TOKEN}\s*,?\s*)?"
    rf"(?P<month>{_MONTH_TOKEN})\.?\s+"
    rf"(?P<day>\d{{1,2}})(?:st|nd|rd|th)?\s*,?\s+"
    rf"(?P<year>20\d{{2}})",
    re.IGNORECASE,
)
_ISO_DATE_RE = re.compile(r"(?<!\d)(?P<year>20\d{2})-(?P<month>\d{2})-(?P<day>\d{2})(?!\d)")

_NON_COMMON_PATTERNS: tuple[tuple[str, re.Pattern[str]], ...] = (
    ("warrant", re.compile(r"\bWARRANTS?\b|\bWTS?\b", re.IGNORECASE)),
    ("right", re.compile(r"\bRIGHTS?\b", re.IGNORECASE)),
    ("unit", re.compile(r"\bUNITS?\b", re.IGNORECASE)),
    ("preferred", re.compile(r"\bPREFERRED\s+(?:STOCK|SHARES?)\b", re.IGNORECASE)),
    ("debt", re.compile(r"\b(?:NOTES?|BONDS?|DEBENTURES?)\b", re.IGNORECASE)),
    ("fund", re.compile(r"\b(?:ETF|ETN|EXCHANGE[- ]TRADED\s+FUND)\b", re.IGNORECASE)),
)
_COMMON_PATTERNS: tuple[tuple[str, re.Pattern[str]], ...] = (
    ("common_stock", re.compile(r"\bCOMMON\s+STOCK\b", re.IGNORECASE)),
    ("ordinary_share", re.compile(r"\bORDINARY\s+SHARES?\b", re.IGNORECASE)),
    ("ads", re.compile(r"\bAMERICAN\s+DEPOSITARY\s+SHARES?\b", re.IGNORECASE)),
)


@dataclass(frozen=True)
class SecurityTitleClassification:
    """只依据官方 security title 文本得到的证券类型分类。"""

    security_title: str | None
    security_type: str | None
    is_non_common: bool | None
    classification_reason: str


@dataclass(frozen=True)
class _EffectiveMention:
    effective_date: date
    start: int
    end: int


@dataclass(frozen=True)
class SecLifecycleEvent:
    """单条可审计的 SEC 生命周期/证券分类事件。"""

    symbol: str | None
    cik: str | None
    event_type: EventType
    extraction_status: ExtractionStatus
    accepted_at_et: str | None
    source_filing_date: str | None
    ann_date: str | None
    effective_suspend_date: str | None
    source_accession: str | None
    source_form_type: str | None
    source_url: str | None
    source_sha256: str
    source_exchange: str | None
    successor_symbol: str | None
    successor_exchange: str | None
    security_title: str | None
    security_type: str | None
    extraction_rule_version: str
    extraction_reason: str

    def __post_init__(self) -> None:
        if self.ann_date != self.source_filing_date:
            raise ValueError("SEC 生命周期事件必须满足 ann_date == source_filing_date")

    def to_record(self) -> dict[str, Any]:
        """返回可直接交给 DataFrame 的稳定字段记录。"""
        record = asdict(self)
        record.update(
            {
                "parser_extraction_status": self.extraction_status,
                "parser_extraction_reason": self.extraction_reason,
                "parser_effective_suspend_date": self.effective_suspend_date,
                "parser_security_title": self.security_title,
                "parser_security_type": self.security_type,
                "parser_extraction_rule_version": self.extraction_rule_version,
                **{field: None for field in REVIEW_AUDIT_FIELDS},
            }
        )
        return record


def _canonical_json_bytes(payload: Mapping[str, Any]) -> bytes:
    return json.dumps(
        dict(payload),
        ensure_ascii=False,
        sort_keys=True,
        separators=(",", ":"),
    ).encode("utf-8")


def _nullable_text(value: Any) -> str | None:
    if value is None:
        return None
    try:
        missing = value != value
    except Exception:
        missing = False
    if isinstance(missing, bool) and missing:
        return None
    text = str(value).strip()
    if not text or text in {"<NA>", "NaT", "nan", "None"}:
        return None
    return text


def _normalize_review_key(record: Mapping[str, Any]) -> tuple[str, str, str, str]:
    symbol = (_nullable_text(record.get("symbol")) or "").upper()
    accession = _normalize_accession(record.get("source_accession"))
    event_type = _nullable_text(record.get("event_type")) or ""
    source_sha = (_nullable_text(record.get("source_sha256")) or "").lower()
    if not re.fullmatch(r"[A-Z0-9.^-]+", symbol):
        raise ValueError(f"审核账本 key 含非法 symbol: {symbol!r}")
    if accession is None or accession != _nullable_text(record.get("source_accession")):
        raise ValueError("审核账本 key 的 source_accession 必须是精确标准格式")
    if event_type not in {"primary_listing_suspension", "security_classification"}:
        raise ValueError(f"审核账本 key 含非法 event_type: {event_type!r}")
    if not re.fullmatch(r"[0-9a-f]{64}", source_sha):
        raise ValueError("审核账本 key 的 source_sha256 必须是 64 位小写十六进制")
    return symbol, accession, event_type, source_sha


def _normalize_reviewed_at_utc(value: Any) -> str:
    text = _nullable_text(value)
    if text is None:
        raise ValueError("审核账本 reviewed_at_utc 不能为空")
    try:
        parsed = datetime.fromisoformat(text.replace("Z", "+00:00"))
    except ValueError as exc:
        raise ValueError("审核账本 reviewed_at_utc 必须是带时区的 ISO 时间") from exc
    if parsed.tzinfo is None:
        raise ValueError("审核账本 reviewed_at_utc 必须显式包含时区")
    return parsed.astimezone(UTC).isoformat(timespec="seconds").replace("+00:00", "Z")


def _normalize_review_entry(
    entry: Mapping[str, Any],
    *,
    verify_entry_sha: bool,
) -> dict[str, Any]:
    unknown = sorted(set(entry) - _REVIEW_ENTRY_FIELDS)
    missing = sorted(_REVIEW_ENTRY_FIELDS - set(entry))
    if unknown or missing:
        raise ValueError(
            f"审核账本字段不匹配: missing={missing} unknown={unknown}"
        )
    if entry.get("ledger_version") != REVIEW_LEDGER_VERSION:
        raise ValueError(
            f"审核账本版本不匹配: {entry.get('ledger_version')!r}"
        )
    symbol, accession, event_type, source_sha = _normalize_review_key(entry)
    decision = _nullable_text(entry.get("decision")) or ""
    allowed = {
        "primary_listing_suspension": {"exit_candidate", "no_exit", "pit_warning"},
        "security_classification": {"non_common"},
    }[event_type]
    if decision not in allowed:
        raise ValueError(
            f"审核账本 decision={decision!r} 不适用于 event_type={event_type!r}"
        )
    reviewer = _nullable_text(entry.get("reviewer"))
    rationale = _nullable_text(entry.get("rationale"))
    if reviewer is None or rationale is None:
        raise ValueError("审核账本 reviewer/rationale 均必须非空")
    reviewed_at_utc = _normalize_reviewed_at_utc(entry.get("reviewed_at_utc"))

    effective = _parse_source_filing_date(entry.get("effective_suspend_date"))
    security_title = _nullable_text(entry.get("security_title"))
    security_type = _nullable_text(entry.get("security_type"))
    if decision == "exit_candidate":
        if effective is None:
            raise ValueError("exit_candidate 人工裁定必须给出 effective_suspend_date")
        if security_title is not None or security_type is not None:
            raise ValueError("exit_candidate 人工裁定不得改写 security title/type")
    elif decision == "non_common":
        if effective is not None:
            raise ValueError("non_common 人工裁定不得给出 effective_suspend_date")
        if security_title is None or security_type is None:
            raise ValueError("non_common 人工裁定必须给出 security_title/security_type")
    elif effective is not None or security_title is not None or security_type is not None:
        raise ValueError(
            f"{decision} 人工裁定不得携带生效日或 security title/type 覆盖"
        )

    parser_status = _nullable_text(entry.get("parser_extraction_status"))
    parser_reason = _nullable_text(entry.get("parser_extraction_reason"))
    parser_rule = _nullable_text(entry.get("parser_extraction_rule_version"))
    if parser_status != "review_required":
        raise ValueError("审核账本只能裁定 parser_extraction_status=review_required 的记录")
    if parser_reason is None or parser_rule is None:
        raise ValueError("审核账本必须保留 parser reason/rule version")

    normalized: dict[str, Any] = {
        "ledger_version": REVIEW_LEDGER_VERSION,
        "symbol": symbol,
        "source_accession": accession,
        "event_type": event_type,
        "source_sha256": source_sha,
        "decision": decision,
        "reviewer": reviewer,
        "reviewed_at_utc": reviewed_at_utc,
        "rationale": rationale,
        "effective_suspend_date": effective,
        "security_title": security_title,
        "security_type": security_type,
        "parser_extraction_status": parser_status,
        "parser_extraction_reason": parser_reason,
        "parser_effective_suspend_date": _parse_source_filing_date(
            entry.get("parser_effective_suspend_date")
        ),
        "parser_security_title": _nullable_text(entry.get("parser_security_title")),
        "parser_security_type": _nullable_text(entry.get("parser_security_type")),
        "parser_extraction_rule_version": parser_rule,
    }
    declared_sha = (_nullable_text(entry.get("entry_sha256")) or "").lower()
    actual_sha = hashlib.sha256(_canonical_json_bytes(normalized)).hexdigest()
    if verify_entry_sha and declared_sha != actual_sha:
        raise ValueError(
            f"审核账本 entry SHA 不匹配: declared={declared_sha} actual={actual_sha}"
        )
    normalized["entry_sha256"] = actual_sha
    return normalized


def build_lifecycle_review_entry(
    parser_record: Mapping[str, Any],
    *,
    decision: ReviewDecision,
    reviewer: str,
    reviewed_at_utc: str,
    rationale: str,
    effective_suspend_date: str | None = None,
    security_title: str | None = None,
    security_type: str | None = None,
) -> dict[str, Any]:
    """从一条原始 parser 记录生成可追加的人工裁定账本项。"""
    record = with_parser_audit_fields(parser_record)
    payload = {
        "ledger_version": REVIEW_LEDGER_VERSION,
        **{field: record.get(field) for field in _REVIEW_KEY_FIELDS},
        "decision": decision,
        "reviewer": reviewer,
        "reviewed_at_utc": reviewed_at_utc,
        "rationale": rationale,
        "effective_suspend_date": effective_suspend_date,
        "security_title": security_title,
        "security_type": security_type,
        **{field: record.get(field) for field in PARSER_AUDIT_FIELDS},
        "entry_sha256": "",
    }
    return _normalize_review_entry(payload, verify_entry_sha=False)


def serialize_lifecycle_review_entry(entry: Mapping[str, Any]) -> bytes:
    """返回唯一规范 JSONL 行（含换行）。"""
    normalized = _normalize_review_entry(entry, verify_entry_sha=True)
    return _canonical_json_bytes(normalized) + b"\n"


def parse_lifecycle_review_ledger(
    ledger_bytes: bytes | None,
) -> tuple[dict[tuple[str, str, str, str], dict[str, Any]], str | None]:
    """严格解析 append-only JSONL；重复 key、非规范行或截断均失败。"""
    if ledger_bytes is None:
        return {}, None
    if not isinstance(ledger_bytes, bytes):
        raise TypeError("审核账本必须以 bytes 读取")
    ledger_sha = hashlib.sha256(ledger_bytes).hexdigest()
    if not ledger_bytes:
        return {}, ledger_sha
    if not ledger_bytes.endswith(b"\n"):
        raise ValueError("审核账本末尾缺换行，疑似部分写入")

    entries: dict[tuple[str, str, str, str], dict[str, Any]] = {}
    for line_number, raw_line in enumerate(ledger_bytes.splitlines(), start=1):
        if not raw_line:
            raise ValueError(f"审核账本第 {line_number} 行为空")
        try:
            parsed = json.loads(raw_line.decode("utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError) as exc:
            raise ValueError(f"审核账本第 {line_number} 行不是合法 UTF-8 JSON") from exc
        if not isinstance(parsed, Mapping):
            raise ValueError(f"审核账本第 {line_number} 行必须是 JSON object")
        normalized = _normalize_review_entry(parsed, verify_entry_sha=True)
        if raw_line != _canonical_json_bytes(normalized):
            raise ValueError(f"审核账本第 {line_number} 行不是规范序列化")
        key = _normalize_review_key(normalized)
        if key in entries:
            raise ValueError(f"审核账本 exact key 重复: {key}")
        entries[key] = normalized
    return entries, ledger_sha


def with_parser_audit_fields(record: Mapping[str, Any]) -> dict[str, Any]:
    """给 parser 行补齐不可变原值列，并保留已存在的原值。"""
    result = dict(record)
    fallbacks = {
        "parser_extraction_status": result.get("extraction_status"),
        "parser_extraction_reason": result.get("extraction_reason"),
        "parser_effective_suspend_date": result.get("effective_suspend_date"),
        "parser_security_title": result.get("security_title"),
        "parser_security_type": result.get("security_type"),
        "parser_extraction_rule_version": result.get("extraction_rule_version"),
    }
    for field, fallback in fallbacks.items():
        if _nullable_text(result.get(field)) is None:
            result[field] = _nullable_text(fallback)
    for field in REVIEW_AUDIT_FIELDS:
        result.setdefault(field, None)
    return result


def apply_lifecycle_review_ledger(
    parser_records: Iterable[Mapping[str, Any]],
    ledger_bytes: bytes | None,
) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    """把人工 ledger 确定性应用到 parser 记录；缺失裁定保持 review_required。"""
    entries, ledger_sha = parse_lifecycle_review_ledger(ledger_bytes)
    records: list[dict[str, Any]] = []
    positions: dict[tuple[str, str, str, str], int] = {}
    for raw_record in parser_records:
        record = with_parser_audit_fields(raw_record)
        key = _normalize_review_key(record)
        if key in positions:
            raise ValueError(f"raw lifecycle exact key 重复，拒绝应用审核账本: {key}")
        positions[key] = len(records)

        # 每次从不可变 parser 原值重建 final 字段，避免旧裁定残留或 last-write-wins。
        record["extraction_status"] = record["parser_extraction_status"]
        record["extraction_reason"] = record["parser_extraction_reason"]
        record["effective_suspend_date"] = record["parser_effective_suspend_date"]
        record["security_title"] = record["parser_security_title"]
        record["security_type"] = record["parser_security_type"]
        for field in REVIEW_AUDIT_FIELDS:
            record[field] = None
        records.append(record)

    applied_entry_shas: list[str] = []
    for key, entry in entries.items():
        if key not in positions:
            raise ValueError(f"审核账本存在无对应 raw 记录的 orphan exact key: {key}")
        record = records[positions[key]]
        for field in PARSER_AUDIT_FIELDS:
            if _nullable_text(record.get(field)) != _nullable_text(entry.get(field)):
                raise ValueError(
                    f"审核账本 parser 原值与 raw 不一致: key={key} field={field}"
                )
        if record.get("parser_extraction_status") != "review_required":
            raise ValueError(f"审核账本试图覆盖非 review_required parser 记录: {key}")

        decision = str(entry["decision"])
        record["extraction_status"] = decision
        record["extraction_reason"] = f"manual_review:{decision}"
        if decision == "exit_candidate":
            record["effective_suspend_date"] = entry["effective_suspend_date"]
        elif decision == "non_common":
            record["effective_suspend_date"] = None
            record["security_title"] = entry["security_title"]
            record["security_type"] = entry["security_type"]
        else:
            record["effective_suspend_date"] = None
        record.update(
            {
                "review_decision": decision,
                "review_reviewer": entry["reviewer"],
                "review_reviewed_at_utc": entry["reviewed_at_utc"],
                "review_rationale": entry["rationale"],
                "review_ledger_entry_sha256": entry["entry_sha256"],
                "review_ledger_sha256": ledger_sha,
            }
        )
        applied_entry_shas.append(str(entry["entry_sha256"]))

    unresolved = sum(
        record.get("extraction_status") == "review_required" for record in records
    )
    return records, {
        "reviewLedgerSha256": ledger_sha,
        "reviewLedgerEntryCount": len(entries),
        "reviewResolvedCount": len(applied_entry_shas),
        "reviewUnresolvedCount": int(unresolved),
        "reviewAppliedEntrySha256Values": sorted(applied_entry_shas),
    }


def _clean_text(value: Any) -> str | None:
    if value is None:
        return None
    text = _SPACE_RE.sub(" ", str(value).replace("\x00", " ")).strip()
    return text or None


def _first_value(row: Mapping[str, Any], *keys: str) -> Any:
    for key in keys:
        value = row.get(key)
        if value is not None and str(value).strip():
            return value
    return None


def _parse_source_filing_date(value: Any) -> str | None:
    text = _clean_text(value)
    if text is None:
        return None
    try:
        return date.fromisoformat(text[:10]).isoformat()
    except ValueError:
        return None


def _normalize_accepted_at_et(value: Any) -> str | None:
    text = _clean_text(value)
    if text is None:
        return None
    candidate = text.replace("Z", "+00:00")
    try:
        parsed = datetime.fromisoformat(candidate)
    except ValueError:
        return None
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=_ET)
    else:
        parsed = parsed.astimezone(_ET)
    return parsed.isoformat(timespec="seconds")


def _normalize_accession(value: Any) -> str | None:
    text = _clean_text(value)
    if text is None:
        return None
    match = _ACCESSION_RE.search(text)
    if match is None:
        return None
    return "-".join(match.groups())


def _is_sec_url(value: str | None) -> bool:
    if not value:
        return False
    parsed = urlparse(value)
    host = (parsed.hostname or "").lower()
    return parsed.scheme == "https" and (host == "sec.gov" or host.endswith(".sec.gov"))


def _decode_submission(submission_bytes: bytes) -> str:
    decoded = submission_bytes.decode("utf-8", errors="replace")
    return html.unescape(decoded).replace("\x00", " ")


def _submission_text(submission_bytes: bytes) -> str:
    decoded = _decode_submission(submission_bytes)
    # SEC submissions may contain HTML documents inside the text envelope. Keeping
    # punctuation while removing tags makes the extraction deterministic.
    decoded = re.sub(r"<[^>]+>", " ", decoded)
    return _SPACE_RE.sub(" ", decoded).strip()


def _date_from_match(match: re.Match[str]) -> date | None:
    groups = match.groupdict()
    try:
        month_text = groups["month"].lower().rstrip(".")
        month = int(month_text) if month_text.isdigit() else _MONTHS[month_text]
        return date(int(groups["year"]), month, int(groups["day"]))
    except (KeyError, TypeError, ValueError):
        return None


def _extract_effective_mentions(text: str) -> tuple[_EffectiveMention, ...]:
    mentions: list[_EffectiveMention] = []
    for anchor in _CONCLUSIVE_SUSPENSION_RE.finditer(text):
        # Only consume the short clause following a conclusive suspension/delisting
        # statement. Dates elsewhere in an Item 3.01 deficiency notice are ignored.
        tail = text[anchor.end() : anchor.end() + 260]
        long_match = _LONG_DATE_RE.search(tail)
        iso_match = _ISO_DATE_RE.search(tail)
        candidates = [match for match in (long_match, iso_match) if match is not None]
        if not candidates:
            continue
        first = min(candidates, key=lambda match: match.start())
        # “将因以下原因退市：(i) 某日申请破产……”中的原因日期不是
        # 停牌/摘牌生效日。继续扫描同一文件中后续真正的 suspension
        # 语句，避免把 Chapter 7 申请日误当作交易终止日。
        prefix = tail[: first.start()]
        if re.search(
            r"\bbased\s+on\b|\bfollowing\s+(?:factors?|reasons?)\b",
            prefix,
            re.IGNORECASE,
        ):
            continue
        parsed = _date_from_match(first)
        if parsed is not None:
            mentions.append(
                _EffectiveMention(
                    effective_date=parsed,
                    start=anchor.start(),
                    end=anchor.end() + first.end(),
                )
            )
    return tuple(mentions)


def _has_unresolved_appeal_condition(text: str, mentions: tuple[_EffectiveMention, ...]) -> bool:
    for mention in mentions:
        # "Adjacent" is intentionally bounded so an unrelated historical appeal
        # elsewhere in a long filing cannot poison a final suspension statement.
        context = text[max(0, mention.start - 420) : min(len(text), mention.end + 420)]
        if _CONDITIONAL_APPEAL_RE.search(context) and not _FINAL_APPEAL_RESOLUTION_RE.search(context):
            return True
    return False


def classify_security_title(title: Any) -> SecurityTitleClassification:
    """按 security title 的明确法律文本分类，不使用 ticker/价格启发式。"""
    cleaned = _clean_text(title)
    if cleaned is None:
        return SecurityTitleClassification(None, None, None, "missing_security_title")

    # 非普通证券优先；例如 ``Common Stock Purchase Warrant`` 同时包含
    # "Common Stock" 与 "Warrant"，法律工具本质仍是权证。
    for security_type, pattern in _NON_COMMON_PATTERNS:
        if pattern.search(cleaned):
            return SecurityTitleClassification(cleaned, security_type, True, f"explicit_{security_type}_title")
    for security_type, pattern in _COMMON_PATTERNS:
        if pattern.search(cleaned):
            return SecurityTitleClassification(cleaned, security_type, False, f"explicit_{security_type}_title")
    return SecurityTitleClassification(cleaned, "unknown", None, "unrecognized_security_title")


def _extract_symbol_bound_listed_title(
    symbol: str | None,
    visible_text: str,
) -> SecurityTitleClassification | None:
    if symbol is None:
        return None
    normalized_symbol = symbol.strip().upper()
    if not normalized_symbol or not re.fullmatch(r"[A-Z0-9.^-]+", normalized_symbol):
        return None
    symbol_re = re.compile(rf"(?<![A-Z0-9]){re.escape(normalized_symbol)}(?![A-Z0-9])", re.IGNORECASE)

    titles: dict[str, str] = {}
    for match in _SYMBOL_BOUND_LISTED_TITLE_RE.finditer(visible_text):
        if symbol_re.search(match.group("symbols")) is None:
            continue
        title = _SPACE_RE.sub(" ", match.group("title")).strip(" ,")
        title = re.sub(r"^(?:the|our|company(?:'s)?)\s+", "", title, flags=re.IGNORECASE)
        classified = classify_security_title(title)
        if classified.is_non_common is True:
            titles[title.upper()] = title
    if len(titles) == 1:
        return classify_security_title(next(iter(titles.values())))
    if len(titles) > 1:
        return SecurityTitleClassification(None, None, None, "ambiguous_symbol_bound_security_titles")
    return None


def _extract_security_title(
    row: Mapping[str, Any],
    raw_text: str,
    visible_text: str,
) -> SecurityTitleClassification:
    provided = _first_value(row, "securityTitle", "security_title", "titleOfClass")
    if provided is not None:
        return classify_security_title(provided)

    # Ownership/registration XML carries a bounded <securityTitle><value> field.
    # We deliberately avoid guessing a title from arbitrary company prose.
    xml_match = re.search(
        r"<securityTitle\b[^>]*>\s*(?:<value\b[^>]*>)?\s*([^<]{1,240})",
        raw_text,
        re.IGNORECASE,
    )
    if xml_match is not None:
        return classify_security_title(html.unescape(xml_match.group(1)))
    symbol_bound = _extract_symbol_bound_listed_title(
        _clean_text(_first_value(row, "symbol", "ticker")),
        visible_text,
    )
    if symbol_bound is not None:
        return symbol_bound
    return classify_security_title(None)


def _source_fields(row: Mapping[str, Any], submission_bytes: bytes) -> dict[str, Any]:
    source_url = _clean_text(_first_value(row, "finalLink", "source_url", "link"))
    accession = _normalize_accession(
        _first_value(row, "accessionNumber", "accession_number", "source_accession", "finalLink", "link")
    )
    filing_date = _parse_source_filing_date(_first_value(row, "filingDate", "source_filing_date"))
    return {
        "symbol": _clean_text(_first_value(row, "symbol", "ticker")),
        "cik": _clean_text(row.get("cik")),
        "accepted_at_et": _normalize_accepted_at_et(_first_value(row, "acceptedDate", "accepted_at_et")),
        "source_filing_date": filing_date,
        # PIT 铁律：绝不从 acceptedDate 回填/提前 ann_date。
        "ann_date": filing_date,
        "source_accession": accession,
        "source_form_type": _clean_text(_first_value(row, "formType", "source_form_type")),
        "source_url": source_url,
        "source_sha256": hashlib.sha256(submission_bytes).hexdigest(),
        "source_exchange": _clean_text(row.get("source_exchange")),
        "successor_symbol": _clean_text(row.get("successor_symbol")),
        "successor_exchange": _clean_text(row.get("successor_exchange")),
    }


def parse_sec_lifecycle_events(
    filing: Mapping[str, Any],
    submission_bytes: bytes,
) -> tuple[SecLifecycleEvent, ...]:
    """解析一条 FMP SEC filing 元数据及其原文证据。

    返回值始终包含一条 ``primary_listing_suspension`` 记录。只有在
    security title 明确属于非普通证券时，才额外返回一条
    ``security_classification/non_common`` 记录。
    """
    if not isinstance(submission_bytes, bytes):
        raise TypeError("submission_bytes 必须是 SEC 原文 bytes")

    raw_text = _decode_submission(submission_bytes)
    text = _submission_text(submission_bytes)
    source = _source_fields(filing, submission_bytes)
    title = _extract_security_title(filing, raw_text, text)
    effective_mentions = _extract_effective_mentions(text)
    effective_dates = tuple(sorted({mention.effective_date for mention in effective_mentions}))
    unresolved_appeal = _has_unresolved_appeal_condition(text, effective_mentions)
    has_item_301 = bool(_ITEM_301_RE.search(text))
    has_conclusive_signal = bool(_CONCLUSIVE_SUSPENSION_RE.search(text))

    evidence_errors: list[str] = []
    if source["symbol"] is None:
        evidence_errors.append("missing_symbol")
    if source["cik"] is None:
        evidence_errors.append("missing_cik")
    if source["source_filing_date"] is None:
        evidence_errors.append("missing_or_invalid_filingDate")
    if source["source_accession"] is None:
        evidence_errors.append("missing_or_invalid_accession")
    if source["source_form_type"] is None:
        evidence_errors.append("missing_form_type")
    if not _is_sec_url(source["source_url"]):
        evidence_errors.append("source_url_is_not_sec_https")
    if not submission_bytes:
        evidence_errors.append("empty_sec_submission")

    effective_date: str | None = None
    if len(effective_dates) > 1:
        status: ExtractionStatus = "review_required"
        reason = "conflicting_effective_suspension_dates"
    elif len(effective_dates) == 1:
        form_type = (source["source_form_type"] or "").upper()
        candidate_effective_date = effective_dates[0]
        filing_date = (
            date.fromisoformat(source["source_filing_date"])
            if source["source_filing_date"] is not None
            else None
        )
        if filing_date is not None and candidate_effective_date < filing_date:
            # SEC issuer filing itself偶有月份笔误。不得让明显逆序日期进入
            # exit_candidate，也不得静默夹到公告日；保留 parser 原日期，
            # 交给 exact-SHA 绑定的 append-only 人工账本裁定。
            status = "review_required"
            reason = "effective_date_before_filing_date"
            effective_date = candidate_effective_date.isoformat()
        elif unresolved_appeal:
            status = "review_required"
            reason = "conditional_appeal_or_hearing_stay"
        elif form_type.startswith("8-K") and not has_item_301:
            status = "review_required"
            reason = "dated_suspension_without_item_3_01_marker"
        elif evidence_errors:
            status = "review_required"
            reason = ";".join(evidence_errors)
        else:
            status = "exit_candidate"
            reason = "explicit_effective_primary_listing_suspension"
            effective_date = candidate_effective_date.isoformat()
    elif has_conclusive_signal:
        status = "review_required"
        reason = "conclusive_suspension_without_explicit_effective_date"
    else:
        # Item 3.01 also covers curable listing deficiencies. A notice date or a
        # current delisted flag is not an exit event without conclusive wording.
        if evidence_errors:
            status = "review_required"
            reason = "insufficient_source_evidence;" + ";".join(evidence_errors)
        else:
            status = "no_exit"
            reason = "item_3_01_deficiency_only" if has_item_301 else "no_conclusive_primary_listing_suspension"

    common = {
        **source,
        "security_title": title.security_title,
        "security_type": title.security_type,
        "extraction_rule_version": EXTRACTION_RULE_VERSION,
    }
    primary = SecLifecycleEvent(
        **common,
        event_type="primary_listing_suspension",
        extraction_status=status,
        effective_suspend_date=effective_date,
        extraction_reason=reason,
    )

    events: list[SecLifecycleEvent] = [primary]
    if title.is_non_common is True and not evidence_errors:
        events.append(
            SecLifecycleEvent(
                **common,
                event_type="security_classification",
                extraction_status="non_common",
                effective_suspend_date=None,
                extraction_reason=title.classification_reason,
            )
        )
    return tuple(events)


def select_pre_effective_p13_exit_session(
    event: SecLifecycleEvent | Mapping[str, Any],
    official_sessions: Iterable[date | datetime | str],
) -> date | None:
    """选取公开日后的首个官方 session，且必须严格早于停牌生效日。

    该函数只服务退出可执行性门禁。若公告在生效前没有完整 T+1 session，
    返回 ``None``，绝不改用 ``acceptedDate`` 抢跑。
    """
    if isinstance(event, SecLifecycleEvent):
        status = event.extraction_status
        ann_text = event.ann_date
        effective_text = event.effective_suspend_date
    else:
        status = event.get("extraction_status")
        ann_text = event.get("ann_date")
        effective_text = event.get("effective_suspend_date")
    if status != "exit_candidate" or not ann_text or not effective_text:
        return None

    try:
        ann = date.fromisoformat(str(ann_text)[:10])
        effective = date.fromisoformat(str(effective_text)[:10])
    except ValueError:
        return None

    sessions: set[date] = set()
    for value in official_sessions:
        if isinstance(value, datetime):
            sessions.add(value.date())
        elif isinstance(value, date):
            sessions.add(value)
        else:
            try:
                sessions.add(date.fromisoformat(str(value)[:10]))
            except ValueError:
                continue
    next_sessions = sorted(session for session in sessions if session > ann)
    if not next_sessions or next_sessions[0] >= effective:
        return None
    return next_sessions[0]


__all__ = [
    "EXTRACTION_RULE_VERSION",
    "PARSER_AUDIT_FIELDS",
    "REVIEW_AUDIT_FIELDS",
    "REVIEW_LEDGER_VERSION",
    "SecLifecycleEvent",
    "SecurityTitleClassification",
    "apply_lifecycle_review_ledger",
    "build_lifecycle_review_entry",
    "classify_security_title",
    "parse_lifecycle_review_ledger",
    "parse_sec_lifecycle_events",
    "serialize_lifecycle_review_entry",
    "select_pre_effective_p13_exit_session",
    "with_parser_audit_fields",
]
