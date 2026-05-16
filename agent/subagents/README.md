# agent/subagents — 专属子助理 profile

## 用途

本目录保存 AQH 专属 subagent profile。Claude 通过 `.claude/agents/*.md` 加载这些文件；Codex 通过 `bin/sync_agent_context.py` 保留同一份 profile，并按文档里的 “Codex 介入方式” 映射到 explorer / worker 执行模式。

## 兼容约定

- Claude frontmatter 继续保留 `name` / `description` / `model` / `tools` 等字段，不为了 Codex 改名或拆文件。
- Codex 只新增 `codex` frontmatter 和正文说明；Claude 应忽略未知字段。
- 默认用 Codex explorer 做 read-only 盘点、审计、定位；只有用户明确要求修复且主 agent 已确认写入范围时，才可交给 Codex worker 改代码。
- 数据类 subagent 不写 raw / matrix / cache；执行仍由主 agent 调 `auto-data` skill 或 `quant_core.data` runner。
- 策略 / 因子审计类 subagent 如果介入代码，必须先按 SPEC 对齐规则处理：发现 SPEC 与实现偏差时先更新 SPEC，经用户确认后再改代码。

## 当前 profile

| profile | Claude 用法 | Codex 用法 |
|---|---|---|
| `auto-data-ops.md` | `.claude/agents/auto-data-ops.md` read-only 数据盘点 | explorer only, 不写文件 |
| `quant-spec-auditor.md` | `.claude/agents/quant-spec-auditor.md` 原文/SPEC 审计 | explorer 审计; 用户确认后可 worker 修复受限代码 |
