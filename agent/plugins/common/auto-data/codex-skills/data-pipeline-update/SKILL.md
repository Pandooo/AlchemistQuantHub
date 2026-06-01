---
name: data-pipeline-update
description: "数据三级链路自动更新编排 skill。当 raw 已由供应商 skill、人工搬运、hook、cron 或 plugin 调度更新后，使用本 skill 根据 raw 水位和数据血缘发现受影响的 matrix、standard factor cache、standard strategy cache，生成拓扑增量更新 plan，按计划构建可并行执行单元，并完成 align/dq/StateIndex 校验。边界：不负责 raw 拉取，不绕过 matrix-build/factor-standard/strategy runner，不手写 matrix/cache 路径。"
---

# auto-data:data-pipeline-update

这是 Codex 插件注册用的轻量 wrapper。AQH 的 skill 事实源仍在项目内 canonical 路径, 不要在本目录维护第二套业务逻辑。

## Canonical Source

- `agent/skills/data/data-pipeline-update/SKILL.md`

## 使用规则

1. 先按 AGENTS.md 的目录纪律读取相关 README。
2. 打开 `agent/skills/data/data-pipeline-update/SKILL.md` 并遵循其中完整流程。
3. 若 canonical skill 引用 `scripts/` / `templates/` / `references/`, 一律相对 canonical skill 目录解析, 不相对本 wrapper 目录解析。
4. 修改业务逻辑时只改 canonical skill 或对应业务模块; 本 wrapper 由 `bin/sync_agent_context.py` 再生成。
