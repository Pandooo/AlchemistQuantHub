---
name: align
description: 对齐对比工具。对比 backtest 结果与 SPEC 预期及原始研究报告的差距，七层检查（参数对齐→实现细节→拟合审计→结果差距→引擎合规→经验启示）。触发词：/auto-strategy:align、对齐对比、研报对比
argument-hint: [strategy_name] [--mode spec-only|full] [--round rN]
allowed-tools: [Read, Glob, Grep, Bash, Write, Edit, AskUserQuestion, Agent]
# ── 流程编排 (详见 /auto-strategy:strategy) ──
phase: null  # 非固定阶段, 条件触发
depends-on: ["原始研究报告（SPEC 中有来源引用）"]
produces: ["ALIGN_REPORT.md"]
next: /auto-strategy:construct 或 /auto-strategy:standard  # 条件分支
skip-allowed: true  # 无原始报告时自动跳过
---

# /auto-strategy:align — 对齐对比

> **定位**: 用于复现研报场景，系统化对比 SPEC/代码/回测结果与原始研究报告之间的差距
> **触发**: 条件触发 — strategy 之后（spec-only 模式）或 backtest 之后（full 模式）
> **不适用**: 用户自研策略、缺失原始研究报告

## 1. 前置条件

1. `strategy/research/{user}/{name}/SPEC.md` 存在，且包含 `## 来源` 章节（报告标题、作者/机构、地址、关键章节摘录）
2. 无来源引用 → 提示"align 不适用"，终止执行
3. full 模式额外要求 `rounds/r{N}/BACKTEST_REPORT.md` 存在

## 2. 两种运行模式

| 模式 | 触发时机 | 执行层 | 输出位置 |
|------|---------|--------|---------|
| `spec-only` | strategy 之后 | Layer 0-3 | `strategy/research/{user}/{name}/ALIGN_REPORT.md` |
| `full` | backtest 之后 | Layer 0-6 | `strategy/research/{user}/{name}/rounds/r{N}/ALIGN_REPORT.md` |

默认：存在 backtest 结果 → full；否则 → spec-only。full 模式更新 `_metadata.json` 中 `phases.align`。

## 3. 增强审计（spec-only 模式专属）

按 SPEC 章节（§0-§6）拆分为多个独立 `quant-spec-auditor` subagents **并行审计**，主进程最后持三份材料（研报 + SPEC + subagents 结果）做综合复审。协议详情见 `references/reinforced_audit_protocol.md`。full 模式不受影响，仍按七层工作流线性执行。

## 4. 七层检查工作流

```
Layer 0  跨策略一致性检查    ─ 仅策略族场景, 条件触发
Layer 1  SPEC-报告参数对齐   ─ spec-only + full
Layer 2  实现细节对比        ─ spec-only + full
Layer 3  参数拟合行为审计    ─ spec-only + full
Layer 4  结果差距审查        ─ 仅 full (4.1~4.5 递进)
Layer 5  回测引擎合规        ─ full 必跑, spec-only 可选
Layer 6  经验启示检索        ─ 仅 full
```

### Layer 0: 跨策略一致性检查（仅策略族场景）

**触发**: SPEC 标注策略族（如 "策略族: 国信CTA"）

通过 `_path_index.yaml` 遍历同族策略，对每个共享组件（ATR、杠杆、Vol 目标、品种筛选）检查：是否使用 `quant_core.factor.ops.*` (公式 markdown) 共享组件、参数值是否一致（或有显式覆盖声明）、命名是否一致。不一致时 AskUser 确认。

**脚本**: `scripts/check_family_consistency.py`

### Layer 1: SPEC-报告参数对齐

逐项对比 SPEC 参数词汇表与原文：

1. 回测区间三方一致性（原文 vs SPEC vs 实际回测）
2. 每个参数的名称、数值、单位、语义含义精确匹配
3. 所有周期性操作（品种筛选更新、波动率调整、资金再平衡）的频率与生效时点
4. 输出对齐表：✅ 一致 / ⚠️ 偏差 / ❓ 原文模糊

**脚本**: `scripts/check_spec_params.py`

### Layer 2: 实现细节对比

检查原文中是否有 SPEC 遗漏的关键实现细节，6 个维度：

| # | 维度 | 检查要点 |
|---|------|---------|
| 1 | **数据预处理** | 缺失值处理、异常值剔除、复权方式、数据清洗规则 |
| 2 | **参数优化** | 样本内/外划分、滚动窗口优化、网格搜索、过拟合防护 |
| 3 | **标的筛选** | 流动性过滤、行业分布、上市门槛、品种池构成及更新周期 |
| 4 | **调仓与执行** | 调仓频率、执行价格、滑点假设、再平衡周期 |
| 5 | **资金管理** | 杠杆上限、风险预算、波动率目标、仓位约束及更新周期 |
| 6 | **评价方式** | 年化基数（252/365）、费用假设、基准选择、统计区间 |

每个遗漏项评估影响：**高**（影响收益/风险）/ **中**（影响精度）/ **低**（仅影响展示）。

**脚本**: `scripts/check_impl_details.py`

### Layer 3: 参数拟合行为审计（spec-only + full 都执行）

审查是否存在"为达到目标指标而强行拟合参数"的痕迹。复现合规标准 = 参数值一一可追溯到原文。

**四大审计面**:

| # | 审计面 | 检查要点 | 高风险判定 |
|---|--------|---------|-----------|
| A | **SPEC 参数来源可追溯性** | 每个参数是否有原文"来源页"标注 | 参数无出处 |
| B | **代码参数来源一致性** | 代码数值常量匹配 SPEC + 原文，无魔数 | 未定义的硬编码常量 |
| C | **扫描/拟合 API** | `GridSearchCV`/`optuna`/参数枚举/可疑文件名 | 原文未声明却出现扫描 |
| D | **拟合意图话术** | 版本历史/注释中"调至 SR X"/"假设"/"暂用" | 指标导向调整话术 |

**步骤**:
1. 运行 `scripts/check_fitting_behavior.py` 获取命中候选
2. 对每条命中结合原文判定：✅ 合法（原文授权）/ ⚠️ 可疑（AskUser）/ ❌ 违规（回退原文值）
3. 交叉核对：SPEC 参数词汇表 × 代码数值常量，差集中每项须指向原文
4. 系统性违规 → 记录经验库

**与 Layer 4 区别**: Layer 3 关注过程合规（事前防范），Layer 4 关注结果归因（事后分析）。

### Layer 4: 结果差距审查（仅 full 模式）

当回测与原文存在偏差时，沿 **数据→显性信息→隐含信息→代码实现→指标归因** 链条逐层排查，每层发现缩小下层范围。

#### Layer 4.1: 数据合约复审

根据结果偏差方向，重新审视数据差异是否为根因：

| # | 检查项 | 说明 |
|---|--------|------|
| 1 | **数据源一致性** | SPEC 数据源 vs 原文数据源，系统性口径差异 |
| 2 | **标的覆盖范围** | 股票池数量、成分调整频率、退市处理 |
| 3 | **时间范围与频率** | 起止时间、频率、缺失天数 |
| 4 | **字段替代与映射** | 替代字段是否语义等价（如总市值 vs 流通市值） |
| 5 | **数据质量差异** | 缺失率、异常值分布、停牌处理 |

从 BACKTEST_REPORT 提取偏差最大的 top-3 指标，逆向推理偏差方向是否由数据口径差异引起。判定：**数据可解释** / **数据不相关**（进入 4.2）/ **需重新盘点**（AskUser）。

#### Layer 4.2: 显性信息对比

检查 SPEC 显式记录的处理流程与原文定义是否**数学等价**。与 Layer 2 的区别：Layer 2 关注"原文有但 SPEC 遗漏"，Layer 4.2 关注"SPEC 有但与原文不等价"。

5 个等价性维度：预处理流程 / 信号构造（公式逐项核对）/ 模型拟合（回归方法+归一化）/ 组合构建（分组+多空逻辑）/ 评价口径（年化+费率+基准）。

对每个不等价项评估：**影响方向**（偏高/偏低）+ **影响量级**（可估算给出 ±Xpp）+ 是否与 4.1 偏差方向一致（一致则为强嫌疑）。

#### Layer 4.3: 隐含信息对比

审查依赖 `[假设]`、`[用户确认]`、`[经验值]` 等非原文逻辑的决策，用原文间接线索重新评估合理性。

**三类隐含信息源**:

| 来源 | 识别方式 | 审查重点 |
|------|---------|---------|
| SPEC 中的假设标注 | Grep `[假设]`/`[PROVISIONAL]`/`[N/A]` | 假设前提是否仍成立？ |
| 用户确认记录 | 版本历史中 `用户确认:`/`AskUser:` | 确认时信息是否完整？ |
| 代码隐含决策 | `# assume`/`# default`/`# TODO` | 是否自行做了原文未明确的决策？ |

**深度验证方法**（对每个隐含决策项）:
1. **原文上下文扩展**: 阅读前后段落 + 同章节其他小节 + 图表标注
2. **图表反推**: 从收益曲线波动推断杠杆、从分组收益推断阈值、从回撤推断风控
3. **交叉引用**: 检查附录、脚注等间接说明
4. **语义推理**: 基于原文方法论框架判断假设自洽性

判定：✅ 假设合理 / ⚠️ 假设存疑（AskUser 重新决策）/ ❌ 假设错误（修正 SPEC）

#### Layer 4.4: 构建代码偏差判定

基于 4.1-4.3 标记为 ⚠️ 或 ❌ 的项，**定向审查**对应代码段（不做全量审计）：

- 代码是否与 SPEC/原文在数学上等价
- 是否存在实现 bug（off-by-one、axis 错误、缺少对齐）

**偏差类型**: SPEC 偏差（修 SPEC → 改代码）/ 原文偏差（直接改代码）/ 实现 bug（直接改代码）

#### Layer 4.5: 结果指标差距归因

综合 4.1-4.4，对每个偏差指标做结构化归因：

- **偏差幅度**: 小（±10%）/ 中（±10-30%）/ 大（±30%+）
- **归因标签**: `[DATA]` / `[EXPLICIT]` / `[IMPLICIT]` / `[CODE]` / `[UNKNOWN]`
- **分类**: 有归因+有原文支撑 → "可解释" / 有归因+无支撑 → "合理推断" / 无归因 → "慎重优化"

**优化优先级**:
1. **[高]** `[CODE]` + 原文支撑 → 修 bug
2. **[高]** `[EXPLICIT]`/`[IMPLICIT]` + 原文支撑 → 修 SPEC + 代码
3. **[中]** `[DATA]` → 评估数据源可替换性
4. **[低/慎重]** `[UNKNOWN]` → 有过拟合风险，不建议

若 Layer 3 已命中拟合行为，则"基于统计差距调参"类建议默认下调为 **[低/慎重]**。

**脚本**: `scripts/check_result_gaps.py`

### Layer 5: 回测引擎合规 (full 必跑, spec-only 可选)

验证策略代码已迁移到 `RQAlphaPlusRunner`，无自写 NAV 累乘/legacy 模式。

1. **静态扫描** (BacktestEngineGuard): 扫 `exploration/` + `code/` 下 .py，命中违规报告路径/行/类型
2. **Parity Check** (可选): unified engine 重跑 vs archived `nav.csv`，PASS ≤ 1bp / WARN 1-100bp / FAIL > 100bp

**脚本**: `scripts/check_backtest_engine_compliance.py`
**底层**: `quant_core/factor/ops/guard/backtest_engine_guard.py` | **拦截 hook**: `gateway/cc_hooks/on_backtest_engine_check.py`

### Layer 6: 经验启示检索（仅 full 模式）

**触发**: Layer 4 存在中/大偏差。从 Layer 1-4 提取差距关键词，引用 `agent/skills/strategy/experience/references/retrieval_protocol.md` 执行 haiku 检索（`phase="align"`），分为**诊断经验**（解释差距已知原因）和**方法经验**（处理类似差距的方法），调整 Layer 4.5 优化优先级。

## 5. ASK 触发点

**通用**:
- SPEC 参数与原文显著差异 / 原文有 SPEC 遗漏的处理细节 → AskUser 是否修正
- 结果差距多种可能解释 → 请用户判断优先级
- 建议修改影响核心逻辑 → 区分参数调整 vs 逻辑变更，逻辑变更需授权
- 原文模糊无法判断 / 周期定义不一致 → 请用户提供上下文或决策
- Subagent 矛盾结论（增强审计模式）→ 请用户仲裁

**Layer 3 专属**:
- ⚠️ 可疑拟合命中 → 请判定合法/违规；❌ 违规 → 建议回退原文值
- 参数词汇表缺"来源页" → 请确认：补录原文位置 / 标注"原文授权样本内优化"

**Layer 4 专属**:
- Layer 4.1 数据合约存疑 → 是否重新数据盘点
- Layer 4.3 隐含假设存疑 → 列出原文间接线索，请重新决策
- Layer 4.4 发现 SPEC 偏差 → 先修 SPEC 再改代码，请确认方向

## 6. 输出格式

严格按 `templates/align_report.md` 模板生成。

## 7. 迭代原则

当 align 结果指向"迭代优化"（回到 `/auto-strategy:construct`）时，**必须遵守** `references/iteration_principles.md` — 核心理念：迭代是为了发现差异倒逼过程与原文对齐，严禁为凑指标而调参。

## 8. 配套脚本

| 脚本 | Layer | 说明 | 用法 |
|------|-------|------|------|
| `check_family_consistency.py` | 0 | 跨策略族一致性检查 | `python scripts/... strategy/research/{user}/{name}` |
| `check_spec_params.py` | 1 | 提取 SPEC 参数词汇表为 JSON | `python scripts/... strategy/research/{user}/{name}/SPEC.md` |
| `check_impl_details.py` | 2 | 6 维度检查清单框架 | `python scripts/... strategy/research/{user}/{name}/SPEC.md` |
| `check_fitting_behavior.py` | 3 | 拟合行为启发式扫描 | `python scripts/... strategy/research/{user}/{name} [--round rN] [--json]` |
| `check_result_gaps.py` | 4 | BACKTEST_REPORT 指标偏差提取 | `python scripts/... rounds/r{N}/BACKTEST_REPORT.md` |
| `check_backtest_engine_compliance.py` | 5 | 引擎合规扫描 + parity | `python scripts/... --strategy-dir ... --round-dir ...` |

所有脚本路径前缀: `agent/skills/strategy/align/scripts/`；策略路径从 `_path_index.yaml` 获取。
