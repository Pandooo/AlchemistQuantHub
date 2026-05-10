# IF_THEN_ELSE — 条件选择

## 公式

$$\text{IF\_THEN\_ELSE}(c, x, y)_{t,i} = \begin{cases} x_{t,i} & \text{if } c_{t,i} \text{ truthy} \\ y_{t,i} & \text{otherwise} \end{cases}$$

## 等价 pandas

```python
np.where(c, x, y)
# 或
x.where(c.astype(bool), y)
```

## 边界条件

- c 含 NaN: 默认按 False 处理 (取 y)
- x / y / c 形状必须一致 (或可广播)

## 类型签名

```
IF_THEN_ELSE(cond: Factor, then_value: Factor, else_value: Factor) -> Factor
```

## 用例

- 涨跌停过滤: `IF_THEN_ELSE(ABS(returns) < 0.099, returns, 0)`
- 缺失填充: `IF_THEN_ELSE(close.notna(), close, REF(close, 1))`

## 来源 / 数据飞轮记录

- v0.1 (M1)
