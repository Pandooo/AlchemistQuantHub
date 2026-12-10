# agent/subagents — 专属子助理 profile

## 用途

本目录保存 AQH 专属 subagent profile。Claude 通过 `.claude/agents/*.md` 加载这些文件；Codex 通过 `bin/sync_agent_context.py` 保留同一份 profile，并按文档里的「Codex 介入方式」映射到 explorer / worker 执行模式。

> **2026-12-10 调整**：原 `auto-data-ops` 子代理已移除；云上/本地数据盘点统一由主 agent 直接调用 `auto-aliyun:aliyun-data-ops` 执行。

## 兼容约定

- Claude frontmatter 保留 `name` / `description` / `model` / `tools` 等字段。
- 策略 / 因子审计类 subagent 若介入代码，必须先按 SPEC 对齐规则处理：发现偏差先更新 SPEC，经用户确认后再改代码。

## 当前 profile

| profile | Claude 用法 | Codex 用法 |
|---|---|---|
| `quant-spec-auditor.md` | `.claude/agents/quant-spec-auditor.md` 原文/SPEC 审计 | explorer 审计；用户确认后可 worker 修复受限代码 |
| `dependency-report-auditor.md` | `.claude/agents/dependency-report-auditor.md` 依赖链与报告审计 | explorer 只读审计 |
