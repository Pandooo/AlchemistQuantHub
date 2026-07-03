"""ricequant cn_cs_performance dataset — 声明式契约直译迁移 (2026-07-03 全量 class 化)。

由 declarative_specs 代码生成器直译落地: 每类的 form/fields_spec/loader/raw 装载与
原 matrix_contract build 节逐字段一致 (raw_direct 声明式, 不覆盖 build(), runner 与
旧契约路径走同一 load_raw_frame + convert 管线 — 行为等价由管线同一性保证, 并经
抽样逐字节 parity 加固)。契约: ricequant_performance_event_direct_fields。
"""

from __future__ import annotations

from quant_core.matrix import BaseMatrix, MatrixDependency


class RicequantCnEqStockPerformanceEventNpParentOwnersMatrix(BaseMatrix):
    matrix_name = "ricequant_cn_eq_stock_performance_event_np_parent_owners"
    matrix_class = "raw_direct"
    source = "ricequant"
    author = "panyue"
    form = "OTV"
    raw_dataset = "ricequant_cn_cs_performance"
    raw_cache_dir = "ricequant/cn_cs_performance"
    matrix_source = "ricequant.cn_cs_performance - np_parent_owners"
    transform_desc = "OTV PIT event: ann=info_date, biz=end_date; RQ 业绩快报直接字段"
    scope = "A 股业绩快报披露事件"
    adjusted = "not adjusted"
    frequency = "event/PIT"
    known_limitations = ("业绩快报为披露事件，非全市场截面; 消费端按公式决定覆盖顺序。",)
    fields_spec = {
        "date_col": "info_date",
        "ann_date_col": "info_date",
        "biz_date_col": "end_date",
        "symbol_col": "secu_code",
        "field": "np_parent_owners",
    }  # noqa: RUF012
    loader = {
        "type": "ParquetPartitionLoader",
        "mode": "full_history",
        "select_columns": ["secu_code", "info_date", "end_date", "rice_create_tm", "np_parent_owners"],
        "dropna_subset": ["secu_code", "info_date", "end_date", "np_parent_owners"],
        "sort_columns": ["secu_code", "end_date", "info_date", "rice_create_tm"],
        "drop_duplicates_subset": ["secu_code", "end_date", "info_date"],
        "keep_last": True,
    }  # noqa: RUF012
    dependencies = (
        MatrixDependency(
            ref=".data/raw/ricequant/cn_cs_performance",
            ref_type="raw",
            fields=("secu_code", "info_date", "end_date", "rice_create_tm", "np_parent_owners"),
        ),
    )


class RicequantCnEqStockPerformanceEventOperatingProfitMatrix(BaseMatrix):
    matrix_name = "ricequant_cn_eq_stock_performance_event_operating_profit"
    matrix_class = "raw_direct"
    source = "ricequant"
    author = "panyue"
    form = "OTV"
    raw_dataset = "ricequant_cn_cs_performance"
    raw_cache_dir = "ricequant/cn_cs_performance"
    matrix_source = "ricequant.cn_cs_performance - operating_profit"
    transform_desc = "OTV PIT event: ann=info_date, biz=end_date; RQ 业绩快报直接字段"
    scope = "A 股业绩快报披露事件"
    adjusted = "not adjusted"
    frequency = "event/PIT"
    known_limitations = ("业绩快报为披露事件，非全市场截面; 消费端按公式决定覆盖顺序。",)
    fields_spec = {
        "date_col": "info_date",
        "ann_date_col": "info_date",
        "biz_date_col": "end_date",
        "symbol_col": "secu_code",
        "field": "operating_profit",
    }  # noqa: RUF012
    loader = {
        "type": "ParquetPartitionLoader",
        "mode": "full_history",
        "select_columns": ["secu_code", "info_date", "end_date", "rice_create_tm", "operating_profit"],
        "dropna_subset": ["secu_code", "info_date", "end_date", "operating_profit"],
        "sort_columns": ["secu_code", "end_date", "info_date", "rice_create_tm"],
        "drop_duplicates_subset": ["secu_code", "end_date", "info_date"],
        "keep_last": True,
    }  # noqa: RUF012
    dependencies = (
        MatrixDependency(
            ref=".data/raw/ricequant/cn_cs_performance",
            ref_type="raw",
            fields=("secu_code", "info_date", "end_date", "rice_create_tm", "operating_profit"),
        ),
    )


class RicequantCnEqStockPerformanceEventOperatingRevenueMatrix(BaseMatrix):
    matrix_name = "ricequant_cn_eq_stock_performance_event_operating_revenue"
    matrix_class = "raw_direct"
    source = "ricequant"
    author = "panyue"
    form = "OTV"
    raw_dataset = "ricequant_cn_cs_performance"
    raw_cache_dir = "ricequant/cn_cs_performance"
    matrix_source = "ricequant.cn_cs_performance - operating_revenue"
    transform_desc = "OTV PIT event: ann=info_date, biz=end_date; RQ 业绩快报直接字段"
    scope = "A 股业绩快报披露事件"
    adjusted = "not adjusted"
    frequency = "event/PIT"
    known_limitations = ("业绩快报为披露事件，非全市场截面; 消费端按公式决定覆盖顺序。",)
    fields_spec = {
        "date_col": "info_date",
        "ann_date_col": "info_date",
        "biz_date_col": "end_date",
        "symbol_col": "secu_code",
        "field": "operating_revenue",
    }  # noqa: RUF012
    loader = {
        "type": "ParquetPartitionLoader",
        "mode": "full_history",
        "select_columns": ["secu_code", "info_date", "end_date", "rice_create_tm", "operating_revenue"],
        "dropna_subset": ["secu_code", "info_date", "end_date", "operating_revenue"],
        "sort_columns": ["secu_code", "end_date", "info_date", "rice_create_tm"],
        "drop_duplicates_subset": ["secu_code", "end_date", "info_date"],
        "keep_last": True,
    }  # noqa: RUF012
    dependencies = (
        MatrixDependency(
            ref=".data/raw/ricequant/cn_cs_performance",
            ref_type="raw",
            fields=("secu_code", "info_date", "end_date", "rice_create_tm", "operating_revenue"),
        ),
    )
