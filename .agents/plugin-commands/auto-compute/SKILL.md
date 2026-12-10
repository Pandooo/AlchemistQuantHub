---
name: auto-compute
description: "标准深度学习构建技巧与第三方云 GPU 计算总控（2 skills：dl-train / featurize；原 autodl 已合并入 featurize 并卸载）。触发词：/auto-compute、深度学习构建、GPU 训练门禁、Featurize"
---

# /auto-compute — auto-compute 插件主入口

这是 Antigravity `/` 菜单适配用的轻量入口包装层（由 `bin/sync_agent_context.py` 自动生成）。
插件的编排与路由事实源仍在插件自身的 `commands/` 目录，不要在本目录维护第二套逻辑。

## Canonical Command Source

- `agent/plugins/auto-compute/commands/auto-compute.md`

## 使用规则

1. 立即读取 `agent/plugins/auto-compute/commands/auto-compute.md` 并严格按其中的路由决策表、流程编排与门控规范处理用户请求。
2. 路由到子 skill 或引用 `scripts/` / `references/` 时，一律以对应插件目录与 `agent/skills/` 下的 canonical 路径为准。
3. 修改插件主入口逻辑时只改 `agent/plugins/auto-compute/commands/auto-compute.md`，再运行 `bin/sync_agent_context.py` 刷新本包装层。
