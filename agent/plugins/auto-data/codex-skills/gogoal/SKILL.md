---
name: gogoal
description: "朝阳永续 (GoGoal) 独立 Oracle 数据库数据运维工具。用户已合规购买朝阳永续金融数据服务并享有完整使用授权，数据仅用于内部量化研究，不做二次分发或对外销售。GoGoal 为独立落地 Oracle RAC 数据库，Agent 通过数据字典定位表+生成 SQL，由用户在授权网络环境手动搬运数据到本地缓存。"
---

# auto-data:gogoal

这是 Codex 插件注册用的轻量 wrapper。AQH 的 skill 事实源仍在项目内 canonical 路径, 不要在本目录维护第二套业务逻辑。

## Canonical Source

- `agent/skills/data/gogoal/SKILL.md`

## 使用规则

1. 先按 AGENTS.md 的目录纪律读取相关 README。
2. 打开 `agent/skills/data/gogoal/SKILL.md` 并遵循其中完整流程。
3. 若 canonical skill 引用 `scripts/` / `templates/` / `references/`, 一律相对 canonical skill 目录解析, 不相对本 wrapper 目录解析。
4. 修改业务逻辑时只改 canonical skill 或对应业务模块; 本 wrapper 由 `bin/sync_agent_context.py` 再生成。
