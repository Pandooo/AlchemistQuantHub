# COV_TS — 时序协方差

## 公式

$$\text{COV\_TS}(x, y, n)_t = \frac{1}{n-1} \sum_{i=0}^{n-1} (x_{t-i} - \bar{x})(y_{t-i} - \bar{y})$$

## 描述

过去 n 个交易日, 两个时间序列的滚动样本协方差 (ddof=1)。

## 等价 pandas

```python
x.rolling(window=n, min_periods=n).cov(y, ddof=1)
```

## 边界条件

- `n <= 1`: 报错
- 前 `n-1` 个值: NaN
- 任一序列恒值: 协方差 = 0

## 类型签名

```
COV_TS(factor_x: Factor, factor_y: Factor, n: int) -> Factor
```

## 用例

- `COV_TS(returns, market_returns, 60)`: 60 日个股与大盘协方差 (beta 分子)

## 来源 / 数据飞轮记录

- v0.1 (M1)
