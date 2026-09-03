"""v1.5 初始化可训练性 G0：证明通用 2×8 与稠密 4×8 投影非退化。"""

from __future__ import annotations

import json
from collections.abc import Mapping, Sequence
from dataclasses import asdict, dataclass
from hashlib import sha256
from typing import Any

import numpy as np

from .config import ConfigBound, ProjectConfig
from .context_network import ContextNetworkError, dense_beta_project
from .initializer import ContextNetworkState
from .loss import LossError, beta_behavior_centers


class SpecializationError(RuntimeError):
    """初始化行为 probe 的形状、数值或 G0 合同非法。"""


@dataclass(frozen=True)
class DistanceGate:
    """between-vs-within 统计；Layer2 只保留为训练前诊断。"""

    between_mean: float
    between_ci_lower: float
    between_ci_upper: float
    within_mean: float
    within_ci_lower: float
    within_ci_upper: float
    passed: bool


@dataclass(frozen=True)
class HeadNonCollapseGate:
    comparison_count: int
    mean_cosine_distance: float
    min_cosine_distance: float
    threshold: float
    passed: bool


@dataclass(frozen=True)
class NodeLivenessGate:
    node_id: str
    nonempty_repeats_by_probe: tuple[int, ...]
    required_per_probe: int
    passed: bool


@dataclass(frozen=True)
class NodeAblationGate:
    head_id: str
    node_id: str
    comparison_count: int
    mean_marginal_cosine_distance: float
    min_marginal_cosine_distance: float
    threshold: float
    passed: bool


@dataclass(frozen=True)
class PromptPatchTrainabilityGate:
    verified_node_ids: tuple[str, ...]
    passed: bool


@dataclass(frozen=True)
class SpecializationReport:
    schema_version: str
    config_hash: str
    probe_ids: tuple[str, ...]
    repeats: int
    layer_1_distance_gate: DistanceGate
    layer_2_head_distance_diagnostic: DistanceGate
    head_noncollapse_gate: HeadNonCollapseGate
    node_liveness_gates: tuple[NodeLivenessGate, ...]
    node_ablation_gates: tuple[NodeAblationGate, ...]
    prompt_patch_trainability_gate: PromptPatchTrainabilityGate
    deterministic_quality_contract_passed: bool
    prompt_embedding_diagnostic: Mapping[str, float]
    beta_behavior_centers: tuple[tuple[float, ...], ...]
    teacher_target_coverage_evaluated: bool
    passed: bool
    report_hash: str

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


def _canonical_json(value: Any) -> str:
    return json.dumps(
        value,
        ensure_ascii=False,
        sort_keys=True,
        separators=(",", ":"),
    )


def _normalize(values: np.ndarray, *, name: str) -> np.ndarray:
    if not np.isfinite(values).all():
        raise SpecializationError(f"{name} 含非有限值")
    norms = np.linalg.norm(values, axis=-1, keepdims=True)
    if np.any(norms <= 1e-12):
        raise SpecializationError(f"{name} 含零向量")
    return values / norms


def _distance_samples(values: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """输入 probe×repeat×unit×dim，返回 between 与 within cosine distance。"""

    normalized = _normalize(values, name="behavior embeddings")
    probes, repeats, units, _ = normalized.shape
    between: list[float] = []
    within: list[float] = []
    for probe in range(probes):
        for repeat in range(repeats):
            for left in range(units):
                for right in range(left + 1, units):
                    between.append(
                        1.0
                        - float(
                            normalized[probe, repeat, left]
                            @ normalized[probe, repeat, right]
                        )
                    )
        for unit in range(units):
            for left in range(repeats):
                for right in range(left + 1, repeats):
                    within.append(
                        1.0
                        - float(
                            normalized[probe, left, unit]
                            @ normalized[probe, right, unit]
                        )
                    )
    if not between or not within:
        raise SpecializationError("probe/repeat/unit 数不足以估计 between/within")
    return np.asarray(between), np.asarray(within)


def _bootstrap_mean_ci(
    values: np.ndarray,
    *,
    seed: int,
    confidence: float,
    resamples: int,
) -> tuple[float, float, float]:
    if values.ndim != 1 or values.size == 0:
        raise SpecializationError("bootstrap 输入必须是非空一维数组")
    rng = np.random.default_rng(seed)
    indices = rng.integers(
        0,
        values.size,
        size=(int(resamples), values.size),
    )
    means = values[indices].mean(axis=1)
    tail = (1.0 - float(confidence)) / 2.0
    return (
        float(values.mean()),
        float(np.quantile(means, tail)),
        float(np.quantile(means, 1.0 - tail)),
    )


def _distance_gate(
    values: np.ndarray,
    *,
    seed: int,
    confidence: float,
    resamples: int,
) -> DistanceGate:
    between, within = _distance_samples(values)
    between_mean, between_lower, between_upper = _bootstrap_mean_ci(
        between,
        seed=seed,
        confidence=confidence,
        resamples=resamples,
    )
    within_mean, within_lower, within_upper = _bootstrap_mean_ci(
        within,
        seed=seed ^ 0x9E3779B97F4A7C15,
        confidence=confidence,
        resamples=resamples,
    )
    return DistanceGate(
        between_mean=between_mean,
        between_ci_lower=between_lower,
        between_ci_upper=between_upper,
        within_mean=within_mean,
        within_ci_lower=within_lower,
        within_ci_upper=within_upper,
        passed=between_lower > within_upper,
    )


def _head_noncollapse_gate(
    values: np.ndarray,
    *,
    threshold: float,
) -> HeadNonCollapseGate:
    normalized = _normalize(values, name="head behavior embeddings")
    distances: list[float] = []
    for probe in range(normalized.shape[0]):
        for repeat in range(normalized.shape[1]):
            for left in range(normalized.shape[2]):
                for right in range(left + 1, normalized.shape[2]):
                    distances.append(
                        1.0
                        - float(
                            normalized[probe, repeat, left]
                            @ normalized[probe, repeat, right]
                        )
                    )
    if not distances:
        raise SpecializationError("四头非坍缩门没有可比较向量")
    values_array = np.asarray(distances, dtype=np.float64)
    return HeadNonCollapseGate(
        comparison_count=int(values_array.size),
        mean_cosine_distance=float(values_array.mean()),
        min_cosine_distance=float(values_array.min()),
        threshold=float(threshold),
        passed=bool(np.all(values_array > threshold)),
    )


def _node_liveness_gates(
    values: np.ndarray,
    *,
    node_ids: Sequence[str],
    required_per_probe: int,
) -> tuple[NodeLivenessGate, ...]:
    if values.ndim != 3 or values.shape[2] != len(node_ids):
        raise SpecializationError("node_liveness 必须为 probe×repeat×16")
    if values.dtype != np.bool_:
        values = values.astype(bool)
    result: list[NodeLivenessGate] = []
    for node_index, node_id in enumerate(node_ids):
        counts = tuple(
            int(value)
            for value in values[:, :, node_index].sum(axis=1).tolist()
        )
        result.append(
            NodeLivenessGate(
                node_id=str(node_id),
                nonempty_repeats_by_probe=counts,
                required_per_probe=int(required_per_probe),
                passed=all(value >= required_per_probe for value in counts),
            )
        )
    return tuple(result)


def _node_ablation_gates(
    *,
    cfg: ProjectConfig,
    state: ContextNetworkState,
    heads: np.ndarray,
    nodes: np.ndarray,
    node_ids: Sequence[str],
    threshold: float,
) -> tuple[NodeAblationGate, ...]:
    normalized_heads = _normalize(heads, name="head behavior embeddings")
    normalized_nodes = _normalize(nodes, name="Layer2 node behavior embeddings")
    expected_node_ids = tuple(node.node_id for node in state.layer_2)
    if tuple(map(str, node_ids)) != expected_node_ids:
        raise SpecializationError("Layer2 节点身份或顺序漂移")
    if normalized_heads.shape[:3] != (
        normalized_nodes.shape[0],
        normalized_nodes.shape[1],
        int(cfg.get("network.beta_head_count")),
    ):
        raise SpecializationError("dense head 与 Layer2 probe shape 不一致")
    result: list[NodeAblationGate] = []
    marginals: dict[str, list[float]] = {
        node_id: [] for node_id in expected_node_ids
    }
    try:
        for probe in range(normalized_nodes.shape[0]):
            for repeat in range(normalized_nodes.shape[1]):
                full, _ = dense_beta_project(
                    cfg,
                    state,
                    normalized_nodes[probe, repeat],
                )
                if not np.allclose(
                    full,
                    normalized_heads[probe, repeat],
                    rtol=1e-7,
                    atol=1e-9,
                ):
                    raise SpecializationError(
                        "G0 head embeddings 不是冻结 beta 对八节点的稠密投影"
                    )
                for node_index, node_id in enumerate(expected_node_ids):
                    active = tuple(
                        index
                        for index in range(len(expected_node_ids))
                        if index != node_index
                    )
                    ablated, _ = dense_beta_project(
                        cfg,
                        state,
                        normalized_nodes[probe, repeat],
                        active_node_indices=active,
                    )
                    head_distances = 1.0 - np.sum(full * ablated, axis=1)
                    marginals[node_id].append(float(head_distances.max()))
    except ContextNetworkError as exc:
        raise SpecializationError(str(exc)) from exc
    for node_id in expected_node_ids:
        flat = np.asarray(marginals[node_id], dtype=np.float64)
        result.append(
            NodeAblationGate(
                head_id="DENSE_ALL_HEADS",
                node_id=node_id,
                comparison_count=int(flat.size),
                mean_marginal_cosine_distance=float(flat.mean()),
                min_marginal_cosine_distance=float(flat.min()),
                threshold=float(threshold),
                passed=bool(np.all(flat > threshold)),
            )
        )
    return tuple(result)


def verify_prompt_patch_trainability(
    state: ContextNetworkState,
) -> PromptPatchTrainabilityGate:
    """逐节点做不落盘测试 patch；只允许目标 Prompt 与 context hash 变化。"""

    verified: list[str] = []
    original_hashes = state.prompt_hashes
    test_rule = "支持不足时显式保留不确定性边界，并给出可证伪条件。"
    for node in state.nodes:
        replacement = node.with_rule(test_rule)
        candidate = state.replace_node(replacement)
        changed = {
            node_id
            for node_id, prompt_hash in candidate.prompt_hashes.items()
            if prompt_hash != original_hashes[node_id]
        }
        if changed != {node.node_id} or candidate.context_hash == state.context_hash:
            return PromptPatchTrainabilityGate(
                verified_node_ids=tuple(verified),
                passed=False,
            )
        if (
            replacement.layer_id != node.layer_id
            or replacement.node_id != node.node_id
            or replacement.node_seed != node.node_seed
            or replacement.immutable_contract != node.immutable_contract
            or replacement.prototype_context != node.prototype_context
            or replacement.prototype_document_ids != node.prototype_document_ids
            or replacement.cluster_size != node.cluster_size
            or replacement.operator_id != node.operator_id
            or replacement.allowed_output_fields != node.allowed_output_fields
            or replacement.prompt_template_version != node.prompt_template_version
            or replacement.output_item_limits != node.output_item_limits
            or replacement.learned_rules != (*node.learned_rules, test_rule)
            or candidate.layer_2_head_membership
            != state.layer_2_head_membership
            or candidate.dataset_hash != state.dataset_hash
            or candidate.topic_registry_version != state.topic_registry_version
            or candidate.embedding_model != state.embedding_model
            or candidate.master_seed != state.master_seed
            or candidate.initializer_version != state.initializer_version
            or candidate.beta_prototypes != state.beta_prototypes
            or candidate.beta_behavior_centers != state.beta_behavior_centers
        ):
            return PromptPatchTrainabilityGate(
                verified_node_ids=tuple(verified),
                passed=False,
            )
        verified.append(node.node_id)
    return PromptPatchTrainabilityGate(
        verified_node_ids=tuple(verified),
        passed=len(verified) == len(state.nodes) == 16,
    )


class BehaviorSpecializationGate(ConfigBound):
    """G0 只证明 workflow 非退化且 Prompt backward 可作用。"""

    def __init__(self, cfg: ProjectConfig) -> None:
        super().__init__(cfg)

    def evaluate(
        self,
        cfg: ProjectConfig,
        *,
        state: ContextNetworkState,
        probe_ids: Sequence[str],
        layer_1_embeddings: Sequence[Sequence[Sequence[Sequence[float]]]],
        alpha_head_embeddings: Sequence[Sequence[Sequence[Sequence[float]]]],
        layer_2_node_embeddings: Sequence[
            Sequence[Sequence[Sequence[float]]]
        ],
        node_liveness: Sequence[Sequence[Sequence[bool]]],
        deterministic_quality_contract_passed: bool,
        master_seed: int,
        prompt_embeddings: Sequence[Sequence[float]] | None = None,
    ) -> SpecializationReport:
        self.require_config(cfg)
        if state.config_hash != cfg.config_hash:
            raise SpecializationError("Context state config_hash 不一致")
        forbidden_terms = tuple(
            str(term)
            for term in cfg.get(
                "initializer.universal_operator_basis.forbidden_prompt_terms"
            )
        )
        for left, right in zip(state.layer_1, state.layer_2, strict=True):
            if (
                left.operator_id != right.operator_id
                or left.prototype_context != right.prototype_context
                or left.allowed_output_fields != right.allowed_output_fields
            ):
                raise SpecializationError("两层对应通用算子核心不一致")
        for node in state.nodes:
            semantic_weight = "\n".join(
                (node.prototype_context, *node.learned_rules)
            )
            hits = tuple(term for term in forbidden_terms if term in semantic_weight)
            if hits:
                raise SpecializationError(
                    f"{node.node_id} Prompt 权重含域内禁词: {hits}"
                )
        probe_ids_tuple = tuple(map(str, probe_ids))
        if len(set(probe_ids_tuple)) != len(probe_ids_tuple) or not probe_ids_tuple:
            raise SpecializationError("probe_ids 必须非空且唯一")
        l1 = np.asarray(layer_1_embeddings, dtype=np.float64)
        heads = np.asarray(alpha_head_embeddings, dtype=np.float64)
        l2_nodes = np.asarray(layer_2_node_embeddings, dtype=np.float64)
        liveness = np.asarray(node_liveness, dtype=bool)
        repeats = int(cfg.get("initializer.specialization_probe.repeats"))
        expected_l1 = (
            len(probe_ids_tuple),
            repeats,
            int(cfg.get("network.nodes_per_layer")),
        )
        expected_heads = (
            len(probe_ids_tuple),
            repeats,
            int(cfg.get("network.beta_head_count")),
        )
        expected_l2 = (
            len(probe_ids_tuple),
            repeats,
            int(cfg.get("network.nodes_per_layer")),
        )
        if l1.ndim != 4 or l1.shape[:3] != expected_l1:
            raise SpecializationError(
                f"Layer1 probe shape 必须为 {expected_l1}×dimension"
            )
        if heads.ndim != 4 or heads.shape[:3] != expected_heads:
            raise SpecializationError(
                f"head probe shape 必须为 {expected_heads}×dimension"
            )
        if l2_nodes.ndim != 4 or l2_nodes.shape[:3] != expected_l2:
            raise SpecializationError(
                f"Layer2 node probe shape 必须为 {expected_l2}×dimension"
            )
        if liveness.shape != (
            len(probe_ids_tuple),
            repeats,
            len(state.nodes),
        ):
            raise SpecializationError("node_liveness shape 必须为 probe×repeat×16")
        if len({l1.shape[-1], heads.shape[-1], l2_nodes.shape[-1]}) != 1:
            raise SpecializationError("Layer1/head/Layer2 node embedding 维度不一致")

        confidence = float(
            cfg.get("initializer.specialization_probe.confidence_level")
        )
        resamples = int(
            cfg.get("training.checkpoint_acceptance.bootstrap_resamples")
        )
        l1_gate = _distance_gate(
            l1,
            seed=int(master_seed),
            confidence=confidence,
            resamples=resamples,
        )
        head_distance_diagnostic = _distance_gate(
            heads,
            seed=int(master_seed) ^ 0xD1B54A32D192ED03,
            confidence=confidence,
            resamples=resamples,
        )
        head_noncollapse = _head_noncollapse_gate(
            heads,
            threshold=float(
                cfg.get(
                    "initializer.specialization_probe.head_noncollapse_min_cosine_distance"
                )
            ),
        )
        node_ids = tuple(node.node_id for node in state.nodes)
        liveness_gates = _node_liveness_gates(
            liveness,
            node_ids=node_ids,
            required_per_probe=int(
                cfg.get(
                    "initializer.specialization_probe.node_liveness_min_nonempty_repeats_per_probe"
                )
            ),
        )
        layer_2_node_ids = tuple(node.node_id for node in state.layer_2)
        ablation_gates = _node_ablation_gates(
            cfg=cfg,
            state=state,
            heads=heads,
            nodes=l2_nodes,
            node_ids=layer_2_node_ids,
            threshold=float(
                cfg.get(
                    "initializer.specialization_probe.node_ablation_min_cosine_distance"
                )
            ),
        )
        patch_gate = verify_prompt_patch_trainability(state)

        diagnostic: dict[str, float] = {}
        if prompt_embeddings is not None:
            prompt = _normalize(
                np.asarray(prompt_embeddings, dtype=np.float64),
                name="prompt embeddings",
            )
            if prompt.ndim != 2 or prompt.shape[0] != 16:
                raise SpecializationError("Prompt embedding 必须为 16×dimension")
            cosine = prompt @ prompt.T
            off_diagonal = cosine[~np.eye(16, dtype=bool)]
            diagnostic = {
                "mean_off_diagonal_cosine": float(off_diagonal.mean()),
                "max_off_diagonal_cosine": float(off_diagonal.max()),
            }
        try:
            centers = beta_behavior_centers(heads)
        except LossError as exc:
            raise SpecializationError(str(exc)) from exc
        passed = bool(
            deterministic_quality_contract_passed
            and l1_gate.passed
            and head_noncollapse.passed
            and all(item.passed for item in liveness_gates)
            and all(item.passed for item in ablation_gates)
            and patch_gate.passed
        )
        core = {
            "schema_version": "initialization_trainability_report.v2",
            "config_hash": cfg.config_hash,
            "probe_ids": list(probe_ids_tuple),
            "repeats": repeats,
            "layer_1_distance_gate": asdict(l1_gate),
            "layer_2_head_distance_diagnostic": asdict(
                head_distance_diagnostic
            ),
            "head_noncollapse_gate": asdict(head_noncollapse),
            "node_liveness_gates": [asdict(item) for item in liveness_gates],
            "node_ablation_gates": [asdict(item) for item in ablation_gates],
            "prompt_patch_trainability_gate": asdict(patch_gate),
            "deterministic_quality_contract_passed": bool(
                deterministic_quality_contract_passed
            ),
            "prompt_embedding_diagnostic": diagnostic,
            "beta_behavior_centers": centers.tolist(),
            "teacher_target_coverage_evaluated": False,
            "passed": passed,
        }
        report_hash = sha256(_canonical_json(core).encode("utf-8")).hexdigest()
        return SpecializationReport(
            schema_version=str(core["schema_version"]),
            config_hash=cfg.config_hash,
            probe_ids=probe_ids_tuple,
            repeats=repeats,
            layer_1_distance_gate=l1_gate,
            layer_2_head_distance_diagnostic=head_distance_diagnostic,
            head_noncollapse_gate=head_noncollapse,
            node_liveness_gates=liveness_gates,
            node_ablation_gates=ablation_gates,
            prompt_patch_trainability_gate=patch_gate,
            deterministic_quality_contract_passed=bool(
                deterministic_quality_contract_passed
            ),
            prompt_embedding_diagnostic=diagnostic,
            beta_behavior_centers=tuple(
                tuple(map(float, row)) for row in centers
            ),
            teacher_target_coverage_evaluated=False,
            passed=passed,
            report_hash=report_hash,
        )


def accept_specialization_report(
    state: ContextNetworkState,
    report: SpecializationReport,
    *,
    node_coverage: Mapping[str, int] | None = None,
) -> ContextNetworkState:
    """把通过的 G0 行为中心写入状态；Prompt、拓扑与节点身份逐字不变。"""

    if not report.passed:
        raise SpecializationError("初始化可训练性 G0 未通过，禁止写入 beta centers")
    if report.config_hash != state.config_hash:
        raise SpecializationError("G0 报告 config_hash 不一致")
    manifest = dict(state.initialization_manifest)
    manifest["specialization_probe"] = {
        **report.to_dict(),
        "status": "PASS",
        "gate_name": "G0_INIT_TRAINABILITY",
        "node_coverage": {
            str(node_id): int(value)
            for node_id, value in (node_coverage or {}).items()
        },
    }
    return ContextNetworkState(
        schema_version=state.schema_version,
        config_hash=state.config_hash,
        dataset_hash=state.dataset_hash,
        topic_registry_version=state.topic_registry_version,
        embedding_model=state.embedding_model,
        master_seed=state.master_seed,
        initializer_version=state.initializer_version,
        layer_1=state.layer_1,
        layer_2=state.layer_2,
        beta_prototypes=state.beta_prototypes,
        initialization_manifest=manifest,
        layer_2_head_membership=state.layer_2_head_membership,
        beta_behavior_centers=report.beta_behavior_centers,
    )
