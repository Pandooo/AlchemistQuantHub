---
name: ai-committee-spec
description: "AI 委员会制策略 SPEC 工具 — 将策略边界、AI 委员会配置、ledger replay 规则写入 SPEC.md."
argument-hint: [strategy_name]
allowed-tools: [Read, Glob, Grep, Bash, Write, Edit, AskUserQuestion]
phase: 1
depends-on: []
produces: ["strategy/research/<user>/<cat>/<name>/SPEC.md"]
next: /auto-strategy-ai-committee:feature-pack
skip-allowed: false
---

# /auto-strategy-ai-committee:spec

## 用途

生成 AI 委员会制策略的 SPEC.md。该 SPEC 必须在普通策略 SPEC 基础上额外声明:

- 策略边界: universe、策略大类、调仓周期、目标年化/超额年化、最大回撤、跟踪误差、换手、beta/行业/个股约束。
- AI 委员会边界: manager、研究员列表、默认轮次、最大轮次、可用输入字段、fallback 规则。
- ledger replay 边界: research 阶段允许实时 AI, replay / align / standard 阶段只读 `decision_ledger`。

## 强制章节

| 章节 | 内容 |
|---|---|
| SPEC.1 来源 | `self_designed` / `tool_framework`; 本插件默认 `committee_factor_allocation` |
| SPEC.2 策略逻辑 | AI 委员会为何能动态配置因子 |
| SPEC.3 参数词汇表 | 调仓周期、轮次、目标风险收益、约束阈值 |
| SPEC.4 AI 委员会流程 | manager + 风格研究员 + 圆桌顺序 |
| SPEC.5 数据合约 | factor standard / factor cache / matrix / strategy standard 输入 |
| SPEC.6 回测约束 | BacktestConstraints 与 ST/停牌/涨跌停处理 |
| SPEC.7 rqalpha 集成 | `StrategyBase` + ledger replay |
| SPEC.8 ledger schema | `decision_ledger` 最小字段和 fallback |
| SPEC.9 回测区间与预期 | 年化、超额、最大回撤、换手、TE 等 |
| SPEC.10 前视偏差清单 | feature pack asof、LLM 禁入 handle_bar、ledger hash |

## manifest

SPEC 创建后必须写 `manifest.json#pipeline_method`:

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

## 禁忌

- 不允许把缺失市场状态指标临时替换成别的字段; 必须标缺口并走数据流程。
- 不允许把 LLM 输出当成 deterministic 计算结果; 必须落 ledger。
- 不允许 standard 包实时调用 AI。

