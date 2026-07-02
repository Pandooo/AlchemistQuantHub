---
name: matrix
description: "matrix 层唯一总入口 — class-base 注册 (matrix/<source>/*.py BaseMatrix 子类) + 定义 base (raw_direct/raw_state/source_normalized/factor) / temp matrix 边界, 调度 quant_core.matrix (MatrixRunner / MatrixClassRegistry / MatrixAdapter / MatrixBuilder / MatrixUpdater / MatrixAuditor / delete_matrix) / CLI。触发词：/auto-data:matrix、构建/查询/更新/删除/审计 matrix、写 matrix 脚本。插件：auto-data"
---

# auto-data:matrix

这是 Codex 插件注册用的轻量 wrapper。AQH 的 skill 事实源仍在项目内 canonical 路径, 不要在本目录维护第二套业务逻辑。

## Canonical Source

- `agent/skills/data/matrix/SKILL.md`

## 使用规则

1. 先按 AGENTS.md 的目录纪律读取相关 README。
2. 打开 `agent/skills/data/matrix/SKILL.md` 并遵循其中完整流程。
3. 若 canonical skill 引用 `scripts/` / `templates/` / `references/`, 一律相对 canonical skill 目录解析, 不相对本 wrapper 目录解析。
4. 修改业务逻辑时只改 canonical skill 或对应业务模块; 本 wrapper 由 `bin/sync_agent_context.py` 再生成。
