---
name: ai-committee-standard
description: "AI 委员会策略标准化前置工具 — 冻结 decision ledger 后委托 strategy standard 入库."
argument-hint: "[strategy_name] [--round rN]"
allowed-tools: [Read, Glob, Grep, Bash, Write, Edit, AskUserQuestion]
phase: 8
depends-on: ["ai-committee-align PASS"]
produces: [".data/strategy/code/<cat>/<name>/v{N}/ + frozen decision_ledger"]
next: /auto-strategy-ai-committee:experience
skip-allowed: false
---

# /auto-strategy-ai-committee:standard

## 用途

在普通 `.data/strategy/code` 入库前执行 AI 委员会专项前置:

1. 确认 `rounds/r{N}/decision_ledger/` schema 校验通过。
2. 确认 `exploration/strategy.py` 是 ledger replay 策略。
3. 确认 standard 包必须冻结 ledger, 不允许 standard 阶段实时调用 AI。
4. 之后委托现有 [[agent/skills/strategy/standard/SKILL.md|strategy standard]] 完成标准化。

## 禁忌

- 不允许把 research 阶段的实时 LLM 调用带入 `.data/strategy/code`。
- 不允许 ledger 未冻结就发布 latest。
- 不允许跳过 `ai-committee-align`。

