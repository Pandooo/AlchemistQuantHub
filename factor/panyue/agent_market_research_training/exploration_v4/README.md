# Agent 市场研究 Skill Bundle Network v4.0.0

本目录实现 [[../SPEC|SPEC v4.0.0]]。v3.1 实现在 `../exploration/` 中只读保留；v4 不加载
旧 cursor、run、checkpoint 或 ledger，只对内容 hash 与语义合同通过的单文档资产做迁移。

TopicRegistry、embedding 描述性审计、held-out 分类与 freeze 均已完成。研究员在
2026-08-06 冻结了四项决策，预检随之推进到 `V4_PREFLIGHT_READY_FOR_FIXTURE_CANARY`：

1. **首窗延后**：首个 train-update 目标月由 `2016-01` 改为 `2017-01`（历史窗 6 个月、
   目标窗 1 个月均未缩短），首窗历史从 `2016-07-01` 起被有效语料完整覆盖，
   train-update 窗口数 66 → 54；
2. **Topic 静态投影冻结**：`data.matrix_contract.projection_policy = birth_snapshot_primary`，
   每篇报告取首次进入 Registry 的 primary Topic，`ann=biz=publish` 不变，跨快照重分类
   只留在 Registry 审计；三个 v4 Matrix 已按此口径构建；
3. **训练策略入 config**：`training.max_epochs=10`、`patience=3`、
   `max_epoch_action=AWAITING_MAX_EPOCH_ALIGNMENT`、
   `provider_safety_budget.max_physical_turns=100000`（安全闸门，非目标预算）；
4. **节点执行器切换**：forward / loss / backward 六个 role 由 `codex/gpt-5.6-sol/xhigh`
   切到 `qodercli / DeepSeek-V4-Flash`。

入口统一读取 `../config_v4.yaml`，所有业务类和方法以同一不可变 config 为第一参数。
金融文本只通过 `MatrixAdapter` 消费 `.data/matrix`，不读取 raw。

## config 血缘（改 config 不作废已冻结 Topic 结果）

`lineage.py` 按 **scope** 而不是整份 config 判定产物是否仍然有效。`topic` scope 覆盖
`data.topic_registry` / `data.annual_aggregation` / `data.source_matrices` /
`models.topic_aggregation` / `models.embedding` / `safety` 等真正决定 Topic 结果的路径；
只要这些路径逐字不变，窗口、训练策略、节点模型、投影口径等改动都只产生新的
`config_hash`，Topic Registry、embedding 审计与 held-out 分类按 scope 指纹继承，不重跑。

```bash
# 在产出该 scope 的 config 下冻结指纹与产物清单（改 config 之前执行）
run_v4.py --stage lineage-freeze
# 改完 config 后把新 config 绑定到同指纹祖先产物
run_v4.py --stage lineage-rebind
```

祖先产物一旦被改动，`resolve` 会 fail closed 而不是静默继承。预检结果里的
`config_lineage` 字段记录该 scope 是自产还是继承、来源 config 是哪一个。

## 节点执行器可插拔

`executors.py` 是 CLI agent 适配层，注册表当前含 `qodercli` / `claude` / `codex`。
换执行器只改 config 的 `models.node_runtime.executor` 与各 role 的 `executor/model`，
`node_runtime.py` 不含任何某个 CLI 的专有分支。

工具面同样由 config 逐 role 声明，不写死在代码里：

- `tools: []` —— 硬禁用，权限模式自动降为 `dont_ask`（任何需要授权的工具调用被自动拒绝），
  该 role 的全部授权输入直接内联进 activation；
- `tools: [default]` —— 放开该 CLI 的全部内置工具；
- `tools: [Bash, Read, ...]` —— 显式白名单。

声明了非空工具面的 role 需要放开权限模式，因此**强制要求外层沙箱生效**；
`sandbox_mode=outer_seatbelt_when_available` 在 macOS 上渲染
`prompts/v4_node_sandbox.v1.sbpl`（项目目录与 raw 不可读、input 只读、scratch 可写、
子进程无网络），在没有 `sandbox-exec` 的平台上有工具的 role 会 fail closed 拒绝启动，
而不是裸跑。当前只有 Student Workflow 需要工具（TensorTool 是它取 PIT 文本的唯一通道）。

## 训练跟踪可视化

`monitor.py` 只读扫描已落盘产物，生成自包含单页 HTML：左侧按 窗口 → 阶段 → 节点 浏览，
右侧并排展示该次 activation 的 **INPUT**（节点被授权看到的全部内容）与 **OUTPUT**
（通过 schema 校验的结构化产出，以及原始模型文本），顶部是门控、epoch/loss 走势与
逐角色调用成本。

```bash
.venv/bin/python3 -m factor.panyue.agent_market_research_training.exploration_v4.monitor \
  --config factor/panyue/agent_market_research_training/config_v4.yaml \
  --out logs/agent_market_research_training/v4_training_monitor.html
```

```bash
.venv/bin/python3 \
  factor/panyue/agent_market_research_training/exploration_v4/run_v4.py \
  --config factor/panyue/agent_market_research_training/config_v4.yaml \
  --stage topic-audit

.venv/bin/python3 \
  factor/panyue/agent_market_research_training/exploration_v4/run_v4.py \
  --config factor/panyue/agent_market_research_training/config_v4.yaml \
  --stage topic-registry

.venv/bin/python3 \
  factor/panyue/agent_market_research_training/exploration_v4/run_v4.py \
  --config factor/panyue/agent_market_research_training/config_v4.yaml \
  --stage topic-embedding-prepare

# 5000 Pro 完成 embedding 后执行冻结（不会用 embedding 改写 Qoder 标签）
.venv/bin/python3 \
  factor/panyue/agent_market_research_training/exploration_v4/run_v4.py \
  --config factor/panyue/agent_market_research_training/config_v4.yaml \
  --stage topic-embedding-freeze

.venv/bin/python3 \
  factor/panyue/agent_market_research_training/exploration_v4/run_v4.py \
  --config factor/panyue/agent_market_research_training/config_v4.yaml \
  --stage data-coverage

.venv/bin/python3 \
  factor/panyue/agent_market_research_training/exploration_v4/run_v4.py \
  --config factor/panyue/agent_market_research_training/config_v4.yaml \
  --stage matrix-audit

.venv/bin/python3 \
  factor/panyue/agent_market_research_training/exploration_v4/run_v4.py \
  --config factor/panyue/agent_market_research_training/config_v4.yaml \
  --stage preflight-through-alignment

.venv/bin/python3 \
  factor/panyue/agent_market_research_training/exploration_v4/run_v4.py \
  --config factor/panyue/agent_market_research_training/config_v4.yaml \
  --stage architecture-audit

.venv/bin/python3 \
  factor/panyue/agent_market_research_training/exploration_v4/run_v4.py \
  --config factor/panyue/agent_market_research_training/config_v4.yaml \
  --stage runtime-audit

# 首次产生 1 个真实 qodercli / DeepSeek-V4-Flash 物理 turn；相同 identity 后续命中 ledger。
# 每次尝试写 latest_attempt.json；失败不会覆盖最后一次成功 latest.json，CP5 仍会校验当前协议。
.venv/bin/python3 \
  factor/panyue/agent_market_research_training/exploration_v4/run_v4.py \
  --config factor/panyue/agent_market_research_training/config_v4.yaml \
  --stage runtime-canary

.venv/bin/python3 \
  factor/panyue/agent_market_research_training/exploration_v4/run_v4.py \
  --config factor/panyue/agent_market_research_training/config_v4.yaml \
  --stage fixture

# 三个 v4 Matrix 和训练策略就绪后，运行完整真实单窗 canary
.venv/bin/python3 \
  factor/panyue/agent_market_research_training/exploration_v4/run_v4.py \
  --config factor/panyue/agent_market_research_training/config_v4.yaml \
  --stage real-canary

# ALIGN、fixture、runtime canary、real canary 齐备后冻结 CP5 证据清单
.venv/bin/python3 \
  factor/panyue/agent_market_research_training/exploration_v4/run_v4.py \
  --config factor/panyue/agent_market_research_training/config_v4.yaml \
  --stage cp5-evidence

# 仅在 CP5 人工批准文件与上述证据逐字匹配后投递；命令只等 launch 确认
.venv/bin/python3 \
  factor/panyue/agent_market_research_training/exploration_v4/run_v4.py \
  --config factor/panyue/agent_market_research_training/config_v4.yaml \
  --stage train-through-2022 \
  --cloud-gpu --detach \
  --remote-project-root /lakebase/panyue/aqh
```

`topic-audit` 只生成年度 PIT 扩展窗请求计划与噪音统计，不调用模型；`topic-registry` 使用
`qodercli -m DeepSeek-V4-Flash`，按年顺序把本年新增文档加入此前累计集合，并对当前快照
全部可见文档重新聚类，通过 request hash 断点复用。Registry 映射键为
`(snapshot_year, document_id)`；每个累计快照最终 Topic 类至少 3 篇，残余进入 `UNKNOWN`。
`UNKNOWN` 不进入模型矩阵、loss 或 backward。快照超过 8 个 map 批次后采用冻结八轴的
分层归并：每 4 个稳定批次组成一个 shard，shard 内逐文档复核；全局阶段只归并八轴原型，
文档成员由确定性 runner 按同一 `topic_code` 无损并集。旧单体 reducer 失败 ledger 保留审计，
不会覆盖已成功的 map 或年度结果。
正式聚合前可先以 `--stage topic-canary` 对 2016 年最早 8 篇真实文档验证模型与 schema。

主体 Harness 已在独立 v4 模块中实现：

- `bundles.py`：由 config hash、冻结蓝图和节点身份确定性初始化 8 Workflow、4 Beta、
  4 Alpha Bundle；Workflow/Beta 经过自原型语义独立门，Alpha 初始化除 id/binding 外同构；
- `tensor.py`：从三个同构 v4 matrix 编译 `X[2,I,8]` 与隔离 `Y[2,1,8]`，并提供带
  coverage ledger 的 PIT TensorTool/UNKNOWN 只读接口；
- `workflow.py`：执行 `8/8 → 4/4 → 4/4` barrier，Alpha 每个逻辑 session 按八 Topic
  稳定分片；Target Pass 使用 window-start 同一 Bundle 且不向 Student 暴露 `Y/M_Y`；
- `loss.py`：四个 Alpha Judge 先以 4 路并行 barrier 运行，再以 2 路并行 barrier 执行
  Reaction Judge 与 Beta Correlation Judge；deterministic runner 固定顺序合并并计算等权
  `L_MSE + L_R + L_corr`，落逐 Topic、逐 Alpha/Beta 头、Beta 两两 overlap 矩阵；
  UNKNOWN hash 在 Atom 前 fail closed；
- `backward.py` / `checkpoint.py`：实现 `zero_grad → backward → step`、16 个独立
  optimizer、16/16 原子 Bundle Gate、完整 checkpoint、window/epoch 原子 resume、
  active resume 优先年度热启动，以及 historical-test 严格改善后更新 accepted pointer；
- `training.py`：提供正式 `MatrixWindowProvider`、单窗执行器与 epoch 控制面；每个 epoch
  先顺序更新 train-update，再以同一候选 Bundle 只读跑 historical-test，step 拒绝时保留
  resume 并停在失败窗口，不把部分更新冒充候选 checkpoint；
- `lifecycle.py`：提供多 epoch 年度控制器、strict-lower accepted/rollback、patience 与安全上限、
  年度热启动、原子年度 resume，以及 accepted Bundle 冻结后的 2022 逐月未见推理和统计；
- `preflight.py`：按 CP0→覆盖→Registry/Matrix→训练策略→fixture/canary→CP5 顺序生成
  fail-closed 预检身份；CP5 artifact 必须绑定 config、SPEC、Registry freeze、三个 Matrix、
  fixture、runtime canary、real canary 与 ALIGN hash，并逐项复核当前 harness、model、ledger
  protocol 和 real-canary checkpoint identity，陈旧成功文件不能越过 CP5；
- `formal.py`：隔离运行真实单窗 canary，并在 CP5 后编排年度多 epoch、2021 accepted
  checkpoint 和 2022 十二个月只读推理；未形成 accepted 时不启动 unseen，完成后硬停在
  `AWAITING_POST_2022_ALIGNMENT`；
- `runtime.py`：用完整 request/bundle/model/config identity 持久化成功 activation ledger，
  进程退出后新 runtime 仍只重试失败节点，不重复已成功的物理调用；ledger 同时按逻辑
  session 去重，并汇总物理 turn、tool call、Topic shard、重试次数及输入/输出 token；每个
  Forward 节点另有实际 TensorTool 访问的 Topic、文档和 cell coverage；
- `qoder_runtime.py`：把正式节点接到冻结的
  `qodercli / DeepSeek-V4-Flash`（§0 决策 4/7），使用 JSON envelope + Schema 内嵌提示
  + 事后 jsonschema 校验、独立 Skill Bundle workspace、外层 macOS Seatbelt 和进程级
  auth/network 过滤；`runtime-audit` 不调用模型，只验证 input 可读、scratch 可写以及
  项目、raw、input 写入和子进程 auth 均被拒绝；`codex_runtime.py` / `codex_schema.py`
  降级为审计保留，不再承载正式节点；
- `fixture.py`：不评价金融智能，只验证 16→Target→6 Evaluator→16 Backward 全链、
  目标隔离、零更新门和相同 identity 不重复物理调用。

`fixture` 的 deterministic runtime 只用于 CP3。正式 `qodercli / DeepSeek-V4-Flash`
runtime 与外层 Seatbelt 曾通过独立 runtime canary；任何 runtime/harness 代码变化都会使旧结果
自动失效并要求重跑。完整 CP4 仍须等待真实 v4 Matrix，在 64 Workflow、32 Beta、32 Alpha、
Target、Evaluator 与工具 coverage 全链上通过 canary。
正式长跑必须再取得 CP5 人工批准；`train-through-2022 --cloud-gpu --detach` 使用
`auto-compute:aliyuncs` 的 `launch --job` 合同投递到 5000 Pro，返回 job identity 后立即退出，
checkpoint、resume、ledger 和统计都落共享 `/lakebase` 项目数据目录。禁止在本地前台等待，
也禁止把 checkpoint 写入 Pod 临时盘。远端 `--worker` 是 detached job 的内部入口，不是人工
绕过云投递的替代命令。
