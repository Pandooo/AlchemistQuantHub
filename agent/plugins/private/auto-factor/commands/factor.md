---
name: factor
description: 兼容别名。auto-factor 已迁移为 auto-factor-replicate；请使用 /auto-factor-replicate:factor。
argument-hint: [factor_name]
allowed-tools: [Read]
phase: orchestrator
depends-on: []
produces: []
next: /auto-factor-replicate:factor
skip-allowed: true
---

# /auto-factor:factor — 兼容别名

`auto-factor` 已降级为旧入口兼容别名。新的因子复现私域插件事实源是 `/auto-factor-replicate:factor`。

不要在本目录新增研究流程逻辑；新增能力应写入 `agent/plugins/private/auto-factor-replicate/` 与 `agent/skills/factor/`。
