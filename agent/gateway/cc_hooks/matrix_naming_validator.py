"""Matrix 命名规范校验器。

校验 .data/matrix/ 下文件是否符合 <src>_<region>_<asset>_<cat>_..._<ind> 命名规范。
由 on_write.py PostToolUse 调用。纯 stdlib, 无第三方依赖。
"""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path

VALID_SOURCES = {"gild", "gogoal", "manual", "ricequant", "ifind", "wind", "mysteel", "mkt"}
VALID_REGIONS = {"cn", "us", "hk", "global"}
VALID_ASSETS = {"eq", "bond", "cm", "fx", "crypto", "macro"}
VALID_CATEGORIES = {"stock", "index", "fund", "fut", "opt"}

MIN_SEGMENTS = 5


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

    stem = p.stem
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

    # 伴随 .md 检查
    if project_root:
        md_path = p.with_suffix(".md")
        if not md_path.exists():
            result.warnings.append(
                f"伴随 .md 文件不存在: {md_path.name} (可能尚未生成, 请确认后续会创建)"
            )

    return result
