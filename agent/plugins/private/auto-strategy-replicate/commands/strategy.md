---
name: strategy
description: 策略模块主路由 — 4 步主线 (spec→construct→backtest→standard) + align 条件触发 + experience 旁路由. 触发词：/auto-strategy-replicate:strategy、新策略、策略研究
argument-hint: [strategy_name]
allowed-tools: [Read, Glob, Grep, Bash, Write, Edit, AskUserQuestion]
# ── 流程编排 (command 自身仅做路由, 实际产物由下游 skill 落) ──
phase: orchestrator
depends-on: []
produces:
  - "strategy/research/<user>/<cat>/<name>/manifest.json (pipeline_method 事实源)"
  - "StateIndex strategy_research 实体 (本 command 唯一维护)"
  - "本 command 仅编排, 实际产物由下游 skill 产出: SPEC.md → strategy.py → BACKTEST_REPORT.md → [ALIGN_REPORT.md] → strategy/standard/<cat>/<name>/v{N}/"
next: 条件路由 — spec / construct / backtest / align / standard / experience 之一  # 详见 §3
skip-allowed: true
---

# /auto-strategy-replicate:strategy — 策略主路由

## §1 用途

策略模块的总入口编排器. 根据策略当前阶段路由到对应 skill, 直到流程完成或命中用户决策点.

- **输入**: 策略名 / 研报 PDF / 自由意图
- **输出**: 完整流水线产物 (SPEC.md → strategy.py → BACKTEST_REPORT.md → [ALIGN_REPORT.md] → strategy/standard/<cat>/<name>/v{N}/)

**流程事实源**: `strategy/research/<user>/<cat>/<name>/manifest.json` 记录 `pipeline_method` (哪个 private plugin / 哪套方法驱动)。当前默认是 `auto-strategy-replicate`; StateIndex 统一管理实体状态。

## §2 流水线总览

```
[入口/strategy {name}]
    │
    ├─ Phase 1: spec        → strategy/research/{user}/{cat}/{name}/SPEC.md
    │   └─ AskUser: 有研报来源? → /auto-strategy-replicate:align(spec-only) | /auto-strategy-replicate:construct
    │
    ├─ Phase 2: construct   → exploration/strategy.py + rounds/r{N}/CONSTRUCT_LOG.md
    │   └─ CP1-3 PASS (代码可跑 + 约束按需启用); 不验数值 (归 align)
    │
    ├─ Phase 3: backtest    → rounds/r{N}/BACKTEST_REPORT.md (NAV / 夏普 / 业务嗅探)
    │   └─ 异常指标 / 与研报有差距 → /auto-strategy-replicate:align --mode full
    │
    ├─ (条件触发) align     → rounds/r{N}/ALIGN_REPORT.md (4 层归因 DATA/IMPLICIT/CODE)
    │   └─ 有可执行优化 → AskUser 迭代 construct vs 接受
    │
    └─ Phase 4: standard    → strategy/standard/<cat>/<name>/v{N}/
        └─ 完成后 → /auto-strategy-replicate:experience (旁路由)
```

> **设计**: 无独立 debug 阶段. 前视防御由 rqalpha event loop + history_bars 物理切片 + StrategyBase 0 数据耦合保证; 数值偏离归 align 4 层归因. 跟 auto-factor-replicate 同款 (factor 也无 debug).

## §3 路由表

### 3.1 检测策略当前阶段 (扫盘)

扫描 `strategy/research/{user}/{cat}/{name}/`:

| 检测项 | 方法 |
|------|------|
| `has_spec` | SPEC.md 存在 + 通过 [[agent/skills/strategy/spec/scripts/validate_spec.py\|validate_spec.py]] / [[agent/skills/strategy/spec/scripts/post_spec_check.py\|post_spec_check.py]] |
| `has_code` | exploration/strategy.py 存在 + 可加载 (StrategyBase 子类 + prepare() hook) |
| `has_construct_log` | rounds/r{N}/CONSTRUCT_LOG.md + 总体 PASS |
| `has_backtest` | rounds/r{N}/BACKTEST_REPORT.md + phases.backtest = done |
| `has_align` | rounds/r{N}/ALIGN_REPORT.md + phases.align = done |
| `has_standard` | strategy/standard/<cat>/<name>/latest 存在 |
| `origin` | SPEC.md `## 来源类型`: research_replication / self_designed / tool_framework |
| `has_source_report` | SPEC.md 含 `## 来源` (研报标题/作者/地址) |
| `pipeline_method` | `manifest.json#pipeline_method`: `plugin / method / workflow_kind / entry_command` |

### 3.2 主线路由 (Phase 1 → Phase 4)

| 当前状态 | 条件 | 下一步 |
|---------|------|--------|
| 无任何产物 | — | [[agent/skills/strategy/spec/SKILL.md\|spec]] |
| spec 完成 | `has_source_report=true` | **询问**: "SPEC 基于研报, 要先做 [[agent/skills/strategy/align/SKILL.md\|align]] `--mode spec-only` 对齐, 还是直接 [[agent/skills/strategy/construct/SKILL.md\|construct]]?" |
| spec 完成 | `has_source_report=false` | [[agent/skills/strategy/construct/SKILL.md\|construct]] |
| align(spec-only) 完成 | 有重大遗漏 | [[agent/skills/strategy/spec/SKILL.md\|spec]] (更新 SPEC) |
| align(spec-only) 完成 | 无重大遗漏 | [[agent/skills/strategy/construct/SKILL.md\|construct]] |
| construct 完成 | — | [[agent/skills/strategy/backtest/SKILL.md\|backtest]] |
| backtest 完成 | `has_source_report=true` 且差距存在 | **询问**: "回测与论文有显著差距, [[agent/skills/strategy/align/SKILL.md\|align]] `--mode full` 差距分析 vs 接受结果?" |
| backtest 完成 | 异常 (Sharpe / 年化超 SPEC 预期 2×+) | [[agent/skills/strategy/align/SKILL.md\|align]] `--mode full` (异常走 4 层归因) |
| backtest 完成 | 可接受 / 自研 | **询问**: "回测可接受, 进入 [[agent/skills/strategy/standard/SKILL.md\|standard]] 化入库?" |
| align(full) 完成 | 有可执行优化 | **询问**: "align 给出优化方向, 迭代 [[agent/skills/strategy/construct/SKILL.md\|construct]] vs 接受?" |
| align(full) 完成 | 差距可接受 | [[agent/skills/strategy/standard/SKILL.md\|standard]] |

### 3.3 旁路由 (standard 完成后)

| 旁路由 | 条件 | 下一步 |
|--------|------|--------|
| 经验蒸馏 | standard 完成 | [[agent/skills/strategy/experience/SKILL.md\|experience]] — 产物写入 `.data/experience/auto-strategy-replicate/{user}/` |

## §4 用户决策点 (AskUserQuestion 触发)

主线流程中只有以下点需停下询问用户; 其他节点直接执行:

- spec 完成且有研报 → 是否走 align(spec-only)
- backtest 完成且与论文有差距 → 是否走 align(full)
- backtest 完成可接受 → 进入 standard?
- align(full) 完成有优化方向 → 迭代 vs 接受
- 异常 / 失败 → 报告并等指示

## §5 与 auto-factor-replicate 路径区别

| 维度 | auto-factor-replicate | auto-strategy-replicate |
|------|------------|---------------|
| 流水线步数 | 5/6 步 (含 matrix_derived 简化分支) | 4 步主线 (spec → construct → backtest → standard) + align 条件触发 + experience 旁路由 |
| 输出 | 因子值 / IC / 分组 | NAV / 夏普 / 归因 |
| 代码模板 | `factor.py` (Factor.calc 逐 bar) | `strategy.py` 完整 StrategyBase (init / prepare / handle_bar 等) |
| origin | research_replication / matrix_derived | research_replication / self_designed / tool_framework |
| sub units | sub_factors (中间量) | sub_strategies (策略组合 / 多空对冲) |

## §6 调用方式

```bash
# 刷新 strategy research manifest + 触发 StateIndex 扫描
.venv/bin/python3 agent/plugins/private/auto-strategy-replicate/scripts/rebuild_catalog.py

# 全自动跑流水线 (从入口到 standard)
/auto-strategy-replicate:strategy momentum_hs300

# 跳到特定 phase
/auto-strategy-replicate:spec momentum_hs300
/auto-strategy-replicate:construct momentum_hs300
/auto-strategy-replicate:backtest momentum_hs300
/auto-strategy-replicate:align momentum_hs300 [--mode spec-only|full]
/auto-strategy-replicate:standard momentum_hs300 [--origin research_replication|self_designed]

# 旁路由
/auto-strategy-replicate:experience momentum_hs300
```

## §7 关联资源

| 类型 | 资源 | 用途 |
|------|------|------|
| skill (主线) | [[agent/skills/strategy/spec/SKILL.md\|spec]] | Phase 1 SPEC 生成 |
| skill (主线) | [[agent/skills/strategy/construct/SKILL.md\|construct]] | Phase 2 strategy.py 渲染 + CP1-3 smoke |
| skill (主线) | [[agent/skills/strategy/backtest/SKILL.md\|backtest]] | Phase 3 StrategyRunner 跑全区间 + 业务嗅探 |
| skill (主线) | [[agent/skills/strategy/align/SKILL.md\|align]] | spec-only / full 对齐审计 (条件触发) |
| skill (主线) | [[agent/skills/strategy/standard/SKILL.md\|standard]] | Phase 4 标准化入库 |
| skill (旁路由) | [[agent/skills/strategy/experience/SKILL.md\|experience]] | 经验蒸馏 (standard 后强制) |
| skill (跨插件) | [[agent/skills/data/matrix-build/SKILL.md\|matrix-build]] | 数据缺口补齐 |
| skill (跨插件) | [[agent/skills/factor/standard/SKILL.md\|factor/standard]] | 上游因子入库 (策略 cache_inputs 引用) |
| 脚本 | [[agent/plugins/private/auto-strategy-replicate/scripts/rebuild_catalog.py\|rebuild_catalog.py]] | manifest 刷新 + StateIndex 扫描 |
| 派生产物 | `strategy/research/<user>/<cat>/<name>/manifest.json` | per-research 流水线方法事实源 |
| 派生产物 | StateIndex (`query.list_entities("strategy_research")`) | 全局状态仪表盘 |
| 派生产物 | `strategy/research/{user}/{cat}/{name}/SPEC.md` | Phase 1 输出 |
| 派生产物 | `strategy/research/{user}/{cat}/{name}/exploration/strategy.py` | Phase 2 输出 |
| 派生产物 | `rounds/r{N}/strategies/{STRATEGY_CODE}/` | Phase 3 单策略产物目录 |
| 派生产物 | `rounds/r{N}/BACKTEST_REPORT.md` + `ALIGN_REPORT.md` | 顶层汇总 |
| 派生产物 | `strategy/standard/<cat>/<name>/v{N}/` | Phase 4 标准包 |
| 经验落点 | `.data/experience/auto-strategy-replicate/{user}/` | standard 后旁路由写入 |
