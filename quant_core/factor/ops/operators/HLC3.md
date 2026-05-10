# HLC3 — 典型价 (Typical Price)

## 公式

$$\text{HLC3}_t = \frac{H_t + L_t + C_t}{3}$$

## 描述

(High + Low + Close) / 3, 也叫"典型价"或"中间价", 是 K 线三个关键价格的等权平均值, 比单纯收盘价更能代表当 bar 的"成交重心"。

## 等价 pandas

```python
hlc3 = (high + low + close) / 3
```

或对 OHLC DataFrame:

```python
hlc3 = ohlc[['high', 'low', 'close']].mean(axis=1)
```

## 边界条件

- 任一价格列为 NaN: 输出 NaN
- 不要求 `low ≤ close ≤ high` (历史数据可能有数据质量问题)

## 类型签名

```
HLC3(high: Factor, low: Factor, close: Factor) -> Factor
```

## 用例

- **CCI 顺势指标** (中信建投高频技术指标 §3.3.2): `CCI = (HLC3 - HLC3_ma) / (0.015 * AVEDEV(HLC3))`
- **CR 中间意愿** (§3.4.3): `CR_1 = MA(max(0, High - HLC3_{t-1}), 20)`
- **MFI 资金流向** (§3.5.1): 资金流量 `Money_Flow = HLC3 × Volume`
- 一般成交量加权指标: VWAP 近似 (HLC3 × Volume) / Volume

## 来源 / 数据飞轮记录

- v0.1 (M2 hf_tech_factor): SPEC §3 中 CCI/CR/MFI 共 3 个子因子直接引用 HLC3 中间量, 建立单独公式描述。
