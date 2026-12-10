"""金融报告八段 FeaturePack 的 Terra 请求与确定性引用校验。"""

from __future__ import annotations

from dataclasses import dataclass
from hashlib import sha256
import json
from pathlib import Path
from typing import Any, Mapping, Sequence

from .config import ConfigBound, ProjectConfig
from .data_annotation import SourceSpan


FEATURE_PACK_SCHEMA_VERSION = "report_feature_pack.v1"
_PROMPT_DIR = Path(__file__).with_name("prompts")
SYSTEM_PROMPT_PATH = _PROMPT_DIR / "financial_report_eight_section.system.v1.txt"
OUTPUT_SCHEMA_PATH = _PROMPT_DIR / "report_feature_pack.v1.schema.json"

SECTION_KEYS = (
    "primary_request_and_intent",
    "key_market_concepts_and_regime",
    "reference_data_and_evidence",
    "core_conflicts",
    "causal_logic_and_problem_solving",
    "conclusions_and_market_mapping",
    "errors_revisions_invalidations_and_pending_questions",
    "current_state_provenance_and_handoff",
)


class FeaturePackError(ValueError):
    """八段抽取结果违反 schema、引用或配置身份。"""


def _canonical_json(value: Any) -> str:
    return json.dumps(
        value,
        ensure_ascii=False,
        sort_keys=True,
        separators=(",", ":"),
    )


def _hash_text(value: str) -> str:
    return sha256(value.encode("utf-8")).hexdigest()


@dataclass(frozen=True)
class ValidatedFeaturePack:
    schema_version: str
    document_id: str
    sections: Mapping[str, Any]
    config_hash: str
    prompt_hash: str
    schema_hash: str
    payload_hash: str

    @property
    def summary_text(self) -> str:
        return _canonical_json(self.sections)

    @property
    def reference_text(self) -> str:
        section = self.sections["reference_data_and_evidence"]
        return _canonical_json(section["evidence_items"])

    def to_dict(self) -> dict[str, Any]:
        return {
            "schema_version": self.schema_version,
            "document_id": self.document_id,
            "sections": self.sections,
            "config_hash": self.config_hash,
            "prompt_hash": self.prompt_hash,
            "schema_hash": self.schema_hash,
            "payload_hash": self.payload_hash,
        }


class TerraTargetExtractor(ConfigBound):
    """只构建/校验目标，不拥有 qodercli transport 或 staging。"""

    def __init__(self, cfg: ProjectConfig) -> None:
        super().__init__(cfg)
        if cfg.get("target.extractor_schema") != FEATURE_PACK_SCHEMA_VERSION:
            raise FeaturePackError("target.extractor_schema 必须为 report_feature_pack.v1")
        if cfg.get("target.sections") != 8:
            raise FeaturePackError("target.sections 必须为 8")
        control = cfg.get("models.control.target_extractor")
        if control != {
            "executor": "qodercli",
            "model": "DeepSeek-V4-Flash",
            "reasoning_effort": "none",
        }:
            raise FeaturePackError(
                "目标抽取器必须固定为 qodercli DeepSeek-V4-Flash"
            )

    def build_request(
        self,
        cfg: ProjectConfig,
        *,
        document_id: str,
        title: str,
        publish_ts: str,
        report_type: str,
        authors_or_institution: str | None,
        source_spans: Sequence[SourceSpan],
    ) -> dict[str, Any]:
        self.require_config(cfg)
        if not document_id:
            raise FeaturePackError("document_id 不得为空")
        if not source_spans:
            raise FeaturePackError("source_spans 不得为空")
        ids = [span.source_span_id for span in source_spans]
        if len(ids) != len(set(ids)):
            raise FeaturePackError("source_span_id 重复")
        return {
            "schema_version": FEATURE_PACK_SCHEMA_VERSION,
            "input": {
                "document_id": document_id,
                "title": title,
                "publish_ts": publish_ts,
                "report_type": report_type,
                "authors_or_institution": authors_or_institution,
                "source_spans": [
                    {
                        "source_span_id": span.source_span_id,
                        "text": span.text,
                    }
                    for span in source_spans
                ],
            },
            "runtime": {
                "executor": "qodercli",
                "model": "DeepSeek-V4-Flash",
                "reasoning_effort": "none",
                "config_hash": cfg.config_hash,
            },
        }

    def validate(
        self,
        cfg: ProjectConfig,
        *,
        document_id: str,
        source_spans: Sequence[SourceSpan],
        response: Mapping[str, Any] | str,
    ) -> ValidatedFeaturePack:
        self.require_config(cfg)
        payload = _decode_response(response)
        if set(payload) != {"schema_version", "document_id", "sections"}:
            raise FeaturePackError("FeaturePack 顶层字段必须严格匹配 schema")
        if payload["schema_version"] != FEATURE_PACK_SCHEMA_VERSION:
            raise FeaturePackError("FeaturePack schema_version 非法")
        if payload["document_id"] != document_id:
            raise FeaturePackError("FeaturePack document_id 不匹配")
        sections = payload["sections"]
        if not isinstance(sections, Mapping):
            raise FeaturePackError("FeaturePack sections 必须是对象")
        if tuple(sections.keys()) != SECTION_KEYS:
            raise FeaturePackError(
                "FeaturePack 必须按冻结顺序包含八段，实际 "
                f"{tuple(sections.keys())!r}"
            )
        known_span_ids = {span.source_span_id for span in source_spans}
        referenced_span_ids = _collect_source_span_ids(sections)
        unknown = referenced_span_ids - known_span_ids
        if unknown:
            raise FeaturePackError(f"FeaturePack 含未知 source_span_id: {sorted(unknown)}")
        _validate_cross_references(sections)
        prompt_hash = _hash_text(SYSTEM_PROMPT_PATH.read_text(encoding="utf-8"))
        schema_hash = _hash_text(
            _canonical_json(json.loads(OUTPUT_SCHEMA_PATH.read_text(encoding="utf-8")))
        )
        canonical_payload = {
            "schema_version": FEATURE_PACK_SCHEMA_VERSION,
            "document_id": document_id,
            "sections": sections,
        }
        return ValidatedFeaturePack(
            schema_version=FEATURE_PACK_SCHEMA_VERSION,
            document_id=document_id,
            sections=sections,
            config_hash=cfg.config_hash,
            prompt_hash=prompt_hash,
            schema_hash=schema_hash,
            payload_hash=_hash_text(_canonical_json(canonical_payload)),
        )


def _decode_response(response: Mapping[str, Any] | str) -> Mapping[str, Any]:
    if isinstance(response, str):
        try:
            response = json.loads(response)
        except json.JSONDecodeError as exc:
            raise FeaturePackError("FeaturePack response 不是合法 JSON") from exc
    if not isinstance(response, Mapping):
        raise FeaturePackError("FeaturePack response 必须是对象")
    return response


def _collect_source_span_ids(value: Any) -> set[str]:
    found: set[str] = set()
    if isinstance(value, Mapping):
        for key, child in value.items():
            if key == "source_span_id" and isinstance(child, str):
                found.add(child)
            elif key == "source_span_ids":
                if not isinstance(child, list) or any(
                    not isinstance(item, str) for item in child
                ):
                    raise FeaturePackError("source_span_ids 必须是字符串数组")
                found.update(child)
            else:
                found.update(_collect_source_span_ids(child))
    elif isinstance(value, list):
        for child in value:
            found.update(_collect_source_span_ids(child))
    return found


def _ids(items: Any, key: str, section: str) -> set[str]:
    if not isinstance(items, list):
        raise FeaturePackError(f"{section} 必须是数组")
    result: set[str] = set()
    for position, item in enumerate(items):
        if not isinstance(item, Mapping) or not isinstance(item.get(key), str):
            raise FeaturePackError(f"{section}[{position}].{key} 缺失")
        item_id = item[key]
        if item_id in result:
            raise FeaturePackError(f"{section} 的 {key} 重复: {item_id}")
        result.add(item_id)
    return result


def _validate_cross_references(sections: Mapping[str, Any]) -> None:
    evidence_section = sections["reference_data_and_evidence"]
    conflict_section = sections["core_conflicts"]
    logic_section = sections["causal_logic_and_problem_solving"]
    conclusion_section = sections["conclusions_and_market_mapping"]
    if not all(
        isinstance(section, Mapping)
        for section in (
            evidence_section,
            conflict_section,
            logic_section,
            conclusion_section,
        )
    ):
        raise FeaturePackError("八段核心章节必须是对象")
    evidence_ids = _ids(
        evidence_section.get("evidence_items"),
        "evidence_id",
        "evidence_items",
    )
    conflict_ids = _ids(
        conflict_section.get("conflict_cards"),
        "conflict_id",
        "conflict_cards",
    )
    edge_ids = _ids(logic_section.get("causal_edges"), "edge_id", "causal_edges")
    conclusion_ids = _ids(
        conclusion_section.get("conclusions"),
        "conclusion_id",
        "conclusions",
    )
    if not conclusion_ids and any(
        bool(section.get(key))
        for section, key in (
            (evidence_section, "evidence_items"),
            (conflict_section, "conflict_cards"),
            (logic_section, "causal_edges"),
        )
    ):
        raise FeaturePackError("存在研究原子但 conclusions 为空")
    allowed_by_key = {
        "evidence_refs": evidence_ids,
        "conflict_refs": conflict_ids,
        "causal_edge_refs": edge_ids,
        "conclusion_refs": conclusion_ids,
    }

    def walk(value: Any) -> None:
        if isinstance(value, Mapping):
            for key, child in value.items():
                if key in allowed_by_key:
                    if not isinstance(child, list):
                        raise FeaturePackError(f"{key} 必须是数组")
                    dangling = {
                        item for item in child if isinstance(item, str)
                    } - allowed_by_key[key]
                    if dangling:
                        raise FeaturePackError(f"{key} 含悬空引用: {sorted(dangling)}")
                else:
                    walk(child)
        elif isinstance(value, list):
            for child in value:
                walk(child)

    walk(sections)

