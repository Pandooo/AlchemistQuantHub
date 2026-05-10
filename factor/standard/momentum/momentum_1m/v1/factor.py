from quant_core.factor.legacy import BaseFactor, Dependency


class Factor(BaseFactor):
    factor_code = "MOMENTUM_1M"
    factor_name = "一个月动量"
    author = "lty"
    version = "0.1.0"
    category = "MOMENTUM"
    market = "CN_STOCK"
    frequency = "D"
    description = "过去 20 个交易日价格涨跌幅。"
    dependencies = (
        Dependency("close", window=21),
    )

    def calc(self, data):
        close = data["close"].ffill()
        return close.pct_change(periods=20, fill_method=None).iloc[-1]
