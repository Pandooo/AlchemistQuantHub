---
name: matrix-build
description: "matrix 层唯一总入口 — 包装 quant_core.data.adapter 全套 (raw_to_matrix / matrix_query / matrix_catalog / matrix_updater + form views + PIT). 主 agent 默认直接调本 skill, 复杂盘点可选委派 auto-data-ops 做 read-only 探索. 触发词：/auto-data:matrix-build、构建/检索/提取/反查/视图 matrix。插件：auto-data"
---

# auto-data:matrix-build

这是 Codex 插件注册用的轻量 wrapper。AQH 的 skill 事实源仍在项目内 canonical 路径, 不要在本目录维护第二套业务逻辑。

## Canonical Source

- `agent/skills/data/matrix-build/SKILL.md`

## 使用规则

1. 先按 AGENTS.md 的目录纪律读取相关 README。
2. 打开 `agent/skills/data/matrix-build/SKILL.md` 并遵循其中完整流程。
3. 若 canonical skill 引用 `scripts/` / `templates/` / `references/`, 一律相对 canonical skill 目录解析, 不相对本 wrapper 目录解析。
4. 修改业务逻辑时只改 canonical skill 或对应业务模块; 本 wrapper 由 `bin/sync_agent_context.py` 再生成。
