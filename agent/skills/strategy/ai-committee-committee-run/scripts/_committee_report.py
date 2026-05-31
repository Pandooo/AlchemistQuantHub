"""Committee report normalization and deterministic fallback."""
from __future__ import annotations

import argparse
import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from _committee_schema import hash_json, hash_text, validate_feature_pack


DEFAULT_RESEARCHERS = ["growth", "value", "large_cap", "small_cap"]


def _factor_codes(feature_pack: dict[str, Any]) -> list[str]:
    summaries = feature_pack.get("factor_summaries") or {}
    return sorted(str(code) for code in summaries)


def _equal_weights(codes: list[str]) -> dict[str, float]:
    if not codes:
        return {}
    weight = 1.0 / len(codes)
    return {code: weight for code in codes}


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
        "agent_roster": {
            "manager": "manager",
            "researchers": DEFAULT_RESEARCHERS,
        },
        "initial_opinions": researchers,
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


def _validate_report(report: dict[str, Any]) -> list[str]:
    issues: list[str] = []
    for field in (
        "asof_date",
        "rebalance_date",
        "feature_pack_hash",
        "agent_roster",
        "rounds",
        "manager_decision",
        "factor_weights",
    ):
        if field not in report:
            issues.append(f"missing committee report field: {field}")
    if "rounds" in report and (not isinstance(report["rounds"], list) or not report["rounds"]):
        issues.append("rounds must be a non-empty list")
    if "manager_decision" in report and not isinstance(report["manager_decision"], dict):
        issues.append("manager_decision must be an object")
    if "factor_weights" in report and not isinstance(report["factor_weights"], dict):
        issues.append("factor_weights must be an object")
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
        "agent_roster": raw_response.get(
            "agent_roster",
            {"manager": "manager", "researchers": DEFAULT_RESEARCHERS},
        ),
        "initial_opinions": raw_response.get("initial_opinions", []),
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
    issues = _validate_report(report)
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
