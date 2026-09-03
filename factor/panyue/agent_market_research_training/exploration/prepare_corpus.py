"""qodercli DeepSeek-V4-Flash 语料前处理入口：registry、清洗、八段抽取与封版。"""

from __future__ import annotations

import argparse
import hashlib
import json
from collections.abc import Sequence
from pathlib import Path

from .qoder_control_runtime import QoderControlJsonRuntime
from .config import ProjectConfig, load_project_config
from .corpus_pipeline import CorpusStagingStore, ResearchCorpusProcessor
from .resource_guard import ResourceGuard

PROJECT_ROOT = Path(__file__).resolve().parents[1]
DEFAULT_CONFIG = PROJECT_ROOT / "config.yaml"


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description=(
            "从统一 Word matrix 读取资料，以 qodercli DeepSeek-V4-Flash "
            "生成冻结 staging；不读取或修改 raw。"
        )
    )
    parser.add_argument("--config", type=Path, default=DEFAULT_CONFIG)
    parser.add_argument("--experiment", default=None)
    parser.add_argument(
        "--document-id",
        action="append",
        default=[],
        help="仅处理指定 document_id；可重复传入。",
    )
    parser.add_argument("--limit", type=int, default=None)
    parser.add_argument(
        "--registry-only",
        action="store_true",
        help="只构建/校验 TopicRegistry，不处理文档。",
    )
    parser.add_argument(
        "--no-resume",
        action="store_true",
        help="忽略已有完成记录并重新调用控制模型。",
    )
    parser.add_argument(
        "--migrate-from-staging-root",
        type=Path,
        default=None,
        help=(
            "从语义等价的旧 staging 确定性重放 span/FeaturePack 校验并迁移；"
            "不重新调用控制模型。"
        ),
    )
    parser.add_argument(
        "--text-integrity-disposition",
        type=Path,
        default=None,
        help=(
            "已批准的文本完整性处置工件路径；与 --migrate-from-staging-root "
            "联用，其 supplement 文档获得源修订豁免并留给全新控制模型处理。"
        ),
    )
    parser.add_argument(
        "--migrate-only",
        action="store_true",
        help="只执行确定性迁移与 registry 播种，不触发控制模型处理。",
    )
    parser.add_argument(
        "--finalize",
        action="store_true",
        help="要求全部源文档完成后封版 documents/topic_registry parquet。",
    )
    return parser


def _load_text_integrity_disposition(
    path: Path,
) -> tuple[list[str], dict[str, str]]:
    """加载处置工件并校验自封 hash，返回 supplement 豁免 id 与审计依据。"""

    raw = path.read_text(encoding="utf-8")
    doc = json.loads(raw)
    if doc.get("schema_version") != "text_integrity_disposition.v1":
        raise ValueError(f"处置工件 schema 不支持: {path}")
    if doc.get("status") != "approved":
        raise ValueError(f"处置工件未获批准: {path}")
    body = {key: value for key, value in doc.items() if key != "content_sha256"}
    content_sha256 = hashlib.sha256(
        json.dumps(
            body,
            ensure_ascii=False,
            sort_keys=True,
            separators=(",", ":"),
        ).encode("utf-8")
    ).hexdigest()
    if content_sha256 != str(doc.get("content_sha256") or ""):
        raise ValueError(f"处置工件自封 hash 不一致: {path}")
    supplement = doc.get("supplement")
    if not isinstance(supplement, list) or not supplement:
        raise ValueError(f"处置工件缺 supplement 列表: {path}")
    document_ids = [str(entry["document_id"]) for entry in supplement]
    if len(set(document_ids)) != len(document_ids):
        raise ValueError(f"处置工件 supplement document_id 重复: {path}")
    if len(document_ids) != int(doc["effects"]["supplement_count"]):
        raise ValueError(f"处置工件 supplement 数与 effects 不一致: {path}")
    basis = {
        "approval_id": str(doc.get("approval_id") or ""),
        "path": str(path),
        "content_sha256": content_sha256,
        "file_sha256": hashlib.sha256(raw.encode("utf-8")).hexdigest(),
    }
    return document_ids, basis


def run(cfg: ProjectConfig, args: argparse.Namespace) -> dict[str, object]:
    """以冻结 config 为第一参数运行可续跑前处理。"""

    if args.limit is not None and args.limit <= 0:
        raise ValueError("--limit 必须为正整数")
    if args.no_resume and args.migrate_from_staging_root is not None:
        raise ValueError("--no-resume 与 --migrate-from-staging-root 不能同时使用")
    if args.migrate_only and args.migrate_from_staging_root is None:
        raise ValueError("--migrate-only 需要 --migrate-from-staging-root")
    if args.migrate_only and args.finalize:
        raise ValueError("--migrate-only 与 --finalize 不能同时使用")
    if (
        args.text_integrity_disposition is not None
        and args.migrate_from_staging_root is None
    ):
        raise ValueError(
            "--text-integrity-disposition 需要 --migrate-from-staging-root"
        )
    resource_snapshot = ResourceGuard(cfg).require_capacity(
        cfg,
        stage="terra_staging",
        estimated_stage_peak_rss_mb=float(
            cfg.get("runtime.resource_guard.terra_estimated_peak_rss_mb")
        ),
    )
    runtime = QoderControlJsonRuntime(cfg)
    store = CorpusStagingStore(cfg)
    processor = ResearchCorpusProcessor(
        cfg,
        runtime=runtime,
        store=store,
    )
    source = processor.load_source(cfg)
    if args.migrate_from_staging_root is not None:
        registry, source_hash = processor.seed_topic_registry_from_previous(
            cfg,
            source,
            previous_root=args.migrate_from_staging_root,
        )
    else:
        registry, source_hash = processor.ensure_topic_registry(cfg, source)
    result: dict[str, object] = {
        "config_hash": cfg.config_hash,
        "corpus_config_hash": cfg.corpus_config_hash,
        "source_matrix_hash": source_hash,
        "source_document_count": len(source),
        "topic_registry_version": registry.registry_version,
        "topic_count": len(registry.entries),
        "staging_root": str(store.root),
        "resource_guard": resource_snapshot.to_dict(),
    }
    if args.registry_only:
        result["status"] = "registry_ready"
        return result
    if args.migrate_from_staging_root is not None:
        exempt_ids: list[str] = []
        exempt_basis: dict[str, str] | None = None
        if args.text_integrity_disposition is not None:
            exempt_ids, exempt_basis = _load_text_integrity_disposition(
                args.text_integrity_disposition
            )
        result["migration"] = processor.migrate_from_previous_staging(
            cfg,
            source,
            registry,
            previous_root=args.migrate_from_staging_root,
            document_ids=args.document_id,
            limit=args.limit,
            source_revision_exempt_ids=exempt_ids,
            source_revision_basis=exempt_basis,
        )
        if args.migrate_only:
            result["status"] = "migrated"
            return result
    counters = processor.process(
        cfg,
        source,
        registry,
        document_ids=args.document_id,
        limit=args.limit,
        resume=not args.no_resume,
    )
    result["processing"] = counters
    result["status"] = "processed"
    if args.finalize:
        documents = store.finalize(
            cfg,
            source,
            registry,
            source_hash=source_hash,
            require_complete=True,
        )
        result["finalized_document_count"] = len(documents)
        result["status"] = "finalized"
    return result


def main(argv: Sequence[str] | None = None) -> int:
    args = _parser().parse_args(argv)
    cfg = load_project_config(args.config, experiment=args.experiment)
    result = run(cfg, args)
    print(json.dumps(result, ensure_ascii=False, sort_keys=True, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
