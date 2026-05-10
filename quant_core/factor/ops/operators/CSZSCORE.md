# CSZSCORE — 横截面 zscore

## 公式

$$\text{CSZSCORE}(x)_{t,i} = \frac{x_{t,i} - \mu_t}{\sigma_t}$$

其中 $\mu_t = \text{mean}_i(x_{t,i})$, $\sigma_t = \text{std}_i(x_{t,i})$。

## 描述

每个交易日做横截面 zscore 标准化 (跨资产去均值除标准差)。

## 等价 pandas

```python
mean_t = x.mean(axis=1)
std_t = x.std(axis=1, ddof=1).replace(0, np.nan)
zscore = x.sub(mean_t, axis=0).div(std_t, axis=0)
```

## 边界条件

- 横截面只剩 1 个有效值: std=0, 该日返回 NaN
- 全 NaN 行: 返回 NaN
- 默认 ddof=1; 大样本 ddof=0/1 差异可忽略

## 类型签名

```
CSZSCORE(factor: Factor) -> Factor
```

## 用例

- `CSZSCORE(close.pct_change(20))`: 横截面动量标准化, 不同时期可比
- 因子合成中作为统一量纲: `0.5 * CSZSCORE(value) + 0.5 * CSZSCORE(quality)`

## 来源 / 数据飞轮记录

- v0.1 (M1)
