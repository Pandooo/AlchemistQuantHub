from quant_core.factor.legacy import BaseFactor, Dependency

MAT = "ricequant_cn_eq_stock_profitability_1d_inc_net_profit_ttm"


class Factor(BaseFactor):
    factor_code = "NP_TTM_YOY"
    factor_name = "净利润TTM同比"
    author = "lty"
    version = "0.2.0"
    category = "GROWTH"
    market = "CN_STOCK"
    frequency = "D"
    origin = "matrix_derived"
    description = "净利润TTM同比增长率, 基于米筐 inc_net_profit_ttm."
    dependencies = (Dependency(MAT, window=1),)

    def calc(self, data):
        return data[MAT].iloc[-1]
