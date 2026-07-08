"""check_matrix — matrix 三方对齐 (class ↔ .data/matrix/<name>.md ↔ .parquet)。

matrix 已改为独立 class-base 硬注册 (``matrix/<source>/*.py`` BaseMatrix 子类 = 事实源,
``.data/matrix/<name>/`` 目录式单日存储)。审计不再是 CATALOG↔文件, 而是三个事实层一致:
class 提供注册属性, .md 继承类属性 + 数据状态, .parquet 是状态事实层。

优先调 ``quant_core.data.align.audit`` (matrix error 作 FAIL 级 violations; raw 侧由
``/auto-data:align`` 负责, 此处不纳入 scaffold 全局审计)。quant_core 不可用时降级为
目录式 walk (子目录即 matrix, 校验同名 .md 4 节齐)。
"""
from __future__ import annotations

import sys
from pathlib import Path

REQUIRED_SECTIONS = ("## 1.", "## 2.", "## 3.", "## 4.")
_DOC_STEMS = {"README", "readme", "CATALOG", "catalog", "catalogue", "index"}


def run(repo_root: Path) -> dict:
    matrix_root = repo_root / ".data" / "matrix"
    if not matrix_root.exists():
        return {"status": "SKIP", "reason": ".data/matrix/ 不存在 (空环境)"}

    raw_root = repo_root / ".data" / "raw"
    try:
        sys.path.insert(0, str(repo_root))
        from quant_core.data.align import audit as qc_audit  # type: ignore

        report = qc_audit(matrix_root, raw_root)
    except Exception:
        report = None
    finally:
        try:
            sys.path.remove(str(repo_root))
        except ValueError:
            pass

    if report is not None:
        # matrix 侧 error = FAIL 级; warning (drift/not_built/no_class) 归软提示
        errors = [i for i in report.issues if i.severity == "error" and not i.code.startswith("raw_")]
        warns = [i for i in report.issues if i.severity == "warning" and not i.code.startswith("raw_")]
        violations = [f"[{i.code}] {i.target}: {i.message}" for i in errors]
        return {
            "status": "PASS" if not violations else "FAIL",
            "violations": violations,
            "warnings": [f"[{i.code}] {i.target}" for i in warns],
            "matrix_classes": report.n_matrix_classes,
            "matrix_data": report.n_matrix_data,
            "matrix_md": report.n_matrix_md,
        }

    return _degraded(matrix_root)


def _degraded(matrix_root: Path) -> dict:
    """降级: 目录式 walk (子目录即 matrix), 校验同名 .md 存在 + 4 节齐。"""
    violations: list[str] = []
    names: list[str] = []
    for child in matrix_root.iterdir():
        nm = child.name
        if nm.startswith("_") or nm.startswith(".") or nm.endswith(".__building__"):
            continue
        if child.is_dir():
            names.append(nm)
        elif nm.endswith(".parquet") and child.stem not in _DOC_STEMS:  # 迁移窗口 legacy
            names.append(child.stem)

    for name in sorted(set(names)):
        md = matrix_root / f"{name}.md"
        if not md.exists():
            violations.append(f"{name} 有产物但缺同名 .md")
            continue
        text = md.read_text(encoding="utf-8", errors="ignore")
        for sec in REQUIRED_SECTIONS:
            if sec not in text:
                violations.append(f"{name}.md 缺章节: {sec}")
                break

    return {
        "status": "PASS" if not violations else "FAIL",
        "violations": violations,
        "matrix_count": len(set(names)),
        "degraded": True,
    }
