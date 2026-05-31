---
name: ai-committee-committee-run
description: "AI 委员会圆桌工具 — 规范 manager + 风格研究员输出, 校验 JSON schema, 失败时生成 deterministic fallback."
argument-hint: --feature-pack <json> [--raw-response <json>]
allowed-tools: [Read, Glob, Grep, Bash, Write, Edit, AskUserQuestion]
phase: 3
depends-on: ["feature_pack 已生成并通过 PIT 校验"]
produces: ["rounds/r{N}/committee_reports/<rebalance_date>.json"]
next: /auto-strategy-ai-committee:decision-ledger
skip-allowed: false
---

# /auto-strategy-ai-committee:committee-run

## 用途

执行并规范化 AI 委员会输出。首版默认研究员:

- `growth`
- `value`
- `large_cap`
- `small_cap`

圆桌当前测试协议默认 2 轮, 最多 2 轮。每个阶段内四位研究员并行执行, 阶段之间串行; manager 最终输出结构化 JSON:

- selected factors
- factor weights
- style tilts
- risk budget
- portfolio constraints
- rejected factors
- confidence

## 脚本入口

### 1. 生成 codex exec / claude `-p` 提示词

research 阶段真实委员会调用不在策略运行时发生。先把每个研究员、每轮圆桌、manager
最终判断渲染成独立 prompt 文件, 再用 `codex exec` 或 `claude -p` 执行并保存 JSON:

```bash
.venv/bin/python3 agent/skills/strategy/ai-committee-committee-run/scripts/render_agent_prompts.py \
  --feature-pack rounds/r3/feature_packs/2024-01-31.json \
  --resource-manifest-json rounds/r3/resource_manifest.json \
  --meeting-question "在中证800月频指增目标下, 本期如何配置成长/价值/大盘/小盘因子风险预算?" \
  --provider codex \
  --rounds 2 \
  --output-dir rounds/r3/prompts/2024-01-31
```

生成目录含:

- `00_initial_<researcher>.md`
- `01_round_1_<researcher>.md` ... `02_round_2_<researcher>.md`
- `99_manager_final.md`
- `RUNBOOK.md`

`RUNBOOK.md` 中的命令形如:

```bash
codex exec "$(cat rounds/r3/prompts/2024-01-31/00_initial_growth.md)" \
  > rounds/r3/prompts/2024-01-31/00_initial_growth.json
```

agent 可在 direct prompt 模式中自由读取 prompt 列出的资源、经验集、标准因子、标准策略和
matrix/cache 元数据, 但 prompt 会强制要求只使用 `asof_date` 前信息, 并且输出 JSON。

正式会议优先使用 direct runner, 它会把已产生的初始意见/圆桌发言注入下一轮 prompt,
并把"实际发送给 codex/claude 的 prompt"与 raw response 成对落盘:

```bash
.venv/bin/python3 agent/skills/strategy/ai-committee-committee-run/scripts/run_direct_p_committee.py \
  --prompt-dir rounds/r3/prompts/2024-01-31 \
  --execution-dir rounds/r3/prompts/2024-01-31/executed \
  --provider codex \
  --rounds 2
```

direct runner 的执行拓扑为: 初始四研究员并行 → 第 1 轮四研究员并行 → 第 2 轮四研究员并行 → manager 串行。禁止把未注入 transcript 的圆桌模板当成正式会议结果。

### 2. 规范化 manager raw JSON

```bash
.venv/bin/python3 agent/skills/strategy/ai-committee-committee-run/scripts/committee_run.py \
  --feature-pack rounds/r1/feature_packs/2024-02-01.json \
  --raw-response /tmp/committee_response.json \
  --provider claude \
  --model sonnet \
  --prompt-hash <prompt_bundle_hash> \
  --output rounds/r1/committee_reports/2024-02-01.json
```

未传 `--raw-response` 时脚本生成 `fallback_no_llm` 报告, 仅用于离线测试和 replay 验证。

### 3. 记录完整决策过程

每个调仓日必须保留完整过程包:

- feature pack
- resource manifest
- prompt bundle
- 每个研究员/每轮发言的 raw JSON
- manager raw JSON
- normalized committee report
- decision ledger
- decision process manifest

```bash
.venv/bin/python3 agent/skills/strategy/ai-committee-committee-run/scripts/record_decision_process.py \
  --feature-pack rounds/r3/feature_packs/2024-01-31.json \
  --prompt-dir rounds/r3/prompts/2024-01-31/executed \
  --resource-manifest rounds/r3/resource_manifest.json \
  --committee-report rounds/r3/committee_reports/2024-01-31.json \
  --ledger rounds/r3/decision_ledger/2024-01-31__<decision_id>.json \
  --output rounds/r3/decision_process/2024-01-31.json
```

`decision_process/*.json` 是串联全部证据的过程索引; prompt 和 raw response 文件本身也必须保留。

若需要把 manager 的 `factor_weights` 转成可 replay 下单的 `target_weights`, 在
`committee_run.py` 后追加 deterministic 组合构建:

```bash
.venv/bin/python3 agent/skills/strategy/ai-committee-committee-run/scripts/build_target_weights.py \
  --feature-pack rounds/r2/feature_packs/2024-01-31.json \
  --committee-report rounds/r2/committee_reports/2024-01-31.raw.json \
  --universe-matrix ricequant_cn_eq_stock_universe_1d_index_000906_xshg_member \
  --universe-metadata-md .data/matrix/ricequant_cn_eq_stock_universe_1d_index_000906_xshg_member.md \
  --close-matrix ricequant_cn_eq_stock_quote_1d_close \
  --close-metadata-md .data/matrix/ricequant_cn_eq_stock_quote_1d_close.md \
  --benchmark-weight-matrix gild_cn_eq_stock_index_weight_1d_index_000906_xshg_weight \
  --benchmark-weight-metadata-md .data/matrix/gild_cn_eq_stock_index_weight_1d_index_000906_xshg_weight.md \
  --output rounds/r2/committee_reports/2024-01-31.json
```

该步骤调用 `quant_core.optimizer.portfolio_optimize(engine="index_enhancement")`;
默认从 feature pack 的 `factor_summaries[].score_path` 自动读取 manager 选中因子,
并使用 Gild 中证800官方权重事件快照; 若官方指数权重 matrix 缺失, 可显式回退市值权重 proxy,
并在 `manager_decision.portfolio_build.benchmark_weight_policy` 明示。

批量处理已有 committee reports:

```bash
.venv/bin/python3 agent/skills/strategy/ai-committee-committee-run/scripts/build_monthly_target_weights.py \
  --round-dir rounds/r3 \
  --benchmark-weight-matrix gild_cn_eq_stock_index_weight_1d_index_000906_xshg_weight \
  --benchmark-weight-metadata-md .data/matrix/gild_cn_eq_stock_index_weight_1d_index_000906_xshg_weight.md \
  --stop-on-failure
```

批量刷新完整决策过程索引:

```bash
.venv/bin/python3 agent/skills/strategy/ai-committee-committee-run/scripts/record_monthly_decision_process.py \
  --round-dir rounds/r3 \
  --stop-on-failure
```

## 禁忌

- 不合格 JSON 不能直接进 ledger。
- fallback 必须显式写入 `manager_decision.status`。
