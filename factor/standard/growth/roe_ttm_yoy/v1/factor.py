from quant_core.factor.legacy import BaseFactor, Dependency

MAT = "ricequant_cn_eq_stock_profitability_1d_return_on_equity_ttm"


class Factor(BaseFactor):
    factor_code = "ROE_TTM_YOY"
    factor_name = "ROE_TTM同比变化"
    author = "lty"
    version = "0.2.0"
    category = "GROWTH"
    market = "CN_STOCK"
    frequency = "D"
    origin = "matrix_derived"
    description = "ROE TTM 同比变动 (当前值 - 252 日前值), 基于米筐 return_on_equity_ttm."
    dependencies = (Dependency(MAT, window=253),)

    def calc(self, data):
        roe = data[MAT]
        return roe.iloc[-1] - roe.iloc[0]
