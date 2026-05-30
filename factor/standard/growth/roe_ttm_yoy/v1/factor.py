import numpy as np
import pandas as pd
from quant_core.factor import BaseFactor, Dependency

MAT = "ricequant_cn_eq_stock_profitability_1d_return_on_equity_ttm"
CLOSE = "gild_cn_eq_stock_quote_1d_close_price"


class Factor(BaseFactor):
    factor_code = "ROE_TTM_YOY"
    factor_name = "ROE_TTM同比变化"
    author = "lty"
    version = "0.3.0"
    category = 'growth'
    market = "CN_STOCK"
    frequency = "D"
    origin = "matrix_derived"
    description = "ROE TTM 同比变动 = ROE(T) - ROE(T-1Y), 按日历年回溯, 基于米筐 return_on_equity_ttm."
    dependencies = (
        Dependency(MAT, window=280),
        Dependency(CLOSE, window=1),
    )

    def calc(self, data):
        roe = data[MAT]
        cur_date = pd.Timestamp(roe.index[-1])
        target = (cur_date - pd.DateOffset(years=1)).strftime("%Y-%m-%d")
        mask = roe.index <= target
        if not mask.any():
            return pd.Series(np.nan, index=roe.columns)
        prior = roe.loc[roe.index[mask][-1]]
        cur = roe.iloc[-1]
        return cur - prior
