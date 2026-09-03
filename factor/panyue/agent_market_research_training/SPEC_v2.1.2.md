# SPEC — agent_market_research_training

> 版本：v2.1.2  
> 状态：SPEC_FROZEN_IMPLEMENTATION_IN_PROGRESS  
> 研究性质：research_only，不创建 factor.py，不进入 standard  
> 上一版：[[SPEC_v1.6.1|v1.6.1 完整归档]]  
> 更早版本：[[SPEC_v0.58.0|v0.58.0 完整归档]]

## 0 执行摘要

本研究把“研究 Agent 的专业能力”建模为一个可训练的 Prompt+Agent workflow，
而不是训练 LLM 权重。v2.1.2 的固定计算图为：

    三个同构 PIT 文本矩阵
            ↓
    8 个语义 Agent（单层并行）
            ↓ 8/8 barrier，全连接
    4 个生成 Agent（并行、初始 Prompt 完全相同）
            ↓
    每头显式 beta_text + alpha_text
            ↓
    本地优先的冻结 embedding
            ↓
    RichLossBundle = 语义 MSE + 残差明细 + 完整相关矩阵
            ↓
    12 个逐节点 Backward Agent（并行）
            ↓
    12 份节点专属 PromptPatch

三项宏观 loss 等权，权重均为 1。宏观标量只用于 checkpoint 评价和 early
stopping；Backward Agent 严禁读取宏观标量，只读取未深度降维的 RichLossBundle
和本节点证据。

v2.1.2 使用 Codex 原生 JSON Schema，而不是把冗长 JSON 模板重复塞入每次请求，
也不切换到 YAML。语义层与生成层统一使用 `gpt-5.6-luna/high`，逐节点 Backward
统一使用 `gpt-5.6-sol/high`。报告级 semantic MSE 从“1024 维逐分量均值”校准为
等价的单位向量平方 L2 距离，保留原始逐分量 MSE 作为审计量；三项 loss 权重仍均为 1。

首 Fold 使用 2016—2020 名义训练年、2021 验证年、2022 未见推理年。半年样本
输入此前六个完整自然月，目标为紧随其后的一个自然月内全部稀疏报告。每年以
6 月和 12 月为训练/验证目标月，保证目标月不跨越 train/validation/inference
边界。2016 年 6 月的首个名义训练窗口因历史不足按用户决定跳过，因此：

- 标准完整 Fold：10 个训练窗口 + 2 个验证窗口，24 × 12 = 288 次 Agent 调用/epoch；
- 首 Fold：10 个名义训练窗口中 1 个 SKIPPED，实际 9 个训练窗口 + 2 个验证窗口，
  24 × 11 = 264 次 Agent 调用/epoch；
- 2022 未见推理为 12 个逐月窗口，覆盖全年全部报告；每月只调用 12 个 Forward
  Agent，不更新 Prompt。目标月结束后才允许计算评价。

v1.6.1 的 Trace、embedding、G0、候选训练、resume、迁移和故障账本均只读保留，
不得删除、覆盖或冒充 v2 checkpoint。v2.0.0 已完成的 8 个训练窗口也只读保留；
v2.1.2 不直接跨 identity resume，而是通过确定性 compatibility migration 把已提交的
Prompt 学习状态和经量纲校准的窗口摘要迁入新 identity。任何未闭合 barrier 的调用
缓存均不得迁移。

## 1 来源与研究边界

### 1.1 原始问题

目标是让 AQH Agent 在脱离研究员逐步指引后，仍能：

1. 从历史资料中学习看市场的视野、逻辑链和核心矛盾；
2. 把没有见过的 Topic 与稳定研究框架结合，生成可量化、可核验的研究结论；
3. 通过多轮训练把错误转为 Prompt 经验，降低重复犯错；
4. 以并行分叉和多头结论发现不同市场 beta，而不是由人工指定头的角色；
5. 在封版 checkpoint 上处理未见年份，并把结果与历史报告作同口径评价。

### 1.2 v2.0.0—v2.1.2 用户冻结决策

1. 语义网络由 2×8 改为 1×8。
2. 增加 1×4 生成层，节点数等于 alpha/beta 头数。
3. 四个生成节点初始 Prompt 完全相同，并全部读取八个语义节点输出。
4. 不再使用固定节点到 beta 头映射、球面聚类原型、相对亲和度投影或其他硬分工。
5. 每个生成头输出可观察的 beta_text 与 alpha_text，再计算 embedding 和 loss。
6. 头间低相关由相关性 loss 和 Backward 动态形成，不由初始化角色硬编码。
7. history window 为 6 个自然月；训练 5 个自然年，验证 1 个自然年，推理 1 个自然年。
8. 每半年形成一个 WindowTeacherPack；模型写未来 1 个月内全部稀疏报告并评价。
9. 2016H1 历史不足时跳过首个半年训练，从第二个名义窗口开始。
10. patience=3。
11. 三项 loss 等权，不设置自由权重。
12. Backward Agent 数等于 workflow 节点数；当前为 8+4=12。
13. 验证阶段仍运行 12 个 Backward Agent，但只保存诊断，不更新 Prompt。
14. summary matrix 删除，只保留 title/body/reference。
15. embedding 优先使用本地算力；若基准测试证明计算量不可控，再切到远端 GPU。
16. 每个节点 system prompt 嵌入项目 AGENTS.md 相关能力、人格、Harness 和 MCP 约束。
17. topology、模型、窗口、工具和预算全部来自单一 config；模板不得硬编码固定 2×8
    等可配置文字。
18. v1 结果全部保留，但 v2 不继承不兼容的 Prompt、投影或训练状态。
19. v2.0.0 已完成窗口不从头重跑；通过可审计兼容迁移在新 identity 中续训。
20. semantic/generation 前向模型为 Codex `gpt-5.6-luna`，reasoning effort=`high`。
21. Backward Prompt 优化模型独立为 Codex `gpt-5.6-sol`，reasoning effort=`high`。
22. 节点输出继续使用 JSON；采用原生 JSON Schema 与紧凑 payload，不改用 YAML。
23. semantic MSE 乘 embedding dimension=1024，回到单位向量平方 L2 的量纲；三项
    宏观 loss 仍不设可调权重。
24. Codex 节点不开放 shell/Bash；PublicInputView 已随请求注入，市场新闻仍只通过
    单一、无状态、PIT 受限的 MCP 被动检索。

### 1.3 科学问题与假设

H1：一个由多个随机 LLM 节点组成的 workflow，可以通过 Prompt-only 更新获得稳定、
可迁移的研究能力增益。

H2：八个不同认识论算子的语义节点，能够提供比单 Agent 更广的市场观察和因果视角。

H3：四个初始同构生成头在相关性 loss 和逐头 Backward 下，可以自发分化成低相关
beta，而不需要人工命名或固定路由。

H4：语义 MSE、细粒度残差和完整相关矩阵保留的信息，足以让 Backward Agent 生成
比单一标量更有效的 Prompt 更新。

H5：上一年度 accepted checkpoint 热启动下一 Fold，可以形成非权重侧的持续学习。

### 1.4 边界

- 本阶段研究 Context/Prompt 学习，不训练 LLM 权重。
- topology、工具集合、MCP、路由、token 编译和安全合同属于冻结 Harness。
- Harness 的自主进化、工具策略学习和拓扑搜索属于后续强化学习课题。
- LLM 只做语义判断和文本生成；时间切分、PIT、embedding、loss、相关矩阵、
  checkpoint、统计和审计全部由 deterministic runner 完成。
- raw 不可直接消费；所有报告文本只经 MatrixAdapter 读取 matrix。
- 新闻不主动注入矩阵，只能由节点通过无状态 MCP 按需检索。
- 视觉、图片、OCR 和图表像素不进入本版训练。
- 2022 推理与统计完成后必须停在 AWAITING_POST_2022_ALIGNMENT，不能自动进入 2023。

### 1.5 版本记录

| 版本 | 日期 | 变更 |
|---|---|---|
| v2.1.2 | 2026-08-04 | v2.1.1 正式首窗证明静态 SHA256 pattern 仍会把 content_hash 与 document hash 混淆；把本次调用唯一允许的 document hash 集合编译进节点专属原生 schema enum，在解码层拒绝所有越界 hash；未闭合 v2.1.1 barrier 只读隔离 |
| v2.1.1 | 2026-08-04 | 正式大上下文首窗发现 JSON 已合法但文档引用跨字段重复导致高重试；移除模型输出的顶层 citations，由 runner 从语义卡片确定性汇总；卡片 document hash 由原生 schema 强制 SHA256，并在请求中显式提供唯一允许集合；未提交的 v2.1.0 `train:2020-12` barrier 只读隔离后从 v2.0.0 稳定边界重新兼容迁移 |
| v2.1.0 | 2026-08-04 | 保留 v2.0.0 已提交的 8 个窗口并做新 identity 兼容迁移；Forward 改为 gpt-5.6-luna/high、Backward 改为 gpt-5.6-sol/high；采用紧凑原生 JSON Schema；semantic MSE 校准为 1024 维平方 L2 量纲；移除节点 Bash |
| v2.0.0 | 2026-08-03 | 重建为 1×8 语义层 + 1×4 生成层、WindowTeacherPack、三矩阵、本地 embedding、RichLossBundle 与 12-Agent Backward；首 Fold 跳过首个名义窗口，验证 backward 只诊断 |
| v1.6.1 | 2026-08-03 | 完整冻结于 [[SPEC_v1.6.1]]，不再作为当前实现合同 |

## 2 经济逻辑与数学映射

### 2.1 alpha、beta 与残差

对窗口 w，八个语义节点为：

\[
s_{w,i}\sim p(s\mid X_w,q_w,P^S_i,m,\omega),\quad i=1,\ldots,8
\]

四个生成节点全部读取八个语义结果：

\[
(\beta_{w,h}^{text},\alpha_{w,h}^{text})
\sim p(g\mid s_{w,1:8},X_w,q_w,P^G_h,m,\omega),
\quad h=1,\ldots,4
\]

- beta_text：跨具体结论的市场运行机制、主导矛盾或研究能力轴。
- alpha_text：在该 beta 机制与当前可见证据下形成的窗口结论。
- residual r：目标报告集中没有被任一生成头解释的事实、矛盾、因果链、条件和结论。
- 四个 P^G_h 初始逐字相同；训练后只能因各自 Backward 证据形成差异。

### 2.2 随机神经元与可复现性

LLM 节点不是确定性激活函数：

\[
h\sim p(h\mid x,prompt,model)
\]

本研究不要求逐 token 复现，要求三层复现：

1. 协议复现：数据、PIT、config、模型名、Prompt、工具、输入和调用账本可追溯。
2. Checkpoint 复现：12 个完整 Prompt 文件及其 hash 完全一致。
3. 分布复现：窗口 loss、残差分布、相关矩阵、错误率和最终业务分可重复测量。

Codex 节点当前不依赖、也不得虚构一个能保证逐 token 复现的 sampling seed。seed 只用于
初始化器的确定性文本选择、稳定排序、tie-break 和 artifact identity；LLM 随机性通过
完整调用账本、精确 model/reasoning-effort、原生 schema hash 与跨窗口统计管理。

### 2.3 动态多报告匹配

WindowTeacherPack 含目标月全部 teacher-eligible 报告的八段式语义原子集合
\(Y_w=\{y_{w,k}\}_{k=1}^{K_w}\)。四个生成头形成
\(Z_w=\{z_{w,h}\}_{h=1}^{4}\)，其中：

\[
z^\alpha_{w,h}=E(\alpha^{text}_{w,h}),\quad
z^\beta_{w,h}=E(\beta^{text}_{w,h})
\]

每个目标报告或语义原子动态匹配当前距离最近的头。匹配只用于本窗口 loss 与归因，
不形成跨窗口固定 head 标签，不写入 Prompt，不把某个 Topic 永久绑定到某个 head。

### 2.4 三项等权宏观 loss

报告级语义距离先保留旧逐分量审计量，再做维数校准。令 embedding 维数
\(d=1024\)，\(u_k,v_h\) 均为单位向量：

\[
D^{raw}_{k,h}=\frac{1}{d}\sum_{j=1}^{d}(u_{k,j}-v_{h,j})^2
\]

\[
D_{k,h}=dD^{raw}_{k,h}=\lVert u_k-v_h\rVert_2^2
=2-2\cos(u_k,v_h)\in[0,4]
\]

\[
L_{mse}=\frac{1}{K_w}\sum_k\min_h D_{k,h}
\]

八段原子级残差：

\[
r_{w,a}=\min_h\left(1-\cos(\operatorname{norm}(E(a)),
\operatorname{norm}(E(z_{w,h})))\right)
\]

\[
L_r=\operatorname{mean}_a(r_{w,a})
\]

四头 alpha/beta 完整相关矩阵：

\[
C^\alpha_{h,g}=\cos(z^\alpha_h,z^\alpha_g),\qquad
C^\beta_{h,g}=\cos(z^\beta_h,z^\beta_g)
\]

\[
L_{corr}=\frac{1}{2}
\left(\operatorname{mean}_{h\ne g}(C^\alpha_{h,g})^2+
\operatorname{mean}_{h\ne g}(C^\beta_{h,g})^2\right)
\]

\[
L_{total}=L_{mse}+L_r+L_{corr}
\]

三项权重固定为 1。L_total 仅用于宏观 checkpoint 比较、曲线和 early stopping。
Backward 输入中不得出现 L_total，避免把高维错误压成一个数后再让 LLM 猜测原因。
`D_raw` 必须随 RichLossBundle 保存用于量纲审计，但不得代替校准后的 `D` 进入
`L_mse`。该变换是确定性的 metric calibration，不修改 embedding、动态 head 分配或
Prompt 学习规则。

A_{w,k} 只包含八段FeaturePack中有业务语义的研究原子：研究目标、市场状态、证据项、
数据覆盖/冲突/缺失、核心矛盾、因果边与完整链、替代解释、逻辑缺口、结论与资产映射、
修正/失效/反转/待决问题、当前主导判断和不确定性。source_span_index、provenance、
compression_coverage、ID和纯引用字段保留审计但不做独立embedding，避免把引用基础设施
误当研究语义。原子字段白名单属于config固件，变化即新identity。

## 3 参数词汇表

### 3.1 数据与窗口

| 参数 | v2 值 | 约束 |
|---|---:|---|
| title_matrix | mac_cn_doc_research_pit_title | MatrixAdapter 唯一入口 |
| body_matrix | mac_cn_doc_research_pit_body | MatrixAdapter 唯一入口 |
| reference_matrix | mac_cn_doc_research_pit_reference | MatrixAdapter 唯一入口 |
| summary_matrix | disabled / absent | v2 禁止读取 |
| matrix_index | ann_date,biz_date,document_id | 三矩阵完全同构 |
| matrix_columns | topic_code | 当前四列，动态从 matrix 读取 |
| history_months | 6 | 目标月前六个完整自然月 |
| target_horizon_months | 1 | 目标自然月全部报告 |
| train_years | 2016—2020 | 五个自然年，10 个名义目标月 |
| train_target_months | 06,12 | 每年两个名义窗口 |
| first_skipped_target | 2016-06 | 历史不足，不调用 Agent |
| actual_first_fold_train_windows | 9 | 10 nominal - 1 skipped |
| validation_year | 2021 | 目标月 06,12，共两次 |
| inference_year | 2022 | 01—12逐月未见推理 |
| inter_fold_stride_years | 1 | 后续年度 walk-forward |
| fold_history_overlap_years | 4 | 相邻五年训练区间重叠四年 |
| patience | 3 | 连续三个 epoch 无改善即恢复 best |

窗口 w 的确定性边界：

- target_start = 目标月第一日 00:00:00 Asia/Shanghai；
- target_end = 下一月第一日，右开；
- context_start = target_start 减六个自然月；
- context_end = target_start，右开；
- 输入严格满足 ann_date < target_start；
- 目标报告严格满足 target_start ≤ publish_ts < target_end；
- 目标标题、正文、reference、报告数量和目标 Topic 在 generation 完成前全部隐藏。

前一个目标月在发布后可以进入下一个窗口的六个月历史，因此滚动序列会把已经发生的
市场研究吸收为后续可见材料；相邻年度 Fold 的五年训练历史按一年步长重叠。

### 3.2 Workflow

| 参数 | v2 值 | 约束 |
|---|---:|---|
| semantic_layer_count | 1 | config 可改，v2 实验冻结为1 |
| semantic_nodes_per_layer | 8 | 同批并行，8/8 barrier |
| generation_layer_count | 1 | config 可改，v2 冻结为1 |
| generation_nodes_per_layer | 4 | 等于 alpha/beta head count |
| alpha_head_count | 4 | 每生成节点一个 alpha_text |
| beta_head_count | 4 | 每生成节点一个 beta_text |
| connectivity | full | 四个生成节点各读取全部八个语义输出 |
| semantic_execution | barrier_parallel | 最大并发8 |
| generation_execution | barrier_parallel | 最大并发4 |
| backward_execution | barrier_parallel | 当前最大并发12 |
| forward_calls_per_window | 12 | 8+4 |
| backward_calls_per_train_window | 12 | 全部可更新 |
| backward_calls_per_validation_window | 12 | diagnostic_only |
| standard_calls_per_epoch | 288 | 完整10+2窗口 |
| first_fold_calls_per_epoch | 264 | 跳过首窗口后的9+2 |
| forward_executor | codex | ephemeral、忽略用户 config/rules、禁 shell |
| semantic_model | gpt-5.6-luna/high | config 显式模型与 reasoning effort |
| generation_model | gpt-5.6-luna/high | 与语义前向同一模型合同 |
| backward_model | gpt-5.6-sol/high | 与前向独立配置、12节点并行 |
| output_format | native JSON Schema | 紧凑合同；Python validator 二次 fail closed |

### 3.3 Embedding

| 参数 | v2 值 | 约束 |
|---|---:|---|
| embedding_model | Qwen/Qwen3-Embedding-0.6B | 精确 revision 写入 config/manifest |
| embedding_dimension | 1024 | 非有限值或维数漂移 fail closed |
| embedding_normalization | deterministic L2 | float32 |
| preferred_runtime | local_mps | 本机 MPS |
| local_cpu_scope | fixture_or_explicit_fallback | 不静默 fallback |
| remote_fallback | aliyuncs_rtx5000 | 仅 benchmark gate 判定不可控后启用 |
| model_residency | one process / one model | RTX5000 两卡中按空闲显存确定性择一，避免重复装载 |
| teacher_embedding_cache | immutable content-hash cache | 目标报告只算一次 |
| generated_embedding_cache | prompt+text+model hash | resume 不重复算 |

正式运行前执行 local_embedding_capacity.v1：

1. 对固定 128 条长度分层文本做 warmup 与计时；
2. 测量峰值 RSS、MPS 占用、吞吐和估算全 Fold wall time；
3. 结合实际唯一 teacher atom 数和预计生成文本数估算总计算量；
4. 若超过 config 的 wall-time 或 memory 上限，生成 REMOTE_GPU_REQUIRED verdict，
   不自动启动远端；否则冻结 local_mps；
5. verdict、模型 revision、torch、transformers、设备与测量原始值进入 manifest。

当前容量门实测 200,778 条唯一 teacher atom 在本机 MPS 预计约 162 分钟，结论为
REMOTE_GPU_REQUIRED。因此大批量、不可变的 teacher atom 由既有阿里云 RTX PRO 5000
环境按 content hash 分片生成并回收；每个分片原子写入且可独立续跑。每个窗口新产生的
四组 alpha/beta 文本数量很小，仍由常驻本机 MPS 模型计算，避免每个窗口跨堡垒机往返。
正式开训前必须用固定32条跨设备 canary 比较 CUDA 与 MPS 向量，余弦距离超过 config
容差即拒绝混合执行，不能静默接受设备漂移。两端均使用同一 revision、float32 和显式
二次 L2 归一化。

### 3.4 单一 Config

- config.yaml 是 v2 所有可变参数的唯一事实源。
- 所有 v2 class 构造函数的第一参数必须是 config。
- 所有 v2 public method/function 的第一参数必须是 config。
- 禁止模块级复制 topology、模型、日期、预算和工具值。
- Prompt 中描述节点总数、层数、父节点和工具时，必须由 config 动态渲染。
- 任何 config 变化都生成新 config hash；不兼容变化拒绝直接读取旧 resume。
- 只有 SPEC 明示的 compatibility migration 可以跨 identity 搬运已提交的语义状态；
  迁移必须核验源 checkpoint 自哈希、稳定窗口游标、Prompt 规则闭合、源/目标身份，
  并生成独立 migration manifest。

## 4 Forward 与 Prompt

### 4.1 WindowTeacherPack

WindowTeacherPack 分为两个互相隔离的视图：

1. PublicInputView：三个 matrix 在 context interval 内的全部可见文本，经统一预算编译；
   generation 前可见。
2. HiddenTeacherView：target month 内全部 teacher-eligible 报告的八段 FeaturePack；generation 完成后才
   交给 deterministic evaluator。

PublicInputView 不包含目标报告数量、document_id、标题、Topic、正文、reference、
作者或任何别名。四个生成头因此是在预测未来一个月可能出现的主要市场研究机制和
结论，而不是复述已知题目。

HiddenTeacherView 可包含任意 K_w 篇 teacher-eligible 稀疏报告。四个头不要求与报告一一对应；动态
多报告匹配允许一个头解释多篇同机制报告，未被四头覆盖的内容进入 residual。

已发布 v1 staging 中的 2,594 篇 ReportFeaturePack 属于历史标签数据，不属于旧
Prompt、beta 投影或 checkpoint。v2 允许通过
verified_teacher_feature_pack_envelope_migration.v1 确定性复用，但必须逐篇同时
验证 document_id、publish_ts、source_content_hash、八段 payload hash 和当前三矩阵
文档身份。迁移只把 envelope schema 标为 report_feature_pack.v2，并原样保留
source_schema/source_prompt_hash/source_model/source_response_hash；不得改写八段正文。
quality_status=usable/suspect 的文档必须有完整 FeaturePack；任一不匹配文档单独
进入 NEEDS_REEXTRACTION，不能静默复用或整库重跑。quality_status=insufficient/
reject 的文档没有 FeaturePack 是既有质量合同的预期结果，标记 EXCLUDED_QUALITY
并保留覆盖审计，不进入 loss，也不得冒充迁移失败。当前2,594篇中
teacher-eligible为1,738篇，质量排除856篇。
source_content_hash 只在 readiness 中通过上游
mac_cn_doc_research_word_pit_text 的 canonical_content_hash 复核；该 matrix 不进入
PublicInputView，不构成第四个训练特征矩阵。

### 4.2 三矩阵统一编译

title/body/reference 使用完全相同的 selector：

1. MatrixAdapter.get_matrix(..., keep_ann=True)；
2. ann_date < target_start；
3. context_start ≤ ann_date < context_end；
4. 按 document_id 和 content hash 确定性去重；
5. 三个 channel 各自使用 config 预算，未用预算不得跨 channel 转移；
6. 超长 cell 只在 ContextBundle 做确定性 head-tail 截断，原 matrix 不改；
7. 每条输入保留 document_id hash、ann_date、biz_date、topic_code、content hash；
8. summary matrix 一旦出现在读取账本即 fail closed。

### 4.3 语义层

八个语义节点保留 v1 已验证的八个域无关认识论操作坐标：

1. boundary_ontology
2. epistemic_provenance
3. causal_counterfactual
4. dialectical_constraint
5. temporal_dynamics
6. system_hierarchy
7. falsification_residual
8. synthesis_decision

这些坐标是认识论操作，不是行业、资产或固定 beta 角色。每个节点 Prompt 包含不同
operator core 和独立 learned rules。节点并行读取同一个 PublicInputView，输出结构化
Evidence、Conflict、Causal、Conclusion、Unknown 和 source citations。输出由静态
`semantic_node_output.v2.schema.json` 原生约束：每个语义 card 只保留紧凑文本、必要的
因果字段和 document hashes；document hash 必须为 64 位小写十六进制 SHA256，并且只能
逐字复制本窗口 request.reference_contract.allowed_document_hashes 中的值。runner 在每次
semantic activation 前把该允许集合写入静态 base schema 的 document_hashes.items.enum，
生成节点专属 schema artifact 与 hash；Codex 因而在原生解码层不能选择 content_hash、
dataset hash 或其他合法但越界的 SHA256。模型不再重复
输出顶层 cited_document_hashes；runner 在 schema 校验后从所有 card 的 document_hashes
做集合并集、排序并确定性派生该审计字段。每次请求不再重复携带 exact-key 说明、字段长
描述和空模板。

保留 JSON 而不改 YAML 的理由是：Codex CLI 可以在解码阶段执行 JSON Schema；JSON
同时与 Python validator、JSONL 调用账本、规范 hash 和 checkpoint manifest 同构。
YAML 虽减少部分括号，但引入缩进、多行 scalar、隐式类型和重复键歧义，且没有同等级
原生 schema gate，不能解决此前真正的合同失稳。

### 4.4 生成层

四个生成节点：

- 初始 Prompt 主体逐字相同；
- parent_node_ids 均为完整八个语义节点；
- 必须等到 8/8 barrier 后同批并行；
- 输出一个 beta_text、一个 alpha_text、引用的 semantic_node_ids、证据 refs、
  invalidation conditions 和 unresolved residual；
- 不读取其他生成头输出，不串行协商；
- 不人工命名头，不写固定 Topic，不设固定节点 membership；
- Prompt 差异只能来自各自已接受的 Backward PromptPatch。

### 4.5 AGENTS.md 能力注入

AgentCapabilityProfile 由确定性编译器从项目 AGENTS.md 的冻结相关段落生成，并嵌入
每个 semantic/generation/backward 节点的 system prompt。至少包括：

- AQH 构建者、调度者和辅助研究者身份；
- 中文交流、专业金融研究人格和可核验表达；
- LLM/runner 分离、raw 禁止消费、matrix 唯一入口、PIT 和三步飞轮；
- 当前隔离 workspace 禁止 shell/Bash 和项目文件访问；
- 无状态新闻 MCP 的工具名、as_of、lookback 和引用要求；
- 不泄露隐藏 teacher、不访问项目根和未授权目录；
- 输出 schema、错误处理和审计要求。

不把整个 AGENTS.md 无界复制进每次调用。编译器以 allowlisted heading 抽取相关段落，
保存 source hash、section list、compiled text 和 compiled hash。AGENTS.md 相关段落变化
视为 Harness 变化，旧 Trace 不得跨 identity 复用。

### 4.6 动态 Prompt 模板

模板使用下列动态字段：

    project_name
    workflow.semantic_layer_count
    workflow.semantic_nodes_per_layer
    workflow.generation_layer_count
    workflow.generation_nodes_per_layer
    workflow.alpha_head_count
    workflow.beta_head_count
    node_id
    node_kind
    operator_id
    parent_node_ids
    workspace_model
    workspace_reasoning_effort
    backward_model
    backward_reasoning_effort
    allowed_tools
    capability_profile
    learned_rules

静态模板中禁止出现“固定2×8”“16个节点”“Layer2节点对beta0”等旧结构描述。render 后
执行 hardcode scanner；发现与 config 不一致的 topology 数字或旧术语即 fail closed。

### 4.7 隔离运行与新闻 MCP

- semantic/generation 已在 request 中获得完整的预算化 PublicInputView，不再开放 Bash
  对同一快照做重复检索。
- Codex 使用 ephemeral、ignore-user-config、ignore-rules、临时 cwd、read-only sandbox，
  并显式禁用 shell tool；Backward 不挂任何 MCP。
- 不向节点挂载 raw、HiddenTeacherView、checkpoint、项目根或其他窗口。
- 新闻只能通过 aqh_market_data.search_market_news 无状态 MCP。
- 每次 MCP 调用必须显式 as_of < target_start 和 lookback_days。
- 空关键词返回最近 N 日重要新闻；非空关键词做回溯检索。
- 新闻结果不写入训练 matrix，不标 Topic，不形成跨调用会话状态。
- 所有工具请求、响应 hash、来源、时点和引用进入 node ledger。

## 5 目标八段压缩

目标报告与最终生成文本使用同一冻结 extractor/schema。目标 extractor 可以读取目标
全文，但 HiddenTeacherView 在 generation barrier 完成前不可见。八段固定为：

1. Primary Request and Intent
2. Key Market Concepts and Regime
3. Reference Data and Evidence
4. Core Conflicts
5. Causal Logic and Problem Solving
6. Conclusions and Market Mapping
7. Errors, Revisions, Invalidations and Pending Questions
8. Current State, Provenance and Handoff

完整金融报告八段压缩提示：

    你是隔离运行的金融研究报告结构化压缩器。你的任务是把一篇金融研究报告压缩为
    详细、可追溯、可用于训练评价的八段式 ReportFeaturePack。请关注研究意图、
    引用数据、市场状态、核心矛盾、因果逻辑、结论边界、修正和未决问题。

    输入：
    - document_id
    - title
    - publish_ts
    - report_type
    - authors_or_institution
    - full_text
    - source_span_map

    通用要求：
    1. 严格站在 publish_ts 时点，不用事后知识修正原报告。
    2. 事实、数字、方向判断、因果边、核心矛盾和结论必须引用 source_span_id。
    3. 原文未写明时输出 null、unknown 或 unresolved，不猜测。
    4. 保留 surface_text，同时抽取 standardized_concept。
    5. 区分报告事实、作者判断和结构化归纳。
    6. 保留反证、限定条件、失效机制、被否定路线和内部修正。
    7. 不以整篇摘要代替结构化抽取，关键主张必须进入 coverage ledger。
    8. 不输出自由展开的隐含思维过程；只输出结构化结果和简短覆盖审计。

    第一段 Primary Request and Intent：
    - report_objective
    - decision_context
    - scope
    - as_of_boundary
    - horizons
    - explicit_questions
    - implicit_questions

    第二段 Key Market Concepts and Regime：
    - concepts
    - market_regime
    - regime_evidence_refs
    - historical_comparisons
    - assumptions

    第三段 Reference Data and Evidence：
    - evidence_items：
      evidence_id, surface_text, standardized_concept, entity_scope, indicator,
      source, time_range, frequency, unit, value_or_direction, comparison_basis,
      evidence_role, source_span_ids, confidence
    - data_coverage_map
    - evidence_conflicts
    - missing_data

    第四段 Core Conflicts：
    - conflict_cards：
      conflict_id, force_a, force_b, binding_constraint, dominant_force,
      transmission_path, time_horizon, resolution, reversal_signals,
      evidence_refs, source_span_ids
    - primary_conflict_id
    - conflict_hierarchy
    - unresolved_conflicts

    第五段 Causal Logic and Problem Solving：
    - causal_nodes
    - causal_edges：
      edge_id, source_node, relation, target_node, sign, lag, conditions,
      failure_conditions, evidence_refs, source_span_ids
    - complete_chains
    - alternatives_considered
    - problem_solving_process
    - logic_gaps

    第六段 Conclusions and Market Mapping：
    - conclusions：
      conclusion_id, claim, horizon, confidence, evidence_refs,
      causal_chain_refs, conflict_refs, source_span_ids
    - asset_mapping
    - direction_and_magnitude
    - priority_order
    - actionability
    - non_conclusions

    第七段 Errors, Revisions, Invalidations and Pending Questions：
    - corrections
    - disputed_claims
    - invalidation_conditions
    - reversal_signals
    - pending_questions
    - all_material_claims

    第八段 Current State, Provenance and Handoff：
    - current_dominant_view
    - current_working_model
    - provenance
    - source_span_index
    - compression_coverage
    - uncertainty_register
    - next_step

    输出必须严格符合 report_feature_pack.v2，且只包含以上八段。

## 6 RichLossBundle 与 Backward

### 6.1 RichLossBundle

每个窗口保存：

- semantic_mse：
  - teacher_report_id_hash
  - 每个 head 的距离
  - 动态 nearest head
  - matched/unmatched 语义原子
  - alpha 与 beta 分开的语义差异
  - raw_component_mse 与 dimension_scaled_squared_l2 两套距离及 dimension=1024
- residual：
  - 八段 section
  - atom_id
  - surface 摘要
  - standardized concept
  - nearest head/node
  - distance
  - evidence/causal/conflict/condition 类型
- correlation：
  - 完整 4×4 alpha 矩阵
  - 完整 4×4 beta 矩阵
  - 高相关 pair
  - pair 的重复概念和重复结论
- attribution：
  - 每个生成 claim 引用的 semantic_node_ids
  - 每个 semantic node 的被引用/未被引用原子
  - 违反 schema、PIT、引用或工具合同的错误

### 6.2 optimizer.zero_grad()

每个窗口开始：

1. 清空上一窗口的 transient NodeDirectionBuffer；
2. 不清空已接受 Prompt learned rules；
3. 不继承上一窗口的工具会话、HiddenTeacherView 或临时 workspace；
4. 保存 window_start_context_hash。

### 6.3 loss.backward()

同时启动 12 个 Backward Agent。每个 Agent 只收到：

- 本节点 Prompt 与输出；
- 本节点输入引用和工具账本；
- 与本节点相关的 semantic_mse 细项；
- 本节点负责或遗漏的 residual atoms；
- 本节点涉及的相关矩阵行/列及重复语义；
- 其他节点的最小必要对照摘要；
- immutable contracts 和正向约束。

明确不提供 L_total。Backward 输出：

    node_id
    diagnosis
    preserve_behaviors
    missing_capabilities
    redundant_with_nodes
    desired_semantic_delta
    evidence_atom_ids
    proposed_prompt_patch
    confidence

12 个 Backward 节点统一由 `gpt-5.6-sol/high` 并行执行；它们与 Luna Forward 的
调用账本、模型字段和 reasoning-effort 字段分别记录，不允许继承前向 runtime 配置。

语义节点的方向聚焦观察、证据、因果和反证能力；生成节点的方向聚焦 beta/alpha
机制、目标覆盖、头间重复和失效边界。相关矩阵只告诉节点“与谁、在哪些概念上重复”，
不得由 runner 指定“你以后固定负责某 Topic”。

### 6.4 optimizer.step()

训练窗口：

1. 对12份 patch 做 schema、禁泄漏、AGENTS能力、PIT、工具与 topology hard gate；
2. 每个 patch 只能修改本节点 learned rules 中一条原子规则；
3. 禁止写入报告标题、document_id、具体日期、单篇数字或目标月原文；
4. 通过者按 node_id 稳定顺序原子应用；
5. 保存 patch 前后 Prompt hash 与 window_end_context_hash；
6. epoch 末由固定验证年决定整个候选 checkpoint 接受或回滚。

验证窗口：

1. 仍产生12份 diagnosis 与 proposed_prompt_patch；
2. artifact 标记 diagnostic_only=true；
3. apply_count 必须为0；
4. validation_start_context_hash 必须等于 validation_end_context_hash；
5. 诊断不得进入下一窗口、下一 epoch 或 checkpoint 的 learned rules。

### 6.5 Prompt 低相关机制

- 八个语义节点初始由不同认识论 operator core 提供视角差异。
- 四个生成节点初始 Prompt 完全相同，不预定义分工。
- 每个生成头只根据自己动态匹配的 teacher residual、与其他头的相关矩阵行和本头
  证据生成 patch。
- 头间相关下降必须伴随 L_mse 与 L_r 不恶化；仅靠换措辞降低 embedding 相关但损失
  覆盖的 patch 会被验证 checkpoint 拒绝。
- 不做标题专项、Topic专项或无业务意义的参数空间搜索。

## 7 训练、验证与推理

### 7.1 首 Fold 窗口

名义训练目标月：

    2016-06 SKIPPED_HISTORY_INSUFFICIENT
    2016-12
    2017-06
    2017-12
    2018-06
    2018-12
    2019-06
    2019-12
    2020-06
    2020-12

验证目标月：

    2021-06 diagnostic_only
    2021-12 diagnostic_only

2022 未见推理目标月：

    2022-01 ... 2022-12 inference_only

2016-12 的六个月输入从 2016-06-01 起，但物理 matrix 从 2016-06-26 起。按用户“从
第二个开始”决定，该窗口不再跳过；compiler 必须记录前25日无资料的 coverage gap，
不得填充、外推或伪造。

### 7.2 Epoch 与 early stopping

1. 每个 epoch 从 current best checkpoint 开始；
2. 按训练目标月升序执行9个实际窗口；
3. 每个训练窗口完成12 forward + 12 backward + step；
4. epoch 候选在2021两个验证窗口运行12 forward + 12 diagnostic backward；
5. validation score = 两窗口 L_total 的算术平均，不加权；
6. 候选 score 严格低于 best 才 ACCEPTED，否则 REJECTED；
7. ACCEPTED：保存新 best，patience 清零；
8. REJECTED：回滚 best，patience +1；
9. patience 达到3停止并返回 best；
10. max_epochs 为 config 安全上限；若先触达且未满足 patience，停止等待对齐，不宣称收敛。

不增加验证重复调用，否则会破坏冻结调用预算。LLM 随机性通过两窗口分布、完整账本和
后续2022统计显式呈现，而不是伪装成确定性。

### 7.3 Checkpoint

checkpoint 至少包含：

- 12个节点完整 rendered system/user Prompt 与 hash；
- 八个 operator core 和四个生成头初始同构证明；
- config、dataset、AGENTS profile、template、model、tool、embedding identity；
- Forward/Backward 各自 model、reasoning effort、Codex CLI 与 output schema hash；
- epoch、窗口游标、patience、best score；
- 每个已应用 PromptPatch 与来源 RichLossBundle hash；
- local/remote embedding capacity verdict；
- train/validation window manifest；
- 训练/验证调用与错误统计；
- serving_year=2022。

每个窗口结束保存原子 resume；写入 tmp 后 os.replace。正式 annual accepted
checkpoint 完成后清理 active resume，但保留审计副本引用。身份不一致时 fail closed。

#### v2.0.0 → v2.1.2 compatibility migration

本次只允许一次、固定边界的状态迁移：

1. 源 run identity 固定为
   `c2df8023f407227900785156e23995bda9d7f24c89286dbd7537bd869042c895`；
2. 源 `active.resume.json` 的 checkpoint hash 必须等于
   `d2aa7f0247f2057e95bee230503ac58e9aa6a241f396efce7d0e554790cac35b`；
3. 只接受 epoch=1、phase=train、next_window_index=8、末窗口=`train:2020-06`；
4. 迁移 8 个已提交窗口摘要，并把其中 semantic MSE 乘 1024；源 raw MSE、源 total、
   源 RichLoss hash 和源 Prompt hash 全部作为 provenance 保留，不改写源 artifact；
5. 保留已提交窗口形成的 Prompt rules；丢弃未提交 `train:2020-12` 的 7/8 DeepSeek
   局部 semantic 调用，不把不同供应商输出混入同一个 barrier；
6. `train:2020-12` 的 recovery 004 属于未提交窗口的 provider-format 恢复，因此撤销
   它对 node02/node06 的规则回滚；recovery 001—003 已进入已提交状态，继续保留；
7. 在 v2.1.2 Prompt 模板、能力 profile 与 config 下重新渲染所有规则并生成新 hash；
8. 新 run 生成独立 migration manifest，记录源文件 sha256、迁移前后规则数、窗口数、
   loss 校准公式、被丢弃 recovery/call ledgers 和目标 resume checkpoint hash；
9. 目标已有合法 resume 时迁移器必须幂等返回；任一锚点不符立即 fail closed；
10. v2.1.0 与 v2.1.1 在 `train:2020-12` 均只形成未闭合 semantic barrier，没有新增
    窗口、PromptPatch 或 checkpoint。v2.1.2 不迁移两者的任何成功/失败调用，仍从
    v2.0.0 的同一稳定边界重新生成新 identity；两份 superseded runtime 只读保留用于
    失败率审计。

### 7.4 2022 未见推理

accepted checkpoint 冻结后：

1. 逐月构建此前六个月 PublicInputView；
2. 目标月报告、数量和 Topic 完全隐藏；
3. 每月调用8个语义节点和4个生成节点；
4. 不调用可更新 Backward，不修改 Prompt；
5. 目标月结束后读取 HiddenTeacherView，使用冻结本地 embedding 和 evaluator 算 loss；
6. 保存逐月、逐报告、逐原子和逐头结果；
7. 12个月全部结束后生成年度统计；
8. 状态切为 AWAITING_POST_2022_ALIGNMENT。

### 7.5 2022 统计

至少输出：

- 12个月报告数、空月、输入材料数和token截断率；
- L_mse、L_r、L_corr、L_total 的月度分布与全年均值/中位数/分位数；
- 4×4 alpha/beta 相关矩阵的月均、尾部和漂移；
- 每头动态覆盖报告数，不解释为固定角色；
- 八段 residual 的类型、数量、距离和Top未覆盖模式；
- 新闻MCP调用率、命中率、时点违规、引用完整率；
- schema失败、重试、超时和供应商错误；
- 逻辑还原、核心矛盾、数据提取覆盖三项业务分；
- 2021验证与2022未见推理的泛化差；
- 每个节点的贡献、遗漏、PromptPatch历史与失效迹象。

业务评价：

\[
S_{business}=0.30S_{logic}+0.50S_{conflict}+0.20S_{data}
\]

\[
S_{logic}=0.50S_{causal\_edge}+0.30S_{complete\_chain}
+0.20S_{condition\_failure}
\]

S_data 不用文字相等判断。先在数据清洗阶段把 evidence 标准化为 entity/indicator/
time/frequency/unit/value-direction/comparison，再用标准字段兼容门、别名归一和
embedding 语义相似度匹配。S_conflict 与逻辑项由冻结语义评价器结合结构字段和
embedding 评价。业务分只作外部解释，不替代三项等权训练 loss。

## 8 数据合约

### 8.1 三个同构 matrix

三个 matrix 必须同时满足：

- index=(ann_date,biz_date,document_id)；
- columns=topic_code；
- 每个非空 cell 对应一篇报告在该 channel 的文本；
- 相同 shape、index、columns 和 document identity；
- ann_date=biz_date=根报告 publish time；
- 不做未来填充和跨文档聚合；
- title/body/reference 只改变 cell 内容，不改变取数逻辑。

当前物理元数据覆盖 2016-06-26—2022-12-31；正式 run 以 MatrixAdapter 读取结果和
matrix content hash 为准，不把 SPEC 中的样本数写死。

### 8.2 数据 readiness

正式训练前必须：

1. 完整读取三个 matrix 同名 md；
2. MatrixAdapter 校验三者 shape/index/columns相等；
3. 统计每个窗口输入和目标报告数；
4. 验证2016-06窗口确实标记 skipped 且 Agent调用数为0；
5. 验证其余训练/验证窗口目标月非空；空窗口必须停下对齐；
6. 验证2022全年目标报告集合与年度 matrix 范围闭合；
7. 固结 dataset hash、Topic registry hash 和 target FeaturePack hash；
8. summary matrix 读取数为0。

## 9 调用、并发与恢复

### 9.1 每窗口调用

训练窗口：

    semantic forward  8
    generation forward 4
    node backward     12
    total             24

验证窗口：

    semantic forward   8
    generation forward 4
    diagnostic backward 12
    total              24
    prompt updates      0

推理窗口：

    semantic forward   8
    generation forward 4
    total              12
    backward            0

### 9.2 Barrier

- 语义层8节点必须同批提交，barrier 等待8/8成功。
- 任一语义节点失败，四个生成节点均不得启动。
- 生成层4节点必须同批提交，barrier 等待4/4成功。
- RichLossBundle 完整生成后，12个 backward 才能同批启动。
- 任一 backward 失败，该窗口不得执行任何 PromptPatch；已成功诊断保留后整窗重试。

### 9.3 Resume

resume 粒度至少到：

- epoch；
- phase=train/validation/inference；
- window；
- semantic barrier；
- generation barrier；
- embedding/loss；
- backward barrier；
- optimizer step。

相同 config/dataset/checkpoint/prompt/input/schema/model/effort hash 的已完成节点不得
重新调用。部分 barrier 不可冒充完整 barrier。v1 resume 永远不满足 v2 identity；
v2.0 resume 也不能被 v2.1.2 直接加载，只能走 §7.3 的固定 compatibility migration。

## 10 一键运行与 Config 消融

目标入口：

    .venv/bin/python3 \
      factor/panyue/agent_market_research_training/exploration/run_v2.py \
      --config factor/panyue/agent_market_research_training/config_v2.yaml \
      --stage readiness

    .venv/bin/python3 \
      factor/panyue/agent_market_research_training/exploration/run_v2.py \
      --config factor/panyue/agent_market_research_training/config_v2.yaml \
      --stage train-through-2022

任何消融只能修改 config 后重启独立 run identity。v2.1.2 当前基线固定为
Luna/high Forward + Sol/high Backward。DeepSeek-V4-Flash/Pro、GLM-5.2、Kimi-K3
仍是后续单变量模型消融对象，不得在当前中继训练中自动切换或混用缓存。

## 11 Align 与接受门

### 11.1 静态门

- SPEC/config/manifest 版本一致；
- v1 archive 可读且未被改写；
- topology 动态渲染，无旧2×8硬编码；
- 三 matrix 合同一致且 summary 读取禁用；
- 每个节点 system prompt 含同一 AGENTS capability profile；
- 四个生成初始 Prompt 主体逐字一致；
- config 是所有 v2 public class/function 第一参数；
- 本地 embedding capacity verdict 已生成；
- 288标准/264首Fold调用计划可由 config 机械推导。

### 11.2 Fixture/Canary

- 使用小型三矩阵 fixture 跑完整 8→4→loss→12 backward；
- 验证 barrier 并发峰值分别为8、4、12；
- 验证 RichLossBundle 含完整4×4矩阵和原子残差；
- 验证 backward 请求不存在 L_total；
- 验证验证期 proposed patches 不应用；
- 验证本地 embedding 同文本重复向量差为0或在冻结容差内；
- 真实 canary 分别验证 Luna Forward 与 Sol Backward 的 model/effort/原生 schema；
- 语义 schema 拒绝非 SHA256 card 引用，runner 派生的顶层 citations 必须精确等于
  所有 card 引用并集；正式尺寸窗口 request 必须显式携带允许 hash 集合，节点专属
  原生 schema 的 enum 必须精确等于该集合；
- 验证节点无 shell，新闻MCP as_of 严格早于 target month；
- 验证任一 HiddenTeacher 泄漏立即 fail closed；
- 验证中断后 resume 不重复已完成模型调用。
- 验证 compatibility migration 不改源文件、不复用未闭合 barrier，且 8 个窗口 MSE
  校准和 93 条有效 Prompt rules 全部闭合。

### 11.3 年度门

首个 annual checkpoint 只有在：

- patience收敛或经人工确认的max-epoch停止；
- 两个2021验证窗口无Prompt更新；
- checkpoint manifest闭合；
- 2022十二个月推理全部完成；
- 2022统计与ALIGN_REPORT生成；
- 状态已切换 AWAITING_POST_2022_ALIGNMENT；

之后才算本阶段完成。不得以单个 fixture、单个窗口或仅有 checkpoint 文件宣称完成。

## 12 前视偏差清单

- [ ] context 行全部 ann_date < target_start。
- [ ] target month 的标题、正文、reference、数量、Topic 与 document_id 在 generation 前读取数为0。
- [ ] teacher embedding 可预计算但必须加密/隔离索引，generation进程无访问路径。
- [ ] 1,738篇eligible历史FeaturePack逐篇通过source/payload hash闭合；856篇质量排除
  单独审计，真正未匹配项不进入teacher。
- [ ] 2016-06 SKIPPED 不产生任何Agent调用或Prompt更新。
- [ ] 2021两个验证窗口Backwards只诊断，Prompt hash前后相同。
- [ ] 2022十二个月Prompt hash始终等于annual accepted checkpoint。
- [ ] 新闻MCP resolved_as_of < target_start。
- [ ] Codex 节点 shell/Bash 不可用，项目根未挂载。
- [ ] 动态head匹配不跨窗口固化，不使用未来年份学习head名称。
- [ ] 2022评价只能在各目标月generation完成后解封。
- [ ] 任何2022 RichLossBundle不得进入PromptPatch。

## 历史经验

v2 使用下列经验，但不继承 v1 算法：

- [[experience/auto-factor-replicate/panyue/entries/ml_checkpoint_manifest_audit|checkpoint manifest机器审计]]
- [[experience/auto-factor-replicate/panyue/entries/ml_epoch_resume_checkpoint|epoch中继保护]]
- [[experience/auto-factor-replicate/panyue/entries/ml_training_observability|训练可观测性]]
- [[experience/auto-factor-replicate/panyue/entries/ml_train_val_overfit_monitor|训练/验证过拟合监控]]
- [[experience/auto-factor-replicate/panyue/entries/ml_checkpoint_serving_lifecycle|checkpoint服务年份]]
- [[experience/auto-factor-replicate/panyue/entries/ml_compute_efficiency_amp_window_reuse|窗口预处理与本地复用]]
- [[experience/auto-factor-replicate/panyue/entries/ml_factor_feature_label_contract|特征/标签语义合同]]
- [[experience/auto-factor-replicate/panyue/entries/pt_cache_hash_equivalence_audit|缓存hash等价审计]]
- [[experience/auto-factor-replicate/panyue/entries/event_table_snapshot_foresight_trap|PIT字段可见性]]

## 附录 A v1/v2 资产边界

只读保留的 v1 资产：

- SPEC_v1.6.1.md；
- config.yaml；
- exploration 中现有 v1 模块和 run_v1.py；
- 全部 v1 Trace、embedding、G0、checkpoint candidate、resume和账本。

v2 新资产：

- SPEC.md；
- config_v2.yaml；
- run_v2.py 与 v2_* 实现模块；
- 独立 v2 cache/run/checkpoint identity。

禁止：

- 用 v1 Prompt 或 beta投影初始化 v2生成头；
- 把 v1 G0 当作 v2 G0；
- 跨 v1/v2 resume；
- 删除或覆盖 v1 结果；
- 将 v1 已花费调用伪装成 v2 调用。
