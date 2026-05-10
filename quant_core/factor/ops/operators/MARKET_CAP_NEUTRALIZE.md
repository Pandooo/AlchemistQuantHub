# MARKET_CAP_NEUTRALIZE — 市值中性化

## 公式

每个交易日, 用因子值对 log(市值) 做横截面 OLS 回归, 取残差:

$$x_{t,i} = \alpha_t + \beta_t \log(\text{mkt\_cap}_{t,i}) + \epsilon_{t,i}$$

$$\text{NEUTRALIZED}(x)_{t,i} = \epsilon_{t,i}$$

## 描述

去除因子在市值维度的暴露, 输出市值中性的因子值。

## 等价 pandas

```python
import statsmodels.api as sm

def neutralize_one_day(row_x, row_logcap):
    mask = row_x.notna() & row_logcap.notna()
    if mask.sum() < 3:
        return row_x.where(~mask)
    X = sm.add_constant(row_logcap[mask].values)
    res = sm.OLS(row_x[mask].values, X).fit().resid
    out = row_x.copy() * np.nan
    out[mask] = res
    return out

result = pd.DataFrame(
    {date: neutralize_one_day(x.loc[date], log_mcap.loc[date]) for date in x.index}
).T
```

## 边界条件

- 横截面有效观测 < 3: 当日返回原值或 NaN
- log(0) / log(负值): 报错或 NaN

## 类型签名

```
MARKET_CAP_NEUTRALIZE(factor: Factor, log_mcap: Factor) -> Factor
```

## 用例

- 价值因子中性化: `MARKET_CAP_NEUTRALIZE(bp, log_mcap)` 去掉小盘股的 BP 偏高效应

## 来源 / 数据飞轮记录

- v0.1 (M1)
