---
name: aliyunDB
description: "阿里云 PolarDB PostgreSQL 兼容数据库只读访问共享版。使用本人数据库账号，经已授权堡垒机跳板机和并发 hub 查询 gogoal_normal_quant、gild_normal_quant 的库表、字段、样本、中文编码及单条只读 SQL。与 aliyunGPU 共用本机长连接，不含凭据，不提供管理员授权动作。用户明确要求查阿里云数据库、PolarDB、聚源或朝阳永续时使用。"
---

# auto-aliyun:aliyunDB

这是 Codex 插件注册用的轻量 wrapper。AQH 的 skill 事实源仍在项目内 canonical 路径, 不要在本目录维护第二套业务逻辑。

## Canonical Source

- `agent/skills/aliyun/aliyunDB/SKILL.md`

## 使用规则

1. 先按 AGENTS.md 的目录纪律读取相关 README。
2. 打开 `agent/skills/aliyun/aliyunDB/SKILL.md` 并遵循其中完整流程。
3. 若 canonical skill 引用 `scripts/` / `templates/` / `references/`, 一律相对 canonical skill 目录解析, 不相对本 wrapper 目录解析。
4. 修改业务逻辑时只改 canonical skill 或对应业务模块; 本 wrapper 由 `bin/sync_agent_context.py` 再生成。
