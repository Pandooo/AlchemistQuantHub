# CLIP — 截断

## 公式

$$\text{CLIP}(x, l, u) = \min(\max(x, l), u)$$

## 等价 pandas

```python
x.clip(lower=l, upper=u)
```

## 边界条件

- `l > u`: 报错 (区间无效)
- `l = None` 或 `u = None`: 单边截断
- NaN: 保持 NaN

## 类型签名

```
CLIP(factor: Factor, lower: float | None = None, upper: float | None = None) -> Factor
```

## 用例

- `CLIP(returns, -0.1, 0.1)`: 限制日收益在 ±10% 内 (除停牌外几乎不触发)
- `CLIP(volume, lower=1)`: 防 log(0)

## 来源 / 数据飞轮记录

- v0.1 (M1)
