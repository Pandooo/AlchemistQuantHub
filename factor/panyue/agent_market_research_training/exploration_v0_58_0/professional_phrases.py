#!/usr/bin/env python3
"""历史报告专业短语候选抽取。

边界：
- 只读取 MAC canonical cache，不读取 raw 或连接 Oracle。
- LLM 只通过 qodercli 返回窄 TSV，不能直接写项目文件。
- document/title/time/context/hash 由确定性代码从 canonical 原文装配。
- provider 失败、schema 失败、原文绑定失败和候选触顶分别审计。
"""

from __future__ import annotations

import hashlib
import json
import math
import os
import re
import subprocess
import tempfile
import time
import unicodedata
from collections import Counter
from collections.abc import Iterable, Mapping, Sequence
from concurrent.futures import ThreadPoolExecutor, as_completed
from dataclasses import asdict, dataclass, replace
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import pandas as pd

from quant_core.data.adapter.cache_writer import CacheWriter
from quant_core.runtime.cache_dir import resolve as resolve_cache_dir

PROJECT_ROOT = Path(__file__).resolve().parents[4]
PROMPT_ROOT = Path(__file__).resolve().parent / "prompts"
DEFAULT_PROMPT_PATH = PROMPT_ROOT / "professional_phrase_candidates.tsv.v2.txt"
DEFAULT_SYSTEM_PROMPT_PATH = (
    PROMPT_ROOT / "professional_phrase_candidates.tsv.system.v1.txt"
)
DEFAULT_INPUT_ROOT = resolve_cache_dir(
    "panyue", "corpus", "agent_market_research_training_mac"
)
DEFAULT_OUTPUT_ROOT = resolve_cache_dir(
    "panyue", "agent", "market_research_training_phrases"
)

SCHEMA_VERSION = "professional_phrase_candidates.tsv.v1"
PIPELINE_VERSION = "professional_phrase_pipeline.v2"
NO_CANDIDATE = "NO_CANDIDATE"
EXPECTED_COLUMNS = (
    "document_id",
    "surface_text_raw",
    "normalized_phrase",
    "category",
    "confidence",
)
QUOTE_CHARS = frozenset("“”‘’\"'＂＇")
QUOTE_TRANSLATION = str.maketrans(
    {"“": '"', "”": '"', "‘": "'", "’": "'", "＂": '"', "＇": "'"}
)
SENTENCE_BOUNDARY_RE = re.compile(r"(?<=[。！？；!?;])")
PHRASE_KEY_RE = re.compile(r"[\u3400-\u4dbf\u4e00-\u9fffA-Za-z0-9+]+")


@dataclass(frozen=True)
class PhrasePipelineConfig:
    max_unit_chars: int = 8_000
    batch_documents: int = 5
    batch_chars: int = 24_000
    candidate_limit: int = 30
    split_overlap_chars: int = 80
    min_split_chars: int = 400


@dataclass(frozen=True)
class QoderPhraseConfig:
    model: str
    executable: str = "qodercli"
    workers: int = 2
    timeout_seconds: int = 600
    max_output_tokens: int = 4_096
    provider_attempts: int = 3
    schema_attempts: int = 2
    provider_backoff_seconds: float = 2.0


@dataclass(frozen=True)
class ExtractionUnit:
    unit_id: str
    document_id: str
    segment_index: int
    segment_count: int
    char_start: int
    char_end: int
    text: str
    split_depth: int = 0
    parent_unit_id: str = ""


@dataclass(frozen=True)
class ExtractionBatch:
    batch_id: str
    units: tuple[ExtractionUnit, ...]
    split_depth: int = 0
    parent_batch_id: str = ""

    @property
    def document_ids(self) -> tuple[str, ...]:
        return tuple(dict.fromkeys(unit.document_id for unit in self.units))

    @property
    def text_chars(self) -> int:
        return sum(len(unit.text) for unit in self.units)


def _json(value: Any) -> str:
    return json.dumps(value, ensure_ascii=False, sort_keys=True, default=str)


def _stable_id(*parts: Any, length: int = 24) -> str:
    payload = "|".join("" if part is None else str(part) for part in parts)
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()[:length]


def _sha256_text(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def _atomic_write_text(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp_name = tempfile.mkstemp(prefix=f".{path.name}.", dir=path.parent)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as handle:
            handle.write(text)
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(tmp_name, path)
    except BaseException:
        try:
            os.unlink(tmp_name)
        except FileNotFoundError:
            pass
        raise


def _atomic_write_json(path: Path, value: Any) -> None:
    _atomic_write_text(path, json.dumps(value, ensure_ascii=False, indent=2) + "\n")


def _safe_text(value: Any) -> str:
    if value is None:
        return ""
    try:
        if pd.isna(value):
            return ""
    except (TypeError, ValueError):
        pass
    return str(value)


def _numeric_root_id(value: Any) -> tuple[int, str]:
    text = _safe_text(value).strip()
    try:
        return int(text), text
    except ValueError:
        return math.inf, text


def _temporal_conflict(row: Mapping[str, Any]) -> bool:
    return "blocked_temporal_conflict" in _safe_text(
        row.get("body_html_provenance_json")
    )


def build_document_manifest(documents: pd.DataFrame) -> pd.DataFrame:
    """为全部 canonical 文档生成显式覆盖状态，不静默删除空正文。"""
    required = {
        "document_id",
        "document_type",
        "source_root_id",
        "title",
        "uploader",
        "publish_ts",
        "content_text",
        "content_hash",
    }
    missing = required - set(documents.columns)
    if missing:
        raise ValueError(f"documents.parquet 缺少字段: {sorted(missing)}")

    records: list[dict[str, Any]] = []
    for row in documents.to_dict("records"):
        text = _safe_text(row.get("content_text")).strip()
        publish_ts = _safe_text(row.get("publish_ts")).strip()
        temporal_blocked = _temporal_conflict(row)
        if not text:
            status = "missing_content"
        elif not publish_ts:
            status = "missing_publish_time"
        else:
            status = "eligible"
        records.append(
            {
                "document_id": _safe_text(row.get("document_id")),
                "document_type": _safe_text(row.get("document_type")),
                "source_root_id": _safe_text(row.get("source_root_id")),
                "title": _safe_text(row.get("title")),
                "uploader": _safe_text(row.get("uploader")),
                "publish_ts": publish_ts,
                "content_hash": _safe_text(row.get("content_hash")),
                "content_chars": len(text),
                "coverage_status": status,
                "extract_eligible": status == "eligible",
                "pit_eligible": status == "eligible" and not temporal_blocked,
                "temporal_conflict": temporal_blocked,
            }
        )
    manifest = pd.DataFrame(records)
    if manifest["document_id"].duplicated().any():
        duplicates = manifest.loc[
            manifest["document_id"].duplicated(keep=False), "document_id"
        ].tolist()
        raise ValueError(f"canonical document_id 重复: {duplicates[:10]}")
    numeric = manifest["source_root_id"].map(_numeric_root_id)
    manifest["_root_numeric"] = numeric.map(lambda value: value[0])
    manifest["_root_text"] = numeric.map(lambda value: value[1])
    manifest = manifest.sort_values(
        ["publish_ts", "document_type", "_root_numeric", "_root_text", "document_id"],
        na_position="last",
        kind="mergesort",
    ).drop(columns=["_root_numeric", "_root_text"])
    manifest["corpus_order"] = range(1, len(manifest) + 1)
    return manifest.reset_index(drop=True)


def _preferred_split(text: str, target: int) -> int:
    low = max(1, target - 800)
    high = min(len(text) - 1, target + 800)
    candidates: list[int] = []
    for match in re.finditer(r"\n{2,}|(?<=[。！？；!?;])", text[low:high]):
        candidates.append(low + match.end())
    if candidates:
        return min(candidates, key=lambda value: abs(value - target))
    return max(1, min(len(text) - 1, target))


def split_document_text(
    document_id: str,
    text: str,
    *,
    max_chars: int,
    overlap_chars: int,
) -> list[ExtractionUnit]:
    """按段落/句号切成长文单元，保留少量重叠防边界短语丢失。"""
    if max_chars <= 0:
        raise ValueError("max_chars 必须 > 0")
    if not 0 <= overlap_chars < max_chars:
        raise ValueError("overlap_chars 必须 >=0 且小于 max_chars")
    source = text
    if not source.strip():
        return []

    spans: list[tuple[int, int]] = []
    start = 0
    while start < len(source):
        if len(source) - start <= max_chars:
            spans.append((start, len(source)))
            break
        relative = _preferred_split(source[start : start + max_chars + 800], max_chars)
        end = start + relative
        if end <= start:
            end = min(len(source), start + max_chars)
        spans.append((start, end))
        start = max(end - overlap_chars, start + 1)
    count = len(spans)
    units = []
    for index, (start, end) in enumerate(spans):
        unit_text = source[start:end]
        units.append(
            ExtractionUnit(
                unit_id=_stable_id(
                    PIPELINE_VERSION, document_id, index, start, end, _sha256_text(unit_text)
                ),
                document_id=document_id,
                segment_index=index,
                segment_count=count,
                char_start=start,
                char_end=end,
                text=unit_text,
            )
        )
    return units


def build_extraction_units(
    documents: pd.DataFrame,
    manifest: pd.DataFrame,
    *,
    config: PhrasePipelineConfig,
) -> list[ExtractionUnit]:
    rows = {
        _safe_text(row["document_id"]): row
        for row in documents.to_dict("records")
    }
    units: list[ExtractionUnit] = []
    eligible = manifest.loc[manifest["extract_eligible"]].sort_values("corpus_order")
    for item in eligible.to_dict("records"):
        document_id = item["document_id"]
        units.extend(
            split_document_text(
                document_id,
                _safe_text(rows[document_id].get("content_text")),
                max_chars=config.max_unit_chars,
                overlap_chars=config.split_overlap_chars,
            )
        )
    return units


def _make_batch(
    units: Sequence[ExtractionUnit],
    *,
    split_depth: int = 0,
    parent_batch_id: str = "",
) -> ExtractionBatch:
    signature = [
        (
            unit.unit_id,
            unit.document_id,
            unit.char_start,
            unit.char_end,
            _sha256_text(unit.text),
        )
        for unit in units
    ]
    return ExtractionBatch(
        batch_id=_stable_id(PIPELINE_VERSION, _json(signature), split_depth),
        units=tuple(units),
        split_depth=split_depth,
        parent_batch_id=parent_batch_id,
    )


def pack_extraction_batches(
    units: Sequence[ExtractionUnit],
    *,
    config: PhrasePipelineConfig,
) -> list[ExtractionBatch]:
    if config.batch_documents <= 0 or config.batch_chars <= 0:
        raise ValueError("batch_documents 与 batch_chars 必须 > 0")
    batches: list[ExtractionBatch] = []
    current: list[ExtractionUnit] = []
    current_chars = 0
    current_docs: set[str] = set()
    for unit in units:
        would_docs = current_docs | {unit.document_id}
        would_chars = current_chars + len(unit.text)
        if current and (
            len(would_docs) > config.batch_documents
            or would_chars > config.batch_chars
        ):
            batches.append(_make_batch(current))
            current = []
            current_chars = 0
            current_docs = set()
        current.append(unit)
        current_chars += len(unit.text)
        current_docs.add(unit.document_id)
    if current:
        batches.append(_make_batch(current))
    return batches


def _document_lookup(documents: pd.DataFrame) -> dict[str, dict[str, Any]]:
    return {
        _safe_text(row["document_id"]): row
        for row in documents.to_dict("records")
    }


def render_batch_attachment(
    batch: ExtractionBatch,
    documents: Mapping[str, Mapping[str, Any]],
) -> str:
    blocks = [
        (
            f"# 专业短语抽取批次 {batch.batch_id}\n\n"
            f"batch_split_depth: {batch.split_depth}\n"
        )
    ]
    for unit in batch.units:
        row = documents[unit.document_id]
        blocks.append(
            "\n".join(
                [
                    "<document>",
                    f"document_id: {unit.document_id}",
                    f"source_root_id: {_safe_text(row.get('source_root_id'))}",
                    f"title: {_safe_text(row.get('title'))}",
                    f"publish_ts: {_safe_text(row.get('publish_ts'))}",
                    f"content_hash: {_safe_text(row.get('content_hash'))}",
                    f"segment: {unit.segment_index + 1}/{unit.segment_count}",
                    f"char_range: [{unit.char_start},{unit.char_end})",
                    "<full_text>",
                    unit.text,
                    "</full_text>",
                    "</document>",
                ]
            )
        )
    return "\n\n".join(blocks).strip() + "\n"


def parse_qoder_envelope(stdout: str) -> tuple[dict[str, Any], str]:
    decoder = json.JSONDecoder()
    for match in re.finditer(r"\{", stdout):
        try:
            envelope, _ = decoder.raw_decode(stdout[match.start() :])
        except json.JSONDecodeError:
            continue
        if isinstance(envelope, dict) and envelope.get("type") == "result":
            if envelope.get("is_error"):
                errors = envelope.get("errors") or envelope.get("result") or "unknown"
                raise RuntimeError(f"qodercli provider失败: {errors}")
            result = envelope.get("result")
            if not isinstance(result, str) or not result.strip():
                raise ValueError("qodercli success envelope 缺少 result 文本")
            return envelope, result.strip()
    raise ValueError("qodercli stdout 不含合法 result envelope")


def parse_candidate_tsv(text: str) -> tuple[list[dict[str, Any]], list[str]]:
    payload = text.strip()
    if payload == NO_CANDIDATE:
        return [], []
    if not payload:
        return [], ["empty_output"]
    rows: list[dict[str, Any]] = []
    errors: list[str] = []
    for line_number, line in enumerate(payload.splitlines(), 1):
        parts = line.split("|")
        if len(parts) != len(EXPECTED_COLUMNS):
            errors.append(f"line {line_number}: expected=5 actual={len(parts)}")
            continue
        document_id, surface, normalized, category, confidence_text = parts
        try:
            confidence = float(confidence_text)
        except ValueError:
            confidence = math.nan
            errors.append(f"line {line_number}: confidence_not_float")
        if category not in {"A", "B", "C", "D"}:
            errors.append(f"line {line_number}: invalid_category={category!r}")
        if not math.isnan(confidence) and not 0.0 <= confidence <= 1.0:
            errors.append(f"line {line_number}: confidence_out_of_range")
        if any("\t" in value for value in parts):
            errors.append(f"line {line_number}: tab_in_field")
        rows.append(
            {
                "line_number": line_number,
                "raw_line": line,
                "document_id": document_id,
                "surface_text_raw": surface,
                "normalized_phrase": normalized,
                "category": category,
                "confidence": confidence,
            }
        )
    return rows, errors


def _quote_normalize(text: str) -> str:
    return text.translate(QUOTE_TRANSLATION)


def _strip_quotes_with_map(text: str) -> tuple[str, list[int]]:
    chars: list[str] = []
    indexes: list[int] = []
    for index, char in enumerate(text):
        if char in QUOTE_CHARS:
            continue
        chars.append(char.translate(QUOTE_TRANSLATION))
        indexes.append(index)
    return "".join(chars), indexes


def recover_surface(surface: str, canonical_text: str) -> tuple[str, str, int]:
    """只恢复可逆引号差异；不以语义近似替代逐字证据。"""
    if surface in canonical_text:
        return surface, "exact", canonical_text.find(surface)

    normalized_doc = _quote_normalize(canonical_text)
    normalized_surface = _quote_normalize(surface)
    position = normalized_doc.find(normalized_surface)
    if position >= 0:
        recovered = canonical_text[position : position + len(surface)]
        if _quote_normalize(recovered) == normalized_surface:
            return recovered, "quote_glyph", position

    stripped_doc, index_map = _strip_quotes_with_map(canonical_text)
    stripped_surface, _ = _strip_quotes_with_map(surface)
    position = stripped_doc.find(stripped_surface)
    if stripped_surface and position >= 0:
        start = index_map[position]
        end = index_map[position + len(stripped_surface) - 1] + 1
        if surface and surface[0] in QUOTE_CHARS and start > 0:
            if canonical_text[start - 1] in QUOTE_CHARS:
                start -= 1
        if end < len(canonical_text) and canonical_text[end] in QUOTE_CHARS:
            end += 1
        recovered = canonical_text[start:end]
        canonical_compare = "".join(
            char
            for char in _quote_normalize(recovered)
            if char not in {'"', "'"}
        )
        surface_compare = "".join(
            char
            for char in _quote_normalize(surface)
            if char not in {'"', "'"}
        )
        if canonical_compare == surface_compare:
            return recovered, "quote_insert_delete", start
    return "", "failed", -1


def _context_window(text: str, start: int, surface: str, radius: int = 120) -> str:
    if start < 0:
        return ""
    left = max(0, start - radius)
    right = min(len(text), start + len(surface) + radius)
    return text[left:right].strip()


def validate_candidate_rows(
    rows: Sequence[Mapping[str, Any]],
    *,
    batch: ExtractionBatch,
    documents: Mapping[str, Mapping[str, Any]],
) -> tuple[list[dict[str, Any]], list[str]]:
    allowed_documents = set(batch.document_ids)
    validated: list[dict[str, Any]] = []
    errors: list[str] = []
    for row in rows:
        line_number = int(row["line_number"])
        document_id = _safe_text(row["document_id"])
        if document_id not in allowed_documents or document_id not in documents:
            errors.append(f"line {line_number}: unknown_document_id={document_id}")
            continue
        category = _safe_text(row["category"])
        confidence = float(row["confidence"])
        if category not in {"A", "B", "C", "D"} or math.isnan(confidence):
            continue
        canonical = _safe_text(documents[document_id].get("content_text"))
        recovered = ""
        recovery = "failed"
        start = -1
        for unit in batch.units:
            if unit.document_id != document_id:
                continue
            unit_surface, unit_recovery, unit_start = recover_surface(
                _safe_text(row["surface_text_raw"]), unit.text
            )
            if unit_surface:
                recovered = unit_surface
                recovery = unit_recovery
                start = unit.char_start + unit_start
                break
        if not recovered:
            errors.append(f"line {line_number}: surface_not_bound")
            continue
        if canonical[start : start + len(recovered)] != recovered:
            errors.append(f"line {line_number}: recovered_offset_mismatch")
            continue
        source = documents[document_id]
        validated.append(
            {
                **dict(row),
                "surface_text": recovered,
                "surface_recovery": recovery,
                "surface_start": start,
                "evidence_context": _context_window(canonical, start, recovered),
                "source_root_id": _safe_text(source.get("source_root_id")),
                "document_type": _safe_text(source.get("document_type")),
                "title": _safe_text(source.get("title")),
                "uploader": _safe_text(source.get("uploader")),
                "publish_ts": _safe_text(source.get("publish_ts")),
                "content_hash": _safe_text(source.get("content_hash")),
                "pit_eligible": not _temporal_conflict(source),
                "batch_id": batch.batch_id,
                "unit_ids_json": _json(
                    [
                        unit.unit_id
                        for unit in batch.units
                        if unit.document_id == document_id
                    ]
                ),
            }
        )
    return validated, errors


class QoderPhraseClient:
    def __init__(
        self,
        config: QoderPhraseConfig,
        *,
        prompt_text: str,
        system_prompt: str,
    ) -> None:
        self.config = config
        self.prompt_text = prompt_text
        self.system_prompt = system_prompt
        self.prompt_hash = _sha256_text(prompt_text)
        self.system_prompt_hash = _sha256_text(system_prompt)

    def call(
        self,
        *,
        attachment_path: Path,
        correction: str = "",
        final_instruction: str = "",
    ) -> dict[str, Any]:
        query = self.prompt_text
        if correction:
            query += (
                "\n\n上一次输出未通过确定性校验。请重新阅读附件并完整重做，"
                "不要解释错误。校验问题如下：\n" + correction
            )
        query += (
            "\n\n"
            + (
                final_instruction
                or "请阅读附件中的全部报告，直接按上述逐行协议输出候选。"
            )
        )
        command = [
            self.config.executable,
            "-p",
            "-m",
            self.config.model,
            "--tools",
            "",
            "--output-format",
            "json",
            "--no-session-persistence",
            "--max-output-tokens",
            str(self.config.max_output_tokens),
            "--max-model-request-retries",
            "1",
            "--cwd",
            str(PROJECT_ROOT),
            "--system-prompt",
            self.system_prompt,
            "--attachment",
            str(attachment_path),
            query,
        ]
        started = time.monotonic()
        completed = subprocess.run(
            command,
            cwd=PROJECT_ROOT,
            text=True,
            capture_output=True,
            timeout=self.config.timeout_seconds,
        )
        wall_time = time.monotonic() - started
        envelope, result = parse_qoder_envelope(completed.stdout)
        if completed.returncode != 0:
            raise RuntimeError(
                f"qodercli returncode={completed.returncode}: "
                f"{completed.stderr[:1000]}"
            )
        return {
            "envelope": envelope,
            "result": result,
            "stderr": completed.stderr,
            "returncode": completed.returncode,
            "wall_time_seconds": round(wall_time, 3),
        }


def _checkpoint_matches(
    checkpoint: Mapping[str, Any],
    *,
    batch: ExtractionBatch,
    client: QoderPhraseClient,
) -> bool:
    return bool(
        checkpoint.get("status") == "valid"
        and checkpoint.get("batch_id") == batch.batch_id
        and checkpoint.get("model") == client.config.model
        and checkpoint.get("prompt_hash") == client.prompt_hash
        and checkpoint.get("system_prompt_hash") == client.system_prompt_hash
        and checkpoint.get("input_hash")
        == _sha256_text(_json([asdict(unit) for unit in batch.units]))
    )


def _process_batch(
    batch: ExtractionBatch,
    *,
    documents: Mapping[str, Mapping[str, Any]],
    client: QoderPhraseClient,
    checkpoint_root: Path,
    force: bool,
) -> dict[str, Any]:
    checkpoint_path = checkpoint_root / f"{batch.batch_id}.json"
    if checkpoint_path.exists() and not force:
        try:
            existing = json.loads(checkpoint_path.read_text(encoding="utf-8"))
        except json.JSONDecodeError:
            existing = {}
        if _checkpoint_matches(existing, batch=batch, client=client):
            return existing

    attachment_text = render_batch_attachment(batch, documents)
    attachment_hash = _sha256_text(attachment_text)
    input_hash = _sha256_text(_json([asdict(unit) for unit in batch.units]))
    attempts: list[dict[str, Any]] = []
    correction = ""
    provider_failures = 0
    schema_failures = 0
    final_rows: list[dict[str, Any]] = []
    final_errors: list[str] = []

    with tempfile.TemporaryDirectory(prefix="aqh_phrase_batch_") as tmp_dir:
        attachment = Path(tmp_dir) / f"{batch.batch_id}.md"
        attachment.write_text(attachment_text, encoding="utf-8")
        while (
            provider_failures < client.config.provider_attempts
            and schema_failures < client.config.schema_attempts
        ):
            attempt_number = len(attempts) + 1
            try:
                response = client.call(
                    attachment_path=attachment,
                    correction=correction,
                )
                parsed, parse_errors = parse_candidate_tsv(response["result"])
                validated, validation_errors = validate_candidate_rows(
                    parsed,
                    batch=batch,
                    documents=documents,
                )
                errors = parse_errors + validation_errors
                attempts.append(
                    {
                        "attempt": attempt_number,
                        "kind": "schema" if correction else "initial",
                        "provider_ok": True,
                        "wall_time_seconds": response["wall_time_seconds"],
                        "result": response["result"],
                        "stderr": response["stderr"],
                        "envelope": response["envelope"],
                        "parsed_rows": len(parsed),
                        "valid_rows": len(validated),
                        "errors": errors,
                    }
                )
                if not errors:
                    final_rows = validated
                    final_errors = []
                    break
                schema_failures += 1
                final_errors = errors
                correction = "\n".join(f"- {error}" for error in errors[:30])
            except (RuntimeError, subprocess.TimeoutExpired) as error:
                provider_failures += 1
                attempts.append(
                    {
                        "attempt": attempt_number,
                        "kind": "provider",
                        "provider_ok": False,
                        "error": str(error),
                    }
                )
                if provider_failures < client.config.provider_attempts:
                    time.sleep(
                        client.config.provider_backoff_seconds
                        * (2 ** (provider_failures - 1))
                    )
            except ValueError as error:
                schema_failures += 1
                final_errors = [str(error)]
                correction = f"- {error}"
                attempts.append(
                    {
                        "attempt": attempt_number,
                        "kind": "schema",
                        "provider_ok": True,
                        "error": str(error),
                    }
                )

    status = "valid" if not final_errors and any(
        attempt.get("provider_ok") for attempt in attempts
    ) else "failed"
    record = {
        "schema_version": SCHEMA_VERSION,
        "pipeline_version": PIPELINE_VERSION,
        "batch_id": batch.batch_id,
        "parent_batch_id": batch.parent_batch_id,
        "split_depth": batch.split_depth,
        "document_ids": list(batch.document_ids),
        "unit_ids": [unit.unit_id for unit in batch.units],
        "text_chars": batch.text_chars,
        "input_hash": input_hash,
        "attachment_hash": attachment_hash,
        "model": client.config.model,
        "prompt_hash": client.prompt_hash,
        "system_prompt_hash": client.system_prompt_hash,
        "candidate_limit": None,
        "status": status,
        "rows": final_rows,
        "errors": final_errors,
        "attempts": attempts,
        "completed_at": datetime.now(UTC).isoformat(),
    }
    _atomic_write_json(checkpoint_path, record)
    return record


def _bisect_unit(
    unit: ExtractionUnit,
    *,
    overlap_chars: int,
) -> tuple[ExtractionUnit, ExtractionUnit]:
    target = len(unit.text) // 2
    split = _preferred_split(unit.text, target)
    left_end = min(len(unit.text), split + overlap_chars)
    right_start = max(0, split - overlap_chars)
    parts = (
        (0, left_end, unit.text[:left_end]),
        (right_start, len(unit.text), unit.text[right_start:]),
    )
    children = []
    for index, (local_start, local_end, text) in enumerate(parts):
        start = unit.char_start + local_start
        end = unit.char_start + local_end
        children.append(
            ExtractionUnit(
                unit_id=_stable_id(
                    PIPELINE_VERSION,
                    unit.unit_id,
                    index,
                    start,
                    end,
                    _sha256_text(text),
                ),
                document_id=unit.document_id,
                segment_index=unit.segment_index,
                segment_count=unit.segment_count,
                char_start=start,
                char_end=end,
                text=text,
                split_depth=unit.split_depth + 1,
                parent_unit_id=unit.unit_id,
            )
        )
    return children[0], children[1]


def split_saturated_batch(
    batch: ExtractionBatch,
    *,
    config: PhrasePipelineConfig,
) -> list[ExtractionBatch]:
    """候选触顶时缩小输入；子批输出替代父批，避免静默截断。"""
    if len(batch.units) > 1:
        midpoint = len(batch.units) // 2
        groups = (batch.units[:midpoint], batch.units[midpoint:])
        return [
            _make_batch(
                group,
                split_depth=batch.split_depth + 1,
                parent_batch_id=batch.batch_id,
            )
            for group in groups
            if group
        ]
    unit = batch.units[0]
    if len(unit.text) <= config.min_split_chars:
        return []
    children = _bisect_unit(
        unit,
        overlap_chars=min(config.split_overlap_chars, max(0, len(unit.text) // 8)),
    )
    return [
        _make_batch(
            [child],
            split_depth=batch.split_depth + 1,
            parent_batch_id=batch.batch_id,
        )
        for child in children
    ]


def _batch_frame(records: Sequence[Mapping[str, Any]]) -> pd.DataFrame:
    rows = []
    for record in records:
        attempts = record.get("attempts", [])
        valid_rows = record.get("rows", [])
        rows.append(
            {
                "batch_id": record.get("batch_id"),
                "parent_batch_id": record.get("parent_batch_id"),
                "split_depth": record.get("split_depth"),
                "model": record.get("model"),
                "status": record.get("status"),
                "resolution": record.get("resolution", ""),
                "document_ids_json": _json(record.get("document_ids", [])),
                "unit_ids_json": _json(record.get("unit_ids", [])),
                "text_chars": record.get("text_chars"),
                "attempt_count": len(attempts),
                "provider_failure_count": sum(
                    not attempt.get("provider_ok", False) for attempt in attempts
                ),
                "candidate_count": len(valid_rows),
                "surface_recovered_count": sum(
                    row.get("surface_recovery") != "exact" for row in valid_rows
                ),
                "errors_json": _json(record.get("errors", [])),
                "input_hash": record.get("input_hash"),
                "prompt_hash": record.get("prompt_hash"),
                "system_prompt_hash": record.get("system_prompt_hash"),
                "completed_at": record.get("completed_at"),
            }
        )
    return pd.DataFrame(rows)


def _candidate_frame(records: Sequence[Mapping[str, Any]]) -> pd.DataFrame:
    rows = []
    for record in records:
        for row in record.get("rows", []):
            rows.append(
                {
                    **row,
                    "extractor_model": record.get("model"),
                    "prompt_hash": record.get("prompt_hash"),
                    "system_prompt_hash": record.get("system_prompt_hash"),
                    "pipeline_version": PIPELINE_VERSION,
                }
            )
    frame = pd.DataFrame(rows)
    if frame.empty:
        return frame
    frame["occurrence_id"] = frame.apply(
        lambda row: _stable_id(
            row["document_id"],
            row["surface_start"],
            row["surface_text"],
            row["normalized_phrase"],
        ),
        axis=1,
    )
    return frame.drop_duplicates("occurrence_id").sort_values(
        ["publish_ts", "document_id", "surface_start", "normalized_phrase"],
        kind="mergesort",
    )


def canonical_phrase_key(value: Any) -> str:
    """生成保守的词形归并键；保留 `+`，不做语义同义词合并。"""
    text = unicodedata.normalize("NFKC", _safe_text(value)).strip().casefold()
    return "".join(PHRASE_KEY_RE.findall(text))


def _strip_outer_quotes(text: str) -> str:
    value = text.strip()
    while len(value) >= 2 and value[0] in QUOTE_CHARS and value[-1] in QUOTE_CHARS:
        value = value[1:-1].strip()
    return value


def group_candidate_occurrences(occurrences: pd.DataFrame) -> pd.DataFrame:
    """将逐文档候选保守归并为 phrase sense 候选，支持强度与词义合法性分离。"""
    required = {
        "document_id",
        "surface_text",
        "normalized_phrase",
        "category",
        "evidence_context",
        "uploader",
        "publish_ts",
        "pit_eligible",
        "occurrence_id",
    }
    missing = required - set(occurrences.columns)
    if missing:
        raise ValueError(f"candidate_occurrence 缺少字段: {sorted(missing)}")
    if occurrences.empty:
        return pd.DataFrame()

    working = occurrences.copy()
    working["phrase_key"] = working["normalized_phrase"].map(canonical_phrase_key)
    fallback = working["surface_text"].map(canonical_phrase_key)
    working.loc[working["phrase_key"].eq(""), "phrase_key"] = fallback
    working = working.loc[working["phrase_key"].ne("")].copy()
    records: list[dict[str, Any]] = []
    for phrase_key, group in working.groupby("phrase_key", sort=True):
        normalized_counts = Counter(
            _strip_outer_quotes(_safe_text(value))
            for value in group["normalized_phrase"]
            if _safe_text(value).strip()
        )
        if normalized_counts:
            normalized_phrase = sorted(
                normalized_counts,
                key=lambda value: (-normalized_counts[value], len(value), value),
            )[0]
        else:
            normalized_phrase = sorted(
                {_safe_text(value) for value in group["surface_text"]},
                key=lambda value: (len(value), value),
            )[0]
        ordered = group.sort_values(
            ["publish_ts", "document_id", "surface_start", "occurrence_id"],
            kind="mergesort",
        )
        evidence_records = []
        seen_contexts: set[tuple[str, str]] = set()
        for row in ordered.to_dict("records"):
            context_key = (
                _safe_text(row["document_id"]),
                _safe_text(row["evidence_context"]),
            )
            if context_key in seen_contexts:
                continue
            seen_contexts.add(context_key)
            evidence_records.append(
                {
                    "occurrence_id": _safe_text(row["occurrence_id"]),
                    "document_id": _safe_text(row["document_id"]),
                    "title": _safe_text(row.get("title")),
                    "uploader": _safe_text(row["uploader"]),
                    "publish_ts": _safe_text(row["publish_ts"]),
                    "surface_text": _safe_text(row["surface_text"]),
                    "context": _safe_text(row["evidence_context"]),
                    "pit_eligible": bool(row["pit_eligible"]),
                }
            )
        pit_rows = ordered.loc[ordered["pit_eligible"].astype(bool)]
        document_count = int(ordered["document_id"].astype(str).nunique())
        author_count = int(
            ordered.loc[
                ordered["uploader"].fillna("").astype(str).str.strip().ne(""),
                "uploader",
            ]
            .astype(str)
            .nunique()
        )
        if author_count >= 2 and document_count >= 3:
            support_state = "cross_author_repeated"
        elif document_count >= 2:
            support_state = "same_corpus_repeated"
        else:
            support_state = "single_observation"
        phrase_id = f"phr_{_stable_id(phrase_key, 'sense_1', length=16)}"
        records.append(
            {
                "phrase_id": phrase_id,
                "phrase_key": phrase_key,
                "sense_id": "sense_1",
                "normalized_phrase": normalized_phrase,
                "surface_forms_json": _json(
                    sorted(
                        set(ordered["surface_text"].astype(str)),
                        key=lambda value: (len(value), value),
                    )
                ),
                "categories_predicted_json": _json(
                    sorted(set(ordered["category"].astype(str)))
                ),
                "document_count": document_count,
                "author_count": author_count,
                "occurrence_count": len(ordered),
                "pit_blocked_occurrence_count": int(
                    (~ordered["pit_eligible"].astype(bool)).sum()
                ),
                "first_seen_ts": (
                    _safe_text(pit_rows["publish_ts"].min())
                    if not pit_rows.empty
                    else ""
                ),
                "last_seen_ts": (
                    _safe_text(pit_rows["publish_ts"].max())
                    if not pit_rows.empty
                    else ""
                ),
                "support_state": support_state,
                "evidence_json": _json(evidence_records),
                "source_occurrence_ids_json": _json(
                    ordered["occurrence_id"].astype(str).tolist()
                ),
            }
        )
    return pd.DataFrame(records).sort_values(
        ["normalized_phrase", "phrase_id"], kind="mergesort"
    )


def render_phrase_group_attachment(
    groups: pd.DataFrame,
    *,
    title: str,
    max_contexts: int = 5,
) -> str:
    blocks = [f"# {title}"]
    for row in groups.to_dict("records"):
        evidence = json.loads(_safe_text(row["evidence_json"]) or "[]")
        contexts = [
            {
                "document_id": item["document_id"],
                "title": item["title"],
                "uploader": item["uploader"],
                "publish_ts": item["publish_ts"],
                "surface_text": item["surface_text"],
                "context": item["context"],
                "pit_eligible": item["pit_eligible"],
            }
            for item in evidence[:max_contexts]
        ]
        blocks.append(
            "\n".join(
                [
                    f"ID: {row['phrase_id']}",
                    f"normalized_phrase: {row['normalized_phrase']}",
                    f"surface_forms: {row['surface_forms_json']}",
                    (
                        f"document_count: {row['document_count']}; "
                        f"author_count: {row['author_count']}; "
                        f"support_state: {row['support_state']}"
                    ),
                    f"first_seen_ts: {row['first_seen_ts']}",
                    f"last_seen_ts: {row['last_seen_ts']}",
                    f"contexts: {_json(contexts)}",
                ]
            )
        )
    return "\n\n".join(blocks).strip() + "\n"


def parse_phrase_evaluation_tsv(
    text: str,
    *,
    expected_ids: set[str],
) -> tuple[pd.DataFrame, list[str]]:
    rows: list[dict[str, Any]] = []
    errors: list[str] = []
    seen: set[str] = set()
    for line_number, line in enumerate(text.strip().splitlines(), 1):
        parts = line.split("|")
        if len(parts) != 9:
            errors.append(f"line {line_number}: expected=9 actual={len(parts)}")
            continue
        phrase_id, phrase_type, *score_texts, normalization_text, reason = parts
        if phrase_id not in expected_ids:
            errors.append(f"line {line_number}: unexpected_id={phrase_id}")
        if phrase_id in seen:
            errors.append(f"line {line_number}: duplicate_id={phrase_id}")
        seen.add(phrase_id)
        if phrase_type not in {"alias", "expression", "jargon", "reject"}:
            errors.append(f"line {line_number}: invalid_type={phrase_type}")
        try:
            scores = [int(value) for value in score_texts]
        except ValueError:
            scores = [-1] * 5
            errors.append(f"line {line_number}: score_not_integer")
        if len(scores) != 5 or any(score not in range(5) for score in scores):
            errors.append(f"line {line_number}: score_out_of_range")
        try:
            normalization_ok = int(normalization_text)
        except ValueError:
            normalization_ok = -1
        if normalization_ok not in {0, 1}:
            errors.append(f"line {line_number}: invalid_normalization")
        rows.append(
            {
                "phrase_id": phrase_id,
                "phrase_type": phrase_type,
                "S1": scores[0],
                "S2": scores[1],
                "S3": scores[2],
                "S4": scores[3],
                "S5": scores[4],
                "normalization_ok": normalization_ok,
                "evaluation_reason": reason,
            }
        )
    missing = sorted(expected_ids - seen)
    if missing:
        errors.append(f"missing_ids={missing}")
    return pd.DataFrame(rows), errors


def assign_phrase_decisions(evaluations: pd.DataFrame) -> pd.DataFrame:
    """按类型阈值确定性派生 accepted/borderline/rejected。"""
    required = {
        "phrase_id",
        "phrase_type",
        "S1",
        "S2",
        "S3",
        "S4",
        "S5",
        "normalization_ok",
    }
    missing = required - set(evaluations.columns)
    if missing:
        raise ValueError(f"evaluation 缺少字段: {sorted(missing)}")
    records = []
    for row in evaluations.to_dict("records"):
        scores = [int(row[f"S{index}"]) for index in range(1, 6)]
        phrase_type = row["phrase_type"]
        normalization_ok = int(row["normalization_ok"]) == 1
        accepted = False
        borderline = False
        if normalization_ok and phrase_type == "alias":
            accepted = (
                scores[0] >= 3
                and scores[1] >= 2
                and scores[2] >= 3
                and scores[3] >= 2
                and scores[4] >= 3
            )
            borderline = sum(scores) >= 12 and scores[2] >= 2
        elif normalization_ok and phrase_type == "expression":
            accepted = (
                scores[0] >= 2
                and scores[1] >= 3
                and scores[2] >= 3
                and scores[3] >= 3
                and scores[4] >= 3
            )
            borderline = (
                sum(scores) >= 11 and scores[1] >= 2 and scores[2] >= 2
            )
        elif normalization_ok and phrase_type == "jargon":
            accepted = (
                scores[0] >= 3
                and scores[1] >= 3
                and scores[2] >= 3
                and scores[3] >= 3
                and scores[4] >= 2
            )
            borderline = sum(scores) >= 12 and min(scores[:4]) >= 2
        if phrase_type == "reject" or not normalization_ok:
            decision = "rejected"
        elif accepted:
            decision = f"accepted_{phrase_type}"
        elif borderline:
            decision = f"borderline_{phrase_type}"
        else:
            decision = "rejected"
        records.append(
            {
                **row,
                "score_total": sum(scores),
                "asset_decision": decision,
            }
        )
    return pd.DataFrame(records)


def parse_phrase_description_tsv(
    text: str,
    *,
    expected_ids: set[str],
) -> tuple[pd.DataFrame, list[str]]:
    rows: list[dict[str, Any]] = []
    errors: list[str] = []
    seen: set[str] = set()
    for line_number, line in enumerate(text.strip().splitlines(), 1):
        parts = line.split("|")
        if len(parts) != 5:
            errors.append(f"line {line_number}: expected=5 actual={len(parts)}")
            continue
        phrase_id, meaning, use_when, do_not_use_when, inference = parts
        if phrase_id not in expected_ids:
            errors.append(f"line {line_number}: unexpected_id={phrase_id}")
        if phrase_id in seen:
            errors.append(f"line {line_number}: duplicate_id={phrase_id}")
        seen.add(phrase_id)
        if not meaning.strip() or not use_when.strip() or not do_not_use_when.strip():
            errors.append(f"line {line_number}: required_text_empty")
        rows.append(
            {
                "phrase_id": phrase_id,
                "meaning_in_context": meaning,
                "use_when": use_when,
                "do_not_use_when": do_not_use_when,
                "inference": "" if inference == "-" else inference,
            }
        )
    missing = sorted(expected_ids - seen)
    if missing:
        errors.append(f"missing_ids={missing}")
    return pd.DataFrame(rows), errors


def run_extraction(
    *,
    documents: pd.DataFrame,
    output_root: Path,
    pipeline_config: PhrasePipelineConfig,
    qoder_config: QoderPhraseConfig,
    fallback_qoder_config: QoderPhraseConfig | None = None,
    prompt_text: str,
    system_prompt: str,
    force: bool = False,
    max_documents: int | None = None,
) -> dict[str, Any]:
    manifest = build_document_manifest(documents)
    if max_documents is not None:
        eligible_ids = set(
            manifest.loc[manifest["extract_eligible"]]
            .sort_values("corpus_order")
            .head(max_documents)["document_id"]
            .astype(str)
        )
        run_manifest = manifest.copy()
        run_manifest["selected_for_run"] = run_manifest["document_id"].isin(
            eligible_ids
        )
    else:
        eligible_ids = set(
            manifest.loc[manifest["extract_eligible"], "document_id"].astype(str)
        )
        run_manifest = manifest.copy()
        run_manifest["selected_for_run"] = run_manifest["extract_eligible"]

    existing_manifest_path = output_root / "document_manifest.parquet"
    if existing_manifest_path.exists():
        prior_manifest = pd.read_parquet(existing_manifest_path)
        if "selected_for_run" not in prior_manifest:
            raise ValueError(
                "已有短语 cache 的 document_manifest 缺 selected_for_run，"
                "请使用新的 --output-root。"
            )
        prior_selected = set(
            prior_manifest.loc[
                prior_manifest["selected_for_run"], "document_id"
            ].astype(str)
        )
        if prior_selected != eligible_ids:
            raise ValueError(
                "拒绝用不同文档范围覆盖已有短语 cache；"
                "样本测试和全量运行必须使用不同 --output-root。"
            )

    selected_documents = documents.loc[
        documents["document_id"].astype(str).isin(eligible_ids)
    ].copy()
    selected_manifest = manifest.loc[
        manifest["document_id"].astype(str).isin(eligible_ids)
    ].copy()
    units = build_extraction_units(
        selected_documents,
        selected_manifest,
        config=pipeline_config,
    )
    pending = pack_extraction_batches(units, config=pipeline_config)
    documents_lookup = _document_lookup(selected_documents)
    writer = CacheWriter(
        "panyue",
        "agent",
        "market_research_training_phrases",
        root=output_root,
    )
    initial_unit_frame = pd.DataFrame(
        [
            {
                **asdict(unit),
                "text_hash": _sha256_text(unit.text),
                "text_chars": len(unit.text),
            }
            for unit in units
        ]
    ).drop(columns=["text"], errors="ignore")
    initial_batch_plan = pd.DataFrame(
        [
            {
                "batch_id": batch.batch_id,
                "document_ids_json": _json(batch.document_ids),
                "unit_ids_json": _json([unit.unit_id for unit in batch.units]),
                "text_chars": batch.text_chars,
                "split_depth": batch.split_depth,
            }
            for batch in pending
        ]
    )
    writer.write_indicator("document_manifest", run_manifest)
    writer.write_indicator("extraction_units", initial_unit_frame)
    writer.write_indicator("initial_batch_plan", initial_batch_plan)
    _atomic_write_json(
        output_root / "run_state.json",
        {
            "status": "running",
            "pipeline_version": PIPELINE_VERSION,
            "model": qoder_config.model,
            "selected_documents": len(eligible_ids),
            "initial_units": len(units),
            "initial_batches": len(pending),
            "started_at": datetime.now(UTC).isoformat(),
        },
    )
    client = QoderPhraseClient(
        qoder_config,
        prompt_text=prompt_text,
        system_prompt=system_prompt,
    )
    checkpoint_root = output_root / "checkpoints" / qoder_config.model
    fallback_client = (
        QoderPhraseClient(
            fallback_qoder_config,
            prompt_text=prompt_text,
            system_prompt=system_prompt,
        )
        if fallback_qoder_config is not None
        else None
    )
    fallback_checkpoint_root = (
        output_root / "checkpoints" / fallback_qoder_config.model
        if fallback_qoder_config is not None
        else None
    )
    accepted_records: list[dict[str, Any]] = []
    superseded_records: list[dict[str, Any]] = []
    failed_records: list[dict[str, Any]] = []
    unresolved_caps: list[str] = []
    all_units = {unit.unit_id: unit for unit in units}

    while pending:
        current = pending
        pending = []
        results: list[dict[str, Any]] = []
        with ThreadPoolExecutor(max_workers=qoder_config.workers) as executor:
            futures = {
                executor.submit(
                    _process_batch,
                    batch,
                    documents=documents_lookup,
                    client=client,
                    checkpoint_root=checkpoint_root,
                    force=force,
                ): batch
                for batch in current
            }
            for future in as_completed(futures):
                batch = futures[future]
                try:
                    record = future.result()
                except BaseException as error:
                    record = {
                        "batch_id": batch.batch_id,
                        "parent_batch_id": batch.parent_batch_id,
                        "split_depth": batch.split_depth,
                        "document_ids": list(batch.document_ids),
                        "unit_ids": [unit.unit_id for unit in batch.units],
                        "text_chars": batch.text_chars,
                        "model": qoder_config.model,
                        "status": "failed",
                        "rows": [],
                        "errors": [repr(error)],
                        "attempts": [],
                    }
                results.append(record)

        for batch, record in zip(
            sorted(current, key=lambda value: value.batch_id),
            sorted(results, key=lambda value: value["batch_id"]),
            strict=True,
        ):
            if record.get("status") != "valid":
                if fallback_client is not None and fallback_checkpoint_root is not None:
                    primary_record = {
                        **record,
                        "resolution": "superseded_by_fallback",
                    }
                    superseded_records.append(primary_record)
                    try:
                        record = _process_batch(
                            batch,
                            documents=documents_lookup,
                            client=fallback_client,
                            checkpoint_root=fallback_checkpoint_root,
                            force=force,
                        )
                    except BaseException as error:
                        record = {
                            "batch_id": batch.batch_id,
                            "parent_batch_id": batch.parent_batch_id,
                            "split_depth": batch.split_depth,
                            "document_ids": list(batch.document_ids),
                            "unit_ids": [unit.unit_id for unit in batch.units],
                            "text_chars": batch.text_chars,
                            "model": fallback_qoder_config.model,
                            "status": "failed",
                            "resolution": "fallback_failed",
                            "rows": [],
                            "errors": [repr(error)],
                            "attempts": [],
                        }
                    else:
                        record = {
                            **record,
                            "resolution": (
                                "fallback_valid"
                                if record.get("status") == "valid"
                                else "fallback_failed"
                            ),
                        }
                if record.get("status") == "valid":
                    saturated = (
                        len(record.get("rows", []))
                        >= pipeline_config.candidate_limit
                    )
                    if saturated:
                        children = split_saturated_batch(
                            batch, config=pipeline_config
                        )
                        if children:
                            superseded_records.append(
                                {
                                    **record,
                                    "resolution": "fallback_saturated_split",
                                }
                            )
                            pending.extend(children)
                            for child in children:
                                for unit in child.units:
                                    all_units[unit.unit_id] = unit
                            continue
                        unresolved_caps.append(batch.batch_id)
                    accepted_records.append(record)
                    continue
                provider_succeeded = any(
                    attempt.get("provider_ok", False)
                    for attempt in record.get("attempts", [])
                )
                if provider_succeeded:
                    children = split_saturated_batch(
                        batch, config=pipeline_config
                    )
                    if children:
                        superseded_records.append(record)
                        pending.extend(children)
                        for child in children:
                            for unit in child.units:
                                all_units[unit.unit_id] = unit
                        continue
                failed_records.append(record)
                continue
            saturated = len(record.get("rows", [])) >= pipeline_config.candidate_limit
            if saturated:
                children = split_saturated_batch(batch, config=pipeline_config)
                if children:
                    superseded_records.append(record)
                    pending.extend(children)
                    for child in children:
                        for unit in child.units:
                            all_units[unit.unit_id] = unit
                    continue
                unresolved_caps.append(batch.batch_id)
            accepted_records.append(record)

    all_records = accepted_records + superseded_records + failed_records
    batch_frame = _batch_frame(all_records)
    candidate_frame = _candidate_frame(accepted_records)
    unit_frame = pd.DataFrame(
        [
            {
                **asdict(unit),
                "text_hash": _sha256_text(unit.text),
                "text_chars": len(unit.text),
            }
            for unit in all_units.values()
        ]
    ).drop(columns=["text"], errors="ignore").sort_values(
        ["document_id", "char_start", "split_depth", "unit_id"],
        kind="mergesort",
    )

    writer.write_indicator("document_manifest", run_manifest)
    writer.write_indicator("extraction_units", unit_frame)
    writer.write_indicator("batch_validation", batch_frame)
    writer.write_indicator("candidate_occurrence", candidate_frame)
    status_counts = run_manifest["coverage_status"].value_counts().to_dict()
    metrics = {
        "pipeline_version": PIPELINE_VERSION,
        "schema_version": SCHEMA_VERSION,
        "model": qoder_config.model,
        "fallback_model": (
            fallback_qoder_config.model
            if fallback_qoder_config is not None
            else None
        ),
        "all_documents": len(run_manifest),
        "selected_documents": len(eligible_ids),
        "coverage_status": status_counts,
        "initial_units": len(units),
        "accepted_batches": len(accepted_records),
        "superseded_saturated_batches": len(superseded_records),
        "failed_batches": len(failed_records),
        "unresolved_saturated_batches": unresolved_caps,
        "candidate_occurrences": len(candidate_frame),
        "prompt_hash": client.prompt_hash,
        "system_prompt_hash": client.system_prompt_hash,
        "pipeline_config": asdict(pipeline_config),
        "qoder_config": {
            **asdict(qoder_config),
            "executable": Path(qoder_config.executable).name,
        },
        "fallback_qoder_config": (
            {
                **asdict(fallback_qoder_config),
                "executable": Path(fallback_qoder_config.executable).name,
            }
            if fallback_qoder_config is not None
            else None
        ),
        "completed_at": datetime.now(UTC).isoformat(),
    }
    _atomic_write_json(output_root / "run_metrics.json", metrics)
    _atomic_write_json(
        output_root / "run_state.json",
        {
            "status": "complete" if not failed_records and not unresolved_caps else "incomplete",
            "pipeline_version": PIPELINE_VERSION,
            "model": qoder_config.model,
            "fallback_model": (
                fallback_qoder_config.model
                if fallback_qoder_config is not None
                else None
            ),
            "selected_documents": len(eligible_ids),
            "candidate_occurrences": len(candidate_frame),
            "failed_batches": len(failed_records),
            "unresolved_saturated_batches": len(unresolved_caps),
            "completed_at": metrics["completed_at"],
        },
    )
    code_hash = hashlib.sha256(
        Path(__file__).read_bytes()
        + prompt_text.encode("utf-8")
        + system_prompt.encode("utf-8")
    ).hexdigest()
    meta_path = writer.finalize(
        version=PIPELINE_VERSION,
        code_hash=code_hash,
        extra={
            "upstream": "panyue_corpus_agent_market_research_training_mac",
            "model": qoder_config.model,
            "fallback_model": (
                fallback_qoder_config.model
                if fallback_qoder_config is not None
                else None
            ),
            "all_documents": len(run_manifest),
            "selected_documents": len(eligible_ids),
            "candidate_occurrences": len(candidate_frame),
            "failed_batches": len(failed_records),
        },
    )
    navigation = (
        "> 导航: "
        "[[cache/panyue_corpus_agent_market_research_training_mac/meta|← MAC语料]] · "
        "[[cache/panyue_agent_market_research_training_phrases/PHRASE_AUDIT|短语审计]]\n\n"
    )
    _atomic_write_text(
        meta_path,
        navigation + meta_path.read_text(encoding="utf-8"),
    )
    audit_text = f"""# 专业短语抽取审计

> 导航: [[cache/panyue_agent_market_research_training_phrases/meta|← 运行元数据]] · [[cache/panyue_corpus_agent_market_research_training_mac/meta|MAC语料]]

## 覆盖

- canonical 文档: {len(run_manifest)}
- 有正文并选中: {len(eligible_ids)}
- missing_content: {status_counts.get("missing_content", 0)}
- missing_publish_time: {status_counts.get("missing_publish_time", 0)}
- candidate occurrences: {len(candidate_frame)}

## 运行

- model: {qoder_config.model}
- fallback model: {fallback_qoder_config.model if fallback_qoder_config is not None else "none"}
- accepted batches: {len(accepted_records)}
- saturated batches split: {len(superseded_records)}
- failed batches: {len(failed_records)}
- unresolved saturated batches: {len(unresolved_caps)}

## 下游

- [[cache/panyue_agent_market_research_training_phrases/meta|候选与批次表]]
- 候选必须继续经过类型评价、词义归并和语境边界生成，不能直接用于报告生成。
"""
    _atomic_write_text(output_root / "PHRASE_AUDIT.md", audit_text)
    return metrics


def read_canonical_documents(input_root: Path = DEFAULT_INPUT_ROOT) -> pd.DataFrame:
    path = input_root / "documents.parquet"
    if not path.exists():
        raise FileNotFoundError(f"缺少 canonical documents.parquet: {path}")
    return pd.read_parquet(path)
