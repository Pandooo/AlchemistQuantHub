"""SPEC v3.1.0 的不可变数据、Prompt、Forward、Loss、Backward 与 RuleFusion 合同。"""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
from typing import Any


@dataclass(frozen=True)
class V3WindowSpec:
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
class V3ContextRecord:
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
class V3PublicInputView:
    schema_version: str
    window: V3WindowSpec
    channels: dict[str, tuple[V3ContextRecord, ...]]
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
class V3TeacherAtom:
    atom_id: str
    document_id_hash: str
    topic_codes: tuple[str, ...]
    section: str
    atom_type: str
    text: str
    standardized_concept: str

    def to_dict(self) -> dict[str, Any]:
        return {**asdict(self), "topic_codes": list(self.topic_codes)}


@dataclass(frozen=True)
class V3TeacherReport:
    document_id_hash: str
    publish_ts: str
    topic_codes: tuple[str, ...]
    source_schema: str
    source_payload_hash: str
    source_record_hash: str
    report_text: str
    feature_pack: dict[str, Any]
    atoms: tuple[V3TeacherAtom, ...]

    def to_dict(self) -> dict[str, Any]:
        return {
            **asdict(self),
            "topic_codes": list(self.topic_codes),
            "feature_pack": dict(self.feature_pack),
            "atoms": [atom.to_dict() for atom in self.atoms],
        }


@dataclass(frozen=True)
class V3WindowTeacherPack:
    schema_version: str
    window_id: str
    reports: tuple[V3TeacherReport, ...]
    source_manifest_hash: str
    payload_hash: str

    def to_dict(self) -> dict[str, Any]:
        return {
            "schema_version": self.schema_version,
            "window_id": self.window_id,
            "reports": [report.to_dict() for report in self.reports],
            "source_manifest_hash": self.source_manifest_hash,
            "payload_hash": self.payload_hash,
        }


@dataclass(frozen=True)
class V3MethodRule:
    information_structure: str
    operation: str
    evidence_inference_boundary: str
    invalidation: str
    rule_hash: str

    @property
    def rendered(self) -> str:
        return (
            f"当遇到{self.information_structure}，应{self.operation}；"
            f"证据与推断边界：{self.evidence_inference_boundary}；"
            f"失效条件：{self.invalidation}。"
        )

    def to_dict(self) -> dict[str, Any]:
        return {**asdict(self), "rendered": self.rendered}


@dataclass(frozen=True)
class V3NodePromptState:
    node_id: str
    node_kind: str
    operator_id: str | None
    learned_rules: tuple[V3MethodRule, ...]
    rendered_prompt: str
    prompt_hash: str

    def to_dict(self) -> dict[str, Any]:
        return {
            **asdict(self),
            "learned_rules": [rule.to_dict() for rule in self.learned_rules],
        }


@dataclass(frozen=True)
class V3PromptState:
    schema_version: str
    nodes: tuple[V3NodePromptState, ...]
    agents_profile_hash: str
    template_hash: str
    context_hash: str

    def by_id(self) -> dict[str, V3NodePromptState]:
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
class V3WorkflowOutput:
    node_id: str
    operator_id: str
    evidence: tuple[dict[str, Any], ...]
    causal_chains: tuple[dict[str, Any], ...]
    conflicts: tuple[dict[str, Any], ...]
    counter_evidence: tuple[dict[str, Any], ...]
    uncertainties: tuple[dict[str, Any], ...]
    conclusions: tuple[dict[str, Any], ...]
    style_blueprint: dict[str, Any]
    source_document_hashes: tuple[str, ...]
    tool_ledger: tuple[dict[str, Any], ...]
    source_prompt_hash: str
    raw_payload: dict[str, Any]
    output_hash: str

    def to_dict(self) -> dict[str, Any]:
        return {
            **asdict(self),
            "evidence": list(self.evidence),
            "causal_chains": list(self.causal_chains),
            "conflicts": list(self.conflicts),
            "counter_evidence": list(self.counter_evidence),
            "uncertainties": list(self.uncertainties),
            "conclusions": list(self.conclusions),
            "source_document_hashes": list(self.source_document_hashes),
            "tool_ledger": list(self.tool_ledger),
        }


@dataclass(frozen=True)
class V3VisibleBlock:
    anonymous_block_id: str
    block_kind: str
    text: str
    content_hash: str

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass(frozen=True)
class V3PrivateBlockAudit:
    anonymous_block_id: str
    source_node_ids: tuple[str, ...]
    source_prompt_hashes: tuple[str, ...]
    source_document_hashes: tuple[str, ...]
    tool_ledger_hashes: tuple[str, ...]
    content_hash: str
    downstream_attribution: tuple[str, ...] = field(default_factory=tuple)

    def to_dict(self) -> dict[str, Any]:
        return {
            **asdict(self),
            "source_node_ids": list(self.source_node_ids),
            "source_prompt_hashes": list(self.source_prompt_hashes),
            "source_document_hashes": list(self.source_document_hashes),
            "tool_ledger_hashes": list(self.tool_ledger_hashes),
            "downstream_attribution": list(self.downstream_attribution),
        }


@dataclass(frozen=True)
class V3FusionBundle:
    schema_version: str
    visible_blocks: dict[str, tuple[V3VisibleBlock, ...]]
    private_sidecar: tuple[V3PrivateBlockAudit, ...]
    source_block_count: int
    duplicate_count: int
    retained_count: int
    truncated_count: int
    dropped_content_hashes: tuple[str, ...]
    visible_payload_hash: str
    sidecar_hash: str
    bundle_hash: str

    def model_visible_payload(self) -> dict[str, Any]:
        return {
            "schema_version": self.schema_version,
            **{
                key: [
                    {
                        "anonymous_block_id": block.anonymous_block_id,
                        "text": block.text,
                    }
                    for block in blocks
                ]
                for key, blocks in self.visible_blocks.items()
            },
            "payload_hash": self.visible_payload_hash,
        }

    def to_dict(self) -> dict[str, Any]:
        return {
            "schema_version": self.schema_version,
            "model_visible_payload": self.model_visible_payload(),
            "private_sidecar": [item.to_dict() for item in self.private_sidecar],
            "source_block_count": self.source_block_count,
            "duplicate_count": self.duplicate_count,
            "retained_count": self.retained_count,
            "truncated_count": self.truncated_count,
            "dropped_content_hashes": list(self.dropped_content_hashes),
            "visible_payload_hash": self.visible_payload_hash,
            "sidecar_hash": self.sidecar_hash,
            "bundle_hash": self.bundle_hash,
        }


@dataclass(frozen=True)
class V3ClaimAttribution:
    claim_id: str
    claim_text: str
    evidence_refs: tuple[str, ...]
    causal_refs: tuple[str, ...]
    conflict_refs: tuple[str, ...]

    def to_dict(self) -> dict[str, Any]:
        return {
            **asdict(self),
            "evidence_refs": list(self.evidence_refs),
            "causal_refs": list(self.causal_refs),
            "conflict_refs": list(self.conflict_refs),
        }


@dataclass(frozen=True)
class V3AlphaOutput:
    node_id: str
    report_text: str
    evidence_refs: tuple[str, ...]
    causal_refs: tuple[str, ...]
    conflict_refs: tuple[str, ...]
    style_profile: dict[str, str]
    anonymous_block_refs: tuple[str, ...]
    claim_attribution: tuple[V3ClaimAttribution, ...]
    invalidation_conditions: tuple[str, ...]
    unresolved_questions: tuple[str, ...]
    audit_metadata: dict[str, Any]
    raw_payload: dict[str, Any]
    output_hash: str

    def to_dict(self) -> dict[str, Any]:
        return {
            **asdict(self),
            "evidence_refs": list(self.evidence_refs),
            "causal_refs": list(self.causal_refs),
            "conflict_refs": list(self.conflict_refs),
            "anonymous_block_refs": list(self.anonymous_block_refs),
            "claim_attribution": [item.to_dict() for item in self.claim_attribution],
            "invalidation_conditions": list(self.invalidation_conditions),
            "unresolved_questions": list(self.unresolved_questions),
        }


@dataclass(frozen=True)
class V3BetaConflict:
    conflict_id: str
    conflict_text: str
    force_a: str
    force_b: str
    binding_constraint: str
    transmission_path: str
    horizon: str
    invalidation_conditions: tuple[str, ...]
    uncertainty: str
    alpha_claim_refs: tuple[str, ...]

    def to_dict(self) -> dict[str, Any]:
        return {
            **asdict(self),
            "invalidation_conditions": list(self.invalidation_conditions),
            "alpha_claim_refs": list(self.alpha_claim_refs),
        }


@dataclass(frozen=True)
class V3BetaOutput:
    node_id: str
    conflicts: tuple[V3BetaConflict, ...]
    audit_metadata: dict[str, Any]
    raw_payload: dict[str, Any]
    output_hash: str

    def to_dict(self) -> dict[str, Any]:
        return {
            **asdict(self),
            "conflicts": [item.to_dict() for item in self.conflicts],
        }


@dataclass(frozen=True)
class V3BarrierTrace:
    stage: str
    expected_count: int
    submitted_count: int
    succeeded_count: int
    failed_count: int
    max_observed_concurrency: int
    node_ids: tuple[str, ...]

    def to_dict(self) -> dict[str, Any]:
        return {**asdict(self), "node_ids": list(self.node_ids)}


@dataclass(frozen=True)
class V3ForwardResult:
    schema_version: str
    run_identity: str
    window_id: str
    workflow_outputs: tuple[V3WorkflowOutput, ...]
    fusion: V3FusionBundle
    alpha_outputs: tuple[V3AlphaOutput, ...]
    alpha_identity_sidecar: tuple[dict[str, Any], ...]
    beta_output: V3BetaOutput
    barrier_traces: tuple[V3BarrierTrace, ...]
    invocation_summaries: tuple[dict[str, Any], ...]
    logical_call_count: int
    cache_hit_count: int
    output_hash: str

    def to_dict(self) -> dict[str, Any]:
        return {
            "schema_version": self.schema_version,
            "run_identity": self.run_identity,
            "window_id": self.window_id,
            "workflow_outputs": [item.to_dict() for item in self.workflow_outputs],
            "fusion": self.fusion.to_dict(),
            "alpha_outputs": [item.to_dict() for item in self.alpha_outputs],
            "alpha_identity_sidecar": [
                dict(item) for item in self.alpha_identity_sidecar
            ],
            "beta_output": self.beta_output.to_dict(),
            "barrier_traces": [item.to_dict() for item in self.barrier_traces],
            "invocation_summaries": [
                dict(item) for item in self.invocation_summaries
            ],
            "logical_call_count": self.logical_call_count,
            "cache_hit_count": self.cache_hit_count,
            "output_hash": self.output_hash,
        }


@dataclass(frozen=True)
class V3ReactionAtomResult:
    atom_id: str
    alpha_weights: tuple[float, ...]
    beta_weights: tuple[float, ...]
    nearest_alpha_id: str
    nearest_beta_id: str
    alpha_only_residual: float
    joint_residual: float
    beta_marginal_improvement: float
    fully_uncovered: bool
    solver_status: str
    solver_iterations: int
    kkt_error: float

    def to_dict(self) -> dict[str, Any]:
        return {
            **asdict(self),
            "alpha_weights": list(self.alpha_weights),
            "beta_weights": list(self.beta_weights),
        }


@dataclass(frozen=True)
class V3RichLossBundle:
    schema_version: str
    window_id: str
    alpha_precision: dict[str, Any]
    reaction: dict[str, Any]
    diversity: dict[str, Any]
    reaction_atoms: tuple[V3ReactionAtomResult, ...]
    attribution: dict[str, Any]
    component_losses: dict[str, float]
    total_loss: float
    payload_hash: str

    def backward_view(self) -> dict[str, Any]:
        return {
            "schema_version": self.schema_version,
            "window_id": self.window_id,
            "alpha_precision": self.alpha_precision,
            "reaction": self.reaction,
            "diversity": self.diversity,
            "reaction_atoms": [item.to_dict() for item in self.reaction_atoms],
            "attribution": self.attribution,
            "component_losses": dict(self.component_losses),
            "payload_hash": self.payload_hash,
        }

    def to_dict(self) -> dict[str, Any]:
        return {**self.backward_view(), "total_loss": self.total_loss}


@dataclass(frozen=True)
class V3PromptPatch:
    node_id: str
    operation: str
    information_structure: str
    operation_instruction: str
    evidence_inference_boundary: str
    invalidation: str
    replace_rule_hash: str
    support_atom_ids: tuple[str, ...]

    def to_dict(self) -> dict[str, Any]:
        return {**asdict(self), "support_atom_ids": list(self.support_atom_ids)}


@dataclass(frozen=True)
class V3RuleAbsorption:
    source_rule_hash: str
    fused_rule_hash: str
    fused_rule_index: int
    rationale: str

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass(frozen=True)
class V3RuleFusionOutput:
    node_id: str
    fused_rules: tuple[V3MethodRule, ...]
    source_absorption: tuple[V3RuleAbsorption, ...]
    preserve_reason: str
    audit_summary: dict[str, Any]
    raw_payload: dict[str, Any]
    output_hash: str

    def to_dict(self) -> dict[str, Any]:
        return {
            "node_id": self.node_id,
            "fused_rules": [item.to_dict() for item in self.fused_rules],
            "source_absorption": [
                item.to_dict() for item in self.source_absorption
            ],
            "preserve_reason": self.preserve_reason,
            "audit_summary": dict(self.audit_summary),
            "raw_payload": dict(self.raw_payload),
            "output_hash": self.output_hash,
        }


@dataclass(frozen=True)
class V3GradientPacket:
    source_node_id: str
    target_node_id: str
    preserve: tuple[str, ...]
    missing: tuple[str, ...]
    redundancy: tuple[str, ...]
    desired_delta: str
    evidence_atom_ids: tuple[str, ...]
    packet_hash: str

    def to_dict(self) -> dict[str, Any]:
        return {
            **asdict(self),
            "preserve": list(self.preserve),
            "missing": list(self.missing),
            "redundancy": list(self.redundancy),
            "evidence_atom_ids": list(self.evidence_atom_ids),
        }


@dataclass(frozen=True)
class V3BackwardOutput:
    node_id: str
    node_kind: str
    diagnosis: str
    preserve_behaviors: tuple[str, ...]
    missing_capabilities: tuple[str, ...]
    redundancy: tuple[str, ...]
    desired_delta: str
    evidence_atom_ids: tuple[str, ...]
    prompt_patch: V3PromptPatch
    gradient_packets: tuple[V3GradientPacket, ...]
    genericity_self_audit: dict[str, Any]
    diagnostic_only: bool
    raw_payload: dict[str, Any]
    output_hash: str

    def to_dict(self) -> dict[str, Any]:
        return {
            **asdict(self),
            "preserve_behaviors": list(self.preserve_behaviors),
            "missing_capabilities": list(self.missing_capabilities),
            "redundancy": list(self.redundancy),
            "evidence_atom_ids": list(self.evidence_atom_ids),
            "prompt_patch": self.prompt_patch.to_dict(),
            "gradient_packets": [item.to_dict() for item in self.gradient_packets],
        }


@dataclass(frozen=True)
class V3BackwardResult:
    schema_version: str
    run_identity: str
    window_id: str
    diagnostic_only: bool
    prompt_start_hash: str
    prompt_end_hash: str
    prompt_state: V3PromptState
    outputs: tuple[V3BackwardOutput, ...]
    patches: tuple[V3PromptPatch, ...]
    gradient_packets: tuple[V3GradientPacket, ...]
    gate_report: dict[str, Any]
    rule_fusion_outputs: tuple[V3RuleFusionOutput, ...]
    rule_fusion_gate_report: dict[str, Any]
    rule_fusion_repair_history: tuple[dict[str, Any], ...]
    rule_fusion_all_invocation_summaries: tuple[dict[str, Any], ...]
    barrier_traces: tuple[V3BarrierTrace, ...]
    invocation_summaries: tuple[dict[str, Any], ...]
    logical_call_count: int
    backward_logical_call_count: int
    rule_fusion_logical_call_count: int
    cache_hit_count: int
    applied_patch_count: int
    mutating_patch_count: int
    output_hash: str

    def to_dict(self) -> dict[str, Any]:
        return {
            "schema_version": self.schema_version,
            "run_identity": self.run_identity,
            "window_id": self.window_id,
            "diagnostic_only": self.diagnostic_only,
            "prompt_start_hash": self.prompt_start_hash,
            "prompt_end_hash": self.prompt_end_hash,
            "prompt_state": self.prompt_state.to_dict(),
            "outputs": [item.to_dict() for item in self.outputs],
            "patches": [item.to_dict() for item in self.patches],
            "gradient_packets": [
                item.to_dict() for item in self.gradient_packets
            ],
            "gate_report": dict(self.gate_report),
            "rule_fusion_outputs": [
                item.to_dict() for item in self.rule_fusion_outputs
            ],
            "rule_fusion_gate_report": dict(self.rule_fusion_gate_report),
            "rule_fusion_repair_history": [
                dict(item) for item in self.rule_fusion_repair_history
            ],
            "rule_fusion_all_invocation_summaries": [
                dict(item)
                for item in self.rule_fusion_all_invocation_summaries
            ],
            "barrier_traces": [item.to_dict() for item in self.barrier_traces],
            "invocation_summaries": [
                dict(item) for item in self.invocation_summaries
            ],
            "logical_call_count": self.logical_call_count,
            "backward_logical_call_count": self.backward_logical_call_count,
            "rule_fusion_logical_call_count": self.rule_fusion_logical_call_count,
            "cache_hit_count": self.cache_hit_count,
            "applied_patch_count": self.applied_patch_count,
            "mutating_patch_count": self.mutating_patch_count,
            "output_hash": self.output_hash,
        }


@dataclass(frozen=True)
class V3WindowTrace:
    window: V3WindowSpec
    prompt_start_hash: str
    prompt_end_hash: str
    workflow_outputs: tuple[V3WorkflowOutput, ...] = field(default_factory=tuple)
    fusion: V3FusionBundle | None = None
    alpha_outputs: tuple[V3AlphaOutput, ...] = field(default_factory=tuple)
    beta_output: V3BetaOutput | None = None
    rich_loss: V3RichLossBundle | None = None
    backward_outputs: tuple[V3BackwardOutput, ...] = field(default_factory=tuple)
    rule_fusion_outputs: tuple[V3RuleFusionOutput, ...] = field(
        default_factory=tuple
    )
    prefusion_gate_report: dict[str, Any] = field(default_factory=dict)
    rule_fusion_gate_report: dict[str, Any] = field(default_factory=dict)
    rule_fusion_repair_history: tuple[dict[str, Any], ...] = field(
        default_factory=tuple
    )
    rule_fusion_all_invocation_summaries: tuple[dict[str, Any], ...] = field(
        default_factory=tuple
    )
    invocation_summaries: tuple[dict[str, Any], ...] = field(default_factory=tuple)
    applied_patch_count: int = 0
    model_call_count: int = 0
    barrier_concurrency: tuple[int, ...] = field(default_factory=tuple)
    trace_hash: str = ""

    def to_dict(self) -> dict[str, Any]:
        return {
            "window": self.window.to_dict(),
            "prompt_start_hash": self.prompt_start_hash,
            "prompt_end_hash": self.prompt_end_hash,
            "workflow_outputs": [item.to_dict() for item in self.workflow_outputs],
            "fusion": None if self.fusion is None else self.fusion.to_dict(),
            "alpha_outputs": [item.to_dict() for item in self.alpha_outputs],
            "beta_output": (
                None if self.beta_output is None else self.beta_output.to_dict()
            ),
            "rich_loss": None if self.rich_loss is None else self.rich_loss.to_dict(),
            "backward_outputs": [item.to_dict() for item in self.backward_outputs],
            "rule_fusion_outputs": [
                item.to_dict() for item in self.rule_fusion_outputs
            ],
            "prefusion_gate_report": dict(self.prefusion_gate_report),
            "rule_fusion_gate_report": dict(self.rule_fusion_gate_report),
            "rule_fusion_repair_history": [
                dict(item) for item in self.rule_fusion_repair_history
            ],
            "rule_fusion_all_invocation_summaries": [
                dict(item)
                for item in self.rule_fusion_all_invocation_summaries
            ],
            "invocation_summaries": [
                dict(item) for item in self.invocation_summaries
            ],
            "applied_patch_count": self.applied_patch_count,
            "model_call_count": self.model_call_count,
            "barrier_concurrency": list(self.barrier_concurrency),
            "trace_hash": self.trace_hash,
        }
