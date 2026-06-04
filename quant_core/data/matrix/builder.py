"""MatrixBuilder wraps all sanctioned matrix writes."""

from __future__ import annotations

from pathlib import Path
from typing import Any, Iterable

import pandas as pd
import yaml

from quant_core.data.adapter.matrix_governance import (
    default_temp_matrix_root,
    is_temp_matrix_name,
)
from quant_core.data.adapter.matrix_updater import MatrixUpdater
from quant_core.data.adapter.raw_to_matrix import FormType, convert


class MatrixBuilder:
    """Sanctioned construction facade for base and temp matrices.

    The builder owns routing and admission.  It delegates actual form handling
    to ``raw_to_matrix.convert`` so existing OTV/OOTV/OTTV/OTIV/OV behavior is
    preserved.
    """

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
        self.updater = MatrixUpdater(self.matrix_root)

    def route(self, matrix_name: str) -> dict[str, str]:
        """Return physical route info for a matrix name."""
        layer = "temp_matrix" if is_temp_matrix_name(matrix_name) else "matrix"
        root = self.temp_matrix_root if layer == "temp_matrix" else self.matrix_root
        return {
            "name": matrix_name,
            "layer": layer,
            "root": str(root),
            "parquet_path": str(root / f"{matrix_name}.parquet"),
            "md_path": str(root / f"{matrix_name}.md"),
        }

    def build_from_raw(
        self,
        *,
        raw_df: pd.DataFrame,
        matrix_name: str,
        form: FormType,
        fields_spec: dict[str, Any],
        md_meta: dict[str, Any],
        user: str = "agent",
        version: str = "v1",
    ) -> list[Path]:
        """Build either base matrix or temp matrix based on name routing."""
        root = self.temp_matrix_root if is_temp_matrix_name(matrix_name) else self.matrix_root
        paths = convert(
            raw_df=raw_df,
            matrix_name=matrix_name,
            form=form,
            fields_spec=fields_spec,
            md_meta=md_meta,
            matrix_root=root,
            user=user,
            version=version,
        )
        if is_temp_matrix_name(matrix_name):
            self._ensure_temp_frontmatter(paths, matrix_name, md_meta)
        return paths

    def build_base_matrix(
        self,
        *,
        raw_df: pd.DataFrame,
        matrix_name: str,
        form: FormType,
        fields_spec: dict[str, Any],
        md_meta: dict[str, Any],
        user: str = "agent",
        version: str = "v1",
    ) -> list[Path]:
        """Build a base matrix under ``.data/matrix``."""
        if is_temp_matrix_name(matrix_name):
            raise ValueError(f"{matrix_name!r} 是 temp matrix 名称; 请调用 build_temp_matrix")
        return self.build_from_raw(
            raw_df=raw_df,
            matrix_name=matrix_name,
            form=form,
            fields_spec=fields_spec,
            md_meta=md_meta,
            user=user,
            version=version,
        )

    def build_temp_matrix(
        self,
        *,
        raw_df: pd.DataFrame,
        matrix_name: str,
        form: FormType,
        fields_spec: dict[str, Any],
        md_meta: dict[str, Any],
        owner_code: str | None = None,
        rebuild_hint: str | None = None,
        upstream_matrices: Iterable[str] | None = None,
        user: str = "agent",
        version: str = "v1",
    ) -> list[Path]:
        """Build an owner-rebuildable temp matrix under ``.data/temp_matrix``."""
        if not is_temp_matrix_name(matrix_name):
            raise ValueError(
                f"temp matrix 必须命名为 temp_<owner_code>_<indicator>_<freq>, 收到 {matrix_name!r}"
            )
        meta = {
            **md_meta,
            "matrix_class": "temp_matrix",
            "owner_code": owner_code or md_meta.get("owner_code"),
            "rebuild_hint": rebuild_hint or md_meta.get("rebuild_hint"),
            "upstream_matrices": list(upstream_matrices or md_meta.get("upstream_matrices") or []),
        }
        paths = convert(
            raw_df=raw_df,
            matrix_name=matrix_name,
            form=form,
            fields_spec=fields_spec,
            md_meta=meta,
            matrix_root=self.temp_matrix_root,
            user=user,
            version=version,
        )
        self._ensure_temp_frontmatter(paths, matrix_name, meta)
        return paths

    def update(self, matrix_name: str, *args: Any, **kwargs: Any) -> list[Path]:
        """Delegate base matrix update to MatrixUpdater."""
        if is_temp_matrix_name(matrix_name):
            raise ValueError("temp_matrix 更新必须由 owner 管线重建, 不走 MatrixUpdater")
        return self.updater.update(matrix_name, *args, **kwargs)

    def detect_stale(self, matrix_name: str, raw_paths: Iterable[str | Path] | None = None) -> bool:
        """Check whether a base matrix is stale against raw paths."""
        if is_temp_matrix_name(matrix_name):
            raise ValueError("temp_matrix stale 判断依赖 owner metadata, 不走 raw watermark")
        return self.updater.detect_stale(matrix_name, raw_paths)

    @staticmethod
    def _ensure_temp_frontmatter(
        parquet_paths: Iterable[Path],
        matrix_name: str,
        md_meta: dict[str, Any],
    ) -> None:
        payload = {
            "temp_matrix": {
                "owner_code": md_meta.get("owner_code") or _owner_from_temp_name(matrix_name),
                "rebuild_hint": md_meta.get("rebuild_hint")
                or f"运行 {_owner_from_temp_name(matrix_name)} 的 factor/strategy/research 管线重建 {matrix_name}",
                "upstream_matrices": list(md_meta.get("upstream_matrices") or []),
                "stale": bool(md_meta.get("stale", False)),
            }
        }
        frontmatter = "---\n" + yaml.safe_dump(
            payload,
            allow_unicode=True,
            sort_keys=False,
        ) + "---\n"
        for path in parquet_paths:
            md_path = path.with_suffix(".md")
            if not md_path.exists():
                continue
            text = md_path.read_text(encoding="utf-8")
            if text.startswith("---"):
                continue
            md_path.write_text(frontmatter + text, encoding="utf-8")


def _owner_from_temp_name(matrix_name: str) -> str:
    stem = matrix_name.removeprefix("temp_")
    parts = [part for part in stem.split("_") if part]
    if len(parts) >= 3:
        return "_".join(parts[:-2])
    return parts[0] if parts else "unknown"
