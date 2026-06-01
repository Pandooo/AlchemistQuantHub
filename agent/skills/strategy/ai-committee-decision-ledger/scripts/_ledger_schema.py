"""Schema and hashing utilities for AI committee artifacts."""
from __future__ import annotations

import json
import re
from datetime import datetime
from hashlib import sha256
from pathlib import Path
from typing import Any


REQUIRED_LEDGER_FIELDS = (
    "decision_id",
    "asof_date",
    "rebalance_date",
    "strategy_boundary_hash",
    "feature_pack_hash",
    "agent_roster",
    "rounds",
    "manager_decision",
    "factor_weights",
    "risk_budget",
    "portfolio_constraints",
    "llm_provider",
    "model",
    "prompt_hash",
    "response_hash",
    "created_at",
)

ALLOWED_FEATURE_INPUT_TYPES = {
    "factor_standard",
    "factor_cache",
    "matrix",
    "strategy_standard",
}

_HEX64 = re.compile(r"^[0-9a-f]{64}$")


def canonical_json(data: Any) -> str:
    """Return stable JSON text used for artifact hashes."""
    return json.dumps(data, ensure_ascii=False, sort_keys=True, separators=(",", ":"))


def hash_json(data: Any) -> str:
    return sha256(canonical_json(data).encode("utf-8")).hexdigest()


def hash_text(text: str) -> str:
    return sha256(text.encode("utf-8")).hexdigest()


def _is_date(value: Any) -> bool:
    try:
        datetime.fromisoformat(str(value).replace("Z", "+00:00"))
    except ValueError:
        return False
    return True


def _date_le(left: Any, right: Any) -> bool:
    return datetime.fromisoformat(str(left)) <= datetime.fromisoformat(str(right))


def _check_hash(value: Any, field: str, issues: list[str]) -> None:
    if not isinstance(value, str) or not value:
        issues.append(f"{field} must be a non-empty string")
        return
    if len(value) == 64 and not _HEX64.match(value):
        issues.append(f"{field} looks like sha256 but is not lowercase hex")


def validate_ledger_record(record: dict[str, Any]) -> list[str]:
    """Return validation issues for one decision ledger record."""
    issues: list[str] = []
    if not isinstance(record, dict):
        return ["ledger record must be an object"]

    for field in REQUIRED_LEDGER_FIELDS:
        if field not in record:
            issues.append(f"missing required field: {field}")

    for field in ("asof_date", "rebalance_date", "created_at"):
        if field in record and not _is_date(record[field]):
            issues.append(f"{field} must be ISO date/datetime")

    if "asof_date" in record and "rebalance_date" in record:
        if _is_date(record["asof_date"]) and _is_date(record["rebalance_date"]):
            if not _date_le(record["asof_date"], record["rebalance_date"]):
                issues.append("asof_date must be <= rebalance_date")

    for field in (
        "strategy_boundary_hash",
        "feature_pack_hash",
        "prompt_hash",
        "response_hash",
    ):
        if field in record:
            _check_hash(record[field], field, issues)

    roster = record.get("agent_roster")
    if not isinstance(roster, dict):
        issues.append("agent_roster must be an object")
    else:
        if not roster.get("manager"):
            issues.append("agent_roster.manager is required")
        researchers = roster.get("researchers")
        if not isinstance(researchers, list) or not researchers:
            issues.append("agent_roster.researchers must be a non-empty list")

    if not isinstance(record.get("rounds"), list):
        issues.append("rounds must be a list")
    if "next_round_decision" in record and not isinstance(record["next_round_decision"], dict):
        issues.append("next_round_decision must be an object")

    manager_decision = record.get("manager_decision")
    if not isinstance(manager_decision, dict):
        issues.append("manager_decision must be an object")

    weights = record.get("factor_weights")
    if not isinstance(weights, dict):
        issues.append("factor_weights must be an object")
    elif manager_decision and manager_decision.get("status") != "decision_failed":
        numeric = [v for v in weights.values() if isinstance(v, int | float)]
        if not numeric:
            issues.append("factor_weights must contain numeric weights unless decision_failed")

    for field in ("risk_budget", "portfolio_constraints"):
        if field in record and not isinstance(record[field], dict):
            issues.append(f"{field} must be an object")

    return issues


def validate_feature_pack(pack: dict[str, Any]) -> list[str]:
    """Validate PIT boundary and input provenance for a feature pack."""
    issues: list[str] = []
    if not isinstance(pack, dict):
        return ["feature pack must be an object"]
    for field in ("schema_version", "asof_date", "rebalance_date", "inputs", "factor_summaries"):
        if field not in pack:
            issues.append(f"missing required field: {field}")
    if "asof_date" in pack and not _is_date(pack["asof_date"]):
        issues.append("asof_date must be ISO date")
    if "rebalance_date" in pack and not _is_date(pack["rebalance_date"]):
        issues.append("rebalance_date must be ISO date")
    if "asof_date" in pack and "rebalance_date" in pack:
        if _is_date(pack["asof_date"]) and _is_date(pack["rebalance_date"]):
            if not _date_le(pack["asof_date"], pack["rebalance_date"]):
                issues.append("feature pack asof_date must be <= rebalance_date")

    asof = pack.get("asof_date")
    inputs = pack.get("inputs", [])
    if not isinstance(inputs, list):
        issues.append("inputs must be a list")
    else:
        for i, item in enumerate(inputs):
            if not isinstance(item, dict):
                issues.append(f"inputs[{i}] must be an object")
                continue
            source_type = item.get("source_type")
            if source_type not in ALLOWED_FEATURE_INPUT_TYPES:
                issues.append(f"inputs[{i}].source_type is not allowed: {source_type}")
            max_date = item.get("max_observed_date")
            if asof and max_date and _is_date(str(max_date)) and _is_date(str(asof)):
                if not _date_le(str(max_date), str(asof)):
                    issues.append(
                        f"inputs[{i}] uses future data: max_observed_date {max_date} > asof_date {asof}"
                    )
            if source_type == "matrix" and not item.get("metadata_md"):
                issues.append(f"inputs[{i}] matrix input must record metadata_md")

    summaries = pack.get("factor_summaries", {})
    if not isinstance(summaries, dict):
        issues.append("factor_summaries must be an object")
    elif asof:
        for code, summary in summaries.items():
            if not isinstance(summary, dict):
                issues.append(f"factor_summaries[{code}] must be an object")
                continue
            last_date = summary.get("last_observed_date")
            if last_date and _is_date(str(last_date)) and _is_date(str(asof)):
                if not _date_le(str(last_date), str(asof)):
                    issues.append(
                        f"factor {code} uses future data: {last_date} > {asof}"
                    )
    return issues


def build_ledger_record(feature_pack: dict[str, Any], committee_report: dict[str, Any]) -> dict[str, Any]:
    feature_pack_hash = feature_pack.get("feature_pack_hash") or hash_json(feature_pack)
    committee_report_hash = hash_json(committee_report)
    boundary = feature_pack.get("strategy_boundary") or {}
    rebalance_date = committee_report.get("rebalance_date", feature_pack["rebalance_date"])
    decision_id = f"{rebalance_date}__{feature_pack_hash[:12]}__{committee_report_hash[:12]}"
    return {
        "decision_id": decision_id,
        "asof_date": committee_report.get("asof_date", feature_pack["asof_date"]),
        "rebalance_date": rebalance_date,
        "strategy_boundary_hash": hash_json(boundary),
        "feature_pack_hash": feature_pack_hash,
        "committee_report_hash": committee_report_hash,
        "agent_roster": committee_report["agent_roster"],
        "rounds": committee_report["rounds"],
        "next_round_decision": committee_report.get("next_round_decision", {}),
        "manager_decision": committee_report["manager_decision"],
        "factor_weights": committee_report.get("factor_weights", {}),
        "risk_budget": committee_report.get("risk_budget", {}),
        "portfolio_constraints": committee_report.get("portfolio_constraints", {}),
        "llm_provider": committee_report.get("llm_provider", ""),
        "model": committee_report.get("model", ""),
        "prompt_hash": committee_report.get("prompt_hash", ""),
        "response_hash": committee_report.get("response_hash", hash_json(committee_report)),
        "created_at": committee_report.get("created_at", ""),
    }


def append_ledger_record(record: dict[str, Any], ledger_dir: str | Path) -> Path:
    """Write a ledger record using append-only semantics.

    If the target file already exists, identical content is accepted and different
    content is rejected.
    """
    issues = validate_ledger_record(record)
    if issues:
        raise ValueError("; ".join(issues))
    out_dir = Path(ledger_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    safe_id = str(record["decision_id"]).replace("/", "_")
    path = out_dir / f"{record['rebalance_date']}__{safe_id}.json"
    text = json.dumps(record, ensure_ascii=False, indent=2, sort_keys=True) + "\n"
    if path.exists():
        if path.read_text(encoding="utf-8") != text:
            raise FileExistsError(f"ledger record already exists with different content: {path}")
        return path
    path.write_text(text, encoding="utf-8")
    return path


def load_ledger_records(ledger_dir: str | Path) -> list[dict[str, Any]]:
    records: list[dict[str, Any]] = []
    for path in sorted(Path(ledger_dir).glob("*.json")):
        records.append(json.loads(path.read_text(encoding="utf-8")))
    return records
