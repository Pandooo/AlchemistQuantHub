"""Matrix 命名规范校验器。

校验 .data/matrix/ 下文件是否符合 <src>_<region>_<asset>_<cat>_..._<ind> 命名规范。
目录式单日存储 (.data/matrix/<name>/<YYYY-MM-DD>.parquet) 下, matrix 名 = 目录名
照旧校验; 日文件名须为 YYYY-MM-DD.parquet, `_`/`.` 开头为预留扩展位
(如 _consolidated_*.parquet 读缓存) 不校验。legacy 单文件保持原校验。
由 on_write.py PostToolUse 调用。纯 stdlib, 无第三方依赖。
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from pathlib import Path

VALID_SOURCES = {"gild", "gogoal", "manual", "ricequant", "ifind", "wind", "mysteel", "mkt"}
VALID_REGIONS = {"cn", "us", "hk", "global"}
VALID_ASSETS = {"eq", "bond", "cm", "fx", "crypto", "macro"}
VALID_CATEGORIES = {"stock", "index", "fund", "fut", "opt"}

MIN_SEGMENTS = 5

# 目录式存储的合法数据文件名: 日文件 YYYY-MM-DD.parquet + 年块 YYYY.parquet
# (与 quant_core.matrix.store.{DAY_FILE_RE,YEAR_FILE_RE} 对齐; hook 纯 stdlib 不 import)
DAY_FILE_RE = re.compile(r"^(\d{4}-\d{2}-\d{2}|\d{4})\.parquet$")


@dataclass
class ValidateResult:
    is_valid: bool = True
    violations: list[str] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)


def validate(file_path: str, project_root: str | Path | None = None) -> ValidateResult:
    """校验 matrix 文件命名。

    Parameters
    ----------
    file_path : str
        写入的文件绝对路径
    project_root : str | Path | None
        项目根目录, 用于检查伴随 .md

    Returns
    -------
    ValidateResult
    """
    result = ValidateResult()
    p = Path(file_path)

    # 仅校验 .parquet
    if p.suffix != ".parquet":
        return result

    md_dir = p.parent  # .md 与 (legacy 单文件 / 目录式 matrix 目录) 同级
    stem = p.stem
    rel_parts = _matrix_rel_parts(p)
    if rel_parts is not None and len(rel_parts) >= 2:
        # 目录式两级路径: .data/matrix/<name>/<file>.parquet
        fname = p.name
        if fname.startswith("_") or fname.startswith("."):
            return result  # 预留扩展位 (含 _consolidated_* 读缓存), 不校验
        if not DAY_FILE_RE.match(fname):
            result.is_valid = False
            result.violations.append(
                f"matrix 目录内文件名 '{fname}' 非法: 必须是 YYYY-MM-DD.parquet 日文件 "
                f"(或 `_`/`.` 开头扩展位)"
            )
            return result
        # matrix 名 = 目录名, 照旧走分段校验; .md 与目录同级
        stem = rel_parts[0]
        md_dir = p.parent.parent

    parts = stem.split("_")

    # 最少分段
    if len(parts) < MIN_SEGMENTS:
        result.is_valid = False
        result.violations.append(
            f"文件名 '{stem}' 仅有 {len(parts)} 段 (最少 {MIN_SEGMENTS}), "
            f"应为 <src>_<region>_<asset>_<cat>_<dt>_<ind>"
        )
        return result

    src, region, asset, cat = parts[0], parts[1], parts[2], parts[3]

    if src not in VALID_SOURCES:
        result.is_valid = False
        result.violations.append(
            f"src='{src}' 不在有效词汇表 {sorted(VALID_SOURCES)} 中"
        )

    if region not in VALID_REGIONS:
        result.is_valid = False
        result.violations.append(
            f"region='{region}' 不在有效词汇表 {sorted(VALID_REGIONS)} 中"
        )

    if asset not in VALID_ASSETS:
        result.is_valid = False
        result.violations.append(
            f"asset='{asset}' 不在有效词汇表 {sorted(VALID_ASSETS)} 中"
        )

    if cat not in VALID_CATEGORIES:
        result.is_valid = False
        result.violations.append(
            f"cat='{cat}' 不在有效词汇表 {sorted(VALID_CATEGORIES)} 中"
        )

    # 伴随 .md 检查 (目录式: .md 与 matrix 目录同级)
    if project_root:
        md_path = md_dir / f"{stem}.md"
        if not md_path.exists():
            result.warnings.append(
                f"伴随 .md 文件不存在: {md_path.name} (可能尚未生成, 请确认后续会创建)"
            )

    return result


def _matrix_rel_parts(p: Path) -> list[str] | None:
    """返回 .data/{matrix,temp_matrix}/ 之后的路径段; 不在 matrix 根下返回 None。"""
    parts = p.parts
    for i in range(len(parts) - 1):
        if parts[i] == ".data" and parts[i + 1] in ("matrix", "temp_matrix"):
            return list(parts[i + 2:])
    return None
