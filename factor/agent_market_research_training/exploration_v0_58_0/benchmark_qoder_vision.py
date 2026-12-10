#!/usr/bin/env python3
"""Benchmark qodercli vision models on frozen full-page or core-crop samples."""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import subprocess
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path
from statistics import median
from typing import Any

PROJECT_ROOT = Path(__file__).resolve().parents[3]
EXPLORATION_ROOT = Path(__file__).resolve().parent
OCR_FUSION_ROOT = (
    PROJECT_ROOT
    / ".data/cache/panyue_agent_market_research_training_ocr_fusion_id_le_20"
)
OUTPUT_BASE_ROOT = (
    PROJECT_ROOT
    / ".data/cache/panyue_agent_market_research_training_qoder_vision_benchmark"
)
OUTPUT_ROOT = OUTPUT_BASE_ROOT / "protocol_v4"
ADJUDICATION_PATH = EXPLORATION_ROOT / "OCR_FUSION_ADJUDICATION.json"
PROMPT_PATH = EXPLORATION_ROOT / "prompts/objective_image_extract.v1.txt"
SYSTEM_PROMPT_PATH = (
    EXPLORATION_ROOT / "prompts/objective_image_extract.system.v2.txt"
)
FULL_EXPECTED_KEYS = {
    "schema_version",
    "title",
    "body_text",
    "table",
    "legends",
    "x_axis",
    "y_axis",
    "source",
    "footer",
    "unreadable",
}
CORE_EXPECTED_KEYS = {
    "schema_version",
    "page_type",
    "title",
    "body_text",
    "table",
    "legends",
    "unreadable",
}
SCHEMA_CONFIG = {
    "full": {
        "expected_keys": FULL_EXPECTED_KEYS,
        "schema_version": "objective_image_extract.v1",
        "array_keys": FULL_EXPECTED_KEYS - {"schema_version"},
    },
    "core": {
        "expected_keys": CORE_EXPECTED_KEYS,
        "schema_version": "objective_image_core_extract.v1",
        "array_keys": CORE_EXPECTED_KEYS - {"schema_version", "page_type"},
    },
}
PAGE_TYPES = {"table", "time_series", "bar", "scatter", "text", "mixed", "unknown"}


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


def _last_json_object(text: str) -> dict[str, Any]:
    candidates = [line.strip() for line in text.splitlines() if line.strip()]
    candidates.append(text.strip())
    for candidate in reversed(candidates):
        try:
            value = json.loads(candidate)
        except json.JSONDecodeError:
            continue
        if isinstance(value, dict):
            return value
    raise ValueError("qodercli stdout不含合法JSON envelope")


def _parse_envelope(stdout: str) -> tuple[str, dict[str, Any]]:
    envelope = _last_json_object(stdout)
    if envelope.get("subtype") != "success" or envelope.get("is_error"):
        errors = envelope.get("errors") or [envelope.get("subtype", "unknown")]
        raise RuntimeError(f"qodercli失败: {errors}")
    result = envelope.get("result")
    if not isinstance(result, str) or not result.strip():
        raise ValueError("qodercli成功envelope缺少result文本")
    return result, envelope


def _parse_model_json(text: str) -> dict[str, Any]:
    candidate = text.strip()
    if candidate.startswith("```"):
        candidate = candidate.split("\n", 1)[1] if "\n" in candidate else ""
    if candidate.endswith("```"):
        candidate = candidate[:-3].rstrip()
    start = candidate.find("{")
    if start < 0:
        raise ValueError("模型输出不含JSON object")
    value, _ = json.JSONDecoder().raw_decode(candidate[start:])
    if not isinstance(value, dict):
        raise ValueError("模型输出顶层不是object")
    return value


def _validate_payload(payload: dict[str, Any], schema_mode: str) -> list[str]:
    config = SCHEMA_CONFIG[schema_mode]
    expected_keys = config["expected_keys"]
    array_keys = config["array_keys"]
    errors: list[str] = []
    keys = set(payload)
    missing = sorted(expected_keys - keys)
    extra = sorted(keys - expected_keys)
    if missing:
        errors.append(f"缺少顶层字段: {missing}")
    if extra:
        errors.append(f"多余顶层字段: {extra}")
    if payload.get("schema_version") != config["schema_version"]:
        errors.append("schema_version错误")
    for key in sorted(array_keys):
        if key in payload and not isinstance(payload[key], list):
            errors.append(f"{key}必须是array")
    for key in ("title", "body_text", "source", "footer"):
        values = payload.get(key)
        if isinstance(values, list) and any(not isinstance(item, str) for item in values):
            errors.append(f"{key}的元素必须是string")
    if schema_mode == "core" and payload.get("page_type") not in PAGE_TYPES:
        errors.append("page_type错误")
    return errors


def _has_visual_payload(record: dict[str, Any]) -> bool:
    """Return whether a schema-valid record contains any extracted image evidence."""
    payload = record.get("payload")
    if not isinstance(payload, dict):
        return False
    return any(
        isinstance(payload.get(key), list) and bool(payload[key])
        for key in {"title", "body_text", "table", "legends"}
    ) or payload.get("page_type") in PAGE_TYPES - {"unknown"}


def _slug(model: str) -> str:
    return "".join(char.lower() if char.isalnum() else "_" for char in model).strip("_")


def _load_external_samples(sample_manifest_path: Path) -> list[dict[str, Any]]:
    payload = _read_json(sample_manifest_path)
    rows = payload.get("samples") if isinstance(payload, dict) else payload
    if not isinstance(rows, list):
        raise ValueError("sample manifest必须是数组或包含samples数组")

    samples: list[dict[str, Any]] = []
    seen_ids: set[str] = set()
    for index, row in enumerate(rows):
        if not isinstance(row, dict):
            raise ValueError(f"sample manifest第{index}行不是object")
        sample_id = row.get("sample_id")
        relative_path = row.get("relative_path")
        if not isinstance(sample_id, str) or not sample_id:
            raise ValueError(f"sample manifest第{index}行缺sample_id")
        if sample_id in seen_ids:
            raise ValueError(f"sample_id重复: {sample_id}")
        if not isinstance(relative_path, str) or not relative_path:
            raise ValueError(f"sample manifest第{index}行缺relative_path")
        image_path = (PROJECT_ROOT / relative_path).resolve()
        try:
            image_path.relative_to(PROJECT_ROOT)
        except ValueError as exc:
            raise ValueError(f"样本路径必须位于项目内: {image_path}") from exc
        if not image_path.is_file():
            raise FileNotFoundError(image_path)
        width, height = _sips_dimensions(image_path)
        seen_ids.add(sample_id)
        samples.append(
            {
                "occurrence_id": sample_id,
                "document_id": row.get("document_id"),
                "source_root_id": row.get("source_root_id"),
                "page_number": row.get("page_number"),
                "title": row.get("title"),
                "image_path": str(image_path),
                "local_relative_path": str(image_path.relative_to(PROJECT_ROOT)),
                "sha256": _sha256_file(image_path),
                "width": width,
                "height": height,
            }
        )
    return samples


def _load_samples(sample_manifest_path: Path | None = None) -> list[dict[str, Any]]:
    if sample_manifest_path is not None:
        return _load_external_samples(sample_manifest_path)
    adjudication = _read_json(ADJUDICATION_PATH)
    occurrence_ids = [str(row["occurrence_id"]) for row in adjudication["pages"]]
    occurrences = {
        str(row["occurrence_id"]): row
        for row in _read_json(OCR_FUSION_ROOT / "occurrences.json")
    }
    samples: list[dict[str, Any]] = []
    for occurrence_id in occurrence_ids:
        if occurrence_id not in occurrences:
            raise ValueError(f"冻结样本不在occurrences.json: {occurrence_id}")
        occurrence = occurrences[occurrence_id]
        if occurrence.get("availability_status") != "available":
            raise ValueError(f"冻结样本不可用: {occurrence_id}")
        relative_path = Path(str(occurrence["local_relative_path"]))
        image_path = PROJECT_ROOT / relative_path
        if not image_path.is_file():
            raise FileNotFoundError(image_path)
        actual_sha256 = _sha256_file(image_path)
        if actual_sha256 != occurrence["sha256"]:
            raise ValueError(
                f"图片hash漂移: {occurrence_id}: "
                f"{actual_sha256} != {occurrence['sha256']}"
            )
        samples.append(
            {
                "occurrence_id": occurrence_id,
                "document_id": occurrence["document_id"],
                "source_root_id": occurrence["source_root_id"],
                "page_number": occurrence["page_number"],
                "title": occurrence["title"],
                "image_path": str(image_path),
                "local_relative_path": str(relative_path),
                "sha256": actual_sha256,
                "width": occurrence["width"],
                "height": occurrence["height"],
            }
        )
    return samples


def _sips_dimensions(path: Path) -> tuple[int, int]:
    completed = subprocess.run(
        ["sips", "-g", "pixelWidth", "-g", "pixelHeight", str(path)],
        cwd=PROJECT_ROOT,
        capture_output=True,
        text=True,
        check=False,
    )
    if completed.returncode != 0:
        raise RuntimeError(f"sips读取尺寸失败: {completed.stderr.strip()}")
    values: dict[str, int] = {}
    for line in completed.stdout.splitlines():
        key, separator, raw_value = line.strip().partition(":")
        if separator and key in {"pixelWidth", "pixelHeight"}:
            values[key] = int(raw_value.strip())
    if set(values) != {"pixelWidth", "pixelHeight"}:
        raise ValueError(f"sips尺寸输出无法解析: {completed.stdout!r}")
    return values["pixelWidth"], values["pixelHeight"]


def _prepare_attachments(
    samples: list[dict[str, Any]],
    *,
    output_root: Path,
    input_protocol: str,
) -> list[dict[str, Any]]:
    if input_protocol == "direct":
        completed_samples = []
        for sample in samples:
            source = Path(sample["image_path"])
            enriched = dict(sample)
            enriched.update(
                {
                    "source_image_path": sample["image_path"],
                    "source_image_sha256": sample["sha256"],
                    "source_image_bytes": source.stat().st_size,
                    "attachment_protocol": "source_image_direct.v1",
                    "attachment_path": str(source),
                    "attachment_relative_path": str(
                        source.relative_to(PROJECT_ROOT)
                    ),
                    "attachment_sha256": sample["sha256"],
                    "attachment_bytes": source.stat().st_size,
                    "attachment_width": sample["width"],
                    "attachment_height": sample["height"],
                }
            )
            completed_samples.append(enriched)
        _atomic_write_json(
            output_root / "input_manifest.json",
            {
                "schema_version": "qoder_vision_input_manifest.v1",
                "input_protocol": "source_image_direct.v1",
                "samples": completed_samples,
            },
        )
        return completed_samples

    target_dir = output_root / "inputs/jpeg_q90_max1300"
    target_dir.mkdir(parents=True, exist_ok=True)
    completed_samples: list[dict[str, Any]] = []
    for sample in samples:
        source = Path(sample["image_path"])
        source_width = int(sample["width"])
        source_height = int(sample["height"])
        target = target_dir / f"{sample['occurrence_id']}.jpg"
        temporary = target.with_suffix(f".tmp.{os.getpid()}.jpg")
        conversion_command = ["sips"]
        if max(source_width, source_height) > 1300:
            conversion_command.extend(["-Z", "1300"])
        conversion_command.extend(
            [
                "-s",
                "format",
                "jpeg",
                "-s",
                "formatOptions",
                "90",
                str(source),
                "--out",
                str(temporary),
            ]
        )
        conversion = subprocess.run(
            conversion_command,
            cwd=PROJECT_ROOT,
            capture_output=True,
            text=True,
            check=False,
        )
        if conversion.returncode != 0 or not temporary.is_file():
            raise RuntimeError(
                f"sips转码失败 {sample['occurrence_id']}: "
                f"{conversion.stderr.strip()}"
            )
        derived_width, derived_height = _sips_dimensions(temporary)
        source_ratio = source_width / source_height
        derived_ratio = derived_width / derived_height
        unchanged_expected = max(source_width, source_height) <= 1300
        invalid_dimensions = (
            max(derived_width, derived_height) > 1300
            or abs(derived_ratio - source_ratio) / source_ratio > 0.002
            or (
                unchanged_expected
                and (derived_width, derived_height) != (source_width, source_height)
            )
        )
        if invalid_dimensions:
            temporary.unlink(missing_ok=True)
            raise ValueError(
                f"派生图片尺寸漂移 {sample['occurrence_id']}: "
                f"{derived_width}x{derived_height} != "
                f"{sample['width']}x{sample['height']}"
            )
        os.replace(temporary, target)
        enriched = dict(sample)
        enriched.update(
            {
                "source_image_path": sample["image_path"],
                "source_image_sha256": sample["sha256"],
                "source_image_bytes": source.stat().st_size,
                "attachment_protocol": "jpeg_q90_max1300.v1",
                "attachment_path": str(target),
                "attachment_relative_path": str(target.relative_to(PROJECT_ROOT)),
                "attachment_sha256": _sha256_file(target),
                "attachment_bytes": target.stat().st_size,
                "attachment_width": derived_width,
                "attachment_height": derived_height,
            }
        )
        completed_samples.append(enriched)
    sips_version = subprocess.run(
        ["sips", "--version"],
        cwd=PROJECT_ROOT,
        capture_output=True,
        text=True,
        check=False,
    )
    _atomic_write_json(
        output_root / "input_manifest.json",
        {
            "schema_version": "qoder_vision_input_manifest.v1",
            "input_protocol": "jpeg_q90_max1300.v1",
            "sips_version": (sips_version.stdout or sips_version.stderr).strip(),
            "samples": completed_samples,
        },
    )
    return completed_samples


def _valid_checkpoint(
    path: Path,
    *,
    model: str,
    image_sha256: str,
    prompt_sha256: str,
    schema_mode: str,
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
        and record.get("reasoning_effort") == "max"
        and record.get("image_sha256") == image_sha256
        and record.get("prompt_sha256") == prompt_sha256
        and record.get("schema_mode") == schema_mode
        and not record.get("validation_errors")
    )


def _invoke_one(
    *,
    sample: dict[str, Any],
    model: str,
    prompt_text: str,
    prompt_sha256: str,
    system_prompt_text: str,
    system_prompt_sha256: str,
    qodercli: str,
    timeout_seconds: int,
    max_output_tokens: int,
    force: bool,
    qoder_version: str,
    output_root: Path,
    schema_mode: str,
    prompt_version: str,
) -> dict[str, Any]:
    model_slug = _slug(model)
    record_path = (
        output_root / "records" / model_slug / f"{sample['occurrence_id']}.json"
    )
    if not force and _valid_checkpoint(
        record_path,
        model=model,
        image_sha256=sample["attachment_sha256"],
        prompt_sha256=prompt_sha256,
        schema_mode=schema_mode,
    ):
        return {
            "model": model,
            "occurrence_id": sample["occurrence_id"],
            "action": "skipped",
            "status": "ok",
            "elapsed_seconds": float(_read_json(record_path)["elapsed_seconds"]),
        }

    raw_dir = output_root / "raw" / model_slug
    raw_dir.mkdir(parents=True, exist_ok=True)
    stdout_path = raw_dir / f"{sample['occurrence_id']}.stdout.json"
    stderr_path = raw_dir / f"{sample['occurrence_id']}.stderr.txt"
    command = [
        qodercli,
        "-p",
        "--model",
        model,
        "--reasoning-effort",
        "max",
        "--system-prompt",
        system_prompt_text,
        "--tools",
        "",
        "--output-format",
        "json",
        "--no-session-persistence",
        "--permission-mode",
        "dont_ask",
        "--max-output-tokens",
        str(max_output_tokens),
        "--max-model-request-retries",
        "1",
        "--attachment",
        sample["attachment_path"],
        prompt_text,
    ]
    started = time.monotonic()
    completed: subprocess.CompletedProcess[str] | None = None
    status = "failed"
    error: str | None = None
    envelope: dict[str, Any] | None = None
    model_text = ""
    payload: dict[str, Any] | None = None
    validation_errors: list[str] = []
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
                f"returncode={completed.returncode}: {completed.stderr.strip()[:2000]}"
            )
        model_text, envelope = _parse_envelope(completed.stdout)
        payload = _parse_model_json(model_text)
        validation_errors = _validate_payload(payload, schema_mode)
        status = "ok" if not validation_errors else "schema_failed"
    except subprocess.TimeoutExpired as exc:
        error = f"timeout_after_{timeout_seconds}s"
        stdout_path.write_text(exc.stdout or "", encoding="utf-8")
        stderr_path.write_text(exc.stderr or "", encoding="utf-8")
    except Exception as exc:  # noqa: BLE001 - failure is an experiment result
        error = f"{type(exc).__name__}: {exc}"
    elapsed_seconds = time.monotonic() - started
    record = {
        "schema_version": "qoder_vision_benchmark_record.v2",
        "status": status,
        "error": error,
        "model": model,
        "reasoning_effort": "max",
        "schema_mode": schema_mode,
        "prompt_version": prompt_version,
        "prompt_sha256": prompt_sha256,
        "system_prompt_sha256": system_prompt_sha256,
        "qodercli_version": qoder_version,
        "sample": sample,
        "source_image_sha256": sample["source_image_sha256"],
        "image_sha256": sample["attachment_sha256"],
        "elapsed_seconds": elapsed_seconds,
        "returncode": completed.returncode if completed is not None else None,
        "stdout_path": str(stdout_path.relative_to(PROJECT_ROOT)),
        "stderr_path": str(stderr_path.relative_to(PROJECT_ROOT)),
        "model_text": model_text,
        "payload": payload,
        "validation_errors": validation_errors,
        "envelope_meta": {
            key: envelope.get(key)
            for key in (
                "subtype",
                "is_error",
                "duration_ms",
                "duration_api_ms",
                "num_turns",
                "usage",
                "modelUsage",
                "total_cost_usd",
            )
            if envelope is not None and key in envelope
        },
    }
    _atomic_write_json(record_path, record)
    return {
        "model": model,
        "occurrence_id": sample["occurrence_id"],
        "action": "processed",
        "status": status,
        "elapsed_seconds": elapsed_seconds,
        "error": error,
    }


def _build_summary(
    *,
    samples: list[dict[str, Any]],
    models: list[str],
    prompt_sha256: str,
    system_prompt_sha256: str,
    output_root: Path,
    schema_mode: str,
    prompt_version: str,
) -> dict[str, Any]:
    by_model: dict[str, Any] = {}
    for model in models:
        records_dir = output_root / "records" / _slug(model)
        records = [
            _read_json(records_dir / f"{sample['occurrence_id']}.json")
            for sample in samples
            if (records_dir / f"{sample['occurrence_id']}.json").is_file()
        ]
        elapsed = [
            float(record["elapsed_seconds"])
            for record in records
            if isinstance(record.get("elapsed_seconds"), (int, float))
        ]
        statuses: dict[str, int] = {}
        for record in records:
            status = str(record.get("status", "missing"))
            statuses[status] = statuses.get(status, 0) + 1
        visual_payload_count = sum(_has_visual_payload(record) for record in records)
        by_model[model] = {
            "record_count": len(records),
            "status_counts": statuses,
            "visual_payload_record_count": visual_payload_count,
            "total_elapsed_seconds": sum(elapsed),
            "mean_elapsed_seconds": sum(elapsed) / len(elapsed) if elapsed else None,
            "median_elapsed_seconds": median(elapsed) if elapsed else None,
        }
    return {
        "schema_version": "qoder_vision_benchmark_summary.v2",
        "sample_count": len(samples),
        "models": models,
        "reasoning_effort": "max",
        "schema_mode": schema_mode,
        "prompt_version": prompt_version,
        "prompt_sha256": prompt_sha256,
        "system_prompt_sha256": system_prompt_sha256,
        "by_model": by_model,
        "interpretation_boundary": (
            "schema success is not OCR accuracy; recall and hallucination require "
            "manual image adjudication"
        ),
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--models", nargs="+", default=["GLM-5.2", "Cantus"])
    parser.add_argument("--occurrence-id", action="append")
    parser.add_argument("--sample-manifest")
    parser.add_argument("--output-root", default=str(OUTPUT_ROOT))
    parser.add_argument("--prompt-path", default=str(PROMPT_PATH))
    parser.add_argument("--system-prompt-path", default=str(SYSTEM_PROMPT_PATH))
    parser.add_argument("--schema-mode", choices=sorted(SCHEMA_CONFIG), default="full")
    parser.add_argument(
        "--input-protocol",
        choices=["direct", "jpeg_q90_max1300"],
        default="jpeg_q90_max1300",
    )
    parser.add_argument("--prompt-version", default="objective_image_extract.v2")
    parser.add_argument("--qodercli", default="qodercli")
    parser.add_argument("--workers", type=int, default=2)
    parser.add_argument("--timeout-seconds", type=int, default=600)
    parser.add_argument("--max-output-tokens", type=int, default=4096)
    parser.add_argument("--force", action="store_true")
    args = parser.parse_args()

    output_root = Path(args.output_root)
    if not output_root.is_absolute():
        output_root = PROJECT_ROOT / output_root
    output_root = output_root.resolve()
    try:
        output_root.relative_to(PROJECT_ROOT)
    except ValueError as exc:
        raise ValueError(f"output-root必须位于项目内: {output_root}") from exc

    sample_manifest_path = None
    if args.sample_manifest:
        sample_manifest_path = Path(args.sample_manifest)
        if not sample_manifest_path.is_absolute():
            sample_manifest_path = PROJECT_ROOT / sample_manifest_path
        sample_manifest_path = sample_manifest_path.resolve()
    samples = _load_samples(sample_manifest_path)
    if args.occurrence_id:
        requested = set(args.occurrence_id)
        samples = [sample for sample in samples if sample["occurrence_id"] in requested]
        missing = requested - {sample["occurrence_id"] for sample in samples}
        if missing:
            raise ValueError(f"未知冻结样本: {sorted(missing)}")
    samples = _prepare_attachments(
        samples,
        output_root=output_root,
        input_protocol=args.input_protocol,
    )

    prompt_path = Path(args.prompt_path)
    if not prompt_path.is_absolute():
        prompt_path = PROJECT_ROOT / prompt_path
    system_prompt_path = Path(args.system_prompt_path)
    if not system_prompt_path.is_absolute():
        system_prompt_path = PROJECT_ROOT / system_prompt_path
    prompt_text = prompt_path.read_text(encoding="utf-8")
    system_prompt_text = system_prompt_path.read_text(encoding="utf-8")
    prompt_sha256 = hashlib.sha256(
        (system_prompt_text + "\n---\n" + prompt_text).encode("utf-8")
    ).hexdigest()
    system_prompt_sha256 = hashlib.sha256(
        system_prompt_text.encode("utf-8")
    ).hexdigest()
    version = subprocess.run(
        [args.qodercli, "--version"],
        cwd=PROJECT_ROOT,
        capture_output=True,
        text=True,
        check=False,
    ).stdout.strip()
    jobs = [
        {
            "sample": sample,
            "model": model,
            "prompt_text": prompt_text,
            "prompt_sha256": prompt_sha256,
            "system_prompt_text": system_prompt_text,
            "system_prompt_sha256": system_prompt_sha256,
            "qodercli": args.qodercli,
            "timeout_seconds": args.timeout_seconds,
            "max_output_tokens": args.max_output_tokens,
            "force": args.force,
            "qoder_version": version,
            "output_root": output_root,
            "schema_mode": args.schema_mode,
            "prompt_version": args.prompt_version,
        }
        for model in args.models
        for sample in samples
    ]
    results: list[dict[str, Any]] = []
    with ThreadPoolExecutor(max_workers=max(1, args.workers)) as executor:
        futures = [executor.submit(_invoke_one, **job) for job in jobs]
        for future in as_completed(futures):
            result = future.result()
            results.append(result)
            print(
                f"{result['model']} {result['occurrence_id']} "
                f"{result['status']} {result['elapsed_seconds']:.2f}s",
                flush=True,
            )
    summary = _build_summary(
        samples=samples,
        models=list(args.models),
        prompt_sha256=prompt_sha256,
        system_prompt_sha256=system_prompt_sha256,
        output_root=output_root,
        schema_mode=args.schema_mode,
        prompt_version=args.prompt_version,
    )
    summary["invocation_results"] = sorted(
        results, key=lambda row: (row["model"], row["occurrence_id"])
    )
    summary["qodercli_version"] = version
    _atomic_write_json(output_root / "run_summary.json", summary)
    print(json.dumps(summary["by_model"], ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
