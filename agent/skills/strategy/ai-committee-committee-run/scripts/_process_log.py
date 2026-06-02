"""Decision process manifest for AI committee meetings."""
from __future__ import annotations

import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from _committee_schema import hash_json, hash_text


def _read_json_or_text(path: Path) -> dict[str, Any]:
    text = path.read_text(encoding="utf-8")
    try:
        payload = json.loads(text)
        return {
            "parse_status": "json",
            "content": payload,
            "text_hash": hash_text(text),
        }
    except json.JSONDecodeError as exc:
        return {
            "parse_status": "text",
            "content": text,
            "text_hash": hash_text(text),
            "parse_error": str(exc),
        }


def _classify_prompt(stem: str) -> dict[str, Any]:
    if stem.startswith("00_initial_"):
        return {
            "stage": "initial_opinion",
            "round": None,
            "role": stem.replace("00_initial_", ""),
        }
    if stem == "01_manager_after_initial":
        return {
            "stage": "manager_checkpoint",
            "round": 0,
            "role": "manager",
        }
    if "_manager_after_round_" in stem:
        return {
            "stage": "manager_checkpoint",
            "round": int(stem.rsplit("_", 1)[-1]),
            "role": "manager",
        }
    if "_round_" in stem:
        parts = stem.split("_")
        # 01_round_1_growth
        return {
            "stage": "round",
            "round": int(parts[2]) if len(parts) > 2 and parts[2].isdigit() else None,
            "role": "_".join(parts[3:]) if len(parts) > 3 else stem,
        }
    if stem == "99_manager_final":
        return {
            "stage": "manager_final",
            "round": None,
            "role": "manager",
        }
    if stem == "98_manager_after_diagnostics":
        return {
            "stage": "manager_after_diagnostics",
            "round": None,
            "role": "manager",
        }
    return {
        "stage": "unknown",
        "round": None,
        "role": stem,
    }


def build_decision_process_record(
    *,
    feature_pack_path: str | Path,
    prompt_dir: str | Path,
    resource_manifest_path: str | Path | None = None,
    post_selection_diagnostics_path: str | Path | None = None,
    committee_report_path: str | Path | None = None,
    ledger_path: str | Path | None = None,
) -> dict[str, Any]:
    """Build a complete manifest linking feature pack, prompts, raw outputs, and ledger."""
    feature_path = Path(feature_pack_path)
    prompt_root = Path(prompt_dir)
    feature_pack = json.loads(feature_path.read_text(encoding="utf-8"))
    prompts = []
    transcript = []
    for prompt_path in sorted(prompt_root.glob("*.md")):
        if prompt_path.name == "RUNBOOK.md":
            continue
        prompt_text = prompt_path.read_text(encoding="utf-8")
        response_path = prompt_path.with_suffix(".json")
        item = {
            **_classify_prompt(prompt_path.stem),
            "prompt_path": str(prompt_path),
            "prompt_hash": hash_text(prompt_text),
            "response_path": str(response_path) if response_path.exists() else None,
            "response_hash": None,
            "response_parse_status": "missing",
        }
        if response_path.exists():
            response = _read_json_or_text(response_path)
            item["response_hash"] = response["text_hash"]
            item["response_parse_status"] = response["parse_status"]
            transcript.append(
                {
                    "stage": item["stage"],
                    "round": item["round"],
                    "role": item["role"],
                    "response_path": str(response_path),
                    "response": response["content"],
                    "response_hash": response["text_hash"],
                    "parse_status": response["parse_status"],
                }
            )
        prompts.append(item)

    resource_manifest = None
    resource_hash = None
    if resource_manifest_path:
        resource_path = Path(resource_manifest_path)
        if resource_path.exists():
            resource_manifest = json.loads(resource_path.read_text(encoding="utf-8"))
            resource_hash = hash_json(resource_manifest)

    report_hash = None
    diagnostics_hash = None
    diagnostics = None
    if post_selection_diagnostics_path and Path(post_selection_diagnostics_path).exists():
        diagnostics_text = Path(post_selection_diagnostics_path).read_text(encoding="utf-8")
        diagnostics_hash = hash_text(diagnostics_text)
        diagnostics = json.loads(diagnostics_text)
    if committee_report_path and Path(committee_report_path).exists():
        report_hash = hash_text(Path(committee_report_path).read_text(encoding="utf-8"))
    ledger_hash = None
    if ledger_path and Path(ledger_path).exists():
        ledger_hash = hash_text(Path(ledger_path).read_text(encoding="utf-8"))

    return {
        "schema_version": "ai_committee_decision_process.v1",
        "created_at": datetime.now(timezone.utc).isoformat(),
        "asof_date": feature_pack.get("asof_date"),
        "rebalance_date": feature_pack.get("rebalance_date"),
        "feature_pack_path": str(feature_path),
        "feature_pack_hash": feature_pack.get("feature_pack_hash") or hash_json(feature_pack),
        "resource_manifest_path": str(resource_manifest_path) if resource_manifest_path else None,
        "resource_manifest_hash": resource_hash,
        "resource_manifest": resource_manifest,
        "prompt_dir": str(prompt_root),
        "prompt_count": len(prompts),
        "response_count": sum(1 for item in prompts if item["response_path"]),
        "prompts": prompts,
        "transcript": transcript,
        "post_selection_diagnostics_path": str(post_selection_diagnostics_path) if post_selection_diagnostics_path else None,
        "post_selection_diagnostics_hash": diagnostics_hash,
        "post_selection_diagnostics": diagnostics,
        "committee_report_path": str(committee_report_path) if committee_report_path else None,
        "committee_report_hash": report_hash,
        "ledger_path": str(ledger_path) if ledger_path else None,
        "ledger_hash": ledger_hash,
    }


def write_decision_process_record(
    *,
    output_path: str | Path,
    feature_pack_path: str | Path,
    prompt_dir: str | Path,
    resource_manifest_path: str | Path | None = None,
    post_selection_diagnostics_path: str | Path | None = None,
    committee_report_path: str | Path | None = None,
    ledger_path: str | Path | None = None,
) -> Path:
    record = build_decision_process_record(
        feature_pack_path=feature_pack_path,
        prompt_dir=prompt_dir,
        resource_manifest_path=resource_manifest_path,
        post_selection_diagnostics_path=post_selection_diagnostics_path,
        committee_report_path=committee_report_path,
        ledger_path=ledger_path,
    )
    out = Path(output_path)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(record, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    return out
