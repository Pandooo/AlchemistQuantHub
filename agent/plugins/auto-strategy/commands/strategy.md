---
name: strategy
description: 策略模块主路由 — 4 步主线 (spec→construct→backtest→standard) + align 条件触发 + experience 旁路由. 触发词：/auto-strategy:strategy、新策略、策略研究
argument-hint: [strategy_name]
allowed-tools: [Read, Glob, Grep, Bash, Write, Edit, AskUserQuestion]
---

# /auto-strategy:strategy — 策略主路由

## 用途

策略模块的总入口编排器. 根据策略当前阶段路由到对应 skill, 直到流程完成或命中用户决策点.

- **输入**: 策略名 / 研报 PDF / 自由意图
- **输出**: 完整流水线产物 (SPEC.md → strategy.py + run.py → BACKTEST_REPORT.md → [ALIGN_REPORT.md] → strategy/standard/<cat>/<name>/v{N}/)

---

## §1 流水线总览

```
[入口/strategy {name}]
    │
    ├─ Phase 1: spec        → strategy/research/{user}/{cat}/{name}/SPEC.md
    │   └─ AskUser: 有研报来源? → /auto-strategy:align(spec-only) | /auto-strategy:construct
    │
    ├─ Phase 2: construct   → exploration/{strategy.py, run.py} + rounds/r{N}/CONSTRUCT_LOG.md
    │   └─ CP1-3 PASS (代码可跑 + 约束按需启用); 不验数值 (归 align)
    │
    ├─ Phase 3: backtest    → rounds/r{N}/BACKTEST_REPORT.md (NAV / 夏普 / 业务嗅探)
    │   └─ 异常指标 / 与研报有差距 → /auto-strategy:align --mode full
    │
    ├─ (条件触发) align     → rounds/r{N}/ALIGN_REPORT.md (4 层归因 DATA/IMPLICIT/CODE)
    │   └─ 有可执行优化 → AskUser 迭代 construct vs 接受
    │
    └─ Phase 4: standard    → strategy/standard/<cat>/<name>/v{N}/
        └─ 完成后 → /auto-strategy:experience (旁路由)
```

> **设计**: 无独立 debug 阶段. 前视防御由 rqalpha event loop + history_bars 物理切片 + StrategyBase 0 数据耦合保证; 数值偏离归 align 4 层归因. 跟 auto-factor 同款 (factor 也无 debug).

---

## §2 Step 1: 检测策略当前阶段

扫描 `strategy/research/{user}/{name}/`:

| 检测项 | 方法 |
|------|------|
| `has_spec` | SPEC.md 存在 + 通过 validate_spec / post_spec_check |
| `has_code` | exploration/strategy.py + exploration/run.py 存在 + 可加载 |
| `has_construct_log` | rounds/r{N}/CONSTRUCT_LOG.md + 总体 PASS |
| `has_backtest` | rounds/r{N}/BACKTEST_REPORT.md + phases.backtest = passed |
| `has_align` | rounds/r{N}/ALIGN_REPORT.md + phases.align = passed |
| `has_standard` | strategy/standard/<cat>/<name>/latest 存在 |
| `origin` | SPEC.md `## 来源类型`: research_replication / self_designed / tool_framework |
| `has_source_report` | SPEC.md 含 `## 来源` (研报标题/作者/地址) |

---

## §3 Step 2: 路由表

按当前状态 + 上下文属性, 直接调对应 skill 执行下一步:

##### 主线 (Phase 1 → Phase 4)

| 当前状态 | 条件 | 下一步 | AI 行为 |
|---------|------|--------|---------|
| 无任何产物 | — | `/auto-strategy:spec` | **直接执行** |
| spec 完成 | `has_source_report=true` | 询问用户 | **询问**: "SPEC 基于研报, 要先做 align(spec-only) 对齐, 还是直接 construct?" |
| spec 完成 | `has_source_report=false` | `/auto-strategy:construct` | **直接执行** |
| align(spec-only) 完成 | 有重大遗漏 | `/auto-strategy:spec` | **直接执行** (更新 SPEC) |
| align(spec-only) 完成 | 无重大遗漏 | `/auto-strategy:construct` | **直接执行** |
| construct 完成 | — | `/auto-strategy:backtest` | **直接执行** |
| backtest 完成 | `has_source_report=true` 且差距存在 | 询问用户 | **询问**: "回测与论文有显著差距, align(full) 差距分析 vs 接受结果?" |
| backtest 完成 | 异常 (Sharpe / 年化超 SPEC 预期 2×+) | `/auto-strategy:align --mode full` | **直接执行** (异常走 align 4 层归因) |
| backtest 完成 | 可接受 / 自研 | 询问用户 → `/auto-strategy:standard` | **询问**: "回测可接受, 进入 standard 化入库?" |
| align(full) 完成 | 有可执行优化 | 询问用户 | **询问**: "align 给出优化方向, 迭代优化 vs 接受?" |
| align(full) 完成 | 差距可接受 | `/auto-strategy:standard` | **直接执行** |

##### 旁路由 (standard 完成后)

| 旁路由 | 条件 | 下一步 | AI 行为 |
|--------|------|--------|---------|
| 经验蒸馏 | `standard 完成` | `/auto-strategy:experience` | **直接执行** (产物写入 .data/experience/strategy/{user}/) |

---

## §4 用户决策点 (AskUserQuestion 触发)

主线流程中只有以下点需停下询问用户; 其他节点直接执行:

- spec 完成且有研报 → 是否走 align(spec-only)
- backtest 完成且与论文有差距 → 是否走 align(full)
- backtest 完成可接受 → 进入 standard?
- align(full) 完成有优化方向 → 迭代 vs 接受
- 异常 / 失败 → 报告并等指示

---

## §5 与 auto-factor 路径区别

| 维度 | auto-factor | auto-strategy |
|------|------------|---------------|
| 流水线步数 | 5/6 步 (含 derive 简化分支) | 4 步主线 (spec → construct → backtest → standard) + align 条件触发 + experience 旁路由 |
| 输出 | 因子值 / IC / 分组 | NAV / 夏普 / 归因 |
| 代码模板 | `factor.py` (Factor.calc 逐 bar) + 临时 strategy_for_factor.py adapter | `strategy.py` 完整 RQAlphaPlus (init/handle_bar 等) |
| origin | research_replication / matrix_derived | research_replication / self_research |
| sub units | sub_factors (中间量) | sub_strategies (策略组合 / 多空对冲) |

---

## §6 调用方式

```bash
# 全自动跑流水线 (从入口到 standard)
/auto-strategy:strategy momentum_hs300

# 跳到特定 phase
/auto-strategy:spec momentum_hs300
/auto-strategy:construct momentum_hs300
/auto-strategy:backtest momentum_hs300
/auto-strategy:align momentum_hs300 [--mode spec-only|full]
/auto-strategy:standard momentum_hs300 [--origin research_replication|self_research]

# 旁路由
/auto-strategy:experience momentum_hs300
```
