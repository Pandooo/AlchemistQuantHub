import numpy as np
import pandas as pd

from quant_core.factor.legacy import BaseFactor, Dependency


class Factor(BaseFactor):
    factor_code = "QUALITY_VALUE_BLEND"
    factor_name = "行情融合示例因子"
    author = "lty"
    version = "0.3.0"
    category = "VALUE"
    market = "CN_STOCK"
    frequency = "D"
    description = "用动量、换手率和自由流通市值构造的市场风格示例因子。"
    dependencies = (
        Dependency("close", window=21),
        Dependency("turnover_d", window=20),
        Dependency("free_float_mkt_cap", window=1),
    )

    def calc(self, data):
        close = data["close"].ffill()
        turnover = data["turnover_d"].iloc[-20:]
        free_float_mkt_cap = data["free_float_mkt_cap"].iloc[-1].replace(0, np.nan)

        momentum = close.pct_change(periods=20, fill_method=None).iloc[-1]
        turnover_valid = turnover.notna().sum(axis=0)
        avg_turnover = turnover.mean(axis=0)
        avg_turnover[turnover_valid < 15] = np.nan
        small_cap = 1.0 / free_float_mkt_cap

        blended = pd.concat([momentum, avg_turnover, small_cap], axis=1).mean(axis=1)
        return _cross_sectional_zscore(blended)


def _cross_sectional_zscore(series: pd.Series) -> pd.Series:
    valid = series.dropna()
    if len(valid) < 2:
        return pd.Series(np.nan, index=series.index, dtype=float)
    std = valid.std(ddof=0)
    if std == 0 or pd.isna(std):
        return pd.Series(np.nan, index=series.index, dtype=float)
    return (series - valid.mean()) / std
