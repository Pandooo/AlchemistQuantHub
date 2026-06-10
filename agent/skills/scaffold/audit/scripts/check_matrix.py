"""check_matrix — .data/matrix/CATALOG.md ↔ 实际 .parquet + .md 一致, 且 .md 4 节强制.

4 节定义与 quant_core/data/adapter/md_generator.py 的 render() 对齐 (唯一事实源):
  ## 1. 来源信息 / ## 2. raw 使用描述|上游 matrix 描述 / ## 3. 使用限制 + 数据局限 / ## 4. 数据替代方向

优先调 quant_core.data.align.audit (若可用), 否则降级为简单 walk 检查.
"""
from __future__ import annotations

import re
from pathlib import Path

REQUIRED_SECTION_PATTERNS: tuple[tuple[str, re.Pattern], ...] = (
    ("## 1. 来源信息", re.compile(r"^## 1\. 来源信息", re.M)),
    ("## 2. raw 使用描述 (或 上游 matrix 描述)", re.compile(r"^## 2\. (raw 使用描述|上游 matrix 描述)", re.M)),
    ("## 3. 使用限制 + 数据局限", re.compile(r"^## 3\. 使用限制", re.M)),
    ("## 4. 数据替代方向", re.compile(r"^## 4\. 数据替代方向", re.M)),
)


def run(repo_root: Path) -> dict:
    matrix_root = repo_root / ".data" / "matrix"
    if not matrix_root.exists():
        return {"status": "SKIP", "reason": ".data/matrix/ 不存在 (空环境)"}

    # 优先用 quant_core.data.align (若已 P11 改造可用)
    try:
        import sys

        sys.path.insert(0, str(repo_root))
        from quant_core.data.align import audit as qc_audit  # type: ignore

        report = qc_audit(matrix_root)
        if isinstance(report, dict) and "status" in report:
            return report
    except Exception:
        pass  # 降级
    finally:
        try:
            sys.path.remove(str(repo_root))
        except ValueError:
            pass

    violations: list[str] = []
    parquets = sorted(matrix_root.glob("*.parquet"))
    for pq in parquets:
        md = pq.with_suffix(".md")
        if not md.exists():
            violations.append(f"{pq.name} 缺同名 .md")
            continue
        text = md.read_text(encoding="utf-8", errors="ignore")
        for label, pattern in REQUIRED_SECTION_PATTERNS:
            if not pattern.search(text):
                violations.append(f"{md.name} 缺章节: {label}")

    catalog = matrix_root / "CATALOG.md"
    if catalog.exists():
        catalog_text = catalog.read_text(encoding="utf-8", errors="ignore")
        for pq in parquets:
            stem = pq.stem
            if stem not in catalog_text:
                violations.append(f"{stem} 不在 CATALOG.md 中")

    return {
        "status": "PASS" if not violations else "FAIL",
        "violations": violations,
        "parquet_count": len(parquets),
    }
