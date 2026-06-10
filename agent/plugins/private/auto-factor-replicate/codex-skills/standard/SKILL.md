---
name: standard
description: "因子标准化入库工具 — 把研究产物按 .data/factor/code/<style>/<factor_name>/v{N}/ 当前标准包结构入库 (factor.py 保留计算契约, StateIndex 管状态), StateIndex 统一状态管理 → result 域自动维护. 四来源 (research_replication / matrix_derived / self_built / third_party_score). 触发词：/auto-factor-replicate:standard、标准化、入库、定版"
---

# auto-factor-replicate:standard

这是 Codex 插件注册用的轻量 wrapper。AQH 的 skill 事实源仍在项目内 canonical 路径, 不要在本目录维护第二套业务逻辑。

## Canonical Source

- `agent/skills/factor/standard/SKILL.md`

## 使用规则

1. 先按 AGENTS.md 的目录纪律读取相关 README。
2. 打开 `agent/skills/factor/standard/SKILL.md` 并遵循其中完整流程。
3. 若 canonical skill 引用 `scripts/` / `templates/` / `references/`, 一律相对 canonical skill 目录解析, 不相对本 wrapper 目录解析。
4. 修改业务逻辑时只改 canonical skill 或对应业务模块; 本 wrapper 由 `bin/sync_agent_context.py` 再生成。
