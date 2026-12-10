---
name: gild
description: "按需检索恒生聚源 Gildata 的离线数据字典，用于从股票、港股、基金、债券、指数、财务、研报及宏观等数据表中寻找字段，核对单位、枚举、时间口径、业务唯一性和有原文证据的表间关联。支持 CT_SystemConst 分类条件、证券/公司编码区分和 _SE 从表线索；不全量读取字典，不适用于朝阳永续或当前导出未覆盖的聚源产品。触发词：/auto-data:gild"
---

# auto-data:gild

这是 Codex 插件注册用的轻量 wrapper。AQH 的 skill 事实源仍在项目内 canonical 路径, 不要在本目录维护第二套业务逻辑。

## Canonical Source

- `agent/skills/data/gild/SKILL.md`

## 使用规则

1. 先按 AGENTS.md 的目录纪律读取相关 README。
2. 打开 `agent/skills/data/gild/SKILL.md` 并遵循其中完整流程。
3. 若 canonical skill 引用 `scripts/` / `templates/` / `references/`, 一律相对 canonical skill 目录解析, 不相对本 wrapper 目录解析。
4. 修改业务逻辑时只改 canonical skill 或对应业务模块; 本 wrapper 由 `bin/sync_agent_context.py` 再生成。
