"""首 Fold train-only 正式向量、通用 2×8 Prompt 与 4×8 β 投影生成。"""

from __future__ import annotations

import json
from collections.abc import Mapping
from dataclasses import dataclass
from hashlib import sha256
from pathlib import Path
from typing import Any

import pandas as pd

from quant_core.data.adapter.cache_writer import CacheWriter
from quant_core.runtime import resolve_cache_dir

from .config import ConfigBound, ProjectConfig
from .corpus_pipeline import STAGING_CACHE_NAME
from .dataset_registry import DATASET_CACHE_NAME
from .formal_embedding import EmbeddingBatchJob, FormalEmbeddingStore
from .initializer import (
    ContextNetworkState,
    PromptInitializer,
    PrototypeRecord,
)
from .loss import target_atoms

FORMAL_INITIALIZATION_SCHEMA = "formal_context_initialization.v1.5"
FORMAL_INITIALIZATION_CACHE_NAME = "market_research_training_v1_6_initialization"


class FormalInitializationError(RuntimeError):
    """train-only 数据、FeaturePack 或正式向量绑定失败。"""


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


@dataclass(frozen=True)
class TrainingInitializationSource:
    dataset_hash: str
    topic_registry_version: str
    train_rows: pd.DataFrame
    split_manifest: Mapping[str, Any]


@dataclass(frozen=True)
class FormalInitializationResult:
    state: ContextNetworkState
    manifest: Mapping[str, Any]
    layer_1_records: tuple[PrototypeRecord, ...]
    layer_2_records: tuple[PrototypeRecord, ...]


def _parse_feature_pack(value: Any, *, document_id: str) -> Mapping[str, Any]:
    try:
        parsed = json.loads(str(value))
    except json.JSONDecodeError as exc:
        raise FormalInitializationError(f"train FeaturePack 非法: {document_id}") from exc
    if not isinstance(parsed, Mapping):
        raise FormalInitializationError(f"train FeaturePack 顶层非对象: {document_id}")
    return parsed


class FormalInitializationBuilder(ConfigBound):
    """只读 train split；historical-test/2022 计数必须严格为零。"""

    def __init__(
        self,
        cfg: ProjectConfig,
        *,
        staging_root: str | Path | None = None,
        dataset_registry_root: str | Path | None = None,
        output_root: str | Path | None = None,
    ) -> None:
        super().__init__(cfg)
        self.staging_root = (
            Path(staging_root)
            if staging_root is not None
            else resolve_cache_dir("panyue", "agent", STAGING_CACHE_NAME) / "runs" / cfg.corpus_config_hash
        )
        self.dataset_registry_root = (
            Path(dataset_registry_root)
            if dataset_registry_root is not None
            else resolve_cache_dir("panyue", "agent", DATASET_CACHE_NAME) / cfg.corpus_config_hash
        )
        self.writer = CacheWriter(
            "panyue",
            "agent",
            FORMAL_INITIALIZATION_CACHE_NAME,
            root=output_root,
        )

    def load_source(self, cfg: ProjectConfig) -> TrainingInitializationSource:
        self.require_config(cfg)
        documents_path = self.staging_root / "documents.parquet"
        registry_path = self.dataset_registry_root / "document_registry.parquet"
        split_path = self.dataset_registry_root / "split_manifest.json"
        if not documents_path.is_file() or not registry_path.is_file() or not split_path.is_file():
            raise FormalInitializationError("首 Fold staging/registry/split manifest 不完整")
        documents = pd.read_parquet(documents_path).reset_index(drop=True)
        registry = pd.read_parquet(registry_path).reset_index(drop=True)
        split_manifest = json.loads(split_path.read_text(encoding="utf-8"))
        dataset_hash = str(split_manifest.get("dataset_hash") or "")
        if len(dataset_hash) != 64:
            raise FormalInitializationError("split manifest dataset_hash 非法")
        required_docs = {
            "document_id",
            "title",
            "summary_text",
            "feature_pack_json",
            "primary_topic_code",
            "secondary_topic_code",
            "topic_registry_version",
            "publish_ts",
        }
        required_registry = {
            "document_id",
            "split",
            "target_eligible",
            "quality_status",
        }
        if not required_docs.issubset(documents) or not required_registry.issubset(registry):
            raise FormalInitializationError("首 Fold初始化输入缺字段")
        selected_registry = registry.loc[
            registry["split"].eq("train") & registry["target_eligible"].astype(bool),
            ["document_id", "quality_status"],
        ].copy()
        rows = selected_registry.merge(
            documents.loc[:, sorted(required_docs)],
            on="document_id",
            how="inner",
            validate="one_to_one",
        ).sort_values(["publish_ts", "document_id"], kind="stable")
        expected_train = int(split_manifest.get("counts", {}).get("train", -1))
        if expected_train < 0:
            expected_train = int((registry["split"] == "train").sum())
        if len(rows) != expected_train:
            raise FormalInitializationError(f"train-only 初始化数量漂移: expected={expected_train}, actual={len(rows)}")
        for field in (
            "document_id",
            "title",
            "summary_text",
            "feature_pack_json",
            "primary_topic_code",
            "topic_registry_version",
        ):
            rows[field] = rows[field].fillna("").astype(str).str.strip()
            if rows[field].eq("").any():
                raise FormalInitializationError(f"train-only 初始化字段为空: {field}")
        rows["secondary_topic_code"] = rows["secondary_topic_code"].fillna("").astype(str).str.strip()
        versions = tuple(sorted(set(rows["topic_registry_version"])))
        if len(versions) != 1 or len(versions[0]) != 64:
            raise FormalInitializationError("train-only TopicRegistry version 不唯一")
        if set(registry.loc[registry.document_id.isin(rows.document_id), "split"]) != {"train"}:
            raise FormalInitializationError("初始化混入非 train split")
        return TrainingInitializationSource(
            dataset_hash=dataset_hash,
            topic_registry_version=versions[0],
            train_rows=rows.reset_index(drop=True),
            split_manifest=split_manifest,
        )

    def embedding_texts(
        self,
        cfg: ProjectConfig,
        *,
        source: TrainingInitializationSource,
    ) -> tuple[str, ...]:
        self.require_config(cfg)
        texts: list[str] = []
        for row in source.train_rows.itertuples(index=False):
            texts.append(
                _canonical_json(
                    {
                        "title": str(row.title),
                        "summary": str(row.summary_text),
                    }
                )
            )
            pack = _parse_feature_pack(
                row.feature_pack_json,
                document_id=str(row.document_id),
            )
            texts.extend(atom.text for atom in target_atoms(pack))
        return tuple(texts)

    def prepare_embedding_job(
        self,
        cfg: ProjectConfig,
        *,
        source: TrainingInitializationSource,
        store: FormalEmbeddingStore,
    ) -> EmbeddingBatchJob:
        self.require_config(cfg)
        if store.dataset_hash != source.dataset_hash:
            raise FormalInitializationError("embedding store dataset_hash 不一致")
        return store.create_job(
            cfg,
            job_label="first_fold_train_only_initialization",
            texts=self.embedding_texts(cfg, source=source),
        )

    def initialize(
        self,
        cfg: ProjectConfig,
        *,
        source: TrainingInitializationSource,
        store: FormalEmbeddingStore,
        candidate_index: int = 0,
        candidate_lineage: Mapping[str, Any] | None = None,
    ) -> FormalInitializationResult:
        self.require_config(cfg)
        layer_1: list[PrototypeRecord] = []
        layer_2: list[PrototypeRecord] = []
        for row in source.train_rows.itertuples(index=False):
            pack = _parse_feature_pack(
                row.feature_pack_json,
                document_id=str(row.document_id),
            )
            representation = _canonical_json({"title": str(row.title), "summary": str(row.summary_text)})
            combined = store.encode(cfg, [representation])[0]
            layer_1.append(
                PrototypeRecord(
                    document_id=str(row.document_id),
                    representation_text=representation,
                    vector=tuple(map(float, combined)),
                    topic_code=str(row.primary_topic_code),
                    atom_type="target_report_representation",
                    quality_score=(1.0 if str(row.quality_status) == "usable" else 0.0),
                )
            )
            atoms = target_atoms(pack)
            vectors = store.encode(cfg, [atom.text for atom in atoms])
            for position, (atom, vector) in enumerate(zip(atoms, vectors, strict=True)):
                layer_2.append(
                    PrototypeRecord(
                        document_id=(f"{row.document_id}#target_atom:{position:04d}:{atom.atom_type}"),
                        representation_text=atom.text,
                        vector=tuple(map(float, vector)),
                        topic_code=str(row.primary_topic_code),
                        atom_type=atom.atom_type,
                        quality_score=(1.0 if str(row.quality_status) == "usable" else 0.0),
                    )
                )
        state = PromptInitializer(cfg).initialize(
            cfg,
            dataset_hash=source.dataset_hash,
            topic_registry_version=source.topic_registry_version,
            embedding_model=str(cfg.get("models.embedding.model")),
            layer_1_records=layer_1,
            layer_2_records=layer_2,
            fixture_mode=False,
            candidate_index=candidate_index,
            candidate_lineage=candidate_lineage,
        )
        manifest_core = {
            "schema_version": FORMAL_INITIALIZATION_SCHEMA,
            "config_hash": cfg.config_hash,
            "corpus_config_hash": cfg.corpus_config_hash,
            "dataset_hash": source.dataset_hash,
            "topic_registry_version": source.topic_registry_version,
            "split": "train",
            "train_document_count": len(layer_1),
            "train_quality_counts": {
                str(key): int(value)
                for key, value in source.train_rows["quality_status"].value_counts(dropna=False).sort_index().items()
            },
            "target_atom_count": len(layer_2),
            "historical_test_document_count": 0,
            "sealed_validation_document_count": 0,
            "layer_1_representation": "frozen_embedding(canonical_title_summary)",
            "layer_2_representation": "validated_target_feature_pack_atoms",
            "universal_operator_basis": {
                "version": state.initialization_manifest["operator_basis_version"],
                "operator_ids": state.initialization_manifest["operator_ids"],
                "workspace_role_discovery_from_data": False,
            },
            "beta_projection": state.initialization_manifest["beta_projection"],
            "beta_projection_manifest_hash": state.initialization_manifest[
                "beta_projection_manifest_hash"
            ],
            "specialization_candidate_index": candidate_index,
            "specialization_candidate_lineage": dict(candidate_lineage or {}),
            "prompt_template_version": state.initialization_manifest["prompt_template_version"],
            "embedding_model_id": store.model_id,
            "context_hash": state.context_hash,
            "initialization_hash": state.initialization_manifest["initialization_hash"],
            "prompt_hashes": state.initialization_manifest["prompt_hashes"],
            "specialization_status": "REQUIRED_PENDING",
        }
        manifest = {
            **manifest_core,
            "manifest_hash": _hash_json(manifest_core),
        }
        output = self.writer.root / cfg.config_hash / source.dataset_hash
        _atomic_json(output / "formal_initialization.json", manifest)
        _atomic_json(
            output / "contexts" / state.context_hash / "formal_initialization.json",
            manifest,
        )
        return FormalInitializationResult(
            state=state,
            manifest=manifest,
            layer_1_records=tuple(layer_1),
            layer_2_records=tuple(layer_2),
        )
