---
name: ai-committee-committee-run
description: "AI 委员会圆桌工具 — 规范 manager + 风格研究员输出, 校验 JSON schema, 失败时生成 deterministic fallback."
argument-hint: --feature-pack <json> [--raw-response <json>]
allowed-tools: [Read, Glob, Grep, Bash, Write, Edit, AskUserQuestion]
phase: 3
depends-on: ["feature_pack 已生成并通过 PIT 校验"]
produces: ["rounds/r{N}/committee_reports/<rebalance_date>.json", "rounds/r{N}/decision_ledger/*.json", "rounds/r{N}/results/nav_partial.csv"]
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

圆桌当前测试协议默认最大 2 轮。流程拆成价值判断和技术判断:

- 价值判断: 四位研究员在各自 agent 生命周期内自主阅读资源、制定研究计划、在临时工作区写脚本分析, 最终产出 `research_dossier` 式 JSON。
- 技术判断: manager 形成候选因子池后, 系统运行 deterministic diagnostics, 再由 manager 基于现实约束做最终取舍。

四位研究员在每个研究阶段内并行执行, 阶段之间串行; manager 在初始研究和每轮讨论后做门控决策: 可要求补充价值研究, 可请求候选池 diagnostics, 也可在失败时终止。manager 每次输出都必须包含顶层 `next_round_decision`, direct runner 只按这个字段决定下一步。达到最大轮次后 manager prompt 会明确禁止继续发起新轮次, 必须请求 diagnostics 或输出 `decision_failed`:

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
最终判断渲染成独立 prompt 文件, 再用 `codex exec` 或 `claude -p` 执行并保存 JSON。初始研究员 prompt 是长生命周期价值研究协议, 不是短发言模板:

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
- `01_manager_after_initial.md`
- `02_round_1_<researcher>.md`
- `03_manager_after_round_1.md`
- `04_round_2_<researcher>.md`
- `98_manager_after_diagnostics.md`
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
  --feature-pack rounds/r3/feature_packs/2024-01-31.json \
  --post-selection-diagnostics-output rounds/r3/post_selection_diagnostics/2024-01-31.json \
  --provider codex \
  --rounds 2
```

direct runner 的执行拓扑为: 初始四研究员并行价值研究 → manager 价值判断治理 → 按 manager 指令进入下一轮价值讨论或候选池技术诊断 → manager 技术判断并最终决策。中间 manager 若输出 `next_round_decision.action="continue_discussion"`, runner 才会进入下一轮; 若输出 `"run_post_selection_diagnostics"`, runner 会对候选因子池生成确定性 diagnostics, 注入 `98_manager_after_diagnostics.md`, 并要求 manager 给出 `final_decision` 或 `decision_failed`; 若输出 `"decision_failed"`, runner 会终止并记录失败。缺失 `next_round_decision`、跳过必需 diagnostics 或字段冲突会直接失败并写入 `execution_manifest.json`。禁止把未注入 transcript 的圆桌模板当成正式会议结果。

runner 会为每个 agent prompt 创建 `executed/agent_workspaces/<prompt_stem>/` 并注入
`agent_workspace_path`; agent 可在该目录写临时脚本和中间结果做数据比较, 但不得写
feature pack、resource manifest、ledger 或 committee report。

月度 direct runner 默认在每个 `committee_report` 成功落盘后刷新确定性后处理:

1. `build_monthly_target_weights.py` 为已完成 report 补 `manager_decision.target_weights`
2. `append_monthly_ledgers.py` 以 append-only 规则写 `decision_ledger`
3. `record_monthly_decision_process.py` 串联 feature pack / prompt / report / ledger 证据链
4. `replay_ledger_nav.py` 输出 `results/nav_partial.csv` 与 `nav_partial_metrics.json`

该刷新不重新调用 LLM, 默认非 fatal; 如需恢复旧行为传 `--no-refresh-partial-nav`, 如需刷新失败即中止传 `--strict-partial-nav-refresh --stop-on-failure`。完整轮次完成后仍可单独输出正式 `nav_2024_2025.csv`。

如果月度 runner 是旧版本启动, 或需要给正在运行的轮次补一个独立监控器, 可启动 deterministic watcher:

```bash
.venv/bin/python3 agent/skills/strategy/ai-committee-committee-run/scripts/refresh_partial_nav.py \
  --round-dir rounds/r4 \
  --watch \
  --interval-seconds 30
```

watcher 只监听已完成的 `committee_reports/*.json`, 最新 report 日期超过 `nav_partial_metrics.json#end_date` 时才刷新 ledger / decision process / partial NAV。

### 1.5 候选因子后诊断

初始 feature pack 不放全因子相关性。manager 形成候选因子池后, 先运行确定性诊断:

```bash
.venv/bin/python3 agent/skills/strategy/ai-committee-committee-run/scripts/build_post_selection_diagnostics.py \
  --feature-pack rounds/r4/feature_packs/2024-01-31.json \
  --manager-response rounds/r4/prompts/2024-01-31/executed/01_manager_after_initial.json \
  --output rounds/r4/post_selection_diagnostics/2024-01-31.json
```

diagnostics 只针对候选因子计算相关性、覆盖重叠、缺失因子等标准检查, 再交回
manager 做最终因子取舍和权重配置。正式 direct runner 会在 manager 输出
`next_round_decision.action="run_post_selection_diagnostics"` 时自动执行此步骤; 若
`strategy_boundary.decision_recording.require_post_selection_diagnostics=true`, manager
直接输出 `final_decision` 会被 gate 拒绝。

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
  --portfolio-mode active_long_only \
  --max-holdings 100 \
  --output rounds/r2/committee_reports/2024-01-31.json
```

active 多头模式不使用 benchmark weights; 默认从 feature pack 的
`factor_summaries[].score_path` 自动读取 manager 选中因子,
每个因子先按当期 universe 截面过滤并 winsorize + z-score 标准化, 再按 manager 的
`factor_weights` 合成为 alpha。active 多头组合按合成 alpha 排名取最多 100 只, 再用
`quant_core.optimizer` 的 CVXPY 通用优化器求解 long-only / fully-invested / 单票上限约束下的
alpha + L2 目标; 求解失败才回落到旧的 alpha 加权方案。组合构建会在
`manager_decision.portfolio_build.weighting_policy` / `max_holdings` / `max_weight` 明示。
指增研究可改回 `--portfolio-mode index_enhancement` 并显式提供 benchmark weight matrix。

批量处理已有 committee reports:

```bash
.venv/bin/python3 agent/skills/strategy/ai-committee-committee-run/scripts/build_monthly_target_weights.py \
  --round-dir rounds/r3 \
  --portfolio-mode active_long_only \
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
