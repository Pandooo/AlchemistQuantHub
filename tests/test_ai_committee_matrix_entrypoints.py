from __future__ import annotations

import ast
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
AI_COMMITTEE_ROOT = ROOT / "agent" / "skills" / "strategy"
AI_COMMITTEE_DIRS = (
    "ai-committee-feature-pack",
    "ai-committee-decision-ledger",
    "ai-committee-committee-run",
    "ai-committee-construct",
)


def _python_files() -> list[Path]:
    files: list[Path] = []
    for name in AI_COMMITTEE_DIRS:
        root = AI_COMMITTEE_ROOT / name
        if root.exists():
            files.extend(path for path in root.rglob("*.py") if path.is_file())
    return sorted(files)


def test_ai_committee_matrix_inputs_use_standard_matrix_adapter() -> None:
    violations: list[str] = []
    for path in _python_files():
        tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
        for node in ast.walk(tree):
            if not isinstance(node, ast.ImportFrom):
                continue
            module = node.module or ""
            imported_names = {alias.name for alias in node.names}
            if module == "quant_core.data.adapter" and "MatrixAdapter" in imported_names:
                violations.append(
                    f"{path.relative_to(ROOT)}: from quant_core.data.adapter import MatrixAdapter"
                )

    assert violations == []
