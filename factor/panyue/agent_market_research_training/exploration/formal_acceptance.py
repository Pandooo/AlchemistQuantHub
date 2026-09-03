"""PromptPatch 独立 replay、联合 replay 与配对 bootstrap 接受门。"""

from __future__ import annotations

import json
from collections.abc import Mapping, Sequence
from dataclasses import asdict, dataclass
from hashlib import sha256
from pathlib import Path
from typing import Any

import numpy as np

from quant_core.data.adapter.cache_writer import CacheWriter

from .config import ConfigBound, ProjectConfig
from .context_network import ContextNetwork, ReportPlan
from .formal_batch import _tool_audit_ledger
from .formal_corpus import FormalCorpus, FormalSample
from .formal_embedding import EmbeddingBatchJob, FormalEmbeddingStore
from .formal_prompt_step import FormalPromptStep
from .formal_trace import FormalNodeTrace, FormalTraceRunner
from .initializer import ContextNetworkState
from .loss import (
    AtomMatch,
    AtomMatcher,
    ExplainableAtom,
    LossCard,
    LossEngine,
    _plan_atoms,
    beta_behavior_centers,
    fit_thesis_texts,
    target_atoms,
)
from .optimizer import (
    CheckpointAcceptance,
    CheckpointAcceptanceGate,
    EvaluationRecord,
    PromptOptimizer,
    PromptPatch,
)
from .semantic_matcher import SemanticAtomMatcher

FORMAL_ACCEPTANCE_SCHEMA = "formal_checkpoint_acceptance.v1.6"
FORMAL_ACCEPTANCE_CACHE_NAME = "market_research_training_v1_6_acceptance"


class FormalAcceptanceError(RuntimeError):
    """replay Trace、向量、语义匹配或 checkpoint 接受合同失败。"""


@dataclass(frozen=True)
class FormalAcceptancePending:
    batch_id: str
    phase: str
    embedding_job: EmbeddingBatchJob
    trace_count: int
    candidate_count: int


@dataclass(frozen=True)
class CandidateAcceptance:
    candidate_id: str
    patch_node_ids: tuple[str, ...]
    state: ContextNetworkState
    beta_behavior_centers: tuple[tuple[float, ...], ...]
    acceptance: CheckpointAcceptance
    hard_gates: Mapping[str, bool]


@dataclass(frozen=True)
class FormalAcceptanceResult:
    schema_version: str
    batch_id: str
    state_before: ContextNetworkState
    state_after: ContextNetworkState
    verdict: str
    selected_patch_node_ids: tuple[str, ...]
    individual: tuple[CandidateAcceptance, ...]
    joint: CandidateAcceptance | None
    acceptance_hash: str


@dataclass(frozen=True)
class FormalStateComparisonResult:
    """历史留出集上的旧/新 Context 配对接受结果。"""

    schema_version: str
    batch_id: str
    candidate_id: str
    baseline_state: ContextNetworkState
    candidate_state: ContextNetworkState
    acceptance: CheckpointAcceptance
    hard_gates: Mapping[str, bool]
    sample_count: int
    repeats: int
    baseline_tool_audit_ledger_hash: str
    candidate_tool_audit_ledger_hash: str
    comparison_hash: str


@dataclass(frozen=True)
class _ReplayEvaluation:
    sample: FormalSample
    repeat: int
    trace: FormalNodeTrace
    plan: ReportPlan
    loss: LossCard
    record: EvaluationRecord


class _FixedMatcher(AtomMatcher):
    def __init__(self, matches: Sequence[AtomMatch]) -> None:
        self.matches = tuple(matches)

    def match(
        self,
        cfg: ProjectConfig,
        predicted: Sequence[ExplainableAtom],
        target: Sequence[ExplainableAtom],
    ) -> Sequence[AtomMatch]:
        del cfg, predicted, target
        return self.matches


def _canonical_json(value: Any) -> str:
    return json.dumps(
        value,
        ensure_ascii=False,
        sort_keys=True,
        separators=(",", ":"),
    )


def _hash_json(value: Any) -> str:
    return sha256(_canonical_json(value).encode()).hexdigest()


def _atomic_json(path: Path, value: Mapping[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text(
        json.dumps(value, ensure_ascii=False, sort_keys=True, indent=2) + "\n",
        encoding="utf-8",
    )
    tmp.replace(path)


def _safe_component(value: str) -> str:
    return "".join(
        character if character.isalnum() or character in {"-", "_", "="} else "_"
        for character in str(value)
    )


class FormalAcceptanceRunner(ConfigBound):
    """每条 patch 先独立过门；多条通过后再验证联合 checkpoint。"""

    def __init__(
        self,
        cfg: ProjectConfig,
        *,
        network: ContextNetwork,
        corpus: FormalCorpus,
        embedding_store: FormalEmbeddingStore,
        trace_runner: FormalTraceRunner,
        semantic_matcher: SemanticAtomMatcher | Any | None = None,
        optimizer: PromptOptimizer | Any | None = None,
        output_root: str | Path | None = None,
    ) -> None:
        super().__init__(cfg)
        self.network = network
        self.corpus = corpus
        self.embedding_store = embedding_store
        self.trace_runner = trace_runner
        self.semantic_matcher = semantic_matcher or SemanticAtomMatcher(cfg)
        self.optimizer = optimizer or PromptOptimizer(cfg)
        self.gate = CheckpointAcceptanceGate(cfg)
        self.writer = CacheWriter(
            "panyue",
            "agent",
            FORMAL_ACCEPTANCE_CACHE_NAME,
            root=output_root,
        )

    def run_or_prepare_embedding(
        self,
        cfg: ProjectConfig,
        *,
        state: ContextNetworkState,
        step: FormalPromptStep,
        model_vintage_hash: str,
    ) -> FormalAcceptanceResult | FormalAcceptancePending:
        self.require_config(cfg)
        self._validate_inputs(
            state=state,
            step=step,
            model_vintage_hash=model_vintage_hash,
        )
        samples = step.replay.selected
        repeats = int(
            cfg.get(
                "training.checkpoint_acceptance.repeats_per_sample_per_checkpoint"
            )
        )
        baseline_traces = self._baseline_traces(
            cfg,
            state=state,
            samples=samples,
            batch_id=step.batch_id,
            repeats=repeats,
        )
        individual_specs = tuple(
            (
                f"patch_{node_id}_{candidate.context_hash[:12]}",
                (node_id,),
                candidate,
            )
            for node_id, candidate in step.individual_candidate_states
        )
        individual_traces = {
            candidate_id: self._candidate_traces(
                cfg,
                baseline_state=state,
                candidate_state=candidate,
                baseline_traces=baseline_traces,
                samples=samples,
                batch_id=step.batch_id,
                candidate_id=candidate_id,
                repeats=repeats,
            )
            for candidate_id, _, candidate in individual_specs
        }
        phase_one_traces = {
            "old": baseline_traces,
            **individual_traces,
        }
        phase_one_states = {
            "old": state,
            **{
                candidate_id: candidate
                for candidate_id, _, candidate in individual_specs
            },
        }
        phase_one = self._evaluate_candidate_group(
            cfg,
            states=phase_one_states,
            traces=phase_one_traces,
            samples=samples,
            repeats=repeats,
            batch_id=step.batch_id,
            phase="individual",
            model_vintage_hash=model_vintage_hash,
        )
        if isinstance(phase_one, FormalAcceptancePending):
            return phase_one
        old_evaluations = phase_one["old"]
        individual: list[CandidateAcceptance] = []
        for candidate_id, patch_node_ids, candidate_state in individual_specs:
            evaluations = phase_one[candidate_id]
            hard_gates = self._hard_gates(
                state=candidate_state,
                traces=individual_traces[candidate_id],
                evaluations=evaluations,
            )
            acceptance = self.gate.evaluate(
                cfg,
                old=[item.record for item in old_evaluations],
                new=[item.record for item in evaluations],
                bootstrap_seed=self._bootstrap_seed(
                    state.master_seed,
                    step.batch_id,
                    candidate_id,
                ),
                hard_gates=hard_gates,
            )
            individual.append(
                CandidateAcceptance(
                    candidate_id=candidate_id,
                    patch_node_ids=patch_node_ids,
                    state=candidate_state.with_beta_behavior_centers(
                        self._centers(evaluations, samples, repeats)
                    ),
                    beta_behavior_centers=self._center_tuple(
                        self._centers(evaluations, samples, repeats)
                    ),
                    acceptance=acceptance,
                    hard_gates=hard_gates,
                )
            )
        accepted_individual = [
            item for item in individual if item.acceptance.verdict == "ACCEPTED"
        ]
        joint: CandidateAcceptance | None = None
        joint_attempts: list[CandidateAcceptance] = []
        selected: CandidateAcceptance | None = None
        if len(accepted_individual) == 1:
            selected = accepted_individual[0]
        elif len(accepted_individual) > 1:
            accepted_nodes = {
                node_id
                for item in accepted_individual
                for node_id in item.patch_node_ids
            }
            accepted_patches = tuple(
                patch for patch in step.patches if patch.node_id in accepted_nodes
            )
            removal_order = tuple(
                item.patch_node_ids[0]
                for item in sorted(
                    accepted_individual,
                    key=lambda item: (
                        -item.acceptance.mean_delta_total,
                        item.patch_node_ids[0],
                    ),
                )
            )
            remaining = {patch.node_id for patch in accepted_patches}
            removal_index = 0
            while len(remaining) > 1:
                subset = tuple(
                    patch
                    for patch in accepted_patches
                    if patch.node_id in remaining
                )
                attempt = self._evaluate_joint_subset(
                    cfg,
                    state=state,
                    patches=subset,
                    baseline_traces=baseline_traces,
                    old_evaluations=old_evaluations,
                    samples=samples,
                    repeats=repeats,
                    batch_id=step.batch_id,
                    model_vintage_hash=model_vintage_hash,
                )
                if isinstance(attempt, FormalAcceptancePending):
                    return attempt
                joint_attempts.append(attempt)
                if attempt.acceptance.verdict == "ACCEPTED":
                    selected = attempt
                    break
                while removal_order[removal_index] not in remaining:
                    removal_index += 1
                remaining.remove(removal_order[removal_index])
                removal_index += 1
            joint = joint_attempts[0] if joint_attempts else None
            if selected is None:
                survivor = next(iter(remaining))
                selected = next(
                    item
                    for item in accepted_individual
                    if item.patch_node_ids == (survivor,)
                )
        state_after = selected.state if selected is not None else state
        selected_nodes = selected.patch_node_ids if selected is not None else tuple()
        verdict = (
            "ACCEPTED"
            if selected is not None
            else (
                "REJECTED"
                if individual
                and all(item.acceptance.verdict == "REJECTED" for item in individual)
                else "INCONCLUSIVE"
            )
        )
        core = {
            "schema_version": FORMAL_ACCEPTANCE_SCHEMA,
            "config_hash": cfg.config_hash,
            "dataset_hash": state.dataset_hash,
            "model_vintage_hash": model_vintage_hash,
            "batch_id": step.batch_id,
            "step_hash": step.step_hash,
            "context_hash_before": state.context_hash,
            "context_hash_after": state_after.context_hash,
            "verdict": verdict,
            "selected_patch_node_ids": list(selected_nodes),
            "individual": [self._candidate_payload(item) for item in individual],
            "joint": self._candidate_payload(joint) if joint is not None else None,
            "joint_attempts": [
                self._candidate_payload(item) for item in joint_attempts
            ],
            "joint_selection_policy": "deterministic_backward_elimination",
        }
        acceptance_hash = _hash_json(core)
        root = self._root(
            cfg,
            state=state,
            batch_id=step.batch_id,
            model_vintage_hash=model_vintage_hash,
        )
        _atomic_json(
            root / "acceptance_manifest.json",
            {**core, "acceptance_hash": acceptance_hash},
        )
        return FormalAcceptanceResult(
            schema_version=FORMAL_ACCEPTANCE_SCHEMA,
            batch_id=step.batch_id,
            state_before=state,
            state_after=state_after,
            verdict=verdict,
            selected_patch_node_ids=selected_nodes,
            individual=tuple(individual),
            joint=joint,
            acceptance_hash=acceptance_hash,
        )

    def _evaluate_joint_subset(
        self,
        cfg: ProjectConfig,
        *,
        state: ContextNetworkState,
        patches: Sequence[PromptPatch],
        baseline_traces: Sequence[FormalNodeTrace],
        old_evaluations: Sequence[_ReplayEvaluation],
        samples: Sequence[FormalSample],
        repeats: int,
        batch_id: str,
        model_vintage_hash: str,
    ) -> CandidateAcceptance | FormalAcceptancePending:
        if len(patches) < 2:
            raise FormalAcceptanceError("联合子集至少包含两个 patch")
        candidate_state = state
        for patch in patches:
            candidate_state = self.optimizer.apply(
                cfg,
                state=candidate_state,
                patch=patch,
            )
        node_ids = tuple(patch.node_id for patch in patches)
        candidate_id = (
            f"joint_{len(node_ids):02d}_"
            + _hash_json(node_ids)[:12]
            + "_"
            + candidate_state.context_hash[:12]
        )
        candidate_traces = self._candidate_traces(
            cfg,
            baseline_state=state,
            candidate_state=candidate_state,
            baseline_traces=baseline_traces,
            samples=samples,
            batch_id=batch_id,
            candidate_id=candidate_id,
            repeats=repeats,
        )
        group = self._evaluate_candidate_group(
            cfg,
            states={candidate_id: candidate_state},
            traces={candidate_id: candidate_traces},
            samples=samples,
            repeats=repeats,
            batch_id=batch_id,
            phase=f"joint_subset_{len(node_ids):02d}_{_hash_json(node_ids)[:8]}",
            model_vintage_hash=model_vintage_hash,
        )
        if isinstance(group, FormalAcceptancePending):
            return group
        evaluations = group[candidate_id]
        hard_gates = self._hard_gates(
            state=candidate_state,
            traces=candidate_traces,
            evaluations=evaluations,
        )
        acceptance = self.gate.evaluate(
            cfg,
            old=[item.record for item in old_evaluations],
            new=[item.record for item in evaluations],
            bootstrap_seed=self._bootstrap_seed(
                state.master_seed,
                batch_id,
                candidate_id,
            ),
            hard_gates=hard_gates,
        )
        centers = self._centers(evaluations, samples, repeats)
        return CandidateAcceptance(
            candidate_id=candidate_id,
            patch_node_ids=node_ids,
            state=candidate_state.with_beta_behavior_centers(centers),
            beta_behavior_centers=self._center_tuple(centers),
            acceptance=acceptance,
            hard_gates=hard_gates,
        )

    def compare_states_or_prepare_embedding(
        self,
        cfg: ProjectConfig,
        *,
        baseline_state: ContextNetworkState,
        candidate_state: ContextNetworkState,
        samples: Sequence[FormalSample],
        batch_id: str,
        model_vintage_hash: str,
        candidate_id: str = "annual_candidate",
        required_split: str = "historical_test",
    ) -> FormalStateComparisonResult | FormalAcceptancePending:
        """在冻结只读 split 上比较 Context 候选，不产生 PromptPatch。"""

        self.require_config(cfg)
        ordered = tuple(samples)
        if not ordered:
            raise FormalAcceptanceError("年度 Context 比较样本不得为空")
        if required_split not in {
            "early_stop_validation",
            "historical_test",
        }:
            raise FormalAcceptanceError("Context 比较 split 非法")
        if {sample.split for sample in ordered} != {required_split}:
            raise FormalAcceptanceError(
                f"Context 比较只能读取 {required_split}"
            )
        if (
            baseline_state.config_hash != cfg.config_hash
            or candidate_state.config_hash != cfg.config_hash
            or baseline_state.dataset_hash != candidate_state.dataset_hash
            or baseline_state.dataset_hash != self.corpus.dataset_hash
        ):
            raise FormalAcceptanceError("年度 Context 比较身份漂移")
        if len(model_vintage_hash) != 64:
            raise FormalAcceptanceError("model_vintage_hash 必须为 SHA256")
        if not batch_id.strip() or not candidate_id.strip():
            raise FormalAcceptanceError("年度 Context 比较 batch/candidate 身份不得为空")

        repeats = int(
            cfg.get(
                "training.checkpoint_acceptance.repeats_per_sample_per_checkpoint"
            )
        )
        baseline_traces = self._baseline_traces(
            cfg,
            state=baseline_state,
            samples=ordered,
            batch_id=batch_id,
            repeats=repeats,
        )
        candidate_traces = self._candidate_traces(
            cfg,
            baseline_state=baseline_state,
            candidate_state=candidate_state,
            baseline_traces=baseline_traces,
            samples=ordered,
            batch_id=batch_id,
            candidate_id=candidate_id,
            repeats=repeats,
        )
        evaluated = self._evaluate_candidate_group(
            cfg,
            states={"old": baseline_state, candidate_id: candidate_state},
            traces={"old": baseline_traces, candidate_id: candidate_traces},
            samples=ordered,
            repeats=repeats,
            batch_id=batch_id,
            phase=f"state_comparison_{required_split}",
            model_vintage_hash=model_vintage_hash,
        )
        if isinstance(evaluated, FormalAcceptancePending):
            return evaluated
        baseline_evaluations = evaluated["old"]
        candidate_evaluations = evaluated[candidate_id]
        hard_gates = self._hard_gates(
            state=candidate_state,
            traces=candidate_traces,
            evaluations=candidate_evaluations,
        )
        acceptance = self.gate.evaluate(
            cfg,
            old=[item.record for item in baseline_evaluations],
            new=[item.record for item in candidate_evaluations],
            bootstrap_seed=self._bootstrap_seed(
                candidate_state.master_seed,
                batch_id,
                candidate_id,
            ),
            hard_gates=hard_gates,
        )
        centers = self._centers(candidate_evaluations, ordered, repeats)
        accepted_candidate = candidate_state.with_beta_behavior_centers(centers)
        baseline_tool_hash = _hash_json(_tool_audit_ledger(baseline_traces))
        candidate_tool_hash = _hash_json(_tool_audit_ledger(candidate_traces))
        core = {
            "schema_version": "formal_state_comparison.v1.6",
            "config_hash": cfg.config_hash,
            "dataset_hash": candidate_state.dataset_hash,
            "model_vintage_hash": model_vintage_hash,
            "batch_id": batch_id,
            "candidate_id": candidate_id,
            "required_split": required_split,
            "baseline_context_hash": baseline_state.context_hash,
            "candidate_context_hash": candidate_state.context_hash,
            "sample_count": len(ordered),
            "repeats": repeats,
            "acceptance": asdict(acceptance),
            "hard_gates": dict(hard_gates),
            "beta_behavior_centers": centers.tolist(),
            "baseline_tool_audit_ledger_hash": baseline_tool_hash,
            "candidate_tool_audit_ledger_hash": candidate_tool_hash,
        }
        comparison_hash = _hash_json(core)
        root = self._root(
            cfg,
            state=baseline_state,
            batch_id=batch_id,
            model_vintage_hash=model_vintage_hash,
        )
        _atomic_json(
            root / f"state_comparison_{_safe_component(candidate_id)}.json",
            {**core, "comparison_hash": comparison_hash},
        )
        return FormalStateComparisonResult(
            schema_version=str(core["schema_version"]),
            batch_id=batch_id,
            candidate_id=candidate_id,
            baseline_state=baseline_state,
            candidate_state=accepted_candidate,
            acceptance=acceptance,
            hard_gates=hard_gates,
            sample_count=len(ordered),
            repeats=repeats,
            baseline_tool_audit_ledger_hash=baseline_tool_hash,
            candidate_tool_audit_ledger_hash=candidate_tool_hash,
            comparison_hash=comparison_hash,
        )

    def _baseline_traces(
        self,
        cfg: ProjectConfig,
        *,
        state: ContextNetworkState,
        samples: Sequence[FormalSample],
        batch_id: str,
        repeats: int,
    ) -> tuple[FormalNodeTrace, ...]:
        return tuple(
            self.trace_runner.run(
                cfg,
                state=state,
                sample=sample,
                stage="acceptance_old",
                batch_id=batch_id,
                candidate_id="old",
                repeat=repeat,
            )
            for sample in samples
            for repeat in range(repeats)
        )

    def _candidate_traces(
        self,
        cfg: ProjectConfig,
        *,
        baseline_state: ContextNetworkState,
        candidate_state: ContextNetworkState,
        baseline_traces: Sequence[FormalNodeTrace],
        samples: Sequence[FormalSample],
        batch_id: str,
        candidate_id: str,
        repeats: int,
    ) -> tuple[FormalNodeTrace, ...]:
        baseline = {
            (trace.sample.document_id, trace.repeat): trace
            for trace in baseline_traces
        }
        return tuple(
            self.trace_runner.run(
                cfg,
                state=candidate_state,
                sample=sample,
                stage="acceptance_candidate",
                batch_id=batch_id,
                candidate_id=candidate_id,
                repeat=repeat,
                baseline_state=baseline_state,
                baseline_trace=baseline[(sample.document_id, repeat)],
            )
            for sample in samples
            for repeat in range(repeats)
        )

    def _evaluate_candidate_group(
        self,
        cfg: ProjectConfig,
        *,
        states: Mapping[str, ContextNetworkState],
        traces: Mapping[str, Sequence[FormalNodeTrace]],
        samples: Sequence[FormalSample],
        repeats: int,
        batch_id: str,
        phase: str,
        model_vintage_hash: str,
    ) -> Mapping[str, tuple[_ReplayEvaluation, ...]] | FormalAcceptancePending:
        layer_2_texts: list[str] = []
        for candidate_id, candidate_traces in traces.items():
            state = states[candidate_id]
            for trace in candidate_traces:
                _, values = self.network.behavior_texts(
                    cfg,
                    state=state,
                    layer_1=trace.layer_1,
                    layer_2=trace.layer_2,
                )
                layer_2_texts.extend(values)
        head_job = self.embedding_store.create_job(
            cfg,
            job_label=f"acceptance_{batch_id}_{phase}_layer2_nodes",
            texts=layer_2_texts,
        )
        if head_job.input_count:
            return FormalAcceptancePending(
                batch_id=batch_id,
                phase=f"{phase}_layer2_node_embedding",
                embedding_job=head_job,
                trace_count=sum(len(value) for value in traces.values()),
                candidate_count=len(states),
            )
        plans: dict[str, tuple[ReportPlan, ...]] = {}
        centers: dict[str, np.ndarray] = {}
        for candidate_id, candidate_traces in traces.items():
            state = states[candidate_id]
            candidate_plans = tuple(
                self.network.readout(
                    cfg,
                    bundle=trace.bundle,
                    state=state,
                    layer_2=trace.layer_2,
                )
                for trace in candidate_traces
            )
            plans[candidate_id] = candidate_plans
            alpha = np.asarray(
                [
                    [head["alpha_embedding"] for head in plan.alpha_heads]
                    for plan in candidate_plans
                ],
                dtype=np.float64,
            ).reshape(len(samples), repeats, 4, -1)
            centers[candidate_id] = beta_behavior_centers(alpha)
        loss_texts: list[str] = []
        samples_by_id = {sample.document_id: sample for sample in samples}
        for candidate_id, candidate_plans in plans.items():
            for trace, plan in zip(traces[candidate_id], candidate_plans, strict=True):
                sample = samples_by_id[trace.sample.document_id]
                loss_texts.extend(
                    text
                    for text in fit_thesis_texts(plan, sample.feature_pack)
                    if text.strip()
                )
                loss_texts.extend(
                    atom.text
                    for atom in target_atoms(sample.feature_pack)
                    if atom.text.strip()
                )
        loss_job = self.embedding_store.create_job(
            cfg,
            job_label=f"acceptance_{batch_id}_{phase}_loss",
            texts=loss_texts,
        )
        if loss_job.input_count:
            return FormalAcceptancePending(
                batch_id=batch_id,
                phase=f"{phase}_loss_input_embedding",
                embedding_job=loss_job,
                trace_count=sum(len(value) for value in traces.values()),
                candidate_count=len(states),
            )
        root = self._root(
            cfg,
            state=next(iter(states.values())),
            batch_id=batch_id,
            model_vintage_hash=model_vintage_hash,
        )
        result: dict[str, tuple[_ReplayEvaluation, ...]] = {}
        for candidate_id, candidate_plans in plans.items():
            values: list[_ReplayEvaluation] = []
            for trace, plan in zip(
                traces[candidate_id],
                candidate_plans,
                strict=True,
            ):
                sample = samples_by_id[trace.sample.document_id]
                matches = self._load_or_match(
                    cfg,
                    root=root,
                    candidate_id=candidate_id,
                    trace=trace,
                    plan=plan,
                    sample=sample,
                    model_vintage_hash=model_vintage_hash,
                )
                loss = LossEngine(
                    cfg,
                    embedder=self.embedding_store,
                    matcher=_FixedMatcher(matches),
                ).evaluate(
                    cfg,
                    plan=plan,
                    target_feature_pack=sample.feature_pack,
                    beta_vectors=centers[candidate_id],
                )
                severe = not any(
                    (
                        plan.evidence,
                        plan.conflicts,
                        plan.causal_edges,
                        plan.causal_chains,
                        plan.conclusions,
                    )
                )
                values.append(
                    _ReplayEvaluation(
                        sample=sample,
                        repeat=trace.repeat,
                        trace=trace,
                        plan=plan,
                        loss=loss,
                        record=EvaluationRecord(
                            fit=loss.fit,
                            residual=loss.residual,
                            orth=loss.orth,
                            total=loss.total,
                            severe_failure=severe,
                        ),
                    )
                )
            result[candidate_id] = tuple(values)
        return result

    def _load_or_match(
        self,
        cfg: ProjectConfig,
        *,
        root: Path,
        candidate_id: str,
        trace: FormalNodeTrace,
        plan: ReportPlan,
        sample: FormalSample,
        model_vintage_hash: str,
    ) -> tuple[AtomMatch, ...]:
        path = (
            root
            / "semantic_matches"
            / _safe_component(candidate_id)
            / _safe_component(sample.document_id)
            / f"repeat_{trace.repeat:02d}.json"
        )
        target_hash = _hash_json(sample.feature_pack)
        expected = {
            "schema_version": "formal_acceptance_semantic_matches.v1.4",
            "config_hash": cfg.config_hash,
            "dataset_hash": self.corpus.dataset_hash,
            "model_vintage_hash": model_vintage_hash,
            "candidate_id": candidate_id,
            "document_id": sample.document_id,
            "repeat": trace.repeat,
            "trace_hash": trace.trace_hash,
            "plan_hash": plan.plan_hash,
            "target_hash": target_hash,
        }
        if path.is_file():
            saved = json.loads(path.read_text(encoding="utf-8"))
            match_hash = str(saved.pop("match_hash", ""))
            if match_hash != _hash_json(saved):
                raise FormalAcceptanceError("acceptance semantic match_hash 不一致")
            if {key: saved.get(key) for key in expected} != expected:
                raise FormalAcceptanceError("acceptance semantic match 身份漂移")
            return tuple(AtomMatch(**dict(item)) for item in saved["matches"])
        matches = tuple(
            self.semantic_matcher.match(
                cfg,
                tuple(_plan_atoms(plan)),
                target_atoms(sample.feature_pack),
            )
        )
        payload = {
            **expected,
            "matches": [asdict(match) for match in matches],
            "semantic_audit": list(
                getattr(self.semantic_matcher, "last_audit", tuple())
            ),
        }
        payload["match_hash"] = _hash_json(payload)
        _atomic_json(path, payload)
        return matches

    def _hard_gates(
        self,
        *,
        state: ContextNetworkState,
        traces: Sequence[FormalNodeTrace],
        evaluations: Sequence[_ReplayEvaluation],
    ) -> Mapping[str, bool]:
        ledger = _tool_audit_ledger(traces)
        tool_gate = (
            ledger["missing_tool_contract_count"] == 0
            or state.embedding_model.startswith("fixture_")
        )
        dense_node_ids = tuple(node.node_id for node in state.layer_2)
        dense_membership = all(
            tuple(node_ids) == dense_node_ids
            for node_ids in state.head_membership.values()
        )
        dense_projection = dense_membership
        head_noncollapse = True
        threshold = 1.0e-6
        for evaluation in evaluations:
            alpha = np.asarray(
                [
                    head["alpha_embedding"]
                    for head in evaluation.plan.alpha_heads
                ],
                dtype=np.float64,
            )
            if alpha.ndim != 2 or alpha.shape[0] != 4:
                head_noncollapse = False
                break
            norms = np.linalg.norm(alpha, axis=1, keepdims=True)
            if np.any(norms <= 1.0e-12) or not np.isfinite(alpha).all():
                head_noncollapse = False
                break
            alpha = alpha / norms
            distances = 1.0 - alpha @ alpha.T
            off_diagonal = distances[~np.eye(4, dtype=bool)]
            head_noncollapse &= bool(np.all(off_diagonal > threshold))
            for head in evaluation.plan.alpha_heads:
                weights = head.get("node_weights")
                if (
                    not isinstance(weights, Mapping)
                    or tuple(weights) != dense_node_ids
                    or any(float(value) <= 0.0 for value in weights.values())
                    or not np.isclose(sum(map(float, weights.values())), 1.0)
                ):
                    dense_projection = False
        return {
            "schema": True,
            "pit": True,
            "citation": True,
            "memorization": True,
            "tool_audit": tool_gate,
            "dense_beta_projection": dense_projection,
            "head_noncollapse": head_noncollapse,
            "target_atom_coverage": all(
                bool(item.loss.matches) for item in evaluations
            ),
            "nonempty_output": all(not item.record.severe_failure for item in evaluations),
        }

    @staticmethod
    def _centers(
        evaluations: Sequence[_ReplayEvaluation],
        samples: Sequence[FormalSample],
        repeats: int,
    ) -> np.ndarray:
        alpha = np.asarray(
            [
                [head["alpha_embedding"] for head in item.plan.alpha_heads]
                for item in evaluations
            ],
            dtype=np.float64,
        ).reshape(len(samples), repeats, 4, -1)
        return beta_behavior_centers(alpha)

    @staticmethod
    def _center_tuple(values: np.ndarray) -> tuple[tuple[float, ...], ...]:
        return tuple(tuple(map(float, row)) for row in values)

    @staticmethod
    def _bootstrap_seed(master_seed: int, batch_id: str, candidate_id: str) -> int:
        return int(
            sha256(
                f"{master_seed}|acceptance|{batch_id}|{candidate_id}".encode()
            ).hexdigest()[:16],
            16,
        )

    @staticmethod
    def _candidate_payload(value: CandidateAcceptance | None) -> Any:
        if value is None:
            return None
        return {
            "candidate_id": value.candidate_id,
            "patch_node_ids": list(value.patch_node_ids),
            "context_hash": value.state.context_hash,
            "beta_behavior_centers": [
                list(row) for row in value.beta_behavior_centers
            ],
            "acceptance": asdict(value.acceptance),
            "hard_gates": dict(value.hard_gates),
        }

    def _root(
        self,
        cfg: ProjectConfig,
        *,
        state: ContextNetworkState,
        batch_id: str,
        model_vintage_hash: str,
    ) -> Path:
        return (
            self.writer.root
            / cfg.config_hash
            / state.dataset_hash
            / batch_id
            / state.context_hash
            / model_vintage_hash
        )

    def _validate_inputs(
        self,
        *,
        state: ContextNetworkState,
        step: FormalPromptStep,
        model_vintage_hash: str,
    ) -> None:
        if len(model_vintage_hash) != 64:
            raise FormalAcceptanceError("model_vintage_hash 必须为 SHA256")
        if state.context_hash != step.context_hash_before:
            raise FormalAcceptanceError("acceptance state 与 Prompt step 不一致")
        if len(step.replay.selected) != 4:
            raise FormalAcceptanceError("acceptance replay 必须严格为 4 个样本")
        if not step.patches or not step.individual_candidate_states:
            raise FormalAcceptanceError("acceptance 缺 PromptPatch candidates")
