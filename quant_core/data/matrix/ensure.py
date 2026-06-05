"""Deprecated compatibility aliases for registry-backed matrix builds."""

from __future__ import annotations

import warnings
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from quant_core.data.matrix.executor import MatrixBuildError, MatrixBuildExecutor, MatrixBuildResult


class MatrixEnsureError(MatrixBuildError):
    """Raised when deprecated ensure cannot build the requested matrix."""


@dataclass(frozen=True)
class MatrixEnsureResult:
    name: str
    status: str
    paths: tuple[Path, ...]
    contract_id: str | None = None
    message: str = ""

    def to_dict(self) -> dict[str, Any]:
        return {
            "name": self.name,
            "status": self.status,
            "paths": [str(path) for path in self.paths],
            "contract_id": self.contract_id,
            "message": self.message,
        }


def ensure_matrix(
    name: str,
    *,
    matrix_root: str | Path = ".data/matrix",
    temp_matrix_root: str | Path | None = None,
    registry_path: str | Path | None = None,
    project_root: str | Path | None = None,
    force: bool = False,
    _seen: set[str] | None = None,
) -> MatrixEnsureResult:
    """Deprecated alias for :class:`MatrixBuildExecutor`.

    Use ``python -m quant_core.data.matrix build --from-registry <name>`` or
    ``MatrixBuildExecutor.build(name)`` for explicit matrix construction.
    """

    warnings.warn(
        "ensure_matrix() is deprecated; use MatrixBuildExecutor.build() or "
        "`python -m quant_core.data.matrix build --from-registry <name>`.",
        DeprecationWarning,
        stacklevel=2,
    )
    executor = MatrixBuildExecutor(
        matrix_root=matrix_root,
        temp_matrix_root=temp_matrix_root,
        registry_path=registry_path,
        project_root=project_root,
    )
    try:
        result: MatrixBuildResult = executor.build(name, force=force, _seen=_seen)
    except MatrixBuildError as exc:
        raise MatrixEnsureError(str(exc)) from exc
    return MatrixEnsureResult(
        name=result.name,
        status=result.status,
        paths=result.paths,
        contract_id=result.contract_id,
        message=result.message,
    )
