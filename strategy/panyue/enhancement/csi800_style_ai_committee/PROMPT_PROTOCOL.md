# PROMPT_PROTOCOL — direct prompt AI committee

## 调用口径

真实 AI 决策只发生在 `committee-run` research 阶段。策略 `handle_bar()`、replay、align、standard 入库都不得调用 LLM。

支持两种直接回复模式:

```bash
codex exec "$(cat <prompt.md>)"
claude -p "$(cat <prompt.md>)"
```

prompt 由以下脚本生成:

```bash
.venv/bin/python3 agent/skills/strategy/ai-committee-committee-run/scripts/render_agent_prompts.py \
  --feature-pack rounds/r4/feature_packs/<rebalance_date>.json \
  --resource-manifest-json rounds/r4/resource_manifests/<rebalance_date>.json \
  --meeting-question "在中证800股票池量化多头目标下, 本期如何配置成长/价值/大盘/小盘因子风险预算?" \
  --provider codex \
  --rounds 2 \
  --output-dir rounds/r4/prompts/<rebalance_date>
```

## 资源清单原则

`resource_manifest.json` 只列允许 agent 读取的资源:

- 当前 `feature_pack`
- `SPEC.md`
- `DATA_RESOURCE_AUDIT.md`
- 允许的 matrix `.md` 元数据
- 允许的 factor cache summary / analysis 产物
- 允许的经验池条目或标准策略/因子索引

matrix 数据仍由 feature-pack builder 读取并摘要化。direct prompt agent 可以读取资源和上下文, 也可以在 `agent_workspace_path` 临时目录写脚本做数据比较, 但 prompt 会要求:

- 不读取 `rebalance_date` 及之后的收益、持仓、净值或回测结果。
- 缺字段时写 `data_gaps`, 不临时替代。
- 只输出 JSON。

## 研究协议

委员会研究分为两段:

- 价值判断: 研究员在一个 `codex exec` / `claude -p` 生命周期内自主完成资源阅读、研究计划、临时脚本分析、证据归纳和候选因子选择, 输出 `research_stage="value_judgment"` 的研究 dossier。
- 技术判断: manager 汇总价值判断后形成候选因子池, 系统再运行 deterministic diagnostics, 检查相关性、覆盖率和缺失候选; manager 基于 diagnostics 做最终取舍。

研究员不得把价值判断压缩成一句观点。初始输出必须包含:

- `research_plan`: 自己设计的研究问题、方法和决策用途。
- `resource_audit`: 实际读取路径、workspace 产物和数据缺口。
- `evidence_map`: 每条判断对应的事实证据、证据强度和反证。
- `style_state_assessment`: 对本风格本期是否应加/平/减的判断。
- `candidate_factors`: 3-5 个候选因子及选择机制。
- `rejected_factors`: 明确排除的因子及原因。

## 会议产物

每个调仓日 prompt 目录包含:

| 文件 | 用途 |
|---|---|
| `00_initial_growth.md` | 成长研究员价值判断 dossier |
| `00_initial_value.md` | 价值研究员价值判断 dossier |
| `00_initial_large_cap.md` | 大盘研究员价值判断 dossier |
| `00_initial_small_cap.md` | 小盘研究员价值判断 dossier |
| `01_manager_after_initial.md` | manager 判断是否补价值研究或进入 diagnostics |
| `02_round_1_*.md` / `04_round_2_*.md` | manager 发起后的价值判断复核 |
| `03_manager_after_round_1.md` | manager 价值判断门控 |
| `98_manager_after_diagnostics.md` | 候选池 diagnostics 后的最终 manager 决策 |
| `99_manager_final.md` | manager 汇总决策 |
| `RUNBOOK.md` | `codex exec` / `claude -p` 执行命令 |

正式会议必须通过 direct runner 执行, 以便把前序发言注入下一轮 prompt, 并保存实际发送 prompt:

```bash
.venv/bin/python3 agent/skills/strategy/ai-committee-committee-run/scripts/run_direct_p_committee.py \
  --prompt-dir rounds/r4/prompts/<rebalance_date> \
  --execution-dir rounds/r4/prompts/<rebalance_date>/executed \
  --feature-pack rounds/r4/feature_packs/<rebalance_date>.json \
  --post-selection-diagnostics-output rounds/r4/post_selection_diagnostics/<rebalance_date>.json \
  --provider codex \
  --rounds 2
```

`executed/*.md` 是实际发送给 agent 的 prompt, `executed/*.json` 是 raw response。

manager 形成候选因子池后, 必须通过 `next_round_decision.action="run_post_selection_diagnostics"` 请求候选池 diagnostics。direct runner 会自动运行:

```bash
.venv/bin/python3 agent/skills/strategy/ai-committee-committee-run/scripts/build_post_selection_diagnostics.py \
  --feature-pack rounds/r4/feature_packs/<rebalance_date>.json \
  --manager-response rounds/r4/prompts/<rebalance_date>/executed/<manager_response>.json \
  --output rounds/r4/post_selection_diagnostics/<rebalance_date>.json
```

diagnostics 会被注入 `98_manager_after_diagnostics.md`; manager 在该阶段只能输出
`final_decision` 或 `decision_failed`, 且 `manager_decision.post_selection_diagnostics_review.diagnostics_hash`
必须引用本次 diagnostics。

manager 输出最终 JSON 后, 统一进入:

```bash
.venv/bin/python3 agent/skills/strategy/ai-committee-committee-run/scripts/committee_run.py \
  --feature-pack rounds/r4/feature_packs/<rebalance_date>.json \
  --raw-response <execution_manifest.final_response_path> \
  --provider codex \
  --model direct-p \
  --prompt-hash <execution_manifest.prompt_bundle_hash> \
  --output rounds/r4/committee_reports/<rebalance_date>.json
```

## ledger 规则

- `prompt_hash` 由 prompt bundle 内容计算。
- `response_hash` 由 manager raw JSON 计算。
- raw JSON 校验失败时, 不进入 ledger; 按 SPEC 的 retry/fallback 规则处理。
- replay 和 standard 只读 frozen ledger, 不重新调用 `codex exec` 或 `claude -p`。

## 完整决策过程记录

每个调仓日必须额外生成 `rounds/r4/decision_process/<rebalance_date>.json`, 串联:

- feature pack 路径和 hash
- resource manifest 路径和 hash
- 所有 prompt 文件路径和 hash
- 所有 raw response 文件路径、hash、JSON 解析状态
- 按会议顺序排列的 transcript
- post-selection diagnostics 路径和 hash
- normalized committee report 路径和 hash
- decision ledger 路径和 hash

入口:

```bash
.venv/bin/python3 agent/skills/strategy/ai-committee-committee-run/scripts/record_decision_process.py \
  --feature-pack rounds/r4/feature_packs/<rebalance_date>.json \
  --prompt-dir rounds/r4/prompts/<rebalance_date>/executed \
  --resource-manifest rounds/r4/resource_manifests/<rebalance_date>.json \
  --post-selection-diagnostics rounds/r4/post_selection_diagnostics/<rebalance_date>.json \
  --committee-report rounds/r4/committee_reports/<rebalance_date>.json \
  --ledger rounds/r4/decision_ledger/<ledger_file>.json \
  --output rounds/r4/decision_process/<rebalance_date>.json
```

没有 `decision_process` 的调仓日不允许进入正式 replay。
