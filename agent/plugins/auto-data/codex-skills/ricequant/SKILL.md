---
name: ricequant
description: "米筐 RQData 数据运维工具。通过 rqdatac Python API 获取 A股/期货/期权/基金/指数/可转债/宏观等全品类金融数据。支持动态 API 探索、分批取数即落盘、每日 1GB 配额管控、官方文档兜底查询。触发词：/data ricequant、米筐数据、rqdata、rqdatac。插件：auto-data。未来将替代 gild 成为核心数据源。"
---

# auto-data:ricequant

这是 Codex 插件注册用的轻量 wrapper。AQH 的 skill 事实源仍在项目内 canonical 路径, 不要在本目录维护第二套业务逻辑。

## Canonical Source

- `agent/skills/data/ricequant/SKILL.md`

## 使用规则

1. 先按 AGENTS.md 的目录纪律读取相关 README。
2. 打开 `agent/skills/data/ricequant/SKILL.md` 并遵循其中完整流程。
3. 若 canonical skill 引用 `scripts/` / `templates/` / `references/`, 一律相对 canonical skill 目录解析, 不相对本 wrapper 目录解析。
4. 修改业务逻辑时只改 canonical skill 或对应业务模块; 本 wrapper 由 `bin/sync_agent_context.py` 再生成。
