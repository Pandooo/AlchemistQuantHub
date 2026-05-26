import numpy as np
import pandas as pd
from quant_core.factor import BaseFactor, Dependency

MAT = "ricequant_cn_eq_stock_fin_is_pit_net_profit_ttm"
CLOSE = "gild_cn_eq_stock_quote_1d_close_price"


class Factor(BaseFactor):
    factor_code = "NP_TTM_YOY"
    factor_name = "净利润TTM同比"
    author = "lty"
    version = "0.5.0"
    category = "GROWTH"
    market = "CN_STOCK"
    frequency = "D"
    origin = "matrix_derived"
    description = "净利润TTM同比增长率 = TTM(T) / TTM(T-1Y) - 1, 按日历年回溯, 基于 PIT 净利润TTM."
    dependencies = (
        Dependency(MAT, window=280),
        Dependency(CLOSE, window=1),  # 日频日历锚, 触发 CQ resample
    )

    def calc(self, data):
        ttm = data[MAT]
        cur_date = pd.Timestamp(ttm.index[-1])
        target = (cur_date - pd.DateOffset(years=1)).strftime("%Y-%m-%d")
        mask = ttm.index <= target
        if not mask.any():
            return pd.Series(np.nan, index=ttm.columns)
        prior = ttm.loc[ttm.index[mask][-1]]
        cur = ttm.iloc[-1]
        yoy = cur / prior - 1.0
        yoy[prior.abs() < 1e-6] = np.nan
        return yoy
