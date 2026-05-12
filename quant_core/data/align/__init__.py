"""quant_core.data.align — 五方一致性审计。

校验维度:
1. data/registry.yaml (raw 元数据声明)
2. .data/raw/<cache_dir>/ (raw 实际落地)
3. .data/matrix/<name>.parquet + .md (matrix 落地 + 文档)
4. .data/matrix/CATALOG.md (派生索引)

注: field_registry 已于 2026-05-12 弃用; 校验不再覆盖 field 语义表.

接口:
- audit(matrix_root, raw_root, registry_path) → AlignReport
- audit_matrix_md_4_sections(matrix_root) → 校验所有 .md 4 节齐
- regenerate_md_alternatives(matrix_root) → 反向回填 4.1/4.2 cross-link

落地: .data/dq_reports/align__<yyyy-mm-dd>.json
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
