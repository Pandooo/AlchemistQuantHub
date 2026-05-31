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


def main() -> int:
    parser = argparse.ArgumentParser(description="Audit AI committee replay artifacts")
    parser.add_argument("--strategy-py", default=None)
    parser.add_argument("--feature-pack", action="append", default=[])
    parser.add_argument("--feature-pack-dir", action="append", default=[])
    parser.add_argument("--ledger-dir", default=None)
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

    if issues:
        print(json.dumps({"status": "FAIL", "issues": issues}, ensure_ascii=False, indent=2))
        return 1
    print(json.dumps({"status": "PASS", "issues": []}, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
