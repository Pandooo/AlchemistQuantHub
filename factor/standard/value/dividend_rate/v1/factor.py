from quant_core.factor.legacy import BaseFactor, Dependency

MAT = "ricequant_cn_eq_stock_valuation_1d_dividend_yield_ttm"


class Factor(BaseFactor):
    factor_code = "DIVIDEND_RATE"
    factor_name = "股息率TTM"
    author = "lty"
    version = "0.2.0"
    category = "VALUE"
    market = "CN_STOCK"
    frequency = "D"
    origin = "matrix_derived"
    description = "股息率 TTM, 基于米筐 dividend_yield_ttm."
    dependencies = (Dependency(MAT, window=1),)

    def calc(self, data):
        return data[MAT].iloc[-1]
