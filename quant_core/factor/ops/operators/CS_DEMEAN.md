# CS_DEMEAN — 横截面去均值

## 公式

$$\text{CS\_DEMEAN}(x)_{t,i} = x_{t,i} - \mu_t$$

## 描述

每个交易日横截面去均值 (跨资产), 不做标准化。

## 等价 pandas

```python
x.sub(x.mean(axis=1), axis=0)
```

## 边界条件

- 横截面全 NaN: 返回 NaN
- 单资产: 该资产值 - 自身 = 0

## 类型签名

```
CS_DEMEAN(factor: Factor) -> Factor
```

## 用例

- `CS_DEMEAN(returns)`: 个股相对市场超额收益 (近似)
- 配合 INDUSTRY_NEUTRALIZE 做行业内 demean

## 来源 / 数据飞轮记录

- v0.1 (M1)
