# SECTOR_DEMEAN — 行业内去均值

## 公式

$$\text{SECTOR\_DEMEAN}(x, s)_{t,i} = x_{t,i} - \mu_{t, s_i}$$

其中 $\mu_{t, s_i}$ 是 t 时刻第 i 只资产所属行业 $s_i$ 的横截面均值。

## 描述

每个交易日按行业分组, 行业内做去均值。比 INDUSTRY_NEUTRALIZE 简单 (后者是回归残差)。

## 等价 pandas

```python
result = x.copy()
for date in x.index:
    sector_means = x.loc[date].groupby(sector_map.loc[date]).transform('mean')
    result.loc[date] = x.loc[date] - sector_means
```

## 边界条件

- 行业 NaN: 该资产从分组中剔除, 输出 NaN
- 行业内单资产: demean = 0

## 类型签名

```
SECTOR_DEMEAN(factor: Factor, sector_map: Factor) -> Factor
```

## 用例

- `SECTOR_DEMEAN(bp, citics_l1)`: 行业内 BP 相对值
- 比 INDUSTRY_NEUTRALIZE 计算更轻量, 适合大批量因子初筛

## 来源 / 数据飞轮记录

- v0.1 (M1)
