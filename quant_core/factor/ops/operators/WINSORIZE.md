# WINSORIZE — 横截面缩尾

## 公式

每个交易日横截面取 q 和 1-q 分位数 $q_t^{lower}$, $q_t^{upper}$, 然后:

$$\text{WINSORIZE}(x, q)_{t,i} = \text{clip}(x_{t,i}, q_t^{lower}, q_t^{upper})$$

## 描述

每个交易日把因子值的极端值 (上下 q 分位之外) 截断到分位线, 减弱异常值影响。

## 等价 pandas

```python
def winsorize_row(row, q):
    lo, hi = row.quantile([q, 1 - q])
    return row.clip(lower=lo, upper=hi)

result = x.apply(lambda r: winsorize_row(r, q), axis=1)
```

## 边界条件

- `q < 0` 或 `q > 0.5`: 报错
- `q == 0`: 不做截断
- 横截面全 NaN: 返回 NaN

## 类型签名

```
WINSORIZE(factor: Factor, q: float = 0.025) -> Factor
```

## 用例

- 因子合成前预处理: `CSZSCORE(WINSORIZE(bp, 0.025))`
- 默认 q=0.025 (上下 2.5%, 共截 5%)

## 来源 / 数据飞轮记录

- v0.1 (M1)
