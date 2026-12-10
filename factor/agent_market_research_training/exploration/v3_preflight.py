"""v3 数据与 embedding 正式训练前预检的可恢复持久化合同。"""

from __future__ import annotations

import hashlib
import json
import os
import threading
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from quant_core.data.adapter.cache_writer import CacheWriter

from .v3_config import V3ConfigBound, V3ProjectConfig
from .v3_data import V3DataManager
from .v3_embedding import V3HybridEmbeddingProvider


class V3PreflightError(RuntimeError):
    """数据、embedding 或预检持久化合同失败。"""


def _canonical_json(value: Any) -> str:
    return json.dumps(
        value,
        ensure_ascii=False,
        sort_keys=True,
        separators=(",", ":"),
        allow_nan=False,
    )


def _hash_json(value: Any) -> str:
    return hashlib.sha256(_canonical_json(value).encode("utf-8")).hexdigest()


def _atomic_json(path: Path, value: Mapping[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    content = (
        json.dumps(
            value,
            ensure_ascii=False,
            sort_keys=True,
            indent=2,
            allow_nan=False,
        )
        + "\n"
    ).encode("utf-8")
    temporary = path.with_name(
        f".{path.name}.{os.getpid()}.{threading.get_ident()}.tmp"
    )
    try:
        with temporary.open("wb") as handle:
            handle.write(content)
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(temporary, path)
        directory = os.open(path.parent, os.O_RDONLY)
        try:
            os.fsync(directory)
        finally:
            os.close(directory)
    finally:
        temporary.unlink(missing_ok=True)


@dataclass(frozen=True)
class V3PreflightResult:
    data_manager: V3DataManager
    embedder: V3HybridEmbeddingProvider
    readiness_report: dict[str, Any]
    embedding_report: dict[str, Any]
    status_report: dict[str, Any]
    root: Path


class V3PreflightRunner(V3ConfigBound):
    """验证并冻结数据 readiness 与 RTX5000Pro embedding 等价证明。"""

    def __init__(self, cfg: V3ProjectConfig) -> None:
        super().__init__(cfg)
        artifact = cfg.get(cfg, "runtime.artifacts")
        self._writer = CacheWriter(
            str(artifact["user"]),
            str(artifact["module"]),
            str(artifact["name"]),
        )

    def run(self, cfg: V3ProjectConfig) -> V3PreflightResult:
        self.require_config(cfg)
        data_manager = V3DataManager(cfg)
        raw_readiness = data_manager.readiness(cfg)
        if raw_readiness.get("status") != "PASS":
            raise V3PreflightError(
                f"data readiness 未通过: {raw_readiness.get('errors')}"
            )
        readiness_core = dict(raw_readiness)
        readiness_core.pop("report_hash", None)
        readiness_report = {
            **readiness_core,
            "report_hash": _hash_json(readiness_core),
        }

        embedder = V3HybridEmbeddingProvider(cfg)
        embedding_report = embedder.compatibility_report(cfg)
        if embedding_report.get("status") != "PASS":
            raise V3PreflightError("embedding compatibility 未通过")
        if embedding_report.get("dataset_hash") != readiness_report.get(
            "dataset_hash"
        ):
            raise V3PreflightError("embedding 与三矩阵 dataset hash 不一致")
        teacher = readiness_report["teacher_migration"]
        if embedding_report.get("teacher_migration_manifest_hash") != teacher.get(
            "v2_equivalence_manifest_hash"
        ):
            raise V3PreflightError(
                "embedding 与 teacher v2 等价清单 hash 不一致"
            )

        root = self.output_root(cfg)
        readiness_path = root / str(
            cfg.get(cfg, "preflight.data_readiness_filename")
        )
        embedding_path = root / str(
            cfg.get(cfg, "preflight.embedding_compatibility_filename")
        )
        status_core = {
            "schema_version": str(cfg.get(cfg, "preflight.schema_version")),
            "status": "PASS",
            "config_hash": cfg.config_hash,
            "dataset_hash": str(readiness_report["dataset_hash"]),
            "teacher_migration_manifest_hash": str(
                teacher["migration_manifest_hash"]
            ),
            "data_readiness_report_hash": str(
                readiness_report["report_hash"]
            ),
            "embedding_compatibility_report_hash": str(
                embedding_report["report_hash"]
            ),
            "ready_window_count": sum(
                row["status"] == "READY"
                for row in readiness_report["windows"]
            ),
            "skipped_window_count": sum(
                row["status"] == "SKIPPED"
                for row in readiness_report["windows"]
            ),
            "formal_training_started": False,
        }
        status_report = {**status_core, "report_hash": _hash_json(status_core)}
        status_path = root / str(cfg.get(cfg, "preflight.status_filename"))
        for path, report in (
            (readiness_path, readiness_report),
            (embedding_path, embedding_report),
            (status_path, status_report),
        ):
            self._persist_exact(path, report)
        return V3PreflightResult(
            data_manager=data_manager,
            embedder=embedder,
            readiness_report=readiness_report,
            embedding_report=embedding_report,
            status_report=status_report,
            root=root,
        )

    def output_root(self, cfg: V3ProjectConfig) -> Path:
        self.require_config(cfg)
        return self._writer.root / "preflight" / cfg.config_hash

    def _persist_exact(
        self,
        path: Path,
        report: Mapping[str, Any],
    ) -> None:
        if path.is_file():
            try:
                existing = json.loads(path.read_text(encoding="utf-8"))
            except json.JSONDecodeError as exc:
                raise V3PreflightError(f"既有 preflight JSON 非法: {path}") from exc
            if existing != report:
                raise V3PreflightError(
                    f"同 config 既有 preflight 与重算结果不一致: {path.name}"
                )
            return
        _atomic_json(path, report)
