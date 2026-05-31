---
name: ai-committee-feature-pack
description: "AI 委员会制策略输入包工具 — 对每个调仓日构建 PIT 安全 feature_pack."
argument-hint: [research_dir] --asof-date YYYY-MM-DD --rebalance-date YYYY-MM-DD
allowed-tools: [Read, Glob, Grep, Bash, Write, Edit, AskUserQuestion]
phase: 2
depends-on: ["SPEC.md 已声明数据合约"]
produces: ["rounds/r{N}/feature_packs/<rebalance_date>.json"]
next: /auto-strategy-ai-committee:committee-run
skip-allowed: false
---

# /auto-strategy-ai-committee:feature-pack

## 用途

在调仓日 `rebalance_date` 前, 以 `asof_date` 为信息截止点构建 AI 委员会输入包。输入包只允许来自:

- StateIndex 的 `factor_standard`
- `.data/cache/factor/*/score.parquet`
- `.data/matrix/*.parquet` 且必须先读同名 `.md`
- 已入库 `strategy.standard`

## 脚本入口

### 指定少量因子

```bash
.venv/bin/python3 agent/skills/strategy/ai-committee-feature-pack/scripts/feature_pack.py \
  --asof-date 2024-01-31 \
  --rebalance-date 2024-02-01 \
  --universe-matrix ricequant_cn_eq_stock_universe_1d_index_000906_xshg_member \
  --universe-metadata-md .data/matrix/ricequant_cn_eq_stock_universe_1d_index_000906_xshg_member.md \
  --factor-score MOM_12M=.data/cache/factor/momentum/momentum_12m/score.parquet \
  --output strategy/research/<user>/<cat>/<name>/rounds/r1/feature_packs/2024-02-01.json
```

### 全量标准因子池

用于正式 r3 会议输入。脚本从 StateIndex 发现全部 `factor_standard`, 从
`.data/cache/factor/*/score.parquet` 与 `analysis/000906_xshg/raw/rebalance_20d`
生成 PIT 安全摘要, 并从 matrix 派生估值/FED/换手/收益/行业/CNE5 风格状态:

```bash
.venv/bin/python3 agent/skills/strategy/ai-committee-feature-pack/scripts/feature_pack.py \
  --asof-date 2024-01-30 \
  --rebalance-date 2024-01-31 \
  --full-standard-factor-pool \
  --strategy-boundary-json rounds/r3/config/strategy_boundary.json \
  --output rounds/r3/feature_packs/2024-01-31.json \
  --resource-manifest-output rounds/r3/resource_manifests/2024-01-31.json
```

正式运行不要传 `--max-factors`; 该参数只允许 smoke/debug。

## 规则

- feature pack 中任一输入的 `max_observed_date` 不得晚于 `asof_date`。
- matrix 输入必须记录 `metadata_md`, 证明消费前已读 `.data/matrix/<name>.md`。
- 若指定 `--universe-matrix`, 脚本必须先读取 `--universe-metadata-md`, 再通过 `MatrixAdapter.state_at(name, asof_date)` 获取 PIT 安全成分并过滤因子截面。
- 输出必须包含 `feature_pack_hash`, 供 decision ledger 固化。
- 全量模式下, 任一 factor analysis 时间序列缺口必须写入该因子的 `analysis.*.status`, 不能用全样本 `summary.json` 补 PIT 指标。
- `resource_manifest` 必须与 feature pack 同期保存, 供 prompt、decision process 和 audit 串联。

## 关联代码

- `agent/skills/strategy/ai-committee-feature-pack/scripts/feature_pack.py`
- `agent/skills/strategy/ai-committee-feature-pack/scripts/_feature_pack_impl.py`
- `agent/skills/strategy/ai-committee-feature-pack/scripts/_feature_pack_schema.py`
