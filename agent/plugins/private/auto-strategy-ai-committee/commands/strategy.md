---
name: strategy
description: AI 委员会制策略主路由 — 双模式决策 + decision ledger replay, 产出 strategy.standard. 触发词：/auto-strategy-ai-committee:strategy、AI策略、委员会制策略
argument-hint: [strategy_name | status]
allowed-tools: [Read, Glob, Grep, Bash, Write, Edit, AskUserQuestion]
phase: orchestrator
depends-on: []
produces:
  - "strategy/research/<user>/<cat>/<name>/manifest.json (pipeline_method 事实源)"
  - "rounds/r{N}/feature_packs/"
  - "rounds/r{N}/decision_ledger/"
  - "strategy/standard/<cat>/<name>/v{N}/"
next: 条件路由 — ai-committee-spec / ai-committee-feature-pack / ai-committee-committee-run / ai-committee-decision-ledger / ai-committee-construct / backtest / ai-committee-align / ai-committee-standard / experience
skip-allowed: true
---

# /auto-strategy-ai-committee:strategy

## §1 定位

本 command 是 AI 委员会制策略研究方法的总入口。它不实现业务计算, 只按研究目录状态路由到对应 skill。

核心原则:
- research 调仓日可以调用 AI 委员会。
- replay / align / standard 只读 `decision_ledger`, 不重新调用 AI。
- deterministic 计算走 `quant_core.strategy` / `quant_core.optimizer` / `quant_core.data.adapter`。

## §2 pipeline_method

每个 research 项目的 `manifest.json#pipeline_method` 固定为:

```json
{
  "plugin": "auto-strategy-ai-committee",
  "method": "committee_factor_allocation",
  "workflow_kind": "custom",
  "entry_command": "/auto-strategy-ai-committee:strategy",
  "skills": [
    "ai-committee-spec",
    "ai-committee-feature-pack",
    "ai-committee-committee-run",
    "ai-committee-decision-ledger",
    "ai-committee-construct",
    "backtest",
    "ai-committee-align",
    "ai-committee-standard",
    "experience"
  ]
}
```

## §3 流程

```
spec
  -> feature-pack
  -> committee-run
  -> decision-ledger
  -> construct
  -> backtest
  -> align
  -> ai-committee-standard
  -> experience
```

## §4 阶段完成标志

| 阶段 | 完成标志 |
|---|---|
| spec | `SPEC.md` 存在且声明 strategy boundary / AI committee boundary |
| feature-pack | `rounds/r{N}/feature_packs/*.json` 存在 |
| committee-run | `rounds/r{N}/committee_reports/*.json` 存在 |
| decision-ledger | `rounds/r{N}/decision_ledger/*.json` 存在且 schema 校验通过 |
| construct | `exploration/strategy.py` + `rounds/r{N}/CONSTRUCT_LOG.md` |
| backtest | `rounds/r{N}/BACKTEST_REPORT.md` |
| align | `rounds/r{N}/ALIGN_REPORT.md` |
| standard | `strategy/standard/<cat>/<name>/v{N}/` |
| experience | `.data/experience/auto-strategy-ai-committee/<user>/` |

## §5 ASK 触发点

- 数据缺口影响策略边界或 AI 输入字段。
- committee 输出无法通过 JSON schema 且 fallback 会改变策略风险预算。
- align 发现未来数据、ledger hash 不一致、`handle_bar()` 中出现 LLM 调用或直接 parquet 读取。
- standard 入库前 ledger 是否随包冻结不明确。

## §6 关联资源

| 类型 | 资源 | 用途 |
|---|---|---|
| skill | [[agent/skills/strategy/ai-committee-spec/SKILL.md|ai-committee-spec]] | 生成 AI 策略 SPEC |
| skill | [[agent/skills/strategy/ai-committee-feature-pack/SKILL.md|ai-committee-feature-pack]] | PIT 安全输入包 |
| skill | [[agent/skills/strategy/ai-committee-committee-run/SKILL.md|ai-committee-committee-run]] | 委员会讨论 |
| skill | [[agent/skills/strategy/ai-committee-decision-ledger/SKILL.md|ai-committee-decision-ledger]] | append-only 决策账本 |
| skill | [[agent/skills/strategy/ai-committee-construct/SKILL.md|ai-committee-construct]] | ledger replay 策略 |
| skill | [[agent/skills/strategy/ai-committee-align/SKILL.md|ai-committee-align]] | 前视与可复现审计 |
| skill | [[agent/skills/strategy/ai-committee-standard/SKILL.md|ai-committee-standard]] | ledger 冻结后标准化 |
| 脚本 | [[agent/plugins/private/auto-strategy-ai-committee/scripts/rebuild_catalog.py|rebuild_catalog.py]] | manifest 刷新 + StateIndex 扫描 |

