# ALIGN REPORT — {strategy_name}

> 生成日期：{date}
> 模式：{mode}                              ← spec-only / full
> 审计模式：{增强审计（N个章节subagent + 综合复审） | 标准审计}
> Round：{round}                            ← full 模式必填 (e.g. r1)
> SPEC 版本：{spec_version}
> 原始来源：{source_reference}

> **章节编号与 `agent/skills/strategy/align/SKILL.md` 一一对应** — §3 结果差距审查 / §4 SPEC 审计 / §5 引擎合规 / §6 经验启示. spec-only 模式跳过 §3 / §5 / §6.

---

## §0 概览

> spec-only 模式跳过本节, 从 §4 起.

**锚点对账聚合** (来自 §3.1):

| 项 | 数 |
|---|---|
| 终态指标锚点总数 (§3.1.1) | {n_total_terminal} |
| 中间产物锚点总数 (§3.1.2) | {n_total_intermediate} |
| ✅ within | {n_within} |
| ⬆️ above | {n_above} |
| ⬇️ below | {n_below} |
| ❌ flag (方向反/严重偏差) | {n_flag} |
| ⚠️ unmatched (需手工) | {n_unmatched} |

**优化建议聚合** (来自 §3.6):

| 优先级 | 项 |
|---|---|
| [高] | {n_high} |
| [中] | {n_med} |
| [低/慎重] | {n_low} |

---

## §3 结果差距审查 (仅 full 模式)

### §3.1 锚点对齐 (硬数值对账)

#### §3.1.1 终态指标锚点对账 (自动)

> 数据来源: `rounds/{round}/strategies/{STRATEGY_CODE}/{summary.json, statistic_all.csv}` + SPEC §4 预期区间 + SPEC §4.3 markdown 锚点表 (能映射到标准 metric 的部分). 由 `agent/skills/strategy/align/scripts/spec_diff.py {strategy_dir} --round {round}` 自动生成, 可直接 cp 自 `rounds/{round}/ALIGN_DIFF_{STRATEGY_CODE}.md`.

| 锚点 | 原文/SPEC 区间 | 实际 (Phase A) | 偏差 | 判定 |
|---|---|---|---|---|
| IC mean (20d) | [{lo}, {hi}] | {act} | {dev}% | ✅ within / ⬆️ above / ⬇️ below / ❌ flag |
| ICIR (20d) | [{lo}, {hi}] | {act} | {dev}% | {verdict} |
| 多空年化 | [{lo}, {hi}] | {act} | {dev}% | {verdict} |
| 多空 Sharpe | [{lo}, {hi}] | {act} | {dev}% | {verdict} |
| 最大回撤 | [{lo}, {hi}] | {act} | {dev}% | {verdict} |
| 多头年化超额 | [{lo}, {hi}] | {act} | {dev}% | {verdict} |

#### §3.1.2 中间产物锚点对账 (手工)

> 数据来源: SPEC §4.3 markdown 表中无标准 metric 对应的锚点 (单期回归 β / R² / t 值 / 策略构造中间量). agent 从 strategy.py 内部中间产物提取实际值.

| 锚点 | 原文值 (来源页) | 实际值 (中间产物) | 偏差 | 判定 |
|---|---|---|---|---|
| 单期回归 β_R1M | -0.080 (p15 表3) | {act} | {dev}% | {verdict} |
| 单期回归 R² (整体) | 0.14 (p15 表3) | {act} | {dev}% | {verdict} |
| ΔEPS 系数 t 值 | 4.32 (p16) | {act} | {dev}% | {verdict} |

> ⚠️ unmatched 锚点 → agent 在 strategy.py 暴露中间值后, 通过 backtest checkpoint 快照回填.

### §3.2 数据合约复审

| 检查项 | SPEC 数据源 | 原文数据源 | 口径差异 | 偏差影响方向 | 判定 |
|---|---|---|---|---|---|
| {item} | {spec_source} | {paper_source} | {diff} | 偏高/偏低/无关 | 数据可解释/不相关/需重新盘点 |

**数据层结论**: {N} 项数据差异可解释回测偏差方向, {M} 项不相关.

### §3.3 显性信息对比

| SPEC 环节 | SPEC 描述 | 原文描述 | 原文位置 | 等价性 | 影响方向 | 影响量级 |
|---|---|---|---|---|---|---|
| {step} | {spec_desc} | {paper_desc} | 第X页 | 等价/不等价 | 偏高/偏低 | ±Xpp |

**显性层结论**: {N} 个环节不等价, 累计预估影响 ±Xpp.

### §3.4 隐含信息对比

| 隐含决策 | 来源 | 当前假设 | 原文间接线索 | 判定 |
|---|---|---|---|---|
| {decision} | [假设]/[用户确认] | {assumption} | {indirect_evidence} | ✅合理/⚠️存疑/❌错误 |

**隐含层结论**: {N} 项假设合理, {M} 项存疑, {K} 项需修正.

### §3.5 构建代码偏差判定

| 代码位置 | 关联子节 | SPEC 描述 | 原文描述 | 代码实现 | 偏差类型 |
|---|---|---|---|---|---|
| {file:line} | §3.2 / §3.3 / §3.4 | {spec} | {paper} | {code} | SPEC偏差/原文偏差/实现bug |

**代码层结论**: {N} 项偏差 ({A} SPEC偏差 + {B} 原文偏差 + {C} 实现bug).

### §3.6 per-anchor 偏差审计意见

> 对每个 §3.1 超界锚点 (above/below/flag), 综合 §3.2-3.5 给出 6 字段审计卡片. **§4.4 命中拟合行为时, 在写本节前回头下调对应锚点优先级到 [低/慎重]**.

#### 锚点 1: {锚点名}

- **偏差**: {dev_str} (原文 [{lo}, {hi}] / 实际 {act})
- **偏差幅度**: 小 (±10%) / 中 (±10-30%) / 大 (±30%+) / 方向相反
- **归因标签**: `[DATA]` / `[EXPLICIT]` / `[IMPLICIT]` / `[CODE]` / `[UNKNOWN]`
- **归因证据**:
  - §3.2 数据合约: {data 口径差异}
  - §3.3 显性对比: {SPEC 不等价证据}
  - §3.4 隐含: {假设错误证据}
  - §3.5 代码: {file:line 实现 bug}
- **建议方向**: 修代码 / 修 SPEC / 修数据 / 接受 / 慎重优化
- **优先级**: [高] / [中] / [低/慎重]

#### 锚点 2: {锚点名}
...

#### 锚点 N: {锚点名}
...

#### 优化建议汇总

| 建议 | 优先级 | 涉及锚点 |
|---|---|---|
| {action} (e.g. 修 SPEC + 修代码 — FE_actual 时序口径) | [高] | {anchor1}, {anchor2} |
| {action} (e.g. 修代码 — R1M 公式方向 bug) | [高] | {anchor3} |
| {action} (e.g. 接受现状 — universe 系统性差异) | [低/慎重] | {anchor4} |

**建议方向推导规则** (sync SKILL §3.6):

| 归因 + 偏差 | 建议 | 优先级 |
|---|---|---|
| `[CODE]` + 原文有支撑 | 修代码 | [高] |
| `[EXPLICIT]` / `[IMPLICIT]` + 原文有支撑 | 修 SPEC + 修代码 | [高] |
| `[DATA]` 系统性 (中/大偏差) | 评估数据源可替换性; 不可换 → 接受 | [中] |
| `[UNKNOWN]` | 慎重优化 (有过拟合风险) | [低/慎重] |
| §4.4 命中拟合 (回填) | 基于统计调参类**默认下调** | [低/慎重] |

---

## §4 SPEC 审计 (spec-only + full)

### §4.1 跨策略一致性 (条件触发: 策略族场景)

> 仅当 SPEC 标注策略族时填本节.

| 共享组件 | 同族策略值 | 本策略值 | 是否一致 | 判定 |
|---|---|---|---|---|
| ATR / 杠杆 / Vol 目标 | {family_value} | {strategy_value} | 是/否 | ✅/⚠️/❌ |
| 调仓时点 (handle_bar 内自判 vs scheduler) | {family_value} | {strategy_value} | 是/否 | ✅/⚠️/❌ |
| BacktestConstraints 子项 mode | {family_value} | {strategy_value} | 是/否 | ✅/⚠️/❌ |
| 下单 API (order_target_percent / portfolio) | {family_value} | {strategy_value} | 是/否 | ✅/⚠️/❌ |

### §4.2 SPEC-报告参数对齐

| 参数 | SPEC 值 | 原文值 | 原文位置 | 状态 | 备注 |
|------|---------|--------|---------|------|------|
| {param_name} | {spec_value} | {source_value} | {source_location} | ✅/⚠️/❓ | [§N subagent]/[综合复审]/[both] |

**对齐结论**: X/Y 项完全一致, Z 项存在偏差.

### §4.3 实现细节对比

| 维度 | 原文描述 | SPEC 覆盖情况 | 遗漏影响 |
|------|---------|-------------|---------|
| 数据预处理 | {description} | 已覆盖/遗漏/不适用 | 高/中/低 |
| 参数优化 | {description} | {coverage} | {impact} |
| 标的筛选 | {description} | {coverage} | {impact} |
| 调仓与执行 | {description} | {coverage} | {impact} |
| 资金管理 | {description} | {coverage} | {impact} |
| 评价方式 | {description} | {coverage} | {impact} |

**补充建议**: {建议补充到 SPEC 的条目}

### §4.4 参数拟合行为审计

> spec-only 与 full 模式都必做. 脚本候选来自 `check_fitting_behavior.py`.

#### A. SPEC 参数来源可追溯性

| 参数 | SPEC 来源页 | 原文位置确认 | 判定 | 备注 |
|------|------------|-------------|------|------|
| {param} | {spec_source} | {verified_location} | ✅/❌ | {note} |

#### B. 代码参数与 SPEC 一致性

| 代码位置 | 硬编码常量 | 是否在 SPEC 词汇表 | 是否一致 | 判定 |
|---|---|---|---|---|
| {file:line} | {value} | 是/否 | 是/否 | ✅/⚠️/❌ |

#### C. 扫描/拟合类 API 使用

| 位置 | 证据片段 | 原文是否授权 | 判定 |
|---|---|---|---|
| {file:line} | {snippet} | 是 (§{X})/否 | ✅/⚠️/❌ |

#### D. 拟合意图话术

| 来源 | 位置 | 证据 | 风险 | 判定 |
|---|---|---|---|---|
| SPEC 历史 / 代码注释 | {file:line} | "..." | 高/中 | ✅/⚠️/❌ |

**统计**: 命中 {total} / 合法 {pass} / 可疑 {warn} / 违规 {fail}.

**回填 §3.6**: {若命中拟合, 下调相应锚点优先级到 [低/慎重], 列出受影响锚点}

---

## §5 引擎合规 (full 必跑)

**静态扫描结果**:

| 检查项 | 命中 | 路径:行 | 处理 |
|---|---|---|---|
| 自写 NAV 累乘 | 是/否 | {file:line} | {action} |
| 自定义引擎旁路 | 是/否 | {file:line} | {action} |
| qlib import 残留 | 是/否 | {file:line} | {action} |

**Parity Check** (可选): RQAlphaPlusRunner 重跑 NAV vs round 内 `_nav.parquet`.

| 度量 | 偏差 | 判定 |
|---|---|---|
| 终端净值 | {bps} bp | PASS (≤1bp) / WARN (1-100bp) / FAIL (>100bp) |
| 最大日度差 | {bps} bp | {verdict} |

---

## §6 经验启示 (仅 full + 有中/大偏差)

> 后视检索: 基于 §3-§5 发现, 从经验库检索同类历史经验.

### §6.1 诊断经验 (解释当前差距的已知原因)

| 匹配经验 | 类别 | 与本次差距的关联 | 建议行动 |
|---|---|---|---|
| {entry} | {category} | {relevance} | {suggestion} |

### §6.2 方法经验 (处理类似差距的已知方法)

| 匹配经验 | 类别 | 建议应用 |
|---|---|---|
| {entry} | {category} | {suggestion} |

**经验覆盖率**: §3-§5 差距中 X/Y 项有经验库匹配.

---

## §7 综合结论

{整体对齐程度评估: 锚点 within 率 / 参数对齐率 / 细节覆盖率 / 数据合约一致性 / 隐含假设合理性 / 代码偏差数量 / 拟合行为风险}

---

## §8 下一步路由

| 路由 | 触发条件 | 说明 |
|---|---|---|
| `/auto-strategy-replicate:standard` | §3.1 锚点 within ≥ 80% + 偏差 < 5% + 无重大 SPEC 修订 | 策略达标进入标准化 |
| `/auto-strategy-replicate:experience` | §3-§6 命中可复用经验/陷阱 | 落 `.data/experience/` 教训库 |
| `/auto-factor-replicate:ops` | §4.1 / §4.3 暴露算子缺失或语义偏差 | 算子库归 factor 模块共享 (P8); 增量更新 `quant_core/factor/ops/operators/*.md` |
| `/auto-strategy-replicate:construct` | §3.1 锚点 below/flag + §3.6 [高] 优先级建议 | 回 construct 修代码/修 SPEC, 创建 r{N+1} |

多路可并行. **禁止**为凑指标在 align 后跑无 SPEC 授权的参数微调.
