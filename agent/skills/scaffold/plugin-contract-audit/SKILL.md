---
name: plugin-contract-audit
description: Plugin 契约审计工具 — 确定性校验 common/private 分层、输入输出契约、standard skill、research catalog、Web monitor 元数据与 quant_core 单向依赖. 触发词：/auto-scaffold:plugin-contract-audit、plugin契约审计、private plugin审计
argument-hint: --plugin <auto-name> [--strict]
allowed-tools: [Read, Glob, Grep, Bash, Write, Edit, AskUserQuestion]
phase: align
depends-on: ["目标 plugin 存在 + marketplace.json 已注册"]
produces:
  - ".platform/scaffold_reports/plugin_contract__<plugin>__<YYYY-MM-DD>.json"
next: /auto-scaffold:workflow-audit
skip-allowed: false
---

# /auto-scaffold:plugin-contract-audit — Plugin 契约审计

## §0 定位

本 skill 是确定性契约审计, 专门补齐旧 `workflow-audit` 的语义残缺。它先检查“能不能作为合法 plugin 存在”, 再把复杂工作流判断交给 `workflow-audit`。

## §1 审计范围

| 维度 | common | private |
|---|---|---|
| `tier` | 必须为 `common` | 必须为 `private` |
| `research_domain` | `null` | `factor` / `strategy` / `model` |
| 输入 | 可声明平台输入 | 只允许 `data.matrix` / `data.cache` / standard 产物 |
| 输出 | 平台产物 | 必须含 `factor.standard` / `strategy.standard` / `model.standard` |
| skill | 按功能声明 | 必须含 `standard` |
| 依赖 | 可依赖 `quant_core` | 只允许 plugin → `quant_core` 单向依赖 |

## §2 调用

```bash
.venv/bin/python3 agent/skills/scaffold/plugin-contract-audit/scripts/audit_contract.py --plugin auto-factor-replicate --strict
```

## §3 判定

| 状态 | 含义 |
|---|---|
| PASS | 契约完整, 可进入 workflow-audit |
| FAIL | 违反硬约束, 必须修复后再继续 |
| WARN | 不阻塞, 但应在后续 workflow-audit 中解释 |

## §4 关联资源

| 类型 | 资源 | 用途 |
|---|---|---|
| 脚本 | [[agent/skills/scaffold/plugin-contract-audit/scripts/audit_contract.py|audit_contract.py]] | 执行契约校验 |
| skill | [[agent/skills/scaffold/workflow-audit/SKILL.md|workflow-audit]] | 契约通过后的语义审计 |
| 文档 | [[agent/skills/scaffold/workflow-audit/references/directory_semantics.md|directory_semantics.md]] | I/O 目录语义基线 |
