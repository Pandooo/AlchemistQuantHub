---
type: 方法经验
phase: align
strategy: legacy_single_factors_daily
tags: [PIT, RQ, Wind, 财务因子, manual_accept_exceptions]
created: 2026-06-06
---

# 旧版基础因子财务对齐以 RQ PIT 为准

> 导航: [[../SUMMARY|← 经验摘要]] · [[../../../INDEX|经验总索引]]
> 上游: [[../../../../raw/ricequant/cn_cs_fin/README|RQ 财务 PIT raw]] · [[../../../../raw/wind/cn_eq_stock_fininfo/README|Wind 财务 raw 限制]]
> 下游: [[../../../../matrix/ricequant_cn_eq_stock_fin_is_all_net_profit_deduct_non_recurring_pnl|RQ 扣非净利润 matrix]] · [[../../../../matrix/wind_cn_eq_stock_fininfo_is_q_net_profit_after_ded_nr_lp|Wind 单季扣非净利润 matrix]]

## 经验

复现旧版基础因子时，财务公式的事实源是旧 Python/R 脚本，正式数据源是 RQ PIT raw-state matrix。Wind 财务可以用于字段口径和旧样本异常点对照，但不能作为正确数据源；Wind raw 会把更正报告压进历史快照，`ann_dt` 可能仍是原始年报日期，`actual_ann_dt` 才暴露更正实际日期，无法恢复更正前版本。

因此，若公式经旧脚本、RQ/Gild/Wind 三源对照确认正确，但 RQ PIT 因供应商历史版本、legacy 可见性或旧 MKT 自算快照差异导致 Pearson 低于放行阈值，应在 align 层登记 `manual_accept_exceptions` 或 `manual_accept_overrides`。破格只改变验收状态为 `ACCEPTED_EXCEPTION`，不改 `score_*.parquet`、不改因子公式、不改正式数据源优先级。

## 财务 PIT 处理顺序

1. `ann_date <= T` 做可见性截断。
2. 按 `biz_date` 优先排序，同一 `biz_date` 内按 `ann_date` 排序。
3. 同一 `biz_date` 内用历史公告版本对字段做前向填充，再保留该报告期最后可见版本。
4. 多字段指标必须在同一 `biz_date` 成组对齐；如果当前报告期字段组不完整，回退到上一完整报告期，不能把新报告期分子与旧报告期分母混拼。

## 验收规则

- 默认 Pearson 阈值为 `0.90`。
- 旧 MKT 估值自算相关因子阈值为 `0.80`。
- 基金/QFII 相关因子阈值为 `0.70`。
- 公式正确但 RQ 与 legacy 样本因数据版本差异不达标时，登记人工破格；每条破格必须写 `scope/dates/symbols/reason/evidence/accept_type`。

## 反模式

- 为追旧样本把 RQ PIT 财务公式切回 Wind 财务快照。
- 因某个字段更新就让多字段指标切到新报告期，导致分子和分母跨报告期混拼。
- 在因子公式里剔除异常点或硬编码 symbol/date；异常点只能在验收报告中解释。
