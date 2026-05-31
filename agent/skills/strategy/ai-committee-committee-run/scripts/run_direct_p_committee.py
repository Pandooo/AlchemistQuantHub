#!/usr/bin/env python3
from __future__ import annotations

import argparse
import os
import json
import subprocess
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from _committee_report import DEFAULT_RESEARCHERS
from _committee_schema import hash_text


def _read_json_or_text(path: Path) -> tuple[str, Any]:
    text = path.read_text(encoding="utf-8")
    try:
        return "json", json.loads(text)
    except json.JSONDecodeError:
        return "text", text


def _extract_json_payload(text: str) -> tuple[str, Any]:
    try:
        return "json", json.loads(text)
    except json.JSONDecodeError:
        pass
    for line in reversed([item.strip() for item in text.splitlines() if item.strip()]):
        if not (line.startswith("{") or line.startswith("[")):
            continue
        try:
            return "json", json.loads(line)
        except json.JSONDecodeError:
            continue
    decoder = json.JSONDecoder()
    starts = [i for i, char in enumerate(text) if char in "[{"]
    for start in reversed(starts):
        try:
            payload, _ = decoder.raw_decode(text[start:])
            return "json", payload
        except json.JSONDecodeError:
            continue
    return "text", text


def _write_json(path: Path, payload: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")


def _ordered_prompt_names(rounds: int) -> list[str]:
    names = [f"00_initial_{researcher}.md" for researcher in DEFAULT_RESEARCHERS]
    for round_no in range(1, rounds + 1):
        names.extend(f"{round_no:02d}_round_{round_no}_{researcher}.md" for researcher in DEFAULT_RESEARCHERS)
    names.append("99_manager_final.md")
    return names


def _ordered_prompt_groups(rounds: int) -> list[list[str]]:
    groups = [[f"00_initial_{researcher}.md" for researcher in DEFAULT_RESEARCHERS]]
    for round_no in range(1, rounds + 1):
        groups.append([f"{round_no:02d}_round_{round_no}_{researcher}.md" for researcher in DEFAULT_RESEARCHERS])
    groups.append(["99_manager_final.md"])
    return groups


def _stage_from_name(name: str) -> dict[str, Any]:
    stem = Path(name).stem
    if stem.startswith("00_initial_"):
        return {"stage": "initial_opinion", "round": None, "role": stem.replace("00_initial_", "")}
    if "_round_" in stem:
        parts = stem.split("_")
        return {"stage": "round", "round": int(parts[2]), "role": "_".join(parts[3:])}
    return {"stage": "manager_final", "round": None, "role": "manager"}


def _fill_prompt(template: str, transcript: list[dict[str, Any]]) -> str:
    transcript_text = json.dumps(_compact_transcript(transcript), ensure_ascii=False, indent=2, sort_keys=True)
    return (
        template
        .replace("{{PRIOR_SPEECHES_JSON}}", transcript_text)
        .replace("{{COMMITTEE_TRANSCRIPT_JSON}}", transcript_text)
    )


def _compact_transcript(transcript: list[dict[str, Any]]) -> list[dict[str, Any]]:
    return [
        {
            "stage": item.get("stage"),
            "round": item.get("round"),
            "role": item.get("role"),
            "response_path": item.get("response_path"),
            "response": _compact_response(item.get("response")),
        }
        for item in transcript
    ]


def _compact_response(response: Any) -> Any:
    if not isinstance(response, dict):
        return response
    keep_keys = [
        "researcher",
        "round",
        "view",
        "preferred_factors",
        "factor_weight_suggestion",
        "style_tilt_suggestion",
        "argument",
        "critiques",
        "defense",
        "factor_weight_revision",
        "risk_notes",
        "data_gaps",
        "evidence",
    ]
    compact = {key: response[key] for key in keep_keys if key in response}
    if isinstance(compact.get("evidence"), list):
        compact["evidence"] = compact["evidence"][:5]
    if isinstance(compact.get("risk_notes"), list):
        compact["risk_notes"] = compact["risk_notes"][:5]
    if isinstance(compact.get("data_gaps"), list):
        compact["data_gaps"] = compact["data_gaps"][:5]
    return compact


def _run_provider(
    *,
    provider: str,
    prompt_text: str,
    cwd: Path,
    timeout_seconds: int,
    codex_sandbox: str,
) -> subprocess.CompletedProcess[str]:
    prompt_input = None
    if provider == "codex":
        command = [
            "codex",
            "exec",
            "--sandbox",
            codex_sandbox,
            "--ephemeral",
            "-",
        ]
        prompt_input = prompt_text
    else:
        command = ["claude", "-p", prompt_text]
    env = dict(os.environ)
    env.setdefault("TERM", "xterm")
    return subprocess.run(
        command,
        cwd=cwd,
        env=env,
        input=prompt_input,
        text=True,
        capture_output=True,
        timeout=timeout_seconds,
        check=False,
    )


def _run_prompt_step(
    *,
    name: str,
    prompt_dir: Path,
    execution_dir: Path,
    transcript: list[dict[str, Any]],
    provider: str,
    cwd: Path,
    timeout_seconds: int,
    codex_sandbox: str,
    dry_run: bool,
    resume_existing: bool,
) -> tuple[dict[str, Any], dict[str, Any] | None, int]:
    source_path = prompt_dir / name
    if not source_path.exists():
        raise FileNotFoundError(f"prompt template not found: {source_path}")
    prompt_text = _fill_prompt(source_path.read_text(encoding="utf-8"), transcript)
    prompt_path = execution_dir / name
    response_path = prompt_path.with_suffix(".json")
    raw_response_path = prompt_path.with_suffix(".raw.txt")
    stderr_path = prompt_path.with_suffix(".stderr")
    prompt_path.write_text(prompt_text, encoding="utf-8")

    stage = _stage_from_name(name)
    step = {
        **stage,
        "template_path": str(source_path),
        "prompt_path": str(prompt_path),
        "prompt_hash": hash_text(prompt_text),
        "response_path": str(response_path),
        "raw_response_path": str(raw_response_path),
        "stderr_path": str(stderr_path),
        "exit_code": None,
        "response_parse_status": "not_run" if dry_run else "missing",
    }
    if response_path.exists() and resume_existing:
        parse_status, content = _read_json_or_text(response_path)
        step["exit_code"] = 0
        step["response_parse_status"] = parse_status
        step["response_hash"] = hash_text(response_path.read_text(encoding="utf-8"))
        if raw_response_path.exists():
            step["raw_response_hash"] = hash_text(raw_response_path.read_text(encoding="utf-8"))
        return step, {
            **stage,
            "response_path": str(response_path),
            "parse_status": parse_status,
            "response": content,
        }, 0 if parse_status == "json" else 2

    if not resume_existing:
        for stale_sidecar in (response_path, raw_response_path, stderr_path):
            if stale_sidecar.exists():
                stale_sidecar.unlink()

    if dry_run:
        return step, None, 0

    try:
        result = _run_provider(
            provider=provider,
            prompt_text=prompt_text,
            cwd=cwd,
            timeout_seconds=timeout_seconds,
            codex_sandbox=codex_sandbox,
        )
    except subprocess.TimeoutExpired as exc:
        raw_response_path.write_text(_coerce_process_text(exc.stdout), encoding="utf-8")
        stderr_text = _coerce_process_text(exc.stderr) or f"timeout after {timeout_seconds} seconds"
        stderr_path.write_text(stderr_text, encoding="utf-8")
        step["exit_code"] = 124
        step["response_parse_status"] = "timeout"
        return step, None, 124

    raw_response_path.write_text(result.stdout, encoding="utf-8")
    if result.stderr:
        stderr_path.write_text(result.stderr, encoding="utf-8")
    step["exit_code"] = result.returncode
    if result.returncode != 0:
        step["response_parse_status"] = "command_failed"
        return step, None, result.returncode or 1

    parse_status, content = _extract_json_payload(result.stdout)
    if parse_status == "json":
        _write_json(response_path, content)
    else:
        response_path.write_text(result.stdout, encoding="utf-8")
    step["response_parse_status"] = parse_status
    step["raw_response_hash"] = hash_text(result.stdout)
    step["response_hash"] = hash_text(response_path.read_text(encoding="utf-8"))
    return step, {
        **stage,
        "response_path": str(response_path),
        "parse_status": parse_status,
        "response": content,
    }, 0 if parse_status == "json" else 2


def _coerce_process_text(value: Any) -> str:
    if value is None:
        return ""
    if isinstance(value, bytes):
        return value.decode("utf-8", errors="replace")
    return str(value)


def main() -> int:
    parser = argparse.ArgumentParser(description="Run a direct codex/claude -p committee meeting with transcript injection")
    parser.add_argument("--prompt-dir", required=True, help="directory containing prompt templates")
    parser.add_argument("--execution-dir", required=True, help="directory where exact prompts and raw responses are written")
    parser.add_argument("--provider", choices=["codex", "claude"], default="codex")
    parser.add_argument("--rounds", type=int, default=2)
    parser.add_argument("--cwd", default=".")
    parser.add_argument("--timeout-seconds", type=int, default=900)
    parser.add_argument("--codex-sandbox", default="read-only", choices=["read-only", "workspace-write", "danger-full-access"])
    parser.add_argument("--max-parallel-researchers", type=int, default=len(DEFAULT_RESEARCHERS))
    parser.add_argument("--allow-invalid-json", action="store_true")
    parser.add_argument("--dry-run", action="store_true", help="write filled prompts and manifest without invoking the provider")
    parser.add_argument("--resume-existing", action="store_true", help="reuse existing JSON responses and continue from the first missing step")
    args = parser.parse_args()
    if args.rounds < 1 or args.rounds > 2:
        raise ValueError("rounds must be in [1, 2] for the current r3 fast-test protocol")

    prompt_dir = Path(args.prompt_dir)
    execution_dir = Path(args.execution_dir)
    execution_dir.mkdir(parents=True, exist_ok=True)
    expected_prompt_names = set(_ordered_prompt_names(args.rounds))
    for stale_prompt in execution_dir.glob("*.md"):
        if stale_prompt.name in expected_prompt_names:
            continue
        stale_prompt.unlink()
        for suffix in (".json", ".raw.txt", ".stderr"):
            stale_sidecar = stale_prompt.with_suffix(suffix)
            if stale_sidecar.exists():
                stale_sidecar.unlink()
    transcript: list[dict[str, Any]] = []
    manifest: dict[str, Any] = {
        "schema_version": "ai_committee_direct_p_execution.v1",
        "created_at": datetime.now(timezone.utc).isoformat(),
        "provider": args.provider,
        "prompt_dir": str(prompt_dir),
        "execution_dir": str(execution_dir),
        "rounds": args.rounds,
        "execution_mode": "researchers_parallel_within_stage__stages_serial",
        "max_parallel_researchers": args.max_parallel_researchers,
        "dry_run": bool(args.dry_run),
        "steps": [],
    }

    exit_code = 0
    for group_no, group in enumerate(_ordered_prompt_groups(args.rounds), start=1):
        stage_transcript = list(transcript)
        manifest.setdefault("stage_groups", []).append({"group": group_no, "prompts": group})
        max_workers = max(1, min(args.max_parallel_researchers, len(group)))
        group_results: dict[str, tuple[dict[str, Any], dict[str, Any] | None, int]] = {}
        if len(group) == 1 or args.dry_run:
            for name in group:
                group_results[name] = _run_prompt_step(
                    name=name,
                    prompt_dir=prompt_dir,
                    execution_dir=execution_dir,
                    transcript=stage_transcript,
                    provider=args.provider,
                    cwd=Path(args.cwd),
                    timeout_seconds=args.timeout_seconds,
                    codex_sandbox=args.codex_sandbox,
                    dry_run=args.dry_run,
                    resume_existing=args.resume_existing,
                )
        else:
            with ThreadPoolExecutor(max_workers=max_workers) as executor:
                futures = {
                    executor.submit(
                        _run_prompt_step,
                        name=name,
                        prompt_dir=prompt_dir,
                        execution_dir=execution_dir,
                        transcript=stage_transcript,
                        provider=args.provider,
                        cwd=Path(args.cwd),
                        timeout_seconds=args.timeout_seconds,
                        codex_sandbox=args.codex_sandbox,
                        dry_run=args.dry_run,
                        resume_existing=args.resume_existing,
                    ): name
                    for name in group
                }
                for future in as_completed(futures):
                    group_results[futures[future]] = future.result()
        for name in group:
            step, transcript_entry, step_exit_code = group_results[name]
            manifest["steps"].append(step)
            if transcript_entry is not None:
                transcript.append(transcript_entry)
            if step_exit_code != 0 and not args.allow_invalid_json:
                exit_code = step_exit_code
        if exit_code != 0:
            break

    manifest["prompt_bundle_hash"] = hash_text(
        "\n".join(
            (execution_dir / name).read_text(encoding="utf-8")
            for name in _ordered_prompt_names(args.rounds)
            if (execution_dir / name).exists()
        )
    )
    manifest["response_count"] = sum(1 for step in manifest["steps"] if step.get("response_parse_status") in {"json", "text"})
    manifest["transcript"] = transcript
    _write_json(execution_dir / "execution_manifest.json", manifest)
    print(execution_dir / "execution_manifest.json")
    return exit_code


if __name__ == "__main__":
    raise SystemExit(main())
