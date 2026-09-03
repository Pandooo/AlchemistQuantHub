"""DocumentRegistry、保守去重与 train/Q2-early-stop/H2-test/2022 切分。"""

from __future__ import annotations

import json
import unicodedata
from collections.abc import Mapping
from dataclasses import dataclass
from hashlib import sha256
from pathlib import Path
from typing import Any

import pandas as pd

from quant_core.data.adapter.cache_writer import CacheWriter
from quant_core.runtime import resolve_cache_dir

from .config import ConfigBound, ProjectConfig

DOCUMENT_REGISTRY_SCHEMA = "document_registry.v1.6"
SPLIT_MANIFEST_SCHEMA = "report_event_split.v1.6"
DATASET_CACHE_NAME = "market_research_training_v1_6_dataset_registry"


class DatasetRegistryError(RuntimeError):
    """DocumentRegistry 或 split 违反冻结时间/去重合同。"""


@dataclass(frozen=True)
class DatasetRegistryArtifacts:
    document_registry: pd.DataFrame
    split_manifest: Mapping[str, Any]
    registry_version: str
    dataset_hash: str


def _canonical_json(value: Any) -> str:
    return json.dumps(
        value,
        ensure_ascii=False,
        sort_keys=True,
        separators=(",", ":"),
    )


def _hash_text(value: str) -> str:
    return sha256(value.encode("utf-8")).hexdigest()


def _text(value: Any) -> str:
    if value is None:
        return ""
    try:
        if bool(pd.isna(value)):
            return ""
    except (TypeError, ValueError):
        pass
    return str(value)


def _shanghai_wall_time_naive(value: Any) -> pd.Timestamp:
    timestamp = pd.Timestamp(value)
    if timestamp.tzinfo is not None:
        timestamp = timestamp.tz_convert("Asia/Shanghai").tz_localize(None)
    return timestamp


def _exact_basis(row: pd.Series) -> str:
    clean = _text(row.get("clean_body"))
    if clean:
        return clean
    content_hash = _text(row.get("source_content_hash"))
    if content_hash:
        return f"__SOURCE_CONTENT_HASH__{content_hash}"
    return f"__EMPTY_DOCUMENT__{_text(row.get('document_id'))}"


def _near_normalize(value: str) -> str:
    """无阈值的保守 near 归一：NFKC/casefold/去空白与标点，保留数字。"""

    normalized = unicodedata.normalize("NFKC", value).casefold()
    return "".join(
        char
        for char in normalized
        if not char.isspace() and not unicodedata.category(char).startswith("P")
    )


def _cluster_ids(documents: pd.DataFrame) -> tuple[pd.Series, pd.Series]:
    exact_basis = documents.apply(_exact_basis, axis=1)
    exact = exact_basis.map(lambda value: f"exact:{_hash_text(value)}")
    near_raw = exact_basis.map(_near_normalize)
    near_digest = near_raw.map(lambda value: f"near:{_hash_text(value)}")
    sizes = near_digest.value_counts()
    near = near_digest.where(near_digest.map(sizes).gt(1), None)
    return exact, near


def _canonical_exact_documents(registry: pd.DataFrame) -> pd.Series:
    ordered = registry.sort_values(
        ["publish_ts", "document_id"],
        kind="stable",
    )
    canonical_ids = (
        ordered.groupby("exact_cluster_id", sort=False)["document_id"].first()
    )
    return registry["exact_cluster_id"].map(canonical_ids).eq(registry["document_id"])


class DatasetRegistryBuilder(ConfigBound):
    """从冻结 Terra documents 构建审计 registry 与时间切分。"""

    def __init__(
        self,
        cfg: ProjectConfig,
        *,
        root: str | Path | None = None,
    ) -> None:
        super().__init__(cfg)
        run_root = (
            Path(root)
            if root is not None
            else resolve_cache_dir(
                "panyue",
                "agent",
                DATASET_CACHE_NAME,
            )
            / cfg.corpus_config_hash
        )
        self.writer = CacheWriter(
            "panyue",
            "agent",
            DATASET_CACHE_NAME,
            root=run_root,
        )

    def build(
        self,
        cfg: ProjectConfig,
        documents: pd.DataFrame,
        *,
        staging_manifest: Mapping[str, Any],
    ) -> DatasetRegistryArtifacts:
        self.require_config(cfg)
        required = {
            "document_id",
            "source_document_type",
            "source_root_id",
            "title",
            "uploader",
            "publish_ts",
            "source_content_hash",
            "primary_topic_code",
            "secondary_topic_code",
            "quality_status",
            "clean_body",
            "summary_text",
            "reference_text",
            "config_hash",
            "corpus_config_hash",
            "topic_registry_version",
        }
        missing = required - set(documents.columns)
        if missing:
            raise DatasetRegistryError(
                f"Terra documents 缺 DocumentRegistry 字段: {sorted(missing)}"
            )
        # 封版 staging 同时保留 document_id 索引与同名审计列。registry 的事实
        # 身份只认列值，先丢弃外部索引，避免 sort/merge 出现 label-level 歧义。
        frame = documents.copy().reset_index(drop=True)
        frame["document_id"] = frame["document_id"].map(_text)
        if frame["document_id"].eq("").any() or frame["document_id"].duplicated().any():
            raise DatasetRegistryError("document_id 为空或重复")
        if not frame["corpus_config_hash"].map(_text).eq(
            cfg.corpus_config_hash
        ).all():
            raise DatasetRegistryError("documents 含跨语料配置记录")
        frame["publish_ts"] = frame["publish_ts"].map(
            _shanghai_wall_time_naive
        )
        if frame["publish_ts"].isna().any():
            raise DatasetRegistryError("documents 含非法 publish_ts")
        frame = frame.sort_values(["publish_ts", "document_id"], kind="stable")

        exact, near = _cluster_ids(frame)
        registry = pd.DataFrame(
            {
                "schema_version": DOCUMENT_REGISTRY_SCHEMA,
                "document_id": frame["document_id"],
                "document_type": frame["source_document_type"].map(_text),
                "source_v_id": frame["source_root_id"].map(_text),
                "source": "mac",
                "author": frame["uploader"].map(_text).replace("", None),
                "original_title": frame["title"].map(_text).replace("", None),
                "title_source": "mac_canonical_text_graph",
                "publish_ts": frame["publish_ts"],
                "content_hash": frame["source_content_hash"].map(_text),
                "primary_topic_code": frame["primary_topic_code"].map(_text),
                "secondary_topic_code": (
                    frame["secondary_topic_code"].map(_text).replace("", None)
                ),
                "exact_cluster_id": exact,
                "near_cluster_id": near,
                "quality_status": frame["quality_status"].map(_text),
                "has_target_feature_pack": (
                    frame["summary_text"].map(_text).ne("")
                    & frame["reference_text"].map(_text).ne("")
                ),
            },
            index=frame.index,
        )
        registry["is_exact_canonical"] = _canonical_exact_documents(registry)
        registry["target_eligible"] = (
            registry["quality_status"].isin(["usable", "suspect"])
            & registry["has_target_feature_pack"]
            & registry["is_exact_canonical"]
        )
        registry["split"] = "excluded"
        registry["split_reason"] = "not_target_eligible"

        start = pd.Timestamp(cfg.get("data.split.development_start"))
        train_end = pd.Timestamp(cfg.get("data.split.training_end"))
        early_stop_start = pd.Timestamp(
            cfg.get("data.split.early_stop_validation_start")
        )
        early_stop_end = pd.Timestamp(
            cfg.get("data.split.early_stop_validation_end")
        )
        test_start = pd.Timestamp(
            cfg.get("data.split.historical_test_start")
        )
        end = pd.Timestamp(cfg.get("data.split.development_end"))
        sealed_year = int(cfg.get("data.split.sealed_validation_year"))
        if not (
            start
            <= train_end
            < early_stop_start
            <= early_stop_end
            < test_start
            <= end
        ):
            raise DatasetRegistryError("fixed-calendar split 边界顺序非法")
        eligible = registry.loc[registry["target_eligible"]].copy()
        development = eligible.loc[
            eligible["publish_ts"].between(start, end, inclusive="both")
        ].copy()
        train = development.loc[
            development["publish_ts"].between(
                start,
                train_end,
                inclusive="both",
            )
        ].copy()
        early_stop = development.loc[
            development["publish_ts"].between(
                early_stop_start,
                early_stop_end,
                inclusive="both",
            )
        ].copy()
        historical_test = development.loc[
            development["publish_ts"].between(
                test_start,
                end,
                inclusive="both",
            )
        ].copy()
        if train.empty or early_stop.empty or historical_test.empty:
            raise DatasetRegistryError(
                "fixed-calendar split 的 train/early-stop/historical-test 均必须非空"
            )

        train_near = set(train["near_cluster_id"].dropna().map(_text))
        early_stop_cross = early_stop["near_cluster_id"].map(_text).isin(
            train_near
        )
        train_ids = train["document_id"]
        early_stop_ids = early_stop.loc[
            ~early_stop_cross,
            "document_id",
        ]
        excluded_early_stop_ids = early_stop.loc[
            early_stop_cross,
            "document_id",
        ]
        prior_near = train_near | set(
            early_stop.loc[
                ~early_stop_cross,
                "near_cluster_id",
            ].dropna().map(_text)
        )
        test_cross = historical_test["near_cluster_id"].map(_text).isin(
            prior_near
        )
        test_ids = historical_test.loc[
            ~test_cross,
            "document_id",
        ]
        excluded_test_ids = historical_test.loc[
            test_cross,
            "document_id",
        ]
        registry.loc[
            registry["document_id"].isin(train_ids),
            ["split", "split_reason"],
        ] = ["train", "fixed_calendar_through_2021_q1"]
        registry.loc[
            registry["document_id"].isin(early_stop_ids),
            ["split", "split_reason"],
        ] = ["early_stop_validation", "fixed_calendar_2021_q2"]
        registry.loc[
            registry["document_id"].isin(excluded_early_stop_ids),
            ["split", "split_reason"],
        ] = ["excluded", "near_duplicate_of_training"]
        registry.loc[
            registry["document_id"].isin(test_ids),
            ["split", "split_reason"],
        ] = ["historical_test", "fixed_calendar_2021_h2"]
        registry.loc[
            registry["document_id"].isin(excluded_test_ids),
            ["split", "split_reason"],
        ] = ["excluded", "near_duplicate_of_training"]

        sealed = eligible.loc[eligible["publish_ts"].dt.year.eq(sealed_year)].copy()
        development_near = set(development["near_cluster_id"].dropna().map(_text))
        sealed_cross = sealed["near_cluster_id"].map(_text).isin(development_near)
        sealed_ids = sealed.loc[~sealed_cross, "document_id"]
        excluded_sealed_ids = sealed.loc[sealed_cross, "document_id"]
        registry.loc[
            registry["document_id"].isin(sealed_ids),
            ["split", "split_reason"],
        ] = ["sealed_validation", "sealed_year"]
        registry.loc[
            registry["document_id"].isin(excluded_sealed_ids),
            ["split", "split_reason"],
        ] = ["excluded", "near_duplicate_of_development"]

        registry = registry.set_index("document_id", drop=False).sort_index()
        version_payload = [
            {
                key: (
                    value.isoformat()
                    if isinstance(value, pd.Timestamp)
                    else value
                )
                for key, value in row.items()
            }
            for row in registry.to_dict(orient="records")
        ]
        registry_version = _hash_text(_canonical_json(version_payload))
        split_manifest = {
            "schema_version": SPLIT_MANIFEST_SCHEMA,
            "config_hash": cfg.config_hash,
            "corpus_config_hash": cfg.corpus_config_hash,
            "source_matrix_hash": staging_manifest.get("source_matrix_hash"),
            "topic_registry_version": staging_manifest.get(
                "topic_registry_version"
            ),
            "document_registry_version": registry_version,
            "development_start": start.isoformat(),
            "training_end": train_end.isoformat(),
            "early_stop_validation_start": early_stop_start.isoformat(),
            "early_stop_validation_end": early_stop_end.isoformat(),
            "historical_test_start": test_start.isoformat(),
            "development_end": end.isoformat(),
            "train_count": int((registry["split"] == "train").sum()),
            "early_stop_validation_count": int(
                (registry["split"] == "early_stop_validation").sum()
            ),
            "historical_test_count": int(
                (registry["split"] == "historical_test").sum()
            ),
            "sealed_validation_count": int(
                (registry["split"] == "sealed_validation").sum()
            ),
            "excluded_count": int((registry["split"] == "excluded").sum()),
            "counts": {
                split: int((registry["split"] == split).sum())
                for split in (
                    "train",
                    "early_stop_validation",
                    "historical_test",
                    "sealed_validation",
                    "excluded",
                )
            },
            "realized_train_fraction": (
                int((registry["split"] == "train").sum())
                / int(
                    registry["split"].isin(
                        ["train", "early_stop_validation", "historical_test"]
                    ).sum()
                )
                if len(development)
                else None
            ),
            "same_timestamp_group_split_count": 0,
            "near_duplicate_cross_split_count": 0,
        }
        dataset_hash = _hash_text(
            _canonical_json(
                {
                    "corpus_config_hash": cfg.corpus_config_hash,
                    "registry_version": registry_version,
                    "split_manifest": {
                        key: value
                        for key, value in split_manifest.items()
                        if key != "config_hash"
                    },
                }
            )
        )
        return DatasetRegistryArtifacts(
            document_registry=registry,
            split_manifest=split_manifest,
            registry_version=registry_version,
            dataset_hash=dataset_hash,
        )

    def persist(
        self,
        cfg: ProjectConfig,
        artifacts: DatasetRegistryArtifacts,
    ) -> Path:
        self.require_config(cfg)
        self.writer.write_indicator(
            "document_registry",
            artifacts.document_registry,
        )
        split_frame = artifacts.document_registry.loc[
            :,
            ["document_id", "split", "split_reason"],
        ]
        self.writer.write_indicator("document_split", split_frame)
        manifest_path = self.writer.root / "split_manifest.json"
        tmp = manifest_path.with_suffix(".json.tmp")
        tmp.write_text(
            _canonical_json(
                {
                    **artifacts.split_manifest,
                    "dataset_hash": artifacts.dataset_hash,
                }
            ),
            encoding="utf-8",
        )
        tmp.replace(manifest_path)
        self.writer.finalize(
            lineage={
                "data_sources": [
                    "mac_cn_doc_research_pit_title",
                    "mac_cn_doc_research_pit_body",
                    "mac_cn_doc_research_pit_summary",
                    "mac_cn_doc_research_pit_reference",
                ]
            },
            version="v1.6.0",
            code_hash=_hash_text(Path(__file__).read_text(encoding="utf-8")),
            extra={
                "config_hash": cfg.config_hash,
                "document_registry_version": artifacts.registry_version,
                "dataset_hash": artifacts.dataset_hash,
            },
        )
        return self.writer.root
