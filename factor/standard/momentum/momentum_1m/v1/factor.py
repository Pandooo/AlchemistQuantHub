from quant_core.factor.legacy import BaseFactor, Dependency

MAT = "gild_cn_eq_stock_quote_1d_close_price"


class Factor(BaseFactor):
    factor_code = "MOMENTUM_1M"
    factor_name = "一个月动量"
    author = "lty"
    version = "0.2.0"
    category = "MOMENTUM"
    market = "CN_STOCK"
    frequency = "D"
    origin = "matrix_derived"
    description = "过去 20 个交易日价格涨跌幅."
    dependencies = (Dependency(MAT, window=21),)

    def calc(self, data):
        close = data[MAT].ffill()
        return close.pct_change(periods=20, fill_method=None).iloc[-1]
