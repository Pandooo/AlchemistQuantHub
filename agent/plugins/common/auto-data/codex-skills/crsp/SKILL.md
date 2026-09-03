---
name: crsp
description: "CRSP US Stock 数据访问 skill。通过 WRDS PostgreSQL 以 MFA 安全、只读、schema-first 的方式发现并提取 CRSP CIZ 2.0 证券身份、日行情、收益、股数、复权因子、公司行为和退市数据；用于 CRSP/WRDS 权限探测、字段契约冻结、raw 接入与后续 matrix 构建。触发词：/auto-data:crsp、CRSP、WRDS、PERMNO、DLRET、CFACPR、CIZ。插件：auto-data。"
---

# auto-data:crsp

这是Codex插件注册用的轻量wrapper。AQH的skill事实源在项目canonical路径，不在本目录维护第二套业务逻辑。

## Canonical Source

- `agent/skills/data/crsp/SKILL.md`

## 使用规则

1. 先按AGENTS.md目录纪律读取相关README。
2. 打开 `agent/skills/data/crsp/SKILL.md` 并遵循完整流程。
3. canonical skill引用的 `scripts/`、`references/` 一律相对canonical目录解析。
4. 修改业务逻辑只改canonical skill或对应数据客户端/source pipeline；wrapper由同步工具再生成。
