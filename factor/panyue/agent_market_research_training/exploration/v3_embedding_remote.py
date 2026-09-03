"""v3 静态 HiddenTeacher 表示的 RTX5000Pro 请求、编码与校验导入。"""

from __future__ import annotations

import argparse
import gzip
import hashlib
import io
import json
import os
import platform
import subprocess
import sys
import time
from collections import Counter, defaultdict
from collections.abc import Mapping, Sequence
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import numpy as np

from .v3_config import V3ConfigBound, V3ProjectConfig, load_v3_config

REQUEST_SCHEMA = "v3_remote_embedding_request.v1"
REQUEST_MANIFEST_SCHEMA = "v3_remote_embedding_request_manifest.v1"
RESULT_SCHEMA = "v3_remote_embedding_result.v1"
SHARD_SCHEMA = "v3_remote_embedding_shard.v1"
IMPORT_SCHEMA = "v3_remote_embedding_import.v2"


class V3RemoteEmbeddingError(RuntimeError):
    """远端请求、RTX5000 执行结果或动态缓存导入违反冻结合同。"""


def _canonical_json(value: Any) -> str:
    return json.dumps(
        value,
        ensure_ascii=False,
        sort_keys=True,
        separators=(",", ":"),
        allow_nan=False,
    )


def _hash_bytes(value: bytes) -> str:
    return hashlib.sha256(value).hexdigest()


def _hash_json(value: Any) -> str:
    return _hash_bytes(_canonical_json(value).encode("utf-8"))


def _hash_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for block in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def _normalize_text(value: str) -> str:
    text = str(value).strip()
    if not text:
        raise V3RemoteEmbeddingError("embedding 文本不得为空")
    return text


def _text_hash(value: str) -> str:
    return _hash_bytes(_normalize_text(value).encode("utf-8"))


def _now() -> str:
    return datetime.now(UTC).isoformat()


def _atomic_bytes(path: Path, content: bytes) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_name(f".{path.name}.{os.getpid()}.tmp")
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


def _atomic_json(path: Path, value: Mapping[str, Any]) -> None:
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
    if path.is_file():
        if path.read_bytes() != content:
            raise V3RemoteEmbeddingError(f"不可变 JSON 内容漂移: {path}")
        return
    _atomic_bytes(path, content)


def _gzip_json(value: Mapping[str, Any]) -> bytes:
    buffer = io.BytesIO()
    with gzip.GzipFile(fileobj=buffer, mode="wb", mtime=0, filename="") as stream:
        stream.write(_canonical_json(value).encode("utf-8"))
    return buffer.getvalue()


def _read_json(path: Path) -> dict[str, Any]:
    if not path.is_file():
        raise V3RemoteEmbeddingError(f"JSON 不存在: {path}")
    try:
        value = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise V3RemoteEmbeddingError(f"JSON 非法: {path}") from exc
    if not isinstance(value, dict):
        raise V3RemoteEmbeddingError(f"JSON 顶层必须为 object: {path}")
    return value


def _read_gzip_json(path: Path) -> dict[str, Any]:
    if not path.is_file():
        raise V3RemoteEmbeddingError(f"gzip JSON 不存在: {path}")
    try:
        with gzip.open(path, "rt", encoding="utf-8") as stream:
            value = json.load(stream)
    except (OSError, json.JSONDecodeError) as exc:
        raise V3RemoteEmbeddingError(f"gzip JSON 非法: {path}") from exc
    if not isinstance(value, dict):
        raise V3RemoteEmbeddingError("gzip JSON 顶层必须为 object")
    return value


def _verify_self_hash(
    value: Mapping[str, Any],
    *,
    hash_field: str,
    label: str,
) -> None:
    unsigned = dict(value)
    observed = unsigned.pop(hash_field, None)
    if observed != _hash_json(unsigned):
        raise V3RemoteEmbeddingError(f"{label} {hash_field} 校验失败")


def _embedding_cache_root(cfg: V3ProjectConfig) -> Path:
    from quant_core.data.adapter.cache_writer import CacheWriter

    formal = cfg.get(cfg, "models.embedding.formal_cache")
    return CacheWriter(
        str(formal["user"]),
        str(formal["module"]),
        str(formal["name"]),
    ).root


def _source_cross_device_canary(
    cfg: V3ProjectConfig,
) -> tuple[Path, dict[str, Any]]:
    from quant_core.data.adapter.cache_writer import CacheWriter

    source = cfg.get(cfg, "models.embedding.compatible_v2_cache")
    root = (
        CacheWriter(
            str(source["user"]),
            str(source["module"]),
            str(source["name"]),
        ).root
        / str(source["expected_source_config_hash"])
        / str(source["expected_dataset_hash"])
        / str(source["expected_teacher_migration_manifest_hash"])
    )
    expected_result = str(source["expected_result_hash"])
    matches: list[tuple[Path, dict[str, Any]]] = []
    for manifest_path in sorted(root.glob("jobs/*/result/manifest.json")):
        manifest = _read_json(manifest_path)
        if manifest.get("result_hash") != expected_result:
            continue
        _verify_self_hash(
            manifest,
            hash_field="result_hash",
            label="v2 embedding manifest",
        )
        canary_path = manifest_path.with_name("cross_device_canary.json")
        canary = _read_json(canary_path)
        _verify_self_hash(
            canary,
            hash_field="report_hash",
            label="cross-device canary",
        )
        matches.append((canary_path, canary))
    if len(matches) != 1:
        raise V3RemoteEmbeddingError(
            "无法唯一定位冻结 RTX5000Pro↔MPS cross-device canary"
        )
    path, report = matches[0]
    remote = cfg.get(cfg, "models.embedding.remote_fallback")
    if (
        report.get("status") != "PASS"
        or report.get("embedding_result_hash") != expected_result
        or report.get("config_hash")
        != str(source["expected_source_config_hash"])
        or float(report.get("max_cosine_distance", float("inf")))
        > float(remote["max_cross_device_cosine_distance"])
    ):
        raise V3RemoteEmbeddingError("冻结 cross-device canary 未通过")
    return path, report


class V3StaticTeacherRequestBuilder(V3ConfigBound):
    """枚举 evaluator 会使用的静态 HiddenTeacher 文本，不接触 Forward。"""

    def __init__(self, cfg: V3ProjectConfig) -> None:
        super().__init__(cfg)

    def prepare(
        self,
        cfg: V3ProjectConfig,
        *,
        output_root: str | Path | None = None,
    ) -> dict[str, Any]:
        self.require_config(cfg)
        from .v3_data import V3DataManager
        from .v3_embedding import V3HybridEmbeddingProvider
        from .v3_loss import V3RepresentationCompiler
        from .v3_windows import V3WindowPlanner

        data = V3DataManager(cfg)
        bundle = data.matrix_bundle(cfg)
        migration = data.teacher_migration(cfg)
        compiler = V3RepresentationCompiler(cfg)
        provider = V3HybridEmbeddingProvider(cfg)
        formal_index = provider._build_v2_index(cfg)  # noqa: SLF001
        v3_static_index = provider._build_v3_index(cfg)  # noqa: SLF001
        logic_fields = tuple(
            map(str, cfg.get(cfg, "representations.logic.teacher_fields"))
        )
        evidence_fields = tuple(
            map(str, cfg.get(cfg, "representations.evidence.teacher_fields"))
        )
        texts: dict[str, str] = {}
        uses: dict[str, set[str]] = defaultdict(set)
        window_ids: list[str] = []
        source_counts: Counter[str] = Counter()

        def add(value: str, *, use_case: str, window_id: str) -> None:
            text = _normalize_text(value)
            digest = _text_hash(text)
            previous = texts.setdefault(digest, text)
            if previous != text:
                raise V3RemoteEmbeddingError("SHA256 碰撞")
            uses[digest].add(f"{window_id}:{use_case}")

        for window in V3WindowPlanner(cfg).all_windows(cfg):
            if window.skipped:
                continue
            window_ids.append(window.window_id)
            teacher = data.teacher_pack(cfg, window)
            for report in sorted(
                teacher.reports,
                key=lambda item: item.document_id_hash,
            ):
                semantic = compiler._teacher_semantic_text(  # noqa: SLF001
                    cfg,
                    report,
                )
                logic = compiler._named_feature_text(  # noqa: SLF001
                    cfg,
                    report.feature_pack,
                    logic_fields,
                    label=f"teacher/{report.document_id_hash}/logic",
                )
                evidence = compiler._named_feature_text(  # noqa: SLF001
                    cfg,
                    report.feature_pack,
                    evidence_fields,
                    label=f"teacher/{report.document_id_hash}/evidence",
                )
                for view, text in {
                    "semantic": semantic,
                    "logic": logic,
                    "evidence": evidence,
                }.items():
                    record = compiler._text_record(  # noqa: SLF001
                        cfg,
                        logical_key=(
                            f"teacher_report/{report.document_id_hash}/{view}"
                        ),
                        entity_kind="teacher_report",
                        entity_id=report.document_id_hash,
                        view=view,
                        text=text,
                    )
                    for chunk in record.chunks:
                        add(
                            chunk,
                            use_case=f"loss_teacher_report_{view}",
                            window_id=window.window_id,
                        )
                for atom in sorted(report.atoms, key=lambda item: item.atom_id):
                    atom_text = "\n".join(
                        value
                        for value in (
                            atom.standardized_concept.strip(),
                            atom.text.strip(),
                        )
                        if value
                    )
                    record = compiler._text_record(  # noqa: SLF001
                        cfg,
                        logical_key=f"teacher_atom/{atom.atom_id}/semantic",
                        entity_kind="teacher_atom",
                        entity_id=atom.atom_id,
                        view="semantic",
                        text=atom_text,
                    )
                    for chunk in record.chunks:
                        add(
                            chunk,
                            use_case="loss_teacher_atom_semantic",
                            window_id=window.window_id,
                        )
                    add(
                        atom.text,
                        use_case="business_teacher_atom",
                        window_id=window.window_id,
                    )

        missing: list[dict[str, str]] = []
        for digest in sorted(texts):
            if digest in formal_index:
                source_counts["rtx5000_v2"] += 1
                continue
            if digest in v3_static_index:
                source_counts["rtx5000_v3"] += 1
                continue
            cached = provider._dynamic_vector(cfg, digest)  # noqa: SLF001
            if cached is not None:
                source_counts["dynamic_cache"] += 1
                continue
            source_counts["remote_required"] += 1
            missing.append({"text_hash": digest, "text": texts[digest]})
        if not missing:
            return {
                "schema_version": REQUEST_MANIFEST_SCHEMA,
                "status": "NO_REMOTE_EMBEDDING_REQUIRED",
                "config_hash": cfg.config_hash,
                "dataset_hash": bundle.dataset_hash,
                "migration_manifest_hash": migration.migration_manifest_hash,
                "candidate_count": len(texts),
                "source_counts": dict(sorted(source_counts.items())),
            }

        _, source_canary = _source_cross_device_canary(cfg)
        embedding = cfg.get(cfg, "models.embedding")
        remote = embedding["remote_fallback"]
        hashes = [item["text_hash"] for item in missing]
        identity = {
            "schema_version": REQUEST_SCHEMA,
            "v3_config_hash": cfg.config_hash,
            "dataset_hash": bundle.dataset_hash,
            "migration_manifest_hash": migration.migration_manifest_hash,
            "model": str(embedding["model"]),
            "revision": str(embedding["revision"]),
            "output_dimension": int(embedding["output_dimension"]),
            "max_sequence_tokens": int(embedding["max_sequence_tokens"]),
            "batch_size": int(embedding["batch_size"]),
            "dtype": "float32",
            "normalization": "explicit_float32_l2",
            "backend": "aliyuncs_rtx5000",
            "input_count": len(missing),
            "text_hash_sequence_hash": _hash_json(hashes),
            "shard_text_count": int(remote["shard_text_count"]),
            "shard_count": (
                len(missing) + int(remote["shard_text_count"]) - 1
            )
            // int(remote["shard_text_count"]),
            "source_cross_device_canary_hash": str(
                source_canary["report_hash"]
            ),
            "source_embedding_result_hash": str(
                source_canary["embedding_result_hash"]
            ),
            "scope": "all_static_hidden_teacher_first_fold_and_2022",
        }
        job_id = _hash_json(identity)
        core = {**identity, "job_id": job_id, "texts": missing}
        payload = {**core, "input_payload_hash": _hash_json(core)}
        encoded = _gzip_json(payload)
        root = (
            Path(output_root)
            if output_root is not None
            else _embedding_cache_root(cfg) / "remote_requests"
        )
        job_root = root / job_id
        input_path = job_root / "input.json.gz"
        if input_path.is_file():
            if input_path.read_bytes() != encoded:
                raise V3RemoteEmbeddingError("同 job_id request bytes 漂移")
        else:
            _atomic_bytes(input_path, encoded)
        use_case_counts: Counter[str] = Counter()
        for digest in hashes:
            for use in uses[digest]:
                use_case_counts[use.split(":", 1)[1]] += 1
        manifest_core = {
            "schema_version": REQUEST_MANIFEST_SCHEMA,
            "status": "REMOTE_GPU_REQUIRED",
            "config_hash": cfg.config_hash,
            "job_id": job_id,
            "dataset_hash": bundle.dataset_hash,
            "migration_manifest_hash": migration.migration_manifest_hash,
            "input_path": str(input_path),
            "input_file_sha256": _hash_bytes(encoded),
            "input_payload_hash": payload["input_payload_hash"],
            "input_count": len(missing),
            "candidate_count": len(texts),
            "window_ids": window_ids,
            "source_counts": dict(sorted(source_counts.items())),
            "use_case_counts": dict(sorted(use_case_counts.items())),
            "source_cross_device_canary_hash": str(
                source_canary["report_hash"]
            ),
        }
        manifest = {
            **manifest_core,
            "manifest_hash": _hash_json(manifest_core),
        }
        _atomic_json(job_root / "request_manifest.json", manifest)
        return manifest


def _validate_request(
    cfg: V3ProjectConfig,
    request_path: Path,
) -> tuple[dict[str, Any], list[dict[str, str]]]:
    payload = _read_gzip_json(request_path)
    embedding = cfg.get(cfg, "models.embedding")
    expected = {
        "schema_version": REQUEST_SCHEMA,
        "v3_config_hash": cfg.config_hash,
        "model": str(embedding["model"]),
        "revision": str(embedding["revision"]),
        "output_dimension": int(embedding["output_dimension"]),
        "max_sequence_tokens": int(embedding["max_sequence_tokens"]),
        "batch_size": int(embedding["batch_size"]),
        "dtype": "float32",
        "normalization": "explicit_float32_l2",
        "backend": "aliyuncs_rtx5000",
    }
    mismatches = {
        key: (value, payload.get(key))
        for key, value in expected.items()
        if payload.get(key) != value
    }
    if mismatches:
        raise V3RemoteEmbeddingError(f"request 身份漂移: {mismatches}")
    unsigned = dict(payload)
    observed_payload_hash = unsigned.pop("input_payload_hash", None)
    if observed_payload_hash != _hash_json(unsigned):
        raise V3RemoteEmbeddingError("request input_payload_hash 校验失败")
    records = payload.get("texts")
    if not isinstance(records, list):
        raise V3RemoteEmbeddingError("request texts 必须为数组")
    normalized: list[dict[str, str]] = []
    for item in records:
        if not isinstance(item, dict) or set(item) != {"text_hash", "text"}:
            raise V3RemoteEmbeddingError("request text record 字段非法")
        text = _normalize_text(str(item["text"]))
        digest = _text_hash(text)
        if digest != item["text_hash"]:
            raise V3RemoteEmbeddingError("request text_hash 不一致")
        normalized.append({"text_hash": digest, "text": text})
    hashes = [item["text_hash"] for item in normalized]
    if hashes != sorted(hashes) or len(hashes) != len(set(hashes)):
        raise V3RemoteEmbeddingError("request texts 必须按 hash 唯一排序")
    if len(normalized) != int(payload.get("input_count", -1)):
        raise V3RemoteEmbeddingError("request input_count 漂移")
    if _hash_json(hashes) != payload.get("text_hash_sequence_hash"):
        raise V3RemoteEmbeddingError("request text hash sequence 漂移")
    identity_keys = (
        "schema_version",
        "v3_config_hash",
        "dataset_hash",
        "migration_manifest_hash",
        "model",
        "revision",
        "output_dimension",
        "max_sequence_tokens",
        "batch_size",
        "dtype",
        "normalization",
        "backend",
        "input_count",
        "text_hash_sequence_hash",
        "shard_text_count",
        "shard_count",
        "source_cross_device_canary_hash",
        "source_embedding_result_hash",
        "scope",
    )
    identity = {key: payload[key] for key in identity_keys}
    if payload.get("job_id") != _hash_json(identity):
        raise V3RemoteEmbeddingError("request job_id 校验失败")
    return payload, normalized


def _remote_gpu_pool(
    cfg: V3ProjectConfig,
) -> tuple[tuple[dict[str, Any], ...], dict[str, tuple[dict[str, Any], ...]]]:
    cfg.require_hash(cfg.config_hash)
    completed = subprocess.run(
        [
            "nvidia-smi",
            "--query-gpu=index,uuid,name,memory.total,memory.used,memory.free",
            "--format=csv,noheader,nounits",
        ],
        check=False,
        capture_output=True,
        text=True,
        timeout=30,
    )
    if completed.returncode != 0:
        raise V3RemoteEmbeddingError(completed.stderr.strip())
    snapshots: list[dict[str, Any]] = []
    for line in completed.stdout.splitlines():
        parts = [part.strip() for part in line.split(",")]
        if len(parts) != 6:
            raise V3RemoteEmbeddingError("nvidia-smi GPU 输出合同漂移")
        snapshots.append(
            {
            "physical_gpu_index": int(parts[0]),
            "gpu_uuid": parts[1],
            "gpu_name": parts[2],
            "memory_total_mb": int(parts[3]),
            "memory_used_mb": int(parts[4]),
            "memory_free_mb": int(parts[5]),
            }
        )
    allowed = set(
        map(int, cfg.get(cfg, "models.embedding.remote_fallback.gpu_slots"))
    )
    by_index = {int(item["physical_gpu_index"]): item for item in snapshots}
    if set(by_index) != allowed:
        raise V3RemoteEmbeddingError(
            f"RTX5000Pro GPU slots 漂移: {sorted(by_index)} != {sorted(allowed)}"
        )
    if any("RTX PRO 5000" not in str(item["gpu_name"]) for item in snapshots):
        raise V3RemoteEmbeddingError("远端执行面不是 RTX PRO 5000")
    apps = subprocess.run(
        [
            "nvidia-smi",
            "--query-compute-apps=gpu_uuid,pid,process_name,used_memory",
            "--format=csv,noheader,nounits",
        ],
        check=False,
        capture_output=True,
        text=True,
        timeout=30,
    )
    if apps.returncode != 0:
        raise V3RemoteEmbeddingError(apps.stderr.strip())
    app_rows: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for line in apps.stdout.splitlines():
        parts = [part.strip() for part in line.split(",")]
        if len(parts) != 4:
            raise V3RemoteEmbeddingError("nvidia-smi compute-app 输出合同漂移")
        app_rows[parts[0]].append(
            {
                "pid": int(parts[1]),
                "process_name": parts[2],
                "used_memory_mb": int(parts[3]),
            }
        )
    return tuple(sorted(snapshots, key=lambda item: item["physical_gpu_index"])), {
        key: tuple(value) for key, value in sorted(app_rows.items())
    }


def _select_free_gpu(
    cfg: V3ProjectConfig,
    snapshots: Sequence[Mapping[str, Any]],
    apps_by_uuid: Mapping[str, Sequence[Mapping[str, Any]]],
) -> dict[str, Any] | None:
    cfg.require_hash(cfg.config_hash)
    strategy = str(
        cfg.get(cfg, "models.embedding.remote_fallback.selected_gpu_strategy")
    )
    if strategy != "max_free_memory_then_index":
        raise V3RemoteEmbeddingError("远端 GPU 选择策略漂移")
    reserve = int(
        cfg.get(cfg, "models.embedding.remote_fallback.gpu_reserve_mb")
    )
    eligible = [
        dict(item)
        for item in snapshots
        if not apps_by_uuid.get(str(item["gpu_uuid"]))
        and int(item["memory_free_mb"]) >= reserve
    ]
    if not eligible:
        return None
    return max(
        eligible,
        key=lambda item: (
            int(item["memory_free_mb"]),
            -int(item["physical_gpu_index"]),
        ),
    )


def _gpu_snapshot(
    cfg: V3ProjectConfig,
    *,
    physical_gpu_index: int,
    allow_shared_gpu: bool = False,
) -> dict[str, Any]:
    cfg.require_hash(cfg.config_hash)
    snapshots, apps_by_uuid = _remote_gpu_pool(cfg)
    selected = next(
        (
            dict(item)
            for item in snapshots
            if int(item["physical_gpu_index"]) == physical_gpu_index
        ),
        None,
    )
    if selected is None:
        raise V3RemoteEmbeddingError("指定 RTX5000Pro GPU 不存在")
    foreign = [
        dict(item)
        for item in apps_by_uuid.get(str(selected["gpu_uuid"]), ())
        if int(item["pid"]) != os.getpid()
    ]
    if foreign and not allow_shared_gpu:
        raise V3RemoteEmbeddingError(
            f"RTX5000Pro GPU_BUSY，不叠加他人任务: {foreign}"
        )
    reserve = int(
        cfg.get(cfg, "models.embedding.remote_fallback.gpu_reserve_mb")
    )
    if int(selected["memory_free_mb"]) < reserve:
        raise V3RemoteEmbeddingError("RTX5000Pro 空闲显存低于保留门")
    selected["shared_gpu"] = bool(foreign)
    selected["co_tenant_processes"] = foreign
    return selected


def _model_snapshot(
    cfg: V3ProjectConfig,
    model_cache: Path,
) -> Path:
    embedding = cfg.get(cfg, "models.embedding")
    path = (
        model_cache
        / f"models--{str(embedding['model']).replace('/', '--')}"
        / "snapshots"
        / str(embedding["revision"])
    )
    if not path.is_dir() or not (path / "model.safetensors").is_file():
        raise V3RemoteEmbeddingError(f"冻结模型 snapshot 不完整: {path}")
    return path


def _normalize_vectors(
    cfg: V3ProjectConfig,
    value: np.ndarray,
    *,
    expected_rows: int,
) -> np.ndarray:
    matrix = np.asarray(value, dtype=np.float32)
    dimension = int(cfg.get(cfg, "models.embedding.output_dimension"))
    if matrix.shape != (expected_rows, dimension):
        raise V3RemoteEmbeddingError(
            f"embedding shape 漂移: {matrix.shape} != "
            f"({expected_rows}, {dimension})"
        )
    if not np.isfinite(matrix).all():
        raise V3RemoteEmbeddingError("embedding 含 NaN/Inf")
    norms = np.linalg.norm(matrix.astype(np.float64), axis=1)
    if np.any(norms <= 0):
        raise V3RemoteEmbeddingError("embedding 含零向量")
    result = np.asarray(matrix / norms[:, None], dtype=np.float32)
    final_norms = np.linalg.norm(result.astype(np.float64), axis=1)
    if not np.allclose(final_norms, 1.0, rtol=2e-4, atol=2e-4):
        raise V3RemoteEmbeddingError("embedding L2 normalization 失败")
    return result


def _encode_cuda_adaptive(
    cfg: V3ProjectConfig,
    *,
    model: Any,
    texts: Sequence[str],
) -> tuple[np.ndarray, dict[str, dict[str, int]]]:
    """按冻结 token 上限确定性分桶；长文本用基线 batch，短文本放大到远端上限。"""

    cfg.require_hash(cfg.config_hash)
    values = [_normalize_text(value) for value in texts]
    if not values:
        dimension = int(cfg.get(cfg, "models.embedding.output_dimension"))
        return np.empty((0, dimension), dtype=np.float32), {}
    max_tokens = int(cfg.get(cfg, "models.embedding.max_sequence_tokens"))
    baseline_batch = int(cfg.get(cfg, "models.embedding.batch_size"))
    remote_batch = int(
        cfg.get(cfg, "models.embedding.remote_fallback.batch_size")
    )
    try:
        tokenized = model.tokenizer(
            values,
            add_special_tokens=True,
            truncation=True,
            max_length=max_tokens,
            padding=False,
            return_attention_mask=False,
            return_token_type_ids=False,
        )
        lengths = [len(row) for row in tokenized["input_ids"]]
    except (KeyError, TypeError, ValueError) as exc:
        raise V3RemoteEmbeddingError("远端 tokenizer 长度分桶失败") from exc
    if len(lengths) != len(values) or any(length <= 0 for length in lengths):
        raise V3RemoteEmbeddingError("远端 tokenizer length 合同失败")
    groups: dict[int, list[int]] = defaultdict(list)
    for index, length in enumerate(lengths):
        bucket = min(max_tokens, 1 << (int(length) - 1).bit_length())
        groups[bucket].append(index)
    dimension = int(cfg.get(cfg, "models.embedding.output_dimension"))
    output = np.empty((len(values), dimension), dtype=np.float32)
    plan: dict[str, dict[str, int]] = {}
    attention_budget = baseline_batch * max_tokens * max_tokens
    for bucket in sorted(groups, reverse=True):
        positions = groups[bucket]
        batch_size = max(
            1,
            min(remote_batch, attention_budget // (bucket * bucket)),
        )
        encoded = _normalize_vectors(
            cfg,
            model.encode(
                [values[index] for index in positions],
                batch_size=batch_size,
                show_progress_bar=False,
                convert_to_numpy=True,
                normalize_embeddings=False,
            ),
            expected_rows=len(positions),
        )
        output[np.asarray(positions, dtype=np.int64)] = encoded
        plan[str(bucket)] = {
            "text_count": len(positions),
            "batch_size": int(batch_size),
        }
    return _normalize_vectors(cfg, output, expected_rows=len(values)), plan


def run_remote_worker(
    cfg: V3ProjectConfig,
    *,
    request_path: str | Path,
    result_root: str | Path,
    model_cache: str | Path,
    physical_gpu_index: int,
    allow_shared_gpu: bool = False,
) -> dict[str, Any]:
    """在 RTX5000Pro 上按不可变 shard 生成向量，可安全续跑。"""

    cfg.require_hash(cfg.config_hash)
    visible = os.getenv("CUDA_VISIBLE_DEVICES")
    if visible != str(physical_gpu_index):
        raise V3RemoteEmbeddingError(
            "CUDA_VISIBLE_DEVICES 必须精确等于 physical_gpu_index"
        )
    request_file = Path(request_path)
    payload, records = _validate_request(cfg, request_file)
    gpu = _gpu_snapshot(
        cfg,
        physical_gpu_index=physical_gpu_index,
        allow_shared_gpu=allow_shared_gpu,
    )
    try:
        from importlib.metadata import version

        import torch
        from sentence_transformers import SentenceTransformer
    except ImportError as exc:
        raise V3RemoteEmbeddingError("远端 CUDA embedding 依赖缺失") from exc
    if not torch.cuda.is_available():
        raise V3RemoteEmbeddingError("CUDA 不可用")
    snapshot = _model_snapshot(cfg, Path(model_cache))
    load_started = time.perf_counter()
    model = SentenceTransformer(
        str(snapshot),
        device="cuda:0",
        trust_remote_code=False,
        local_files_only=True,
        truncate_dim=int(cfg.get(cfg, "models.embedding.output_dimension")),
    )
    model.max_seq_length = int(
        cfg.get(cfg, "models.embedding.max_sequence_tokens")
    )
    model.eval()
    load_seconds = time.perf_counter() - load_started
    remote = cfg.get(cfg, "models.embedding.remote_fallback")
    canary_count = min(int(remote["cross_device_canary_count"]), len(records))
    canary_texts = [item["text"] for item in records[:canary_count]]
    first_canary, canary_batch_plan = _encode_cuda_adaptive(
        cfg,
        model=model,
        texts=canary_texts,
    )
    repeat_canary, repeat_batch_plan = _encode_cuda_adaptive(
        cfg,
        model=model,
        texts=canary_texts,
    )
    if repeat_batch_plan != canary_batch_plan:
        raise V3RemoteEmbeddingError("RTX5000Pro canary batch plan 漂移")
    repeat_delta = float(np.max(np.abs(first_canary - repeat_canary)))
    if repeat_delta > float(remote["max_abs_repeat_delta"]):
        raise V3RemoteEmbeddingError("RTX5000Pro repeat delta 越界")
    root = Path(result_root)
    root.mkdir(parents=True, exist_ok=True)
    shard_size = int(payload["shard_text_count"])
    shard_count = int(payload["shard_count"])
    manifests: list[dict[str, Any]] = []
    resumed: list[int] = []
    newly_encoded = 0
    aggregate_batch_plan: Counter[tuple[int, int]] = Counter()
    encode_started = time.perf_counter()
    for shard_index in range(shard_count):
        start = shard_index * shard_size
        end = min(start + shard_size, len(records))
        selected = records[start:end]
        vector_path = root / f"shard_{shard_index:05d}.npz"
        manifest_path = root / f"shard_{shard_index:05d}.json"
        expected_hashes = [item["text_hash"] for item in selected]
        if vector_path.is_file() and manifest_path.is_file():
            existing = _read_json(manifest_path)
            try:
                _verify_self_hash(
                    existing,
                    hash_field="shard_manifest_hash",
                    label="remote shard",
                )
                hashes, vectors = _read_vector_shard(
                    cfg,
                    vector_path,
                    expected_file_hash=str(existing["vector_file_sha256"]),
                )
            except (KeyError, V3RemoteEmbeddingError):
                pass
            else:
                if (
                    existing.get("job_id") == payload["job_id"]
                    and hashes == expected_hashes
                    and existing.get("text_hashes") == expected_hashes
                    and len(vectors) == len(selected)
                ):
                    manifests.append(existing)
                    resumed.append(shard_index)
                    continue
        vectors, shard_batch_plan = _encode_cuda_adaptive(
            cfg,
            model=model,
            texts=[item["text"] for item in selected],
        )
        for bucket, plan in shard_batch_plan.items():
            aggregate_batch_plan[(int(bucket), int(plan["batch_size"]))] += int(
                plan["text_count"]
            )
        buffer = io.BytesIO()
        np.savez_compressed(
            buffer,
            text_hashes=np.asarray(
                [digest.encode("ascii") for digest in expected_hashes],
                dtype="S64",
            ),
            vectors=vectors,
        )
        vector_bytes = buffer.getvalue()
        _atomic_bytes(vector_path, vector_bytes)
        shard_core = {
            "schema_version": SHARD_SCHEMA,
            "job_id": payload["job_id"],
            "shard_index": shard_index,
            "start_row": start,
            "end_row": end,
            "row_count": len(selected),
            "text_hashes": expected_hashes,
            "vector_file": vector_path.name,
            "vector_file_sha256": _hash_bytes(vector_bytes),
        }
        shard = {
            **shard_core,
            "shard_manifest_hash": _hash_json(shard_core),
        }
        _atomic_json(manifest_path, shard)
        manifests.append(shard)
        newly_encoded += len(selected)
    manifests.sort(key=lambda item: int(item["shard_index"]))
    sequence = [
        digest for manifest in manifests for digest in manifest["text_hashes"]
    ]
    runtime = {
        "hostname": platform.node(),
        "python": platform.python_version(),
        "python_executable": sys.executable,
        "torch": str(torch.__version__),
        "cuda": str(torch.version.cuda),
        "sentence_transformers": version("sentence-transformers"),
        "transformers": version("transformers"),
        "numpy": str(np.__version__),
        **gpu,
        "cuda_visible_devices": visible,
        "baseline_batch_size": int(
            cfg.get(cfg, "models.embedding.batch_size")
        ),
        "remote_batch_size_ceiling": int(remote["batch_size"]),
        "adaptive_batch_plan": [
            {
                "token_bucket_ceiling": bucket,
                "batch_size": batch_size,
                "text_count": count,
            }
            for (bucket, batch_size), count in sorted(aggregate_batch_plan.items())
        ],
        "canary_batch_plan": canary_batch_plan,
        "model_load_seconds": load_seconds,
        "encode_seconds": time.perf_counter() - encode_started,
        "max_cuda_memory_allocated_bytes": int(
            torch.cuda.max_memory_allocated()
        ),
        "max_cuda_memory_reserved_bytes": int(
            torch.cuda.max_memory_reserved()
        ),
        "repeat_max_abs_delta": repeat_delta,
        "canary_count": canary_count,
        "resumed_shards": resumed,
        "newly_encoded_rows": newly_encoded,
    }
    result_core = {
        "schema_version": RESULT_SCHEMA,
        "status": "PASS",
        "v3_config_hash": cfg.config_hash,
        "job_id": payload["job_id"],
        "request_file_sha256": _hash_file(request_file),
        "input_payload_hash": payload["input_payload_hash"],
        "dataset_hash": payload["dataset_hash"],
        "migration_manifest_hash": payload["migration_manifest_hash"],
        "backend": "aliyuncs_rtx5000",
        "model": payload["model"],
        "revision": payload["revision"],
        "output_dimension": payload["output_dimension"],
        "dtype": "float32",
        "normalization": "explicit_float32_l2",
        "input_count": len(records),
        "text_hash_sequence_hash": _hash_json(sequence),
        "source_cross_device_canary_hash": payload[
            "source_cross_device_canary_hash"
        ],
        "shards": manifests,
        "runtime": runtime,
        "completed_at": _now(),
    }
    result = {**result_core, "result_hash": _hash_json(result_core)}
    _atomic_json(root / "manifest.json", result)
    return result


def queue_remote_worker(
    cfg: V3ProjectConfig,
    *,
    request_path: str | Path,
    result_root: str | Path,
    model_cache: str | Path,
    poll_seconds: int,
    stable_probes: int,
    max_wait_seconds: int,
) -> dict[str, Any]:
    """CPU-only 等待队列；GPU 连续空闲后才把同一进程切入 worker。"""

    cfg.require_hash(cfg.config_hash)
    if poll_seconds < 10 or stable_probes < 2 or max_wait_seconds < 0:
        raise V3RemoteEmbeddingError("queue 参数必须满足 poll>=10/stable>=2/max_wait>=0")
    request_file = Path(request_path)
    payload, records = _validate_request(cfg, request_file)
    input_count = len(records)
    del records
    _model_snapshot(cfg, Path(model_cache))
    started = time.monotonic()
    stable_index: int | None = None
    stable_count = 0
    while True:
        snapshots, apps_by_uuid = _remote_gpu_pool(cfg)
        selected = _select_free_gpu(cfg, snapshots, apps_by_uuid)
        selected_index = (
            None if selected is None else int(selected["physical_gpu_index"])
        )
        if selected_index is None:
            stable_index = None
            stable_count = 0
        elif selected_index == stable_index:
            stable_count += 1
        else:
            stable_index = selected_index
            stable_count = 1
        waited = int(time.monotonic() - started)
        print(
            _canonical_json(
                {
                    "event": "RTX5000_QUEUE_PROBE",
                    "job_id": payload["job_id"],
                    "input_count": input_count,
                    "selected_gpu": selected_index,
                    "stable_count": stable_count,
                    "stable_probes_required": stable_probes,
                    "waited_seconds": waited,
                }
            ),
            flush=True,
        )
        if selected_index is not None and stable_count >= stable_probes:
            os.environ["CUDA_VISIBLE_DEVICES"] = str(selected_index)
            try:
                return run_remote_worker(
                    cfg,
                    request_path=request_file,
                    result_root=result_root,
                    model_cache=model_cache,
                    physical_gpu_index=selected_index,
                )
            except V3RemoteEmbeddingError as exc:
                if "GPU_BUSY" not in str(exc):
                    raise
                stable_index = None
                stable_count = 0
        if max_wait_seconds and waited >= max_wait_seconds:
            raise V3RemoteEmbeddingError("RTX5000Pro 队列等待超时")
        time.sleep(poll_seconds)


def _read_vector_shard(
    cfg: V3ProjectConfig,
    path: Path,
    *,
    expected_file_hash: str,
) -> tuple[list[str], np.ndarray]:
    if _hash_file(path) != expected_file_hash:
        raise V3RemoteEmbeddingError(f"vector shard 文件哈希失败: {path}")
    try:
        with np.load(path, allow_pickle=False) as archive:
            hashes = [
                value.decode("ascii")
                for value in np.asarray(archive["text_hashes"]).tolist()
            ]
            vectors = np.asarray(archive["vectors"], dtype=np.float32)
    except (KeyError, OSError, ValueError) as exc:
        raise V3RemoteEmbeddingError(f"vector shard 非法: {path}") from exc
    return hashes, _normalize_vectors(cfg, vectors, expected_rows=len(hashes))


def validate_remote_result(
    cfg: V3ProjectConfig,
    *,
    request_path: str | Path,
    result_root: str | Path,
    collect_vectors: bool = True,
) -> tuple[list[str], np.ndarray, dict[str, Any]]:
    """完整校验 request/result/shard，可选返回按 request 顺序排列的向量。"""

    cfg.require_hash(cfg.config_hash)
    request_file = Path(request_path)
    payload, records = _validate_request(cfg, request_file)
    result = _read_json(Path(result_root) / "manifest.json")
    _verify_self_hash(result, hash_field="result_hash", label="remote result")
    expected = {
        "schema_version": RESULT_SCHEMA,
        "status": "PASS",
        "v3_config_hash": cfg.config_hash,
        "job_id": payload["job_id"],
        "request_file_sha256": _hash_file(request_file),
        "input_payload_hash": payload["input_payload_hash"],
        "dataset_hash": payload["dataset_hash"],
        "migration_manifest_hash": payload["migration_manifest_hash"],
        "backend": "aliyuncs_rtx5000",
        "model": payload["model"],
        "revision": payload["revision"],
        "output_dimension": payload["output_dimension"],
        "dtype": "float32",
        "normalization": "explicit_float32_l2",
        "input_count": len(records),
        "source_cross_device_canary_hash": payload[
            "source_cross_device_canary_hash"
        ],
    }
    mismatches = {
        key: (value, result.get(key))
        for key, value in expected.items()
        if result.get(key) != value
    }
    if mismatches:
        raise V3RemoteEmbeddingError(f"remote result 身份漂移: {mismatches}")
    manifests = result.get("shards")
    if not isinstance(manifests, list):
        raise V3RemoteEmbeddingError("remote result shards 必须为数组")
    hashes: list[str] = []
    matrices: list[np.ndarray] = []
    for expected_index, item in enumerate(manifests):
        if not isinstance(item, dict):
            raise V3RemoteEmbeddingError("remote shard manifest 非对象")
        _verify_self_hash(
            item,
            hash_field="shard_manifest_hash",
            label="remote shard",
        )
        if (
            item.get("schema_version") != SHARD_SCHEMA
            or item.get("job_id") != payload["job_id"]
            or int(item.get("shard_index", -1)) != expected_index
        ):
            raise V3RemoteEmbeddingError("remote shard identity 漂移")
        path = Path(result_root) / str(item["vector_file"])
        shard_hashes, vectors = _read_vector_shard(
            cfg,
            path,
            expected_file_hash=str(item["vector_file_sha256"]),
        )
        if (
            shard_hashes != list(item["text_hashes"])
            or len(shard_hashes) != int(item["row_count"])
        ):
            raise V3RemoteEmbeddingError("remote shard 行合同漂移")
        hashes.extend(shard_hashes)
        if collect_vectors:
            matrices.append(vectors)
    expected_hashes = [item["text_hash"] for item in records]
    if hashes != expected_hashes:
        raise V3RemoteEmbeddingError("remote result 文本顺序与 request 不一致")
    if _hash_json(hashes) != result.get("text_hash_sequence_hash"):
        raise V3RemoteEmbeddingError("remote result text hash sequence 失败")
    if collect_vectors:
        matrix = np.concatenate(matrices, axis=0)
        matrix = _normalize_vectors(cfg, matrix, expected_rows=len(hashes))
    else:
        matrix = np.empty(
            (0, int(cfg.get(cfg, "models.embedding.output_dimension"))),
            dtype=np.float32,
        )
    return hashes, matrix, result


class V3RemoteEmbeddingImporter(V3ConfigBound):
    """校验并注册不可变 RTX5000Pro shard，供 content-hash 索引懒加载。"""

    def __init__(self, cfg: V3ProjectConfig) -> None:
        super().__init__(cfg)

    def import_result(
        self,
        cfg: V3ProjectConfig,
        *,
        request_path: str | Path,
        result_root: str | Path,
    ) -> dict[str, Any]:
        self.require_config(cfg)
        request_file = Path(request_path)
        request_manifest = _read_json(
            request_file.with_name("request_manifest.json")
        )
        _verify_self_hash(
            request_manifest,
            hash_field="manifest_hash",
            label="request manifest",
        )
        if (
            request_manifest.get("config_hash") != cfg.config_hash
            or request_manifest.get("input_file_sha256")
            != _hash_file(request_file)
        ):
            raise V3RemoteEmbeddingError("request manifest 身份漂移")
        _, source_canary = _source_cross_device_canary(cfg)
        if source_canary["report_hash"] != request_manifest.get(
            "source_cross_device_canary_hash"
        ):
            raise V3RemoteEmbeddingError("request 未绑定当前冻结 cross-device canary")
        hashes, _, result = validate_remote_result(
            cfg,
            request_path=request_file,
            result_root=result_root,
            collect_vectors=False,
        )
        cache_root = _embedding_cache_root(cfg).resolve()
        result_manifest_path = (Path(result_root) / "manifest.json").resolve()
        try:
            result_manifest_relative_path = result_manifest_path.relative_to(
                cache_root
            )
        except ValueError as exc:
            raise V3RemoteEmbeddingError(
                "remote result manifest 必须位于冻结 formal embedding cache 内"
            ) from exc
        receipt_core = {
            "schema_version": IMPORT_SCHEMA,
            "status": "PASS",
            "config_hash": cfg.config_hash,
            "job_id": result["job_id"],
            "request_manifest_hash": request_manifest["manifest_hash"],
            "request_file_sha256": _hash_file(request_file),
            "remote_result_hash": result["result_hash"],
            "source_cross_device_canary_hash": source_canary["report_hash"],
            "input_count": len(hashes),
            "registered_static_count": len(hashes),
            "result_manifest_relative_path": (
                result_manifest_relative_path.as_posix()
            ),
            "text_hash_sequence_hash": _hash_json(hashes),
            "completed_at": str(result["completed_at"]),
        }
        receipt = {**receipt_core, "receipt_hash": _hash_json(receipt_core)}
        _atomic_json(request_file.with_name("import_receipt.json"), receipt)
        return receipt


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description=__doc__)
    subparsers = parser.add_subparsers(dest="command", required=True)

    prepare = subparsers.add_parser("prepare-static-teacher")
    prepare.add_argument("--config", type=Path, required=True)
    prepare.add_argument("--output-root", type=Path)

    worker = subparsers.add_parser("worker")
    worker.add_argument("--config", type=Path, required=True)
    worker.add_argument("--request", type=Path, required=True)
    worker.add_argument("--result-root", type=Path, required=True)
    worker.add_argument("--model-cache", type=Path, required=True)
    worker.add_argument("--physical-gpu-index", type=int, required=True)
    worker.add_argument(
        "--allow-shared-gpu",
        action="store_true",
        help="显式允许与既有 compute process 共存；仍执行空闲显存保留门",
    )

    queued = subparsers.add_parser("queue-worker")
    queued.add_argument("--config", type=Path, required=True)
    queued.add_argument("--request", type=Path, required=True)
    queued.add_argument("--result-root", type=Path, required=True)
    queued.add_argument("--model-cache", type=Path, required=True)
    queued.add_argument("--poll-seconds", type=int, default=60)
    queued.add_argument("--stable-probes", type=int, default=2)
    queued.add_argument("--max-wait-seconds", type=int, default=172800)

    importer = subparsers.add_parser("import-result")
    importer.add_argument("--config", type=Path, required=True)
    importer.add_argument("--request", type=Path, required=True)
    importer.add_argument("--result-root", type=Path, required=True)
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    args = _parser().parse_args(argv)
    cfg = load_v3_config(None, args.config)
    if args.command == "prepare-static-teacher":
        result = V3StaticTeacherRequestBuilder(cfg).prepare(
            cfg,
            output_root=args.output_root,
        )
    elif args.command == "worker":
        result = run_remote_worker(
            cfg,
            request_path=args.request,
            result_root=args.result_root,
            model_cache=args.model_cache,
            physical_gpu_index=int(args.physical_gpu_index),
            allow_shared_gpu=bool(args.allow_shared_gpu),
        )
    elif args.command == "queue-worker":
        result = queue_remote_worker(
            cfg,
            request_path=args.request,
            result_root=args.result_root,
            model_cache=args.model_cache,
            poll_seconds=int(args.poll_seconds),
            stable_probes=int(args.stable_probes),
            max_wait_seconds=int(args.max_wait_seconds),
        )
    elif args.command == "import-result":
        result = V3RemoteEmbeddingImporter(cfg).import_result(
            cfg,
            request_path=args.request,
            result_root=args.result_root,
        )
    else:  # pragma: no cover - argparse guarantees the choices
        raise V3RemoteEmbeddingError(f"未知命令: {args.command}")
    print(
        json.dumps(
            result,
            ensure_ascii=False,
            sort_keys=True,
            indent=2,
            allow_nan=False,
        )
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
