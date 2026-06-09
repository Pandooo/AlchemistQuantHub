---
type: 失败经验
phase: construct → align
strategy: low_vol_dividend_growth
tags: [PIT, 双index, 数据消费, MatrixAdapter, 覆盖率]
created: 2026-05-21
---

# 双 index matrix 手动消费导致 PIT 覆盖率灾难

> 导航: [[../SUMMARY|← 经验摘要]] · [[low_vol_dividend_growth_field_mapping|字段映射]] · [[low_vol_dividend_growth_factor_semantics|因子口径消融]]

## 经验

手写 `df.groupby(level=0).last()` + `resample('D').ffill()` 消费双 index (ann_date, biz_date) 财务 matrix 时, 稀疏公告日的 ffill 不会填充原始行中的 NaN → 每个截面日仅 5 只股票有值 (vs 正确的 1524 只). 这是 r1 年化收益从 18.14% 降至 4.37% 的首要原因 (>80% 贡献).

## 正确做法

- `MatrixAdapter().load_state_panel(name, calendar=...)` — 全日历 PIT 安全展开
- `MatrixAdapter().state_at(name, T)` — 单截面 PIT 查询
- `MatrixAdapter().load_panel(name, ...)` — 行情类 dense 日频 (ann==biz 无 PIT 问题)

## 反模式

```python
# ❌ 错误: 仅对当日公告的股票有值, 其余全 NaN
df = pd.read_parquet(matrix_path)
df = df.groupby(level=0).last()
df = df.resample('D').ffill()

# ❌ 也错误: resample 会保留原始行的 NaN
df = df.groupby(level=0).last()
df = df.sort_index().resample("D").ffill()
```

## 根因分析

双 index matrix 的 level 0 = ann_date (稀疏, 仅公告日有行). `groupby(level=0).last()` 取每个 ann_date 的最新 biz_date 行, 但该行大部分 symbol 为 NaN (仅当日公告的 symbol 有值). `resample('D').ffill()` 向后填充日期, 但**不改变已有行的 NaN** → 覆盖率始终极低.
