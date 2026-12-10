from __future__ import annotations

import datetime as dt
import hashlib
import json
import os
import stat
import tarfile
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd
import pyarrow.parquet as pq
import torch
from PIL import Image

RECOVERY = Path(__file__).resolve().parent
DOWNLOAD = RECOVERY / "download"
ARCHIVE = DOWNLOAD / "archive.tar"
UNPACKED = RECOVERY / "unpacked"
EXPECTED_ARCHIVE_BYTES = 7_997_491_200
EXPECTED_ARCHIVE_SHA256 = (
    "935661a5fde16052e17b5ac2a03200fd6578d03f1638bed6e0d0eda719b5646b"
)
EXPECTED_MANIFEST_SHA256 = (
    "e2751beee0d826d0a8c93217c3e8057ab0305c58b79f6e23e90239ae8e686bcf"
)
EXPECTED_SOURCE_FILES = 737
EXPECTED_SOURCE_BYTES = 7_996_249_785
EXPECTED_FORMAL_SHA256 = (
    "3c7c2ed5cbd5ace56954a41cfde113f1fb4c95c9072a938e8b529131027bf4d3"
)
EXPECTED_MODEL_YEARS = tuple(range(2019, 2027))
EXPECTED_FORMAL_MODEL_YEARS = tuple(range(2020, 2027))
EXPECTED_SEEDS = (990203, 3407, 1729, 1447, 42)
EXPECTED_FORMAL_SEEDS = EXPECTED_SEEDS
EXPECTED_SPEC_SHA256 = (
    "8775be24f68dc75ee14d676f80b756c7e1692bef6e3b1b4e60c1c5c4aa75124d"
)
EXPECTED_DRIVER_SHA256 = (
    "b8f03fbaebf3301c88867cbf8249ad5952151258ecb02c92798f5f5375d418d8"
)
EXPECTED_HELPER_SHA256 = (
    "2552686eef5efabcfd0d8a02450424467f5118bd7800a4e775b7d35446124c52"
)
EXPECTED_POLICY_SHA256 = (
    "622bf92a06a4b4dd4bc2ff37080f3bb8488b638a8c703c514f67b0c9b22f8c4a"
)
EXPECTED_GROUP_CONTRACT = (
    "us_abcm_r2_backtest_v12_non_pit_oracle_10d_last_legal_lte_lead_block"
)
EXPECTED_OUTPUT_CONTRACT = (
    "us_abcm_r2_backtest_v13_non_pit_oracle_10d_last_legal_lte_lead_block"
)
EXPECTED_POSITION_AUDIT_VERSION = "us_abcm_position_lifecycle_audit_v4"
EXPECTED_TRADE_AUDIT_VERSION = "us_abcm_trade_event_audit_v1"
EXPECTED_BACKTEST_VARIANT = "NON_PIT_ORACLE_10D_LAST_LEGAL"
EXPECTED_TRAINING_PATH = "weekly"
EXPECTED_TRAINING_VARIANT = "us_abcm_r2_r3_aligned"
EXPECTED_TRAIN_CODE_SHA256 = {
    "train_r1.py": (
        "1083fdd88bd4afa7adbb8a2858f47503776eeef6277b90d290e6dfc293623c73"
    ),
    "factor_r1.py": (
        "843d1c729c757215897c7954352565d264b25f21d0307539e6d542de7f99dff9"
    ),
    "factor.py": (
        "f73c7146dcaf67189635c57b4eea38707951e09dfa3b1bca68a5e089e1ddbd70"
    ),
}
EXPECTED_RUNTIME_CODE_SHA256 = {
    "train_r1.py": (
        "c2549beba45f6401f1ab67717a2d1116a17f03706bf53c1044303cccfe4db541"
    ),
    "factor_r1.py": EXPECTED_TRAIN_CODE_SHA256["factor_r1.py"],
    "factor.py": EXPECTED_TRAIN_CODE_SHA256["factor.py"],
}
EXPECTED_RUNTIME_PATCH = "serving_io_compat_v2"
EXPECTED_RUNTIME_PATCH_SHA256 = (
    "463ddeb822d9686bf41b56bf1071b5c5c03712cb92256f006fea1b7c4135d3f7"
)
EXPECTED_TASK_ARTIFACTS = (
    "nav.parquet",
    "trades.parquet",
    "positions.parquet",
    "execution_events.parquet",
    "execution_audit.json",
    "position_lifecycle_audit.json",
)
EXPECTED_BRANCH_PARQUETS = (
    "processed_score.parquet",
    "summary.parquet",
    "summary_by_year.parquet",
    "group_nav.parquet",
    "long_nav.parquet",
    "long_short_returns.parquet",
    "start_offset_long_nav.parquet",
    "ic_series.parquet",
    "cumulative_ic.parquet",
    "coverage.parquet",
    "drawdown.parquet",
    "barra_correlation.parquet",
    "barra_regression.parquet",
    "autocorrelation.parquet",
    "group_summary.parquet",
    "long_method_summary.parquet",
    "period_labels.parquet",
    "coverage_series.parquet",
)
EXPECTED_BRANCH_JSON = (
    "params.json",
    "warnings.json",
    "runtime_inputs.json",
    "preprocess_lineage.json",
    "leakage_audit.json",
    "factor_quick_check.json",
    "backtest_row.json",
    "run_identity.json",
)
EXPECTED_BRANCH_CHARTS = (
    "long_nav.png",
    "short_nav.png",
    "long_short_nav.png",
    "funnel.png",
    "annual_table_actual.png",
    "annual_table_diff.png",
    "annual_heatmap.png",
    "cumulative_ic.png",
    "groups_nav.png",
    "factor_distribution.png",
    "autocorrelation.png",
)
EXPECTED_BENCHMARK_INDEPENDENT_PARQUETS = (
    "processed_score.parquet",
    "group_nav.parquet",
    "ic_series.parquet",
    "cumulative_ic.parquet",
    "coverage.parquet",
    "coverage_series.parquet",
    "group_summary.parquet",
    "autocorrelation.parquet",
)
EXPECTED_BENCHMARKS = {
    "nasdaq_composite": {
        "slug": "nasdaq_composite",
        "symbol": "^IXIC",
        "role": "index",
        "label": "NASDAQ Composite",
    },
    "soxx_proxy": {
        "slug": "soxx_proxy",
        "symbol": "SOXX",
        "role": "etf_proxy",
        "label": "PHLX Semiconductor/SOX proxy (SOXX ETF)",
    },
}
EXPECTED_QUANTITY_DOMAIN_BLOCKED = {
    # Frozen from the independent remote read of all 40 v8 task audits.
    ("monthly", "group_0", "GMBLZ", "2022-05-02"),
    ("weekly", "group_0", "GMBLZ", "2022-03-21"),
    ("weekly", "group_1", "GMBLZ", "2024-04-08"),
    ("weekly", "group_3", "GMBLZ", "2023-07-31"),
}
CHECKPOINT_MANIFEST_FIELDS = {
    "schema_version",
    "path",
    "variant",
    "model_year",
    "seed",
    "code_sha256",
    "pack_sha256",
    "best_val_r2",
    "best_epoch",
    "initial_warm_start",
    "resume_epoch",
    "previous_checkpoint",
    "previous_checkpoint_sha256",
    "train_asof",
    "label_cutoff",
    "serving_start",
    "serving_end",
    "symbol_universe_asof",
    "eligibility_policy",
    "scaler_path",
    "scaler_sha256",
    "recipe",
}
BACKTEST_RUN_REL = Path(
    "logs/us_abcm_backtest/runs/"
    "20260716T180146Z-non-pit-oracle-10d-last-legal-lte-lead-block-"
    "artifact-gate-v8-5w"
)
BACKTEST_OUTPUT_REL = Path(
    "factor/panyue/us_abcm_research/rounds/r2/"
    "backtests_non_pit_oracle_10d_last_legal/"
    "20260716T180146Z-non-pit-oracle-10d-last-legal-lte-lead-block-"
    "artifact-gate-v8-5w"
)
GPU_RUN_REL = Path("logs/us_abcm_gpu/runs/20260714T084702Z-v9")
CHECKPOINT_REL = Path(
    "factor/panyue/us_abcm_research/rounds/r2/checkpoints/stage1/"
    "us_abcm_r2_r3_aligned"
)
SERVING_REL = Path(
    "factor/panyue/us_abcm_research/rounds/r2/results/stage1_serving/"
    "us_abcm_r2_r3_aligned"
)
FORMAL_REL = Path(
    "factor/panyue/us_abcm_research/rounds/r2/results/formal_factor.parquet"
)
FORMAL_META_REL = Path(
    "factor/panyue/us_abcm_research/rounds/r2/results/formal_factor.meta.json"
)


def utc_now() -> str:
    return dt.datetime.now(dt.UTC).isoformat()


def sha256_path(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        while chunk := handle.read(8 * 1024 * 1024):
            digest.update(chunk)
    return digest.hexdigest()


def atomic_json(path: Path, payload: dict[str, Any]) -> None:
    tmp = path.with_name(f".{path.name}.tmp.{os.getpid()}")
    with tmp.open("w", encoding="utf-8", newline="\n") as handle:
        json.dump(
            payload,
            handle,
            allow_nan=False,
            ensure_ascii=False,
            indent=2,
            sort_keys=True,
        )
        handle.write("\n")
        handle.flush()
        os.fsync(handle.fileno())
    os.replace(tmp, path)


def append_progress(phase: str, **payload: Any) -> None:
    event = {"timestamp_utc": utc_now(), "phase": phase, **payload}
    with (RECOVERY / "verification.progress.jsonl").open(
        "a", encoding="utf-8"
    ) as handle:
        handle.write(
            json.dumps(
                event,
                allow_nan=False,
                ensure_ascii=False,
                sort_keys=True,
            )
            + "\n"
        )
        handle.flush()


def read_json(path: Path) -> dict[str, Any]:
    payload = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(payload, dict):
        raise TypeError(f"JSON root is not an object: {path}")
    return payload


def require_sha256(value: Any, *, field: str) -> str:
    if (
        not isinstance(value, str)
        or len(value) != 64
        or any(char not in "0123456789abcdef" for char in value)
    ):
        raise ValueError(f"malformed SHA256 {field}: {value!r}")
    return value


def source_key(path: Path) -> str:
    return path.as_posix()


def identity_sha256(payload: dict[str, Any]) -> str:
    canonical = json.dumps(
        payload,
        allow_nan=False,
        default=str,
        ensure_ascii=False,
        separators=(",", ":"),
        sort_keys=True,
    ).encode("utf-8")
    return hashlib.sha256(canonical).hexdigest()


def require_embedded_identity(payload: dict[str, Any], *, field: str) -> str:
    recorded = require_sha256(payload.get("identity_sha256"), field=field)
    body = {key: value for key, value in payload.items() if key != "identity_sha256"}
    if recorded != identity_sha256(body):
        raise ValueError(f"embedded identity SHA mismatch: {field}")
    return recorded


def parse_sha_file(path: Path) -> tuple[str, str]:
    line = path.read_text(encoding="utf-8").strip()
    digest, name = line.split("  ", 1)
    if len(digest) != 64:
        raise ValueError(f"invalid SHA file: {path}")
    return digest, name


def validate_member_name(name: str) -> None:
    candidate = Path(name)
    if not name or candidate.is_absolute() or ".." in candidate.parts:
        raise ValueError(f"unsafe archive member: {name!r}")
    if any(char in name for char in ("\n", "\r", "\t", "\\")):
        raise ValueError(f"unsupported archive member: {name!r}")


def verify_sidecars() -> dict[str, Any]:
    if ARCHIVE.stat().st_size != EXPECTED_ARCHIVE_BYTES:
        raise ValueError("archive byte count mismatch")
    archive_sidecar_sha, archive_sidecar_name = parse_sha_file(
        DOWNLOAD / "archive.tar.sha256"
    )
    if archive_sidecar_name != "archive.tar":
        raise ValueError("archive SHA sidecar filename mismatch")
    if archive_sidecar_sha != EXPECTED_ARCHIVE_SHA256:
        raise ValueError("archive SHA sidecar value mismatch")

    manifest_sha, manifest_name = parse_sha_file(DOWNLOAD / "manifest.sha256")
    if manifest_name != "manifest.json":
        raise ValueError("manifest SHA sidecar filename mismatch")
    if manifest_sha != EXPECTED_MANIFEST_SHA256:
        raise ValueError("manifest SHA sidecar value mismatch")
    if sha256_path(DOWNLOAD / "manifest.json") != EXPECTED_MANIFEST_SHA256:
        raise ValueError("manifest local SHA mismatch")

    manifest = json.loads((DOWNLOAD / "manifest.json").read_text(encoding="utf-8"))
    if manifest.get("status") != "PASS":
        raise ValueError("remote manifest is not PASS")
    if manifest.get("file_count") != EXPECTED_SOURCE_FILES:
        raise ValueError("manifest file count mismatch")
    if manifest.get("total_source_bytes") != EXPECTED_SOURCE_BYTES:
        raise ValueError("manifest source bytes mismatch")
    archive_meta = manifest.get("archive")
    if not isinstance(archive_meta, dict):
        raise TypeError("manifest archive field is not an object")
    if archive_meta.get("bytes") != EXPECTED_ARCHIVE_BYTES:
        raise ValueError("manifest archive bytes mismatch")
    if archive_meta.get("sha256") != EXPECTED_ARCHIVE_SHA256:
        raise ValueError("manifest archive SHA mismatch")

    components = manifest.get("components_sha256")
    if not isinstance(components, dict):
        raise TypeError("manifest components_sha256 is not an object")
    required_components = {
        "archive.bytes",
        "archive.tar.sha256",
        "export_artifacts.py",
        "file_count",
        "files.bytes.tsv",
        "files.list",
        "files.nul",
        "files.post_stat.tsv",
        "files.pre_stat.tsv",
        "files.sha256",
        "roots.txt",
        "total_source_bytes",
    }
    if set(components) != required_components:
        raise ValueError("manifest component set is not exact")
    for name, expected_sha in sorted(components.items()):
        validate_member_name(name)
        if Path(name).name != name:
            raise ValueError(f"nested component path rejected: {name}")
        if not isinstance(expected_sha, str) or len(expected_sha) != 64:
            raise ValueError(f"component SHA is malformed: {name}")
        path = DOWNLOAD / name
        if not path.is_file():
            raise FileNotFoundError(path)
        if sha256_path(path) != expected_sha:
            raise ValueError(f"component SHA mismatch: {name}")

    success = json.loads((DOWNLOAD / "_SUCCESS.json").read_text(encoding="utf-8"))
    if success.get("status") != "PASS":
        raise ValueError("remote export success marker is not PASS")
    if success.get("archive_sha256") != EXPECTED_ARCHIVE_SHA256:
        raise ValueError("remote export success archive SHA mismatch")
    if success.get("manifest_sha256") != EXPECTED_MANIFEST_SHA256:
        raise ValueError("remote export success manifest SHA mismatch")
    return manifest


def verify_archive_and_extract() -> list[str]:
    append_progress("archive_hash_started", archive_bytes=EXPECTED_ARCHIVE_BYTES)
    if sha256_path(ARCHIVE) != EXPECTED_ARCHIVE_SHA256:
        raise ValueError("archive local SHA mismatch")
    append_progress("archive_hash_pass")

    expected_members = (DOWNLOAD / "files.list").read_text(
        encoding="utf-8"
    ).splitlines()
    if len(expected_members) != EXPECTED_SOURCE_FILES:
        raise ValueError("files.list count mismatch")
    if expected_members != sorted(expected_members) or len(set(expected_members)) != len(
        expected_members
    ):
        raise ValueError("files.list is not sorted and unique")
    for name in expected_members:
        validate_member_name(name)

    with tarfile.open(ARCHIVE, mode="r:") as archive:
        members = archive.getmembers()
        actual_names = [member.name for member in members]
        if actual_names != expected_members:
            raise ValueError("archive member list differs from files.list")
        for member in members:
            if not member.isfile():
                raise ValueError(f"non-regular archive member: {member.name}")
        if UNPACKED.exists():
            if UNPACKED.is_symlink() or not UNPACKED.is_dir():
                raise ValueError(f"unsafe unpacked path: {UNPACKED}")
            append_progress("extract_reuse_existing")
        else:
            UNPACKED.mkdir(parents=True)
            append_progress("extract_started")
            archive.extractall(path=UNPACKED, members=members, filter="data")
            append_progress("extract_complete")
    return expected_members


def verify_exact_files(expected_members: list[str]) -> dict[str, int]:
    actual_files: list[str] = []
    for path in UNPACKED.rglob("*"):
        info = path.lstat()
        if stat.S_ISLNK(info.st_mode):
            raise ValueError(f"unpacked symlink rejected: {path}")
        if stat.S_ISDIR(info.st_mode):
            continue
        if not stat.S_ISREG(info.st_mode):
            raise ValueError(f"unpacked special file rejected: {path}")
        actual_files.append(path.relative_to(UNPACKED).as_posix())
    actual_files.sort()
    if actual_files != expected_members:
        raise ValueError("unpacked exact file set differs from files.list")

    expected_bytes: dict[str, int] = {}
    byte_lines = (DOWNLOAD / "files.bytes.tsv").read_text(
        encoding="utf-8"
    ).splitlines()
    if len(byte_lines) != EXPECTED_SOURCE_FILES:
        raise ValueError("files.bytes.tsv row count mismatch")
    for line in byte_lines:
        size, name = line.split("\t", 1)
        if name in expected_bytes:
            raise ValueError(f"duplicate files.bytes.tsv path: {name}")
        expected_bytes[name] = int(size)
    if set(expected_bytes) != set(expected_members):
        raise ValueError("files.bytes.tsv set mismatch")
    if sum(expected_bytes.values()) != EXPECTED_SOURCE_BYTES:
        raise ValueError("files.bytes.tsv total bytes mismatch")
    for name in expected_members:
        if (UNPACKED / name).stat().st_size != expected_bytes[name]:
            raise ValueError(f"unpacked byte count mismatch: {name}")
    return expected_bytes


def verify_file_hashes(expected_members: list[str]) -> dict[str, str]:
    expected_sha: dict[str, str] = {}
    sha_lines = (DOWNLOAD / "files.sha256").read_text(
        encoding="utf-8"
    ).splitlines()
    if len(sha_lines) != EXPECTED_SOURCE_FILES:
        raise ValueError("files.sha256 row count mismatch")
    for line in sha_lines:
        digest, name = line.split("  ", 1)
        if name in expected_sha:
            raise ValueError(f"duplicate files.sha256 path: {name}")
        if len(digest) != 64 or any(char not in "0123456789abcdef" for char in digest):
            raise ValueError(f"malformed files.sha256 digest: {name}")
        expected_sha[name] = digest
    if set(expected_sha) != set(expected_members):
        raise ValueError("files.sha256 set mismatch")
    completed_bytes = 0
    total_bytes = sum((UNPACKED / name).stat().st_size for name in expected_members)
    for index, name in enumerate(expected_members, start=1):
        path = UNPACKED / name
        if sha256_path(path) != expected_sha[name]:
            raise ValueError(f"unpacked SHA mismatch: {name}")
        completed_bytes += path.stat().st_size
        if index % 32 == 0 or index == len(expected_members):
            append_progress(
                "file_hash_progress",
                completed_files=index,
                file_count=len(expected_members),
                completed_bytes=completed_bytes,
                total_bytes=total_bytes,
            )
    return expected_sha


def verify_readability(expected_members: list[str]) -> dict[str, int]:
    counts = {
        "json": 0,
        "parquet": 0,
        "png": 0,
        "npz": 0,
        "checkpoint": 0,
    }
    for name in expected_members:
        path = UNPACKED / name
        suffix = path.suffix.lower()
        if suffix == ".json":
            json.loads(path.read_text(encoding="utf-8"))
            counts["json"] += 1
        elif suffix == ".parquet":
            parquet = pq.ParquetFile(path)
            metadata = parquet.metadata
            if metadata is None or metadata.num_rows < 0:
                raise ValueError(f"invalid parquet metadata: {name}")
            decoded_rows = 0
            for batch in parquet.iter_batches(batch_size=1024):
                batch.validate(full=True)
                decoded_rows += batch.num_rows
            if decoded_rows != metadata.num_rows:
                raise ValueError(f"parquet decoded row count mismatch: {name}")
            counts["parquet"] += 1
        elif suffix == ".png":
            with Image.open(path) as image:
                image.verify()
            counts["png"] += 1
        elif suffix == ".npz":
            with np.load(path, allow_pickle=False) as arrays:
                if not arrays.files:
                    raise ValueError(f"empty NPZ archive: {name}")
            counts["npz"] += 1
        elif suffix == ".pt":
            payload = torch.load(path, map_location="cpu", weights_only=True)
            if not isinstance(payload, dict):
                raise TypeError(f"checkpoint root is not a mapping: {name}")
            del payload
            counts["checkpoint"] += 1
    return counts


def require_source_sha(source_sha: dict[str, str], path: Path) -> str:
    key = source_key(path)
    if key not in source_sha:
        raise KeyError(f"source SHA manifest is missing: {key}")
    return source_sha[key]


def verify_backtest_gates(source_sha: dict[str, str]) -> dict[str, Any]:
    run_root = UNPACKED / BACKTEST_RUN_REL
    run_success_rel = BACKTEST_RUN_REL / "_SUCCESS.json"
    run_success = read_json(UNPACKED / run_success_rel)
    expected_root_identity = {
        "status": "PASS",
        "contract_version": EXPECTED_OUTPUT_CONTRACT,
        "backtest_variant": EXPECTED_BACKTEST_VARIANT,
        "non_pit": True,
        "oracle_lead_sessions": 10,
        "oracle_last_legal_enabled": True,
        "scope": "run",
        "mode_scope": "all",
        "output_root": f"/lakebase/panyue/aqh/{BACKTEST_OUTPUT_REL.as_posix()}",
        "execution_policy_sha256": EXPECTED_POLICY_SHA256,
        "execution_helper_sha256": EXPECTED_HELPER_SHA256,
    }
    for field, expected in expected_root_identity.items():
        if run_success.get(field) != expected:
            raise ValueError(
                f"backtest root {field} mismatch: "
                f"{run_success.get(field)!r} != {expected!r}"
            )
    if set(run_success.get("modes", {})) != {"monthly", "weekly"}:
        raise ValueError("backtest root mode set is not exact")
    if (run_root / "master.exitcode").read_text(encoding="utf-8").strip() != "0":
        raise ValueError("backtest master exitcode is not zero")
    if list(run_root.rglob("*FAILED*")):
        raise ValueError("backtest FAILED evidence found")

    output_identity_rel = BACKTEST_OUTPUT_REL / "run_identity.json"
    output_identity = read_json(UNPACKED / output_identity_rel)
    expected_output_identity = {
        "contract_version": EXPECTED_OUTPUT_CONTRACT,
        "backtest_variant": EXPECTED_BACKTEST_VARIANT,
        "non_pit": True,
        "oracle_lead_sessions": 10,
        "oracle_last_legal_enabled": True,
        "run_dir": f"/lakebase/panyue/aqh/{BACKTEST_RUN_REL.as_posix()}",
        "formal_sha256": EXPECTED_FORMAL_SHA256,
        "execution_policy_sha256": EXPECTED_POLICY_SHA256,
        "execution_helper_sha256": EXPECTED_HELPER_SHA256,
        "driver_sha256": EXPECTED_DRIVER_SHA256,
        "spec_sha256": EXPECTED_SPEC_SHA256,
    }
    for field, expected in expected_output_identity.items():
        if output_identity.get(field) != expected:
            raise ValueError(f"backtest output identity {field} mismatch")
    if set(output_identity) != set(expected_output_identity) | {"identity_sha256"}:
        raise ValueError("backtest output identity field set mismatch")
    require_embedded_identity(output_identity, field="backtest.output_identity")

    preflight = read_json(run_root / "preflight.json")
    if preflight.get("status") != "PASS":
        raise ValueError("backtest preflight is not PASS")
    if preflight.get("formal", {}).get("sha256") != EXPECTED_FORMAL_SHA256:
        raise ValueError("backtest preflight formal SHA mismatch")
    expected_preflight_formal = {
        "shape": [1636, 7655],
        "date_start": "2020-01-02",
        "date_end": "2026-07-08",
        "min_finite_cross_section": 4282,
    }
    for field, expected in expected_preflight_formal.items():
        if preflight.get("formal", {}).get(field) != expected:
            raise ValueError(f"backtest preflight formal {field} mismatch")
    if (
        preflight.get("execution_policy", {}).get("identity_sha256")
        != EXPECTED_POLICY_SHA256
    ):
        raise ValueError("backtest preflight policy SHA mismatch")
    if preflight.get("execution_helper_sha256") != EXPECTED_HELPER_SHA256:
        raise ValueError("backtest preflight helper SHA mismatch")
    expected_policy_counts = {
        "exit_commands": 3014,
        "lead_10d_exit_commands": 2257,
        "last_legal_cap_exit_commands": 221,
        "last_legal_fallback_exit_commands": 443,
    }
    for field, expected in expected_policy_counts.items():
        if (
            preflight.get("execution_policy", {}).get("counts", {}).get(field)
            != expected
        ):
            raise ValueError(f"backtest preflight policy count {field} mismatch")
    preprocess = preflight.get("preprocess", {})
    if (
        preprocess.get("duplicate_check") != "PASS"
        or preprocess.get("duplicates") != []
        or preprocess.get("idempotence", {}).get("exact_equal_nan") is not True
        or preprocess.get("idempotence", {}).get("rows_checked") != 1636
    ):
        raise ValueError("backtest preflight MAD→rank idempotence mismatch")
    progress_events = [
        json.loads(line)
        for line in (run_root / "progress.jsonl")
        .read_text(encoding="utf-8")
        .splitlines()
        if line.strip()
    ]
    for mode in ("monthly", "weekly"):
        starts = [
            event
            for event in progress_events
            if event.get("phase") == mode and event.get("event") == "start"
        ]
        if len(starts) != 1:
            raise ValueError(f"{mode} progress start marker is not unique")
        start = starts[0]
        expected_scheduler = {
            "max_workers": 5,
            "max_tasks_per_child": 1,
            "rqalpha_group_tasks": 20,
        }
        for field, expected in expected_scheduler.items():
            if start.get(field) != expected:
                raise ValueError(f"{mode} scheduler {field} mismatch")

    task_root = run_root / "tasks"
    expected_marker_paths = {
        f"{mode}/group_{group}/_SUCCESS.json"
        for mode in ("monthly", "weekly")
        for group in range(20)
    }
    actual_marker_paths = {
        path.relative_to(task_root).as_posix()
        for path in task_root.glob("*/*/_SUCCESS.json")
    }
    if actual_marker_paths != expected_marker_paths:
        raise ValueError("backtest task marker set is not exact 2 modes × 20 groups")

    expected_branch_marker_paths = {
        f"{mode}/benchmarks/_SUCCESS.json"
        for mode in ("monthly", "weekly")
    } | {
        f"{mode}/benchmarks/{slug}/_SUCCESS.json"
        for mode in ("monthly", "weekly")
        for slug in EXPECTED_BENCHMARKS
    }
    output_root = UNPACKED / BACKTEST_OUTPUT_REL
    actual_branch_marker_paths = {
        path.relative_to(output_root).as_posix()
        for path in output_root.rglob("_SUCCESS.json")
    }
    if actual_branch_marker_paths != expected_branch_marker_paths:
        raise ValueError("backtest benchmark marker set is not exact")

    blocked_records: set[tuple[str, str, str, str]] = set()
    mode_task_identities: dict[str, dict[str, Any]] = {}
    for mode in ("monthly", "weekly"):
        task_identities: dict[str, Any] = {}
        for group in range(20):
            label = f"group_{group}"
            task_rel = BACKTEST_RUN_REL / "tasks" / mode / label
            marker_rel = task_rel / "_SUCCESS.json"
            marker = read_json(UNPACKED / marker_rel)
            expected_marker_identity = {
                "status": "PASS",
                "label": label,
                "group_task_contract_version": EXPECTED_GROUP_CONTRACT,
                "execution_policy_sha256": EXPECTED_POLICY_SHA256,
                "execution_helper_sha256": EXPECTED_HELPER_SHA256,
                "driver_sha256": EXPECTED_DRIVER_SHA256,
                "position_lifecycle_audit_version": (
                    EXPECTED_POSITION_AUDIT_VERSION
                ),
                "trade_event_audit_version": EXPECTED_TRADE_AUDIT_VERSION,
                "expected_end_date": "2026-07-08",
            }
            for field, expected in expected_marker_identity.items():
                if marker.get(field) != expected:
                    raise ValueError(
                        f"{mode}/{label} marker {field} mismatch: "
                        f"{marker.get(field)!r} != {expected!r}"
                    )
            require_sha256(marker.get("spec_sha256"), field=f"{mode}/{label}.spec")
            running = read_json(UNPACKED / task_rel / "_RUNNING.json")
            if running != {**marker, "status": "COMPLETED"}:
                raise ValueError(f"{mode}/{label} RUNNING completion marker mismatch")
            artifact_sha = marker.get("artifact_sha256")
            if not isinstance(artifact_sha, dict) or set(artifact_sha) != set(
                EXPECTED_TASK_ARTIFACTS
            ):
                raise ValueError(f"{mode}/{label} artifact SHA set is not exact")
            for filename in EXPECTED_TASK_ARTIFACTS:
                artifact_rel = task_rel / filename
                expected_sha = require_source_sha(source_sha, artifact_rel)
                if artifact_sha.get(filename) != expected_sha:
                    raise ValueError(
                        f"{mode}/{label} artifact SHA mismatch: {filename}"
                    )

            execution = read_json(UNPACKED / task_rel / "execution_audit.json")
            position = read_json(
                UNPACKED / task_rel / "position_lifecycle_audit.json"
            )
            execution_identity = {
                "status": "PASS",
                "label": label,
                "spec_sha256": marker["spec_sha256"],
                "execution_policy_sha256": EXPECTED_POLICY_SHA256,
                "execution_helper_sha256": EXPECTED_HELPER_SHA256,
                "driver_sha256": EXPECTED_DRIVER_SHA256,
                "position_lifecycle_audit_version": (
                    EXPECTED_POSITION_AUDIT_VERSION
                ),
                "trade_event_audit_version": EXPECTED_TRADE_AUDIT_VERSION,
            }
            for field, expected in execution_identity.items():
                if execution.get(field) != expected:
                    raise ValueError(
                        f"{mode}/{label} execution audit {field} mismatch"
                    )
            if execution.get("pending_liquidations") != {}:
                raise ValueError(f"{mode}/{label} has pending liquidations")
            expected_execution_fields = {
                "round_lot": 1,
                "single_side_cost": 0.0015,
                "order_api": "order_shares",
                "minimum_trade_volume": 1,
                "integer_trade_quantity_gate": "PASS",
                "trade_event_quantity_gate": "PASS",
                "proportional_cost_gate": "PASS",
                "no_stale_refund_gate": "PASS",
                "sys_accounts": {
                    "auto_switch_order_value": False,
                    "cash_return_by_stock_delisted": False,
                },
            }
            for field, expected in expected_execution_fields.items():
                if execution.get(field) != expected:
                    raise ValueError(
                        f"{mode}/{label} execution field mismatch: {field}"
                    )
            execution_blocked = execution.get("quantity_domain_blocked")
            position_blocked = position.get("quantity_domain_blocked")
            if not isinstance(execution_blocked, dict) or (
                execution_blocked != position_blocked
            ):
                raise ValueError(
                    f"{mode}/{label} quantity-domain lineage mismatch"
                )
            for symbol, date_text in execution_blocked.items():
                blocked_records.add((mode, label, str(symbol), str(date_text)))

            expected_empty_fields: dict[str, Any] = {
                "failure_reasons": [],
                "pending_liquidations": {},
                "missing_exit_triggered": [],
                "unexpected_exit_triggered": [],
                "terminal_forbidden_holdings": {},
                "terminal_untradeable_holdings": {},
                "post_exit_buys": [],
                "post_block_buys": [],
                "trade_position_discrepancies": [],
            }
            if position.get("status") != "PASS":
                raise ValueError(f"{mode}/{label} position lifecycle is not PASS")
            if position.get("version") != EXPECTED_POSITION_AUDIT_VERSION:
                raise ValueError(f"{mode}/{label} position lifecycle version mismatch")
            if position.get("execution_policy_sha256") != EXPECTED_POLICY_SHA256:
                raise ValueError(f"{mode}/{label} position policy SHA mismatch")
            for field, expected in expected_empty_fields.items():
                if position.get(field) != expected:
                    raise ValueError(
                        f"{mode}/{label} non-zero lifecycle field: {field}"
                    )
            gates = position.get("gates")
            if not isinstance(gates, dict) or not gates or set(gates.values()) != {
                "PASS"
            }:
                raise ValueError(f"{mode}/{label} lifecycle sub-gate is not PASS")
            position_identity_sha = require_sha256(
                position.get("identity_sha256"),
                field=f"{mode}/{label}.position_identity",
            )
            if execution.get("position_lifecycle_audit_sha256") != (
                position_identity_sha
            ):
                raise ValueError(
                    f"{mode}/{label} execution/position audit SHA mismatch"
                )
            require_embedded_identity(
                position, field=f"{mode}/{label}.position_audit"
            )
            trade_audit = execution.get("trade_event_audit")
            if not isinstance(trade_audit, dict) or trade_audit.get("status") != "PASS":
                raise ValueError(f"{mode}/{label} trade/event audit is not PASS")
            trade_identity_sha = require_sha256(
                trade_audit.get("identity_sha256"),
                field=f"{mode}/{label}.trade_identity",
            )
            if execution.get("trade_event_audit_sha256") != trade_identity_sha:
                raise ValueError(f"{mode}/{label} trade/event audit SHA mismatch")
            expected_trade_empty = {
                "failure_reasons": [],
                "events_only_order_ids": [],
                "trades_only_order_ids": [],
                "symbol_mismatches": [],
                "quantity_mismatches": [],
                "cost_mismatches": [],
            }
            for field, expected in expected_trade_empty.items():
                if trade_audit.get(field) != expected:
                    raise ValueError(
                        f"{mode}/{label} non-zero trade field: {field}"
                    )
            require_embedded_identity(
                trade_audit, field=f"{mode}/{label}.trade_audit"
            )

            task_identities[label] = {
                "spec_sha256": marker["spec_sha256"],
                "execution_policy_sha256": marker["execution_policy_sha256"],
                "artifact_sha256": marker["artifact_sha256"],
                "marker_sha256": require_source_sha(source_sha, marker_rel),
                "rows": marker["nav_rows"],
            }
        mode_task_identities[mode] = task_identities

    if blocked_records != EXPECTED_QUANTITY_DOMAIN_BLOCKED:
        raise ValueError(
            "quantity_domain_blocked exact set mismatch: "
            f"{sorted(blocked_records)}"
        )

    for mode in ("monthly", "weekly"):
        benchmark_root_rel = BACKTEST_OUTPUT_REL / mode / "benchmarks"
        branch_payloads: dict[str, dict[str, Any]] = {}
        for slug, benchmark in EXPECTED_BENCHMARKS.items():
            branch_rel = benchmark_root_rel / slug / "_SUCCESS.json"
            branch = read_json(UNPACKED / branch_rel)
            if branch.get("status") != "PASS" or branch.get("mode") != mode:
                raise ValueError(f"{mode}/{slug} branch is not PASS")
            if branch.get("benchmark") != benchmark:
                raise ValueError(f"{mode}/{slug} benchmark identity mismatch")
            if branch.get("rqalpha_group_tasks") != 20:
                raise ValueError(f"{mode}/{slug} task count is not 20")
            if branch.get("task_markers") != mode_task_identities[mode]:
                raise ValueError(f"{mode}/{slug} task marker lineage mismatch")
            require_sha256(
                branch.get("identity_sha256"), field=f"{mode}/{slug}.identity"
            )
            branch_root_rel = benchmark_root_rel / slug
            artifact_sha = branch.get("artifact_sha256")
            if not isinstance(artifact_sha, dict) or set(artifact_sha) != set(
                EXPECTED_BRANCH_PARQUETS
            ):
                raise ValueError(f"{mode}/{slug} parquet SHA set mismatch")
            for filename in EXPECTED_BRANCH_PARQUETS:
                if artifact_sha[filename] != require_source_sha(
                    source_sha, branch_root_rel / filename
                ):
                    raise ValueError(
                        f"{mode}/{slug} parquet SHA mismatch: {filename}"
                    )
            content_sha = branch.get("artifact_content_sha256")
            if not isinstance(content_sha, dict) or set(content_sha) != set(
                EXPECTED_BRANCH_PARQUETS
            ):
                raise ValueError(f"{mode}/{slug} content SHA set mismatch")
            for filename, digest in content_sha.items():
                require_sha256(digest, field=f"{mode}/{slug}.content.{filename}")
            for filename in EXPECTED_BRANCH_JSON:
                payload = json.loads(
                    (UNPACKED / branch_root_rel / filename).read_text(
                        encoding="utf-8"
                    )
                )
                expected_type = list if filename == "warnings.json" else dict
                if not isinstance(payload, expected_type):
                    raise TypeError(f"{mode}/{slug} JSON root mismatch: {filename}")
            if not (UNPACKED / branch_root_rel / "FACTOR_REPORT.md").is_file():
                raise FileNotFoundError(
                    UNPACKED / branch_root_rel / "FACTOR_REPORT.md"
                )
            for filename in EXPECTED_BRANCH_CHARTS:
                if not (UNPACKED / branch_root_rel / "charts" / filename).is_file():
                    raise FileNotFoundError(
                        UNPACKED / branch_root_rel / "charts" / filename
                    )
            branch_identity = read_json(
                UNPACKED / branch_root_rel / "run_identity.json"
            )
            require_embedded_identity(
                branch_identity, field=f"{mode}/{slug}.run_identity"
            )
            if branch_identity.get("identity_sha256") != branch.get(
                "identity_sha256"
            ):
                raise ValueError(f"{mode}/{slug} branch identity lineage mismatch")
            branch_payloads[slug] = branch

        aggregate_rel = benchmark_root_rel / "_SUCCESS.json"
        aggregate = read_json(UNPACKED / aggregate_rel)
        aggregate_identity = {
            "status": "PASS",
            "mode": mode,
            "contract_version": EXPECTED_OUTPUT_CONTRACT,
            "backtest_variant": EXPECTED_BACKTEST_VARIANT,
            "non_pit": True,
            "benchmark_slugs": sorted(EXPECTED_BENCHMARKS),
            "rqalpha_group_tasks": 20,
            "shared_task_markers": mode_task_identities[mode],
            "branches": branch_payloads,
        }
        for field, expected in aggregate_identity.items():
            if aggregate.get(field) != expected:
                raise ValueError(f"{mode} aggregate {field} mismatch")
        require_sha256(aggregate.get("identity_sha256"), field=f"{mode}.identity")
        aggregate_hash_payload = {
            "contract_version": EXPECTED_OUTPUT_CONTRACT,
            "backtest_variant": EXPECTED_BACKTEST_VARIANT,
            "non_pit": True,
            "mode": mode,
            "branches": {
                slug: branch_payloads[slug]["identity_sha256"]
                for slug in sorted(EXPECTED_BENCHMARKS)
            },
        }
        if aggregate["identity_sha256"] != identity_sha256(
            aggregate_hash_payload
        ):
            raise ValueError(f"{mode} aggregate identity SHA mismatch")
        expected_independent = {
            filename: branch_payloads["nasdaq_composite"][
                "artifact_content_sha256"
            ][filename]
            for filename in EXPECTED_BENCHMARK_INDEPENDENT_PARQUETS
        }
        if aggregate.get("benchmark_independent_sha256") != expected_independent:
            raise ValueError(f"{mode} benchmark-independent SHA mismatch")
        for filename in EXPECTED_BENCHMARK_INDEPENDENT_PARQUETS:
            left = branch_payloads["nasdaq_composite"][
                "artifact_content_sha256"
            ][filename]
            right = branch_payloads["soxx_proxy"]["artifact_content_sha256"][
                filename
            ]
            if left != right:
                raise ValueError(
                    f"{mode} benchmark-independent content drift: {filename}"
                )
        if run_success["modes"].get(mode) != aggregate:
            raise ValueError(f"root/{mode} aggregate payload mismatch")

    return {
        "root_marker_sha256": require_source_sha(source_sha, run_success_rel),
        "task_markers": len(expected_marker_paths),
        "benchmark_markers": len(expected_branch_marker_paths),
        "quantity_domain_blocked": [
            {
                "mode": mode,
                "label": label,
                "symbol": symbol,
                "blocked_from": blocked_from,
            }
            for mode, label, symbol, blocked_from in sorted(blocked_records)
        ],
    }


def verify_training_and_inference_gates(
    source_sha: dict[str, str],
) -> dict[str, Any]:
    checkpoint_root = UNPACKED / CHECKPOINT_REL
    expected_checkpoint_names = {
        f"{year}/seed_{seed}.pt"
        for year in EXPECTED_MODEL_YEARS
        for seed in EXPECTED_SEEDS
    }
    expected_lock_names = {
        f"{year}/seed_{seed}.owner.lock"
        for year in EXPECTED_MODEL_YEARS
        for seed in EXPECTED_SEEDS
    }
    actual_checkpoint_names = {
        path.relative_to(checkpoint_root).as_posix()
        for path in checkpoint_root.glob("*/*.pt")
        if not path.name.endswith(".resume.pt")
    }
    actual_lock_names = {
        path.relative_to(checkpoint_root).as_posix()
        for path in checkpoint_root.glob("*/*.lock")
    }
    if actual_checkpoint_names != expected_checkpoint_names:
        raise ValueError("checkpoint year × seed set is not exact 8 × 5")
    if actual_lock_names != expected_lock_names:
        raise ValueError("checkpoint owner-lock set is not exact 8 × 5")
    if list(checkpoint_root.rglob("*.resume.pt")):
        raise ValueError("resume checkpoint remains in formal checkpoint tree")

    pack_sha_values: set[str] = set()
    scaler_sha_values: set[str] = set()
    state_signature: tuple[tuple[str, tuple[int, ...], str], ...] | None = None
    checkpoint_manifests: dict[tuple[int, int], dict[str, Any]] = {}
    for year in EXPECTED_MODEL_YEARS:
        for seed in EXPECTED_SEEDS:
            checkpoint_rel = CHECKPOINT_REL / str(year) / f"seed_{seed}.pt"
            checkpoint_path = UNPACKED / checkpoint_rel
            payload = torch.load(
                checkpoint_path,
                map_location="cpu",
                weights_only=True,
            )
            if not isinstance(payload, dict) or set(payload) != {
                "manifest",
                "state_dict",
            }:
                raise ValueError(f"checkpoint payload set mismatch: {checkpoint_rel}")
            manifest = payload["manifest"]
            state_dict = payload["state_dict"]
            if not isinstance(manifest, dict) or set(manifest) != (
                CHECKPOINT_MANIFEST_FIELDS
            ):
                raise ValueError(f"checkpoint manifest set mismatch: {checkpoint_rel}")
            if not isinstance(state_dict, dict) or not state_dict:
                raise ValueError(f"checkpoint state_dict is empty: {checkpoint_rel}")
            current_signature: list[tuple[str, tuple[int, ...], str]] = []
            for name, tensor in state_dict.items():
                if not isinstance(name, str) or not isinstance(tensor, torch.Tensor):
                    raise TypeError(
                        f"checkpoint state_dict entry is invalid: {checkpoint_rel}"
                    )
                current_signature.append(
                    (name, tuple(int(size) for size in tensor.shape), str(tensor.dtype))
                )
            frozen_signature = tuple(current_signature)
            if state_signature is None:
                state_signature = frozen_signature
            elif frozen_signature != state_signature:
                raise ValueError(
                    f"checkpoint state_dict signature mismatch: {checkpoint_rel}"
                )
            identity = (
                manifest.get("schema_version"),
                manifest.get("path"),
                manifest.get("variant"),
                manifest.get("model_year"),
                manifest.get("seed"),
            )
            expected_identity = (
                2,
                EXPECTED_TRAINING_PATH,
                EXPECTED_TRAINING_VARIANT,
                year,
                seed,
            )
            if identity != expected_identity:
                raise ValueError(f"checkpoint identity mismatch: {checkpoint_rel}")
            resume_epoch = manifest.get("resume_epoch")
            if resume_epoch is not None and (
                isinstance(resume_epoch, bool)
                or not isinstance(resume_epoch, int)
                or resume_epoch < 1
            ):
                raise ValueError(f"checkpoint resume_epoch is invalid: {checkpoint_rel}")
            if not np.isfinite(float(manifest["best_val_r2"])) or int(
                manifest["best_epoch"]
            ) < 1:
                raise ValueError(f"checkpoint best metric is invalid: {checkpoint_rel}")
            if not isinstance(manifest["recipe"], str) or not manifest[
                "recipe"
            ].strip():
                raise ValueError(f"checkpoint recipe is empty: {checkpoint_rel}")
            if manifest["code_sha256"] != EXPECTED_TRAIN_CODE_SHA256:
                raise ValueError(f"checkpoint training-code SHA mismatch: {checkpoint_rel}")
            pack_sha_values.add(
                require_sha256(
                    manifest["pack_sha256"], field=f"{checkpoint_rel}.pack"
                )
            )
            scaler_sha_values.add(
                require_sha256(
                    manifest["scaler_sha256"], field=f"{checkpoint_rel}.scaler"
                )
            )
            if manifest["eligibility_policy"] != (
                "train=finite(y_neu_knn240)&feat_day_available; "
                "serving=feat_day_available only"
            ):
                raise ValueError(
                    f"checkpoint eligibility policy mismatch: {checkpoint_rel}"
                )
            if manifest["scaler_path"] != (
                "factor/panyue/us_abcm_research/rounds/r2/cache/"
                "pack_us_abcm_r2_r3_aligned.pt"
            ):
                raise ValueError(f"checkpoint scaler path mismatch: {checkpoint_rel}")
            label_cutoff = pd.Timestamp(manifest["label_cutoff"])
            train_asof = pd.Timestamp(manifest["train_asof"])
            serving_start = pd.Timestamp(manifest["serving_start"])
            serving_end = pd.Timestamp(manifest["serving_end"])
            universe_asof = pd.Timestamp(manifest["symbol_universe_asof"])
            if not (
                label_cutoff
                <= train_asof
                < serving_start
                <= serving_end
                <= universe_asof
            ):
                raise ValueError(f"checkpoint PIT dates are invalid: {checkpoint_rel}")
            if (
                serving_start != pd.Timestamp(f"{year}-01-01")
                or serving_end.year != year
                or universe_asof != pd.Timestamp("2026-07-08")
            ):
                raise ValueError(f"checkpoint serving year mismatch: {checkpoint_rel}")
            if year == EXPECTED_MODEL_YEARS[0]:
                if (
                    manifest["initial_warm_start"] != "cold-start@2019"
                    or manifest["previous_checkpoint"] is not None
                    or manifest["previous_checkpoint_sha256"] is not None
                ):
                    raise ValueError(f"2019 checkpoint is not cold-start: {checkpoint_rel}")
            else:
                previous_name = f"{year - 1}/seed_{seed}.pt"
                previous_rel = CHECKPOINT_REL / previous_name
                if manifest["previous_checkpoint"] != previous_name:
                    raise ValueError(
                        f"checkpoint previous path mismatch: {checkpoint_rel}"
                    )
                if manifest["previous_checkpoint_sha256"] != require_source_sha(
                    source_sha, previous_rel
                ):
                    raise ValueError(
                        f"checkpoint previous SHA mismatch: {checkpoint_rel}"
                    )
                warm_start = manifest["initial_warm_start"]
                if not isinstance(warm_start, str) or not warm_start.startswith(
                    f"warm-start←seed_{seed}.pt("
                ):
                    raise ValueError(
                        f"checkpoint warm-start lineage mismatch: {checkpoint_rel}"
                    )
            checkpoint_manifests[(year, seed)] = manifest
            del payload, state_dict
    if len(pack_sha_values) != 1 or len(scaler_sha_values) != 1:
        raise ValueError("checkpoint pack/scaler identity is not singular")

    serving_root = UNPACKED / SERVING_REL
    expected_score_names = {
        f"{year}/seed_{seed}_score.parquet"
        for year in EXPECTED_MODEL_YEARS
        for seed in EXPECTED_SEEDS
    }
    expected_weak_names = {
        f"{year}/seed_{seed}_weak.npz"
        for year in EXPECTED_MODEL_YEARS
        for seed in EXPECTED_SEEDS
    }
    expected_meta_names = {
        f"{year}/seed_{seed}_meta.json"
        for year in EXPECTED_MODEL_YEARS
        for seed in EXPECTED_SEEDS
    }
    actual_score_names = {
        path.relative_to(serving_root).as_posix()
        for path in serving_root.glob("*/*_score.parquet")
    }
    actual_weak_names = {
        path.relative_to(serving_root).as_posix()
        for path in serving_root.glob("*/*_weak.npz")
    }
    actual_meta_names = {
        path.relative_to(serving_root).as_posix()
        for path in serving_root.glob("*/*_meta.json")
    }
    if (
        actual_score_names != expected_score_names
        or actual_weak_names != expected_weak_names
        or actual_meta_names != expected_meta_names
    ):
        raise ValueError("serving year × seed artifact set is not exact")

    checkpoint_pack_sha = next(iter(pack_sha_values))
    serving_meta_sha: dict[tuple[int, int], str] = {}
    serving_columns: pd.Index | None = None
    formal_year_sums: dict[int, pd.DataFrame] = {}
    for year in EXPECTED_MODEL_YEARS:
        for seed in EXPECTED_SEEDS:
            score_rel = SERVING_REL / str(year) / f"seed_{seed}_score.parquet"
            weak_rel = SERVING_REL / str(year) / f"seed_{seed}_weak.npz"
            meta_rel = SERVING_REL / str(year) / f"seed_{seed}_meta.json"
            meta = read_json(UNPACKED / meta_rel)
            expected_meta = {
                "schema_version": 2,
                "path": EXPECTED_TRAINING_PATH,
                "variant": EXPECTED_TRAINING_VARIANT,
                "model_year": year,
                "seed": seed,
                "code_sha256": EXPECTED_TRAIN_CODE_SHA256,
                "pack_sha256": checkpoint_pack_sha,
                "checkpoint_sha256": require_source_sha(
                    source_sha,
                    CHECKPOINT_REL / str(year) / f"seed_{seed}.pt",
                ),
                "score_sha256": require_source_sha(source_sha, score_rel),
                "weak_sha256": require_source_sha(source_sha, weak_rel),
                "symbols": 7655,
                "eligibility_policy": (
                    "feature_eligibility only; no forward label/KNN gate"
                ),
                "runtime_patch": EXPECTED_RUNTIME_PATCH,
                "runtime_patch_sha256": EXPECTED_RUNTIME_PATCH_SHA256,
                "runtime_code_sha256": EXPECTED_RUNTIME_CODE_SHA256,
            }
            for field, expected in expected_meta.items():
                if meta.get(field) != expected:
                    raise ValueError(
                        f"serving {year}/{seed} {field} mismatch"
                    )
            if set(meta) != set(expected_meta) | {"dates_start", "dates_end"}:
                raise ValueError(f"serving {year}/{seed} meta field set mismatch")
            dates_start = pd.Timestamp(meta.get("dates_start"))
            dates_end = pd.Timestamp(meta.get("dates_end"))
            if (
                dates_start.year != year
                or dates_end.year != year
                or dates_start > dates_end
            ):
                raise ValueError(f"serving {year}/{seed} date range mismatch")
            if pd.Timestamp(
                checkpoint_manifests[(year, seed)]["serving_end"]
            ) != dates_end:
                raise ValueError(
                    f"checkpoint/serving end-date mismatch: {year}/{seed}"
                )

            score = pd.read_parquet(UNPACKED / score_rel)
            if (
                not isinstance(score.index, pd.DatetimeIndex)
                or score.index.has_duplicates
                or not score.index.is_monotonic_increasing
                or score.index.tz is not None
                or score.columns.has_duplicates
                or len(score.columns) != 7655
            ):
                raise ValueError(f"serving score axes are invalid: {year}/{seed}")
            if (
                str(score.index[0].date()) != meta["dates_start"]
                or str(score.index[-1].date()) != meta["dates_end"]
            ):
                raise ValueError(f"serving score/meta dates mismatch: {year}/{seed}")
            if np.isinf(score.to_numpy(copy=False)).any():
                raise ValueError(f"serving score contains infinity: {year}/{seed}")
            if serving_columns is None:
                serving_columns = score.columns.copy()
            elif not score.columns.equals(serving_columns):
                raise ValueError(f"serving symbol axis mismatch: {year}/{seed}")

            expected_weak_fields = {
                "weak",
                "dates",
                "symbols",
                "alpha_dim",
                "risk_dim",
                "path",
                "variant",
                "year",
                "seed",
                "code_sha256_json",
                "pack_sha256",
                "checkpoint_sha256",
                "runtime_patch",
                "runtime_patch_sha256",
                "runtime_code_sha256_json",
            }
            with np.load(UNPACKED / weak_rel, allow_pickle=False) as weak:
                if set(weak.files) != expected_weak_fields:
                    raise ValueError(f"serving weak field set mismatch: {year}/{seed}")
                weak_identity = {
                    "path": str(weak["path"].item()),
                    "variant": str(weak["variant"].item()),
                    "year": int(weak["year"].item()),
                    "seed": int(weak["seed"].item()),
                    "code_sha256": json.loads(
                        str(weak["code_sha256_json"].item())
                    ),
                    "pack_sha256": str(weak["pack_sha256"].item()),
                    "checkpoint_sha256": str(
                        weak["checkpoint_sha256"].item()
                    ),
                    "runtime_patch": str(weak["runtime_patch"].item()),
                    "runtime_patch_sha256": str(
                        weak["runtime_patch_sha256"].item()
                    ),
                    "runtime_code_sha256": json.loads(
                        str(weak["runtime_code_sha256_json"].item())
                    ),
                }
                expected_weak_identity = {
                    "path": EXPECTED_TRAINING_PATH,
                    "variant": EXPECTED_TRAINING_VARIANT,
                    "year": year,
                    "seed": seed,
                    "code_sha256": EXPECTED_TRAIN_CODE_SHA256,
                    "pack_sha256": checkpoint_pack_sha,
                    "checkpoint_sha256": expected_meta["checkpoint_sha256"],
                    "runtime_patch": EXPECTED_RUNTIME_PATCH,
                    "runtime_patch_sha256": EXPECTED_RUNTIME_PATCH_SHA256,
                    "runtime_code_sha256": EXPECTED_RUNTIME_CODE_SHA256,
                }
                if weak_identity != expected_weak_identity:
                    raise ValueError(f"serving weak identity mismatch: {year}/{seed}")
                if (
                    int(weak["alpha_dim"].item()),
                    int(weak["risk_dim"].item()),
                ) != (16, 16):
                    raise ValueError(f"serving weak dimensions mismatch: {year}/{seed}")
                weak_values = np.asarray(weak["weak"])
                if weak_values.shape != score.shape + (32,):
                    raise ValueError(f"serving weak shape mismatch: {year}/{seed}")
                score_finite = np.isfinite(score.to_numpy(copy=False))
                alpha_mean = np.empty(score.shape, dtype=weak_values.dtype)
                for start in range(0, weak_values.shape[0], 16):
                    stop = min(start + 16, weak_values.shape[0])
                    weak_chunk = weak_values[start:stop]
                    expected_chunk_finite = np.broadcast_to(
                        score_finite[start:stop, :, None], weak_chunk.shape
                    )
                    if np.isinf(weak_chunk).any() or not np.array_equal(
                        np.isfinite(weak_chunk), expected_chunk_finite
                    ):
                        raise ValueError(
                            f"serving weak finite mask mismatch: {year}/{seed}"
                        )
                    alpha_mean[start:stop] = weak_chunk[:, :, :16].mean(axis=2)
                expected_dates = score.index.strftime("%Y%m%d").to_numpy()
                if not np.array_equal(
                    np.asarray(weak["dates"]).astype(str), expected_dates
                ):
                    raise ValueError(f"serving weak date axis mismatch: {year}/{seed}")
                if not pd.Index(np.asarray(weak["symbols"]).astype(str)).equals(
                    score.columns
                ):
                    raise ValueError(f"serving weak symbol axis mismatch: {year}/{seed}")
                np.testing.assert_allclose(
                    score.to_numpy(copy=False),
                    alpha_mean,
                    rtol=1e-5,
                    atol=1e-6,
                    equal_nan=True,
                )
                del alpha_mean, weak_values

            if year in EXPECTED_FORMAL_MODEL_YEARS:
                if year not in formal_year_sums:
                    formal_year_sums[year] = score.copy()
                else:
                    formal_year_sums[year] = formal_year_sums[year] + score
            serving_meta_sha[(year, seed)] = require_source_sha(
                source_sha, meta_rel
            )
            del score

    formal_rel_sha = require_source_sha(source_sha, FORMAL_REL)
    if formal_rel_sha != EXPECTED_FORMAL_SHA256:
        raise ValueError("formal factor source SHA mismatch")
    formal = pd.read_parquet(UNPACKED / FORMAL_REL)
    if formal.shape != (1636, 7655):
        raise ValueError(f"formal factor shape mismatch: {formal.shape}")
    if (
        not isinstance(formal.index, pd.DatetimeIndex)
        or formal.index.has_duplicates
        or not formal.index.is_monotonic_increasing
        or formal.index.tz is not None
        or formal.columns.has_duplicates
    ):
        raise ValueError("formal factor axes are invalid")
    if serving_columns is None or not formal.columns.equals(serving_columns):
        raise ValueError("formal/serving symbol axis mismatch")
    if (
        formal.index[0] != pd.Timestamp("2020-01-02")
        or formal.index[-1] != pd.Timestamp("2026-07-08")
    ):
        raise ValueError("formal factor date range mismatch")
    if np.isinf(formal.to_numpy(copy=False)).any():
        raise ValueError("formal factor contains infinity")
    formal_recomputed = pd.concat(
        [
            formal_year_sums[year] / len(EXPECTED_FORMAL_SEEDS)
            for year in EXPECTED_FORMAL_MODEL_YEARS
        ]
    ).sort_index()
    pd.testing.assert_frame_equal(formal, formal_recomputed, check_exact=True)

    formal_meta = read_json(UNPACKED / FORMAL_META_REL)
    expected_formal_identity = {
        "schema_version": 2,
        "path": EXPECTED_TRAINING_PATH,
        "variant": EXPECTED_TRAINING_VARIANT,
        "model_years": list(EXPECTED_FORMAL_MODEL_YEARS),
        "seeds": list(EXPECTED_FORMAL_SEEDS),
        "code_sha256": EXPECTED_TRAIN_CODE_SHA256,
        "pack_sha256": checkpoint_pack_sha,
        "formal_sha256": EXPECTED_FORMAL_SHA256,
        "start": "2020-01-02",
        "end": "2026-07-08",
        "aggregation": "exact five-seed arithmetic mean",
        "runtime_patch": EXPECTED_RUNTIME_PATCH,
        "runtime_patch_sha256": EXPECTED_RUNTIME_PATCH_SHA256,
        "runtime_code_sha256": EXPECTED_RUNTIME_CODE_SHA256,
    }
    for field, expected in expected_formal_identity.items():
        if formal_meta.get(field) != expected:
            raise ValueError(f"formal meta {field} mismatch")
    if set(formal_meta) != set(expected_formal_identity) | {
        "serving_meta_sha256"
    }:
        raise ValueError("formal meta field set mismatch")
    recorded_meta_sha = formal_meta.get("serving_meta_sha256")
    expected_meta_sha = {
        str(year): {
            str(seed): serving_meta_sha[(year, seed)]
            for seed in EXPECTED_FORMAL_SEEDS
        }
        for year in EXPECTED_FORMAL_MODEL_YEARS
    }
    if recorded_meta_sha != expected_meta_sha:
        raise ValueError("formal serving-meta SHA lineage mismatch")

    gpu_exit_files = [
        GPU_RUN_REL / "run_r2.exitcode",
        GPU_RUN_REL / "logs/infer_gpu0.exitcode",
        *[
            GPU_RUN_REL / f"logs/gpu{gpu}_worker{worker}.exitcode"
            for gpu in (0, 1)
            for worker in (0, 1)
        ],
    ]
    for exit_rel in gpu_exit_files:
        if (UNPACKED / exit_rel).read_text(encoding="utf-8").strip() != "0":
            raise ValueError(f"GPU train/infer exitcode is not zero: {exit_rel}")
    final_gate = (
        UNPACKED / GPU_RUN_REL / "logs/final_artifact_gate.log"
    ).read_text(encoding="utf-8")
    required_gate_text = (
        "checkpoints=40",
        "serving=80",
        "formal=1",
        "shape=(1636, 7655)",
    )
    exact_gate_line = (
        "[us-r2] final artifact gate PASS: checkpoints=40 serving=80 formal=1 "
        "shape=(1636, 7655) range=2020-01-02..2026-07-08"
    )
    gate_lines = [line.strip() for line in final_gate.splitlines()]
    if gate_lines.count(exact_gate_line) != 1 or any(
        text not in final_gate for text in required_gate_text
    ):
        raise ValueError("GPU final artifact gate is not exact PASS")

    return {
        "checkpoint_pt": len(expected_checkpoint_names),
        "checkpoint_owner_lock": len(expected_lock_names),
        "resume_pt": 0,
        "serving_score_parquet": len(expected_score_names),
        "serving_weak_npz": len(expected_weak_names),
        "serving_meta_json": len(expected_meta_names),
        "formal_shape": [int(formal.shape[0]), int(formal.shape[1])],
        "formal_start": str(formal.index[0].date()),
        "formal_end": str(formal.index[-1].date()),
        "formal_sha256": formal_rel_sha,
        "gpu_exitcode_files": len(gpu_exit_files),
    }


def verify_semantic_gates(source_sha: dict[str, str]) -> dict[str, Any]:
    return {
        "backtest": verify_backtest_gates(source_sha),
        "training_and_inference": verify_training_and_inference_gates(
            source_sha
        ),
    }


def main() -> None:
    if (RECOVERY / "_SUCCESS.json").exists() or (RECOVERY / "_FAILED.json").exists():
        raise FileExistsError("verification stage is not fresh")
    manifest = verify_sidecars()
    expected_members = verify_archive_and_extract()
    expected_bytes = verify_exact_files(expected_members)
    append_progress("exact_set_and_bytes_pass")
    source_sha = verify_file_hashes(expected_members)
    append_progress("file_hashes_pass")
    readability = verify_readability(expected_members)
    semantic = verify_semantic_gates(source_sha)
    report = {
        "status": "PASS",
        "completed_at_utc": utc_now(),
        "archive_sha256": EXPECTED_ARCHIVE_SHA256,
        "manifest_sha256": EXPECTED_MANIFEST_SHA256,
        "file_count": len(expected_members),
        "total_source_bytes": sum(expected_bytes.values()),
        "remote_manifest": manifest,
        "readability": readability,
        "semantic_gates": semantic,
    }
    atomic_json(RECOVERY / "verification.json", report)
    append_progress("verification_report_ready")
    atomic_json(
        RECOVERY / "_SUCCESS.json",
        {
            "status": "PASS",
            "completed_at_utc": report["completed_at_utc"],
            "archive_sha256": EXPECTED_ARCHIVE_SHA256,
            "manifest_sha256": EXPECTED_MANIFEST_SHA256,
            "file_count": len(expected_members),
            "total_source_bytes": sum(expected_bytes.values()),
        },
    )


if __name__ == "__main__":
    try:
        main()
    except BaseException as error:
        if not (RECOVERY / "_SUCCESS.json").exists():
            atomic_json(
                RECOVERY / "_FAILED.json",
                {
                    "status": "FAIL",
                    "failed_at_utc": utc_now(),
                    "error_type": type(error).__name__,
                    "error": str(error),
                },
            )
            append_progress(
                "failed",
                error_type=type(error).__name__,
                error=str(error),
            )
        raise
