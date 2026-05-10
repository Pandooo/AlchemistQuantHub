from quant_core.factor.legacy import BaseFactor, Dependency


class Factor(BaseFactor):
    factor_code = "MOMENTUM_TURNOVER"
    factor_name = "动量换手率组合因子"
    author = "lty"
    version = "0.1.0"
    category = "OTHER"
    market = "CN_STOCK"
    frequency = "D"
    description = "用20日价格动量与平均换手率构造的组合因子。"
    dependencies = (
        Dependency("close", window=20),
        Dependency("turnover_d", window=20),
    )

    def calc(self, data):
        close = data["close"]
        turnover = data["turnover_d"]

        momentum = close.iloc[-1] / close.iloc[0] - 1.0
        avg_turnover = turnover.iloc[-20:].mean()
        return momentum * avg_turnover
