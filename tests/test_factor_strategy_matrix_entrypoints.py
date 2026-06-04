from __future__ import annotations

import ast
import re
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
CODE_ROOTS = (
    ROOT / "quant_core" / "factor",
    ROOT / "quant_core" / "strategy",
    ROOT / "quant_core" / "data" / "rqalpha_bridge",
    ROOT / "factor" / "standard",
    ROOT / "strategy" / "standard",
    ROOT / "agent" / "skills" / "factor",
    ROOT / "agent" / "skills" / "strategy",
)
OLD_MATRIX_MODULES = {
    "quant_core.data.adapter",
    "quant_core.data.adapter.matrix_query",
    "quant_core.data.adapter.matrix_catalog",
}
PUBLIC_MATRIX_NAMES = {"MatrixAdapter", "MatrixCatalog"}
OLD_DOC_TOKENS = (
    "quant_core.data.adapter.MatrixAdapter",
    "quant_core.data.adapter.MatrixCatalog",
)
RESEARCH_ROOTS = (
    ROOT / "factor" / "research",
    ROOT / "strategy" / "research",
)
RESEARCH_OLD_MATRIX_PATTERN = re.compile(
    r"from quant_core\.data\.adapter import MatrixAdapter|"
    r"from quant_core\.data\.adapter import raw_to_matrix|"
    r"from quant_core\.data\.adapter\.raw_to_matrix import convert|"
    r"\.data/matrix|pd\.read_parquet\([^\n]*matrix|MATRIX_ROOT|matrix_root"
)
RESEARCH_MATRIX_WARNING = "AQH matrix治理警告"


def _files(suffix: str) -> list[Path]:
    files: list[Path] = []
    for root in CODE_ROOTS:
        if root.exists():
            files.extend(path for path in root.rglob(f"*{suffix}") if path.is_file())
    return sorted(files)


def test_factor_strategy_matrix_imports_use_standard_facade() -> None:
    violations: list[str] = []
    for path in _files(".py"):
        tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
        for node in ast.walk(tree):
            if not isinstance(node, ast.ImportFrom):
                continue
            module = node.module or ""
            imported_names = {alias.name for alias in node.names}
            if module in OLD_MATRIX_MODULES and imported_names & PUBLIC_MATRIX_NAMES:
                names = ", ".join(sorted(imported_names & PUBLIC_MATRIX_NAMES))
                violations.append(f"{path.relative_to(ROOT)}: from {module} import {names}")

    assert violations == []


def test_factor_strategy_matrix_docs_use_standard_facade() -> None:
    violations: list[str] = []
    for path in _files(".md"):
        text = path.read_text(encoding="utf-8")
        for token in OLD_DOC_TOKENS:
            if token in text:
                violations.append(f"{path.relative_to(ROOT)}: {token}")

    assert violations == []


def test_research_matrix_legacy_entrypoints_are_explicitly_warned() -> None:
    violations: list[str] = []
    for root in RESEARCH_ROOTS:
        if not root.exists():
            continue
        for path in sorted(root.rglob("*.py")):
            text = path.read_text(encoding="utf-8")
            if RESEARCH_OLD_MATRIX_PATTERN.search(text) and RESEARCH_MATRIX_WARNING not in text:
                violations.append(str(path.relative_to(ROOT)))

    assert violations == []
