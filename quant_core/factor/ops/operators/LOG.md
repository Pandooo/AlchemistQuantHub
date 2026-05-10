# LOG — 自然对数

## 公式

$$\text{LOG}(x) = \ln(x)$$

## 描述

逐元素自然对数。

## 等价 pandas

```python
np.log(x)
```

## 边界条件

- `x <= 0`: NaN (numpy 默认 RuntimeWarning, 或抛 -inf for x=0)
- NaN: 保持 NaN
- 调用方应保证 x > 0; 否则推荐先 `LOG(x.clip(lower=eps))` 防数值不稳

## 类型签名

```
LOG(factor: Factor) -> Factor
```

## 用例

- `LOG(market_cap)`: 对数市值 (Barra Size factor)
- `LOG(close / REF(close, 1))`: 对数收益率 (替代 PCT_CHANGE 用于多期累加)

## 来源 / 数据飞轮记录

- v0.1 (M1)
