from __future__ import annotations

import ast
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
SOURCE_ROOTS = (
    ROOT / "data" / "pipeline" / "sources",
    ROOT / "agent" / "skills" / "data" / "data-pipeline-update" / "scripts",
)
LOW_LEVEL_MODULES = {
    "quant_core.data.adapter.raw_to_matrix",
    "quant_core.data.adapter.matrix_updater",
}
LOW_LEVEL_NAMES = {"raw_to_matrix", "convert", "MatrixUpdater"}


def _python_files() -> list[Path]:
    files: list[Path] = []
    for root in SOURCE_ROOTS:
        files.extend(path for path in root.rglob("*.py") if path.is_file())
    return sorted(files)


def test_source_builders_use_standard_matrix_facade() -> None:
    violations: list[str] = []
    for path in _python_files():
        tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
        for node in ast.walk(tree):
            if not isinstance(node, ast.ImportFrom):
                continue
            module = node.module or ""
            imported_names = {alias.name for alias in node.names}
            if module in LOW_LEVEL_MODULES or (
                module == "quant_core.data.adapter"
                and bool(imported_names & LOW_LEVEL_NAMES)
            ):
                rel = path.relative_to(ROOT)
                names = ", ".join(sorted(imported_names & LOW_LEVEL_NAMES or imported_names))
                violations.append(f"{rel}: from {module} import {names}")

    assert violations == []
