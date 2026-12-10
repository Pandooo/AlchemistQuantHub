# agent/plugins — AQH 扁平化插件目录

> 自 2026-12-10 起，AQH 为个人自用、云上优先研究平台，取消原 `common/public/private` 三层，所有插件统一扁平位于 `agent/plugins/<name>/`。

## 当前插件（共 8 个）

| 插件 | 入口命令 | 核心职责 |
|---|---|---|
| `auto-aliyun` | `/auto-aliyun` | 云上执行、数据盘点与构建、GPU 队列与人工提交（8 个 `aliyun-*` skill） |
| `auto-data` | `/auto-data` | 双职责：① 数据源字典与查询 ② `matrix`/`pool`/`feature` 标准化规则与质检 |
| `auto-factor` | `/auto-factor` | 因子研究主线（`spec` → `construct` → `backtest` → `align` → `experience`，不含提交） |
| `auto-strategy` | `/auto-strategy` | 策略研究主线（`spec` → `construct` → `backtest` → `align` → `experience`，不含提交） |
| `auto-compute` | `/auto-compute` | 深度学习构建技巧与本地门禁（`dl-train`）、第三方云 GPU（`featurize`） |
| `auto-literature` | `/auto-literature` | 文献检索、筛选与粗读评估 |
| `auto-quant-core` | `/auto-quant-core` | `quant_core` 框架自迭代（`improve` / `align` / `archive`） |
| `auto-scaffold` | `/auto-scaffold` | 全局审计、脚手架与契约校验 |

## 同步与校验

```bash
.venv/bin/python3 bin/sync_agent_context.py
.venv/bin/python3 agent/skills/scaffold/plugin-contract-audit/scripts/audit_contract.py --all --strict
```
