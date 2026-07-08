"""Protected matrix deletion utilities."""

from __future__ import annotations

from dataclasses import asdict, dataclass
from pathlib import Path

from quant_core.matrix.matrix_governance import default_temp_matrix_root, is_temp_matrix_name
from quant_core.matrix.sync import post_matrix_operation


class MatrixDeleteError(RuntimeError):
    """Raised when a matrix delete violates safety gates."""


@dataclass(frozen=True)
class MatrixDeletePlan:
    name: str
    layer: str
    parquet_path: str
    md_path: str
    existing_paths: tuple[str, ...]
    deprecated: bool
    requires_allow_active: bool

    def to_dict(self) -> dict[str, object]:
        return asdict(self)


@dataclass(frozen=True)
class MatrixDeleteResult:
    plan: MatrixDeletePlan
    deleted_paths: tuple[str, ...]
    catalog_path: str | None = None
    state_index_status: str | None = None
    state_index_error: str | None = None

    def to_dict(self) -> dict[str, object]:
        return {
            "plan": self.plan.to_dict(),
            "deleted_paths": list(self.deleted_paths),
            "catalog_path": self.catalog_path,
            "state_index_status": self.state_index_status,
            "state_index_error": self.state_index_error,
        }


class MatrixDeleter:
    """Delete matrix assets with base/temp routing and active-use safety."""

    def __init__(
        self,
        matrix_root: str | Path = ".data/matrix",
        *,
        temp_matrix_root: str | Path | None = None,
    ) -> None:
        self.matrix_root = Path(matrix_root)
        self.temp_matrix_root = (
            Path(temp_matrix_root)
            if temp_matrix_root is not None
            else default_temp_matrix_root(self.matrix_root)
        )

    def plan(self, name: str) -> MatrixDeletePlan:
        _validate_name(name)
        layer = "temp_matrix" if is_temp_matrix_name(name) else "matrix"
        root = self.temp_matrix_root if layer == "temp_matrix" else self.matrix_root
        matrix_dir = root / name  # 目录式存储 (日文件在其下)
        legacy_parquet = root / f"{name}.parquet"  # 迁移窗口旧单文件
        md = root / f"{name}.md"
        existing = tuple(
            str(p) for p in (matrix_dir, legacy_parquet, md) if p.exists()
        )
        deprecated = _metadata_is_deprecated(md)
        return MatrixDeletePlan(
            name=name,
            layer=layer,
            parquet_path=str(matrix_dir),
            md_path=str(md),
            existing_paths=existing,
            deprecated=deprecated,
            requires_allow_active=layer == "matrix" and not deprecated,
        )

    def delete(
        self,
        name: str,
        *,
        confirm: bool = False,
        allow_active: bool = False,
        rebuild_catalog_after: bool = True,
    ) -> MatrixDeleteResult:
        plan = self.plan(name)
        if not confirm:
            return MatrixDeleteResult(plan=plan, deleted_paths=())
        if plan.requires_allow_active and not allow_active:
            raise MatrixDeleteError(
                f"base matrix {name!r} 未标 deprecated, 删除需显式 allow_active=True"
            )
        import shutil

        deleted: list[str] = []
        for value in plan.existing_paths:
            path = Path(value)
            if path.is_dir():
                shutil.rmtree(path)
                deleted.append(str(path))
            elif path.exists():
                path.unlink()
                deleted.append(str(path))
        catalog_path = None
        state_index_status = None
        state_index_error = None
        if rebuild_catalog_after:
            root = self.temp_matrix_root if plan.layer == "temp_matrix" else self.matrix_root
            sync = post_matrix_operation(root, layer=plan.layer)  # type: ignore[arg-type]
            catalog_path = str(sync.catalog_path) if sync.catalog_path else None
            state_index_status = sync.state_index_status
            state_index_error = sync.state_index_error
        return MatrixDeleteResult(
            plan=plan,
            deleted_paths=tuple(deleted),
            catalog_path=catalog_path,
            state_index_status=state_index_status,
            state_index_error=state_index_error,
        )


def delete_matrix(
    name: str,
    *,
    matrix_root: str | Path = ".data/matrix",
    temp_matrix_root: str | Path | None = None,
    confirm: bool = False,
    allow_active: bool = False,
    rebuild_catalog_after: bool = True,
) -> MatrixDeleteResult:
    """Convenience function for protected matrix deletion."""
    return MatrixDeleter(
        matrix_root=matrix_root,
        temp_matrix_root=temp_matrix_root,
    ).delete(
        name,
        confirm=confirm,
        allow_active=allow_active,
        rebuild_catalog_after=rebuild_catalog_after,
    )


def _validate_name(name: str) -> None:
    if not name or "/" in name or "\\" in name or name.endswith(".parquet") or name.endswith(".md"):
        raise MatrixDeleteError(f"非法 matrix 名称: {name!r}; 只能传 stem, 不传路径或后缀")


def _metadata_is_deprecated(md_path: Path) -> bool:
    if not md_path.exists():
        return False
    try:
        text = md_path.read_text(encoding="utf-8").lower()
    except OSError:
        return False
    return any(token in text for token in ("deprecated", "status: deprecated", "状态: deprecated", "退役"))
