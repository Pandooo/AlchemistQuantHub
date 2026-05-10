import numpy as np
import pandas as pd

from quant_core.factor.legacy import BaseFactor, Dependency


class Factor(BaseFactor):
    factor_code = "VALUE_BLEND"
    factor_name = "价值融合因子"
    author = "lty"
    version = "0.2.0"
    category = "VALUE"
    market = "CN_STOCK"
    frequency = "D"
    description = "用 EP、BP 和股息率构造的价值融合因子。"
    dependencies = (
        Dependency("ep_ttm", window=1),
        Dependency("bp_mrq", window=1),
        Dependency("dividend_rate", window=1),
    )

    def calc(self, data):
        ep = data["ep_ttm"].iloc[-1]
        bp = data["bp_mrq"].iloc[-1]
        dividend = data["dividend_rate"].iloc[-1]
        blend = pd.concat([ep, bp, dividend], axis=1).mean(axis=1)
        return _cross_sectional_zscore(blend)


def _cross_sectional_zscore(series: pd.Series) -> pd.Series:
    valid = series.dropna()
    if len(valid) < 2:
        return pd.Series(np.nan, index=series.index, dtype=float)
    std = valid.std(ddof=0)
    if std == 0 or pd.isna(std):
        return pd.Series(np.nan, index=series.index, dtype=float)
    return (series - valid.mean()) / std
