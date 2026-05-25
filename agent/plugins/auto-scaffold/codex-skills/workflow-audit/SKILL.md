---
name: workflow-audit
description: "插件工作流语义审计工具 — 对指定 auto-* plugin 执行 14 维度深度审计 (quant_core 耦合 / 缺失集成 / 脚本扩展 / 语义冲突 / 技能边界 / I/O 结构 / P7 飞轮 / P9 经验 / 门控协议 / 产物链 / 跨插件边界 / 文档自洽 / 脚本成熟度 / subagent 职责), 生成富 HTML 报告. 触发词：/auto-scaffold:workflow-audit、工作流审计、语义审计、plugin审计"
---

# auto-scaffold:workflow-audit

这是 Codex 插件注册用的轻量 wrapper。AQH 的 skill 事实源仍在项目内 canonical 路径, 不要在本目录维护第二套业务逻辑。

## Canonical Source

- `agent/skills/scaffold/workflow-audit/SKILL.md`

## 使用规则

1. 先按 AGENTS.md 的目录纪律读取相关 README。
2. 打开 `agent/skills/scaffold/workflow-audit/SKILL.md` 并遵循其中完整流程。
3. 若 canonical skill 引用 `scripts/` / `templates/` / `references/`, 一律相对 canonical skill 目录解析, 不相对本 wrapper 目录解析。
4. 修改业务逻辑时只改 canonical skill 或对应业务模块; 本 wrapper 由 `bin/sync_agent_context.py` 再生成。
