---
name: mkt
description: "内部 MKT Oracle 库 (10.70.13.71:1521/rsdb) 数据运维工具。汇集 Barra CNE5 官方因子 + 朝阳永续 TTM 滚动一致预期等内部落地数据。授权网络人工搬运, 落地到 .data/raw/mkt/. 触发词：/auto-data:mkt"
---

# auto-data:mkt

这是 Codex 插件注册用的轻量 wrapper。AQH 的 skill 事实源仍在项目内 canonical 路径, 不要在本目录维护第二套业务逻辑。

## Canonical Source

- `agent/skills/data/mkt/SKILL.md`

## 使用规则

1. 先按 AGENTS.md 的目录纪律读取相关 README。
2. 打开 `agent/skills/data/mkt/SKILL.md` 并遵循其中完整流程。
3. 若 canonical skill 引用 `scripts/` / `templates/` / `references/`, 一律相对 canonical skill 目录解析, 不相对本 wrapper 目录解析。
4. 修改业务逻辑时只改 canonical skill 或对应业务模块; 本 wrapper 由 `bin/sync_agent_context.py` 再生成。
