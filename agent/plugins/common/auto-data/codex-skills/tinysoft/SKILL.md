---
name: tinysoft
description: "天软 TinySoft 数据运维 skill。两条独立通道 — pyTSL 历史取数 (2014 起 Level-2 逐笔委托/成交/快照/最优价50 + 133 个数据包) 与 tshq_py 盘中 NATS 推送。天软已封装 L2 撤单指标 (撤单量/笔数/占比 + 委买卖总量), 撤单率的分子分母直接给, 无需自行配对逐笔。触发词：/auto-data:tinysoft、天软、TinySoft、TSL、pyTSL、L2 指标、撤单指标。插件：auto-data。"
---

# auto-data:tinysoft

这是Codex插件注册用的轻量wrapper。AQH的skill事实源在项目canonical路径，不在本目录维护第二套业务逻辑。

## Canonical Source

- `agent/skills/data/tinysoft/SKILL.md`

## 使用规则

1. 先按AGENTS.md目录纪律读取相关README。
2. 打开 `agent/skills/data/tinysoft/SKILL.md` 并遵循完整流程。
3. canonical skill引用的 `scripts/`、`references/` 一律相对canonical目录解析。
4. 修改业务逻辑只改canonical skill；wrapper由同步工具再生成。
