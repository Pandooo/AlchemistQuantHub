---
name: auto-strategy
description: "策略研究流程总控（原 auto-strategy-replicate）。按条件路由推进 spec → 数据盘点/构建 → construct → 上云冒烟与回测 → align → experience（研究终点，不含标准化/提交）。触发词：/auto-strategy、新策略、策略研究、策略回测"
---

# /auto-strategy — auto-strategy 插件主入口

这是 Antigravity `/` 菜单适配用的轻量入口包装层（由 `bin/sync_agent_context.py` 自动生成）。
插件的编排与路由事实源仍在插件自身的 `commands/` 目录，不要在本目录维护第二套逻辑。

## Canonical Command Source

- `agent/plugins/auto-strategy/commands/auto-strategy.md`

## 使用规则

1. 立即读取 `agent/plugins/auto-strategy/commands/auto-strategy.md` 并严格按其中的路由决策表、流程编排与门控规范处理用户请求。
2. 路由到子 skill 或引用 `scripts/` / `references/` 时，一律以对应插件目录与 `agent/skills/` 下的 canonical 路径为准。
3. 修改插件主入口逻辑时只改 `agent/plugins/auto-strategy/commands/auto-strategy.md`，再运行 `bin/sync_agent_context.py` 刷新本包装层。
