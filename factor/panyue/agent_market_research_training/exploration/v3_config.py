"""v3 单一配置加载、冻结、派生合同与 run identity 校验。"""

from __future__ import annotations

import copy
import hashlib
import json
import re
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path
from types import MappingProxyType
from typing import Any

import yaml


class V3ConfigError(ValueError):
    """v3 配置缺失、漂移或违反当前冻结 SPEC 合同。"""


def _freeze(value: Any) -> Any:
    if isinstance(value, dict):
        return MappingProxyType(
            {str(key): _freeze(item) for key, item in value.items()}
        )
    if isinstance(value, list):
        return tuple(_freeze(item) for item in value)
    return value


def _thaw(value: Any) -> Any:
    if isinstance(value, Mapping):
        return {str(key): _thaw(item) for key, item in value.items()}
    if isinstance(value, tuple):
        return [_thaw(item) for item in value]
    return value


def _canonical_json(value: Any) -> str:
    return json.dumps(
        _thaw(value),
        ensure_ascii=False,
        sort_keys=True,
        separators=(",", ":"),
    )


def _nested_get(value: Mapping[str, Any], dotted_path: str) -> Any:
    current: Any = value
    for part in dotted_path.split("."):
        if not isinstance(current, Mapping) or part not in current:
            raise V3ConfigError(f"配置缺少 {dotted_path!r}")
        current = current[part]
    return current


def _nested_set(value: dict[str, Any], dotted_path: str, replacement: Any) -> None:
    current = value
    parts = dotted_path.split(".")
    for part in parts[:-1]:
        child = current.get(part)
        if not isinstance(child, dict):
            raise V3ConfigError(f"实验覆盖路径不存在: {dotted_path!r}")
        current = child
    if parts[-1] not in current:
        raise V3ConfigError(f"实验覆盖键不存在: {dotted_path!r}")
    current[parts[-1]] = replacement


def canonical_v3_mapping_hash(
    cfg: V3ProjectConfig | None,
    value: Mapping[str, Any],
) -> str:
    """计算规范 SHA256；cfg=None 仅供 bootstrap loader 内部使用。"""

    if cfg is not None:
        cfg.require_hash(cfg.config_hash)
    return hashlib.sha256(_canonical_json(value).encode("utf-8")).hexdigest()


@dataclass(frozen=True)
class V3ProjectConfig:
    """单次 v3 run 的不可变 resolved config。"""

    data: Mapping[str, Any]
    config_hash: str
    experiment: str
    source_path: Path

    def get(self, cfg: V3ProjectConfig, dotted_path: str) -> Any:
        self.require_same(cfg)
        return _nested_get(self.data, dotted_path)

    def to_dict(self, cfg: V3ProjectConfig) -> dict[str, Any]:
        self.require_same(cfg)
        return _thaw(self.data)

    def require_hash(self, config_hash: str) -> None:
        if str(config_hash) != self.config_hash:
            raise V3ConfigError(
                "config_hash 不一致: "
                f"expected={self.config_hash}, actual={config_hash}"
            )

    def require_same(self, cfg: V3ProjectConfig) -> None:
        if not isinstance(cfg, V3ProjectConfig):
            raise V3ConfigError("public API 第一参数必须为 V3ProjectConfig")
        self.require_hash(cfg.config_hash)

    def scoped_hash(
        self,
        cfg: V3ProjectConfig,
        dotted_paths: tuple[str, ...],
    ) -> str:
        self.require_same(cfg)
        payload = {
            path: _thaw(_nested_get(self.data, path)) for path in dotted_paths
        }
        return hashlib.sha256(
            _canonical_json(payload).encode("utf-8")
        ).hexdigest()

    @property
    def project_root(self) -> Path:
        resolved = self.source_path.resolve()
        try:
            return resolved.parents[3]
        except IndexError as exc:
            raise V3ConfigError(
                "config_v3.yaml 不在标准 factor/<author>/<name> 下"
            ) from exc


class V3ConfigBound:
    """所有 v3 可执行类的 config identity 门。"""

    def __init__(self, cfg: V3ProjectConfig) -> None:
        if not isinstance(cfg, V3ProjectConfig):
            raise V3ConfigError("构造器第一参数必须为 V3ProjectConfig")
        self._config_hash = cfg.config_hash

    @property
    def config_hash(self) -> str:
        return self._config_hash

    def require_config(self, cfg: V3ProjectConfig) -> None:
        cfg.require_hash(self._config_hash)


def _expect(
    data: Mapping[str, Any],
    errors: list[str],
    path: str,
    expected: Any,
) -> None:
    try:
        actual = _nested_get(data, path)
    except V3ConfigError as exc:
        errors.append(str(exc))
        return
    if _thaw(actual) != expected:
        errors.append(f"{path} 必须为 {expected!r}，实际 {_thaw(actual)!r}")


def _positive_int(
    data: Mapping[str, Any],
    errors: list[str],
    path: str,
) -> int:
    try:
        value = _nested_get(data, path)
    except V3ConfigError as exc:
        errors.append(str(exc))
        return 0
    if isinstance(value, bool) or not isinstance(value, int) or value <= 0:
        errors.append(f"{path} 必须为正整数，实际 {value!r}")
        return 0
    return value


def _validate_v3(cfg: V3ProjectConfig | None, data: Mapping[str, Any]) -> None:
    """冻结合同校验；cfg=None 只允许 bootstrap 阶段。"""

    if cfg is not None:
        cfg.require_hash(cfg.config_hash)
    errors: list[str] = []
    _expect(
        data,
        errors,
        "schema_version",
        "agent_market_research_prompt_network.v3.1.0",
    )
    _expect(data, errors, "project.spec_version", "3.1.0")
    _expect(data, errors, "project.research_only", True)
    _expect(data, errors, "project.timezone", "Asia/Shanghai")
    _expect(data, errors, "project.formal_training_requires_human_approval", True)
    _expect(
        data,
        errors,
        "project.pre_training_stop_status",
        "AWAITING_V3_FORMAL_TRAINING_APPROVAL",
    )
    _expect(data, errors, "safety.fail_closed", True)
    _expect(data, errors, "safety.matrix_adapter_only", True)
    _expect(data, errors, "safety.raw_consumption_allowed", False)
    _expect(data, errors, "safety.hidden_teacher_isolation", True)
    _expect(data, errors, "safety.validation_prompt_update_allowed", False)
    _expect(data, errors, "safety.inference_prompt_update_allowed", False)
    _expect(data, errors, "safety.v2_runtime_write_allowed", False)
    _expect(
        data,
        errors,
        "data.matrix_contract.index_names",
        ["ann_date", "biz_date", "document_id"],
    )
    _expect(data, errors, "data.matrix_contract.column_axis", "topic_code")
    try:
        matrices = _thaw(_nested_get(data, "data.matrices"))
        if tuple(sorted(matrices)) != ("body", "reference", "title"):
            errors.append(
                "data.matrices 必须且只能包含 title/body/reference，"
                f"实际 {sorted(matrices)}"
            )
        if any("summary" in str(value).lower() for value in matrices.values()):
            errors.append("data.matrices 不得引用 summary")
    except V3ConfigError as exc:
        errors.append(str(exc))
    _expect(data, errors, "data.teacher.compatible_v2_assets.enabled", True)
    _expect(
        data,
        errors,
        "data.teacher.compatible_v2_assets.protocol_version",
        "v2_data_asset_hash_equivalence.v1",
    )
    _expect(
        data,
        errors,
        "data.teacher.compatible_v2_assets.accepted_source_feature_pack_schema",
        "report_feature_pack.v1",
    )
    _expect(
        data,
        errors,
        "data.teacher.compatible_v2_assets.target_feature_pack_envelope_schema",
        "report_feature_pack.v2",
    )
    _expect(
        data,
        errors,
        "data.teacher.compatible_v2_assets.source_identity_matrix",
        "mac_cn_doc_research_word_pit_text",
    )
    _expect(
        data,
        errors,
        "data.teacher.compatible_v2_assets.v2_teacher_migration_protocol",
        "verified_teacher_feature_pack_envelope_migration.v1",
    )
    _expect(
        data,
        errors,
        "data.teacher.compatible_v2_assets.expected_document_count",
        2594,
    )
    _expect(
        data,
        errors,
        "data.teacher.compatible_v2_assets.expected_eligible_document_count",
        1738,
    )
    _expect(
        data,
        errors,
        "data.teacher.compatible_v2_assets.expected_excluded_document_count",
        856,
    )
    _expect(
        data,
        errors,
        "data.teacher.compatible_v2_assets.mismatch_action",
        "REBUILD_V3_ASSET",
    )
    _expect(
        data,
        errors,
        "data.teacher.atom_projection.excluded_audit_fields",
        [
            "provenance",
            "source_span_index",
            "compression_coverage",
            "source_span_ids",
            "evidence_refs",
            "causal_chain_refs",
            "conflict_refs",
        ],
    )

    workflow_nodes = _positive_int(
        data, errors, "workflow.workflow_layer.nodes_per_layer"
    )
    alpha_nodes = _positive_int(
        data, errors, "workflow.alpha_layer.nodes_per_layer"
    )
    beta_nodes = _positive_int(
        data, errors, "workflow.beta_layer.nodes_per_layer"
    )
    beta_conflicts = _positive_int(
        data, errors, "workflow.beta_layer.conflict_count"
    )
    backward_total = _positive_int(
        data, errors, "workflow.backward.total_node_count"
    )
    if (workflow_nodes, alpha_nodes, beta_nodes, beta_conflicts) != (8, 4, 1, 4):
        errors.append("v3 topology 必须精确为 Workflow8/Alpha4/Beta1/BetaConflict4")
    if backward_total != workflow_nodes + alpha_nodes + beta_nodes:
        errors.append("Backward 总节点数必须等于 8+4+1=13")
    _expect(data, errors, "workflow.rule_fusion.node_count", 13)
    _expect(data, errors, "workflow.rule_fusion.worker_count", 13)
    _expect(
        data,
        errors,
        "workflow.rule_fusion.execution_mode",
        "barrier_parallel",
    )
    _expect(data, errors, "workflow.rule_fusion.max_rules_per_node", 4)
    _expect(
        data,
        errors,
        "workflow.rule_fusion.output_mode",
        "complete_rule_set_replacement",
    )
    _expect(data, errors, "workflow.rule_fusion.source_coverage", "exact_once")
    _expect(data, errors, "workflow.rule_fusion.atomic_across_all_nodes", True)
    _expect(
        data,
        errors,
        "workflow.backward.execution_order",
        ["beta", "alpha", "workflow"],
    )
    _expect(data, errors, "workflow.alpha_layer.connectivity", "full")
    _expect(data, errors, "workflow.alpha_layer.initial_prompt_body_identical", True)
    _expect(
        data,
        errors,
        "workflow.alpha_layer.beta_visible_report_identity",
        "opaque_content_hash",
    )
    _expect(data, errors, "workflow.alpha_layer.beta_visible_alpha_node_id", False)
    _expect(data, errors, "workflow.alpha_layer.opaque_claim_namespace", True)
    _expect(
        data,
        errors,
        "workflow.alpha_layer.public_forbidden_terms",
        [
            "alpha",
            "beta",
            "agent",
            "workflow",
            "prompt",
            "loss",
            "embedding",
            "匿名块",
            "前序节点",
            "节点编号",
            "内部训练",
        ],
    )
    _expect(data, errors, "workflow.alpha_layer.fixed_roles_allowed", False)
    _expect(data, errors, "workflow.beta_layer.fixed_conflict_roles_allowed", False)
    _expect(
        data,
        errors,
        "workflow.beta_layer.public_forbidden_terms",
        [
            "alpha",
            "agent",
            "workflow",
            "prompt",
            "loss",
            "embedding",
            "前序节点",
            "来源节点",
            "报告节点",
            "第一篇报告",
            "第二篇报告",
            "第三篇报告",
            "第四篇报告",
        ],
    )
    _expect(data, errors, "workflow.backward.macro_total_loss_visible", False)
    _expect(data, errors, "workflow.backward.validation_mode", "diagnostic_only")
    _expect(data, errors, "workflow.backward.max_teacher_atoms_per_activation", 48)
    _expect(
        data,
        errors,
        "workflow.backward.teacher_atom_selection",
        "positive_joint_residual_desc_atom_id_asc",
    )
    _expect(data, errors, "workflow.fusion.max_visible_blocks", 48)
    _expect(data, errors, "workflow.fusion.max_block_chars", 1200)
    _expect(
        data,
        errors,
        "workflow.fusion.visible_block_quotas",
        {
            "evidence": 10,
            "causal_chains": 10,
            "conflicts": 6,
            "counter_evidence": 6,
            "uncertainties": 5,
            "conclusions": 10,
            "style_blueprint": 1,
        },
    )
    _expect(
        data,
        errors,
        "workflow.fusion.selection_order",
        [
            "uncovered_source_node_count_desc",
            "source_node_count_desc",
            "source_document_count_desc",
            "information_length_desc",
            "content_hash_asc",
        ],
    )
    try:
        operators = list(_nested_get(data, "workflow.workflow_layer.operator_basis"))
        if len(operators) != 8 or len(set(map(str, operators))) != 8:
            errors.append("workflow operator_basis 必须精确包含 8 个唯一方法论方向")
        if "narrative_literary" not in operators:
            errors.append("第八方法论基必须包含 narrative_literary")
    except V3ConfigError as exc:
        errors.append(str(exc))

    _expect(data, errors, "workflow.output_contract.format", "json")
    _expect(data, errors, "workflow.output_contract.native_schema_enforced", True)
    _expect(
        data,
        errors,
        "workflow.output_contract.native_schema_profile",
        "openai_structured_outputs_subset_2026_08_04",
    )
    _expect(
        data,
        errors,
        "workflow.output_contract.native_schema_removed_keywords",
        ["uniqueItems", "minLength", "maxLength"],
    )
    _expect(
        data,
        errors,
        "workflow.output_contract.deterministic_full_schema_validation",
        True,
    )
    _expect(data, errors, "workflow.output_contract.dynamic_reference_enums", True)
    try:
        paths = _thaw(
            _nested_get(data, "workflow.output_contract.schema_paths")
        )
        expected_schemas = {
            str(_nested_get(data, "workflow.output_contract.workflow_schema")),
            str(_nested_get(data, "workflow.output_contract.alpha_schema")),
            str(_nested_get(data, "workflow.output_contract.beta_schema")),
            str(
                _nested_get(
                    data, "workflow.output_contract.beta_backward_schema"
                )
            ),
            str(
                _nested_get(
                    data, "workflow.output_contract.alpha_backward_schema"
                )
            ),
            str(
                _nested_get(
                    data, "workflow.output_contract.workflow_backward_schema"
                )
            ),
            str(
                _nested_get(
                    data, "workflow.output_contract.rule_fusion_schema"
                )
            ),
        }
        if set(paths) != expected_schemas or any(
            not str(path).endswith(".schema.json") for path in paths.values()
        ):
            errors.append("schema_paths 必须精确覆盖七类 v3.1 原生 JSON Schema")
    except V3ConfigError as exc:
        errors.append(str(exc))

    _expect(data, errors, "harness.config_first_argument_required", True)
    _expect(data, errors, "harness.reject_module_level_config_copies", True)
    _expect(data, errors, "harness.agent_profile.mode", "compact_research_profile")
    _expect(
        data,
        errors,
        "harness.agent_profile.compiler_version",
        "compact_research_profile.v1",
    )
    _expect(data, errors, "harness.agent_profile.max_compiled_chars", 2400)
    try:
        required_clauses = list(
            _nested_get(data, "harness.agent_profile.required_clauses")
        )
        if len(required_clauses) < 8 or len(required_clauses) != len(
            set(map(str, required_clauses))
        ):
            errors.append("compact research profile 必需条款应为至少八个唯一短语")
    except V3ConfigError as exc:
        errors.append(str(exc))
    _expect(data, errors, "harness.sandbox.os_guard", "sandbox-exec")
    _expect(data, errors, "harness.sandbox.project_root_visible", False)
    _expect(data, errors, "harness.sandbox.data_root_visible", False)
    _expect(data, errors, "harness.sandbox.raw_visible", False)
    _expect(data, errors, "harness.sandbox.workflow_shell_enabled", True)
    _expect(data, errors, "harness.sandbox.alpha_shell_enabled", True)
    _expect(data, errors, "harness.sandbox.beta_shell_enabled", True)
    _expect(data, errors, "harness.sandbox.backward_shell_enabled", True)
    _expect(data, errors, "harness.sandbox.rule_fusion_shell_enabled", True)
    _expect(data, errors, "harness.sandbox.command_count_policy", "observe_only")
    _expect(data, errors, "harness.sandbox.hard_command_count_limit", None)
    _expect(data, errors, "harness.sandbox.event_ledger_required", True)
    _expect(data, errors, "harness.sandbox.script_hashes_required", True)
    _expect(data, errors, "harness.tools.guide_filename", "USAGE.md")
    _expect(
        data,
        errors,
        "harness.tools.tool_runtime_filename",
        "research_tools.py",
    )
    _expect(data, errors, "harness.tools.tool_source_visible", True)
    _expect(
        data,
        errors,
        "harness.tools.guide_version",
        "pit_research_tools_usage.v1",
    )
    _expect(
        data,
        errors,
        "harness.tools.policy",
        "capability_open_information_closed",
    )
    _expect(data, errors, "harness.tools.bundled_tools_are_exclusive", False)
    _expect(data, errors, "harness.tools.source_inspection_allowed", True)
    _expect(
        data,
        errors,
        "harness.tools.market_news.max_calls_per_node_window",
        None,
    )

    for role, expected_model in (
        ("workflow", "gpt-5.6-luna"),
        ("alpha", "gpt-5.6-luna"),
        ("beta", "gpt-5.6-luna"),
        ("backward", "gpt-5.6-sol"),
        ("rule_fusion", "gpt-5.6-luna"),
    ):
        _expect(data, errors, f"models.{role}.executor", "codex")
        _expect(data, errors, f"models.{role}.model", expected_model)
        _expect(data, errors, f"models.{role}.reasoning_effort", "high")
        _expect(data, errors, f"models.{role}.shell_tool_enabled", True)
    _expect(data, errors, "models.runtime.executor", "codex")
    _expect(data, errors, "models.runtime.ephemeral", True)
    _expect(data, errors, "models.runtime.ignore_user_config", True)
    _expect(data, errors, "models.runtime.ignore_rules", True)
    _expect(data, errors, "models.runtime.session_persistence", False)
    _expect(data, errors, "models.runtime.feature_policy", "inherit_all_available")
    try:
        non_retryable = list(
            _nested_get(data, "models.runtime.non_retryable_error_markers")
        )
        if not non_retryable or len(non_retryable) != len(set(non_retryable)):
            errors.append(
                "models.runtime.non_retryable_error_markers 必须为非空唯一列表"
            )
    except V3ConfigError as exc:
        errors.append(str(exc))
    _positive_int(data, errors, "models.runtime.timeout_seconds")
    _positive_int(data, errors, "models.runtime.max_attempts")
    _expect(data, errors, "models.embedding.output_dimension", 1024)
    _expect(
        data,
        errors,
        "models.embedding.compatible_v2_cache.expected_backend",
        "aliyuncs_rtx5000",
    )
    _expect(
        data,
        errors,
        "models.embedding.compatible_v2_cache.expected_input_count",
        200778,
    )

    _expect(data, errors, "data.windows.history_months", 6)
    _expect(data, errors, "data.windows.target_horizon_months", 1)
    try:
        train_start = int(_nested_get(data, "data.windows.train.start_year"))
        train_end = int(_nested_get(data, "data.windows.train.end_year"))
        train_months = list(
            _nested_get(data, "data.windows.train.target_months")
        )
        nominal = int(
            _nested_get(data, "data.windows.train.nominal_window_count")
        )
        skipped = list(
            _nested_get(data, "data.windows.train.skipped_targets")
        )
        actual = int(
            _nested_get(data, "data.windows.train.expected_actual_window_count")
        )
        if nominal != (train_end - train_start + 1) * len(train_months):
            errors.append("train nominal_window_count 与年份/月数不闭合")
        if actual != nominal - len(skipped):
            errors.append("train actual_window_count 与 skipped 数不闭合")
        validation_count = int(
            _nested_get(data, "data.windows.validation.expected_window_count")
        )
        if validation_count != len(
            list(_nested_get(data, "data.windows.validation.target_months"))
        ):
            errors.append("validation expected_window_count 不闭合")
    except (TypeError, ValueError, V3ConfigError) as exc:
        errors.append(f"window 合同非法: {exc}")
        nominal = actual = validation_count = 0

    _expect(
        data,
        errors,
        "loss.macro_weights",
        {"alpha": 1.0, "reaction_residual": 1.0, "diversity": 1.0},
    )
    _expect(
        data,
        errors,
        "loss.alpha_precision.representation_count",
        4,
    )
    _expect(
        data,
        errors,
        "loss.alpha_precision.representation_combiner",
        "arithmetic_mean_equal_weight",
    )
    _expect(data, errors, "loss.reaction.nonnegative", True)
    _expect(data, errors, "loss.reaction.sum_to_one", True)
    _expect(data, errors, "loss.reaction.llm_computation_allowed", False)
    _expect(
        data,
        errors,
        "loss.reaction.fully_uncovered_rule",
        "max_head_cosine_le_zero",
    )
    _expect(data, errors, "loss.diversity.residualize_common_theme", True)
    _expect(
        data,
        errors,
        "loss.diversity.zero_common_theme_action",
        "zero_projection_and_audit",
    )
    _expect(
        data,
        errors,
        "loss.diversity.beta_collapse",
        "one_minus_normalized_responsibility_entropy",
    )
    _expect(data, errors, "loss.macro_total_visible_to_backward", False)
    _expect(data, errors, "loss.component_tradeoff_weights_trainable", False)
    _expect(
        data,
        errors,
        "representations.embedding_aggregation",
        {
            "chunker": "deterministic_paragraph_sentence_pack.v1",
            "max_non_whitespace_chars_per_chunk": 6000,
            "overlap_chars": 0,
            "aggregate": "non_whitespace_character_weighted_normalized_mean",
            "tail_truncation_allowed": False,
        },
    )
    _expect(
        data,
        errors,
        "representations.style.parser",
        {
            "character_count": "unicode_non_whitespace",
            "paragraph_split": "nonempty_lines",
            "sentence_split": "chinese_english_terminal_characters",
            "heading_parser": "markdown_and_chinese_numbered",
            "numeric_parser": "signed_decimal_percent_with_optional_unit.v1",
            "enumeration_parser": "markdown_chinese_arabic.v1",
            "quotation_parser": "chinese_english_quote_pairs.v1",
        },
    )
    try:
        lexicons = _thaw(_nested_get(data, "representations.style.lexicons"))
        expected_lexicons = {
            "evidence",
            "causal",
            "transition",
            "uncertainty",
            "certainty",
            "condition",
            "conclusion",
        }
        if set(lexicons) != expected_lexicons or any(
            not values or len(values) != len(set(map(str, values)))
            for values in lexicons.values()
        ):
            errors.append("StyleVector lexicons 必须七类非空且类内唯一")
    except (TypeError, V3ConfigError) as exc:
        errors.append(f"StyleVector lexicon 配置非法: {exc}")
    try:
        style_features = list(_nested_get(data, "representations.style.features"))
        if len(style_features) != 16:
            errors.append("StyleVector 必须精确为 16 维")
        names = [str(item["name"]) for item in style_features]
        if len(set(names)) != 16:
            errors.append("StyleVector feature name 必须唯一")
    except (KeyError, TypeError, V3ConfigError) as exc:
        errors.append(f"StyleVector 配置非法: {exc}")

    _expect(data, errors, "prompt_gate.min_support_atoms", 2)
    _expect(data, errors, "prompt_gate.min_support_documents", 2)
    _expect(
        data,
        errors,
        "prompt_gate.single_topic_action",
        "DEFER_CROSS_TOPIC_EVIDENCE",
    )
    _expect(
        data,
        errors,
        "prompt_gate.rejected_patch_action",
        "reject_entire_window_step",
    )
    _expect(
        data,
        errors,
        "prompt_gate.teacher_sequence_metric",
        "normalized_sequence_matcher_and_exact_char_ngram",
    )
    _expect(
        data,
        errors,
        "prompt_gate.semantic_redundancy_scope",
        "existing_same_layer_and_current_candidates",
    )
    _expect(
        data,
        errors,
        "prompt_gate.semantic_redundancy_action",
        "pass_to_rule_fusion",
    )
    _expect(
        data,
        errors,
        "prompt_gate.post_fusion.require_exact_once_source_coverage",
        True,
    )
    _expect(data, errors, "prompt_gate.post_fusion.max_rules_per_node", 4)
    _expect(
        data,
        errors,
        "prompt_gate.support_atom_rule",
        "positive_joint_residual_only",
    )
    _expect(data, errors, "training.early_stopping.patience", 3)
    _expect(data, errors, "migration.v3_0_read_only.enabled", True)
    _expect(data, errors, "migration.v3_0_read_only.source_read_only", True)
    _expect(
        data,
        errors,
        "migration.v3_0_read_only.migrate_training_cursor",
        False,
    )
    _expect(
        data,
        errors,
        "migration.v3_0_read_only.migrate_prompt_state",
        False,
    )
    _expect(
        data,
        errors,
        "migration.v3_0_read_only.migrate_call_cache",
        False,
    )
    for path in (
        "migration.v3_0_read_only.expected_identity",
        "migration.v3_0_read_only.expected_config_hash",
        "migration.v3_0_read_only.expected_source_tree_hash",
        "migration.v3_0_read_only.expected_run_manifest_file_hash",
        "migration.v3_0_read_only.expected_training_resume_file_hash",
    ):
        try:
            if re.fullmatch(r"[0-9a-f]{64}", str(_nested_get(data, path))) is None:
                errors.append(f"{path} 必须为小写 SHA256")
        except V3ConfigError as exc:
            errors.append(str(exc))
    _expect(data, errors, "migration.v2_candidate_rules.enabled", True)
    _expect(
        data,
        errors,
        "migration.v2_candidate_rules.protocol_version",
        "v2_rules_to_v3_luna_fused_initial_rule_sets.v2",
    )
    _expect(data, errors, "migration.v2_candidate_rules.source_read_only", True)
    _expect(
        data,
        errors,
        "migration.v2_candidate_rules.migrate_training_cursor",
        False,
    )
    _expect(
        data,
        errors,
        "migration.v2_candidate_rules.migrate_prompt_state_directly",
        False,
    )
    _expect(
        data,
        errors,
        "migration.v2_candidate_rules.migrate_call_cache",
        False,
    )
    _expect(
        data,
        errors,
        "migration.v2_candidate_rules.generation_target_policy",
        "broadcast_identical_to_all_alpha",
    )
    _expect(
        data,
        errors,
        "migration.v2_candidate_rules.beta_source_policy",
        "no_direct_v2_generation_rule",
    )
    _expect(
        data,
        errors,
        "migration.v2_candidate_rules.expected_source_prompt_node_count",
        12,
    )
    _expect(
        data,
        errors,
        "migration.v2_candidate_rules.expected_active_rule_count",
        91,
    )
    _expect(
        data,
        errors,
        "migration.v2_candidate_rules.expected_attempted_patch_count",
        96,
    )
    _expect(
        data,
        errors,
        "runtime.concurrency.barrier_start_timeout_seconds",
        60,
    )

    forward = workflow_nodes + alpha_nodes + beta_nodes
    rule_fusion_total = int(
        _nested_get(data, "workflow.rule_fusion.node_count")
    )
    per_train = forward + backward_total + rule_fusion_total
    complete_calls = per_train * (nominal + validation_count)
    first_calls = per_train * (actual + validation_count)
    inference_calls = forward * int(
        _nested_get(data, "data.windows.inference.expected_window_count")
    )
    for path, expected in (
        ("training.call_contract.workflow_forward_per_window", workflow_nodes),
        ("training.call_contract.alpha_forward_per_window", alpha_nodes),
        ("training.call_contract.beta_forward_per_window", beta_nodes),
        ("training.call_contract.forward_per_window", forward),
        ("training.call_contract.backward_per_train_window", backward_total),
        ("training.call_contract.backward_per_validation_window", backward_total),
        ("training.call_contract.rule_fusion_per_train_window", rule_fusion_total),
        (
            "training.call_contract.rule_fusion_per_validation_window",
            rule_fusion_total,
        ),
        ("training.call_contract.rule_fusion_per_inference_window", 0),
        ("training.call_contract.train_window_total", per_train),
        ("training.call_contract.validation_window_total", per_train),
        ("training.call_contract.inference_window_total", forward),
        ("training.call_contract.complete_fold_calls_per_epoch", complete_calls),
        ("training.call_contract.first_fold_calls_per_epoch", first_calls),
        ("training.call_contract.inference_year_calls", inference_calls),
    ):
        _expect(data, errors, path, expected)

    _expect(data, errors, "runtime.formal_training_approval.required", True)
    _expect(data, errors, "preflight.schema_version", "v3_preflight_bundle.v1")
    _expect(
        data,
        errors,
        "preflight.data_readiness_filename",
        "data_readiness.v3.json",
    )
    _expect(
        data,
        errors,
        "preflight.embedding_compatibility_filename",
        "embedding_compatibility.v3.json",
    )
    _expect(
        data,
        errors,
        "preflight.status_filename",
        "preflight_status.v3.json",
    )
    _expect(data, errors, "canary.schema_version", "v3_1_real_codex_canary.v2")
    _expect(data, errors, "canary.output_filename", "codex_canary.v3.json")
    _expect(data, errors, "canary.use_fixture_inputs", True)
    _expect(data, errors, "canary.backward_diagnostic_only", True)
    _expect(data, errors, "canary.expected_logical_call_count", 39)
    _expect(data, errors, "canary.prompt_checkpoint_write_allowed", False)
    _expect(data, errors, "alignment.schema_version", "v3_1_spec_alignment.v2")
    _expect(
        data,
        errors,
        "alignment.report_path",
        "factor/panyue/agent_market_research_training/ALIGN_REPORT_v3.1.0.md",
    )
    _expect(
        data,
        errors,
        "alignment.required_stop_status",
        "AWAITING_V3_FORMAL_TRAINING_APPROVAL",
    )
    _expect(data, errors, "alignment.formal_training_started", False)
    _expect(
        data,
        errors,
        "acceptance.output_filename",
        "fixture_acceptance.v3.json",
    )
    _expect(data, errors, "acceptance.real_sandbox_canary_required", True)
    try:
        required_checks = list(_nested_get(data, "acceptance.required_checks"))
        if len(required_checks) != 28 or len(set(map(str, required_checks))) != 28:
            errors.append("acceptance.required_checks 必须精确为 28 个唯一门")
    except V3ConfigError as exc:
        errors.append(str(exc))

    if errors:
        raise V3ConfigError("v3 config 合同失败:\n- " + "\n- ".join(errors))


def _apply_experiment(
    cfg: V3ProjectConfig | None,
    data: dict[str, Any],
    experiment: str,
) -> None:
    if cfg is not None:
        cfg.require_hash(cfg.config_hash)
    experiments = data.get("experiments")
    if not isinstance(experiments, dict) or experiment not in experiments:
        raise V3ConfigError(f"未知实验 {experiment!r}")
    selected = experiments[experiment]
    if not isinstance(selected, dict) or selected.get("enabled") is not True:
        raise V3ConfigError(f"实验 {experiment!r} 未启用")
    overrides = selected.get("overrides")
    if not isinstance(overrides, dict):
        raise V3ConfigError(f"实验 {experiment!r} 缺 overrides mapping")
    for path, replacement in overrides.items():
        _nested_set(data, str(path), replacement)
    data["project"]["default_experiment"] = experiment


def load_v3_config(
    cfg: V3ProjectConfig | None,
    config_path: str | Path,
    *,
    experiment: str | None = None,
) -> V3ProjectConfig:
    """唯一 bootstrap 入口；首个 cfg 必须显式传 None。"""

    if cfg is not None:
        raise V3ConfigError("bootstrap load_v3_config 的 cfg 必须为 None")
    path = Path(config_path).expanduser().resolve()
    if not path.is_file():
        raise V3ConfigError(f"配置文件不存在: {path}")
    raw = yaml.safe_load(path.read_text(encoding="utf-8"))
    if not isinstance(raw, dict):
        raise V3ConfigError("config_v3.yaml 顶层必须是 mapping")
    resolved = copy.deepcopy(raw)
    selected = str(experiment or resolved["project"]["default_experiment"])
    if selected != str(resolved["project"]["default_experiment"]):
        _apply_experiment(None, resolved, selected)
    _validate_v3(None, resolved)
    config_hash = canonical_v3_mapping_hash(None, resolved)
    return V3ProjectConfig(
        data=_freeze(resolved),
        config_hash=config_hash,
        experiment=selected,
        source_path=path,
    )


def canonical_v3_config_json(
    cfg: V3ProjectConfig,
) -> str:
    cfg.require_hash(cfg.config_hash)
    return _canonical_json(cfg.data)


def validate_v3_config(cfg: V3ProjectConfig) -> None:
    cfg.require_hash(cfg.config_hash)
    _validate_v3(cfg, cfg.data)
