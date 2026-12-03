"""ricequant cn_cs_fin_cf_ALL dataset — 声明式契约直译迁移 (2026-07-03 全量 class 化)。

由 declarative_specs 代码生成器直译落地: 每类的 form/fields_spec/loader/raw 装载与
原 matrix_contract build 节逐字段一致 (raw_direct 声明式, 不覆盖 build(), runner 与
旧契约路径走同一 load_raw_frame + convert 管线 — 行为等价由管线同一性保证, 并经
抽样逐字节 parity 加固)。契约: ricequant_financial_pit_raw_direct_fields。
"""

from __future__ import annotations

from quant_core.matrix import BaseMatrix, MatrixDependency


class RicequantCnEqStockFinCfAllCashFlowFromOperatingActivitiesMatrix(BaseMatrix):
    matrix_name = "ricequant_cn_eq_stock_fin_cf_all_cash_flow_from_operating_activities"
    source = "ricequant"
    author = "panyue"
    form = "OTV"
    raw_dataset = "rq_cn_cs_fin_cf_all"
    raw_cache_dir = "ricequant/cn_cs_fin/cf/ALL"
    matrix_source = "ricequant.cn_cs_fin/cf/ALL - cash_flow_from_operating_activities"
    transform_desc = "OTV dual index PIT: ann=info_date, biz=quarter-end, value=cash_flow_from_operating_activities"
    scope = "A 股全市场财务 cf 表 PIT 全版本"
    adjusted = "不复权"
    frequency = "1q"
    known_limitations = ("保留 RQData cn_cs_fin ALL 全版本 PIT；info_date 作为 ann_date 可见日期，quarter 字符串按季度末日期沉淀为 biz_date。", "matrix 只保存供应商 raw 字段状态；季度差分、TTM、同比等业务公式必须在消费端计算。")
    fields_spec = {
        "date_col": "info_date",
        "ann_date_col": "info_date",
        "biz_date_col": "quarter",
        "biz_date_is_quarter": True,
        "symbol_col": "secu_code",
        "field": "cash_flow_from_operating_activities",
    }  # noqa: RUF012
    loader = {
        "type": "ParquetPartitionLoader",
        "mode": "full_history",
        "select_columns": ["secu_code", "quarter", "info_date", "cash_flow_from_operating_activities"],
        "dropna_subset": ["info_date", "quarter", "cash_flow_from_operating_activities"],
    }  # noqa: RUF012
    dependencies = (
        MatrixDependency(
            ref=".data/raw/ricequant/cn_cs_fin/cf/ALL",
            ref_type="raw",
            fields=("secu_code", "quarter", "info_date", "cash_flow_from_operating_activities"),
        ),
    )


class RicequantCnEqStockFinCfAllDeferredExpenseAmortizationMatrix(BaseMatrix):
    matrix_name = "ricequant_cn_eq_stock_fin_cf_all_deferred_expense_amortization"
    source = "ricequant"
    author = "panyue"
    form = "OTV"
    raw_dataset = "rq_cn_cs_fin_cf_all"
    raw_cache_dir = "ricequant/cn_cs_fin/cf/ALL"
    matrix_source = "ricequant.cn_cs_fin/cf/ALL - deferred_expense_amortization"
    transform_desc = "OTV dual index PIT: ann=info_date, biz=quarter-end, value=deferred_expense_amortization"
    scope = "A 股全市场财务 cf 表 PIT 全版本"
    adjusted = "不复权"
    frequency = "1q"
    known_limitations = ("保留 RQData cn_cs_fin ALL 全版本 PIT；info_date 作为 ann_date 可见日期，quarter 字符串按季度末日期沉淀为 biz_date。", "matrix 只保存供应商 raw 字段状态；季度差分、TTM、同比等业务公式必须在消费端计算。")
    fields_spec = {
        "date_col": "info_date",
        "ann_date_col": "info_date",
        "biz_date_col": "quarter",
        "biz_date_is_quarter": True,
        "symbol_col": "secu_code",
        "field": "deferred_expense_amortization",
    }  # noqa: RUF012
    loader = {
        "type": "ParquetPartitionLoader",
        "mode": "full_history",
        "select_columns": ["secu_code", "quarter", "info_date", "deferred_expense_amortization"],
        "dropna_subset": ["info_date", "quarter", "deferred_expense_amortization"],
    }  # noqa: RUF012
    dependencies = (
        MatrixDependency(
            ref=".data/raw/ricequant/cn_cs_fin/cf/ALL",
            ref_type="raw",
            fields=("secu_code", "quarter", "info_date", "deferred_expense_amortization"),
        ),
    )


class RicequantCnEqStockFinCfAllFixedAssetDepreciationMatrix(BaseMatrix):
    matrix_name = "ricequant_cn_eq_stock_fin_cf_all_fixed_asset_depreciation"
    source = "ricequant"
    author = "panyue"
    form = "OTV"
    raw_dataset = "rq_cn_cs_fin_cf_all"
    raw_cache_dir = "ricequant/cn_cs_fin/cf/ALL"
    matrix_source = "ricequant.cn_cs_fin/cf/ALL - fixed_asset_depreciation"
    transform_desc = "OTV dual index PIT: ann=info_date, biz=quarter-end, value=fixed_asset_depreciation"
    scope = "A 股全市场财务 cf 表 PIT 全版本"
    adjusted = "不复权"
    frequency = "1q"
    known_limitations = ("保留 RQData cn_cs_fin ALL 全版本 PIT；info_date 作为 ann_date 可见日期，quarter 字符串按季度末日期沉淀为 biz_date。", "matrix 只保存供应商 raw 字段状态；季度差分、TTM、同比等业务公式必须在消费端计算。")
    fields_spec = {
        "date_col": "info_date",
        "ann_date_col": "info_date",
        "biz_date_col": "quarter",
        "biz_date_is_quarter": True,
        "symbol_col": "secu_code",
        "field": "fixed_asset_depreciation",
    }  # noqa: RUF012
    loader = {
        "type": "ParquetPartitionLoader",
        "mode": "full_history",
        "select_columns": ["secu_code", "quarter", "info_date", "fixed_asset_depreciation"],
        "dropna_subset": ["info_date", "quarter", "fixed_asset_depreciation"],
    }  # noqa: RUF012
    dependencies = (
        MatrixDependency(
            ref=".data/raw/ricequant/cn_cs_fin/cf/ALL",
            ref_type="raw",
            fields=("secu_code", "quarter", "info_date", "fixed_asset_depreciation"),
        ),
    )


class RicequantCnEqStockFinCfAllIntangibleAssetAmortizationMatrix(BaseMatrix):
    matrix_name = "ricequant_cn_eq_stock_fin_cf_all_intangible_asset_amortization"
    source = "ricequant"
    author = "panyue"
    form = "OTV"
    raw_dataset = "rq_cn_cs_fin_cf_all"
    raw_cache_dir = "ricequant/cn_cs_fin/cf/ALL"
    matrix_source = "ricequant.cn_cs_fin/cf/ALL - intangible_asset_amortization"
    transform_desc = "OTV dual index PIT: ann=info_date, biz=quarter-end, value=intangible_asset_amortization"
    scope = "A 股全市场财务 cf 表 PIT 全版本"
    adjusted = "不复权"
    frequency = "1q"
    known_limitations = ("保留 RQData cn_cs_fin ALL 全版本 PIT；info_date 作为 ann_date 可见日期，quarter 字符串按季度末日期沉淀为 biz_date。", "matrix 只保存供应商 raw 字段状态；季度差分、TTM、同比等业务公式必须在消费端计算。")
    fields_spec = {
        "date_col": "info_date",
        "ann_date_col": "info_date",
        "biz_date_col": "quarter",
        "biz_date_is_quarter": True,
        "symbol_col": "secu_code",
        "field": "intangible_asset_amortization",
    }  # noqa: RUF012
    loader = {
        "type": "ParquetPartitionLoader",
        "mode": "full_history",
        "select_columns": ["secu_code", "quarter", "info_date", "intangible_asset_amortization"],
        "dropna_subset": ["info_date", "quarter", "intangible_asset_amortization"],
    }  # noqa: RUF012
    dependencies = (
        MatrixDependency(
            ref=".data/raw/ricequant/cn_cs_fin/cf/ALL",
            ref_type="raw",
            fields=("secu_code", "quarter", "info_date", "intangible_asset_amortization"),
        ),
    )


class RicequantCnEqStockFinCfAllCashPaidForAssetMatrix(BaseMatrix):
    matrix_name = "ricequant_cn_eq_stock_fin_cf_all_cash_paid_for_asset"
    source = "ricequant"
    author = "panyue"
    form = "OTV"
    raw_dataset = "rq_cn_cs_fin_cf_all"
    raw_cache_dir = "ricequant/cn_cs_fin/cf/ALL"
    matrix_source = "ricequant.cn_cs_fin/cf/ALL - cash_paid_for_asset"
    transform_desc = "OTV dual index PIT: ann=info_date, biz=quarter-end, value=cash_paid_for_asset"
    scope = "A 股全市场财务 cf 表 PIT 全版本"
    adjusted = "不复权"
    frequency = "1q"
    known_limitations = ("保留 RQData cn_cs_fin ALL 全版本 PIT；info_date 作为 ann_date 可见日期，quarter 字符串按季度末日期沉淀为 biz_date。", "matrix 只保存供应商 raw 字段状态；季度差分、TTM、同比等业务公式必须在消费端计算。")
    fields_spec = {
        "date_col": "info_date",
        "ann_date_col": "info_date",
        "biz_date_col": "quarter",
        "biz_date_is_quarter": True,
        "symbol_col": "secu_code",
        "field": "cash_paid_for_asset",
    }  # noqa: RUF012
    loader = {
        "type": "ParquetPartitionLoader",
        "mode": "full_history",
        "select_columns": ["secu_code", "quarter", "info_date", "cash_paid_for_asset"],
        "dropna_subset": ["info_date", "quarter", "cash_paid_for_asset"],
    }  # noqa: RUF012
    dependencies = (
        MatrixDependency(
            ref=".data/raw/ricequant/cn_cs_fin/cf/ALL",
            ref_type="raw",
            fields=("secu_code", "quarter", "info_date", "cash_paid_for_asset"),
        ),
    )
