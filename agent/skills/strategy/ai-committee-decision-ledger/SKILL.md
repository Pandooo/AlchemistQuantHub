---
name: ai-committee-decision-ledger
description: "AI 委员会决策账本工具 — 将 feature_pack + committee_report 固化为 append-only decision ledger."
argument-hint: append --feature-pack <json> --committee-report <json> --ledger-dir <dir>
allowed-tools: [Read, Glob, Grep, Bash, Write, Edit]
phase: 4
depends-on: ["committee_report 已通过 schema 校验"]
produces: ["rounds/r{N}/decision_ledger/*.json"]
next: /auto-strategy-ai-committee:construct
skip-allowed: false
---

# /auto-strategy-ai-committee:decision-ledger

## 用途

把每个调仓日的输入包、委员会报告、manager 决策与模型元信息固化成 append-only ledger。ledger 是 replay / align / standard 的事实源。

## 最小字段

`decision_id / asof_date / rebalance_date / strategy_boundary_hash / feature_pack_hash / agent_roster / rounds / manager_decision / factor_weights / risk_budget / portfolio_constraints / llm_provider / model / prompt_hash / response_hash / created_at`

## 脚本入口

```bash
.venv/bin/python3 agent/skills/strategy/ai-committee-decision-ledger/scripts/decision_ledger.py append \
  --feature-pack rounds/r1/feature_packs/2024-02-01.json \
  --committee-report rounds/r1/committee_reports/2024-02-01.json \
  --ledger-dir rounds/r1/decision_ledger
```

批量 append:

```bash
.venv/bin/python3 agent/skills/strategy/ai-committee-decision-ledger/scripts/append_monthly_ledgers.py \
  --round-dir rounds/r3 \
  --require-target-weights \
  --stop-on-failure
```

## append-only 规则

- 同名 ledger 文件不存在: 写入。
- 同名 ledger 文件存在且内容完全一致: 视为幂等成功。
- 同名 ledger 文件存在但内容不同: 失败, 禁止覆盖。
- `decision_id` 同时绑定 feature pack 与 committee report 内容; 若同一调仓日重算
  `target_weights`, 会追加新的 ledger 文件, 旧 ledger 保留用于审计。
