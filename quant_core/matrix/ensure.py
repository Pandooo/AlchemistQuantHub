"""Deprecated compatibility alias — 请改用 ``MatrixBuildExecutor``。"""

from __future__ import annotations

import warnings
from dataclasses import dataclass, field
from pathlib import Path

from quant_core.matrix.executor import MatrixBuildError, MatrixBuildExecutor


class MatrixEnsureError(MatrixBuildError):
    """兼容旧异常类型。"""


@dataclass
class MatrixEnsureResult:
    name: str
    status: str
    paths: list[Path] = field(default_factory=list)
    message: str = ""


def ensure_matrix(
    name: str,
    *,
    matrix_root: str | Path = ".data/matrix",
    project_root: str | Path | None = None,
    force: bool = False,
) -> MatrixEnsureResult:
    warnings.warn(
        "ensure_matrix is deprecated; use MatrixBuildExecutor().build(name) directly.",
        DeprecationWarning,
        stacklevel=2,
    )
    res = MatrixBuildExecutor(matrix_root=matrix_root, project_root=project_root).build(name, force=force)
    return MatrixEnsureResult(name=name, status="built" if res.paths else "skipped", paths=list(res.paths))
