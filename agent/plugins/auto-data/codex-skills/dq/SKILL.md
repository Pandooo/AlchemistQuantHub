---
name: dq
description: "数据质量检测工具。对本地缓存(parquet)和数据库执行通用质量检查：日历交叉检验、数据量趋势、资产/指标覆盖变化、重复检测、静默不变检测。触发词：/auto-data:dq、数据质检、质量检查。插件：auto-data"
---

# auto-data:dq

这是 Codex 插件注册用的轻量 wrapper。AQH 的 skill 事实源仍在项目内 canonical 路径, 不要在本目录维护第二套业务逻辑。

## Canonical Source

- `agent/skills/data/dq/SKILL.md`

## 使用规则

1. 先按 AGENTS.md 的目录纪律读取相关 README。
2. 打开 `agent/skills/data/dq/SKILL.md` 并遵循其中完整流程。
3. 若 canonical skill 引用 `scripts/` / `templates/` / `references/`, 一律相对 canonical skill 目录解析, 不相对本 wrapper 目录解析。
4. 修改业务逻辑时只改 canonical skill 或对应业务模块; 本 wrapper 由 `bin/sync_agent_context.py` 再生成。
