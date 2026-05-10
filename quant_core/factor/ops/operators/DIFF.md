# DIFF — 差分

## 公式

$$\text{DIFF}(x, n)_t = x_t - x_{t-n}$$

## 描述

时序差分 (n 阶); n=1 是一阶差分。

## 等价 pandas

```python
x.diff(n)
```

## 边界条件

- `n < 1`: 报错
- 前 n 个值: NaN
- 等价: `x - REF(x, n)`

## 类型签名

```
DIFF(factor: Factor, n: int = 1) -> Factor
```

## 用例

- `DIFF(close, 1)`: 价格日差
- `DIFF(volume, 5)`: 成交量 5 日变化

## 来源 / 数据飞轮记录

- v0.1 (M1)
