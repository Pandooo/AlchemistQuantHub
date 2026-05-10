# LOG_RETURN — 对数收益率

## 公式

$$\text{LOG\_RETURN}(x, n)_t = \ln\left(\frac{x_t}{x_{t-n}}\right)$$

## 等价 pandas

```python
np.log(x / x.shift(n))
# 等价 LOG(x / REF(x, n)), 也等价 LOG(x) - LOG(REF(x, n))
```

## 边界条件

- `n < 1`: 报错
- $x_{t-n} \le 0$: NaN
- $x_t \le 0$: NaN
- 前 n 个值: NaN

## 类型签名

```
LOG_RETURN(factor: Factor, n: int = 1) -> Factor
```

## 用例

- `LOG_RETURN(close, 1)`: 日对数收益 (可加: 周收益 = SUM_TS(LOG_RETURN, 5))
- 因子建模偏好对数收益 (近似正态)

## 来源 / 数据飞轮记录

- v0.1 (M1)
