"""GILD 指数估值日频字段的 class-base matrix 声明。"""

from __future__ import annotations

from quant_core.matrix import BaseMatrix, MatrixDependency


class GildCnEqIndexValuation1dFreeFloatMvMatrix(BaseMatrix):
    """指数自由流通市值，用于按官方宽基规模合成组合域基准。"""

    matrix_name = "gild_cn_eq_index_valuation_1d_free_float_mv"
    source = "gild"
    author = "panyue"
    form = "OTV"
    raw_dataset = "gild_cn_eq_index_valuation"
    raw_cache_dir = "gild/cn_eq_index_valuation"
    matrix_source = "gild.cn_eq_index_valuation / LC_IndexDerivative.FreeFloatMV"
    transform_desc = (
        "OTV dual index (ann==biz=trading_day); direct index free-float market-value pivot"
    )
    scope = "A 股及境内主要股票指数"
    adjusted = "不适用；单位为元"
    frequency = "1d"
    known_limitations = (
        "不同指数的历史起点由聚源原表决定；中证2000 (932000) 从 2023-08-11 起有值。",
        "该字段是指数成分自由流通市值汇总，不是指数点位或可交易价格。",
    )
    fields_spec = {
        "date_col": "trading_day",
        "ann_date_col": "trading_day",
        "biz_date_col": "trading_day",
        "symbol_col": "secu_code",
        "field": "free_float_mv",
    }  # noqa: RUF012
    loader = {
        "type": "ParquetPartitionLoader",
        "mode": "incremental_with_overlap",
        "overlap_days": 10,
        "select_columns": ["trading_day", "secu_code", "free_float_mv"],
        "dropna_subset": ["free_float_mv"],
    }  # noqa: RUF012
    dependencies = (
        MatrixDependency(
            ref=".data/raw/gild_legacy/cn_eq_index_valuation",
            ref_type="raw",
            fields=("secu_code", "trading_day", "free_float_mv"),
        ),
    )
