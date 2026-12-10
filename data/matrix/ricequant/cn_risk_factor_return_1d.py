"""RiceQuant 十维市场风格因子收益 raw-direct matrix。"""

from __future__ import annotations

from quant_core.matrix import BaseMatrix, MatrixDependency

STYLE_FACTORS = (
    "size",
    "non_linear_size",
    "momentum",
    "liquidity",
    "book_to_price",
    "leverage",
    "growth",
    "earnings_yield",
    "beta",
    "residual_volatility",
)


class RiskFactorReturnStyleMatrix(BaseMatrix):
    matrix_name = "ricequant_cn_eq_market_risk_factor_return_1d"
    source = "ricequant"
    author = "panyue"
    form = "OTV"
    raw_dataset = "rq_cn_risk_factor_return_1d"
    raw_cache_dir = "ricequant/cn_risk_factor_return_1d"
    matrix_source = "ricequant.get_factor_return - ten style factor returns"
    transform_desc = "Wide supplier factor-return columns melt to date × style OTV; no rescaling or reconstruction"
    scope = "A 股全市场 RiceQuant 十维风格因子日收益"
    adjusted = "不适用"
    frequency = "1d"
    known_limitations = (
        "仅保留与 cn_risk_style_1d 暴露一一对应的十个风格收益；排除 comovement 与行业收益。",
        "数值保留供应商小数收益率口径；该序列是收盘后可得的当日因子收益。",
    )
    fields_spec = {
        "date_col": "date",
        "ann_date_col": "date",
        "biz_date_col": "date",
        "symbol_col": "style",
        "field": "factor_return",
    }  # noqa: RUF012
    loader = {
        "type": "ParquetPartitionLoader",
        "mode": "full_history",
        "melt": {
            "id_col": "date",
            "var_col": "style",
            "value_col": "factor_return",
            "value_columns": list(STYLE_FACTORS),
        },
        "dropna_subset": ["date", "style", "factor_return"],
    }  # noqa: RUF012
    dependencies = (
        MatrixDependency(
            ref=".data/raw/ricequant/cn_risk_factor_return_1d",
            ref_type="raw",
            fields=("date", *STYLE_FACTORS),
        ),
    )
