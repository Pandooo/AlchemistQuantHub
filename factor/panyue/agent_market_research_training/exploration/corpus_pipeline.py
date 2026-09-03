"""统一 Word 源矩阵 → Terra staging → owner-derived 资料矩阵的前处理管线。"""

from __future__ import annotations

import json
import os
from collections.abc import Mapping, Sequence
from concurrent.futures import Future, ThreadPoolExecutor, as_completed
from hashlib import sha256
from pathlib import Path
from typing import Any, Protocol

import pandas as pd

from quant_core.data.adapter.cache_writer import CacheWriter
from quant_core.matrix import MatrixAdapter
from quant_core.runtime import resolve_cache_dir

from .qoder_control_runtime import QoderControlInvocation
from .config import ConfigBound, ProjectConfig
from .data_annotation import (
    OUTPUT_SCHEMA_PATH as ANNOTATION_SCHEMA_PATH,
)
from .data_annotation import (
    SYSTEM_PROMPT_PATH as ANNOTATION_PROMPT_PATH,
)
from .data_annotation import (
    SourceSpan,
    build_annotation_request,
    validate_document_annotation,
)
from .target_extraction import (
    OUTPUT_SCHEMA_PATH as TARGET_SCHEMA_PATH,
)
from .target_extraction import (
    SECTION_KEYS,
    FeaturePackError,
    TerraTargetExtractor,
    ValidatedFeaturePack,
)
from .target_extraction import (
    SYSTEM_PROMPT_PATH as TARGET_PROMPT_PATH,
)
from .topic_registry import (
    UNKNOWN_TOPIC_CODE,
    TopicRegistry,
    TopicRegistryBuilder,
)

SOURCE_MATRIX_NAME = "mac_cn_doc_research_word_pit_text"
STAGING_SCHEMA_VERSION = "research_corpus_staging.v1"
STAGING_CACHE_NAME = "market_research_training_v1_2_staging"
STAGING_PUBLISHED_RUN = "published_run.json"
_PROMPT_DIR = Path(__file__).with_name("prompts")
TOPIC_PROMPT_PATH = _PROMPT_DIR / "topic_registry_discovery.system.v1.txt"
TOPIC_SCHEMA_PATH = _PROMPT_DIR / "topic_registry_discovery.v1.schema.json"
_PIPELINE_CONTRACT_PATHS = (
    Path(__file__),
    Path(__file__).with_name("data_annotation.py"),
    Path(__file__).with_name("target_extraction.py"),
    Path(__file__).with_name("topic_registry.py"),
    ANNOTATION_PROMPT_PATH,
    ANNOTATION_SCHEMA_PATH,
    TARGET_PROMPT_PATH,
    TARGET_SCHEMA_PATH,
    TOPIC_PROMPT_PATH,
    TOPIC_SCHEMA_PATH,
)


class CorpusPipelineError(RuntimeError):
    """源矩阵、Terra staging 或完成性门失败。"""


class JsonRuntime(Protocol):
    def invoke(
        self,
        cfg: ProjectConfig,
        request: Mapping[str, Any],
        *,
        system_prompt_path: str | Path,
        output_schema_path: str | Path,
    ) -> QoderControlInvocation: ...


def _canonical_json(value: Any) -> str:
    return json.dumps(
        value,
        ensure_ascii=False,
        sort_keys=True,
        separators=(",", ":"),
    )


def _sha256_text(value: str) -> str:
    return sha256(value.encode("utf-8")).hexdigest()


_CONTROL_PLANE_IDENTITY_FIELDS = ("executor", "model", "reasoning_effort")


def _approved_control_plane_source_identity(cfg: ProjectConfig) -> dict[str, str]:
    """从 config 已校验的批准 delta 回取 data_cleaner_labeler 控制面 source 身份。

    config.py 已 fail-closed 校验每条 delta（target==当前值、批准工件 hash 绑定）；
    无 delta 的字段不回代，保持现行请求值（普通迁移路径行为不变）。
    """

    prefix = "models.control.data_cleaner_labeler."
    deltas = cfg.get(
        "runtime.provider_circuit_breaker.migration.approved_non_circuit_deltas"
    )
    identity: dict[str, str] = {}
    for delta in deltas or ():
        if not isinstance(delta, Mapping):
            continue
        path = str(delta.get("path") or "")
        if not path.startswith(prefix):
            continue
        field = path[len(prefix):]
        if field not in _CONTROL_PLANE_IDENTITY_FIELDS:
            continue
        source_value = delta.get("source_value")
        if isinstance(source_value, str) and source_value:
            identity[field] = source_value
    return identity


def corpus_pipeline_contract_hash() -> str:
    """冻结语料 Prompt/Schema/校验代码；任一变化都禁止 resume 旧记录。"""

    digest = sha256()
    for path in _PIPELINE_CONTRACT_PATHS:
        resolved = path.resolve()
        if not resolved.is_file():
            raise CorpusPipelineError(f"语料 pipeline contract 缺文件: {resolved}")
        digest.update(resolved.name.encode("utf-8"))
        digest.update(b"\0")
        digest.update(resolved.read_bytes())
        digest.update(b"\0")
    return digest.hexdigest()


def split_source_spans(text: str) -> tuple[SourceSpan, ...]:
    """按源换行边界切分且保持逐字可逆；不设置隐含 token/字符超参。"""

    if not isinstance(text, str):
        raise CorpusPipelineError("源正文必须是字符串")
    parts = text.splitlines(keepends=True)
    if not parts:
        parts = [text]
    spans = tuple(
        SourceSpan(
            source_span_id=(
                f"span_{position:05d}_"
                f"{_sha256_text(f'{position}\\0{part}')[:12]}"
            ),
            text=part,
        )
        for position, part in enumerate(parts)
    )
    if "".join(span.text for span in spans) != text:
        raise CorpusPipelineError("source span 切分不可逆")
    return spans


def source_matrix_hash(frame: pd.DataFrame) -> str:
    required = {
        "title",
        "content_text",
        "canonical_content_hash",
        "topic_titles_json",
        "source_document_type",
        "publish_ts",
    }
    missing = required - set(frame.columns)
    if missing:
        raise CorpusPipelineError(f"源 matrix 缺字段: {sorted(missing)}")
    digest = sha256()
    for index, row in frame.sort_index(kind="stable").iterrows():
        payload = {
            "index": [str(value) for value in index],
            "title": str(row["title"] or ""),
            "content_hash": str(row["canonical_content_hash"] or ""),
            "topic_titles_json": str(row["topic_titles_json"] or "[]"),
            "source_document_type": str(row["source_document_type"] or ""),
            "publish_ts": str(row["publish_ts"]),
        }
        digest.update(_canonical_json(payload).encode("utf-8"))
        digest.update(b"\n")
    return digest.hexdigest()


def source_topic_counts(frame: pd.DataFrame) -> dict[str, int]:
    counts: dict[str, int] = {}
    for raw in frame["topic_titles_json"].fillna("[]"):
        try:
            labels = json.loads(str(raw))
        except json.JSONDecodeError as exc:
            raise CorpusPipelineError("topic_titles_json 非法") from exc
        if not isinstance(labels, list):
            raise CorpusPipelineError("topic_titles_json 必须是数组")
        for value in labels:
            label = str(value).strip()
            if label:
                counts[label] = counts.get(label, 0) + 1
    if not counts:
        raise CorpusPipelineError("源 matrix 没有可构建 TopicRegistry 的标签")
    return counts


def _alias_equivalent_topic_map(
    prior_registry: TopicRegistry,
    registry: TopicRegistry,
) -> dict[str, str]:
    """仅把 alias 集完全相同的旧 Topic 视为语义等价。"""

    current_by_aliases: dict[tuple[str, ...], str] = {}
    for entry in registry.entries:
        aliases = tuple(sorted(entry.aliases))
        if aliases in current_by_aliases:
            raise CorpusPipelineError("当前 TopicRegistry alias 集不唯一")
        current_by_aliases[aliases] = entry.topic_code
    mapping: dict[str, str] = {}
    for entry in prior_registry.entries:
        aliases = tuple(sorted(entry.aliases))
        current_code = current_by_aliases.get(aliases)
        if current_code is not None:
            mapping[entry.topic_code] = current_code
    if mapping.get(UNKNOWN_TOPIC_CODE) != UNKNOWN_TOPIC_CODE:
        raise CorpusPipelineError("TopicRegistry UNKNOWN 无法语义等价迁移")
    return dict(sorted(mapping.items()))


def _migrate_topic_suggestions(
    values: Any,
    *,
    topic_map: Mapping[str, str],
    prior_registry: TopicRegistry,
    registry: TopicRegistry,
) -> tuple[list[dict[str, str]], str]:
    """旧主 Topic 被移除时提升旧次 Topic，否则确定性归 UNKNOWN。"""

    if not isinstance(values, list):
        raise CorpusPipelineError("previous topic_suggestions 非数组")
    prior_codes = set(prior_registry.codes)
    by_role: dict[str, str] = {}
    for value in values:
        if not isinstance(value, Mapping):
            raise CorpusPipelineError("previous topic_suggestions 含非对象")
        role = str(value.get("role") or "")
        code = str(value.get("topic_code") or "")
        if role not in {"primary", "secondary"} or role in by_role:
            raise CorpusPipelineError("previous topic_suggestions role 非法")
        if code not in prior_codes:
            raise CorpusPipelineError("previous topic_suggestions code 非法")
        by_role[role] = code
    if "primary" not in by_role:
        raise CorpusPipelineError("previous topic_suggestions 缺 primary")

    mapped_primary = topic_map.get(by_role["primary"])
    mapped_secondary = topic_map.get(by_role.get("secondary", ""))
    if mapped_primary is None:
        if mapped_secondary and mapped_secondary != UNKNOWN_TOPIC_CODE:
            primary = mapped_secondary
            secondary = None
            action = "promoted_secondary"
        else:
            primary = UNKNOWN_TOPIC_CODE
            secondary = None
            action = "fallback_unknown"
    else:
        primary = mapped_primary
        secondary = (
            mapped_secondary
            if mapped_secondary not in {None, primary, UNKNOWN_TOPIC_CODE}
            and primary != UNKNOWN_TOPIC_CODE
            else None
        )
        action = "alias_equivalent"

    registry.require_code(primary)
    suggestions = [{"role": "primary", "topic_code": primary}]
    if secondary is not None:
        registry.require_code(secondary)
        suggestions.append({"role": "secondary", "topic_code": secondary})
    return suggestions, action


def _wall_time_naive_series(values: pd.Series) -> pd.Series:
    parsed = pd.to_datetime(values, errors="coerce")
    if parsed.isna().any():
        raise CorpusPipelineError("源 matrix 含非法 publish_ts")
    if getattr(parsed.dt, "tz", None) is not None:
        parsed = parsed.dt.tz_convert(
            "Asia/Shanghai"
        ).dt.tz_localize(None)
    return parsed


def experiment_corpus_source(
    cfg: ProjectConfig,
    frame: pd.DataFrame,
) -> pd.DataFrame:
    """首 Fold 只物化开发期与当年封版期；更晚年份随 walk-forward 新 run 处理。"""

    if "publish_ts" not in frame:
        raise CorpusPipelineError("源 matrix 缺 publish_ts")
    publish_ts = _wall_time_naive_series(frame["publish_ts"])
    start = pd.Timestamp(cfg.get("data.split.corpus_start"))
    end = pd.Timestamp(cfg.get("data.split.corpus_end"))
    selected = frame.loc[publish_ts.between(start, end, inclusive="both")]
    if selected.empty:
        raise CorpusPipelineError("当前 Fold 的 source corpus 为空")
    return selected


def topic_discovery_source(
    cfg: ProjectConfig,
    frame: pd.DataFrame,
) -> pd.DataFrame:
    """只暴露固定训练日历内的源标签，test/封版期不得参与 Topic 合并。"""

    if "publish_ts" not in frame:
        raise CorpusPipelineError("源 matrix 缺 publish_ts")
    publish_ts = _wall_time_naive_series(frame["publish_ts"])
    start = pd.Timestamp(cfg.get("data.split.development_start"))
    end = pd.Timestamp(cfg.get("data.split.training_end"))
    selected = frame.loc[publish_ts.between(start, end, inclusive="both")]
    if selected.empty:
        raise CorpusPipelineError("TopicRegistry train-only discovery 集为空")
    return selected


class CorpusStagingStore(ConfigBound):
    """CacheWriter 管理的冻结 staging；逐文档 JSON 原子写，最终统一 parquet。"""

    def __init__(
        self,
        cfg: ProjectConfig,
        *,
        root: str | Path | None = None,
    ) -> None:
        super().__init__(cfg)
        self.base_root: Path | None = None
        if root is None:
            self.base_root = resolve_cache_dir(
                "panyue",
                "agent",
                STAGING_CACHE_NAME,
            )
            run_root = self.base_root / "runs" / cfg.corpus_config_hash
        else:
            run_root = Path(root)
        self.writer = CacheWriter(
            "panyue",
            "agent",
            STAGING_CACHE_NAME,
            root=run_root,
        )
        self.records_dir = self.writer.root / "records"
        self.records_dir.mkdir(parents=True, exist_ok=True)

    @property
    def root(self) -> Path:
        return self.writer.root

    def record_path(self, cfg: ProjectConfig, document_id: str) -> Path:
        self.require_config(cfg)
        return self.records_dir / f"{_sha256_text(document_id)}.json"

    def load_record(
        self,
        cfg: ProjectConfig,
        document_id: str,
    ) -> dict[str, Any] | None:
        path = self.record_path(cfg, document_id)
        if not path.is_file():
            return None
        payload = json.loads(path.read_text(encoding="utf-8"))
        if payload.get("document_id") != document_id:
            raise CorpusPipelineError(f"staging 文件 document_id 冲突: {path}")
        return payload

    def write_record(
        self,
        cfg: ProjectConfig,
        record: Mapping[str, Any],
    ) -> Path:
        self.require_config(cfg)
        document_id = str(record.get("document_id") or "")
        if not document_id:
            raise CorpusPipelineError("staging record 缺 document_id")
        path = self.record_path(cfg, document_id)
        tmp = path.with_suffix(".json.tmp")
        tmp.write_text(_canonical_json(record), encoding="utf-8")
        os.replace(tmp, path)
        return path

    def write_topic_registry(
        self,
        cfg: ProjectConfig,
        registry: TopicRegistry,
        *,
        source_hash: str,
        discovery_source_hash: str,
        discovery_document_count: int,
        invocation: QoderControlInvocation,
    ) -> None:
        self.require_config(cfg)
        _atomic_json(self.root / "topic_registry.json", registry.to_dict())
        _atomic_json(
            self.root / "topic_registry_manifest.json",
            {
                "schema_version": "topic_registry_manifest.v1",
                "config_hash": cfg.config_hash,
                "corpus_config_hash": cfg.corpus_config_hash,
                "source_matrix": SOURCE_MATRIX_NAME,
                "source_matrix_hash": source_hash,
                "corpus_start": cfg.get("data.split.corpus_start"),
                "corpus_end": cfg.get("data.split.corpus_end"),
                "discovery_scope": "train_only_fixed_calendar",
                "discovery_start": cfg.get(
                    "data.split.development_start"
                ),
                "discovery_end": cfg.get("data.split.training_end"),
                "discovery_source_hash": discovery_source_hash,
                "discovery_document_count": int(discovery_document_count),
                "registry_version": registry.registry_version,
                "model": invocation.model,
                "reasoning_effort": invocation.reasoning_effort,
                "cli_version": invocation.cli_version,
                "prompt_hash": invocation.prompt_hash,
                "request_hash": invocation.request_hash,
                "response_hash": invocation.response_hash,
            },
        )

    def load_topic_registry(
        self,
        cfg: ProjectConfig,
        *,
        source_hash: str,
        discovery_source_hash: str,
    ) -> TopicRegistry | None:
        self.require_config(cfg)
        registry_path = self.root / "topic_registry.json"
        manifest_path = self.root / "topic_registry_manifest.json"
        if not registry_path.is_file() or not manifest_path.is_file():
            return None
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
        expected = {
            "corpus_config_hash": cfg.corpus_config_hash,
            "source_matrix_hash": source_hash,
            "corpus_start": cfg.get("data.split.corpus_start"),
            "corpus_end": cfg.get("data.split.corpus_end"),
            "discovery_scope": "train_only_fixed_calendar",
            "discovery_start": cfg.get("data.split.development_start"),
            "discovery_end": cfg.get("data.split.training_end"),
            "discovery_source_hash": discovery_source_hash,
        }
        for key, value in expected.items():
            if manifest.get(key) != value:
                raise CorpusPipelineError(
                    f"TopicRegistry {key} 不匹配，禁止跨语料合同复用"
                )
        registry = TopicRegistry.from_dict(
            json.loads(registry_path.read_text(encoding="utf-8"))
        )
        if registry.registry_version != manifest.get("registry_version"):
            raise CorpusPipelineError("TopicRegistry manifest 版本不一致")
        return registry

    def seed_topic_registry(
        self,
        cfg: ProjectConfig,
        registry: TopicRegistry,
        *,
        source_hash: str,
        discovery_source_hash: str,
        discovery_document_count: int,
        prior_manifest: Mapping[str, Any],
    ) -> None:
        """确定性播种旧 run 的 TopicRegistry；保留旧 LLM 审计并显式记录播种血缘。"""

        self.require_config(cfg)
        _atomic_json(self.root / "topic_registry.json", registry.to_dict())
        _atomic_json(
            self.root / "topic_registry_manifest.json",
            {
                "schema_version": "topic_registry_manifest.v1",
                "config_hash": cfg.config_hash,
                "corpus_config_hash": cfg.corpus_config_hash,
                "source_matrix": SOURCE_MATRIX_NAME,
                "source_matrix_hash": source_hash,
                "corpus_start": cfg.get("data.split.corpus_start"),
                "corpus_end": cfg.get("data.split.corpus_end"),
                "discovery_scope": "train_only_fixed_calendar",
                "discovery_start": cfg.get(
                    "data.split.development_start"
                ),
                "discovery_end": cfg.get("data.split.training_end"),
                "discovery_source_hash": discovery_source_hash,
                "discovery_document_count": int(discovery_document_count),
                "registry_version": registry.registry_version,
                "model": prior_manifest.get("model"),
                "reasoning_effort": prior_manifest.get("reasoning_effort"),
                "cli_version": prior_manifest.get("cli_version"),
                "prompt_hash": prior_manifest.get("prompt_hash"),
                "request_hash": prior_manifest.get("request_hash"),
                "response_hash": prior_manifest.get("response_hash"),
                "seeded_from_corpus_config_hash": prior_manifest.get(
                    "corpus_config_hash"
                ),
                "seeded_from_source_matrix_hash": prior_manifest.get(
                    "source_matrix_hash"
                ),
                "seeded_from_discovery_source_hash": prior_manifest.get(
                    "discovery_source_hash"
                ),
                "seed_policy": "deterministic_identical_discovery_request",
                "llm_reinvoked": False,
            },
        )

    def finalize(
        self,
        cfg: ProjectConfig,
        source_frame: pd.DataFrame,
        registry: TopicRegistry,
        *,
        source_hash: str,
        require_complete: bool,
    ) -> pd.DataFrame:
        self.require_config(cfg)
        contract_hash = corpus_pipeline_contract_hash()
        rows: list[dict[str, Any]] = []
        failures: list[str] = []
        for index, source_row in source_frame.sort_index(kind="stable").iterrows():
            document_id = str(index[2])
            record = self.load_record(cfg, document_id)
            if record is None:
                failures.append(f"{document_id}:missing")
                continue
            if record.get("status") != "complete":
                failures.append(f"{document_id}:{record.get('status')}")
                continue
            if record.get("corpus_config_hash") != cfg.corpus_config_hash:
                failures.append(f"{document_id}:corpus_config_hash")
                continue
            if record.get("source_record_hash") != _source_record_hash(index, source_row):
                failures.append(f"{document_id}:source_record_hash")
                continue
            if record.get("topic_registry_version") != registry.registry_version:
                failures.append(f"{document_id}:topic_registry_version")
                continue
            if (
                record.get("pipeline_contract_hash")
                != contract_hash
            ):
                failures.append(f"{document_id}:pipeline_contract_hash")
                continue
            rows.append(dict(record))
        if require_complete and failures:
            raise CorpusPipelineError(
                f"staging 未完整通过: {len(failures)}，样例 {failures[:10]}"
            )
        if not rows:
            raise CorpusPipelineError("staging 没有完成记录")
        documents = pd.DataFrame(rows).set_index("document_id", drop=False).sort_index()
        topic_frame = pd.DataFrame(
            [entry.to_dict() for entry in registry.entries]
        ).set_index("topic_code", drop=False)
        self.writer.write_indicator("documents", documents)
        self.writer.write_indicator("topic_registry", topic_frame)
        self.writer.finalize(
            lineage={"data_sources": [SOURCE_MATRIX_NAME]},
            version="v1.2.0",
            code_hash=_sha256_text(Path(__file__).read_text(encoding="utf-8")),
            extra={
                "schema_version": STAGING_SCHEMA_VERSION,
                "config_hash": cfg.config_hash,
                "corpus_config_hash": cfg.corpus_config_hash,
                "source_matrix_hash": source_hash,
                "topic_registry_version": registry.registry_version,
                "pipeline_contract_hash": contract_hash,
                "complete_records": len(documents),
                "incomplete_records": len(failures),
            },
        )
        _atomic_json(
            self.root / "staging_manifest.json",
            {
                "schema_version": STAGING_SCHEMA_VERSION,
                "config_hash": cfg.config_hash,
                "corpus_config_hash": cfg.corpus_config_hash,
                "source_matrix": SOURCE_MATRIX_NAME,
                "source_matrix_hash": source_hash,
                "corpus_start": cfg.get("data.split.corpus_start"),
                "corpus_end": cfg.get("data.split.corpus_end"),
                "topic_registry_version": registry.registry_version,
                "pipeline_contract_hash": contract_hash,
                "source_document_count": len(source_frame),
                "complete_record_count": len(documents),
                "incomplete_record_count": len(failures),
                "require_complete": require_complete,
            },
        )
        if self.base_root is not None:
            _atomic_json(
                self.base_root / STAGING_PUBLISHED_RUN,
                {
                    "schema_version": "published_corpus_run.v1",
                    "config_hash": cfg.config_hash,
                    "corpus_config_hash": cfg.corpus_config_hash,
                    "relative_run_path": str(
                        self.root.relative_to(self.base_root)
                    ),
                    "source_matrix_hash": source_hash,
                    "topic_registry_version": registry.registry_version,
                    "pipeline_contract_hash": contract_hash,
                },
            )
        return documents


class ResearchCorpusProcessor(ConfigBound):
    """MatrixAdapter-only 源消费与两次 Terra 前处理。"""

    def __init__(
        self,
        cfg: ProjectConfig,
        *,
        runtime: JsonRuntime,
        store: CorpusStagingStore,
        adapter: MatrixAdapter | None = None,
    ) -> None:
        super().__init__(cfg)
        self.runtime = runtime
        self.store = store
        self.adapter = adapter or MatrixAdapter()
        self.topic_builder = TopicRegistryBuilder(cfg)
        self.target_extractor = TerraTargetExtractor(cfg)
        self.pipeline_contract_hash = corpus_pipeline_contract_hash()

    def load_source(self, cfg: ProjectConfig) -> pd.DataFrame:
        self.require_config(cfg)
        frame = self.adapter.get_matrix(SOURCE_MATRIX_NAME, keep_ann=True)
        if frame.index.names != ["ann_date", "biz_date", "document_id"]:
            raise CorpusPipelineError("统一 Word 源 matrix index 合同不一致")
        if not frame.index.is_unique:
            raise CorpusPipelineError("统一 Word 源 matrix document 事件索引不唯一")
        return experiment_corpus_source(cfg, frame)

    def ensure_topic_registry(
        self,
        cfg: ProjectConfig,
        source_frame: pd.DataFrame,
    ) -> tuple[TopicRegistry, str]:
        self.require_config(cfg)
        source_hash = source_matrix_hash(source_frame)
        discovery_frame = topic_discovery_source(cfg, source_frame)
        discovery_source_hash = source_matrix_hash(discovery_frame)
        existing = self.store.load_topic_registry(
            cfg,
            source_hash=source_hash,
            discovery_source_hash=discovery_source_hash,
        )
        if existing is not None:
            return existing, source_hash
        counts = source_topic_counts(discovery_frame)
        request = self.topic_builder.build_discovery_request(cfg, counts)
        invocation = self.runtime.invoke(
            cfg,
            request,
            system_prompt_path=TOPIC_PROMPT_PATH,
            output_schema_path=TOPIC_SCHEMA_PATH,
        )
        registry = self.topic_builder.materialize(
            cfg,
            counts,
            invocation.payload,
            effective_from=cfg.get("data.split.development_start"),
        )
        self.store.write_topic_registry(
            cfg,
            registry,
            source_hash=source_hash,
            discovery_source_hash=discovery_source_hash,
            discovery_document_count=len(discovery_frame),
            invocation=invocation,
        )
        return registry, source_hash

    def seed_topic_registry_from_previous(
        self,
        cfg: ProjectConfig,
        source_frame: pd.DataFrame,
        *,
        previous_root: str | Path,
    ) -> tuple[TopicRegistry, str]:
        """当 discovery 输入未漂移时，从旧 run 确定性播种 TopicRegistry。

        以当前源重建 discovery 请求并要求 request_hash 与 prompt_hash 与旧
        manifest 完全一致；一致意味着重放 LLM discovery 将收到逐字节相同的
        输入，播种是语义精确的确定性等价，不是近似复用。任何漂移 fail closed。
        """

        self.require_config(cfg)
        source_hash = source_matrix_hash(source_frame)
        discovery_frame = topic_discovery_source(cfg, source_frame)
        discovery_source_hash = source_matrix_hash(discovery_frame)
        existing = self.store.load_topic_registry(
            cfg,
            source_hash=source_hash,
            discovery_source_hash=discovery_source_hash,
        )
        if existing is not None:
            return existing, source_hash

        prior_root = Path(previous_root)
        prior_registry_path = prior_root / "topic_registry.json"
        prior_manifest_path = prior_root / "topic_registry_manifest.json"
        if not prior_registry_path.is_file() or not prior_manifest_path.is_file():
            raise CorpusPipelineError("previous staging 缺 TopicRegistry 播种源")
        prior_manifest = json.loads(
            prior_manifest_path.read_text(encoding="utf-8")
        )
        if prior_manifest.get("schema_version") != "topic_registry_manifest.v1":
            raise CorpusPipelineError("previous TopicRegistry manifest schema 不支持")
        if prior_manifest.get("source_matrix") != SOURCE_MATRIX_NAME:
            raise CorpusPipelineError("previous TopicRegistry source matrix 不一致")
        expected_bounds = {
            "corpus_start": cfg.get("data.split.corpus_start"),
            "corpus_end": cfg.get("data.split.corpus_end"),
            "discovery_scope": "train_only_fixed_calendar",
            "discovery_start": cfg.get("data.split.development_start"),
            "discovery_end": cfg.get("data.split.training_end"),
        }
        for key, value in expected_bounds.items():
            if prior_manifest.get(key) != value:
                raise CorpusPipelineError(
                    f"previous TopicRegistry {key} 与当前语料日历不一致"
                )
        if int(prior_manifest.get("discovery_document_count", -1)) != len(
            discovery_frame
        ):
            raise CorpusPipelineError(
                "TopicRegistry discovery 文档数漂移，禁止确定性播种"
            )

        counts = source_topic_counts(discovery_frame)
        request = self.topic_builder.build_discovery_request(cfg, counts)
        # runtime.config_hash 是自指身份戳而非 discovery 语义输入；
        # 回代旧 run 的 config_hash 后，其余字段仍要求逐字节相等。
        # executor/model/reasoning_effort 同样是控制面身份戳：SPEC §4.5②/决策 7
        # 批准的切换由 config 已校验 delta 的 source_value 回代（hash 绑定批准工件），
        # discovery 语义载荷本身仍必须逐字节相等，否则 fail closed。
        runtime_block = request.get("runtime")
        if not isinstance(runtime_block, dict) or "config_hash" not in runtime_block:
            raise CorpusPipelineError("discovery 请求缺 runtime.config_hash，播种证明失效")
        source_identity = _approved_control_plane_source_identity(cfg)
        normalized_request = dict(request)
        normalized_request["runtime"] = {
            **runtime_block,
            **source_identity,
            "config_hash": str(prior_manifest.get("config_hash") or ""),
        }
        request_json = _canonical_json(normalized_request)
        if prior_manifest.get("request_hash") != _sha256_text(request_json):
            raise CorpusPipelineError(
                "TopicRegistry discovery 请求漂移，禁止确定性播种"
            )
        prompt = (
            TOPIC_PROMPT_PATH.read_text(encoding="utf-8").rstrip()
            + "\n\n以下是本次冻结输入 JSON：\n"
            + request_json
            + "\n"
        )
        if prior_manifest.get("prompt_hash") != _sha256_text(prompt):
            raise CorpusPipelineError(
                "TopicRegistry discovery prompt 漂移，禁止确定性播种"
            )

        registry = TopicRegistry.from_dict(
            json.loads(prior_registry_path.read_text(encoding="utf-8"))
        )
        if registry.registry_version != prior_manifest.get("registry_version"):
            raise CorpusPipelineError("previous TopicRegistry manifest 版本不一致")
        self.store.seed_topic_registry(
            cfg,
            registry,
            source_hash=source_hash,
            discovery_source_hash=discovery_source_hash,
            discovery_document_count=len(discovery_frame),
            prior_manifest=prior_manifest,
        )
        return registry, source_hash

    def process(
        self,
        cfg: ProjectConfig,
        source_frame: pd.DataFrame,
        registry: TopicRegistry,
        *,
        document_ids: Sequence[str] | None = None,
        limit: int | None = None,
        resume: bool = True,
    ) -> dict[str, int]:
        self.require_config(cfg)
        selected_ids = set(document_ids or ())
        counters = {"complete": 0, "failed": 0, "resumed": 0}
        processed = 0
        pending: list[tuple[tuple[Any, ...], pd.Series, str]] = []
        for index, row in source_frame.sort_index(kind="stable").iterrows():
            document_id = str(index[2])
            if selected_ids and document_id not in selected_ids:
                continue
            if limit is not None and processed >= limit:
                break
            processed += 1
            record_hash = _source_record_hash(index, row)
            existing = self.store.load_record(cfg, document_id) if resume else None
            if (
                existing is not None
                and existing.get("status") == "complete"
                and existing.get("corpus_config_hash")
                == cfg.corpus_config_hash
                and existing.get("source_record_hash") == record_hash
                and existing.get("topic_registry_version")
                == registry.registry_version
                and existing.get("pipeline_contract_hash")
                == self.pipeline_contract_hash
            ):
                counters["resumed"] += 1
                continue
            pending.append((index, row.copy(), record_hash))

        workers = int(cfg.get("models.control.runtime.workers"))
        if workers <= 0:
            raise CorpusPipelineError("models.control.runtime.workers 必须为正整数")
        if workers == 1 or len(pending) <= 1:
            for index, row, record_hash in pending:
                status = self._process_and_persist(
                    cfg,
                    index,
                    row,
                    record_hash,
                    registry,
                )
                counters[status] += 1
            return counters

        futures: dict[Future[str], str] = {}
        with ThreadPoolExecutor(
            max_workers=workers,
            thread_name_prefix="aqh-terra",
        ) as executor:
            for index, row, record_hash in pending:
                future = executor.submit(
                    self._process_and_persist,
                    cfg,
                    index,
                    row,
                    record_hash,
                    registry,
                )
                futures[future] = str(index[2])
            for future in as_completed(futures):
                try:
                    status = future.result()
                except Exception as exc:
                    raise CorpusPipelineError(
                        "Terra worker 未经记录即异常退出: "
                        f"{futures[future]}: {exc}"
                    ) from exc
                counters[status] += 1
        return counters

    def migrate_from_previous_staging(
        self,
        cfg: ProjectConfig,
        source_frame: pd.DataFrame,
        registry: TopicRegistry,
        *,
        previous_root: str | Path,
        document_ids: Sequence[str] | None = None,
        limit: int | None = None,
        source_revision_exempt_ids: Sequence[str] | None = None,
        source_revision_basis: Mapping[str, str] | None = None,
    ) -> dict[str, int]:
        """确定性迁移语义等价的旧 staging，不重放昂贵的 Terra 调用。

        迁移会重新执行 source-span、Topic 与 FeaturePack 的当前确定性校验器。
        旧 LLM 调用审计保持原样，新的迁移血缘单独写入记录；因此不会把本地
        变换伪装成一次新的模型调用。

        source_revision_exempt_ids 承载处置工件批准的源修订文档（正文由视觉
        转录补齐）：这些文档不迁移旧记录，留给全新 Terra 处理；除它们之外的
        所有文档仍逐记录执行源 hash 全等校验。
        """

        self.require_config(cfg)
        prior_root = Path(previous_root)
        if prior_root.resolve() == self.store.root.resolve():
            raise CorpusPipelineError("previous staging 不得等于当前 staging")
        prior_registry_path = prior_root / "topic_registry.json"
        prior_manifest_path = prior_root / "staging_manifest.json"
        prior_records_dir = prior_root / "records"
        if not prior_registry_path.is_file():
            raise CorpusPipelineError("previous staging 缺 topic_registry.json")
        if not prior_manifest_path.is_file():
            raise CorpusPipelineError("previous staging 缺 staging_manifest.json")
        if not prior_records_dir.is_dir():
            raise CorpusPipelineError("previous staging 缺 records 目录")

        prior_registry = TopicRegistry.from_dict(
            json.loads(prior_registry_path.read_text(encoding="utf-8"))
        )
        prior_manifest = json.loads(prior_manifest_path.read_text(encoding="utf-8"))
        current_source_hash = source_matrix_hash(source_frame)
        if prior_manifest.get("source_matrix") != SOURCE_MATRIX_NAME:
            raise CorpusPipelineError("previous staging source matrix 不一致")
        exempt_ids = {str(value) for value in (source_revision_exempt_ids or ())}
        if exempt_ids:
            if not source_revision_basis:
                raise CorpusPipelineError("源修订豁免必须附带处置工件依据")
            all_document_ids = {
                str(index[2]) for index in source_frame.index
            }
            unknown = sorted(exempt_ids - all_document_ids)
            if unknown:
                raise CorpusPipelineError(
                    f"源修订豁免含未知 document_id: {unknown[:5]}"
                )
            if prior_manifest.get("source_matrix_hash") == current_source_hash:
                raise CorpusPipelineError("源矩阵无修订，禁止携带源修订豁免")
        elif prior_manifest.get("source_matrix_hash") != current_source_hash:
            raise CorpusPipelineError("previous staging source matrix hash 不一致")
        if int(prior_manifest.get("source_document_count", -1)) != len(source_frame):
            raise CorpusPipelineError("previous staging source document count 不一致")
        if (
            prior_manifest.get("topic_registry_version")
            != prior_registry.registry_version
        ):
            raise CorpusPipelineError("previous staging TopicRegistry 版本不一致")

        topic_map = _alias_equivalent_topic_map(prior_registry, registry)
        selected_ids = set(document_ids or ())
        counters = {
            "migrated": 0,
            "resumed": 0,
            "alias_equivalent": 0,
            "promoted_secondary": 0,
            "fallback_unknown": 0,
            "source_revision_exempt": 0,
        }
        processed = 0
        for index, row in source_frame.sort_index(kind="stable").iterrows():
            document_id = str(index[2])
            if selected_ids and document_id not in selected_ids:
                continue
            if limit is not None and processed >= limit:
                break
            processed += 1
            record_hash = _source_record_hash(index, row)
            existing = self.store.load_record(cfg, document_id)
            if (
                existing is not None
                and existing.get("status") == "complete"
                and existing.get("corpus_config_hash") == cfg.corpus_config_hash
                and existing.get("source_record_hash") == record_hash
                and existing.get("topic_registry_version")
                == registry.registry_version
                and existing.get("pipeline_contract_hash")
                == self.pipeline_contract_hash
            ):
                counters["resumed"] += 1
                continue
            if document_id in exempt_ids:
                self._require_source_revision_exempt(
                    prior_records_dir,
                    document_id,
                    row,
                )
                counters["source_revision_exempt"] += 1
                continue
            if existing is not None:
                if not (
                    existing.get("corpus_config_hash") == cfg.corpus_config_hash
                    and existing.get("source_record_hash") == record_hash
                    and existing.get("topic_registry_version")
                    == registry.registry_version
                    and bool(existing.get("migration_audit_json"))
                ):
                    raise CorpusPipelineError(
                        "当前 staging 已有非迁移型不兼容记录，禁止覆盖: "
                        f"{document_id}"
                    )

            prior_path = prior_records_dir / f"{_sha256_text(document_id)}.json"
            if not prior_path.is_file():
                raise CorpusPipelineError(
                    f"previous staging 缺文档记录: {document_id}"
                )
            prior_record = json.loads(prior_path.read_text(encoding="utf-8"))
            if prior_record.get("status") != "complete":
                raise CorpusPipelineError(
                    f"previous staging 文档未完成: {document_id}"
                )
            if prior_record.get("document_id") != document_id:
                raise CorpusPipelineError(
                    f"previous staging document_id 冲突: {document_id}"
                )
            if prior_record.get("source_record_hash") != record_hash:
                raise CorpusPipelineError(
                    f"previous staging source record hash 漂移: {document_id}"
                )
            if (
                prior_record.get("topic_registry_version")
                != prior_registry.registry_version
            ):
                raise CorpusPipelineError(
                    f"previous staging record TopicRegistry 漂移: {document_id}"
                )

            migrated, action = self._migrate_record(
                cfg,
                index,
                row,
                prior_record,
                prior_registry=prior_registry,
                registry=registry,
                topic_map=topic_map,
            )
            self.store.write_record(cfg, migrated)
            counters["migrated"] += 1
            counters[action] += 1

        _atomic_json(
            self.store.root / "staging_migration_manifest.json",
            {
                "schema_version": "corpus_staging_migration.v1",
                "config_hash": cfg.config_hash,
                "corpus_config_hash": cfg.corpus_config_hash,
                "source_matrix": SOURCE_MATRIX_NAME,
                "source_matrix_hash": current_source_hash,
                "source_document_count": len(source_frame),
                "previous_corpus_config_hash": prior_manifest.get(
                    "corpus_config_hash"
                ),
                "previous_source_matrix_hash": prior_manifest.get(
                    "source_matrix_hash"
                ),
                "previous_topic_registry_version": (
                    prior_registry.registry_version
                ),
                "topic_registry_version": registry.registry_version,
                "pipeline_contract_hash": self.pipeline_contract_hash,
                "migration_policy": (
                    "alias_equivalent_else_promote_secondary_else_unknown"
                ),
                "topic_code_map": topic_map,
                "source_revision_exemption": (
                    {
                        "document_ids": sorted(exempt_ids),
                        "basis": dict(source_revision_basis or {}),
                        "policy": (
                            "exempt_docs_skip_migration_and_require_fresh_terra"
                        ),
                    }
                    if exempt_ids
                    else None
                ),
                "counters": counters,
            },
        )
        return counters

    @staticmethod
    def _require_source_revision_exempt(
        prior_records_dir: Path,
        document_id: str,
        row: pd.Series,
    ) -> None:
        """豁免只覆盖正文修订：身份字段必须不变，内容 hash 必须确实改变。"""

        prior_path = prior_records_dir / f"{_sha256_text(document_id)}.json"
        if not prior_path.is_file():
            return
        prior_record = json.loads(prior_path.read_text(encoding="utf-8"))
        for field in ("title", "source_document_type", "publish_ts"):
            if str(prior_record.get(field) or "") != str(row.get(field) or ""):
                raise CorpusPipelineError(
                    f"源修订豁免不允许身份字段漂移 ({field}): {document_id}"
                )
        if prior_record.get("source_content_hash") == str(
            row.get("canonical_content_hash") or ""
        ):
            raise CorpusPipelineError(
                f"源修订豁免但正文 hash 未变: {document_id}"
            )

    def _migrate_record(
        self,
        cfg: ProjectConfig,
        index: tuple[Any, ...],
        row: pd.Series,
        prior_record: Mapping[str, Any],
        *,
        prior_registry: TopicRegistry,
        registry: TopicRegistry,
        topic_map: Mapping[str, str],
    ) -> tuple[dict[str, Any], str]:
        self.require_config(cfg)
        document_id = str(index[2])
        source_spans = split_source_spans(str(row.get("content_text") or ""))
        try:
            prior_annotation = json.loads(str(prior_record["annotation_json"]))
        except (KeyError, json.JSONDecodeError) as exc:
            raise CorpusPipelineError(
                f"previous annotation JSON 非法: {document_id}"
            ) from exc
        suggestions, action = _migrate_topic_suggestions(
            prior_annotation.get("topic_suggestions"),
            topic_map=topic_map,
            prior_registry=prior_registry,
            registry=registry,
        )
        annotation = validate_document_annotation(
            cfg,
            document_id,
            source_spans,
            {
                "schema_version": prior_annotation.get("schema_version"),
                "document_id": prior_annotation.get("document_id"),
                "source_span_decisions": prior_annotation.get(
                    "source_span_decisions"
                ),
                "topic_suggestions": suggestions,
                "quality_status": prior_annotation.get("quality_status"),
            },
        )
        if annotation.clean_text != str(prior_record.get("clean_body") or ""):
            raise CorpusPipelineError(
                f"迁移重放后的 clean body 漂移: {document_id}"
            )
        for suggestion in annotation.topic_suggestions:
            registry.require_code(suggestion.topic_code)

        feature_pack_json = str(prior_record.get("feature_pack_json") or "")
        summary_text = str(prior_record.get("summary_text") or "")
        reference_text = str(prior_record.get("reference_text") or "")
        if bool(feature_pack_json) != bool(summary_text) or bool(
            feature_pack_json
        ) != bool(reference_text):
            raise CorpusPipelineError(
                f"previous FeaturePack 三视图完整性不一致: {document_id}"
            )
        feature_pack_hash = None
        if feature_pack_json:
            try:
                prior_feature_pack = json.loads(feature_pack_json)
            except json.JSONDecodeError as exc:
                raise CorpusPipelineError(
                    f"previous FeaturePack JSON 非法: {document_id}"
                ) from exc
            kept_ids = {
                decision.source_span_id
                for decision in annotation.source_span_decisions
                if decision.action == "keep"
            }
            kept_spans = tuple(
                span for span in source_spans if span.source_span_id in kept_ids
            )
            prior_sections = prior_feature_pack.get("sections")
            if not isinstance(prior_sections, Mapping) or set(
                prior_sections
            ) != set(SECTION_KEYS):
                raise CorpusPipelineError(
                    f"previous FeaturePack 八段字段非法: {document_id}"
                )
            ordered_sections = {
                key: prior_sections[key] for key in SECTION_KEYS
            }
            try:
                feature_pack = self.target_extractor.validate(
                    cfg,
                    document_id=document_id,
                    source_spans=kept_spans,
                    response={
                        "schema_version": prior_feature_pack.get(
                            "schema_version"
                        ),
                        "document_id": prior_feature_pack.get("document_id"),
                        "sections": ordered_sections,
                    },
                )
            except FeaturePackError as exc:
                raise CorpusPipelineError(
                    f"previous FeaturePack 重放失败: {document_id}: {exc}"
                ) from exc
            if (
                feature_pack.summary_text != summary_text
                or feature_pack.reference_text != reference_text
            ):
                raise CorpusPipelineError(
                    f"迁移重放后的 FeaturePack 视图漂移: {document_id}"
                )
            feature_pack_json = _canonical_json(feature_pack.to_dict())
            summary_text = feature_pack.summary_text
            reference_text = feature_pack.reference_text
            feature_pack_hash = feature_pack.payload_hash

        migrated = dict(prior_record)
        migrated.update(
            {
                "schema_version": STAGING_SCHEMA_VERSION,
                "status": "complete",
                "config_hash": cfg.config_hash,
                "corpus_config_hash": cfg.corpus_config_hash,
                "source_record_hash": _source_record_hash(index, row),
                "topic_registry_version": registry.registry_version,
                "pipeline_contract_hash": self.pipeline_contract_hash,
                "primary_topic_code": annotation.primary_topic_code,
                "secondary_topic_code": annotation.secondary_topic_code,
                "quality_status": annotation.quality_status,
                "clean_body": annotation.clean_text,
                "summary_text": summary_text,
                "reference_text": reference_text,
                "feature_pack_json": feature_pack_json,
                "annotation_json": _canonical_json(
                    annotation.to_staging_payload(cfg)
                ),
                "migration_audit_json": _canonical_json(
                    {
                        "schema_version": "corpus_record_migration.v1",
                        "migration_policy": (
                            "alias_equivalent_else_promote_secondary_else_unknown"
                        ),
                        "topic_action": action,
                        "previous_corpus_config_hash": prior_record.get(
                            "corpus_config_hash"
                        ),
                        "previous_topic_registry_version": (
                            prior_registry.registry_version
                        ),
                        "previous_pipeline_contract_hash": prior_record.get(
                            "pipeline_contract_hash"
                        ),
                        "previous_record_hash": _sha256_text(
                            _canonical_json(prior_record)
                        ),
                        "previous_primary_topic_code": prior_record.get(
                            "primary_topic_code"
                        ),
                        "previous_secondary_topic_code": prior_record.get(
                            "secondary_topic_code"
                        ),
                        "primary_topic_code": annotation.primary_topic_code,
                        "secondary_topic_code": annotation.secondary_topic_code,
                        "source_span_decisions_revalidated": True,
                        "feature_pack_revalidated": bool(feature_pack_json),
                        "feature_pack_payload_hash": feature_pack_hash,
                        "llm_reinvoked": False,
                    }
                ),
            }
        )
        return migrated, action

    def _process_and_persist(
        self,
        cfg: ProjectConfig,
        index: tuple[Any, ...],
        row: pd.Series,
        record_hash: str,
        registry: TopicRegistry,
    ) -> str:
        document_id = str(index[2])
        try:
            record = self._process_one(cfg, index, row, registry)
        except Exception as exc:
            self.store.write_record(
                cfg,
                {
                    "schema_version": STAGING_SCHEMA_VERSION,
                    "status": "failed",
                    "document_id": document_id,
                    "config_hash": cfg.config_hash,
                    "corpus_config_hash": cfg.corpus_config_hash,
                    "source_record_hash": record_hash,
                    "topic_registry_version": registry.registry_version,
                    "pipeline_contract_hash": self.pipeline_contract_hash,
                    "error_type": type(exc).__name__,
                    "error_message": str(exc)[:2000],
                },
            )
            return "failed"
        self.store.write_record(cfg, record)
        return "complete"

    def _process_one(
        self,
        cfg: ProjectConfig,
        index: tuple[Any, ...],
        row: pd.Series,
        registry: TopicRegistry,
    ) -> dict[str, Any]:
        document_id = str(index[2])
        content = str(row.get("content_text") or "")
        source_spans = split_source_spans(content)
        source_labels = _json_string_list(row.get("topic_titles_json"))
        annotation_request = build_annotation_request(
            cfg,
            document_id,
            source_spans,
            document_context={
                "title": str(row.get("title") or ""),
                "source_document_type": str(row.get("source_document_type") or ""),
                "source_topic_labels": source_labels,
                "publish_ts": str(row.get("publish_ts") or index[0]),
            },
            allowed_topics=registry.model_options,
        )
        annotation_invocation = self.runtime.invoke(
            cfg,
            annotation_request,
            system_prompt_path=ANNOTATION_PROMPT_PATH,
            output_schema_path=ANNOTATION_SCHEMA_PATH,
        )
        annotation = validate_document_annotation(
            cfg,
            document_id,
            source_spans,
            annotation_invocation.payload,
        )
        for suggestion in annotation.topic_suggestions:
            registry.require_code(suggestion.topic_code)

        feature_pack = None
        target_invocation = None
        target_validation_audit: tuple[Mapping[str, Any], ...] = tuple()
        kept_ids = {
            decision.source_span_id
            for decision in annotation.source_span_decisions
            if decision.action == "keep"
        }
        kept_spans = tuple(
            span for span in source_spans if span.source_span_id in kept_ids
        )
        if (
            annotation.quality_status in {"usable", "suspect"}
            and annotation.clean_text.strip()
            and kept_spans
        ):
            target_request = self.target_extractor.build_request(
                cfg,
                document_id=document_id,
                title=str(row.get("title") or ""),
                publish_ts=str(row.get("publish_ts") or index[0]),
                report_type=str(row.get("source_document_type") or ""),
                authors_or_institution=str(row.get("uploader") or "") or None,
                source_spans=kept_spans,
            )
            (
                feature_pack,
                target_invocation,
                target_validation_audit,
            ) = self._invoke_target_with_validation_retry(
                cfg,
                target_request=target_request,
                document_id=document_id,
                source_spans=kept_spans,
            )

        record = {
            "schema_version": STAGING_SCHEMA_VERSION,
            "status": "complete",
            "document_id": document_id,
            "ann_date": str(index[0]),
            "biz_date": str(index[1]),
            "source_document_type": str(row.get("source_document_type") or ""),
            "source_root_id": str(row.get("source_root_id") or ""),
            "title": str(row.get("title") or ""),
            "uploader": str(row.get("uploader") or ""),
            "publish_ts": str(row.get("publish_ts") or index[0]),
            "source_content_hash": str(row.get("canonical_content_hash") or ""),
            "source_record_hash": _source_record_hash(index, row),
            "config_hash": cfg.config_hash,
            "corpus_config_hash": cfg.corpus_config_hash,
            "topic_registry_version": registry.registry_version,
            "pipeline_contract_hash": self.pipeline_contract_hash,
            "primary_topic_code": annotation.primary_topic_code,
            "secondary_topic_code": annotation.secondary_topic_code,
            "quality_status": annotation.quality_status,
            "clean_body": annotation.clean_text,
            "summary_text": feature_pack.summary_text if feature_pack else "",
            "reference_text": feature_pack.reference_text if feature_pack else "",
            "feature_pack_json": (
                _canonical_json(feature_pack.to_dict()) if feature_pack else ""
            ),
            "annotation_json": _canonical_json(
                annotation.to_staging_payload(cfg)
            ),
            "annotation_model": annotation_invocation.model,
            "annotation_reasoning_effort": annotation_invocation.reasoning_effort,
            "annotation_cli_version": annotation_invocation.cli_version,
            "annotation_prompt_hash": annotation_invocation.prompt_hash,
            "annotation_request_hash": annotation_invocation.request_hash,
            "annotation_response_hash": annotation_invocation.response_hash,
            "annotation_wall_time_ms": annotation_invocation.wall_time_ms,
            "target_model": target_invocation.model if target_invocation else "",
            "target_reasoning_effort": (
                target_invocation.reasoning_effort if target_invocation else ""
            ),
            "target_cli_version": (
                target_invocation.cli_version if target_invocation else ""
            ),
            "target_prompt_hash": (
                target_invocation.prompt_hash if target_invocation else ""
            ),
            "target_request_hash": (
                target_invocation.request_hash if target_invocation else ""
            ),
            "target_response_hash": (
                target_invocation.response_hash if target_invocation else ""
            ),
            "target_wall_time_ms": (
                target_invocation.wall_time_ms if target_invocation else 0
            ),
            "target_validation_attempt_count": len(
                target_validation_audit
            ),
            "target_validation_audit_json": _canonical_json(
                target_validation_audit
            ),
        }
        return record

    def _invoke_target_with_validation_retry(
        self,
        cfg: ProjectConfig,
        *,
        target_request: Mapping[str, Any],
        document_id: str,
        source_spans: Sequence[SourceSpan],
    ) -> tuple[
        ValidatedFeaturePack,
        QoderControlInvocation,
        tuple[Mapping[str, Any], ...],
    ]:
        """对 schema 内语义引用错误做同协议重采样，不猜测性修复。"""

        self.require_config(cfg)
        max_attempts = int(cfg.get("models.control.runtime.max_attempts"))
        audits: list[Mapping[str, Any]] = []
        errors: list[str] = []
        for attempt in range(1, max_attempts + 1):
            invocation = self.runtime.invoke(
                cfg,
                target_request,
                system_prompt_path=TARGET_PROMPT_PATH,
                output_schema_path=TARGET_SCHEMA_PATH,
            )
            try:
                feature_pack = self.target_extractor.validate(
                    cfg,
                    document_id=document_id,
                    source_spans=source_spans,
                    response=invocation.payload,
                )
            except FeaturePackError as exc:
                message = str(exc)[:1000]
                errors.append(f"attempt={attempt}: {message}")
                audits.append(
                    {
                        "attempt": attempt,
                        "passed": False,
                        "error_type": type(exc).__name__,
                        "error_message": message,
                        "prompt_hash": invocation.prompt_hash,
                        "request_hash": invocation.request_hash,
                        "response_hash": invocation.response_hash,
                        "wall_time_ms": invocation.wall_time_ms,
                    }
                )
                continue
            audits.append(
                {
                    "attempt": attempt,
                    "passed": True,
                    "error_type": None,
                    "error_message": None,
                    "prompt_hash": invocation.prompt_hash,
                    "request_hash": invocation.request_hash,
                    "response_hash": invocation.response_hash,
                    "wall_time_ms": invocation.wall_time_ms,
                }
            )
            return feature_pack, invocation, tuple(audits)
        raise FeaturePackError(
            "FeaturePack 在冻结校验重试预算内失败: "
            + " | ".join(errors)
        )


def _source_record_hash(index: tuple[Any, ...], row: pd.Series) -> str:
    payload = {
        "index": [str(value) for value in index],
        "title": str(row.get("title") or ""),
        "content_hash": str(row.get("canonical_content_hash") or ""),
        "topic_titles_json": str(row.get("topic_titles_json") or "[]"),
        "source_document_type": str(row.get("source_document_type") or ""),
        "publish_ts": str(row.get("publish_ts") or index[0]),
    }
    return _sha256_text(_canonical_json(payload))


def _json_string_list(value: Any) -> list[str]:
    try:
        parsed = json.loads(str(value or "[]"))
    except json.JSONDecodeError as exc:
        raise CorpusPipelineError("源 topic_titles_json 非法") from exc
    if not isinstance(parsed, list):
        raise CorpusPipelineError("源 topic_titles_json 必须是数组")
    return [str(item) for item in parsed if str(item).strip()]


def _atomic_json(path: Path, payload: Mapping[str, Any]) -> None:
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text(_canonical_json(payload), encoding="utf-8")
    os.replace(tmp, path)
