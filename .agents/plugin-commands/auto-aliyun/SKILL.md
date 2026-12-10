---
name: auto-aliyun
description: "阿里云研究基础设施与云上执行总控入口。路由至 8 个统一 aliyun-* skill：连接传输、环境契约、PolarDB 只读查库、GPU 整卡队列、云上全域数据盘点、标准数据直连构建、上云执行编排与人工提交/增量更新。触发词：/auto-aliyun、阿里云运维、堡垒机、aqh-gpu、Lakebase、PolarDB、云上数据盘点、提交 submit"
---

# /auto-aliyun — auto-aliyun 插件主入口

这是 Antigravity `/` 菜单适配用的轻量入口包装层（由 `bin/sync_agent_context.py` 自动生成）。
插件的编排与路由事实源仍在插件自身的 `commands/` 目录，不要在本目录维护第二套逻辑。

## Canonical Command Source

- `agent/plugins/auto-aliyun/commands/auto-aliyun.md`

## 使用规则

1. 立即读取 `agent/plugins/auto-aliyun/commands/auto-aliyun.md` 并严格按其中的路由决策表、流程编排与门控规范处理用户请求。
2. 路由到子 skill 或引用 `scripts/` / `references/` 时，一律以对应插件目录与 `agent/skills/` 下的 canonical 路径为准。
3. 修改插件主入口逻辑时只改 `agent/plugins/auto-aliyun/commands/auto-aliyun.md`，再运行 `bin/sync_agent_context.py` 刷新本包装层。
