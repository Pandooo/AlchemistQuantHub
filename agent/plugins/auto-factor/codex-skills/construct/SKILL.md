---
name: construct
description: "因子构建工具。从 SPEC.md 生成 factor.py (BaseFactor) + 创建 rounds/r{N}/ 目录 + (条件) 写 strategy.py 复现骨架。仅做静态校验 + 数据 dry-load + 5-bar smoke. 触发词：/auto-factor:construct、构建因子、施工"
---

# auto-factor:construct

这是 Codex 插件注册用的轻量 wrapper。AQH 的 skill 事实源仍在项目内 canonical 路径, 不要在本目录维护第二套业务逻辑。

## Canonical Source

- `agent/skills/factor/construct/SKILL.md`

## 使用规则

1. 先按 AGENTS.md 的目录纪律读取相关 README。
2. 打开 `agent/skills/factor/construct/SKILL.md` 并遵循其中完整流程。
3. 若 canonical skill 引用 `scripts/` / `templates/` / `references/`, 一律相对 canonical skill 目录解析, 不相对本 wrapper 目录解析。
4. 修改业务逻辑时只改 canonical skill 或对应业务模块; 本 wrapper 由 `bin/sync_agent_context.py` 再生成。
