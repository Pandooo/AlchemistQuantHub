---
name: plugin-contract-audit
description: "Plugin 契约审计工具 — 确定性校验 common/private 分层、输入输出契约、standard skill、research catalog、Web monitor 元数据与 quant_core 单向依赖. 触发词：/auto-scaffold:plugin-contract-audit、plugin契约审计、private plugin审计"
---

# auto-scaffold:plugin-contract-audit

这是 Codex 插件注册用的轻量 wrapper。AQH 的 skill 事实源仍在项目内 canonical 路径, 不要在本目录维护第二套业务逻辑。

## Canonical Source

- `agent/skills/scaffold/plugin-contract-audit/SKILL.md`

## 使用规则

1. 先按 AGENTS.md 的目录纪律读取相关 README。
2. 打开 `agent/skills/scaffold/plugin-contract-audit/SKILL.md` 并遵循其中完整流程。
3. 若 canonical skill 引用 `scripts/` / `templates/` / `references/`, 一律相对 canonical skill 目录解析, 不相对本 wrapper 目录解析。
4. 修改业务逻辑时只改 canonical skill 或对应业务模块; 本 wrapper 由 `bin/sync_agent_context.py` 再生成。
