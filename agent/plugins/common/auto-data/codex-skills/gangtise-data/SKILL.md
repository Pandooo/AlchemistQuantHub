---
name: gangtise-data
description: "通过 Gangtise 金融 Open API 拉取结构化量化数据，包括日K行情、A股日资金流向、财务三大报表、主营构成、行业指标时序、估值分位、题材指数画像与成分股等；证券解析（security）已嵌入各数据脚本，可按证券名称、简称、拼音或代码指代标的，更推荐名称查询。当用户需要可落盘的表格化行情与基本面数据，或题材 Markdown 画像时使用。"
---

# auto-data:gangtise-data

这是 Codex 插件注册用的轻量 wrapper。AQH 的 skill 事实源仍在项目内 canonical 路径, 不要在本目录维护第二套业务逻辑。

## Canonical Source

- `agent/skills/data/gangtise-data/SKILL.md`

## 使用规则

1. 先按 AGENTS.md 的目录纪律读取相关 README。
2. 打开 `agent/skills/data/gangtise-data/SKILL.md` 并遵循其中完整流程。
3. 若 canonical skill 引用 `scripts/` / `templates/` / `references/`, 一律相对 canonical skill 目录解析, 不相对本 wrapper 目录解析。
4. 修改业务逻辑时只改 canonical skill 或对应业务模块; 本 wrapper 由 `bin/sync_agent_context.py` 再生成。
