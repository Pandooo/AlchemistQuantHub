"""quant_core.data.align — matrix 三方对齐 (class↔md↔parquet) + raw 质检对齐 (README↔parquet)。

matrix 已改为独立 class-base 显式硬注册 (``matrix/<source>/*.py`` BaseMatrix 子类 = 事实源,
``.data/matrix/<name>/`` 目录式单日存储)。审计不再依赖已退役的 registry.yaml / CATALOG.md
五方模型, 改为三个事实层的一致性核验:

1. class (``matrix/<source>/*.py``): 计算逻辑 + 注册属性 (AST 抽取, 不执行代码)
2. .md (``.data/matrix/<name>.md``): 继承类属性 + 数据状态 (时间范围)
3. .parquet (``.data/matrix/<name>/`` 日文件目录): 状态事实层

raw 审计 = ``.data/raw/<source>/<dataset>/`` 下 README.md ↔ parquet 质检对齐。

接口:
- audit(matrix_root, raw_root, *, deep=False) → AlignReport
- audit_md_4_sections(matrix_root) → 校验所有 .md 4 节齐
- regenerate_md_alternatives(matrix_root) → 反向回填 4.1/4.2 cross-link
- write_report(report, root) → 落地 logs/dq_reports/align/align__<yyyy-mm-dd>.json (不落 .data)
"""

from quant_core.data.align.auditor import (
    AlignIssue,
    AlignReport,
    audit,
    audit_md_4_sections,
    regenerate_md_alternatives,
    write_report,
)

__all__ = [
    "AlignReport",
    "AlignIssue",
    "audit",
    "audit_md_4_sections",
    "regenerate_md_alternatives",
    "write_report",
]
