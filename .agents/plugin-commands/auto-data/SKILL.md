---
name: auto-data
description: "数据知识与标准化规则编排总控入口。包含两大职责：① 各数据源查询与字典（gild/gogoal/ricequant/ifind/fmp/crsp/wind/mysteel/mkt/gangtise-*）；② 数据标准化与质检规则（matrix/pool/feature/align/dq）。云上盘点与落地位置归 auto-aliyun（aliyun-data-ops/aliyun-data-build）。触发词：/auto-data、数据字典、数据标准化规则、matrix、pool、feature"
---

# /auto-data — auto-data 插件主入口

这是 Antigravity `/` 菜单适配用的轻量入口包装层（由 `bin/sync_agent_context.py` 自动生成）。
插件的编排与路由事实源仍在插件自身的 `commands/` 目录，不要在本目录维护第二套逻辑。

## Canonical Command Source

- `agent/plugins/auto-data/commands/auto-data.md`

## 使用规则

1. 立即读取 `agent/plugins/auto-data/commands/auto-data.md` 并严格按其中的路由决策表、流程编排与门控规范处理用户请求。
2. 路由到子 skill 或引用 `scripts/` / `references/` 时，一律以对应插件目录与 `agent/skills/` 下的 canonical 路径为准。
3. 修改插件主入口逻辑时只改 `agent/plugins/auto-data/commands/auto-data.md`，再运行 `bin/sync_agent_context.py` 刷新本包装层。
