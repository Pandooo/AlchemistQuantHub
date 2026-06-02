"""Committee report normalization and deterministic fallback."""
from __future__ import annotations

import argparse
import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from _committee_schema import hash_json, hash_text, validate_feature_pack


DEFAULT_RESEARCHERS = ["growth", "value", "large_cap", "small_cap"]
NEXT_ROUND_DECISION_FIELD = "next_round_decision"
FINAL_MANAGER_ACTIONS = {"final_decision", "decision_failed"}


def _factor_codes(feature_pack: dict[str, Any]) -> list[str]:
    summaries = feature_pack.get("factor_summaries") or {}
    return sorted(str(code) for code in summaries)


def _equal_weights(codes: list[str]) -> dict[str, float]:
    if not codes:
        return {}
    weight = 1.0 / len(codes)
    return {code: weight for code in codes}


def _final_next_round_decision(*, current_round: int, max_rounds: int, reason: str) -> dict[str, Any]:
    return {
        "action": "final_decision",
        "current_round": current_round,
        "max_rounds": max_rounds,
        "can_open_next_round": False,
        "next_round_questions": [],
        "reason": reason,
        "required_response": "none",
    }


def _fallback_report(
    *,
    feature_pack: dict[str, Any],
    provider: str,
    model: str,
    rounds_requested: int,
) -> dict[str, Any]:
    codes = _factor_codes(feature_pack)
    factor_weights = _equal_weights(codes)
    researchers = [
        {
            "researcher": name,
            "view": "fallback_no_llm",
            "preferred_factors": codes,
            "risk_notes": ["LLM committee unavailable; deterministic equal-weight fallback used."],
        }
        for name in DEFAULT_RESEARCHERS
    ]
    rounds = []
    for round_no in range(1, max(1, rounds_requested) + 1):
        rounds.append(
            {
                "round": round_no,
                "speeches": [
                    {
                        "researcher": name,
                        "argument": "fallback_no_llm",
                        "critiques": [],
                    }
                    for name in DEFAULT_RESEARCHERS
                ],
            }
        )
    return {
        "schema_version": "ai_committee_report.v1",
        "asof_date": feature_pack["asof_date"],
        "rebalance_date": feature_pack["rebalance_date"],
        "feature_pack_hash": feature_pack.get("feature_pack_hash") or hash_json(feature_pack),
        NEXT_ROUND_DECISION_FIELD: _final_next_round_decision(
            current_round=max(0, rounds_requested),
            max_rounds=max(0, rounds_requested),
            reason="LLM committee unavailable; deterministic fallback finalized the factor allocation.",
        ),
        "agent_roster": {
            "manager": "manager",
            "researchers": DEFAULT_RESEARCHERS,
        },
        "initial_opinions": researchers,
        "research_dossiers": researchers,
        "rounds": rounds,
        "manager_decision": {
            "status": "fallback_no_llm",
            "selected_factors": codes,
            "style_tilts": {},
            "confidence": 0.0,
            "rejected_factors": [],
            "rationale": "No validated LLM response was supplied.",
        },
        "factor_weights": factor_weights,
        "risk_budget": {},
        "portfolio_constraints": {},
        "llm_provider": provider,
        "model": model,
        "prompt_hash": hash_text("fallback_no_llm"),
        "response_hash": hash_text("fallback_no_llm"),
        "created_at": datetime.now(timezone.utc).isoformat(),
    }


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
    return isinstance(diagnostics, dict) and diagnostics.get("required") is True


def _validate_report(report: dict[str, Any], *, feature_pack: dict[str, Any] | None = None) -> list[str]:
    issues: list[str] = []
    for field in (
        "asof_date",
        "rebalance_date",
        "feature_pack_hash",
        NEXT_ROUND_DECISION_FIELD,
        "agent_roster",
        "rounds",
        "manager_decision",
        "factor_weights",
    ):
        if field not in report:
            issues.append(f"missing committee report field: {field}")
    if "rounds" in report and not isinstance(report["rounds"], list):
        issues.append("rounds must be a list")
    next_round_decision = report.get(NEXT_ROUND_DECISION_FIELD)
    if not isinstance(next_round_decision, dict):
        issues.append(f"{NEXT_ROUND_DECISION_FIELD} must be an object")
    else:
        action = next_round_decision.get("action")
        if action not in FINAL_MANAGER_ACTIONS:
            issues.append(
                f"{NEXT_ROUND_DECISION_FIELD}.action must be final_decision or decision_failed in committee reports"
            )
        if next_round_decision.get("can_open_next_round") is not False:
            issues.append(f"{NEXT_ROUND_DECISION_FIELD}.can_open_next_round must be false for final reports")
        if next_round_decision.get("next_round_questions") not in ([], None):
            issues.append(f"{NEXT_ROUND_DECISION_FIELD}.next_round_questions must be empty for final reports")
        for field in ("current_round", "max_rounds", "reason"):
            if field not in next_round_decision:
                issues.append(f"{NEXT_ROUND_DECISION_FIELD}.{field} is required")
    if "manager_decision" in report and not isinstance(report["manager_decision"], dict):
        issues.append("manager_decision must be an object")
    if "factor_weights" in report and not isinstance(report["factor_weights"], dict):
        issues.append("factor_weights must be an object")
    if _requires_post_selection_diagnostics(feature_pack):
        manager_decision = report.get("manager_decision") or {}
        review = manager_decision.get("post_selection_diagnostics_review") if isinstance(manager_decision, dict) else None
        status = manager_decision.get("status") if isinstance(manager_decision, dict) else None
        if status != "decision_failed" and (
            not isinstance(review, dict) or not review.get("diagnostics_hash")
        ):
            issues.append("post-selection diagnostics review is required by strategy_boundary")
    return issues


def build_committee_report(
    *,
    feature_pack: dict[str, Any],
    raw_response: dict[str, Any] | None = None,
    provider: str = "manual",
    model: str = "offline",
    rounds_requested: int = 3,
    prompt_hash: str | None = None,
) -> dict[str, Any]:
    """Normalize an LLM committee response or create deterministic fallback."""
    feature_issues = validate_feature_pack(feature_pack)
    if feature_issues:
        raise ValueError("; ".join(feature_issues))
    if raw_response is None:
        return _fallback_report(
            feature_pack=feature_pack,
            provider=provider,
            model=model,
            rounds_requested=rounds_requested,
        )
    report = {
        "schema_version": "ai_committee_report.v1",
        "asof_date": raw_response.get("asof_date", feature_pack["asof_date"]),
        "rebalance_date": raw_response.get("rebalance_date", feature_pack["rebalance_date"]),
        "feature_pack_hash": raw_response.get("feature_pack_hash", feature_pack.get("feature_pack_hash") or hash_json(feature_pack)),
        NEXT_ROUND_DECISION_FIELD: raw_response.get(NEXT_ROUND_DECISION_FIELD),
        "agent_roster": raw_response.get(
            "agent_roster",
            {"manager": "manager", "researchers": DEFAULT_RESEARCHERS},
        ),
        "initial_opinions": raw_response.get("initial_opinions", []),
        "research_dossiers": raw_response.get("research_dossiers", raw_response.get("initial_opinions", [])),
        "rounds": raw_response.get("rounds", []),
        "manager_decision": raw_response.get("manager_decision", {}),
        "factor_weights": raw_response.get("factor_weights", {}),
        "risk_budget": raw_response.get("risk_budget", {}),
        "portfolio_constraints": raw_response.get("portfolio_constraints", {}),
        "llm_provider": provider,
        "model": model,
        "prompt_hash": raw_response.get("prompt_hash", prompt_hash or hash_text("manual_response")),
        "response_hash": hash_json(raw_response),
        "created_at": raw_response.get("created_at", datetime.now(timezone.utc).isoformat()),
    }
    issues = _validate_report(report, feature_pack=feature_pack)
    if issues:
        raise ValueError("; ".join(issues))
    return report


def main() -> int:
    parser = argparse.ArgumentParser(description="Normalize AI committee response")
    parser.add_argument("--feature-pack", required=True)
    parser.add_argument("--raw-response", default=None)
    parser.add_argument("--output", required=True)
    parser.add_argument("--provider", default="manual")
    parser.add_argument("--model", default="offline")
    parser.add_argument("--rounds", type=int, default=3)
    parser.add_argument("--prompt-hash", default=None)
    args = parser.parse_args()

    feature_pack = json.loads(Path(args.feature_pack).read_text(encoding="utf-8"))
    raw = None
    if args.raw_response:
        raw = json.loads(Path(args.raw_response).read_text(encoding="utf-8"))
    report = build_committee_report(
        feature_pack=feature_pack,
        raw_response=raw,
        provider=args.provider,
        model=args.model,
        rounds_requested=args.rounds,
        prompt_hash=args.prompt_hash,
    )
    out = Path(args.output)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(report, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    print(out)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
