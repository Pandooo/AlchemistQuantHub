---
name: align
description: "数据层对齐审计工具。matrix 三方对齐 (class↔md↔parquet) + raw 质检对齐 (README↔parquet)。在数据源 skill (ifind/gild/ricequant/wind/mysteel/gogoal) 或 matrix 构建执行完毕后，系统化校验三个事实层是否一致。触发词：/auto-data:align、数据对齐、管线检查。插件：auto-data"
---

# auto-data:align

这是 Codex 插件注册用的轻量 wrapper。AQH 的 skill 事实源仍在项目内 canonical 路径, 不要在本目录维护第二套业务逻辑。

## Canonical Source

- `agent/skills/data/align/SKILL.md`

## 使用规则

1. 先按 AGENTS.md 的目录纪律读取相关 README。
2. 打开 `agent/skills/data/align/SKILL.md` 并遵循其中完整流程。
3. 若 canonical skill 引用 `scripts/` / `templates/` / `references/`, 一律相对 canonical skill 目录解析, 不相对本 wrapper 目录解析。
4. 修改业务逻辑时只改 canonical skill 或对应业务模块; 本 wrapper 由 `bin/sync_agent_context.py` 再生成。
