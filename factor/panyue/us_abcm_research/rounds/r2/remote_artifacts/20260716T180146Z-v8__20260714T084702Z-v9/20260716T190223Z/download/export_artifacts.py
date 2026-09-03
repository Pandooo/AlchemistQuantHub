from __future__ import annotations

import datetime as dt
import hashlib
import json
import os
from pathlib import Path
import stat
import subprocess
import sys
from typing import Iterable


BASE = Path("/lakebase/panyue/aqh")
STAGE = Path(
    "/lakebase/panyue/aqh/logs/us_abcm_exports/"
    "20260716T180146Z-v8__20260714T084702Z-v9/20260716T190223Z"
)
ROOTS = (
    "logs/us_abcm_backtest/runs/"
    "20260716T180146Z-non-pit-oracle-10d-last-legal-lte-lead-block-"
    "artifact-gate-v8-5w",
    "factor/panyue/us_abcm_research/rounds/r2/"
    "backtests_non_pit_oracle_10d_last_legal/"
    "20260716T180146Z-non-pit-oracle-10d-last-legal-lte-lead-block-"
    "artifact-gate-v8-5w",
    "logs/us_abcm_gpu/runs/20260714T084702Z-v9",
    "factor/panyue/us_abcm_research/rounds/r2/checkpoints/stage1/"
    "us_abcm_r2_r3_aligned",
    "factor/panyue/us_abcm_research/rounds/r2/results/stage1_serving/"
    "us_abcm_r2_r3_aligned",
    "factor/panyue/us_abcm_research/rounds/r2/results/formal_factor.parquet",
    "factor/panyue/us_abcm_research/rounds/r2/results/formal_factor.meta.json",
)


def utc_now() -> str:
    return dt.datetime.now(dt.timezone.utc).isoformat()


def sha256_path(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        while chunk := handle.read(8 * 1024 * 1024):
            digest.update(chunk)
    return digest.hexdigest()


def atomic_text(path: Path, text: str) -> None:
    tmp = path.with_name(f".{path.name}.tmp.{os.getpid()}")
    with tmp.open("w", encoding="utf-8", newline="\n") as handle:
        handle.write(text)
        handle.flush()
        os.fsync(handle.fileno())
    os.replace(tmp, path)


def atomic_bytes(path: Path, data: bytes) -> None:
    tmp = path.with_name(f".{path.name}.tmp.{os.getpid()}")
    with tmp.open("wb") as handle:
        handle.write(data)
        handle.flush()
        os.fsync(handle.fileno())
    os.replace(tmp, path)


def append_progress(phase: str, **payload: object) -> None:
    event = {"timestamp_utc": utc_now(), "phase": phase, **payload}
    with (STAGE / "progress.jsonl").open("a", encoding="utf-8") as handle:
        handle.write(json.dumps(event, sort_keys=True) + "\n")
        handle.flush()


def validate_relative_name(name: str) -> None:
    candidate = Path(name)
    if candidate.is_absolute() or ".." in candidate.parts:
        raise ValueError(f"unsafe relative path: {name!r}")
    if any(char in name for char in ("\n", "\r", "\t", "\\")):
        raise ValueError(f"unsupported path character: {name!r}")


def collect_files() -> list[tuple[str, Path]]:
    collected: dict[str, Path] = {}
    for root_name in ROOTS:
        validate_relative_name(root_name)
        root = BASE / root_name
        if not root.exists():
            raise FileNotFoundError(root)
        candidates: Iterable[Path]
        candidates = (root,) if root.is_file() else root.rglob("*")
        for candidate in candidates:
            info = candidate.lstat()
            if stat.S_ISLNK(info.st_mode):
                raise ValueError(f"symlink rejected: {candidate}")
            if stat.S_ISDIR(info.st_mode):
                continue
            if not stat.S_ISREG(info.st_mode):
                raise ValueError(f"special file rejected: {candidate}")
            relative = candidate.relative_to(BASE).as_posix()
            validate_relative_name(relative)
            if relative in collected:
                raise ValueError(f"duplicate file: {relative}")
            collected[relative] = candidate
    return sorted(collected.items())


def snapshot(files: list[tuple[str, Path]]) -> list[tuple[object, ...]]:
    result: list[tuple[object, ...]] = []
    for relative, path in files:
        info = path.lstat()
        if not stat.S_ISREG(info.st_mode):
            raise ValueError(f"source type changed: {path}")
        result.append(
            (
                relative,
                info.st_size,
                info.st_mtime_ns,
                info.st_ctime_ns,
                info.st_dev,
                info.st_ino,
                stat.S_IMODE(info.st_mode),
            )
        )
    return result


def snapshot_text(rows: list[tuple[object, ...]]) -> str:
    header = "path\tbytes\tmtime_ns\tctime_ns\tdev\tino\tmode\n"
    body = "".join("\t".join(map(str, row)) + "\n" for row in rows)
    return header + body


def fail(exc: BaseException) -> None:
    payload = {
        "status": "FAIL",
        "failed_at_utc": utc_now(),
        "error_type": type(exc).__name__,
        "error": str(exc),
    }
    try:
        atomic_text(
            STAGE / "_FAILED.json",
            json.dumps(payload, indent=2, sort_keys=True) + "\n",
        )
    finally:
        append_progress("failed", **payload)


def main() -> None:
    STAGE.mkdir(parents=True, exist_ok=True)
    for forbidden in (
        "archive.tar",
        "archive.tar.partial",
        "manifest.json",
        "_SUCCESS.json",
        "_FAILED.json",
    ):
        if (STAGE / forbidden).exists():
            raise FileExistsError(f"stage is not fresh: {STAGE / forbidden}")

    files = collect_files()
    relatives = [relative for relative, _ in files]
    pre = snapshot(files)
    total_bytes = sum(int(row[1]) for row in pre)

    atomic_text(STAGE / "roots.txt", "".join(root + "\n" for root in ROOTS))
    atomic_text(STAGE / "files.list", "".join(name + "\n" for name in relatives))
    atomic_bytes(
        STAGE / "files.nul",
        b"".join(name.encode("utf-8") + b"\0" for name in relatives),
    )
    atomic_text(STAGE / "files.pre_stat.tsv", snapshot_text(pre))
    atomic_text(
        STAGE / "files.bytes.tsv",
        "".join(f"{row[1]}\t{row[0]}\n" for row in pre),
    )
    atomic_text(STAGE / "file_count", f"{len(files)}\n")
    atomic_text(STAGE / "total_source_bytes", f"{total_bytes}\n")
    append_progress(
        "inventory_complete", file_count=len(files), total_source_bytes=total_bytes
    )

    partial = STAGE / "archive.tar.partial"
    subprocess.run(
        [
            "tar",
            "-C",
            str(BASE),
            "-cf",
            str(partial),
            "--null",
            "--verbatim-files-from",
            "--no-recursion",
            "-T",
            str(STAGE / "files.nul"),
        ],
        check=True,
    )
    append_progress("tar_complete", archive_partial_bytes=partial.stat().st_size)

    after_tar = snapshot(files)
    if after_tar != pre:
        raise RuntimeError("source snapshot drifted while tar was created")

    completed_bytes = 0
    sha_lines: list[str] = []
    for index, (relative, path) in enumerate(files, start=1):
        sha_lines.append(f"{sha256_path(path)}  {relative}\n")
        completed_bytes += path.stat().st_size
        if index % 16 == 0 or index == len(files):
            append_progress(
                "source_hash_progress",
                completed_files=index,
                file_count=len(files),
                completed_bytes=completed_bytes,
                total_source_bytes=total_bytes,
            )
    atomic_text(STAGE / "files.sha256", "".join(sha_lines))

    post = snapshot(files)
    atomic_text(STAGE / "files.post_stat.tsv", snapshot_text(post))
    if post != pre:
        raise RuntimeError("source snapshot drifted while hashes were created")

    listing = subprocess.run(
        ["tar", "-tf", str(partial)],
        check=True,
        capture_output=True,
        text=True,
    ).stdout.splitlines()
    if listing != relatives:
        raise RuntimeError("tar member list differs from exact file allowlist")

    archive = STAGE / "archive.tar"
    os.replace(partial, archive)
    archive_bytes = archive.stat().st_size
    archive_sha256 = sha256_path(archive)
    atomic_text(STAGE / "archive.bytes", f"{archive_bytes}\n")
    atomic_text(
        STAGE / "archive.tar.sha256", f"{archive_sha256}  archive.tar\n"
    )

    component_names = (
        "roots.txt",
        "files.list",
        "files.nul",
        "files.pre_stat.tsv",
        "files.post_stat.tsv",
        "files.bytes.tsv",
        "files.sha256",
        "file_count",
        "total_source_bytes",
        "archive.bytes",
        "archive.tar.sha256",
        "export_artifacts.py",
    )
    components = {name: sha256_path(STAGE / name) for name in component_names}
    manifest = {
        "status": "PASS",
        "export_contract": "us_abcm_exact_allowlist_export_v1",
        "created_at_utc": utc_now(),
        "base": str(BASE),
        "roots": list(ROOTS),
        "file_count": len(files),
        "total_source_bytes": total_bytes,
        "archive": {
            "name": archive.name,
            "bytes": archive_bytes,
            "sha256": archive_sha256,
        },
        "source_snapshot_equal": True,
        "tar_member_list_equal": True,
        "components_sha256": components,
    }
    manifest_text = json.dumps(manifest, indent=2, sort_keys=True) + "\n"
    atomic_text(STAGE / "manifest.json", manifest_text)
    manifest_sha256 = sha256_path(STAGE / "manifest.json")
    atomic_text(
        STAGE / "manifest.sha256", f"{manifest_sha256}  manifest.json\n"
    )
    success = {
        "status": "PASS",
        "completed_at_utc": utc_now(),
        "manifest_sha256": manifest_sha256,
        "archive_sha256": archive_sha256,
        "archive_bytes": archive_bytes,
        "file_count": len(files),
        "total_source_bytes": total_bytes,
    }
    atomic_text(
        STAGE / "_SUCCESS.json",
        json.dumps(success, indent=2, sort_keys=True) + "\n",
    )
    append_progress("complete", **success)


if __name__ == "__main__":
    try:
        main()
    except BaseException as error:
        fail(error)
        raise
