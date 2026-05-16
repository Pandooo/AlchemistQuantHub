from quant_core.factor.legacy import BaseFactor, Dependency

MAT = "ricequant_cn_eq_stock_valuation_1d_pe_ratio_ttm"


class Factor(BaseFactor):
    factor_code = "EP_TTM"
    factor_name = "盈利收益率TTM"
    author = "lty"
    version = "0.2.0"
    category = "VALUE"
    market = "CN_STOCK"
    frequency = "D"
    origin = "matrix_derived"
    description = "PE 倒数 (1/PE_TTM), 基于米筐 pe_ratio_ttm."
    dependencies = (Dependency(MAT, window=1),)

    def calc(self, data):
        pe = data[MAT].iloc[-1]
        return 1.0 / pe
