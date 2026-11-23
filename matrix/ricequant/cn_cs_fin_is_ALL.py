"""ricequant cn_cs_fin_is_ALL dataset — 声明式契约直译迁移 (2026-07-03 全量 class 化)。

由 declarative_specs 代码生成器直译落地: 每类的 form/fields_spec/loader/raw 装载与
原 matrix_contract build 节逐字段一致 (raw_direct 声明式, 不覆盖 build(), runner 与
旧契约路径走同一 load_raw_frame + convert 管线 — 行为等价由管线同一性保证, 并经
抽样逐字节 parity 加固)。契约: ricequant_financial_all_direct_fields, ricequant_financial_pit_raw_direct_fields。
"""

from __future__ import annotations

from quant_core.matrix import BaseMatrix, MatrixDependency


class RicequantCnEqStockFinIsAllAdjustedNetProfitMatrix(BaseMatrix):
    matrix_name = "ricequant_cn_eq_stock_fin_is_all_adjusted_net_profit"
    source = "ricequant"
    author = "panyue"
    form = "OTV"
    raw_dataset = "rq_cn_cs_fin_is_all"
    raw_cache_dir = "ricequant/cn_cs_fin/is/ALL"
    matrix_source = "ricequant.cn_cs_fin/is/ALL - adjusted_net_profit"
    transform_desc = "OTV dual index PIT: ann=info_date, biz=quarter-end, value=adjusted_net_profit"
    scope = "A 股全市场财务 is 表 PIT 全版本"
    adjusted = "不复权"
    frequency = "1q"
    known_limitations = ("保留 RQData cn_cs_fin ALL 全版本 PIT；info_date 作为 ann_date 可见日期，quarter 字符串按季度末日期沉淀为 biz_date。", "matrix 只保存供应商 raw 字段状态；季度差分、TTM、同比等业务公式必须在消费端计算。")
    fields_spec = {
        "date_col": "info_date",
        "ann_date_col": "info_date",
        "biz_date_col": "quarter",
        "biz_date_is_quarter": True,
        "symbol_col": "secu_code",
        "field": "adjusted_net_profit",
    }  # noqa: RUF012
    loader = {
        "type": "ParquetPartitionLoader",
        "mode": "full_history",
        "select_columns": ["secu_code", "quarter", "info_date", "adjusted_net_profit"],
        "dropna_subset": ["info_date", "quarter", "adjusted_net_profit"],
    }  # noqa: RUF012
    dependencies = (
        MatrixDependency(
            ref=".data/raw/ricequant/cn_cs_fin/is/ALL",
            ref_type="raw",
            fields=("secu_code", "quarter", "info_date", "adjusted_net_profit"),
        ),
    )


class RicequantCnEqStockFinIsAllBasicEarningsPerShareMatrix(BaseMatrix):
    matrix_name = "ricequant_cn_eq_stock_fin_is_all_basic_earnings_per_share"
    source = "ricequant"
    author = "panyue"
    form = "OTV"
    raw_dataset = "rq_cn_cs_fin_is_all"
    raw_cache_dir = "ricequant/cn_cs_fin/is/ALL"
    matrix_source = "ricequant.cn_cs_fin/is/ALL - basic_earnings_per_share"
    transform_desc = "OTV dual index PIT: ann=info_date, biz=quarter-end, value=basic_earnings_per_share"
    scope = "A 股全市场财务 is 表 PIT 全版本"
    adjusted = "不复权"
    frequency = "1q"
    known_limitations = ("保留 RQData cn_cs_fin ALL 全版本 PIT；info_date 作为 ann_date 可见日期，quarter 字符串按季度末日期沉淀为 biz_date。", "matrix 只保存供应商 raw 字段状态；季度差分、TTM、同比等业务公式必须在消费端计算。")
    fields_spec = {
        "date_col": "info_date",
        "ann_date_col": "info_date",
        "biz_date_col": "quarter",
        "biz_date_is_quarter": True,
        "symbol_col": "secu_code",
        "field": "basic_earnings_per_share",
    }  # noqa: RUF012
    loader = {
        "type": "ParquetPartitionLoader",
        "mode": "full_history",
        "select_columns": ["secu_code", "quarter", "info_date", "basic_earnings_per_share"],
        "dropna_subset": ["info_date", "quarter", "basic_earnings_per_share"],
    }  # noqa: RUF012
    dependencies = (
        MatrixDependency(
            ref=".data/raw/ricequant/cn_cs_fin/is/ALL",
            ref_type="raw",
            fields=("secu_code", "quarter", "info_date", "basic_earnings_per_share"),
        ),
    )


class RicequantCnEqStockFinIsAllCostOfGoodsSoldMatrix(BaseMatrix):
    matrix_name = "ricequant_cn_eq_stock_fin_is_all_cost_of_goods_sold"
    source = "ricequant"
    author = "panyue"
    form = "OTV"
    raw_dataset = "rq_cn_cs_fin_is_all"
    raw_cache_dir = "ricequant/cn_cs_fin/is/ALL"
    matrix_source = "ricequant.cn_cs_fin/is/ALL - cost_of_goods_sold"
    transform_desc = "OTV dual index PIT: ann=info_date, biz=quarter-end, value=cost_of_goods_sold"
    scope = "A 股全市场财务 is 表 PIT 全版本"
    adjusted = "不复权"
    frequency = "1q"
    known_limitations = ("保留 RQData cn_cs_fin ALL 全版本 PIT；info_date 作为 ann_date 可见日期，quarter 字符串按季度末日期沉淀为 biz_date。", "matrix 只保存供应商 raw 字段状态；季度差分、TTM、同比等业务公式必须在消费端计算。")
    fields_spec = {
        "date_col": "info_date",
        "ann_date_col": "info_date",
        "biz_date_col": "quarter",
        "biz_date_is_quarter": True,
        "symbol_col": "secu_code",
        "field": "cost_of_goods_sold",
    }  # noqa: RUF012
    loader = {
        "type": "ParquetPartitionLoader",
        "mode": "full_history",
        "select_columns": ["secu_code", "quarter", "info_date", "cost_of_goods_sold"],
        "dropna_subset": ["info_date", "quarter", "cost_of_goods_sold"],
    }  # noqa: RUF012
    dependencies = (
        MatrixDependency(
            ref=".data/raw/ricequant/cn_cs_fin/is/ALL",
            ref_type="raw",
            fields=("secu_code", "quarter", "info_date", "cost_of_goods_sold"),
        ),
    )


class RicequantCnEqStockFinIsAllFinancialExpensettmMatrix(BaseMatrix):
    matrix_name = "ricequant_cn_eq_stock_fin_is_all_financial_expenseTTM"
    source = "ricequant"
    author = "panyue"
    form = "OTV"
    raw_dataset = "rq_cn_cs_fin_is_all"
    raw_cache_dir = "ricequant/cn_cs_fin/is/ALL"
    matrix_source = "ricequant.cn_cs_fin/is/ALL - financial_expenseTTM"
    transform_desc = "OTV dual index PIT: ann=info_date, biz=quarter-end, value=financial_expenseTTM"
    scope = "A 股全市场财务 is 表 PIT 全版本"
    adjusted = "不复权"
    frequency = "1q"
    known_limitations = ("保留 RQData cn_cs_fin ALL 全版本 PIT；info_date 作为 ann_date 可见日期，quarter 字符串按季度末日期沉淀为 biz_date。", "matrix 只保存供应商 raw 字段状态；季度差分、TTM、同比等业务公式必须在消费端计算。")
    fields_spec = {
        "date_col": "info_date",
        "ann_date_col": "info_date",
        "biz_date_col": "quarter",
        "biz_date_is_quarter": True,
        "symbol_col": "secu_code",
        "field": "financial_expenseTTM",
    }  # noqa: RUF012
    loader = {
        "type": "ParquetPartitionLoader",
        "mode": "full_history",
        "select_columns": ["secu_code", "quarter", "info_date", "financial_expenseTTM"],
        "dropna_subset": ["info_date", "quarter", "financial_expenseTTM"],
    }  # noqa: RUF012
    dependencies = (
        MatrixDependency(
            ref=".data/raw/ricequant/cn_cs_fin/is/ALL",
            ref_type="raw",
            fields=("secu_code", "quarter", "info_date", "financial_expenseTTM"),
        ),
    )


class RicequantCnEqStockFinIsAllFinancingExpenseMatrix(BaseMatrix):
    matrix_name = "ricequant_cn_eq_stock_fin_is_all_financing_expense"
    source = "ricequant"
    author = "panyue"
    form = "OTV"
    raw_dataset = "rq_cn_cs_fin_is_all"
    raw_cache_dir = "ricequant/cn_cs_fin/is/ALL"
    matrix_source = "ricequant.cn_cs_fin/is/ALL - financing_expense"
    transform_desc = "OTV dual index PIT: ann=info_date, biz=quarter-end, value=financing_expense"
    scope = "A 股全市场财务 is 表 PIT 全版本"
    adjusted = "不复权"
    frequency = "1q"
    known_limitations = ("保留 RQData cn_cs_fin ALL 全版本 PIT；info_date 作为 ann_date 可见日期，quarter 字符串按季度末日期沉淀为 biz_date。", "matrix 只保存供应商 raw 字段状态；季度差分、TTM、同比等业务公式必须在消费端计算。")
    fields_spec = {
        "date_col": "info_date",
        "ann_date_col": "info_date",
        "biz_date_col": "quarter",
        "biz_date_is_quarter": True,
        "symbol_col": "secu_code",
        "field": "financing_expense",
    }  # noqa: RUF012
    loader = {
        "type": "ParquetPartitionLoader",
        "mode": "full_history",
        "select_columns": ["secu_code", "quarter", "info_date", "financing_expense"],
        "dropna_subset": ["info_date", "quarter", "financing_expense"],
    }  # noqa: RUF012
    dependencies = (
        MatrixDependency(
            ref=".data/raw/ricequant/cn_cs_fin/is/ALL",
            ref_type="raw",
            fields=("secu_code", "quarter", "info_date", "financing_expense"),
        ),
    )


class RicequantCnEqStockFinIsAllIncomeTaxMatrix(BaseMatrix):
    matrix_name = "ricequant_cn_eq_stock_fin_is_all_income_tax"
    source = "ricequant"
    author = "panyue"
    form = "OTV"
    raw_dataset = "rq_cn_cs_fin_is_all"
    raw_cache_dir = "ricequant/cn_cs_fin/is/ALL"
    matrix_source = "ricequant.cn_cs_fin/is/ALL - income_tax"
    transform_desc = "OTV dual index PIT: ann=info_date, biz=quarter-end, value=income_tax"
    scope = "A 股全市场财务 is 表 PIT 全版本"
    adjusted = "不复权"
    frequency = "1q"
    known_limitations = ("保留 RQData cn_cs_fin ALL 全版本 PIT；info_date 作为 ann_date 可见日期，quarter 字符串按季度末日期沉淀为 biz_date。", "matrix 只保存供应商 raw 字段状态；季度差分、TTM、同比等业务公式必须在消费端计算。")
    fields_spec = {
        "date_col": "info_date",
        "ann_date_col": "info_date",
        "biz_date_col": "quarter",
        "biz_date_is_quarter": True,
        "symbol_col": "secu_code",
        "field": "income_tax",
    }  # noqa: RUF012
    loader = {
        "type": "ParquetPartitionLoader",
        "mode": "full_history",
        "select_columns": ["secu_code", "quarter", "info_date", "income_tax"],
        "dropna_subset": ["info_date", "quarter", "income_tax"],
    }  # noqa: RUF012
    dependencies = (
        MatrixDependency(
            ref=".data/raw/ricequant/cn_cs_fin/is/ALL",
            ref_type="raw",
            fields=("secu_code", "quarter", "info_date", "income_tax"),
        ),
    )


class RicequantCnEqStockFinIsAllNetProfitMatrix(BaseMatrix):
    matrix_name = "ricequant_cn_eq_stock_fin_is_all_net_profit"
    source = "ricequant"
    author = "panyue"
    form = "OTV"
    raw_dataset = "rq_cn_cs_fin_is_all"
    raw_cache_dir = "ricequant/cn_cs_fin/is/ALL"
    matrix_source = "ricequant.cn_cs_fin/is/ALL - net_profit"
    transform_desc = "OTV dual index PIT: ann=info_date, biz=quarter-end, value=net_profit"
    scope = "A 股全市场财务 is 表 PIT 全版本"
    adjusted = "不复权"
    frequency = "1q"
    known_limitations = ("保留 RQData cn_cs_fin ALL 全版本 PIT；info_date 作为 ann_date 可见日期，quarter 字符串按季度末日期沉淀为 biz_date。", "matrix 只保存供应商 raw 字段状态；季度差分、TTM、同比等业务公式必须在消费端计算。")
    fields_spec = {
        "date_col": "info_date",
        "ann_date_col": "info_date",
        "biz_date_col": "quarter",
        "biz_date_is_quarter": True,
        "symbol_col": "secu_code",
        "field": "net_profit",
    }  # noqa: RUF012
    loader = {
        "type": "ParquetPartitionLoader",
        "mode": "full_history",
        "select_columns": ["secu_code", "quarter", "info_date", "net_profit"],
        "dropna_subset": ["info_date", "quarter", "net_profit"],
    }  # noqa: RUF012
    dependencies = (
        MatrixDependency(
            ref=".data/raw/ricequant/cn_cs_fin/is/ALL",
            ref_type="raw",
            fields=("secu_code", "quarter", "info_date", "net_profit"),
        ),
    )


class RicequantCnEqStockFinIsAllNetProfitttmMatrix(BaseMatrix):
    matrix_name = "ricequant_cn_eq_stock_fin_is_all_net_profitTTM"
    source = "ricequant"
    author = "panyue"
    form = "OTV"
    raw_dataset = "rq_cn_cs_fin_is_all"
    raw_cache_dir = "ricequant/cn_cs_fin/is/ALL"
    matrix_source = "ricequant.cn_cs_fin/is/ALL - net_profitTTM"
    transform_desc = "OTV dual index PIT: ann=info_date, biz=quarter-end, value=net_profitTTM"
    scope = "A 股全市场财务 is 表 PIT 全版本"
    adjusted = "不复权"
    frequency = "1q"
    known_limitations = ("保留 RQData cn_cs_fin ALL 全版本 PIT；info_date 作为 ann_date 可见日期，quarter 字符串按季度末日期沉淀为 biz_date。", "matrix 只保存供应商 raw 字段状态；季度差分、TTM、同比等业务公式必须在消费端计算。")
    fields_spec = {
        "date_col": "info_date",
        "ann_date_col": "info_date",
        "biz_date_col": "quarter",
        "biz_date_is_quarter": True,
        "symbol_col": "secu_code",
        "field": "net_profitTTM",
    }  # noqa: RUF012
    loader = {
        "type": "ParquetPartitionLoader",
        "mode": "full_history",
        "select_columns": ["secu_code", "quarter", "info_date", "net_profitTTM"],
        "dropna_subset": ["info_date", "quarter", "net_profitTTM"],
    }  # noqa: RUF012
    dependencies = (
        MatrixDependency(
            ref=".data/raw/ricequant/cn_cs_fin/is/ALL",
            ref_type="raw",
            fields=("secu_code", "quarter", "info_date", "net_profitTTM"),
        ),
    )


class RicequantCnEqStockFinIsAllNetProfitDeductNonRecurringPnlMatrix(BaseMatrix):
    matrix_name = "ricequant_cn_eq_stock_fin_is_all_net_profit_deduct_non_recurring_pnl"
    source = "ricequant"
    author = "panyue"
    form = "OTV"
    raw_dataset = "rq_cn_cs_fin_is_all"
    raw_cache_dir = "ricequant/cn_cs_fin/is/ALL"
    matrix_source = "ricequant.cn_cs_fin/is/ALL - net_profit_deduct_non_recurring_pnl"
    transform_desc = "OTV dual index PIT: ann=info_date, biz=quarter-end, value=net_profit_deduct_non_recurring_pnl"
    scope = "A 股全市场财务 is 表 PIT 全版本"
    adjusted = "不复权"
    frequency = "1q"
    known_limitations = ("保留 RQData cn_cs_fin ALL 全版本 PIT；info_date 作为 ann_date 可见日期，quarter 字符串按季度末日期沉淀为 biz_date。", "matrix 只保存供应商 raw 字段状态；季度差分、TTM、同比等业务公式必须在消费端计算。")
    fields_spec = {
        "date_col": "info_date",
        "ann_date_col": "info_date",
        "biz_date_col": "quarter",
        "biz_date_is_quarter": True,
        "symbol_col": "secu_code",
        "field": "net_profit_deduct_non_recurring_pnl",
    }  # noqa: RUF012
    loader = {
        "type": "ParquetPartitionLoader",
        "mode": "full_history",
        "select_columns": ["secu_code", "quarter", "info_date", "net_profit_deduct_non_recurring_pnl"],
        "dropna_subset": ["info_date", "quarter", "net_profit_deduct_non_recurring_pnl"],
    }  # noqa: RUF012
    dependencies = (
        MatrixDependency(
            ref=".data/raw/ricequant/cn_cs_fin/is/ALL",
            ref_type="raw",
            fields=("secu_code", "quarter", "info_date", "net_profit_deduct_non_recurring_pnl"),
        ),
    )


class RicequantCnEqStockFinIsAllNetProfitParentCompanyMatrix(BaseMatrix):
    matrix_name = "ricequant_cn_eq_stock_fin_is_all_net_profit_parent_company"
    source = "ricequant"
    author = "panyue"
    form = "OTV"
    raw_dataset = "rq_cn_cs_fin_is_all"
    raw_cache_dir = "ricequant/cn_cs_fin/is/ALL"
    matrix_source = "ricequant.cn_cs_fin/is/ALL - net_profit_parent_company"
    transform_desc = "OTV dual index PIT: ann=info_date, biz=quarter-end, value=net_profit_parent_company"
    scope = "A 股全市场财务 is 表 PIT 全版本"
    adjusted = "不复权"
    frequency = "1q"
    known_limitations = ("保留 RQData cn_cs_fin ALL 全版本 PIT；info_date 作为 ann_date 可见日期，quarter 字符串按季度末日期沉淀为 biz_date。", "matrix 只保存供应商 raw 字段状态；季度差分、TTM、同比等业务公式必须在消费端计算。")
    fields_spec = {
        "date_col": "info_date",
        "ann_date_col": "info_date",
        "biz_date_col": "quarter",
        "biz_date_is_quarter": True,
        "symbol_col": "secu_code",
        "field": "net_profit_parent_company",
    }  # noqa: RUF012
    loader = {
        "type": "ParquetPartitionLoader",
        "mode": "full_history",
        "select_columns": ["secu_code", "quarter", "info_date", "net_profit_parent_company"],
        "dropna_subset": ["info_date", "quarter", "net_profit_parent_company"],
    }  # noqa: RUF012
    dependencies = (
        MatrixDependency(
            ref=".data/raw/ricequant/cn_cs_fin/is/ALL",
            ref_type="raw",
            fields=("secu_code", "quarter", "info_date", "net_profit_parent_company"),
        ),
    )


class RicequantCnEqStockFinIsAllNonRecurringPnlMatrix(BaseMatrix):
    matrix_name = "ricequant_cn_eq_stock_fin_is_all_non_recurring_pnl"
    source = "ricequant"
    author = "panyue"
    form = "OTV"
    raw_dataset = "rq_cn_cs_fin_is_all"
    raw_cache_dir = "ricequant/cn_cs_fin/is/ALL"
    matrix_source = "ricequant.cn_cs_fin/is/ALL - non_recurring_pnl"
    transform_desc = "OTV dual index PIT: ann=info_date, biz=quarter-end, value=non_recurring_pnl"
    scope = "A 股全市场财务 is 表 PIT 全版本"
    adjusted = "不复权"
    frequency = "1q"
    known_limitations = ("保留 RQData cn_cs_fin ALL 全版本 PIT；info_date 作为 ann_date 可见日期，quarter 字符串按季度末日期沉淀为 biz_date。", "matrix 只保存供应商 raw 字段状态；季度差分、TTM、同比等业务公式必须在消费端计算。")
    fields_spec = {
        "date_col": "info_date",
        "ann_date_col": "info_date",
        "biz_date_col": "quarter",
        "biz_date_is_quarter": True,
        "symbol_col": "secu_code",
        "field": "non_recurring_pnl",
    }  # noqa: RUF012
    loader = {
        "type": "ParquetPartitionLoader",
        "mode": "full_history",
        "select_columns": ["secu_code", "quarter", "info_date", "non_recurring_pnl"],
        "dropna_subset": ["info_date", "quarter", "non_recurring_pnl"],
    }  # noqa: RUF012
    dependencies = (
        MatrixDependency(
            ref=".data/raw/ricequant/cn_cs_fin/is/ALL",
            ref_type="raw",
            fields=("secu_code", "quarter", "info_date", "non_recurring_pnl"),
        ),
    )


class RicequantCnEqStockFinIsAllNpParentCompanyOwnersttmMatrix(BaseMatrix):
    matrix_name = "ricequant_cn_eq_stock_fin_is_all_np_parent_company_ownersTTM"
    source = "ricequant"
    author = "panyue"
    form = "OTV"
    raw_dataset = "rq_cn_cs_fin_is_all"
    raw_cache_dir = "ricequant/cn_cs_fin/is/ALL"
    matrix_source = "ricequant.cn_cs_fin/is/ALL - np_parent_company_ownersTTM"
    transform_desc = "OTV dual index PIT: ann=info_date, biz=quarter-end, value=np_parent_company_ownersTTM"
    scope = "A 股全市场财务 is 表 PIT 全版本"
    adjusted = "不复权"
    frequency = "1q"
    known_limitations = ("保留 RQData cn_cs_fin ALL 全版本 PIT；info_date 作为 ann_date 可见日期，quarter 字符串按季度末日期沉淀为 biz_date。", "matrix 只保存供应商 raw 字段状态；季度差分、TTM、同比等业务公式必须在消费端计算。")
    fields_spec = {
        "date_col": "info_date",
        "ann_date_col": "info_date",
        "biz_date_col": "quarter",
        "biz_date_is_quarter": True,
        "symbol_col": "secu_code",
        "field": "np_parent_company_ownersTTM",
    }  # noqa: RUF012
    loader = {
        "type": "ParquetPartitionLoader",
        "mode": "full_history",
        "select_columns": ["secu_code", "quarter", "info_date", "np_parent_company_ownersTTM"],
        "dropna_subset": ["info_date", "quarter", "np_parent_company_ownersTTM"],
    }  # noqa: RUF012
    dependencies = (
        MatrixDependency(
            ref=".data/raw/ricequant/cn_cs_fin/is/ALL",
            ref_type="raw",
            fields=("secu_code", "quarter", "info_date", "np_parent_company_ownersTTM"),
        ),
    )


class RicequantCnEqStockFinIsAllOperatingProfitttmMatrix(BaseMatrix):
    matrix_name = "ricequant_cn_eq_stock_fin_is_all_operating_profitTTM"
    source = "ricequant"
    author = "panyue"
    form = "OTV"
    raw_dataset = "rq_cn_cs_fin_is_all"
    raw_cache_dir = "ricequant/cn_cs_fin/is/ALL"
    matrix_source = "ricequant.cn_cs_fin/is/ALL - operating_profitTTM"
    transform_desc = "OTV dual index PIT: ann=info_date, biz=quarter-end, value=operating_profitTTM"
    scope = "A 股全市场财务 is 表 PIT 全版本"
    adjusted = "不复权"
    frequency = "1q"
    known_limitations = ("保留 RQData cn_cs_fin ALL 全版本 PIT；info_date 作为 ann_date 可见日期，quarter 字符串按季度末日期沉淀为 biz_date。", "matrix 只保存供应商 raw 字段状态；季度差分、TTM、同比等业务公式必须在消费端计算。")
    fields_spec = {
        "date_col": "info_date",
        "ann_date_col": "info_date",
        "biz_date_col": "quarter",
        "biz_date_is_quarter": True,
        "symbol_col": "secu_code",
        "field": "operating_profitTTM",
    }  # noqa: RUF012
    loader = {
        "type": "ParquetPartitionLoader",
        "mode": "full_history",
        "select_columns": ["secu_code", "quarter", "info_date", "operating_profitTTM"],
        "dropna_subset": ["info_date", "quarter", "operating_profitTTM"],
    }  # noqa: RUF012
    dependencies = (
        MatrixDependency(
            ref=".data/raw/ricequant/cn_cs_fin/is/ALL",
            ref_type="raw",
            fields=("secu_code", "quarter", "info_date", "operating_profitTTM"),
        ),
    )


class RicequantCnEqStockFinIsAllOperatingRevenueMatrix(BaseMatrix):
    matrix_name = "ricequant_cn_eq_stock_fin_is_all_operating_revenue"
    source = "ricequant"
    author = "panyue"
    form = "OTV"
    raw_dataset = "rq_cn_cs_fin_is_all"
    raw_cache_dir = "ricequant/cn_cs_fin/is/ALL"
    matrix_source = "ricequant.cn_cs_fin/is/ALL - operating_revenue"
    transform_desc = "OTV dual index PIT: ann=info_date, biz=quarter-end, value=operating_revenue"
    scope = "A 股全市场财务 is 表 PIT 全版本"
    adjusted = "不复权"
    frequency = "1q"
    known_limitations = ("保留 RQData cn_cs_fin ALL 全版本 PIT；info_date 作为 ann_date 可见日期，quarter 字符串按季度末日期沉淀为 biz_date。", "matrix 只保存供应商 raw 字段状态；季度差分、TTM、同比等业务公式必须在消费端计算。")
    fields_spec = {
        "date_col": "info_date",
        "ann_date_col": "info_date",
        "biz_date_col": "quarter",
        "biz_date_is_quarter": True,
        "symbol_col": "secu_code",
        "field": "operating_revenue",
    }  # noqa: RUF012
    loader = {
        "type": "ParquetPartitionLoader",
        "mode": "full_history",
        "select_columns": ["secu_code", "quarter", "info_date", "operating_revenue"],
        "dropna_subset": ["info_date", "quarter", "operating_revenue"],
    }  # noqa: RUF012
    dependencies = (
        MatrixDependency(
            ref=".data/raw/ricequant/cn_cs_fin/is/ALL",
            ref_type="raw",
            fields=("secu_code", "quarter", "info_date", "operating_revenue"),
        ),
    )


class RicequantCnEqStockFinIsAllOperatingRevenuettmMatrix(BaseMatrix):
    matrix_name = "ricequant_cn_eq_stock_fin_is_all_operating_revenueTTM"
    source = "ricequant"
    author = "panyue"
    form = "OTV"
    raw_dataset = "rq_cn_cs_fin_is_all"
    raw_cache_dir = "ricequant/cn_cs_fin/is/ALL"
    matrix_source = "ricequant.cn_cs_fin/is/ALL - operating_revenueTTM"
    transform_desc = "OTV dual index PIT: ann=info_date, biz=quarter-end, value=operating_revenueTTM"
    scope = "A 股全市场财务 is 表 PIT 全版本"
    adjusted = "不复权"
    frequency = "1q"
    known_limitations = ("保留 RQData cn_cs_fin ALL 全版本 PIT；info_date 作为 ann_date 可见日期，quarter 字符串按季度末日期沉淀为 biz_date。", "matrix 只保存供应商 raw 字段状态；季度差分、TTM、同比等业务公式必须在消费端计算。")
    fields_spec = {
        "date_col": "info_date",
        "ann_date_col": "info_date",
        "biz_date_col": "quarter",
        "biz_date_is_quarter": True,
        "symbol_col": "secu_code",
        "field": "operating_revenueTTM",
    }  # noqa: RUF012
    loader = {
        "type": "ParquetPartitionLoader",
        "mode": "full_history",
        "select_columns": ["secu_code", "quarter", "info_date", "operating_revenueTTM"],
        "dropna_subset": ["info_date", "quarter", "operating_revenueTTM"],
    }  # noqa: RUF012
    dependencies = (
        MatrixDependency(
            ref=".data/raw/ricequant/cn_cs_fin/is/ALL",
            ref_type="raw",
            fields=("secu_code", "quarter", "info_date", "operating_revenueTTM"),
        ),
    )


class RicequantCnEqStockFinIsAllProfitFromOperationMatrix(BaseMatrix):
    matrix_name = "ricequant_cn_eq_stock_fin_is_all_profit_from_operation"
    source = "ricequant"
    author = "panyue"
    form = "OTV"
    raw_dataset = "rq_cn_cs_fin_is_all"
    raw_cache_dir = "ricequant/cn_cs_fin/is/ALL"
    matrix_source = "ricequant.cn_cs_fin/is/ALL - profit_from_operation"
    transform_desc = "OTV dual index PIT: ann=info_date, biz=quarter-end, value=profit_from_operation"
    scope = "A 股全市场财务 is 表 PIT 全版本"
    adjusted = "不复权"
    frequency = "1q"
    known_limitations = ("保留 RQData cn_cs_fin ALL 全版本 PIT；info_date 作为 ann_date 可见日期，quarter 字符串按季度末日期沉淀为 biz_date。", "matrix 只保存供应商 raw 字段状态；季度差分、TTM、同比等业务公式必须在消费端计算。")
    fields_spec = {
        "date_col": "info_date",
        "ann_date_col": "info_date",
        "biz_date_col": "quarter",
        "biz_date_is_quarter": True,
        "symbol_col": "secu_code",
        "field": "profit_from_operation",
    }  # noqa: RUF012
    loader = {
        "type": "ParquetPartitionLoader",
        "mode": "full_history",
        "select_columns": ["secu_code", "quarter", "info_date", "profit_from_operation"],
        "dropna_subset": ["info_date", "quarter", "profit_from_operation"],
    }  # noqa: RUF012
    dependencies = (
        MatrixDependency(
            ref=".data/raw/ricequant/cn_cs_fin/is/ALL",
            ref_type="raw",
            fields=("secu_code", "quarter", "info_date", "profit_from_operation"),
        ),
    )


class RicequantCnEqStockFinIsAllRNDMatrix(BaseMatrix):
    matrix_name = "ricequant_cn_eq_stock_fin_is_all_r_n_d"
    source = "ricequant"
    author = "panyue"
    form = "OTV"
    raw_dataset = "rq_cn_cs_fin_is_all"
    raw_cache_dir = "ricequant/cn_cs_fin/is/ALL"
    matrix_source = "ricequant.cn_cs_fin/is/ALL - r_n_d"
    transform_desc = "OTV dual index PIT: ann=info_date, biz=quarter-end, value=r_n_d"
    scope = "A 股全市场财务 is 表 PIT 全版本"
    adjusted = "不复权"
    frequency = "1q"
    known_limitations = ("保留 RQData cn_cs_fin ALL 全版本 PIT；info_date 作为 ann_date 可见日期，quarter 字符串按季度末日期沉淀为 biz_date。", "matrix 只保存供应商 raw 字段状态；季度差分、TTM、同比等业务公式必须在消费端计算。")
    fields_spec = {
        "date_col": "info_date",
        "ann_date_col": "info_date",
        "biz_date_col": "quarter",
        "biz_date_is_quarter": True,
        "symbol_col": "secu_code",
        "field": "r_n_d",
    }  # noqa: RUF012
    loader = {
        "type": "ParquetPartitionLoader",
        "mode": "full_history",
        "select_columns": ["secu_code", "quarter", "info_date", "r_n_d"],
        "dropna_subset": ["info_date", "quarter", "r_n_d"],
    }  # noqa: RUF012
    dependencies = (
        MatrixDependency(
            ref=".data/raw/ricequant/cn_cs_fin/is/ALL",
            ref_type="raw",
            fields=("secu_code", "quarter", "info_date", "r_n_d"),
        ),
    )


class RicequantCnEqStockFinIsAllRevenueMatrix(BaseMatrix):
    matrix_name = "ricequant_cn_eq_stock_fin_is_all_revenue"
    source = "ricequant"
    author = "panyue"
    form = "OTV"
    raw_dataset = "rq_cn_cs_fin_is_all"
    raw_cache_dir = "ricequant/cn_cs_fin/is/ALL"
    matrix_source = "ricequant.cn_cs_fin/is/ALL - revenue"
    transform_desc = "OTV dual index PIT: ann=info_date, biz=quarter-end, value=revenue"
    scope = "A 股全市场财务 is 表 PIT 全版本"
    adjusted = "不复权"
    frequency = "1q"
    known_limitations = ("保留 RQData cn_cs_fin ALL 全版本 PIT；info_date 作为 ann_date 可见日期，quarter 字符串按季度末日期沉淀为 biz_date。", "matrix 只保存供应商 raw 字段状态；季度差分、TTM、同比等业务公式必须在消费端计算。")
    fields_spec = {
        "date_col": "info_date",
        "ann_date_col": "info_date",
        "biz_date_col": "quarter",
        "biz_date_is_quarter": True,
        "symbol_col": "secu_code",
        "field": "revenue",
    }  # noqa: RUF012
    loader = {
        "type": "ParquetPartitionLoader",
        "mode": "full_history",
        "select_columns": ["secu_code", "quarter", "info_date", "revenue"],
        "dropna_subset": ["info_date", "quarter", "revenue"],
    }  # noqa: RUF012
    dependencies = (
        MatrixDependency(
            ref=".data/raw/ricequant/cn_cs_fin/is/ALL",
            ref_type="raw",
            fields=("secu_code", "quarter", "info_date", "revenue"),
        ),
    )


class RicequantCnEqStockFinIsAllTotalProfitttmMatrix(BaseMatrix):
    matrix_name = "ricequant_cn_eq_stock_fin_is_all_total_profitTTM"
    source = "ricequant"
    author = "panyue"
    form = "OTV"
    raw_dataset = "rq_cn_cs_fin_is_all"
    raw_cache_dir = "ricequant/cn_cs_fin/is/ALL"
    matrix_source = "ricequant.cn_cs_fin/is/ALL - total_profitTTM"
    transform_desc = "OTV dual index PIT: ann=info_date, biz=quarter-end, value=total_profitTTM"
    scope = "A 股全市场财务 is 表 PIT 全版本"
    adjusted = "不复权"
    frequency = "1q"
    known_limitations = ("保留 RQData cn_cs_fin ALL 全版本 PIT；info_date 作为 ann_date 可见日期，quarter 字符串按季度末日期沉淀为 biz_date。", "matrix 只保存供应商 raw 字段状态；季度差分、TTM、同比等业务公式必须在消费端计算。")
    fields_spec = {
        "date_col": "info_date",
        "ann_date_col": "info_date",
        "biz_date_col": "quarter",
        "biz_date_is_quarter": True,
        "symbol_col": "secu_code",
        "field": "total_profitTTM",
    }  # noqa: RUF012
    loader = {
        "type": "ParquetPartitionLoader",
        "mode": "full_history",
        "select_columns": ["secu_code", "quarter", "info_date", "total_profitTTM"],
        "dropna_subset": ["info_date", "quarter", "total_profitTTM"],
    }  # noqa: RUF012
    dependencies = (
        MatrixDependency(
            ref=".data/raw/ricequant/cn_cs_fin/is/ALL",
            ref_type="raw",
            fields=("secu_code", "quarter", "info_date", "total_profitTTM"),
        ),
    )


class RicequantCnEqStockFinIsTtmOperatingRevenueMatrix(BaseMatrix):
    matrix_name = "ricequant_cn_eq_stock_fin_is_ttm_operating_revenue"
    source = "ricequant"
    author = "panyue"
    form = "OTV"
    raw_dataset = "rq_cn_cs_fin_is_all"
    raw_cache_dir = "ricequant/cn_cs_fin/is/ALL"
    matrix_source = "ricequant.cn_cs_fin/is/ALL - operating_revenueTTM"
    transform_desc = "OTV dual index PIT: ann=info_date, biz=quarter-end, value=operating_revenueTTM"
    scope = "A 股全市场利润表 TTM PIT 全版本"
    adjusted = "不复权"
    frequency = "1q"
    known_limitations = ("保留 RQData ALL 全版本 PIT；info_date 作为 ann_date 可见日期，quarter 字符串按季度末日期沉淀为 biz_date。",)
    fields_spec = {
        "date_col": "info_date",
        "ann_date_col": "info_date",
        "biz_date_col": "quarter",
        "biz_date_is_quarter": True,
        "symbol_col": "secu_code",
        "field": "operating_revenueTTM",
    }  # noqa: RUF012
    loader = {
        "type": "ParquetPartitionLoader",
        "mode": "full_history",
        "select_columns": ["secu_code", "quarter", "info_date", "operating_revenueTTM"],
        "dropna_subset": ["info_date", "quarter", "operating_revenueTTM"],
    }  # noqa: RUF012
    dependencies = (
        MatrixDependency(
            ref=".data/raw/ricequant/cn_cs_fin/is/ALL",
            ref_type="raw",
            fields=("secu_code", "quarter", "info_date", "operating_revenueTTM"),
        ),
    )


class RicequantCnEqStockFinIsAllSellingExpenseMatrix(BaseMatrix):
    matrix_name = "ricequant_cn_eq_stock_fin_is_all_selling_expense"
    source = "ricequant"
    author = "panyue"
    form = "OTV"
    raw_dataset = "rq_cn_cs_fin_is_all"
    raw_cache_dir = "ricequant/cn_cs_fin/is/ALL"
    matrix_source = "ricequant.cn_cs_fin/is/ALL - selling_expense"
    transform_desc = "OTV dual index PIT: ann=info_date, biz=quarter-end, value=selling_expense"
    scope = "A 股全市场财务 is 表 PIT 全版本"
    adjusted = "不复权"
    frequency = "1q"
    known_limitations = ("保留 RQData cn_cs_fin ALL 全版本 PIT；info_date 作为 ann_date 可见日期，quarter 字符串按季度末日期沉淀为 biz_date。", "matrix 只保存供应商 raw 字段状态；季度差分、TTM、同比等业务公式必须在消费端计算。")
    fields_spec = {
        "date_col": "info_date",
        "ann_date_col": "info_date",
        "biz_date_col": "quarter",
        "biz_date_is_quarter": True,
        "symbol_col": "secu_code",
        "field": "selling_expense",
    }  # noqa: RUF012
    loader = {
        "type": "ParquetPartitionLoader",
        "mode": "full_history",
        "select_columns": ["secu_code", "quarter", "info_date", "selling_expense"],
        "dropna_subset": ["info_date", "quarter", "selling_expense"],
    }  # noqa: RUF012
    dependencies = (
        MatrixDependency(
            ref=".data/raw/ricequant/cn_cs_fin/is/ALL",
            ref_type="raw",
            fields=("secu_code", "quarter", "info_date", "selling_expense"),
        ),
    )
