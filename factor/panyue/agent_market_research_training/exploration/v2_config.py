"""v2.1.2 单一配置加载、冻结、派生合同与身份校验。"""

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


class V2ConfigError(ValueError):
    """v2 配置缺失、漂移或违反 SPEC 冻结合同。"""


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
            raise V2ConfigError(f"配置缺少 {dotted_path!r}")
        current = current[part]
    return current


def _nested_set(value: dict[str, Any], dotted_path: str, replacement: Any) -> None:
    current = value
    parts = dotted_path.split(".")
    for part in parts[:-1]:
        child = current.get(part)
        if not isinstance(child, dict):
            raise V2ConfigError(f"实验覆盖路径不存在: {dotted_path!r}")
        current = child
    if parts[-1] not in current:
        raise V2ConfigError(f"实验覆盖键不存在: {dotted_path!r}")
    current[parts[-1]] = replacement


def canonical_mapping_hash(value: Mapping[str, Any]) -> str:
    """计算任意配置映射的规范SHA256，不执行当前schema升级。"""

    return hashlib.sha256(_canonical_json(value).encode("utf-8")).hexdigest()


def canonical_mapping_hash_excluding(
    value: Mapping[str, Any],
    dotted_paths: tuple[str, ...],
) -> str:
    """仅为显式兼容审计删除指定键后计算规范SHA256。"""

    payload = _thaw(value)
    if not isinstance(payload, dict):
        raise V2ConfigError("兼容配置顶层必须为对象")
    for dotted_path in dotted_paths:
        current = payload
        parts = dotted_path.split(".")
        for part in parts[:-1]:
            child = current.get(part)
            if not isinstance(child, dict):
                raise V2ConfigError(f"兼容忽略路径不存在: {dotted_path!r}")
            current = child
        if parts[-1] not in current:
            raise V2ConfigError(f"兼容忽略键不存在: {dotted_path!r}")
        del current[parts[-1]]
    return canonical_mapping_hash(payload)


@dataclass(frozen=True)
class V2ProjectConfig:
    """单次 v2 run 的不可变 resolved config。"""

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
            raise V2ConfigError(
                f"config_hash 不一致: expected={self.config_hash}, actual={config_hash}"
            )

    def scoped_hash(self, dotted_paths: tuple[str, ...]) -> str:
        payload = {path: _thaw(self.get(path)) for path in dotted_paths}
        return hashlib.sha256(_canonical_json(payload).encode("utf-8")).hexdigest()

    @property
    def project_root(self) -> Path:
        resolved = self.source_path.resolve()
        try:
            return resolved.parents[3]
        except IndexError as exc:
            raise V2ConfigError("config_v2.yaml 不在标准 factor/<author>/<name> 下") from exc


class V2ConfigBound:
    """所有 v2 可执行类的 config 身份门。"""

    def __init__(self, cfg: V2ProjectConfig) -> None:
        self._config_hash = cfg.config_hash

    @property
    def config_hash(self) -> str:
        return self._config_hash

    def require_config(self, cfg: V2ProjectConfig) -> None:
        cfg.require_hash(self._config_hash)


def _expect(
    data: Mapping[str, Any],
    errors: list[str],
    path: str,
    expected: Any,
) -> None:
    try:
        actual = _nested_get(data, path)
    except V2ConfigError as exc:
        errors.append(str(exc))
        return
    if actual != expected:
        errors.append(f"{path} 必须为 {expected!r}，实际 {actual!r}")


def _positive_int(
    data: Mapping[str, Any],
    errors: list[str],
    path: str,
) -> int:
    try:
        value = _nested_get(data, path)
    except V2ConfigError as exc:
        errors.append(str(exc))
        return 0
    if isinstance(value, bool) or not isinstance(value, int) or value <= 0:
        errors.append(f"{path} 必须为正整数，实际 {value!r}")
        return 0
    return value


def _validate_v2(data: Mapping[str, Any]) -> None:
    errors: list[str] = []
    _expect(data, errors, "schema_version", "agent_semantic_generation_workflow.v2.1.2")
    _expect(data, errors, "project.spec_version", "2.1.2")
    _expect(data, errors, "project.research_only", True)
    _expect(data, errors, "project.timezone", "Asia/Shanghai")
    _expect(data, errors, "safety.fail_closed", True)
    _expect(data, errors, "safety.matrix_adapter_only", True)
    _expect(data, errors, "safety.raw_consumption_allowed", False)
    _expect(data, errors, "safety.hidden_teacher_isolation", True)
    _expect(data, errors, "safety.summary_matrix_read_allowed", False)
    _expect(data, errors, "safety.validation_prompt_update_allowed", False)
    _expect(data, errors, "safety.sealed_inference_prompt_update_allowed", False)
    _expect(
        data,
        errors,
        "data.matrix_contract.index_names",
        ["ann_date", "biz_date", "document_id"],
    )
    _expect(data, errors, "data.matrix_contract.column_axis", "topic_code")
    matrices = _thaw(_nested_get(data, "data.matrices"))
    if tuple(sorted(matrices)) != ("body", "reference", "title"):
        errors.append(f"data.matrices 必须且只能包含 title/body/reference，实际 {sorted(matrices)}")
    if any("summary" in str(value).lower() for value in matrices.values()):
        errors.append("data.matrices 不得引用 summary")

    semantic_layers = _positive_int(data, errors, "workflow.semantic.layer_count")
    semantic_nodes = _positive_int(data, errors, "workflow.semantic.nodes_per_layer")
    generation_layers = _positive_int(data, errors, "workflow.generation.layer_count")
    generation_nodes = _positive_int(data, errors, "workflow.generation.nodes_per_layer")
    alpha_heads = _positive_int(data, errors, "workflow.generation.alpha_head_count")
    beta_heads = _positive_int(data, errors, "workflow.generation.beta_head_count")
    expected_backward = _positive_int(data, errors, "workflow.backward.expected_node_count")
    semantic_total = semantic_layers * semantic_nodes
    generation_total = generation_layers * generation_nodes
    workflow_total = semantic_total + generation_total
    if generation_nodes != alpha_heads or generation_nodes != beta_heads:
        errors.append("生成节点数必须等于 alpha_head_count 与 beta_head_count")
    if expected_backward != workflow_total:
        errors.append(
            "workflow.backward.expected_node_count 必须等于全部workflow节点数 "
            f"{workflow_total}，实际 {expected_backward}"
        )
    _expect(data, errors, "workflow.generation.connectivity", "full")
    _expect(data, errors, "workflow.generation.require_all_semantic_parents", True)
    _expect(data, errors, "workflow.generation.initial_prompt_body_identical", True)
    _expect(data, errors, "workflow.generation.fixed_head_roles_allowed", False)
    _expect(data, errors, "workflow.generation.fixed_topic_membership_allowed", False)
    _expect(data, errors, "workflow.backward.macro_total_loss_visible", False)
    _expect(data, errors, "workflow.backward.validation_mode", "diagnostic_only")
    _expect(data, errors, "workflow.output_contract.format", "json")
    _expect(
        data,
        errors,
        "workflow.output_contract.contract_version",
        "compact_native_json_schema.v1.1",
    )
    _expect(data, errors, "workflow.output_contract.native_schema_enforced", True)
    _expect(
        data,
        errors,
        "workflow.output_contract.semantic_reference_contract",
        {
            "protocol_version": "semantic_document_reference_contract.v1",
            "source_field": "public_input.channels.*.document_id_hash",
            "card_field": "document_hashes",
            "hash_format": "lowercase_sha256",
            "allowed_values_mode": "explicit_sorted_request_set",
            "native_enum_enforced": True,
            "top_level_citations": "runner_derived_sorted_union",
        },
    )
    _expect(data, errors, "harness.config_first_argument_required", True)
    _expect(data, errors, "harness.reject_topology_hardcode", True)
    _expect(data, errors, "harness.tools.local_data.enabled", False)
    _expect(
        data,
        errors,
        "harness.tools.allowed",
        ["mcp__aqh_market_data__search_market_news"],
    )

    schema_paths = _thaw(_nested_get(data, "workflow.output_contract.schema_paths"))
    expected_schemas = {
        str(_nested_get(data, "workflow.output_contract.semantic_schema")),
        str(_nested_get(data, "workflow.output_contract.generation_schema")),
        str(_nested_get(data, "workflow.output_contract.backward_schema")),
    }
    if set(schema_paths) != expected_schemas or any(
        not str(path).endswith(".schema.json") for path in schema_paths.values()
    ):
        errors.append("workflow.output_contract.schema_paths 必须精确覆盖三类原生JSON Schema")

    operators = list(_nested_get(data, "workflow.semantic.operator_basis"))
    if len(operators) != semantic_nodes or len(set(map(str, operators))) != semantic_nodes:
        errors.append("semantic operator_basis 必须与每层节点数等长且唯一")

    train_start = int(_nested_get(data, "data.windows.train.start_year"))
    train_end = int(_nested_get(data, "data.windows.train.end_year"))
    train_months = list(_nested_get(data, "data.windows.train.target_months"))
    nominal = int(_nested_get(data, "data.windows.train.nominal_window_count"))
    derived_nominal = (train_end - train_start + 1) * len(train_months)
    if nominal != derived_nominal:
        errors.append(
            f"train nominal_window_count 应为 {derived_nominal}，实际 {nominal}"
        )
    skipped = list(_nested_get(data, "data.windows.train.skipped_targets"))
    actual = int(_nested_get(data, "data.windows.train.expected_actual_window_count"))
    if actual != nominal - len(skipped):
        errors.append("首Fold实际训练窗口数必须等于名义窗口数减skipped数")
    validation_count = int(
        _nested_get(data, "data.windows.validation.expected_window_count")
    )
    if validation_count != len(
        list(_nested_get(data, "data.windows.validation.target_months"))
    ):
        errors.append("validation expected_window_count 与 target_months 不一致")
    _expect(data, errors, "data.windows.history_months", 6)
    _expect(data, errors, "data.windows.target_horizon_months", 1)
    _expect(data, errors, "data.windows.validation.backward_mode", "diagnostic_only")
    _expect(data, errors, "data.windows.inference.backward_mode", "disabled")

    weights = _thaw(_nested_get(data, "loss.weights"))
    expected_weights = {"semantic_mse": 1.0, "residual": 1.0, "correlation": 1.0}
    if weights != expected_weights:
        errors.append(f"loss.weights 必须三项等权1，实际 {weights!r}")
    _expect(
        data,
        errors,
        "loss.semantic_mse.metric",
        "dimension_scaled_component_mse",
    )
    _expect(data, errors, "loss.semantic_mse.raw_audit_metric", "component_mse")
    _expect(
        data,
        errors,
        "loss.semantic_mse.dimension_scale_source",
        "embedding_output_dimension",
    )
    try:
        mse_scale = int(_nested_get(data, "loss.semantic_mse.dimension_scale"))
        embedding_dimension = int(
            _nested_get(data, "models.embedding.output_dimension")
        )
        if mse_scale != embedding_dimension:
            errors.append(
                "loss.semantic_mse.dimension_scale 必须等于 embedding output_dimension"
            )
    except (TypeError, ValueError, V2ConfigError) as exc:
        errors.append(f"semantic MSE dimension scale 非法: {exc}")
    _expect(data, errors, "loss.macro_total_visible_to_backward", False)
    _expect(data, errors, "training.early_stopping.patience", 3)
    _expect(data, errors, "models.runtime.executor", "codex")
    _expect(data, errors, "models.runtime.ephemeral", True)
    _expect(data, errors, "models.runtime.ignore_user_config", True)
    _expect(data, errors, "models.runtime.ignore_rules", True)
    _expect(data, errors, "models.runtime.sandbox", "read-only")
    _expect(data, errors, "models.runtime.shell_tool_enabled", False)
    _expect(data, errors, "models.runtime.session_persistence", False)
    try:
        disabled_features = set(
            map(str, _nested_get(data, "models.runtime.disabled_features"))
        )
        if "shell_tool" not in disabled_features:
            errors.append("models.runtime.disabled_features 必须包含 shell_tool")
    except (TypeError, V2ConfigError) as exc:
        errors.append(f"models.runtime.disabled_features 非法: {exc}")
    _positive_int(data, errors, "models.runtime.timeout_seconds")
    _positive_int(data, errors, "models.runtime.max_attempts")
    for role, expected_model in (
        ("workspace", "gpt-5.6-luna"),
        ("generation", "gpt-5.6-luna"),
        ("backward", "gpt-5.6-sol"),
    ):
        _expect(data, errors, f"models.{role}.executor", "codex")
        _expect(data, errors, f"models.{role}.model", expected_model)
        _expect(data, errors, f"models.{role}.reasoning_effort", "high")
    _expect(data, errors, "models.embedding.remote_fallback.process_count", 1)
    _expect(
        data,
        errors,
        "models.embedding.remote_fallback.bulk_teacher_runtime",
        "remote_cuda",
    )
    _expect(
        data,
        errors,
        "models.embedding.remote_fallback.dynamic_generated_runtime",
        "local_mps",
    )
    _positive_int(data, errors, "models.embedding.remote_fallback.batch_size")
    _positive_int(data, errors, "models.embedding.remote_fallback.shard_text_count")
    _positive_int(data, errors, "models.embedding.remote_fallback.worker_threads")
    _positive_int(data, errors, "models.embedding.remote_fallback.cross_device_canary_count")
    _positive_int(data, errors, "training.optimizer.max_patch_chars")
    _positive_int(data, errors, "workflow.backward.max_residual_items_per_node")
    _positive_int(data, errors, "workflow.backward.max_peer_summaries_per_node")
    _positive_int(data, errors, "workflow.backward.max_atom_text_chars")

    forward_calls = workflow_total
    per_train = forward_calls + expected_backward
    complete_calls = per_train * nominal + per_train * validation_count
    first_calls = per_train * actual + per_train * validation_count
    _expect(
        data,
        errors,
        "training.call_contract.semantic_forward_per_window",
        semantic_total,
    )
    _expect(
        data,
        errors,
        "training.call_contract.generation_forward_per_window",
        generation_total,
    )
    _expect(
        data,
        errors,
        "training.call_contract.backward_per_train_window",
        expected_backward,
    )
    _expect(
        data,
        errors,
        "training.call_contract.backward_per_validation_window",
        expected_backward,
    )
    _expect(
        data,
        errors,
        "training.call_contract.complete_fold_calls_per_epoch",
        complete_calls,
    )
    _expect(
        data,
        errors,
        "training.call_contract.first_fold_calls_per_epoch",
        first_calls,
    )
    if errors:
        raise V2ConfigError("v2 config 合同失败:\n- " + "\n- ".join(errors))


def _apply_experiment(data: dict[str, Any], experiment: str) -> None:
    experiments = data.get("experiments")
    if not isinstance(experiments, dict) or experiment not in experiments:
        raise V2ConfigError(f"未知实验 {experiment!r}")
    selected = experiments[experiment]
    if not isinstance(selected, dict) or selected.get("enabled") is not True:
        raise V2ConfigError(f"实验 {experiment!r} 未启用")
    overrides = selected.get("overrides")
    if not isinstance(overrides, dict):
        raise V2ConfigError(f"实验 {experiment!r} 缺 overrides mapping")
    for path, replacement in overrides.items():
        _nested_set(data, str(path), replacement)
    data["project"]["default_experiment"] = experiment


def load_v2_config(
    config_path: str | Path,
    *,
    experiment: str | None = None,
) -> V2ProjectConfig:
    """Bootstrap loader；这是唯一在 config 对象存在前运行的入口。"""

    path = Path(config_path).expanduser().resolve()
    if not path.is_file():
        raise V2ConfigError(f"配置文件不存在: {path}")
    raw = yaml.safe_load(path.read_text(encoding="utf-8"))
    if not isinstance(raw, dict):
        raise V2ConfigError("config_v2.yaml 顶层必须是 mapping")
    resolved = copy.deepcopy(raw)
    selected = str(experiment or resolved["project"]["default_experiment"])
    if selected != str(resolved["project"]["default_experiment"]):
        _apply_experiment(resolved, selected)
    _validate_v2(resolved)
    config_hash = hashlib.sha256(_canonical_json(resolved).encode("utf-8")).hexdigest()
    return V2ProjectConfig(
        data=_freeze(resolved),
        config_hash=config_hash,
        experiment=selected,
        source_path=path,
    )


def canonical_config_json(cfg: V2ProjectConfig) -> str:
    cfg.require_hash(cfg.config_hash)
    return _canonical_json(cfg.data)
