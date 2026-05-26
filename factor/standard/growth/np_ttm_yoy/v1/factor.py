import numpy as np
from quant_core.factor import BaseFactor, Dependency

MAT = "ricequant_cn_eq_stock_fin_is_pit_net_profit_ttm"


class Factor(BaseFactor):
    factor_code = "NP_TTM_YOY"
    factor_name = "净利润TTM同比——tst"
    author = "lty"
    version = "0.3.0"
    category = "GROWTH"
    market = "CN_STOCK"
    frequency = "D"
    origin = "matrix_derived"
    description = "净利润TTM同比增长率 = TTM(T) / TTM(T-252d) - 1, 基于 PIT 净利润TTM."
    dependencies = (Dependency(MAT, window=253),)

    def calc(self, data):
        ttm = data[MAT]
        cur = ttm.iloc[-1]
        prior = ttm.iloc[0]
        yoy = cur / prior - 1.0
        # prior ≈ 0 或符号翻转时 YoY 无意义
        yoy[prior.abs() < 1e-6] = np.nan
        return yoy
