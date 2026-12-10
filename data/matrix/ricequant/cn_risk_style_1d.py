"""RiceQuant 十维个股风格暴露 raw-direct matrix。"""

from __future__ import annotations

from quant_core.matrix import BaseMatrix, MatrixDependency

_RAW_REF = ".data/raw/ricequant/cn_risk_style_1d"


class _RiskStyleBase(BaseMatrix):
    """同源风格暴露字段的声明式 OTV 基类。"""

    source = "ricequant"
    author = "panyue"
    form = "OTV"
    raw_dataset = "rq_cn_risk_style_1d"
    raw_cache_dir = "ricequant/cn_risk_style_1d"
    transform_desc = "OTV direct supplier style exposure pivot (ann==biz=date); no rescaling or imputation"
    scope = "A 股全市场 RiceQuant 十维风格因子暴露"
    adjusted = "不复权"
    frequency = "1d"
    known_limitations = (
        "风格暴露是供应商模型输出，不是风格收益；用于日度传导时必须至少滞后一个交易日。",
        "本组 matrix 仅保留十个连续风格暴露，不包含行业哑变量或 comovement。",
    )
    _field = ""

    def __init_subclass__(cls, **kwargs):
        super().__init_subclass__(**kwargs)
        if cls.__name__.startswith("_") or not cls.matrix_name:
            return
        if not cls._field:
            raise ValueError(f"{cls.__name__} 必须声明 _field")
        cls.matrix_source = f"ricequant.cn_risk_style_1d raw-direct - {cls._field}"
        cls.rebuild_hint = f".venv/bin/python3 -m quant_core.matrix build {cls.matrix_name}"
        cls.fields_spec = {
            "date_col": "date",
            "ann_date_col": "date",
            "biz_date_col": "date",
            "symbol_col": "secu_code",
            "field": cls._field,
        }
        cls.loader = {
            "type": "ParquetPartitionLoader",
            "mode": "incremental_with_overlap",
            "overlap_days": 10,
            "merge_policy": "keep_last",
            "select_columns": ["date", "secu_code", cls._field],
            "dropna_subset": ["date", "secu_code", cls._field],
        }
        cls.dependencies = (
            MatrixDependency(
                ref=_RAW_REF,
                ref_type="raw",
                fields=("date", "secu_code", cls._field),
            ),
        )


class RiskStyleSizeMatrix(_RiskStyleBase):
    matrix_name = "ricequant_cn_eq_stock_risk_style_1d_size"
    _field = "size"


class RiskStyleNonLinearSizeMatrix(_RiskStyleBase):
    matrix_name = "ricequant_cn_eq_stock_risk_style_1d_non_linear_size"
    _field = "non_linear_size"


class RiskStyleMomentumMatrix(_RiskStyleBase):
    matrix_name = "ricequant_cn_eq_stock_risk_style_1d_momentum"
    _field = "momentum"


class RiskStyleLiquidityMatrix(_RiskStyleBase):
    matrix_name = "ricequant_cn_eq_stock_risk_style_1d_liquidity"
    _field = "liquidity"


class RiskStyleBookToPriceMatrix(_RiskStyleBase):
    matrix_name = "ricequant_cn_eq_stock_risk_style_1d_book_to_price"
    _field = "book_to_price"


class RiskStyleLeverageMatrix(_RiskStyleBase):
    matrix_name = "ricequant_cn_eq_stock_risk_style_1d_leverage"
    _field = "leverage"


class RiskStyleGrowthMatrix(_RiskStyleBase):
    matrix_name = "ricequant_cn_eq_stock_risk_style_1d_growth"
    _field = "growth"


class RiskStyleEarningsYieldMatrix(_RiskStyleBase):
    matrix_name = "ricequant_cn_eq_stock_risk_style_1d_earnings_yield"
    _field = "earnings_yield"


class RiskStyleBetaMatrix(_RiskStyleBase):
    matrix_name = "ricequant_cn_eq_stock_risk_style_1d_beta"
    _field = "beta"


class RiskStyleResidualVolatilityMatrix(_RiskStyleBase):
    matrix_name = "ricequant_cn_eq_stock_risk_style_1d_residual_volatility"
    _field = "residual_volatility"
