"""首 Fold 后半程：历史留出、年度封版、2022 推理、统计与强制对齐停止。"""

from __future__ import annotations

import json
import os
from collections.abc import Mapping, Sequence
from dataclasses import asdict, dataclass
from hashlib import sha256
from pathlib import Path
from typing import TYPE_CHECKING, Any

import numpy as np

from quant_core.data.adapter.cache_writer import CacheWriter
from quant_core.matrix import MatrixAdapter

from .canary import ModelVintageCanary
from .checkpoint import ContextCheckpointStore
from .config import ConfigBound, ProjectConfig
from .formal_acceptance import (
    FormalAcceptancePending,
    FormalAcceptanceRunner,
)
from .formal_batch import FormalBatchPending, FormalBatchResult, FormalBatchRunner
from .formal_corpus import FormalCorpus
from .formal_embedding import FormalEmbeddingStore

if TYPE_CHECKING:
    from .initializer import ContextNetworkState


FORMAL_FOLD_SCHEMA = "formal_first_fold.v1.6"
FORMAL_FOLD_CACHE_NAME = "market_research_training_v1_6_first_fold"


class FormalFoldError(RuntimeError):
    """首 Fold 阶段顺序、身份、封版不变式或统计产物失败。"""


@dataclass(frozen=True)
class FormalFoldResolution:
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
    return sha256(_canonical_json(value).encode("utf-8")).hexdigest()


def _hash_bytes(value: bytes) -> str:
    return sha256(value).hexdigest()


def _atomic_json(path: Path, value: Mapping[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix(path.suffix + ".tmp")
    temporary.write_text(
        json.dumps(value, ensure_ascii=False, sort_keys=True, indent=2) + "\n",
        encoding="utf-8",
    )
    os.replace(temporary, path)


def _atomic_text(path: Path, value: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix(path.suffix + ".tmp")
    temporary.write_text(value, encoding="utf-8")
    os.replace(temporary, path)


def _validated_json(path: Path, *, hash_field: str) -> dict[str, Any] | None:
    if not path.is_file():
        return None
    value = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(value, dict):
        raise FormalFoldError(f"阶段产物顶层不是对象: {path}")
    digest = value.pop(hash_field, None)
    if digest != _hash_json(value):
        raise FormalFoldError(f"阶段产物 {hash_field} 漂移: {path}")
    return {**value, hash_field: digest}


def _embedding_detail(
    pending: FormalAcceptancePending | FormalBatchPending,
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


def _tree_content_hash(path: Path) -> str:
    if path.is_file():
        return _hash_bytes(path.read_bytes())
    if not path.is_dir():
        raise FormalFoldError(f"matrix 物理路径不存在: {path}")
    records = [
        {
            "path": child.relative_to(path).as_posix(),
            "sha256": _hash_bytes(child.read_bytes()),
        }
        for child in sorted(value for value in path.rglob("*") if value.is_file())
    ]
    return _hash_json(records)


def _matrix_versions(cfg: ProjectConfig) -> dict[str, str]:
    adapter = MatrixAdapter()
    versions: dict[str, str] = {}
    for channel, name in cfg.get("data.matrices").items():
        data_path = adapter.matrix_path(str(name), warn_stale=False)
        metadata_path = Path(adapter.matrix_root) / f"{name}.md"
        if not metadata_path.is_file():
            raise FormalFoldError(f"matrix metadata 缺失: {metadata_path}")
        versions[str(channel)] = _hash_json(
            {
                "matrix_name": str(name),
                "data_tree_hash": _tree_content_hash(data_path),
                "metadata_hash": _hash_bytes(metadata_path.read_bytes()),
            }
        )
    return versions


def _tool_contract_hash(model_vintage: Mapping[str, Any]) -> str:
    values = {
        str(item.get("tool_contract_hash") or "")
        for item in model_vintage.get("results", [])
    }
    if len(values) != 1 or len(next(iter(values), "")) != 64:
        raise FormalFoldError("model vintage 未冻结唯一 Workspace tool contract")
    return next(iter(values))


def _numeric_summary(values: Sequence[float]) -> dict[str, float | int]:
    array = np.asarray(tuple(values), dtype=np.float64)
    if array.ndim != 1 or not len(array) or not np.isfinite(array).all():
        raise FormalFoldError("统计输入必须为非空有限一维数值")
    return {
        "count": int(len(array)),
        "mean": float(array.mean()),
        "std": float(array.std(ddof=0)),
        "min": float(array.min()),
        "p10": float(np.quantile(array, 0.10)),
        "p25": float(np.quantile(array, 0.25)),
        "p50": float(np.quantile(array, 0.50)),
        "p75": float(np.quantile(array, 0.75)),
        "p90": float(np.quantile(array, 0.90)),
        "max": float(array.max()),
    }


class FormalFirstFoldCoordinator(ConfigBound):
    """所有下游阶段都递归验证上游；封版年绝不返回可训练状态变更。"""

    def __init__(
        self,
        cfg: ProjectConfig,
        *,
        formal_initializer: Any | None = None,
        formal_trainer: Any | None = None,
        canary: ModelVintageCanary | Any | None = None,
        corpus: FormalCorpus | Any | None = None,
        acceptance_runner: FormalAcceptanceRunner | Any | None = None,
        batch_runner: FormalBatchRunner | Any | None = None,
        checkpoint_store: ContextCheckpointStore | Any | None = None,
        matrix_version_resolver: Any | None = None,
        output_root: str | Path | None = None,
        align_report_path: str | Path | None = None,
    ) -> None:
        super().__init__(cfg)
        self.formal_initializer = formal_initializer
        self.formal_trainer = formal_trainer
        self.canary = canary or ModelVintageCanary(cfg)
        self.corpus = corpus
        self.acceptance_runner = acceptance_runner
        self.batch_runner = batch_runner
        self.checkpoint_store = checkpoint_store or ContextCheckpointStore(cfg)
        self.matrix_version_resolver = matrix_version_resolver or _matrix_versions
        self.writer = CacheWriter(
            "panyue",
            "agent",
            FORMAL_FOLD_CACHE_NAME,
            root=output_root,
        )
        self.align_report_path = Path(align_report_path) if align_report_path else (
            Path(__file__).resolve().parents[1] / "ALIGN_REPORT.md"
        )

    def run_stage(self, cfg: ProjectConfig, *, stage: str) -> Mapping[str, Any]:
        self.require_config(cfg)
        methods = {
            "historical_test": self.resolve_historical_test,
            "seal": self.resolve_seal,
            "sealed_inference": self.resolve_sealed_inference,
            "evaluate": self.resolve_evaluate,
            "align": self.resolve_align,
        }
        if stage not in methods:
            raise FormalFoldError(f"未知首 Fold 下游阶段: {stage}")
        return methods[stage](cfg).detail

    def resolve_historical_test(self, cfg: ProjectConfig) -> FormalFoldResolution:
        self.require_config(cfg)
        trainer, initializer = self._upstream(cfg)
        trained = trainer.resolve(cfg)
        if trained.state is None:
            return FormalFoldResolution(state=None, detail=trained.detail)
        initialized = initializer.resolve(cfg)
        if initialized.state is None:
            return FormalFoldResolution(state=None, detail=initialized.detail)
        corpus, acceptance, _ = self._components(cfg, state=trained.state)
        model_vintage = self.canary.load_manifest(cfg)
        model_vintage_hash = str(model_vintage.get("model_vintage_hash") or "")
        samples = corpus.samples(cfg, split="historical_test")
        compared = acceptance.compare_states_or_prepare_embedding(
            cfg,
            baseline_state=initialized.state,
            candidate_state=trained.state,
            samples=samples,
            batch_id="annual_2021_h2",
            candidate_id="trained_2021_h1",
            model_vintage_hash=model_vintage_hash,
        )
        if isinstance(compared, FormalAcceptancePending):
            return FormalFoldResolution(
                state=None,
                detail=_embedding_detail(
                    compared,
                    phase=f"historical_test/{compared.phase}",
                ),
            )
        verdict = str(compared.acceptance.verdict)
        status = {
            "ACCEPTED": "HISTORICAL_TEST_ACCEPTED",
            "REJECTED": "HISTORICAL_TEST_REJECTED",
            "INCONCLUSIVE": "HISTORICAL_TEST_INCONCLUSIVE",
        }.get(verdict)
        if status is None:
            raise FormalFoldError(f"未知 historical-test verdict: {verdict}")
        core = {
            "schema_version": FORMAL_FOLD_SCHEMA,
            "stage": "historical_test",
            "status": status,
            "config_hash": cfg.config_hash,
            "dataset_hash": trained.state.dataset_hash,
            "model_vintage_hash": model_vintage_hash,
            "baseline_context_hash": initialized.state.context_hash,
            "trained_context_hash": trained.state.context_hash,
            "sample_count": compared.sample_count,
            "repeats": compared.repeats,
            "comparison_hash": compared.comparison_hash,
            "acceptance": asdict(compared.acceptance),
            "hard_gates": dict(compared.hard_gates),
            "baseline_tool_audit_ledger_hash": (
                compared.baseline_tool_audit_ledger_hash
            ),
            "candidate_tool_audit_ledger_hash": (
                compared.candidate_tool_audit_ledger_hash
            ),
            "training": dict(trained.detail),
        }
        core["artifact_hash"] = _hash_json(core)
        _atomic_json(self._root(cfg, trained.state.dataset_hash) / "historical_test.json", core)
        return FormalFoldResolution(
            state=compared.candidate_state if verdict == "ACCEPTED" else None,
            detail=core,
        )

    def resolve_seal(self, cfg: ProjectConfig) -> FormalFoldResolution:
        self.require_config(cfg)
        existing = self._existing_seal(cfg)
        if existing is not None:
            return existing
        historical = self.resolve_historical_test(cfg)
        if historical.state is None:
            return historical
        state = historical.state
        model_vintage = self.canary.load_manifest(cfg)
        model_vintage_hash = str(model_vintage.get("model_vintage_hash") or "")
        training = dict(historical.detail.get("training") or {})
        month_records = list(training.get("month_records") or [])
        accepted_steps = int(training.get("accepted_month_steps") or 0)
        serving_year = int(cfg.get("data.split.sealed_validation_year"))
        checkpoint_path, checkpoint_hash = self.checkpoint_store.save_checkpoint(
            cfg,
            state=state,
            matrix_versions=self.matrix_version_resolver(cfg),
            model_vintage=model_vintage,
            loss_and_evaluator={
                "historical_test_comparison_hash": historical.detail["comparison_hash"],
                "historical_test_acceptance": historical.detail["acceptance"],
                "historical_test_hard_gates": historical.detail["hard_gates"],
            },
            optimizer_audit=month_records,
            optimizer_step=accepted_steps,
            train_asof=str(cfg.get("data.split.training_end")),
            label_cutoff=str(cfg.get("data.split.development_end")),
            serving_start=f"{serving_year}-01-01 00:00:00",
            serving_end=f"{serving_year}-12-31 23:59:59",
            checkpoint_role=str(cfg.get("checkpoint.annual_role")),
            serving_year=serving_year,
            parent_checkpoint_id=None,
            parent_checkpoint_hash=None,
            tool_contract_hash=_tool_contract_hash(model_vintage),
            tool_audit_ledger_hash=_hash_json(
                {
                    "training_months": [
                        item.get("tool_audit_ledger_hash") for item in month_records
                    ],
                    "historical_test": historical.detail[
                        "candidate_tool_audit_ledger_hash"
                    ],
                }
            ),
        )
        core = {
            "schema_version": FORMAL_FOLD_SCHEMA,
            "stage": "seal",
            "status": "ANNUAL_CHECKPOINT_ACCEPTED",
            "config_hash": cfg.config_hash,
            "dataset_hash": state.dataset_hash,
            "model_vintage_hash": model_vintage_hash,
            "serving_year": serving_year,
            "checkpoint_id": checkpoint_path.name,
            "checkpoint_hash": checkpoint_hash,
            "checkpoint_path": str(checkpoint_path),
            "context_hash": state.context_hash,
            "historical_test_artifact_hash": historical.detail["artifact_hash"],
        }
        core["artifact_hash"] = _hash_json(core)
        _atomic_json(self._root(cfg, state.dataset_hash) / "seal.json", core)
        return FormalFoldResolution(state=state, detail=core)

    def resolve_sealed_inference(self, cfg: ProjectConfig) -> FormalFoldResolution:
        self.require_config(cfg)
        sealed = self.resolve_seal(cfg)
        if sealed.state is None:
            return sealed
        state = sealed.state
        root = self._root(cfg, state.dataset_hash)
        existing = _validated_json(root / "sealed_inference.json", hash_field="artifact_hash")
        if existing is not None:
            self._validate_identity(cfg, existing, state=state, stage="sealed_inference")
            return FormalFoldResolution(state=state, detail=existing)

        corpus, _, batch_runner = self._components(cfg, state=state)
        model_vintage = self.canary.load_manifest(cfg)
        model_vintage_hash = str(model_vintage.get("model_vintage_hash") or "")
        rows: list[dict[str, Any]] = []
        month_records: list[dict[str, Any]] = []
        for batch_id, samples in corpus.monthly_batches(
            cfg,
            split="sealed_validation",
        ).items():
            batch = batch_runner.run_or_prepare_embedding(
                cfg,
                state=state,
                samples=samples,
                stage="sealed_inference",
                batch_id=batch_id,
                model_vintage_hash=model_vintage_hash,
                allow_backward=False,
            )
            if isinstance(batch, FormalBatchPending):
                return FormalFoldResolution(
                    state=None,
                    detail={
                        **_embedding_detail(
                            batch,
                            phase=f"sealed_inference/{batch_id}/{batch.phase}",
                        ),
                        "completed_months": len(month_records),
                    },
                )
            self._validate_sealed_batch(state, batch)
            for evaluation in batch.evaluations:
                rows.append(
                    {
                        "document_id": evaluation.sample.document_id,
                        "publish_ts": evaluation.sample.publish_ts,
                        "month": batch_id,
                        "primary_topic_code": evaluation.sample.primary_topic_code,
                        "secondary_topic_code": evaluation.sample.secondary_topic_code,
                        "trace_hash": evaluation.trace.trace_hash,
                        "plan_hash": evaluation.plan.plan_hash,
                        "evaluation_hash": evaluation.evaluation_hash,
                        "loss": {
                            key: float(getattr(evaluation.loss, key))
                            for key in (
                                "fit",
                                "residual",
                                "orth",
                                "total",
                                "precision",
                                "recall",
                                "f1_symmetric",
                            )
                        },
                        "business_score": evaluation.business_score.to_dict(),
                    }
                )
            month_records.append(
                {
                    "batch_id": batch_id,
                    "sample_count": len(batch.evaluations),
                    "batch_hash": batch.batch_hash,
                    "tool_audit_ledger_hash": batch.tool_audit_ledger_hash,
                    "context_hash": state.context_hash,
                }
            )
        expected = len(corpus.samples(cfg, split="sealed_validation"))
        if len(rows) != expected or len({row["document_id"] for row in rows}) != expected:
            raise FormalFoldError("2022 sealed inference 未逐篇唯一覆盖全部目标")
        core = {
            "schema_version": FORMAL_FOLD_SCHEMA,
            "stage": "sealed_inference",
            "status": "SEALED_INFERENCE_COMPLETE",
            "config_hash": cfg.config_hash,
            "dataset_hash": state.dataset_hash,
            "model_vintage_hash": model_vintage_hash,
            "checkpoint_id": sealed.detail["checkpoint_id"],
            "checkpoint_hash": sealed.detail["checkpoint_hash"],
            "context_hash": state.context_hash,
            "serving_year": int(cfg.get("data.split.sealed_validation_year")),
            "sample_count": len(rows),
            "month_records": month_records,
            "rows": rows,
            "rows_hash": _hash_json(rows),
            "context_update_count": 0,
            "gradient_count": 0,
        }
        core["artifact_hash"] = _hash_json(core)
        _atomic_json(root / "sealed_inference.json", core)
        return FormalFoldResolution(state=state, detail=core)

    def resolve_evaluate(self, cfg: ProjectConfig) -> FormalFoldResolution:
        self.require_config(cfg)
        inference = self.resolve_sealed_inference(cfg)
        if inference.state is None:
            return inference
        state = inference.state
        root = self._root(cfg, state.dataset_hash)
        existing = _validated_json(root / "sealed_statistics.json", hash_field="artifact_hash")
        if existing is not None:
            self._validate_identity(cfg, existing, state=state, stage="evaluate")
            return FormalFoldResolution(state=state, detail=existing)
        rows = list(inference.detail["rows"])
        metric_paths = {
            "loss.fit": lambda row: row["loss"]["fit"],
            "loss.residual": lambda row: row["loss"]["residual"],
            "loss.orth": lambda row: row["loss"]["orth"],
            "loss.total": lambda row: row["loss"]["total"],
            "loss.precision": lambda row: row["loss"]["precision"],
            "loss.recall": lambda row: row["loss"]["recall"],
            "loss.f1_symmetric": lambda row: row["loss"]["f1_symmetric"],
            "business.data_coverage": lambda row: row["business_score"]["data_coverage"],
            "business.logic_reconstruction": lambda row: row["business_score"]["logic_reconstruction"],
            "business.core_conflict": lambda row: row["business_score"]["core_conflict"],
            "business.total": lambda row: row["business_score"]["total"],
        }
        overall = {
            name: _numeric_summary([float(accessor(row)) for row in rows])
            for name, accessor in metric_paths.items()
        }
        by_month = self._group_statistics(rows, key="month", metric_paths=metric_paths)
        by_topic = self._group_statistics(
            rows,
            key="primary_topic_code",
            metric_paths=metric_paths,
        )
        core = {
            "schema_version": FORMAL_FOLD_SCHEMA,
            "stage": "evaluate",
            "status": "SEALED_EVALUATION_COMPLETE",
            "config_hash": cfg.config_hash,
            "dataset_hash": state.dataset_hash,
            "model_vintage_hash": inference.detail["model_vintage_hash"],
            "checkpoint_id": inference.detail["checkpoint_id"],
            "checkpoint_hash": inference.detail["checkpoint_hash"],
            "context_hash": state.context_hash,
            "serving_year": inference.detail["serving_year"],
            "sample_count": len(rows),
            "overall": overall,
            "by_month": by_month,
            "by_primary_topic": by_topic,
            "source_rows_hash": inference.detail["rows_hash"],
            "context_update_count": inference.detail["context_update_count"],
            "gradient_count": inference.detail["gradient_count"],
        }
        core["statistics_hash"] = _hash_json(core)
        core["artifact_hash"] = _hash_json(core)
        _atomic_json(root / "sealed_statistics.json", core)
        return FormalFoldResolution(state=state, detail=core)

    def resolve_align(self, cfg: ProjectConfig) -> FormalFoldResolution:
        self.require_config(cfg)
        evaluated = self.resolve_evaluate(cfg)
        if evaluated.state is None:
            return evaluated
        state = evaluated.state
        root = self._root(cfg, state.dataset_hash)
        existing = _validated_json(root / "align.json", hash_field="artifact_hash")
        if existing is not None:
            self._validate_identity(cfg, existing, state=state, stage="align")
            if not self.align_report_path.is_file() or _hash_bytes(
                self.align_report_path.read_bytes()
            ) != existing.get("align_report_sha256"):
                raise FormalFoldError("align manifest 与 ALIGN_REPORT.md 漂移")
            return FormalFoldResolution(state=state, detail=existing)
        report = self._render_align_report(cfg, evaluated.detail)
        _atomic_text(self.align_report_path, report)
        core = {
            "schema_version": FORMAL_FOLD_SCHEMA,
            "stage": "align",
            "status": str(cfg.get("runtime.formal_stop_after.status")),
            "config_hash": cfg.config_hash,
            "dataset_hash": state.dataset_hash,
            "model_vintage_hash": evaluated.detail["model_vintage_hash"],
            "checkpoint_id": evaluated.detail["checkpoint_id"],
            "checkpoint_hash": evaluated.detail["checkpoint_hash"],
            "context_hash": state.context_hash,
            "serving_year": evaluated.detail["serving_year"],
            "sample_count": evaluated.detail["sample_count"],
            "statistics_hash": evaluated.detail["statistics_hash"],
            "align_report_path": str(self.align_report_path),
            "align_report_sha256": _hash_bytes(self.align_report_path.read_bytes()),
            "next_fold_started": False,
        }
        core["artifact_hash"] = _hash_json(core)
        _atomic_json(root / "align.json", core)
        return FormalFoldResolution(state=state, detail=core)

    def _upstream(self, cfg: ProjectConfig) -> tuple[Any, Any]:
        initializer = self.formal_initializer
        if initializer is None:
            from .runner import FormalInitializationCoordinator

            initializer = FormalInitializationCoordinator(cfg)
        trainer = self.formal_trainer
        if trainer is None:
            from .formal_training import FormalTrainingCoordinator

            trainer = FormalTrainingCoordinator(
                cfg,
                formal_initializer=initializer,
                canary=self.canary,
            )
        return trainer, initializer

    def _components(
        self,
        cfg: ProjectConfig,
        *,
        state: ContextNetworkState,
    ) -> tuple[Any, Any, Any]:
        corpus = self.corpus or FormalCorpus(cfg)
        if self.acceptance_runner is not None and self.batch_runner is not None:
            return corpus, self.acceptance_runner, self.batch_runner
        from .context_network import ContextNetwork
        from .formal_trace import FormalTraceRunner

        store = FormalEmbeddingStore(cfg, dataset_hash=state.dataset_hash)
        network = ContextNetwork(cfg, embedder=store)
        trace_runner = FormalTraceRunner(
            cfg,
            network=network,
            corpus=corpus,
        )
        acceptance = self.acceptance_runner or FormalAcceptanceRunner(
            cfg,
            network=network,
            corpus=corpus,
            embedding_store=store,
            trace_runner=trace_runner,
        )
        batch = self.batch_runner or FormalBatchRunner(
            cfg,
            network=network,
            corpus=corpus,
            embedding_store=store,
            trace_runner=trace_runner,
        )
        return corpus, acceptance, batch

    def _existing_seal(self, cfg: ProjectConfig) -> FormalFoldResolution | None:
        candidates = sorted(self.writer.root.glob(f"{cfg.config_hash}/*/seal.json"))
        if not candidates:
            return None
        if len(candidates) != 1:
            raise FormalFoldError("同一 config 出现多个首 Fold seal manifest")
        value = _validated_json(candidates[0], hash_field="artifact_hash")
        if value is None:
            return None
        if value.get("config_hash") != cfg.config_hash:
            raise FormalFoldError("seal config_hash 漂移")
        state, manifest = self.checkpoint_store.load_checkpoint(
            cfg,
            str(value["checkpoint_id"]),
        )
        if (
            manifest.get("checkpoint_hash") != value.get("checkpoint_hash")
            or state.context_hash != value.get("context_hash")
            or int(value.get("serving_year") or -1)
            != int(cfg.get("data.split.sealed_validation_year"))
        ):
            raise FormalFoldError("seal 与 annual checkpoint 身份漂移")
        return FormalFoldResolution(state=state, detail=value)

    @staticmethod
    def _validate_sealed_batch(
        state: ContextNetworkState,
        batch: FormalBatchResult,
    ) -> None:
        if batch.state.context_hash != state.context_hash:
            raise FormalFoldError("封版批次修改了 Prompt context_hash")
        if any(evaluation.gradients for evaluation in batch.evaluations):
            raise FormalFoldError("封版批次产生了 backward gradient")

    @staticmethod
    def _validate_identity(
        cfg: ProjectConfig,
        value: Mapping[str, Any],
        *,
        state: ContextNetworkState,
        stage: str,
    ) -> None:
        if (
            value.get("stage") != stage
            or value.get("config_hash") != cfg.config_hash
            or value.get("dataset_hash") != state.dataset_hash
            or value.get("context_hash") != state.context_hash
        ):
            raise FormalFoldError(f"{stage} resume 身份漂移")

    @staticmethod
    def _group_statistics(
        rows: Sequence[Mapping[str, Any]],
        *,
        key: str,
        metric_paths: Mapping[str, Any],
    ) -> dict[str, Any]:
        groups: dict[str, list[Mapping[str, Any]]] = {}
        for row in rows:
            groups.setdefault(str(row[key]), []).append(row)
        return {
            group: {
                name: _numeric_summary(
                    [float(accessor(row)) for row in group_rows]
                )
                for name, accessor in metric_paths.items()
            }
            for group, group_rows in sorted(groups.items())
        }

    @staticmethod
    def _render_align_report(
        cfg: ProjectConfig,
        statistics: Mapping[str, Any],
    ) -> str:
        overall = statistics["overall"]
        return (
            f"# ALIGN REPORT — agent_market_research_training v{cfg.get('project.spec_version')}\n\n"
            f"> **状态**: `{cfg.get('runtime.formal_stop_after.status')}`\n>\n"
            "> **协议事实源**: [[SPEC|SPEC v1.6 多epoch随机上下文网络]]\n\n"
            "## 1 2022 封版结论\n\n"
            f"- annual checkpoint: `{statistics['checkpoint_id']}`\n"
            f"- checkpoint hash: `{statistics['checkpoint_hash']}`\n"
            f"- Context hash: `{statistics['context_hash']}`\n"
            f"- sealed samples: `{statistics['sample_count']}`\n"
            f"- statistics hash: `{statistics['statistics_hash']}`\n"
            "- 2022 Context 更新数: `0`\n"
            "- 2022 backward gradient 数: `0`\n\n"
            "## 2 总体统计\n\n"
            "| 指标 | 均值 | P50 | P90 |\n|---|---:|---:|---:|\n"
            f"| 总损失 | {overall['loss.total']['mean']:.6f} | {overall['loss.total']['p50']:.6f} | {overall['loss.total']['p90']:.6f} |\n"
            f"| 数据覆盖 | {overall['business.data_coverage']['mean']:.6f} | {overall['business.data_coverage']['p50']:.6f} | {overall['business.data_coverage']['p90']:.6f} |\n"
            f"| 逻辑还原 | {overall['business.logic_reconstruction']['mean']:.6f} | {overall['business.logic_reconstruction']['p50']:.6f} | {overall['business.logic_reconstruction']['p90']:.6f} |\n"
            f"| 核心矛盾 | {overall['business.core_conflict']['mean']:.6f} | {overall['business.core_conflict']['p50']:.6f} | {overall['business.core_conflict']['p90']:.6f} |\n"
            f"| 业务总分 | {overall['business.total']['mean']:.6f} | {overall['business.total']['p50']:.6f} | {overall['business.total']['p90']:.6f} |\n\n"
            "## 3 强制停止\n\n"
            "首个 serving year 的未见资料推理、统计和对齐已经完成。当前不会启动 "
            "2023 Fold、模型消融或 Harness/RL 调整；下一步必须由研究员与 Agent "
            "共同审阅 2022 结果后另行决定。\n"
        )

    def _root(self, cfg: ProjectConfig, dataset_hash: str) -> Path:
        return self.writer.root / cfg.config_hash / dataset_hash
