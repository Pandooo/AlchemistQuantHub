"""time_consistency — raw vs matrix 时间一致性。

校验项:
- raw mtime ≤ matrix mtime
- (TODO) 抽样数值一致 (M2 接 raw 实际加载逻辑后启用)
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Iterable


@dataclass
class ConsistencyReport:
    matrix_name: str
    is_consistent: bool
    issues: list[str]


def check(
    matrix_name: str,
    matrix_root: str | Path = ".data/matrix",
    raw_paths: Iterable[str | Path] | None = None,
) -> ConsistencyReport:
    """对单个 matrix 做 raw vs matrix 一致性检查 (M1: 基础 mtime 校验)。"""
    matrix_path = Path(matrix_root) / f"{matrix_name}.parquet"
    issues: list[str] = []
    if not matrix_path.exists():
        return ConsistencyReport(
            matrix_name=matrix_name,
            is_consistent=False,
            issues=[f"matrix {matrix_path} 不存在"],
        )
    matrix_mtime = matrix_path.stat().st_mtime
    if raw_paths:
        for rp in raw_paths:
            rp_path = Path(rp)
            if not rp_path.exists():
                issues.append(f"raw {rp_path} 不存在")
                continue
            if rp_path.stat().st_mtime > matrix_mtime:
                issues.append(
                    f"raw {rp_path} mtime > matrix mtime, 需要 update_matrix({matrix_name})"
                )
    return ConsistencyReport(
        matrix_name=matrix_name,
        is_consistent=len(issues) == 0,
        issues=issues,
    )
