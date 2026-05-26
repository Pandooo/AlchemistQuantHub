---
name: factor
description: 因子复现流程总控。扫描所有因子状态、基于条件路由引导下一步操作。触发词：/auto-factor-replicate:factor、因子复现、因子流程、因子状态
argument-hint: [factor_name]
allowed-tools: [Read, Glob, Grep, Bash, AskUserQuestion]
# ── 流程编排 (command 自身仅做路由, 实际产物由下游 skill 落) ──
phase: orchestrator
depends-on: []
produces:
  - "factor/research/<user>/<name>/manifest.json (pipeline_method 事实源)"
  - "factor/research/catalog.yaml (本 command 唯一维护的派生索引)"
next: 条件路由 — spec / construct / backtest / align / standard / experience 之一  # 详见 §4.3
skip-allowed: true  # 无新输入时本 command 仅做状态扫描
---

# /auto-factor-replicate:factor — 因子复现流程总控

## §1 用途与执行模式

扫描 `factor/research/` 下所有因子的流程状态，以仪表盘形式展示进度，并基于**条件路由**自动执行下一步：检测到下一步后直接调用对应 skill，不等待用户确认；每个 skill 执行完毕后自动重新扫描状态，继续路由，直到流程完成或遇到中断条件。

**中断条件** (仅以下情况使用 AskUserQuestion 中断)：

1. 命中用户决策点（见 §4 路由表中标注"询问用户"的节点）
2. 执行过程中出现错误或异常
3. 用户明确要求停止

## §2 流程图（条件路由）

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
                              │
                              └─ → backtest (Phase 3, FactorRunner)
                                              │
                                              ├─ 因子值计算 (FactorRunner)
                                              │   → rounds/r{N}/factors/{FACTOR_CODE}/  各 Factor 类一目录
                                              │   → score / ic / groups / 8 字段 / FACTOR_REPORT
                                              │
                                              ├─ 有研报 + 差距 → 询问用户 → align (full, 七层检查)
                                              │                                 │
                                              │                   ├─ Layer 6 经验后视检索 (读 .data/experience/)
                                              │                   ├─ 可执行优化 → construct (迭代)
                                              │                   └─ 差距可接受 → standard
                                              │
                                              └─ 可接受/无研报 ─────询问用户──→ standard (Phase 4)
                                                                                    │
                                                                                    ▼
                                                                               经验蒸馏
                                                                         (写 .data/experience/)
                                                                                    │
                                                                                    ▼
                                                                               流程结束
```

## §3 状态仪表盘 (catalog.yaml)

**流程事实源**: `factor/research/<user>/<name>/manifest.json` — 每个研究项目一份, 记录 `pipeline_method` (哪个 private plugin / 哪套方法驱动)。当前默认是 `auto-factor-replicate / research_replication`; 未来 `auto-factor-*` plugin 可写入自己的方法。

**仪表盘文件**: `factor/research/catalog.yaml` — 派生索引，由本 command **唯一维护**，各 skill (spec/construct/...) 不直接写入，完成自身阶段后由本 command 重建。

**重建脚本** (P2 派生原则，优先调脚本，不手维护):

```bash
.venv/bin/python3 agent/plugins/private/auto-factor-replicate/scripts/rebuild_catalog.py
```

脚本扫 `manifest.json` + `factor/research/*/SPEC.md` (header) + `rounds/r*/_metadata.json` 派生 catalog；manifest 缺失时会补默认 `pipeline_method`。主 agent 仅在以下情况手工 Edit：

- 需要在 `data_readiness` / `known_gaps` / `spec_v0X_resolved` 等**派生外的人工注解字段**追加业务上下文
- 派生失效时 (e.g. _metadata.json 缺字段)，用 Edit 临时补丁后修复 _metadata 再 rebuild

**schema 示例**:

```yaml
# 派生索引, 由 /auto-factor-replicate 重建, 不手改
generated_at: 2026-05-11T15:30:00
factors:
  - factor_code: EXAMPLE_FACTOR
    user: panyue
    path: factor/research/panyue/example_factor/
    manifest_path: factor/research/panyue/example_factor/manifest.json
    pipeline_method:
      plugin: auto-factor-replicate
      method: research_replication
      workflow_kind: replication
      entry_command: /auto-factor-replicate:factor
    spec_version: v1.5
    phases:
      spec: ✅ completed (2026-05-10)
      align_spec_only: ✅ completed (r1)
      matrix_build: ✅ completed
      construct: ✅ completed (r1)
      backtest: ✅ completed (r1)                      # rounds/r1/factors/*
      align_full: ✅ completed (r1)
      standardize: ⏳ pending
      experience: ⏳ pending
    latest_round: r2
    audit_status: passed_with_partial
```

**状态枚举**: ⏳ pending / 🔄 in_progress / ✅ completed / ⚠️ partial / ❌ failed / ⏭ skipped

> **禁止**: 任何 skill 创建独立 `PIPELINE_PLAN.md / progress.md / status.md`。全局进度只看 `factor/research/catalog.yaml`；流程方法只看 `manifest.json#pipeline_method`；跨 round 进度由 `rounds/r{N}/_metadata.json` 各自维护 (round 级)。

## §4 执行步骤

### Step 1: 扫描因子状态 + 上下文检测

**首选**: 调 [[agent/plugins/private/auto-factor-replicate/scripts/rebuild_catalog.py|rebuild_catalog.py]] 一键重建 catalog.yaml。

**次选**: 主 agent 自主扫盘 — 调 `quant_core.factor.FactorRegistry().discover(refresh=True).list_factors()` 获取所有因子 FactorEntry (含 factor_code / source / user / path / factor_cls)，然后对每个 research 因子检测产物并写入 catalog.yaml。

**阶段完成标志**:

| 阶段 | 完成标志 | 说明 |
|------|----------|------|
| Phase 1 (SPEC) | `factor/research/{path}/SPEC.md` 存在 | `{path}` = `{user}/{name}` |
| Phase 2 (construct) | `factor/research/{path}/exploration/factor.py` + `rounds/r*/_metadata.json` 存在 | r{N} 由 construct 创建 |
| Phase 2 数据支线 | `data/pipeline/sources/<group>/<dataset>/` 或 research 临时 `exploration/build*matrix*.py` | raw→matrix 构建脚本属于数据缺口补齐，不属于 construct 标准产物 |
| Phase 3 (backtest) | `rounds/r*/factors/{FACTOR_CODE}/factor_quick_check.json` 存在 | FactorRunner，每个 Factor 类一目录 |
| Phase 3 顶层 | `rounds/r*/BACKTEST_REPORT.md` 存在 | 因子核心结果汇总 |
| Phase 4 (标准化) | `factor/standard/{cat}/{name}/v*/` 下有版本目录 | |
| 经验 | `.data/experience/auto-factor-replicate/{user}/factors/{name}_{version}.md` 存在 | 旁路由 |

**目标因子上下文属性**:

| 属性 | 检测方法 |
|------|---------|
| `has_source_report` | SPEC.md 中是否有 `## 来源` 章节且包含报告标题/地址 |
| `doc_id` | SPEC.md `## 来源` 中的 `文献ID` 字段；或从 prompt 参数中提取 |
| `latest_round` | 扫描 `rounds/r*` 目录，取最大轮次号 |
| `latest_round_phases` | 读取最新轮次 `_metadata.json` 中的 phases |
| `backtest_gap_exists` | 最新 BACKTEST_REPORT.md 中指标与 SPEC 预期是否有显著偏差 |
| `origin` | SPEC.md 的 `## 来源类型` 字段：`research_replication` 或 `matrix_derived` |
| `pipeline_method` | `manifest.json#pipeline_method`: `plugin / method / workflow_kind / entry_command` |

> **路径查找**: 始终通过 `FactorRegistry().discover()` 动态扫盘获取 `FactorEntry.path` → research 因子定位到 `factor/research/{user}/{name}/exploration/factor.py`，standard 因子定位到 `factor/standard/{cat}/{name}/v{N}/factor.py`。`_path_index.yaml` 范式已废弃。

### Step 2: 输出状态仪表盘

以表格形式展示所有因子及其当前阶段:

```
| 因子名 | SPEC | 代码 | 验证 | 回测 | 标准 | 经验 | 轮次 | 有研报 | 下一步 |
|--------|------|------|------|------|------|------|------|--------|--------|
| xxx    | ✅   | ✅   | ✅   | ✅   | ✅   | ⬜   | r2   | 是     | 旁路由进行中 |
```

### Step 3: 条件路由 → 自动执行

根据因子状态和上下文属性，**直接调用**对应 skill 执行下一步（除非命中用户决策点）。每个 skill 完成后回到 Step 1 重新扫描，直到：

- 流程全部完成（标准化后旁路由也完成）
- 命中用户决策点，等待回答后继续
- 执行出错，报告后等待用户指示
- 用户明确要求停止

#### 3.1 查重守卫 (Spec Phase 之前)

研究启动前，如果 prompt 中携带 `文献ID`（doc_id），执行查重 (literature 与研究阶段已解耦，文献池不再记录 linked_factor):

```bash
grep -r "文献ID.*{doc_id}" factor/research/*/SPEC.md
```

- **命中** → AskUserQuestion: "该文献已有对应因子 `{factor_name}`（路径: {path}），要查看现有因子进度还是新建独立研究？"
- **未命中** → 继续路由。

#### 3.2 主线路由 (Phase 1 → Phase 4)

| 当前完成状态 | 条件 | 下一步 |
|-------------|------|--------|
| 无任何产物 | — | [[agent/skills/factor/spec/SKILL.md\|spec]] (先执行 §3.1 查重守卫) |
| spec 完成 | `has_source_report=true` | **询问**: "SPEC 基于研报生成，要先做 [[agent/skills/factor/align/SKILL.md\|align]] `--mode spec-only` 对齐检查，还是直接进入 [[agent/skills/factor/construct/SKILL.md\|construct]]？" |
| spec 完成 | `has_source_report=false` | [[agent/skills/factor/construct/SKILL.md\|construct]] (其 §2.1 自动检查数据就绪，缺失时询问用户后路由到 [[agent/skills/data/matrix-build/SKILL.md\|/auto-data]]) |
| align(spec-only) 完成 | 有高优先级补充项 | [[agent/skills/factor/spec/SKILL.md\|spec]] (更新 SPEC) |
| align(spec-only) 完成 | 无重大遗漏 | [[agent/skills/factor/construct/SKILL.md\|construct]] |
| construct 完成 | — | [[agent/skills/factor/backtest/SKILL.md\|backtest]] (FactorRunner 跑所有 Factor 类 → factors/) |
| backtest 完成 | `has_source_report=true` 且差距存在 | **询问**: "回测结果与论文有显著差距，要做 [[agent/skills/factor/align/SKILL.md\|align]] `--mode full` 差距分析，还是直接接受结果？" |
| backtest 完成 | 可接受 或 `has_source_report=false` | **询问**: "回测可接受, 进入 [[agent/skills/factor/standard/SKILL.md\|standard]] 化入库?" |
| align(full) 完成 | 有可执行优化 | **询问**: "对齐分析给出了优化方向，要迭代优化还是接受当前结果？" — 若用户选迭代，**必须遵守 [[agent/skills/factor/align/references/iteration_principles.md\|iteration_principles.md]]** |
| align(full) 完成 | 差距可接受 | [[agent/skills/factor/standard/SKILL.md\|standard]] |

> 路由表行为约定: **标注"询问"** 的节点通过 AskUserQuestion 触发；其余直接执行；执行错误用 AskUserQuestion 报告并等待指示。

#### 3.3 数据缺口补齐子流程 (Phase 2 内嵌)

当 construct §2.1 或 backtest dry-load 发现缺 matrix 时，进入数据支线，而不是在 factor.py 内绕过数据层:

| 路径 | 条件 | AI 行为 |
|---|---|---|
| 直接注册到 data pipeline | matrix 语义明确、可复用、或原始数据转换稳定 | 调 [[agent/skills/data/matrix-build/SKILL.md\|/auto-data:matrix-build]]，在 `data/pipeline/sources/<group>/<dataset>/` 建 README/CLI/脚本并落 matrix |
| 先落 research 草稿 | 特征工程还在 r1 探索，需要快速验证报告未披露细节 | 可临时写 `exploration/build*matrix*.py`，SPEC 标 `provisional_matrix_builder`；进入 standard 前迁移到 data pipeline |

standard 节点会校验: 若 research 私有脚本仍含 raw→matrix 实逻辑，标准化拒绝。standard 包只保留因子定义与 matrix 依赖，不携带 matrix 构建脚本。

#### 3.4 旁路由 (standard 完成后)

| 旁路由 | 条件 | 下一步 |
|--------|------|--------|
| 经验蒸馏 | standard 完成 | [[agent/skills/factor/experience/SKILL.md\|experience]] — 产物写入 `.data/experience/auto-factor-replicate/{user}/factors/` + `entries/` |

经验蒸馏完成后，流程结束。

> **matrix_derived 简化分支**: `origin=matrix_derived` 类因子 (基于 matrix 字段直接公式衍生，无研报对齐需求) 不走主线 4 步，直接调 [[agent/skills/factor/standard/SKILL.md\|standard]] `--origin matrix_derived` 简化分支，跳过 spec/construct/backtest/align。详见 standard SKILL §双路径分支。
>
> **经验读写闭环**: 经验不仅在标准化后写入（旁路由），还在主线流程中被读取 — spec 执行前视经验检索（§0.5）、construct checkpoint 失败时触发经验辅助、align full 模式执行后视经验检索（Layer 6）。这些检索行为是各 skill 的内部逻辑，不影响编排路由。详见 [[agent/skills/factor/experience/references/retrieval_protocol.md|retrieval_protocol.md]]。

## §5 跳步规则

### 5.1 安全跳步 (可直接执行)

| 跳步 | 场景 | 处理 |
|------|------|------|
| 跳过 Phase 2 | 用户已有现成代码，直接 [[agent/skills/factor/backtest/SKILL.md\|backtest]] | 检查代码存在 |
| 跳过 Phase 3 | 老因子已有回测结果，直接 [[agent/skills/factor/standard/SKILL.md\|standard]] | 检查 `rounds/r*/factors/{FACTOR_CODE}/factor_quick_check.json` 存在 |
| 跳过 align | 无原始研报，或用户主动跳过 | 自动跳过 |

### 5.2 需确认的跳步 (使用 AskUserQuestion)

| 跳步 | 风险 | AI 应该说 |
|------|------|-----------|
| 跳过 Phase 1 直接构建 | SPEC 不存在，无法对齐逻辑 | "没有 SPEC，要先跑 [[agent/skills/factor/spec/SKILL.md\|spec]] 还是基于代码反向生成?" |
| 跳过 Phase 1+2 直接回测 | 无 SPEC 则无异常检测基线 | "没有 SPEC 预期，无法判断回测异常，是否先补 SPEC?" |

### 5.3 禁止跳步

无回测结果直接标准化 → 拒绝（无产物可标准化）。

## §6 多因子并行 / 迭代轮次

- 每个因子的流程状态独立跟踪，不互相干扰
- backtest/align 共享轮次号 (`rounds/r{N}`)；当前轮次已有该阶段报告时自动创建新轮次。`_metadata.json` 记录状态，`latest` symlink 指向最新轮次

## §7 关联资源

| 类型 | 资源 | 用途 |
|------|------|------|
| 脚本 | [[agent/plugins/private/auto-factor-replicate/scripts/rebuild_catalog.py\|rebuild_catalog.py]] | catalog.yaml 派生重建 (§3 首选入口) |
| Python API | `quant_core.factor.FactorRegistry().discover()` | 扫盘获取 FactorEntry (§4 Step 1 次选) |
| skill (主线) | [[agent/skills/factor/spec/SKILL.md\|spec]] | Phase 1 SPEC 生成 |
| skill (主线) | [[agent/skills/factor/construct/SKILL.md\|construct]] | Phase 2 factor.py 渲染 |
| skill (主线) | [[agent/skills/factor/backtest/SKILL.md\|backtest]] | Phase 3 FactorRunner 因子值计算 |
| skill (主线) | [[agent/skills/factor/align/SKILL.md\|align]] | spec-only / full 对齐审计 |
| skill (主线) | [[agent/skills/factor/standard/SKILL.md\|standard]] | Phase 4 标准化入库 |
| skill (旁路由) | [[agent/skills/factor/experience/SKILL.md\|experience]] | 经验蒸馏 |
| 跨插件 skill | [[agent/skills/data/matrix-build/SKILL.md\|matrix-build]] (auto-data) | 数据缺口补齐 (§3.3) |
| reference | [[agent/skills/factor/align/references/iteration_principles.md\|iteration_principles.md]] | r2+ 迭代核心理念 (align full 后必读) |
| reference | [[agent/skills/factor/experience/references/retrieval_protocol.md\|retrieval_protocol.md]] | 经验读写闭环协议 |
| 派生产物 | `factor/research/<user>/<name>/manifest.json` | per-research 流水线方法事实源 |
| 派生产物 | `factor/research/catalog.yaml` | 全局状态仪表盘 (本 command 维护) |
| 派生产物 | `rounds/r{N}/_metadata.json` | round 级阶段进度 |
| 经验落点 | `.data/experience/auto-factor-replicate/{user}/factors/` | standard 后旁路由写入 |
