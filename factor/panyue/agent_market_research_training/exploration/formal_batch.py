"""正式自然月/测试/封版批次：Trace → RTX embedding → loss/backward。"""

from __future__ import annotations

import json
from collections.abc import Mapping, Sequence
from dataclasses import asdict, dataclass
from hashlib import sha256
from pathlib import Path
from typing import Any

import numpy as np

from quant_core.data.adapter.cache_writer import CacheWriter

from .backward import BackwardEngine, GradientEvent
from .business_evaluator import BusinessEvaluator, BusinessScoreCard
from .config import ConfigBound, ProjectConfig
from .context_network import ContextNetwork, ForwardTrace, ReportPlan
from .formal_corpus import FormalCorpus, FormalSample
from .formal_embedding import EmbeddingBatchJob, FormalEmbeddingStore
from .formal_replay import replay_semantic_text
from .formal_trace import FormalNodeTrace, FormalTraceRunner
from .initializer import ContextNetworkState
from .loss import (
    AtomMatch,
    AtomMatcher,
    ExplainableAtom,
    LossCard,
    LossEngine,
    _plan_atoms,
    batch_beta_behavior_centers,
    fit_thesis_texts,
    target_atoms,
)
from .semantic_matcher import SemanticAtomMatcher

FORMAL_BATCH_SCHEMA = "formal_context_batch.v1.5"
FORMAL_BATCH_CACHE_NAME = "market_research_training_v1_6_batches"


class FormalBatchError(RuntimeError):
    """正式批次身份、embedding、loss 或中继合同失败。"""


def _canonical_json(value: Any) -> str:
    return json.dumps(
        value,
        ensure_ascii=False,
        sort_keys=True,
        separators=(",", ":"),
    )


def _hash_json(value: Any) -> str:
    return sha256(_canonical_json(value).encode("utf-8")).hexdigest()


def _atomic_json(path: Path, value: Mapping[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text(
        json.dumps(value, ensure_ascii=False, sort_keys=True, indent=2) + "\n",
        encoding="utf-8",
    )
    tmp.replace(path)


def _safe_component(value: str) -> str:
    result = "".join(
        character if character.isalnum() or character in {"-", "_", "="} else "_"
        for character in str(value)
    )
    if not result or result in {".", ".."}:
        raise FormalBatchError("batch 路径身份不得为空")
    return result


@dataclass(frozen=True)
class FormalBatchPending:
    stage: str
    batch_id: str
    phase: str
    embedding_job: EmbeddingBatchJob
    sample_count: int
    context_hash: str


@dataclass(frozen=True)
class FormalSampleEvaluation:
    sample: FormalSample
    trace: FormalNodeTrace
    plan: ReportPlan
    loss: LossCard
    business_score: BusinessScoreCard
    gradients: tuple[GradientEvent, ...]
    evaluation_hash: str


@dataclass(frozen=True)
class FormalBatchResult:
    schema_version: str
    stage: str
    batch_id: str
    state: ContextNetworkState
    evaluations: tuple[FormalSampleEvaluation, ...]
    beta_behavior_centers: tuple[tuple[float, ...], ...]
    tool_audit_ledger_hash: str
    batch_hash: str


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


class FormalBatchRunner(ConfigBound):
    """月内 Prompt 冻结；向量缺失时返回唯一 RTX 5000 批任务。"""

    def __init__(
        self,
        cfg: ProjectConfig,
        *,
        network: ContextNetwork,
        corpus: FormalCorpus,
        embedding_store: FormalEmbeddingStore,
        trace_runner: FormalTraceRunner | None = None,
        semantic_matcher: SemanticAtomMatcher | Any | None = None,
        output_root: str | Path | None = None,
    ) -> None:
        super().__init__(cfg)
        self.network = network
        self.corpus = corpus
        self.embedding_store = embedding_store
        self.trace_runner = trace_runner or FormalTraceRunner(
            cfg,
            network=network,
            corpus=corpus,
        )
        self.semantic_matcher = semantic_matcher or SemanticAtomMatcher(cfg)
        self.writer = CacheWriter(
            "panyue",
            "agent",
            FORMAL_BATCH_CACHE_NAME,
            root=output_root,
        )

    def run_or_prepare_embedding(
        self,
        cfg: ProjectConfig,
        *,
        state: ContextNetworkState,
        samples: Sequence[FormalSample],
        stage: str,
        batch_id: str,
        model_vintage_hash: str,
        allow_backward: bool,
    ) -> FormalBatchResult | FormalBatchPending:
        self.require_config(cfg)
        ordered_samples = tuple(samples)
        self._validate_inputs(
            state=state,
            samples=ordered_samples,
            stage=stage,
            batch_id=batch_id,
            model_vintage_hash=model_vintage_hash,
            allow_backward=allow_backward,
        )
        traces = tuple(
            self.trace_runner.run(
                cfg,
                state=state,
                sample=sample,
                stage=stage,
                batch_id=batch_id,
            )
            for sample in ordered_samples
        )
        all_layer_2_texts: list[str] = []
        for trace in traces:
            _, layer_2_texts = self.network.behavior_texts(
                cfg,
                state=state,
                layer_1=trace.layer_1,
                layer_2=trace.layer_2,
            )
            if len(layer_2_texts) != int(cfg.get("network.nodes_per_layer")):
                raise FormalBatchError("样本行为文本未严格对应八个 Layer2 节点")
            all_layer_2_texts.extend(layer_2_texts)
        alpha_job = self.embedding_store.create_job(
            cfg,
            job_label=(
                f"{stage}_{batch_id}_{state.context_hash[:16]}_layer2_nodes"
            ),
            texts=all_layer_2_texts,
        )
        if alpha_job.input_count:
            return FormalBatchPending(
                stage=stage,
                batch_id=batch_id,
                phase="layer2_node_embedding",
                embedding_job=alpha_job,
                sample_count=len(ordered_samples),
                context_hash=state.context_hash,
            )

        plans = tuple(
            self.network.readout(
                cfg,
                bundle=trace.bundle,
                state=state,
                layer_2=trace.layer_2,
            )
            for trace in traces
        )
        alpha_embeddings = np.asarray(
            [
                [head["alpha_embedding"] for head in plan.alpha_heads]
                for plan in plans
            ],
            dtype=np.float64,
        )
        centers = batch_beta_behavior_centers(alpha_embeddings)
        batch_state = state.with_beta_behavior_centers(centers)

        loss_texts: list[str] = []
        for plan, sample in zip(plans, ordered_samples, strict=True):
            predicted_thesis, target_thesis = fit_thesis_texts(
                plan,
                sample.feature_pack,
            )
            loss_texts.extend(
                text for text in (predicted_thesis, target_thesis) if text.strip()
            )
            loss_texts.extend(
                atom.text
                for atom in target_atoms(sample.feature_pack)
                if atom.text.strip()
            )
            if sample.split == "train":
                loss_texts.append(replay_semantic_text(sample))
        loss_job = self.embedding_store.create_job(
            cfg,
            job_label=(
                f"{stage}_{batch_id}_{state.context_hash[:16]}_loss_inputs"
            ),
            texts=loss_texts,
        )
        if loss_job.input_count:
            return FormalBatchPending(
                stage=stage,
                batch_id=batch_id,
                phase="loss_input_embedding",
                embedding_job=loss_job,
                sample_count=len(ordered_samples),
                context_hash=state.context_hash,
            )

        root = self._batch_root(
            cfg,
            state=state,
            stage=stage,
            batch_id=batch_id,
            model_vintage_hash=model_vintage_hash,
        )
        evaluations: list[FormalSampleEvaluation] = []
        backward = BackwardEngine(cfg, embedder=self.embedding_store)
        business = BusinessEvaluator(cfg)
        for sample, trace, plan in zip(
            ordered_samples,
            traces,
            plans,
            strict=True,
        ):
            matches = self._load_or_match(
                cfg,
                root=root,
                sample=sample,
                plan=plan,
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
                beta_vectors=centers,
            )
            score = business.evaluate(cfg, loss=loss)
            forward_trace = ForwardTrace(
                bundle_hash=trace.bundle.bundle_hash,
                context_hash=state.context_hash,
                layer_1=trace.layer_1,
                layer_2=trace.layer_2,
                report_plan=plan,
            )
            gradients = (
                backward.backward(
                    cfg,
                    loss=loss,
                    trace=forward_trace,
                    state=batch_state,
                    source_report_id=sample.document_id,
                )
                if allow_backward
                else tuple()
            )
            evaluation_core = {
                "schema_version": "formal_sample_evaluation.v1.4",
                "config_hash": cfg.config_hash,
                "dataset_hash": state.dataset_hash,
                "context_hash": state.context_hash,
                "model_vintage_hash": model_vintage_hash,
                "stage": stage,
                "batch_id": batch_id,
                "document_id": sample.document_id,
                "trace_hash": trace.trace_hash,
                "plan_hash": plan.plan_hash,
                "report_plan": plan.to_dict(),
                "target_hash": _hash_json(sample.feature_pack),
                "loss": asdict(loss),
                "business_score": score.to_dict(),
                "gradients": [asdict(event) for event in gradients],
            }
            evaluation_hash = _hash_json(evaluation_core)
            _atomic_json(
                root / "evaluations" / f"{_safe_component(sample.document_id)}.json",
                {**evaluation_core, "evaluation_hash": evaluation_hash},
            )
            evaluations.append(
                FormalSampleEvaluation(
                    sample=sample,
                    trace=trace,
                    plan=plan,
                    loss=loss,
                    business_score=score,
                    gradients=gradients,
                    evaluation_hash=evaluation_hash,
                )
            )
        tool_ledger = _tool_audit_ledger(traces)
        if (
            tool_ledger["missing_tool_contract_count"]
            and not state.embedding_model.startswith("fixture_")
        ):
            raise FormalBatchError("正式 Trace 缺 Workspace tool_contract_hash")
        tool_audit_ledger_hash = _hash_json(tool_ledger)
        batch_core = {
            "schema_version": FORMAL_BATCH_SCHEMA,
            "config_hash": cfg.config_hash,
            "dataset_hash": state.dataset_hash,
            "context_hash": state.context_hash,
            "model_vintage_hash": model_vintage_hash,
            "stage": stage,
            "batch_id": batch_id,
            "allow_backward": allow_backward,
            "document_ids": [sample.document_id for sample in ordered_samples],
            "trace_hashes": [trace.trace_hash for trace in traces],
            "evaluation_hashes": [item.evaluation_hash for item in evaluations],
            "beta_behavior_centers": centers.tolist(),
            "tool_audit_ledger_hash": tool_audit_ledger_hash,
            "tool_audit_summary": tool_ledger,
        }
        batch_hash = _hash_json(batch_core)
        _atomic_json(
            root / "batch_manifest.json",
            {**batch_core, "batch_hash": batch_hash},
        )
        return FormalBatchResult(
            schema_version=FORMAL_BATCH_SCHEMA,
            stage=stage,
            batch_id=batch_id,
            state=batch_state,
            evaluations=tuple(evaluations),
            beta_behavior_centers=tuple(
                tuple(map(float, vector)) for vector in centers
            ),
            tool_audit_ledger_hash=tool_audit_ledger_hash,
            batch_hash=batch_hash,
        )

    def _load_or_match(
        self,
        cfg: ProjectConfig,
        *,
        root: Path,
        sample: FormalSample,
        plan: ReportPlan,
        model_vintage_hash: str,
    ) -> tuple[AtomMatch, ...]:
        path = root / "semantic_matches" / f"{_safe_component(sample.document_id)}.json"
        target_hash = _hash_json(sample.feature_pack)
        if path.is_file():
            saved = json.loads(path.read_text(encoding="utf-8"))
            match_hash = str(saved.pop("match_hash", ""))
            if match_hash != _hash_json(saved):
                raise FormalBatchError("semantic match_hash 不一致")
            expected = {
                "schema_version": "formal_semantic_matches.v1.4",
                "config_hash": cfg.config_hash,
                "dataset_hash": self.corpus.dataset_hash,
                "model_vintage_hash": model_vintage_hash,
                "document_id": sample.document_id,
                "plan_hash": plan.plan_hash,
                "target_hash": target_hash,
            }
            if {key: saved.get(key) for key in expected} != expected:
                raise FormalBatchError("semantic match 身份漂移")
            return tuple(AtomMatch(**dict(value)) for value in saved["matches"])

        predicted = tuple(_plan_atoms(plan))
        target = target_atoms(sample.feature_pack)
        matches = tuple(self.semantic_matcher.match(cfg, predicted, target))
        payload = {
            "schema_version": "formal_semantic_matches.v1.4",
            "config_hash": cfg.config_hash,
            "dataset_hash": self.corpus.dataset_hash,
            "model_vintage_hash": model_vintage_hash,
            "document_id": sample.document_id,
            "plan_hash": plan.plan_hash,
            "target_hash": target_hash,
            "matches": [asdict(match) for match in matches],
            "semantic_audit": list(
                getattr(self.semantic_matcher, "last_audit", tuple())
            ),
        }
        payload["match_hash"] = _hash_json(payload)
        _atomic_json(path, payload)
        return matches

    def _batch_root(
        self,
        cfg: ProjectConfig,
        *,
        state: ContextNetworkState,
        stage: str,
        batch_id: str,
        model_vintage_hash: str,
    ) -> Path:
        return (
            self.writer.root
            / cfg.config_hash
            / state.dataset_hash
            / _safe_component(stage)
            / _safe_component(batch_id)
            / state.context_hash
            / model_vintage_hash
        )

    def _validate_inputs(
        self,
        *,
        state: ContextNetworkState,
        samples: Sequence[FormalSample],
        stage: str,
        batch_id: str,
        model_vintage_hash: str,
        allow_backward: bool,
    ) -> None:
        if not samples:
            raise FormalBatchError("正式批次不得为空")
        if state.dataset_hash != self.corpus.dataset_hash:
            raise FormalBatchError("state 与 corpus dataset_hash 不一致")
        if not stage.strip() or not batch_id.strip():
            raise FormalBatchError("stage/batch_id 不得为空")
        if len(model_vintage_hash) != 64:
            raise FormalBatchError("model_vintage_hash 必须为 SHA256")
        splits = {sample.split for sample in samples}
        if len(splits) != 1:
            raise FormalBatchError("同一批次不得混合 split")
        split = next(iter(splits))
        if allow_backward != (split == "train"):
            raise FormalBatchError("只有 train split 允许 backward")
        identities = [sample.document_id for sample in samples]
        if len(identities) != len(set(identities)):
            raise FormalBatchError("同一批次 document_id 重复")


def _tool_audit_ledger(
    traces: Sequence[FormalNodeTrace],
) -> dict[str, Any]:
    records: list[dict[str, Any]] = []
    missing_contracts = 0
    local_call_count = 0
    news_call_count = 0
    for trace in traces:
        for result in (*trace.layer_1, *trace.layer_2):
            invocation = result.invocation
            contract_hash = str(
                getattr(invocation, "tool_contract_hash", "") or ""
            )
            if len(contract_hash) != 64:
                missing_contracts += 1
            audits = tuple(getattr(invocation, "tool_audits", tuple()) or tuple())
            for audit in audits:
                tool = str(audit.get("tool") or "")
                local_call_count += tool == "local_data_query"
                news_call_count += tool == "search_market_news"
            records.append(
                {
                    "document_id": trace.sample.document_id,
                    "repeat": trace.repeat,
                    "layer_id": result.layer_id,
                    "node_id": result.node_id,
                    "tool_contract_hash": contract_hash or None,
                    "tool_audits": [dict(value) for value in audits],
                    "returned_source_document_ids": list(
                        getattr(
                            invocation,
                            "returned_source_document_ids",
                            tuple(),
                        )
                        or tuple()
                    ),
                }
            )
    return {
        "schema_version": "formal_tool_audit_ledger.v1.4",
        "record_count": len(records),
        "missing_tool_contract_count": missing_contracts,
        "local_call_count": local_call_count,
        "news_call_count": news_call_count,
        "records": records,
    }
