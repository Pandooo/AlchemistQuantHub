"""gogoal report dataset — 声明式契约直译迁移 (2026-07-03 全量 class 化)。

由 declarative_specs 代码生成器直译落地: 每类的 form/fields_spec/loader/raw 装载与
原 matrix_contract build 节逐字段一致 (raw_direct 声明式, 不覆盖 build(), runner 与
旧契约路径走同一 load_raw_frame + convert 管线 — 行为等价由管线同一性保证, 并经
抽样逐字节 parity 加固)。契约: gogoal_report_forecast_by_year_fields。
"""

from __future__ import annotations

from quant_core.matrix import BaseMatrix, MatrixDependency


class GogoalCnEqStockReportForecastByYearForecastNpMatrix(BaseMatrix):
    matrix_name = "gogoal_cn_eq_stock_report_forecast_by_year_forecast_np"
    matrix_class = "raw_direct"
    source = "gogoal"
    author = "panyue"
    form = "OTV"
    raw_dataset = "gogoal_report"
    raw_cache_dir = "gogoal/report"
    matrix_source = "gogoal.report raw-state by report_year - forecast_np"
    transform_desc = "OTV PIT event: ann=create_date, biz=report_year-12-31; direct forecast field, no FY1 filtering or rolling median"
    scope = "A 股全市场 GoGoal 研报预测明细"
    adjusted = "不复权"
    frequency = "event/by_year"
    known_limitations = ("matrix 保留 report_year 业务期；FY1 选择和 180D rolling median 必须由消费端计算。", "同一 create_date/report_year/stock_code 多篇报告由 OTV 形态按输入顺序保留最后一条；完整报告事件保留需后续扩展三键事件 handler。")
    fields_spec = {
        "date_col": "create_date",
        "ann_date_col": "create_date",
        "biz_date_col": "report_year_date",
        "symbol_col": "stock_code",
        "field": "forecast_np",
    }  # noqa: RUF012
    loader = {
        "type": "ParquetPartitionLoader",
        "mode": "full_history",
        "select_columns": ["report_id", "stock_code", "create_date", "report_year", "forecast_np"],
        "derive_field": {
            "name": "year_end_date_from_year",
            "year": "report_year",
            "source": "report_year",
            "field": "report_year_date",
        },
        "dropna_subset": ["stock_code", "create_date", "report_year_date", "forecast_np"],
    }  # noqa: RUF012
    dependencies = (
        MatrixDependency(
            ref=".data/raw/gogoal/report",
            ref_type="raw",
            fields=("report_id", "stock_code", "create_date", "report_year", "forecast_np"),
        ),
    )
