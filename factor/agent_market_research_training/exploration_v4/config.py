"""v4 单一配置加载、冻结与身份校验。"""

from __future__ import annotations

import copy
import hashlib
import json
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path
from types import MappingProxyType
from typing import Any

import yaml


class V4ConfigError(ValueError):
    """v4 配置缺失、漂移或违反冻结 SPEC。"""


def _freeze(value: Any) -> Any:
    if isinstance(value, dict):
        return MappingProxyType(
            {str(key): _freeze(child) for key, child in value.items()}
        )
    if isinstance(value, list):
        return tuple(_freeze(child) for child in value)
    return value


def _thaw(value: Any) -> Any:
    if isinstance(value, Mapping):
        return {str(key): _thaw(child) for key, child in value.items()}
    if isinstance(value, tuple):
        return [_thaw(child) for child in value]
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
            raise V4ConfigError(f"配置缺少 {dotted_path!r}")
        current = current[part]
    return current


@dataclass(frozen=True)
class V4ProjectConfig:
    """单次 v4 run 的不可变 resolved config。"""

    data: Mapping[str, Any]
    config_hash: str
    source_path: Path

    def get(self, cfg: V4ProjectConfig, dotted_path: str) -> Any:
        self.require_same(cfg)
        return _nested_get(self.data, dotted_path)

    def to_dict(self, cfg: V4ProjectConfig) -> dict[str, Any]:
        self.require_same(cfg)
        return _thaw(self.data)

    def require_same(self, cfg: V4ProjectConfig) -> None:
        if not isinstance(cfg, V4ProjectConfig):
            raise V4ConfigError("public API 第一参数必须为 V4ProjectConfig")
        if cfg.config_hash != self.config_hash:
            raise V4ConfigError(
                "config_hash 不一致: "
                f"expected={self.config_hash}, actual={cfg.config_hash}"
            )

    def scoped_hash(
        self,
        cfg: V4ProjectConfig,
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
        try:
            return self.source_path.resolve().parents[3]
        except IndexError as exc:
            raise V4ConfigError(
                "config_v4.yaml 不在 factor/<author>/<name>/ 下"
            ) from exc


class V4ConfigBound:
    """所有 v4 可执行类的 config identity 门。"""

    def __init__(self, cfg: V4ProjectConfig) -> None:
        if not isinstance(cfg, V4ProjectConfig):
            raise V4ConfigError("构造器第一参数必须为 V4ProjectConfig")
        self._config_hash = cfg.config_hash

    @property
    def config_hash(self) -> str:
        return self._config_hash

    def require_config(self, cfg: V4ProjectConfig) -> None:
        if not isinstance(cfg, V4ProjectConfig):
            raise V4ConfigError("public API 第一参数必须为 V4ProjectConfig")
        if cfg.config_hash != self._config_hash:
            raise V4ConfigError("config identity 漂移")


def _expect(
    data: Mapping[str, Any],
    errors: list[str],
    path: str,
    expected: Any,
) -> None:
    try:
        actual = _thaw(_nested_get(data, path))
    except V4ConfigError as exc:
        errors.append(str(exc))
        return
    if actual != expected:
        errors.append(f"{path} 必须为 {expected!r}，实际 {actual!r}")


def _validate_v4(data: Mapping[str, Any]) -> None:
    errors: list[str] = []
    _expect(
        data,
        errors,
        "schema_version",
        "agent_market_research_skill_bundle_network.v4.0.0",
    )
    _expect(data, errors, "project.spec_version", "4.1.0")
    _expect(data, errors, "project.research_only", True)
    _expect(data, errors, "project.timezone", "Asia/Shanghai")
    _expect(data, errors, "safety.fail_closed", True)
    _expect(data, errors, "safety.matrix_adapter_only", True)
    _expect(data, errors, "safety.raw_consumption_allowed", False)
    _expect(data, errors, "safety.unknown_is_model_axis", False)
    _expect(data, errors, "safety.unknown_loss_allowed", False)
    _expect(data, errors, "safety.unknown_backward_allowed", False)
    _expect(
        data,
        errors,
        "data.matrix_contract.index_names",
        ["ann_date", "biz_date", "document_id"],
    )
    _expect(data, errors, "data.matrix_contract.column_axis", "topic_code")
    _expect(data, errors, "data.matrix_contract.primary_projection_only", True)
    try:
        disposition = _thaw(
            _nested_get(data, "data.matrix_contract.text_integrity_disposition")
        )
        if not isinstance(disposition, dict):
            errors.append(
                "data.matrix_contract.text_integrity_disposition 必须为 object"
            )
        else:
            path_value = disposition.get("path")
            if (
                not isinstance(path_value, str)
                or not path_value.strip()
                or Path(path_value).is_absolute()
            ):
                errors.append(
                    "text_integrity_disposition.path 必须为项目内相对路径"
                )
            for sha_key in ("content_sha256", "file_sha256"):
                sha_value = disposition.get(sha_key)
                if not (
                    isinstance(sha_value, str)
                    and len(sha_value) == 64
                    and all(ch in "0123456789abcdef" for ch in sha_value)
                ):
                    errors.append(
                        f"text_integrity_disposition.{sha_key} 必须为 64 位 hex"
                    )
    except V4ConfigError as exc:
        errors.append(str(exc))
    try:
        amendment = _thaw(
            _nested_get(
                data,
                "data.matrix_contract.unknown_catalog_content_hash_amendment",
            )
        )
    except V4ConfigError:
        amendment = None
    if amendment is not None:
        if not isinstance(amendment, dict):
            errors.append(
                "data.matrix_contract.unknown_catalog_content_hash_amendment 必须为 object"
            )
        else:
            path_value = amendment.get("path")
            if (
                not isinstance(path_value, str)
                or not path_value.strip()
                or Path(path_value).is_absolute()
            ):
                errors.append(
                    "unknown_catalog_content_hash_amendment.path 必须为项目内相对路径"
                )
            for sha_key in ("content_sha256", "file_sha256"):
                sha_value = amendment.get(sha_key)
                if not (
                    isinstance(sha_value, str)
                    and len(sha_value) == 64
                    and all(ch in "0123456789abcdef" for ch in sha_value)
                ):
                    errors.append(
                        f"unknown_catalog_content_hash_amendment.{sha_key} 必须为 64 位 hex"
                    )
    try:
        policy = str(_nested_get(data, "data.matrix_contract.projection_policy"))
        if policy not in {"birth_snapshot_primary", "final_fit_snapshot_primary"}:
            errors.append(
                "data.matrix_contract.projection_policy 必须为已冻结的静态口径 "
                f"birth_snapshot_primary/final_fit_snapshot_primary，实际 {policy!r}"
            )
    except V4ConfigError as exc:
        errors.append(str(exc))
    _expect(
        data,
        errors,
        "data.topic_registry.clustering_mode",
        "cumulative_expanding_pit_snapshot",
    )
    _expect(
        data,
        errors,
        "data.topic_registry.snapshot_reclusters_all_visible_documents",
        True,
    )
    _expect(
        data,
        errors,
        "data.topic_registry.historical_labels_may_change_between_snapshots",
        True,
    )
    _expect(
        data,
        errors,
        "data.topic_registry.snapshot_mapping_key",
        ["snapshot_year", "document_id"],
    )
    _expect(data, errors, "data.topic_registry.min_cluster_documents", 3)
    _expect(
        data,
        errors,
        "data.topic_registry.min_cluster_documents_scope",
        "cumulative_snapshot",
    )
    _expect(
        data,
        errors,
        "data.topic_registry.classification_scope",
        "all_visible_train_eligible_documents_per_snapshot",
    )
    _expect(
        data,
        errors,
        "data.annual_aggregation.corpus_mode",
        "cumulative_expanding_snapshot",
    )
    _expect(
        data,
        errors,
        "data.annual_aggregation.ordering",
        "snapshot_year_asc_ann_date_asc_document_id_asc",
    )
    _expect(data, errors, "data.topic_registry.frozen_axis_count", 8)
    _expect(
        data,
        errors,
        "data.topic_registry.noise.weekly_work_report_policy",
        "DROP_NOISE_ALL",
    )
    _expect(
        data,
        errors,
        "data.topic_registry.unknown.participates_in_model_axis",
        False,
    )
    _expect(
        data,
        errors,
        "data.topic_registry.unknown.participates_in_loss",
        False,
    )
    _expect(
        data,
        errors,
        "data.topic_registry.unknown.participates_in_backward",
        False,
    )
    _expect(data, errors, "workflow.topology.workflow_nodes", 8)
    _expect(data, errors, "workflow.topology.beta_heads", 4)
    _expect(data, errors, "workflow.topology.alpha_heads", 4)
    _expect(data, errors, "workflow.topology.workflow_to_beta", "full")
    _expect(data, errors, "workflow.topology.workflow_to_alpha", "full")
    _expect(data, errors, "workflow.topology.beta_to_alpha", "paired")
    _expect(data, errors, "workflow.topology.execution", "barrier_parallel")
    _expect(
        data,
        errors,
        "workflow.alpha_initial_bundle_policy",
        "identical_except_node_id_and_beta_binding",
    )
    _expect(data, errors, "models.topic_aggregation.executor", "qodercli")
    _expect(data, errors, "models.topic_aggregation.model", "DeepSeek-V4-Flash")
    _expect(data, errors, "models.topic_aggregation.tools_enabled", False)
    _expect(data, errors, "models.topic_aggregation.session_persistence", False)
    _expect(data, errors, "loss.weights.semantic_mse", 1)
    _expect(data, errors, "loss.weights.reaction", 1)
    _expect(data, errors, "loss.weights.beta_correlation", 1)
    _expect(data, errors, "loss.deterministic_aggregation", True)
    _expect(
        data,
        errors,
        "harness.tools.policy",
        "capability_open_information_closed",
    )
    _expect(data, errors, "harness.tools.hard_call_limit", None)
    _expect(data, errors, "harness.tools.advisory_threshold_start", 30)
    _expect(data, errors, "harness.tools.advisory_expansion", "geometric")
    _expect(data, errors, "harness.tools.continue_while_progress", True)
    _expect(data, errors, "checkpoint.bundle_count", 16)
    _expect(data, errors, "checkpoint.atomic_bundle_gate", "16_of_16")
    _expect(data, errors, "checkpoint.epoch_resume_required", True)
    _expect(data, errors, "checkpoint.annual_warm_start_required", True)
    _expect(data, errors, "cloud.dispatch_mode", "detached")
    _expect(data, errors, "cloud.local_wait_for_completion", False)

    _expect(data, errors, "models.node_runtime.session_persistence", False)
    _expect(data, errors, "models.node_runtime.permission_mode", "dont_ask")
    _expect(data, errors, "models.node_runtime.output_format", "json")
    try:
        from .executors import available_executors

        executor = str(_nested_get(data, "models.node_runtime.executor"))
        if executor not in available_executors():
            errors.append(f"models.node_runtime.executor 未注册: {executor!r}，可选 {available_executors()}")
    except V4ConfigError as exc:
        errors.append(str(exc))
        executor = ""
    for text_path in (
        "models.node_runtime.executable",
        "models.node_runtime.model",
        "models.node_runtime.client_home",
        "models.node_runtime.tool_permission_mode",
        "models.node_runtime.expected_cli_version",
    ):
        try:
            value = _nested_get(data, text_path)
        except V4ConfigError as exc:
            errors.append(str(exc))
            continue
        if not isinstance(value, str) or not value.strip():
            errors.append(f"{text_path} 必须为非空字符串，实际 {value!r}")
    try:
        sandbox_mode = str(_nested_get(data, "models.node_runtime.sandbox_mode"))
        if sandbox_mode not in {"outer_seatbelt_when_available", "workspace_only"}:
            errors.append(f"models.node_runtime.sandbox_mode 非法: {sandbox_mode!r}")
    except V4ConfigError as exc:
        errors.append(str(exc))
    node_model = _thaw(_nested_get(data, "models.node_runtime")).get("model") if executor else None
    for model_role in (
        "workflow",
        "beta",
        "alpha",
        "target_pass",
        "evaluator",
        "optimizer",
    ):
        if executor:
            _expect(data, errors, f"models.{model_role}.executor", executor)
        if node_model is not None:
            _expect(data, errors, f"models.{model_role}.model", node_model)
        try:
            tools = _thaw(_nested_get(data, f"models.{model_role}.tools"))
        except V4ConfigError as exc:
            errors.append(str(exc))
            continue
        if not isinstance(tools, list) or any(not str(item).strip() for item in tools):
            errors.append(f"models.{model_role}.tools 必须为字符串列表（[] 表示禁用工具）")
        elif "default" in tools and len(tools) != 1:
            errors.append(f"models.{model_role}.tools 含 default 时不得再列具体工具")
    # Student Workflow 是唯一需要主动取数的层，工具面不得为空。
    try:
        workflow_tools = _thaw(_nested_get(data, "models.workflow.tools"))
        if isinstance(workflow_tools, list) and not workflow_tools:
            errors.append("models.workflow.tools 不得为空：Student Workflow 必须能调用 TensorTool")
    except V4ConfigError:
        pass

    _expect(data, errors, "training.early_stopping.max_epoch_action", "AWAITING_MAX_EPOCH_ALIGNMENT")
    _expect(
        data,
        errors,
        "training.provider_safety_budget.action",
        "AWAITING_PROVIDER_BUDGET_ALIGNMENT",
    )
    for numeric_path in (
        "training.max_epochs",
        "training.early_stopping.patience",
        "training.provider_safety_budget.max_physical_turns",
        "models.node_runtime.timeout_seconds",
        "models.node_runtime.max_attempts",
        "models.node_runtime.max_model_request_retries",
        "models.node_runtime.max_output_tokens",
    ):
        try:
            value = _nested_get(data, numeric_path)
        except V4ConfigError as exc:
            errors.append(str(exc))
            continue
        if isinstance(value, bool) or not isinstance(value, int) or value <= 0:
            errors.append(f"{numeric_path} 必须为正整数，实际 {value!r}")
    try:
        max_epochs = _nested_get(data, "training.max_epochs")
        patience = _nested_get(data, "training.early_stopping.patience")
        if isinstance(max_epochs, int) and isinstance(patience, int) and patience > max_epochs:
            errors.append("training.early_stopping.patience 不得大于 training.max_epochs")
    except V4ConfigError:
        pass

    try:
        matrices = _thaw(_nested_get(data, "data.source_matrices"))
        if set(matrices) != {"title", "body", "summary", "source_identity"}:
            errors.append("data.source_matrices 必须严格包含 title/body/summary/source_identity")
        if len(set(map(str, matrices.values()))) != len(matrices):
            errors.append("data.source_matrices 名称不得重复")
    except V4ConfigError as exc:
        errors.append(str(exc))

    try:
        output_matrices = _thaw(_nested_get(data, "data.output_matrices"))
        if set(output_matrices) != {"title", "body", "summary"}:
            errors.append("data.output_matrices 必须严格包含 title/body/summary")
        if len(set(map(str, output_matrices.values()))) != 3:
            errors.append("data.output_matrices 名称不得重复")
    except V4ConfigError as exc:
        errors.append(str(exc))

    try:
        workflow_nodes = _thaw(_nested_get(data, "workflow.workflow_nodes"))
        if not isinstance(workflow_nodes, list) or len(workflow_nodes) != 8:
            errors.append("workflow.workflow_nodes 必须恰好 8 项")
        elif len(set(map(str, workflow_nodes))) != 8:
            errors.append("workflow.workflow_nodes 不得重复")
        beta_anchors = _thaw(_nested_get(data, "workflow.beta_method_anchors"))
        if not isinstance(beta_anchors, list) or len(beta_anchors) != 4:
            errors.append("workflow.beta_method_anchors 必须恰好 4 项")
        elif len(set(map(str, beta_anchors))) != 4:
            errors.append("workflow.beta_method_anchors 不得重复")
    except V4ConfigError as exc:
        errors.append(str(exc))

    try:
        axis = _thaw(_nested_get(data, "data.topic_registry.axis"))
        if not isinstance(axis, list) or len(axis) != 8:
            errors.append("Topic axis 必须恰好为 8 项")
        else:
            orders = [item.get("axis_order") for item in axis]
            codes = [str(item.get("topic_code") or "") for item in axis]
            if orders != list(range(1, 9)):
                errors.append("Topic axis_order 必须严格为 1..8")
            if len(set(codes)) != 8 or any(not code for code in codes):
                errors.append("Topic code 必须 8 个非空且唯一")
            if "UNKNOWN" in codes or "DROP_NOISE" in codes:
                errors.append("UNKNOWN/DROP_NOISE 不得进入模型 Topic axis")
    except V4ConfigError as exc:
        errors.append(str(exc))

    try:
        patterns = _thaw(
            _nested_get(
                data,
                "data.topic_registry.noise.weekly_work_title_substrings",
            )
        )
        if not isinstance(patterns, list) or not patterns:
            errors.append("周度工作报告确定性噪音词表不得为空")
    except V4ConfigError as exc:
        errors.append(str(exc))

    try:
        fit_cutoff = str(_nested_get(data, "data.topic_registry.fit_cutoff"))
        train_end = str(_nested_get(data, "data.windows.train_update_end_exclusive"))
        if fit_cutoff != f"{train_end}T00:00:00" and fit_cutoff != train_end:
            errors.append("Topic fit_cutoff 必须等于 train_update_end_exclusive")
    except V4ConfigError as exc:
        errors.append(str(exc))

    if errors:
        raise V4ConfigError("v4 config 合同失败:\n- " + "\n- ".join(errors))


def load_v4_config(path: str | Path) -> V4ProjectConfig:
    """Bootstrap 入口；配置尚不存在，因此本函数是 config-first 的唯一例外。"""

    source_path = Path(path).resolve()
    if not source_path.is_file():
        raise V4ConfigError(f"config 不存在: {source_path}")
    payload = yaml.safe_load(source_path.read_text(encoding="utf-8"))
    if not isinstance(payload, dict):
        raise V4ConfigError("config 顶层必须为 mapping")
    resolved = copy.deepcopy(payload)
    _validate_v4(resolved)
    config_hash = hashlib.sha256(
        _canonical_json(resolved).encode("utf-8")
    ).hexdigest()
    return V4ProjectConfig(
        data=_freeze(resolved),
        config_hash=config_hash,
        source_path=source_path,
    )


__all__ = [
    "V4ConfigBound",
    "V4ConfigError",
    "V4ProjectConfig",
    "load_v4_config",
]
