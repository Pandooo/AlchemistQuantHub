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
from typing import Any, Literal

import yaml

MatrixClass = Literal["raw_direct", "raw_state", "source_normalized", "factor", "temp_matrix"]

BASE_MATRIX_CLASSES: set[str] = {"raw_direct", "raw_state", "source_normalized", "factor"}
TEMP_MATRIX_CLASS = "temp_matrix"
TEMP_MATRIX_PREFIX = "temp_"
TEMP_MATRIX_NAME_HINT = "temp_<src>_<region>_<asset>_<category>_<freq>_<indicator>"

_HIDDEN_PROCESSING_PATTERNS: tuple[tuple[re.Pattern[str], str], ...] = (
    # author 直隔离后研究路径 = factor|strategy/<author>/ (排除数据池 code|result 两域);
    # 兼容旧 factor/research 字样 (历史 .md 文本)
    (re.compile(r"(?<![\w/])(factor|strategy)/(?!code/|result/)[a-z0-9_]+/", re.I), "research path provenance"),
    (re.compile(r"\bresearch\s+feature\b|\bstrategy\s+feature\b", re.I), "consumer feature"),
    (re.compile(r"\bneutraliz|\b中性化\b", re.I), "neutralization"),
    (re.compile(r"\brank\b|\bzscore\b|\bz-score\b", re.I), "cross-sectional ranking/standardization"),
    (re.compile(r"\brolling\s+window\b|\b滚动窗口\b", re.I), "rolling-window feature"),
)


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


def matrix_class_from_meta(md_meta: dict[str, Any] | None, *, default: str = "raw_direct") -> str:
    meta = md_meta or {}
    value = meta.get("matrix_class") or meta.get("matrix_type") or default
    return str(value)


def _hidden_processing_reason(md_meta: dict[str, Any]) -> str | None:
    haystack = "\n".join(
        str(md_meta.get(key, ""))
        for key in ("matrix_source", "transform_desc", "extract_snippet", "derivation")
    )
    haystack += "\n" + "\n".join(str(v) for v in md_meta.get("known_limitations", []) or [])
    for pattern, reason in _HIDDEN_PROCESSING_PATTERNS:
        if pattern.search(haystack):
            return reason
    return None


def validate_matrix_admission(
    matrix_name: str,
    *,
    matrix_root: str | Path = ".data/matrix",
    md_meta: dict[str, Any] | None = None,
) -> MatrixClass:
    """Validate write admission and return the normalized matrix class.

    Defaults are backward compatible for ordinary raw direct matrix writes.
    Stricter checks only trigger when callers attempt to write temp matrices to
    the base root or explicitly declare a consumer/research class.
    """

    meta = md_meta or {}
    root = Path(matrix_root)
    if is_temp_matrix_root(root):
        if not is_temp_matrix_name(matrix_name):
            raise MatrixAdmissionError(
                f"temp matrix root {root} 只允许写入 {TEMP_MATRIX_NAME_HINT} 命名, "
                f"收到 {matrix_name!r}"
            )
        return TEMP_MATRIX_CLASS

    if is_temp_matrix_name(matrix_name):
        raise MatrixAdmissionError(
            f"{matrix_name!r} 是 temp matrix 命名, 必须写入 .data/temp_matrix, 不允许写入 {root}"
        )

    matrix_class = matrix_class_from_meta(meta)
    if matrix_class not in BASE_MATRIX_CLASSES:
        raise MatrixAdmissionError(
            f"base matrix {matrix_name!r} matrix_class={matrix_class!r} 不允许; "
            f"仅允许 {sorted(BASE_MATRIX_CLASSES)}. 研究/策略中间产物请写入 .data/temp_matrix。"
        )

    reason = _hidden_processing_reason(meta)
    if reason and matrix_class not in {"source_normalized", "factor"}:
        raise MatrixAdmissionError(
            f"base matrix {matrix_name!r} 的 transform metadata 命中隐藏消费层处理 ({reason}); "
            "若确为源内规范化产物, 请显式 matrix_class=source_normalized 并写明 derivation; "
            "若为因子衍生 matrix, 请使用 matrix_class=factor。"
        )

    if matrix_class == "source_normalized" and not str(meta.get("derivation", "")).strip():
        raise MatrixAdmissionError(
            f"source_normalized matrix {matrix_name!r} 必须在 md_meta.derivation 写明可审计公式/规则。"
        )

    if matrix_class == "factor":
        if not str(meta.get("owner_code", "")).strip():
            raise MatrixAdmissionError(
                f"factor matrix {matrix_name!r} 必须在 md_meta.owner_code 指定维护者因子代码。"
            )
        derivation = str(meta.get("derivation", "") or meta.get("transform_desc", "")).strip()
        if not derivation:
            raise MatrixAdmissionError(
                f"factor matrix {matrix_name!r} 必须在 md_meta.derivation 或 transform_desc 写明计算公式。"
            )
    return matrix_class  # type: ignore[return-value]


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
    metadata = parse_temp_matrix_metadata(name, parquet_path.with_suffix(".md"))
    if not parquet_path.exists():
        raise TempMatrixMissing(name, parquet_path, metadata.rebuild_hint)
    if metadata.stale:
        raise TempMatrixStale(name, parquet_path, metadata.rebuild_hint)
