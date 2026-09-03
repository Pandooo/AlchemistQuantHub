"""只用 train split 的 embedding 业务选型器。"""

from __future__ import annotations

import gc
import gzip
import io
import json
import lzma
from collections.abc import Callable, Mapping, Sequence
from dataclasses import asdict, dataclass
from hashlib import sha256
from pathlib import Path
from time import perf_counter
from typing import Any

import numpy as np
import pandas as pd

from quant_core.data.adapter.cache_writer import CacheWriter
from quant_core.runtime import resolve_cache_dir

from .config import ConfigBound, ProjectConfig
from .embedding import (
    EmbeddingModelSpec,
    SentenceTransformerEmbedder,
)

SELECTION_SCHEMA = "embedding_selection.v1"
SELECTION_BUNDLE_SCHEMA = "embedding_selection_bundle.v1"
CLOUD_RESULT_SCHEMA = "embedding_cloud_result.v1"
SELECTION_CACHE_NAME = "market_research_training_v1_2_embedding_selection"


class EmbeddingSelectionError(RuntimeError):
    """选型样本、候选、指标或稳定性门非法。"""


@dataclass(frozen=True)
class EmbeddingSelectionRecord:
    document_id: str
    topic_code: str
    title: str
    summary: str


@dataclass(frozen=True)
class CandidateScore:
    model: str
    revision: str
    model_id: str
    stable: bool
    max_abs_repeat_delta: float
    same_document_mrr: float
    same_document_recall_at_1: float
    topic_macro_purity_at_5: float
    maximin_quality: float
    mean_encode_seconds: float
    runtime_manifest: Mapping[str, Any]


def _canonical_json(value: Any) -> str:
    return json.dumps(
        value,
        ensure_ascii=False,
        sort_keys=True,
        separators=(",", ":"),
    )


def _hash_json(value: Any) -> str:
    return sha256(_canonical_json(value).encode("utf-8")).hexdigest()


def selection_protocol_hash(cfg: ProjectConfig) -> str:
    """冻结候选、输入、指标、执行环境与确定性设置，排除最终 winner 字段。"""

    return _hash_json(cfg.to_dict()["models"]["embedding"]["selection"])


def build_selection_bundle(
    cfg: ProjectConfig,
    *,
    records: Sequence[EmbeddingSelectionRecord],
    dataset_hash: str,
) -> dict[str, Any]:
    """生成只含 train title/summary 的可传输封版输入。"""

    if len(dataset_hash) != 64:
        raise EmbeddingSelectionError("dataset_hash 必须为 SHA256")
    payload = [asdict(record) for record in records]
    record_hash = _hash_json(payload)
    identity = {
        "schema_version": SELECTION_BUNDLE_SCHEMA,
        "config_hash": cfg.config_hash,
        "corpus_config_hash": cfg.corpus_config_hash,
        "dataset_hash": dataset_hash,
        "record_hash": record_hash,
        "selection_protocol_hash": selection_protocol_hash(cfg),
        "train_record_count": len(records),
        "test_or_sealed_document_count": 0,
    }
    return {
        **identity,
        "bundle_hash": _hash_json(identity),
        "records": payload,
    }


def write_selection_bundle(
    cfg: ProjectConfig,
    *,
    bundle: Mapping[str, Any],
    path: str | Path,
) -> Path:
    """原子写出 gzip/xz bundle，便于跨机 SHA256 校验。"""

    if bundle.get("config_hash") != cfg.config_hash:
        raise EmbeddingSelectionError("bundle config_hash 与当前 config 不一致")
    target = Path(path)
    target.parent.mkdir(parents=True, exist_ok=True)
    raw = (_canonical_json(bundle) + "\n").encode("utf-8")
    if target.suffix == ".xz":
        encoded = lzma.compress(raw, preset=9 | lzma.PRESET_EXTREME)
    elif target.suffix == ".gz":
        buffer = io.BytesIO()
        with gzip.GzipFile(fileobj=buffer, mode="wb", mtime=0) as stream:
            stream.write(raw)
        encoded = buffer.getvalue()
    else:
        raise EmbeddingSelectionError("bundle 后缀只允许 .json.gz 或 .json.xz")
    tmp = target.with_suffix(target.suffix + ".tmp")
    tmp.write_bytes(encoded)
    tmp.replace(target)
    return target


def read_selection_bundle(
    cfg: ProjectConfig,
    *,
    path: str | Path,
) -> tuple[dict[str, Any], tuple[EmbeddingSelectionRecord, ...]]:
    """读取并逐项校验跨机 bundle；任何身份漂移均 fail closed。"""

    source = Path(path)
    if source.suffix == ".xz":
        raw = lzma.decompress(source.read_bytes()).decode("utf-8")
        bundle = json.loads(raw)
    elif source.suffix == ".gz":
        with gzip.open(source, "rt", encoding="utf-8") as stream:
            bundle = json.load(stream)
    else:
        raise EmbeddingSelectionError("bundle 后缀只允许 .json.gz 或 .json.xz")
    expected = {
        "schema_version": SELECTION_BUNDLE_SCHEMA,
        "config_hash": cfg.config_hash,
        "corpus_config_hash": cfg.corpus_config_hash,
        "selection_protocol_hash": selection_protocol_hash(cfg),
        "test_or_sealed_document_count": 0,
    }
    for field, value in expected.items():
        if bundle.get(field) != value:
            raise EmbeddingSelectionError(
                f"bundle {field} 不一致: {bundle.get(field)!r} != {value!r}"
            )
    raw_records = bundle.get("records")
    if not isinstance(raw_records, list):
        raise EmbeddingSelectionError("bundle records 必须为 list")
    if _hash_json(raw_records) != bundle.get("record_hash"):
        raise EmbeddingSelectionError("bundle record_hash 校验失败")
    records = tuple(
        EmbeddingSelectionRecord(
            document_id=str(item["document_id"]),
            topic_code=str(item["topic_code"]),
            title=str(item["title"]),
            summary=str(item["summary"]),
        )
        for item in raw_records
    )
    if len(records) != int(bundle.get("train_record_count", -1)):
        raise EmbeddingSelectionError("bundle train_record_count 不一致")
    identity = {
        key: bundle[key]
        for key in (
            "schema_version",
            "config_hash",
            "corpus_config_hash",
            "dataset_hash",
            "record_hash",
            "selection_protocol_hash",
            "train_record_count",
            "test_or_sealed_document_count",
        )
    }
    if _hash_json(identity) != bundle.get("bundle_hash"):
        raise EmbeddingSelectionError("bundle_hash 校验失败")
    return bundle, records


def build_train_selection_records(
    cfg: ProjectConfig,
    documents: pd.DataFrame,
    document_registry: pd.DataFrame,
) -> tuple[EmbeddingSelectionRecord, ...]:
    """只接受 DocumentRegistry 明确标记为 train 的可用标题/摘要。"""

    del cfg
    required_documents = {
        "document_id",
        "title",
        "summary_text",
        "primary_topic_code",
    }
    required_registry = {"document_id", "split", "target_eligible"}
    missing_documents = required_documents - set(documents.columns)
    missing_registry = required_registry - set(document_registry.columns)
    if missing_documents or missing_registry:
        raise EmbeddingSelectionError(
            "embedding selection 输入缺字段: "
            f"documents={sorted(missing_documents)}; "
            f"registry={sorted(missing_registry)}"
        )
    docs = documents.copy().reset_index(drop=True)
    docs["document_id"] = docs["document_id"].astype(str)
    registry = document_registry.copy().reset_index(drop=True)
    registry["document_id"] = registry["document_id"].astype(str)
    selected = registry.loc[
        registry["split"].eq("train")
        & registry["target_eligible"].astype(bool),
        ["document_id"],
    ].merge(
        docs.loc[
            :,
            [
                "document_id",
                "title",
                "summary_text",
                "primary_topic_code",
            ],
        ],
        on="document_id",
        how="inner",
        validate="one_to_one",
    )
    for field in ("title", "summary_text", "primary_topic_code"):
        selected[field] = selected[field].fillna("").astype(str).str.strip()
    selected = selected.loc[
        selected["title"].ne("")
        & selected["summary_text"].ne("")
        & selected["primary_topic_code"].ne("")
    ].sort_values("document_id", kind="stable")
    records = tuple(
        EmbeddingSelectionRecord(
            document_id=str(row.document_id),
            topic_code=str(row.primary_topic_code),
            title=str(row.title),
            summary=str(row.summary_text),
        )
        for row in selected.itertuples(index=False)
    )
    topic_counts: dict[str, int] = {}
    for record in records:
        topic_counts[record.topic_code] = (
            topic_counts.get(record.topic_code, 0) + 1
        )
    if len(records) < 2 or len(
        [count for count in topic_counts.values() if count >= 2]
    ) < 2:
        raise EmbeddingSelectionError(
            "train-only embedding 选型至少需要两个各含两篇文档的 Topic"
        )
    return records


class EmbeddingSelector(ConfigBound):
    """无加权网格搜索：稳定性硬门后按业务最弱项 maximin 选胜者。"""

    def __init__(
        self,
        cfg: ProjectConfig,
        *,
        embedder_factory: Callable[
            [ProjectConfig, EmbeddingModelSpec],
            SentenceTransformerEmbedder,
        ]
        | None = None,
        output_root: str | Path | None = None,
    ) -> None:
        super().__init__(cfg)
        self.embedder_factory = embedder_factory or (
            lambda active_cfg, spec: SentenceTransformerEmbedder(
                active_cfg,
                spec=spec,
            )
        )
        self.output_root = Path(output_root) if output_root else None

    def run(
        self,
        cfg: ProjectConfig,
        *,
        records: Sequence[EmbeddingSelectionRecord],
        dataset_hash: str,
    ) -> dict[str, Any]:
        self.require_config(cfg)
        if len(dataset_hash) != 64:
            raise EmbeddingSelectionError("dataset_hash 必须为 SHA256")
        settings = cfg.to_dict()["models"]["embedding"]["selection"]
        if settings["split"] != "train" or settings[
            "test_or_sealed_data_allowed"
        ]:
            raise EmbeddingSelectionError("embedding 选型必须严格 train-only")
        candidates = tuple(settings["candidates"])
        if len(candidates) < 2:
            raise EmbeddingSelectionError("embedding 选型至少需要两个候选")
        scores_list: list[CandidateScore] = []
        for candidate in candidates:
            scores_list.append(
                self.score_candidate(
                    cfg,
                    records=records,
                    candidate=candidate,
                    device=str(cfg.get("models.embedding.device")),
                )
            )
            gc.collect()
        return self.finalize(
            cfg,
            records=records,
            dataset_hash=dataset_hash,
            scores=tuple(scores_list),
            execution_manifest={
                "backend": "local_sequential_fallback",
                "candidate_processes": 1,
            },
        )

    def finalize(
        self,
        cfg: ProjectConfig,
        *,
        records: Sequence[EmbeddingSelectionRecord],
        dataset_hash: str,
        scores: Sequence[CandidateScore],
        execution_manifest: Mapping[str, Any],
    ) -> dict[str, Any]:
        """校验外部候选结果并用唯一规则冻结 winner。"""

        self.require_config(cfg)
        if len(dataset_hash) != 64:
            raise EmbeddingSelectionError("dataset_hash 必须为 SHA256")
        settings = cfg.to_dict()["models"]["embedding"]["selection"]
        candidates = tuple(settings["candidates"])
        expected = [
            (str(item["model"]), str(item["revision"]))
            for item in candidates
        ]
        actual = [(score.model, score.revision) for score in scores]
        if sorted(actual) != sorted(expected) or len(set(actual)) != len(actual):
            raise EmbeddingSelectionError(
                f"candidate scores 身份不完整: expected={expected}, actual={actual}"
            )
        score_by_identity = {
            (score.model, score.revision): score for score in scores
        }
        ordered_scores = tuple(score_by_identity[item] for item in expected)
        record_payload = [asdict(record) for record in records]
        record_hash = _hash_json(record_payload)
        stable_scores = [score for score in ordered_scores if score.stable]
        if not stable_scores:
            raise EmbeddingSelectionError("全部 embedding 候选未通过重复稳定性门")
        winner = sorted(
            stable_scores,
            key=lambda score: (
                -score.maximin_quality,
                -score.same_document_mrr,
                -score.topic_macro_purity_at_5,
                -score.same_document_recall_at_1,
                score.mean_encode_seconds,
                score.model,
                score.revision,
            ),
        )[0]
        identity = {
            "schema_version": SELECTION_SCHEMA,
            "dataset_hash": dataset_hash,
            "record_hash": record_hash,
            "selection_protocol_hash": selection_protocol_hash(cfg),
            "protocol": settings,
        }
        selection_hash = _hash_json(identity)
        manifest = {
            **identity,
            "config_hash": cfg.config_hash,
            "corpus_config_hash": cfg.corpus_config_hash,
            "train_record_count": len(records),
            "topic_counts": _topic_counts(records),
            "candidate_scores": [
                asdict(score) for score in ordered_scores
            ],
            "winner": {
                "model": winner.model,
                "revision": winner.revision,
                "model_id": winner.model_id,
            },
            "selection_hash": selection_hash,
            "test_or_sealed_document_count": 0,
            "execution_manifest": dict(execution_manifest),
        }
        writer = self._writer(selection_hash)
        path = writer.root / "embedding_selection.json"
        tmp = path.with_suffix(".json.tmp")
        tmp.write_text(
            json.dumps(
                manifest,
                ensure_ascii=False,
                sort_keys=True,
                indent=2,
            )
            + "\n",
            encoding="utf-8",
        )
        tmp.replace(path)
        writer.finalize(
            lineage={"data_sources": ["train_document_registry"]},
            version="v1.2.0",
            code_hash=_hash_json(
                {
                    "module": Path(__file__).read_text(encoding="utf-8"),
                }
            ),
            extra={
                "config_hash": cfg.config_hash,
                "corpus_config_hash": cfg.corpus_config_hash,
                "dataset_hash": dataset_hash,
                "selection_hash": selection_hash,
                "winner": winner.model_id,
            },
        )
        return manifest

    def score_candidate(
        self,
        cfg: ProjectConfig,
        *,
        records: Sequence[EmbeddingSelectionRecord],
        candidate: Mapping[str, Any],
        device: str,
    ) -> CandidateScore:
        self.require_config(cfg)
        spec = EmbeddingModelSpec.from_config(
            cfg,
            model=str(candidate["model"]),
            revision=str(candidate["revision"]),
            device=device,
        )
        embedder = self.embedder_factory(cfg, spec)
        try:
            texts = [
                *(record.title for record in records),
                *(record.summary for record in records),
            ]
            repeat_count = int(
                cfg.get(
                    "models.embedding.selection.deterministic_repeat_count"
                )
            )
            vectors: list[np.ndarray] = []
            durations: list[float] = []
            for _ in range(repeat_count):
                started = perf_counter()
                vectors.append(
                    np.asarray(embedder.encode(cfg, texts), dtype=np.float32)
                )
                durations.append(perf_counter() - started)
            deltas = [
                float(np.max(np.abs(vectors[0] - other)))
                for other in vectors[1:]
            ]
            max_delta = max(deltas, default=0.0)
            stable = max_delta <= float(
                cfg.get("models.embedding.selection.max_abs_repeat_delta")
            )
            n_records = len(records)
            query_vectors = vectors[0][:n_records]
            document_vectors = vectors[0][n_records:]
            document_ids = np.asarray(
                [record.document_id for record in records],
                dtype=object,
            )
            topics = np.asarray(
                [record.topic_code for record in records],
                dtype=object,
            )
            mrr, recall_at_1 = _same_document_metrics(
                query_vectors,
                document_vectors,
                document_ids,
            )
            topic_purity = _topic_macro_purity_at_k(
                document_vectors,
                document_ids,
                topics,
                k=5,
            )
            runtime_manifest = dict(embedder.runtime_manifest)
            return CandidateScore(
                model=spec.model,
                revision=spec.revision,
                model_id=spec.model_id,
                stable=stable,
                max_abs_repeat_delta=max_delta,
                same_document_mrr=mrr,
                same_document_recall_at_1=recall_at_1,
                topic_macro_purity_at_5=topic_purity,
                maximin_quality=min(mrr, topic_purity),
                mean_encode_seconds=float(np.mean(durations)),
                runtime_manifest=runtime_manifest,
            )
        finally:
            close = getattr(embedder, "close", None)
            if callable(close):
                close(cfg)
            del embedder
            gc.collect()

    def _writer(self, selection_hash: str) -> CacheWriter:
        root = self.output_root or (
            resolve_cache_dir(
                "panyue",
                "agent",
                SELECTION_CACHE_NAME,
            )
            / "runs"
            / selection_hash
        )
        return CacheWriter(
            "panyue",
            "agent",
            SELECTION_CACHE_NAME,
            root=root,
        )


def _same_document_metrics(
    queries: np.ndarray,
    documents: np.ndarray,
    document_ids: np.ndarray,
) -> tuple[float, float]:
    scores = queries @ documents.T
    reciprocal_ranks: list[float] = []
    top_1 = 0
    for position in range(len(document_ids)):
        order = np.lexsort((document_ids, -scores[position]))
        rank = int(np.flatnonzero(order == position)[0]) + 1
        reciprocal_ranks.append(1.0 / rank)
        top_1 += int(rank == 1)
    return (
        float(np.mean(reciprocal_ranks)),
        float(top_1 / len(document_ids)),
    )


def _topic_macro_purity_at_k(
    vectors: np.ndarray,
    document_ids: np.ndarray,
    topics: np.ndarray,
    *,
    k: int,
) -> float:
    similarities = vectors @ vectors.T
    per_topic: dict[str, list[float]] = {}
    for position, topic in enumerate(topics):
        scores = similarities[position].copy()
        scores[position] = -np.inf
        order = np.lexsort((document_ids, -scores))
        neighbors = order[: min(k, len(order) - 1)]
        purity = float(np.mean(topics[neighbors] == topic))
        per_topic.setdefault(str(topic), []).append(purity)
    eligible = [
        float(np.mean(values))
        for values in per_topic.values()
        if len(values) >= 2
    ]
    if len(eligible) < 2:
        raise EmbeddingSelectionError("Topic purity 缺少两个有效 Topic")
    return float(np.mean(eligible))


def _topic_counts(
    records: Sequence[EmbeddingSelectionRecord],
) -> dict[str, int]:
    counts: dict[str, int] = {}
    for record in records:
        counts[record.topic_code] = counts.get(record.topic_code, 0) + 1
    return dict(sorted(counts.items()))
