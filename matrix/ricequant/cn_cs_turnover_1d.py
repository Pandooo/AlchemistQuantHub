"""ricequant cn_cs_turnover_1d dataset — 声明式契约直译迁移 (2026-07-03 全量 class 化)。

由 declarative_specs 代码生成器直译落地: 每类的 form/fields_spec/loader/raw 装载与
原 matrix_contract build 节逐字段一致 (raw_direct 声明式, 不覆盖 build(), runner 与
旧契约路径走同一 load_raw_frame + convert 管线 — 行为等价由管线同一性保证, 并经
抽样逐字节 parity 加固)。契约: ricequant_turnover_1d_direct_fields。
"""

from __future__ import annotations

from quant_core.matrix import BaseMatrix, MatrixDependency


class RicequantCnEqStockTurnover1dMonthMatrix(BaseMatrix):
    matrix_name = "ricequant_cn_eq_stock_turnover_1d_month"
    matrix_class = "raw_direct"
    source = "ricequant"
    author = "panyue"
    form = "OTV"
    raw_dataset = "rq_cn_cs_turnover_1d"
    raw_cache_dir = "ricequant/cn_cs_turnover_1d"
    matrix_source = "ricequant.cn_cs_turnover_1d - month"
    transform_desc = "OTV direct turnover pivot (ann==biz=tradedate)"
    scope = "A 股全市场"
    adjusted = "不复权"
    frequency = "1d"
    known_limitations = ("RQData get_turnover_rate 使用 tradedate 作为原生交易日期列。",)
    fields_spec = {
        "date_col": "tradedate",
        "ann_date_col": "tradedate",
        "biz_date_col": "tradedate",
        "symbol_col": "secu_code",
        "field": "month",
    }  # noqa: RUF012
    loader = {
        "type": "ParquetPartitionLoader",
        "mode": "incremental_with_overlap",
        "overlap_days": 10,
        "merge_policy": "keep_last",
        "select_columns": ["tradedate", "secu_code", "month"],
        "dropna_subset": ["month"],
    }  # noqa: RUF012
    dependencies = (
        MatrixDependency(
            ref=".data/raw/ricequant/cn_cs_turnover_1d",
            ref_type="raw",
            fields=("secu_code", "tradedate", "month"),
        ),
    )


class RicequantCnEqStockTurnover1dTodayMatrix(BaseMatrix):
    matrix_name = "ricequant_cn_eq_stock_turnover_1d_today"
    matrix_class = "raw_direct"
    source = "ricequant"
    author = "panyue"
    form = "OTV"
    raw_dataset = "rq_cn_cs_turnover_1d"
    raw_cache_dir = "ricequant/cn_cs_turnover_1d"
    matrix_source = "ricequant.cn_cs_turnover_1d - today"
    transform_desc = "OTV direct turnover pivot (ann==biz=tradedate)"
    scope = "A 股全市场"
    adjusted = "不复权"
    frequency = "1d"
    known_limitations = ("RQData get_turnover_rate 使用 tradedate 作为原生交易日期列。",)
    fields_spec = {
        "date_col": "tradedate",
        "ann_date_col": "tradedate",
        "biz_date_col": "tradedate",
        "symbol_col": "secu_code",
        "field": "today",
    }  # noqa: RUF012
    loader = {
        "type": "ParquetPartitionLoader",
        "mode": "incremental_with_overlap",
        "overlap_days": 10,
        "merge_policy": "keep_last",
        "select_columns": ["tradedate", "secu_code", "today"],
        "dropna_subset": ["today"],
    }  # noqa: RUF012
    dependencies = (
        MatrixDependency(
            ref=".data/raw/ricequant/cn_cs_turnover_1d",
            ref_type="raw",
            fields=("secu_code", "tradedate", "today"),
        ),
    )
