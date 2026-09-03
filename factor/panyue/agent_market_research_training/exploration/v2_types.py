"""v2 workflow 的不可变数据合同。"""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
from typing import Any


@dataclass(frozen=True)
class V2WindowSpec:
    window_id: str
    phase: str
    target_month: str
    context_start: str
    context_end: str
    target_start: str
    target_end: str
    skipped: bool = False
    skip_reason: str | None = None
    backward_mode: str = "enabled"

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass(frozen=True)
class V2ContextRecord:
    channel: str
    ann_date: str
    biz_date: str
    document_id_hash: str
    topic_code: str
    content_hash: str
    text: str
    estimated_tokens: int
    source_estimated_tokens: int
    truncated: bool

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass(frozen=True)
class V2PublicInputView:
    schema_version: str
    window: V2WindowSpec
    channels: dict[str, tuple[V2ContextRecord, ...]]
    channel_estimated_tokens: dict[str, int]
    coverage_gaps: tuple[str, ...]
    dataset_hash: str
    payload_hash: str

    def to_dict(self) -> dict[str, Any]:
        return {
            "schema_version": self.schema_version,
            "window": self.window.to_dict(),
            "channels": {
                key: [record.to_dict() for record in records]
                for key, records in self.channels.items()
            },
            "channel_estimated_tokens": dict(self.channel_estimated_tokens),
            "coverage_gaps": list(self.coverage_gaps),
            "dataset_hash": self.dataset_hash,
            "payload_hash": self.payload_hash,
        }


@dataclass(frozen=True)
class V2TeacherAtom:
    atom_id: str
    section: str
    atom_type: str
    text: str
    standardized_concept: str

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass(frozen=True)
class V2TeacherReport:
    document_id_hash: str
    publish_ts: str
    source_schema: str
    source_payload_hash: str
    source_record_hash: str
    report_text: str
    atoms: tuple[V2TeacherAtom, ...]

    def to_dict(self) -> dict[str, Any]:
        return {
            **asdict(self),
            "atoms": [atom.to_dict() for atom in self.atoms],
        }


@dataclass(frozen=True)
class V2WindowTeacherPack:
    schema_version: str
    window_id: str
    reports: tuple[V2TeacherReport, ...]
    migration_manifest_hash: str
    payload_hash: str

    def to_dict(self) -> dict[str, Any]:
        return {
            "schema_version": self.schema_version,
            "window_id": self.window_id,
            "reports": [report.to_dict() for report in self.reports],
            "migration_manifest_hash": self.migration_manifest_hash,
            "payload_hash": self.payload_hash,
        }


@dataclass(frozen=True)
class V2NodePromptState:
    node_id: str
    node_kind: str
    operator_id: str | None
    learned_rules: tuple[str, ...]
    prompt_hash: str

    def to_dict(self) -> dict[str, Any]:
        return {
            **asdict(self),
            "learned_rules": list(self.learned_rules),
        }


@dataclass(frozen=True)
class V2PromptState:
    schema_version: str
    nodes: tuple[V2NodePromptState, ...]
    agents_profile_hash: str
    template_hash: str
    context_hash: str

    def by_id(self) -> dict[str, V2NodePromptState]:
        return {node.node_id: node for node in self.nodes}

    def to_dict(self) -> dict[str, Any]:
        return {
            "schema_version": self.schema_version,
            "nodes": [node.to_dict() for node in self.nodes],
            "agents_profile_hash": self.agents_profile_hash,
            "template_hash": self.template_hash,
            "context_hash": self.context_hash,
        }


@dataclass(frozen=True)
class V2SemanticOutput:
    node_id: str
    operator_id: str
    evidence: tuple[dict[str, Any], ...]
    conflicts: tuple[dict[str, Any], ...]
    causal_links: tuple[dict[str, Any], ...]
    conclusions: tuple[dict[str, Any], ...]
    unknowns: tuple[str, ...]
    cited_document_hashes: tuple[str, ...]
    raw_payload: dict[str, Any]
    output_hash: str

    def to_dict(self) -> dict[str, Any]:
        return {
            **asdict(self),
            "evidence": list(self.evidence),
            "conflicts": list(self.conflicts),
            "causal_links": list(self.causal_links),
            "conclusions": list(self.conclusions),
            "unknowns": list(self.unknowns),
            "cited_document_hashes": list(self.cited_document_hashes),
        }


@dataclass(frozen=True)
class V2GenerationOutput:
    node_id: str
    beta_text: str
    alpha_text: str
    evidence_refs: tuple[str, ...]
    semantic_node_ids: tuple[str, ...]
    invalidation_conditions: tuple[str, ...]
    unresolved_residual: tuple[str, ...]
    raw_payload: dict[str, Any]
    output_hash: str

    @property
    def combined_text(self) -> str:
        return f"Beta机制：{self.beta_text}\nAlpha结论：{self.alpha_text}"

    def to_dict(self) -> dict[str, Any]:
        return {
            **asdict(self),
            "evidence_refs": list(self.evidence_refs),
            "semantic_node_ids": list(self.semantic_node_ids),
            "invalidation_conditions": list(self.invalidation_conditions),
            "unresolved_residual": list(self.unresolved_residual),
            "combined_text": self.combined_text,
        }


@dataclass(frozen=True)
class V2ResidualItem:
    atom_id: str
    section: str
    atom_type: str
    nearest_head_id: str
    distance: float
    text: str
    standardized_concept: str

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass(frozen=True)
class V2RichLossBundle:
    schema_version: str
    window_id: str
    semantic_mse: dict[str, Any]
    residual_items: tuple[V2ResidualItem, ...]
    alpha_correlation_matrix: tuple[tuple[float, ...], ...]
    beta_correlation_matrix: tuple[tuple[float, ...], ...]
    attribution: dict[str, Any]
    component_losses: dict[str, float]
    total_loss: float
    payload_hash: str

    def backward_view(self) -> dict[str, Any]:
        """Backward 明确排除 total_loss。"""

        return {
            "schema_version": self.schema_version,
            "window_id": self.window_id,
            "semantic_mse": self.semantic_mse,
            "residual_items": [item.to_dict() for item in self.residual_items],
            "alpha_correlation_matrix": [list(row) for row in self.alpha_correlation_matrix],
            "beta_correlation_matrix": [list(row) for row in self.beta_correlation_matrix],
            "attribution": self.attribution,
            "component_losses": dict(self.component_losses),
            "payload_hash": self.payload_hash,
        }

    def to_dict(self) -> dict[str, Any]:
        return {**self.backward_view(), "total_loss": self.total_loss}


@dataclass(frozen=True)
class V2NodeDirection:
    node_id: str
    diagnosis: str
    preserve_behaviors: tuple[str, ...]
    missing_capabilities: tuple[str, ...]
    redundant_with_nodes: tuple[str, ...]
    desired_semantic_delta: str
    evidence_atom_ids: tuple[str, ...]
    proposed_prompt_patch: str
    confidence: float
    diagnostic_only: bool
    output_hash: str

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass(frozen=True)
class V2WindowTrace:
    window: V2WindowSpec
    prompt_start_hash: str
    prompt_end_hash: str
    semantic_outputs: tuple[V2SemanticOutput, ...] = field(default_factory=tuple)
    generation_outputs: tuple[V2GenerationOutput, ...] = field(default_factory=tuple)
    rich_loss: V2RichLossBundle | None = None
    directions: tuple[V2NodeDirection, ...] = field(default_factory=tuple)
    applied_patch_count: int = 0
    model_call_count: int = 0
    trace_hash: str = ""

    def to_dict(self) -> dict[str, Any]:
        return {
            "window": self.window.to_dict(),
            "prompt_start_hash": self.prompt_start_hash,
            "prompt_end_hash": self.prompt_end_hash,
            "semantic_outputs": [item.to_dict() for item in self.semantic_outputs],
            "generation_outputs": [item.to_dict() for item in self.generation_outputs],
            "rich_loss": None if self.rich_loss is None else self.rich_loss.to_dict(),
            "directions": [item.to_dict() for item in self.directions],
            "applied_patch_count": self.applied_patch_count,
            "model_call_count": self.model_call_count,
            "trace_hash": self.trace_hash,
        }
