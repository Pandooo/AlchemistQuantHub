---
name: auto-factor
description: 因子研究流程总控（原 auto-factor-replicate）。扫描因子研究状态、按条件路由推进 spec → 数据盘点/构建 → construct → 上云冒烟与回测 → align → experience（研究终点，不含标准化/提交）。触发词：/auto-factor、因子研究、因子复现、因子状态
argument-hint: "[factor_name]"
allowed-tools: [Read, Glob, Grep, Bash, AskUserQuestion]
phase: orchestrator
depends-on: []
produces:
  - "factor/.../<name>/manifest.json (pipeline_method 事实源)"
  - "StateIndex factor_research 实体"
next: 条件路由 — spec / construct / backtest / align / experience 之一
skip-allowed: true
---

# /auto-factor — 因子研究流程总控

扫描 `factor/` 下所有因子研究项目的状态，以仪表盘展示进度，并基于条件路由自动推进研究主线：**研究终点是 `experience`（经验沉淀）**，本插件不包含任何标准化或提交动作。

**中断条件**（仅以下情况用 `AskUserQuestion` 中断）：
1. 命中下表标注「询问」的用户决策点；
2. 遇到数据缺口/偏差（严禁绕道改参数，见 `docs/harness/spec-and-data-discipline.md`）或执行错误；
3. 用户明确要求停止。

---

## §1 研究主线流程图（终点为经验沉淀）

```text
[入口 /auto-factor]
    │
    ▼
spec (Phase 1)  ←── 读报告 + 检索 .data/experience/ 与 agent/knowledge/ + 初始化 EVOLUTION.jsonl
    │               数据需求盘点 → auto-aliyun:aliyun-data-ops（缺口 → aliyun-data-build）
    ├─ 有原始研报 → 询问 ─→ align (--mode spec-only)
    │                         ├─ 有高优先级补充 → spec（更新 SPEC）
    │                         └─ 无重大遗漏 ────→ construct
    └─ 无研报/跳过 ────────→ construct (Phase 2)
                                │   - exploration/factor.py + 静态与小样本检查
                                │   - 创建 rounds/r{N}/
                                ▼
                           上云冒烟与正式计算 → backtest (Phase 3)
                                │   - 经 auto-aliyun:aliyun-cloud-run（GPU 走 aliyun-gpu-queue + dl-train 门禁）
                                │   - 结果事实源落云上 workspace/<project>/.../rounds/r{N}/，本地回拉轻量报告
                                ├─ 有研报 + 差距 / 异常 → 询问 → align (--mode full)
                                │                                   ├─ 可执行优化 → 迭代 spec/construct
                                │                                   └─ 结论收敛 ──→ experience
                                └─ 结果收敛/无研报 ────→ 询问 ──→ experience (Phase 4 终点)
                                                                      │   - 写 .data/experience/ + agent/knowledge/inbox/
                                                                      ▼
                                                                  研究流程结束
```

> **重要边界**：本插件不负责标准化或发布入库。研究多轮定版后，若需提交至公共流水线维护，由用户另行显式调用 `/auto-aliyun:aliyun-submit`。

---

## §2 状态扫描（StateIndex）

- **刷新脚本**：`.venv/bin/python3 agent/plugins/auto-factor/scripts/rebuild_catalog.py`
- **Python 查询**：`quant_core.state_index.query.list_entities("factor_research")` 或 `FactorClassRegistry().discover(refresh=True)`
- **禁止**在研究目录内自建 `PIPELINE_PLAN.md / progress.md / status.md`；跨轮次试验统一经 `python -m quant_core.evolution` 写入 `EVOLUTION.jsonl`。

| 阶段 | 完成标志 |
|---|---|
| Phase 1 (`spec`) | `SPEC.md` 存在且通过校验 + `EVOLUTION.jsonl` 已初始化 |
| Phase 2 (`construct`) | `exploration/factor.py` + `rounds/r*/_metadata.json` 存在 |
| Phase 3 (`backtest`) | `rounds/r*/BACKTEST_REPORT.md`（或云上 `rounds/r*/` 回拉报告与指标）存在 |
| Phase 3b (`align`) | `rounds/r*/ALIGN_REPORT.md` 存在（有研报或存在异常时） |
| Phase 4 (`experience`, 终点) | 经验已沉淀至 `.data/experience/` 与 `agent/knowledge/inbox/` |

---

## §3 条件路由表

### 3.1 查重守卫（Spec 之前）
若 prompt 携带 `文献ID`（`doc_id`），先检索现有 `SPEC.md` 是否已覆盖，命中则询问用户查看旧项目还是新建独立研究。

### 3.2 主线路由（Phase 1 → Phase 4 经验沉淀）

| 当前状态 | 条件 | 下一步 |
|---|---|---|
| 无任何产物 | — | [[agent/skills/factor/spec/SKILL.md\|spec]]（含经验/知识库回溯 + `aliyun-data-ops` 云上数据盘点） |
| `spec` 完成 | `has_source_report=true` | **询问**：先做 [[agent/skills/factor/align/SKILL.md\|align]] `--mode spec-only`，还是直接 [[agent/skills/factor/construct/SKILL.md\|construct]]？ |
| `spec` 完成 | `has_source_report=false` | [[agent/skills/factor/construct/SKILL.md\|construct]] |
| `align(spec-only)` 完成 | 有高优先级补充 | [[agent/skills/factor/spec/SKILL.md\|spec]]（更新 SPEC） |
| `align(spec-only)` 完成 | 无重大遗漏 | [[agent/skills/factor/construct/SKILL.md\|construct]] |
| `construct` 完成 | 需上云全量计算 / GPU 训练 | 经 [[agent/skills/aliyun/aliyun-cloud-run/SKILL.md\|aliyun-cloud-run]] 同步上云冒烟与计算 + [[agent/skills/factor/backtest/SKILL.md\|backtest]] 生成轮次报告 |
| `backtest` 完成 | `has_source_report=true` 且存在显著差距或异常 | **询问**：跑 [[agent/skills/factor/align/SKILL.md\|align]] `--mode full` 差距归因，还是直接接受当前结论？ |
| `backtest` 完成 | 结论可接受 / 无研报 | **询问**：本次研究结论已收敛，是否进入 [[agent/skills/factor/experience/SKILL.md\|experience]] 总结经验并收尾？ |
| `align(full)` 完成 | 有可执行优化 | **询问**：按 [[agent/skills/factor/align/references/iteration_principles.md\|iteration_principles.md]] 迭代新一轮，还是结束并沉淀经验？ |
| `align(full)` 完成 | 差距可接受或判负收尾 | [[agent/skills/factor/experience/SKILL.md\|experience]]（总结成功/失败/理论经验，流程结束） |

### 3.3 数据缺口与上云协作路由

- **数据盘点**：统一调用 [[agent/skills/aliyun/aliyun-data-ops/SKILL.md|aliyun-data-ops]]（优先 `/lakebase/public/` → `/lakebase/<user>/private/` → PolarDB & `public/data`）。
- **缺失或范围不符**：先经 `AskUserQuestion` 确认，严禁绕道改参数；确认补数后调用 [[agent/skills/aliyun/aliyun-data-build/SKILL.md|aliyun-data-build]]（构建规则见 `auto-data` 的 `[[matrix]]` / `[[pool]]` / `[[feature]]`）。
- **上云计算**：统一调用 [[agent/skills/aliyun/aliyun-cloud-run/SKILL.md|aliyun-cloud-run]]（GPU 走 `[[aliyun-gpu-queue]]` + `[[dl-train]]` 本地门禁）。

---

## §4 跳步规则

- **安全跳步**：已有代码可直接进 `backtest`；无研报或用户主动跳过时跳过 `align`。
- **需确认跳步**：跳过 `spec` 直接写代码或回测前，必须 `AskUserQuestion` 确认无 SPEC 基准风险。
- **终态**：完成 `experience`（写入经验池与知识库）即结束研究主线。
