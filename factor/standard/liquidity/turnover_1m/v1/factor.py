import numpy as np

from quant_core.factor.legacy import BaseFactor, Dependency


class Factor(BaseFactor):
    factor_code = "TURNOVER_1M"
    factor_name = "一个月日均换手"
    author = "lty"
    version = "0.1.0"
    category = "LIQUIDITY"
    market = "CN_STOCK"
    frequency = "D"
    description = "过去 20 个交易日日均换手率，要求至少 15 个有效样本。"
    dependencies = (
        Dependency("turnover_d", window=20),
    )

    def calc(self, data):
        turnover = data["turnover_d"].iloc[-20:]
        valid_count = turnover.notna().sum(axis=0)
        result = turnover.mean(axis=0)
        result[valid_count < 15] = np.nan
        return result
