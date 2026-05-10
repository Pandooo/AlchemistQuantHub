# MAX_TS — 时序最大值

## 公式

$$\text{MAX\_TS}(x, n)_t = \max_{0 \le i < n} x_{t-i}$$

## 描述

过去 n 个交易日的滚动最大值 (横截面每只资产独立)。

## 等价 pandas

```python
x.rolling(window=n, min_periods=n).max()
```

## 边界条件

- `n < 1`: 报错
- 窗口内全 NaN: 返回 NaN
- 序列前 `n-1` 个值: NaN

## 类型签名

```
MAX_TS(factor: Factor, n: int) -> Factor
```

## 用例

- `MAX_TS(high, 252)`: 一年最高价 (52w high)
- `(close / MAX_TS(close, 60) - 1)`: 距离 60 日高点的相对位置

## 来源 / 数据飞轮记录

- v0.1 (M1): 初始公式描述
