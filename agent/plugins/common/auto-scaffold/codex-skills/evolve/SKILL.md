---
name: evolve
description: "治理后处置工具 — 重建派生索引 (catalog/CATALOG/registry 投影) + 孤儿数据归档清理 + 经验沉淀到 .data/experience/auto-scaffold/{user}/entries/. 触发词：/auto-scaffold:evolve、索引重建、孤儿清理、治理沉淀"
---

# auto-scaffold:evolve

这是 Codex 插件注册用的轻量 wrapper。AQH 的 skill 事实源仍在项目内 canonical 路径, 不要在本目录维护第二套业务逻辑。

## Canonical Source

- `agent/skills/scaffold/evolve/SKILL.md`

## 使用规则

1. 先按 AGENTS.md 的目录纪律读取相关 README。
2. 打开 `agent/skills/scaffold/evolve/SKILL.md` 并遵循其中完整流程。
3. 若 canonical skill 引用 `scripts/` / `templates/` / `references/`, 一律相对 canonical skill 目录解析, 不相对本 wrapper 目录解析。
4. 修改业务逻辑时只改 canonical skill 或对应业务模块; 本 wrapper 由 `bin/sync_agent_context.py` 再生成。
