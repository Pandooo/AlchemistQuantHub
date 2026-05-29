# TTM — 滚动 12 月求和 (Trailing Twelve Months)

## 公式

对季度财务数据, 取最近 4 个季度求和:

$$\text{TTM}(x)_t = \sum_{q \in \text{last\_4\_quarters}(t)} x_q$$

## 描述

财务因子常用变换 — 把季度报表数据转换为过去 4 季度滚动总和, 用于 PE/PS/EPS_TTM 等计算。

## 等价 pandas

```python
# 假设 x 已按公告日 reindex 到日频, 季度数据持平到下一披露日
x_quarterly = x.dropna(how='all').drop_duplicates()  # 季度真值
ttm_quarterly = x_quarterly.rolling(window=4, min_periods=4).sum()
result = sparse_observation_asof_to_calendar(ttm_quarterly, x.index)
```

## 边界条件

- 不足 4 个季度: 返回 NaN
- 跨年度调整 (公司补报): 用最新值覆盖前期
- 季度间报告期口径差异: agent 应在 SPEC 中说明 (如 单季 vs 累计)

## 类型签名

```
TTM(factor: Factor) -> Factor
```

## 用例

- `close * 总股本 / TTM(净利润)`: PE_TTM
- `TTM(营业收入)`: 滚动年化营业收入

## 备注

- M1 仅 markdown 描述; 实际实现需 agent 看公式根据数据形态 (OTV / OOTV / OTIV) 自适应
- 季度日历由对应季度财务 matrix 的 `.md` 元数据声明 (含 enddate 频率 + 配套 PIT anchor)

## 来源 / 数据飞轮记录

- v0.1 (M1)
