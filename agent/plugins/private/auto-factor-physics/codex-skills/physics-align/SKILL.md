---
name: physics-align
description: "物理因子理论对齐审计。对比 SPEC / 代码 / backtest 产物与源论文物理理论的一致性 — 理论对齐 + Alpha 纯度 + Barra 暴露 + 经验启示。触发词：/auto-factor-physics:physics-align、理论对齐、物理审计"
---

# auto-factor-physics:physics-align

这是 Codex 插件注册用的轻量 wrapper。AQH 的 skill 事实源仍在项目内 canonical 路径, 不要在本目录维护第二套业务逻辑。

## Canonical Source

- `agent/skills/factor/physics-align/SKILL.md`

## 使用规则

1. 先按 AGENTS.md 的目录纪律读取相关 README。
2. 打开 `agent/skills/factor/physics-align/SKILL.md` 并遵循其中完整流程。
3. 若 canonical skill 引用 `scripts/` / `templates/` / `references/`, 一律相对 canonical skill 目录解析, 不相对本 wrapper 目录解析。
4. 修改业务逻辑时只改 canonical skill 或对应业务模块; 本 wrapper 由 `bin/sync_agent_context.py` 再生成。
