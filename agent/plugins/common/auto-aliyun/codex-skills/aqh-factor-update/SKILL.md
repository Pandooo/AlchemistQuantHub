---
name: aqh-factor-update
description: "指导 AQH 标准因子的公共快照消费、个人隔离环境更新及获授权的生产维护，按真实 factor_standard CLI 检查注册表、依赖水位、增量计划、raw score 和更新回执。适用于因子更新、SM_MKT_CAP、标准因子日更、StateIndex 水位及更新受阻排查；不自动全池更新、不重建历史、不训练模型、不发布公共数据或修改调度。"
---

# auto-aliyun:aqh-factor-update

这是 Codex 插件注册用的轻量 wrapper。AQH 的 skill 事实源仍在项目内 canonical 路径, 不要在本目录维护第二套业务逻辑。

## Canonical Source

- `agent/skills/aliyun/aqh-factor-update/SKILL.md`

## 使用规则

1. 先按 AGENTS.md 的目录纪律读取相关 README。
2. 打开 `agent/skills/aliyun/aqh-factor-update/SKILL.md` 并遵循其中完整流程。
3. 若 canonical skill 引用 `scripts/` / `templates/` / `references/`, 一律相对 canonical skill 目录解析, 不相对本 wrapper 目录解析。
4. 修改业务逻辑时只改 canonical skill 或对应业务模块; 本 wrapper 由 `bin/sync_agent_context.py` 再生成。
