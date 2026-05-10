# DEBUG REPORT — {strategy_name}

> 生成日期: {date}
> 轮次: r{N}
> SPEC 版本: v{X}
> 样本池: 最新 {pool_pct}% ({pool_start} ~ {pool_end})

## 总评

置信度: XX/100
通过: X/7 层
信任域覆盖: 因子计算层 ✓/✗ | 组合构建层 ✓/✗

## L1: 静态分析 (含 代码组件依赖链)

状态: PASS/FAIL
发现: N 个风险项 (策略代码: M, quant_core 依赖: K)

| # | 文件:行号 | 风险模式 | 严重性 | 说明 |
|---|----------|---------|--------|------|
| 1 | {file:line} | {pattern} | 高/中/低 | {detail} |

## L2: 截断测试 (20% 窗口)

状态: PASS/FAIL
窗口: {pool_start} ~ {pool_end}

| 截断档位 | 重叠期匹配率 | 最大偏差 | 判定 |
|---------|-------------|---------|------|
| 50% | {match_rate} | {max_diff} | PASS/FAIL |
| 70% | {match_rate} | {max_diff} | PASS/FAIL |
| 90% | {match_rate} | {max_diff} | PASS/FAIL |

## L3: 时间戳审计

状态: PASS/FAIL
检查 merge/join: {N} 处

| # | 文件:行号 | 左表时间 | 右表时间 | 判定 |
|---|----------|---------|---------|------|
| 1 | {file:line} | {left_ts} | {right_ts} | PASS/FAIL |

## L4: 合成基准 (20% 窗口)

状态: PASS/FAIL/SKIPPED
窗口: {pool_start} ~ {pool_end}

| 基准 | 收益率 | 说明 |
|------|-------|------|
| 随机基准 (50组均值) | {random_mean} ± {random_std} | 下界 |
| 前移基准 | {forward_perf} | 上界 |
| **实际表现** | **{actual_perf}** | 应介于上下界之间 |

判定: {within/above/below} 合理区间

{因子策略补充: 分层净值基准结果}

## L5: 经济合理性 (含分组单调性质量)

状态: PASS/FAIL/SUSPECT

### 基础检查

| 检查项 | 实际值 | 合理范围 | 判定 |
|--------|-------|---------|------|
| 换手频率 | {value} | {range} | PASS/FAIL |
| 波动率响应 | {value} | {range} | PASS/FAIL |
| 仓位自相关 | {value} | {range} | PASS/FAIL |

### 极端指标检查

| 指标 | 实际值 | 阈值 | 判定 |
|------|-------|------|------|
| rank_ic_mean | {value} | >10% | PASS/SUSPECT |
| rank_icir | {value} | >2.5 | PASS/SUSPECT |
| ls_annual | {value} | >25% | PASS/SUSPECT |
| ls_sharpe | {value} | >3.0 | PASS/SUSPECT |
| ls_calmar | {value} | >3.0 | PASS/SUSPECT |
| long_annual | {value} | >30% | PASS/SUSPECT |
| ic_cumulative_slope | {value} | >0.50 | PASS/SUSPECT |

{因子策略补充: 分组单调性表}

## L6: 增量一致性 (20% 窗口)

状态: PASS/FAIL/SKIPPED
窗口: {pool_start} ~ {pool_end}
抽样点: {N}

| # | 时间点 | T_n 信号值 | T_n+1 信号值 | 差异 | 判定 |
|---|--------|-----------|-------------|------|------|
| 1 | {date} | {val_n} | {val_n1} | {diff} | PASS/FAIL |

子区间一致性: {N} 个子区间, {pass_count}/{total} PASS

## L7: 组合构建层审计 (因子策略)

状态: PASS/FAIL/N/A

| 检查项 | 结果 | 说明 |
|--------|------|------|
| T+1 执行验证 | PASS/FAIL | 换仓日分组变化是否 T+1 生效 |
| 持仓-因子时序对齐 | PASS/FAIL | 持仓是否只依赖已知因子值 |

{违规详情}
