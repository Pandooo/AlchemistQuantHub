"""Matrix governance helpers.

This module keeps the boundary between base matrix assets and research-owned
temporary matrices explicit.  Base matrices remain the shared raw-derived data
protocol.  ``temp_*`` matrices live in a separate root and are rebuilt by their
owner pipelines, not by data-pipeline-update.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import yaml

# matrix 无类型区分 (2026-07-03): matrix_class 概念已移除; 仅保留 temp 命名约定。
TEMP_MATRIX_PREFIX = "temp_"
TEMP_MATRIX_NAME_HINT = "temp_<src>_<region>_<asset>_<category>_<freq>_<indicator>"


class MatrixGovernanceError(ValueError):
    """Base class for matrix governance violations."""


class MatrixAdmissionError(MatrixGovernanceError):
    """Raised when a matrix write violates the base/temp matrix boundary."""


class TempMatrixError(RuntimeError):
    """Base class for temp matrix read failures."""


class TempMatrixMissing(TempMatrixError, FileNotFoundError):
    """Temp matrix is absent and must be rebuilt by its owner pipeline."""

    def __init__(self, name: str, path: Path, rebuild_hint: str) -> None:
        self.name = name
        self.path = path
        self.rebuild_hint = rebuild_hint
        super().__init__(
            f"temp matrix {name!r} 不存在: {path}. rebuild_hint: {rebuild_hint}"
        )


class TempMatrixStale(TempMatrixError):
    """Temp matrix metadata declares the artifact stale."""

    def __init__(self, name: str, path: Path, rebuild_hint: str) -> None:
        self.name = name
        self.path = path
        self.rebuild_hint = rebuild_hint
        super().__init__(
            f"temp matrix {name!r} 已标记 stale: {path}. rebuild_hint: {rebuild_hint}"
        )


@dataclass(frozen=True)
class TempMatrixMetadata:
    name: str
    owner_code: str
    rebuild_hint: str
    research_project: str | None = None
    stale: bool = False
    upstream_matrices: tuple[str, ...] = ()
    raw_payload: dict[str, Any] = field(default_factory=dict)


def is_temp_matrix_name(name: str) -> bool:
    return str(name).startswith(TEMP_MATRIX_PREFIX)


def is_temp_matrix_root(root: str | Path) -> bool:
    return Path(root).name == "temp_matrix"


def is_base_matrix_root(root: str | Path) -> bool:
    path = Path(root)
    return path.name == "matrix" or not is_temp_matrix_root(path)


def default_temp_matrix_root(matrix_root: str | Path = ".data/matrix") -> Path:
    root = Path(matrix_root)
    if root.name == "matrix":
        return root.parent / "temp_matrix"
    return root.parent / "temp_matrix"


def temp_owner_from_name(name: str) -> str:
    """Return legacy owner-code fallback from old temp names.

    New temp names are semantic and must carry owner_code in frontmatter.
    Only the legacy ``temp_<owner>_<indicator>_<freq>`` shape is decoded from
    the file name.
    """

    stem = str(name).removeprefix(TEMP_MATRIX_PREFIX)
    parts = [part for part in stem.split("_") if part]
    if len(parts) == 3:
        return parts[0]
    return "unknown"


def validate_matrix_admission(
    matrix_name: str,
    *,
    matrix_root: str | Path = ".data/matrix",
    md_meta: dict[str, Any] | None = None,  # noqa: ARG001 — 保留签名兼容 (调用方仍传)
) -> None:
    """Validate write admission (temp 命名↔temp 根 一致性)。

    matrix 无类型区分 (2026-07-03): 仅强制 ``temp_*`` 名写入 temp_matrix 根、非 temp 名写入
    base 根; 不再按 matrix_class 校验隐藏处理 / derivation / owner_code。
    """
    root = Path(matrix_root)
    if is_temp_matrix_root(root):
        if not is_temp_matrix_name(matrix_name):
            raise MatrixAdmissionError(
                f"temp matrix root {root} 只允许写入 {TEMP_MATRIX_NAME_HINT} 命名, "
                f"收到 {matrix_name!r}"
            )
        return
    if is_temp_matrix_name(matrix_name):
        raise MatrixAdmissionError(
            f"{matrix_name!r} 是 temp matrix 命名, 必须写入 .data/temp_matrix, 不允许写入 {root}"
        )


def _parse_frontmatter(text: str) -> dict[str, Any]:
    if not text.startswith("---"):
        return {}
    try:
        end = text.index("---", 3)
    except ValueError:
        return {}
    try:
        payload = yaml.safe_load(text[3:end]) or {}
    except yaml.YAMLError:
        return {}
    return payload if isinstance(payload, dict) else {}


def extract_upstream_matrices_from_text(text: str) -> tuple[str, ...]:
    names: set[str] = set()
    for match in re.finditer(r"\[\[matrix/([^|\]]+)", text):
        names.add(match.group(1).removesuffix(".md").removesuffix(".parquet"))
    for match in re.finditer(r"(?:^|/)\.data/matrix/([A-Za-z0-9_]+)\.(?:parquet|md)", text):
        names.add(match.group(1))
    return tuple(sorted(names))


def parse_temp_matrix_metadata(name: str, md_path: str | Path | None = None) -> TempMatrixMetadata:
    md = Path(md_path) if md_path is not None else None
    text = ""
    if md is not None and md.exists():
        try:
            text = md.read_text(encoding="utf-8")
        except OSError:
            text = ""

    frontmatter = _parse_frontmatter(text)
    payload = frontmatter.get("temp_matrix") if isinstance(frontmatter.get("temp_matrix"), dict) else frontmatter
    owner = str(payload.get("owner_code") or payload.get("owner") or temp_owner_from_name(name))
    rebuild_hint = str(
        payload.get("rebuild_hint")
        or payload.get("rebuild_command")
        or f"运行 owner pipeline 重建 {name}"
    )
    research_project_raw = payload.get("research_project") or payload.get("project")
    research_project = str(research_project_raw) if research_project_raw else None
    stale = bool(payload.get("stale", False))
    status = str(payload.get("status", "")).lower()
    if status in {"stale", "expired", "invalid"}:
        stale = True
    upstream = tuple(payload.get("upstream_matrices") or ()) or extract_upstream_matrices_from_text(text)
    return TempMatrixMetadata(
        name=name,
        owner_code=owner,
        rebuild_hint=rebuild_hint,
        research_project=research_project,
        stale=stale,
        upstream_matrices=tuple(str(v) for v in upstream),
        raw_payload=payload,
    )


def ensure_temp_matrix_ready(name: str, parquet_path: Path) -> None:
    from quant_core.matrix import store

    metadata = parse_temp_matrix_metadata(name, parquet_path.with_suffix(".md"))
    legacy = parquet_path.parent / f"{name}.parquet"  # 迁移窗口旧单文件
    if not (store.exists(parquet_path) or legacy.exists()):
        raise TempMatrixMissing(name, parquet_path, metadata.rebuild_hint)
    if metadata.stale:
        raise TempMatrixStale(name, parquet_path, metadata.rebuild_hint)
