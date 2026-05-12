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

## 稀疏 OTV 数据处理 (★ 2026-05-12 增补 PIT 注释)

行业归属数据 (gild zx1 / sw1 等 `<src>_cn_eq_stock_industry_*_firstindustrycode`) 在 raw/matrix 层常以**稀疏事件型 OTV** 存储 (只在行业调整事件日有记录, ~21 行/3 年), 这是节省资源的合理设计而非降维误存。直接当 daily Dependency 会让 `quant_core.factor.execute_factor.common_idx` 严重缩水 (e.g. 21 行 ∩ 4000+ 日频行 = 21-34 行), 导致训练截面 OLS 无足够样本。

**消费推荐路径** (按场景选):

| 场景 | Dependency 写法 | 内部转换 |
|------|---------------|---------|
| 行业 dummy 中性化 (本算子典型场景) | `Dependency(field, window=21, as_industry_dummy=True)` | `MatrixAdapter._otv_to_industry_dummy` 把 OTV → dense OOTV one-hot (column=MultiIndex(industry, stock), value=1.0) + reindex+ffill 到日历 |
| 行业 demean (简单分组) | `Dependency(field, window=N, sparse_ffill=True)` | `MatrixAdapter._otv_sparse_ffill_to_calendar` 仅 reindex+ffill, 列结构不变 |

**factor.py 内推荐使用** `as_industry_dummy=True`, 拿到 dense OOTV 后直接做联合 OLS 中性化:

```python
# factor.py calc 内:
industry_dummy_row = data[MAT_ZX1].iloc[-1]  # MultiIndex(industry, stock) → 1.0/NaN
# stack → pivot 转 (stock × industry) one-hot
long = industry_dummy_row.dropna().reset_index()
long.columns = ["industry", "stock", "dummy"]
industry_one_hot = long.pivot_table(index="stock", columns="industry", values="dummy", aggfunc="first").fillna(0.0)
# OLS 联合中性化 (行业 dummies + log_mv): y = α + β·dummies + γ·log_mv + ε, 取 ε 为中性化后信号
```

**PIT 安全**: `_otv_sparse_ffill_to_calendar` 内部 `ffill()` 严格在原 OTV 时序内传播 (t 时点取最近的 ≤ t 行业归属), 不引入 t+1 后调整事件。但**行业代码追溯调整**仍是潜在前视风险 — 若 raw 数据被回填 (如某次历史行业误分类被纠正), ffill 后的"PIT 历史行业"实际是后来视角。这个风险在数据源层面规避, 算子层假设 raw 真实 PIT。

**实战教训**: 详见 `.data/experience/factor/panyue/entries/sparse_otv_consumption.md` (analyst_forecast_bias v1 修复).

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
- 2026-05-12: 增补稀疏 OTV 处理章节 (as_industry_dummy / sparse_ffill Dependency 路径) — 实战 sources: analyst_forecast_bias v1; 关联实验经验 `entries/sparse_otv_consumption.md`
