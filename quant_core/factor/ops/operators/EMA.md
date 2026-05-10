# EMA — 指数移动平均

## 公式

递推:

$$\text{EMA}_t = \alpha \cdot x_t + (1 - \alpha) \cdot \text{EMA}_{t-1}$$

其中 $\alpha = \frac{2}{n+1}$ (span=n, 对应权重半衰期约 n/2)

## 描述

n-span 指数移动平均, 对近期数据加权更高。

## 等价 pandas

```python
x.ewm(span=n).mean()
```

## 也可指定 alpha

```python
x.ewm(alpha=alpha).mean()
```

## 边界条件

- `n <= 0` 或 `alpha not in (0, 1]`: 报错
- 序列前若干值: 累积加权 (无明确 NaN, 但前期权重不稳)
- 推荐 burn-in: 跳过前 ~5n 个值

## 类型签名

```
EMA(factor: Factor, n: int) -> Factor
EMA(factor: Factor, *, alpha: float) -> Factor   # 二选一
```

## 用例

- `EMA(close, 12) - EMA(close, 26)`: MACD 主线
- `EMA(volume, 5)`: 高响应 5 日均量

## 来源 / 数据飞轮记录

- v0.1 (M0): 初始 (米筐 RQFactor 同名实现)
