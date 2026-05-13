from quant_core.factor.legacy import BaseFactor, Dependency

MAT = "ricequant_cn_eq_stock_profitability_1d_gross_profit_margin_ttm"


class Factor(BaseFactor):
    factor_code = "GPM_TTM"
    factor_name = "毛利率TTM"
    author = "lty"
    version = "0.2.0"
    category = "PROFIT"
    market = "CN_STOCK"
    frequency = "D"
    origin = "matrix_derived"
    description = "毛利率TTM, 基于米筐 gross_profit_margin_ttm."
    dependencies = (Dependency(MAT, window=1),)

    def calc(self, data):
        return data[MAT].iloc[-1]
