"""首 Fold 的 train/historical-test/2022 样本视图与统一 ContextBundle 入口。"""

from __future__ import annotations

import json
from collections import OrderedDict
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import pandas as pd

from quant_core.runtime import resolve_cache_dir

from .config import ConfigBound, ProjectConfig
from .context_bundle import ContextBundle, ContextBundleBuilder
from .corpus_pipeline import STAGING_CACHE_NAME
from .dataset_registry import DATASET_CACHE_NAME


class FormalCorpusError(RuntimeError):
    """首 Fold 样本身份、split 或 target FeaturePack 非法。"""


@dataclass(frozen=True)
class FormalSample:
    document_id: str
    publish_ts: str
    primary_topic_code: str
    secondary_topic_code: str | None
    split: str
    feature_pack: Mapping[str, Any]


class FormalCorpus(ConfigBound):
    """目标只在评价阶段返回；Context 构建永远只暴露高层 Topic/as-of。"""

    def __init__(
        self,
        cfg: ProjectConfig,
        *,
        context_builder: ContextBundleBuilder | None = None,
        staging_root: str | Path | None = None,
        dataset_registry_root: str | Path | None = None,
    ) -> None:
        super().__init__(cfg)
        self.context_builder = context_builder or ContextBundleBuilder(cfg)
        self.staging_root = (
            Path(staging_root)
            if staging_root is not None
            else resolve_cache_dir("panyue", "agent", STAGING_CACHE_NAME)
            / "runs"
            / cfg.corpus_config_hash
        )
        self.dataset_registry_root = (
            Path(dataset_registry_root)
            if dataset_registry_root is not None
            else resolve_cache_dir("panyue", "agent", DATASET_CACHE_NAME)
            / cfg.corpus_config_hash
        )
        self._rows, self._registry, self.split_manifest = self._load(cfg)
        self.dataset_hash = str(self.split_manifest["dataset_hash"])

    def _load(
        self,
        cfg: ProjectConfig,
    ) -> tuple[pd.DataFrame, pd.DataFrame, Mapping[str, Any]]:
        self.require_config(cfg)
        documents_path = self.staging_root / "documents.parquet"
        registry_path = self.dataset_registry_root / "document_registry.parquet"
        split_path = self.dataset_registry_root / "split_manifest.json"
        if not all(path.is_file() for path in (documents_path, registry_path, split_path)):
            raise FormalCorpusError("formal corpus staging/registry/split 缺失")
        documents = pd.read_parquet(documents_path).reset_index(drop=True)
        registry = pd.read_parquet(registry_path).reset_index(drop=True)
        manifest = json.loads(split_path.read_text(encoding="utf-8"))
        required_docs = {
            "document_id",
            "publish_ts",
            "primary_topic_code",
            "secondary_topic_code",
            "feature_pack_json",
        }
        required_registry = {
            "document_id",
            "split",
            "target_eligible",
            "exact_cluster_id",
            "near_cluster_id",
        }
        if not required_docs.issubset(documents) or not required_registry.issubset(registry):
            raise FormalCorpusError("formal corpus 字段不完整")
        rows = registry.loc[
            registry["target_eligible"].astype(bool),
            sorted(required_registry),
        ].merge(
            documents.loc[:, sorted(required_docs)],
            on="document_id",
            how="inner",
            validate="one_to_one",
        )
        rows["publish_ts_parsed"] = pd.to_datetime(rows["publish_ts"])
        rows = rows.sort_values(
            ["publish_ts_parsed", "document_id"], kind="stable"
        ).reset_index(drop=True)
        actual = rows.groupby("split").size().to_dict()
        expected = {
            "train": 798,
            "early_stop_validation": 94,
            "historical_test": 150,
            "sealed_validation": 672,
        }
        if actual != expected:
            raise FormalCorpusError(
                f"formal target split 数量漂移: expected={expected}, actual={actual}"
            )
        if len(str(manifest.get("dataset_hash") or "")) != 64:
            raise FormalCorpusError("formal corpus dataset_hash 非法")
        return rows, registry, manifest

    def samples(self, cfg: ProjectConfig, *, split: str) -> tuple[FormalSample, ...]:
        self.require_config(cfg)
        if split not in {
            "train",
            "early_stop_validation",
            "historical_test",
            "sealed_validation",
        }:
            raise FormalCorpusError(f"未知 formal split: {split}")
        selected = self._rows.loc[self._rows["split"].eq(split)]
        result: list[FormalSample] = []
        for row in selected.itertuples(index=False):
            try:
                pack = json.loads(str(row.feature_pack_json))
            except json.JSONDecodeError as exc:
                raise FormalCorpusError(
                    f"FeaturePack JSON 非法: {row.document_id}"
                ) from exc
            if not isinstance(pack, Mapping):
                raise FormalCorpusError(
                    f"FeaturePack 顶层非对象: {row.document_id}"
                )
            result.append(
                FormalSample(
                    document_id=str(row.document_id),
                    publish_ts=str(row.publish_ts),
                    primary_topic_code=str(row.primary_topic_code),
                    secondary_topic_code=(
                        str(row.secondary_topic_code)
                        if pd.notna(row.secondary_topic_code)
                        and str(row.secondary_topic_code).strip()
                        else None
                    ),
                    split=split,
                    feature_pack=pack,
                )
            )
        return tuple(result)

    def monthly_batches(
        self,
        cfg: ProjectConfig,
        *,
        split: str,
    ) -> Mapping[str, tuple[FormalSample, ...]]:
        """按 Asia/Shanghai 语义的 publish_ts 自然月稳定分批。"""

        self.require_config(cfg)
        grouped: OrderedDict[str, list[FormalSample]] = OrderedDict()
        for sample in self.samples(cfg, split=split):
            month = pd.Timestamp(sample.publish_ts).strftime("%Y-%m")
            grouped.setdefault(month, []).append(sample)
        return OrderedDict(
            (month, tuple(values)) for month, values in grouped.items()
        )

    def replay_shortages(
        self,
        cfg: ProjectConfig,
        *,
        split: str = "train",
    ) -> Mapping[str, int]:
        """列出无法形成固定唯一 medoids 数量的月份；不自行妥协。"""

        required = int(cfg.get("training.acceptance_replay_samples"))
        return {
            month: len(samples)
            for month, samples in self.monthly_batches(
                cfg,
                split=split,
            ).items()
            if len(samples) < required
        }

    def build_bundle(
        self,
        cfg: ProjectConfig,
        *,
        sample: FormalSample,
    ) -> ContextBundle:
        self.require_config(cfg)
        return self.context_builder.build(
            cfg,
            target_document_id=sample.document_id,
            target_asof=sample.publish_ts,
            primary_topic_code=sample.primary_topic_code,
            secondary_topic_code=sample.secondary_topic_code,
            generic_task=(
                "基于目标时点前可见材料，分析证据、核心矛盾、因果链、"
                "条件边界与市场结论。"
            ),
            excluded_document_ids=self.excluded_document_ids(sample.document_id),
        )

    def excluded_document_ids(self, document_id: str) -> tuple[str, ...]:
        rows = self._registry.loc[
            self._registry["document_id"].astype(str).eq(document_id)
        ]
        if len(rows) != 1:
            raise FormalCorpusError(f"DocumentRegistry 未唯一命中: {document_id}")
        row = rows.iloc[0]
        mask = pd.Series(False, index=self._registry.index)
        for field in ("exact_cluster_id", "near_cluster_id"):
            value = row.get(field)
            if pd.notna(value) and str(value).strip():
                mask |= self._registry[field].astype(str).eq(str(value))
        values = set(self._registry.loc[mask, "document_id"].astype(str))
        values.add(document_id)
        return tuple(sorted(values))
