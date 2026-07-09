"""Shared matrix access guard for Claude Code hooks."""

from __future__ import annotations

import re
from dataclasses import dataclass
from pathlib import Path


@dataclass(frozen=True)
class GuardDecision:
    block: bool
    reason: str = ""


def normalize_path(file_path: str, root: Path) -> str:
    try:
        return str(Path(file_path).resolve().relative_to(root))
    except (ValueError, OSError):
        return file_path


def is_matrix_asset_path(rel_path: str) -> bool:
    parts = Path(rel_path).parts
    return len(parts) >= 3 and parts[0] == ".data" and parts[1] in {"matrix", "temp_matrix"}


def matrix_layer(rel_path: str) -> str | None:
    parts = Path(rel_path).parts
    if len(parts) >= 3 and parts[0] == ".data" and parts[1] in {"matrix", "temp_matrix"}:
        return parts[1]
    return None


def matrix_name(rel_path: str) -> str:
    """matrix 名: 目录式两级路径 (.data/matrix/<name>/<日文件>.parquet) 取目录名,
    legacy 单文件 (.data/matrix/<name>.parquet) 取 stem。"""
    parts = Path(rel_path).parts
    if len(parts) >= 4 and parts[0] == ".data" and parts[1] in {"matrix", "temp_matrix"}:
        return parts[2]
    return Path(rel_path).stem


def guard_read(file_path: str, root: Path) -> GuardDecision:
    rel = normalize_path(file_path, root)
    if not is_matrix_asset_path(rel):
        return GuardDecision(False)
    if not rel.endswith(".parquet"):
        return GuardDecision(False)
    layer = matrix_layer(rel) or "matrix"
    stem = matrix_name(rel)
    return GuardDecision(
        True,
        (
            "[MATRIX ACCESS BLOCK] 禁止直接 Read matrix parquet。\n"
            f"- asset: {rel}\n"
            f"- layer: {layer}\n"
            "请改用标准入口:\n"
            f"  .venv/bin/python3 -m quant_core.data.matrix get {stem} --json\n"
            "或在代码中使用:\n"
            "  from quant_core.data.matrix import MatrixAdapter\n"
            f"  MatrixAdapter().get_matrix({stem!r})\n"
            "读取元数据请读同名 .md；消费数据不得绕过 MatrixAdapter。"
        ),
    )


def guard_write(file_path: str, root: Path) -> GuardDecision:
    rel = normalize_path(file_path, root)
    if not is_matrix_asset_path(rel):
        return GuardDecision(False)
    layer = matrix_layer(rel) or "matrix"
    stem = matrix_name(rel)
    if layer == "temp_matrix":
        build_hint = (
            f".venv/bin/python3 -m quant_core.data.matrix build --name {stem} ...\n"
            "或由 owner factor|strategy/<author> 研究管线通过 MatrixBuilder.build_temp_matrix() 重建。"
        )
    else:
        build_hint = (
            f".venv/bin/python3 -m quant_core.data.matrix build --name {stem} ...\n"
            "或在代码中使用 MatrixBuilder.build_base_matrix()。"
        )
    return GuardDecision(
        True,
        (
            "[MATRIX WRITE BLOCK] 禁止直接 Write/Edit matrix 资产。\n"
            f"- asset: {rel}\n"
            f"- layer: {layer}\n"
            "请改用标准入口:\n"
            f"  {build_hint}\n"
            "删除请使用:\n"
            f"  .venv/bin/python3 -m quant_core.data.matrix delete {stem} --json\n"
            "matrix 的 parquet、.md、catalog 都必须由 MatrixBuilder / delete_matrix / catalog-rebuild 维护。"
        ),
    )


def guard_bash(command: str) -> GuardDecision:
    if ".data/matrix" not in command and ".data/temp_matrix" not in command:
        return GuardDecision(False)
    if "python -m quant_core.data.matrix" in command or "python -m quant_core.matrix" in command:
        return GuardDecision(False)
    if _looks_like_safe_metadata_command(command):
        return GuardDecision(False)
    if not _looks_like_direct_matrix_io(command):
        return GuardDecision(False)
    return GuardDecision(
        True,
        (
            "[MATRIX BASH BLOCK] Bash 命令疑似直接读写 matrix/temp_matrix parquet 或资产文件。\n"
            f"- command: {command}\n"
            "matrix 数据消费请用:\n"
            "  .venv/bin/python3 -m quant_core.data.matrix get <name> --json\n"
            "matrix 构建/删除/catalog 请用:\n"
            "  .venv/bin/python3 -m quant_core.data.matrix build|delete|catalog-rebuild ...\n"
            "代码内请 import `quant_core.data.matrix.MatrixAdapter/MatrixBuilder`。"
        ),
    )


def _looks_like_safe_metadata_command(command: str) -> bool:
    first = command.strip().split(maxsplit=1)[0] if command.strip() else ""
    if first not in {"rg", "grep", "sed", "find", "ls", "wc", "git"}:
        return False
    if ".parquet" in command:
        return False
    return True


def _looks_like_direct_matrix_io(command: str) -> bool:
    patterns = (
        r"\bread_parquet\s*\(",
        r"\bto_parquet\s*\(",
        r"\bpq\.read_table\s*\(",
        r"\bpq\.write_table\s*\(",
        r"\bParquetFile\s*\(",
        r"\bParquetWriter\s*\(",
        r"\bread_bytes\s*\(",
        r"\bread_text\s*\(",
        r"\bwrite_bytes\s*\(",
        r"\bwrite_text\s*\(",
        r"\bcat\s+.*\.data/(?:matrix|temp_matrix)/.*\.parquet",
        r"\bopen\s+.*\.data/(?:matrix|temp_matrix)/.*\.parquet",
        r"\brm\s+.*\.data/(?:matrix|temp_matrix)/",
        r"\bmv\s+.*\.data/(?:matrix|temp_matrix)/",
        r"\bcp\s+.*\.data/(?:matrix|temp_matrix)/",
        r"\btouch\s+.*\.data/(?:matrix|temp_matrix)/",
        r">\s*[^&\s]*\.data/(?:matrix|temp_matrix)/",
        r"\btee\s+.*\.data/(?:matrix|temp_matrix)/",
    )
    return any(re.search(pattern, command, flags=re.S) for pattern in patterns)
