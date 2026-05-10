# DECAY_LINEAR — 线性加权时序求和

## 公式

$$\text{DECAY\_LINEAR}(x, n)_t = \frac{\sum_{i=0}^{n-1} (n - i) \cdot x_{t-i}}{\sum_{i=0}^{n-1} (n - i)} = \frac{\sum_{i=0}^{n-1} (n - i) \cdot x_{t-i}}{n(n+1)/2}$$

## 描述

过去 n 个交易日, 越近权重越大的线性加权求和 (米筐 / WorldQuant Alpha 101 风格)。

## 等价 pandas

```python
weights = np.arange(n, 0, -1)
decay = x.rolling(window=n, min_periods=n).apply(
    lambda w: (w * weights).sum() / weights.sum(), raw=True
)
```

## 边界条件

- `n < 1`: 报错
- 窗口含 NaN: skipna=False, 返回 NaN
- 前 `n-1` 个值: NaN

## 类型签名

```
DECAY_LINEAR(factor: Factor, n: int) -> Factor
```

## 用例

- WorldQuant Alpha #1: `DECAY_LINEAR(SignedPower(...), 6)`
- 短期偏好新数据的因子合成

## 来源 / 数据飞轮记录

- v0.1 (M1, 来自 WorldQuant Alpha 101 文献)
