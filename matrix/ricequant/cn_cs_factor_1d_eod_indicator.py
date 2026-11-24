"""ricequant cn_cs_factor_1d_eod_indicator dataset — 声明式契约直译迁移 (2026-07-03 全量 class 化)。

由 declarative_specs 代码生成器直译落地: 每类的 form/fields_spec/loader/raw 装载与
原 matrix_contract build 节逐字段一致 (raw_direct 声明式, 不覆盖 build(), runner 与
旧契约路径走同一 load_raw_frame + convert 管线 — 行为等价由管线同一性保证, 并经
抽样逐字节 parity 加固)。契约: ricequant_valuation_1d_direct_fields。
"""

from __future__ import annotations

from quant_core.matrix import BaseMatrix, MatrixDependency


class RicequantCnEqStockValuation1dDividendYieldTtmMatrix(BaseMatrix):
    matrix_name = "ricequant_cn_eq_stock_valuation_1d_dividend_yield_ttm"
    source = "ricequant"
    author = "panyue"
    form = "OTV"
    raw_dataset = "rq_cn_cs_factor_1d_eod_indicator"
    raw_cache_dir = "ricequant/cn_cs_factor_1d/eod_indicator"
    matrix_source = "ricequant.cn_cs_factor_1d/eod_indicator - dividend_yield_ttm"
    transform_desc = "OTV direct valuation factor pivot (ann==biz=date)"
    scope = "A 股全市场"
    adjusted = "不复权"
    frequency = "1d"
    known_limitations = ("2000-2004 仅 market_cap 有历史值；其他估值字段从 2005 起按 RQData 提供。",)
    fields_spec = {
        "date_col": "date",
        "ann_date_col": "date",
        "biz_date_col": "date",
        "symbol_col": "secu_code",
        "field": "dividend_yield_ttm",
    }  # noqa: RUF012
    loader = {
        "type": "ParquetPartitionLoader",
        "mode": "incremental_with_overlap",
        "overlap_days": 10,
        "merge_policy": "keep_last",
        "select_columns": ["date", "secu_code", "dividend_yield_ttm"],
        "dropna_subset": ["dividend_yield_ttm"],
        "preserve_watermark_rows": True,
    }  # noqa: RUF012
    dependencies = (
        MatrixDependency(
            ref=".data/raw/ricequant/cn_cs_factor_1d/eod_indicator",
            ref_type="raw",
            fields=("secu_code", "date", "dividend_yield_ttm"),
        ),
    )


class RicequantCnEqStockValuation1dMarketCapMatrix(BaseMatrix):
    matrix_name = "ricequant_cn_eq_stock_valuation_1d_market_cap"
    source = "ricequant"
    author = "panyue"
    form = "OTV"
    raw_dataset = "rq_cn_cs_factor_1d_eod_indicator"
    raw_cache_dir = "ricequant/cn_cs_factor_1d/eod_indicator"
    matrix_source = "ricequant.cn_cs_factor_1d/eod_indicator - market_cap"
    transform_desc = "OTV direct valuation factor pivot (ann==biz=date)"
    scope = "A 股全市场"
    adjusted = "不复权"
    frequency = "1d"
    known_limitations = ("2000-2004 仅 market_cap 有历史值；其他估值字段从 2005 起按 RQData 提供。",)
    fields_spec = {
        "date_col": "date",
        "ann_date_col": "date",
        "biz_date_col": "date",
        "symbol_col": "secu_code",
        "field": "market_cap",
    }  # noqa: RUF012
    loader = {
        "type": "ParquetPartitionLoader",
        "mode": "incremental_with_overlap",
        "overlap_days": 10,
        "merge_policy": "keep_last",
        "select_columns": ["date", "secu_code", "market_cap"],
        "dropna_subset": ["market_cap"],
        "preserve_watermark_rows": True,
    }  # noqa: RUF012
    dependencies = (
        MatrixDependency(
            ref=".data/raw/ricequant/cn_cs_factor_1d/eod_indicator",
            ref_type="raw",
            fields=("secu_code", "date", "market_cap"),
        ),
    )


class RicequantCnEqStockValuation1dPbRatioLyrMatrix(BaseMatrix):
    matrix_name = "ricequant_cn_eq_stock_valuation_1d_pb_ratio_lyr"
    source = "ricequant"
    author = "panyue"
    form = "OTV"
    raw_dataset = "rq_cn_cs_factor_1d_eod_indicator"
    raw_cache_dir = "ricequant/cn_cs_factor_1d/eod_indicator"
    matrix_source = "ricequant.cn_cs_factor_1d/eod_indicator - pb_ratio_lyr"
    transform_desc = "OTV direct valuation factor pivot (ann==biz=date)"
    scope = "A 股全市场"
    adjusted = "不复权"
    frequency = "1d"
    known_limitations = ("2000-2004 仅 market_cap 有历史值；其他估值字段从 2005 起按 RQData 提供。",)
    fields_spec = {
        "date_col": "date",
        "ann_date_col": "date",
        "biz_date_col": "date",
        "symbol_col": "secu_code",
        "field": "pb_ratio_lyr",
    }  # noqa: RUF012
    loader = {
        "type": "ParquetPartitionLoader",
        "mode": "incremental_with_overlap",
        "overlap_days": 10,
        "merge_policy": "keep_last",
        "select_columns": ["date", "secu_code", "pb_ratio_lyr"],
        "dropna_subset": ["pb_ratio_lyr"],
        "preserve_watermark_rows": True,
    }  # noqa: RUF012
    dependencies = (
        MatrixDependency(
            ref=".data/raw/ricequant/cn_cs_factor_1d/eod_indicator",
            ref_type="raw",
            fields=("secu_code", "date", "pb_ratio_lyr"),
        ),
    )


class RicequantCnEqStockValuation1dPeRatioTtmMatrix(BaseMatrix):
    matrix_name = "ricequant_cn_eq_stock_valuation_1d_pe_ratio_ttm"
    source = "ricequant"
    author = "panyue"
    form = "OTV"
    raw_dataset = "rq_cn_cs_factor_1d_eod_indicator"
    raw_cache_dir = "ricequant/cn_cs_factor_1d/eod_indicator"
    matrix_source = "ricequant.cn_cs_factor_1d/eod_indicator - pe_ratio_ttm"
    transform_desc = "OTV direct valuation factor pivot (ann==biz=date)"
    scope = "A 股全市场"
    adjusted = "不复权"
    frequency = "1d"
    known_limitations = ("2000-2004 仅 market_cap 有历史值；其他估值字段从 2005 起按 RQData 提供。",)
    fields_spec = {
        "date_col": "date",
        "ann_date_col": "date",
        "biz_date_col": "date",
        "symbol_col": "secu_code",
        "field": "pe_ratio_ttm",
    }  # noqa: RUF012
    loader = {
        "type": "ParquetPartitionLoader",
        "mode": "incremental_with_overlap",
        "overlap_days": 10,
        "merge_policy": "keep_last",
        "select_columns": ["date", "secu_code", "pe_ratio_ttm"],
        "dropna_subset": ["pe_ratio_ttm"],
        "preserve_watermark_rows": True,
    }  # noqa: RUF012
    dependencies = (
        MatrixDependency(
            ref=".data/raw/ricequant/cn_cs_factor_1d/eod_indicator",
            ref_type="raw",
            fields=("secu_code", "date", "pe_ratio_ttm"),
        ),
    )


class RicequantCnEqStockValuation1dAShareMarketValInCirculationMatrix(BaseMatrix):
    """2026-11-23 新增 (macro_style_framework SPEC.4.29): 接替 2026-06-24 之后停更的聚源同类表。"""

    matrix_name = "ricequant_cn_eq_stock_valuation_1d_a_share_market_val_in_circulation"
    source = "ricequant"
    author = "panyue"
    form = "OTV"
    raw_dataset = "rq_cn_cs_factor_1d_eod_indicator"
    raw_cache_dir = "ricequant/cn_cs_factor_1d/eod_indicator"
    matrix_source = "ricequant.cn_cs_factor_1d/eod_indicator - a_share_market_val_in_circulation"
    transform_desc = "OTV direct valuation factor pivot (ann==biz=date)"
    scope = "A 股全市场"
    adjusted = "不复权"
    frequency = "1d"
    known_limitations = ("A 股流通市值 (元); 与聚源流通市值口径接近但不保证逐值相同, 接替使用前须在重合期比对。",)
    fields_spec = {
        "date_col": "date",
        "ann_date_col": "date",
        "biz_date_col": "date",
        "symbol_col": "secu_code",
        "field": "a_share_market_val_in_circulation",
    }  # noqa: RUF012
    loader = {
        "type": "ParquetPartitionLoader",
        "mode": "incremental_with_overlap",
        "overlap_days": 10,
        "merge_policy": "keep_last",
        "select_columns": ["date", "secu_code", "a_share_market_val_in_circulation"],
        "dropna_subset": ["a_share_market_val_in_circulation"],
        "preserve_watermark_rows": True,
    }  # noqa: RUF012
    dependencies = (
        MatrixDependency(
            ref=".data/raw/ricequant/cn_cs_factor_1d/eod_indicator",
            ref_type="raw",
            fields=("secu_code", "date", "a_share_market_val_in_circulation"),
        ),
    )


class RicequantCnEqStockValuation1dPbRatioLfMatrix(BaseMatrix):
    """2026-11-23 新增 (macro_style_framework SPEC.4.29): 接替 2026-06-24 之后停更的聚源同类表。"""

    matrix_name = "ricequant_cn_eq_stock_valuation_1d_pb_ratio_lf"
    source = "ricequant"
    author = "panyue"
    form = "OTV"
    raw_dataset = "rq_cn_cs_factor_1d_eod_indicator"
    raw_cache_dir = "ricequant/cn_cs_factor_1d/eod_indicator"
    matrix_source = "ricequant.cn_cs_factor_1d/eod_indicator - pb_ratio_lf"
    transform_desc = "OTV direct valuation factor pivot (ann==biz=date)"
    scope = "A 股全市场"
    adjusted = "不复权"
    frequency = "1d"
    known_limitations = ("市净率 (最新财报口径); 与聚源市净率口径接近但不保证逐值相同。",)
    fields_spec = {
        "date_col": "date",
        "ann_date_col": "date",
        "biz_date_col": "date",
        "symbol_col": "secu_code",
        "field": "pb_ratio_lf",
    }  # noqa: RUF012
    loader = {
        "type": "ParquetPartitionLoader",
        "mode": "incremental_with_overlap",
        "overlap_days": 10,
        "merge_policy": "keep_last",
        "select_columns": ["date", "secu_code", "pb_ratio_lf"],
        "dropna_subset": ["pb_ratio_lf"],
        "preserve_watermark_rows": True,
    }  # noqa: RUF012
    dependencies = (
        MatrixDependency(
            ref=".data/raw/ricequant/cn_cs_factor_1d/eod_indicator",
            ref_type="raw",
            fields=("secu_code", "date", "pb_ratio_lf"),
        ),
    )
