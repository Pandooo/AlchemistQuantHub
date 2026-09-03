#!/usr/bin/env python3
"""Safely recover r3 warm-start lineage lost by an epoch resume.

The affected trainer wrote ``resume@epN`` into the final manifest even though
the resume state had already inherited the previous model-year checkpoint.
This tool proves that inheritance from the immutable trainer fingerprint and
the adjacent checkpoint chain, then changes manifest metadata only.  It never
changes model tensors and defaults to a read-only dry run.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import shutil
from pathlib import Path
from typing import Any, Iterable

import torch


RESUME_TAG = re.compile(r"^resume@ep(?P<epoch>[1-9][0-9]*)$")
REPAIR_SCHEMA_VERSION = 1


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _code_sha256(code_files: Iterable[Path]) -> dict[str, str]:
    files = [Path(path).resolve() for path in code_files]
    if len({path.name for path in files}) != len(files):
        raise ValueError("code file basenames must be unique")
    missing = [str(path) for path in files if not path.is_file()]
    if missing:
        raise FileNotFoundError(f"missing code files: {missing}")
    return {path.name: _sha256(path) for path in files}


def _state_dict_digest(state_dict: dict[str, Any]) -> str:
    """Deterministic tensor digest used to prove metadata-only mutation."""
    if not isinstance(state_dict, dict) or not state_dict:
        raise ValueError("checkpoint state_dict is missing or empty")
    digest = hashlib.sha256()
    for key in sorted(state_dict):
        value = state_dict[key]
        if not isinstance(value, torch.Tensor):
            raise TypeError(f"state_dict[{key!r}] is not a tensor")
        tensor = value.detach().cpu().contiguous()
        digest.update(key.encode("utf-8"))
        digest.update(str(tensor.dtype).encode("ascii"))
        digest.update(json.dumps(list(tensor.shape)).encode("ascii"))
        digest.update(tensor.view(torch.uint8).numpy().tobytes())
    return digest.hexdigest()


def _identity(manifest: dict[str, Any]) -> tuple[Any, Any, Any, Any]:
    return (
        manifest.get("path"),
        manifest.get("variant"),
        manifest.get("model_year"),
        manifest.get("seed"),
    )


def _atomic_torch_save(payload: dict[str, Any], path: Path) -> None:
    tmp = path.with_name(f"{path.name}.tmp.{os.getpid()}")
    try:
        torch.save(payload, tmp)
        os.replace(tmp, path)
    finally:
        tmp.unlink(missing_ok=True)


def _atomic_json_dump(payload: dict[str, Any], path: Path) -> None:
    tmp = path.with_name(f"{path.name}.tmp.{os.getpid()}")
    try:
        tmp.write_text(
            json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True) + "\n",
            encoding="utf-8",
        )
        os.replace(tmp, path)
    finally:
        tmp.unlink(missing_ok=True)


def repair_checkpoint(
    checkpoint: Path,
    *,
    code_files: Iterable[Path],
    apply: bool = False,
) -> dict[str, Any]:
    """Validate and optionally repair one completed r3 checkpoint manifest."""
    checkpoint = Path(checkpoint).resolve()
    if not checkpoint.is_file():
        raise FileNotFoundError(checkpoint)
    match_name = re.fullmatch(r"seed_(?P<seed>[0-9]+)\.pt", checkpoint.name)
    if not match_name:
        raise ValueError(f"unexpected checkpoint filename: {checkpoint.name}")
    try:
        year = int(checkpoint.parent.name)
    except ValueError as exc:
        raise ValueError(f"checkpoint parent is not a model year: {checkpoint}") from exc
    seed = int(match_name.group("seed"))
    if year <= 2017:
        raise ValueError(f"resume lineage recovery only applies after 2017: {checkpoint}")

    resume_path = checkpoint.with_name(f"{checkpoint.stem}.resume.pt")
    if resume_path.exists():
        raise RuntimeError(f"refusing completed-checkpoint repair with live resume: {resume_path}")

    payload = torch.load(checkpoint, map_location="cpu", weights_only=False)
    if not isinstance(payload, dict):
        raise TypeError(f"checkpoint payload is not a dict: {checkpoint}")
    manifest = payload.get("manifest")
    if not isinstance(manifest, dict):
        raise ValueError(f"checkpoint manifest is missing: {checkpoint}")
    expected_identity = (manifest.get("path"), manifest.get("variant"), year, seed)
    if _identity(manifest) != expected_identity or None in expected_identity[:2]:
        raise ValueError(
            f"target identity mismatch: actual={_identity(manifest)} "
            f"expected path/variant/{year}/{seed}"
        )

    existing_repair = manifest.get("lineage_repair")
    warm_start = str(manifest.get("warm_start"))
    expected_prefix = f"warm-start←seed_{seed}.pt("
    if warm_start.startswith(expected_prefix) and isinstance(existing_repair, dict):
        return {
            "status": "already_repaired",
            "checkpoint": str(checkpoint),
            "warm_start": warm_start,
            "applied": False,
        }
    resume_match = RESUME_TAG.fullmatch(warm_start)
    if not resume_match:
        raise ValueError(
            f"target warm_start is not a recoverable resume tag: {warm_start!r}"
        )

    previous = checkpoint.parent.parent / str(year - 1) / checkpoint.name
    if not previous.is_file():
        raise FileNotFoundError(f"previous-year checkpoint is missing: {previous}")
    previous_payload = torch.load(previous, map_location="cpu", weights_only=False)
    if not isinstance(previous_payload, dict):
        raise TypeError(f"previous payload is not a dict: {previous}")
    previous_manifest = previous_payload.get("manifest")
    if not isinstance(previous_manifest, dict):
        raise ValueError(f"previous manifest is missing: {previous}")
    expected_previous_identity = (
        manifest["path"], manifest["variant"], year - 1, seed,
    )
    if _identity(previous_manifest) != expected_previous_identity:
        raise ValueError(
            f"previous identity mismatch: actual={_identity(previous_manifest)} "
            f"expected={expected_previous_identity}"
        )

    local_code = _code_sha256(code_files)
    target_code = manifest.get("code_sha256")
    previous_code = previous_manifest.get("code_sha256")
    if target_code != local_code or previous_code != local_code:
        raise ValueError(
            "trainer fingerprint mismatch across local/target/previous: "
            f"local={local_code} target={target_code} previous={previous_code}"
        )

    target_state = payload.get("state_dict")
    previous_state = previous_payload.get("state_dict")
    target_digest = _state_dict_digest(target_state)
    _state_dict_digest(previous_state)
    target_keys = set(target_state)
    previous_keys = set(previous_state)
    if target_keys != previous_keys:
        raise ValueError("target and previous state_dict keys differ")
    mismatched_shapes = sorted(
        key for key in target_keys
        if tuple(target_state[key].shape) != tuple(previous_state[key].shape)
    )
    if mismatched_shapes:
        raise ValueError(f"target and previous tensor shapes differ: {mismatched_shapes[:10]}")
    matched_tensors = len(target_keys)
    resume_epoch = int(resume_match.group("epoch"))
    recovered_tag = (
        f"warm-start←{previous.name}({matched_tensors}t;"
        f"recovered-resume@ep{resume_epoch})"
    )
    repair_record = {
        "schema_version": REPAIR_SCHEMA_VERSION,
        "reason": "epoch_resume_manifest_dropped_initial_warm_start",
        "original_warm_start": warm_start,
        "previous_checkpoint": str(previous.relative_to(checkpoint.parents[2])),
        "previous_identity": list(expected_previous_identity),
        "matched_tensor_count": matched_tensors,
        "state_dict_sha256": target_digest,
        "code_sha256": local_code,
    }
    report: dict[str, Any] = {
        "status": "validated" if not apply else "repaired",
        "checkpoint": str(checkpoint),
        "previous_checkpoint": str(previous),
        "original_warm_start": warm_start,
        "recovered_warm_start": recovered_tag,
        "matched_tensor_count": matched_tensors,
        "state_dict_sha256": target_digest,
        "code_sha256": local_code,
        "applied": bool(apply),
    }
    if not apply:
        return report

    backup = checkpoint.with_name(f"{checkpoint.name}.pre_lineage_repair")
    if backup.exists():
        if _sha256(backup) != _sha256(checkpoint):
            raise FileExistsError(f"non-matching repair backup already exists: {backup}")
    else:
        backup_tmp = backup.with_name(f"{backup.name}.tmp.{os.getpid()}")
        try:
            shutil.copy2(checkpoint, backup_tmp)
            os.replace(backup_tmp, backup)
        finally:
            backup_tmp.unlink(missing_ok=True)

    manifest["warm_start"] = recovered_tag
    manifest["lineage_repair"] = repair_record
    _atomic_torch_save(payload, checkpoint)
    reloaded = torch.load(checkpoint, map_location="cpu", weights_only=False)
    if _state_dict_digest(reloaded.get("state_dict")) != target_digest:
        raise RuntimeError("state_dict changed during metadata repair")
    if reloaded.get("manifest", {}).get("warm_start") != recovered_tag:
        raise RuntimeError("repaired warm_start did not persist")

    audit_path = checkpoint.with_name(f"{checkpoint.name}.lineage_repair.json")
    report["backup"] = str(backup)
    report["audit"] = str(audit_path)
    report["checkpoint_sha256_before"] = _sha256(backup)
    report["checkpoint_sha256_after"] = _sha256(checkpoint)
    _atomic_json_dump(report, audit_path)
    return report


def _default_code_files() -> tuple[Path, Path]:
    exploration = Path(__file__).resolve().parents[3] / "exploration"
    return exploration / "train_r2.py", exploration / "factor_r2.py"


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("checkpoint", type=Path)
    parser.add_argument(
        "--code-file", action="append", type=Path, dest="code_files",
        help="fingerprinted trainer file; repeatable (defaults to train_r2.py + factor_r2.py)",
    )
    parser.add_argument(
        "--apply", action="store_true",
        help="atomically update manifest after all proofs pass (default: dry run)",
    )
    args = parser.parse_args()
    report = repair_checkpoint(
        args.checkpoint,
        code_files=args.code_files or _default_code_files(),
        apply=args.apply,
    )
    print(json.dumps(report, ensure_ascii=False, indent=2, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
