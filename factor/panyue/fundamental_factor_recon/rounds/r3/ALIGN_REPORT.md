# ALIGN REPORT — fundamental_factor_recon r3

> generated_at: 2026-06-01T15:12:32+08:00
> updated_at: 2026-06-01T15:27:26+08:00
> mode: full requested
> status: SUPERSEDED_BY_R4_CONSTRUCT
> evidence_round: r2
> reason: 用户已裁决只复现 13 个单因子、不做 strategy; construct skill 按 round_manager 约定新建 r4, 当前 score/backtest/full align 由 r4 承接。
> superseded_by: rounds/r4

## §0 结论

本报告作为 r3 source-first 边界审计保留, 不再作为当前 full align 对象。construct skill 已按 round_manager 约定新建 r4, r4 承接 13 单因子 score/backtest/full align。r2 的 13 个单因子 backtest 产物可读, 但它们不能恢复 standard gate:

1. r3 当前没有 score/backtest 产物; 当前施工轮次为 r4。
2. 2026-06-01 用户裁决: 下一步只复现 13 个单因子, 不做 strategy。因此单因子 MFE、复合因子正交等权复合、中证 500 指数增强组合在 r3 中降级为 out-of-scope 研报背景, 不作为本轮阻塞项。
3. r2 单因子层自身也不是强通过: IC 8/13 within, ICIR 4/13 within, 13/13 leakage audit 为 WARN。
4. 因此 r4 下一步是按单因子-only SPEC 跑 score/backtest, 再做 13 单因子 full align。

**路由**: r4 `/auto-factor-replicate:backtest` → 再跑 13 单因子 full align。`standard` 继续 blocked, 直到 r4 单因子 full align 明确通过。

## §1 Full 前置检查

| 项 | r3 状态 | 判定 |
|---|---|---|
| `rounds/r3/_metadata.json.phases.factor_scores` | `pending` | ❌ |
| `rounds/r3/_metadata.json.phases.backtest_factors` | `pending` | ❌ |
| `rounds/r3/factors/*/factor_quick_check.json` | 不存在 | ❌ |
| `rounds/r3/BACKTEST_REPORT.md` | 不存在 | ❌ |
| r2 可用作审计证据 | r2 factor_scores/backtest_factors = done | ⚠️ 只作撤回审计, 不作 standard gate |

## §2 r2 单因子锚点对账

### §2.1 终态 IC / ICIR

| factor_code | IC 实测 | IC 原文 | IC 偏差 | ICIR 实测 | ICIR 原文 | ICIR 偏差 | leakage |
|---|---:|---:|---:|---:|---:|---:|---|
| RECON_QUART_EP | +0.0920 | 0.069 | +33% | +3.44 | 4.39 | -22% | WARN |
| RECON_QUART_NP_YOY | +0.0521 | 0.055 | -5% | +2.12 | 3.21 | -34% | WARN |
| RECON_EPTTM | +0.0555 | 0.055 | +1% | +2.05 | 2.81 | -27% | WARN |
| RECON_QUART_SP | +0.0519 | 0.041 | +27% | +1.43 | 1.45 | -1% | WARN |
| RECON_QUART_CFP | +0.0440 | 0.027 | +63% | +2.31 | 2.98 | -23% | WARN |
| RECON_BP | +0.0547 | 0.045 | +21% | +1.35 | 1.40 | -4% | WARN |
| RECON_CASH_VAL | +0.0387 | 0.036 | +8% | +1.32 | 1.77 | -25% | WARN |
| RECON_DIV_YIELD_TTM | +0.0362 | 0.042 | -14% | +1.27 | 2.71 | -53% | WARN |
| RECON_CON_EP | +0.0240 | 0.051 | -53% | +0.90 | 2.67 | -66% | WARN |
| RECON_QUART_ROE | +0.0444 | 0.046 | -4% | +1.54 | 2.16 | -29% | WARN |
| RECON_DELTA_ROE | +0.0585 | 0.049 | +19% | +2.92 | 3.61 | -19% | WARN |
| RECON_EPTTM_ZSCORE | +0.0787 | 0.070 | +12% | +3.46 | 3.63 | -5% | WARN |
| RECON_PB_ROE | +0.0809 | 0.076 | +6% | +2.45 | 3.70 | -34% | WARN |

聚合:

| 指标 | 结果 |
|---|---:|
| IC within ±20% | 8/13 |
| IC above +20% | 4/13 |
| IC below -20% | 1/13 |
| ICIR within ±20% | 4/13 |
| ICIR below -20% | 9/13 |
| leakage audit FAIL | 0/13 |
| leakage audit WARN | 13/13 |

### §2.2 中间锚点

| 锚点 | 原文 | r2 实测 | 判定 |
|---|---:|---:|---|
| A1: 回归重构 EPTTM IC 均值 | 0.058 | 0.0555 | ✅ within |
| A2: 回归重构 EPTTM ICIR | 2.18 | 2.05 | ✅ within |
| A3: 回归重构 EPTTM IC 胜率 | 73.81% | 72.32% | ✅ within |
| A5: 单季 EP ↔ PB-ROE 截面相关 | 0.87 | 0.890 | ✅ within |
| A6: 单季 EP ↔ 单季 ROE 截面相关 | 0.85 | 0.789 | ⚠️ below |
| A7: 回归版复合因子 ICIR | 4.32 | 未实现 | out-of-scope for r3 |
| A8: 回归版复合因子 IC 胜率 | 91.07% | 未实现 | out-of-scope for r3 |
| A9: 回归版复合因子月均多头超额 | 1.10% | 未实现 | out-of-scope for r3 |

## §3 源报告边界审计

源 PDF 抽查确认:

| 原文模块 | 原文要求 | r2 覆盖 | 判定 |
|---|---|---|---|
| 13 个回归版基本面因子 | 月度十分组、多空、IC、ICIR、IC 胜率 | 部分覆盖 | ⚠️ ICIR 多数偏低 |
| 单因子 MFE 组合 | 宽基指数增强, 行业 0 暴露, 市值风格约束, 成分股占比, 个股偏离, VWAP, 费用 | 未覆盖 | out-of-scope for r3 |
| 回归版因子相关系数 | 13 因子截面相关系数矩阵 | 部分覆盖两个锚点 | ⚠️ |
| 对称正交后等权复合 | 剔除共线性后复合 | 未实现 | out-of-scope for r3 |
| 复合因子选股能力 | IC 均值、IC 标准差、年化 ICIR、IC 胜率、多头超额、多空收益 | 未实现 | out-of-scope for r3 |
| 中证 500 指数增强组合 | 复合因子构建增强组合, 年度收益/回撤/IR/月胜率 | 未实现 | out-of-scope for r3 |

这是本次撤回的核心原因: 旧 standard 将“单因子层大致有效”误当成“研报复现完成”。按新的 r3 口径, 本轮只声明复现 13 个单因子; 策略/复合内容不再作为 r3 阻塞项, 也不得用 r3 单因子结果冒充完整研报复现。

## §4 SPEC / 实现审计

### §4.1 SPEC 明确缺口

| 缺口 | 影响 | 建议 |
|---|---|---|
| 原文 MFE 组合没有进入 SPEC.6/7/8 的必达门控 | 不影响 r3 单因子复现, 但影响“完整研报复现”表述 | 已按用户裁决列为 r3 out-of-scope; 后续若需要另开 strategy |
| 原文复合因子“对称正交剔除共线性后等权复合”未定义为 factor/strategy artifact | A7-A9 不进入 r3 gate | 已按用户裁决列为 r3 out-of-scope; 后续若需要另开复合因子/策略 SPEC |
| 回测参数用 `benchmark=偏股混合基金指数`, 原文 MFE/增强组合使用宽基指数 | 评价口径错层 | 因子 IC 与 MFE 评价拆开声明 |
| ConEP 滚动净利润公式仍是 `[假设]` | RECON_CON_EP IC -53% | 必须补来源或列为用户决策 |
| DivYieldTTM、Wind/GILD 分红口径差异未做字段级穿透 | 分红因子偏差可能被低估 | 重查 raw FIELD_INDEX 和 matrix md |

### §4.2 代码 / 拟合扫描

| 检查 | 结果 |
|---|---|
| `check_fitting_behavior.py --round r2` | 0 findings |
| `check_impl_details.py` | 数据预处理可能覆盖; 标的筛选、调仓执行、资金管理、评价方式部分覆盖; 参数优化可能遗漏 |
| `formula_diff.py` | 脚本未识别当前 SPEC §4.2 公式表, 输出 `CODE_ONLY` 13 项; 判定为工具格式限制, 不是直接代码偏差证据 |
| `spec_diff.py --round r2` | 成功读取 13 个 r2 标准 artifacts, 但当前 SPEC 预期表不是区间格式, 终态指标需手工对账 |

## §5 per-anchor 偏差审计

| 锚点 | 偏差 | 归因 | 建议 | 优先级 |
|---|---|---|---|---|
| RECON_CON_EP IC / ICIR | IC -53%, ICIR -66% | `[FACTOR_SPEC]` ConEP 滚动公式无原文公式支撑 | 修 SPEC, 不得直接接受 | 高 |
| ICIR 系统性偏低 | 9/13 below -20% | `[EXEC_CONSTRAINT]` 评价口径与原文完整 MFE/复合链路错层 | 修评价边界 | 高 |
| A7-A9 复合因子锚点 | 未实现 | 用户裁决 r3 不做复合/strategy | 保留为后续子项目背景, 不阻塞 r3 | 范围外 |
| MFE / 中证 500 增强组合 | 未实现 | 用户裁决 r3 不做 strategy | 保留为后续子项目背景, 不阻塞 r3 | 范围外 |
| A6 EP↔ROE 相关 | 0.789 vs 0.85 | `[DATA_CONSUME]` 或 `[CALC_LOGIC]` 待查 | 做截面样本穿透 | 中 |
| RECON_QUART_CFP IC | +63% | `[DATA]` 不能直接归为正向改进 | 查 Wind/GILD 字段口径 | 中 |

## §6 下一步路由

`standard` 继续阻塞, 但业务边界已经解决: 用户选择“只复现 13 个单因子, 不做 strategy”。当前施工轮次为 r4。

下一步:

1. r4 已完成 construct CP0-2。
2. 跑 r4 的 13 个单因子 score 与 backtest。
3. 用 r4 产物重跑 full align, 只对 13 个单因子 gate 下结论。
