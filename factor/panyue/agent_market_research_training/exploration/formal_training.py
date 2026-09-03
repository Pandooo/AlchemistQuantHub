"""首 Fold 自然月训练状态机：forward → backward → replay → Prompt step。"""

from __future__ import annotations

import json
from collections.abc import Mapping
from dataclasses import asdict, dataclass
from hashlib import sha256
from pathlib import Path
from typing import TYPE_CHECKING, Any

from quant_core.data.adapter.cache_writer import CacheWriter

from .canary import ModelVintageCanary
from .checkpoint import (
    ContextCheckpointStore,
    ResumeIdentityMismatch,
    _state_from_payload,
    _state_payload,
)
from .config import ConfigBound, ProjectConfig
from .formal_acceptance import (
    FormalAcceptancePending,
    FormalAcceptanceResult,
    FormalAcceptanceRunner,
)
from .formal_batch import FormalBatchPending, FormalBatchRunner
from .formal_corpus import FormalCorpus
from .formal_embedding import FormalEmbeddingStore
from .formal_prompt_step import (
    FormalAttributionOnlyStep,
    FormalPromptStepRunner,
)
from .formal_replay import DeterministicReplaySelector

if TYPE_CHECKING:
    from .initializer import ContextNetworkState


FORMAL_TRAINING_SCHEMA = "formal_context_training.v1.6"
FORMAL_TRAINING_CACHE_NAME = "market_research_training_v1_6_training"

# 一次性控制面迁移白名单。它不是可调训练参数，刻意不进入 config hash：只有
# 下列已审计 v1.6.0 稀疏月产物可以推进当前 p3 游标，任何未来身份均 fail closed。
VERIFIED_NOOP_PREFIX_MIGRATION: Mapping[str, Any] = {
    "schema_version": "verified_structural_noop_prefix_policy.v1",
    "source_identity": {
        "config_hash": "91696f785d7e086d8761d641c23d00bcb360bb23ee09f175c6bac64c68c2bcdd",
        "dataset_hash": "f292be76dbd42f78005636959cb3d3117d586a8e038990ee008eed6aa232eb72",
        "checkpoint_hash": "28c76b0732388b344b141e1510728814707bb194e4095eb3991016316c4fd3ea",
        "model_vintage": "f6eb65030f917e4992c61d85d04b4ad8bb17415866b264d927de391740504218",
    },
    "source_resume_hash": "c1c54068a8c6d5ec94078ea6cb2494e71c8e8f4e089da9df0adb460266b9e1f6",
    "source_resume_sha256": "7936eb80d51d5dd8957ca35eeebd0c7c72f9fe0229235832792417ae94640a7e",
    "target_identity": {
        "config_hash": "47057bd3feaaf7bbc21ef53af0c7f41c99472cd39bafa5706a20ff2e98c2d920",
        "dataset_hash": "f292be76dbd42f78005636959cb3d3117d586a8e038990ee008eed6aa232eb72",
        "checkpoint_hash": "abe9b153d4951c8b7e2304dcddb020f1810d13d36f037729a7ddd6cb102ca5ec",
        "model_vintage": "4fd3971b5b4e48abb05f1c82a077f83519d718cc297618edf5a1948e423e64a9",
    },
    "initial_context_hash": "6d6a62e4c94c0f5025126f77f4376cca8c62932da88cc68062e88eb89ca42810",
    "expected_prefix_month_count": 1,
    "expected_source_gradient_summary_count": 16,
    "artifacts": {
        "epoch_0001__2016-06": {
            "document_ids": ["mac:article:000000000000003"],
            "batch_manifest_sha256": "cd9334537bbb5f7f4b316e72daf2505f9a45b4395d0c81a802332c0e52012b62",
            "attribution_sha256": "74f3462a5fa9b30041c6d0f9b503f6902408ed7869bc7662a58ab732759358e1",
        }
    },
}


class FormalTrainingError(RuntimeError):
    """月度游标、初始状态、resume 或正式组件身份不一致。"""


@dataclass(frozen=True)
class FormalTrainingResolution:
    """训练完成时返回 state；待 embedding/业务策略时 state 为 None。"""

    state: ContextNetworkState | None
    detail: Mapping[str, Any]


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
    temporary = path.with_suffix(path.suffix + ".tmp")
    temporary.write_text(
        json.dumps(value, ensure_ascii=False, sort_keys=True, indent=2) + "\n",
        encoding="utf-8",
    )
    temporary.replace(path)


def _embedding_detail(
    pending: FormalBatchPending | FormalAcceptancePending,
    *,
    phase: str,
) -> dict[str, Any]:
    job = pending.embedding_job
    path = Path(job.input_path)
    return {
        "status": "AWAITING_EMBEDDING",
        "phase": phase,
        "job_id": job.job_id,
        "input_count": job.input_count,
        "reused_count": job.reused_count,
        "input_path": str(path),
        "input_bytes": path.stat().st_size,
    }


def _load_hashed_json_artifact(
    path: Path,
    *,
    hash_field: str,
) -> tuple[dict[str, Any], str]:
    if not path.is_file():
        raise FormalTrainingError(f"结构性 no-op 迁移缺源产物: {path}")
    raw = path.read_bytes()
    raw_sha256 = sha256(raw).hexdigest()
    try:
        loaded = json.loads(raw.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise FormalTrainingError(f"结构性 no-op 源产物不是合法 JSON: {path}") from exc
    if not isinstance(loaded, Mapping):
        raise FormalTrainingError(f"结构性 no-op 源产物顶层不是对象: {path}")
    payload = dict(loaded)
    claimed = payload.pop(hash_field, None)
    if claimed != _hash_json(payload):
        raise FormalTrainingError(f"结构性 no-op 源产物 {hash_field} 漂移: {path}")
    return {**payload, hash_field: claimed}, raw_sha256


def _state_training_signature(state: Any) -> str:
    """排除 config/G0瞬态中心，只比较会影响后续 Prompt 优化的冻结结构。"""

    return _hash_json(
        {
            "schema_version": state.schema_version,
            "dataset_hash": state.dataset_hash,
            "topic_registry_version": state.topic_registry_version,
            "embedding_model": state.embedding_model,
            "master_seed": state.master_seed,
            "initializer_version": state.initializer_version,
            "prompt_hashes": state.prompt_hashes,
            "beta_prototypes": state.beta_prototypes,
            "layer_2_head_membership": state.layer_2_head_membership,
        }
    )


def _audit_path(path: Path) -> str:
    try:
        return str(path.resolve().relative_to(Path.cwd().resolve()))
    except ValueError:
        return str(path.resolve())


class FormalTrainingCoordinator(ConfigBound):
    """按自然月原子 resume；任何月内 Prompt 始终冻结。"""

    def __init__(
        self,
        cfg: ProjectConfig,
        *,
        formal_initializer: Any | None = None,
        canary: ModelVintageCanary | Any | None = None,
        corpus: FormalCorpus | Any | None = None,
        batch_runner: FormalBatchRunner | Any | None = None,
        prompt_step_runner: FormalPromptStepRunner | Any | None = None,
        acceptance_runner: FormalAcceptanceRunner | Any | None = None,
        checkpoint_store: ContextCheckpointStore | Any | None = None,
        output_root: str | Path | None = None,
        noop_prefix_migration: Mapping[str, Any] | None = VERIFIED_NOOP_PREFIX_MIGRATION,
    ) -> None:
        super().__init__(cfg)
        self.formal_initializer = formal_initializer
        self.canary = canary or ModelVintageCanary(cfg)
        self.corpus = corpus
        self.batch_runner = batch_runner
        self.prompt_step_runner = prompt_step_runner
        self.acceptance_runner = acceptance_runner
        self.checkpoint_store = checkpoint_store or ContextCheckpointStore(cfg)
        self.noop_prefix_migration = (
            dict(noop_prefix_migration)
            if noop_prefix_migration is not None
            else None
        )
        self.writer = CacheWriter(
            "panyue",
            "agent",
            FORMAL_TRAINING_CACHE_NAME,
            root=output_root,
        )

    def run(self, cfg: ProjectConfig) -> Mapping[str, Any]:
        return self.resolve(cfg).detail

    def resolve(self, cfg: ProjectConfig) -> FormalTrainingResolution:
        self.require_config(cfg)
        initializer = self.formal_initializer
        if initializer is None:
            from .runner import FormalInitializationCoordinator

            initializer = FormalInitializationCoordinator(cfg)
        initialized = initializer.resolve(cfg)
        initial_state = initialized.state
        if initial_state is None:
            return FormalTrainingResolution(state=None, detail=initialized.detail)

        corpus, batch_runner, prompt_runner, acceptance_runner = self._components(
            cfg,
            state=initial_state,
        )
        if corpus.dataset_hash != initial_state.dataset_hash:
            raise FormalTrainingError("initializer 与 FormalCorpus dataset_hash 不一致")
        vintage = self.canary.load_manifest(cfg)
        model_vintage_hash = str(vintage.get("model_vintage_hash") or "")
        if len(model_vintage_hash) != 64:
            raise FormalTrainingError("canary model_vintage_hash 非法")
        anchor_hash = _hash_json(
            {
                "schema_version": FORMAL_TRAINING_SCHEMA,
                "config_hash": cfg.config_hash,
                "dataset_hash": corpus.dataset_hash,
                "initial_context_hash": initial_state.context_hash,
                "model_vintage_hash": model_vintage_hash,
            }
        )
        batches = tuple(
            corpus.monthly_batches(cfg, split="train").items()
        )
        if not batches:
            raise FormalTrainingError("train monthly batches 为空")
        early_stop_samples = tuple(
            corpus.samples(cfg, split="early_stop_validation")
        )
        if not early_stop_samples:
            raise FormalTrainingError("early-stop validation 样本为空")

        state = initial_state
        best_state = initial_state
        epoch_index = 0
        next_month_index = 0
        patience_count = 0
        month_records: list[dict[str, Any]] = []
        epoch_records: list[dict[str, Any]] = []
        migration_detail: Mapping[str, Any] | None = None
        try:
            resume = self.checkpoint_store.load_resume(
                cfg,
                dataset_hash=corpus.dataset_hash,
                checkpoint_hash=anchor_hash,
                model_vintage_hash=model_vintage_hash,
            )
        except ResumeIdentityMismatch as identity_error:
            resume, migration_detail = self._migrate_verified_noop_prefix(
                cfg,
                initial_state=initial_state,
                batches=batches,
                batch_runner=batch_runner,
                prompt_runner=prompt_runner,
                anchor_hash=anchor_hash,
                model_vintage_hash=model_vintage_hash,
                identity_error=identity_error,
            )
        if resume is not None:
            state, cursor, _ = resume
            (
                epoch_index,
                next_month_index,
                patience_count,
                best_state,
                month_records,
                epoch_records,
            ) = self._validate_cursor(
                cursor,
                current_state=state,
                initial_state=initial_state,
                batches=batches,
                anchor_hash=anchor_hash,
            )
            if migration_detail is not None:
                self._persist_progress(
                    cfg,
                    state=state,
                    best_state=best_state,
                    anchor_hash=anchor_hash,
                    model_vintage_hash=model_vintage_hash,
                    epoch_index=epoch_index,
                    next_month_index=next_month_index,
                    patience_count=patience_count,
                    month_records=month_records,
                    epoch_records=epoch_records,
                    status="TRAINING_IN_PROGRESS",
                    pending_detail={"resume_migration": dict(migration_detail)},
                )
        max_epochs = int(cfg.get("training.early_stopping.safety_max_epochs"))
        patience_limit = int(cfg.get("training.early_stopping.patience"))

        while epoch_index < max_epochs:
            epoch_number = epoch_index + 1
            epoch_start_context_hash = best_state.context_hash
            for month_index in range(next_month_index, len(batches)):
                calendar_month, samples = batches[month_index]
                batch_id = f"epoch_{epoch_number:04d}__{calendar_month}"
                context_hash_before = state.context_hash
                batch = batch_runner.run_or_prepare_embedding(
                    cfg,
                    state=state,
                    samples=samples,
                    stage="train",
                    batch_id=batch_id,
                    model_vintage_hash=model_vintage_hash,
                    allow_backward=True,
                )
                if isinstance(batch, FormalBatchPending):
                    detail = {
                        **_embedding_detail(
                            batch,
                            phase=f"train/epoch_{epoch_number:04d}/{calendar_month}/{batch.phase}",
                        ),
                        "epoch": epoch_number,
                        "completed_months_in_epoch": month_index,
                        "total_months_per_epoch": len(batches),
                        "patience_count": patience_count,
                        "context_hash": state.context_hash,
                        "best_context_hash": best_state.context_hash,
                    }
                    self._save_resume_and_progress(
                        cfg,
                        state=state,
                        best_state=best_state,
                        initial_state=initial_state,
                        anchor_hash=anchor_hash,
                        model_vintage_hash=model_vintage_hash,
                        epoch_index=epoch_index,
                        next_month_index=month_index,
                        patience_count=patience_count,
                        month_records=month_records,
                        epoch_records=epoch_records,
                        status="AWAITING_EMBEDDING",
                        pending_detail=detail,
                        gradients=tuple(),
                    )
                    return FormalTrainingResolution(state=None, detail=detail)

                step = prompt_runner.prepare(
                    cfg,
                    state=state,
                    batch=batch,
                    model_vintage_hash=model_vintage_hash,
                )
                if isinstance(step, FormalAttributionOnlyStep):
                    if step.context_hash != state.context_hash:
                        raise FormalTrainingError(
                            "attribution-only context_hash 漂移"
                        )
                    month_record = {
                        "epoch": epoch_number,
                        "calendar_month": calendar_month,
                        "batch_id": batch_id,
                        "sample_count": len(samples),
                        "context_hash_before": context_hash_before,
                        "context_hash_after": state.context_hash,
                        "batch_hash": batch.batch_hash,
                        "tool_audit_ledger_hash": batch.tool_audit_ledger_hash,
                        "prompt_step_hash": step.attribution_hash,
                        "attribution_hash": step.attribution_hash,
                        "acceptance_hash": None,
                        "acceptance_verdict": step.policy_status,
                        "selected_patch_node_ids": [],
                        "required": step.required,
                        "available": step.available,
                        "prompt_patch_count": 0,
                        "replay_executed": False,
                        "optimizer_step_executed": False,
                        "context_updated": False,
                    }
                    month_records.append(month_record)
                    self._save_resume_and_progress(
                        cfg,
                        state=state,
                        best_state=best_state,
                        initial_state=initial_state,
                        anchor_hash=anchor_hash,
                        model_vintage_hash=model_vintage_hash,
                        epoch_index=epoch_index,
                        next_month_index=month_index + 1,
                        patience_count=patience_count,
                        month_records=month_records,
                        epoch_records=epoch_records,
                        status="TRAINING_IN_PROGRESS",
                        pending_detail={
                            "last_month_status": step.policy_status,
                            "last_attribution_hash": step.attribution_hash,
                        },
                        gradients=step.gradients,
                    )
                    continue

                acceptance = acceptance_runner.run_or_prepare_embedding(
                    cfg,
                    state=state,
                    step=step,
                    model_vintage_hash=model_vintage_hash,
                )
                if isinstance(acceptance, FormalAcceptancePending):
                    detail = {
                        **_embedding_detail(
                            acceptance,
                            phase=f"train/epoch_{epoch_number:04d}/{calendar_month}/{acceptance.phase}",
                        ),
                        "epoch": epoch_number,
                        "completed_months_in_epoch": month_index,
                        "total_months_per_epoch": len(batches),
                        "patience_count": patience_count,
                        "context_hash": state.context_hash,
                        "best_context_hash": best_state.context_hash,
                    }
                    self._save_resume_and_progress(
                        cfg,
                        state=state,
                        best_state=best_state,
                        initial_state=initial_state,
                        anchor_hash=anchor_hash,
                        model_vintage_hash=model_vintage_hash,
                        epoch_index=epoch_index,
                        next_month_index=month_index,
                        patience_count=patience_count,
                        month_records=month_records,
                        epoch_records=epoch_records,
                        status="AWAITING_EMBEDDING",
                        pending_detail=detail,
                        gradients=step.gradients,
                    )
                    return FormalTrainingResolution(state=None, detail=detail)
                if not isinstance(acceptance, FormalAcceptanceResult):
                    raise FormalTrainingError("acceptance runner 返回未知对象")

                state = acceptance.state_after
                month_records.append(
                    {
                        "epoch": epoch_number,
                        "calendar_month": calendar_month,
                        "batch_id": batch_id,
                        "sample_count": len(samples),
                        "context_hash_before": context_hash_before,
                        "context_hash_after": state.context_hash,
                        "batch_hash": batch.batch_hash,
                        "tool_audit_ledger_hash": batch.tool_audit_ledger_hash,
                        "prompt_step_hash": step.step_hash,
                        "acceptance_hash": acceptance.acceptance_hash,
                        "acceptance_verdict": acceptance.verdict,
                        "selected_patch_node_ids": list(
                            acceptance.selected_patch_node_ids
                        ),
                        "prompt_patch_count": len(step.patches),
                        "replay_executed": True,
                        "optimizer_step_executed": True,
                        "context_updated": state.context_hash
                        != context_hash_before,
                    }
                )
                self._save_resume_and_progress(
                    cfg,
                    state=state,
                    best_state=best_state,
                    initial_state=initial_state,
                    anchor_hash=anchor_hash,
                    model_vintage_hash=model_vintage_hash,
                    epoch_index=epoch_index,
                    next_month_index=month_index + 1,
                    patience_count=patience_count,
                    month_records=month_records,
                    epoch_records=epoch_records,
                    status="TRAINING_IN_PROGRESS",
                    pending_detail={},
                    gradients=step.gradients,
                )

            compared = acceptance_runner.compare_states_or_prepare_embedding(
                cfg,
                baseline_state=best_state,
                candidate_state=state,
                samples=early_stop_samples,
                batch_id=f"early_stop_epoch_{epoch_number:04d}",
                candidate_id=(
                    f"epoch_{epoch_number:04d}_{state.context_hash[:12]}"
                ),
                model_vintage_hash=model_vintage_hash,
                required_split="early_stop_validation",
            )
            if isinstance(compared, FormalAcceptancePending):
                detail = {
                    **_embedding_detail(
                        compared,
                        phase=f"early_stop/epoch_{epoch_number:04d}/{compared.phase}",
                    ),
                    "epoch": epoch_number,
                    "completed_months_in_epoch": len(batches),
                    "total_months_per_epoch": len(batches),
                    "patience_count": patience_count,
                    "candidate_context_hash": state.context_hash,
                    "best_context_hash": best_state.context_hash,
                }
                self._save_resume_and_progress(
                    cfg,
                    state=state,
                    best_state=best_state,
                    initial_state=initial_state,
                    anchor_hash=anchor_hash,
                    model_vintage_hash=model_vintage_hash,
                    epoch_index=epoch_index,
                    next_month_index=len(batches),
                    patience_count=patience_count,
                    month_records=month_records,
                    epoch_records=epoch_records,
                    status="AWAITING_EMBEDDING",
                    pending_detail=detail,
                    gradients=tuple(),
                )
                return FormalTrainingResolution(state=None, detail=detail)

            verdict = str(compared.acceptance.verdict)
            best_before_hash = best_state.context_hash
            candidate_hash = state.context_hash
            if verdict == "ACCEPTED":
                best_state = compared.candidate_state
                patience_count = 0
            elif verdict in {"REJECTED", "INCONCLUSIVE"}:
                patience_count += 1
            else:
                raise FormalTrainingError(
                    f"未知 early-stop verdict: {verdict}"
                )
            epoch_records.append(
                {
                    "epoch": epoch_number,
                    "epoch_start_context_hash": epoch_start_context_hash,
                    "candidate_context_hash": candidate_hash,
                    "best_context_hash_before": best_before_hash,
                    "best_context_hash_after": best_state.context_hash,
                    "validation_split": "early_stop_validation",
                    "validation_sample_count": compared.sample_count,
                    "validation_repeats": compared.repeats,
                    "validation_verdict": verdict,
                    "validation_acceptance": asdict(compared.acceptance),
                    "validation_hard_gates": dict(compared.hard_gates),
                    "validation_comparison_hash": compared.comparison_hash,
                    "patience_count_after": patience_count,
                    "accepted_month_steps": sum(
                        item["acceptance_verdict"] == "ACCEPTED"
                        for item in month_records
                    ),
                    "month_records": json.loads(
                        _canonical_json(month_records)
                    ),
                    "month_records_hash": _hash_json(month_records),
                }
            )
            epoch_index += 1
            state = best_state
            next_month_index = 0
            month_records = []

            if patience_count >= patience_limit:
                detail = self._completion_detail(
                    corpus=corpus,
                    initial_state=initial_state,
                    best_state=best_state,
                    model_vintage_hash=model_vintage_hash,
                    anchor_hash=anchor_hash,
                    batches=batches,
                    epoch_records=epoch_records,
                    patience_count=patience_count,
                )
                self._save_resume_and_progress(
                    cfg,
                    state=best_state,
                    best_state=best_state,
                    initial_state=initial_state,
                    anchor_hash=anchor_hash,
                    model_vintage_hash=model_vintage_hash,
                    epoch_index=epoch_index,
                    next_month_index=0,
                    patience_count=patience_count,
                    month_records=month_records,
                    epoch_records=epoch_records,
                    status="TRAIN_COMPLETE",
                    pending_detail={"stop_reason": "EARLY_STOP_PATIENCE"},
                    gradients=tuple(),
                )
                return FormalTrainingResolution(state=best_state, detail=detail)

            self._save_resume_and_progress(
                cfg,
                state=state,
                best_state=best_state,
                initial_state=initial_state,
                anchor_hash=anchor_hash,
                model_vintage_hash=model_vintage_hash,
                epoch_index=epoch_index,
                next_month_index=0,
                patience_count=patience_count,
                month_records=month_records,
                epoch_records=epoch_records,
                status="TRAINING_IN_PROGRESS",
                pending_detail={"last_epoch_verdict": verdict},
                gradients=tuple(),
            )

        detail = {
            "status": "AWAITING_MAX_EPOCH_ALIGNMENT",
            "schema_version": FORMAL_TRAINING_SCHEMA,
            "dataset_hash": corpus.dataset_hash,
            "model_vintage_hash": model_vintage_hash,
            "training_anchor_hash": anchor_hash,
            "epochs_completed": len(epoch_records),
            "safety_max_epochs": max_epochs,
            "patience_count": patience_count,
            "best_context_hash": best_state.context_hash,
            "epoch_records_hash": _hash_json(epoch_records),
        }
        self._persist_progress(
            cfg,
            state=best_state,
            best_state=best_state,
            anchor_hash=anchor_hash,
            model_vintage_hash=model_vintage_hash,
            epoch_index=epoch_index,
            next_month_index=0,
            patience_count=patience_count,
            month_records=[],
            epoch_records=epoch_records,
            status="AWAITING_MAX_EPOCH_ALIGNMENT",
            pending_detail=detail,
        )
        return FormalTrainingResolution(state=None, detail=detail)

    def _components(
        self,
        cfg: ProjectConfig,
        *,
        state: ContextNetworkState,
    ) -> tuple[Any, Any, Any, Any]:
        corpus = self.corpus or FormalCorpus(cfg)
        if all(
            value is not None
            for value in (
                self.batch_runner,
                self.prompt_step_runner,
                self.acceptance_runner,
            )
        ):
            return (
                corpus,
                self.batch_runner,
                self.prompt_step_runner,
                self.acceptance_runner,
            )
        from .context_network import ContextNetwork
        from .formal_trace import FormalTraceRunner

        store = FormalEmbeddingStore(cfg, dataset_hash=state.dataset_hash)
        network = ContextNetwork(cfg, embedder=store)
        trace_runner = FormalTraceRunner(
            cfg,
            network=network,
            corpus=corpus,
        )
        batch_runner = self.batch_runner or FormalBatchRunner(
            cfg,
            network=network,
            corpus=corpus,
            embedding_store=store,
            trace_runner=trace_runner,
        )
        prompt_runner = self.prompt_step_runner or FormalPromptStepRunner(
            cfg,
            replay_selector=DeterministicReplaySelector(
                cfg,
                embedder=store,
            ),
        )
        acceptance_runner = self.acceptance_runner or FormalAcceptanceRunner(
            cfg,
            network=network,
            corpus=corpus,
            embedding_store=store,
            trace_runner=trace_runner,
        )
        return corpus, batch_runner, prompt_runner, acceptance_runner

    def _migrate_verified_noop_prefix(
        self,
        cfg: ProjectConfig,
        *,
        initial_state: ContextNetworkState,
        batches: tuple[tuple[str, Any], ...],
        batch_runner: Any,
        prompt_runner: Any,
        anchor_hash: str,
        model_vintage_hash: str,
        identity_error: ResumeIdentityMismatch,
    ) -> tuple[
        tuple[ContextNetworkState, Mapping[str, Any], tuple[dict[str, Any], ...]],
        Mapping[str, Any],
    ]:
        policy = self.noop_prefix_migration
        if policy is None:
            raise identity_error

        def require(condition: bool, message: str) -> None:
            if not condition:
                raise FormalTrainingError(
                    f"结构性 no-op resume 迁移拒绝: {message}"
                ) from identity_error

        target_identity = dict(policy.get("target_identity") or {})
        actual_target_identity = {
            "config_hash": cfg.config_hash,
            "dataset_hash": initial_state.dataset_hash,
            "checkpoint_hash": anchor_hash,
            "model_vintage": model_vintage_hash,
        }
        require(
            actual_target_identity == target_identity,
            "当前运行不属于冻结 p3 目标身份",
        )
        require(
            initial_state.context_hash == policy.get("initial_context_hash"),
            "当前初始 Context 不属于冻结 p3 状态",
        )
        snapshot = self.checkpoint_store.read_resume_snapshot(cfg)
        require(snapshot is not None, "active resume 在身份检查后消失")
        assert snapshot is not None
        require(
            snapshot.raw_sha256 == policy.get("source_resume_sha256"),
            "源 resume bytes SHA256 未命中白名单",
        )
        require(
            snapshot.payload.get("resume_hash")
            == policy.get("source_resume_hash"),
            "源 resume_hash 未命中白名单",
        )
        source_identity = dict(policy.get("source_identity") or {})
        require(
            snapshot.payload.get("identity") == source_identity,
            "源 resume identity 未命中白名单",
        )
        require(
            snapshot.payload.get("schema_version") == "context_resume.v1.6",
            "源 resume schema 非 context_resume.v1.6",
        )
        source_gradients = snapshot.payload.get("gradient_summaries")
        require(isinstance(source_gradients, list), "源 gradient_summaries 非数组")
        require(
            len(source_gradients)
            == int(policy.get("expected_source_gradient_summary_count", -1)),
            "源 gradient_summaries 数量漂移",
        )
        try:
            source_state = _state_from_payload(snapshot.payload["state"])
            source_cursor = dict(snapshot.payload["cursor"])
            source_best_state = _state_from_payload(source_cursor["best_state"])
        except (KeyError, TypeError, ValueError) as exc:
            raise FormalTrainingError(
                "结构性 no-op resume 迁移拒绝: 源 state/cursor 无法解析"
            ) from exc

        expected_structure = _state_training_signature(initial_state)
        for label, source in (
            ("current", source_state),
            ("best", source_best_state),
        ):
            require(
                source.config_hash == source_identity["config_hash"],
                f"源 {label} state config_hash 漂移",
            )
            require(
                source.dataset_hash == source_identity["dataset_hash"],
                f"源 {label} state dataset_hash 漂移",
            )
            require(
                source.context_hash == initial_state.context_hash,
                f"源 {label} Prompt 已发生变化",
            )
            require(
                _state_training_signature(source) == expected_structure,
                f"源 {label} Prompt/八算子/β投影与当前 p3 不同",
            )

        expected_prefix_count = int(policy.get("expected_prefix_month_count", -1))
        require(expected_prefix_count == 1, "当前协议只允许一个稀疏月前缀")
        require(
            source_cursor.get("schema_version")
            == "formal_training_cursor.v1.6"
            and source_cursor.get("stage") == "train",
            "源 cursor schema/stage 漂移",
        )
        require(
            source_cursor.get("initial_context_hash")
            == initial_state.context_hash
            and source_cursor.get("current_context_hash")
            == initial_state.context_hash
            and source_cursor.get("best_context_hash")
            == initial_state.context_hash,
            "源 cursor Context 不是恒等映射",
        )
        require(
            source_cursor.get("training_anchor_hash")
            == source_identity["checkpoint_hash"],
            "源 cursor training anchor 漂移",
        )
        require(
            int(source_cursor.get("epoch_index", -1)) == 0
            and int(source_cursor.get("next_month_index", -1))
            == expected_prefix_count
            and int(source_cursor.get("patience_count", -1)) == 0,
            "源 cursor 不是 epoch 1 起点连续前缀",
        )
        require(
            source_cursor.get("epoch_records") == [],
            "源 cursor 已包含 epoch 评价，不能作稀疏前缀迁移",
        )
        source_month_records = source_cursor.get("month_records")
        require(
            isinstance(source_month_records, list)
            and len(source_month_records) == expected_prefix_count,
            "源 month_records 数量与前缀游标不一致",
        )
        replay_required = int(cfg.get("training.acceptance_replay_samples"))
        require(replay_required == 4, "当前 replay 下限已偏离冻结值4")
        artifacts = policy.get("artifacts")
        require(isinstance(artifacts, Mapping), "迁移白名单缺 artifacts")

        normalized_records: list[dict[str, Any]] = []
        source_files: list[dict[str, Any]] = []
        for month_index, raw_record in enumerate(source_month_records):
            require(isinstance(raw_record, Mapping), "源月记录不是对象")
            record = dict(raw_record)
            calendar_month, samples = batches[month_index]
            expected_batch_id = f"epoch_0001__{calendar_month}"
            current_document_ids = [str(sample.document_id) for sample in samples]
            artifact_policy = artifacts.get(expected_batch_id)
            require(
                isinstance(artifact_policy, Mapping),
                f"{expected_batch_id} 未命中源产物白名单",
            )
            assert isinstance(artifact_policy, Mapping)
            require(
                artifact_policy.get("document_ids") == current_document_ids,
                f"{expected_batch_id} 当前 document_ids 与白名单不同",
            )
            require(
                record.get("epoch") == 1
                and record.get("calendar_month") == calendar_month
                and record.get("batch_id") == expected_batch_id,
                f"{expected_batch_id} 不是当前月序列同位置前缀",
            )
            require(
                int(record.get("sample_count", -1)) == len(samples)
                and int(record.get("available", -1)) == len(samples)
                and len(samples) < replay_required,
                f"{expected_batch_id} 不满足当前稀疏样本阈值",
            )
            require(
                int(record.get("required", -1)) == replay_required,
                f"{expected_batch_id} replay required 漂移",
            )
            require(
                record.get("acceptance_verdict")
                == "ATTRIBUTION_ONLY_NO_STEP"
                and record.get("acceptance_hash") is None,
                f"{expected_batch_id} 曾形成候选 checkpoint",
            )
            require(
                record.get("selected_patch_node_ids") == []
                and int(record.get("prompt_patch_count", -1)) == 0
                and record.get("replay_executed") is False
                and record.get("optimizer_step_executed") is False
                and record.get("context_updated") is False,
                f"{expected_batch_id} 不是零 patch/replay/step",
            )
            require(
                record.get("context_hash_before") == initial_state.context_hash
                and record.get("context_hash_after")
                == initial_state.context_hash,
                f"{expected_batch_id} Context 发生过变化",
            )

            batch_manifest_path = (
                Path(batch_runner.writer.root)
                / source_identity["config_hash"]
                / source_identity["dataset_hash"]
                / "train"
                / expected_batch_id
                / initial_state.context_hash
                / source_identity["model_vintage"]
                / "batch_manifest.json"
            )
            batch_manifest, batch_raw_sha256 = _load_hashed_json_artifact(
                batch_manifest_path,
                hash_field="batch_hash",
            )
            require(
                batch_raw_sha256
                == artifact_policy.get("batch_manifest_sha256"),
                f"{expected_batch_id} batch manifest bytes SHA256 漂移",
            )
            expected_batch_identity = {
                "schema_version": "formal_context_batch.v1.5",
                "config_hash": source_identity["config_hash"],
                "dataset_hash": source_identity["dataset_hash"],
                "context_hash": initial_state.context_hash,
                "model_vintage_hash": source_identity["model_vintage"],
                "stage": "train",
                "batch_id": expected_batch_id,
                "allow_backward": True,
                "document_ids": current_document_ids,
            }
            require(
                {
                    key: batch_manifest.get(key)
                    for key in expected_batch_identity
                }
                == expected_batch_identity,
                f"{expected_batch_id} batch manifest identity/document_ids 漂移",
            )
            require(
                batch_manifest.get("batch_hash") == record.get("batch_hash"),
                f"{expected_batch_id} resume 与 batch_hash 未闭合",
            )

            attribution_path = (
                Path(prompt_runner.writer.root)
                / source_identity["config_hash"]
                / source_identity["dataset_hash"]
                / expected_batch_id
                / initial_state.context_hash
                / source_identity["model_vintage"]
                / "attribution_only.json"
            )
            attribution, attribution_raw_sha256 = _load_hashed_json_artifact(
                attribution_path,
                hash_field="attribution_hash",
            )
            require(
                attribution_raw_sha256
                == artifact_policy.get("attribution_sha256"),
                f"{expected_batch_id} attribution bytes SHA256 漂移",
            )
            expected_attribution = {
                "schema_version": "formal_attribution_only_step.v1.6",
                "config_hash": source_identity["config_hash"],
                "dataset_hash": source_identity["dataset_hash"],
                "model_vintage_hash": source_identity["model_vintage"],
                "batch_id": expected_batch_id,
                "batch_hash": record.get("batch_hash"),
                "context_hash": initial_state.context_hash,
                "required": replay_required,
                "available": len(samples),
                "policy_status": "ATTRIBUTION_ONLY_NO_STEP",
                "prompt_patch_count": 0,
                "replay_count": 0,
                "optimizer_step_executed": False,
                "cross_month_fill": False,
                "sampling_with_replacement": False,
            }
            require(
                {key: attribution.get(key) for key in expected_attribution}
                == expected_attribution,
                f"{expected_batch_id} attribution 不是冻结 no-step 分支",
            )
            require(
                attribution.get("attribution_hash")
                == record.get("attribution_hash")
                == record.get("prompt_step_hash"),
                f"{expected_batch_id} attribution hash 未与 resume 闭合",
            )
            source_files.append(
                {
                    "batch_id": expected_batch_id,
                    "document_ids": current_document_ids,
                    "batch_manifest_path": _audit_path(batch_manifest_path),
                    "batch_manifest_sha256": batch_raw_sha256,
                    "batch_hash": batch_manifest["batch_hash"],
                    "attribution_path": _audit_path(attribution_path),
                    "attribution_sha256": attribution_raw_sha256,
                    "attribution_hash": attribution["attribution_hash"],
                }
            )
            normalized_records.append(
                {
                    **record,
                    "result_origin": "verified_structural_noop_prefix_reuse",
                    "source_config_hash": source_identity["config_hash"],
                    "source_model_vintage_hash": source_identity["model_vintage"],
                    "source_resume_hash": snapshot.payload["resume_hash"],
                    "source_resume_sha256": snapshot.raw_sha256,
                    "source_batch_manifest_sha256": batch_raw_sha256,
                    "source_attribution_sha256": attribution_raw_sha256,
                    "current_model_forward_executed": False,
                    "source_forward_used_for_optimizer": False,
                    "gradient_summaries_imported": 0,
                }
            )

        evidence_core = {
            "policy_schema_version": policy.get("schema_version"),
            "source_identity": source_identity,
            "target_identity": actual_target_identity,
            "source_resume_hash": snapshot.payload["resume_hash"],
            "source_resume_sha256": snapshot.raw_sha256,
            "prefix_month_count": expected_prefix_count,
            "replay_required": replay_required,
            "source_gradient_summary_count": len(source_gradients),
            "gradient_summaries_imported": 0,
            "current_state_source": "p3_initial_state",
            "source_forward_used_for_optimizer": False,
            "source_files": source_files,
            "gates": {
                "exact_source_whitelist": True,
                "target_identity": True,
                "training_structure_equal": True,
                "continuous_epoch_1_prefix": True,
                "current_document_ids_equal": True,
                "sample_count_below_replay_required": True,
                "zero_patch_replay_optimizer_context_update": True,
                "source_hash_chain_closed": True,
                "old_gradients_audit_only": True,
            },
        }
        evidence_hash = _hash_json(evidence_core)
        for record in normalized_records:
            record["migration_evidence_hash"] = evidence_hash
        target_cursor = self._cursor(
            initial_state=initial_state,
            current_state=initial_state,
            best_state=initial_state,
            anchor_hash=anchor_hash,
            epoch_index=0,
            next_month_index=expected_prefix_count,
            patience_count=0,
            month_records=normalized_records,
            epoch_records=[],
            pending_detail={
                "last_month_status": "ATTRIBUTION_ONLY_NO_STEP",
                "resume_migration_policy": "verified_structural_noop_prefix_reuse",
                "migration_evidence_hash": evidence_hash,
            },
        )
        migration = self.checkpoint_store.replace_resume_with_migration(
            cfg,
            source_snapshot=snapshot,
            state=initial_state,
            checkpoint_hash=anchor_hash,
            model_vintage_hash=model_vintage_hash,
            cursor=target_cursor,
            gradients=tuple(),
            evidence={**evidence_core, "evidence_hash": evidence_hash},
        )
        migrated = self.checkpoint_store.load_resume(
            cfg,
            dataset_hash=initial_state.dataset_hash,
            checkpoint_hash=anchor_hash,
            model_vintage_hash=model_vintage_hash,
        )
        require(migrated is not None, "目标 resume 提交后无法加载")
        assert migrated is not None
        return migrated, {
            **dict(migration),
            "policy": "verified_structural_noop_prefix_reuse",
            "prefix_month_count": expected_prefix_count,
            "next_batch_id": f"epoch_0001__{batches[expected_prefix_count][0]}",
            "migration_evidence_hash": evidence_hash,
            "source_gradient_summary_count": len(source_gradients),
            "gradient_summaries_imported": 0,
        }

    def _save_resume_and_progress(
        self,
        cfg: ProjectConfig,
        *,
        state: ContextNetworkState,
        best_state: ContextNetworkState,
        initial_state: ContextNetworkState,
        anchor_hash: str,
        model_vintage_hash: str,
        epoch_index: int,
        next_month_index: int,
        patience_count: int,
        month_records: list[dict[str, Any]],
        epoch_records: list[dict[str, Any]],
        status: str,
        pending_detail: Mapping[str, Any],
        gradients: tuple[Any, ...],
    ) -> None:
        cursor = self._cursor(
            initial_state=initial_state,
            current_state=state,
            best_state=best_state,
            anchor_hash=anchor_hash,
            epoch_index=epoch_index,
            next_month_index=next_month_index,
            patience_count=patience_count,
            month_records=month_records,
            epoch_records=epoch_records,
            pending_detail=pending_detail,
        )
        self.checkpoint_store.save_resume(
            cfg,
            state=state,
            checkpoint_hash=anchor_hash,
            model_vintage_hash=model_vintage_hash,
            cursor=cursor,
            gradients=gradients,
        )
        self._persist_progress(
            cfg,
            state=state,
            best_state=best_state,
            anchor_hash=anchor_hash,
            model_vintage_hash=model_vintage_hash,
            epoch_index=epoch_index,
            next_month_index=next_month_index,
            patience_count=patience_count,
            month_records=month_records,
            epoch_records=epoch_records,
            status=status,
            pending_detail=pending_detail,
        )

    @staticmethod
    def _cursor(
        *,
        initial_state: ContextNetworkState,
        current_state: ContextNetworkState,
        best_state: ContextNetworkState,
        anchor_hash: str,
        epoch_index: int,
        next_month_index: int,
        patience_count: int,
        month_records: list[dict[str, Any]],
        epoch_records: list[dict[str, Any]],
        pending_detail: Mapping[str, Any],
    ) -> dict[str, Any]:
        return {
            "schema_version": "formal_training_cursor.v1.6",
            "stage": "train",
            "initial_context_hash": initial_state.context_hash,
            "training_anchor_hash": anchor_hash,
            "current_context_hash": current_state.context_hash,
            "best_context_hash": best_state.context_hash,
            "best_state": _state_payload(best_state),
            "epoch_index": int(epoch_index),
            "next_month_index": int(next_month_index),
            "patience_count": int(patience_count),
            "month_records": json.loads(_canonical_json(month_records)),
            "epoch_records": json.loads(_canonical_json(epoch_records)),
            "pending_detail": json.loads(_canonical_json(pending_detail)),
        }

    @staticmethod
    def _validate_cursor(
        cursor: Mapping[str, Any],
        *,
        current_state: ContextNetworkState,
        initial_state: ContextNetworkState,
        batches: tuple[tuple[str, Any], ...],
        anchor_hash: str,
    ) -> tuple[
        int,
        int,
        int,
        ContextNetworkState,
        list[dict[str, Any]],
        list[dict[str, Any]],
    ]:
        expected = {
            "schema_version": "formal_training_cursor.v1.6",
            "stage": "train",
            "initial_context_hash": initial_state.context_hash,
            "training_anchor_hash": anchor_hash,
            "current_context_hash": current_state.context_hash,
        }
        if {key: cursor.get(key) for key in expected} != expected:
            raise FormalTrainingError("train resume cursor 身份漂移")
        try:
            epoch_index = int(cursor["epoch_index"])
            next_index = int(cursor["next_month_index"])
            patience_count = int(cursor["patience_count"])
            best_state = _state_from_payload(cursor["best_state"])
        except (KeyError, TypeError, ValueError) as exc:
            raise FormalTrainingError("train resume cursor 状态非法") from exc
        month_records = cursor.get("month_records")
        epoch_records = cursor.get("epoch_records")
        if (
            epoch_index < 0
            or next_index < 0
            or next_index > len(batches)
            or patience_count < 0
            or not isinstance(month_records, list)
            or len(month_records) != next_index
            or not isinstance(epoch_records, list)
            or len(epoch_records) != epoch_index
        ):
            raise FormalTrainingError("train resume cursor 位置非法")
        if (
            best_state.config_hash != current_state.config_hash
            or best_state.dataset_hash != current_state.dataset_hash
            or cursor.get("best_context_hash") != best_state.context_hash
        ):
            raise FormalTrainingError("train resume best_state 身份漂移")
        epoch_number = epoch_index + 1
        expected_ids = [
            f"epoch_{epoch_number:04d}__{month}"
            for month, _ in batches[:next_index]
        ]
        actual_ids = [
            str(value.get("batch_id") or "") for value in month_records
        ]
        if actual_ids != expected_ids:
            raise FormalTrainingError("train resume 月份序列漂移")
        expected_epochs = list(range(1, epoch_index + 1))
        actual_epochs = [
            int(value.get("epoch") or -1) for value in epoch_records
        ]
        if actual_epochs != expected_epochs:
            raise FormalTrainingError("train resume epoch 序列漂移")
        if next_index == 0 and current_state.context_hash != best_state.context_hash:
            raise FormalTrainingError("新 epoch 必须从 best_state 开始")
        return (
            epoch_index,
            next_index,
            patience_count,
            best_state,
            [dict(value) for value in month_records],
            [dict(value) for value in epoch_records],
        )

    @staticmethod
    def _completion_detail(
        *,
        corpus: Any,
        initial_state: ContextNetworkState,
        best_state: ContextNetworkState,
        model_vintage_hash: str,
        anchor_hash: str,
        batches: tuple[tuple[str, Any], ...],
        epoch_records: list[dict[str, Any]],
        patience_count: int,
    ) -> dict[str, Any]:
        month_records = [
            dict(month)
            for epoch in epoch_records
            for month in epoch["month_records"]
        ]
        return {
            "status": "TRAIN_COMPLETE",
            "schema_version": FORMAL_TRAINING_SCHEMA,
            "stop_reason": "EARLY_STOP_PATIENCE",
            "dataset_hash": corpus.dataset_hash,
            "model_vintage_hash": model_vintage_hash,
            "training_anchor_hash": anchor_hash,
            "initial_context_hash": initial_state.context_hash,
            "trained_context_hash": best_state.context_hash,
            "best_context_hash": best_state.context_hash,
            "epochs_completed": len(epoch_records),
            "patience_count": patience_count,
            "early_stopping_patience": 3,
            "completed_months": len(month_records),
            "total_months_per_epoch": len(batches),
            "accepted_epoch_steps": sum(
                item["validation_verdict"] == "ACCEPTED"
                for item in epoch_records
            ),
            "accepted_month_steps": sum(
                item["acceptance_verdict"] == "ACCEPTED"
                for item in month_records
            ),
            "month_records": json.loads(_canonical_json(month_records)),
            "month_records_hash": _hash_json(month_records),
            "epoch_records": json.loads(_canonical_json(epoch_records)),
            "epoch_records_hash": _hash_json(epoch_records),
        }

    def _persist_progress(
        self,
        cfg: ProjectConfig,
        *,
        state: ContextNetworkState,
        best_state: ContextNetworkState,
        anchor_hash: str,
        model_vintage_hash: str,
        epoch_index: int,
        next_month_index: int,
        patience_count: int,
        month_records: list[dict[str, Any]],
        epoch_records: list[dict[str, Any]],
        status: str,
        pending_detail: Mapping[str, Any],
    ) -> None:
        payload = {
            "schema_version": FORMAL_TRAINING_SCHEMA,
            "config_hash": cfg.config_hash,
            "dataset_hash": state.dataset_hash,
            "model_vintage_hash": model_vintage_hash,
            "training_anchor_hash": anchor_hash,
            "status": status,
            "current_context_hash": state.context_hash,
            "best_context_hash": best_state.context_hash,
            "epoch_index": int(epoch_index),
            "next_month_index": int(next_month_index),
            "patience_count": int(patience_count),
            "month_records": month_records,
            "epoch_records": epoch_records,
            "pending_detail": dict(pending_detail),
        }
        payload["progress_hash"] = _hash_json(payload)
        _atomic_json(
            self.writer.root
            / cfg.config_hash
            / state.dataset_hash
            / "training_progress.json",
            payload,
        )
