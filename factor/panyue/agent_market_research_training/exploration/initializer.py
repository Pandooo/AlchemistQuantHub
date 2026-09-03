"""v1.5 固定通用八算子 PromptInitializer 与 train-only β 原型。"""

from __future__ import annotations

import hmac
import json
import math
import re
from collections import Counter, defaultdict
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from hashlib import sha256
from pathlib import Path
from typing import Any

import numpy as np

from .config import (
    EXPECTED_UNIVERSAL_OPERATOR_IDS,
    ConfigBound,
    ProjectConfig,
)

INITIALIZATION_SCHEMA = "context_initialization.v1.5"
_PROMPT_DIR = Path(__file__).with_name("prompts")
PROMPT_TEMPLATE_PATHS = {
    "node_prompt_template.v1": _PROMPT_DIR / "node_prompt_template.v1.txt",
    "node_prompt_template.v2": _PROMPT_DIR / "node_prompt_template.v2.txt",
    "node_prompt_template.v3": _PROMPT_DIR / "node_prompt_template.v3.txt",
}
PROMPT_TEMPLATE_PATH = PROMPT_TEMPLATE_PATHS["node_prompt_template.v1"]
MAX_INITIALIZER_CANDIDATES = 1

OUTPUT_ARRAY_FIELDS = (
    "evidence",
    "conflicts",
    "causal_edges",
    "causal_chains",
    "conclusions",
    "unresolved_conflicts",
)
ATOM_TYPE_TO_OUTPUT_FIELD = {
    "evidence": "evidence",
    "conflict": "conflicts",
    "causal_edge": "causal_edges",
    "causal_chain": "causal_chains",
    "conclusion": "conclusions",
}

IMMUTABLE_CONTRACT = """\
- ann_date 必须严格早于 target_asof；同刻文档不可见。
- 目标标题、正文、摘要、证据、embedding、重复簇和修订版不可见。
- 只引用当前样本快照或本次新闻 MCP 实际返回的 document_id，不得伪造来源。
- 本地 Bash 只允许一次 `python3 bin/query_local_data.py`，且只能查询当前样本快照。
- 新闻只允许一次 `aqh_market_data.search_market_news`，resolved_as_of 必须严格早于 target_asof。
- 禁止读取项目目录、raw、目标报告、其他样本、会话记忆、视觉/OCR/body_html。
- 不输出隐含思维过程；只输出 node_output.v1。
- trainable_context 只能由通过接受门的原子 PromptPatch 修改。"""


class InitializerError(RuntimeError):
    """初始化输入、seed、聚类或 Prompt 合同非法。"""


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
class PrototypeRecord:
    document_id: str
    representation_text: str
    vector: tuple[float, ...]
    topic_code: str = "UNKNOWN"
    atom_type: str = "generic_research_atom"
    capability_tags: tuple[str, ...] = tuple()
    capability_profile: tuple[tuple[str, float], ...] = tuple()
    quality_score: float = 1.0


@dataclass(frozen=True)
class NodeContext:
    layer_id: int
    node_id: str
    node_seed: int
    immutable_contract: str
    prototype_context: str
    learned_rules: tuple[str, ...]
    prototype_document_ids: tuple[str, ...]
    cluster_size: int
    operator_id: str = "legacy_unspecified"
    allowed_output_fields: tuple[str, ...] = OUTPUT_ARRAY_FIELDS
    prompt_template_version: str = "node_prompt_template.v1"
    output_item_limits: tuple[tuple[str, int], ...] = tuple()

    def __post_init__(self) -> None:
        if not isinstance(self.operator_id, str) or not self.operator_id.strip():
            raise InitializerError("operator_id 非法")
        if (
            not self.allowed_output_fields
            or len(set(self.allowed_output_fields)) != len(self.allowed_output_fields)
            or not set(self.allowed_output_fields).issubset(OUTPUT_ARRAY_FIELDS)
        ):
            raise InitializerError("allowed_output_fields 非法")
        if self.prompt_template_version not in PROMPT_TEMPLATE_PATHS:
            raise InitializerError("prompt_template_version 非法")
        limit_fields = tuple(field for field, _ in self.output_item_limits)
        if (
            len(set(limit_fields)) != len(limit_fields)
            or not set(limit_fields).issubset(self.allowed_output_fields)
            or any(
                isinstance(limit, bool) or not isinstance(limit, int) or limit <= 0
                for _, limit in self.output_item_limits
            )
        ):
            raise InitializerError("output_item_limits 非法")

    @property
    def trainable_context(self) -> str:
        learned = "\n".join(f"- {rule}" for rule in self.learned_rules) or "- （初始为空）"
        return "[Universal Operator]\n" + self.prototype_context + "\n\n[Learned Rules]\n" + learned

    def render_prompt(self, *, initializer_version: str) -> str:
        learned = "\n".join(f"- {rule}" for rule in self.learned_rules) or "- （初始为空）"
        template = PROMPT_TEMPLATE_PATHS[self.prompt_template_version].read_text(encoding="utf-8")
        output_item_limits = ", ".join(f"{field}:{limit}" for field, limit in self.output_item_limits) or "none"
        layer_objective = (
            "把原问题与当前可见材料送入本算子，生成一阶结构贡献。"
            if self.layer_id == 1
            else "把同一原问题与按稳定节点顺序排列的全部八个一阶结果送入本算子，"
            "生成二阶结构贡献；检查组合、冲突与残差，不逐条复述父结果。"
        )
        return template.format(
            immutable_contract=self.immutable_contract,
            layer_id=self.layer_id,
            node_id=self.node_id,
            operator_id=self.operator_id,
            node_seed=self.node_seed,
            initializer_version=initializer_version,
            prototype_context=self.prototype_context,
            learned_rules=learned,
            allowed_output_fields=", ".join(self.allowed_output_fields),
            output_item_limits=output_item_limits,
            layer_objective=layer_objective,
            layer_input_transform=layer_objective,
        )

    def with_rule(self, rule: str) -> NodeContext:
        if not isinstance(rule, str) or not rule.strip():
            raise InitializerError("PromptPatch rule 不得为空")
        return NodeContext(
            layer_id=self.layer_id,
            node_id=self.node_id,
            node_seed=self.node_seed,
            immutable_contract=self.immutable_contract,
            prototype_context=self.prototype_context,
            learned_rules=(*self.learned_rules, rule.strip()),
            prototype_document_ids=self.prototype_document_ids,
            cluster_size=self.cluster_size,
            operator_id=self.operator_id,
            allowed_output_fields=self.allowed_output_fields,
            prompt_template_version=self.prompt_template_version,
            output_item_limits=self.output_item_limits,
        )


@dataclass(frozen=True)
class ContextNetworkState:
    schema_version: str
    config_hash: str
    dataset_hash: str
    topic_registry_version: str
    embedding_model: str
    master_seed: int
    initializer_version: str
    layer_1: tuple[NodeContext, ...]
    layer_2: tuple[NodeContext, ...]
    beta_prototypes: tuple[tuple[float, ...], ...]
    initialization_manifest: dict[str, Any]
    layer_2_head_membership: tuple[tuple[str, tuple[str, ...]], ...] = tuple()
    beta_behavior_centers: tuple[tuple[float, ...], ...] = tuple()

    @property
    def nodes(self) -> tuple[NodeContext, ...]:
        return (*self.layer_1, *self.layer_2)

    @property
    def prompt_hashes(self) -> dict[str, str]:
        return {
            node.node_id: _hash_text(node.render_prompt(initializer_version=self.initializer_version))
            for node in self.nodes
        }

    @property
    def context_hash(self) -> str:
        return _hash_text(_canonical_json(self.prompt_hashes))

    @property
    def head_membership(self) -> dict[str, tuple[str, ...]]:
        return dict(self.layer_2_head_membership)

    @property
    def current_beta_vectors(self) -> tuple[tuple[float, ...], ...]:
        return self.beta_behavior_centers or self.beta_prototypes

    @property
    def specialization_status(self) -> str:
        probe = self.initialization_manifest.get("specialization_probe", {})
        if not isinstance(probe, Mapping):
            return "UNKNOWN"
        return str(probe.get("status") or "UNKNOWN")

    def require_node(self, node_id: str) -> NodeContext:
        matches = [node for node in self.nodes if node.node_id == node_id]
        if len(matches) != 1:
            raise InitializerError(f"未知或重复 node_id: {node_id!r}")
        return matches[0]

    def replace_node(self, replacement: NodeContext) -> ContextNetworkState:
        if replacement.node_id not in {node.node_id for node in self.nodes}:
            raise InitializerError(f"无法替换未知节点: {replacement.node_id}")
        layer_1 = tuple(replacement if node.node_id == replacement.node_id else node for node in self.layer_1)
        layer_2 = tuple(replacement if node.node_id == replacement.node_id else node for node in self.layer_2)
        return ContextNetworkState(
            schema_version=self.schema_version,
            config_hash=self.config_hash,
            dataset_hash=self.dataset_hash,
            topic_registry_version=self.topic_registry_version,
            embedding_model=self.embedding_model,
            master_seed=self.master_seed,
            initializer_version=self.initializer_version,
            layer_1=layer_1,
            layer_2=layer_2,
            beta_prototypes=self.beta_prototypes,
            initialization_manifest=self.initialization_manifest,
            layer_2_head_membership=self.layer_2_head_membership,
            beta_behavior_centers=self.beta_behavior_centers,
        )

    def with_beta_behavior_centers(
        self,
        centers: Sequence[Sequence[float]],
    ) -> ContextNetworkState:
        """更新当期四个行为中心；Prompt 权重与 context_hash 保持不变。"""

        normalized = tuple(tuple(float(value) for value in vector) for vector in centers)
        if len(normalized) != len(self.layer_2_head_membership):
            raise InitializerError("beta behavior centers 必须逐一对应四个 head")
        if not normalized or any(not vector for vector in normalized):
            raise InitializerError("beta behavior centers 不得为空")
        dimensions = {len(vector) for vector in normalized}
        if len(dimensions) != 1:
            raise InitializerError("beta behavior centers 维度必须一致")
        matrix = np.asarray(normalized, dtype=np.float64)
        if not np.isfinite(matrix).all():
            raise InitializerError("beta behavior centers 含非有限值")
        if np.any(np.linalg.norm(matrix, axis=1) <= 0):
            raise InitializerError("beta behavior centers 含零向量")
        return ContextNetworkState(
            schema_version=self.schema_version,
            config_hash=self.config_hash,
            dataset_hash=self.dataset_hash,
            topic_registry_version=self.topic_registry_version,
            embedding_model=self.embedding_model,
            master_seed=self.master_seed,
            initializer_version=self.initializer_version,
            layer_1=self.layer_1,
            layer_2=self.layer_2,
            beta_prototypes=self.beta_prototypes,
            initialization_manifest=self.initialization_manifest,
            layer_2_head_membership=self.layer_2_head_membership,
            beta_behavior_centers=normalized,
        )


def _universal_operator_specs(
    cfg: ProjectConfig,
) -> tuple[dict[str, Any], ...]:
    raw = cfg.get("initializer.universal_operator_basis.operators")
    forbidden = tuple(
        str(value)
        for value in cfg.get(
            "initializer.universal_operator_basis.forbidden_prompt_terms"
        )
    )
    specs: list[dict[str, Any]] = []
    for item in raw:
        if not isinstance(item, Mapping):
            raise InitializerError("universal operator 必须是 mapping")
        operator_id = str(item.get("operator_id", ""))
        semantic_fields = {
            field: str(item.get(field, "")).strip()
            for field in (
                "operator_core",
                "positive_operations",
                "forbidden_shortcuts",
            )
        }
        semantic_text = "\n".join(semantic_fields.values())
        if any(term and term in semantic_text for term in forbidden):
            raise InitializerError(
                f"universal operator {operator_id!r} 含域内禁词"
            )
        allowed = tuple(map(str, item.get("allowed_output_fields", ())))
        if (
            not operator_id
            or any(not value for value in semantic_fields.values())
            or not allowed
            or not set(allowed).issubset(OUTPUT_ARRAY_FIELDS)
        ):
            raise InitializerError(f"universal operator {operator_id!r} 合同非法")
        specs.append(
            {
                "operator_id": operator_id,
                **semantic_fields,
                "allowed_output_fields": allowed,
            }
        )
    if tuple(spec["operator_id"] for spec in specs) != EXPECTED_UNIVERSAL_OPERATOR_IDS:
        raise InitializerError("universal operator IDs/顺序漂移")
    return tuple(specs)


def _operator_context(spec: Mapping[str, Any]) -> str:
    return (
        f"operator_core: {spec['operator_core']}\n"
        f"positive_operations: {spec['positive_operations']}\n"
        f"forbidden_shortcuts: {spec['forbidden_shortcuts']}"
    )


def _universal_item_limits(
    specs: Sequence[Mapping[str, Any]],
    *,
    target_atom_medians: Mapping[str, int],
) -> tuple[tuple[tuple[str, int], ...], ...]:
    field_to_atom = {
        field: atom_type for atom_type, field in ATOM_TYPE_TO_OUTPUT_FIELD.items()
    }
    support = Counter(
        field
        for spec in specs
        for field in spec["allowed_output_fields"]
        if field in field_to_atom
    )
    result: list[tuple[tuple[str, int], ...]] = []
    for spec in specs:
        limits: list[tuple[str, int]] = []
        for field in spec["allowed_output_fields"]:
            if field == "unresolved_conflicts":
                limits.append((field, 2))
                continue
            atom_type = field_to_atom[field]
            limits.append(
                (
                    field,
                    max(
                        1,
                        int(
                            math.ceil(
                                int(target_atom_medians[atom_type])
                                / int(support[field])
                            )
                        ),
                    ),
                )
            )
        result.append(tuple(limits))
    return tuple(result)


def _initialize_universal_layers(
    cfg: ProjectConfig,
    *,
    master_seed: int,
    initializer_version: str,
    layer_1_record_count: int,
    layer_2_record_count: int,
    target_atom_medians: Mapping[str, int],
) -> tuple[
    tuple[NodeContext, ...],
    tuple[NodeContext, ...],
    dict[str, Any],
    dict[str, Any],
]:
    specs = _universal_operator_specs(cfg)
    limits = _universal_item_limits(
        specs,
        target_atom_medians=target_atom_medians,
    )
    prompt_template_version = str(cfg.get("initializer.prompt_template_version"))
    layers: list[tuple[NodeContext, ...]] = []
    manifests: list[dict[str, Any]] = []
    for layer_id, record_count in (
        (1, layer_1_record_count),
        (2, layer_2_record_count),
    ):
        nodes: list[NodeContext] = []
        node_manifest: list[dict[str, Any]] = []
        for position, (spec, item_limits) in enumerate(
            zip(specs, limits, strict=True),
            start=1,
        ):
            node_id = f"layer{layer_id}_node{position:02d}"
            context = NodeContext(
                layer_id=layer_id,
                node_id=node_id,
                node_seed=_node_seed(
                    master_seed,
                    layer_id=layer_id,
                    node_number=position,
                ),
                immutable_contract=IMMUTABLE_CONTRACT,
                prototype_context=_operator_context(spec),
                learned_rules=tuple(),
                prototype_document_ids=tuple(),
                cluster_size=int(record_count),
                operator_id=str(spec["operator_id"]),
                allowed_output_fields=tuple(spec["allowed_output_fields"]),
                prompt_template_version=prompt_template_version,
                output_item_limits=item_limits,
            )
            nodes.append(context)
            node_manifest.append(
                {
                    "node_id": node_id,
                    "node_seed": context.node_seed,
                    "operator_id": context.operator_id,
                    "operator_context_hash": _hash_text(context.prototype_context),
                    "allowed_output_fields": list(context.allowed_output_fields),
                    "output_item_limits": dict(context.output_item_limits),
                    "prompt_hash": _hash_text(
                        context.render_prompt(
                            initializer_version=initializer_version
                        )
                    ),
                }
            )
        layers.append(tuple(nodes))
        manifests.append(
            {
                "layer_id": layer_id,
                "record_count": int(record_count),
                "operator_basis_version": cfg.get(
                    "initializer.universal_operator_basis.version"
                ),
                "input_transform": cfg.get(
                    "initializer.universal_operator_basis."
                    f"layer_{layer_id}_input_transform"
                ),
                "nodes": node_manifest,
            }
        )
    for left, right in zip(layers[0], layers[1], strict=True):
        if (
            left.operator_id != right.operator_id
            or left.prototype_context != right.prototype_context
            or left.allowed_output_fields != right.allowed_output_fields
            or left.output_item_limits != right.output_item_limits
        ):
            raise InitializerError("Layer1/Layer2 对应通用算子语义不一致")
    return layers[0], layers[1], manifests[0], manifests[1]


def _initialize_beta_prototypes(
    cfg: ProjectConfig,
    *,
    records: Sequence[PrototypeRecord],
    master_seed: int,
) -> tuple[tuple[tuple[float, ...], ...], dict[str, Any]]:
    matrix = _vectors(records)
    count = int(cfg.get("network.beta_projection.cluster_count"))
    if len(records) < count:
        raise InitializerError("beta prototype records 少于 cluster_count")
    record_ids = tuple(record.document_id for record in records)
    first_seed = _node_seed(master_seed, layer_id=3, node_number=1)
    centers_idx = [
        min(
            range(len(records)),
            key=lambda index: _seed_rank(first_seed, record_ids[index]),
        )
    ]
    while len(centers_idx) < count:
        similarities = matrix @ matrix[centers_idx].T
        distances = 1.0 - similarities.max(axis=1)
        distances[centers_idx] = -1.0
        maximum = float(distances.max())
        candidates = np.flatnonzero(
            np.isclose(distances, maximum, rtol=0.0, atol=1e-12)
        ).tolist()
        seed = _node_seed(
            master_seed,
            layer_id=3,
            node_number=len(centers_idx) + 1,
        )
        centers_idx.append(
            min(
                candidates,
                key=lambda index: _seed_rank(seed, record_ids[index]),
            )
        )
    centers = matrix[centers_idx].copy()
    assignment = np.full(len(records), -1, dtype=np.int64)
    iterations = 0
    for iteration_index in range(1, 101):
        iterations = iteration_index
        similarities = matrix @ centers.T
        next_assignment = np.argmax(similarities, axis=1).astype(np.int64)
        if any(not np.any(next_assignment == cluster) for cluster in range(count)):
            raise InitializerError("beta 球面聚类产生空簇")
        next_centers = np.vstack(
            [
                matrix[next_assignment == cluster].mean(axis=0)
                for cluster in range(count)
            ]
        )
        norms = np.linalg.norm(next_centers, axis=1, keepdims=True)
        if np.any(norms <= 1e-12) or not np.isfinite(next_centers).all():
            raise InitializerError("beta 球面聚类质心退化")
        next_centers = next_centers / norms
        if np.array_equal(next_assignment, assignment):
            centers = next_centers
            assignment = next_assignment
            break
        centers = next_centers
        assignment = next_assignment
    else:
        raise InitializerError("beta 球面聚类未在100次内收敛")
    clusters: list[dict[str, Any]] = []
    for cluster in range(count):
        members = sorted(
            record_ids[index]
            for index in np.flatnonzero(assignment == cluster).tolist()
        )
        clusters.append(
            {
                "head_id": f"H{cluster + 1:02d}",
                "member_count": len(members),
                "member_document_ids_hash": _hash_text(_canonical_json(members)),
                "centroid_hash": _hash_text(
                    _canonical_json([float(value) for value in centers[cluster]])
                ),
            }
        )
    manifest = {
        "version": cfg.get("network.beta_projection.version"),
        "prototype_source": cfg.get(
            "network.beta_projection.prototype_source"
        ),
        "cluster_algorithm": cfg.get(
            "network.beta_projection.cluster_algorithm"
        ),
        "cluster_count": count,
        "record_count": len(records),
        "vector_dimension": int(matrix.shape[1]),
        "iterations": iterations,
        "temperature": float(cfg.get("network.beta_projection.temperature")),
        "affinity_centering": cfg.get(
            "network.beta_projection.affinity_centering"
        ),
        "node_axis_standardization": cfg.get(
            "network.beta_projection.node_axis_standardization"
        ),
        "beta_residual_anchor": cfg.get(
            "network.beta_projection.beta_residual_anchor"
        ),
        "beta_residual_scale": float(
            cfg.get("network.beta_projection.beta_residual_scale")
        ),
        "degenerate_standardization_action": cfg.get(
            "network.beta_projection.degenerate_standardization_action"
        ),
        "aggregation": cfg.get("network.beta_projection.aggregation"),
        "clusters": clusters,
    }
    manifest["projection_hash"] = _hash_text(_canonical_json(manifest))
    return (
        tuple(tuple(float(value) for value in row) for row in centers),
        manifest,
    )


class PromptInitializer(ConfigBound):
    """确定性生成通用八算子 Prompt，并从 train-only 目标形成四个 β 原型。"""

    def __init__(self, cfg: ProjectConfig) -> None:
        super().__init__(cfg)

    def initialize(
        self,
        cfg: ProjectConfig,
        *,
        dataset_hash: str,
        topic_registry_version: str,
        embedding_model: str,
        layer_1_records: Sequence[PrototypeRecord],
        layer_2_records: Sequence[PrototypeRecord],
        fixture_mode: bool = False,
        candidate_index: int = 0,
        candidate_lineage: Mapping[str, Any] | None = None,
    ) -> ContextNetworkState:
        self.require_config(cfg)
        configured_embedding = cfg.get("models.embedding.model")
        if fixture_mode:
            if not embedding_model.startswith("fixture_"):
                raise InitializerError("fixture_mode 只能使用 fixture_* embedding")
        elif configured_embedding is None or embedding_model != configured_embedding:
            raise InitializerError("正式初始化前必须在 config 冻结 embedding model")
        if (
            isinstance(candidate_index, bool)
            or not isinstance(candidate_index, int)
            or not 0 <= candidate_index < MAX_INITIALIZER_CANDIDATES
        ):
            raise InitializerError("初始化候选已耗尽或 candidate_index 非法")
        if len(dataset_hash) != 64 or len(topic_registry_version) != 64:
            raise InitializerError("dataset/topic registry hash 必须为 SHA256")

        initializer_version = str(cfg.get("initializer.version"))
        master_seed = _master_seed(
            project_id=str(cfg.get("project.project_id")),
            seed_spec_version=str(cfg.get("initializer.seed_spec_version")),
            dataset_hash=dataset_hash,
            initializer_version=initializer_version,
        )
        target_atom_medians = _target_atom_medians(layer_2_records)
        (
            layer_1,
            layer_2,
            layer_1_manifest,
            layer_2_manifest,
        ) = _initialize_universal_layers(
            cfg,
            master_seed=master_seed,
            initializer_version=initializer_version,
            layer_1_record_count=len(layer_1_records),
            layer_2_record_count=len(layer_2_records),
            target_atom_medians=target_atom_medians,
        )
        beta, beta_projection_manifest = _initialize_beta_prototypes(
            cfg,
            records=layer_1_records,
            master_seed=master_seed,
        )
        prompt_template_version = str(cfg.get("initializer.prompt_template_version"))
        template_hash = _hash_text(PROMPT_TEMPLATE_PATHS[prompt_template_version].read_text(encoding="utf-8"))
        immutable_hash = _hash_text(IMMUTABLE_CONTRACT)
        prompt_hashes = {
            node.node_id: _hash_text(node.render_prompt(initializer_version=initializer_version))
            for node in (*layer_1, *layer_2)
        }
        head_membership = tuple(
            (
                str(head_id),
                tuple(map(str, node_ids)),
            )
            for head_id, node_ids in cfg.get("network.layer_2_head_membership").items()
        )
        expected_layer_2_ids = tuple(node.node_id for node in layer_2)
        expected_head_ids = tuple(
            f"H{index:02d}"
            for index in range(1, int(cfg.get("network.beta_head_count")) + 1)
        )
        if (
            tuple(head_id for head_id, _ in head_membership) != expected_head_ids
            or any(node_ids != expected_layer_2_ids for _, node_ids in head_membership)
        ):
            raise InitializerError("Layer2 每个 head 必须按稳定顺序稠密读取全部八节点")
        manifest = {
            "schema_version": INITIALIZATION_SCHEMA,
            "config_hash": cfg.config_hash,
            "dataset_hash": dataset_hash,
            "topic_registry_version": topic_registry_version,
            "embedding_model": embedding_model,
            "initializer_version": initializer_version,
            "specialization_candidate_index": candidate_index,
            "specialization_candidate_parent_policy": "single_universal_basis_fail_closed",
            "specialization_candidate_lineage": dict(candidate_lineage or {}),
            "capability_projection_version": (
                "universal_operator_relative_affinity_beta_residual_projection.v2"
            ),
            "prompt_template_version": prompt_template_version,
            "target_atom_medians": target_atom_medians,
            "master_seed": master_seed,
            "initializer_seed_spec_version": cfg.get(
                "initializer.seed_spec_version"
            ),
            "master_seed_material": (
                "project_id|initializer_seed_spec_version|dataset_hash|initializer_version"
            ),
            "operator_basis_version": cfg.get(
                "initializer.universal_operator_basis.version"
            ),
            "operator_ids": list(EXPECTED_UNIVERSAL_OPERATOR_IDS),
            "beta_projection": beta_projection_manifest,
            "beta_projection_manifest_hash": beta_projection_manifest[
                "projection_hash"
            ],
            "cluster_algorithm": beta_projection_manifest["cluster_algorithm"],
            "template_hash": template_hash,
            "immutable_contract_hash": immutable_hash,
            "layer_1": layer_1_manifest,
            "layer_2": layer_2_manifest,
            "layer_2_head_membership": {head_id: list(node_ids) for head_id, node_ids in head_membership},
            "specialization_probe": {
                "status": "REQUIRED_PENDING",
                "source": cfg.get("initializer.specialization_probe.source"),
                "repeats": cfg.get("initializer.specialization_probe.repeats"),
                "primary_measure": cfg.get("initializer.specialization_probe.primary_measure"),
            },
            "prompt_hashes": prompt_hashes,
        }
        manifest["initialization_hash"] = _hash_text(_canonical_json(manifest))
        return ContextNetworkState(
            schema_version=INITIALIZATION_SCHEMA,
            config_hash=cfg.config_hash,
            dataset_hash=dataset_hash,
            topic_registry_version=topic_registry_version,
            embedding_model=embedding_model,
            master_seed=master_seed,
            initializer_version=initializer_version,
            layer_1=layer_1,
            layer_2=layer_2,
            beta_prototypes=beta,
            initialization_manifest=manifest,
            layer_2_head_membership=head_membership,
            beta_behavior_centers=tuple(),
        )


def _master_seed(
    *,
    project_id: str,
    seed_spec_version: str,
    dataset_hash: str,
    initializer_version: str,
) -> int:
    material = "|".join(
        (
            project_id,
            seed_spec_version,
            dataset_hash,
            initializer_version,
        )
    )
    return int(sha256(material.encode("utf-8")).hexdigest()[:16], 16)


def _node_seed(master_seed: int, *, layer_id: int, node_number: int) -> int:
    message = (
        f"layer={layer_id}|node={node_number}|universal_context_initializer.v2"
    ).encode()
    digest = hmac.new(
        master_seed.to_bytes(8, "big", signed=False),
        message,
        sha256,
    ).hexdigest()
    return int(digest[:16], 16)


def _vectors(records: Sequence[PrototypeRecord]) -> np.ndarray:
    if not records:
        raise InitializerError("prototype records 不得为空")
    if len({record.document_id for record in records}) != len(records):
        raise InitializerError("prototype document_id 重复")
    matrix = np.asarray([record.vector for record in records], dtype=np.float64)
    if matrix.ndim != 2 or matrix.shape[1] == 0 or not np.isfinite(matrix).all():
        raise InitializerError("prototype vectors 必须是同维有限二维矩阵")
    norms = np.linalg.norm(matrix, axis=1, keepdims=True)
    if np.any(norms <= 0):
        raise InitializerError("prototype vector 不得为零向量")
    return matrix / norms


def _prototype_parent_document_id(value: str) -> str:
    return str(value).split("#target_atom:", 1)[0]


def _target_atom_medians(
    records: Sequence[PrototypeRecord],
) -> dict[str, int]:
    """从 train-only 逐报告原子计数得到鲁棒容量基线。"""

    document_ids = sorted({_prototype_parent_document_id(record.document_id) for record in records})
    if not document_ids:
        raise InitializerError("Layer2 records 无法计算目标原子容量")
    counts: dict[str, Counter[str]] = defaultdict(Counter)
    for record in records:
        if record.atom_type not in ATOM_TYPE_TO_OUTPUT_FIELD:
            continue
        counts[record.atom_type][_prototype_parent_document_id(record.document_id)] += 1
    medians: dict[str, int] = {}
    for atom_type in ATOM_TYPE_TO_OUTPUT_FIELD:
        values = np.asarray(
            [counts[atom_type][document_id] for document_id in document_ids],
            dtype=np.float64,
        )
        medians[atom_type] = max(1, int(math.ceil(float(np.median(values)))))
    return medians


def _residualized_vectors(
    records: Sequence[PrototypeRecord],
    matrix: np.ndarray,
    *,
    remove_components: int,
) -> tuple[np.ndarray, dict[str, Any]]:
    """去 Topic 均值与全局公共分量；退化行确定性回落并进入审计。"""

    residual = np.asarray(matrix, dtype=np.float64).copy()
    topics: dict[str, list[int]] = {}
    for index, record in enumerate(records):
        topics.setdefault(str(record.topic_code or "UNKNOWN"), []).append(index)
    for indices in topics.values():
        values = residual[indices]
        residual[indices] = values - values.mean(axis=0, keepdims=True)

    components_removed = 0
    centered = residual - residual.mean(axis=0, keepdims=True)
    if remove_components > 0 and min(centered.shape) > 1:
        try:
            # 只需移除极少量公共分量。对“原子数远大于向量维度”的正式
            # 输入，精确求 1024×1024 Gram 特征分解，避免 full SVD 生成巨型 U。
            gram = centered.T @ centered
            eigenvalues, eigenvectors = np.linalg.eigh(gram)
        except np.linalg.LinAlgError as exc:
            raise InitializerError("residualization Gram eigendecomposition 失败") from exc
        usable = min(
            int(remove_components),
            int(np.count_nonzero(eigenvalues > 1e-24)),
        )
        if usable:
            basis = eigenvectors[:, -usable:].T
            residual = residual - (residual @ basis.T) @ basis
            components_removed = usable

    norms = np.linalg.norm(residual, axis=1)
    fallback = np.flatnonzero(norms <= 1e-12).tolist()
    if fallback:
        # 语义完全同质的 fixture/边界记录无法在残差空间定向；保留其原始方向，
        # 并由后续 behavior probe 决定是否可接受，绝不把退化静默隐藏。
        residual[fallback] = matrix[fallback]
        norms = np.linalg.norm(residual, axis=1)
    if np.any(norms <= 0) or not np.isfinite(residual).all():
        raise InitializerError("residualized prototype 含零向量或非有限值")
    residual = residual / norms[:, None]
    return residual, {
        "topic_count": len(topics),
        "common_component_algorithm": "exact_feature_gram_eigh.v1",
        "removed_global_components": components_removed,
        "degenerate_fallback_count": len(fallback),
        "degenerate_fallback_document_ids": [records[index].document_id for index in fallback],
    }


def _safe_capability_label(value: str) -> str | None:
    cleaned = re.sub(r"\s+", " ", str(value)).strip()
    if not cleaned or len(cleaned) > 80 or re.search(r"\d", cleaned):
        return None
    if any(marker in cleaned.casefold() for marker in ("document", "http", "mac:")):
        return None
    return cleaned


def _capability_deviation_matrix(
    records: Sequence[PrototypeRecord],
    members_by_cluster: Sequence[Sequence[int]],
) -> tuple[tuple[str, ...], np.ndarray]:
    keys = sorted(
        {str(key) for record in records for key, _ in record.capability_profile if _safe_capability_label(key)}
    )
    if not keys:
        return tuple(), np.empty((len(members_by_cluster), 0), dtype=np.float64)
    matrix = np.asarray(
        [[dict(record.capability_profile).get(key, 0.0) for key in keys] for record in records],
        dtype=np.float64,
    )
    if not np.isfinite(matrix).all():
        raise InitializerError("capability profile 含非有限值")
    global_mean = matrix.mean(axis=0)
    global_std = matrix.std(axis=0)
    informative = np.flatnonzero(global_std > 1e-12).tolist()
    if not informative:
        return tuple(), np.empty((len(members_by_cluster), 0), dtype=np.float64)
    cluster_values = np.asarray(
        [matrix[list(member_indices)].mean(axis=0) for member_indices in members_by_cluster],
        dtype=np.float64,
    )
    deviation = (cluster_values - global_mean) / np.maximum(global_std, 1e-12)
    return (
        tuple(keys[index] for index in informative),
        deviation[:, informative],
    )


def _assignment_tie_key(
    assignment: Sequence[tuple[int, int]],
    *,
    keys: Sequence[str],
    seeds: Sequence[int],
) -> tuple[str, ...]:
    by_cluster = dict(assignment)
    return tuple(_seed_rank(seeds[cluster], keys[by_cluster[cluster]]) for cluster in sorted(by_cluster))


def _maximum_weight_exclusive_assignment(
    scores: np.ndarray,
    *,
    available: Sequence[int],
    keys: Sequence[str],
    seeds: Sequence[int],
) -> tuple[int, ...]:
    """小规模精确 assignment；最大化簇相对优势并用 seed 确定同分。"""

    cluster_count = int(scores.shape[0])
    if len(available) < cluster_count:
        raise InitializerError("独占能力轴数量少于 cluster 数")
    states: dict[int, tuple[float, tuple[tuple[int, int], ...]]] = {0: (0.0, tuple())}
    for key_index in available:
        updated = dict(states)
        for mask, (total, assignment) in states.items():
            for cluster in range(cluster_count):
                bit = 1 << cluster
                if mask & bit:
                    continue
                candidate = (
                    total + float(scores[cluster, key_index]),
                    (*assignment, (cluster, key_index)),
                )
                candidate_mask = mask | bit
                previous = updated.get(candidate_mask)
                if previous is None or candidate[0] > previous[0] + 1e-12:
                    updated[candidate_mask] = candidate
                    continue
                if np.isclose(candidate[0], previous[0], rtol=0.0, atol=1e-12):
                    if _assignment_tie_key(
                        candidate[1],
                        keys=keys,
                        seeds=seeds,
                    ) < _assignment_tie_key(
                        previous[1],
                        keys=keys,
                        seeds=seeds,
                    ):
                        updated[candidate_mask] = candidate
        states = updated
    full_mask = (1 << cluster_count) - 1
    if full_mask not in states:
        raise InitializerError("无法完成全局独占能力轴分配")
    mapping = dict(states[full_mask][1])
    return tuple(mapping[cluster] for cluster in range(cluster_count))


def _layer_2_sparse_channel_profiles(
    records: Sequence[PrototypeRecord],
    members_by_cluster: Sequence[Sequence[int]],
    *,
    seeds: Sequence[int],
) -> tuple[dict[str, Any], ...]:
    """由 train-only 原子类型分布学习四个互斥稀疏输出通道。"""

    atom_types = tuple(ATOM_TYPE_TO_OUTPUT_FIELD)
    cluster_count = len(members_by_cluster)
    if cluster_count != 4 or len(seeds) != cluster_count:
        raise InitializerError("Layer2 稀疏通道要求固定四个能力簇")
    counts = np.asarray(
        [
            [sum(records[index].atom_type == atom_type for index in member_indices) for atom_type in atom_types]
            for member_indices in members_by_cluster
        ],
        dtype=np.float64,
    )
    totals = counts.sum(axis=1, keepdims=True)
    cluster_proportions = np.divide(
        counts,
        totals,
        out=np.zeros_like(counts),
        where=totals > 0,
    )
    global_counts = counts.sum(axis=0)
    global_total = float(global_counts.sum())
    global_proportions = (
        global_counts / global_total if global_total > 0 else np.zeros(len(atom_types), dtype=np.float64)
    )
    deviation = cluster_proportions - global_proportions[None, :]
    selected = _maximum_weight_exclusive_assignment(
        deviation,
        available=tuple(range(len(atom_types))),
        keys=atom_types,
        seeds=seeds,
    )
    profiles: list[dict[str, Any]] = []
    for cluster, central_index in enumerate(selected):
        alternatives = sorted(
            (index for index in range(len(atom_types)) if index != central_index),
            key=lambda index: (
                -float(deviation[cluster, index]),
                _seed_rank(seeds[cluster], atom_types[index]),
            ),
        )
        profiles.append(
            {
                "central_atom_type": atom_types[central_index],
                "central_output_field": ATOM_TYPE_TO_OUTPUT_FIELD[atom_types[central_index]],
                "ranked_alternative_atom_types": tuple(atom_types[index] for index in alternatives),
                "cluster_atom_type_proportions": {
                    atom_type: float(cluster_proportions[cluster, index]) for index, atom_type in enumerate(atom_types)
                },
                "global_atom_type_proportions": {
                    atom_type: float(global_proportions[index]) for index, atom_type in enumerate(atom_types)
                },
                "atom_type_deviations": {
                    atom_type: float(deviation[cluster, index]) for index, atom_type in enumerate(atom_types)
                },
            }
        )
    return tuple(profiles)


def _contrastive_capability_profiles(
    records: Sequence[PrototypeRecord],
    members_by_cluster: Sequence[Sequence[int]],
    *,
    seeds: Sequence[int],
    exclusive_count: int,
) -> tuple[dict[str, tuple[str, ...]], ...]:
    keys, deviation = _capability_deviation_matrix(
        records,
        members_by_cluster,
    )
    cluster_count = len(members_by_cluster)
    if not keys:
        return tuple(
            {
                "exclusive_strengths": tuple(),
                "support_strengths": tuple(),
                "counterweights": tuple(),
            }
            for _ in range(cluster_count)
        )
    if len(seeds) != cluster_count or exclusive_count <= 0:
        raise InitializerError("对比能力描述器参数非法")
    relative_scores = np.empty_like(deviation)
    for cluster in range(cluster_count):
        if cluster_count == 1:
            other_max = np.zeros(deviation.shape[1], dtype=np.float64)
        else:
            other_max = np.max(
                np.delete(deviation, cluster, axis=0),
                axis=0,
            )
        relative_scores[cluster] = deviation[cluster] - other_max + 0.25 * deviation[cluster]
    available = list(range(len(keys)))
    exclusive: list[list[int]] = [[] for _ in range(cluster_count)]
    for _ in range(exclusive_count):
        selected = _maximum_weight_exclusive_assignment(
            relative_scores,
            available=available,
            keys=keys,
            seeds=seeds,
        )
        for cluster, key_index in enumerate(selected):
            exclusive[cluster].append(key_index)
        selected_set = set(selected)
        available = [index for index in available if index not in selected_set]

    globally_exclusive = {key_index for values in exclusive for key_index in values}
    profiles: list[dict[str, tuple[str, ...]]] = []
    for cluster in range(cluster_count):
        ranked_high = sorted(
            range(len(keys)),
            key=lambda index: (
                -float(deviation[cluster, index]),
                _seed_rank(seeds[cluster], keys[index]),
            ),
        )
        ranked_low = sorted(
            range(len(keys)),
            key=lambda index: (
                float(deviation[cluster, index]),
                _seed_rank(seeds[cluster], keys[index]),
            ),
        )
        support = [index for index in ranked_high if index not in globally_exclusive][:3]
        counterweights = [index for index in ranked_low if index not in set(exclusive[cluster])][:3]
        profiles.append(
            {
                "exclusive_strengths": tuple(keys[index] for index in exclusive[cluster]),
                "support_strengths": tuple(keys[index] for index in support),
                "counterweights": tuple(keys[index] for index in counterweights),
            }
        )
    return tuple(profiles)


def _capability_context(
    records: Sequence[PrototypeRecord],
    member_indices: Sequence[int],
    *,
    selection_role: str,
    profile: dict[str, tuple[str, ...]],
    candidate_index: int,
    selected_atom_type: str | None,
) -> str:
    labels: set[str] = set()
    for index in member_indices:
        record = records[index]
        for raw in (record.atom_type, *record.capability_tags):
            label = _safe_capability_label(raw)
            if label and label != "generic_research_atom":
                labels.add(label)
    fallback = tuple(sorted(labels)[:8]) or ("证据、矛盾、因果与条件边界",)
    exclusive = profile.get("exclusive_strengths", tuple()) or fallback[:1]
    support = profile.get("support_strengths", tuple()) or fallback[1:4]
    counterweights = profile.get("counterweights", tuple()) or fallback[-3:]
    exclusive_text = "、".join(exclusive)
    support_text = "、".join(support) or exclusive_text
    counterweight_text = "、".join(counterweights) or exclusive_text
    if selection_role == "central":
        method = (
            f"唯一主视角是 {exclusive_text}。只生成直接支持、解释或检验该主轴的"
            f"研究原子，以 {support_text} 连接证据与结论；"
            f"仅用 {counterweight_text} 做反向校验。与该主轴无直接关系的"
            "原子不得输出，对应 schema 数组必须保持为空，不得为填满字段做"
            "全景式复述。"
        )
    else:
        method = (
            f"本节点是 {exclusive_text} 主轴的边界与反证视角。只输出能推翻、"
            f"限制或暴露该主轴残差的内容，优先检查 {counterweight_text}，"
            f"并用 {support_text} 定位失效传导；不得复述中心节点的正向结论。"
            "与反证、边界、替代解释或未决残差无关的原子不得输出，对应 schema"
            " 数组必须保持为空。"
        )
    base = (
        "本能力由训练期材料在去 Topic 均值和去公共分量后的行为簇确定，"
        "并经全局对比式独占能力轴分配；"
        f"{method}"
        "该描述不包含任何原型原文、实体、日期、数值或单篇报告结论。"
    )
    if candidate_index == 0:
        return base
    atom_guidance = {
        "evidence": (
            "只保留一个可核验事实或数据变化；query数量、截断、hash、字段缺失等"
            "工具过程元数据不是证据，除非它直接改变金融判断的可验证边界。"
        ),
        "conflict": (
            "每个原子只表达一组相反力量、一个binding constraint与当前主导力，不得把多个市场问题拼成一张冲突卡。"
        ),
        "causal_edge": (
            "每个原子只表达一条source→relation→target，并把条件与失效机制留在对应字段，不得串入第二条独立传导。"
        ),
        "causal_chain": (
            "每个原子只表达一条能从可见证据到市场含义的最短完整链；删除旁支、工具审计与不属于同一机制的事件。"
        ),
        "conclusion": (
            "每个原子只表达一个带horizon、可被后续事实检验的当期结论；历史"
            "报告结论只是baseline，除非新证据仍支持，否则不得照搬。"
        ),
    }.get(selected_atom_type or "", "只输出一个最小、可判定的金融语义命题。")
    return (
        base + " 本候选使用增量状态投影：先识别接近target_asof的新信息相对历史"
        "baseline改变了什么，再决定是否输出；不得把最近一篇历史报告当成当前"
        "结论。" + atom_guidance
    )


def _seed_rank(seed: int, value: str) -> str:
    return hmac.new(
        seed.to_bytes(8, "big", signed=False),
        value.encode("utf-8"),
        sha256,
    ).hexdigest()


def _select_cluster_prototypes(
    *,
    records: Sequence[PrototypeRecord],
    matrix: np.ndarray,
    members_by_cluster: Sequence[Sequence[int]],
    nodes_per_cluster: int,
    master_seed: int,
    layer_id: int,
) -> tuple[tuple[int, ...], ...]:
    record_ids = [record.document_id for record in records]
    selected_by_cluster: list[tuple[int, ...]] = []
    for cluster, raw_members in enumerate(members_by_cluster):
        member_indices = list(raw_members)
        centroid = matrix[member_indices].mean(axis=0)
        norm = float(np.linalg.norm(centroid))
        if norm <= 0:
            raise InitializerError("cluster centroid 为零")
        centroid = centroid / norm
        quality_members = [
            index
            for index in member_indices
            if np.isfinite(float(records[index].quality_score)) and float(records[index].quality_score) > 0
        ]
        if len(quality_members) < nodes_per_cluster:
            raise InitializerError(f"Layer {layer_id} cluster {cluster} 质量合格候选不足")
        similarities = matrix[quality_members] @ centroid
        best = float(similarities.max())
        candidates = [
            quality_members[position]
            for position, value in enumerate(similarities)
            if np.isclose(value, best, rtol=0.0, atol=1e-12)
        ]
        first_node_number = cluster * nodes_per_cluster + 1
        first_seed = _node_seed(
            master_seed,
            layer_id=layer_id,
            node_number=first_node_number,
        )
        first = min(
            candidates,
            key=lambda index: _seed_rank(first_seed, record_ids[index]),
        )
        selected = [first]
        if nodes_per_cluster == 2:
            remaining = [index for index in quality_members if index != first]
            distances = 1.0 - matrix[remaining] @ matrix[first]
            farthest = float(distances.max())
            complement_candidates = [
                remaining[position]
                for position, value in enumerate(distances)
                if np.isclose(value, farthest, rtol=0.0, atol=1e-12)
            ]
            complement_seed = _node_seed(
                master_seed,
                layer_id=layer_id,
                node_number=first_node_number + 1,
            )
            selected.append(
                min(
                    complement_candidates,
                    key=lambda index: _seed_rank(
                        complement_seed,
                        record_ids[index],
                    ),
                )
            )
        selected_by_cluster.append(tuple(selected))
    return tuple(selected_by_cluster)


def _layer_2_boundary_atom_types(
    *,
    records: Sequence[PrototypeRecord],
    selected_by_cluster: Sequence[Sequence[int]],
    sparse_profiles: Sequence[dict[str, Any]],
    profile_seeds: Sequence[int],
    candidate_index: int,
) -> tuple[str, ...]:
    central = tuple(str(profile["central_atom_type"]) for profile in sparse_profiles)
    boundary: list[str | None] = [None] * len(sparse_profiles)
    if candidate_index > 0:
        missing = [atom_type for atom_type in ATOM_TYPE_TO_OUTPUT_FIELD if atom_type not in set(central)]
        for atom_type in missing:
            candidates = [
                cluster
                for cluster in range(len(sparse_profiles))
                if boundary[cluster] is None and central[cluster] != atom_type
            ]
            if not candidates:
                raise InitializerError("无法为 Layer2 缺失原子类型分配边界节点")
            best = max(float(sparse_profiles[cluster]["atom_type_deviations"][atom_type]) for cluster in candidates)
            tied = [
                cluster
                for cluster in candidates
                if np.isclose(
                    float(sparse_profiles[cluster]["atom_type_deviations"][atom_type]),
                    best,
                    rtol=0.0,
                    atol=1e-12,
                )
            ]
            chosen = min(
                tied,
                key=lambda cluster: _seed_rank(
                    profile_seeds[cluster],
                    f"candidate={candidate_index}|missing={atom_type}",
                ),
            )
            boundary[chosen] = atom_type
    for cluster, profile in enumerate(sparse_profiles):
        if boundary[cluster] is not None:
            continue
        complement = str(records[selected_by_cluster[cluster][-1]].atom_type)
        if complement in ATOM_TYPE_TO_OUTPUT_FIELD and complement != central[cluster]:
            boundary[cluster] = complement
        else:
            boundary[cluster] = next(
                str(value) for value in profile["ranked_alternative_atom_types"] if str(value) != central[cluster]
            )
    resolved = tuple(str(value) for value in boundary)
    if candidate_index > 0 and set((*central, *resolved)) != set(ATOM_TYPE_TO_OUTPUT_FIELD):
        raise InitializerError("Layer2 v5 稀疏通道未覆盖全部五类目标原子")
    return resolved


def _output_item_limits(
    *,
    candidate_index: int,
    layer_id: int,
    selected_atom_type: str | None,
    allowed_output_fields: Sequence[str],
    target_atom_medians: dict[str, int],
    layer_2_type_counts: Counter[str],
    expected_nodes: int,
) -> tuple[tuple[str, int], ...]:
    if candidate_index == 0:
        return tuple()
    if layer_id == 1:
        limits = [
            (
                field,
                max(
                    1,
                    int(math.ceil(target_atom_medians[atom_type] / expected_nodes)),
                ),
            )
            for atom_type, field in ATOM_TYPE_TO_OUTPUT_FIELD.items()
        ]
        limits.append(("unresolved_conflicts", 2))
        return tuple(limits)
    if selected_atom_type is None:
        raise InitializerError("Layer2 v5 节点缺 selected_atom_type")
    assigned = int(layer_2_type_counts[selected_atom_type])
    if assigned <= 0:
        raise InitializerError("Layer2 v5 原子类型节点计数非法")
    field = ATOM_TYPE_TO_OUTPUT_FIELD[selected_atom_type]
    limits = [
        (
            field,
            max(1, int(math.ceil(target_atom_medians[selected_atom_type] / assigned))),
        )
    ]
    if "unresolved_conflicts" in allowed_output_fields:
        limits.append(("unresolved_conflicts", 2))
    return tuple(limits)


def _initialize_layer(
    cfg: ProjectConfig,
    *,
    records: Sequence[PrototypeRecord],
    layer_id: int,
    master_seed: int,
    initializer_version: str,
    candidate_index: int,
    target_atom_medians: dict[str, int],
) -> tuple[
    tuple[NodeContext, ...],
    dict[str, Any],
    tuple[tuple[float, ...], ...],
]:
    cluster_count = int(cfg.get(f"initializer.layer_{layer_id}.cluster_count"))
    nodes_per_cluster = 1 if layer_id == 1 else int(cfg.get("initializer.layer_2.subprototypes_per_cluster"))
    expected_nodes = int(cfg.get("network.nodes_per_layer"))
    if cluster_count * nodes_per_cluster != expected_nodes:
        raise InitializerError("cluster_count × nodes_per_cluster 必须等于 nodes_per_layer")
    if len(records) < expected_nodes:
        raise InitializerError(f"Layer {layer_id} prototype 数少于 {expected_nodes}")
    raw_matrix = _vectors(records)
    matrix, residualization = _residualized_vectors(
        records,
        raw_matrix,
        remove_components=int(cfg.get(f"initializer.layer_{layer_id}.remove_global_common_components")),
    )
    record_ids = [record.document_id for record in records]
    first_seed = _node_seed(
        master_seed,
        layer_id=layer_id,
        node_number=1,
    )
    first = min(
        range(len(records)),
        key=lambda idx: _seed_rank(first_seed, record_ids[idx]),
    )
    centers = [first]
    while len(centers) < cluster_count:
        similarities = matrix @ matrix[centers].T
        distance_to_closest = 1.0 - similarities.max(axis=1)
        distance_to_closest[centers] = -1.0
        maximum = float(distance_to_closest.max())
        candidates = np.flatnonzero(
            np.isclose(
                distance_to_closest,
                maximum,
                rtol=0.0,
                atol=1e-12,
            )
        ).tolist()
        node_number = len(centers) * nodes_per_cluster + 1
        seed = _node_seed(
            master_seed,
            layer_id=layer_id,
            node_number=node_number,
        )
        centers.append(min(candidates, key=lambda idx: _seed_rank(seed, record_ids[idx])))

    center_matrix = matrix[centers]
    assignment = np.full(len(records), -1, dtype=np.int64)
    for cluster, center_index in enumerate(centers):
        assignment[center_index] = cluster

    # Layer2 每个能力簇必须至少有两个不同候选，避免同一原型复制成一对节点。
    for cluster in range(cluster_count):
        while int(np.count_nonzero(assignment == cluster)) < nodes_per_cluster:
            unassigned = np.flatnonzero(assignment < 0).tolist()
            if not unassigned:
                raise InitializerError("无法为能力簇分配足够互补候选")
            scores = matrix[unassigned] @ center_matrix[cluster]
            best = float(scores.max())
            candidates = [
                unassigned[position]
                for position, value in enumerate(scores)
                if np.isclose(value, best, rtol=0.0, atol=1e-12)
            ]
            seed = _node_seed(
                master_seed,
                layer_id=layer_id,
                node_number=cluster * nodes_per_cluster + 2,
            )
            selected = min(
                candidates,
                key=lambda idx: _seed_rank(seed, record_ids[idx]),
            )
            assignment[selected] = cluster
    for index in np.flatnonzero(assignment < 0).tolist():
        assignment[index] = int(np.argmax(matrix[index] @ center_matrix.T))

    members_by_cluster = tuple(
        tuple(np.flatnonzero(assignment == cluster).tolist()) for cluster in range(cluster_count)
    )
    if any(not values for values in members_by_cluster):
        raise InitializerError(f"Layer {layer_id} 产生空 cluster")
    profile_seeds = tuple(
        _node_seed(
            master_seed,
            layer_id=layer_id,
            node_number=cluster * nodes_per_cluster + 1,
        )
        for cluster in range(cluster_count)
    )
    capability_profiles = _contrastive_capability_profiles(
        records,
        members_by_cluster,
        seeds=profile_seeds,
        exclusive_count=(1 if layer_id == 1 else 2),
    )
    sparse_channel_profiles = (
        _layer_2_sparse_channel_profiles(
            records,
            members_by_cluster,
            seeds=profile_seeds,
        )
        if layer_id == 2
        else tuple()
    )

    selected_by_cluster = _select_cluster_prototypes(
        records=records,
        matrix=matrix,
        members_by_cluster=members_by_cluster,
        nodes_per_cluster=nodes_per_cluster,
        master_seed=master_seed,
        layer_id=layer_id,
    )
    boundary_atom_types = (
        _layer_2_boundary_atom_types(
            records=records,
            selected_by_cluster=selected_by_cluster,
            sparse_profiles=sparse_channel_profiles,
            profile_seeds=profile_seeds,
            candidate_index=candidate_index,
        )
        if layer_id == 2
        else tuple()
    )
    layer_2_assigned_types: list[str] = []
    if layer_id == 2:
        for cluster, profile in enumerate(sparse_channel_profiles):
            layer_2_assigned_types.extend((str(profile["central_atom_type"]), boundary_atom_types[cluster]))
    layer_2_type_counts = Counter(layer_2_assigned_types)

    contexts: list[NodeContext] = []
    beta: list[tuple[float, ...]] = []
    cluster_manifest: list[dict[str, Any]] = []
    projection_version = (
        "global_contrastive_sparse_channel_projection.v4"
        if candidate_index == 0
        else "global_contrastive_sparse_capacity_projection.v5"
    )
    prompt_template_version = "node_prompt_template.v1" if candidate_index == 0 else "node_prompt_template.v2"
    for cluster in range(cluster_count):
        member_indices = list(members_by_cluster[cluster])
        centroid = matrix[member_indices].mean(axis=0)
        norm = float(np.linalg.norm(centroid))
        if norm <= 0:
            raise InitializerError("cluster centroid 为零")
        centroid = centroid / norm
        first_node_number = cluster * nodes_per_cluster + 1
        selected_prototypes = selected_by_cluster[cluster]
        capability_profile = capability_profiles[cluster]
        sparse_channel_profile = sparse_channel_profiles[cluster] if layer_id == 2 else None
        boundary_atom_type = boundary_atom_types[cluster] if layer_id == 2 else None
        cluster_nodes: list[dict[str, Any]] = []
        for offset, prototype_index in enumerate(selected_prototypes):
            node_number = first_node_number + offset
            seed = _node_seed(
                master_seed,
                layer_id=layer_id,
                node_number=node_number,
            )
            prototype = records[prototype_index]
            node_id = f"layer{layer_id}_node{node_number:02d}"
            if sparse_channel_profile is None:
                allowed_output_fields = OUTPUT_ARRAY_FIELDS
                selected_atom_type = None
            elif offset == 0:
                selected_atom_type = str(sparse_channel_profile["central_atom_type"])
                allowed_output_fields = (ATOM_TYPE_TO_OUTPUT_FIELD[selected_atom_type],)
            else:
                selected_atom_type = boundary_atom_type
                if selected_atom_type is None:
                    raise InitializerError("Layer2 边界通道未初始化")
                allowed_output_fields = (
                    ATOM_TYPE_TO_OUTPUT_FIELD[selected_atom_type],
                    "unresolved_conflicts",
                )
            output_item_limits = _output_item_limits(
                candidate_index=candidate_index,
                layer_id=layer_id,
                selected_atom_type=selected_atom_type,
                allowed_output_fields=allowed_output_fields,
                target_atom_medians=target_atom_medians,
                layer_2_type_counts=layer_2_type_counts,
                expected_nodes=expected_nodes,
            )
            context = NodeContext(
                layer_id=layer_id,
                node_id=node_id,
                node_seed=seed,
                immutable_contract=IMMUTABLE_CONTRACT,
                prototype_context=_capability_context(
                    records,
                    member_indices,
                    selection_role=("central" if offset == 0 else "boundary"),
                    profile=capability_profile,
                    candidate_index=candidate_index,
                    selected_atom_type=selected_atom_type,
                ),
                learned_rules=tuple(),
                prototype_document_ids=(prototype.document_id,),
                cluster_size=len(member_indices),
                allowed_output_fields=allowed_output_fields,
                prompt_template_version=prompt_template_version,
                output_item_limits=output_item_limits,
            )
            contexts.append(context)
            cluster_nodes.append(
                {
                    "node_id": node_id,
                    "node_seed": seed,
                    "selection_role": ("centroid_medoid" if offset == 0 else "farthest_quality_medoid"),
                    "prototype_document_ids": [prototype.document_id],
                    "prototype_text_hash": _hash_text(prototype.representation_text),
                    "capability_context_hash": _hash_text(context.prototype_context),
                    "sparse_output_channel": {
                        "version": (
                            "train_atom_type_exclusive_mask.v1"
                            if candidate_index == 0
                            else "train_atom_type_complete_capacity_mask.v2"
                        ),
                        "selected_atom_type": selected_atom_type,
                        "allowed_output_fields": list(context.allowed_output_fields),
                        "output_item_limits": {field: limit for field, limit in context.output_item_limits},
                    },
                    "prompt_hash": _hash_text(context.render_prompt(initializer_version=initializer_version)),
                }
            )
        beta.append(tuple(float(value) for value in centroid))
        cluster_manifest.append(
            {
                "head_id": (f"H{cluster + 1:02d}" if layer_id == 2 else None),
                "cluster_size": len(member_indices),
                "centroid_hash": _hash_text(_canonical_json([float(value) for value in centroid])),
                "capability_projection_version": (projection_version),
                "capability_profile": {key: list(values) for key, values in capability_profile.items()},
                "sparse_output_channel_profile": (
                    {
                        key: (list(value) if isinstance(value, tuple) else value)
                        for key, value in sparse_channel_profile.items()
                    }
                    if sparse_channel_profile is not None
                    else None
                ),
                "nodes": cluster_nodes,
            }
        )
    return (
        tuple(contexts),
        {
            "layer_id": layer_id,
            "record_count": len(records),
            "vector_dimension": int(matrix.shape[1]),
            "cluster_count": cluster_count,
            "nodes_per_cluster": nodes_per_cluster,
            "residualization": residualization,
            "clusters": cluster_manifest,
        },
        tuple(beta if layer_id == 2 else ()),
    )
