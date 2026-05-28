---
name: physics
description: 物理因子研究流程总控。扫描所有物理因子状态、基于条件路由引导下一步操作。触发词：/auto-factor-physics:physics、物理因子、物理流程
argument-hint: [paper_path | arxiv_id | factor_name | "status"]
allowed-tools: [Read]
phase: orchestrator
depends-on: []
produces:
  - "factor/research/<user>/<name>/manifest.json (pipeline_method 事实源)"
  - "StateIndex factor_research 实体 (本 command 唯一维护)"
next: 条件路由 — arxiv-fetch / physics-extract / physics-construct / backtest / physics-improve / physics-align / standard / experience 之一
skip-allowed: true
---

# /auto-factor-physics:physics — 物理因子研究流程总控

扫描 `factor/research/` 下所有物理因子的流程状态，以仪表盘形式展示进度，并基于**条件路由**自动执行下一步：检测到下一步后直接调用对应 skill，不等待用户确认；每个 skill 执行完毕后自动重新扫描状态，继续路由，直到流程完成或遇到中断条件。

**中断条件** (仅以下情况使用 AskUserQuestion 中断)：

1. 命中用户决策点（见 §4 路由表中标注"询问用户"的节点）
2. 执行过程中出现错误或异常
3. 用户明确要求停止

## §1 输入类型判断

| 输入类型 | 判断条件 | 路由 |
|---------|---------|------|
| arXiv URL | 包含 `arxiv.org` | → Step 3 (arxiv-fetch, 论文模式) |
| arXiv ID | 匹配 `\d{4}\.\d{4,5}` | → Step 3 (arxiv-fetch, 论文模式) |
| 本地 PDF | 文件路径存在且 `.pdf` 结尾 | → Step 3 (arxiv-fetch, 论文模式) |
| 主题描述 | 引号包裹的物理概念 | → Step 3 (physics-extract, 理论模式, 跳过 arxiv-fetch) |
| 因子名 | `factor/research/{user}/{name}/` 存在 | → Step 2 (状态扫描 + 恢复路由) |
| `status` / 无参数 | — | → Step 2 (仪表盘模式) |

## §2 流程图（条件路由）

```
[入口/physics]
    │
    ├─ 有论文/PDF → arxiv-fetch (Phase 0.1)
    │                  │  - 下载 PDF / 提取元信息
    │                  │  - 可量化性初筛 (PROCEED/MARGINAL/SKIP)
    │                  │
    │                  └─ PROCEED → physics-extract
    │
    └─ 纯理论 ──────────→ physics-extract (Phase 0.2) ←── 经验前视检索
                              │  - 公式提炼 + 金融映射
                              │  - 频率退化预检 (FDP)
                              │  - SPEC.md + THEORY.md 生成
                              │
                              ├─ 有源论文 → 询问用户 → physics-align (spec-only, 理论审计)
                              │                             │
                              │                 ├─ 有理论补充 → physics-extract (更新 SPEC)
                              │                 └─ 无重大遗漏 → physics-construct
                              │
                              └─ 纯理论/用户跳过 → physics-construct (Phase 2)
                                                       │  ←── CP 失败时经验辅助
                                                       │  - factor.py (BaseFactor) 生成
                                                       │  - CP0(AST) → CP1(dry-load) → CP2(smoke)
                                                       │
                                                       └─ → backtest (Phase 3, 共享两段式回测)
                                                                       │
                                                                       ├─ run_factor.py: FactorRunner.run_many
                                                                       │   → score.parquet + score_params.json
                                                                       │
                                                                       ├─ run_backtest.py: run_score_backtest
                                                                       │   → summary/group_nav/IC/NAV/charts + params.json
                                                                       │
                                                                       ├─ 未达 standard 门槛 → physics-improve (Phase 2.5)
                                                                       │                           │  - 瓶颈诊断
                                                                       │                           │  - ≤8 改进方向
                                                                       │                           │  - Top-K 选优必须重走共享 backtest
                                                                       │                           └─ 采纳 → 新 round → backtest (迭代)
                                                                       │
                                                                       ├─ 有源论文 + 偏差 → 询问 → physics-align (full)
                                                                       │                                  │
                                                                       │                    ├─ 可优化 → physics-construct (迭代)
                                                                       │                    └─ 可接受 → standard
                                                                       │
                                                                       └─ 可接受/无论文 → 询问 → standard (Phase 4)
                                                                                                    │
                                                                                                    ▼
                                                                                               experience
                                                                                         (写 .data/experience/)
                                                                                                    │
                                                                                                    ▼
                                                                                               流程结束
```

## §3 状态仪表盘 (StateIndex)

**流程事实源**: `factor/research/<user>/<name>/manifest.json` — 每个研究项目一份, 记录 `pipeline_method`。物理因子默认是 `auto-factor-physics / physics_research`。

**仪表盘**: StateIndex (entity 表 + pipeline_run 表) — 由本 command **唯一维护**，各 skill 不直接写入，完成自身阶段后由本 command 触发 StateIndex 扫描更新。

**重建脚本**:

```bash
.venv/bin/python3 agent/plugins/private/auto-factor-physics/scripts/rebuild_catalog.py
```

**StateIndex 查询** (与 auto-factor-replicate 共享 factor_research 实体类型):

```python
from quant_core.state_index import query

entities = query.list_entities("factor_research")
physics_factors = [e for e in entities if e.get("pipeline_method", {}).get("plugin") == "auto-factor-physics"]
```

**状态枚举**: ⏳ pending / 🔄 in_progress / ✅ completed / ⚠️ partial / ❌ failed / ⏭ skipped

> **禁止**: 任何 skill 创建独立 `PIPELINE_PLAN.md / progress.md / status.md`。全局进度只看 StateIndex 和 `manifest.json`。

## §4 执行步骤

### Step 1: 扫描因子状态 + 上下文检测

**首选**: 调 [[agent/plugins/private/auto-factor-physics/scripts/rebuild_catalog.py|rebuild_catalog.py]] 刷新 manifest 并触发 StateIndex 扫描。

**次选**: 调 `quant_core.state_index.query.list_entities("factor_research")` 获取所有因子实体状态，按 `pipeline_method.plugin == "auto-factor-physics"` 过滤。或调 `quant_core.factor.FactorClassRegistry().discover(refresh=True).list_factors()` 获取所有 FactorEntry。

**阶段完成标志**:

| 阶段 | 完成标志 | 说明 |
|------|----------|------|
| Phase 0.1 (arxiv-fetch) | `.data/literature/arxiv/{arxiv_id}/paper.pdf` 存在 | 有论文时 |
| Phase 0.2 (physics-extract) | `factor/research/{path}/SPEC.md` + `THEORY.md` 存在 | `{path}` = `{user}/{name}` |
| Phase 2 (construct) | `factor/research/{path}/exploration/factor.py` + `rounds/r*/_metadata.json` 存在 | |
| Phase 2 数据支线 | `data/pipeline/sources/<group>/<dataset>/` 或 research 临时 `exploration/build*matrix*.py` | 数据缺口补齐 |
| Phase 3 score | `_metadata.json.phases.factor_scores = done` + `score.parquet` / `score_params.json` | 共享 `run_factor.py` |
| Phase 3 backtest | `_metadata.json.phases.backtest_factors = done` + `params.json` / `summary.parquet` / `factor_quick_check.json` | 共享 `run_backtest.py` + `run_score_backtest` |
| Phase 3 顶层 | `rounds/r*/BACKTEST_REPORT.md` 存在 | 回测汇总 |
| Phase 2.5 (improve) | `rounds/r{N+1}/_metadata.json` 含 `improve_summary` | 改进后新 round |
| Phase 4 (标准化) | `factor/standard/{cat}/{name}/v*/` 下有版本目录 | |
| 经验 | `.data/experience/auto-factor-physics/{user}/factors/{name}_{version}.md` 存在 | 旁路由 |

**目标因子上下文属性**:

| 属性 | 检测方法 |
|------|---------|
| `has_source_paper` | SPEC.md 中是否有 arXiv ID / 论文标题 |
| `arxiv_id` | SPEC.md 来源中的 arXiv ID |
| `physics_branch` | SPEC.md 物理分支标记: `stochastic_process` / `thermodynamics` / `wave_equation` / `fractal` / `information_theory` / `other` |
| `latest_round` | 扫描 `rounds/r*` 目录，取最大轮次号 |
| `latest_round_phases` | 读取最新轮次 `_metadata.json` 中的 phases |
| `fdp_result` | SPEC header 频率退化预检结论 (PASS/WARN/FAIL) |
| `backtest_params_valid` | `run_params_from_spec.py --require-valid` 是否能解析 `SPEC.7` |
| `alpha_purity` | 最新回测的 Alpha 纯度 (截面 OLS 去 Barra) |
| `origin` | SPEC.md 的来源类型字段：`physics_paper` 或 `physics_theory` |
| `pipeline_method` | `manifest.json#pipeline_method` |

### Step 2: 输出状态仪表盘

以表格形式展示所有物理因子及其当前阶段:

```
| 因子名 | 物理分支 | 论文 | SPEC | 代码 | FDP | 回测 | 改进 | 纯度 | 标准 | 经验 | 轮次 | 下一步 |
|--------|---------|------|------|------|-----|------|------|------|------|------|------|--------|
| xxx    | fractal | ✅   | ✅   | ✅   | ✅  | ✅   | ⏭   | 0.85 | ✅   | ⬜   | r2   | experience |
```

### Step 3: 条件路由 → 自动执行

根据因子状态和上下文属性，**直接调用**对应 skill 执行下一步（除非命中用户决策点）。

#### 3.1 主线路由 (Phase 0.1 → Phase 4)

| 当前完成状态 | 条件 | 下一步 |
|-------------|------|--------|
| 无任何产物, 有论文/PDF | — | [[agent/skills/factor/arxiv-fetch/SKILL.md\|arxiv-fetch]] |
| 无任何产物, 纯理论 | — | [[agent/skills/factor/physics-extract/SKILL.md\|physics-extract]] |
| arxiv-fetch 完成 (PROCEED) | — | [[agent/skills/factor/physics-extract/SKILL.md\|physics-extract]] |
| arxiv-fetch 完成 (MARGINAL) | — | **询问**: "论文可量化性存疑: {reason}. 要继续提取还是跳过?" |
| physics-extract 完成 | `has_source_paper=true` | **询问**: "SPEC 基于物理论文生成，要先做 [[agent/skills/factor/physics-align/SKILL.md\|physics-align]] `--mode spec-only` 理论审计，还是直接进入 [[agent/skills/factor/physics-construct/SKILL.md\|physics-construct]]？" |
| physics-extract 完成 | `has_source_paper=false` | [[agent/skills/factor/physics-construct/SKILL.md\|physics-construct]] |
| align(spec-only) 完成 | 有理论补充项 | [[agent/skills/factor/physics-extract/SKILL.md\|physics-extract]] (更新 SPEC) |
| align(spec-only) 完成 | 无重大遗漏 | [[agent/skills/factor/physics-construct/SKILL.md\|physics-construct]] |
| construct 完成 | `SPEC.7` 参数可解析 | [[agent/skills/factor/backtest/SKILL.md\|backtest]] (共享两段式 score → backtest) |
| construct 完成 | `SPEC.7` 缺失或不合法 | **询问/修正**: 先补 `SPEC.7 Backtest参数表`, 不用旧 `horizons` 或默认值推断 |
| backtest 完成 | 未达 standard 门槛 | **询问**: "回测结果未达标，要做 [[agent/skills/factor/physics-improve/SKILL.md\|physics-improve]] 瓶颈诊断 + 改进，还是直接接受？" |
| backtest 完成 | `has_source_paper=true` 且偏差存在 | **询问**: "回测结果与论文有差距，要做 [[agent/skills/factor/physics-align/SKILL.md\|physics-align]] `--mode full` 理论对齐？" |
| backtest 完成 | 可接受 或 `has_source_paper=false` | **询问**: "回测可接受, 进入 [[agent/skills/factor/standard/SKILL.md\|standard]] 化入库?" |
| physics-improve 完成 | 有变体采纳 | → 新 round → [[agent/skills/factor/backtest/SKILL.md\|backtest]] (重跑验证) |
| physics-improve 完成 | 无显著改善 | 保留基线 → 继续到 align 或 standard |
| align(full) 完成 | 有可执行优化 | **询问**: "对齐分析给出了优化方向，要迭代优化还是接受当前结果？" |
| align(full) 完成 | 差距可接受 | [[agent/skills/factor/standard/SKILL.md\|standard]] |

#### 3.2 数据缺口补齐子流程 (Phase 2 内嵌)

与 auto-factor-replicate 相同: construct 发现缺 matrix 时路由到 [[agent/skills/data/matrix-build/SKILL.md|/auto-data:matrix-build]]。standard 节点校验 research 私有脚本不含 raw→matrix 实逻辑。

#### 3.3 旁路由 (standard 完成后)

| 旁路由 | 条件 | 下一步 |
|--------|------|--------|
| 经验蒸馏 | standard 完成 | [[agent/skills/factor/experience/SKILL.md\|experience]] — 产物写入 `.data/experience/auto-factor-physics/{user}/factors/` + `entries/` |

经验蒸馏完成后，流程结束。

> **physics_theory 简化分支**: `origin=physics_theory` 类因子 (基于纯物理理论, 无特定论文对标) 跳过 arxiv-fetch + physics-align, 从 backtest 直达 standard。

## §5 跳步规则

### 5.1 安全跳步 (可直接执行)

| 跳步 | 场景 | 处理 |
|------|------|------|
| 跳过 arxiv-fetch | 已有本地 PDF / 纯理论模式 | 直接进入 physics-extract |
| 跳过 Phase 2 | 用户已有现成 factor.py | 检查代码存在 |
| 跳过 Phase 3 | 老因子已有回测结果 | 检查 `_metadata.json.phases.factor_scores/backtest_factors`、`score.parquet`、`summary.parquet`、`params.json`、`factor_quick_check.json`、`BACKTEST_REPORT.md` 均存在 |
| 跳过 physics-improve | 回测结果已达标 | 自动跳过 |
| 跳过 physics-align | 无源论文 / 用户主动跳过 / physics_theory origin | 自动跳过 |

### 5.2 需确认的跳步

| 跳步 | 风险 | AI 应该说 |
|------|------|-----------|
| 跳过 physics-extract 直接构建 | SPEC 不存在 | "没有 SPEC，要先跑 physics-extract 还是基于代码反向生成?" |

### 5.3 禁止跳步

无回测结果直接标准化 → 拒绝。

## §6 多因子并行 / 迭代轮次

- 每个因子的流程状态独立跟踪
- backtest/align/improve 共享轮次号 (`rounds/r{N}`)；当前轮次已有标准 score/backtest 产物时自动创建新轮次, 不覆盖旧 round
- physics-improve 单次最多执行 1 轮选优, 需要更多轮次由 orchestrator 重新路由 (最大 ≤3 轮 improve)

## §7 关联资源

| 类型 | 资源 | 用途 |
|------|------|------|
| 脚本 | [[agent/plugins/private/auto-factor-physics/scripts/rebuild_catalog.py\|rebuild_catalog.py]] | manifest 刷新 + StateIndex 扫描 |
| skill (入口, 物理专属) | [[agent/skills/factor/arxiv-fetch/SKILL.md\|arxiv-fetch]] | Phase 0.1 论文获取 + 初筛 |
| skill (主线, 物理专属) | [[agent/skills/factor/physics-extract/SKILL.md\|physics-extract]] | Phase 0.2 公式提炼 + FDP + SPEC/THEORY 生成 |
| skill (主线, 物理专属) | [[agent/skills/factor/physics-construct/SKILL.md\|physics-construct]] | Phase 2 factor.py + CP0-2 |
| skill (主线, 共享) | [[agent/skills/factor/backtest/SKILL.md\|backtest]] | Phase 3 `run_factor.py` + `run_backtest.py` 标准回测 |
| skill (条件, 物理专属) | [[agent/skills/factor/physics-improve/SKILL.md\|physics-improve]] | Phase 2.5 瓶颈诊断 + 改进迭代 |
| skill (条件, 物理专属) | [[agent/skills/factor/physics-align/SKILL.md\|physics-align]] | Phase 3.5 理论对齐审计 |
| skill (主线, 共享) | [[agent/skills/factor/standard/SKILL.md\|standard]] | Phase 4 标准化入库 |
| skill (旁路由, 共享) | [[agent/skills/factor/experience/SKILL.md\|experience]] | 经验蒸馏 |
| 跨插件 skill | [[agent/skills/data/matrix-build/SKILL.md\|matrix-build]] (auto-data) | 数据缺口补齐 |
| 派生产物 | `factor/research/<user>/<name>/manifest.json` | per-research 流水线方法事实源 |
| 派生产物 | StateIndex (`query.list_entities("factor_research")`) | 全局状态仪表盘 |
| 经验落点 | `.data/experience/auto-factor-physics/{user}/factors/` | standard 后旁路由写入 |
