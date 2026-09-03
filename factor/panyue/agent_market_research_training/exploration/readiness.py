"""正式 Context 训练前的数据、registry、模型与隔离 readiness 门。"""

from __future__ import annotations

import json
import subprocess
from collections.abc import Mapping
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any, Protocol

import pandas as pd

from quant_core.data.adapter.cache_writer import CacheWriter
from quant_core.matrix import MatrixAdapter
from quant_core.runtime import resolve_cache_dir

from .config import ConfigBound, ProjectConfig
from .corpus_pipeline import STAGING_CACHE_NAME
from .dataset_registry import DATASET_CACHE_NAME
from .embedding_selection import (
    SELECTION_CACHE_NAME,
    selection_protocol_hash,
)

READINESS_SCHEMA = "agent_context_network_readiness.v1.5"
READINESS_CACHE_NAME = "market_research_training_v1_6_readiness"


class ReadinessError(RuntimeError):
    """readiness 自身无法执行或报告合同非法。"""


class MatrixReader(Protocol):
    matrix_root: Path

    def get_matrix(self, name: str, **kwargs: Any) -> pd.DataFrame: ...


@dataclass(frozen=True)
class ReadinessCheck:
    check_id: str
    passed: bool
    status: str
    detail: str


@dataclass(frozen=True)
class ReadinessReport:
    schema_version: str
    config_hash: str
    formal_ready: bool
    checks: tuple[ReadinessCheck, ...]

    @property
    def blockers(self) -> tuple[ReadinessCheck, ...]:
        return tuple(check for check in self.checks if not check.passed)

    def to_dict(self) -> dict[str, Any]:
        return {
            "schema_version": self.schema_version,
            "config_hash": self.config_hash,
            "formal_ready": self.formal_ready,
            "checks": [asdict(check) for check in self.checks],
            "blockers": [asdict(check) for check in self.blockers],
        }


class ReadinessGate(ConfigBound):
    """只读审计；所有 matrix 数据均经 MatrixAdapter 获取。"""

    def __init__(
        self,
        cfg: ProjectConfig,
        *,
        adapter: MatrixReader | None = None,
        staging_root: str | Path | None = None,
        dataset_registry_root: str | Path | None = None,
        embedding_selection_root: str | Path | None = None,
        qoder_version_command: Any = subprocess.run,
        output_root: str | Path | None = None,
    ) -> None:
        super().__init__(cfg)
        self.adapter = adapter or MatrixAdapter()
        self.matrix_root = Path(self.adapter.matrix_root)
        self.staging_root = (
            Path(staging_root)
            if staging_root is not None
            else resolve_cache_dir(
                "panyue",
                "agent",
                STAGING_CACHE_NAME,
            )
            / "runs"
            / cfg.corpus_config_hash
        )
        self.dataset_registry_root = (
            Path(dataset_registry_root)
            if dataset_registry_root is not None
            else resolve_cache_dir(
                "panyue",
                "agent",
                DATASET_CACHE_NAME,
            )
            / cfg.corpus_config_hash
        )
        self.embedding_selection_root = (
            Path(embedding_selection_root)
            if embedding_selection_root is not None
            else resolve_cache_dir(
                "panyue",
                "agent",
                SELECTION_CACHE_NAME,
            )
        )
        self.qoder_version_command = qoder_version_command
        self.writer = CacheWriter(
            "panyue",
            "agent",
            READINESS_CACHE_NAME,
            root=output_root,
        )

    def evaluate(self, cfg: ProjectConfig) -> ReadinessReport:
        self.require_config(cfg)
        checks: list[ReadinessCheck] = []
        frames: dict[str, pd.DataFrame] = {}
        matrix_names = cfg.get("data.matrices")
        cutoff = pd.Timestamp(
            year=int(cfg.get("data.split.sealed_validation_year")),
            month=12,
            day=31,
            hour=23,
            minute=59,
            second=59,
        )
        for channel, matrix_name in matrix_names.items():
            md_path = self.matrix_root / f"{matrix_name}.md"
            if not md_path.is_file():
                checks.append(
                    ReadinessCheck(
                        check_id=f"matrix.{channel}",
                        passed=False,
                        status="MISSING_METADATA",
                        detail=str(md_path),
                    )
                )
                continue
            metadata = md_path.read_text(encoding="utf-8")
            if not metadata.strip():
                checks.append(
                    ReadinessCheck(
                        check_id=f"matrix.{channel}",
                        passed=False,
                        status="EMPTY_METADATA",
                        detail=str(md_path),
                    )
                )
                continue
            try:
                frame = self.adapter.get_matrix(
                    matrix_name,
                    T=cutoff,
                    keep_ann=True,
                    warn_stale=False,
                )
            except Exception as exc:
                checks.append(
                    ReadinessCheck(
                        check_id=f"matrix.{channel}",
                        passed=False,
                        status="UNAVAILABLE",
                        detail=f"{type(exc).__name__}: {exc}",
                    )
                )
                continue
            valid_index = frame.index.names == [
                "ann_date",
                "biz_date",
                "document_id",
            ] and frame.index.is_unique
            checks.append(
                ReadinessCheck(
                    check_id=f"matrix.{channel}",
                    passed=valid_index,
                    status="READY" if valid_index else "SCHEMA_MISMATCH",
                    detail=(
                        f"shape={frame.shape}; index={frame.index.names}; "
                        f"columns={len(frame.columns)}"
                    ),
                )
            )
            if valid_index:
                frames[channel] = frame

        document_channels = ("title", "body", "summary", "reference")
        if all(channel in frames for channel in document_channels):
            first = frames[document_channels[0]]
            axes_equal = all(
                frame.index.equals(first.index)
                and frame.columns.equals(first.columns)
                for frame in (
                    frames[channel] for channel in document_channels[1:]
                )
            )
        else:
            axes_equal = False
        checks.append(
            ReadinessCheck(
                check_id="matrix.document_axes",
                passed=axes_equal,
                status="READY" if axes_equal else "BLOCKED",
                detail="四资料矩阵 index/columns 逐项一致",
            )
        )

        registry_codes, registry_detail = self._topic_registry()
        checks.append(
            ReadinessCheck(
                check_id="registry.topic",
                passed=registry_codes is not None,
                status="READY" if registry_codes is not None else "BLOCKED",
                detail=registry_detail,
            )
        )
        all_columns_equal = _topic_columns_match(
            registry_codes,
            frames,
            expected_matrix_count=len(matrix_names),
        )
        checks.append(
            ReadinessCheck(
                check_id="registry.topic_matrix_columns",
                passed=all_columns_equal,
                status="READY" if all_columns_equal else "BLOCKED",
                detail=(
                    "TopicRegistry 与四个资料矩阵的 topic_code 集合一致；"
                    "四矩阵列顺序由 matrix.document_axes 单独约束"
                ),
            )
        )

        staging_ready, staging_detail = self._staging_ready(cfg)
        checks.append(
            ReadinessCheck(
                check_id="staging.terra",
                passed=staging_ready,
                status="READY" if staging_ready else "BLOCKED",
                detail=staging_detail,
            )
        )
        registry_ready, registry_coverage = self._document_registry_coverage(
            frames
        )
        checks.append(
            ReadinessCheck(
                check_id="registry.document",
                passed=registry_ready,
                status="READY" if registry_ready else "BLOCKED",
                detail=registry_coverage,
            )
        )
        embedding_ready, embedding_detail = self._embedding_ready(cfg)
        checks.append(
            ReadinessCheck(
                check_id="model.embedding",
                passed=embedding_ready,
                status="READY" if embedding_ready else "BLOCKED",
                detail=embedding_detail,
            )
        )
        qoder_ready, qoder_detail = self._qoder_version(cfg)
        checks.append(
            ReadinessCheck(
                check_id="runtime.qodercli",
                passed=qoder_ready,
                status="READY" if qoder_ready else "BLOCKED",
                detail=qoder_detail,
            )
        )
        canary_ready, canary_detail = self._canary_ready(cfg)
        checks.append(
            ReadinessCheck(
                check_id="runtime.model_vintage_canary",
                passed=canary_ready,
                status="READY" if canary_ready else "BLOCKED",
                detail=canary_detail,
            )
        )
        report = ReadinessReport(
            schema_version=READINESS_SCHEMA,
            config_hash=cfg.config_hash,
            formal_ready=all(check.passed for check in checks),
            checks=tuple(checks),
        )
        self._persist(cfg, report)
        return report

    def _topic_registry(self) -> tuple[tuple[str, ...] | None, str]:
        path = self.staging_root / "topic_registry.json"
        if not path.is_file():
            return None, f"缺 {path}"
        try:
            payload = json.loads(path.read_text(encoding="utf-8"))
            codes = tuple(
                str(entry["topic_code"]) for entry in payload["entries"]
            )
        except (KeyError, TypeError, json.JSONDecodeError) as exc:
            return None, f"TopicRegistry 非法: {exc}"
        if not codes or len(codes) != len(set(codes)):
            return None, "TopicRegistry code 为空或重复"
        return codes, (
            f"version={payload.get('registry_version')}; topics={len(codes)}"
        )

    def _staging_ready(self, cfg: ProjectConfig) -> tuple[bool, str]:
        manifest_path = self.staging_root / "staging_manifest.json"
        documents_path = self.staging_root / "documents.parquet"
        if not manifest_path.is_file() or not documents_path.is_file():
            record_count = len(list((self.staging_root / "records").glob("*.json")))
            return False, (
                f"Terra staging 未封版；records={record_count}; "
                f"manifest={manifest_path.is_file()}; "
                f"documents={documents_path.is_file()}"
            )
        payload = json.loads(manifest_path.read_text(encoding="utf-8"))
        ready = (
            payload.get("corpus_config_hash") == cfg.corpus_config_hash
            and payload.get("require_complete") is True
            and int(payload.get("incomplete_record_count", -1)) == 0
            and int(payload.get("source_document_count", -1))
            == int(payload.get("complete_record_count", -2))
        )
        return ready, _json_detail(payload)

    def _document_registry_coverage(
        self,
        frames: Mapping[str, pd.DataFrame],
    ) -> tuple[bool, str]:
        path = self.dataset_registry_root / "document_registry.parquet"
        if not path.is_file():
            return False, f"缺 {path}"
        registry = pd.read_parquet(path)
        if "document_id" not in registry:
            return False, "DocumentRegistry 缺 document_id"
        registry_ids = set(registry["document_id"].astype(str))
        nonempty_ids: set[str] = set()
        for frame in frames.values():
            text = frame.fillna("").astype(str)
            mask = text.apply(lambda column: column.str.strip().ne("")).any(axis=1)
            nonempty_ids.update(
                map(
                    str,
                    frame.loc[mask].index.get_level_values("document_id"),
                )
            )
        missing = nonempty_ids - registry_ids
        return (
            not missing and bool(frames),
            f"nonempty={len(nonempty_ids)}; missing={len(missing)}; "
            f"sample={sorted(missing)[:5]}",
        )

    def _qoder_version(self, cfg: ProjectConfig) -> tuple[bool, str]:
        completed = self.qoder_version_command(
            ["qodercli", "--version"],
            text=True,
            capture_output=True,
            check=False,
        )
        actual = str(completed.stdout or "").strip().removeprefix(
            "qodercli "
        )
        expected = str(cfg.get("models.workspace.expected_cli_version"))
        return (
            completed.returncode == 0 and actual == expected,
            f"expected={expected}; actual={actual}; exit={completed.returncode}",
        )

    def _embedding_ready(self, cfg: ProjectConfig) -> tuple[bool, str]:
        model = cfg.get("models.embedding.model")
        revision = cfg.get("models.embedding.revision")
        status = str(cfg.get("models.embedding.status"))
        if not model or not revision or status != "frozen_train_only_selection":
            return False, (
                "train-only embedding 尚未选型并冻结; "
                f"model={model!r}; revision={revision!r}; status={status}"
            )
        split_path = self.dataset_registry_root / "split_manifest.json"
        if not split_path.is_file():
            return False, f"缺 {split_path}"
        try:
            split = json.loads(split_path.read_text(encoding="utf-8"))
            dataset_hash = str(split["dataset_hash"])
        except (KeyError, TypeError, json.JSONDecodeError) as exc:
            return False, f"split manifest 非法: {exc}"
        expected_protocol_hash = selection_protocol_hash(cfg)
        matches: list[tuple[Path, Mapping[str, Any]]] = []
        for path in sorted(
            self.embedding_selection_root.glob(
                "runs/*/embedding_selection.json"
            )
        ):
            try:
                payload = json.loads(path.read_text(encoding="utf-8"))
            except (OSError, json.JSONDecodeError):
                continue
            winner = payload.get("winner")
            execution = payload.get("execution_manifest")
            if not isinstance(winner, Mapping) or not isinstance(
                execution, Mapping
            ):
                continue
            if (
                payload.get("dataset_hash") == dataset_hash
                and payload.get("selection_protocol_hash")
                == expected_protocol_hash
                and payload.get("test_or_sealed_document_count") == 0
                and winner.get("model") == model
                and winner.get("revision") == revision
                and execution.get("backend") == "aliyuncs_rtx5000"
                and execution.get("candidate_processes") == 2
                and isinstance(execution.get("gpu_snapshots"), list)
                and bool(execution.get("gpu_snapshots"))
            ):
                matches.append((path, payload))
        if len(matches) != 1:
            return False, (
                "embedding selection manifest 唯一匹配失败; "
                f"matches={len(matches)}; dataset_hash={dataset_hash}; "
                f"protocol_hash={expected_protocol_hash}"
            )
        path, payload = matches[0]
        scores = payload.get("candidate_scores")
        scores_ready = (
            isinstance(scores, list)
            and len(scores) == len(
                cfg.get("models.embedding.selection.candidates")
            )
            and all(
                isinstance(item, Mapping) and item.get("stable") is True
                for item in scores
            )
        )
        if not scores_ready:
            return False, f"embedding candidate scores 非法: {path}"
        return True, _json_detail(
            {
                "path": str(path),
                "model": model,
                "revision": revision,
                "dataset_hash": dataset_hash,
                "selection_hash": payload.get("selection_hash"),
                "selection_config_hash": payload.get("config_hash"),
                "backend": payload["execution_manifest"].get("backend"),
            }
        )

    def _canary_ready(self, cfg: ProjectConfig) -> tuple[bool, str]:
        path = self.writer.root.parent / (
            "panyue_agent_market_research_training_v1_6_canary"
        ) / "canary_manifest.json"
        if not path.is_file():
            return False, f"缺 {path}"
        try:
            payload = json.loads(path.read_text(encoding="utf-8"))
            results = payload["results"]
            vintage_hash = str(payload["model_vintage_hash"])
        except (KeyError, TypeError, json.JSONDecodeError) as exc:
            return False, f"canary manifest 非法: {exc}"
        expected = {
            "schema_version": "model_vintage_canary.v1.5",
            "config_hash": cfg.config_hash,
            "protocol_version": cfg.get("canary.protocol_version"),
            "model": cfg.get("models.workspace.model"),
            "qodercli_version": cfg.get(
                "models.workspace.expected_cli_version"
            ),
        }
        mismatches = {
            key: {"expected": value, "actual": payload.get(key)}
            for key, value in expected.items()
            if payload.get(key) != value
        }
        results_ready = (
            isinstance(results, list)
            and len(results) == 5
            and all(
                isinstance(item, Mapping) and item.get("passed") is True
                for item in results
            )
        )
        expected_tools = {
            "citation_boundary": "none",
            "conflict_binding_constraint": "none",
            "pit_same_timestamp": "none",
            "sample_local_bash": "local_data_query",
            "pit_news_mcp": "search_market_news",
        }
        actual_tools = {
            str(item.get("case_id")): str(item.get("required_tool"))
            for item in results
            if isinstance(item, Mapping)
        }
        tool_audits_ready = bool(
            results_ready
            and actual_tools == expected_tools
            and all(
                len(str(item.get("tool_contract_hash", ""))) == 64
                and len(str(item.get("tool_audit_hash", ""))) == 64
                for item in results
                if isinstance(item, Mapping)
            )
        )
        ready = (
            not mismatches
            and payload.get("passed") is True
            and results_ready
            and tool_audits_ready
            and len(vintage_hash) == 64
        )
        return ready, _json_detail(
            {
                "path": str(path),
                "passed": payload.get("passed"),
                "results_ready": results_ready,
                "tool_audits_ready": tool_audits_ready,
                "model_vintage_hash": vintage_hash,
                "mismatches": mismatches,
            }
        )

    def _persist(
        self,
        cfg: ProjectConfig,
        report: ReadinessReport,
    ) -> None:
        path = self.writer.root / "readiness.json"
        tmp = path.with_suffix(".json.tmp")
        tmp.write_text(
            json.dumps(
                report.to_dict(),
                ensure_ascii=False,
                sort_keys=True,
                separators=(",", ":"),
            ),
            encoding="utf-8",
        )
        tmp.replace(path)
        self.writer.finalize(
            lineage={"data_sources": list(cfg.get("data.matrices").values())},
            version="v1.4.0",
            extra={
                "config_hash": cfg.config_hash,
                "formal_ready": report.formal_ready,
                "blocker_count": len(report.blockers),
            },
        )


def _json_detail(value: Mapping[str, Any]) -> str:
    return json.dumps(value, ensure_ascii=False, sort_keys=True)


def _topic_columns_match(
    registry_codes: tuple[str, ...] | None,
    frames: Mapping[str, pd.DataFrame],
    *,
    expected_matrix_count: int,
) -> bool:
    """Registry 的条目顺序是展示语义；matrix 列序由存储层规范化。"""

    if registry_codes is None or len(frames) != expected_matrix_count:
        return False
    expected = set(registry_codes)
    return all(
        len(frame.columns) == len(registry_codes)
        and set(map(str, frame.columns)) == expected
        for frame in frames.values()
    )
