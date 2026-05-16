from quant_core.factor.legacy import BaseFactor, Dependency

MAT = "ricequant_cn_eq_stock_profitability_1d_return_on_equity_ttm"


class Factor(BaseFactor):
    factor_code = "ROE_TTM"
    factor_name = "净资产收益率TTM"
    author = "lty"
    version = "0.2.0"
    category = "PROFIT"
    market = "CN_STOCK"
    frequency = "D"
    origin = "matrix_derived"
    description = "净资产收益率TTM, 基于米筐 return_on_equity_ttm."
    dependencies = (Dependency(MAT, window=1),)

    def calc(self, data):
        return data[MAT].iloc[-1]
