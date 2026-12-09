---
name: auto-data
description: "数据模块编排总控入口。路由用户意图至各数据源、matrix、factor-standard、align、dq 与 Gangtise SaaS skill，并编排 raw 更新后的血缘增量更新。触发词：/auto-data、数据运维、数据盘点、血缘更新"
---

# /auto-data — auto-data 插件主入口

这是 Antigravity `/` 菜单适配用的轻量入口包装层（由 `bin/sync_agent_context.py` 自动生成）。
插件的编排与路由事实源仍在插件自身的 `commands/` 目录，不要在本目录维护第二套逻辑。

## Canonical Command Source

- `agent/plugins/common/auto-data/commands/auto-data.md`

## 使用规则

1. 立即读取 `agent/plugins/common/auto-data/commands/auto-data.md` 并严格按其中的路由决策表、流程编排与门控规范处理用户请求。
2. 路由到子 skill 或引用 `scripts/` / `references/` 时，一律以对应插件目录与 `agent/skills/` 下的 canonical 路径为准。
3. 修改插件主入口逻辑时只改 `agent/plugins/common/auto-data/commands/auto-data.md`，再运行 `bin/sync_agent_context.py` 刷新本包装层。
