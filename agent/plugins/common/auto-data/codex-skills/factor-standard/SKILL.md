---
name: factor-standard
description: "标准因子运维调度工具。围绕 data/pipeline/sources/factor_standard 的 CLI 调度 standard factor 的 StateIndex 注册、score cache 初始化、增量更新、状态查询与 matrix 影响反查；默认只维护 score，回测/图表必须由用户显式触发。触发词：/auto-data:factor-standard、标准因子更新、factor standard cache、因子运维。插件：auto-data"
---

# auto-data:factor-standard

这是 Codex 插件注册用的轻量 wrapper。AQH 的 skill 事实源仍在项目内 canonical 路径, 不要在本目录维护第二套业务逻辑。

## Canonical Source

- `agent/skills/data/factor-standard/SKILL.md`

## 使用规则

1. 先按 AGENTS.md 的目录纪律读取相关 README。
2. 打开 `agent/skills/data/factor-standard/SKILL.md` 并遵循其中完整流程。
3. 若 canonical skill 引用 `scripts/` / `templates/` / `references/`, 一律相对 canonical skill 目录解析, 不相对本 wrapper 目录解析。
4. 修改业务逻辑时只改 canonical skill 或对应业务模块; 本 wrapper 由 `bin/sync_agent_context.py` 再生成。
