"""ricequant cn_cs_fin_bs_ALL dataset — 声明式契约直译迁移 (2026-07-03 全量 class 化)。

由 declarative_specs 代码生成器直译落地: 每类的 form/fields_spec/loader/raw 装载与
原 matrix_contract build 节逐字段一致 (raw_direct 声明式, 不覆盖 build(), runner 与
旧契约路径走同一 load_raw_frame + convert 管线 — 行为等价由管线同一性保证, 并经
抽样逐字节 parity 加固)。契约: ricequant_fin_bs_pit_sewithoutmi_legacy, ricequant_financial_pit_raw_direct_fields。
"""

from __future__ import annotations

from quant_core.matrix import BaseMatrix, MatrixDependency


class RicequantCnEqStockFinBsAllAcctsPayableMatrix(BaseMatrix):
    matrix_name = "ricequant_cn_eq_stock_fin_bs_all_accts_payable"
    matrix_class = "raw_direct"
    source = "ricequant"
    author = "panyue"
    form = "OTV"
    raw_dataset = "rq_cn_cs_fin_bs_all"
    raw_cache_dir = "ricequant/cn_cs_fin/bs/ALL"
    matrix_source = "ricequant.cn_cs_fin/bs/ALL - accts_payable"
    transform_desc = "OTV dual index PIT: ann=info_date, biz=quarter-end, value=accts_payable"
    scope = "A 股全市场财务 bs 表 PIT 全版本"
    adjusted = "不复权"
    frequency = "1q"
    known_limitations = ("保留 RQData cn_cs_fin ALL 全版本 PIT；info_date 作为 ann_date 可见日期，quarter 字符串按季度末日期沉淀为 biz_date。", "matrix 只保存供应商 raw 字段状态；季度差分、TTM、同比等业务公式必须在消费端计算。")
    fields_spec = {
        "date_col": "info_date",
        "ann_date_col": "info_date",
        "biz_date_col": "quarter",
        "biz_date_is_quarter": True,
        "symbol_col": "secu_code",
        "field": "accts_payable",
    }  # noqa: RUF012
    loader = {
        "type": "ParquetPartitionLoader",
        "mode": "full_history",
        "select_columns": ["secu_code", "quarter", "info_date", "accts_payable"],
        "dropna_subset": ["info_date", "quarter", "accts_payable"],
    }  # noqa: RUF012
    dependencies = (
        MatrixDependency(
            ref=".data/raw/ricequant/cn_cs_fin/bs/ALL",
            ref_type="raw",
            fields=("secu_code", "quarter", "info_date", "accts_payable"),
        ),
    )


class RicequantCnEqStockFinBsAllAdvanceFromCustomersMatrix(BaseMatrix):
    matrix_name = "ricequant_cn_eq_stock_fin_bs_all_advance_from_customers"
    matrix_class = "raw_direct"
    source = "ricequant"
    author = "panyue"
    form = "OTV"
    raw_dataset = "rq_cn_cs_fin_bs_all"
    raw_cache_dir = "ricequant/cn_cs_fin/bs/ALL"
    matrix_source = "ricequant.cn_cs_fin/bs/ALL - advance_from_customers"
    transform_desc = "OTV dual index PIT: ann=info_date, biz=quarter-end, value=advance_from_customers"
    scope = "A 股全市场财务 bs 表 PIT 全版本"
    adjusted = "不复权"
    frequency = "1q"
    known_limitations = ("保留 RQData cn_cs_fin ALL 全版本 PIT；info_date 作为 ann_date 可见日期，quarter 字符串按季度末日期沉淀为 biz_date。", "matrix 只保存供应商 raw 字段状态；季度差分、TTM、同比等业务公式必须在消费端计算。")
    fields_spec = {
        "date_col": "info_date",
        "ann_date_col": "info_date",
        "biz_date_col": "quarter",
        "biz_date_is_quarter": True,
        "symbol_col": "secu_code",
        "field": "advance_from_customers",
    }  # noqa: RUF012
    loader = {
        "type": "ParquetPartitionLoader",
        "mode": "full_history",
        "select_columns": ["secu_code", "quarter", "info_date", "advance_from_customers"],
        "dropna_subset": ["info_date", "quarter", "advance_from_customers"],
    }  # noqa: RUF012
    dependencies = (
        MatrixDependency(
            ref=".data/raw/ricequant/cn_cs_fin/bs/ALL",
            ref_type="raw",
            fields=("secu_code", "quarter", "info_date", "advance_from_customers"),
        ),
    )


class RicequantCnEqStockFinBsAllBillAcctsReceivableMatrix(BaseMatrix):
    matrix_name = "ricequant_cn_eq_stock_fin_bs_all_bill_accts_receivable"
    matrix_class = "raw_direct"
    source = "ricequant"
    author = "panyue"
    form = "OTV"
    raw_dataset = "rq_cn_cs_fin_bs_all"
    raw_cache_dir = "ricequant/cn_cs_fin/bs/ALL"
    matrix_source = "ricequant.cn_cs_fin/bs/ALL - bill_accts_receivable"
    transform_desc = "OTV dual index PIT: ann=info_date, biz=quarter-end, value=bill_accts_receivable"
    scope = "A 股全市场财务 bs 表 PIT 全版本"
    adjusted = "不复权"
    frequency = "1q"
    known_limitations = ("保留 RQData cn_cs_fin ALL 全版本 PIT；info_date 作为 ann_date 可见日期，quarter 字符串按季度末日期沉淀为 biz_date。", "matrix 只保存供应商 raw 字段状态；季度差分、TTM、同比等业务公式必须在消费端计算。")
    fields_spec = {
        "date_col": "info_date",
        "ann_date_col": "info_date",
        "biz_date_col": "quarter",
        "biz_date_is_quarter": True,
        "symbol_col": "secu_code",
        "field": "bill_accts_receivable",
    }  # noqa: RUF012
    loader = {
        "type": "ParquetPartitionLoader",
        "mode": "full_history",
        "select_columns": ["secu_code", "quarter", "info_date", "bill_accts_receivable"],
        "dropna_subset": ["info_date", "quarter", "bill_accts_receivable"],
    }  # noqa: RUF012
    dependencies = (
        MatrixDependency(
            ref=".data/raw/ricequant/cn_cs_fin/bs/ALL",
            ref_type="raw",
            fields=("secu_code", "quarter", "info_date", "bill_accts_receivable"),
        ),
    )


class RicequantCnEqStockFinBsAllBillReceivableMatrix(BaseMatrix):
    matrix_name = "ricequant_cn_eq_stock_fin_bs_all_bill_receivable"
    matrix_class = "raw_direct"
    source = "ricequant"
    author = "panyue"
    form = "OTV"
    raw_dataset = "rq_cn_cs_fin_bs_all"
    raw_cache_dir = "ricequant/cn_cs_fin/bs/ALL"
    matrix_source = "ricequant.cn_cs_fin/bs/ALL - bill_receivable"
    transform_desc = "OTV dual index PIT: ann=info_date, biz=quarter-end, value=bill_receivable"
    scope = "A 股全市场财务 bs 表 PIT 全版本"
    adjusted = "不复权"
    frequency = "1q"
    known_limitations = ("保留 RQData cn_cs_fin ALL 全版本 PIT；info_date 作为 ann_date 可见日期，quarter 字符串按季度末日期沉淀为 biz_date。", "matrix 只保存供应商 raw 字段状态；季度差分、TTM、同比等业务公式必须在消费端计算。")
    fields_spec = {
        "date_col": "info_date",
        "ann_date_col": "info_date",
        "biz_date_col": "quarter",
        "biz_date_is_quarter": True,
        "symbol_col": "secu_code",
        "field": "bill_receivable",
    }  # noqa: RUF012
    loader = {
        "type": "ParquetPartitionLoader",
        "mode": "full_history",
        "select_columns": ["secu_code", "quarter", "info_date", "bill_receivable"],
        "dropna_subset": ["info_date", "quarter", "bill_receivable"],
    }  # noqa: RUF012
    dependencies = (
        MatrixDependency(
            ref=".data/raw/ricequant/cn_cs_fin/bs/ALL",
            ref_type="raw",
            fields=("secu_code", "quarter", "info_date", "bill_receivable"),
        ),
    )


class RicequantCnEqStockFinBsAllBondPayableMatrix(BaseMatrix):
    matrix_name = "ricequant_cn_eq_stock_fin_bs_all_bond_payable"
    matrix_class = "raw_direct"
    source = "ricequant"
    author = "panyue"
    form = "OTV"
    raw_dataset = "rq_cn_cs_fin_bs_all"
    raw_cache_dir = "ricequant/cn_cs_fin/bs/ALL"
    matrix_source = "ricequant.cn_cs_fin/bs/ALL - bond_payable"
    transform_desc = "OTV dual index PIT: ann=info_date, biz=quarter-end, value=bond_payable"
    scope = "A 股全市场财务 bs 表 PIT 全版本"
    adjusted = "不复权"
    frequency = "1q"
    known_limitations = ("保留 RQData cn_cs_fin ALL 全版本 PIT；info_date 作为 ann_date 可见日期，quarter 字符串按季度末日期沉淀为 biz_date。", "matrix 只保存供应商 raw 字段状态；季度差分、TTM、同比等业务公式必须在消费端计算。")
    fields_spec = {
        "date_col": "info_date",
        "ann_date_col": "info_date",
        "biz_date_col": "quarter",
        "biz_date_is_quarter": True,
        "symbol_col": "secu_code",
        "field": "bond_payable",
    }  # noqa: RUF012
    loader = {
        "type": "ParquetPartitionLoader",
        "mode": "full_history",
        "select_columns": ["secu_code", "quarter", "info_date", "bond_payable"],
        "dropna_subset": ["info_date", "quarter", "bond_payable"],
    }  # noqa: RUF012
    dependencies = (
        MatrixDependency(
            ref=".data/raw/ricequant/cn_cs_fin/bs/ALL",
            ref_type="raw",
            fields=("secu_code", "quarter", "info_date", "bond_payable"),
        ),
    )


class RicequantCnEqStockFinBsAllBorrowingsFromCentralBanksMatrix(BaseMatrix):
    matrix_name = "ricequant_cn_eq_stock_fin_bs_all_borrowings_from_central_banks"
    matrix_class = "raw_direct"
    source = "ricequant"
    author = "panyue"
    form = "OTV"
    raw_dataset = "rq_cn_cs_fin_bs_all"
    raw_cache_dir = "ricequant/cn_cs_fin/bs/ALL"
    matrix_source = "ricequant.cn_cs_fin/bs/ALL - borrowings_from_central_banks"
    transform_desc = "OTV dual index PIT: ann=info_date, biz=quarter-end, value=borrowings_from_central_banks"
    scope = "A 股全市场财务 bs 表 PIT 全版本"
    adjusted = "不复权"
    frequency = "1q"
    known_limitations = ("保留 RQData cn_cs_fin ALL 全版本 PIT；info_date 作为 ann_date 可见日期，quarter 字符串按季度末日期沉淀为 biz_date。", "matrix 只保存供应商 raw 字段状态；季度差分、TTM、同比等业务公式必须在消费端计算。")
    fields_spec = {
        "date_col": "info_date",
        "ann_date_col": "info_date",
        "biz_date_col": "quarter",
        "biz_date_is_quarter": True,
        "symbol_col": "secu_code",
        "field": "borrowings_from_central_banks",
    }  # noqa: RUF012
    loader = {
        "type": "ParquetPartitionLoader",
        "mode": "full_history",
        "select_columns": ["secu_code", "quarter", "info_date", "borrowings_from_central_banks"],
        "dropna_subset": ["info_date", "quarter", "borrowings_from_central_banks"],
    }  # noqa: RUF012
    dependencies = (
        MatrixDependency(
            ref=".data/raw/ricequant/cn_cs_fin/bs/ALL",
            ref_type="raw",
            fields=("secu_code", "quarter", "info_date", "borrowings_from_central_banks"),
        ),
    )


class RicequantCnEqStockFinBsAllCashEquivalentMatrix(BaseMatrix):
    matrix_name = "ricequant_cn_eq_stock_fin_bs_all_cash_equivalent"
    matrix_class = "raw_direct"
    source = "ricequant"
    author = "panyue"
    form = "OTV"
    raw_dataset = "rq_cn_cs_fin_bs_all"
    raw_cache_dir = "ricequant/cn_cs_fin/bs/ALL"
    matrix_source = "ricequant.cn_cs_fin/bs/ALL - cash_equivalent"
    transform_desc = "OTV dual index PIT: ann=info_date, biz=quarter-end, value=cash_equivalent"
    scope = "A 股全市场财务 bs 表 PIT 全版本"
    adjusted = "不复权"
    frequency = "1q"
    known_limitations = ("保留 RQData cn_cs_fin ALL 全版本 PIT；info_date 作为 ann_date 可见日期，quarter 字符串按季度末日期沉淀为 biz_date。", "matrix 只保存供应商 raw 字段状态；季度差分、TTM、同比等业务公式必须在消费端计算。")
    fields_spec = {
        "date_col": "info_date",
        "ann_date_col": "info_date",
        "biz_date_col": "quarter",
        "biz_date_is_quarter": True,
        "symbol_col": "secu_code",
        "field": "cash_equivalent",
    }  # noqa: RUF012
    loader = {
        "type": "ParquetPartitionLoader",
        "mode": "full_history",
        "select_columns": ["secu_code", "quarter", "info_date", "cash_equivalent"],
        "dropna_subset": ["info_date", "quarter", "cash_equivalent"],
    }  # noqa: RUF012
    dependencies = (
        MatrixDependency(
            ref=".data/raw/ricequant/cn_cs_fin/bs/ALL",
            ref_type="raw",
            fields=("secu_code", "quarter", "info_date", "cash_equivalent"),
        ),
    )


class RicequantCnEqStockFinBsAllConstructionInProgressMatrix(BaseMatrix):
    matrix_name = "ricequant_cn_eq_stock_fin_bs_all_construction_in_progress"
    matrix_class = "raw_direct"
    source = "ricequant"
    author = "panyue"
    form = "OTV"
    raw_dataset = "rq_cn_cs_fin_bs_all"
    raw_cache_dir = "ricequant/cn_cs_fin/bs/ALL"
    matrix_source = "ricequant.cn_cs_fin/bs/ALL - construction_in_progress"
    transform_desc = "OTV dual index PIT: ann=info_date, biz=quarter-end, value=construction_in_progress"
    scope = "A 股全市场财务 bs 表 PIT 全版本"
    adjusted = "不复权"
    frequency = "1q"
    known_limitations = ("保留 RQData cn_cs_fin ALL 全版本 PIT；info_date 作为 ann_date 可见日期，quarter 字符串按季度末日期沉淀为 biz_date。", "matrix 只保存供应商 raw 字段状态；季度差分、TTM、同比等业务公式必须在消费端计算。")
    fields_spec = {
        "date_col": "info_date",
        "ann_date_col": "info_date",
        "biz_date_col": "quarter",
        "biz_date_is_quarter": True,
        "symbol_col": "secu_code",
        "field": "construction_in_progress",
    }  # noqa: RUF012
    loader = {
        "type": "ParquetPartitionLoader",
        "mode": "full_history",
        "select_columns": ["secu_code", "quarter", "info_date", "construction_in_progress"],
        "dropna_subset": ["info_date", "quarter", "construction_in_progress"],
    }  # noqa: RUF012
    dependencies = (
        MatrixDependency(
            ref=".data/raw/ricequant/cn_cs_fin/bs/ALL",
            ref_type="raw",
            fields=("secu_code", "quarter", "info_date", "construction_in_progress"),
        ),
    )


class RicequantCnEqStockFinBsAllContractLiabilitiesMatrix(BaseMatrix):
    matrix_name = "ricequant_cn_eq_stock_fin_bs_all_contract_liabilities"
    matrix_class = "raw_direct"
    source = "ricequant"
    author = "panyue"
    form = "OTV"
    raw_dataset = "rq_cn_cs_fin_bs_all"
    raw_cache_dir = "ricequant/cn_cs_fin/bs/ALL"
    matrix_source = "ricequant.cn_cs_fin/bs/ALL - contract_liabilities"
    transform_desc = "OTV dual index PIT: ann=info_date, biz=quarter-end, value=contract_liabilities"
    scope = "A 股全市场财务 bs 表 PIT 全版本"
    adjusted = "不复权"
    frequency = "1q"
    known_limitations = ("保留 RQData cn_cs_fin ALL 全版本 PIT；info_date 作为 ann_date 可见日期，quarter 字符串按季度末日期沉淀为 biz_date。", "matrix 只保存供应商 raw 字段状态；季度差分、TTM、同比等业务公式必须在消费端计算。")
    fields_spec = {
        "date_col": "info_date",
        "ann_date_col": "info_date",
        "biz_date_col": "quarter",
        "biz_date_is_quarter": True,
        "symbol_col": "secu_code",
        "field": "contract_liabilities",
    }  # noqa: RUF012
    loader = {
        "type": "ParquetPartitionLoader",
        "mode": "full_history",
        "select_columns": ["secu_code", "quarter", "info_date", "contract_liabilities"],
        "dropna_subset": ["info_date", "quarter", "contract_liabilities"],
    }  # noqa: RUF012
    dependencies = (
        MatrixDependency(
            ref=".data/raw/ricequant/cn_cs_fin/bs/ALL",
            ref_type="raw",
            fields=("secu_code", "quarter", "info_date", "contract_liabilities"),
        ),
    )


class RicequantCnEqStockFinBsAllEquityParentCompanyMatrix(BaseMatrix):
    matrix_name = "ricequant_cn_eq_stock_fin_bs_all_equity_parent_company"
    matrix_class = "raw_direct"
    source = "ricequant"
    author = "panyue"
    form = "OTV"
    raw_dataset = "rq_cn_cs_fin_bs_all"
    raw_cache_dir = "ricequant/cn_cs_fin/bs/ALL"
    matrix_source = "ricequant.cn_cs_fin/bs/ALL - equity_parent_company"
    transform_desc = "OTV dual index PIT: ann=info_date, biz=quarter-end, value=equity_parent_company"
    scope = "A 股全市场财务 bs 表 PIT 全版本"
    adjusted = "不复权"
    frequency = "1q"
    known_limitations = ("保留 RQData cn_cs_fin ALL 全版本 PIT；info_date 作为 ann_date 可见日期，quarter 字符串按季度末日期沉淀为 biz_date。", "matrix 只保存供应商 raw 字段状态；季度差分、TTM、同比等业务公式必须在消费端计算。")
    fields_spec = {
        "date_col": "info_date",
        "ann_date_col": "info_date",
        "biz_date_col": "quarter",
        "biz_date_is_quarter": True,
        "symbol_col": "secu_code",
        "field": "equity_parent_company",
    }  # noqa: RUF012
    loader = {
        "type": "ParquetPartitionLoader",
        "mode": "full_history",
        "select_columns": ["secu_code", "quarter", "info_date", "equity_parent_company"],
        "dropna_subset": ["info_date", "quarter", "equity_parent_company"],
    }  # noqa: RUF012
    dependencies = (
        MatrixDependency(
            ref=".data/raw/ricequant/cn_cs_fin/bs/ALL",
            ref_type="raw",
            fields=("secu_code", "quarter", "info_date", "equity_parent_company"),
        ),
    )


class RicequantCnEqStockFinBsAllFinancialLiabilitiesMatrix(BaseMatrix):
    matrix_name = "ricequant_cn_eq_stock_fin_bs_all_financial_liabilities"
    matrix_class = "raw_direct"
    source = "ricequant"
    author = "panyue"
    form = "OTV"
    raw_dataset = "rq_cn_cs_fin_bs_all"
    raw_cache_dir = "ricequant/cn_cs_fin/bs/ALL"
    matrix_source = "ricequant.cn_cs_fin/bs/ALL - financial_liabilities"
    transform_desc = "OTV dual index PIT: ann=info_date, biz=quarter-end, value=financial_liabilities"
    scope = "A 股全市场财务 bs 表 PIT 全版本"
    adjusted = "不复权"
    frequency = "1q"
    known_limitations = ("保留 RQData cn_cs_fin ALL 全版本 PIT；info_date 作为 ann_date 可见日期，quarter 字符串按季度末日期沉淀为 biz_date。", "matrix 只保存供应商 raw 字段状态；季度差分、TTM、同比等业务公式必须在消费端计算。")
    fields_spec = {
        "date_col": "info_date",
        "ann_date_col": "info_date",
        "biz_date_col": "quarter",
        "biz_date_is_quarter": True,
        "symbol_col": "secu_code",
        "field": "financial_liabilities",
    }  # noqa: RUF012
    loader = {
        "type": "ParquetPartitionLoader",
        "mode": "full_history",
        "select_columns": ["secu_code", "quarter", "info_date", "financial_liabilities"],
        "dropna_subset": ["info_date", "quarter", "financial_liabilities"],
    }  # noqa: RUF012
    dependencies = (
        MatrixDependency(
            ref=".data/raw/ricequant/cn_cs_fin/bs/ALL",
            ref_type="raw",
            fields=("secu_code", "quarter", "info_date", "financial_liabilities"),
        ),
    )


class RicequantCnEqStockFinBsAllInventoryMatrix(BaseMatrix):
    matrix_name = "ricequant_cn_eq_stock_fin_bs_all_inventory"
    matrix_class = "raw_direct"
    source = "ricequant"
    author = "panyue"
    form = "OTV"
    raw_dataset = "rq_cn_cs_fin_bs_all"
    raw_cache_dir = "ricequant/cn_cs_fin/bs/ALL"
    matrix_source = "ricequant.cn_cs_fin/bs/ALL - inventory"
    transform_desc = "OTV dual index PIT: ann=info_date, biz=quarter-end, value=inventory"
    scope = "A 股全市场财务 bs 表 PIT 全版本"
    adjusted = "不复权"
    frequency = "1q"
    known_limitations = ("保留 RQData cn_cs_fin ALL 全版本 PIT；info_date 作为 ann_date 可见日期，quarter 字符串按季度末日期沉淀为 biz_date。", "matrix 只保存供应商 raw 字段状态；季度差分、TTM、同比等业务公式必须在消费端计算。")
    fields_spec = {
        "date_col": "info_date",
        "ann_date_col": "info_date",
        "biz_date_col": "quarter",
        "biz_date_is_quarter": True,
        "symbol_col": "secu_code",
        "field": "inventory",
    }  # noqa: RUF012
    loader = {
        "type": "ParquetPartitionLoader",
        "mode": "full_history",
        "select_columns": ["secu_code", "quarter", "info_date", "inventory"],
        "dropna_subset": ["info_date", "quarter", "inventory"],
    }  # noqa: RUF012
    dependencies = (
        MatrixDependency(
            ref=".data/raw/ricequant/cn_cs_fin/bs/ALL",
            ref_type="raw",
            fields=("secu_code", "quarter", "info_date", "inventory"),
        ),
    )


class RicequantCnEqStockFinBsAllLiabilitiesHoldForSaleMatrix(BaseMatrix):
    matrix_name = "ricequant_cn_eq_stock_fin_bs_all_liabilities_hold_for_sale"
    matrix_class = "raw_direct"
    source = "ricequant"
    author = "panyue"
    form = "OTV"
    raw_dataset = "rq_cn_cs_fin_bs_all"
    raw_cache_dir = "ricequant/cn_cs_fin/bs/ALL"
    matrix_source = "ricequant.cn_cs_fin/bs/ALL - liabilities_hold_for_sale"
    transform_desc = "OTV dual index PIT: ann=info_date, biz=quarter-end, value=liabilities_hold_for_sale"
    scope = "A 股全市场财务 bs 表 PIT 全版本"
    adjusted = "不复权"
    frequency = "1q"
    known_limitations = ("保留 RQData cn_cs_fin ALL 全版本 PIT；info_date 作为 ann_date 可见日期，quarter 字符串按季度末日期沉淀为 biz_date。", "matrix 只保存供应商 raw 字段状态；季度差分、TTM、同比等业务公式必须在消费端计算。")
    fields_spec = {
        "date_col": "info_date",
        "ann_date_col": "info_date",
        "biz_date_col": "quarter",
        "biz_date_is_quarter": True,
        "symbol_col": "secu_code",
        "field": "liabilities_hold_for_sale",
    }  # noqa: RUF012
    loader = {
        "type": "ParquetPartitionLoader",
        "mode": "full_history",
        "select_columns": ["secu_code", "quarter", "info_date", "liabilities_hold_for_sale"],
        "dropna_subset": ["info_date", "quarter", "liabilities_hold_for_sale"],
    }  # noqa: RUF012
    dependencies = (
        MatrixDependency(
            ref=".data/raw/ricequant/cn_cs_fin/bs/ALL",
            ref_type="raw",
            fields=("secu_code", "quarter", "info_date", "liabilities_hold_for_sale"),
        ),
    )


class RicequantCnEqStockFinBsAllLongTermLoansMatrix(BaseMatrix):
    matrix_name = "ricequant_cn_eq_stock_fin_bs_all_long_term_loans"
    matrix_class = "raw_direct"
    source = "ricequant"
    author = "panyue"
    form = "OTV"
    raw_dataset = "rq_cn_cs_fin_bs_all"
    raw_cache_dir = "ricequant/cn_cs_fin/bs/ALL"
    matrix_source = "ricequant.cn_cs_fin/bs/ALL - long_term_loans"
    transform_desc = "OTV dual index PIT: ann=info_date, biz=quarter-end, value=long_term_loans"
    scope = "A 股全市场财务 bs 表 PIT 全版本"
    adjusted = "不复权"
    frequency = "1q"
    known_limitations = ("保留 RQData cn_cs_fin ALL 全版本 PIT；info_date 作为 ann_date 可见日期，quarter 字符串按季度末日期沉淀为 biz_date。", "matrix 只保存供应商 raw 字段状态；季度差分、TTM、同比等业务公式必须在消费端计算。")
    fields_spec = {
        "date_col": "info_date",
        "ann_date_col": "info_date",
        "biz_date_col": "quarter",
        "biz_date_is_quarter": True,
        "symbol_col": "secu_code",
        "field": "long_term_loans",
    }  # noqa: RUF012
    loader = {
        "type": "ParquetPartitionLoader",
        "mode": "full_history",
        "select_columns": ["secu_code", "quarter", "info_date", "long_term_loans"],
        "dropna_subset": ["info_date", "quarter", "long_term_loans"],
    }  # noqa: RUF012
    dependencies = (
        MatrixDependency(
            ref=".data/raw/ricequant/cn_cs_fin/bs/ALL",
            ref_type="raw",
            fields=("secu_code", "quarter", "info_date", "long_term_loans"),
        ),
    )


class RicequantCnEqStockFinBsAllLongTermPayableMatrix(BaseMatrix):
    matrix_name = "ricequant_cn_eq_stock_fin_bs_all_long_term_payable"
    matrix_class = "raw_direct"
    source = "ricequant"
    author = "panyue"
    form = "OTV"
    raw_dataset = "rq_cn_cs_fin_bs_all"
    raw_cache_dir = "ricequant/cn_cs_fin/bs/ALL"
    matrix_source = "ricequant.cn_cs_fin/bs/ALL - long_term_payable"
    transform_desc = "OTV dual index PIT: ann=info_date, biz=quarter-end, value=long_term_payable"
    scope = "A 股全市场财务 bs 表 PIT 全版本"
    adjusted = "不复权"
    frequency = "1q"
    known_limitations = ("保留 RQData cn_cs_fin ALL 全版本 PIT；info_date 作为 ann_date 可见日期，quarter 字符串按季度末日期沉淀为 biz_date。", "matrix 只保存供应商 raw 字段状态；季度差分、TTM、同比等业务公式必须在消费端计算。")
    fields_spec = {
        "date_col": "info_date",
        "ann_date_col": "info_date",
        "biz_date_col": "quarter",
        "biz_date_is_quarter": True,
        "symbol_col": "secu_code",
        "field": "long_term_payable",
    }  # noqa: RUF012
    loader = {
        "type": "ParquetPartitionLoader",
        "mode": "full_history",
        "select_columns": ["secu_code", "quarter", "info_date", "long_term_payable"],
        "dropna_subset": ["info_date", "quarter", "long_term_payable"],
    }  # noqa: RUF012
    dependencies = (
        MatrixDependency(
            ref=".data/raw/ricequant/cn_cs_fin/bs/ALL",
            ref_type="raw",
            fields=("secu_code", "quarter", "info_date", "long_term_payable"),
        ),
    )


class RicequantCnEqStockFinBsAllMinorityInterestMatrix(BaseMatrix):
    matrix_name = "ricequant_cn_eq_stock_fin_bs_all_minority_interest"
    matrix_class = "raw_direct"
    source = "ricequant"
    author = "panyue"
    form = "OTV"
    raw_dataset = "rq_cn_cs_fin_bs_all"
    raw_cache_dir = "ricequant/cn_cs_fin/bs/ALL"
    matrix_source = "ricequant.cn_cs_fin/bs/ALL - minority_interest"
    transform_desc = "OTV dual index PIT: ann=info_date, biz=quarter-end, value=minority_interest"
    scope = "A 股全市场财务 bs 表 PIT 全版本"
    adjusted = "不复权"
    frequency = "1q"
    known_limitations = ("保留 RQData cn_cs_fin ALL 全版本 PIT；info_date 作为 ann_date 可见日期，quarter 字符串按季度末日期沉淀为 biz_date。", "matrix 只保存供应商 raw 字段状态；季度差分、TTM、同比等业务公式必须在消费端计算。")
    fields_spec = {
        "date_col": "info_date",
        "ann_date_col": "info_date",
        "biz_date_col": "quarter",
        "biz_date_is_quarter": True,
        "symbol_col": "secu_code",
        "field": "minority_interest",
    }  # noqa: RUF012
    loader = {
        "type": "ParquetPartitionLoader",
        "mode": "full_history",
        "select_columns": ["secu_code", "quarter", "info_date", "minority_interest"],
        "dropna_subset": ["info_date", "quarter", "minority_interest"],
    }  # noqa: RUF012
    dependencies = (
        MatrixDependency(
            ref=".data/raw/ricequant/cn_cs_fin/bs/ALL",
            ref_type="raw",
            fields=("secu_code", "quarter", "info_date", "minority_interest"),
        ),
    )


class RicequantCnEqStockFinBsAllNetAcctsReceivableMatrix(BaseMatrix):
    matrix_name = "ricequant_cn_eq_stock_fin_bs_all_net_accts_receivable"
    matrix_class = "raw_direct"
    source = "ricequant"
    author = "panyue"
    form = "OTV"
    raw_dataset = "rq_cn_cs_fin_bs_all"
    raw_cache_dir = "ricequant/cn_cs_fin/bs/ALL"
    matrix_source = "ricequant.cn_cs_fin/bs/ALL - net_accts_receivable"
    transform_desc = "OTV dual index PIT: ann=info_date, biz=quarter-end, value=net_accts_receivable"
    scope = "A 股全市场财务 bs 表 PIT 全版本"
    adjusted = "不复权"
    frequency = "1q"
    known_limitations = ("保留 RQData cn_cs_fin ALL 全版本 PIT；info_date 作为 ann_date 可见日期，quarter 字符串按季度末日期沉淀为 biz_date。", "matrix 只保存供应商 raw 字段状态；季度差分、TTM、同比等业务公式必须在消费端计算。")
    fields_spec = {
        "date_col": "info_date",
        "ann_date_col": "info_date",
        "biz_date_col": "quarter",
        "biz_date_is_quarter": True,
        "symbol_col": "secu_code",
        "field": "net_accts_receivable",
    }  # noqa: RUF012
    loader = {
        "type": "ParquetPartitionLoader",
        "mode": "full_history",
        "select_columns": ["secu_code", "quarter", "info_date", "net_accts_receivable"],
        "dropna_subset": ["info_date", "quarter", "net_accts_receivable"],
    }  # noqa: RUF012
    dependencies = (
        MatrixDependency(
            ref=".data/raw/ricequant/cn_cs_fin/bs/ALL",
            ref_type="raw",
            fields=("secu_code", "quarter", "info_date", "net_accts_receivable"),
        ),
    )


class RicequantCnEqStockFinBsAllNetFixedAssetsMatrix(BaseMatrix):
    matrix_name = "ricequant_cn_eq_stock_fin_bs_all_net_fixed_assets"
    matrix_class = "raw_direct"
    source = "ricequant"
    author = "panyue"
    form = "OTV"
    raw_dataset = "rq_cn_cs_fin_bs_all"
    raw_cache_dir = "ricequant/cn_cs_fin/bs/ALL"
    matrix_source = "ricequant.cn_cs_fin/bs/ALL - net_fixed_assets"
    transform_desc = "OTV dual index PIT: ann=info_date, biz=quarter-end, value=net_fixed_assets"
    scope = "A 股全市场财务 bs 表 PIT 全版本"
    adjusted = "不复权"
    frequency = "1q"
    known_limitations = ("保留 RQData cn_cs_fin ALL 全版本 PIT；info_date 作为 ann_date 可见日期，quarter 字符串按季度末日期沉淀为 biz_date。", "matrix 只保存供应商 raw 字段状态；季度差分、TTM、同比等业务公式必须在消费端计算。")
    fields_spec = {
        "date_col": "info_date",
        "ann_date_col": "info_date",
        "biz_date_col": "quarter",
        "biz_date_is_quarter": True,
        "symbol_col": "secu_code",
        "field": "net_fixed_assets",
    }  # noqa: RUF012
    loader = {
        "type": "ParquetPartitionLoader",
        "mode": "full_history",
        "select_columns": ["secu_code", "quarter", "info_date", "net_fixed_assets"],
        "dropna_subset": ["info_date", "quarter", "net_fixed_assets"],
    }  # noqa: RUF012
    dependencies = (
        MatrixDependency(
            ref=".data/raw/ricequant/cn_cs_fin/bs/ALL",
            ref_type="raw",
            fields=("secu_code", "quarter", "info_date", "net_fixed_assets"),
        ),
    )


class RicequantCnEqStockFinBsAllNonCurrentLiabilityDueOneYearMatrix(BaseMatrix):
    matrix_name = "ricequant_cn_eq_stock_fin_bs_all_non_current_liability_due_one_year"
    matrix_class = "raw_direct"
    source = "ricequant"
    author = "panyue"
    form = "OTV"
    raw_dataset = "rq_cn_cs_fin_bs_all"
    raw_cache_dir = "ricequant/cn_cs_fin/bs/ALL"
    matrix_source = "ricequant.cn_cs_fin/bs/ALL - non_current_liability_due_one_year"
    transform_desc = "OTV dual index PIT: ann=info_date, biz=quarter-end, value=non_current_liability_due_one_year"
    scope = "A 股全市场财务 bs 表 PIT 全版本"
    adjusted = "不复权"
    frequency = "1q"
    known_limitations = ("保留 RQData cn_cs_fin ALL 全版本 PIT；info_date 作为 ann_date 可见日期，quarter 字符串按季度末日期沉淀为 biz_date。", "matrix 只保存供应商 raw 字段状态；季度差分、TTM、同比等业务公式必须在消费端计算。")
    fields_spec = {
        "date_col": "info_date",
        "ann_date_col": "info_date",
        "biz_date_col": "quarter",
        "biz_date_is_quarter": True,
        "symbol_col": "secu_code",
        "field": "non_current_liability_due_one_year",
    }  # noqa: RUF012
    loader = {
        "type": "ParquetPartitionLoader",
        "mode": "full_history",
        "select_columns": ["secu_code", "quarter", "info_date", "non_current_liability_due_one_year"],
        "dropna_subset": ["info_date", "quarter", "non_current_liability_due_one_year"],
    }  # noqa: RUF012
    dependencies = (
        MatrixDependency(
            ref=".data/raw/ricequant/cn_cs_fin/bs/ALL",
            ref_type="raw",
            fields=("secu_code", "quarter", "info_date", "non_current_liability_due_one_year"),
        ),
    )


class RicequantCnEqStockFinBsAllNotesPayableMatrix(BaseMatrix):
    matrix_name = "ricequant_cn_eq_stock_fin_bs_all_notes_payable"
    matrix_class = "raw_direct"
    source = "ricequant"
    author = "panyue"
    form = "OTV"
    raw_dataset = "rq_cn_cs_fin_bs_all"
    raw_cache_dir = "ricequant/cn_cs_fin/bs/ALL"
    matrix_source = "ricequant.cn_cs_fin/bs/ALL - notes_payable"
    transform_desc = "OTV dual index PIT: ann=info_date, biz=quarter-end, value=notes_payable"
    scope = "A 股全市场财务 bs 表 PIT 全版本"
    adjusted = "不复权"
    frequency = "1q"
    known_limitations = ("保留 RQData cn_cs_fin ALL 全版本 PIT；info_date 作为 ann_date 可见日期，quarter 字符串按季度末日期沉淀为 biz_date。", "matrix 只保存供应商 raw 字段状态；季度差分、TTM、同比等业务公式必须在消费端计算。")
    fields_spec = {
        "date_col": "info_date",
        "ann_date_col": "info_date",
        "biz_date_col": "quarter",
        "biz_date_is_quarter": True,
        "symbol_col": "secu_code",
        "field": "notes_payable",
    }  # noqa: RUF012
    loader = {
        "type": "ParquetPartitionLoader",
        "mode": "full_history",
        "select_columns": ["secu_code", "quarter", "info_date", "notes_payable"],
        "dropna_subset": ["info_date", "quarter", "notes_payable"],
    }  # noqa: RUF012
    dependencies = (
        MatrixDependency(
            ref=".data/raw/ricequant/cn_cs_fin/bs/ALL",
            ref_type="raw",
            fields=("secu_code", "quarter", "info_date", "notes_payable"),
        ),
    )


class RicequantCnEqStockFinBsAllPrepaymentMatrix(BaseMatrix):
    matrix_name = "ricequant_cn_eq_stock_fin_bs_all_prepayment"
    matrix_class = "raw_direct"
    source = "ricequant"
    author = "panyue"
    form = "OTV"
    raw_dataset = "rq_cn_cs_fin_bs_all"
    raw_cache_dir = "ricequant/cn_cs_fin/bs/ALL"
    matrix_source = "ricequant.cn_cs_fin/bs/ALL - prepayment"
    transform_desc = "OTV dual index PIT: ann=info_date, biz=quarter-end, value=prepayment"
    scope = "A 股全市场财务 bs 表 PIT 全版本"
    adjusted = "不复权"
    frequency = "1q"
    known_limitations = ("保留 RQData cn_cs_fin ALL 全版本 PIT；info_date 作为 ann_date 可见日期，quarter 字符串按季度末日期沉淀为 biz_date。", "matrix 只保存供应商 raw 字段状态；季度差分、TTM、同比等业务公式必须在消费端计算。")
    fields_spec = {
        "date_col": "info_date",
        "ann_date_col": "info_date",
        "biz_date_col": "quarter",
        "biz_date_is_quarter": True,
        "symbol_col": "secu_code",
        "field": "prepayment",
    }  # noqa: RUF012
    loader = {
        "type": "ParquetPartitionLoader",
        "mode": "full_history",
        "select_columns": ["secu_code", "quarter", "info_date", "prepayment"],
        "dropna_subset": ["info_date", "quarter", "prepayment"],
    }  # noqa: RUF012
    dependencies = (
        MatrixDependency(
            ref=".data/raw/ricequant/cn_cs_fin/bs/ALL",
            ref_type="raw",
            fields=("secu_code", "quarter", "info_date", "prepayment"),
        ),
    )


class RicequantCnEqStockFinBsAllShortTermDebtMatrix(BaseMatrix):
    matrix_name = "ricequant_cn_eq_stock_fin_bs_all_short_term_debt"
    matrix_class = "raw_direct"
    source = "ricequant"
    author = "panyue"
    form = "OTV"
    raw_dataset = "rq_cn_cs_fin_bs_all"
    raw_cache_dir = "ricequant/cn_cs_fin/bs/ALL"
    matrix_source = "ricequant.cn_cs_fin/bs/ALL - short_term_debt"
    transform_desc = "OTV dual index PIT: ann=info_date, biz=quarter-end, value=short_term_debt"
    scope = "A 股全市场财务 bs 表 PIT 全版本"
    adjusted = "不复权"
    frequency = "1q"
    known_limitations = ("保留 RQData cn_cs_fin ALL 全版本 PIT；info_date 作为 ann_date 可见日期，quarter 字符串按季度末日期沉淀为 biz_date。", "matrix 只保存供应商 raw 字段状态；季度差分、TTM、同比等业务公式必须在消费端计算。")
    fields_spec = {
        "date_col": "info_date",
        "ann_date_col": "info_date",
        "biz_date_col": "quarter",
        "biz_date_is_quarter": True,
        "symbol_col": "secu_code",
        "field": "short_term_debt",
    }  # noqa: RUF012
    loader = {
        "type": "ParquetPartitionLoader",
        "mode": "full_history",
        "select_columns": ["secu_code", "quarter", "info_date", "short_term_debt"],
        "dropna_subset": ["info_date", "quarter", "short_term_debt"],
    }  # noqa: RUF012
    dependencies = (
        MatrixDependency(
            ref=".data/raw/ricequant/cn_cs_fin/bs/ALL",
            ref_type="raw",
            fields=("secu_code", "quarter", "info_date", "short_term_debt"),
        ),
    )


class RicequantCnEqStockFinBsAllShortTermLoansMatrix(BaseMatrix):
    matrix_name = "ricequant_cn_eq_stock_fin_bs_all_short_term_loans"
    matrix_class = "raw_direct"
    source = "ricequant"
    author = "panyue"
    form = "OTV"
    raw_dataset = "rq_cn_cs_fin_bs_all"
    raw_cache_dir = "ricequant/cn_cs_fin/bs/ALL"
    matrix_source = "ricequant.cn_cs_fin/bs/ALL - short_term_loans"
    transform_desc = "OTV dual index PIT: ann=info_date, biz=quarter-end, value=short_term_loans"
    scope = "A 股全市场财务 bs 表 PIT 全版本"
    adjusted = "不复权"
    frequency = "1q"
    known_limitations = ("保留 RQData cn_cs_fin ALL 全版本 PIT；info_date 作为 ann_date 可见日期，quarter 字符串按季度末日期沉淀为 biz_date。", "matrix 只保存供应商 raw 字段状态；季度差分、TTM、同比等业务公式必须在消费端计算。")
    fields_spec = {
        "date_col": "info_date",
        "ann_date_col": "info_date",
        "biz_date_col": "quarter",
        "biz_date_is_quarter": True,
        "symbol_col": "secu_code",
        "field": "short_term_loans",
    }  # noqa: RUF012
    loader = {
        "type": "ParquetPartitionLoader",
        "mode": "full_history",
        "select_columns": ["secu_code", "quarter", "info_date", "short_term_loans"],
        "dropna_subset": ["info_date", "quarter", "short_term_loans"],
    }  # noqa: RUF012
    dependencies = (
        MatrixDependency(
            ref=".data/raw/ricequant/cn_cs_fin/bs/ALL",
            ref_type="raw",
            fields=("secu_code", "quarter", "info_date", "short_term_loans"),
        ),
    )


class RicequantCnEqStockFinBsAllTotalAssetsMatrix(BaseMatrix):
    matrix_name = "ricequant_cn_eq_stock_fin_bs_all_total_assets"
    matrix_class = "raw_direct"
    source = "ricequant"
    author = "panyue"
    form = "OTV"
    raw_dataset = "rq_cn_cs_fin_bs_all"
    raw_cache_dir = "ricequant/cn_cs_fin/bs/ALL"
    matrix_source = "ricequant.cn_cs_fin/bs/ALL - total_assets"
    transform_desc = "OTV dual index PIT: ann=info_date, biz=quarter-end, value=total_assets"
    scope = "A 股全市场财务 bs 表 PIT 全版本"
    adjusted = "不复权"
    frequency = "1q"
    known_limitations = ("保留 RQData cn_cs_fin ALL 全版本 PIT；info_date 作为 ann_date 可见日期，quarter 字符串按季度末日期沉淀为 biz_date。", "matrix 只保存供应商 raw 字段状态；季度差分、TTM、同比等业务公式必须在消费端计算。")
    fields_spec = {
        "date_col": "info_date",
        "ann_date_col": "info_date",
        "biz_date_col": "quarter",
        "biz_date_is_quarter": True,
        "symbol_col": "secu_code",
        "field": "total_assets",
    }  # noqa: RUF012
    loader = {
        "type": "ParquetPartitionLoader",
        "mode": "full_history",
        "select_columns": ["secu_code", "quarter", "info_date", "total_assets"],
        "dropna_subset": ["info_date", "quarter", "total_assets"],
    }  # noqa: RUF012
    dependencies = (
        MatrixDependency(
            ref=".data/raw/ricequant/cn_cs_fin/bs/ALL",
            ref_type="raw",
            fields=("secu_code", "quarter", "info_date", "total_assets"),
        ),
    )


class RicequantCnEqStockFinBsAllTotalEquityMatrix(BaseMatrix):
    matrix_name = "ricequant_cn_eq_stock_fin_bs_all_total_equity"
    matrix_class = "raw_direct"
    source = "ricequant"
    author = "panyue"
    form = "OTV"
    raw_dataset = "rq_cn_cs_fin_bs_all"
    raw_cache_dir = "ricequant/cn_cs_fin/bs/ALL"
    matrix_source = "ricequant.cn_cs_fin/bs/ALL - total_equity"
    transform_desc = "OTV dual index PIT: ann=info_date, biz=quarter-end, value=total_equity"
    scope = "A 股全市场财务 bs 表 PIT 全版本"
    adjusted = "不复权"
    frequency = "1q"
    known_limitations = ("保留 RQData cn_cs_fin ALL 全版本 PIT；info_date 作为 ann_date 可见日期，quarter 字符串按季度末日期沉淀为 biz_date。", "matrix 只保存供应商 raw 字段状态；季度差分、TTM、同比等业务公式必须在消费端计算。")
    fields_spec = {
        "date_col": "info_date",
        "ann_date_col": "info_date",
        "biz_date_col": "quarter",
        "biz_date_is_quarter": True,
        "symbol_col": "secu_code",
        "field": "total_equity",
    }  # noqa: RUF012
    loader = {
        "type": "ParquetPartitionLoader",
        "mode": "full_history",
        "select_columns": ["secu_code", "quarter", "info_date", "total_equity"],
        "dropna_subset": ["info_date", "quarter", "total_equity"],
    }  # noqa: RUF012
    dependencies = (
        MatrixDependency(
            ref=".data/raw/ricequant/cn_cs_fin/bs/ALL",
            ref_type="raw",
            fields=("secu_code", "quarter", "info_date", "total_equity"),
        ),
    )


class RicequantCnEqStockFinBsAllTotalLiabilitiesMatrix(BaseMatrix):
    matrix_name = "ricequant_cn_eq_stock_fin_bs_all_total_liabilities"
    matrix_class = "raw_direct"
    source = "ricequant"
    author = "panyue"
    form = "OTV"
    raw_dataset = "rq_cn_cs_fin_bs_all"
    raw_cache_dir = "ricequant/cn_cs_fin/bs/ALL"
    matrix_source = "ricequant.cn_cs_fin/bs/ALL - total_liabilities"
    transform_desc = "OTV dual index PIT: ann=info_date, biz=quarter-end, value=total_liabilities"
    scope = "A 股全市场财务 bs 表 PIT 全版本"
    adjusted = "不复权"
    frequency = "1q"
    known_limitations = ("保留 RQData cn_cs_fin ALL 全版本 PIT；info_date 作为 ann_date 可见日期，quarter 字符串按季度末日期沉淀为 biz_date。", "matrix 只保存供应商 raw 字段状态；季度差分、TTM、同比等业务公式必须在消费端计算。")
    fields_spec = {
        "date_col": "info_date",
        "ann_date_col": "info_date",
        "biz_date_col": "quarter",
        "biz_date_is_quarter": True,
        "symbol_col": "secu_code",
        "field": "total_liabilities",
    }  # noqa: RUF012
    loader = {
        "type": "ParquetPartitionLoader",
        "mode": "full_history",
        "select_columns": ["secu_code", "quarter", "info_date", "total_liabilities"],
        "dropna_subset": ["info_date", "quarter", "total_liabilities"],
    }  # noqa: RUF012
    dependencies = (
        MatrixDependency(
            ref=".data/raw/ricequant/cn_cs_fin/bs/ALL",
            ref_type="raw",
            fields=("secu_code", "quarter", "info_date", "total_liabilities"),
        ),
    )


class RicequantCnEqStockFinBsPitSewithoutmiMatrix(BaseMatrix):
    matrix_name = "ricequant_cn_eq_stock_fin_bs_pit_sewithoutmi"
    matrix_class = "raw_direct"
    source = "ricequant"
    author = "panyue"
    form = "OTV"
    raw_dataset = "rq_cn_cs_fin_bs_all"
    raw_cache_dir = "ricequant/cn_cs_fin/bs/ALL"
    matrix_source = "ricequant.cn_cs_fin/bs/ALL - equity_parent_company (legacy 名 sewithoutmi)"
    transform_desc = "OTV dual index PIT: ann=info_date, biz=quarter-end, value=equity_parent_company"
    scope = "A 股全市场财务 bs 表 PIT 全版本"
    adjusted = "不复权"
    frequency = "1q"
    known_limitations = ("legacy 命名 matrix; 字段语义 = JYDB SEWithoutMI = 归属于母公司所有者权益 (equity_parent_company 机械直转)。",)
    fields_spec = {
        "date_col": "info_date",
        "ann_date_col": "info_date",
        "biz_date_col": "quarter",
        "biz_date_is_quarter": True,
        "symbol_col": "secu_code",
        "field": "equity_parent_company",
    }  # noqa: RUF012
    loader = {
        "type": "ParquetPartitionLoader",
        "mode": "full_history",
        "select_columns": ["secu_code", "quarter", "info_date", "equity_parent_company"],
        "dropna_subset": ["info_date", "quarter", "equity_parent_company"],
    }  # noqa: RUF012
    dependencies = (
        MatrixDependency(
            ref=".data/raw/ricequant/cn_cs_fin/bs/ALL",
            ref_type="raw",
            fields=("secu_code", "quarter", "info_date", "equity_parent_company"),
        ),
    )
