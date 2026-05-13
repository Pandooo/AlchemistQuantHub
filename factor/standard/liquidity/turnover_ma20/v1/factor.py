from quant_core.factor.legacy import BaseFactor, Dependency

MAT = "ricequant_cn_eq_stock_turnover_1d_today"


class Factor(BaseFactor):
    factor_code = "TURNOVER_MA20"
    factor_name = "20日均换手"
    author = "lty"
    version = "0.2.0"
    category = "LIQUIDITY"
    market = "CN_STOCK"
    frequency = "D"
    origin = "matrix_derived"
    description = "过去 20 个交易日换手率均值. 基于米筐 turnover_1d.today."
    dependencies = (Dependency(MAT, window=20),)

    def calc(self, data):
        return data[MAT].iloc[-20:].mean(axis=0)
