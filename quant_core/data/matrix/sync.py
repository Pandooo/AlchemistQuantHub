"""Post-operation synchronization helpers for matrix storage."""

from __future__ import annotations

from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Literal

from quant_core.data.adapter.catalog_builder import rebuild as rebuild_matrix_catalog
from quant_core.data.adapter.catalog_builder import rebuild_temp as rebuild_temp_catalog

MatrixLayer = Literal["matrix", "temp_matrix"]


@dataclass(slots=True)
class MatrixSyncResult:
    """Structured result emitted after matrix writes/deletes."""

    catalog_path: Path | None
    state_index_status: str
    state_index_error: str | None = None

    def to_dict(self) -> dict[str, str | None]:
        payload = asdict(self)
        payload["catalog_path"] = str(self.catalog_path) if self.catalog_path else None
        return payload


def infer_project_root(matrix_root: Path) -> Path:
    """Infer project root from ``.data/<layer>`` style matrix roots."""

    root = matrix_root.resolve()
    if root.name in {"matrix", "temp_matrix"} and root.parent.name == ".data":
        return root.parent.parent
    return Path.cwd()


def infer_layer(matrix_root: Path) -> MatrixLayer:
    if matrix_root.name == "temp_matrix":
        return "temp_matrix"
    return "matrix"


def _scan_state_index(project_root: Path) -> tuple[str, str | None]:
    try:
        from quant_core.state_index.scanner import scan_matrix

        scan_matrix(root=project_root)
    except Exception as exc:  # pragma: no cover - defensive reporting
        return "failed", str(exc)
    return "scanned", None


def post_matrix_operation(
    matrix_root: Path,
    *,
    layer: MatrixLayer | None = None,
    project_root: Path | None = None,
    rebuild_catalog_after: bool = True,
    scan_state: bool = True,
) -> MatrixSyncResult:
    """Refresh derived matrix indexes after a write/delete operation.

    Registry files are intentionally not rewritten here. They are governance
    contracts, not file-system projections.
    """

    resolved_root = matrix_root.resolve()
    resolved_layer = layer or infer_layer(resolved_root)
    resolved_project_root = project_root.resolve() if project_root else infer_project_root(resolved_root)

    catalog_path: Path | None = None
    if rebuild_catalog_after:
        if resolved_layer == "temp_matrix":
            catalog_path = rebuild_temp_catalog(resolved_root)
        else:
            catalog_path = rebuild_matrix_catalog(resolved_root)

    expected_root = resolved_project_root / ".data" / resolved_layer
    is_project_layer_root = resolved_root == expected_root.resolve()

    state_status = "skipped"
    state_error = None
    if scan_state and is_project_layer_root:
        state_status, state_error = _scan_state_index(resolved_project_root)

    return MatrixSyncResult(
        catalog_path=catalog_path,
        state_index_status=state_status,
        state_index_error=state_error,
    )
