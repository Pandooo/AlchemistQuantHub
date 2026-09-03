"""TopicRegistry v1.2：Terra 语义归并，确定性分配稳定 topic_code。

模型只能决定“哪些既有源标签语义等价”以及组的可读名称；稳定代码、覆盖校验、
版本哈希与 UNKNOWN 均由确定性程序生成。后续扩展必须复用已持久化 registry，
不能重新编号既有 Topic。
"""

from __future__ import annotations

from dataclasses import dataclass
from hashlib import sha256
import json
import re
from typing import Any, Mapping, Sequence

from .config import ConfigBound, ProjectConfig


TOPIC_REGISTRY_SCHEMA_VERSION = "topic_registry.v1"
TOPIC_DISCOVERY_SCHEMA_VERSION = "topic_registry_discovery.v1"
UNKNOWN_TOPIC_CODE = "UNKNOWN"


class TopicRegistryError(ValueError):
    """Topic registry 或 Terra 归并输出违反冻结合同。"""


def _canonical_json(value: Any) -> str:
    return json.dumps(
        value,
        ensure_ascii=False,
        sort_keys=True,
        separators=(",", ":"),
    )


def _normalize_label(value: Any) -> str:
    if not isinstance(value, str):
        raise TopicRegistryError("Topic label 必须是字符串")
    normalized = re.sub(r"\s+", " ", value).strip()
    if not normalized:
        raise TopicRegistryError("Topic label 不得为空")
    return normalized


def _stable_topic_code(canonical_label: str, occupied: set[str]) -> str:
    digest = sha256(canonical_label.casefold().encode("utf-8")).hexdigest().upper()
    for width in (12, 16, 24, 32, 64):
        code = f"TOPIC_{digest[:width]}"
        if code not in occupied:
            return code
    raise TopicRegistryError("Topic code SHA256 冲突")


@dataclass(frozen=True)
class TopicEntry:
    topic_code: str
    canonical_label: str
    description: str
    aliases: tuple[str, ...]
    effective_from: str
    created_from: str

    def to_dict(self) -> dict[str, Any]:
        return {
            "topic_code": self.topic_code,
            "canonical_label": self.canonical_label,
            "description": self.description,
            "aliases": list(self.aliases),
            "effective_from": self.effective_from,
            "created_from": self.created_from,
        }


@dataclass(frozen=True)
class TopicRegistry:
    schema_version: str
    registry_version: str
    entries: tuple[TopicEntry, ...]

    @property
    def codes(self) -> tuple[str, ...]:
        return tuple(entry.topic_code for entry in self.entries)

    @property
    def model_options(self) -> tuple[dict[str, Any], ...]:
        return tuple(
            {
                "topic_code": entry.topic_code,
                "canonical_label": entry.canonical_label,
                "description": entry.description,
                "aliases": list(entry.aliases),
            }
            for entry in self.entries
        )

    def require_code(self, topic_code: str) -> None:
        if topic_code not in self.codes:
            raise TopicRegistryError(f"未知 topic_code: {topic_code!r}")

    def to_dict(self) -> dict[str, Any]:
        return {
            "schema_version": self.schema_version,
            "registry_version": self.registry_version,
            "entries": [entry.to_dict() for entry in self.entries],
        }

    @classmethod
    def from_dict(cls, payload: Mapping[str, Any]) -> "TopicRegistry":
        if payload.get("schema_version") != TOPIC_REGISTRY_SCHEMA_VERSION:
            raise TopicRegistryError("TopicRegistry schema_version 非法")
        raw_entries = payload.get("entries")
        if not isinstance(raw_entries, list) or not raw_entries:
            raise TopicRegistryError("TopicRegistry entries 必须为非空数组")
        entries = tuple(
            TopicEntry(
                topic_code=_normalize_label(item["topic_code"]),
                canonical_label=_normalize_label(item["canonical_label"]),
                description=_normalize_label(item["description"]),
                aliases=tuple(_normalize_label(alias) for alias in item["aliases"]),
                effective_from=_normalize_label(item["effective_from"]),
                created_from=_normalize_label(item["created_from"]),
            )
            for item in raw_entries
        )
        _validate_entries(entries)
        canonical = {
            "schema_version": TOPIC_REGISTRY_SCHEMA_VERSION,
            "entries": [entry.to_dict() for entry in entries],
        }
        expected_version = sha256(_canonical_json(canonical).encode("utf-8")).hexdigest()
        if payload.get("registry_version") != expected_version:
            raise TopicRegistryError("TopicRegistry registry_version 与内容不一致")
        return cls(
            schema_version=TOPIC_REGISTRY_SCHEMA_VERSION,
            registry_version=expected_version,
            entries=entries,
        )


class TopicRegistryBuilder(ConfigBound):
    """验证 Terra 归并提议并生成不可变 TopicRegistry。"""

    def __init__(self, cfg: ProjectConfig) -> None:
        super().__init__(cfg)
        if cfg.get("data.registry.unknown_topic_code") != UNKNOWN_TOPIC_CODE:
            raise TopicRegistryError("v1.2 unknown_topic_code 必须为 UNKNOWN")

    def build_discovery_request(
        self,
        cfg: ProjectConfig,
        source_topic_counts: Mapping[str, int],
    ) -> dict[str, Any]:
        self.require_config(cfg)
        normalized: dict[str, int] = {}
        for raw_label, raw_count in source_topic_counts.items():
            label = _normalize_label(raw_label)
            count = int(raw_count)
            if count < 0:
                raise TopicRegistryError(f"Topic count 不得为负: {label!r}")
            if label in normalized:
                raise TopicRegistryError(f"标准化后 Topic label 重复: {label!r}")
            normalized[label] = count
        if not normalized:
            raise TopicRegistryError("source_topic_counts 不得为空")
        return {
            "schema_version": TOPIC_DISCOVERY_SCHEMA_VERSION,
            "task": (
                "把语义重复的历史报告 Topic 标签归并为互相尽量独立的金融研究 "
                "Topic；每个输入标签必须恰好进入一个 group 或 unknown_labels。"
            ),
            "constraints": {
                "do_not_predefine_beta": True,
                "aliases_must_come_from_input": True,
                "cover_every_source_label_once": True,
                "unknown_for_noise_or_non_research": True,
                "max_topics_per_document": cfg.get(
                    "data.registry.max_topics_per_document"
                ),
            },
            "source_topics": [
                {"label": label, "document_count": normalized[label]}
                for label in sorted(normalized)
            ],
            "runtime": {
                "executor": cfg.get("models.control.data_cleaner_labeler.executor"),
                "model": cfg.get("models.control.data_cleaner_labeler.model"),
                "reasoning_effort": cfg.get(
                    "models.control.data_cleaner_labeler.reasoning_effort"
                ),
                "config_hash": cfg.config_hash,
            },
        }

    def materialize(
        self,
        cfg: ProjectConfig,
        source_topic_counts: Mapping[str, int],
        response: Mapping[str, Any] | str,
        *,
        effective_from: str,
    ) -> TopicRegistry:
        self.require_config(cfg)
        request = self.build_discovery_request(cfg, source_topic_counts)
        source_labels = {
            item["label"] for item in request["source_topics"]
        }
        payload = _decode_response(response)
        if set(payload) != {"schema_version", "groups", "unknown_labels"}:
            raise TopicRegistryError("Topic discovery 顶层字段必须严格匹配 schema")
        if payload["schema_version"] != TOPIC_DISCOVERY_SCHEMA_VERSION:
            raise TopicRegistryError("Topic discovery schema_version 非法")
        groups = payload["groups"]
        unknown_labels = payload["unknown_labels"]
        if not isinstance(groups, list) or not isinstance(unknown_labels, list):
            raise TopicRegistryError("groups/unknown_labels 必须为数组")

        covered: list[str] = []
        pending: list[tuple[str, str, tuple[str, ...]]] = []
        for position, group in enumerate(groups):
            if not isinstance(group, Mapping):
                raise TopicRegistryError(f"group[{position}] 必须是对象")
            if set(group) != {"canonical_label", "description", "aliases"}:
                raise TopicRegistryError(f"group[{position}] 字段非法")
            canonical = _normalize_label(group["canonical_label"])
            description = _normalize_label(group["description"])
            raw_aliases = group["aliases"]
            if not isinstance(raw_aliases, list) or not raw_aliases:
                raise TopicRegistryError(f"group[{position}].aliases 必须为非空数组")
            aliases = tuple(_normalize_label(alias) for alias in raw_aliases)
            if len(set(aliases)) != len(aliases):
                raise TopicRegistryError(f"group[{position}] aliases 重复")
            if any(alias not in source_labels for alias in aliases):
                raise TopicRegistryError(f"group[{position}] 伪造了输入之外的 alias")
            covered.extend(aliases)
            pending.append((canonical, description, tuple(sorted(aliases))))

        normalized_unknown = [_normalize_label(label) for label in unknown_labels]
        if any(label not in source_labels for label in normalized_unknown):
            raise TopicRegistryError("unknown_labels 含输入之外的标签")
        covered.extend(normalized_unknown)
        if len(covered) != len(set(covered)):
            raise TopicRegistryError("源 Topic 标签被重复归并")
        missing = source_labels - set(covered)
        if missing:
            raise TopicRegistryError(f"源 Topic 标签未完整覆盖: {sorted(missing)}")

        occupied = {UNKNOWN_TOPIC_CODE}
        entries: list[TopicEntry] = []
        for canonical, description, aliases in sorted(
            pending, key=lambda item: (item[0].casefold(), item[2])
        ):
            code = _stable_topic_code(canonical, occupied)
            occupied.add(code)
            entries.append(
                TopicEntry(
                    topic_code=code,
                    canonical_label=canonical,
                    description=description,
                    aliases=aliases,
                    effective_from=effective_from,
                    created_from="codex_terra_topic_merge_v1",
                )
            )
        entries.append(
            TopicEntry(
                topic_code=UNKNOWN_TOPIC_CODE,
                canonical_label="未知或非研究主题",
                description="无法稳定归入已有金融研究主题，或属于噪音/非研究材料。",
                aliases=tuple(sorted(normalized_unknown)),
                effective_from=effective_from,
                created_from="deterministic_unknown_bucket_v1",
            )
        )
        entries_tuple = tuple(entries)
        _validate_entries(entries_tuple)
        canonical = {
            "schema_version": TOPIC_REGISTRY_SCHEMA_VERSION,
            "entries": [entry.to_dict() for entry in entries_tuple],
        }
        version = sha256(_canonical_json(canonical).encode("utf-8")).hexdigest()
        return TopicRegistry(
            schema_version=TOPIC_REGISTRY_SCHEMA_VERSION,
            registry_version=version,
            entries=entries_tuple,
        )


def _decode_response(response: Mapping[str, Any] | str) -> Mapping[str, Any]:
    if isinstance(response, str):
        try:
            response = json.loads(response)
        except json.JSONDecodeError as exc:
            raise TopicRegistryError("Topic discovery response 不是合法 JSON") from exc
    if not isinstance(response, Mapping):
        raise TopicRegistryError("Topic discovery response 必须是对象")
    return response


def _validate_entries(entries: Sequence[TopicEntry]) -> None:
    codes = [entry.topic_code for entry in entries]
    if len(codes) != len(set(codes)):
        raise TopicRegistryError("TopicRegistry topic_code 重复")
    if codes.count(UNKNOWN_TOPIC_CODE) != 1:
        raise TopicRegistryError("TopicRegistry 必须且只能包含一个 UNKNOWN")
    aliases = [alias for entry in entries for alias in entry.aliases]
    if len(aliases) != len(set(aliases)):
        raise TopicRegistryError("TopicRegistry alias 跨 entry 重复")

