# ALIGN_REPORT — fundamental_factor_recon r14

> 生成日期: 2026-06-02
> 模式: full
> Round: r14
> SPEC 版本: 0.3.0
> 原始来源: 基本面因子的重构 —— 因子选股系列之一〇二 (东方证券, 杨怡玲, 2024-03-21)

本报告按 `agent/skills/factor/align/SKILL.md` 对 r14 从零生成。r14 的核心变化是: A 股财务、估值、行业依赖全面切换到 RiceQuant; GoGoal 仅保留一致预期滚动净利润; backtest 层不再重复 winsorize / zscore; 收益评价使用后复权。

---

## §0 概览

| 项 | 结果 |
|---|---:|
| 因子数 | 13 |
| construct checkpoint | 26 PASS / 0 FAIL / 0 WARN |
| artifact validation | PASS |
| backtest_suspect | false |
| preprocess_duplicate_check | 13/13 PASS |
| leakage_audit | 12 PASS / 1 WARN |
| 原文 IC/ICIR/胜率三项同时 5% 内 | 1/13 |

**本轮判定**: `accepted_with_residual`。13 个因子方向均正确, 无 suspect, 无 leakage FAIL, 标准产物完整; 但多数单因子与原文表格锚点仍存在 5% 以上差距。用户已要求进入标准化, 因此本轮标准化应在 StateIndex / standard metadata 中保留残差解释, 不标记为完全复现原文。

---

## §3 结果差距审查

### §3.1 锚点对齐

`spec_diff.py --round r14` 已运行并生成 `ALIGN_DIFF_<FACTOR_CODE>.md` 与 `spec_diff_report.json`。由于当前 SPEC.8 表格格式未被脚本解析为区间锚点, 本节直接读取各因子 `factor_quick_check.json` 的 `summary.ic` / `summary.icir` 与 `ic.series.values` 计算 IC 胜率, 对照 SPEC.8.2 原文表格。

| factor_code | 原文IC | r14 IC | IC偏差 | 原文ICIR | r14 ICIR | ICIR偏差 | 原文胜率 | r14胜率 | 胜率偏差 | 判定 |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---|
| `RECON_QUART_EP` | 0.069 | 0.0548 | -20.6% | 4.39 | 3.1820 | -27.5% | 92.26% | 83.83% | -8.4pp | accepted_residual |
| `RECON_QUART_NP_YOY` | 0.055 | 0.0367 | -33.3% | 3.21 | 2.4460 | -23.8% | 82.74% | 76.65% | -6.1pp | accepted_residual |
| `RECON_EPTTM` | 0.055 | 0.0423 | -23.1% | 2.81 | 2.2049 | -21.5% | 79.76% | 76.05% | -3.7pp | accepted_residual |
| `RECON_QUART_SP` | 0.041 | 0.0396 | -3.5% | 1.45 | 1.4156 | -2.4% | 63.69% | 62.87% | -0.8pp | within |
| `RECON_QUART_CFP` | 0.027 | 0.0274 | +1.6% | 2.98 | 2.7544 | -7.6% | 80.95% | 76.05% | -4.9pp | accepted_residual |
| `RECON_BP` | 0.045 | 0.0532 | +18.2% | 1.40 | 1.7576 | +25.5% | 60.71% | 67.07% | +6.4pp | accepted_residual |
| `RECON_CASH_VAL` | 0.036 | 0.0383 | +6.4% | 1.77 | 1.9517 | +10.3% | 64.88% | 66.47% | +1.6pp | accepted_residual |
| `RECON_DIV_YIELD_TTM` | 0.042 | 0.0316 | -24.6% | 2.71 | 2.0004 | -26.2% | 79.76% | 71.86% | -7.9pp | accepted_residual |
| `RECON_CON_EP` | 0.051 | 0.0476 | -6.6% | 2.67 | 2.6652 | -0.2% | 80.36% | 73.65% | -6.7pp | accepted_residual |
| `RECON_QUART_ROE` | 0.046 | 0.0253 | -45.0% | 2.16 | 1.1726 | -45.7% | 75.00% | 61.08% | -13.9pp | accepted_residual |
| `RECON_DELTA_ROE` | 0.049 | 0.0268 | -45.3% | 3.61 | 1.8826 | -47.9% | 85.71% | 70.66% | -15.1pp | accepted_residual |
| `RECON_EPTTM_ZSCORE` | 0.070 | 0.0516 | -26.2% | 3.63 | 2.6336 | -27.5% | 88.10% | 77.11% | -11.0pp | accepted_residual |
| `RECON_PB_ROE` | 0.076 | 0.0630 | -17.1% | 3.70 | 3.0653 | -17.2% | 86.90% | 77.84% | -9.1pp | accepted_residual |

### §3.2 数据合约复审

| 维度 | r14 口径 | 审计结论 |
|---|---|---|
| 财务因子 | RiceQuant `cn_cs_factor_financial_1d` 派生 matrix | 已落 raw + matrix; PIT 语义以 RQ `get_factor` 实现为准, 与报告原始供应商可能不同 |
| 估值 / 总市值 | RiceQuant valuation matrix | 已接入策略; 不再消费 GILD 估值 |
| 行业 | RiceQuant `industry_change` event_state matrix | 已接入; 但 RQ 行业标准未完全等同原文中信一级, 属中等残差源 |
| 一致预期 | GoGoal 原生 `consensus_roll.con_np_roll` | 已穿透并修复; `RECON_CON_EP` ICIR 基本贴合原文 |
| 分红 | RiceQuant `dividend_amount_ttm0` | 不再自建公告流 rolling 12M sum, 残差保留 |
| 复权 | `adj_factor_field=ricequant_cn_eq_stock_quote_1d_adj_factor` | 用户裁决后作为 backtest 默认行为 |

### §3.3 显性信息对比

公式层与 SPEC.4 一致; r14 未做为贴指标的公式调参。主要显性差异集中在数据源: 原文使用 Wind / 朝阳永续语境, r14 财务与行业主线已按用户要求切到 RiceQuant。该差异会系统性影响盈利类和 ROE 类因子, 与 §3.1 中 `RECON_QUART_ROE` / `RECON_DELTA_ROE` 残差最大相符。

### §3.4 隐含信息对比

| 隐含决策 | r14 口径 | 判定 |
|---|---|---|
| IC 方法 | rank IC / Spearman | 原文未写 Pearson/Spearman; 保留假设 |
| entry lag | 1 | 与次日建仓/避免同日收益泄露一致 |
| 股票池过滤 | all_market + ST/停牌/上市天数预处理 | AQH standard default; 原文未完全披露 |
| benchmark | 偏股混合基金指数缺字段后 fallback universe equal-weight | 不影响 IC/ICIR; 影响 NAV/相对收益解释 |

### §3.5 偏差归因判定

| 锚点组 | 归因标签 | 证据 |
|---|---|---|
| `RECON_CON_EP` | `[DATA]` / `[EXEC_CONSTRAINT]` | GoGoal 原生 con_np_roll 修复后 ICIR=2.6652, 与原文2.67基本一致; IC/胜率仍低, 可能来自样本池/IC统计窗口 |
| 盈利 / ROE 类 | `[DATA]` | r14 使用 RiceQuant 日频预计算 MRQ/TTM 财务因子, 非自建公告日 PIT 三表; ROE 与 DeltaROE 残差最大 |
| `RECON_DIV_YIELD_TTM` | `[DATA]` | 使用 RiceQuant `dividend_amount_ttm0`, 非公告流 rolling 12M sum |
| NAV / 多头收益 | `[EXEC_CONSTRAINT]` | benchmark fallback 到 universe equal-weight; 原文部分组合收益口径不直接可比 |
| leakage | 无 `[EXEC_LEAKAGE]` | 12 PASS / 1 WARN; WARN 仅为 EPTTM_ZSCORE 起步期空截面 |

### §3.6 per-anchor 决策卡

| 锚点 | 偏差幅度 | 归因标签 | 建议方向 | 优先级 |
|---|---|---|---|---|
| RECON_CON_EP ICIR | 小 | `[DATA]` / `[EXEC_CONSTRAINT]` | 接受; 已达到原文 ICIR 量级 | 中 |
| 财务/ROE 因子 IC | 中到大 | `[DATA]` | 接受残差; 后续若要精确贴原文, 需重建公告日 PIT 财务三表而不是继续调参 | 低/慎重 |
| IC 胜率 | 中 | `[EXEC_CONSTRAINT]` | 接受; 不为胜率调窗口 | 低/慎重 |
| EPTTM_ZSCORE empty_cross_section | 小 | `[DATA_CONSUME]` 起步窗口 | 接受; 244日滚动窗口首期空截面, 非前视 | 低 |

---

## §4 SPEC 审计

### §4.1 跨因子一致性

13 个 `RECON_*` 因子共享同一后处理约束: 因子内部完成 MAD / zscore / size+industry neutralize; backtest 层不再重复 winsorize 或 standardize。`preprocess_duplicate_check` 13/13 PASS。

### §4.2 因子参数与公式对齐

`factor.py` 中 13 个 BaseFactor 子类与 SPEC.4 因子定义一致。r14 的代码变更只替换数据依赖与版本号, 不改变回归残差公式、不改变 PB_ROE 方向、不改变 EPTTM_ZSCORE 244 日窗口。

### §4.3 Backtest 参数与原文/产物对齐

`run_params_from_spec.py --require-valid` 已通过。关键产物参数:

| 参数 | r14 实际 | 来源 |
|---|---|---|
| start / end | 2010-01-01 / 2023-12-31 | p10 |
| universe | all_market | p10 |
| rebalance_period | 20 | p10 月频 + 假设 |
| entry_lag | 1 | 假设; 防同日收益泄露 |
| n_groups | 10 | p10 |
| winsorize_sigma | null | 用户裁决: 因子内部已处理 |
| standardize | none | 用户裁决: 因子内部已处理 |
| adj_factor_field | RiceQuant adj_factor | 用户裁决: 后复权收益为默认 |

### §4.4 数据合约与实现细节

SPEC.5 已更新为 RiceQuant 主线数据合约。GILD 财务/估值/行业不再作为本研究消费源。唯一保留的非 RiceQuant 因子输入是 GoGoal `con_np_roll`, 因为原文一致预期滚动净利润与 GoGoal 原生字段语义最贴近。

### §4.5 参数拟合行为审计

`check_fitting_behavior.py --round r14 --json` 返回 0 findings。r14 没有基于结果差距调整公式、窗口或后处理参数; 前序 r8-r12 的评价域消融已在 SPEC 中标为消融, r14 固化的是用户裁决后的评价域。

### §4.6 依赖报告链审计

本轮未新增依赖报告。历史经验 `cumulative_np_single_quarter_diff.md` 仍适用: 若未来从 RiceQuant 三表累计字段重建单季值, 必须做累计转单季差分; r14 使用 MRQ 预计算字段, 不触发该问题。

---

## §5 引擎合规

| 检查 | 结果 |
|---|---|
| FactorRunner score | PASS |
| run_score_backtest 标准产物 | PASS |
| validate_artifacts | PASS |
| leakage_audit | 12 PASS / 1 WARN |
| standard_low_frequency | 13/13 PASS |
| preprocess duplicate | 13/13 PASS |
| benchmark warning | 存在, 不影响 IC/ICIR |

唯一 leakage WARN: `RECON_EPTTM_ZSCORE` 部分因子日期无有效截面, 来自 244 日滚动窗口起步期; `entry_lag=1`, 不构成前视风险。

---

## §6 经验启示

1. 财务换源后, 不应为贴近原文 IC 调整公式。应先区分“数据源口径残差”和“实现错误”。
2. 原文内已做 winsorize / zscore 时, backtest 层重复处理会改变评价域; r14 已按用户裁决关闭。
3. 复权因子应作为标准回测默认行为; r14 已纳入 `adj_factor_field`。

---

## §7 综合结论

**结论**: r14 可以进入标准化, 但状态必须是 `accepted_with_residual`。

标准化范围: 13 个 `RECON_*` 单因子全部拆散入库。入库后应保留:

- `origin = "research_replication"`
- `validation_status = "accepted_with_residual"`
- 残差说明: RiceQuant 财务/行业/分红口径与原文供应商存在不可消除差异; `RECON_CON_EP` 已基本对齐原文 ICIR; 其余因子方向正确且无前视失败。

下一步路由: `/auto-factor-replicate:standard`。
