---
name: crsp
description: "CRSP US Stock 数据访问 skill。通过 WRDS PostgreSQL 以 MFA 安全、只读、schema-first 的方式发现并提取 CRSP CIZ 2.0 证券身份、日行情、收益、股数、复权因子、公司行为和退市数据；用于 CRSP/WRDS 权限探测、字段契约冻结、raw 接入与后续 matrix 构建。触发词：/auto-data:crsp、CRSP、WRDS、PERMNO、DLRET、CFACPR、CIZ。插件：auto-data。"
---

# auto-data:crsp

这是 Codex 插件注册用的轻量 wrapper。AQH 的 skill 事实源仍在项目内 canonical 路径, 不要在本目录维护第二套业务逻辑。

## Canonical Source

- `agent/skills/data/crsp/SKILL.md`

## 使用规则

1. 先按 AGENTS.md 的目录纪律读取相关 README。
2. 打开 `agent/skills/data/crsp/SKILL.md` 并遵循其中完整流程。
3. 若 canonical skill 引用 `scripts/` / `templates/` / `references/`, 一律相对 canonical skill 目录解析, 不相对本 wrapper 目录解析。
4. 修改业务逻辑时只改 canonical skill 或对应业务模块; 本 wrapper 由 `bin/sync_agent_context.py` 再生成。
