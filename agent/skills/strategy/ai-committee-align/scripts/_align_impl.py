"""Audit helpers for AI committee strategy replay safety."""
from __future__ import annotations

import argparse
import ast
import json
from pathlib import Path
from typing import Any

from _align_schema import (
    load_ledger_records,
    validate_feature_pack,
    validate_ledger_record,
)


FORBIDDEN_HANDLE_BAR_PATTERNS = (
    "openai",
    "anthropic",
    "claude",
    "ChatCompletion",
    "Responses",
    "llm",
    "pd.read_parquet",
    "read_parquet(",
    "MatrixAdapter(",
)


class _HandleBarVisitor(ast.NodeVisitor):
    def __init__(self) -> None:
        self.handle_bar_nodes: list[ast.FunctionDef] = []

    def visit_FunctionDef(self, node: ast.FunctionDef) -> Any:  # noqa: N802
        if node.name == "handle_bar":
            self.handle_bar_nodes.append(node)
        self.generic_visit(node)


def _node_source_lines(source: str, node: ast.AST) -> str:
    lines = source.splitlines()
    start = getattr(node, "lineno", 1)
    end = getattr(node, "end_lineno", start)
    return "\n".join(lines[start - 1:end])


def audit_strategy_source(path: str | Path) -> list[str]:
    """Static checks that handle_bar is replay-only."""
    src_path = Path(path)
    source = src_path.read_text(encoding="utf-8")
    issues: list[str] = []
    try:
        tree = ast.parse(source)
    except SyntaxError as exc:
        return [f"strategy.py syntax error: {exc}"]
    visitor = _HandleBarVisitor()
    visitor.visit(tree)
    if not visitor.handle_bar_nodes:
        return ["strategy.py does not define handle_bar"]
    for node in visitor.handle_bar_nodes:
        block = _node_source_lines(source, node)
        for pattern in FORBIDDEN_HANDLE_BAR_PATTERNS:
            if pattern in block:
                issues.append(f"handle_bar contains forbidden pattern: {pattern}")
    return issues


def audit_feature_pack_file(path: str | Path) -> list[str]:
    pack = json.loads(Path(path).read_text(encoding="utf-8"))
    return validate_feature_pack(pack)


def audit_ledger_dir(path: str | Path) -> list[str]:
    issues: list[str] = []
    records = load_ledger_records(path)
    if not records:
        return ["decision ledger is empty"]
    seen_ids: set[str] = set()
    for record in records:
        decision_id = str(record.get("decision_id"))
        if decision_id in seen_ids:
            issues.append(f"duplicate decision_id: {decision_id}")
        seen_ids.add(decision_id)
        issues.extend(validate_ledger_record(record))
    return issues


def _read_json(path: str | Path) -> dict[str, Any]:
    return json.loads(Path(path).read_text(encoding="utf-8"))


def _latest_ledger_records_by_rebalance(ledger_dir: Path) -> dict[str, tuple[Path, dict[str, Any]]]:
    latest: dict[str, tuple[Path, dict[str, Any]]] = {}
    for path in sorted(ledger_dir.glob("*.json")):
        record = _read_json(path)
        rebalance_date = str(record.get("rebalance_date") or "")
        if not rebalance_date:
            continue
        previous = latest.get(rebalance_date)
        if previous is None or (path.stat().st_mtime_ns, path.name) >= (previous[0].stat().st_mtime_ns, previous[0].name):
            latest[rebalance_date] = (path, record)
    return latest


def audit_rebalance_decision_gate(
    round_dir: str | Path,
    *,
    require_target_weights: bool = True,
    require_decision_process: bool = False,
    strict_asof_before_rebalance: bool = True,
) -> list[str]:
    """Check that each scheduled rebalance has a replayable pre-bar decision."""
    root = Path(round_dir)
    feature_dir = root / "feature_packs"
    ledger_dir = root / "decision_ledger"
    if not feature_dir.exists():
        return [f"round_dir feature_packs missing: {feature_dir}"]
    if not ledger_dir.exists():
        return [f"round_dir decision_ledger missing: {ledger_dir}"]

    issues: list[str] = []
    ledgers = _latest_ledger_records_by_rebalance(ledger_dir)
    for feature_path in sorted(feature_dir.glob("*.json")):
        feature_pack = _read_json(feature_path)
        rebalance_date = str(feature_pack.get("rebalance_date") or feature_path.stem)
        asof_date = str(feature_pack.get("asof_date") or "")
        if not asof_date:
            issues.append(f"{rebalance_date}: feature pack missing asof_date")
            continue
        if strict_asof_before_rebalance and asof_date >= rebalance_date:
            issues.append(
                f"{rebalance_date}: asof_date must be strictly before rebalance_date for pre-bar decision gate"
            )
        latest = ledgers.get(rebalance_date)
        if latest is None:
            issues.append(f"{rebalance_date}: missing decision ledger before handle_bar replay")
            continue
        ledger_path, record = latest
        record_asof = str(record.get("asof_date") or "")
        if record_asof != asof_date:
            issues.append(f"{rebalance_date}: ledger asof_date {record_asof} != feature pack asof_date {asof_date}")
        record_feature_hash = str(record.get("feature_pack_hash") or "")
        pack_feature_hash = str(feature_pack.get("feature_pack_hash") or "")
        if pack_feature_hash and record_feature_hash != pack_feature_hash:
            issues.append(f"{rebalance_date}: ledger feature_pack_hash does not match feature pack")
        manager_decision = record.get("manager_decision") or {}
        if not isinstance(manager_decision, dict):
            issues.append(f"{rebalance_date}: ledger manager_decision must be an object")
            continue
        target_weights = manager_decision.get("target_weights") or {}
        if require_target_weights and not target_weights:
            issues.append(f"{rebalance_date}: ledger missing manager_decision.target_weights")
        portfolio_build = manager_decision.get("portfolio_build") or {}
        if require_target_weights and not portfolio_build:
            issues.append(f"{rebalance_date}: ledger missing manager_decision.portfolio_build")
        if require_decision_process:
            process_path = root / "decision_process" / f"{rebalance_date}.json"
            if not process_path.exists():
                issues.append(f"{rebalance_date}: missing decision_process record")
            else:
                process = _read_json(process_path)
                ledger_ref = str(
                    process.get("ledger_path")
                    or (process.get("artifacts") or {}).get("decision_ledger", {}).get("path")
                    or ""
                )
                if ledger_ref and Path(ledger_ref).name != ledger_path.name:
                    issues.append(f"{rebalance_date}: decision_process does not point to latest ledger")
    return issues


def main() -> int:
    parser = argparse.ArgumentParser(description="Audit AI committee replay artifacts")
    parser.add_argument("--strategy-py", default=None)
    parser.add_argument("--feature-pack", action="append", default=[])
    parser.add_argument("--feature-pack-dir", action="append", default=[])
    parser.add_argument("--ledger-dir", default=None)
    parser.add_argument("--round-dir", default=None, help="Audit each feature_pack has a replayable pre-bar ledger decision")
    parser.add_argument("--require-decision-process", action="store_true")
    parser.add_argument("--allow-asof-on-rebalance", action="store_true")
    args = parser.parse_args()

    issues: list[str] = []
    if args.strategy_py:
        issues.extend(audit_strategy_source(args.strategy_py))
    for fp in args.feature_pack:
        issues.extend(audit_feature_pack_file(fp))
    for fp_dir in args.feature_pack_dir:
        for path in sorted(Path(fp_dir).glob("*.json")):
            issues.extend(audit_feature_pack_file(path))
    if args.ledger_dir:
        issues.extend(audit_ledger_dir(args.ledger_dir))
    if args.round_dir:
        issues.extend(
            audit_rebalance_decision_gate(
                args.round_dir,
                require_decision_process=args.require_decision_process,
                strict_asof_before_rebalance=not args.allow_asof_on_rebalance,
            )
        )

    if issues:
        print(json.dumps({"status": "FAIL", "issues": issues}, ensure_ascii=False, indent=2))
        return 1
    print(json.dumps({"status": "PASS", "issues": []}, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
