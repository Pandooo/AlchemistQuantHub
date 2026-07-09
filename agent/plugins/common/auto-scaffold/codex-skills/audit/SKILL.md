---
name: audit
description: "全局健康治理审计工具 — 8 项检查 (P11 独立性 / SKILL.md 全覆盖 / marketplace.json + common/private plugin schema / 池索引↔目录 / matrix 三方对齐 (class↔md↔parquet) / standard 包完整性 / cache 孤儿 / factor quant_core 收敛). 触发词：/auto-scaffold:audit、全局审计、治理巡检"
---

# auto-scaffold:audit

这是 Codex 插件注册用的轻量 wrapper。AQH 的 skill 事实源仍在项目内 canonical 路径, 不要在本目录维护第二套业务逻辑。

## Canonical Source

- `agent/skills/scaffold/audit/SKILL.md`

## 使用规则

1. 先按 AGENTS.md 的目录纪律读取相关 README。
2. 打开 `agent/skills/scaffold/audit/SKILL.md` 并遵循其中完整流程。
3. 若 canonical skill 引用 `scripts/` / `templates/` / `references/`, 一律相对 canonical skill 目录解析, 不相对本 wrapper 目录解析。
4. 修改业务逻辑时只改 canonical skill 或对应业务模块; 本 wrapper 由 `bin/sync_agent_context.py` 再生成。
