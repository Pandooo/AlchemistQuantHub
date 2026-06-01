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
from build_post_selection_diagnostics import (
    _candidate_factors_from_response,
    build_post_selection_diagnostics,
)


NEXT_ROUND_DECISION_FIELD = "next_round_decision"
CONTINUE_ACTION = "continue_discussion"
DIAGNOSTICS_ACTION = "run_post_selection_diagnostics"
FINAL_ACTIONS = {"final_decision", "decision_failed"}
VALID_MANAGER_ACTIONS = {CONTINUE_ACTION, DIAGNOSTICS_ACTION, *FINAL_ACTIONS}


def _read_json_or_text(path: Path) -> tuple[str, Any]:
    text = path.read_text(encoding="utf-8")
    try:
        return "json", json.loads(text)
    except json.JSONDecodeError:
        return "text", text


def _read_json(path: Path) -> Any:
    return json.loads(path.read_text(encoding="utf-8"))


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
    names.append("01_manager_after_initial.md")
    for round_no in range(1, rounds + 1):
        names.extend(f"{round_no * 2:02d}_round_{round_no}_{researcher}.md" for researcher in DEFAULT_RESEARCHERS)
        if round_no < rounds:
            names.append(f"{round_no * 2 + 1:02d}_manager_after_round_{round_no}.md")
    names.append("98_manager_after_diagnostics.md")
    names.append("99_manager_final.md")
    return names


def _ordered_prompt_groups(rounds: int) -> list[list[str]]:
    groups = [[f"00_initial_{researcher}.md" for researcher in DEFAULT_RESEARCHERS]]
    groups.append(["01_manager_after_initial.md"])
    for round_no in range(1, rounds + 1):
        groups.append([f"{round_no * 2:02d}_round_{round_no}_{researcher}.md" for researcher in DEFAULT_RESEARCHERS])
        if round_no < rounds:
            groups.append([f"{round_no * 2 + 1:02d}_manager_after_round_{round_no}.md"])
    groups.append(["99_manager_final.md"])
    return groups


def _stage_from_name(name: str) -> dict[str, Any]:
    stem = Path(name).stem
    if stem.startswith("00_initial_"):
        return {"stage": "initial_opinion", "round": None, "role": stem.replace("00_initial_", "")}
    if stem == "01_manager_after_initial":
        return {"stage": "manager_checkpoint", "round": 0, "role": "manager"}
    if "_manager_after_round_" in stem:
        round_no = int(stem.rsplit("_", 1)[-1])
        return {"stage": "manager_checkpoint", "round": round_no, "role": "manager"}
    if stem == "99_manager_final":
        return {"stage": "manager_final", "round": None, "role": "manager"}
    if stem == "98_manager_after_diagnostics":
        return {"stage": "manager_after_diagnostics", "round": None, "role": "manager"}
    if "_round_" in stem:
        parts = stem.split("_")
        return {"stage": "round", "round": int(parts[2]), "role": "_".join(parts[3:])}
    return {"stage": "unknown", "round": None, "role": stem}


def _fill_prompt(
    template: str,
    transcript: list[dict[str, Any]],
    *,
    workspace_path: Path | None = None,
    post_selection_diagnostics: dict[str, Any] | None = None,
) -> str:
    transcript_text = json.dumps(_compact_transcript(transcript), ensure_ascii=False, indent=2, sort_keys=True)
    diagnostics_text = json.dumps(post_selection_diagnostics or {}, ensure_ascii=False, indent=2, sort_keys=True)
    return (
        template
        .replace("{{PRIOR_SPEECHES_JSON}}", transcript_text)
        .replace("{{COMMITTEE_TRANSCRIPT_JSON}}", transcript_text)
        .replace("{{POST_SELECTION_DIAGNOSTICS_JSON}}", diagnostics_text)
        .replace("{{AGENT_WORKSPACE_PATH}}", str(workspace_path) if workspace_path else "")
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
        NEXT_ROUND_DECISION_FIELD,
        "decision_status",
        "continue_discussion",
        "next_round_questions",
        "manager_notes",
        "manager_decision",
        "factor_weights",
        "candidate_factors",
        "candidate_factor_weights",
        "post_selection_diagnostics",
        "research_stage",
        "research_question",
        "research_plan",
        "resource_audit",
        "evidence_map",
        "style_state_assessment",
        "candidate_factor_revision",
        "updated_evidence",
        "peer_review",
        "confidence",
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
    post_selection_diagnostics: dict[str, Any] | None = None,
) -> tuple[dict[str, Any], dict[str, Any] | None, int]:
    source_path = prompt_dir / name
    if not source_path.exists():
        raise FileNotFoundError(f"prompt template not found: {source_path}")
    stage = _stage_from_name(name)
    workspace_path = execution_dir / "agent_workspaces" / Path(name).stem
    workspace_path.mkdir(parents=True, exist_ok=True)
    prompt_text = _fill_prompt(
        source_path.read_text(encoding="utf-8"),
        transcript,
        workspace_path=workspace_path,
        post_selection_diagnostics=post_selection_diagnostics,
    )
    prompt_path = execution_dir / name
    response_path = prompt_path.with_suffix(".json")
    raw_response_path = prompt_path.with_suffix(".raw.txt")
    stderr_path = prompt_path.with_suffix(".stderr")
    prompt_path.write_text(prompt_text, encoding="utf-8")

    step = {
        **stage,
        "template_path": str(source_path),
        "prompt_path": str(prompt_path),
        "prompt_hash": hash_text(prompt_text),
        "agent_workspace_path": str(workspace_path),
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


def _as_int(value: Any) -> int | None:
    if isinstance(value, bool):
        return None
    if isinstance(value, int):
        return value
    if isinstance(value, str) and value.strip().isdigit():
        return int(value.strip())
    return None


def _manager_action(response: Any) -> str | None:
    if not isinstance(response, dict):
        return None
    decision = response.get(NEXT_ROUND_DECISION_FIELD)
    if not isinstance(decision, dict):
        return None
    action = decision.get("action")
    return str(action).strip() if action is not None else None


def _requires_post_selection_diagnostics(feature_pack: dict[str, Any] | None) -> bool:
    if not isinstance(feature_pack, dict):
        return False
    boundary = feature_pack.get("strategy_boundary") or {}
    if isinstance(boundary, dict):
        recording = boundary.get("decision_recording") or {}
        if isinstance(recording, dict) and recording.get("require_post_selection_diagnostics") is True:
            return True
    contract = feature_pack.get("research_input_contract") or {}
    diagnostics = contract.get("post_selection_diagnostics") if isinstance(contract, dict) else {}
    if isinstance(diagnostics, dict) and diagnostics.get("required") is True:
        return True
    return False


def _diagnostics_threshold(feature_pack: dict[str, Any] | None, fallback: float) -> float:
    if not isinstance(feature_pack, dict):
        return fallback
    contract = feature_pack.get("research_input_contract") or {}
    diagnostics = contract.get("post_selection_diagnostics") if isinstance(contract, dict) else {}
    if not isinstance(diagnostics, dict):
        return fallback
    try:
        return float(diagnostics.get("high_corr_threshold", fallback))
    except (TypeError, ValueError):
        return fallback


def _has_candidate_factors(response: Any) -> bool:
    if not isinstance(response, dict):
        return False
    if _candidate_factors_from_response(response):
        return True
    candidates = response.get("candidate_factors")
    if isinstance(candidates, list) and candidates:
        return True
    candidate_weights = response.get("candidate_factor_weights")
    return isinstance(candidate_weights, dict) and bool(candidate_weights)


def _validate_manager_gate_response(
    response: Any,
    *,
    current_round: int,
    max_rounds: int,
    final_prompt: bool,
    diagnostics_complete: bool = False,
    diagnostics_required: bool = False,
) -> list[str]:
    issues: list[str] = []
    if not isinstance(response, dict):
        return ["manager response must be a JSON object"]

    decision = response.get(NEXT_ROUND_DECISION_FIELD)
    if not isinstance(decision, dict):
        return [f"manager response must include {NEXT_ROUND_DECISION_FIELD} object"]

    action = str(decision.get("action") or "").strip()
    if action not in VALID_MANAGER_ACTIONS:
        issues.append(
            f"{NEXT_ROUND_DECISION_FIELD}.action must be one of {sorted(VALID_MANAGER_ACTIONS)}"
        )

    decision_current_round = _as_int(decision.get("current_round"))
    decision_max_rounds = _as_int(decision.get("max_rounds"))
    if decision_current_round is None:
        issues.append(f"{NEXT_ROUND_DECISION_FIELD}.current_round is required as an integer")
    elif decision_current_round != current_round:
        issues.append(
            f"{NEXT_ROUND_DECISION_FIELD}.current_round must equal completed round {current_round}"
        )
    if decision_max_rounds is None:
        issues.append(f"{NEXT_ROUND_DECISION_FIELD}.max_rounds is required as an integer")
    elif decision_max_rounds != max_rounds:
        issues.append(f"{NEXT_ROUND_DECISION_FIELD}.max_rounds must equal {max_rounds}")

    next_questions = decision.get("next_round_questions")
    can_open = decision.get("can_open_next_round")
    if action == CONTINUE_ACTION:
        if final_prompt or current_round >= max_rounds:
            issues.append("manager cannot open another round at the maximum round gate")
        if diagnostics_complete:
            issues.append("manager cannot open another research round after post-selection diagnostics")
        if can_open is not True:
            issues.append(f"{NEXT_ROUND_DECISION_FIELD}.can_open_next_round must be true when continuing")
        if not isinstance(next_questions, list) or not next_questions:
            issues.append(f"{NEXT_ROUND_DECISION_FIELD}.next_round_questions must be a non-empty list")
        if response.get("continue_discussion") is False:
            issues.append("continue_discussion conflicts with next_round_decision.action")
        if response.get("decision_status") not in (None, CONTINUE_ACTION):
            issues.append("decision_status conflicts with next_round_decision.action")
    elif action == DIAGNOSTICS_ACTION:
        if diagnostics_complete:
            issues.append("post-selection diagnostics have already been completed")
        if can_open is not False:
            issues.append(f"{NEXT_ROUND_DECISION_FIELD}.can_open_next_round must be false when requesting diagnostics")
        if next_questions not in ([], None):
            issues.append(f"{NEXT_ROUND_DECISION_FIELD}.next_round_questions must be empty when requesting diagnostics")
        if not _has_candidate_factors(response):
            issues.append("diagnostics request requires candidate factors in factor_weights, selected_factors, candidate_factors, or candidate_factor_weights")
        if response.get("continue_discussion") is True:
            issues.append("continue_discussion conflicts with diagnostics request")
        if response.get("decision_status") not in (None, DIAGNOSTICS_ACTION):
            issues.append("decision_status conflicts with diagnostics request")
    elif action in FINAL_ACTIONS:
        if can_open is not False:
            issues.append(f"{NEXT_ROUND_DECISION_FIELD}.can_open_next_round must be false for final actions")
        if next_questions not in ([], None):
            issues.append(f"{NEXT_ROUND_DECISION_FIELD}.next_round_questions must be empty for final actions")
        for field in ("agent_roster", "rounds", "manager_decision", "factor_weights"):
            if field not in response:
                issues.append(f"final manager action requires field: {field}")
        if response.get("continue_discussion") is True:
            issues.append("continue_discussion conflicts with next_round_decision.action")
        if response.get("decision_status") not in (None, action, "final_decision"):
            issues.append("decision_status conflicts with next_round_decision.action")
        if diagnostics_required and action == "final_decision" and not diagnostics_complete:
            issues.append("post-selection diagnostics are required before final_decision")
        if diagnostics_complete and action == "final_decision":
            manager_decision = response.get("manager_decision") or {}
            review = manager_decision.get("post_selection_diagnostics_review") if isinstance(manager_decision, dict) else None
            if not isinstance(review, dict) or not review.get("diagnostics_hash"):
                issues.append("final_decision after diagnostics requires manager_decision.post_selection_diagnostics_review.diagnostics_hash")

    if not decision.get("reason"):
        issues.append(f"{NEXT_ROUND_DECISION_FIELD}.reason is required")
    if not decision.get("required_response"):
        issues.append(f"{NEXT_ROUND_DECISION_FIELD}.required_response is required")
    return issues


def _candidate_factors_for_diagnostics(response: dict[str, Any]) -> list[str]:
    factors = list(_candidate_factors_from_response(response))
    candidates = response.get("candidate_factors")
    if isinstance(candidates, list):
        factors.extend(str(code) for code in candidates)
    candidate_weights = response.get("candidate_factor_weights")
    if isinstance(candidate_weights, dict):
        factors.extend(str(code) for code in candidate_weights)
    return sorted(set(factors))


def _build_and_write_diagnostics(
    *,
    feature_pack: dict[str, Any],
    manager_response: dict[str, Any],
    output_path: Path,
    high_corr_threshold: float,
) -> dict[str, Any]:
    candidate_factors = _candidate_factors_for_diagnostics(manager_response)
    if not candidate_factors:
        raise ValueError("no candidate factors supplied for post-selection diagnostics")
    diagnostics = build_post_selection_diagnostics(
        feature_pack=feature_pack,
        candidate_factors=candidate_factors,
        high_corr_threshold=high_corr_threshold,
    )
    _write_json(output_path, diagnostics)
    return diagnostics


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
    parser.add_argument("--feature-pack", default=None, help="feature pack path, required when manager requests post-selection diagnostics")
    parser.add_argument("--post-selection-diagnostics-output", default=None, help="where to write the deterministic diagnostics JSON")
    parser.add_argument("--high-corr-threshold", type=float, default=0.85)
    parser.add_argument("--allow-invalid-json", action="store_true")
    parser.add_argument("--dry-run", action="store_true", help="write filled prompts and manifest without invoking the provider")
    parser.add_argument("--resume-existing", action="store_true", help="reuse existing JSON responses and continue from the first missing step")
    args = parser.parse_args()
    if args.rounds < 1 or args.rounds > 2:
        raise ValueError("rounds must be in [1, 2] for the current r3 fast-test protocol")

    prompt_dir = Path(args.prompt_dir)
    execution_dir = Path(args.execution_dir)
    execution_dir.mkdir(parents=True, exist_ok=True)
    feature_pack_path = Path(args.feature_pack) if args.feature_pack else None
    feature_pack = _read_json(feature_pack_path) if feature_pack_path else None
    diagnostics_required = _requires_post_selection_diagnostics(feature_pack)
    diagnostics_output_path = (
        Path(args.post_selection_diagnostics_output)
        if args.post_selection_diagnostics_output
        else execution_dir / "post_selection_diagnostics.json"
    )
    diagnostics_complete = False
    post_selection_diagnostics: dict[str, Any] | None = None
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
        "feature_pack_path": str(feature_pack_path) if feature_pack_path else None,
        "post_selection_diagnostics_required": diagnostics_required,
        "post_selection_diagnostics_output": str(diagnostics_output_path),
        "rounds": args.rounds,
        "execution_mode": "manager_gated__researchers_parallel_within_stage__stages_serial",
        "max_parallel_researchers": args.max_parallel_researchers,
        "dry_run": bool(args.dry_run),
        "steps": [],
    }

    exit_code = 0
    final_response_path: str | None = None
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
                    post_selection_diagnostics=post_selection_diagnostics,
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
                        post_selection_diagnostics=post_selection_diagnostics,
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
        if len(group) == 1:
            stage = _stage_from_name(group[0])
            if stage["stage"] in {"manager_checkpoint", "manager_final"}:
                current_entry = transcript[-1] if transcript and transcript[-1].get("role") == "manager" else None
                if not args.dry_run:
                    completed_round = args.rounds if stage["stage"] == "manager_final" else int(stage.get("round") or 0)
                    response = current_entry.get("response") if current_entry else None
                    gate_issues = _validate_manager_gate_response(
                        response,
                        current_round=completed_round,
                        max_rounds=args.rounds,
                        final_prompt=stage["stage"] == "manager_final",
                        diagnostics_complete=diagnostics_complete,
                        diagnostics_required=diagnostics_required,
                    )
                    manager_step = manifest["steps"][-1]
                    manager_step["manager_gate_status"] = "invalid" if gate_issues else "valid"
                    manager_step["manager_gate_issues"] = gate_issues
                    if gate_issues:
                        manifest["stopped_by"] = "invalid_manager_gate"
                        manifest["stopped_after_round"] = completed_round
                        exit_code = 2
                        break
                    action = _manager_action(response)
                    manager_step["manager_gate_action"] = action
                    manifest["last_manager_next_round_decision"] = response.get(NEXT_ROUND_DECISION_FIELD)
                    if action == CONTINUE_ACTION:
                        continue
                    if action == DIAGNOSTICS_ACTION:
                        if feature_pack is None:
                            manager_step["manager_gate_status"] = "invalid"
                            manager_step["manager_gate_issues"] = ["--feature-pack is required to run post-selection diagnostics"]
                            manifest["stopped_by"] = "missing_feature_pack_for_diagnostics"
                            manifest["stopped_after_round"] = completed_round
                            exit_code = 2
                            break
                        try:
                            post_selection_diagnostics = _build_and_write_diagnostics(
                                feature_pack=feature_pack,
                                manager_response=response,
                                output_path=diagnostics_output_path,
                                high_corr_threshold=_diagnostics_threshold(feature_pack, args.high_corr_threshold),
                            )
                        except Exception as exc:  # noqa: BLE001 - manifest must preserve the operational failure
                            manager_step["manager_gate_status"] = "invalid"
                            manager_step["manager_gate_issues"] = [f"post-selection diagnostics failed: {exc}"]
                            manifest["stopped_by"] = "post_selection_diagnostics_failed"
                            manifest["stopped_after_round"] = completed_round
                            exit_code = 2
                            break
                        diagnostics_complete = True
                        diagnostics_entry = {
                            "stage": "post_selection_diagnostics",
                            "round": completed_round,
                            "role": "system",
                            "response_path": str(diagnostics_output_path),
                            "parse_status": "json",
                            "response": post_selection_diagnostics,
                        }
                        transcript.append(diagnostics_entry)
                        manifest.setdefault("post_selection_diagnostics", []).append({
                            "round": completed_round,
                            "path": str(diagnostics_output_path),
                            "diagnostics_hash": post_selection_diagnostics.get("diagnostics_hash"),
                            "candidate_factors": post_selection_diagnostics.get("candidate_factors", []),
                        })
                        final_step, final_entry, final_exit_code = _run_prompt_step(
                            name="98_manager_after_diagnostics.md",
                            prompt_dir=prompt_dir,
                            execution_dir=execution_dir,
                            transcript=list(transcript),
                            provider=args.provider,
                            cwd=Path(args.cwd),
                            timeout_seconds=args.timeout_seconds,
                            codex_sandbox=args.codex_sandbox,
                            dry_run=args.dry_run,
                            resume_existing=args.resume_existing,
                            post_selection_diagnostics=post_selection_diagnostics,
                        )
                        manifest["steps"].append(final_step)
                        if final_entry is not None:
                            transcript.append(final_entry)
                        if final_exit_code != 0 and not args.allow_invalid_json:
                            exit_code = final_exit_code
                            break
                        final_response = final_entry.get("response") if final_entry else None
                        final_gate_issues = _validate_manager_gate_response(
                            final_response,
                            current_round=completed_round,
                            max_rounds=args.rounds,
                            final_prompt=True,
                            diagnostics_complete=True,
                            diagnostics_required=diagnostics_required,
                        )
                        final_step["manager_gate_status"] = "invalid" if final_gate_issues else "valid"
                        final_step["manager_gate_issues"] = final_gate_issues
                        if final_gate_issues:
                            manifest["stopped_by"] = "invalid_manager_gate_after_diagnostics"
                            manifest["stopped_after_round"] = completed_round
                            exit_code = 2
                            break
                        final_action = _manager_action(final_response)
                        final_step["manager_gate_action"] = final_action
                        manifest["last_manager_next_round_decision"] = final_response.get(NEXT_ROUND_DECISION_FIELD)
                        if final_action not in FINAL_ACTIONS:
                            final_step["manager_gate_status"] = "invalid"
                            final_step["manager_gate_issues"] = ["manager after diagnostics must finish with final_decision or decision_failed"]
                            manifest["stopped_by"] = "invalid_manager_gate_after_diagnostics"
                            manifest["stopped_after_round"] = completed_round
                            exit_code = 2
                            break
                        final_response_path = str(final_entry.get("response_path"))
                        manifest["stopped_by"] = "manager_final_decision_after_diagnostics"
                        manifest["stopped_after_round"] = completed_round
                        break
                    final_response_path = str(current_entry.get("response_path"))
                    manifest["stopped_by"] = "max_round_manager_final" if stage["stage"] == "manager_final" else "manager_final_decision"
                    manifest["stopped_after_round"] = completed_round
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
    if final_response_path:
        manifest["final_response_path"] = final_response_path
    _write_json(execution_dir / "execution_manifest.json", manifest)
    print(execution_dir / "execution_manifest.json")
    return exit_code


if __name__ == "__main__":
    raise SystemExit(main())
