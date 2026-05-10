# ABS — 绝对值

## 公式

$$\text{ABS}(x) = |x|$$

## 描述

逐元素取绝对值。

## 等价 pandas

```python
x.abs()
```

## 边界条件

- NaN: 保持 NaN
- 复数: 报错 (本算子限实数)

## 类型签名

```
ABS(factor: Factor) -> Factor
```

## 用例

- `ABS(returns)`: 收益绝对值 (波动度量)
- `ABS(close - REF(close, 5))`: 5 日价格绝对变化幅度

## 来源 / 数据飞轮记录

- v0.1 (M1)
