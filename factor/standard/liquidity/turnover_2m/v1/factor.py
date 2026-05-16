import numpy as np

from quant_core.factor.legacy import BaseFactor, Dependency

MAT = "ricequant_cn_eq_stock_turnover_1d_today"


class Factor(BaseFactor):
    factor_code = "TURNOVER_2M"
    factor_name = "两个月日均换手"
    author = "lty"
    version = "0.2.0"
    category = "LIQUIDITY"
    market = "CN_STOCK"
    frequency = "D"
    origin = "matrix_derived"
    description = "过去 40 个交易日日均换手率, 要求至少 35 个有效样本. 基于米筐 turnover_1d.today."
    dependencies = (Dependency(MAT, window=40),)

    def calc(self, data):
        turnover = data[MAT].iloc[-40:]
        valid_count = turnover.notna().sum(axis=0)
        result = turnover.mean(axis=0)
        result[valid_count < 35] = np.nan
        return result
