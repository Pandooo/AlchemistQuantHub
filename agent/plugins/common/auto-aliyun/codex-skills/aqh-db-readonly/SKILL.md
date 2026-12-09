---
name: aqh-db-readonly
description: "指导团队成员通过本人 CPU 账号和管理员发放的个人只读数据库角色访问阿里云 PolarDB PostgreSQL 兼容业务库 gild_normal_quant、gogoal_normal_quant，检查身份与有效权限、查看表结构并执行受限只读查询。适用于只读用户访问、查库、查表、SecuMain 和中文编码排查；不使用供数账号、不开户、不授予权限、不执行写入或全库导出。"
---

# auto-aliyun:aqh-db-readonly

这是 Codex 插件注册用的轻量 wrapper。AQH 的 skill 事实源仍在项目内 canonical 路径, 不要在本目录维护第二套业务逻辑。

## Canonical Source

- `agent/skills/aliyun/aqh-db-readonly/SKILL.md`

## 使用规则

1. 先按 AGENTS.md 的目录纪律读取相关 README。
2. 打开 `agent/skills/aliyun/aqh-db-readonly/SKILL.md` 并遵循其中完整流程。
3. 若 canonical skill 引用 `scripts/` / `templates/` / `references/`, 一律相对 canonical skill 目录解析, 不相对本 wrapper 目录解析。
4. 修改业务逻辑时只改 canonical skill 或对应业务模块; 本 wrapper 由 `bin/sync_agent_context.py` 再生成。
