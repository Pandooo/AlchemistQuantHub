"""构建 train-only dataset registry 并执行冻结 embedding 选型。"""

from __future__ import annotations

import argparse
import json
from collections.abc import Sequence
from hashlib import sha256
from pathlib import Path

import pandas as pd

from quant_core.runtime import resolve_cache_dir

from .config import load_project_config
from .corpus_pipeline import STAGING_CACHE_NAME
from .dataset_registry import (
    DATASET_CACHE_NAME,
    DatasetRegistryBuilder,
)
from .embedding_selection import (
    CLOUD_RESULT_SCHEMA,
    CandidateScore,
    EmbeddingSelector,
    build_selection_bundle,
    build_train_selection_records,
    selection_protocol_hash,
    write_selection_bundle,
)
from .resource_guard import ResourceGuard

PROJECT_ROOT = Path(__file__).resolve().parents[1]
DEFAULT_CONFIG = PROJECT_ROOT / "config.yaml"


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="只用 train split 比较并冻结 embedding 候选"
    )
    parser.add_argument("--config", type=Path, default=DEFAULT_CONFIG)
    parser.add_argument("--experiment", default=None)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument(
        "--prepare-bundle",
        type=Path,
        help="只生成 train-only gzip bundle，不运行候选",
    )
    mode.add_argument(
        "--import-cloud-result",
        type=Path,
        help="校验云端候选结果并在本地冻结 selection manifest",
    )
    mode.add_argument(
        "--local-sequential",
        action="store_true",
        help="显式启用本地 CPU 串行 fallback",
    )
    return parser


def _load_inputs(cfg):
    """重放封版 staging 与 DocumentRegistry，返回唯一 train-only 输入。"""

    staging_root = (
        resolve_cache_dir(
            "panyue",
            "agent",
            STAGING_CACHE_NAME,
        )
        / "runs"
        / cfg.corpus_config_hash
    )
    documents_path = staging_root / "documents.parquet"
    manifest_path = staging_root / "staging_manifest.json"
    if not documents_path.is_file() or not manifest_path.is_file():
        raise FileNotFoundError("Terra staging 尚未封版")
    documents = pd.read_parquet(documents_path)
    staging_manifest = json.loads(
        manifest_path.read_text(encoding="utf-8")
    )
    registry_root = (
        resolve_cache_dir(
            "panyue",
            "agent",
            DATASET_CACHE_NAME,
        )
        / cfg.corpus_config_hash
    )
    builder = DatasetRegistryBuilder(cfg, root=registry_root)
    artifacts = builder.build(
        cfg,
        documents,
        staging_manifest=staging_manifest,
    )
    builder.persist(cfg, artifacts)
    records = build_train_selection_records(
        cfg,
        documents,
        artifacts.document_registry,
    )
    return artifacts, records


def _load_cloud_result(cfg, path: Path, *, expected_bundle):
    payload = json.loads(path.read_text(encoding="utf-8"))
    unhashed = {
        key: value
        for key, value in payload.items()
        if key != "cloud_result_hash"
    }
    actual_hash = sha256(
        json.dumps(
            unhashed,
            ensure_ascii=False,
            sort_keys=True,
            separators=(",", ":"),
        ).encode("utf-8")
    ).hexdigest()
    if payload.get("cloud_result_hash") != actual_hash:
        raise ValueError("cloud result hash 校验失败")
    expected = {
        "schema_version": CLOUD_RESULT_SCHEMA,
        "config_hash": cfg.config_hash,
        "corpus_config_hash": cfg.corpus_config_hash,
        "dataset_hash": expected_bundle["dataset_hash"],
        "record_hash": expected_bundle["record_hash"],
        "bundle_hash": expected_bundle["bundle_hash"],
        "selection_protocol_hash": selection_protocol_hash(cfg),
        "test_or_sealed_document_count": 0,
    }
    for field, value in expected.items():
        if payload.get(field) != value:
            raise ValueError(
                f"cloud result {field} 不一致: "
                f"{payload.get(field)!r} != {value!r}"
            )
    raw_scores = payload.get("candidate_scores")
    if not isinstance(raw_scores, list):
        raise ValueError("cloud result candidate_scores 必须为 list")
    scores = tuple(CandidateScore(**item) for item in raw_scores)
    execution_manifest = payload.get("execution_manifest")
    if not isinstance(execution_manifest, dict):
        raise ValueError("cloud result execution_manifest 必须为 mapping")
    return scores, execution_manifest


def main(argv: Sequence[str] | None = None) -> int:
    args = _parser().parse_args(argv)
    cfg = load_project_config(args.config, experiment=args.experiment)
    candidate_peaks = [
        float(candidate["estimated_peak_rss_mb"])
        for candidate in cfg.get("models.embedding.selection.candidates")
    ]
    local_peak = max(candidate_peaks) if args.local_sequential else 512.0
    ResourceGuard(cfg).require_capacity(
        cfg,
        stage="embedding_selection",
        estimated_stage_peak_rss_mb=local_peak,
    )
    artifacts, records = _load_inputs(cfg)
    bundle = build_selection_bundle(
        cfg,
        records=records,
        dataset_hash=artifacts.dataset_hash,
    )
    if args.prepare_bundle is not None:
        path = write_selection_bundle(
            cfg,
            bundle=bundle,
            path=args.prepare_bundle,
        )
        output = {
            key: bundle[key]
            for key in (
                "schema_version",
                "config_hash",
                "corpus_config_hash",
                "dataset_hash",
                "record_hash",
                "selection_protocol_hash",
                "bundle_hash",
                "train_record_count",
                "test_or_sealed_document_count",
            )
        }
        output["path"] = str(path.resolve())
        print(json.dumps(output, ensure_ascii=False, sort_keys=True, indent=2))
        return 0
    selector = EmbeddingSelector(cfg)
    if args.import_cloud_result is not None:
        scores, execution_manifest = _load_cloud_result(
            cfg,
            args.import_cloud_result,
            expected_bundle=bundle,
        )
        manifest = selector.finalize(
            cfg,
            records=records,
            dataset_hash=artifacts.dataset_hash,
            scores=scores,
            execution_manifest=execution_manifest,
        )
    elif args.local_sequential:
        manifest = selector.run(
            cfg,
            records=records,
            dataset_hash=artifacts.dataset_hash,
        )
    else:
        raise RuntimeError(
            "v1.3.6 默认使用 aliyuncs GPU；请先 --prepare-bundle，"
            "云端完成后用 --import-cloud-result。只有显式 "
            "--local-sequential 才允许在配置的 CUDA 设备串行调试；"
            "CPU 仅限 fixture/selftest/parity，不生成正式向量。"
        )
    print(
        json.dumps(
            manifest,
            ensure_ascii=False,
            sort_keys=True,
            indent=2,
        )
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
