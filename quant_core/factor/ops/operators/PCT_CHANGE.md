# PCT_CHANGE — 百分比变化

## 公式

$$\text{PCT\_CHANGE}(x, n)_t = \frac{x_t - x_{t-n}}{x_{t-n}}$$

## 等价 pandas

```python
x.pct_change(n)
# 等价 (x / REF(x, n)) - 1
```

## 边界条件

- `n < 1`: 报错
- $x_{t-n} = 0$: inf 或 NaN
- 前 n 个值: NaN

## 类型签名

```
PCT_CHANGE(factor: Factor, n: int = 1) -> Factor
```

## 用例

- `PCT_CHANGE(close, 1)`: 日收益率
- `PCT_CHANGE(close, 20)`: 20 日动量
- 与 `LOG_RETURN` 区别: 短期近似相等, 长期累加性差 (PCT_CHANGE 不可加, LOG_RETURN 可加)

## 来源 / 数据飞轮记录

- v0.1 (M1)
