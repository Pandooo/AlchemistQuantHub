from quant_core.factor.legacy import BaseFactor, Dependency


class Factor(BaseFactor):
    factor_code = "TURNOVER_MA20"
    factor_name = "20日平均换手率"
    author = "lty"
    version = "0.1.0"
    category = "LIQUIDITY"
    market = "CN_STOCK"
    frequency = "D"
    description = "使用过去20个交易日的日换手率计算平均值。"
    dependencies = (
        Dependency("turnover_d", window=20),
    )

    def calc(self, data):
        turnover = data["turnover_d"]
        return turnover.iloc[-20:].mean()
