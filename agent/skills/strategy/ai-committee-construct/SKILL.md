---
name: ai-committee-construct
description: "AI 委员会 replay 策略构建工具 — 生成只读 decision ledger 的 StrategyBase 策略骨架."
argument-hint: [research_dir] --round rN
allowed-tools: [Read, Glob, Grep, Bash, Write, Edit, AskUserQuestion]
phase: 5
depends-on: ["decision_ledger 已存在并校验通过"]
produces: ["strategy/research/<user>/<cat>/<name>/exploration/strategy.py"]
next: /auto-strategy-ai-committee:backtest
skip-allowed: false
---

# /auto-strategy-ai-committee:construct

## 用途

生成 ledger replay 策略。该策略:

- 继承 `quant_core.strategy.StrategyBase`
- `prepare()` 加载 `decision_ledger`
- `handle_bar()` 只在调仓日读取当前日期的 ledger 决策
- `handle_bar()` 不调用 LLM、不读 parquet、不调用 MatrixAdapter

## 脚本入口

```bash
.venv/bin/python3 agent/skills/strategy/ai-committee-construct/scripts/construct_replay_strategy.py \
  strategy/research/<user>/<cat>/<name> \
  --round r1
```

生成的策略支持 `manager_decision.target_weights` 作为直接持仓权重。若 manager 只给因子权重而未给组合权重, 策略不下单, align 会提示需要补组合优化层。

## 净值回放入口

`replay_ledger_nav.py` 用已落地的 decision ledger `target_weights` 做确定性 close-to-close 回放, 不调用 LLM。默认假设调仓日在收盘后生效, 即本日收益仍来自上一期权重, 新权重从下一根 bar 开始贡献收益。

```bash
.venv/bin/python3 agent/skills/strategy/ai-committee-construct/scripts/replay_ledger_nav.py \
  --ledger-dir strategy/research/<user>/<cat>/<name>/rounds/rN/decision_ledger \
  --start-date 2024-01-31 \
  --end-date 2025-12-31 \
  --output-csv strategy/research/<user>/<cat>/<name>/rounds/rN/results/nav.csv \
  --output-json strategy/research/<user>/<cat>/<name>/rounds/rN/results/nav_metrics.json
```

默认股票收益用 `ricequant_cn_eq_stock_quote_1d_close`, 基准用 `ricequant_cn_eq_index_quote_1d_close` 的 `000906.XSHG`。如需正式复权收益口径, 显式传入 `--stock-close-matrix ricequant_cn_eq_stock_quote_1d_close_adj --stock-close-metadata-md .data/matrix/ricequant_cn_eq_stock_quote_1d_close_adj.md`。
