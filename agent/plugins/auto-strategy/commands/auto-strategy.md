---
name: auto-strategy
description: 策略研究流程总控（原 auto-strategy-replicate）。按条件路由推进 spec → 数据盘点/构建 → construct → 上云冒烟与回测 → align → experience（研究终点，不含标准化/提交）。触发词：/auto-strategy、新策略、策略研究、策略回测
argument-hint: "[strategy_name]"
allowed-tools: [Read, Glob, Grep, Bash, Write, Edit, AskUserQuestion]
phase: orchestrator
depends-on: []
produces:
  - "strategy/.../<name>/manifest.json (pipeline_method 事实源)"
  - "StateIndex strategy_research 实体"
next: 条件路由 — spec / construct / backtest / align / experience 之一
skip-allowed: true
---

# /auto-strategy — 策略研究主路由

策略研究模块总入口编排器，根据策略当前状态路由到对应 skill，**研究终点是 `experience`（经验沉淀）**。本插件不包含标准化或提交动作（需提交公共流水线维护时，由用户另行显式调用 `/auto-aliyun:aliyun-submit`）。

---

## §1 流水线总览（终点为经验沉淀）

```text
[入口 /auto-strategy {name}]
    │
    ├─ Phase 1: spec        → SPEC.md + 经验/知识库检索 + EVOLUTION.jsonl 初始化
    │                         数据盘点 → auto-aliyun:aliyun-data-ops（缺口 → aliyun-data-build）
    │   └─ AskUser: 有研报来源? → align(spec-only) | construct
    │
    ├─ Phase 2: construct   → exploration/strategy.py + rounds/r{N}/CONSTRUCT_LOG.md
    │   └─ 本地静态与小样本检查点 PASS
    │
    ├─ Phase 3: backtest    → 经 auto-aliyun:aliyun-cloud-run 上云冒烟与正式回测
    │                         结果事实源落云上 workspace/<project>/.../rounds/r{N}/，本地回拉 BACKTEST_REPORT.md
    │   └─ 异常指标 / 与研报有差距 → align(--mode full)
    │
    ├─ (条件触发) align     → rounds/r{N}/ALIGN_REPORT.md（4 层归因 DATA/IMPLICIT/CODE）
    │   └─ 有可执行优化 → AskUser 迭代 construct vs 收尾
    │
    └─ Phase 4: experience  → 写入 .data/experience/ 与 agent/knowledge/inbox/（研究流程结束）
```

---

## §2 路由表

| 当前状态 | 条件 | 下一步 |
|---|---|---|
| 无任何产物 | — | [[agent/skills/strategy/spec/SKILL.md\|spec]]（含经验/知识库回溯 + `aliyun-data-ops` 盘点） |
| `spec` 完成 | `has_source_report=true` | **询问**：先做 [[agent/skills/strategy/align/SKILL.md\|align]] `--mode spec-only`，还是直接 [[agent/skills/strategy/construct/SKILL.md\|construct]]？ |
| `spec` 完成 | `has_source_report=false` | [[agent/skills/strategy/construct/SKILL.md\|construct]] |
| `align(spec-only)` 完成 | 有重大遗漏 | [[agent/skills/strategy/spec/SKILL.md\|spec]]（更新 SPEC） |
| `align(spec-only)` 完成 | 无重大遗漏 | [[agent/skills/strategy/construct/SKILL.md\|construct]] |
| `construct` 完成 | — | 经 [[agent/skills/aliyun/aliyun-cloud-run/SKILL.md\|aliyun-cloud-run]] 上云执行 + [[agent/skills/strategy/backtest/SKILL.md\|backtest]]（严格遵循 P13 回测口径） |
| `backtest` 完成 | `has_source_report=true` 且差距显著或指标异常 | **询问**：跑 [[agent/skills/strategy/align/SKILL.md\|align]] `--mode full` 归因，还是接受当前结果？ |
| `backtest` 完成 | 结果收敛 / 自研 | **询问**：本次研究结论已收敛，是否进入 [[agent/skills/strategy/experience/SKILL.md\|experience]] 沉淀经验并收尾？ |
| `align(full)` 完成 | 有可执行优化 | **询问**：迭代新一轮 [[agent/skills/strategy/construct/SKILL.md\|construct]]，还是结束并沉淀经验？ |
| `align(full)` 完成 | 差距可接受或判负收尾 | [[agent/skills/strategy/experience/SKILL.md\|experience]]（研究流程结束） |

## §3 刷新与常用入口

```bash
# 刷新 strategy research manifest + 触发 StateIndex 扫描
.venv/bin/python3 agent/plugins/auto-strategy/scripts/rebuild_catalog.py
```

- 数据盘点与缺口补齐：[[agent/skills/aliyun/aliyun-data-ops/SKILL.md|aliyun-data-ops]] → [[agent/skills/aliyun/aliyun-data-build/SKILL.md|aliyun-data-build]]（规则见 `auto-data` 的 `[[matrix]]` / `[[pool]]` / `[[feature]]`）。
- 上云冒烟与正式回测：[[agent/skills/aliyun/aliyun-cloud-run/SKILL.md|aliyun-cloud-run]]（GPU 走 `[[aliyun-gpu-queue]]` + `[[dl-train]]`）。
