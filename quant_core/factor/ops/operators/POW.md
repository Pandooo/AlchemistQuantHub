# POW — 幂

## 公式

$$\text{POW}(x, p) = x^p$$

## 等价 pandas

```python
x ** p           # p 是 scalar 或 Factor
np.power(x, p)
```

## 边界条件

- `x < 0` 且 p 非整数: NaN (复数结果在实数域无定义)
- `x = 0` 且 `p < 0`: inf
- NaN: 保持 NaN

## 类型签名

```
POW(factor: Factor, p: float | Factor) -> Factor
```

## 用例

- `POW(returns, 2)`: 收益平方 (近似方差)
- `POW(market_cap, 0.5)`: 市值开方 (常用于权重缩放)

## 来源 / 数据飞轮记录

- v0.1 (M1)
