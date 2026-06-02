---
name: backtest
description: "策略回测工具. 走 StrategyRunner 跑 strategy.py 所有 Strategy 类 → rounds/r{N}/strategies/{STRATEGY_CODE}/ 标准产物. 触发词：/auto-strategy-replicate:backtest、回测、跑策略"
---

# auto-strategy-ai-committee:backtest

这是 Codex 插件注册用的轻量 wrapper。AQH 的 skill 事实源仍在项目内 canonical 路径, 不要在本目录维护第二套业务逻辑。

## Canonical Source

- `agent/skills/strategy/backtest/SKILL.md`

## 使用规则

1. 先按 AGENTS.md 的目录纪律读取相关 README。
2. 打开 `agent/skills/strategy/backtest/SKILL.md` 并遵循其中完整流程。
3. 若 canonical skill 引用 `scripts/` / `templates/` / `references/`, 一律相对 canonical skill 目录解析, 不相对本 wrapper 目录解析。
4. 修改业务逻辑时只改 canonical skill 或对应业务模块; 本 wrapper 由 `bin/sync_agent_context.py` 再生成。
