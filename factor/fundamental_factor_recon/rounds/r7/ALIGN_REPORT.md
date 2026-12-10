# ALIGN_REPORT — fundamental_factor_recon r7

> 生成日期: 2026-06-02T10:56:43
> 模式: full
> 审计模式: 标准增强审计清单 (A/B/C/D 主进程复审; 未 spawn subagent)
> Round: r7
> SPEC 版本: active r7
> 原始来源: 基本面因子的重构 —— 因子选股系列之一〇二 (东方证券, 杨怡玲, 2024-03-21)

> 本报告按新版 `agent/skills/factor/align/SKILL.md` 从零生成。r7 是局部 round, 只重跑唯一失败因子 `RECON_CON_EP`; 因此 §3 只对本轮存在标准产物的 `RECON_CON_EP` 做 full align。

---

## §0 概览

**锚点对账聚合**:

| 项 | 数 |
|---|---:|
| 终态指标锚点总数 (§3.1.1) | 3 |
| 中间产物锚点总数 (§3.1.2) | 0 |
| ✅ within | 0 |
| ⬆️ above | 0 |
| ⬇️ below | 3 |
| ❌ flag (方向反/严重偏差) | 0 |
| ⚠️ unmatched (需手工) | 0 |

**优化建议聚合**:

| 优先级 | 项 |
|---|---:|
| [高] | 0 |
| [中] | 1 |
| [低/慎重] | 2 |

**本轮判定**: GoGoal 原生 `con_np_roll` 数据门已经修复, r7 仍低于原文 IC / ICIR / IC 胜率锚点, 但较 r6 明显收敛。当前不建议 standard; 下一轮应审计评价域, 不应为贴指标调参。

---

## §3 结果差距审查

### §3.1 锚点对齐 (结果对账)

#### §3.1.1 终态指标锚点对账

`spec_diff.py --round r7` 已运行, 但当前脚本没有 factor filter, 对 r7 这种局部 round 会误要求 13 个因子产物并在缺 `RECON_QUART_EP` 等 12 个因子时退出。故本节按新版 skill 的同一指标定义, 直接读取 r7 标准产物:

- `rounds/r7/factors/RECON_CON_EP/backtest_row.json`
- `rounds/r7/factors/RECON_CON_EP/factor_quick_check.json`
- `rounds/r7/factors/RECON_CON_EP/ic_series.parquet`

| 锚点 | 原文/SPEC 值 | r7 实际 | 偏差 | 判定 |
|---|---:|---:|---:|---|
| IC mean (20d) | 0.0510 | 0.0426 | -16.5% | ⬇️ below |
| ICIR (20d) | 2.6700 | 2.3932 | -10.4% | ⬇️ below |
| IC 胜率 | 80.36% | 74.25% | -7.6% | ⬇️ below |

辅助结果:

| 指标 | r7 实际 | 说明 |
|---|---:|---|
| 多头年化 | 5.90% | 原文表24给月均多头超额 0.70%, 本引擎为全市场等权 benchmark fallback, 不直接判定 |
| 多头相对年化 | 10.45% | `warnings.json` 提示 benchmark 无 field, 使用 universe equal-weight fallback |
| long-short cumulative | 4.0307 | 标准产物 `long_method_summary.parquet` |
| suspect | false | `backtest_row.json` |

#### §3.1.2 中间产物锚点对账

`RECON_CON_EP` 的 SPEC.8 主锚点为表24的 IC / ICIR / IC胜率; 原文 p35-36 未给本因子的单期回归 beta / R2 / t 值。A1-A6 是全因子辅助锚点, r7 局部 round 不适用。本节无 unmatched 中间锚点。

### §3.2 数据合约复审

| 检查项 | SPEC 数据源 | 原文数据源 | 口径差异 | 偏差影响方向 | 判定 |
|---|---|---|---|---|---|
| 一致预期滚动净利润 | GoGoal `consensus_roll.con_np_roll` | Wind / 朝阳永续 | r7 已使用朝阳永续原生滚动字段; 不再是 FY0/FY1 手工重建 | 应提升 | 数据已修复 |
| raw 覆盖 | `.data/raw/gogoal/consensus_roll/{2006..2026}.parquet` | 未披露明细 | 覆盖 2006-01-04 ~ 2026-06-01, 满足 2010-2023 | 无截断 | PASS |
| matrix 消费 | `Dependency("gogoal_cn_eq_stock_consensus_roll_1d_con_np_roll", window=1)` | T 日一致预期滚动净利润 | 通过 FactorRunner / MatrixAdapter PIT 消费, 非手工 groupby/ffill | 排除 PIT 消费 bug | PASS |
| 股票池 | all_market + ST/停牌/上市天数预处理 | 原文仅写全市场/月度十分组, 未披露 ST/停牌/上市天数 | 可能影响 IC 胜率和 IC 均值 | 方向不确定 | 待评价域审计 |
| 收益/评价口径 | close, `adj_factor_field=None`, benchmark fallback | 原文 MFE 使用次日 VWAP, 单因子 IC 未披露收益价格 | 影响多头/相对收益, 不直接影响 IC | IC 不相关; NAV 相关 | 待评价域审计 |

**数据层结论**: GoGoal 原生数据缺口已经闭合。剩余 IC/ICIR 差距不能再简单归因于缺 `con_np_roll` 全历史, 更可能来自样本池、IC 计算口径、调仓日和收益窗口等评价域差异。

### §3.3 显性信息对比

| SPEC 环节 | SPEC 描述 | 原文描述 | 原文位置 | 等价性 | 影响方向 | 影响量级 |
|---|---|---|---|---|---|---|
| 因子公式 | `slog(Con_np_roll) = beta * ln(MV) + alpha + epsilon` | `ln(Con_np_roll) = beta * ln(MV) + alpha + epsilon` | p35 | 基本等价; slog 对负值更稳健 | 通常小 | 低 |
| 因子后处理 | 残差去极值 -> 标准化 -> 市值行业中性化 -> 去极值 -> 标准化 | 图10写残差后继续市值行业中性化处理 | p10 | 等价; MAD/ZScore/WLS为假设细化 | 方向不确定 | 中 |
| 回测区间 | 2010-01-01 ~ 2023-12-31 | 2010-2023年 | p10 | 等价 | 无 | 低 |
| 调仓/IC频率 | `rebalance_period=20`, 月末最后交易日 | 月频, 月度 IC | p10 | 近似, 但原文未说明固定20D还是自然月末 | 方向不确定 | 中 |
| 预处理重复裁决 | backtest 层 no-op, 因子内部完成 | 图10把标准化/中性化放在因子构造内 | p10 | 等价 | 排除重复处理压低/抬高 | 低 |

**显性层结论**: r7 的公式和数据输入已与原文最贴合; 剩余最大显性不确定性是月频评价如何落到交易日和 IC 统计窗口。

### §3.4 隐含信息对比

| 隐含决策 | 来源 | 当前假设 | 原文间接线索 | 判定 |
|---|---|---|---|---|
| `ic_method=Spearman` | [假设] | rank IC | 原文只写月度 IC, 未说 Pearson/Spearman | ⚠️ 存疑 |
| `entry_lag=1` | [假设] | T 日信号次日进入收益窗口 | 原文单因子 IC 未写建仓延迟; MFE 背景写第二天 VWAP | ✅ 合理但需标假设 |
| `fuzzy_rebalance_start=false` | [假设] | 固定月末起点 | 原文只写月频 | ⚠️ 存疑 |
| `exclude_st=true / exclude_suspended=true / min_listing_days=60` | AQH standard default | 回测预处理剔除 ST/停牌/新股 | 原文未披露筛选规则 | ⚠️ 存疑 |
| `adj_factor_field=None` | [假设] | 不复权收益评价 | 原文未披露单因子收益价格; MFE 写 VWAP | ⚠️ 仅影响收益图和多头收益 |

**隐含层结论**: 不建议改因子公式。若要继续逼近原文, 应将上述评价域假设做 A/B 消融, 且每个消融需先写入 SPEC.7 变体说明。

### §3.5 偏差归因判定

| 锚点 | 关键证据 | 定向检查位置 | 归因标签 | 说明 |
|---|---|---|---|---|
| IC mean | leakage PASS; GoGoal native 后 r6 0.0399 -> r7 0.0426, 但仍低 16.5% | `factor.py:293-304`, matrix md, `ic_series.parquet` | `[EXEC_CONSTRAINT]` / `[UNKNOWN]` | 数据消费已修, 剩余更像评价域; 当前证据不足以锁定具体参数 |
| ICIR | leakage PASS; r6 2.05 -> r7 2.39, 仍低 10.4% | `preprocess_lineage.json`, `params.json` | `[EXEC_CONSTRAINT]` / `[UNKNOWN]` | backtest 不再重复标准化, 但 IC统计窗口/调仓日仍可能不同 |
| IC 胜率 | r7 74.25% vs 原文 80.36%, 较 r6 71.86%提升 | `ic_series.parquet` | `[EXEC_CONSTRAINT]` / `[UNKNOWN]` | 胜率对样本池、月度窗口和 IC 方法敏感 |

**归因结论**: 3 个超界锚点均完成一阶归因: 数据门已修, 但评价域仍未闭合。当前没有 `[EXEC_LEAKAGE]`、`[DATA_CONSUME]` 或 `[CALC_LOGIC]` 的高置信证据。

### §3.6 per-anchor 决策卡

#### 锚点 1: IC mean

- **偏差**: -16.5% (原文 0.0510 / 实际 0.0426)
- **偏差幅度**: 中 (±10-30%)
- **归因标签**: `[EXEC_CONSTRAINT]` / `[UNKNOWN]`
- **归因证据**:
  - §3.2 数据合约: GoGoal 原生 `con_np_roll` 已导入并通过 matrix PIT 消费。
  - §3.3 显性对比: 公式等价; 月频评价落地仍是近似。
  - §3.4 隐含: Spearman/Pearson、固定20D/月末交易日、样本池过滤均为假设。
  - §3.5 代码: `ReconConEPFactor` 只取 MV 与 GoGoal con_np_roll 做回归残差, 未见方向或字段错误。
- **建议方向**: 慎重优化; 先审计评价域, 不改因子公式。
- **优先级**: [中]

#### 锚点 2: ICIR

- **偏差**: -10.4% (原文 2.6700 / 实际 2.3932)
- **偏差幅度**: 中 (临界)
- **归因标签**: `[EXEC_CONSTRAINT]` / `[UNKNOWN]`
- **归因证据**:
  - §3.2 数据合约: 从 r5/r6/r7 的收敛可见数据口径确实贡献大部分改善。
  - §4.3 参数三方对齐: 产物与 SPEC.7 一致, 无需因参数不一致重跑。
  - §4.5 拟合审计: 未命中可疑拟合行为。
- **建议方向**: 接受为当前评价域 warning; 若继续迭代, 只做原文支持的评价域消融。
- **优先级**: [低/慎重]

#### 锚点 3: IC 胜率

- **偏差**: -7.6% (原文 80.36% / 实际 74.25%)
- **偏差幅度**: 小 (±10%)
- **归因标签**: `[EXEC_CONSTRAINT]` / `[UNKNOWN]`
- **归因证据**:
  - r7 胜率较 r6 从 71.86% 提升到 74.25%, 与数据修复方向一致。
  - 原文只列月度 IC 胜率, 未披露 IC 方法、起始月、缺失样本处理。
- **建议方向**: 低优先级评价域复核; 不单独为了胜率改公式。
- **优先级**: [低/慎重]

#### 优化建议汇总

| 建议 | 优先级 | 涉及锚点 |
|---|---|---|
| 建立 r8 evaluation-domain 消融计划: Pearson/Spearman、自然月末/固定20D、ST/停牌/上市天数过滤、close/VWAP/复权收益口径 | [中] | IC, ICIR, IC 胜率 |
| 不再替换一致预期滚动净利润字段; GoGoal native `con_np_roll` 已是当前最贴原文口径 | [低/慎重] | IC, ICIR |
| 不为贴近 0.051 / 2.67 反向调整 MAD倍数、WLS/OLS 或 winsorize/zscore 顺序 | [低/慎重] | 全部 |

---

## §4 SPEC 审计

### §4.0 标准增强审计分工

| 组 | subagent | 输入重点 | 本次结论 |
|---|---|---|---|
| A | `quant-spec-auditor` | `SPEC.1` / `SPEC.2` / `SPEC.9` | 主进程按 A 组清单复审: 来源、经济逻辑、前视清单与原文 p10/p35 一致; r7 GoGoal PIT 声明已补 |
| B | `quant-spec-auditor` | `SPEC.3` / `SPEC.4` / `SPEC.6` + factor.py | 主进程按 B 组清单复审: `RECON_CON_EP` 公式/依赖与 SPEC.4.5 一致; 13 因子声明仍匹配 factor.py |
| C | `quant-spec-auditor` | `SPEC.5` / `SPEC.7` / `SPEC.8` + backtest 产物 | 主进程按 C 组清单复审: 参数产物一致, r7 终态锚点 below |
| D | `dependency-report-auditor` | `SPEC.1` 依赖报告链 + SPEC 全文 | SPEC.1 明确无直接依赖报告; D 组无漏报链条 |

**主进程综合复审**: 已抽取 PDF p10、p35、p36。p10 确认月频、2010-2023、月度十分组、月度IC/ICIR/IC胜率; p35 表24确认 `RECON_CON_EP` 回归版 IC=0.051、ICIR=2.67、IC胜率=80.36%、月均多头超额=0.70%、月均多空收益=1.06%。

### §4.1 跨因子 / 因子集一致性

| 共享组件 | 同族因子值 | 本因子值 | 是否一致 | 判定 |
|---|---|---|---|---|
| slog 变换 | `sign(x)*ln(abs(x)+1)` | 同 | 是 | ✅ |
| 残差后处理 | MAD -> zscore -> size/industry neutralize -> MAD -> zscore | 同 | 是 | ✅ |
| 行业映射 | 中信一级 | 中信一级 | 是 | ✅ |
| backtest 二次预处理 | no-op | no-op | 是 | ✅ |

| factor_code | origin | SPEC.6 声明 | factor.py 实际 | 判定 |
|---|---|---|---|---|
| RECON_CON_EP | research_replication | `ReconConEPFactor`, 一致预期滚动净利润对总市值回归残差 | 类存在, `version=0.2.2`, dependency 指向 GoGoal native matrix | ✅ |

### §4.2 因子参数与公式对齐

| 参数 | SPEC 值 | 原文值 | 原文位置 | 状态 | 备注 |
|---|---|---|---|---|---|
| ConEP A | GoGoal native `con_np_roll` | `Con_np_roll` | p35 | ✅ | 原文写分析师一致预期滚动净利润; r7 字段语义最贴合 |
| ConEP B | `MV` 总市值 | `MV` | p35 | ✅ | 使用 `gild_cn_eq_stock_valuation_1d_totalmv` |
| 回归形式 | slog(A) ~ ln(MV) | ln(Con_np_roll) ~ ln(MV) | p35 | ❓ | slog 是统一框架对负值/零值的稳健处理; 对正值近似 ln |
| 后处理 | 因子内部完成去极值/标准化/中性化 | 图10残差后中性化 | p10 | ❓ | MAD/ZScore/WLS 为 SPEC 假设细化 |
| backtest 层处理 | 不再 winsorize/zscore/rank_pct | 原文把处理放在因子构造流程 | p10 图10 | ✅ | 用户已裁决, r7 产物 PASS |

**对齐结论**: `RECON_CON_EP` 公式与当前 SPEC 一致; 原文未披露的 MAD/ZScore/WLS 仍保留为假设, 不应为贴指标改动。

### §4.3 Backtest 参数与原文/产物对齐

`run_params_from_spec.py --require-valid` 已通过。产物 `score_params.json` / `params.json` / `runtime_inputs.json` 与 SPEC.7 一致。

#### A. score 参数

| 参数 | 原文口径 | SPEC.7 值 | 实际产物值 | 来源标注 | 判定 | 处理 |
|---|---|---|---|---|---|---|
| start | 2010-2023 | 2010-01-01 | 2010-01-01 | 📖 p10 | ✅ | 接受 |
| end | 2010-2023 | 2023-12-31 | 2023-12-31 | 📖 p10 | ✅ | 接受 |
| universe / ids | 全市场隐含 | all_market / [] | all_market / [] | 📖 p10 | ✅ | 接受 |
| close_field | 原文未披露 | ricequant close | ricequant close | SPEC.5 | ✅ | 仅用于收益评价 |
| adj_factor_field | 原文未披露 | None | None | [假设] | ⚠️ | 收益口径待评价域审计 |

#### B. Backtest 参数

| 参数 | 原文口径 | SPEC.7 值 | 实际产物值 | 来源标注 | 判定 | 处理 |
|---|---|---:|---:|---|---|---|
| rebalance_period | 月频 / 月度 IC | 20 | 20 | 📖 p10; [假设] | ⚠️ | 可做自然月末消融 |
| entry_lag | 单因子 IC 未披露; MFE 次日VWAP | 1 | 1 | [假设] | ✅ | 接受 |
| n_groups | 十分组 | 10 | 10 | 📖 p10 | ✅ | 接受 |
| direction | 高值做多 | high | high | SPEC.4 | ✅ | 接受 |
| benchmark | 偏股混合基金指数 | 偏股混合基金指数 | fallback equal-weight | SPEC.7 / warnings | ⚠️ | 只影响相对收益解释 |
| universe preprocess | 原文未披露 | exclude ST/suspended, min_listing_days=60 | 同 | AQH default | ⚠️ | 可做评价域消融 |
| winsorize_sigma | 因子内部处理 | None | None | 用户裁决 | ✅ | 接受 |
| standardize | 因子内部处理 | none | none | 用户裁决 | ✅ | 接受 |
| neutralize_industry | 因子内部处理 | false | false | SPEC.4 | ✅ | 接受 |

#### C. 截面处理阶段审计

| 操作 | factor post_process | backtest preprocess | 处理域/样本池 | 是否重复 | 判定 | 处理 |
|---|---|---|---|---|---|---|
| winsorize | `winsorize_mad_1`, `winsorize_mad_2` | `winsorize_sigma=null` | 因子定义域 vs 评价域 | 否 | ✅ | 接受 |
| standardize | `zscore_1`, `zscore_2` | `standardize=none` | 因子定义域 vs 评价域 | 否 | ✅ | 接受 |
| neutralize | size OLS + industry demean | `neutralize_industry=false`, `neutralize_size=false` | 因子定义域 vs 评价域 | 否 | ✅ | 接受 |

**阶段结论**: r7 已消除 r4 的 duplicate preprocess WARN。Backtest 层只做 eligibility/universe 预处理、分组、IC/NAV 评价。

#### D. 参数一致性结论

| 项 | 数量 |
|---|---:|
| ✅ 原文/SPEC/产物一致 | 13 |
| ⚠️ 原文模糊但 SPEC 已标假设 | 5 |
| ❌ SPEC.7 与原文冲突 | 0 |
| ❌ 产物与 SPEC.7 冲突 | 0 |

**处理结论**: 无需因参数不一致重跑。若继续迭代, 应先把评价域消融写成 SPEC.7 变体, 再建 r8 重跑。

### §4.4 数据合约与实现细节

| 维度 | 原文描述 | SPEC 覆盖情况 | 遗漏影响 |
|---|---|---|---|
| 数据预处理 | 图10: 对数化、填充缺失、去极值、残差后标准化/中性化 | 已覆盖; 方法细节 MAD/ZScore/WLS 为假设 | 中 |
| 参数优化 | 原文无参数搜索 | 不适用 | 低 |
| 标的筛选 | 原文未披露 ST/停牌/上市天数 | SPEC.5/7 有 AQH 默认预处理 | 中 |
| 调仓与执行 | 月频; MFE 背景为次日VWAP | 单因子评价用 close + entry_lag=1 | 中 |
| 资金管理 | MFE 组合约束为背景; 本轮不做 strategy | 已裁决 out-of-scope | 低 |
| 评价方式 | 月度十分组、多空净值、IC、ICIR、IC胜率 | 已覆盖; benchmark fallback 影响相对收益 | 中 |
| 数据过滤 mask | 原文未披露 | factor calc 无 masks; backtest eligibility 剔 ST/停牌/上市天数 | 中 |

**补充建议**: SPEC.7 可补一个 `evaluation_domain_variants` 表, 明确 r8 可审计但不得直接入 standard 的消融项。

### §4.5 参数拟合行为审计

`check_fitting_behavior.py --round r7 --json` 返回 `total=0`, 无拟合命中。

#### A. SPEC 参数来源可追溯性

| 参数 | SPEC 来源页 | 原文位置确认 | 判定 | 备注 |
|---|---|---|---|---|
| backtest_start/end | p10 | PDF p10 | ✅ | 与原文一致 |
| n_groups | p10 | PDF p10 | ✅ | 十分组 |
| ConEP formula | p35 | PDF p35 | ✅ | 表24同页 |
| IC/ICIR/IC胜率 | p35 表24 | PDF p35 | ✅ | r7 主锚点 |
| MAD/ZScore/WLS | [假设] | 原文只写去极值/标准化/市值行业中性化 | ✅ | 透明假设, 非拟合 |

#### B. 代码参数与 SPEC 一致性

| 代码位置 | 硬编码常量 | 是否在 SPEC 词汇表 | 是否一致 | 判定 |
|---|---|---|---|---|
| `factor.py:293-304` | GoGoal native matrix 名 | 是 | 是 | ✅ |
| `factor.py:_POST` | MAD/ZScore/size/industry 后处理 | 是 | 是 | ✅ |

#### C. 扫描/拟合类 API 使用

| 位置 | 证据片段 | 原文是否授权 | 判定 |
|---|---|---|---|
| research dir | 无参数扫描 / 网格搜索 / 指标导向调参命中 | 不适用 | ✅ |

#### D. 拟合意图话术

| 来源 | 位置 | 证据 | 风险 | 判定 |
|---|---|---|---|---|
| SPEC / r7 | 无命中 | 本轮是数据血缘修复, 不是按指标改参数 | 低 | ✅ |

**统计**: 命中 0 / 合法 0 / 可疑 0 / 违规 0.

**回填 §3.6**: 无拟合命中; 但基于统计差距的后续消融仍保持 [低/慎重] 或 [中], 禁止调参凑数。

### §4.6 依赖报告链审计

| 参数/口径 | SPEC 标注 | 依赖报告证据 | 判定 | 修复建议 |
|---|---|---|---|---|
| ConEP `con_np_roll` | 📖 p35 + r7 数据修复 | SPEC.1 明确无直接依赖报告; 主报告 p35 支撑 | ✅ | 无 |
| MAD/ZScore/WLS | [假设] | 无依赖报告 | ✅ | 保留假设 |
| entry_lag / adj_factor / 股票池过滤 | [假设] / AQH default | 无依赖报告 | ⚠️ | 可在评价域消融前补 SPEC.7 变体 |

**漏报清单**: 0 项已修正, 0 项需补全。

---

## §5 引擎合规

**静态扫描结果**:

| 检查项 | 命中 | 路径:行 | 处理 |
|---|---|---|---|
| 自写 NAV 累乘 | 否 | 标准产物由 `run_score_backtest` 输出 | PASS |
| 自定义引擎旁路 | 否 | `run_backtest.py` 调用 `quant_core.factor.backtest.run_score_backtest` | PASS |
| qlib import 残留 | 否 | 未命中 | PASS |
| factor.py 直读 MatrixAdapter/raw | 否 | `ReconConEPFactor.dependencies` 声明 matrix 输入 | PASS |

**Parity Check**: 未重跑临时 parity。原因: r7 刚由标准 `run_backtest.py` 生成, `validate_artifacts.py rounds/r7 --rebalance-period 20` 已 PASS; 当前没有产物漂移证据。

| 度量 | 偏差 | 判定 |
|---|---|---|
| artifact 完整性 | 0 缺失 | PASS |
| leakage audit | findings=[] | PASS |
| preprocess duplicate | duplicates=[] | PASS |

---

## §6 经验启示

### §6.1 诊断经验

| 匹配经验 | 类别 | 与本次差距的关联 | 建议行动 |
|---|---|---|---|
| `low_vol_dividend_growth_pit_consumption.md` | PIT / 双 index / 数据消费 | 提醒不要手工 groupby/ffill 消费双 index matrix; r7 通过 Dependency/MatrixAdapter 消费, 已规避 | 保持 runner 消费路径, 不在 factor.py 直读 matrix |
| `agent_data_compromise_violation.md` | 数据问题不得绕道改参数 | 提醒数据缺失应修数据, 不应缩区间/改参数; r7 已按用户提供 raw 修数据 | 后续评价域消融需先写 SPEC, 不直接改参数凑指标 |

### §6.2 方法经验

| 匹配经验 | 类别 | 建议应用 |
|---|---|---|
| `abcm_nn_technical_fixes.md` | align 驱动过程修复 | 只接受有原文支撑的过程修复; 不以结果差距反向拟合 |

**经验覆盖率**: §3-§5 差距中 2/3 项有经验库约束匹配; 无直接 `Con_np_roll` 专项经验命中。

---

## §7 综合结论

### §7.1 轮次收敛轨迹

| anchor | factor | r4 | r5 | r6 | r7 | Δ(r7 vs r4) | SPEC/原文 | 判定 |
|---|---|---:|---:|---:|---:|---:|---:|---|
| IC | RECON_CON_EP | 0.0238 | 0.0238 | 0.0399 | 0.0426 | +0.0188 | 0.0510 | below |
| ICIR | RECON_CON_EP | 1.19 | 1.19 | 2.05 | 2.39 | +1.20 | 2.67 | below |
| IC 胜率 | RECON_CON_EP | 62.28% | 62.28% | 71.86% | 74.25% | +11.98pp | 80.36% | below |
| long_ann | RECON_CON_EP | 1.20% | 1.20% | 4.42% | 5.90% | +4.70pp | — | improved |
| preprocess duplicate | RECON_CON_EP | WARN | PASS | PASS | PASS | fixed | PASS | within |

### §7.2 总体评估

- **锚点 within 率**: 0/3, 但无 flag, 无方向反。
- **因子参数对齐率**: `RECON_CON_EP` 核心公式/字段 4/5 对齐; `slog` vs `ln` 为统一框架假设。
- **Backtest 参数对齐率**: 产物与 SPEC.7 100% 一致; 原文模糊项 5 个。
- **数据合约一致性**: GoGoal native `con_np_roll` 数据门 PASS。
- **引擎合规**: FactorRunner + run_score_backtest 标准路径 PASS。
- **拟合行为风险**: 低, 未命中。

**最终结论**: r7 完成 GoGoal 原生一致预期滚动净利润血缘修复, 并把 `RECON_CON_EP` 从大偏差推进到中小偏差; 但 IC/ICIR/IC胜率仍未达到原文, 不满足 standard gate。下一步若继续, 应进入评价域审计, 不是因子公式迭代。

---

## §8 下一步路由

| 路由 | 触发条件 | 说明 |
|---|---|---|
| `/auto-factor-replicate:standard` | 不满足 | r7 3 个主锚点均 below, 不建议入 standard |
| `/auto-factor-replicate:experience` | 满足 | 本轮确认“修数据优先于改参数”和“runner PIT 消费”的经验适用 |
| `/auto-factor-replicate:backtest` | 条件满足时 | 若用户批准 r8 评价域消融, 先补 SPEC.7 变体, 再只重跑 `RECON_CON_EP` |
| `/auto-factor-replicate:construct` | 暂不满足 | 当前无高置信公式/代码 bug; 不建议改 factor.py |

**建议路线**: 暂停 standard。若继续推进, r8 只做评价域穿透: IC Pearson/Spearman、自然月末/固定20D、股票池过滤、收益复权/价格口径。禁止为贴近原文指标做无授权参数微调。
