# EXP — 自然指数

## 公式

$$\text{EXP}(x) = e^x$$

## 等价 pandas

```python
np.exp(x)
```

## 边界条件

- `x > 700`: 溢出为 inf (float64)
- NaN: 保持 NaN

## 类型签名

```
EXP(factor: Factor) -> Factor
```

## 用例

- `EXP(LOG(close))` 应等于 close (round-trip 单测用)
- 反 zscore: `EXP(-CSZSCORE(...))` 偶尔用于 softmax 风格归一

## 来源 / 数据飞轮记录

- v0.1 (M1)
