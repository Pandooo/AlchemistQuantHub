---
name: aliyun-db-readonly
description: "阿里云 PolarDB PostgreSQL 兼容业务库只读查询入口（已合并原 aqh-db-readonly 与 aliyunDB）。支持在 quant02 经只读角色查询 gild_normal_quant（聚源）、gogoal_normal_quant（朝阳永续）、mkt_normal_quant，核对表结构、中文编码与受限只读 SQL，同时保留跨平台并发 hub 工具 pgq.py。触发词：/auto-aliyun:aliyun-db-readonly、PolarDB、查聚源库、查朝阳永续库、只读 SQL。"
---

# auto-aliyun:aliyun-db-readonly

这是 Codex 插件注册用的轻量 wrapper。AQH 的 skill 事实源仍在项目内 canonical 路径, 不要在本目录维护第二套业务逻辑。

## Canonical Source

- `agent/skills/aliyun/aliyun-db-readonly/SKILL.md`

## 使用规则

1. 先按 AGENTS.md 的目录纪律读取相关 README。
2. 打开 `agent/skills/aliyun/aliyun-db-readonly/SKILL.md` 并遵循其中完整流程。
3. 若 canonical skill 引用 `scripts/` / `templates/` / `references/`, 一律相对 canonical skill 目录解析, 不相对本 wrapper 目录解析。
4. 修改业务逻辑时只改 canonical skill 或对应业务模块; 本 wrapper 由 `bin/sync_agent_context.py` 再生成。
