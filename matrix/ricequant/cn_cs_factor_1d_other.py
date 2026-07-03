"""ricequant cn_cs_factor_1d_other dataset — 声明式契约直译迁移 (2026-07-03 全量 class 化)。

由 declarative_specs 代码生成器直译落地: 每类的 form/fields_spec/loader/raw 装载与
原 matrix_contract build 节逐字段一致 (raw_direct 声明式, 不覆盖 build(), runner 与
旧契约路径走同一 load_raw_frame + convert 管线 — 行为等价由管线同一性保证, 并经
抽样逐字节 parity 加固)。契约: ricequant_factor_1d_other_direct_fields。
"""

from __future__ import annotations

from quant_core.matrix import BaseMatrix, MatrixDependency


class RicequantCnEqStockFinancial1dReturnOnInvestedCapitalMatrix(BaseMatrix):
    matrix_name = "ricequant_cn_eq_stock_financial_1d_return_on_invested_capital"
    matrix_class = "raw_direct"
    source = "ricequant"
    author = "panyue"
    form = "OTV"
    raw_dataset = "rq_cn_cs_factor_1d_other"
    raw_cache_dir = "ricequant/cn_cs_factor_1d/other"
    matrix_source = "ricequant.cn_cs_factor_1d/other - return_on_invested_capital"
    transform_desc = "OTV direct daily supplier factor (ann=biz=date)"
    scope = "A 股全市场 RQData 预计算日频因子"
    adjusted = "不复权"
    frequency = "1d"
    known_limitations = ("供应商预计算日频字段; a_share_market_val = A股股本 × A股未复权收盘价。",)
    fields_spec = {
        "date_col": "date",
        "ann_date_col": "date",
        "biz_date_col": "date",
        "symbol_col": "secu_code",
        "field": "return_on_invested_capital",
    }  # noqa: RUF012
    loader = {
        "type": "ParquetPartitionLoader",
        "mode": "full_history",
        "select_columns": ["date", "secu_code", "return_on_invested_capital"],
        "dropna_subset": ["date", "secu_code", "return_on_invested_capital"],
        "drop_duplicates_subset": ["date", "secu_code"],
    }  # noqa: RUF012
    dependencies = (
        MatrixDependency(
            ref=".data/raw/ricequant/cn_cs_factor_1d/other",
            ref_type="raw",
            fields=("date", "secu_code", "return_on_invested_capital"),
        ),
    )


class RicequantCnEqStockValuation1dAShareMarketValMatrix(BaseMatrix):
    matrix_name = "ricequant_cn_eq_stock_valuation_1d_a_share_market_val"
    matrix_class = "raw_direct"
    source = "ricequant"
    author = "panyue"
    form = "OTV"
    raw_dataset = "rq_cn_cs_factor_1d_other"
    raw_cache_dir = "ricequant/cn_cs_factor_1d/other"
    matrix_source = "ricequant.cn_cs_factor_1d/other - a_share_market_val"
    transform_desc = "OTV direct daily supplier factor (ann=biz=date)"
    scope = "A 股全市场 RQData 预计算日频因子"
    adjusted = "不复权"
    frequency = "1d"
    known_limitations = ("供应商预计算日频字段; a_share_market_val = A股股本 × A股未复权收盘价。",)
    fields_spec = {
        "date_col": "date",
        "ann_date_col": "date",
        "biz_date_col": "date",
        "symbol_col": "secu_code",
        "field": "a_share_market_val",
    }  # noqa: RUF012
    loader = {
        "type": "ParquetPartitionLoader",
        "mode": "full_history",
        "select_columns": ["date", "secu_code", "a_share_market_val"],
        "dropna_subset": ["date", "secu_code", "a_share_market_val"],
        "drop_duplicates_subset": ["date", "secu_code"],
    }  # noqa: RUF012
    dependencies = (
        MatrixDependency(
            ref=".data/raw/ricequant/cn_cs_factor_1d/other",
            ref_type="raw",
            fields=("date", "secu_code", "a_share_market_val"),
        ),
    )
