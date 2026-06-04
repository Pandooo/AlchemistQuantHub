---
tag: stock_hot_market_denominator
category: failure
severity: high
contributor: panyue
pipeline: auto-strategy-replicate
strategy: team_industry_rotation
round: r10
created_at: 2026-06-04
keywords: [stock_hot, 基金T, 市值占比, Wind, PIT, align]
sources:
  - strategy/research/panyue/rotation/team_industry_rotation/rounds/r10/ALIGN_REPORT.md
  - .data/matrix/wind_cn_eq_industry_fund_portfolio_quarterly_t_leading_score.md
---

# stock_hot_market_denominator

> 导航: [[../SUMMARY|← 经验摘要]] · 相关: [[diagnosis_priority_chain|diagnosis_priority_chain]] · 下游: [[matrix/wind_cn_eq_industry_fund_portfolio_quarterly_t_leading_score|Wind TEAM 行业 T矩阵]]

## 结论

构建基金 T 的 `stock_hot = 持有基金数量占比 - 市值占比` 时, 市值占比分母必须是同截面全市场股票市值总和, 不能因为当前只关心基金持仓而裁剪成“被基金持有过的股票集合”。

## 失败根因

team_industry_rotation r10 的 Wind 初版构建在加载 `wind_cn_eq_stock_valinfo_1d_s_dq_mv` 时传入了持仓股票 universe, 使 `mv_share` 只在持仓股票集合内归一。这个处理不会改变行数和覆盖率, dry-run 看起来正常, 但会改变 stock_hot 的经济语义。

## 修复方式

修复后 `_load_market_value(reportdates)` 不传 universe, 直接加载 Wind 市值全市场列, 再计算全市场 `total_mv`。同时确认 Wind `s_dq_mv` 在样本中等于 `float_a_shr_today * s_dq_close_today`, 可作为流通 A 股市值口径候选。

## 复用建议

遇到“占比 - 市值占比”“相对全市场权重”“benchmark share”这类公式时, 必须先判断分母 universe 是全市场、行业内、策略池内还是当前观测集合。覆盖率、行数和 PIT 校验都不能替代分母 universe 审计。

## 后续限制

本次修复没有解决基金 T 方向相反问题: r10 修复后 A10/A11/A12 仍为 flag, fund alpha_rank_ic 仍为负。后续不能通过反向改符号来凑指标, 必须继续回到原文和 Wind 持仓表语义排查。
