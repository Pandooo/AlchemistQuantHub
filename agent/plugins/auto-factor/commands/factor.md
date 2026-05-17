---
name: factor
description: 因子研究流程总控。扫描所有因子状态、基于条件路由引导下一步操作。触发词：/auto-factor:factor、因子流程、因子状态
argument-hint: [factor_name]
allowed-tools: [Read, Glob, Grep, Bash, AskUserQuestion]
---

# /auto-factor:factor — 流程总控

## 用途

扫描 `factor/research/` 下所有因子的流程状态，以仪表盘形式展示进度，并基于**条件路由**自动执行下一步操作。

## 执行模式

**自动执行**：检测到下一步后直接调用对应 skill 执行，不等待用户确认。
**中断条件**：仅在以下情况使用 AskUserQuestion 中断执行流程：
1. 命中用户决策点（见路由表中标注"询问用户"的节点）
2. 执行过程中出现错误或异常
3. 用户明确要求停止

每个 skill 执行完毕后，自动重新扫描状态，继续路由到下一步，直到流程完成或遇到中断条件。

## 流程图（条件路由）

```
[入口/factor]
    │
    ▼
spec (Phase 1) ←── 经验前视检索 (§0.5, 读 .data/experience/)
    │
    ├─ 有原始研报 → 询问用户 ─→ align (spec-only, 增强审计: subagent 逐节 + 综合复审)
    │                                │
    │                                ├─ 有高优先级补充 → spec (更新 SPEC)
    │                                └─ 无重大遗漏 → construct
    │
    └─ 无研报/用户跳过 ──→ construct (Phase 2)  ←── CP0-2 smoke 失败时经验辅助 (读 .data/experience/)
                              │   - factor.py (BaseFactor)
                              │   - rounds/r{N}/ 目录 (强制创建)
                              │   - rounds/r{N}/strategy.py (条件 — SPEC 含配套策略时)
                              │
                              └─ → backtest (Phase 3, 双阶段)
                                              │
                                              ├─ Phase A 因子值计算 (硬, FactorRunner)
                                              │   → rounds/r{N}/factors/{FACTOR_CODE}/  各 Factor 类一目录
                                              │   → score / ic / groups / 8 字段 / FACTOR_REPORT
                                              │   → 业务嗅探 SUSPECT 检测
                                              │
                                              ├─ Phase B 策略复现 (可选, RQAlphaPlus)
                                              │   仅当 rounds/r{N}/strategy.py 存在
                                              │   → rounds/r{N}/strategies/{STRATEGY}/  各策略 class 一目录
                                              │   → NAV / 统计 / BACKTEST_REPORT
                                              │   → ★ 不入 strategy/standard/, 仅用于评估因子
                                              │
                                              ├─ 业务嗅探 SUSPECT → 询问用户 (修代码 / 排查 quant_core / 显式覆盖)
                                              │
                                              ├─ 有研报 + 差距 → 询问用户 → align (full, 七层检查)
                                              │                                 │
                                              │                   ├─ Layer 6 经验后视检索 (读 .data/experience/)
                                              │                   ├─ 可执行优化 → construct (迭代)
                                              │                   └─ 差距可接受 → standard
                                              │
                                              └─ 可接受/无研报 ─────询问用户──→ standard (Phase 4)
                                                                                    │
                                                                     ┌──────────────┴──────────────┐
                                                                     │                             │
                                                                     ▼                             ▼
                                                                 ops 提取                     经验蒸馏
                                                              (询问用户→git)             (写 .data/experience/)
                                                                     │                             │
                                                                     └──────────────┬──────────────┘
                                                                                    │
                                                                                    ▼
                                                                               流程结束
```

## 流程进度维护 (★ 由本 command 统一维护, SPEC 不维护)

**仪表盘文件**: `factor/research/catalog.yaml` — 自动扫盘聚合所有 research 因子的端到端进度. **本 command 是唯一维护方**, 各 skill (spec/construct/...) 不直接写本文件, 完成自身阶段后由本 command 重建.

**catalog.yaml schema**:
```yaml
# 派生索引, 由 /auto-factor 重建, 不手改
generated_at: 2026-05-11T15:30:00
factors:
  - factor_code: ANALYST_FORECAST_BIAS
    user: panyue
    path: factor/research/panyue/analyst_forecast_bias/
    spec_version: v1.5
    phases:
      spec: ✅ completed (2026-05-10)
      align_spec_only: ✅ completed (r1)
      matrix_build: ✅ completed
      construct: ✅ completed (r1)                     # 含 r1/ 目录创建 + (条件) strategy.py
      backtest_factors: ✅ completed (r1, no SUSPECT)  # Phase A: rounds/r1/factors/*
      backtest_strategies: ✅ completed (r1)           # Phase B: rounds/r1/strategies/* (或 ⏭ skipped)
      align_full: ✅ completed (r1)
      standardize: ⏳ pending
      experience: ⏳ pending
    latest_round: r2
    audit_status: passed_with_partial
```

**状态枚举**: ⏳ pending / 🔄 in_progress / ✅ completed / ⚠️ partial / ❌ failed / ⏭ skipped

> **禁止**: 任何 skill 创建独立 `PIPELINE_PLAN.md / progress.md / status.md`. 全局进度只看 `factor/research/catalog.yaml`. 跨 round 进度由 `rounds/r{N}/_metadata.json` 各自维护 (round 级).

## 执行步骤

### Step 1: 扫描因子状态 (重建 catalog.yaml)

**首选: 调脚本一键重建** (P2 派生原则, 不手维护 catalog.yaml):

```bash
.venv/bin/python3 agent/plugins/auto-factor/skills/factor/scripts/rebuild_catalog.py
```

脚本扫 `factor/research/*/SPEC.md` (header) + `rounds/r*/_metadata.json` 派生 catalog. 主 agent 仅在以下情况手工 Edit catalog.yaml:
- 需要在 `data_readiness` / `known_gaps` / `spec_v0X_resolved` 等**派生外的人工注解字段**追加业务上下文
- 派生失效时 (e.g. _metadata.json 缺字段), 用 Edit 临时补丁后修复 _metadata 再 rebuild

**次选: 主 agent 自主扫盘** (脚本未覆盖场景):

调 `quant_core.factor.FactorRegistry().discover(refresh=True).list_factors()` 获取所有因子 FactorEntry (含 factor_code / source / user / path / factor_cls), 然后对每个 research 因子检测以下产物 + 写入 `factor/research/catalog.yaml`:

| 阶段 | 完成标志 | 说明 |
|------|----------|------|
| Phase 1 (SPEC) | `factor/research/{path}/SPEC.md` 存在 | `{path}` = `{user}/{name}` |
| Phase 2 (construct) | `factor/research/{path}/exploration/factor.py` + `rounds/r*/_metadata.json` 存在 | r{N} 由 construct 创建; strategy.py 条件存在 |
| Phase 3-A (backtest factors) | `rounds/r*/factors/{FACTOR_CODE}/factor_quick_check.json` 存在 | 硬任务, 每个 Factor 类一目录 |
| Phase 3-B (backtest strategies) | `rounds/r*/strategies/{STRATEGY}/_nav.parquet` 存在 (有 strategy.py 时) | 可选, 无 strategy.py → skipped |
| Phase 3 顶层 | `rounds/r*/BACKTEST_REPORT.md` 存在 | 含 Phase A/B 汇总 + 业务嗅探节 |
| Phase 4 (标准化) | `factor/standard/{cat}/{name}/v*/` 下有版本目录 | 入库 gate: backtest_suspect 必须解决 |
| 经验 | `.data/experience/{user}/factors/{name}_{version}.md` 存在 | 旁路由 |
| ops 组件 | `quant_core/factor/ops/operators/{name}.md` 存在 | 旁路由, 仅可提取的算子/形式 |

> **路径查找**: 始终通过 `FactorRegistry().discover()` 动态扫盘获取 `FactorEntry.path` → `factor/research/{user}/{name}/exploration/factor.py` (research) 或 `factor/standard/{cat}/{name}/v{N}/factor.py` (standard). `_path_index.yaml` 范式已废弃.

### Step 2: 检测因子上下文属性

对目标因子额外检测:

| 属性 | 检测方法 |
|------|---------|
| `has_source_report` | SPEC.md 中是否有 `## 来源` 章节且包含报告标题/地址 |
| `doc_id` | SPEC.md `## 来源` 中的 `文献ID` 字段; 或从 prompt 参数中提取 |
| `latest_round` | 扫描 `rounds/r*` 目录，取最大轮次号 |
| `latest_round_phases` | 读取最新轮次 `_metadata.json` 中的 phases |
| `backtest_gap_exists` | 最新 BACKTEST_REPORT.md 中指标与 SPEC 预期是否有显著偏差 |
| `origin` | SPEC.md 的 `## 来源类型` 字段：`research_replication` 或 `matrix_derived` |
| `has_ops_candidate` | 标准化扫描发现可提取的共享算子/公式 |

### Step 3: 输出状态仪表盘

以表格形式展示所有因子及其当前阶段:

```
| 因子名 | SPEC | 代码 | 验证 | 回测 | 标准 | 经验 | ops | 轮次 | 有研报 | 下一步 |
|--------|------|------|------|------|------|------|-----|------|--------|--------|
| xxx    | ✅   | ✅   | ✅   | ✅   | ✅   | ⬜   | ⬜  | r2   | 是     | 旁路由进行中 |
```

> **ops 列**: 仅对存在可提取算子的因子显示 ✅/⬜，无候选显示 `—`。

### Step 4: 条件路由 → 自动执行

根据因子状态和上下文属性，**直接调用**对应 skill 执行下一步（除非命中用户决策点）。
每个 skill 完成后，回到 Step 1 重新扫描，继续执行，直到：
- 流程全部完成（标准化后两条旁路由均已完成）
- 命中用户决策点，等待回答后继续
- 执行出错，报告后等待用户指示
- 用户明确要求停止

#### 路由表

##### 查重守卫 (Spec Phase 之前)

研究启动前，如果 prompt 中携带 `文献ID`（doc_id），执行查重 (literature 与研究阶段已解耦, 文献池不再记录 linked_factor):

```bash
grep -r "文献ID.*{doc_id}" factor/research/*/SPEC.md
```

**命中** → AskUserQuestion: "该文献已有对应因子 `{factor_name}`（路径: {path}），要查看现有因子进度还是新建独立研究？"
**未命中** → 继续路由。

##### 主线 (Phase 1 → Phase 4)

| 当前完成状态 | 条件 | 下一步 | AI 行为 |
|-------------|------|--------|---------|
| 无任何产物 | — | `/auto-factor:spec` | **直接执行**（先执行查重守卫） |
| spec 完成 | `has_source_report=true` | 询问用户 | **询问**: "SPEC 基于研报生成，要先做 `/auto-factor:align --mode spec-only` 对齐检查，还是直接进入 `/auto-factor:construct`？" |
| spec 完成 | `has_source_report=false` | `/auto-factor:construct` | **直接执行**（construct §2.1 会自动检查数据就绪状态，缺失数据时询问用户选择数据源后路由到 `/auto-data`） |
| align(spec-only) 完成 | 有高优先级补充项 | `/auto-factor:spec` | **直接执行**（更新 SPEC） |
| align(spec-only) 完成 | 无重大遗漏 | `/auto-factor:construct` | **直接执行** |
| construct 中 | SPEC 引用了 ops 算子但 catalog 中不存在 | `/auto-factor:ops --action build` | **直接执行**（创建缺失算子后继续 construct） |
| construct 完成 | — | `/auto-factor:backtest` | **直接执行**（先跑 Phase A factors/, 若 strategy.py 存在再跑 Phase B strategies/） |
| backtest 完成 | `backtest_suspect=true` | 询问用户 | **询问**: "Phase A 业务嗅探触发 SUSPECT (单调性紊乱 / 极端 IC/Sharpe / 累计 IC 斜率), 需要修代码 / 排查 quant_core 上游 / 显式覆盖。详见 rounds/r{N}/factors/{FACTOR}/FACTOR_REPORT.md 业务嗅探节" |
| backtest 完成 | `has_source_report=true` 且差距存在 | 询问用户 | **询问**: "回测结果与论文有显著差距，要做 `/auto-factor:align --mode full` 差距分析，还是直接接受结果？" |
| backtest 完成 | 可接受 或 `has_source_report=false` | 询问用户 → `/auto-factor:standard` | **询问**: "回测可接受, 进入 standard 化入库?" |
| align(full) 完成 | 有可执行优化 | 询问用户 | **询问**: "对齐分析给出了优化方向，要迭代优化还是接受当前结果？" — **若用户选迭代，必须遵守 `skills/factor/align/references/iteration_principles.md`** |
| align(full) 完成 | 差距可接受 | `/auto-factor:standard` | **直接执行** |

> 迭代核心理念 (r2+ 迭代时必读): 详见 `skills/factor/align/references/iteration_principles.md`

##### 旁路由 (standard 完成后并行触发)

标准化完成后，以下两条旁路由**并行判断并依次执行**（非阻塞关系，各自独立完成）:

| 旁路由 | 条件 | 下一步 | AI 行为 |
|--------|------|--------|---------|
| ops 提取 | `standard 完成 + has_ops_candidate=true` | 询问用户 | **询问**: "标准化扫描发现可提取的共享算子，要通过 `/auto-factor:ops --action merge` 提取到 quant_core/factor/ops/，还是跳过？" → 用户确认后执行，提交 git |
| ops 提取 | `standard 完成 + has_ops_candidate=false` | 跳过 | 无候选算子，自动跳过 |
| 经验蒸馏 | `standard 完成` | `/auto-factor:experience` | **直接执行**（产物写入 `.data/experience/{user}/factors/` + `entries/`）|

两条旁路由全部完成（含跳过）后，流程结束。

> **matrix_derived 简化分支**: `origin=matrix_derived` 类因子 (基于 matrix 字段直接公式衍生, 无研报对齐需求) 不走主线 4 步, 直接调 `/auto-factor:standard --origin matrix_derived` 简化分支, 跳过 spec/construct/backtest/align。详见 `skills/factor/standard/SKILL.md` §双路径分支。

> **经验读写闭环**: 经验不仅在标准化后写入（旁路由），还在主线流程中被读取——spec 执行前视经验检索（§0.5）、construct checkpoint 失败时触发经验辅助、align full 模式执行后视经验检索（Layer 6）。这些检索行为是各 skill 的内部逻辑，不影响编排路由。详见 `skills/factor/experience/references/retrieval_protocol.md`。

> **用户决策点**: 上述路由表中所有"询问用户"行均通过 AskUserQuestion 触发；其余节点直接执行；执行错误用 AskUserQuestion 报告并等待指示。

## 跳步规则

### 安全跳步 (可直接执行)

| 跳步 | 场景 | 处理 |
|------|------|------|
| 跳过 Phase 2 | 用户已有现成代码, 直接 `/auto-factor:backtest` | 检查代码存在 |
| 跳过 Phase 3 | 老因子已有回测结果, 直接 `/auto-factor:standard` | 检查 rounds/r*/factors/{FACTOR_CODE}/factor_quick_check.json 存在 + backtest_suspect 已解决 |
| 跳过 align | 无原始研报, 或用户主动跳过 | 自动跳过 |

### 需确认的跳步 (使用 AskUserQuestion)

| 跳步 | 风险 | AI 应该说 |
|------|------|-----------|
| 跳过 Phase 1 直接构建 | SPEC 不存在, 无法对齐逻辑 | "没有 SPEC, 要先跑 spec 还是基于代码反向生成?" |
| 跳过 Phase 1+2 直接回测 | 无 SPEC 则无异常检测基线 | "没有 SPEC 预期, 无法判断回测异常, 是否先补 SPEC?" |
| backtest_suspect 触发后强行 standard | 可能掩盖前视偏差或业务异常 | "业务嗅探触发 SUSPECT, 入库前必须排查或显式覆盖。详见 BACKTEST_REPORT.md 业务嗅探节" |

### 禁止跳步

无回测结果直接标准化 → 拒绝（无产物可标准化）。

## 多因子并行 / 迭代轮次

- 每个因子的流程状态独立跟踪，不互相干扰
- backtest/align 共享轮次号 (`rounds/r{N}`)；当前轮次已有该阶段报告时自动创建新轮次。`_metadata.json` 记录状态，`latest` symlink 指向最新轮次
