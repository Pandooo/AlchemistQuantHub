# MIN_TS — 时序最小值

## 公式

$$\text{MIN\_TS}(x, n)_t = \min_{0 \le i < n} x_{t-i}$$

## 描述

过去 n 个交易日的滚动最小值。

## 等价 pandas

```python
x.rolling(window=n, min_periods=n).min()
```

## 边界条件

- `n < 1`: 报错
- 窗口内全 NaN: NaN
- 前 `n-1` 个值: NaN

## 类型签名

```
MIN_TS(factor: Factor, n: int) -> Factor
```

## 用例

- `MIN_TS(low, 252)`: 一年最低价
- `(close / MIN_TS(close, 60) - 1)`: 距离 60 日低点的相对位置

## 来源 / 数据飞轮记录

- v0.1 (M1)
