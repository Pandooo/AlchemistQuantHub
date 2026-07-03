"""gild cn_eq_stock_forecast dataset — 声明式契约直译迁移 (2026-07-03 全量 class 化)。

由 declarative_specs 代码生成器直译落地: 每类的 form/fields_spec/loader/raw 装载与
原 matrix_contract build 节逐字段一致 (raw_direct 声明式, 不覆盖 build(), runner 与
旧契约路径走同一 load_raw_frame + convert 管线 — 行为等价由管线同一性保证, 并经
抽样逐字节 parity 加固)。契约: gild_forecast_object10_direct_fields。
"""

from __future__ import annotations

from quant_core.matrix import BaseMatrix, MatrixDependency


class GildCnEqStockForecastObject10EprofitfloorMatrix(BaseMatrix):
    matrix_name = "gild_cn_eq_stock_forecast_object10_eprofitfloor"
    matrix_class = "raw_direct"
    source = "gild"
    author = "panyue"
    form = "OTV"
    raw_dataset = "gild_cn_eq_stock_forecast"
    raw_cache_dir = "gild/cn_eq_stock_forecast"
    matrix_source = "gild.cn_eq_stock_forecast object=10 - eprofitfloor"
    transform_desc = "OTV PIT event: ann=infopubldate, biz=enddate; filter forecastobject=10; derive symbol from secucode+exchange"
    scope = "A 股业绩预告 forecastobject=10 累计利润"
    adjusted = "不复权"
    frequency = "event/PIT"
    known_limitations = ("仅 forecastobject=10 (累计利润); 不含季度/收入/EPS 等其他对象; 消费端决定缺失处理。",)
    fields_spec = {
        "date_col": "infopubldate",
        "ann_date_col": "infopubldate",
        "biz_date_col": "enddate",
        "symbol_col": "symbol",
        "field": "eprofitfloor",
    }  # noqa: RUF012
    loader = {
        "type": "ParquetPartitionLoader",
        "mode": "full_history",
        "select_columns": ["secucode", "exchange", "infopubldate", "enddate", "forecastobject", "eprofitfloor"],
        "row_filter": {
            "column": "forecastobject",
            "equals": 10,
        },
        "derive_fields": [{
            "name": "symbol_from_code_exchange",
            "code": "secucode",
            "exchange": "exchange",
            "field": "symbol",
        }],
        "dropna_subset": ["symbol", "infopubldate", "enddate", "eprofitfloor"],
        "drop_duplicates_subset": ["symbol", "enddate", "infopubldate"],
    }  # noqa: RUF012
    dependencies = (
        MatrixDependency(
            ref=".data/raw/gild/cn_eq_stock_forecast",
            ref_type="raw",
            fields=("secucode", "exchange", "infopubldate", "enddate", "forecastobject", "eprofitfloor"),
        ),
    )
