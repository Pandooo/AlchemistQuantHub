# INDUSTRY_NEUTRALIZE — 行业中性化

## 公式

$$\text{IN}(x_{i,t}, \text{ind}_{i,t}) = x_{i,t} - \frac{1}{|G_{ind,t}|} \sum_{j \in G_{ind,t}} x_{j,t}$$

其中 $G_{ind,t}$ = 在 t 时刻行业 ind 的所有股票集合。

## 描述

横截面算子: 同一时点同一行业内, 减去行业均值, 消除行业暴露。

## 等价 pandas

```python
# 假设 x 是 Series[symbol], ind 是 Series[symbol] → 行业代码
x.groupby(ind).transform(lambda g: g - g.mean())

# 或显式:
industry_mean = x.groupby(ind).transform('mean')
x_neutral = x - industry_mean
```

## 边界条件

- 单个行业内只有一只股票: 该股票变 0
- 行业代码为 NaN 的股票: 跳过 (不参与中性化, 保留原值)
- 时变行业 (M1+): 用 OOTV matrix `<src>_cn_eq_index_members_*` 取每日行业归属

## 类型签名

```
INDUSTRY_NEUTRALIZE(factor: Factor, *, industry: str = 'sw_l1') -> Factor
```

`industry` 候选: `sw_l1` / `sw_l2` / `sw_l3` / `cs_l1` / `gics_l1` / ...

## 用例

- `INDUSTRY_NEUTRALIZE(pb_ratio)`: 行业内估值因子 (剔除"低估值=金融"的偏向)
- `INDUSTRY_NEUTRALIZE(RANK(momentum))`: 行业中性化排序
- 多个中性化叠加: `MARKET_CAP_NEUTRALIZE(INDUSTRY_NEUTRALIZE(x))`

## 注意

- 必须在每个交易日内独立做 (不能跨期)
- 大类行业 (SW L1) 28 个, 子类 L2/L3 数量更多, 子类内股票少时中性化效果有限

## 来源 / 数据飞轮记录

- v0.1 (M0): 初始 (借鉴米筐 RQFactor 同名)
- M1+: 时变行业归属支持
