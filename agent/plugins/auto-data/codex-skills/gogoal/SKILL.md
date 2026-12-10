---
name: gogoal
description: "检索朝阳永续 Go-Goal 盈利预测数据库2.0标准版基础+的离线数据字典。用于按业务问题寻找卖方研报、盈利预测、一致预期、行业/指数成分、研究员、机构及衍生指标的表和字段，核对单位、枚举、时间口径及有证据的表间关联，辅助生成查询方案。不适用于聚源或朝阳永续未被附件覆盖的其他产品；按需检索索引，不全量读取字典。触发词：/auto-data:gogoal"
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
