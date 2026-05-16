from quant_core.factor.legacy import BaseFactor, Dependency

MAT = "ricequant_cn_eq_stock_profitability_1d_return_on_asset_net_profit_ttm"


class Factor(BaseFactor):
    factor_code = "ROA_TTM"
    factor_name = "总资产收益率TTM"
    author = "lty"
    version = "0.2.0"
    category = "PROFIT"
    market = "CN_STOCK"
    frequency = "D"
    origin = "matrix_derived"
    description = "总资产收益率TTM, 基于米筐 return_on_asset_net_profit_ttm."
    dependencies = (Dependency(MAT, window=1),)

    def calc(self, data):
        return data[MAT].iloc[-1]
