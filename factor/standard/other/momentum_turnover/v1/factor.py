from quant_core.factor.legacy import BaseFactor, Dependency

MAT_C = "gild_cn_eq_stock_quote_1d_close_price"
MAT_T = "ricequant_cn_eq_stock_turnover_1d_today"


class Factor(BaseFactor):
    factor_code = "MOMENTUM_TURNOVER"
    factor_name = "量价动量"
    author = "lty"
    version = "0.2.0"
    category = "OTHER"
    market = "CN_STOCK"
    frequency = "D"
    origin = "matrix_derived"
    description = "价格相对变化乘以平均换手率."
    dependencies = (
        Dependency(MAT_C, window=20),
        Dependency(MAT_T, window=20),
    )

    def calc(self, data):
        close = data[MAT_C].ffill()
        price_ret = close.iloc[-1] / close.iloc[0] - 1
        avg_turnover = data[MAT_T].iloc[-20:].mean(axis=0)
        return price_ret * avg_turnover
