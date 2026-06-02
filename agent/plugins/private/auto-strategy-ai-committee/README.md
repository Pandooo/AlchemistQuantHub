# Plugin: auto-strategy-ai-committee

## 用途

AI 委员会制策略研究 private plugin。它把"manager agent + 多个风格研究员"的调仓日决策流程封装成一套策略研究方法, 最终仍收敛为普通 `strategy.standard` 产物。

首版范围:
- A 股多因子策略
- `enhancement` / `active` / `neutral`
- 双模式决策: research 阶段可实时调用委员会, replay / align / standard 阶段只读 `decision_ledger`

## 目录

```
auto-strategy-ai-committee/
├── README.md
├── marketplace.json
├── commands/strategy.md
├── scripts/rebuild_catalog.py
├── skills/                 # sync_agent_context.py 生成 symlink
├── codex-skills/           # sync_agent_context.py 生成 wrapper
└── .codex-plugin/plugin.json
```

## 三步飞轮

| 阶段 | skill |
|---|---|
| forward | ai-committee-spec / ai-committee-feature-pack / ai-committee-committee-run / ai-committee-decision-ledger / ai-committee-construct / backtest |
| align | ai-committee-align / plugin-contract-audit / workflow-audit |
| backward | ai-committee-standard / experience |

## 契约边界

- 输入只来自 `.data/matrix` / `.data/cache` / standard 产物。
- LLM 决策只落 `decision_ledger`, 不进入 `quant_core`。
- `strategy.py` 在 `handle_bar()` 内不得调用 LLM, 不得直接读 `.data` parquet。
- standard 入库后的策略必须可复现: 默认只 replay 冻结 ledger。

