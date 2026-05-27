# 数据分支路由

> 物理因子按数据来源自动路由到不同分支, 影响评估参数和 SPEC 中的 `category` 字段。

## 三大分支

| 分支 | 代码 | 数据频率 | 前向收益期 |
|------|------|---------|----------|
| 量价日频 | `pv` | 日频 | T+1 日 |
| 基本面 | `fd` | 月频/季频 | T+1 月 (约 21 日) |
| 分析师预期 | `ae` | 月频 | T+1 月 |

## 分支判定规则

由 physics-extract §1.2 金融映射步骤自动判定:

| 数据依赖 | 分支 | matrix 来源 |
|---------|------|------------|
| 仅 OHLCV + 成交量 + 换手率 | `pv` | `MatrixAdapter.get_matrix(T=截面日期)` — 行情 matrix |
| 财务报表 (利润表/资产负债表/现金流) | `fd` | `MatrixAdapter.get_matrix(T=截面日期)` — 财报 matrix (MultiIndex: ann_date × biz_date) |
| 分析师一致预期 / 盈利修正 | `ae` | `MatrixAdapter.get_matrix(T=截面日期)` — 分析师 matrix |
| 混合 (量价 + 基本面) | 按主信号判定 | 主信号 Dependency 决定分支 |

## 各分支评估参数差异

| 参数 | pv (日频) | fd (月频) | ae (月频) |
|------|----------|----------|----------|
| IC 序列粒度 | 日 | 月 | 月 |
| ICIR 门槛 (standard) | ≥ 1.5 | ≥ 1.0 | ≥ 1.0 |
| Mono 门槛 (standard) | ≥ 0.8 | ≥ 0.85 | ≥ 0.85 |
| 覆盖度门槛 | ≥ 80% | ≥ 60% | ≥ 60% |
| Lag 鲁棒性 | 不要求 | 必须 | 必须 |

## AQH 数据消费规则

所有数据消费走 `quant_core.data.adapter.MatrixAdapter` (P3 — matrix 是唯一消费入口):

- 行情: `MatrixAdapter.get_matrix("行情matrix名", T=截面日期)`
- 财报: 自动 PIT 切片 (ann_date ≤ T, groupby biz_date.last)
- 缺 matrix → 路由到 `/auto-data:matrix-build` 构建

factor.py 内只通过 `Dependency(field, window)` 声明数据依赖, 不直接 import MatrixAdapter。
