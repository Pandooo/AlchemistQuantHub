"""v1.7.0 单一配置加载、冻结、实验覆盖与身份校验。"""

from __future__ import annotations

import copy
import hashlib
import json
from collections.abc import Mapping
from dataclasses import dataclass
from datetime import datetime, timedelta
from pathlib import Path
from types import MappingProxyType
from typing import Any

import yaml

CONFIG_SCHEMA_VERSION = "agent_context_network.v1.7.0"
SPEC_VERSION = "1.7.0"
ALLOWED_EXPERIMENT_OVERRIDE_KEYS = frozenset({"models.workspace.model"})
EXPECTED_MATRIX_KEYS = ("title", "body", "summary", "reference")
EXPECTED_INDEX_NAMES = ("ann_date", "biz_date", "document_id")
CORPUS_CONFIG_PATHS = (
    "project.project_id",
    "project.spec_version",
    "safety.target_payload_isolation",
    "safety.visual_training_payload_allowed",
    "data.registry",
    "data.semantic_cleaning_and_labeling",
    "data.split",
    "target",
    "models.control.data_cleaner_labeler",
    "models.control.target_extractor",
)


EXPECTED_UNIVERSAL_OPERATOR_IDS = (
    "boundary_ontology",
    "epistemic_provenance",
    "causal_counterfactual",
    "dialectical_constraint",
    "temporal_dynamics",
    "system_hierarchy",
    "falsification_residual",
    "synthesis_decision",
)


class ConfigError(ValueError):
    """配置违反 v1.7.0 冻结协议。"""


def _freeze(value: Any) -> Any:
    if isinstance(value, dict):
        return MappingProxyType({str(key): _freeze(item) for key, item in value.items()})
    if isinstance(value, list):
        return tuple(_freeze(item) for item in value)
    return value


def _thaw(value: Any) -> Any:
    if isinstance(value, Mapping):
        return {str(key): _thaw(item) for key, item in value.items()}
    if isinstance(value, tuple):
        return [_thaw(item) for item in value]
    return value


def _canonical_json(value: Mapping[str, Any]) -> str:
    return json.dumps(
        _thaw(value),
        ensure_ascii=False,
        sort_keys=True,
        separators=(",", ":"),
    )


def _runtime_control_base_hash(data: Mapping[str, Any]) -> str:
    """移除 p3 唯一新增运行控制块并回代已批准修订，证明其余 config 与 p2 逐字一致。"""

    base = _thaw(data)
    runtime = base.get("runtime")
    if not isinstance(runtime, dict):
        raise ConfigError("runtime 必须是 mapping")
    circuit = runtime.pop("provider_circuit_breaker", None)
    deltas: Any = []
    if isinstance(circuit, dict):
        migration = circuit.get("migration")
        if isinstance(migration, dict):
            deltas = migration.get("approved_non_circuit_deltas") or []
    if not isinstance(deltas, list):
        raise ConfigError("approved_non_circuit_deltas 必须是数组")
    for delta in deltas:
        if not isinstance(delta, dict):
            raise ConfigError("approved_non_circuit_deltas 项必须是 mapping")
        dotted_path = str(delta.get("path") or "")
        if not dotted_path:
            raise ConfigError("approved_non_circuit_deltas 项缺 path")
        target_value = delta.get("target_value")
        actual = _nested_get(base, dotted_path)
        if actual != target_value:
            raise ConfigError(
                "approved delta target 不符: "
                f"{dotted_path!r} 期望 {target_value!r}，实际 {actual!r}"
            )
        if delta.get("source_absent") is True:
            _nested_pop(base, dotted_path)
        else:
            _nested_set(base, dotted_path, delta.get("source_value"))
    return hashlib.sha256(
        json.dumps(
            base,
            ensure_ascii=False,
            sort_keys=True,
            separators=(",", ":"),
        ).encode("utf-8")
    ).hexdigest()


def _nested_get(data: Mapping[str, Any], dotted_path: str) -> Any:
    current: Any = data
    for part in dotted_path.split("."):
        if not isinstance(current, Mapping) or part not in current:
            raise ConfigError(f"配置缺少 {dotted_path!r}")
        current = current[part]
    return current


def _nested_set(data: dict[str, Any], dotted_path: str, value: Any) -> None:
    parts = dotted_path.split(".")
    current = data
    for part in parts[:-1]:
        child = current.get(part)
        if not isinstance(child, dict):
            raise ConfigError(f"实验覆盖路径不存在: {dotted_path!r}")
        current = child
    if parts[-1] not in current:
        raise ConfigError(f"实验覆盖键不存在: {dotted_path!r}")
    current[parts[-1]] = value


def _nested_pop(data: dict[str, Any], dotted_path: str) -> None:
    parts = dotted_path.split(".")
    current = data
    for part in parts[:-1]:
        child = current.get(part)
        if not isinstance(child, dict):
            raise ConfigError(f"delta 回滚路径不存在: {dotted_path!r}")
        current = child
    if parts[-1] not in current:
        raise ConfigError(f"delta 回滚键不存在: {dotted_path!r}")
    del current[parts[-1]]


@dataclass(frozen=True)
class ProjectConfig:
    """一次 run 的不可变 resolved config。"""

    data: Mapping[str, Any]
    config_hash: str
    experiment: str
    source_path: Path

    def get(self, dotted_path: str) -> Any:
        return _nested_get(self.data, dotted_path)

    def to_dict(self) -> dict[str, Any]:
        return _thaw(self.data)

    def require_hash(self, config_hash: str) -> None:
        if str(config_hash) != self.config_hash:
            raise ConfigError(f"config_hash 不一致: expected={self.config_hash}, actual={config_hash}")

    def scoped_hash(self, dotted_paths: tuple[str, ...]) -> str:
        """为可安全跨实验复用的确定性产物计算最小配置身份。"""

        payload = {dotted_path: _thaw(_nested_get(self.data, dotted_path)) for dotted_path in dotted_paths}
        return hashlib.sha256(
            json.dumps(
                payload,
                ensure_ascii=False,
                sort_keys=True,
                separators=(",", ":"),
            ).encode("utf-8")
        ).hexdigest()

    @property
    def corpus_config_hash(self) -> str:
        """只绑定会改变 Topic/清洗/目标抽取语义的配置。"""
        payload = {dotted_path: _thaw(_nested_get(self.data, dotted_path)) for dotted_path in CORPUS_CONFIG_PATHS}
        payload["project.spec_version"] = str(_nested_get(self.data, "project.corpus_semantics_version"))
        return hashlib.sha256(
            json.dumps(
                payload,
                ensure_ascii=False,
                sort_keys=True,
                separators=(",", ":"),
            ).encode("utf-8")
        ).hexdigest()

    @property
    def runtime_control_base_hash(self) -> str:
        """p3 circuit/migration 之外的完整 resolved-config 身份。"""

        return _runtime_control_base_hash(self.data)


class ConfigBound:
    """所有可执行 Harness 类的 config 身份门。"""

    def __init__(self, cfg: ProjectConfig) -> None:
        self._config_hash = cfg.config_hash

    @property
    def config_hash(self) -> str:
        return self._config_hash

    def require_config(self, cfg: ProjectConfig) -> None:
        cfg.require_hash(self._config_hash)


def _validate_locked_protocol(data: Mapping[str, Any]) -> None:
    errors: list[str] = []

    def expect(path: str, expected: Any) -> None:
        try:
            actual = _nested_get(data, path)
        except ConfigError as exc:
            errors.append(str(exc))
            return
        if actual != expected:
            errors.append(f"{path} 必须为 {expected!r}，实际 {actual!r}")

    expect("schema_version", CONFIG_SCHEMA_VERSION)
    expect("project.spec_version", SPEC_VERSION)
    expect("project.corpus_semantics_version", "1.2.1")
    expect("project.study_horizon.timezone", "Asia/Shanghai")
    expect("project.study_horizon.sealed_years", [2022, 2023, 2024])
    expect(
        "project.study_horizon.end_exclusive",
        "2025-01-01 00:00:00",
    )
    expect("project.study_horizon.latest_news_as_of", "2024-12-31")
    expect("project.research_only", True)
    expect("project.config_mutability", "frozen")
    expect("project.formal_run_requires_all_matrices", True)
    expect("safety.fail_closed", True)
    expect("safety.matrix_adapter_only", True)
    expect("safety.keep_ann", True)
    expect("safety.require_strictly_prior_ann_date", True)
    expect("safety.target_payload_isolation", True)
    expect("safety.visual_training_payload_allowed", False)
    expect("safety.raw_consumption_allowed", False)
    expect("safety.tools_allowed", True)
    expect("safety.tools_workspace_nodes_only", True)
    expect("safety.local_data_snapshot_only", True)
    expect("safety.tool_audit_required", True)
    expect("safety.passive_market_data_mcp_allowed", True)
    expect("safety.passive_market_data_auto_injection_allowed", False)
    expect("safety.sealed_year_context_update_allowed", False)
    expect("data.matrix_contract.index_names", list(EXPECTED_INDEX_NAMES))
    expect("data.matrix_contract.column_axis", "topic_code")
    expect("data.matrix_contract.cell_type", "text")
    expect("data.context_compiler.channel_token_budget", 12000)
    expect("data.context_compiler.total_token_budget", 48000)
    expect("data.market_tools.smartag_news.enabled", True)
    expect("data.market_tools.smartag_news.exposure", "gateway_opt_in")
    expect("data.market_tools.smartag_news.auto_inject_into_context", False)
    expect("data.market_tools.smartag_news.workspace_node_access", True)
    expect("data.market_tools.smartag_news.tool_name", "search_market_news")
    expect(
        "data.market_tools.smartag_news.corpus_matrix",
        "ricequant_cn_market_news_pit_search",
    )
    expect("data.market_tools.smartag_news.source", "ricequant_smartag")
    expect("data.market_tools.smartag_news.raw_main_table", "news_info")
    expect("data.market_tools.smartag_news.operation_field", "operation")
    expect("data.market_tools.smartag_news.operation_semantics.A", "insert")
    expect(
        "data.market_tools.smartag_news.operation_semantics.U",
        "replace_visible_revision",
    )
    expect("data.market_tools.smartag_news.operation_semantics.D", "tombstone")
    expect("data.market_tools.smartag_news.ann_date", "news_ts")
    expect("data.market_tools.smartag_news.biz_date", "news_original_ts")
    expect("data.market_tools.smartag_news.contains_full_body", False)
    expect("data.market_tools.smartag_news.topic_tagging", False)
    expect("data.market_tools.smartag_news.llm_labeling", False)
    expect(
        "data.market_tools.smartag_news.vendor_emotion_as_training_label",
        False,
    )
    expect(
        "data.market_tools.smartag_news.mcp.default_transport",
        "stdio",
    )
    expect(
        "data.market_tools.smartag_news.mcp.http_host",
        "127.0.0.1",
    )
    expect("data.market_tools.smartag_news.mcp.http_port", 8765)
    expect(
        "data.market_tools.smartag_news.mcp.stateless_http",
        True,
    )
    expect(
        "data.market_tools.smartag_news.mcp.json_response",
        True,
    )
    expect(
        "data.market_tools.smartag_news.search.contract_version",
        "smartag_market_news_search.v1",
    )
    expect("data.market_tools.smartag_news.search.as_of_required", True)
    expect("data.market_tools.smartag_news.search.lookback_days_required", True)
    expect("data.market_tools.smartag_news.search.min_lookback_days", 1)
    expect("data.market_tools.smartag_news.search.max_lookback_days", 3650)
    expect("data.market_tools.smartag_news.search.default_match_mode", "all")
    expect("data.market_tools.smartag_news.search.default_limit", 20)
    expect("data.market_tools.smartag_news.search.max_limit", 100)
    expect("data.market_tools.smartag_news.search.timezone", "Asia/Shanghai")
    expect("data.market_tools.smartag_news.search.max_result_chars", 30000)
    expect(
        "data.market_tools.smartag_news.search.max_item_title_chars",
        300,
    )
    expect(
        "data.market_tools.smartag_news.search.max_item_summary_chars",
        1200,
    )
    expect("data.market_tools.smartag_news.search.max_event_tags", 8)
    expect("data.market_tools.smartag_news.search.max_keywords", 8)
    expect("data.market_tools.smartag_news.search.max_keyword_chars", 64)
    expect("data.market_tools.smartag_news.search.scan_batch_size", 100000)
    expect(
        "data.market_tools.smartag_news.search.candidate_reserve_multiplier",
        4,
    )
    expect("data.market_tools.smartag_news.search.no_keyword_mode", "important")
    expect(
        "data.market_tools.smartag_news.search.api_market_breadth_enabled",
        True,
    )
    expect(
        "data.market_tools.smartag_news.search.api_market_breadth_field",
        "related_security_count",
    )
    expect("data.market_tools.smartag_news.search.stateful_session", False)
    expect("data.market_tools.smartag_news.search.implicit_now_allowed", False)
    expect("data.market_tools.smartag_news.source_adapters.smartag.enabled", True)
    expect(
        "data.market_tools.smartag_news.source_adapters.smartag.search_enabled",
        True,
    )
    expect(
        "data.market_tools.smartag_news.source_adapters.smartag.status",
        "ready_with_declared_gaps",
    )
    expect(
        "data.market_tools.smartag_news.source_adapters.smartag.corpus_matrix",
        "ricequant_cn_market_news_pit_search",
    )
    expect(
        "data.market_tools.smartag_news.source_adapters.smartag.raw_dataset_root",
        "ricequant/cn_news_smartag",
    )
    expect("data.market_tools.smartag_news.source_adapters.smartag.ann_date", "news_ts")
    expect(
        "data.market_tools.smartag_news.source_adapters.smartag.biz_date",
        "news_original_ts",
    )
    expect(
        "data.market_tools.smartag_news.source_adapters.smartag.available_start_date",
        "2014-01-01",
    )
    expect(
        "data.market_tools.smartag_news.source_adapters.smartag.available_end_date",
        "2024-06-30",
    )
    expect(
        "data.market_tools.smartag_news.source_adapters.smartag.observed_data_spans",
        [
            {"start_date": "2014-01-01", "end_date": "2022-12-31"},
            {"start_date": "2023-01-31", "end_date": "2024-06-30"},
        ],
    )
    expect(
        "data.market_tools.smartag_news.source_adapters.smartag.known_delivery_gaps",
        [
            {"start_date": "2023-01-01", "end_date": "2023-01-30"},
            {"start_date": "2024-07-01", "end_date": "2024-07-31"},
        ],
    )
    expect(
        "data.market_tools.smartag_news.source_adapters.smartag.coverage_gap_reason",
        "missing_vendor_delivery",
    )
    expect(
        "data.market_tools.smartag_news.source_adapters.smartag.delivery_marker_semantics",
        "delivery_filename_not_business_month",
    )
    expect(
        "data.market_tools.smartag_news.source_adapters.smartag.coverage_truth_field",
        "news_ts",
    )
    expect(
        "data.market_tools.smartag_news.source_adapters.ricequant_stock_news.enabled",
        True,
    )
    expect(
        "data.market_tools.smartag_news.source_adapters.ricequant_stock_news.search_enabled",
        True,
    )
    expect(
        "data.market_tools.smartag_news.source_adapters.ricequant_stock_news.status",
        "ready_for_frozen_study_horizon",
    )
    expect(
        "data.market_tools.smartag_news.source_adapters.ricequant_stock_news.raw_dataset_root",
        "ricequant/cn_cs_news_sentiment",
    )
    expect(
        "data.market_tools.smartag_news.source_adapters.ricequant_stock_news.corpus_matrix",
        "ricequant_cn_stock_news_pit_search",
    )
    expect(
        "data.market_tools.smartag_news.source_adapters.ricequant_stock_news.source_api",
        "news.get_stock_news",
    )
    expect(
        "data.market_tools.smartag_news.source_adapters.ricequant_stock_news.start_date",
        "2024-07-01",
    )
    expect(
        "data.market_tools.smartag_news.source_adapters.ricequant_stock_news.available_end_date",
        "2024-12-31",
    )
    expect(
        "data.market_tools.smartag_news.source_adapters.ricequant_stock_news.desired_end",
        "frozen_study_horizon",
    )
    expect(
        "data.market_tools.smartag_news.source_adapters.ricequant_stock_news.coverage_gap_reason",
        "none_within_frozen_study_horizon",
    )
    expect(
        "data.market_tools.smartag_news.source_adapters.ricequant_stock_news.source_limit_after_study_end",
        "provider_entitlement_limit",
    )
    expect(
        "data.market_tools.smartag_news.source_adapters.ricequant_stock_news.partition_pattern",
        "{year}-{month}.parquet",
    )
    expect(
        "data.market_tools.smartag_news.source_adapters.ricequant_stock_news.ann_date",
        "datetime",
    )
    expect(
        "data.market_tools.smartag_news.source_adapters.ricequant_stock_news.biz_date",
        "original_time",
    )
    expect(
        "data.market_tools.smartag_news.source_adapters.ricequant_stock_news.document_identity",
        "news_id",
    )
    expect(
        "data.market_tools.smartag_news.source_adapters.ricequant_stock_news.association_key",
        "secu_code",
    )
    expect(
        "data.market_tools.smartag_news.source_adapters.ricequant_stock_news.association_aggregation",
        "sorted_unique",
    )
    expect(
        "data.market_tools.smartag_news.source_adapters.ricequant_stock_news.contains_summary",
        False,
    )
    expect(
        "data.market_tools.smartag_news.source_adapters.ricequant_stock_news.pit_invalid_action",
        "quarantine",
    )
    expect(
        "data.market_tools.smartag_news.source_adapters.ricequant_stock_news.topic_tagging",
        False,
    )
    expect(
        "data.market_tools.smartag_news.source_adapters.ricequant_stock_news.vendor_emotion_as_training_label",
        False,
    )
    expect("data.split.policy", "fixed_calendar")
    expect(
        "data.split.timestamp_semantics",
        "asia_shanghai_wall_time_naive",
    )
    expect("data.split.development_start", "2016-06-26 00:00:00")
    expect("data.split.training_end", "2021-03-31 23:59:59")
    expect(
        "data.split.early_stop_validation_start",
        "2021-04-01 00:00:00",
    )
    expect(
        "data.split.early_stop_validation_end",
        "2021-06-30 23:59:59",
    )
    expect("data.split.historical_test_start", "2021-07-01 00:00:00")
    expect("data.split.development_end", "2021-12-31 23:59:59")
    expect("data.semantic_cleaning_and_labeling.executor", "qodercli")
    expect("data.semantic_cleaning_and_labeling.model", "DeepSeek-V4-Flash")
    expect("data.semantic_cleaning_and_labeling.reasoning_effort", "none")
    expect("data.semantic_cleaning_and_labeling.cleaned_text_mode", "extractive_keep_spans")
    expect("data.semantic_cleaning_and_labeling.freeform_text_rewrite_allowed", False)
    expect("data.semantic_cleaning_and_labeling.raw_write_allowed", False)
    expect("network.layers", 2)
    expect("network.nodes_per_layer", 8)
    expect("network.alpha_head_count", 4)
    expect("network.beta_head_count", 4)
    expect(
        "network.architecture_version",
        "context_network_2x8_universal_relative_affinity_beta_residual.v3",
    )
    expect("network.nodes_per_beta_head", 8)
    dense_nodes = [f"layer2_node{index:02d}" for index in range(1, 9)]
    expect(
        "network.layer_2_head_membership",
        {
            "H01": dense_nodes,
            "H02": dense_nodes,
            "H03": dense_nodes,
            "H04": dense_nodes,
        },
    )
    expect(
        "network.beta_projection.version",
        "relative_affinity_beta_residual_projection.v1",
    )
    expect("network.beta_projection.cluster_count", 4)
    expect("network.beta_projection.cluster_algorithm", "seeded_spherical_kmeans.v1")
    expect("network.beta_projection.cluster_names_predefined", False)
    expect("network.beta_projection.topic_labels_used_as_supervision", False)
    expect("network.beta_projection.residualize_topic_mean", False)
    expect("network.beta_projection.temperature", 1.0)
    expect("network.beta_projection.affinity", "cosine")
    expect(
        "network.beta_projection.affinity_centering",
        "per_node_mean_across_heads",
    )
    expect(
        "network.beta_projection.node_axis_standardization",
        "population_zscore_ddof0",
    )
    expect("network.beta_projection.normalize_over", "layer_2_nodes")
    expect(
        "network.beta_projection.beta_residual_anchor",
        "unit_train_only_prototype",
    )
    expect("network.beta_projection.beta_residual_scale", 1.0)
    expect(
        "network.beta_projection.degenerate_standardization_action",
        "fail_closed",
    )
    expect(
        "network.beta_projection.aggregation",
        "beta_residual_plus_batched_matrix_multiply_then_l2",
    )
    expect("network.beta_projection.all_layer_2_nodes_visible_to_each_head", True)
    expect("network.beta_projection.trainable_numeric_weights", False)
    expect("network.connectivity", "full")
    expect("network.execution.layer_mode", "barrier_parallel")
    expect("network.execution.layer_workers", 8)
    expect("network.execution.require_full_layer_before_next", True)
    expect("network.execution.head_mode", "dense_vectorized_parallel_batch")
    expect("network.execution.head_parallel_count", 4)
    expect("network.trainable_topology", False)
    expect("network.main_agent_is_inference_node", False)
    expect("models.workspace.executor", "qodercli")
    expect("models.workspace.model", "DeepSeek-V4-Flash")
    expect("models.workspace.expected_cli_version", "1.1.15")
    expect("models.workspace.sampling_seed_supported", False)
    expect(
        "models.workspace.tools",
        ["Bash", "mcp__aqh_market_data__search_market_news"],
    )
    expect("models.workspace.builtin_tools", ["Bash"])
    expect(
        "models.workspace.allowed_tools",
        ["Bash", "mcp__aqh_market_data__search_market_news"],
    )
    expect("models.workspace.allowed_mcp_server_names", ["aqh_market_data"])
    expect("models.workspace.strict_mcp_config", True)
    expect("models.workspace.mcp.server_name", "aqh_market_data")
    expect("models.workspace.mcp.transport", "stdio")
    expect("models.workspace.mcp.tool_name", "search_market_news")
    expect("models.workspace.tool_policy.local_data.max_calls_per_node_sample", 1)
    expect("models.workspace.tool_policy.local_data.max_result_chars", 30000)
    expect("models.workspace.tool_policy.local_data.project_root_visible", False)
    expect("models.workspace.tool_policy.local_data.raw_visible", False)
    expect("models.workspace.tool_policy.local_data.target_payload_visible", False)
    expect("models.workspace.tool_policy.market_news.max_calls_per_node_sample", 1)
    expect("models.workspace.tool_policy.market_news.max_result_chars", 30000)
    expect(
        "models.workspace.tool_policy.market_news."
        "require_resolved_as_of_strictly_before_target",
        True,
    )
    expect("models.workspace.tool_policy.persist_tool_result_body_in_checkpoint", False)
    expect("models.workspace.session_persistence", False)
    expect("models.workspace.max_attempts", 12)
    for key, value in {
        "enabled": True,
        "schema_version": "qoder_retry_feedback.v1",
        "source": "previous_attempt_only",
        "error_detail_policy": "validator_message_or_status",
        "include_failed_payload": False,
        "include_tool_result_body": False,
        "reset_tool_state_each_attempt": True,
        "redact_source_document_ids": True,
        "redact_urls": True,
        "redact_paths": True,
        "redact_long_hashes": True,
        "redact_long_numeric_identifiers": True,
        "max_error_chars": 512,
    }.items():
        expect(f"models.workspace.retry_feedback.{key}", value)
    expect("models.workspace.max_model_request_retries", 1)
    expect("models.workspace.workers", 8)
    expect("models.decoder.executor", "qodercli")
    expect("models.decoder.model", "DeepSeek-V4-Flash")
    expect("models.decoder.expected_cli_version", "1.1.15")
    expect("models.decoder.sampling_seed_supported", False)
    expect("models.decoder.tools", [])
    expect("models.decoder.session_persistence", False)
    expect("models.decoder.permission_mode", "dont_ask")
    expect("models.decoder.output_format", "json")
    expect("models.decoder.max_attempts", 2)
    for key, value in {
        "enabled": True,
        "schema_version": "qoder_retry_feedback.v1",
        "source": "previous_attempt_only",
        "error_detail_policy": "validator_message_or_status",
        "include_failed_payload": False,
        "include_tool_result_body": False,
        "reset_tool_state_each_attempt": True,
        "redact_source_document_ids": True,
        "redact_urls": True,
        "redact_paths": True,
        "redact_long_hashes": True,
        "redact_long_numeric_identifiers": True,
        "max_error_chars": 512,
    }.items():
        expect(f"models.decoder.retry_feedback.{key}", value)
    expect("models.decoder.max_model_request_retries", 1)
    expect("models.decoder.workers", 1)
    expect("models.control.data_cleaner_labeler.executor", "qodercli")
    expect("models.control.data_cleaner_labeler.model", "DeepSeek-V4-Flash")
    expect("models.control.data_cleaner_labeler.reasoning_effort", "none")
    expect("models.control.runtime.timeout_seconds", 1200)
    expect("models.control.runtime.max_attempts", 2)
    expect("models.control.runtime.workers", 24)
    expect("models.control.runtime.expected_cli_version", "1.1.15")
    expect("models.control.runtime.max_output_tokens", 8192)
    expect("models.control.runtime.max_model_request_retries", 1)
    expect("models.control.target_extractor.executor", "qodercli")
    expect("models.control.target_extractor.model", "DeepSeek-V4-Flash")
    expect("models.control.target_extractor.reasoning_effort", "none")
    expect("models.embedding.backend", "sentence_transformers")
    expect("models.embedding.model", "Qwen/Qwen3-Embedding-0.6B")
    expect(
        "models.embedding.revision",
        "97b0c614be4d77ee51c0cef4e5f07c00f9eb65b3",
    )
    expect("models.embedding.device", "cuda")
    expect("models.embedding.output_dimension", 1024)
    expect("models.embedding.max_sequence_tokens", 8192)
    expect("models.embedding.batch_size", 4)
    expect("models.embedding.normalize_embeddings", True)
    expect("models.embedding.fit_scope", "train_only")
    expect(
        "models.embedding.formal_execution.backend",
        "aliyuncs_rtx5000",
    )
    expect("models.embedding.formal_execution.worker_device", "cuda")
    expect("models.embedding.formal_execution.process_count", 1)
    expect("models.embedding.formal_execution.gpu_slots", [0, 1])
    expect("models.embedding.formal_execution.gpu_reserve_mb", 8192)
    expect(
        "models.embedding.formal_execution.cpu_scope",
        "fixture_selftest_parity_only",
    )
    expect(
        "models.embedding.formal_execution.h20_fallback_allowed",
        False,
    )
    expect(
        "models.embedding.formal_execution.insufficient_capacity_action",
        "fail_closed",
    )
    expect(
        "models.embedding.formal_execution.existing_gpu_process_action",
        "coexist_read_only",
    )
    formal_environment = {
        "python_version": "3.11",
        "torch_version": "2.11.0",
        "torch_cuda_build": "cu128",
        "sentence_transformers_version": "5.6.1",
        "transformers_version": "5.14.1",
        "numpy_version": "2.4.4",
        "pandas_version": "2.3.3",
        "pyyaml_version": "6.0.2",
    }
    for key, value in formal_environment.items():
        expect(
            f"models.embedding.formal_execution.environment.{key}",
            value,
        )
    try:
        embedding_status = str(_nested_get(data, "models.embedding.status"))
        selection_result = _nested_get(
            data,
            "models.embedding.selection_result",
        )
        if not isinstance(selection_result, Mapping):
            errors.append("embedding selection_result 必须为 mapping")
        elif embedding_status == "pending_train_only_reselection":
            if (
                selection_result.get("status") != "pending_v1_6_0_reselection"
                or selection_result.get("expected_train_record_count") != 798
                or any(
                    selection_result.get(field) is not None
                    for field in (
                        "selection_hash",
                        "selection_protocol_hash",
                        "source_config_hash",
                        "dataset_hash",
                        "train_record_count",
                        "test_or_sealed_document_count",
                        "max_abs_repeat_delta",
                    )
                )
            ):
                errors.append("pending embedding selection_result 身份非法")
        elif embedding_status == "frozen_train_only_selection":
            if selection_result.get("status") != "frozen_v1_6_0_selection":
                errors.append("frozen embedding selection_result status 非法")
            for field in (
                "selection_hash",
                "selection_protocol_hash",
                "source_config_hash",
                "dataset_hash",
            ):
                if len(str(selection_result.get(field) or "")) != 64:
                    errors.append(f"embedding selection_result.{field} 必须为 SHA256")
            if selection_result.get("train_record_count") != 798:
                errors.append("embedding selection_result.train_record_count 必须为798")
            if selection_result.get("test_or_sealed_document_count") != 0:
                errors.append("embedding selection 禁止读取验证/测试/封存样本")
            repeat_delta = selection_result.get("max_abs_repeat_delta")
            if not isinstance(repeat_delta, (int, float)) or repeat_delta > 1.0e-6:
                errors.append("embedding selection 重复稳定性未通过")
        else:
            errors.append(f"models.embedding.status 非法: {embedding_status!r}")
    except (ConfigError, TypeError, ValueError) as exc:
        errors.append(f"embedding selection_result 合同非法: {exc}")
    expect("models.embedding.selection.protocol_version", "embedding_selection.v1")
    expect("models.embedding.selection.split", "train")
    expect("models.embedding.selection.deterministic_repeat_count", 2)
    expect("models.embedding.selection.max_abs_repeat_delta", 1.0e-6)
    expect("models.embedding.selection.test_or_sealed_data_allowed", False)
    expect(
        "models.embedding.selection.execution.backend",
        "aliyuncs_rtx5000",
    )
    expect("models.embedding.selection.execution.worker_device", "cuda")
    expect("models.embedding.selection.execution.process_count", 2)
    expect("models.embedding.selection.execution.gpu_slots", [0, 1])
    expect("models.embedding.selection.execution.gpu_reserve_mb", 8192)
    expect("models.embedding.selection.execution.worker_threads", 4)
    expect(
        "models.embedding.selection.execution.insufficient_capacity_action",
        "fail_closed",
    )
    expect(
        "models.embedding.selection.execution.existing_gpu_process_action",
        "coexist_read_only",
    )
    expect(
        "models.embedding.selection.execution.resume_completed_candidates",
        True,
    )
    expect(
        "models.embedding.selection.execution.environment.python_version",
        "3.11",
    )
    expect(
        "models.embedding.selection.execution.environment.torch_version",
        "2.11.0",
    )
    expect(
        "models.embedding.selection.execution.environment.torch_cuda_build",
        "cu128",
    )
    expect(
        "models.embedding.selection.execution.environment.sentence_transformers_version",
        "5.6.1",
    )
    expect(
        "models.embedding.selection.execution.environment.transformers_version",
        "5.14.1",
    )
    expect(
        "models.embedding.selection.execution.environment.numpy_version",
        "2.4.4",
    )
    expect(
        "models.embedding.selection.execution.environment.pandas_version",
        "2.3.3",
    )
    expect(
        "models.embedding.selection.execution.environment.pyyaml_version",
        "6.0.2",
    )
    expect("models.embedding.selection.determinism.seed", 0)
    expect(
        "models.embedding.selection.determinism.deterministic_algorithms",
        True,
    )
    expect("models.embedding.selection.determinism.cudnn_benchmark", False)
    expect("models.embedding.selection.determinism.allow_tf32", False)
    expect("runtime.provider_circuit_breaker.enabled", True)
    expect(
        "runtime.provider_circuit_breaker.protocol_version",
        "provider_transport_circuit.v1",
    )
    expect("runtime.provider_circuit_breaker.scope", "run_wide")
    expect(
        "runtime.provider_circuit_breaker.trigger.envelope_type",
        "result",
    )
    expect(
        "runtime.provider_circuit_breaker.trigger.envelope_subtype",
        "error_during_execution",
    )
    expect("runtime.provider_circuit_breaker.trigger.is_error", True)
    expect(
        "runtime.provider_circuit_breaker.trigger.result_must_be_empty",
        True,
    )
    expect(
        "runtime.provider_circuit_breaker.trigger.input_tokens_must_equal",
        0,
    )
    expect(
        "runtime.provider_circuit_breaker.trigger.output_tokens_must_equal",
        0,
    )
    expect(
        "runtime.provider_circuit_breaker.trigger.permission_denial_count_must_equal",
        0,
    )
    expect(
        "runtime.provider_circuit_breaker.trigger.error_substrings",
        ["other side closed", "Network attempt failed"],
    )
    expect(
        "runtime.provider_circuit_breaker.action",
        "consume_current_attempt_then_pause",
    )
    expect(
        "runtime.provider_circuit_breaker.paused_status",
        "AWAITING_PROVIDER_RECOVERY",
    )
    expect(
        "runtime.provider_circuit_breaker.recovery.required_canary_passes",
        5,
    )
    expect(
        "runtime.provider_circuit_breaker.recovery.require_manifest_newer_than_open",
        True,
    )
    expect(
        "runtime.provider_circuit_breaker.recovery.same_config_model_tool_identity_required",
        True,
    )
    expect("runtime.provider_circuit_breaker.migration.enabled", True)
    expect(
        "runtime.provider_circuit_breaker.migration.policy",
        "verified_runtime_control_only",
    )
    expect(
        "runtime.provider_circuit_breaker.migration.source_experiment",
        "flash_baseline",
    )
    expect(
        "runtime.provider_circuit_breaker.migration.source_runtime_protocol_version",
        "qoder_json_runtime.v1.6.1-p2",
    )
    expect(
        "runtime.provider_circuit_breaker.migration.source_config_hash",
        "26f5ff4fcfa36b2e8f12f6cd5f8ede4b0e5fbfe449337e0012a284faf7c4ebcb",
    )
    expect(
        "runtime.provider_circuit_breaker.migration.source_runtime_protocol_hash",
        "95ebad7001960447b87ce816c6910af22d41b2a191a85ca4ed609841e5691633",
    )
    expect(
        "runtime.provider_circuit_breaker.migration.source_dataset_hash",
        "f292be76dbd42f78005636959cb3d3117d586a8e038990ee008eed6aa232eb72",
    )
    expect(
        "runtime.provider_circuit_breaker.migration.source_context_hash",
        "6d6a62e4c94c0f5025126f77f4376cca8c62932da88cc68062e88eb89ca42810",
    )
    expect(
        "runtime.provider_circuit_breaker.migration.expected_successful_node_count",
        82,
    )
    expect(
        "runtime.provider_circuit_breaker.migration.expected_legacy_outage_node_count",
        6,
    )
    expect(
        "runtime.provider_circuit_breaker.migration.minimum_consecutive_transient_tail",
        11,
    )
    expect(
        "runtime.provider_circuit_breaker.migration.legacy_outage_budget_policy",
        "preserve_source_attempts_start_new_p3_segment",
    )
    expect(
        "runtime.provider_circuit_breaker.migration.source_embedding_job_id",
        "b521b755a8b02e3772d6c67465389d44b0d916ccfcb524b9f366f7479a348277",
    )
    expect(
        "runtime.provider_circuit_breaker.migration.source_embedding_input_count",
        25992,
    )
    expect(
        "runtime.provider_circuit_breaker.migration.source_embedding_result_hash",
        "79e31fe649db834b258aa6ecd55d4fe9388303fe4e653c20545562fac59c7ee3",
    )
    expect(
        "runtime.provider_circuit_breaker.migration.source_embedding_vector_sha256",
        "1761634bbde69ac52c98bcb1b87b397160ef0ca6dfd1babddc3491d6796369d5",
    )
    expect(
        "runtime.provider_circuit_breaker.migration.approved_non_circuit_deltas",
        [
            {
                "path": "project.corpus_semantics_version",
                "source_value": "1.2.0",
                "target_value": "1.2.1",
                "approval": "approvals/TEXT_INTEGRITY_DISPOSITION_v4.1.0.json",
                "approval_content_sha256": "6406af258a0945139f8a40b4bdab201149eb6a56d388b7fb1040c1403d7f3abe",
            },
            {
                "path": "schema_version",
                "source_value": "agent_context_network.v1.6.1",
                "target_value": "agent_context_network.v1.7.0",
                "approval": "approvals/CONTROL_PLANE_QODERCLI_v1.7.0.json",
                "approval_content_sha256": "6d55248683d06f54084f6d35642aeb5352e1a4583a9ddd73c82f8bb02a8f540c",
            },
            {
                "path": "project.spec_version",
                "source_value": "1.6.1",
                "target_value": "1.7.0",
                "approval": "approvals/CONTROL_PLANE_QODERCLI_v1.7.0.json",
                "approval_content_sha256": "6d55248683d06f54084f6d35642aeb5352e1a4583a9ddd73c82f8bb02a8f540c",
            },
            {
                "path": "data.semantic_cleaning_and_labeling.executor",
                "source_value": "codex",
                "target_value": "qodercli",
                "approval": "approvals/CONTROL_PLANE_QODERCLI_v1.7.0.json",
                "approval_content_sha256": "6d55248683d06f54084f6d35642aeb5352e1a4583a9ddd73c82f8bb02a8f540c",
            },
            {
                "path": "data.semantic_cleaning_and_labeling.model",
                "source_value": "gpt-5.6-terra",
                "target_value": "DeepSeek-V4-Flash",
                "approval": "approvals/CONTROL_PLANE_QODERCLI_v1.7.0.json",
                "approval_content_sha256": "6d55248683d06f54084f6d35642aeb5352e1a4583a9ddd73c82f8bb02a8f540c",
            },
            {
                "path": "data.semantic_cleaning_and_labeling.reasoning_effort",
                "source_value": "xhigh",
                "target_value": "none",
                "approval": "approvals/CONTROL_PLANE_QODERCLI_v1.7.0.json",
                "approval_content_sha256": "6d55248683d06f54084f6d35642aeb5352e1a4583a9ddd73c82f8bb02a8f540c",
            },
            {
                "path": "models.workspace.expected_cli_version",
                "source_value": "1.1.9",
                "target_value": "1.1.15",
                "approval": "approvals/CONTROL_PLANE_QODERCLI_v1.7.0.json",
                "approval_content_sha256": "6d55248683d06f54084f6d35642aeb5352e1a4583a9ddd73c82f8bb02a8f540c",
            },
            {
                "path": "models.decoder.expected_cli_version",
                "source_value": "1.1.9",
                "target_value": "1.1.15",
                "approval": "approvals/CONTROL_PLANE_QODERCLI_v1.7.0.json",
                "approval_content_sha256": "6d55248683d06f54084f6d35642aeb5352e1a4583a9ddd73c82f8bb02a8f540c",
            },
            {
                "path": "models.control.data_cleaner_labeler.executor",
                "source_value": "codex",
                "target_value": "qodercli",
                "approval": "approvals/CONTROL_PLANE_QODERCLI_v1.7.0.json",
                "approval_content_sha256": "6d55248683d06f54084f6d35642aeb5352e1a4583a9ddd73c82f8bb02a8f540c",
            },
            {
                "path": "models.control.data_cleaner_labeler.model",
                "source_value": "gpt-5.6-terra",
                "target_value": "DeepSeek-V4-Flash",
                "approval": "approvals/CONTROL_PLANE_QODERCLI_v1.7.0.json",
                "approval_content_sha256": "6d55248683d06f54084f6d35642aeb5352e1a4583a9ddd73c82f8bb02a8f540c",
            },
            {
                "path": "models.control.data_cleaner_labeler.reasoning_effort",
                "source_value": "xhigh",
                "target_value": "none",
                "approval": "approvals/CONTROL_PLANE_QODERCLI_v1.7.0.json",
                "approval_content_sha256": "6d55248683d06f54084f6d35642aeb5352e1a4583a9ddd73c82f8bb02a8f540c",
            },
            {
                "path": "models.control.optimizer.executor",
                "source_value": "codex",
                "target_value": "qodercli",
                "approval": "approvals/CONTROL_PLANE_QODERCLI_v1.7.0.json",
                "approval_content_sha256": "6d55248683d06f54084f6d35642aeb5352e1a4583a9ddd73c82f8bb02a8f540c",
            },
            {
                "path": "models.control.optimizer.model",
                "source_value": "gpt-5.6-sol",
                "target_value": "DeepSeek-V4-Flash",
                "approval": "approvals/CONTROL_PLANE_QODERCLI_v1.7.0.json",
                "approval_content_sha256": "6d55248683d06f54084f6d35642aeb5352e1a4583a9ddd73c82f8bb02a8f540c",
            },
            {
                "path": "models.control.optimizer.reasoning_effort",
                "source_value": "xhigh",
                "target_value": "none",
                "approval": "approvals/CONTROL_PLANE_QODERCLI_v1.7.0.json",
                "approval_content_sha256": "6d55248683d06f54084f6d35642aeb5352e1a4583a9ddd73c82f8bb02a8f540c",
            },
            {
                "path": "models.control.target_extractor.executor",
                "source_value": "codex",
                "target_value": "qodercli",
                "approval": "approvals/CONTROL_PLANE_QODERCLI_v1.7.0.json",
                "approval_content_sha256": "6d55248683d06f54084f6d35642aeb5352e1a4583a9ddd73c82f8bb02a8f540c",
            },
            {
                "path": "models.control.target_extractor.model",
                "source_value": "gpt-5.6-terra",
                "target_value": "DeepSeek-V4-Flash",
                "approval": "approvals/CONTROL_PLANE_QODERCLI_v1.7.0.json",
                "approval_content_sha256": "6d55248683d06f54084f6d35642aeb5352e1a4583a9ddd73c82f8bb02a8f540c",
            },
            {
                "path": "models.control.target_extractor.reasoning_effort",
                "source_value": "xhigh",
                "target_value": "none",
                "approval": "approvals/CONTROL_PLANE_QODERCLI_v1.7.0.json",
                "approval_content_sha256": "6d55248683d06f54084f6d35642aeb5352e1a4583a9ddd73c82f8bb02a8f540c",
            },
            {
                "path": "models.control.semantic_judge.executor",
                "source_value": "codex",
                "target_value": "qodercli",
                "approval": "approvals/CONTROL_PLANE_QODERCLI_v1.7.0.json",
                "approval_content_sha256": "6d55248683d06f54084f6d35642aeb5352e1a4583a9ddd73c82f8bb02a8f540c",
            },
            {
                "path": "models.control.semantic_judge.model",
                "source_value": "gpt-5.6-sol",
                "target_value": "DeepSeek-V4-Flash",
                "approval": "approvals/CONTROL_PLANE_QODERCLI_v1.7.0.json",
                "approval_content_sha256": "6d55248683d06f54084f6d35642aeb5352e1a4583a9ddd73c82f8bb02a8f540c",
            },
            {
                "path": "models.control.semantic_judge.reasoning_effort",
                "source_value": "xhigh",
                "target_value": "none",
                "approval": "approvals/CONTROL_PLANE_QODERCLI_v1.7.0.json",
                "approval_content_sha256": "6d55248683d06f54084f6d35642aeb5352e1a4583a9ddd73c82f8bb02a8f540c",
            },
            {
                "path": "models.control.runtime.expected_cli_version",
                "source_absent": True,
                "target_value": "1.1.15",
                "approval": "approvals/CONTROL_PLANE_QODERCLI_v1.7.0.json",
                "approval_content_sha256": "6d55248683d06f54084f6d35642aeb5352e1a4583a9ddd73c82f8bb02a8f540c",
            },
            {
                "path": "models.control.runtime.max_output_tokens",
                "source_absent": True,
                "target_value": 8192,
                "approval": "approvals/CONTROL_PLANE_QODERCLI_v1.7.0.json",
                "approval_content_sha256": "6d55248683d06f54084f6d35642aeb5352e1a4583a9ddd73c82f8bb02a8f540c",
            },
            {
                "path": "models.control.runtime.max_model_request_retries",
                "source_absent": True,
                "target_value": 1,
                "approval": "approvals/CONTROL_PLANE_QODERCLI_v1.7.0.json",
                "approval_content_sha256": "6d55248683d06f54084f6d35642aeb5352e1a4583a9ddd73c82f8bb02a8f540c",
            },
        ],
    )
    try:
        source_hash = str(
            _nested_get(
                data,
                "runtime.provider_circuit_breaker.migration.source_config_hash",
            )
        )
        source_experiment = str(
            _nested_get(
                data,
                "runtime.provider_circuit_breaker.migration.source_experiment",
            )
        )
        resolved_experiment = str(
            _nested_get(data, "runtime.resolved_experiment")
        )
        if (
            resolved_experiment == source_experiment
            and _runtime_control_base_hash(data) != source_hash
        ):
            errors.append(
                "provider circuit 之外的 resolved config 不再逐字等于 p2 source_config_hash"
            )
    except (ConfigError, TypeError, ValueError) as exc:
        errors.append(f"provider circuit runtime-control base hash 非法: {exc}")

    expect("runtime.resource_guard.enabled", True)
    expect("runtime.resource_guard.min_system_available_percent", 20)
    expect("runtime.resource_guard.max_process_tree_rss_mb", 12288)
    expect("runtime.resource_guard.terra_estimated_peak_rss_mb", 6144)
    expect("runtime.resource_guard.matrix_build_parallelism", 1)
    expect(
        "runtime.resource_guard.embedding_max_resident_models_per_process",
        1,
    )
    expect("runtime.resource_guard.embedding_candidate_processes", 2)
    expect("runtime.resource_guard.embedding_gpu_reserve_mb", 8192)
    expect("runtime.resource_guard.probe_unavailable_action", "fail_closed")
    expect("runtime.resource_guard.budget_exceeded_action", "fail_closed")
    expect("training.memory_enabled", False)
    expect("training.half_life_enabled", False)
    expect("training.outer_loop", "multi_epoch_chronological")
    expect(
        "training.epoch_start_state",
        "current_best_accepted_epoch_state",
    )
    expect(
        "training.early_stopping.validation_split",
        "early_stop_validation",
    )
    expect("training.early_stopping.improvement_verdict", "ACCEPTED")
    expect("training.early_stopping.patience", 3)
    expect(
        "training.early_stopping.non_improving_epoch_policy",
        "rollback_to_best",
    )
    expect("training.early_stopping.restore_best_on_stop", True)
    expect("training.early_stopping.safety_max_epochs", 20)
    expect(
        "training.early_stopping.safety_cap_action",
        "awaiting_max_epoch_alignment",
    )
    expect("training.acceptance_replay_samples", 4)
    expect("training.replay_shortage_policy", "attribution_only_no_step")
    expect("training.replay_shortage_cross_month_fill", False)
    expect("training.replay_shortage_sampling_with_replacement", False)
    expect("training.gradient_summary.preserve_event_frequency", True)
    expect(
        "training.gradient_summary.actionable_event_required_for_patch",
        True,
    )
    expect(
        "training.gradient_summary.positive_match_role",
        "preservation_constraint_only",
    )
    expect(
        "training.checkpoint_acceptance.joint_patch_fallback",
        "deterministic_backward_elimination",
    )
    expect(
        "training.checkpoint_acceptance.subset_removal_order",
        "weakest_individual_mean_delta_then_node_id",
    )
    expect(
        "training.checkpoint_acceptance.accept_first_largest_passing_subset",
        True,
    )
    expect("training.annual_warm_start.policy", "previous_accepted_checkpoint")
    expect("training.annual_warm_start.first_fold_policy", "deterministic_initializer")
    expect("training.annual_warm_start.require_parent_role", "annual_accepted")
    expect(
        "training.annual_warm_start.missing_parent_action",
        "fail_closed_except_first_fold",
    )
    expect("initializer.version", "universal_context_initializer.v2")
    expect("initializer.layer_1.operator_count", 8)
    expect("initializer.layer_2.operator_count", 8)
    expect("initializer.layer_2.operator_core_tied_to_layer_1", True)
    expect("initializer.prompt_template_version", "node_prompt_template.v3")
    expect("initializer.seed_spec_version", "1.5.0")
    expect(
        "initializer.node_seed.message_template",
        "layer={layer}|node={node}|universal_context_initializer.v2",
    )
    expect(
        "initializer.universal_operator_basis.version",
        "universal_epistemic_operator_basis.v1",
    )
    expect(
        "initializer.universal_operator_basis.layer_semantics",
        "same_operator_core",
    )
    expect(
        "initializer.universal_operator_basis.layer_1_input_transform",
        "problem_plus_visible_materials",
    )
    expect(
        "initializer.universal_operator_basis.layer_2_input_transform",
        "same_problem_plus_all_layer_1_outputs",
    )
    expect(
        "initializer.universal_operator_basis.learned_rules_shared_across_layers",
        False,
    )
    expect(
        "initializer.universal_operator_basis.domain_lexicon_gate_required",
        True,
    )
    expect(
        "initializer.master_seed.fields",
        [
            "project_id",
            "seed_spec_version",
            "dataset_hash",
            "initializer_version",
        ],
    )
    expect("initializer.specialization_probe.repeats", 3)
    expect("initializer.specialization_probe.confidence_level", 0.95)
    expect("initializer.specialization_probe.primary_measure", "behavior_output")
    expect("initializer.specialization_probe.prompt_embedding_diagnostic_only", True)
    expect(
        "initializer.specialization_probe.gate_version",
        "initialization_trainability_g0.v3",
    )
    expect("initializer.specialization_probe.initial_candidate_index", 0)
    expect(
        "initializer.specialization_probe.candidate_policy",
        "single_universal_basis_fail_closed",
    )
    expect(
        "initializer.specialization_probe.deterministic_quality_contract_required",
        True,
    )
    expect("initializer.specialization_probe.node_liveness_required", True)
    expect(
        "initializer.specialization_probe.node_liveness_min_nonempty_repeats_per_probe",
        1,
    )
    expect(
        "initializer.specialization_probe.layer_1_between_must_exceed_within_node_noise",
        True,
    )
    expect(
        "initializer.specialization_probe.layer_operator_core_identity_required",
        True,
    )
    expect(
        "initializer.specialization_probe.prompt_domain_lexicon_gate_required",
        True,
    )
    expect(
        "initializer.specialization_probe.four_head_noncollapse_required",
        True,
    )
    expect(
        "initializer.specialization_probe.head_noncollapse_min_cosine_distance",
        1.0e-6,
    )
    expect(
        "initializer.specialization_probe.layer_2_positive_node_ablation_required",
        True,
    )
    expect(
        "initializer.specialization_probe.node_ablation_min_cosine_distance",
        1.0e-6,
    )
    expect(
        "initializer.specialization_probe.prompt_patch_trainability_required",
        True,
    )
    expect(
        "initializer.specialization_probe.retry_recoverability_audit_required",
        True,
    )
    expect(
        "initializer.specialization_probe.teacher_target_coverage_allowed",
        False,
    )
    expect(
        "initializer.specialization_probe.strict_beta_orthogonality_stage",
        "checkpoint_acceptance",
    )
    expect("initializer.specialization_probe.failure_action", "fail_closed")
    expect("checkpoint.schema_version", "context_checkpoint.v1.6")
    expect("checkpoint.annual_role", "annual_accepted")
    expect("runtime.formal_stop_after.serving_year", 2022)
    expect("runtime.formal_stop_after.stage", "align")
    expect("runtime.formal_stop_after.status", "AWAITING_POST_2022_ALIGNMENT")
    expect(
        "evaluation.specialization_gate.initialization_gate",
        "G0_INIT_TRAINABILITY.v3",
    )
    expect("loss.weights.fit", 1.0)
    expect("loss.weights.residual", 1.0)
    expect("loss.weights.orth", 1.0)
    expect("loss.component_tradeoff_allowed", False)
    expect("factor_backtest.enabled", False)

    try:
        basis = _nested_get(data, "initializer.universal_operator_basis")
        operators = basis.get("operators") if isinstance(basis, Mapping) else None
        forbidden_terms = basis.get("forbidden_prompt_terms") if isinstance(basis, Mapping) else None
        if not isinstance(operators, list) or len(operators) != 8:
            errors.append("universal operator basis 必须恰有8个算子")
        else:
            ids = tuple(
                str(item.get("operator_id", ""))
                for item in operators
                if isinstance(item, Mapping)
            )
            if ids != EXPECTED_UNIVERSAL_OPERATOR_IDS:
                errors.append(
                    "universal operator IDs/顺序漂移: "
                    f"expected={EXPECTED_UNIVERSAL_OPERATOR_IDS!r}, actual={ids!r}"
                )
            allowed_arrays = {
                "evidence",
                "conflicts",
                "causal_edges",
                "causal_chains",
                "conclusions",
                "unresolved_conflicts",
            }
            if not isinstance(forbidden_terms, list) or not forbidden_terms or any(
                not isinstance(term, str) or not term.strip() for term in forbidden_terms
            ):
                errors.append("forbidden_prompt_terms 必须为非空字符串列表")
            else:
                normalized_terms = tuple(term.strip() for term in forbidden_terms)
                if len(set(normalized_terms)) != len(normalized_terms):
                    errors.append("forbidden_prompt_terms 不得重复")
                required_terms = {"流动性", "估值", "市场", "资产"}
                if not required_terms.issubset(normalized_terms):
                    errors.append("forbidden_prompt_terms 缺少用户冻结的域内词")
                for item in operators:
                    if not isinstance(item, Mapping):
                        errors.append("universal operator 必须是mapping")
                        continue
                    semantic = "\n".join(
                        str(item.get(field, ""))
                        for field in (
                            "operator_id",
                            "operator_core",
                            "positive_operations",
                            "forbidden_shortcuts",
                        )
                    )
                    if any(term in semantic for term in normalized_terms):
                        errors.append(
                            f"operator {item.get('operator_id')} 含域内禁词"
                        )
                    fields = item.get("allowed_output_fields")
                    if (
                        not isinstance(fields, list)
                        or not fields
                        or len(set(map(str, fields))) != len(fields)
                        or not set(map(str, fields)).issubset(allowed_arrays)
                    ):
                        errors.append(
                            f"operator {item.get('operator_id')} allowed_output_fields 非法"
                        )
                    for field in (
                        "operator_core",
                        "positive_operations",
                        "forbidden_shortcuts",
                    ):
                        if not isinstance(item.get(field), str) or not str(item[field]).strip():
                            errors.append(
                                f"operator {item.get('operator_id')} 缺少 {field}"
                            )
    except (ConfigError, TypeError, ValueError) as exc:
        errors.append(f"universal operator basis 非法: {exc}")

    try:
        matrix_keys = tuple(_nested_get(data, "data.matrices").keys())
        if matrix_keys != EXPECTED_MATRIX_KEYS:
            errors.append(f"data.matrices 键顺序必须为 {EXPECTED_MATRIX_KEYS!r}，实际 {matrix_keys!r}")
    except ConfigError as exc:
        errors.append(str(exc))

    try:
        candidates = tuple(
            (
                str(item["model"]),
                str(item["revision"]),
            )
            for item in _nested_get(
                data,
                "models.embedding.selection.candidates",
            )
        )
        expected_candidates = (
            (
                "Qwen/Qwen3-Embedding-0.6B",
                "97b0c614be4d77ee51c0cef4e5f07c00f9eb65b3",
            ),
            (
                "BAAI/bge-m3",
                "5617a9f61b028005a4858fdac845db406aefb181",
            ),
        )
        if candidates != expected_candidates:
            errors.append("embedding candidates/revisions 必须与 SPEC 冻结候选一致")
        candidate_rows = tuple(
            _nested_get(data, "models.embedding.selection.candidates")
        )
        if tuple(
            int(item["estimated_peak_vram_mb"])
            for item in candidate_rows
        ) != (6144, 8192):
            errors.append("embedding candidates 显存预算必须与 SPEC 冻结值一致")
        selected = _nested_get(data, "models.embedding.model")
        selected_revision = _nested_get(data, "models.embedding.revision")
        if (selected is None) != (selected_revision is None):
            errors.append("embedding model/revision 必须同时为空或同时冻结")
        if (
            selected is not None
            and (
                str(selected),
                str(selected_revision),
            )
            not in expected_candidates
        ):
            errors.append("冻结 embedding 不在已审计候选中")
    except (ConfigError, KeyError, TypeError) as exc:
        errors.append(f"embedding selection 合同非法: {exc}")

    try:
        split_dates = tuple(
            datetime.fromisoformat(str(_nested_get(data, path)))
            for path in (
                "data.split.development_start",
                "data.split.training_end",
                "data.split.early_stop_validation_start",
                "data.split.early_stop_validation_end",
                "data.split.historical_test_start",
                "data.split.development_end",
                "data.split.corpus_start",
                "data.split.corpus_end",
            )
        )
        if any(value.tzinfo is not None for value in split_dates):
            errors.append("split 时间必须使用 Asia/Shanghai 本地墙钟的 naive timestamp，与 MAC matrix 时间轴一致")
        if not (
            split_dates[0]
            <= split_dates[1]
            < split_dates[2]
            <= split_dates[3]
            < split_dates[4]
            <= split_dates[5]
        ):
            errors.append(
                "split 时间必须满足 development_start <= training_end < "
                "early_stop_start <= early_stop_end < historical_test_start "
                "<= development_end"
            )
        if not (
            split_dates[6] == split_dates[0]
            and split_dates[7] > split_dates[5]
            and split_dates[7].year
            == int(_nested_get(data, "data.split.sealed_validation_year"))
        ):
            errors.append(
                "corpus_start 必须等于 development_start；corpus_end "
                "必须覆盖 development_end 且落在 sealed_validation_year"
            )
    except (ConfigError, TypeError, ValueError) as exc:
        errors.append(f"split fixed-calendar 边界非法: {exc}")

    try:
        horizon_timezone = str(_nested_get(data, "project.study_horizon.timezone"))
        news_timezone = str(
            _nested_get(data, "data.market_tools.smartag_news.search.timezone")
        )
        sealed_years = [
            int(value)
            for value in _nested_get(data, "project.study_horizon.sealed_years")
        ]
        end_exclusive = datetime.fromisoformat(
            str(_nested_get(data, "project.study_horizon.end_exclusive"))
        )
        latest_news_as_of = datetime.fromisoformat(
            str(_nested_get(data, "project.study_horizon.latest_news_as_of"))
        )
        available_end = datetime.fromisoformat(
            str(
                _nested_get(
                    data,
                    "data.market_tools.smartag_news.source_adapters."
                    "ricequant_stock_news.available_end_date",
                )
            )
        )
        if horizon_timezone != news_timezone:
            errors.append("study_horizon 与新闻检索必须使用同一时区")
        if end_exclusive.tzinfo is not None or latest_news_as_of.tzinfo is not None:
            errors.append("study_horizon 边界必须是 Asia/Shanghai 本地墙钟的 naive timestamp")
        if end_exclusive.time() != datetime.min.time():
            errors.append("study_horizon.end_exclusive 必须落在自然日 00:00:00")
        if sealed_years != sorted(set(sealed_years)) or any(
            right - left != 1
            for left, right in zip(sealed_years, sealed_years[1:], strict=False)
        ):
            errors.append("study_horizon.sealed_years 必须严格递增且逐年连续")
        if not sealed_years or sealed_years[-1] + 1 != end_exclusive.year:
            errors.append("最后一个 sealed year 的下一年必须等于 end_exclusive 年份")
        if latest_news_as_of + timedelta(days=1) != end_exclusive:
            errors.append("latest_news_as_of 的下一日必须等于 end_exclusive")
        if available_end < latest_news_as_of:
            errors.append("RiceQuant 新闻覆盖不足以支撑冻结研究边界")
    except (ConfigError, TypeError, ValueError) as exc:
        errors.append(f"study_horizon 边界非法: {exc}")

    immutable = set(_nested_get(data, "safety.immutable_keys"))
    required_immutable = {
        "safety",
        "project.study_horizon",
        "data.matrix_contract",
        "data.market_tools.smartag_news",
        "network.layers",
        "network.nodes_per_layer",
        "network.alpha_head_count",
        "network.beta_head_count",
        "network.nodes_per_beta_head",
        "network.layer_2_head_membership",
        "network.beta_projection",
        "network.connectivity",
        "network.execution",
        "network.trainable_topology",
        "initializer.universal_operator_basis",
        "models.workspace.retry_feedback",
        "models.workspace.workers",
        "models.decoder.retry_feedback",
        "loss.weights",
    }
    if not required_immutable.issubset(immutable):
        errors.append(f"safety.immutable_keys 缺少 {sorted(required_immutable - immutable)}")

    if errors:
        raise ConfigError("配置未通过 v1.7.0 协议校验:\n- " + "\n- ".join(errors))


def load_project_config(
    config_path: str | Path,
    *,
    experiment: str | None = None,
) -> ProjectConfig:
    """加载唯一 YAML，应用单实验覆盖后冻结并计算 hash。"""
    source_path = Path(config_path).resolve()
    loaded = yaml.safe_load(source_path.read_text(encoding="utf-8"))
    if not isinstance(loaded, dict):
        raise ConfigError("config.yaml 顶层必须是 mapping")
    resolved = copy.deepcopy(loaded)
    experiment_name = experiment or str(_nested_get(resolved, "project.default_experiment"))
    experiments = _nested_get(resolved, "experiments")
    if not isinstance(experiments, Mapping) or experiment_name not in experiments:
        raise ConfigError(f"未知 experiment: {experiment_name!r}")
    experiment_cfg = experiments[experiment_name]
    if not isinstance(experiment_cfg, Mapping):
        raise ConfigError(f"experiment {experiment_name!r} 必须是 mapping")
    overrides = experiment_cfg.get("overrides", {})
    if not isinstance(overrides, Mapping):
        raise ConfigError(f"experiment {experiment_name!r}.overrides 必须是 mapping")
    illegal = set(overrides) - ALLOWED_EXPERIMENT_OVERRIDE_KEYS
    if illegal:
        raise ConfigError(f"experiment 出现非法覆盖键: {sorted(illegal)}")
    for dotted_path, value in overrides.items():
        _nested_set(resolved, str(dotted_path), value)
    resolved["runtime"]["resolved_experiment"] = experiment_name

    # 主协议冻结值先按 baseline 校验；模型 transfer 只允许 workspace 单变量变化。
    validation_view = copy.deepcopy(resolved)
    if "models.workspace.model" in overrides:
        validation_view["models"]["workspace"]["model"] = "DeepSeek-V4-Flash"
    _validate_locked_protocol(validation_view)

    canonical = json.dumps(
        resolved,
        ensure_ascii=False,
        sort_keys=True,
        separators=(",", ":"),
    )
    config_hash = hashlib.sha256(canonical.encode("utf-8")).hexdigest()
    return ProjectConfig(
        data=_freeze(resolved),
        config_hash=config_hash,
        experiment=experiment_name,
        source_path=source_path,
    )
