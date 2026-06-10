# 标准化报告 — {{STRATEGY_CODE}}

> Origin: {{ORIGIN}} | Category: {{CATEGORY}} | Version: v{{VERSION}} | 日期: {{DATE}}

## 入库路径

```
.data/strategy/code/{{CATEGORY}}/{{STRATEGY_CODE_LOWER}}/v{{VERSION}}/
├── strategy.py
├── SPEC.md
├── tags.yaml
└── metrics.json
```

## 前置条件检查

| 条件 | 状态 | 说明 |
|------|------|------|
| backtest PASS | {{BACKTEST_STATUS}} | {{BACKTEST_DETAIL}} |
| align 通过 (research_replication) | {{ALIGN_STATUS}} | {{ALIGN_DETAIL}} |
| Sharpe > 阈值 | {{SHARPE_STATUS}} | {{SHARPE_DETAIL}} |

## verify_standard 检查

| # | 检查项 | 状态 |
|---|--------|------|
| 1 | 必需文件 (strategy.py + SPEC.md + tags.yaml + metrics.json) | {{V1}} |
| 2 | P11 合规 (无外部仓库依赖) | {{V2}} |
| 3 | strategy_code 一致性 | {{V3}} |
| 4 | strategy.py import quant_core.strategy | {{V4}} |
| 5 | StrategyBase 子类存在 | {{V5}} |
| 6 | P5 standalone (无 research 依赖) | {{V6}} |

## 派生链更新

- [ ] StateIndex 已扫描更新
- [ ] result 域已初始化
