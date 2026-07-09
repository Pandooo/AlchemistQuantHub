"""quant_core.data.dq — Data Quality 检查器。

接口 (data-dq skill 调用底层):
- check(matrix_name, mode='full'|'incremental') → DQReport
- DQReport 含: 覆盖率 / 异常值 / 单调性 / 缺失模式 / 可用日期范围 / 重复键 / 行列形状

落地: logs/dq_reports/dq/<matrix_name>__<yyyy-mm-dd>.json (不落 .data, 避免污染数据源)
"""

from quant_core.data.dq.checker import (
    DQReport,
    check,
    full_check,
    incremental_check,
    write_report,
)

__all__ = ["DQReport", "check", "full_check", "incremental_check", "write_report"]
