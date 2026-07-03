"""ricequant cn_cs_holder_number dataset — 声明式契约直译迁移 (2026-07-03 全量 class 化)。

由 declarative_specs 代码生成器直译落地: 每类的 form/fields_spec/loader/raw 装载与
原 matrix_contract build 节逐字段一致 (raw_direct 声明式, 不覆盖 build(), runner 与
旧契约路径走同一 load_raw_frame + convert 管线 — 行为等价由管线同一性保证, 并经
抽样逐字节 parity 加固)。契约: ricequant_holder_number_direct_fields。
"""

from __future__ import annotations

from quant_core.matrix import BaseMatrix, MatrixDependency


class RicequantCnEqStockHolderNumberAShareHoldersMatrix(BaseMatrix):
    matrix_name = "ricequant_cn_eq_stock_holder_number_a_share_holders"
    matrix_class = "raw_direct"
    source = "ricequant"
    author = "panyue"
    form = "OTV"
    raw_dataset = "rq_cn_cs_holder_number"
    raw_cache_dir = "ricequant/cn_cs_holder_number"
    matrix_source = "ricequant.cn_cs_holder_number - a_share_holders"
    transform_desc = "OTV PIT holder-number field: ann=info_date, biz=end_date"
    scope = "A 股全市场股东户数"
    adjusted = "不复权"
    frequency = "event/report_period"
    known_limitations = ("info_date 为可见日期；end_date 为数据归属期，消费层按 ann_date 做 PIT 截断。",)
    fields_spec = {
        "date_col": "info_date",
        "ann_date_col": "info_date",
        "biz_date_col": "end_date",
        "symbol_col": "secu_code",
        "field": "a_share_holders",
    }  # noqa: RUF012
    loader = {
        "type": "ParquetPartitionLoader",
        "mode": "full_history",
        "select_columns": ["info_date", "end_date", "secu_code", "a_share_holders"],
        "dropna_subset": ["info_date", "end_date", "secu_code", "a_share_holders"],
        "drop_duplicates_subset": ["end_date", "info_date", "secu_code"],
    }  # noqa: RUF012
    dependencies = (
        MatrixDependency(
            ref=".data/raw/ricequant/cn_cs_holder_number",
            ref_type="raw",
            fields=("info_date", "end_date", "secu_code", "a_share_holders"),
        ),
    )


class RicequantCnEqStockHolderNumberShareHoldersMatrix(BaseMatrix):
    matrix_name = "ricequant_cn_eq_stock_holder_number_share_holders"
    matrix_class = "raw_direct"
    source = "ricequant"
    author = "panyue"
    form = "OTV"
    raw_dataset = "rq_cn_cs_holder_number"
    raw_cache_dir = "ricequant/cn_cs_holder_number"
    matrix_source = "ricequant.cn_cs_holder_number - share_holders"
    transform_desc = "OTV PIT holder-number field: ann=info_date, biz=end_date"
    scope = "A 股全市场股东户数"
    adjusted = "不复权"
    frequency = "event/report_period"
    known_limitations = ("info_date 为可见日期；end_date 为数据归属期，消费层按 ann_date 做 PIT 截断。",)
    fields_spec = {
        "date_col": "info_date",
        "ann_date_col": "info_date",
        "biz_date_col": "end_date",
        "symbol_col": "secu_code",
        "field": "share_holders",
    }  # noqa: RUF012
    loader = {
        "type": "ParquetPartitionLoader",
        "mode": "full_history",
        "select_columns": ["info_date", "end_date", "secu_code", "share_holders"],
        "dropna_subset": ["info_date", "end_date", "secu_code", "share_holders"],
        "drop_duplicates_subset": ["end_date", "info_date", "secu_code"],
    }  # noqa: RUF012
    dependencies = (
        MatrixDependency(
            ref=".data/raw/ricequant/cn_cs_holder_number",
            ref_type="raw",
            fields=("info_date", "end_date", "secu_code", "share_holders"),
        ),
    )
