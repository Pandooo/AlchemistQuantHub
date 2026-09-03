# Agent 市场研究 Prompt Network v3.1.0

本目录是 [[../SPEC|SPEC v3.1.0]] 的唯一 active exploration。v3.0.0 与 v2.1.2 都是只读
基线：v3.1 只复用机械等价的数据、teacher 和 embedding 资产，并将 v2 通用规则作为
候选交给 13 路 Luna RuleFusion；禁止恢复旧 cursor、Prompt state、call cache、输出或
loss。更早实现保存在 `../exploration_v0_58_0/`，v3.1 禁止运行时 import。

## 当前状态

```text
status=AWAITING_V3_FORMAL_TRAINING_APPROVAL
formal_training_started=false
approval_artifact_written=false
```

28 项确定性 fixture 与 39 次真实 Luna/Sol canary 已通过，详见
[[../ALIGN_REPORT_v3.1.0|ALIGN REPORT v3.1.0]]。当前配置哈希为
`ffde252c72a3f63553b6aa25fe0192cfd11f6729bdbba2e95a18d215d882ac0d`；ALIGN 哈希为
`5f8910a92e9bbcb5287e8228e6fc3b454a870c24f1abfa474e4e0b1d1f70e608`。39 个逻辑调用
最终 39/39 成功，其中 3 个 RuleFusion 调用发生合同纠错、额外 4 次物理尝试、最大
attempt=3≤12；无 terminal、PIT、sandbox、工具或供应商失败。v3.1 尚未写 approval，
也没有启动任何历史训练窗口。

规则初始化从 v2 的 91 条 active rules 与 96 条历史 patch 中筛出 49 个合格候选，经过
13 路 Luna 初始化融合和 4 轮局部 PostFusion 修复后原子形成 v3.1 初始规则集；旧 v3.0
运行树、resume、approval 与 ledger 均按 SHA256 只读冻结。

## 冻结计算图

```text
Forward:  8 Workflow ──→ deterministic anonymous fusion ──→ 4 Alpha ──→ 1 Beta
Backward: 1 Beta ──→ 4 Alpha ──→ 8 Workflow
```

- Workflow/Alpha/Beta 使用 Codex `gpt-5.6-luna`、reasoning effort `high`；
  Backward 使用 `gpt-5.6-sol`、reasoning effort `high`。
- Forward 每窗 13 次调用；训练和 validation 再执行 13 次 Backward 与 13 次
  RuleFusion，共 39 次；inference 每月只做 13 次 Forward。
- `L_alpha + L_r + L_div` 三项等权，权重均为 1；runner 负责确定性计算，LLM
  不直接计算 loss。
- Backward 只提出 13 个节点的 PromptPatch；13 路 Luna RuleFusion 将新旧规则语义融合
  为每节点最多四条完整规则，训练窗在 13/13 与 PostFusion 门全部通过后原子 step，
  validation 只诊断不更新。
- Workflow/Alpha/Beta/Backward/RuleFusion 均在各自受控 PIT Research Sandbox 内自由使用
  执行环境中任何已可用工具；内置工具只是便捷入口，不构成白名单。命令数只统计，不设
  固定总量上限；仅对整体超时、无进展死循环、层级输入越界、未来信息、未记账副作用和
  PIT 不可证明的网络响应 fail closed。

## 数据与时间边界

- 训练资料仅使用 title/body/reference 三个完全同构 matrix，统一
  `index=(ann_date,biz_date,document_id)`、`column=topic_code`，cell 为一篇报告内容。
- 数据消费只经 `MatrixAdapter(..., keep_ann=True)`；raw 不可直接消费。
- 2016–2020 为历史训练窗，2021 为只读 validation，2022 为封版后逐月 inference；
  2016-06 因不足 6 个月历史被显式 SKIPPED，其余 23 个窗口 READY。
- embedding 固定 `Qwen3-Embedding-0.6B` 同 revision、1024 维、显式 float32 L2；
  RTX5000Pro 资产已通过 request/result/shard hash、跨设备 canary 与向量数值门，当前
  静态索引覆盖 200778 个 content hash。未来月份预计算结果只供 Forward 完成后的
  evaluator 按内容 hash 命中，不扩张节点 PIT 可见性。
- 新闻不构成 Topic matrix，不做冷启动注入；未来仅可作为无状态、按需检索工具。

## 正式执行与恢复合同

- `v3_approval.py` 写入一次性、不可覆盖的人审事件，并同时绑定 SPEC/config/fixture/
  sandbox/canary/ALIGN 六组哈希、alignment manifest 和当前正式运行源码合同；批准后代码
  变化会 fail closed，要求重新对齐和批准。
- `v3_checkpoint.py` 将训练与 2022 inference 分开恢复。训练按 9 个 barrier 保存，
  inference 按 5 个 Forward/loss barrier 保存；相同逻辑调用由 Codex attempt ledger
  恢复，成功节点不会重复计费。
- `v3_inference.py` 只读取 accepted annual Prompt，逐月执行 13 次 Forward；每月保存
  完整 trace、业务评分和 teacher atom catalog，并验证 Prompt hash 全年不变。
- `v3_statistics.py` 勾稽 12 个月和 156 份 runtime ledger，输出 SPEC §16.3 的 loss、
  四视角距离、4×4 原始/残差相关、Alpha/Beta 动态覆盖、residual、信用分配、新闻
  MCP、错误、业务分与 validation 泛化差，然后停在 post-2022 alignment。

## 唯一入口

```bash
# 数据与 embedding readiness
.venv/bin/python3 \
  factor/panyue/agent_market_research_training/exploration/run_v3.py \
  --config factor/panyue/agent_market_research_training/config_v3.yaml \
  --stage readiness

# 规则迁移 → fixture → real canary → align → 成功硬停止
.venv/bin/python3 \
  factor/panyue/agent_market_research_training/exploration/run_v3.py \
  --config factor/panyue/agent_market_research_training/config_v3.yaml \
  --stage preflight-through-alignment

# approval 缺失时安全返回等待；批准后从 resume 自动训练至 2022 统计停止点
.venv/bin/python3 \
  factor/panyue/agent_market_research_training/exploration/run_v3.py \
  --config factor/panyue/agent_market_research_training/config_v3.yaml \
  --stage train-through-2022

# 本地资源护栏触发后，生成全部静态 HiddenTeacher 的 RTX5000Pro 请求
.venv/bin/python3 -m \
  factor.panyue.agent_market_research_training.exploration.v3_embedding_remote \
  prepare-static-teacher \
  --config factor/panyue/agent_market_research_training/config_v3.yaml
```

`train-through-2022` 在一次性 approval artifact 缺失时只返回
`AWAITING_V3_FORMAL_TRAINING_APPROVAL`，不得隐式开训。研究员明确批准后，主任务
必须先把 approval artifact 绑定到 SPEC/config/fixture/sandbox/canary/align 六组哈希，
再从 v3 首折开始；完成 2022 十二个月统计后硬停止在
`AWAITING_POST_2022_ALIGNMENT`。
