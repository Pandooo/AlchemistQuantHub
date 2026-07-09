---
name: fmp
description: "Financial Modeling Prep (FMP) 数据访问 skill。用于通过 FMP stable REST API 或官方远程 MCP 获取全球行情、历史价格、公司财务、财务指标、分析师预期、新闻、宏观、ETF/基金、13F、SEC filing 等数据；支持验证 FMP API key、检索 symbol、预览 endpoint、落 raw 分区，以及为 MCP 客户端生成连接方式。触发词：/auto-data:fmp、FMP、Financial Modeling Prep、financialmodelingprep、美股财报、全球行情、FMP MCP。插件：auto-data。"
---

# auto-data:fmp

这是 Codex 插件注册用的轻量 wrapper。AQH 的 skill 事实源仍在项目内 canonical 路径, 不要在本目录维护第二套业务逻辑。

## Canonical Source

- `agent/skills/data/fmp/SKILL.md`

## 使用规则

1. 先按 AGENTS.md 的目录纪律读取相关 README。
2. 打开 `agent/skills/data/fmp/SKILL.md` 并遵循其中完整流程。
3. 若 canonical skill 引用 `scripts/` / `templates/` / `references/`, 一律相对 canonical skill 目录解析, 不相对本 wrapper 目录解析。
4. 修改业务逻辑时只改 canonical skill 或对应业务模块; 本 wrapper 由 `bin/sync_agent_context.py` 再生成。
