# WMA — 加权移动平均 (Weighted Moving Average)

## 公式

$$\text{WMA}(x, n)_t = \frac{\sum_{i=0}^{n-1} (n - i) \cdot x_{t-i}}{\sum_{i=0}^{n-1} (n - i)} = \frac{\sum_{i=0}^{n-1} (n - i) \cdot x_{t-i}}{n(n+1)/2}$$

## 描述

n 期线性加权移动平均, 越近权重越大: 最近一期权重 = n, 最早一期权重 = 1。是 Coppock / KAMA 等技术指标的基础构件。

> **与 DECAY_LINEAR 的关系**: 数学等价 (相同公式) — DECAY_LINEAR 是 WorldQuant Alpha 101 命名风格, WMA 是经典技术分析命名风格。代码层可共用同一实现, 公式描述按引用上下文选名。

## 等价 pandas

```python
import numpy as np

weights = np.arange(n, 0, -1)  # [n, n-1, ..., 1]
wma = x.rolling(window=n, min_periods=n).apply(
    lambda w: (w * weights).sum() / weights.sum(), raw=True
)
```

## 边界条件

- `n < 1`: 报错
- 窗口含 NaN: 返回 NaN (除非显式 fillna)
- 前 `n-1` 个值: NaN

## 类型签名

```
WMA(factor: Factor, n: int) -> Factor
```

## 用例

- **Coppock 估波** (中信建投高频技术指标 §3.6.1): `Coppock = WMA(R(1) + R(2), 20)` — 20 日 WMA 平滑 1 日 / 2 日 ROC 之和
- 经典技术分析: 18-period WMA 突破信号
- 与 EMA 的差异: WMA 权重严格线性递减, EMA 是指数衰减且无截断窗口

## 来源 / 数据飞轮记录

- v0.1 (M2 hf_tech_factor): 因 SPEC §3.6.1 Coppock 公式直接引用 WMA, 单独建立公式描述。底层实现等价 DECAY_LINEAR, 代码层可复用。
