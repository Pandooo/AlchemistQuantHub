"""Fail-closed source-span annotation contract for ContextNetwork v1.2.0.

This module deliberately has no data-source, matrix, or persistence dependency.  A
caller supplies deterministic source spans and owns the staging artifact lifecycle;
the module only builds a constrained model request and validates the response before
returning an extractively reconstructed clean text value.
"""

from __future__ import annotations

from dataclasses import asdict, dataclass
from hashlib import sha256
import json
from pathlib import Path
from typing import Any, Callable, Mapping, Sequence


ANNOTATION_SCHEMA_VERSION = "document_annotation.v1"
REQUIRED_EXECUTOR = "qodercli"
REQUIRED_MODEL = "DeepSeek-V4-Flash"
REQUIRED_REASONING_EFFORT = "none"
_PROMPT_DIR = Path(__file__).with_name("prompts")
_SYSTEM_PROMPT_PATH = _PROMPT_DIR / "document_annotation.system.v1.txt"
_SCHEMA_PATH = _PROMPT_DIR / "document_annotation.v1.schema.json"
SYSTEM_PROMPT_PATH = _SYSTEM_PROMPT_PATH
OUTPUT_SCHEMA_PATH = _SCHEMA_PATH


class AnnotationContractError(ValueError):
    """Raised whenever an annotation cannot be safely used downstream."""


class ConfigurationMismatchError(AnnotationContractError):
    """Raised when a caller tries to reuse an annotator under another config."""


@dataclass(frozen=True)
class SourceSpan:
    """An immutable, pre-existing slice of a document in original order."""

    source_span_id: str
    text: str


@dataclass(frozen=True)
class SpanDecision:
    """The only model-authorized mutation decision for one source span."""

    source_span_id: str
    action: str
    reason: str


@dataclass(frozen=True)
class TopicSuggestion:
    """A document-level Topic label without generated document content."""

    role: str
    topic_code: str


@dataclass(frozen=True)
class ValidatedDocumentAnnotation:
    """Validated labels plus extractively reconstructed clean text."""

    schema_version: str
    document_id: str
    config_hash: str
    source_span_decisions: tuple[SpanDecision, ...]
    topic_suggestions: tuple[TopicSuggestion, ...]
    quality_status: str
    clean_text: str
    prompt_hash: str
    schema_hash: str

    @property
    def primary_topic_code(self) -> str | None:
        return next(
            (
                suggestion.topic_code
                for suggestion in self.topic_suggestions
                if suggestion.role == "primary"
            ),
            None,
        )

    @property
    def secondary_topic_code(self) -> str | None:
        return next(
            (
                suggestion.topic_code
                for suggestion in self.topic_suggestions
                if suggestion.role == "secondary"
            ),
            None,
        )

    def to_staging_payload(self, cfg: Any) -> dict[str, Any]:
        """Render a serializable result; persistence is intentionally caller-owned."""

        _assert_config(cfg, expected_config_hash=self.config_hash)
        return {
            "schema_version": self.schema_version,
            "document_id": self.document_id,
            "config_hash": self.config_hash,
            "source_span_decisions": [
                asdict(decision) for decision in self.source_span_decisions
            ],
            "topic_suggestions": [
                asdict(suggestion) for suggestion in self.topic_suggestions
            ],
            "primary_topic_code": self.primary_topic_code,
            "secondary_topic_code": self.secondary_topic_code,
            "quality_status": self.quality_status,
            "clean_text": self.clean_text,
            "prompt_hash": self.prompt_hash,
            "schema_hash": self.schema_hash,
        }


InvokeCallable = Callable[[Mapping[str, Any]], Mapping[str, Any] | str]


def compute_config_hash(cfg: Any) -> str:
    """Return a stable identity hash for a resolved config object or mapping."""

    explicit_hash = _cfg_lookup(cfg, "config_hash", default=None)
    if explicit_hash is not None:
        if not isinstance(explicit_hash, str) or not explicit_hash.strip():
            raise AnnotationContractError("cfg.config_hash must be a non-empty string")
        return explicit_hash
    canonical = _canonicalize(cfg)
    encoded = json.dumps(
        canonical,
        ensure_ascii=False,
        sort_keys=True,
        separators=(",", ":"),
    ).encode("utf-8")
    return sha256(encoded).hexdigest()


def build_annotation_request(
    cfg: Any,
    document_id: str,
    source_spans: Sequence[SourceSpan | Mapping[str, Any]],
    *,
    expected_config_hash: str | None = None,
    document_context: Mapping[str, Any] | None = None,
    allowed_topics: Sequence[Mapping[str, Any]] | None = None,
) -> dict[str, Any]:
    """Build the complete constrained request passed to the injected model callable."""

    config_hash = _assert_config(cfg, expected_config_hash=expected_config_hash)
    normalized_spans = _normalize_source_spans(source_spans)
    if not isinstance(document_id, str) or not document_id.strip():
        raise AnnotationContractError("document_id must be a non-empty string")
    system_prompt = _load_system_prompt()
    schema = _load_schema()
    input_payload: dict[str, Any] = {
        "schema_version": ANNOTATION_SCHEMA_VERSION,
        "document_id": document_id,
        "source_spans": [asdict(span) for span in normalized_spans],
    }
    if document_context is not None:
        input_payload["document_context"] = _canonicalize(document_context)
    if allowed_topics is not None:
        input_payload["allowed_topics"] = _canonicalize(allowed_topics)
    return {
        "system_prompt": system_prompt,
        "response_schema": schema,
        "input": input_payload,
        "runtime": {
            "executor": REQUIRED_EXECUTOR,
            "model": REQUIRED_MODEL,
            "reasoning_effort": REQUIRED_REASONING_EFFORT,
            "config_hash": config_hash,
        },
    }


def validate_document_annotation(
    cfg: Any,
    document_id: str,
    source_spans: Sequence[SourceSpan | Mapping[str, Any]],
    response: Mapping[str, Any] | str,
    *,
    expected_config_hash: str | None = None,
) -> ValidatedDocumentAnnotation:
    """Fail closed on any generated text, invalid labels, or incomplete span coverage."""

    config_hash = _assert_config(cfg, expected_config_hash=expected_config_hash)
    normalized_spans = _normalize_source_spans(source_spans)
    payload = _decode_response(response)
    _validate_response_shape(payload)

    if payload["schema_version"] != ANNOTATION_SCHEMA_VERSION:
        raise AnnotationContractError("annotation schema_version is not document_annotation.v1")
    if payload["document_id"] != document_id:
        raise AnnotationContractError("annotation document_id does not match the requested document")

    decisions = _validate_decisions(normalized_spans, payload["source_span_decisions"])
    topics = _validate_topics(cfg, payload["topic_suggestions"])
    quality_status = _validate_short_label(payload["quality_status"], "quality_status")
    if quality_status not in {"usable", "suspect", "insufficient", "reject"}:
        raise AnnotationContractError(
            "quality_status 必须是 usable/suspect/insufficient/reject"
        )

    decisions_by_id = {decision.source_span_id: decision for decision in decisions}
    clean_text = "".join(
        span.text
        for span in normalized_spans
        if decisions_by_id[span.source_span_id].action == "keep"
    )
    return ValidatedDocumentAnnotation(
        schema_version=ANNOTATION_SCHEMA_VERSION,
        document_id=document_id,
        config_hash=config_hash,
        source_span_decisions=tuple(decisions),
        topic_suggestions=tuple(topics),
        quality_status=quality_status,
        clean_text=clean_text,
        prompt_hash=_sha256_text(_load_system_prompt()),
        schema_hash=_sha256_text(_canonical_json(_load_schema())),
    )


class CodexTerraAnnotator:
    """Injected-callable boundary for the fixed Terra xhigh annotation role."""

    def __init__(self, cfg: Any, invoke: InvokeCallable) -> None:
        self.config_hash = _assert_config(cfg)
        if not callable(invoke):
            raise AnnotationContractError("invoke must be callable")
        self._invoke = invoke

    def annotate(
        self,
        cfg: Any,
        document_id: str,
        source_spans: Sequence[SourceSpan | Mapping[str, Any]],
    ) -> ValidatedDocumentAnnotation:
        """Call the injected transport and deterministically validate its response."""

        request = build_annotation_request(
            cfg,
            document_id,
            source_spans,
            expected_config_hash=self.config_hash,
        )
        response = self._invoke(request)
        return validate_document_annotation(
            cfg,
            document_id,
            source_spans,
            response,
            expected_config_hash=self.config_hash,
        )


def _assert_config(cfg: Any, *, expected_config_hash: str | None = None) -> str:
    cleaning_cfg = _cfg_lookup(
        cfg,
        "data.semantic_cleaning_and_labeling",
        default=None,
    )
    if cleaning_cfg is None:
        raise AnnotationContractError("cfg.data.semantic_cleaning_and_labeling is required")
    required_values = {
        "executor": REQUIRED_EXECUTOR,
        "model": REQUIRED_MODEL,
        "reasoning_effort": REQUIRED_REASONING_EFFORT,
        "input_unit": "deterministic_source_span",
        "output_schema": ANNOTATION_SCHEMA_VERSION,
        "cleaned_text_mode": "extractive_keep_spans",
        "freeform_text_rewrite_allowed": False,
        "raw_write_allowed": False,
        "require_complete_span_coverage": True,
    }
    for key, expected_value in required_values.items():
        actual_value = _cfg_lookup(cleaning_cfg, key, default=None)
        if actual_value != expected_value:
            raise AnnotationContractError(
                f"cfg.data.semantic_cleaning_and_labeling.{key} must be {expected_value!r}, "
                f"got {actual_value!r}"
            )
    configured_max_topics = _cfg_lookup(
        cfg,
        "data.registry.max_topics_per_document",
        default=None,
    )
    if configured_max_topics != 2:
        raise AnnotationContractError("cfg.data.registry.max_topics_per_document must be 2")
    config_hash = compute_config_hash(cfg)
    if expected_config_hash is not None and config_hash != expected_config_hash:
        raise ConfigurationMismatchError(
            "cfg hash mismatch: annotator state cannot be reused under another config"
        )
    return config_hash


def _normalize_source_spans(
    source_spans: Sequence[SourceSpan | Mapping[str, Any]],
) -> tuple[SourceSpan, ...]:
    if isinstance(source_spans, (str, bytes)) or not isinstance(source_spans, Sequence):
        raise AnnotationContractError("source_spans must be a non-empty ordered sequence")
    normalized: list[SourceSpan] = []
    seen_ids: set[str] = set()
    for position, value in enumerate(source_spans):
        if isinstance(value, SourceSpan):
            span = value
        elif isinstance(value, Mapping):
            span_id = value.get("source_span_id")
            text = value.get("text")
            span = SourceSpan(source_span_id=span_id, text=text)
        else:
            raise AnnotationContractError(f"source span at position {position} is not an object")
        if not isinstance(span.source_span_id, str) or not span.source_span_id.strip():
            raise AnnotationContractError(f"source span at position {position} has an invalid ID")
        if span.source_span_id in seen_ids:
            raise AnnotationContractError(f"duplicate input source_span_id: {span.source_span_id}")
        if not isinstance(span.text, str):
            raise AnnotationContractError(f"source span {span.source_span_id} text must be a string")
        seen_ids.add(span.source_span_id)
        normalized.append(span)
    if not normalized:
        raise AnnotationContractError("source_spans must contain at least one span")
    return tuple(normalized)


def _decode_response(response: Mapping[str, Any] | str) -> Mapping[str, Any]:
    if isinstance(response, str):
        try:
            response = json.loads(response)
        except json.JSONDecodeError as exc:
            raise AnnotationContractError("annotation response is not valid JSON") from exc
    if not isinstance(response, Mapping):
        raise AnnotationContractError("annotation response must be a JSON object")
    return response


def _validate_response_shape(payload: Mapping[str, Any]) -> None:
    allowed_keys = {
        "schema_version",
        "document_id",
        "source_span_decisions",
        "topic_suggestions",
        "quality_status",
    }
    actual_keys = set(payload)
    missing = allowed_keys - actual_keys
    unexpected = actual_keys - allowed_keys
    if missing:
        raise AnnotationContractError(f"annotation response missing required fields: {sorted(missing)}")
    if unexpected:
        raise AnnotationContractError(
            "annotation response contains forbidden generated fields: "
            f"{sorted(unexpected)}"
        )
    if not isinstance(payload["source_span_decisions"], list):
        raise AnnotationContractError("source_span_decisions must be an array")
    if not isinstance(payload["topic_suggestions"], list):
        raise AnnotationContractError("topic_suggestions must be an array")


def _validate_decisions(
    source_spans: Sequence[SourceSpan],
    values: Sequence[Any],
) -> list[SpanDecision]:
    known_ids = {span.source_span_id for span in source_spans}
    seen_ids: set[str] = set()
    decisions: list[SpanDecision] = []
    for position, value in enumerate(values):
        if not isinstance(value, Mapping):
            raise AnnotationContractError(f"decision at position {position} is not an object")
        allowed_keys = {"source_span_id", "action", "reason"}
        missing = allowed_keys - set(value)
        unexpected = set(value) - allowed_keys
        if missing or unexpected:
            raise AnnotationContractError(
                f"decision at position {position} has invalid fields: "
                f"missing={sorted(missing)}, unexpected={sorted(unexpected)}"
            )
        span_id = value["source_span_id"]
        if not isinstance(span_id, str) or not span_id:
            raise AnnotationContractError(f"decision at position {position} has invalid source_span_id")
        if span_id not in known_ids:
            raise AnnotationContractError(f"unknown source_span_id in annotation: {span_id}")
        if span_id in seen_ids:
            raise AnnotationContractError(f"duplicate source_span_id in annotation: {span_id}")
        action = value["action"]
        if not isinstance(action, str):
            raise AnnotationContractError(f"invalid action type for source_span_id {span_id}")
        if action not in {"keep", "drop"}:
            raise AnnotationContractError(f"invalid action for source_span_id {span_id}: {action!r}")
        reason = _validate_short_label(value["reason"], f"reason for {span_id}", max_length=280)
        seen_ids.add(span_id)
        decisions.append(SpanDecision(source_span_id=span_id, action=action, reason=reason))
    missing_ids = known_ids - seen_ids
    if missing_ids:
        raise AnnotationContractError(
            f"annotation must cover every source_span_id exactly once; missing={sorted(missing_ids)}"
        )
    return decisions


def _validate_topics(cfg: Any, values: Sequence[Any]) -> list[TopicSuggestion]:
    max_topics = _cfg_lookup(cfg, "data.registry.max_topics_per_document", default=None)
    if not values:
        raise AnnotationContractError(
            "topic_suggestions 必须至少包含 primary；无法分类时使用 UNKNOWN"
        )
    if len(values) > max_topics:
        raise AnnotationContractError(
            f"topic_suggestions exceeds the configured maximum of {max_topics}"
        )
    seen_roles: set[str] = set()
    topics: list[TopicSuggestion] = []
    for position, value in enumerate(values):
        if not isinstance(value, Mapping):
            raise AnnotationContractError(f"topic suggestion at position {position} is not an object")
        allowed_keys = {"role", "topic_code"}
        missing = allowed_keys - set(value)
        unexpected = set(value) - allowed_keys
        if missing or unexpected:
            raise AnnotationContractError(
                f"topic suggestion at position {position} has invalid fields: "
                f"missing={sorted(missing)}, unexpected={sorted(unexpected)}"
            )
        role = value["role"]
        if not isinstance(role, str):
            raise AnnotationContractError(f"invalid topic role type at position {position}")
        if role not in {"primary", "secondary"}:
            raise AnnotationContractError(f"invalid topic role at position {position}: {role!r}")
        if role in seen_roles:
            raise AnnotationContractError(f"duplicate topic role in annotation: {role}")
        if role == "secondary" and "primary" not in seen_roles:
            raise AnnotationContractError("secondary topic requires a primary topic")
        topic_code = _validate_short_label(value["topic_code"], f"topic_code at position {position}")
        seen_roles.add(role)
        topics.append(TopicSuggestion(role=role, topic_code=topic_code))
    return topics


def _validate_short_label(value: Any, field_name: str, *, max_length: int = 128) -> str:
    if not isinstance(value, str):
        raise AnnotationContractError(f"{field_name} must be a string")
    if not value.strip():
        raise AnnotationContractError(f"{field_name} must not be empty")
    if len(value) > max_length:
        raise AnnotationContractError(f"{field_name} exceeds {max_length} characters")
    return value


def _load_system_prompt() -> str:
    try:
        return _SYSTEM_PROMPT_PATH.read_text(encoding="utf-8")
    except OSError as exc:
        raise AnnotationContractError("document annotation system prompt is unavailable") from exc


def _load_schema() -> Mapping[str, Any]:
    try:
        return json.loads(_SCHEMA_PATH.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise AnnotationContractError("document annotation schema is unavailable") from exc


def _cfg_lookup(cfg: Any, dotted_path: str, *, default: Any) -> Any:
    if not isinstance(cfg, Mapping):
        if "." not in dotted_path and hasattr(cfg, dotted_path):
            return getattr(cfg, dotted_path)
        if hasattr(cfg, "get"):
            try:
                return cfg.get(dotted_path)
            except (KeyError, ValueError):
                return default
    current = cfg
    for part in dotted_path.split("."):
        if isinstance(current, Mapping):
            if part not in current:
                return default
            current = current[part]
        else:
            if not hasattr(current, part):
                return default
            current = getattr(current, part)
    return current


def _canonicalize(value: Any) -> Any:
    if isinstance(value, Mapping):
        return {str(key): _canonicalize(item) for key, item in value.items()}
    if isinstance(value, (list, tuple)):
        return [_canonicalize(item) for item in value]
    if isinstance(value, (str, int, float, bool)) or value is None:
        return value
    if hasattr(value, "__dict__"):
        return _canonicalize(vars(value))
    raise AnnotationContractError(f"cfg contains a non-serializable value: {type(value).__name__}")


def _canonical_json(value: Any) -> str:
    return json.dumps(
        _canonicalize(value),
        ensure_ascii=False,
        sort_keys=True,
        separators=(",", ":"),
    )


def _sha256_text(value: str) -> str:
    return sha256(value.encode("utf-8")).hexdigest()
