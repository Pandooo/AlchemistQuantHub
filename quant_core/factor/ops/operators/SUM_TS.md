# SUM_TS — 时序求和

## 公式

$$\text{SUM\_TS}(x, n)_t = \sum_{i=0}^{n-1} x_{t-i}$$

## 描述

过去 n 个交易日的滚动求和。

## 等价 pandas

```python
x.rolling(window=n, min_periods=n).sum()
```

## 边界条件

- `n < 1`: 报错
- 窗口含 NaN: 默认 skipna=False, 返回 NaN
- 前 `n-1` 个值: NaN

## 类型签名

```
SUM_TS(factor: Factor, n: int) -> Factor
```

## 用例

- `SUM_TS(volume, 20)`: 20 日累计成交量
- `SUM_TS(close.pct_change(), 5)`: 5 日累计收益 (近似)

## 来源 / 数据飞轮记录

- v0.1 (M1)
