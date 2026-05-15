# CORR_TS — 时序相关系数

## 公式

$$\text{CORR\_TS}(x, y, n)_t = \frac{\sum_{i=0}^{n-1} (x_{t-i} - \bar{x})(y_{t-i} - \bar{y})}{\sqrt{\sum (x-\bar x)^2 \cdot \sum (y-\bar y)^2}}$$

## 描述

过去 n 个交易日, 两个时间序列的滚动 Pearson 相关系数 (横截面每只资产独立)。

## 等价 pandas

```python
x.rolling(window=n, min_periods=n).corr(y)
```

## 边界条件

- `n <= 2`: 报错 (相关需要 ≥3 观测)
- 任一序列方差为 0: 返回 NaN
- 前 `n-1` 个值: NaN

## 类型签名

```
CORR_TS(factor_x: Factor, factor_y: Factor, n: int) -> Factor
```

## 用例

- `CORR_TS(close, volume, 20)`: 20 日量价相关性
- `CORR_TS(returns, market_returns, 60)`: 60 日个股与大盘相关性 (近似 beta 的相关分量)

## 来源 / 数据飞轮记录

- v0.1 (M1)
