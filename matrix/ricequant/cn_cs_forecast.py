"""ricequant cn_cs_forecast dataset — 声明式契约直译迁移 (2026-07-03 全量 class 化)。

由 declarative_specs 代码生成器直译落地: 每类的 form/fields_spec/loader/raw 装载与
原 matrix_contract build 节逐字段一致 (raw_direct 声明式, 不覆盖 build(), runner 与
旧契约路径走同一 load_raw_frame + convert 管线 — 行为等价由管线同一性保证, 并经
抽样逐字节 parity 加固)。契约: ricequant_forecast_event_direct_fields。
"""

from __future__ import annotations

from quant_core.matrix import BaseMatrix, MatrixDependency


class RicequantCnEqStockForecastEventForecastEarningFloorMatrix(BaseMatrix):
    matrix_name = "ricequant_cn_eq_stock_forecast_event_forecast_earning_floor"
    matrix_class = "raw_direct"
    source = "ricequant"
    author = "panyue"
    form = "OTV"
    raw_dataset = "ricequant_cn_cs_forecast"
    raw_cache_dir = "ricequant/cn_cs_forecast"
    matrix_source = "ricequant.cn_cs_forecast - forecast_earning_floor"
    transform_desc = "OTV PIT event: ann=info_date, biz=end_date; RQ 业绩预告直接字段"
    scope = "A 股业绩预告披露事件"
    adjusted = "not adjusted"
    frequency = "event/PIT"
    known_limitations = ("业绩预告为披露事件，非全市场截面; 消费端按公式决定覆盖顺序。",)
    fields_spec = {
        "date_col": "info_date",
        "ann_date_col": "info_date",
        "biz_date_col": "end_date",
        "symbol_col": "secu_code",
        "field": "forecast_earning_floor",
    }  # noqa: RUF012
    loader = {
        "type": "ParquetPartitionLoader",
        "mode": "full_history",
        "select_columns": ["secu_code", "info_date", "end_date", "rice_create_tm", "forecast_earning_floor"],
        "dropna_subset": ["secu_code", "info_date", "end_date", "forecast_earning_floor"],
        "sort_columns": ["secu_code", "end_date", "info_date", "rice_create_tm"],
        "drop_duplicates_subset": ["secu_code", "end_date", "info_date"],
        "keep_last": True,
    }  # noqa: RUF012
    dependencies = (
        MatrixDependency(
            ref=".data/raw/ricequant/cn_cs_forecast",
            ref_type="raw",
            fields=("secu_code", "info_date", "end_date", "rice_create_tm", "forecast_earning_floor"),
        ),
    )


class RicequantCnEqStockForecastEventForecastNpFloorMatrix(BaseMatrix):
    matrix_name = "ricequant_cn_eq_stock_forecast_event_forecast_np_floor"
    matrix_class = "raw_direct"
    source = "ricequant"
    author = "panyue"
    form = "OTV"
    raw_dataset = "ricequant_cn_cs_forecast"
    raw_cache_dir = "ricequant/cn_cs_forecast"
    matrix_source = "ricequant.cn_cs_forecast - forecast_np_floor"
    transform_desc = "OTV PIT event: ann=info_date, biz=end_date; RQ 业绩预告直接字段"
    scope = "A 股业绩预告披露事件"
    adjusted = "not adjusted"
    frequency = "event/PIT"
    known_limitations = ("业绩预告为披露事件，非全市场截面; 消费端按公式决定覆盖顺序。",)
    fields_spec = {
        "date_col": "info_date",
        "ann_date_col": "info_date",
        "biz_date_col": "end_date",
        "symbol_col": "secu_code",
        "field": "forecast_np_floor",
    }  # noqa: RUF012
    loader = {
        "type": "ParquetPartitionLoader",
        "mode": "full_history",
        "select_columns": ["secu_code", "info_date", "end_date", "rice_create_tm", "forecast_np_floor"],
        "dropna_subset": ["secu_code", "info_date", "end_date", "forecast_np_floor"],
        "sort_columns": ["secu_code", "end_date", "info_date", "rice_create_tm"],
        "drop_duplicates_subset": ["secu_code", "end_date", "info_date"],
        "keep_last": True,
    }  # noqa: RUF012
    dependencies = (
        MatrixDependency(
            ref=".data/raw/ricequant/cn_cs_forecast",
            ref_type="raw",
            fields=("secu_code", "info_date", "end_date", "rice_create_tm", "forecast_np_floor"),
        ),
    )
