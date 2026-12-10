"""v4 Skill Bundle 网络的不可变领域对象。"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any


class V4ContractError(ValueError):
    """v4 领域对象违反冻结 shape、PIT 或可见性合同。"""


@dataclass(frozen=True)
class V4WindowSpec:
    window_id: str
    target_start: str
    target_end_exclusive: str
    history_start: str
    phase: str


@dataclass(frozen=True)
class V4TensorCell:
    topic_code: str
    report_no: int
    document_id: str
    ann_date: str
    body: str
    summary: str
    body_hash: str
    summary_hash: str


@dataclass(frozen=True)
class V4FeatureTensor:
    window: V4WindowSpec
    topic_axis: tuple[str, ...]
    cells: tuple[V4TensorCell, ...]
    mask: tuple[tuple[int, ...], ...]
    shape: tuple[int, int, int]
    tensor_hash: str
    unknown_content_hashes: tuple[str, ...] = ()


@dataclass(frozen=True)
class V4TargetCell:
    topic_code: str
    document_id: str
    ann_date: str
    body: str
    summary: str
    body_hash: str
    summary_hash: str


@dataclass(frozen=True)
class V4TargetTensor:
    window: V4WindowSpec
    topic_axis: tuple[str, ...]
    cells: tuple[V4TargetCell, ...]
    mask: tuple[int, ...]
    shape: tuple[int, int, int]
    tensor_hash: str


@dataclass(frozen=True)
class V4UnknownDocument:
    document_id: str
    ann_date: str
    biz_date: str
    title: str
    body: str
    summary: str
    unknown_reason: str
    content_hash: str
    registry_version: str


@dataclass(frozen=True)
class V4SkillBundle:
    node_id: str
    layer: str
    node_seed: str
    role_contract: str
    method_block: str
    operator_prototype: str
    beta_binding: str | None
    references: tuple[tuple[str, str], ...]
    scripts: tuple[tuple[str, str], ...]
    templates: tuple[tuple[str, str], ...]
    bundle_hash: str


@dataclass(frozen=True)
class V4InvocationCoverage:
    event_count: int = 0
    tool_counts: tuple[tuple[str, int], ...] = ()
    topic_codes: tuple[str, ...] = ()
    returned_document_ids: tuple[str, ...] = ()
    content_document_ids: tuple[str, ...] = ()
    cell_keys: tuple[str, ...] = ()
    coverage_hash: str = ""


@dataclass(frozen=True)
class V4Invocation:
    call_id: str
    node_id: str
    model_role: str
    payload: dict[str, Any]
    request_hash: str
    response_hash: str
    cache_hit: bool
    physical_turns: int
    tool_calls: int
    logical_session_id: str = ""
    topic_shards: int = 0
    retry_attempts: int = 0
    input_tokens: int = 0
    output_tokens: int = 0
    coverage: V4InvocationCoverage = field(default_factory=V4InvocationCoverage)


@dataclass(frozen=True)
class V4Claim:
    claim: str
    evidence_hashes: tuple[str, ...]
    evidence_provenance: str
    confidence: float


@dataclass(frozen=True)
class V4WorkflowView:
    node_id: str
    topic_code: str
    analysis: str
    claims: tuple[V4Claim, ...]
    response_hash: str


@dataclass(frozen=True)
class V4BetaView:
    node_id: str
    topic_code: str
    conflict: str
    opposing_forces: tuple[str, str]
    invalidation: str
    workflow_refs: tuple[str, ...]
    evidence_hashes: tuple[str, ...]
    response_hash: str


@dataclass(frozen=True)
class V4AlphaReport:
    node_id: str
    beta_node_id: str
    topic_code: str
    title: str
    report: str
    claims: tuple[V4Claim, ...]
    response_hash: str


@dataclass(frozen=True)
class V4NodeCoverage:
    node_id: str
    activation_count: int
    event_count: int
    tool_counts: tuple[tuple[str, int], ...]
    topic_codes: tuple[str, ...]
    returned_document_ids: tuple[str, ...]
    content_document_ids: tuple[str, ...]
    cell_keys: tuple[str, ...]
    coverage_hash: str


@dataclass(frozen=True)
class V4PassResult:
    pass_kind: str
    workflow: tuple[V4WorkflowView, ...]
    beta: tuple[V4BetaView, ...]
    alpha: tuple[V4AlphaReport, ...]
    bundle_hashes: tuple[tuple[str, str], ...]
    barrier_hashes: tuple[tuple[str, str], ...]
    logical_sessions: int
    physical_turns: int
    tool_calls: int
    topic_shards: int
    retry_attempts: int
    input_tokens: int
    output_tokens: int
    coverage_by_node: tuple[V4NodeCoverage, ...]


@dataclass(frozen=True)
class V4RichLossAtom:
    atom_id: str
    window_id: str
    topic_code: str
    source_loss: str
    target_node_ids: tuple[str, ...]
    observed_gap: str
    desired_delta: str
    preserve_requirement: str
    evidence_hashes: tuple[str, ...]
    severity: float
    confidence: float
    suggested_slot: str
    workflow_broadcast: bool


@dataclass(frozen=True)
class V4AlphaLossPoint:
    topic_code: str
    node_id: str
    distance: float
    squared_distance: float


@dataclass(frozen=True)
class V4ReactionLossPoint:
    topic_code: str
    distance: float


@dataclass(frozen=True)
class V4BetaOverlapPoint:
    topic_code: str
    left_node_id: str
    right_node_id: str
    overlap: float


@dataclass(frozen=True)
class V4TopicLossDetail:
    topic_code: str
    semantic_mse: float
    reaction: float
    beta_correlation: float
    total: float


@dataclass(frozen=True)
class V4HeadLossDetail:
    node_id: str
    loss_name: str
    value: float


@dataclass(frozen=True)
class V4BetaPairLossDetail:
    left_node_id: str
    right_node_id: str
    overlap: float


@dataclass(frozen=True)
class V4LossResult:
    semantic_mse: float
    reaction: float
    beta_correlation: float
    total: float
    atoms: tuple[V4RichLossAtom, ...]
    evaluator_hashes: tuple[str, ...]
    evaluated_topics: tuple[str, ...]
    excluded_unknown_claims: int
    alpha_loss_points: tuple[V4AlphaLossPoint, ...]
    reaction_loss_points: tuple[V4ReactionLossPoint, ...]
    beta_overlap_points: tuple[V4BetaOverlapPoint, ...]
    topic_losses: tuple[V4TopicLossDetail, ...]
    alpha_head_losses: tuple[V4HeadLossDetail, ...]
    beta_head_losses: tuple[V4HeadLossDetail, ...]
    beta_pair_losses: tuple[V4BetaPairLossDetail, ...]


@dataclass(frozen=True)
class V4SkillBundlePatch:
    node_id: str
    base_bundle_hash: str
    method_block: str
    references: tuple[tuple[str, str], ...]
    scripts: tuple[tuple[str, str], ...]
    templates: tuple[tuple[str, str], ...]
    consumed_atom_ids: tuple[str, ...]
    optimizer_response_hash: str


@dataclass(frozen=True)
class V4StepResult:
    committed: bool
    previous_bundle_hashes: tuple[tuple[str, str], ...]
    next_bundle_hashes: tuple[tuple[str, str], ...]
    patch_hashes: tuple[tuple[str, str], ...]
    rejected_nodes: tuple[tuple[str, str], ...]
    checkpoint_path: str | None
    checkpoint_hash: str | None


@dataclass(frozen=True)
class V4WindowResult:
    window: V4WindowSpec
    student: V4PassResult
    target: V4PassResult | None
    loss: V4LossResult | None
    step: V4StepResult | None
    status: str


__all__ = [
    "V4AlphaReport",
    "V4AlphaLossPoint",
    "V4BetaOverlapPoint",
    "V4BetaPairLossDetail",
    "V4BetaView",
    "V4Claim",
    "V4ContractError",
    "V4FeatureTensor",
    "V4HeadLossDetail",
    "V4Invocation",
    "V4InvocationCoverage",
    "V4LossResult",
    "V4NodeCoverage",
    "V4PassResult",
    "V4RichLossAtom",
    "V4ReactionLossPoint",
    "V4SkillBundle",
    "V4SkillBundlePatch",
    "V4StepResult",
    "V4TargetCell",
    "V4TargetTensor",
    "V4TopicLossDetail",
    "V4TensorCell",
    "V4UnknownDocument",
    "V4WindowResult",
    "V4WindowSpec",
    "V4WorkflowView",
]
