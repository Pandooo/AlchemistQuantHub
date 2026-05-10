# SIGN — 符号

## 公式

$$\text{SIGN}(x) = \begin{cases} 1 & x > 0 \\ 0 & x = 0 \\ -1 & x < 0 \end{cases}$$

## 等价 pandas

```python
np.sign(x)
```

## 边界条件

- NaN: 保持 NaN

## 类型签名

```
SIGN(factor: Factor) -> Factor
```

## 用例

- `SIGN(close - REF(close, 1))`: 涨跌方向
- `SIGN(returns) * ABS(returns) ** 0.5`: WorldQuant 风格 SignedPower

## 来源 / 数据飞轮记录

- v0.1 (M1)
