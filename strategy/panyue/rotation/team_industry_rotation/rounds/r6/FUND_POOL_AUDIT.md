# FUND POOL AUDIT - TEAM 策略三基金池

> 生成日期: 2026-06-03
> Round: r6
> 范围: 原文基金池约束、Gild 基金基础数据、当前 T 因子管线基金池合理性

## 1. 原文约束

原文第 20-22 页对策略三基金池和映射流程的明确约束:

- 研究对象是“主动权益基金经理预期”。
- 第 21 页写明“研究样本: 公募主动权益基金”。
- 基金每年有 4 个季报、1 个中报、1 个年报; 为避免前视偏差, 使用持仓数据需考虑披露日期。
- 2026Q1 示例: 季报截止披露日期 2026-04-22, 采样时点设为 2026-04-23。
- 基金到行业映射: 只保留 `abs(边际变化) >= 5%` 的调仓记录, 加仓 `delta_w=+1`, 减仓 `delta_w=-1`, 行业因子为 `mean(delta_w * FundScore)`。

全文检索未发现原文要求:

- 剔除发起式基金。
- 剔除成立未满 N 期基金。
- 剔除已清算基金的历史样本。
- 指定只用普通股票型/偏股混合型, 或排除 LOF/定开。

因此“主动权益基金”需要做供应商字段映射, 但发起式/成立年限不能由 agent 自行新增为硬过滤。

## 2. 当前实现口径

当前 `data/pipeline/sources/gild/cn_fund_portfolio/` 使用:

- 基金基础池: `fundtypecode in (1101, 1103)` 且 `investmenttype = 16`。
- 持仓行: `serialnumber <= 10` 且 `investtype in (1, 2)`。
- 权重变化: 本期/上期 `ratioinnv` 差分, 新进按上一期 0, 退出前十大按本期 0。

该口径解决了“股票/混合 + 非指数型”的主约束, 但仍偏宽, 因为它没有排除 FOF、养老目标、互认基金等不应直接代表主动权益基金经理股票预期的样本。

## 3. 当前基金池结构

Gild `cn_fund_basicinfo` 当前总行数: 31,983。

按现有 active equity 条件得到基础池: 14,049 只。

| 维度 | 分布 |
|---|---|
| 运作方式 | 开放式 13,221; 开放式(带固定封闭期) 639; LOF 188; 契约型封闭式 1 |
| 基金性质 | 常规基金 14,017; 互认基金 32 |
| 基金类别 | 混合型 12,768; 股票型 1,281 |
| 是否 FOF | FOF 1,329; 非 FOF 12,720 |
| 是否养老目标 | 养老目标 538; 非养老 13,509; 空 2 |
| 是否发起式 | 发起式 2,195; 非发起式 11,854 |
| 已清算/到期 snapshot | `enclearingdate` 非空 1,884; `expiredate` 非空 2,333 |
| 主代码不一致 | `secucode != maincode` 6,290 |

进入当前管线的前十大持仓样本:

| 指标 | 值 |
|---|---:|
| 持仓行 | 1,551,944 |
| 唯一基金 | 6,996 |
| 报告期 | 2001-12-31 至 2026-03-31 |
| FOF 持仓 | 21,659 行 / 338 只基金 |
| 养老目标持仓 | 13,567 行 / 187 只基金 |
| 发起式持仓 | 110,882 行 / 938 只基金 |
| 主代码不一致持仓 | 1,650 行 / 2 只基金 |
| 已清算基金历史持仓 | 121,415 行 / 1,048 只基金 |

主代码问题的判断:

- 基础表里 `secucode != maincode` 很多, 主要是 C 类/B 类份额。
- 但当前持仓表实际出现的主代码不一致只有 2 只基金, 且按 `(maincode, reportdate, stockcode)` 检查, 重复份额组为 0。
- 因此当前策略三偏差的主因不像是 A/C 份额重复计票, 但后续管线应加入 DQ 断言。

生命周期问题:

- `reportdate < establishmentdate`: 0 行。
- `reportdate > enclearingdate`: 12 行 / 2 只基金。
- `reportdate > lastoperationdate`: 215 行 / 37 只基金。
- 不应按 snapshot 直接剔除所有已清算基金, 否则会引入幸存者偏差; 但应做逐期生命周期 guard, 删除披露期明显超出基金运行期的异常行。

## 4. 语义严格池影响

若把“公募主动权益基金”映射为:

```text
fundtypecode in (1101, 1103)
investmenttype = 16
fundnature = 1            # 常规基金
iffof != 1                # 非 FOF
ifpensiontarget != 1      # 非养老目标
secucode == maincode      # 主份额/主代码
```

基础池从 14,049 只降至 7,049 只, 但进入持仓样本的基金从 6,996 只降至 6,656 只, 持仓行从 1,551,944 降至 1,528,635。最近季度约剔除 165-193 只基金。

该变化不属于小到可忽略的清洗, 足以影响基金 T 因子和行业映射。

## 5. 审计结论

当前基金池 **不够严格**:

- `fundtypecode + investmenttype` 只能近似主动权益, 不能排除 FOF/养老目标/互认基金。
- FOF 和养老目标基金不应直接代表主动权益基金经理对股票行业的预期。
- 发起式基金在原文没有过滤依据, 暂不应默认剔除。
- 已清算基金不能 snapshot 过滤, 否则会幸存者偏差; 只应做逐期生命周期异常过滤。
- 主代码重复不是当前最大问题, 但应加入主代码归一或 DQ 断言。

## 6. 建议修复口径

建议下一轮先修数据管线, 再重建策略三矩阵:

1. 在 `_load_active_equity_funds()` 中增加:
   - `fundnature == 1`
   - `iffof != 1`
   - `ifpensiontarget != 1`
2. 不默认剔除 `ifinitiatingfund == 2`, 只作为敏感性诊断。
3. 对持仓记录 join `establishmentdate / enclearingdate / lastoperationdate`, 增加逐期 lifecycle guard:
   - 保留 `reportdate >= establishmentdate`。
   - 若存在 `enclearingdate` 或 `lastoperationdate`, 删除明显晚于运行期的报告期异常。
4. 对 `maincode` 做 DQ:
   - 计算 `(maincode, reportdate, stockcode)` 的重复基金数。
   - 若重复组 > 0, 对同一主代码同一股票持仓先聚合/去重, 避免份额类重复计票。
5. 重建:
   - `gild_cn_fund_portfolio_quarterly_t_leading_score`
   - `gild_cn_eq_industry_fund_portfolio_quarterly_t_leading_score`
   - 可同步重建 buy_ratio / n_count。

## 7. Checkpoint

需要用户确认的唯一业务口径:

- 是否剔除发起式基金 (`ifinitiatingfund == 2`)?

原文没有该约束, 当前建议是 **不剔除**, 仅做敏感性对照。
