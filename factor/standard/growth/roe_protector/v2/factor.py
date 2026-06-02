"""
Factor: ROE_PROTECTOR
Extracted from multi-factor source by ast_extractor.
"""
import numpy as np
import pandas as pd
from quant_core.factor import BaseFactor, Dependency, Mask
SUSPENDED = 'ricequant_cn_eq_stock_quote_1d_suspended'
ROE_TTM_FIELD = 'ricequant_cn_eq_stock_profitability_1d_return_on_equity_ttm'
DED_NR_NP_TTM_YOY_FIELD = 'wind_cn_eq_stock_fininfo_is_ttm_yoy_net_profit_after_ded_nr_lp'
COMMON_MASKS = (Mask(field=SUSPENDED, rule='eq', value=1, name='suspended'),)

def _average_latest(data, fields):
    first = data[fields[0]].iloc[-1]
    index = first.index
    values = first.to_numpy(dtype=float, copy=False)
    mask = ~np.isnan(values)
    total = np.where(mask, values, 0.0)
    count = mask.astype(float)
    for field in fields[1:]:
        series = data[field].iloc[-1]
        if not series.index.equals(index):
            series = series.reindex(index)
        values = series.to_numpy(dtype=float, copy=False)
        mask = ~np.isnan(values)
        total[mask] += values[mask]
        count += mask
    result = np.divide(total, count, out=np.full_like(total, np.nan), where=count > 0)
    return pd.Series(result, index=index)

class CompositeAverageMixin:
    component_fields = ()
    source_sign = 1.0

    def calc(self, data):
        return _average_latest(data, self.component_fields) * self.source_sign

class Factor(CompositeAverageMixin, BaseFactor):
    factor_code = 'ROE_PROTECTOR'
    factor_name = 'G-ROE(1-D)'
    author = 'lintuoyu'
    version = '0.3.0'
    category = 'growth'
    market = 'CN_STOCK'
    frequency = 'D'
    description = 'SINGLE_FACTORS_DAILY.GROWTH.ROE_PROTECTOR r3 全量迁移; Wind 扣非净利润 TTM 同比替换 RiceQuant 全空 inc_net_profit_ttm; factor 阶段不做 post_process'
    origin = 'research_replication'
    dependencies = (
        Dependency(ROE_TTM_FIELD, window=1),
        Dependency(DED_NR_NP_TTM_YOY_FIELD, window=1, sparse_ffill=True),
    )
    masks = COMMON_MASKS
    post_processing = ()
    component_fields = (ROE_TTM_FIELD, DED_NR_NP_TTM_YOY_FIELD)
    source_sign = 1.0
