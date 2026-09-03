"""RTX PRO 5000 上的 train-only embedding 隔离多进程选型。"""

from __future__ import annotations

import argparse
import json
import os
import platform
import subprocess
import sys
from collections.abc import Mapping, Sequence
from dataclasses import asdict, dataclass, replace
from datetime import UTC, datetime
from hashlib import sha256
from importlib.metadata import version
from pathlib import Path
from typing import Any

from .config import ConfigBound, ProjectConfig, load_project_config
from .embedding_selection import (
    CLOUD_RESULT_SCHEMA,
    EmbeddingSelectionError,
    EmbeddingSelector,
    read_selection_bundle,
    selection_protocol_hash,
)
from .resource_guard import ResourceGuard

PROJECT_ROOT = Path(__file__).resolve().parents[1]
DEFAULT_CONFIG = PROJECT_ROOT / "config.yaml"
CANDIDATE_RESULT_SCHEMA = "embedding_candidate_result.v1"
GPU_SNAPSHOT_SCHEMA = "embedding_gpu_snapshot.v1"
MODULE_NAME = (
    "factor.panyue.agent_market_research_training.exploration.embedding_cloud"
)


def _now() -> str:
    return datetime.now(UTC).isoformat()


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
class GpuSnapshot:
    index: int
    uuid: str
    name: str
    memory_total_mb: int
    memory_used_mb: int
    memory_free_mb: int
    driver_version: str


@dataclass(frozen=True)
class GpuAssignment:
    candidate_index: int
    model: str
    revision: str
    physical_gpu_index: int
    estimated_peak_vram_mb: int
    observed_free_before_allocation_mb: int
    projected_free_after_allocation_mb: int
    required_reserve_mb: int


def probe_gpus(cfg: ProjectConfig) -> tuple[GpuSnapshot, ...]:
    """只读 nvidia-smi；不调整、暂停或终止任何既有 GPU 进程。"""

    completed = subprocess.run(
        [
            "nvidia-smi",
            "--query-gpu=index,uuid,name,memory.total,memory.used,memory.free,driver_version",
            "--format=csv,noheader,nounits",
        ],
        text=True,
        capture_output=True,
        check=False,
        timeout=30,
    )
    if completed.returncode != 0:
        raise EmbeddingSelectionError(
            f"GPU 探针失败: {completed.stderr.strip()}"
        )
    allowed = {
        int(value)
        for value in cfg.get(
            "models.embedding.selection.execution.gpu_slots"
        )
    }
    snapshots: list[GpuSnapshot] = []
    for line in completed.stdout.splitlines():
        parts = [part.strip() for part in line.split(",")]
        if len(parts) != 7:
            raise EmbeddingSelectionError(
                f"nvidia-smi 输出列数非法: {line!r}"
            )
        index = int(parts[0])
        if index not in allowed:
            continue
        snapshots.append(
            GpuSnapshot(
                index=index,
                uuid=parts[1],
                name=parts[2],
                memory_total_mb=int(parts[3]),
                memory_used_mb=int(parts[4]),
                memory_free_mb=int(parts[5]),
                driver_version=parts[6],
            )
        )
    if {item.index for item in snapshots} != allowed:
        raise EmbeddingSelectionError(
            f"配置 GPU slots 与探针不一致: expected={sorted(allowed)}, "
            f"actual={sorted(item.index for item in snapshots)}"
        )
    return tuple(sorted(snapshots, key=lambda item: item.index))


def assign_candidates(
    cfg: ProjectConfig,
    *,
    candidates: Sequence[Mapping[str, Any]],
    snapshots: Sequence[GpuSnapshot],
) -> tuple[GpuAssignment, ...]:
    """按实时剩余显存做确定性最大余量装箱，允许隔离进程共享同一 GPU。"""

    process_count = int(
        cfg.get("models.embedding.selection.execution.process_count")
    )
    if process_count != len(candidates):
        raise EmbeddingSelectionError(
            "v1.3.6 要求一候选一隔离进程，process_count 必须等于候选数"
        )
    reserve = int(
        cfg.get("models.embedding.selection.execution.gpu_reserve_mb")
    )
    remaining = {item.index: item.memory_free_mb for item in snapshots}
    initial = dict(remaining)
    assignments: list[GpuAssignment] = []
    ordered = sorted(
        enumerate(candidates),
        key=lambda item: (
            -int(item[1]["estimated_peak_vram_mb"]),
            str(item[1]["model"]),
            str(item[1]["revision"]),
        ),
    )
    for candidate_index, candidate in ordered:
        estimated = int(candidate["estimated_peak_vram_mb"])
        eligible = [
            gpu_index
            for gpu_index, free_mb in remaining.items()
            if free_mb - estimated >= reserve
        ]
        if not eligible:
            raise EmbeddingSelectionError(
                "GPU 显存门失败: "
                f"candidate={candidate['model']}, estimated={estimated}MiB, "
                f"remaining={remaining}, reserve={reserve}MiB"
            )
        gpu_index = sorted(
            eligible,
            key=lambda item: (-remaining[item], item),
        )[0]
        remaining[gpu_index] -= estimated
        assignments.append(
            GpuAssignment(
                candidate_index=candidate_index,
                model=str(candidate["model"]),
                revision=str(candidate["revision"]),
                physical_gpu_index=gpu_index,
                estimated_peak_vram_mb=estimated,
                observed_free_before_allocation_mb=initial[gpu_index],
                projected_free_after_allocation_mb=remaining[gpu_index],
                required_reserve_mb=reserve,
            )
        )
    return tuple(sorted(assignments, key=lambda item: item.candidate_index))


def _expected_versions(cfg: ProjectConfig) -> dict[str, str]:
    environment = cfg.get(
        "models.embedding.selection.execution.environment"
    )
    return {
        "python": str(environment["python_version"]),
        "torch": str(environment["torch_version"]),
        "sentence-transformers": str(
            environment["sentence_transformers_version"]
        ),
        "transformers": str(environment["transformers_version"]),
        "numpy": str(environment["numpy_version"]),
        "pandas": str(environment["pandas_version"]),
        "PyYAML": str(environment["pyyaml_version"]),
    }


def validate_runtime(cfg: ProjectConfig) -> dict[str, Any]:
    """冻结云端 Python/ML 固件；版本漂移直接拒绝。"""

    expected = _expected_versions(cfg)
    actual = {
        "python": platform.python_version(),
        "torch": version("torch").split("+")[0],
        "sentence-transformers": version("sentence-transformers"),
        "transformers": version("transformers"),
        "numpy": version("numpy"),
        "pandas": version("pandas"),
        "PyYAML": version("PyYAML"),
    }
    if not actual["python"].startswith(expected["python"] + "."):
        raise EmbeddingSelectionError(
            f"云端 python 漂移: expected={expected['python']}.x, "
            f"actual={actual['python']}"
        )
    for package in (
        "torch",
        "sentence-transformers",
        "transformers",
        "numpy",
        "pandas",
        "PyYAML",
    ):
        if actual[package] != expected[package]:
            raise EmbeddingSelectionError(
                f"云端 {package} 漂移: expected={expected[package]}, "
                f"actual={actual[package]}"
            )
    import torch

    expected_cuda = str(
        cfg.get(
            "models.embedding.selection.execution.environment.torch_cuda_build"
        )
    )
    actual_cuda = "cu" + str(torch.version.cuda or "").replace(".", "")
    if actual_cuda != expected_cuda:
        raise EmbeddingSelectionError(
            f"云端 torch CUDA build 漂移: expected={expected_cuda}, "
            f"actual={actual_cuda}"
        )
    return {
        "expected": expected,
        "actual": actual,
        "torch_build": version("torch"),
        "torch_cuda": torch.version.cuda,
        "python_executable": sys.executable,
    }


def _common_identity(
    cfg: ProjectConfig,
    *,
    bundle: Mapping[str, Any],
) -> dict[str, Any]:
    return {
        "config_hash": cfg.config_hash,
        "corpus_config_hash": cfg.corpus_config_hash,
        "dataset_hash": bundle["dataset_hash"],
        "record_hash": bundle["record_hash"],
        "bundle_hash": bundle["bundle_hash"],
        "selection_protocol_hash": selection_protocol_hash(cfg),
        "test_or_sealed_document_count": 0,
    }


def _read_candidate_result(
    cfg: ProjectConfig,
    *,
    path: Path,
    bundle: Mapping[str, Any],
    candidate_index: int,
) -> dict[str, Any]:
    payload = json.loads(path.read_text(encoding="utf-8"))
    expected = {
        "schema_version": CANDIDATE_RESULT_SCHEMA,
        **_common_identity(cfg, bundle=bundle),
        "candidate_index": candidate_index,
    }
    for field, value in expected.items():
        if payload.get(field) != value:
            raise EmbeddingSelectionError(
                f"candidate result {field} 不一致: "
                f"{payload.get(field)!r} != {value!r}"
            )
    candidates = cfg.get("models.embedding.selection.candidates")
    candidate = candidates[candidate_index]
    score = payload.get("score")
    if not isinstance(score, dict):
        raise EmbeddingSelectionError("candidate result score 必须为 mapping")
    if (score.get("model"), score.get("revision")) != (
        str(candidate["model"]),
        str(candidate["revision"]),
    ):
        raise EmbeddingSelectionError("candidate result 模型身份不一致")
    return payload


class CloudEmbeddingSelectionRunner(ConfigBound):
    """在已通过显存门的隔离进程中并行执行全部候选。"""

    def run(
        self,
        cfg: ProjectConfig,
        *,
        bundle_path: str | Path,
        output_root: str | Path,
    ) -> Path:
        self.require_config(cfg)
        bundle, _ = read_selection_bundle(cfg, path=bundle_path)
        candidates = tuple(
            cfg.get("models.embedding.selection.candidates")
        )
        ResourceGuard(cfg).require_capacity(
            cfg,
            stage="embedding_selection_cloud",
            estimated_stage_peak_rss_mb=sum(
                float(item["estimated_peak_rss_mb"])
                for item in candidates
            ),
        )
        runtime = validate_runtime(cfg)
        snapshots = probe_gpus(cfg)
        assignments = assign_candidates(
            cfg,
            candidates=candidates,
            snapshots=snapshots,
        )
        root = Path(output_root)
        root.mkdir(parents=True, exist_ok=True)
        started_at = _now()
        assignment_by_index = {
            item.candidate_index: item for item in assignments
        }
        processes: list[tuple[int, subprocess.Popen[str], Any]] = []
        resumed: list[int] = []
        for candidate_index in range(len(candidates)):
            result_path = root / f"candidate_{candidate_index}.json"
            if bool(
                cfg.get(
                    "models.embedding.selection.execution.resume_completed_candidates"
                )
            ) and result_path.is_file():
                _read_candidate_result(
                    cfg,
                    path=result_path,
                    bundle=bundle,
                    candidate_index=candidate_index,
                )
                resumed.append(candidate_index)
                continue
            assignment = assignment_by_index[candidate_index]
            log_stream = (root / f"candidate_{candidate_index}.log").open(
                "a",
                encoding="utf-8",
            )
            env = os.environ.copy()
            env.update(
                {
                    "CUDA_VISIBLE_DEVICES": str(
                        assignment.physical_gpu_index
                    ),
                    "OMP_NUM_THREADS": str(
                        cfg.get(
                            "models.embedding.selection.execution.worker_threads"
                        )
                    ),
                    "MKL_NUM_THREADS": str(
                        cfg.get(
                            "models.embedding.selection.execution.worker_threads"
                        )
                    ),
                    "TOKENIZERS_PARALLELISM": "false",
                    "PYTHONHASHSEED": str(
                        cfg.get(
                            "models.embedding.selection.determinism.seed"
                        )
                    ),
                }
            )
            command = [
                sys.executable,
                "-m",
                MODULE_NAME,
                "worker",
                "--config",
                str(cfg.source_path),
                "--experiment",
                cfg.experiment,
                "--bundle",
                str(Path(bundle_path).resolve()),
                "--candidate-index",
                str(candidate_index),
                "--physical-gpu-index",
                str(assignment.physical_gpu_index),
                "--output",
                str(result_path.resolve()),
            ]
            process = subprocess.Popen(
                command,
                cwd=str(Path.cwd()),
                env=env,
                stdout=log_stream,
                stderr=subprocess.STDOUT,
                text=True,
            )
            processes.append((candidate_index, process, log_stream))
        failures: list[str] = []
        for candidate_index, process, log_stream in processes:
            return_code = process.wait()
            log_stream.close()
            if return_code != 0:
                failures.append(
                    f"candidate_{candidate_index} exit={return_code}"
                )
        if failures:
            raise EmbeddingSelectionError(
                f"云端候选子进程失败: {failures}"
            )
        candidate_payloads = [
            _read_candidate_result(
                cfg,
                path=root / f"candidate_{candidate_index}.json",
                bundle=bundle,
                candidate_index=candidate_index,
            )
            for candidate_index in range(len(candidates))
        ]
        execution_manifest = {
            "schema_version": GPU_SNAPSHOT_SCHEMA,
            "backend": cfg.get(
                "models.embedding.selection.execution.backend"
            ),
            "hostname": platform.node(),
            "started_at": started_at,
            "completed_at": _now(),
            "candidate_processes": len(candidates),
            "resumed_candidate_indices": resumed,
            "runtime": runtime,
            "gpu_snapshots": [asdict(item) for item in snapshots],
            "gpu_assignments": [asdict(item) for item in assignments],
            "workers": [item["worker"] for item in candidate_payloads],
            "existing_gpu_process_action": cfg.get(
                "models.embedding.selection.execution.existing_gpu_process_action"
            ),
        }
        result = {
            "schema_version": CLOUD_RESULT_SCHEMA,
            **_common_identity(cfg, bundle=bundle),
            "candidate_scores": [item["score"] for item in candidate_payloads],
            "execution_manifest": execution_manifest,
        }
        result["cloud_result_hash"] = _hash_json(result)
        result_path = root / "cloud_result.json"
        _atomic_json(result_path, result)
        return result_path


def run_worker(
    cfg: ProjectConfig,
    *,
    bundle_path: str | Path,
    candidate_index: int,
    physical_gpu_index: int,
    output_path: str | Path,
) -> Path:
    """单候选、单 CUDA context worker；只产生 score，不选择 winner。"""

    bundle, records = read_selection_bundle(cfg, path=bundle_path)
    candidates = tuple(cfg.get("models.embedding.selection.candidates"))
    if candidate_index < 0 or candidate_index >= len(candidates):
        raise EmbeddingSelectionError("candidate_index 越界")
    visible = os.getenv("CUDA_VISIBLE_DEVICES")
    if visible != str(physical_gpu_index):
        raise EmbeddingSelectionError(
            f"CUDA_VISIBLE_DEVICES 漂移: expected={physical_gpu_index}, "
            f"actual={visible!r}"
        )
    runtime = validate_runtime(cfg)
    candidate = candidates[candidate_index]
    ResourceGuard(cfg).require_capacity(
        cfg,
        stage=f"embedding_candidate_{candidate_index}",
        estimated_stage_peak_rss_mb=float(
            candidate["estimated_peak_rss_mb"]
        ),
    )
    started_at = _now()
    score = EmbeddingSelector(cfg).score_candidate(
        cfg,
        records=records,
        candidate=candidate,
        device=str(
            cfg.get("models.embedding.selection.execution.worker_device")
        ),
    )
    import torch

    runtime_manifest = dict(score.runtime_manifest)
    runtime_manifest.update(
        {
            "max_cuda_memory_allocated_bytes": int(
                torch.cuda.max_memory_allocated()
            ),
            "max_cuda_memory_reserved_bytes": int(
                torch.cuda.max_memory_reserved()
            ),
        }
    )
    score = replace(score, runtime_manifest=runtime_manifest)
    worker = {
        "candidate_index": candidate_index,
        "pid": os.getpid(),
        "hostname": platform.node(),
        "physical_gpu_index": physical_gpu_index,
        "cuda_visible_devices": visible,
        "started_at": started_at,
        "completed_at": _now(),
        "runtime": runtime,
    }
    payload = {
        "schema_version": CANDIDATE_RESULT_SCHEMA,
        **_common_identity(cfg, bundle=bundle),
        "candidate_index": candidate_index,
        "score": asdict(score),
        "worker": worker,
    }
    target = Path(output_path)
    _atomic_json(target, payload)
    return target


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="RTX PRO 5000 train-only embedding 多进程选型"
    )
    subparsers = parser.add_subparsers(dest="command", required=True)
    run = subparsers.add_parser("run")
    run.add_argument("--config", type=Path, default=DEFAULT_CONFIG)
    run.add_argument("--experiment", default=None)
    run.add_argument("--bundle", type=Path, required=True)
    run.add_argument("--output-root", type=Path, required=True)
    worker = subparsers.add_parser("worker")
    worker.add_argument("--config", type=Path, default=DEFAULT_CONFIG)
    worker.add_argument("--experiment", default=None)
    worker.add_argument("--bundle", type=Path, required=True)
    worker.add_argument("--candidate-index", type=int, required=True)
    worker.add_argument("--physical-gpu-index", type=int, required=True)
    worker.add_argument("--output", type=Path, required=True)
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    args = _parser().parse_args(argv)
    cfg = load_project_config(args.config, experiment=args.experiment)
    if args.command == "worker":
        path = run_worker(
            cfg,
            bundle_path=args.bundle,
            candidate_index=args.candidate_index,
            physical_gpu_index=args.physical_gpu_index,
            output_path=args.output,
        )
    else:
        path = CloudEmbeddingSelectionRunner(cfg).run(
            cfg,
            bundle_path=args.bundle,
            output_root=args.output_root,
        )
    print(
        json.dumps(
            {"status": "READY", "path": str(path.resolve())},
            ensure_ascii=False,
            sort_keys=True,
        )
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
