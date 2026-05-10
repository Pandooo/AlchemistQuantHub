# BETA_TS — 时序回归 beta

## 公式

$$\text{BETA\_TS}(x, y, n)_t = \frac{\text{COV\_TS}(x, y, n)_t}{\text{STD\_TS}(y, n)_t^2}$$

## 描述

过去 n 个交易日, x 对 y 的滚动 OLS 回归斜率 (beta = Cov(x,y) / Var(y))。

## 等价 pandas

```python
roll_cov = x.rolling(window=n, min_periods=n).cov(y, ddof=1)
roll_var = y.rolling(window=n, min_periods=n).var(ddof=1)
beta = roll_cov / roll_var
```

## 边界条件

- `n <= 2`: 报错
- y 方差为 0: 返回 NaN (除零保护)
- 前 `n-1` 个值: NaN

## 类型签名

```
BETA_TS(factor_x: Factor, factor_y: Factor, n: int) -> Factor
```

## 用例

- `BETA_TS(returns, market_returns, 60)`: 60 日 CAPM beta
- 配合 INDUSTRY_NEUTRALIZE: 行业内 beta 暴露

## 来源 / 数据飞轮记录

- v0.1 (M1)
