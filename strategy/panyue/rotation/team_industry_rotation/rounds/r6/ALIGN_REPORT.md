# ALIGN REPORT - TEAM行业轮动三策略复现

> 生成日期: 2026-06-03
> 模式: fund-pool-audit
> Round: r6
> 状态: needs_fund_pool_repair

完整基金池审查见 `FUND_POOL_AUDIT.md`。

## 结论

策略三当前基金池不够严格。原文只明确“研究样本: 公募主动权益基金”, 当前管线用 `fundtypecode in (1101,1103)` 且 `investmenttype=16` 近似, 但基础池仍包含 FOF、养老目标、互认基金等不应直接代表主动权益基金经理股票行业预期的样本。

## 关键证据

| 项目 | 当前结果 |
|---|---:|
| 当前基础池 | 14,049 只 |
| 当前持仓样本 | 1,551,944 行 / 6,996 只基金 |
| FOF 持仓 | 21,659 行 / 338 只基金 |
| 养老目标持仓 | 13,567 行 / 187 只基金 |
| 发起式持仓 | 110,882 行 / 938 只基金 |
| `reportdate > enclearingdate` | 12 行 / 2 只基金 |
| `reportdate > lastoperationdate` | 215 行 / 37 只基金 |
| 主代码重复组 | 0 |

## 建议

下一轮修数据管线:

1. active equity 池增加 `fundnature == 1`, `iffof != 1`, `ifpensiontarget != 1`。
2. 不按 snapshot 剔除所有已清算基金, 避免幸存者偏差; 只做逐期生命周期异常过滤。
3. `ifinitiatingfund == 2` 原文未提, 不默认剔除, 仅做敏感性诊断。
4. 加入主代码重复 DQ, 若出现份额类重复计票再聚合/去重。

## Checkpoint

建议按上述口径进入 r7 data repair。唯一需确认的是: 是否额外剔除发起式基金? 当前建议不剔除。
