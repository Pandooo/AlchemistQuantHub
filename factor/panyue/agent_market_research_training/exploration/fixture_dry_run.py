"""不消费正式数据/模型的 v1.2.0 全链路 fixture dry-run。"""

from __future__ import annotations

import json
from collections.abc import Mapping, Sequence
from dataclasses import asdict
from hashlib import sha256
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import numpy as np
import pandas as pd

from quant_core.data.adapter.cache_writer import CacheWriter

from .backward import BackwardEngine, GradientBuffer
from .checkpoint import ContextCheckpointStore
from .config import ConfigBound, ProjectConfig
from .context_bundle import ContextBundleBuilder
from .context_network import ContextNetwork
from .decoder import FrozenReportDecoder
from .initializer import PromptInitializer, PrototypeRecord
from .loss import LossEngine, StrictExactAtomMatcher
from .optimizer import (
    CheckpointAcceptanceGate,
    EvaluationRecord,
    PromptOptimizer,
)

FIXTURE_SCHEMA = "agent_context_network_fixture_dry_run.v1"
FIXTURE_CACHE_NAME = "market_research_training_v1_2_fixture"


class FixtureDryRunError(RuntimeError):
    """fixture 链路未满足与正式协议同构的本地断言。"""


def _canonical_json(value: Any) -> str:
    return json.dumps(
        value,
        ensure_ascii=False,
        sort_keys=True,
        separators=(",", ":"),
    )


def _hash_text(value: str) -> str:
    return sha256(value.encode("utf-8")).hexdigest()


class FixtureHashEmbedder:
    """仅用于 fixture 的稳定八维 hash embedding。"""

    model_id = "fixture_hash_embedding.v1"

    def encode(
        self,
        cfg: ProjectConfig,
        texts: Sequence[str],
    ) -> np.ndarray:
        del cfg
        rows: list[np.ndarray] = []
        for text in texts:
            digest = sha256(str(text).encode("utf-8")).digest()
            vector = np.asarray(
                [1.0 + digest[index] / 255.0 for index in range(8)],
                dtype=np.float64,
            )
            rows.append(vector / np.linalg.norm(vector))
        return np.vstack(rows)


class _FixtureNodeRuntime:
    def invoke(
        self,
        cfg: ProjectConfig,
        request: Mapping[str, Any],
        *,
        system_prompt: str,
        role: str = "workspace",
    ) -> SimpleNamespace:
        del cfg, system_prompt
        if role != "workspace":
            raise FixtureDryRunError("fixture node runtime role 非 workspace")
        source_id = request["context_bundle"][
            "allowed_source_document_ids"
        ][0]
        node_id = str(request["node_id"])
        allowed = set(request["allowed_output_fields"])
        payload = {
            "schema_version": "node_output.v1",
            "node_id": node_id,
            "layer_id": int(request["layer_id"]),
            "parent_node_ids": list(request["parent_node_ids"]),
            "evidence": [
                {
                    "atom_id": f"{node_id}:evidence",
                    "claim": "流动性边际改善",
                    "source_document_ids": [source_id],
                    "confidence": 0.8,
                }
            ]
            if "evidence" in allowed
            else [],
            "conflicts": [],
            "causal_edges": [],
            "causal_chains": [],
            "conclusions": [
                {
                    "atom_id": f"{node_id}:conclusion",
                    "claim": "风险偏好可能修复",
                    "horizon": "短期",
                    "source_document_ids": [source_id],
                    "confidence": 0.7,
                }
            ]
            if "conclusions" in allowed
            else [],
            "unresolved_conflicts": [],
        }
        return SimpleNamespace(
            payload=payload,
            envelope={"result": _canonical_json(payload)},
            model="fixture",
        )


class _FixtureOptimizerRuntime:
    def invoke(
        self,
        cfg: ProjectConfig,
        request: Mapping[str, Any],
        *,
        system_prompt_path: Path,
        output_schema_path: Path,
    ) -> SimpleNamespace:
        del cfg, system_prompt_path, output_schema_path
        node_id = request["input"]["node_id"]
        return SimpleNamespace(
            payload={
                "schema_version": "prompt_patch.v1",
                "node_id": node_id,
                "operation": "append_learned_rule",
                "rule": (
                    "输出贡献前先核对引用边界，并减少与其他节点的重复论点。"
                ),
                "rationale": "验证最小原子规则更新链路。",
                "gradient_ids": request["input"]["gradient_ids"],
            }
        )


class _FixtureDecoderRuntime:
    def invoke(
        self,
        cfg: ProjectConfig,
        request: Mapping[str, Any],
        *,
        system_prompt: str,
        role: str = "decoder",
    ) -> SimpleNamespace:
        del cfg, system_prompt
        if role != "decoder":
            raise FixtureDryRunError("fixture decoder runtime role 非 decoder")
        plan = request["report_plan"]
        source_ids = sorted(
            {
                str(source_id)
                for section in ("evidence", "conclusions")
                for atom in plan[section]
                for source_id in atom.get("source_document_ids", [])
            }
        )
        citations = " ".join(f"[{value}]" for value in source_ids)
        payload = {
            "schema_version": "market_research_report.v1",
            "plan_hash": plan["plan_hash"],
            "report_markdown": (
                "# Fixture 市场报告\n\n"
                "流动性边际改善，风险偏好可能修复。"
                + citations
            ),
            "used_source_document_ids": source_ids,
        }
        return SimpleNamespace(payload=payload)


def _prototype_records(prefix: str) -> tuple[PrototypeRecord, ...]:
    rows: list[PrototypeRecord] = []
    for position in range(16):
        vector = np.zeros(8, dtype=np.float64)
        vector[position % 8] = 1.0
        vector[(position + 1) % 8] = 0.1
        rows.append(
            PrototypeRecord(
                document_id=f"{prefix}:{position}",
                representation_text=f"{prefix} prototype {position}",
                vector=tuple(float(value) for value in vector),
            )
        )
    return tuple(rows)


def _fixture_frame(channel: str) -> pd.DataFrame:
    index = pd.MultiIndex.from_tuples(
        [
            (
                pd.Timestamp("2021-06-15 09:00:00"),
                pd.Timestamp("2021-06-15 09:00:00"),
                "fixture:history",
            ),
            (
                pd.Timestamp("2021-06-30 09:00:00"),
                pd.Timestamp("2021-06-30 09:00:00"),
                "fixture:target",
            ),
            (
                pd.Timestamp("2021-06-30 09:00:00"),
                pd.Timestamp("2021-06-30 09:00:00"),
                "fixture:same-time",
            ),
        ],
        names=["ann_date", "biz_date", "document_id"],
    )
    return pd.DataFrame(
        {
            "TOPIC_A": [
                f"{channel}：流动性边际改善。",
                f"{channel}：目标正文不可见。",
                f"{channel}：同刻正文不可见。",
            ],
            "UNKNOWN": [pd.NA, pd.NA, pd.NA],
        },
        index=index,
    )


def _target_feature_pack() -> dict[str, Any]:
    return {
        "sections": {
            "reference_data_and_evidence": {
                "evidence_items": [
                    {
                        "evidence_id": "evidence",
                        "surface_text": "流动性边际改善",
                    }
                ]
            },
            "core_conflicts": {"conflict_cards": []},
            "causal_logic_and_problem_solving": {
                "causal_edges": [],
                "complete_chains": [],
            },
            "conclusions_and_market_mapping": {
                "conclusions": [
                    {
                        "conclusion_id": "conclusion",
                        "claim": "风险偏好可能修复",
                        "horizon": "短期",
                    }
                ]
            },
            "current_state_provenance_and_handoff": {
                "current_dominant_view": "风险偏好可能修复"
            },
        }
    }


class FixtureDryRun(ConfigBound):
    """串联 matrix-shaped input 到 checkpoint 的纯本地协议验证。"""

    def __init__(
        self,
        cfg: ProjectConfig,
        *,
        root: str | Path | None = None,
    ) -> None:
        super().__init__(cfg)
        self.writer = CacheWriter(
            "panyue",
            "agent",
            FIXTURE_CACHE_NAME,
            root=root,
        )

    def run(self, cfg: ProjectConfig) -> Mapping[str, Any]:
        self.require_config(cfg)
        channels = tuple(cfg.get("data.matrices"))
        frames = {
            channel: _fixture_frame(channel)
            for channel in channels
        }
        bundle = ContextBundleBuilder(cfg).build_from_frames(
            cfg,
            frames=frames,
            target_document_id="fixture:target",
            target_asof="2021-06-30 09:00:00",
            primary_topic_code="TOPIC_A",
            secondary_topic_code=None,
            generic_task="识别当前市场的证据与可支持结论。",
            excluded_document_ids=(),
        )
        payload_text = _canonical_json(bundle.to_model_payload())
        if (
            "fixture:target" in payload_text
            or "fixture:same-time" in payload_text
        ):
            raise FixtureDryRunError("fixture 目标或同刻材料泄漏")

        dataset_hash = _hash_text(
            f"fixture-dataset|{cfg.config_hash}"
        )
        topic_registry_version = _hash_text(
            "fixture-topic-registry|TOPIC_A|UNKNOWN"
        )
        state = PromptInitializer(cfg).initialize(
            cfg,
            dataset_hash=dataset_hash,
            topic_registry_version=topic_registry_version,
            embedding_model=FixtureHashEmbedder.model_id,
            layer_1_records=_prototype_records("input"),
            layer_2_records=_prototype_records("target"),
            fixture_mode=True,
        )
        embedder = FixtureHashEmbedder()
        trace = ContextNetwork(
            cfg,
            runtime=_FixtureNodeRuntime(),
            embedder=embedder,
        ).forward(cfg, bundle=bundle, state=state)
        loss = LossEngine(
            cfg,
            embedder=embedder,
            matcher=StrictExactAtomMatcher(),
        ).evaluate(
            cfg,
            plan=trace.report_plan,
            target_feature_pack=_target_feature_pack(),
            beta_vectors=state.beta_prototypes,
        )

        gradient_buffer = GradientBuffer(cfg)
        gradient_buffer.zero_grad(cfg, batch_id="fixture-month")
        events = BackwardEngine(
            cfg,
            embedder=embedder,
        ).backward(
            cfg,
            loss=loss,
            trace=trace,
            state=state,
            source_report_id="fixture:target",
        )
        gradient_buffer.add(cfg, events)
        summaries = gradient_buffer.summaries(cfg)
        optimizer = PromptOptimizer(
            cfg,
            runtime=_FixtureOptimizerRuntime(),
        )
        patches = optimizer.step(
            cfg,
            state=state,
            gradients=summaries,
        )
        candidate_state = state
        for patch in patches:
            candidate_state = optimizer.apply(
                cfg,
                state=candidate_state,
                patch=patch,
            )

        record = EvaluationRecord(
            fit=loss.fit,
            residual=loss.residual,
            orth=loss.orth,
            total=loss.total,
            severe_failure=False,
        )
        repeat_count = int(
            cfg.get(
                "training.checkpoint_acceptance.repeats_per_sample_per_checkpoint"
            )
        )
        acceptance = CheckpointAcceptanceGate(cfg).evaluate(
            cfg,
            old=[record] * repeat_count,
            new=[record] * repeat_count,
            bootstrap_seed=state.master_seed,
            hard_gates={
                "schema": True,
                "pit": True,
                "citation": True,
                "memorization": True,
            },
        )
        if acceptance.verdict != "INCONCLUSIVE":
            raise FixtureDryRunError(
                "同分配对重放必须得到 INCONCLUSIVE"
            )
        selected_state = state
        decoded = FrozenReportDecoder(
            cfg,
            runtime=_FixtureDecoderRuntime(),
        ).decode(cfg, plan=trace.report_plan)

        model_vintage_hash = _hash_text(
            "fixture-model-vintage|no-external-model"
        )
        checkpoint_store = ContextCheckpointStore(
            cfg,
            root=self.writer.root / "checkpoints",
        )
        provisional_checkpoint_hash = _hash_text(
            "fixture-provisional-checkpoint"
        )
        checkpoint_store.save_resume(
            cfg,
            state=selected_state,
            checkpoint_hash=provisional_checkpoint_hash,
            model_vintage_hash=model_vintage_hash,
            cursor={"batch": "fixture-month", "sample": 1},
            gradients=summaries,
        )
        resumed = checkpoint_store.load_resume(
            cfg,
            dataset_hash=dataset_hash,
            checkpoint_hash=provisional_checkpoint_hash,
            model_vintage_hash=model_vintage_hash,
        )
        if resumed is None or resumed[0].context_hash != state.context_hash:
            raise FixtureDryRunError("fixture resume round-trip 失败")
        checkpoint_path, checkpoint_hash = checkpoint_store.save_checkpoint(
            cfg,
            state=selected_state,
            matrix_versions={
                channel: f"fixture:{_hash_text(channel)[:12]}"
                for channel in channels
            },
            model_vintage={
                "mode": "fixture",
                "model_vintage_hash": model_vintage_hash,
            },
            loss_and_evaluator={
                "formula": "L_fit+L_residual+L_orth",
                "weights": {"fit": 1.0, "residual": 1.0, "orth": 1.0},
                "matcher": "strict_exact_fixture",
            },
            optimizer_audit=[
                {
                    "node_id": patch.node_id,
                    "operation": patch.operation,
                    "rule": patch.rule,
                    "gradient_ids": list(patch.gradient_ids),
                }
                for patch in patches
            ],
            optimizer_step=0,
            train_asof="2021-06-30T09:00:00",
            label_cutoff="2021-06-30T09:00:00",
            serving_start="2021-07-01T00:00:00",
            serving_end="2021-07-31T23:59:59",
        )
        restored, checkpoint_manifest = checkpoint_store.load_checkpoint(
            cfg,
            checkpoint_path.name,
        )
        if restored.context_hash != selected_state.context_hash:
            raise FixtureDryRunError("fixture checkpoint round-trip 失败")

        manifest = {
            "schema_version": FIXTURE_SCHEMA,
            "config_hash": cfg.config_hash,
            "experiment": cfg.experiment,
            "formal_data_consumed": False,
            "external_model_invoked": False,
            "matrix_channels": list(channels),
            "bundle_hash": bundle.bundle_hash,
            "visible_source_document_ids": list(
                bundle.allowed_source_document_ids
            ),
            "target_and_same_time_hidden": True,
            "network": {
                "layer_1_count": len(trace.layer_1),
                "layer_2_count": len(trace.layer_2),
                "alpha_head_count": len(trace.report_plan.alpha_heads),
                "beta_head_count": len(
                    trace.report_plan.beta_head_node_ids
                ),
                "initial_context_hash": state.context_hash,
                "candidate_context_hash": candidate_state.context_hash,
                "selected_context_hash": selected_state.context_hash,
            },
            "report_plan_hash": trace.report_plan.plan_hash,
            "loss": {
                "fit": loss.fit,
                "residual": loss.residual,
                "orth": loss.orth,
                "total": loss.total,
            },
            "backward": {
                "gradient_event_count": len(events),
                "node_summary_count": len(summaries),
            },
            "optimizer": {
                "patch_count": len(patches),
                "acceptance": asdict(acceptance),
                "selected_old_checkpoint": True,
            },
            "decoder": decoded.to_dict(),
            "checkpoint": {
                "checkpoint_id": checkpoint_path.name,
                "checkpoint_hash": checkpoint_hash,
                "manifest_hash": _hash_text(
                    _canonical_json(checkpoint_manifest)
                ),
                "resume_deleted": not checkpoint_store.resume_path.exists(),
            },
            "passed": True,
        }
        path = self.writer.root / "fixture_manifest.json"
        tmp = path.with_suffix(".json.tmp")
        tmp.write_text(_canonical_json(manifest), encoding="utf-8")
        tmp.replace(path)
        self.writer.finalize(
            version="v1.2.0",
            code_hash=sha256(Path(__file__).read_bytes()).hexdigest(),
            extra={
                "config_hash": cfg.config_hash,
                "passed": True,
                "formal_data_consumed": False,
                "checkpoint_hash": checkpoint_hash,
            },
        )
        return manifest
