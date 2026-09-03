#!/usr/bin/env python3
"""Benchmark a normal Codex vision agent on frozen core-crop samples."""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import subprocess
import time
from pathlib import Path
from statistics import median
from typing import Any

PROJECT_ROOT = Path(__file__).resolve().parents[4]
EXPLORATION_ROOT = Path(__file__).resolve().parent
DEFAULT_SAMPLE_MANIFEST = (
    PROJECT_ROOT
    / ".data/cache/panyue_agent_market_research_training_ocr_core_route"
    / "crop_samples.json"
)
DEFAULT_OUTPUT_ROOT = (
    PROJECT_ROOT
    / ".data/cache/panyue_agent_market_research_training_codex_luna_core_route"
)
DEFAULT_PROMPT_PATH = (
    EXPLORATION_ROOT
    / "prompts/objective_image_core_extract.codex_normal.v1.txt"
)
DEFAULT_SCHEMA_PATH = (
    EXPLORATION_ROOT / "prompts/objective_image_core_extract.v1.schema.json"
)
# Transport errors can coexist with a valid response after Codex falls back from
# WebSockets to HTTPS. They are reliability evidence, not project-context access.
SAFE_ITEM_TYPES = {"agent_message", "reasoning", "error"}


def _read_json(path: Path) -> Any:
    return json.loads(path.read_text(encoding="utf-8"))


def _atomic_write_json(path: Path, value: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix(path.suffix + f".tmp.{os.getpid()}")
    temporary.write_text(
        json.dumps(value, ensure_ascii=False, indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
    )
    os.replace(temporary, path)


def _sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _project_path(raw_path: str | Path) -> Path:
    path = Path(raw_path)
    if not path.is_absolute():
        path = PROJECT_ROOT / path
    path = path.resolve()
    try:
        path.relative_to(PROJECT_ROOT)
    except ValueError as exc:
        raise ValueError(f"路径必须位于项目内: {path}") from exc
    return path


def _load_samples(manifest_path: Path) -> list[dict[str, Any]]:
    manifest = _read_json(manifest_path)
    rows = manifest.get("samples") if isinstance(manifest, dict) else manifest
    if not isinstance(rows, list):
        raise ValueError("sample manifest必须包含samples数组")
    samples: list[dict[str, Any]] = []
    seen: set[str] = set()
    for index, row in enumerate(rows):
        if not isinstance(row, dict):
            raise ValueError(f"sample manifest第{index}项不是object")
        sample_id = row.get("sample_id")
        relative_path = row.get("relative_path")
        if not isinstance(sample_id, str) or not sample_id:
            raise ValueError(f"sample manifest第{index}项缺sample_id")
        if sample_id in seen:
            raise ValueError(f"sample_id重复: {sample_id}")
        if not isinstance(relative_path, str) or not relative_path:
            raise ValueError(f"sample manifest第{index}项缺relative_path")
        image_path = _project_path(relative_path)
        if not image_path.is_file():
            raise FileNotFoundError(image_path)
        seen.add(sample_id)
        samples.append(
            {
                "sample_id": sample_id,
                "image_path": str(image_path),
                "relative_path": str(image_path.relative_to(PROJECT_ROOT)),
                "sha256": _sha256_file(image_path),
                "bytes": image_path.stat().st_size,
            }
        )
    return samples


def _read_jsonl(path: Path) -> list[dict[str, Any]]:
    events: list[dict[str, Any]] = []
    if not path.is_file():
        return events
    for line_number, line in enumerate(
        path.read_text(encoding="utf-8").splitlines(), start=1
    ):
        if not line.strip():
            continue
        try:
            event = json.loads(line)
        except json.JSONDecodeError as exc:
            raise ValueError(f"{path}第{line_number}行不是合法JSON") from exc
        if isinstance(event, dict):
            events.append(event)
    return events


def _event_audit(events: list[dict[str, Any]]) -> dict[str, Any]:
    item_types: list[str] = []
    tool_item_types: list[str] = []
    usage: dict[str, int] = {}
    thread_id: str | None = None
    for event in events:
        if event.get("type") == "thread.started":
            candidate = event.get("thread_id")
            if isinstance(candidate, str):
                thread_id = candidate
        item = event.get("item")
        if isinstance(item, dict):
            item_type = item.get("type")
            if isinstance(item_type, str):
                item_types.append(item_type)
                if item_type not in SAFE_ITEM_TYPES:
                    tool_item_types.append(item_type)
        if event.get("type") == "turn.completed":
            candidate_usage = event.get("usage")
            if isinstance(candidate_usage, dict):
                for key, value in candidate_usage.items():
                    if isinstance(value, int):
                        usage[key] = value
    return {
        "thread_id": thread_id,
        "item_types": sorted(set(item_types)),
        "tool_item_types": sorted(set(tool_item_types)),
        "context_contaminated": bool(tool_item_types),
        "usage": usage,
    }


def _valid_checkpoint(
    path: Path,
    *,
    model: str,
    image_sha256: str,
    prompt_sha256: str,
    schema_sha256: str,
) -> bool:
    if not path.is_file():
        return False
    try:
        record = _read_json(path)
    except (OSError, json.JSONDecodeError):
        return False
    return (
        record.get("status") == "ok"
        and record.get("model") == model
        and record.get("image_sha256") == image_sha256
        and record.get("prompt_sha256") == prompt_sha256
        and record.get("output_schema_sha256") == schema_sha256
        and record.get("reasoning_effort") == "low"
        and not record.get("context_contaminated")
    )


def _invoke_one(
    *,
    sample: dict[str, Any],
    model: str,
    prompt_text: str,
    prompt_sha256: str,
    schema_path: Path,
    schema_sha256: str,
    output_root: Path,
    codex_cli: str,
    timeout_seconds: int,
    force: bool,
    codex_version: str,
) -> dict[str, Any]:
    record_path = output_root / "records" / f"{sample['sample_id']}.json"
    if not force and _valid_checkpoint(
        record_path,
        model=model,
        image_sha256=sample["sha256"],
        prompt_sha256=prompt_sha256,
        schema_sha256=schema_sha256,
    ):
        record = _read_json(record_path)
        return {
            "sample_id": sample["sample_id"],
            "action": "skipped",
            "status": "ok",
            "elapsed_seconds": record["elapsed_seconds"],
        }

    raw_dir = output_root / "raw"
    raw_dir.mkdir(parents=True, exist_ok=True)
    stdout_path = raw_dir / f"{sample['sample_id']}.events.jsonl"
    stderr_path = raw_dir / f"{sample['sample_id']}.stderr.txt"
    final_path = raw_dir / f"{sample['sample_id']}.final.json"
    final_path.unlink(missing_ok=True)
    command = [
        codex_cli,
        "-c",
        "model_reasoning_effort=low",
        "--model",
        model,
        "exec",
        "--ephemeral",
        "--sandbox",
        "read-only",
        "--json",
        "--color",
        "never",
        "--output-schema",
        str(schema_path),
        "--output-last-message",
        str(final_path),
        prompt_text,
        "--image",
        sample["image_path"],
    ]
    started = time.monotonic()
    completed: subprocess.CompletedProcess[str] | None = None
    error: str | None = None
    payload: dict[str, Any] | None = None
    event_audit: dict[str, Any] = {
        "thread_id": None,
        "item_types": [],
        "tool_item_types": [],
        "context_contaminated": False,
        "usage": {},
    }
    status = "failed"
    try:
        completed = subprocess.run(
            command,
            cwd=PROJECT_ROOT,
            capture_output=True,
            text=True,
            timeout=timeout_seconds,
            check=False,
        )
        stdout_path.write_text(completed.stdout, encoding="utf-8")
        stderr_path.write_text(completed.stderr, encoding="utf-8")
        if completed.returncode != 0:
            raise RuntimeError(
                f"returncode={completed.returncode}: "
                f"{completed.stderr.strip()[-2000:]}"
            )
        events = _read_jsonl(stdout_path)
        event_audit = _event_audit(events)
        if not final_path.is_file():
            raise ValueError("Codex成功退出但没有output-last-message")
        parsed = _read_json(final_path)
        if not isinstance(parsed, dict):
            raise ValueError("Codex最终输出顶层不是object")
        payload = parsed
        status = (
            "context_contaminated"
            if event_audit["context_contaminated"]
            else "ok"
        )
    except subprocess.TimeoutExpired as exc:
        error = f"timeout_after_{timeout_seconds}s"
        stdout_path.write_text(exc.stdout or "", encoding="utf-8")
        stderr_path.write_text(exc.stderr or "", encoding="utf-8")
    except Exception as exc:  # noqa: BLE001 - failure is benchmark evidence
        error = f"{type(exc).__name__}: {exc}"
    elapsed_seconds = time.monotonic() - started
    record = {
        "schema_version": "codex_vision_benchmark_record.v1",
        "sample_id": sample["sample_id"],
        "status": status,
        "error": error,
        "model": model,
        "agent_mode": "normal_project_agent",
        "reasoning_effort": "low",
        "protocol_version": "codex_normal_agent_core.v1",
        "prompt_version": "objective_image_core_extract.codex_normal.v1",
        "prompt_sha256": prompt_sha256,
        "output_schema_sha256": schema_sha256,
        "codex_version": codex_version,
        "sample": sample,
        "image_sha256": sample["sha256"],
        "elapsed_seconds": elapsed_seconds,
        "returncode": completed.returncode if completed is not None else None,
        "stdout_path": str(stdout_path.relative_to(PROJECT_ROOT)),
        "stderr_path": str(stderr_path.relative_to(PROJECT_ROOT)),
        "final_path": (
            str(final_path.relative_to(PROJECT_ROOT))
            if final_path.is_file()
            else None
        ),
        "payload": payload,
        **event_audit,
    }
    _atomic_write_json(record_path, record)
    return {
        "sample_id": sample["sample_id"],
        "action": "processed",
        "status": status,
        "elapsed_seconds": elapsed_seconds,
        "error": error,
    }


def _build_summary(
    *,
    samples: list[dict[str, Any]],
    output_root: Path,
    model: str,
    prompt_sha256: str,
    schema_sha256: str,
) -> dict[str, Any]:
    records = [
        _read_json(output_root / "records" / f"{sample['sample_id']}.json")
        for sample in samples
        if (output_root / "records" / f"{sample['sample_id']}.json").is_file()
    ]
    elapsed = [float(record["elapsed_seconds"]) for record in records]
    statuses: dict[str, int] = {}
    usage: dict[str, int] = {}
    for record in records:
        status = str(record.get("status", "missing"))
        statuses[status] = statuses.get(status, 0) + 1
        record_usage = record.get("usage")
        if isinstance(record_usage, dict):
            for key, value in record_usage.items():
                if isinstance(value, int):
                    usage[key] = usage.get(key, 0) + value
    return {
        "schema_version": "codex_vision_benchmark_summary.v1",
        "sample_count": len(samples),
        "record_count": len(records),
        "model": model,
        "agent_mode": "normal_project_agent",
        "reasoning_effort": "low",
        "protocol_version": "codex_normal_agent_core.v1",
        "prompt_sha256": prompt_sha256,
        "output_schema_sha256": schema_sha256,
        "status_counts": statuses,
        "context_contaminated_count": sum(
            bool(record.get("context_contaminated")) for record in records
        ),
        "total_elapsed_seconds": sum(elapsed),
        "mean_elapsed_seconds": sum(elapsed) / len(elapsed) if elapsed else None,
        "median_elapsed_seconds": median(elapsed) if elapsed else None,
        "usage": usage,
        "interpretation_boundary": (
            "schema success is not OCR accuracy; content quality requires "
            "manual adjudication against the full original PNG"
        ),
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--model", default="gpt-5.6-luna")
    parser.add_argument("--sample-manifest", default=str(DEFAULT_SAMPLE_MANIFEST))
    parser.add_argument("--output-root", default=str(DEFAULT_OUTPUT_ROOT))
    parser.add_argument("--prompt-path", default=str(DEFAULT_PROMPT_PATH))
    parser.add_argument("--output-schema", default=str(DEFAULT_SCHEMA_PATH))
    parser.add_argument("--occurrence-id", action="append")
    parser.add_argument("--codex-cli", default="codex")
    parser.add_argument("--timeout-seconds", type=int, default=900)
    parser.add_argument("--force", action="store_true")
    args = parser.parse_args()

    manifest_path = _project_path(args.sample_manifest)
    output_root = _project_path(args.output_root)
    prompt_path = _project_path(args.prompt_path)
    schema_path = _project_path(args.output_schema)
    samples = _load_samples(manifest_path)
    if args.occurrence_id:
        requested = set(args.occurrence_id)
        samples = [row for row in samples if row["sample_id"] in requested]
        missing = requested - {row["sample_id"] for row in samples}
        if missing:
            raise ValueError(f"未知冻结样本: {sorted(missing)}")
    prompt_text = prompt_path.read_text(encoding="utf-8")
    prompt_sha256 = hashlib.sha256(prompt_text.encode("utf-8")).hexdigest()
    schema_sha256 = _sha256_file(schema_path)
    version = subprocess.run(
        [args.codex_cli, "--version"],
        cwd=PROJECT_ROOT,
        capture_output=True,
        text=True,
        check=False,
    ).stdout.strip()
    _atomic_write_json(
        output_root / "input_manifest.json",
        {
            "schema_version": "codex_vision_input_manifest.v1",
            "model": args.model,
            "agent_mode": "normal_project_agent",
            "reasoning_effort": "low",
            "protocol_version": "codex_normal_agent_core.v1",
            "prompt_sha256": prompt_sha256,
            "output_schema_sha256": schema_sha256,
            "samples": samples,
        },
    )
    results: list[dict[str, Any]] = []
    for sample in samples:
        result = _invoke_one(
            sample=sample,
            model=args.model,
            prompt_text=prompt_text,
            prompt_sha256=prompt_sha256,
            schema_path=schema_path,
            schema_sha256=schema_sha256,
            output_root=output_root,
            codex_cli=args.codex_cli,
            timeout_seconds=args.timeout_seconds,
            force=args.force,
            codex_version=version,
        )
        results.append(result)
        print(
            f"{result['sample_id']} {result['status']} "
            f"{result['elapsed_seconds']:.2f}s",
            flush=True,
        )
    summary = _build_summary(
        samples=samples,
        output_root=output_root,
        model=args.model,
        prompt_sha256=prompt_sha256,
        schema_sha256=schema_sha256,
    )
    summary["invocation_results"] = results
    summary["codex_version"] = version
    _atomic_write_json(output_root / "run_summary.json", summary)
    print(json.dumps(summary, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
