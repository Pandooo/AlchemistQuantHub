from quant_core.factor.legacy import BaseFactor, Dependency


class Factor(BaseFactor):
    factor_code = "DIVIDEND_RATE"
    factor_name = "股息率"
    author = "lty"
    version = "0.1.0"
    category = "VALUE"
    market = "CN_STOCK"
    frequency = "D"
    description = "最近四个季度预案分红金额与总市值的比值。"
    dependencies = (
        Dependency("dividend_rate", window=1),
    )

    def calc(self, data):
        return data["dividend_rate"].iloc[-1]
