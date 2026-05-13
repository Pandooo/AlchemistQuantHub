# AVEDEV — 平均绝对离差 (Mean Absolute Deviation)

## 公式

$$\text{AVEDEV}(x, n)_t = \frac{1}{n} \sum_{i=0}^{n-1} \left| x_{t-i} - \overline{x}_{t,n} \right|$$

其中 $\overline{x}_{t,n} = \frac{1}{n} \sum_{i=0}^{n-1} x_{t-i}$ 是过去 n 期均值。

## 描述

n 期滚动平均绝对离差 — 衡量序列围绕滚动均值的离散程度, 与 STD_TS 类似但用 L1 范数 (绝对值) 替代 L2 范数 (平方)。AVEDEV 对极端值不敏感, 是 CCI 顺势指标的核心标准化量。

## 等价 pandas

```python
avedev = x.rolling(window=n, min_periods=n).apply(
    lambda w: (w - w.mean()).abs().mean(), raw=True
)
```

或显式向量化:

```python
ma = x.rolling(n).mean()
avedev = (x - ma).abs().rolling(n).mean()  # ⚠️ 注意: 这是 |x - MA(t)| 的滚动均值,
                                            # 与公式严格等价的需要每期重新计算 mean
```

> **严格实现注意**: 公式要求每个 t 用其对应的 $\overline{x}_{t,n}$ 计算离差。直接用 `(x - x.rolling(n).mean()).abs().rolling(n).mean()` 是近似 (使用了滞后的均值), 严格按公式应用 apply。性能优先时可用前者作为近似。

## 边界条件

- `n < 1`: 报错
- 窗口含 NaN: 返回 NaN
- 前 `n-1` 个值: NaN

## 类型签名

```
AVEDEV(factor: Factor, n: int) -> Factor
```

## 用例

- **CCI 顺势指标** (中信建投高频技术指标 §3.3.2): `CCI = (HLC3 - MA(HLC3)) / (0.015 × AVEDEV(HLC3, n))` — 0.015 系数将 AVEDEV 标准化使 CCI 在 ±100 之间
- **平均收盘价绝对方差因子** (§3.7.4): 直接以 `AVEDEV(Close, 20)` 作为因子值
- 替代 STD_TS 的鲁棒离散度量: 当数据含离群点时 AVEDEV 比 STD_TS 更稳定

## 来源 / 数据飞轮记录

- v0.1 (M2 hf_tech_factor): SPEC §3.3.2 CCI 公式 + §3.7.4 close_avedev 因子直接引用 AVEDEV, 建立单独公式描述。
