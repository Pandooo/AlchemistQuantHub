from quant_core.factor.legacy import BaseFactor, Dependency

MAT = "ricequant_cn_eq_stock_valuation_1d_pb_ratio_lyr"


class Factor(BaseFactor):
    factor_code = "BP_MRQ"
    factor_name = "账面市值比"
    author = "lty"
    version = "0.2.0"
    category = "VALUE"
    market = "CN_STOCK"
    frequency = "D"
    origin = "matrix_derived"
    description = "PB 倒数 (1/PB), 基于米筐 pb_ratio_lyr."
    dependencies = (Dependency(MAT, window=1),)

    def calc(self, data):
        pb = data[MAT].iloc[-1]
        return 1.0 / pb
