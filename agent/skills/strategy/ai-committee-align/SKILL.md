---
name: ai-committee-align
description: "AI 委员会策略审计工具 — 检查 feature_pack 前视、decision ledger 可复现性、handle_bar 禁用 LLM/直读 parquet."
argument-hint: [research_dir] --round rN
allowed-tools: [Read, Glob, Grep, Bash, Write, Edit, AskUserQuestion]
phase: 7
depends-on: ["backtest 已完成或至少存在 replay artifacts"]
produces: ["rounds/r{N}/ALIGN_REPORT.md"]
next: /auto-strategy-ai-committee:standard
skip-allowed: false
---

# /auto-strategy-ai-committee:align

## 必查项

- feature pack 任一输入 `max_observed_date <= asof_date`
- matrix 输入记录 `.md` 元数据阅读痕迹
- decision ledger schema 完整、decision_id 不重复、hash 字段存在
- `handle_bar()` 中无 LLM 调用、无 `pd.read_parquet`、无 `MatrixAdapter`
- 回测结果无 high Sharpe / low maxdd 等 SUSPECT

## 脚本入口

```bash
.venv/bin/python3 agent/skills/strategy/ai-committee-align/scripts/align_audit.py \
  --strategy-py strategy/research/<user>/<cat>/<name>/exploration/strategy.py \
  --feature-pack rounds/r1/feature_packs/2024-02-01.json \
  --ledger-dir rounds/r1/decision_ledger
```

退出码非 0 时禁止 standard。

