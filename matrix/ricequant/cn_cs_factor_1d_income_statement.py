"""ricequant cn_cs_factor_1d_income_statement dataset — 声明式契约直译迁移 (2026-07-03 全量 class 化)。

由 declarative_specs 代码生成器直译落地: 每类的 form/fields_spec/loader/raw 装载与
原 matrix_contract build 节逐字段一致 (raw_direct 声明式, 不覆盖 build(), runner 与
旧契约路径走同一 load_raw_frame + convert 管线 — 行为等价由管线同一性保证, 并经
抽样逐字节 parity 加固)。契约: ricequant_financial_1d_direct_fields。
"""

from __future__ import annotations

from quant_core.matrix import BaseMatrix, MatrixDependency


class RicequantCnEqStockFinancial1dNetProfitParentCompanyMrq0Matrix(BaseMatrix):
    matrix_name = "ricequant_cn_eq_stock_financial_1d_net_profit_parent_company_mrq_0"
    matrix_class = "raw_direct"
    source = "ricequant"
    author = "panyue"
    form = "OTV"
    raw_dataset = "rq_cn_cs_factor_1d_income_statement"
    raw_cache_dir = "ricequant/cn_cs_factor_1d/income_statement"
    matrix_source = "ricequant.cn_cs_factor_1d/income_statement - net_profit_parent_company_mrq_0"
    transform_desc = "OTV direct daily supplier financial factor (ann=biz=date)"
    scope = "A 股全市场 RQData 预计算财务日频因子"
    adjusted = "不复权"
    frequency = "1d"
    known_limitations = ("供应商预计算日频字段；若旧版公式需要季度 PIT 财报，优先使用 cn_cs_fin/*/ALL raw-state matrix。",)
    fields_spec = {
        "date_col": "date",
        "ann_date_col": "date",
        "biz_date_col": "date",
        "symbol_col": "secu_code",
        "field": "net_profit_parent_company_mrq_0",
    }  # noqa: RUF012
    loader = {
        "type": "ParquetPartitionLoader",
        "mode": "full_history",
        "select_columns": ["date", "secu_code", "net_profit_parent_company_mrq_0"],
        "dropna_subset": ["date", "secu_code", "net_profit_parent_company_mrq_0"],
        "drop_duplicates_subset": ["date", "secu_code"],
    }  # noqa: RUF012
    dependencies = (
        MatrixDependency(
            ref=".data/raw/ricequant/cn_cs_factor_1d/income_statement",
            ref_type="raw",
            fields=("date", "secu_code", "net_profit_parent_company_mrq_0"),
        ),
    )


class RicequantCnEqStockFinancial1dNetProfitParentCompanyTtm0Matrix(BaseMatrix):
    matrix_name = "ricequant_cn_eq_stock_financial_1d_net_profit_parent_company_ttm_0"
    matrix_class = "raw_direct"
    source = "ricequant"
    author = "panyue"
    form = "OTV"
    raw_dataset = "rq_cn_cs_factor_1d_income_statement"
    raw_cache_dir = "ricequant/cn_cs_factor_1d/income_statement"
    matrix_source = "ricequant.cn_cs_factor_1d/income_statement - net_profit_parent_company_ttm_0"
    transform_desc = "OTV direct daily supplier financial factor (ann=biz=date)"
    scope = "A 股全市场 RQData 预计算财务日频因子"
    adjusted = "不复权"
    frequency = "1d"
    known_limitations = ("供应商预计算日频字段；若旧版公式需要季度 PIT 财报，优先使用 cn_cs_fin/*/ALL raw-state matrix。",)
    fields_spec = {
        "date_col": "date",
        "ann_date_col": "date",
        "biz_date_col": "date",
        "symbol_col": "secu_code",
        "field": "net_profit_parent_company_ttm_0",
    }  # noqa: RUF012
    loader = {
        "type": "ParquetPartitionLoader",
        "mode": "full_history",
        "select_columns": ["date", "secu_code", "net_profit_parent_company_ttm_0"],
        "dropna_subset": ["date", "secu_code", "net_profit_parent_company_ttm_0"],
        "drop_duplicates_subset": ["date", "secu_code"],
    }  # noqa: RUF012
    dependencies = (
        MatrixDependency(
            ref=".data/raw/ricequant/cn_cs_factor_1d/income_statement",
            ref_type="raw",
            fields=("date", "secu_code", "net_profit_parent_company_ttm_0"),
        ),
    )


class RicequantCnEqStockFinancial1dOperatingRevenueMrq0Matrix(BaseMatrix):
    matrix_name = "ricequant_cn_eq_stock_financial_1d_operating_revenue_mrq_0"
    matrix_class = "raw_direct"
    source = "ricequant"
    author = "panyue"
    form = "OTV"
    raw_dataset = "rq_cn_cs_factor_1d_income_statement"
    raw_cache_dir = "ricequant/cn_cs_factor_1d/income_statement"
    matrix_source = "ricequant.cn_cs_factor_1d/income_statement - operating_revenue_mrq_0"
    transform_desc = "OTV direct daily supplier financial factor (ann=biz=date)"
    scope = "A 股全市场 RQData 预计算财务日频因子"
    adjusted = "不复权"
    frequency = "1d"
    known_limitations = ("供应商预计算日频字段；若旧版公式需要季度 PIT 财报，优先使用 cn_cs_fin/*/ALL raw-state matrix。",)
    fields_spec = {
        "date_col": "date",
        "ann_date_col": "date",
        "biz_date_col": "date",
        "symbol_col": "secu_code",
        "field": "operating_revenue_mrq_0",
    }  # noqa: RUF012
    loader = {
        "type": "ParquetPartitionLoader",
        "mode": "full_history",
        "select_columns": ["date", "secu_code", "operating_revenue_mrq_0"],
        "dropna_subset": ["date", "secu_code", "operating_revenue_mrq_0"],
        "drop_duplicates_subset": ["date", "secu_code"],
    }  # noqa: RUF012
    dependencies = (
        MatrixDependency(
            ref=".data/raw/ricequant/cn_cs_factor_1d/income_statement",
            ref_type="raw",
            fields=("date", "secu_code", "operating_revenue_mrq_0"),
        ),
    )
