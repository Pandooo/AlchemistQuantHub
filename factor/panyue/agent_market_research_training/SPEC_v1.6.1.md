# SPEC — agent_market_research_training

> **用途**: 以四个同构 PIT 报告矩阵为主动训练数据，以样本级只读 Bash 数据
> 快照和无状态市场数据 MCP 提供按需 PIT 检索，研究固定 2×8 节点、4 个
> \(\alpha/\beta\) 头的随机上下文网络非权重训练、反向归因、Prompt 优化、
> 年度热启动 checkpoint 与封版验证。
>
> **研究态声明**: 本项目是 `factor/` 下的研究容器，不是可交易因子。当前不创建
> `factor.py`，不进入 FactorRunner、因子回测或 standard。只有未来明确
> “报告输出 → 数值型股票截面信号”的确定性映射，并先升级本 SPEC，才允许进入
> construct。
>
> **BaseFactor 兼容注册字段（用于 StateIndex 识别研究项目，不代表已有 BaseFactor）**:
> - **factor_code**: `AGENT_MARKET_RESEARCH_TRAINING`
> - **factor_name**: `A股市场研究Agent随机上下文网络训练`
> - **author**: `panyue`
> - **version**: `1.6.1`
> - **category**: `other`
> - **market**: `CN_STOCK`
> - **frequency**: `D`
> - **description**: `用四个PIT报告矩阵、只读Bash与PIT新闻MCP研究固定2×8节点/4头随机上下文网络`
>
> **SPEC 独有字段**:
> - **来源类型**: `self_built`
> - **来源报告**: `近十年A股市场回顾、研究专题、季度展望、年度展望等历史资料`
> - **文献ID**: `—`
> - **因子族**: `agent_research_training`
> - **风格预分类**: `research_infrastructure`
> - **架构路径**: `multi_stage`
> - **architecture_path**: `multi_stage`
> - **架构依据**: `四个同构PIT报告矩阵 → Layer1八个通用认识论算子同批并行 → 完整barrier与全连接 → Layer2以相同八算子对“原问题+全部Layer1结果”作二阶变换并同批并行 → 训练期目标自发形成四个β潜在问题原型 → 四个α头对全部八个Layer2输出做稠密向量化并行投影 → 确定性readout → 结构化ReportPlan → 冻结decoder；16个节点Prompt禁止域内角色词，反向只更新各节点的通用trainable_context`
> - **研究状态**: `v1_6_1_p3_g0_pass_verified_training_prefix_resume_migration`
> - **construct_gate**: `research_only_formal_context_training_authorized_no_factor_construct`
> - **唯一配置**: `factor/panyue/agent_market_research_training/config.yaml`
>
> **历史关系**: v0.58.0 已冻结为
> [[SPEC_v0.58.0|旧版检索与 memory 实验协议]]；旧版中的 MAC 数据恢复、八段
> FeaturePack 和 30/50/20 评价器可作为证据参考，但 memory、半衰、L1/L2/L3、
> 旧模型和旧实验结果不得进入 v1。

## 1 来源

### 1.1 原始问题

AQH Agent 已能完成“研究报告 → 因子”和“研究员想法 → 策略”的初次构建，但
脱离用户逐步引导后，尚不能稳定完成因子升级、研究路线分叉、失败归因和持续
迭代。v0 的“检索 + memory”实验没有证明整体专业能力提升：一次冻结消融虽然
提高数据和逻辑分量，却降低核心矛盾分量与总分。

v1 不再把问题定义为“积累更多记忆”，而是研究：

1. 固定 LLM 底模和 Harness 后，能否通过更新节点上下文提高资料学习、市场理解
   和经济学解读能力。
2. 给定 Topic 与严格 PIT 的历史资料，能否在若干自发形成的高阶研究主旨
   \(\beta\) 下生成 Topic-specific 理解 \(\alpha\)。
3. 能否把报告误差稳定归因到具体节点，并通过可审计 PromptPatch 完成
   `zero_grad → backward → step`。
4. 在 LLM 输出随机的条件下，能否实现协议、checkpoint 和能力分布的复现。
5. 深度学习式上下文训练成立后，是否值得另立强化学习课题优化 Harness 路由、
   节点数量、工具和算力分配。

### 1.2 v1 冻结决策

以下决策是 v1 系列当前冻结的协议事实，不进入默认参数搜索：

- 移除 L1/L2/L3、晋级池、半衰、训练 memory、实时 memory 和动量。
- 图片、OCR、视觉转录和静态图片资产退出训练、检索、目标和评价主链，只保留
  Web 回放及历史 benchmark。
- 主动训练输入只由标题、正文、摘要、参考四个资料矩阵组成，四者结构完全相同。
- 四个资料矩阵固定
  `index=(ann_date,biz_date,document_id)`、`columns=topic_code`；单元格是一篇
  报告在该视图下的内容，不在矩阵中增加作者、来源或 `v_id` 等字段列。
- Smartag 新闻以及未来接入的其他市场文本不再投影为 Topic 特征矩阵，不参加
  TopicRegistry，也不在冷启动或每个样本中自动注入；它们作为独立的工具侧
  PIT 检索语料，由 16 个 Workspace 节点按需访问无状态 MCP。
- 新闻 MCP 每次查询必须显式给出 `as_of` 与 `lookback_days`；关键词可选。
  有关键词时返回窗口内相关标题/摘要，无关键词时返回窗口内确定性排序的重要
  新闻。结果数量与字符数必须有硬上限，避免一次查询撑爆上下文。
- “无状态”固定表示服务不保存用户会话、上次查询、偏好、memory 或隐式当前
  日期；相同参数与相同 corpus version 必须得到相同排序和结果 hash。
- Article 与 Report 合并为统一 Word 资料集。
- 一篇文档最多分配一个主 Topic 和一个次 Topic；无法分类写入 `UNKNOWN`。
- Topic Code 是任务坐标，不是 \(\beta\)。Topic 可开放注册，\(\beta\) 必须由
  训练素材自发形成。
- 每篇 canonical 报告形成一个目标样本，不再合成周级目标。
- 目标样本只向生成网络暴露 Topic、as-of 和通用任务；目标标题、正文、摘要、
  别名和近重复全部隐藏。
- 输入窗口固定为目标发布时间前 30 个自然日。
- 首 Fold 固定按日历切分：2016-06-26～2021-03-31 为可更新训练期，
  2021-04-01～2021-06-30 为只读早停验证期，2021-07-01～2021-12-31 为
  完全未参与调参的历史测试期，2022 为封版推理期；不再按样本数重新寻找
  90/10 切点。
- TopicRegistry 的标签发现与语义合并只允许读取训练期；测试期、封版期及更晚
  年份的新标签不得进入 registry discovery。
- 首 Fold 的 Terra 物化范围截止 2022-12-31；2023 年及以后随年度
  walk-forward 产生新 `config_hash` 后再处理，禁止提前把未来折标签注入当前
  checkpoint。
- 本研究的年度 walk-forward 固定只封版 2022、2023、2024 三年；研究终点为
  `2025-01-01 00:00:00`（Asia/Shanghai 本地墙钟、右开），最后一个合法新闻
  查询截面为 `2024-12-31` 日终。供应商 2025+ 新闻权限不再属于本研究数据
  缺口，也不得把“研究到 2025 年”误写成“覆盖 2025 全年”。
- Harness 固定为两层、每层八个节点、全连接传递、固定 schema、固定工具权限和
  固定 readout。每层严格以 8 个 worker 同批启动八个节点；Layer 1 全部完成后
  才跨 barrier，把原问题与全部八个输出全连接给每个 Layer 2 节点。当前只训练
  16 个节点的 Prompt 描述（`trainable_context`）。
- Workspace 的八个稳定坐标不是域内角色，而是一个固定的通用认识论算子基：
  `boundary_ontology / epistemic_provenance / causal_counterfactual /
  dialectical_constraint / temporal_dynamics / system_hierarchy /
  falsification_residual / synthesis_decision`。对应的 Layer1/Layer2 节点共享逐字
  相同的算子语义；Layer1 对“问题+可见材料”作一阶变换，Layer2 对
  “同一问题+全部八个Layer1结果”作二阶变换。两层 learned rules 独立更新，
  但不得改变算子身份。
- 四个 \(\beta_h\) 不再由 Layer2 两两节点角色预定义。它们只在 train-only
  目标报告表征上以确定性球面聚类自发形成，表示当前训练域内四类潜在问题原型；
  不写人工名称，不等同 Topic Code，也不进入 Workspace Prompt。
- 每个 \(\alpha_h\) 由同一个四头稠密投影器读取全部八个 Layer2 行为向量：先
  计算 \(\beta_h\) 与八向量的余弦亲和度；对每个节点减去四头共同亲和度，再对
  每个 head 的八节点相对亲和度做总体 z-score；在节点轴 softmax 后，以单位
  \(\beta_h\) 为残差锚加上八节点稠密加权和，最后 L2 归一化。四头之间没有
  串行依赖；head 不是额外 LLM Agent，不把网络扩成 20 个节点。该归一化与残差
  系数均固定为 1，不进入温度或系数参数搜索。
- 训练损失固定
  \(L=L_{fit}+L_{residual}+L_{orth}\)，三项权重均为 1。
- 数据覆盖 20%、逻辑还原 30%、核心矛盾 50% 是独立业务评价器，不是训练损失
  权重。
- 16 个 Workspace 节点与冻结 decoder 默认使用
  `qodercli -m DeepSeek-V4-Flash`。
- `DeepSeek-V4-Pro`、`GLM-5.2`、`Kimi-K3` 只在 Flash 基线成立后进入有业务含义
  的模型消融。
- `qodercli 1.1.9` 没有公开采样 seed；v1 不虚构该能力。seed 只控制 β 聚类
  初始化、稳定顺序、tie-break、bootstrap 和 replay；不随机改写通用算子语义。
- 16 个 Workspace 节点固定启用两种只读工具：① Bash 只能查询运行器从四个
  matrix 编译出的当前样本 PIT 快照；② `search_market_news` MCP 只能查询
  严格早于 `target_asof` 的信息流。工具不自动调用、不形成 memory；每次调用的
  query/result hash、返回 document IDs、工具合同和快照 hash 必须进入 Trace。
- 一个 `config.yaml` 贯穿全部 Harness。配置变更生成新 `config_hash` 和新 run，
  不允许运行中静默热改封版模型。
- 完整 `config_hash` 始终标识一次 Harness run；只有确定性语料中间产物允许按
  明示的 `corpus_config_hash` 复用。复用门同时绑定源矩阵、TopicRegistry、
  Prompt、Schema 和校验代码 hash，任何会改变语义的键变化都强制重算。
- v1.3.0 只改变新闻接入，不改变 Terra 报告清洗/Topic/八段语义，因此
  `corpus_semantics_version` 保持 `1.2.0`；已完成的 436 条报告 staging 记录
  保持可重放，不因新闻从矩阵改为 MCP 而昂贵重算。
- 源语料的语义清洗、Topic/质量标注和目标八段 FeaturePack 抽取固定交给
  `codex / gpt-5.6-terra / reasoning_effort=xhigh`；Workspace 节点、decoder、
  optimizer 和 semantic judge 的既有模型分工不因此改变。
- Terra 清洗器只对确定性 `source_span_id` 输出 `keep/drop`、原因和标签，
  不自由改写正文。确定性程序按 `keep` span 原样重组 clean text，并拒绝未知、
  重复或未覆盖 span；任何 LLM 结果都先进入冻结 staging artifact，绝不写回
  `.data/raw`。
- 每条 staging 记录额外绑定清洗/八段 Prompt、JSON Schema 与确定性校验代码的
  `pipeline_contract_hash`；任一固件变化都禁止 resume 旧记录。
- 全量 staging 的少数失败样本只允许进入独立 recovery 旁路：模型抄错
  `source_span_id` 时，仅可依据唯一的五位序号把校验码纠正为输入中已经存在的
  完整 ID；正文、keep/drop 决策和 Topic 均不得改写。若八段抽取因原文只有工作
  清单、问题或导语而没有结论失败，必须再由 `gpt-5.6-terra/xhigh` 作独立质量
  裁决，只有裁决为 `insufficient/reject` 才可跳过 FeaturePack。所有 recovery
  记录必须同时保存原响应 hash、修复映射/裁决证据与独立
  `recovery_contract_hash`；其他错误继续 fail closed。
- 所有重型阶段受统一资源门控制：开始前检查系统可用内存与当前进程树 RSS；
  Terra 并发、matrix 构建和 embedding 选型按 config 的峰值预算运行。本地 CPU
  fallback 仍严格串行；正式 train-only 候选对比使用 `auto-compute:aliyuncs`
  连接两张 RTX PRO 5000 72GB，在两个隔离子进程中各常驻一个候选。调度器必须先
  读取实时空闲显存，将较大候选分配给余量较大的 GPU，并在扣除候选估算峰值后
  为每张卡保留至少 8 GiB；探针不可用、卡数不足或预算不足均 fail closed。
  每个子进程结束后释放模型；禁止用 OOM 重启代替资源治理。
- 云端 GPU 不训练或修改 embedding 权重。候选、精确 revision、798 条
  update-train-only 记录、两次重复、指标和胜者规则保持冻结；由于训练边界改变，
  选型输入身份必须按 v1.6.0 重新物化和核验，不能复用旧 892 条结果冒充新 run；
  选型以及后续正式
  初始化、loss、节点中心和评价所需的冻结向量生成统一在
  `auto-compute:aliyuncs` 的 RTX PRO 5000 执行面运行。正式 embedding 进程从
  GPU 0/1 中按实时空闲显存确定性选择一张卡，保持单模型常驻并至少预留 8 GiB；
  H20 不作为自动回退，CPU 只允许 fixture/selftest/parity，不得产生正式训练
  向量。云端必须固定 Python/torch/sentence-transformers/transformers 版本，
  并把 GPU UUID、驱动、CUDA、显存快照、输入 bundle hash 和向量结果 hash 写入
  manifest。
- `normalize_embeddings=true` 的最终合同作用于裁剪后的 1024 维向量：模型输出
  转为 float32 并完成 `truncate_dim` 后，再做一次确定性 L2 归一化；零范数、
  非有限值或归一化后单位范数校验失败均 fail closed。不能依赖不同模型内部
  “先归一化还是先裁剪”的实现顺序。
- Smartag 不做 LLM Topic 标注，也不使用供应商事件/地区标签压缩成少数
  Topic。供应商事件重要度只允许用于“无关键词重要新闻”的确定性排序证据；
  情绪、相关度、公司/人物等标签不成为训练标签、loss 或样本权重。新闻可见
  时间倒挂、业务时间缺失、同刻冲突等记录必须 quarantine。
- 四个报告矩阵进入节点前必须通过冻结 `ContextCompiler`：仅取目标主/次
  Topic、严格右开 30 日 PIT 窗口，四个 channel 使用完全相同的选择算法与
  相同 token 预算，并以四个时间带轮转保证近期与整月覆盖。新闻 MCP 不属于
  `ContextCompiler`，也不自动消耗这四个通道的预算。
- v1.4 已冻结工具策略并把 MCP 接入正式训练 Harness：可调用主体是全部 16 个
  Workspace 节点；每个节点每个样本最多一次本地查询、最多一次新闻查询；新闻
  查询可不发生，但一旦发生必须显式给出 `as_of/lookback_days`，且
  `resolved_as_of < target_asof`。Decoder、Optimizer、Evaluator 仍无这些工具。
- v1.4.1 将初始化门拆为纯粹的 `G0_INIT_TRAINABILITY`：它只验证确定性质量合同、
  16 节点存活、Layer1 稳定分工、四个 head 未坍缩、八个 Layer2 节点均具有
  严格为正的语义消融边际，以及 PromptPatch 能否机械地只修改目标节点的
  `trainable_context`。G0 不再要求未训练节点命中隐藏教师答案，也不要求四个
  head 在训练前已经满足严格的 \(\beta\) 正交置信区间。
- 教师目标原子覆盖、训练 loss/业务分改善、严格 \(\beta\) 低相关及 blind
  preference 全部后移到训练后的 checkpoint / historical-test 能力门；初始化
  PASS 只表示 workflow 具备可训练的非退化表示，不表示已具备专业研究能力。
- v1.4.1 不生成第三套 Prompt，也不把旧 v5 FAIL 改写为 PASS。首 Fold 固定沿用
  v5 的 Prompt/seed 家族，以新 `config_hash` 重新执行完整 Qoder probe 与 RTX
  PRO 5000 正式 embedding；旧 Trace 和只读消融只作为门控变更证据，不能冒充
  新版正式调用。若新的 G0 失败则直接 fail closed，不回退 v4、不继续造候选。
- 自然月内可用的唯一训练样本少于四篇时，仍逐篇完成 forward、loss、backward
  归因并封存 GradientBuffer，但状态固定为 `ATTRIBUTION_ONLY_NO_STEP`：不得生成
  PromptPatch、不得跨月补样、不得有放回抽样、不得执行 replay/acceptance 或
  optimizer step，月末 checkpoint hash 必须与月初完全一致。该月归因可以进入
  审计统计，但不得作为下一月的延迟梯度或接受证据。
- v1.4.2 把运行并发提升为架构合同而非吞吐建议：`layer_workers=8`、
  `head_parallel_count=4`。旧 v1.4.1 的 `workspace_workers=4` G0 中途产物只读
  保留并标记 superseded，不得跨新 config hash resume；Prompt/seed 家族、probe、
  数据、模型、工具、loss 和所有门限均不变。
- v1.5.0 废止 v5 的域内 capability anchors、Layer2 两节点/头绑定和
  `global_contrastive_sparse_capacity_projection` Prompt 家族。初始化 Prompt
  改由固定八算子基确定性生成；算子语义文本及后续 learned rules 都接受域内词汇
  禁入校验。四个 train-only \(\beta\) 原型只在 readout 层承担域内潜在问题分类，
  全部八个 Layer2 节点稠密连接到每个 head。该变化改变模型权重结构，v1.4.2
  已启动但未完成的 G0 节点输出全部 superseded；不得跨新 config hash resume。
- v1.5.1 对 v1.5.0 完成的正式 G0 作 fail-closed 修正：192/192 节点均成功，
  Layer1 分工、16 节点存活、八节点消融和机械 PromptPatch 全部通过，但旧
  `cosine → temperature=1 softmax → weighted sum` 的四头平均余弦距离仅
  `1.2633e-5`，最小值 `2.4967e-7 < 1e-6`，且权重归一化熵为 `0.99986`，证明
  四头 readout 退化为近似相同的八节点均值。用户以 A/A 冻结
  `relative-affinity + raw-beta-residual`：按节点剔除四头共有亲和度、按 head 在
  节点轴总体标准化、softmax 后加单位 train-only β 残差锚。该方案在同一只读
  G0 向量上得到 head 最小/平均距离 `0.01154/0.07013`、between 95% 下界
  `0.06205 > within 95% 上界 0.02977`、权重熵 `0.78215`、最弱节点消融边际
  `0.000130 > 1e-6`；没有调温度或搜索自由系数。旧 G0 报告保持 FAIL，完整
  config identity 升级后重跑全部 Qoder Trace 与 RTX 正式向量。
- v1.6.0 不改变单个自然月内部的
  `forward → loss.backward → replay → PromptPatch → acceptance → checkpoint`
  主链，而是在月循环外增加 epoch 与早停。每个 epoch 都从当前最佳已接受
  epoch checkpoint 出发，按自然月顺序重放 798 篇训练样本；epoch 候选只在
  2021Q2 的 94 篇只读样本上与当前最佳状态做同样本、三重复、配对 bootstrap
  比较。只有 `ACCEPTED` 才替换 best 并将 patience 清零；`REJECTED` 或
  `INCONCLUSIVE` 均回滚 best、patience 加一，连续三次即停止并恢复 best。
  2021Q2 不产生 gradient、patch 或 Context 更新；2021H2 仍只用于年度最终门。
- one-pass 只作为诊断 baseline，不再是正式训练终点。为提高每次月度 step 的
  有效学习率而不改变流程，只对含 unsupported/missing/duplicate 等 actionable
  事件的节点提 patch；positive match 仅作为“不得破坏”的约束。GradientSummary
  必须保留事件频次、actionable 数量和正向约束数量。多个单 patch 通过但全集
  联合失败时，按个体配对损失与 node_id 的稳定顺序逐个移除最弱 patch，直到
  找到通过的最大可接受子集；不得直接退化为只留单个最佳 patch。
- 早停 `patience=3` 是用户冻结参数。`safety_max_epochs=20` 仅是防止失控调用的
  工程上限，不构成可接受的训练停止条件；若到达上限但尚未触发早停，则返回
  `AWAITING_MAX_EPOCH_ALIGNMENT`，不得封版年度 checkpoint。每月、每 epoch 的
  state/best/patience/游标和待生成 embedding 阶段均原子 resume。
- v1.6.1 的错误反馈只传递错误**结构**，不传递触发错误的业务值。除禁止上一轮
  失败 payload、工具正文、target 与隐藏材料外，validator message 中出现的任意
  source/document 标识符、URL、文件路径与长摘要 hash 都必须先替换为固定占位符，
  再执行字符截断。脱敏规则和占位符属于冻结 runtime/config identity；反馈审计
  只能证明“哪类合同失败”，不能成为下一次 activation 偷渡不可见证据的通道。
- v1.6.1-p3 把供应商传输故障与模型/Schema/PIT/引用/工具错误分开：只有
  `type=result + subtype=error_during_execution + is_error=true + result为空 +
  input/output tokens均为0 + 无permission denial + 冻结网络错误签名` 同时满足，
  才记为 `provider_transient_error`。该次 activation 正常消耗一次尝试，但节点
  不得继续内部重试；同批八节点结束后整个 run 打开 circuit，保留已成功节点并
  返回 `AWAITING_PROVIDER_RECOVERY`。普通 envelope、payload、工具或权限错误仍按
  原 previous-error 协议继续，不得借 circuit 逃避质量门。
- circuit 打开后，任何正式节点/decoder 都不得启动新 activation。恢复必须重新
  显式运行同 config/model/tool identity 的五例 canary，并且 5/5 PASS 的 manifest
  写入时点严格晚于 circuit 打开时点；旧 canary 不能关闭 circuit。恢复只关闭
  供应商运行门，不返还已经正常发生的 p3 尝试，也不改变 Prompt、样本、工具或
  checkpoint。
- 用户明确选择“熔断，但不从头跑、不抛弃已有结果”。因此 p2→p3 只允许一次性、
  fail-closed 的 `verified_runtime_control_only` 迁移：p2 已成功的 82 个节点结果
  必须逐项验证源 ledger/resume hash、重建后的源 request hash、system/node Prompt、
  bundle/parent、模型/CLI/工具合同和当前 validator 后，才以**来源引用**进入 p3；
  旧 attempt 不改号、不复制成 p3 attempt，旧文件保持只读。六个无成功结果且以
  连续零 token 供应商错误耗尽的 ledger 只作为 `legacy_outage_attempts` 保留，
  不复用结果；由于 p2 尚无 circuit，它们获得一个显式的新 p3 尝试段，旧尝试仍
  计入成本/审计但不占新段的 12 次预算。任何非白名单差异、数量不符或验证失败
  都拒绝迁移，而不是退化为整批重跑。
- p2 已完成的正式 embedding 向量同样只按确定性语义复用：目标 config 删除唯一
  新增的 circuit/migration 控制块后必须逐字回到 p2 config hash，且 dataset、模型、
  revision、维度、text hash、向量文件 hash、单位范数与结果 manifest 全部匹配。
  复用只建立 lineage/index，不复制或重算 25,992 条向量；后续尚不存在的 G0 行为
  向量仍按 p3 正常生成。
- 不在本阶段构建 plugin；研究继续落在本目录。

### 1.3 科学问题与假设

主假设：

\[
\mathbb{E}[L(F(X;C_{trained},\omega),Y)]
<
\mathbb{E}[L(F(X;C_{init},\omega),Y)]
\]

其中 \(C\) 是 16 个节点的 Context checkpoint，\(\omega\) 是不可控的 LLM
采样噪声。假设只在严格相同数据、Harness、评价器和封版协议下成立。

三个必要对照：

1. `B0_SINGLE_AGENT`：单 Agent 使用相同资料和任务。
2. `B1_INIT_2X8`：未经 backward 的初始化 2×8 网络。
3. `M1_TRAINED_2X8`：完成 Context backward 的 2×8 网络。

业务解释：

- `B0 → B1` 衡量分层并行容量增益。
- `B1 → M1` 衡量上下文学习增益。

本课题的哲学逻辑固定为：网络不是对某一篇报告答案的记忆器，而是
**Workflow 学习能力的工程抽象**。Workspace 层只编码可迁移的认识论操作：如何
界定对象、区分证据与推断、建立因果、处理对立约束、重建变化、连接层级、主动
证伪并形成最小充分综合。它不预先知道训练域的分类，也不在 Prompt 中写入任何
域内角色。四个 \(\beta\) 才是 train-only 目标素材自发形成的域内潜在问题原型；
四个 \(\alpha\) 是同一套通用算子面对当前问题后，经 \(\beta\) 稠密投影形成的
具体结论坐标。残差 \(r\) 是当前通用机制与域内投影仍不能解释的目标信息；loss
是“老师”，PromptOptimizer 把老师的纠错转换成最小且仍保持通用性的 Prompt
描述更新。

“解决任何问题的机制”在本研究中表示 **Prompt 语义的域无关性**，不是宣称已经
测得任意领域通用智能。实证数据仍是本 SPEC 冻结的报告域；是否跨域泛化必须由
未来独立数据与封版实验验证，不能由 Prompt 文案自证。

与标准量化矩阵的业务类比固定为：

- `topic_code` 对应资产代码轴；它是横截面上的研究对象。
- `document_id` 对应市场行情/事件观测身份；它是在某个 PIT 时点可见的一条状态。
- `title/body/summary/reference` 对应四个同构特征通道；它们只改变
  单元格内容，不改变 index、columns 或取数函数。

新闻不再参与这一类比：它是可检索的外部市场状态，不是 `topic_code` 横截面
上的固定特征。`news_id` 是工具侧事件身份，不对应资产代码，也不展开为 Topic
列。

因此标题矩阵没有独立字段参数、专用检索路径或默认专项消融；任何矩阵消融都
必须先提出“该信息通道导致哪类可观察错误”的业务假设。

不设置默认 BM25/dense 组合网格、标题组合网格或 K 网格。矩阵消融只有在出现
明确故障假设时才启动。

### 1.4 研究边界

本期包含：

- 四个同构 PIT 报告矩阵及 Topic/document registry。
- 一个不含 Topic 的 Smartag PIT 检索语料、确定性检索适配器和无状态 MCP。
- Terra xhigh 源语料清洗/标注 staging、确定性 span 回放和失败审计。
- 金融报告八段目标、结构化 FeaturePack 与证据引用。
- 固定 2×8 Harness、PromptInitializer、PromptOptimizer 与 checkpoint。
- 16节点样本级只读Bash和严格PIT新闻MCP接入、调用预算与审计回放。
- 随机节点的配对重放、bootstrap 接受门与模型漂移 canary。
- 2016-06-26 起的历史训练/测试和 2022 年封版推理。
- Flash 基线成立后的受控模型消融。

本期不包含：

- 不训练或微调 LLM 权重。
- 不训练 Harness 拓扑、节点数、工具权限/预算或独立路由器；节点在冻结工具集合
  内是否查询属于Prompt控制的普通行为。
- 不自动注入生产反馈或 memory。
- 不把图片转为训练语义。
- 不创建可交易 factor score。
- 不构建新 plugin。
- 四矩阵、冻结 embedding、ContextCompiler 与 readiness 未全部通过前不发布
  正式模型结论。
- 新闻仍不自动注入 Context；只有 v1.4.1 tool canary 与 G0 通过后才允许正式训练
  节点按需调用。

### 1.5 依赖与历史资料

| 依赖 | 内容 | 影响章节 | 状态 |
|---|---|---|---|
| [[SPEC_v0.58.0|旧版 SPEC]] | MAC 数据血缘、文本恢复、八段 FeaturePack、历史实验 | SPEC.4/5/8/9 | 已读；仅引用有效事实 |
| [[ALIGN_REPORT_v0.58.0|旧版 ALIGN]] | 数据恢复与历史实验实证 | SPEC.5/8 | 已读；不继承 v0 能力结论 |
| [[MAC库核心数据表以及其相应关系|MAC 关系文档]] | Article/Report/Topic 跨表事实 | SPEC.5 | 已读；CP1 继续作为源关系事实 |
| `qodercli --help/--list-models` | CLI 能力与可用模型 | SPEC.3/4/7 | 1.1.9 已现场验证 |

#### 用户需求材料锚点

本项目是自研协议而非单篇研报复现，没有可引用的研报页码。为避免伪造页码，
以下 `p1/p2/p3` 明确表示三份用户附件 `pasted-text-1/2/3` 的材料编号：

- p1 (§2 同构逻辑矩阵，p1=附件 pasted-text-1): 四个资料 matrix 使用相同
  `(ann_date,biz_date,document_id) × topic_code` 结构，只改变单元格内容。
- p2 (§3 固定 2×8 Context 网络，p2=附件 pasted-text-2): 深度学习阶段固定
  Harness，只训练 16 个节点上下文，并以 `zero_grad/backward/step` 更新。
- p3 (§随机上下文网络，p3=附件 pasted-text-3): LLM 节点按随机程序处理，
  科学性建立在协议、checkpoint 和能力分布复现，而非逐 token 相同。
- p4 (§v1.4增量决定，p4=2026-08-01当前对话): 上一年度 accepted checkpoint
  热启动；2×8节点固定、α/β头均为4、每头2节点；backward只优化Prompt描述；
  16节点Prompt同时说明本地data Bash与新闻MCP并由Qoder实际接入。
- p5 (§v1.4.1 A/A决定，p5=2026-08-02当前对话): 初始化可训练性门与训练后能力
  门拆分；自然月唯一样本少于4篇时只做归因、不做PromptPatch/replay/optimizer
  step，checkpoint保持不变。
- p6 (§v1.4.2并行决定，p6=2026-08-02当前对话): 每层八个 Agent 必须同批并行；
  Layer1 完整结果全连接到每个 Layer2 节点；四个 alpha/beta head 以无串行依赖的
  单批向量化方式并行计算。
- p7 (§v1.5.0通用算子决定，p7=2026-08-02当前对话): Workspace Prompt 必须抽象
  为可处理任何问题的高阶哲学机制，不得以流动性、估值、市场、资产等域内词汇
  定义节点；Layer1/Layer2 对应节点语义相同，Layer2 的输入额外包含原问题与全部
  Layer1 全连接结果；具体训练域的问题分类只在四个 β 头中自发形成。
- p8 (§v1.5.1 A/A决定，p8=2026-08-02当前对话): v1.5.0 正式 G0 只因四头
  readout 结构性坍缩失败；采用相对亲和度标准化与单位原始 β 残差锚，不以调低
  temperature 或门限通过测试；升级完整 config identity 并重跑，不复用旧 Qoder
  Trace 冒充新实验。
- p9 (§v1.6.0 A/A决定，p9=2026-08-02当前对话): 2021Q2 从 Prompt 更新数据中
  划为只读早停验证集，2016-06-26～2021Q1 进行多 epoch 月度训练，连续三次
  epoch 未获验证集接受即恢复 best 并早停；2021H2 与 2022 的隔离级别不变。
  同时在不改变月度主链的前提下，去除 positive-only 无效 patch，并以确定性
  联合子集回退替代“联合失败只留一个”的学习吞吐瓶颈。

### 1.6 暂停与废弃

- **暂停推进**: 否；用户明确批准 v1.6.0 的通用八算子、两层同构语义、β层域内
  分类与八节点逐层并行合同，并延续 v1.4.1
  的门控拆分与稀疏月策略，允许
  从训练前 checkpoint 推进到首个 `annual_accepted/serving_year=2022`
  checkpoint，并完成 2022 全年未见资料推理、统计与 align。运行仍须先通过
  新版 `G0_INIT_TRAINABILITY`，且不得读取 early-stop validation、historical
  test 或 2022 来修补初始化。
- **正式训练阻塞**: 是（仅剩 p3 config canary/readiness、p2验证迁移与新版 G0）；2,594 篇首 Fold 报告、
  4 个 Topic 列的四矩阵、DocumentRegistry、798/94/150/672 split 与 train-only
  embedding 胜者均已冻结。v4/v5 原 specialization FAIL、v1.4.2、v1.5.1 已启动的 G0
  均保持只读历史事实；p3 保持通用算子 Prompt/seed 语义，以相对亲和度+
  单位β残差稠密投影和相同 798 篇训练身份续完 G0。已验证的 p2 成功节点与正式
  向量按本版一次性迁移，不重头调用；迁移或 G0 未通过时恢复为运行态
  blocker，不得降低阈值、回退旧 Prompt 家族或
  查看 blind 数据调门。
- **下游执行面**: 已完成 `historical_test → seal → sealed_inference → evaluate →
  align` 的可恢复接线与根目录回归测试。历史测试固定在全部 150 篇
  `historical_test` 上，对初始化态和训练态各做 3 次同样本配对比较；只有
  `ACCEPTED` 才能写入 `annual_accepted/serving_year=2022`。2022 的 672 篇
  sealed 样本按月逐篇推理，显式 `allow_backward=false`，并统计 overall、月份和
  primary Topic 三个截面；最终固定返回 `AWAITING_POST_2022_ALIGNMENT`，且
  `next_fold_started=false`。这只是工程 readiness，不是实验结果：由于上述
  截至 v1.4.1 开跑前，`historical_test` 与 2022 样本实际消费数仍为 0。
- **强制停止点**: 完成 2022 inference statistics 与 align 后返回
  `AWAITING_POST_2022_ALIGNMENT`；在用户共同审阅前，不启动 2023 Fold、不做
  模型消融、不调整 Prompt/头数/工具合同。
- **工具授权**: 全部 16 个 Workspace 节点可使用受控本地 Bash 与新闻 MCP；
  旧版“仅研究员/主 Agent 可用、Workspace tools=[]”合同由 v1.4 明确废止。
- **是否废弃**: 否。
- **废弃原因**: —。

### 1.7 版本记录

| 版本 | 日期 | 变更 |
|---|---|---|
| `v1.6.1-p3` | 2026-08-03 | p2 G0 已完成 82 个成功节点，但供应商短时网络故障使另 6 个节点在旧循环中机械耗尽 12 次；随后同身份 canary 5/5 PASS，证明是瞬态 provider outage 而非模型或合同失效。用户选择 A 且明确“不从头跑、不抛弃已有结果”：新增严格零 payload/零 token 供应商错误分类、单次即 run-wide circuit、`AWAITING_PROVIDER_RECOVERY`、恢复后新 canary 5/5 门；普通模型/Schema/PIT/工具错误语义不变。以一次性可审计迁移复用 82 个已验证成功结果和 p2 的 25,992 条正式向量；六个 legacy outage ledger 原样保留并开启新的 p3 attempt segment，禁止伪造、覆写或把旧失败宣称为成功。p3 随后完成余下 110 个 live 节点和 208 条行为向量，192/192 节点及全部 `G0_INIT_TRAINABILITY.v3` 门通过。首次进入训练时发现根 `.resume` 仍保存 v1.6.0 已完成的 2016-06 稀疏月；该月只有 1 篇、严格低于冻结 replay 下限 4，且源 resume、batch、attribution 证明 PromptPatch/replay/optimizer/context update 全为零。用户再次选择 A：新增一次性 `verified_structural_noop_prefix_reuse`，逐项核验精确源身份、源文件 hash、当前月序列/文档集合与当前初始 Prompt/β 投影后，只把游标推进至 2016-07；源 resume 与归因产物永久保留在迁移归档，旧梯度不进入当前 GradientBuffer，旧模型 forward 不冒充当前模型训练结果。该迁移是已有确定性 no-op 的控制面重锚，不改变 config、模型、Prompt、loss 或训练算法。2016-07 首批 Trace 完成后回放门又捕获 Python `tuple` 经 JSON 序列化成为 `list` 的表示差异；PIT bundle hash 与完整 canonical JSON 内容 hash 均相同。回放比较因此固定为“完整 bundle payload canonical hash 相等”，不再使用 dataclass 容器类型相等；任一实际字段、顺序或值变化仍 fail closed，既有 Trace 原样复用。 |
| `v1.6.1-p2` | 2026-08-02 | 首轮 v1.6.1 G0 检出 validator message 原样包含 `source:namespace:type:id` 形式的不可见 document_id，证明“禁失败 payload”还必须覆盖错误字符串内的业务值；该部分运行已安全中断并标记 diagnostic/superseded。runtime p2 在生成反馈前确定性替换 source/document ID、URL、路径和长 hash，并把脱敏策略加入 config/runtime identity；不改变错误类别、重试次数、validator、数据、Prompt、模型或 `spec_version=1.6.1`。新身份必须重跑 canary、正式初始化向量与 G0。 |
| `v1.6.1` | 2026-08-02 | 首次 v1.6.0 正式训练在完成 2016-06 的 `ATTRIBUTION_ONLY_NO_STEP` 后进入 2016-07，真实运行暴露“完整 activation 重试输入逐字相同”的 G0 覆盖缺口：安全中断前 56 个节点 sidecar 已占用 101 次尝试，54 个节点成功；失败状态含 payload schema、工具审计和 envelope 错误，少数节点耗费 8～10 次才成功，另两节点仍未完成。该行为把有限重试预算退化为无方向随机重采样。v1.6.1 保持 `max_attempts=12`、2×8/4头、Prompt/seed、数据 split、等权 loss、模型与全部安全门不变；从第二次 activation 起，仅向新无状态会话附加“紧邻上一尝试”的确定性错误反馈，包含上一尝试序号、失败类别和截断校验错误。禁止携带失败 payload、工具结果正文、target 或隐藏数据；每次尝试工具状态重新置空，完整替换响应仍须重新通过 schema/PIT/引用/工具/envelope 校验，绝不自动修 JSON 或放宽门槛。反馈及来源写入原子 attempt ledger 并参与 runtime/config identity。初始化门升级为 `G0_INIT_TRAINABILITY.v3`，新增重试可恢复性审计；旧 v1.6.0 G0 与训练运行保持只读且不得跨身份 resume。用户以 A/A 保持 2021Q2 early-stop-only 与 2021H2 historical-test-only 协议。 |
| `v1.6.0` | 2026-08-02 | 用户以 A/A 冻结多 epoch 协议：2016-06-26～2021-03-31 的 798 篇报告才允许 backward/Prompt 更新；2021Q2 的 94 篇报告改为只读 early-stop validation；2021H2 的 150 篇仍为完全未参与调参的年度历史测试，2022 的 672 篇继续封存。每个 epoch 从当前 best accepted epoch state 出发，内部仍逐自然月执行既有 forward/backward/replay/patch/acceptance；epoch 候选在固定 Q2 上相对 best 做三重复配对 bootstrap，只有 ACCEPTED 才更新 best，连续三次未改善即早停并恢复 best。增加事件频次保真的 actionable-gradient 过滤和确定性联合 patch 子集回退，删除 positive-only patch 与“全集失败只留一个”的学习吞吐损失；不放宽等权 loss、分项零退化、4 medoids、稀疏月或 PIT 门。20 epoch 只作 fail-closed 算力保险，不替代早停。split 改变 dataset/config identity，v1.5.1 未完成正式 G0 停止且只作诊断，新 run 必须重建 registry、train-only embedding、初始化、G0 与全部下游产物。 |
| `v1.5.1` | 2026-08-02 | 用户以 A/A 批准修正 v1.5.0 正式 G0 唯一失败项。192/192 节点成功，Layer1 稳定分工、16节点存活、八节点消融和PromptPatch均通过；但旧四头投影的最小余弦距离仅`2.4967e-7`且权重熵`0.99986`，证明temperature=1下四头近似相同均值。新 readout 固定执行`cosine → 按节点减四头均值 → 按head在节点轴总体z-score → softmax → 单位β残差+节点加权和 → L2`；不搜索temperature/残差系数，标准化退化即fail closed。只读反事实在原G0向量上同时通过head非坍缩、between-vs-within诊断和八节点消融。β仍由train-only目标表征形成，八算子Prompt、seed、2×8并发、数据、工具、loss与年度边界不变；旧G0保持FAIL，以新config identity重跑全部Qoder Trace与RTX向量。 |
| `v1.5.0` | 2026-08-02 | 用户否决 v1.4.2 的域内 Prompt 语义并以 A/A 冻结新权重结构：Workspace 改为固定八个通用认识论算子；Layer1/Layer2 对应节点共享逐字相同的算子核心，Layer1 输入问题+可见材料，Layer2 输入同一问题+完整八个 Layer1 输出；Prompt 初始化与后续 patch 禁止域内角色词。四个 β 头改为 train-only 目标表征自发形成的潜在问题原型，不写人工名称；每个 head 稠密读取全部八个 Layer2 行为向量，以余弦亲和度、节点轴 softmax 和矩阵乘法单批并行生成四个 α。旧两节点/头绑定、域内 capability anchors、v5 Prompt 家族及已启动未完成的 v1.4.2 G0 全部 superseded；数据、2×8逐层八并行、工具、loss、Flash底模、年度边界与2022后停止点不变。首次 v1.5 G0 暴露两项实现未兑现既有合同：8 并发下 Qoder 首包超时未在模型请求层重试，且通用 `Bash` 白名单允许节点执行 canonical 查询之外的命令；该批部分 Trace 按协议污染整体 superseded。修正只把既有约束机械化：清空隐式 settings sources、把两个 allow rule 合并到单个 CLI 参数、用样本 workspace 内临时 Qoder runtime plugin 可靠加载精确 Bash PreToolUse 守卫、逐调用守卫账本、一次无 payload 模型请求重试，以及跨进程原子尝试账本；临时 plugin 只承载运行时安全 hook，不安装、不进入 AQH plugin 体系、不改变 Harness 拓扑。新 guard 通过 5/5 真实 canary 后，首个干净 G0 又确认模型会把 Bash 当作 JSON 构造/校验器、重复 canonical 查询，或把 `layer_id` 改成字符串并增加 placeholder/`claim` 等 schema 字段；守卫与 validator 均按预期拒绝，Layer1 未跨 barrier。第二次修正仅把已有 immutable contract 写得无歧义：Bash 绝不能用于最终 JSON、不得重复调用，工具参数字符串逐字保留，顶层与原子键集合穷尽且类型不可改，并要求直接返回最小充分 JSON；仍不增加重试预算、不改变数据、通用算子、β、loss、样本或 embedding 语义，故保持同一 config/spec identity。第三次干净 G0 在24个已启动节点中有23个最终成功，但31次调用含8次可重试协议失败，固定2次上限使 node08 耗尽并按设计 fail closed。该结果只使用 train-only probe，触发 §3 允许的工程初值校准：Workspace activation 上限改为12，所有失败仍完整入账且最终门不放宽；同时把单会话首包 `max_model_request_retries=1` 从 activation 上限解耦，避免错误放大内部传输重试。该改动生成新 config/runtime identity，旧部分 G0 不跨身份复用 |
| `v1.4.2` | 2026-08-02 | 用户把并发提升为 Harness 架构合同：Layer1 八个 Agent 同批并行，完整八输出经 barrier 全连接到 Layer2 的每个节点，Layer2 八个 Agent 同批并行；四个 α/β head 以单个四头向量 batch 并行、无 head 间串行依赖，且不新增 Agent。`workspace_workers` 从4固定为8，增加可审计的 `barrier_parallel/full_connection/vectorized_parallel_batch` config 键；因此停止并废弃未完成的 v1.4.1/4-worker G0 运行身份，以新 config hash 从 G0 重启。Prompt/seed家族、数据、模型、工具、loss、门限与2022后停止点均不变；2022后 Codex 消融候选继续保留 |
| `v1.4.1` | 2026-08-02 | 用户以 A/A 批准重启首 Fold：把初始化 specialization 混合门拆为纯 `G0_INIT_TRAINABILITY`（确定性质量、节点存活、Layer1 稳定分工、四头非坍缩、八个 Layer2 节点正语义消融边际、PromptPatch 机械可训练），教师目标覆盖、严格β正交及能力改善后移到训练后 checkpoint/historical-test 门；不新增第三 Prompt 候选、不改判旧 v5 FAIL，沿用 v5 Prompt/seed 家族并以新 config hash 重跑正式 probe；自然月唯一样本少于4篇时只做 forward/loss/backward 归因并封存 `ATTRIBUTION_ONLY_NO_STEP`，禁止 patch、跨月补样、有放回抽样、replay、acceptance 和 optimizer step，checkpoint 保持不变；2022 后“激活函数/节点模型”消融候选追加 `codex -m gpt-5.6-sol --config reasoning-effort=high`，但在 2022 对齐批准前不写入当前运行态 config、不改变首 Fold identity |
| `v1.4.0` | 2026-08-01 | 用户授权从训练前 checkpoint 推进至首个 2022 年度 accepted checkpoint 和 2022 全年未见资料统计后停止；固定 2×8 节点但把 Layer2 映射为 4 个α/β头×每头2个互补节点；年度 Fold 热启动上一年度 accepted Prompt checkpoint；backward 唯一更新对象仍是 Prompt 描述；初始化与每次 patch 用固定探针的行为输出而非 Prompt embedding 执行低相关/互补/随机噪声硬门；16个Workspace节点提示词和Qoder运行时同时接入样本级只读Bash与严格早于target_asof的新闻MCP，完整封存query/result audit；`corpus_semantics_version=1.2.0` 不变，既有Terra staging与四矩阵可复用 |
| `v1.3.6` | 2026-08-01 | 用户确认没有 2025+ 新闻权限并把本研究终点冻结为 2025-01-01 00:00:00（右开）：年度 walk-forward 只封版 2022/2023/2024，最后合法新闻截面为 2024-12-31 日终；RiceQuant 2024-07～12 因而完整覆盖最后封版年，2025+ 仍保留为供应商授权事实但不再是项目 blocker；MCP 对越过研究终点的 as_of fail closed；正式 Context 训练仍按原授权停止，`corpus_semantics_version=1.2.0` 不变 |
| `v1.3.5` | 2026-08-01 | 在不改变新闻被动 MCP、四报告矩阵或训练 Harness 的前提下，用既有 `news.get_stock_news` 月分区管线补齐 Smartag 未交付的 2024-07：新增 241,276 个 raw 股票-新闻关联，209 条时间倒挂隔离，聚合后新增 193,683 篇可检索新闻；API adapter 现连续覆盖 2024-07～12，跨源联合覆盖只剩 2023-01-01～30 与 2025+ 缺口；五账号实时探针再次确认 2024-12-31 可读、2025-01-02 与 2026-07-31 均 `PermissionDenied`；正式训练继续停止，`corpus_semantics_version=1.2.0` 不变 |
| `v1.3.4` | 2026-08-01 | 用户冻结后续正式 embedding 到阿里云 RTX PRO 5000 CUDA 执行面：单个冻结 Qwen3 模型进程从 GPU 0/1 按空闲显存选卡，H20 不自动回退，CPU 仅用于 fixture/selftest/parity；Smartag 24 个后续 TAR 已完整导入，整包语义完全相同的重复交付确定性保留一份，只有去除完全重复后仍存在的同刻不同语义版本才 quarantine；覆盖改以 `news_ts` 为真值并显式保留 2023-01-01～30、2024-07 缺口；不改变 embedding 模型/revision、向量语义、四报告矩阵、ContextCompiler 或 `corpus_semantics_version=1.2.0`，正式训练继续阻塞 |
| `v1.3.3` | 2026-08-01 | 冻结 RTX PRO 5000 train-only 选型结果：Qwen3-Embedding-0.6B 胜出，selection hash=`043db98e…e065`，两候选重复差异均为0；同时把 `cn_cs_news_sentiment` 定义为 2024-08 起的第二个无 Topic 新闻 source adapter，按月增量接续 Smartag；API 新闻按 `news_id` 聚合股票关联并以关联股票数提供无情绪、无 Topic 的市场广度排序证据；本地 5 个账号均受 2024-12-31 授权上限约束，2025+ 显式保持缺口；不改变四报告矩阵、ContextCompiler 或 `corpus_semantics_version=1.2.0`，正式训练继续阻塞 |
| `v1.3.2` | 2026-08-01 | 将 train-only embedding 选型从本地全局串行改为阿里云 RTX PRO 5000 双进程隔离对比；增加 GPU 实时显存门、动态卡分配、8 GiB 卡级保留、冻结 CUDA 运行时与可回收 bundle/result manifest；云端 smoke 进一步把最终向量合同明确为裁剪后 deterministic L2，消除候选内部归一化顺序差异；候选、892 条 train-only 样本、两次重复、指标、胜者规则及生产 CPU provider 不变，不改变 `corpus_semantics_version=1.2.0` |
| `v1.3.1` | 2026-08-01 | 恢复训练前建设；新增 typed staging recovery（唯一序号 span ID 纠正、Terra 独立质量裁决、独立 recovery hash）与运行时内存硬门；embedding 候选固定串行加载/显式释放，禁止多个模型同时常驻；不改变 `corpus_semantics_version=1.2.0`，已通过 staging 可安全复用 |
| `v1.3.0` | 2026-07-31 | 将新闻从第五个主动训练矩阵移除；取消 Smartag Topic 路由与冷启动注入；新增无 Topic、无会话状态的 PIT 新闻检索语料和 MCP 合同，支持 `as_of + lookback_days + optional keywords`，无关键词时返回确定性重要新闻；同日完成 1,712.5 万条 corpus、适配器、MCP 与 CP1M 验收；正式训练与 Terra staging 继续暂停 |
| `v1.2.0` | 2026-07-31 | 接入米筐 Smartag 单一标题+摘要市场通道及 A/U/D PIT 回放；审计修复 TopicRegistry 前视泄漏；冻结 2021H1 训练/2021H2 测试/2022 封版；增加 scoped corpus cache、train-only embedding 选型、供应商事件/地区确定性新闻路由，以及五通道同算法等额预算 ContextCompiler |
| `v1.1.0` | 2026-07-31 | 用户批准 pre-news 工程施工；旧 exploration 按 v0.58.0 封存；源语料清洗、Topic/质量标注和目标 FeaturePack 固定由 Codex Terra xhigh 完成，并以 source-span extractive gate 防止生成式正文污染 |
| `v1.0.0` | 2026-07-31 | 从零重建为五矩阵、固定2×8、等权loss、单一config、Qoder Flash与分布复现的随机上下文网络协议；v0.58.0整体冻结 |

## 2 经济逻辑

### 2.1 专业能力的定义

Agent 的专业能力不是“记住更多句子”，而是同时具备：

1. **视野**：能从历史资料和市场文本中覆盖重要数据与观察维度。
2. **逻辑**：能把数据组织为方向正确、条件完整的因果链。
3. **核心矛盾**：能识别当前真正约束市场定价的主导力量，而不是罗列现象。
4. **迁移**：能把跨 Topic 的研究方法复用到没有见过的任务。
5. **纠偏**：能把错误定位到节点行为，并通过上下文 patch 降低未来同类错误。

### 2.2 AI for Science 到 AI for Work 的映射

| 深度学习对象 | v1 Agent 对象 |
|---|---|
| 数据集 \(X,Y\) | 四个 PIT 报告矩阵与目标八段 FeaturePack |
| 网络 architecture | 固定 2×8 Harness |
| 权重 | 节点 `trainable_context` |
| 非线性神经元 | 隔离的 LLM 节点调用 |
| activation/hidden state | 样本级临时 workspace |
| forward | 16 节点调用 + 固定 readout |
| loss | fit + residual + orth |
| gradient | 可审计 `PromptGradient` |
| optimizer | 最小原子 `PromptPatch` + replay 接受门 |
| checkpoint | 16 节点 Prompt Context、4头映射、行为中心、图和协议 manifest |

该映射是工程抽象，不声称离散 PromptPatch 等同于可微梯度。

### 2.3 随机神经元

LLM 节点定义为：

\[
h \sim p(h\mid x,\text{prompt},\text{model})
\]

而不是确定性 \(h=f(x)\)。可以忽略措辞、段落顺序和不改变结论的局部推理差异；
不能忽略方向、主矛盾、因果链、严重错误和节点专业化的不稳定。

科学性采用三层复现：

1. 协议复现：数据、PIT、模型、Prompt、拓扑、配置和输入可追溯。
2. Checkpoint 复现：16 个节点 Context 文件与 hash 完全一致。
3. 分布复现：平均 loss、方差、盲选胜率和尾部失败率可重复测量。

不要求逐 token 复现。

### 2.4 \(\alpha/\beta/r\) 经济含义

对目标报告 \(j\)：

\[
X_j=
\{M_{title},M_{body},M_{summary},M_{reference}\}
_{[t_j-30d,t_j)}
\]

\[
u^{(1)}_{j,i}\sim p(u\mid q_j,X_j,C^{(1)}_i,m,\omega),\qquad
u^{(2)}_{j,i}\sim p(u\mid q_j,u^{(1)}_{j,1:8},C^{(2)}_i,m,\omega),
\quad i=1,\ldots,8
\]

\[
s_{j,h,i}=\cos(\beta_h,e(u^{(2)}_{j,i})),\qquad
r_{j,h,i}=s_{j,h,i}-\frac{1}{4}\sum_{g=1}^{4}s_{j,g,i},
\]

\[
z_{j,h,i}=\frac{r_{j,h,i}-\operatorname{mean}_{k}(r_{j,h,k})}
{\operatorname{std}_{k,ddof=0}(r_{j,h,k})},\qquad
w_{j,h,:}=\operatorname{softmax}_i(z_{j,h,:}),
\]

\[
\alpha_{j,h}=\operatorname{norm}\!\left(\beta_h+\sum_{i=1}^{8}
w_{j,h,i}e(u^{(2)}_{j,i})\right),\qquad
\hat y_j=R(\alpha_{j,1},\ldots,\alpha_{j,4}),\qquad
r_j=y_j-\hat y_j
\]

- \(u^{(1)}_{j,i}\)：第 \(i\) 个通用算子对“问题+可见材料”的一阶贡献。
- \(u^{(2)}_{j,i}\)：同一算子对“同一问题+完整八个一阶贡献”的二阶贡献。
- \(\beta_h\)：train-only 目标报告表征经固定 seed 球面聚类得到的第 \(h\) 个
  域内潜在问题原型；不写人工名称、不进入节点 Prompt、不等同 Topic Code。
- \(r_{j,h,i}\)：第 \(i\) 个节点对 head \(h\) 的相对亲和度；先减去该节点对
  四头的共有亲和度，防止所有 β 同时偏好同一批节点。
- \(z_{j,h,i}\)：每个 head 在可见节点轴上的总体 z-score；若标准差退化则
  fail closed，不回退均匀权重。
- \(w_{j,h,i}\)：第 \(h\) 个潜在问题原型对第 \(i\) 个通用算子当前贡献的稠密
  相对亲和度。每行在八节点轴 softmax 归一化，四行以一个矩阵运算并行计算。
- \(\alpha_{j,h}\)：全部八个通用算子在当前问题上，经 \(\beta_h\) 投影得到的
  具体研究结论坐标；单位 \(\beta_h\) 残差保留潜在问题坐标，节点加权和表达
  当前证据。两者固定等系数，不训练、不搜索。
- \(R\)：冻结的结构化 readout。
- \(r_j\)：目标中当前网络不能解释的信息。
- `innovation_residual`：在目标时点前无法从公开输入支持的新信息，只诊断，
  不反传。

### 2.5 为什么固定 Harness

深度学习阶段必须先冻结计算图，才能把改善归因到 Context。v1.4 在 baseline
生成前一次性完成双工具接入和 tool canary，随后冻结节点数、路由、工具合同与
预算；若在训练期间同时改变这些项和 Prompt，无法判断增益来自 Context 还是
architecture。

因此 v1 固定：

- 2 层 × 8 节点。
- Layer 1 以 8 个 worker 同批并行读取同一输入；任何节点尚未结束时，不允许
  Layer 2 提前消费部分结果。
- Layer 1 的八个结果跨 barrier 后，全连接到 Layer 2 的每一个节点；Layer 2
  同样以 8 个 worker 同批并行执行。
- 两层逐坐标共享八个通用算子语义；Layer2 不是新的域内角色表，而是对全连接
  hidden catalog 重复同一组认识论变换。
- 四头 readout 固定为 `dense_vectorized_parallel_batch`：一次编码八个 Layer2
  行为向量，再以冻结四个 β 原型构成的 `4×8` 亲和矩阵，执行按节点四头中心化、
  按 head 节点轴总体 z-score、softmax、单位 β 残差与节点混合并行生成四个 α；
  每个 head 都可见全部八节点，不为 head 再调用 LLM，也不存在 H01→H02 串行
  依赖。
- 固定 schema、token 预算、权限、重试和 readout。
- Main Agent 只做网关，不成为第 17 个推理节点。

Harness 的结构学习属于后续强化学习课题。

### 2.6 持续性与失效条件

预期可持续的原因：

- 研究框架比单篇市场结论更稳定，可跨 Topic 复用。
- 每个 Context patch 必须跨样本重放，不能只记住一篇报告。
- 封版年份禁止更新，强迫模型在未见期证明泛化。

失效条件：

- Provider 在同一模型名下静默换模且未被 canary 检出。
- Topic、矩阵或 target 标签含未来信息。
- 新闻 MCP 接受隐式“现在”、越过 `as_of`，或将查询结果缓存成跨样本隐式状态。
- 节点间差异主要来自采样噪声，而非稳定专业化。
- 提示词 embedding 看似低相关，但固定探针上的行为输出仍塌缩。
- 八个 Layer2 通用算子中存在对全部四个 head 都无可验证边际的死节点。
- PromptOptimizer 把标题、日期、数字或单篇结论写进 Context。
- 评价器偏好与业务研究 taste 不一致。
- 四个资料矩阵覆盖不足。
- 改善只存在于训练集或单一封版年份。

## 3 参数词汇表

> 所有可变值的唯一运行事实源是 `config.yaml`。本节定义语义与 v1 冻结值；
> 代码不得保留同义魔法常量。`[研究初值]` 只能在训练集工程校准后、首次封版前
> 修改，并生成新 config hash；不得查看 test/封版结果后追调。

### 3.1 数据与样本

| 参数 | 含义 | 当前值 | 约束 | 来源 |
|---|---|---:|---|---|
| `matrix_index_names` | 四个资料矩阵索引 | `ann_date,biz_date,document_id` | 顺序固定 | 📖 用户决定 |
| `matrix_column_axis` | 四个资料矩阵列 | `topic_code` | 四矩阵同一注册表版本 | 📖 用户决定 |
| `title_matrix` | 资料标题矩阵 | `mac_cn_doc_research_pit_title` | config唯一取值 | 📖 用户决定 |
| `body_matrix` | 资料正文矩阵 | `mac_cn_doc_research_pit_body` | config唯一取值 | 📖 用户决定 |
| `summary_matrix` | 资料八段摘要矩阵 | `mac_cn_doc_research_pit_summary` | config唯一取值 | 📖 用户决定 |
| `reference_matrix` | 资料证据矩阵 | `mac_cn_doc_research_pit_reference` | config唯一取值 | 📖 用户决定 |
| `news_search_corpus` | 工具侧 Smartag PIT 检索语料 | `ricequant_cn_market_news_pit_search` | 无 Topic、非主动训练矩阵 | 📖 用户决定 |
| `news_mcp_tool` | 新闻检索工具名 | `search_market_news` | 无状态、只读 | 📖 用户决定 |
| `news_mcp_as_of` | 查询截面 | `required` | 禁止隐式当前时间 | [假设][PIT协议] |
| `news_mcp_lookback_days` | 向前自然日窗口 | `required` | `1..3650`，调用方显式给 N | 📖 用户决定 |
| `news_mcp_keywords` | 检索词 | `optional list` | 空列表进入重要新闻模式 | 📖 用户决定 |
| `news_mcp_match_mode` | 多关键词关系 | `all` | 可显式改为 `any` | [假设][检索合同] |
| `news_mcp_default_limit` | 默认返回条数 | `20` | `[研究初值]` 最大100 | [假设][上下文容量] |
| `news_mcp_max_result_chars` | 单次结果字符上限 | `30000` | 超限按排序截断并显式标记 | [假设][上下文容量] |
| `news_mcp_max_item_title_chars` | 单条标题上限 | `300` | 只截断工具输出，不改 corpus/匹配文本 | [假设][上下文容量] |
| `news_mcp_max_item_summary_chars` | 单条摘要上限 | `1200` | 只截断工具输出并返回 `content_truncated` | [假设][上下文容量] |
| `news_mcp_max_event_tags` | 单条返回事件标签上限 | `8` | 仅作为排序解释，不参与 Topic | [假设][上下文容量] |
| `news_mcp_max_keywords/max_keyword_chars` | 关键词入参上限 | `8 / 64` | 防止单次工具调用退化为无界扫描表达式 | [假设][服务护栏] |
| `news_mcp_scan_batch_size` | matrix 扫描批大小 | `100000` | 只影响内存/吞吐，不改变排序结果 | [假设][工程初值] |
| `news_mcp_candidate_reserve_multiplier` | 字符预算候选储备倍数 | `4` | 只为超长结果保留后备 Top-K | [假设][工程初值] |
| `news_mcp_transport_default` | MCP 默认 transport | `stdio` | HTTP 必须显式启用且无状态 | [假设][本地接入] |
| `news_mcp_http_bind` | HTTP 调试绑定 | `127.0.0.1:8765` | 默认不对外网暴露 | [假设][安全边界] |
| `max_topics_per_document` | 单文档 Topic 数 | `2` | primary+optional secondary | 📖 用户决定 |
| `unknown_topic_code` | 无法分类 Topic | `UNKNOWN` | 不静默丢文档 | 📖 用户决定 |
| `context_days` | 目标前输入窗口 | `30` | 自然日，右开区间 | 📖 用户决定 |
| `development_start` | 首 Fold 起点 | `2016-06-26` | `[数据妥协]` 原计划2016-01-01，源文本从本日开始 | 📖 用户确认 |
| `development_end` | 首 Fold 开发终点 | `2021-12-31 23:59:59` | 不含2022 | 📖 用户决定 |
| `start_date_repro` | v1 首 Fold 机器可读起点 | `2016-06-26` | 等于 development_start | 📖 用户确认 |
| `end_date_repro` | v1 首 Fold 机器可读终点 | `2021-12-31` | 等于 development_end 的自然日 | 📖 用户决定 |
| `split_policy` | 历史切分算法 | `fixed_calendar` | 不按样本数重估边界 | 📖 用户决定 |
| `training_end` | 首 Fold可更新训练截止 | `2021-03-31 23:59:59` | 含当日；只有本段可backward/patch | 📖 用户 A/A |
| `early_stop_validation_start/end` | 早停验证边界 | `2021-04-01 00:00:00 / 2021-06-30 23:59:59` | 只读；不产生gradient或Context更新 | 📖 用户 A/A |
| `historical_test_start` | 历史测试起点 | `2021-07-01 00:00:00` | 与训练期不重叠 | 📖 用户决定 |
| `corpus_end` | 首 Fold Terra 物化截止 | `2022-12-31 23:59:59` | 更晚年份随 walk-forward 处理 | [假设][PIT协议] |
| `sealed_validation_year` | 首个封版推理年 | `2022` | 不更新 Context | 📖 用户决定 |
| `planned_sealed_years` | 本研究封版年份 | `[2022,2023,2024]` | 三年逐年 walk-forward；不含 2025 | 📖 用户决定 |
| `research_end_exclusive` | 本研究右开终点 | `2025-01-01 00:00:00` | Asia/Shanghai 本地墙钟；任何样本/工具截面必须早于该时点 | 📖 用户决定 |
| `latest_supported_news_as_of` | 新闻 MCP 最后合法日期截面 | `2024-12-31` | 解析为当日日终，严格早于 research_end_exclusive | 📖 用户决定 |
| `target_cadence` | 目标频率 | `report_event` | 一篇canonical报告一个样本 | 📖 用户决定 |
| `target_visibility` | 目标可见性 | `after_generation_only` | 标题/正文/摘要/别名全隐藏 | 📖 用户决定 |
| `input_modality` | 输入模态 | `text_only` | 视觉零进入 | 📖 用户决定 |
| `context_compiler` | 四矩阵输入编译器 | `uniform_pit_token_budget.v1` | 固定 Harness，不参与 backward | [假设][输入可运行性] |
| `context_channel_token_budget` | 每个资料矩阵通道预算 | `12000 estimated tokens` | 四通道完全相同，总上限48000 | [假设][上下文容量约束] |
| `context_recency_bands_days` | 30日窗口时间带 | `[0,3),[3,7),[7,14),[14,30]` | 各带轮转、无学习权重 | [假设][覆盖约束] |
| `context_topic_filter` | 输入 Topic 范围 | `target primary + optional secondary` | 不注入其他 Topic | [假设][任务隔离] |
| `context_oversize_policy` | 超长 cell 编译 | `deterministic_head_tail` | 原 cell 不改；bundle 记录截断与原 hash | [假设][容量约束] |

### 3.2 网络与模型

| 参数 | 含义 | 当前值 | 约束 | 来源 |
|---|---|---:|---|---|
| `network_layers` | Harness 层数 | `2` | v1固定 | 📖 用户决定 |
| `nodes_per_layer` | 每层节点数 | `8` | v1固定 | 📖 用户决定 |
| `alpha_head_count` | 每样本 \(\alpha\) 结论头数 | `4` | 与β头一一对应 | 📖 用户决定 |
| `beta_head_count` | 跨样本 \(\beta\) 能力头数 | `4` | 固定，不搜索 | 📖 用户决定 |
| `universal_operator_count` | Workspace 通用认识论算子数 | `8` | 两层逐坐标同构 | 📖 用户决定 |
| `universal_operator_basis` | 八个域无关操作坐标 | `boundary_ontology; epistemic_provenance; causal_counterfactual; dialectical_constraint; temporal_dynamics; system_hierarchy; falsification_residual; synthesis_decision` | 初始语义固定；不得出现域内角色词 | 📖 用户决定+高阶机制映射 |
| `layer_semantic_tying` | 两层算子语义关系 | `same_operator_core` | node01↔node01…node08↔node08逐字相同；learned rules 独立 | 📖 用户决定 |
| `layer_1_problem_input` | Layer1 算子输入 | `problem + visible_materials` | 无父节点 | 📖 用户决定 |
| `layer_2_problem_input` | Layer2 算子输入 | `same_problem + all_8_layer1_outputs` | 8/8 barrier 后全连接 | 📖 用户决定 |
| `nodes_per_beta_head` | 每个β头可见的Layer2节点数 | `8` | 四头都稠密读取全部八节点；允许重叠 | 📖 用户决定+稠密投影 |
| `layer_2_head_membership` | Layer2节点到head的可见关系 | `H01..H04 each=layer2_node01..08` | 全连接稠密、四头平级；不再两两绑定 | 📖 用户决定 |
| `beta_projection` | 域内潜在问题分类与 α 映射 | `train_target_spherical_clusters + relative_affinity_zscore + cosine_node_softmax + unit_beta_residual + batched_matmul` | K=4、train-only、无人工名称、temperature=1、残差系数=1 | 📖 用户 A/A+确定性实现 |
| `connectivity` | 层间连接 | `full` | Layer2读取全部Layer1结果 | [假设][架构冻结] |
| `trainable_topology` | 是否训练拓扑 | `false` | 留待RL | 📖 用户决定 |
| `workspace_executor` | 节点执行器 | `qodercli` | 无会话；仅允许冻结Bash/MCP工具集 | 📖 用户决定 |
| `workspace_model` | 节点模型 | `DeepSeek-V4-Flash` | 显式模型名 | 📖 用户决定 |
| `decoder_model` | 冻结decoder | `DeepSeek-V4-Flash` | 不参与Context训练 | 📖 用户决定 |
| `optimizer_model` | PromptPatch 提议器 | `gpt-5.6-sol/xhigh` | 固定独立控制模型 | [假设][研究设计] |
| `data_cleaner_labeler_model` | 源语料清洗与Topic/质量标注器 | `gpt-5.6-terra/xhigh` | 只输出span决策与标签，不改raw | 📖 用户决定 |
| `target_extractor_model` | 目标八段抽取器 | `gpt-5.6-terra/xhigh` | 生成网络不可见 | 📖 用户决定 |
| `semantic_judge_model` | 窄语义对评价器 | `gpt-5.6-sol/xhigh` | 模型消融时不变 | 📖 既有评价协议 |
| `qodercli_version` | 本地验证版本 | `1.1.9` | run manifest记录实际值 | [假设][现场验证] |
| `sampling_seed_supported` | 采样seed能力 | `false` | 不虚构CLI参数 | [假设][现场验证] |
| `node_tools` | 节点工具权限 | `Bash + aqh_market_data.search_market_news` | 仅Workspace节点；严格allowlist | 📖 用户决定 |
| `local_data_query_scope` | Bash可查本地数据 | `sample_scoped_matrix_snapshot` | 只含四矩阵已编译PIT快照；无raw/target/project目录 | [假设][P1/P3/PIT] |
| `local_data_query_limit` | 每节点每样本本地查询次数 | `1` | 结果最多30000字符并记query/result hash | [假设][上下文与成本门] |
| `news_query_limit` | 每节点每样本新闻查询次数 | `1` | 可为0；`resolved_as_of < target_asof` | [假设][PIT与成本门] |
| `mcp_server_name` | Qoder内联MCP名称 | `aqh_market_data` | `--strict-mcp-config`，只允许该server | [假设][执行合同] |
| `session_persistence` | 会话持久化 | `false` | 每节点每样本独立 | [假设][隔离协议] |
| `workspace_max_output_tokens` | 节点输出上限 | `8192` | `[研究初值]` 只可用train fixture校准 | [假设][工程初值] |
| `workspace_timeout_seconds` | 单节点超时 | `600` | `[研究初值]` 不改变业务目标 | [假设][工程初值] |
| `workspace_max_attempts` | 单节点最大尝试 | `12` | `[train-only工程校准]` 第一次只含任务；后续只增加上一尝试的确定性错误反馈；每次失败照常入账，达到上限仍fail closed | [G0实测校准] |
| `workspace_retry_feedback` | 完整 activation 间纠错协议 | `previous_attempt_only / validator_message_or_status / max_error_chars=512` | 不含失败payload/工具结果正文；每次工具状态重置；只要求完整替换响应，不做自动修复 | [v1.6.0训练实测+A/A] |
| `workspace_retry_feedback_schema` | 错误反馈 schema | `qoder_retry_feedback.v1` | 规范化JSON与hash进入attempt ledger；attempt 1无反馈 | [实现契约] |
| `retry_feedback_value_redaction` | 错误字符串业务值脱敏 | `document/source ids + URLs + paths + long hashes` | 先替换为冻结占位符、后截断；不得把触发错误的隐藏值交给下一次activation | [G0实测安全修正] |
| `provider_circuit_breaker` | 供应商传输故障全局门 | `provider_transport_circuit.v1 / run_wide` | 仅严格零payload、零token、无权限拒绝的冻结网络错误签名触发 | [p2真实故障+用户A] |
| `provider_circuit_attempt_policy` | 触发后的尝试语义 | `consume_current_attempt_then_pause` | p3当前尝试不返还；同节点不得在本次invoke继续循环 | [用户A+审计语义] |
| `provider_circuit_recovery` | 恢复条件 | `fresh_same_identity_canary_5_of_5_after_open` | 旧canary无效；正式节点不得绕过OPEN状态 | [用户A+科学性门] |
| `p2_runtime_control_migration` | 不重跑既有结果的一次性迁移 | `verified_runtime_control_only` | 82个成功结果只读引用；6个legacy outage账本保留并开启新p3段；不伪造attempt | [用户明确决定] |
| `p2_runtime_control_migration_experiment` | 迁移适用实验 | `flash_baseline only` | DeepSeek-V4-Flash 基线仅增加运行控制块；GLM/Kimi/Pro 等模型消融必须使用独立新结果，禁止跨模型复用 | [单变量隔离] |
| `p2_embedding_reuse` | 已完成正式向量复用 | `verified_external_index` | 25,992条按config-base/dataset/model/text/vector hash核验，不复制不重算 | [用户明确决定+确定性向量] |
| `training_noop_prefix_migration` | 已完成稀疏月不重跑 | `verified_structural_noop_prefix_reuse` | 仅允许精确白名单旧 resume 中、位于 epoch 1 起点且样本数严格小于4、无patch/replay/step/context变化的连续前缀；当前只允许2016-06一月 | [用户明确决定+§4.9确定性分支] |
| `training_noop_prefix_gradient_policy` | 旧归因是否进入当前优化 | `audit_only_never_import` | 原 resume/梯度/批次/归因原样归档；当前 resume 的 GradientBuffer 为空，从2016-07重新开始月内归因 | [无跨月梯度+单变量隔离] |
| `workspace_model_request_retries` | 单次Qoder会话首包传输重试 | `1` | 只重试收到payload前的同一模型请求；不得随activation尝试上限联动放大 | [运行时协议] |
| `decoder_retry_feedback` | 冻结decoder完整activation纠错 | `same_as_workspace` | 同一运行时协议；无工具状态可继承，仍不修payload | [实现契约] |
| `layer_execution_mode` | 每层执行模式 | `barrier_parallel` | Layer2必须等待Layer1八节点全部完成 | 📖 用户决定 |
| `workspace_workers/layer_workers` | 每层节点并发 | `8 / 8` | 必须等于nodes_per_layer；八个Agent同批工作 | 📖 用户决定 |
| `full_connection_barrier` | 层间连接屏障 | `true` | Layer2每节点接收全部8个Layer1结果，禁止部分流式启动 | 📖 用户决定 |
| `head_execution_mode` | α/β头执行模式 | `dense_vectorized_parallel_batch` | 八节点向量一次batch、四头矩阵乘法，无头间串行依赖 | 📖 用户决定 |
| `head_parallel_count` | 同时计算的α/β头数 | `4` | 必须等于alpha_head_count=beta_head_count | 📖 用户决定 |
| `control_timeout_seconds` | Terra/Sol 控制调用单次超时 | `1200` | `[研究初值]` 超时不接受部分输出 | [假设][工程初值] |
| `control_max_attempts` | 控制调用最大尝试 | `2` | `[研究初值]` 重试输入与 schema 完全相同 | [假设][工程初值] |
| `control_workers` | 语料控制任务并发 | `24` | `[研究初值]` 只影响吞吐，不改变提交与封版顺序 | [假设][工程初值] |
| `memory_min_available_percent` | 重型阶段启动前系统可用内存下限 | `20%` | 探针不可用或低于下限即 fail closed | 📖 用户要求 |
| `memory_max_process_tree_rss_mb` | 当前 Harness 进程树 RSS 上限 | `12288 MiB` | 当前 RSS 加阶段估算峰值不得越界 | [假设][本机25GiB工程预算] |
| `terra_estimated_peak_rss_mb` | Terra 24 路控制阶段预留 | `6144 MiB` | 开始阶段前纳入内存门 | [现场实测+安全余量] |
| `embedding_max_resident_models_per_process` | 单进程常驻 embedding 模型数 | `1` | 两个隔离候选进程各只加载一个模型 | 📖 用户要求 |
| `embedding_candidate_processes` | 云端候选进程数 | `2` | 一候选一进程；不共享 CUDA context | 📖 用户要求 |
| `embedding_gpu_slots` | 候选可用逻辑 GPU | `[0,1]` | 只读实时显存后动态分配，不终止既有任务 | [现场资产合同] |
| `embedding_gpu_reserve_mb` | 每卡启动后最小显存保留 | `8192 MiB` | 不足即 fail closed，不 OOM 重试 | [工程安全门] |
| `embedding_runtime_backend` | 正式冻结向量执行面 | `aliyuncs_rtx5000` | 资产002物理机；不得再进入H20 Pod | 📖 用户决定 |
| `embedding_runtime_device` | 正式 embedding 设备 | `cuda` | H20/CPU均不自动fallback | 📖 用户决定 |
| `embedding_runtime_processes` | 正式模型常驻进程数 | `1` | Qwen3-0.6B单模型；不做无意义并行 | [工程最小化] |
| `embedding_runtime_gpu_slots` | 正式进程候选卡 | `[0,1]` | 按实时空闲显存确定性选一张 | [现场资产合同] |
| `embedding_runtime_cpu_scope` | CPU embedding允许范围 | `fixture_selftest_parity_only` | 正式向量禁止CPU生成 | 📖 用户决定 |
| `matrix_build_parallelism` | 四资料矩阵 owner build 并发 | `1` | 单 owner 顺序物化，避免复制峰值叠加 | 📖 用户要求 |
| `immutable_contract` | 节点不可训练合同 | `frozen` | PIT/安全/引用/schema不可patch | [假设][实现契约] |
| `ephemeral_workspace` | 样本临时状态 | `discard_after_sample` | 不进入checkpoint | [假设][实现契约] |
| `node_id` | 节点稳定身份 | `layer{1..2}_node{01..08}` | 由拓扑确定，不参与采样 | [假设][实现契约] |
| `parent_node_ids` | 节点父输入身份 | `fixed_by_graph` | Layer1为空，Layer2为全部8个Layer1节点 | [假设][实现契约] |
| `trainable_context` | 唯一可训练节点权重 | `markdown_context` | 只由PromptPatch更新 | 📖 用户决定 |
| `unresolved_conflicts` | 节点未解决冲突输出 | `required_list` | 进入readout，不得静默删除 | [假设][输出契约] |

### 3.3 初始化、优化与复现

| 参数 | 含义 | 当前值 | 约束 | 来源 |
|---|---|---:|---|---|
| `initializer_version` | PromptInitializer版本 | `universal_context_initializer.v2` | 固定八算子；不从素材生成Workspace角色 | 📖 用户决定 |
| `initializer_seed_spec_version` | 初始化 seed 语义版本 | `1.5.0` | 只绑定八算子与β聚类初始化；v1.5.1 readout修正刻意保持seed/β原型生成不变 | 📖 用户决定+A/A单变量隔离 |
| `operator_count_l1/l2` | 两层通用算子数 | `8 / 8` | 逐坐标同构、不搜索 | 📖 用户决定 |
| `beta_cluster_count` | β潜在问题原型数 | `4` | train-only目标报告表征、保留域内差异、不预定义名称 | 📖 用户决定 |
| `beta_cluster_algorithm` | β原型发现算法 | `seeded_spherical_kmeans.v1` | 固定seed、稳定tie-break、无 test/2022 | [假设][确定性分类] |
| `beta_projection_temperature` | 标准化后四头对八节点的亲和度温度 | `1.0` | 固定、不搜索；节点轴softmax | 📖 用户 A/A |
| `beta_affinity_centering` | 去除节点的四头共有吸引力 | `per_node_mean_across_heads` | 所有 active head 同批计算；消融后重算 | 📖 用户 A/A |
| `beta_node_axis_standardization` | 每个head的相对亲和度尺度 | `population_zscore(ddof=0)` | 标准差退化即fail closed | 📖 用户 A/A |
| `beta_residual_anchor` | α中的潜在问题坐标残差 | `unit_train_only_beta_prototype` | 固定系数1；不训练、不搜索 | 📖 用户 A/A |
| `prompt_domain_lexicon_gate` | Workspace Prompt 域内词禁入 | `required` | 初始化算子与learned rules均检查；工具标识符不参与语义词表检查 | 📖 用户决定 |
| `prompt_diversity_primary_measure` | Prompt低相关主判据 | `behavior_output` | Prompt embedding仅诊断，不作接受依据 | 📖 用户问题+科学性约束 |
| `initialization_probe_repeats` | 初始化固定探针重复数 | `3` | 同一探针/工具合同，估计节点内噪声 | [假设][分布复现] |
| `specialization_confidence` | Layer1稳定分工门置信水平 | `0.95` | 只用于 Layer1 between-node 超过 within-node 噪声 | [假设][分布复现] |
| `initialization_gate` | 初始化可训练性门 | `G0_INIT_TRAINABILITY.v3` | 在v2基础上增加attempt-ledger重试可恢复性审计；不使用教师目标覆盖或训练后能力分数 | 📖 用户 A/A |
| `g0_head_noncollapse_epsilon` | 四头非坍缩最小余弦距离 | `1e-6` | 所有 probe/repeat 的任意 head 对均须严格超过 | [假设][数值安全门] |
| `g0_node_ablation_epsilon` | Layer2 节点语义边际最小值 | `1e-6` | 八节点在所有 probe/repeat 中均须严格超过 | [假设][只读消融证据] |
| `g0_node_liveness_min_repeats` | 每 probe 节点最少非空重复数 | `1/3` | 16 节点逐 probe 检查，不以其他节点补偿 | [假设][可训练性门] |
| `g0_prompt_patch_trainability` | PromptPatch机械可训练门 | `required` | 只改目标节点Prompt，其他Prompt/固件/hash边界不变 | 📖 用户 A/A |
| `embedding_selection_scope` | embedding选型数据 | `train_only` | 不看test/2022 | [假设][PIT协议] |
| `embedding_candidates` | 冻结向量模型候选 | `Qwen3-Embedding-0.6B@97b0…65b3；bge-m3@5617…b181` | 精确 revision、1024维；RTX PRO 5000 CUDA选型 | [假设][官方模型能力] |
| `embedding_winner` | 唯一冻结向量模型 | `Qwen/Qwen3-Embedding-0.6B@97b0c614…65b3` | v1.6 `selection_hash=9499436f…549f`；正式向量走RTX PRO 5000 | [798条train-only实测] |
| `embedding_winner_metrics` | 当前边界胜者三项质量与稳定性 | `maximin/MRR=0.1535370；R@1=0.1140351；Topic purity@5=0.5793140；repeat delta=0` | 798条update-train-only；test/sealed读取数=0；bge-m3 maximin=0.1441514 | [RTX PRO 5000实测] |
| `embedding_selection_runtime` | 候选向量生成执行面 | `aliyuncs/RTX PRO 5000/2 isolated processes` | 只做冻结权重推理；torch 2.11.0+cu128 | 📖 用户决定 |
| `embedding_formal_runtime` | 初始化/loss/节点中心/评价向量执行面 | `aliyuncs/RTX PRO 5000/1 process` | GPU0/1动态择一；CPU仅fixture/selftest/parity；H20不回退 | 📖 用户决定 |
| `embedding_normalization` | 最终向量归一化 | `post-truncation deterministic L2` | float32、1024维；零范数/非有限值失败关闭 | [假设][跨模型一致性] |
| `embedding_winner_rule` | 选型算法 | `stability gate → maximin quality → lexicographic → runtime` | 不加权、不看 test/2022 | [假设][业务最弱项优先] |
| `optimizer_step_frequency` | Context更新频率 | `natural_month` | 月内Prompt冻结 | 📖 用户决定 |
| `outer_training_loop` | 月循环外训练层 | `multi_epoch_chronological` | 每个epoch按自然月稳定顺序；月内流程不变 | 📖 用户 A/A |
| `early_stopping_monitor` | epoch选择老师 | `paired_2021q2_best_checkpoint_acceptance` | 候选相对当前best；三重复、同一Q2、配对bootstrap | 📖 用户 A/A |
| `early_stopping_patience` | 连续未改善epoch数 | `3` | REJECTED/INCONCLUSIVE均计数；触发后恢复best | 📖 用户决定 |
| `non_improving_epoch_policy` | 未改善候选处理 | `rollback_to_best` | append-only Prompt不得污染下一轮起点 | [假设][事务式checkpoint] |
| `safety_max_epochs` | 算力保险上限 | `20` | 命中但未早停则等待对齐，不得封版 | [假设][工程护栏] |
| `max_patch_per_node_step` | 单步单节点最大patch | `1` | 原子规则 | 📖 用户决定 |
| `actionable_gradient_policy` | 节点patch激活条件 | `non_positive_error_event_required` | positive match仅作保持约束；保留事件频次 | [框架审计][学习效率] |
| `joint_patch_fallback` | 多patch联合冲突处理 | `deterministic_backward_elimination` | 按个体损失+node_id移除最弱，保留通过门的最大子集 | [框架审计][学习效率] |
| `acceptance_replay_samples` | 每月patch配对重放样本 | `4 deterministic medoids` | 仅该月train样本；按Topic/时间/语义覆盖选取，不搜索 | [假设][可承受的随机性估计] |
| `replay_shortage_policy` | 月内唯一 replay 样本不足4篇 | `attribution_only_no_step` | 不跨月、不放回；封存归因但不patch/replay/step | 📖 用户 A/A |
| `acceptance_replicates` | 旧/新checkpoint重复数 | `3` | 同集合交错运行 | 📖 用户决定 |
| `checkpoint_write_mode` | checkpoint写入 | `atomic_replace` | 临时目录→原子替换 | [假设][历史经验] |
| `resume_granularity` | 中继粒度 | `node_sample_month_epoch_and_provider_circuit` | 同时保存节点成功来源、current/best、patience、验证hash、待embedding阶段与circuit状态 | [假设][历史经验+用户A] |
| `canary_enabled` | Provider漂移监测 | `true` | 正式训练前必跑 | [假设][研究设计] |
| `initialization_manifest` | 初始化事实源 | `required` | 训练时不重新初始化 | [假设][实现契约] |
| `native_retrain` | 候选底模原生重训 | `conditional_after_transfer` | transfer有价值才启动 | [假设][消融协议] |
| `annual_initialization` | 年度Fold初始状态 | `previous_accepted_checkpoint` | 首Fold例外为deterministic initializer | 📖 用户决定 |
| `annual_carry_fields` | 热启动保留内容 | `16 prompts + universal operator basis + frozen beta projection + lineage` | 不保留workspace/gradient/replay/工具会话 | 📖 用户决定 |

### 3.4 Loss 与评价

| 参数 | 含义 | 当前值 | 约束 | 来源 |
|---|---|---:|---|---|
| `fit_weight` | 主旨拟合loss权重 | `1` | v1锁定 | 📖 用户决定 |
| `residual_weight` | 可解释残差loss权重 | `1` | v1锁定 | 📖 用户决定 |
| `orth_weight` | β正交loss权重 | `1` | v1锁定 | 📖 用户决定 |
| `business_data_weight` | 数据覆盖评价权重 | `0.20` | 只属外部评价器 | 📖 用户决定 |
| `business_logic_weight` | 逻辑还原评价权重 | `0.30` | 只属外部评价器 | 📖 用户决定 |
| `business_conflict_weight` | 核心矛盾评价权重 | `0.50` | 只属外部评价器 | 📖 用户决定 |
| `logic_edge_weight` | 因果边子权重 | `0.50` | 固定 | 📖 用户决定 |
| `logic_chain_weight` | 完整链子权重 | `0.30` | 固定 | 📖 用户决定 |
| `logic_condition_weight` | 条件/失效子权重 | `0.20` | 固定 | 📖 用户决定 |
| `checkpoint_ci` | patch接受置信区间 | `paired_bootstrap_95` | 上界必须<0 | 📖 用户决定 |
| `bootstrap_resamples` | 配对bootstrap重采样数 | `2000` | `[研究初值]` 仅在train fixture校准计算稳定性 | [假设][工程初值] |
| `component_regression_tolerance` | 任一loss分项容忍退化 | `0` | 不以一项换另一项 | 📖 用户决定 |
| `innovation_residual` | 时点前不可支持的新信息 | `diagnostic_only` | 不进入backward | [假设][PIT协议] |

### 3.5 配置与版本

| 参数 | 含义 | 当前值 | 约束 | 来源 |
|---|---|---:|---|---|
| `config_schema_version` | 配置schema | `agent_context_network.v1.6.1` | 加载时严格校验 | [假设][实现契约] |
| `spec_version` | 研究协议 | `1.6.1` | 与header/manifest一致 | 📖 用户 A/A |
| `corpus_semantics_version` | Terra报告语料语义合同 | `1.2.0` | 新闻接入变化不触发已完成报告重标 | [假设][成本与语义隔离] |
| `config_mutability` | 单次run内配置可变性 | `frozen` | 改动即新run | [假设][科学性约束] |
| `cache_identity` | run/checkpoint 身份 | `config_hash+dataset_hash+checkpoint_hash+model_vintage` | 禁跨协议复用 | [假设][科学性约束] |
| `corpus_cache_identity` | 确定性语料复用身份 | `corpus_config_hash+source/topic/pipeline hashes` | 只复用语义等价记录 | [假设][成本与科学性平衡] |
| `runtime_control_base_hash` | p2→p3单变量迁移证明 | `target config删除provider_circuit块后的hash == p2 config_hash` | 只允许新增运行控制块；其他任一config差异拒绝迁移 | [用户A+单变量隔离] |
| `formal_run_requires_all_matrices` | 正式运行门 | `true` | 四个资料矩阵缺一不可 | 📖 用户决定 |

## 4 因子定义

### 4.1 当前输出

当前输出不是股票因子：

\[
\operatorname{ContextNetwork}(Topic,T,X,C,\omega)
\rightarrow
\{\text{ReportPlan},\text{Report},\text{ScoreCard},\text{Trace}\}
\]

Forward 的四个主动输入矩阵固定为 `mac_cn_doc_research_pit_title`、
`mac_cn_doc_research_pit_body`、`mac_cn_doc_research_pit_summary`、
`mac_cn_doc_research_pit_reference`；这只是研究输入合同，不构成 BaseFactor
Dependency。`search_market_news` 是独立的被动工具，不属于 Forward 的固定
张量/ContextBundle；v1.4 允许16个节点按需调用，其实际结果只进入该次节点
activation与Trace，不成为下一个样本的隐式输入。

- `ReportPlan`：确定性 readout 后的结构化研究计划。
- `Report`：冻结 decoder 生成的自然语言报告。
- `ScoreCard`：三项训练 loss、30/50/20 业务分和硬门。
- `Trace`：矩阵快照、输入窗口、节点输出、引用、PromptGradient 和版本血缘。

### 4.2 固定 2×8 节点 / 4头 Forward

```mermaid
flowchart LR
    C["config.yaml"] --> X["四个同构PIT报告矩阵"]
    X --> L1["Layer 1：8个通用算子同批并行"]
    L1 --> B["全层barrier：等待8/8"]
    B --> H["全连接Hidden-State Catalog"]
    H --> L2["Layer 2：同一8算子对问题+全连接结果作二阶变换"]
    L2 --> G["4个β潜在问题原型：相对亲和度标准化+单位β残差"]
    G --> A["4个Topic-specific α"]
    A --> R["确定性Readout"]
    R --> P["ReportPlan"]
    P --> D["冻结Decoder"]
    D --> O["Report"]
```

每个节点由三部分组成：

1. `immutable_contract`：PIT、安全、引用、输出 schema 和禁止记忆化规则，永不
   由 optimizer 修改。
2. `trainable_context`：研究规则、注意模式、正反例和 learned rules，是实际
   checkpoint weight。
3. `ephemeral_workspace`：当前输入和中间状态，样本结束后清空，不进入
   checkpoint。

Layer 1：

- 八个节点读取同一 `ContextBundle`。
- 由八个 worker 同批提交；完成顺序不改变稳定 node_id 排序。
- node01～node08 分别执行固定的边界/本体、知识来源、因果/反事实、对立/约束、
  时间/变化、系统/层级、证伪/残差、综合/选择算子；这些名称和定义不含训练域
  角色，也不由报告聚类生成。
- 每个节点把当前问题与可见材料变换为该算子下的最小、可证伪结构原子。
- 每项保存 `node_id`、输入引用、置信度和内容 hash。

Layer 2：

- 每个节点读取全部八个 Layer 1 结果。
- 只有 Layer 1 的 8/8 结果全部通过校验并跨越 barrier 后才启动；Layer 2
  八节点也由八个 worker 同批提交。
- Layer2 node01～node08 与 Layer1 对应节点共享逐字相同的算子核心；区别只在
  immutable input contract：本层必须同时读取原问题与完整八父输出，对其做
  二阶一致性、组合、冲突和残差检查，不能把父输出逐条复述。
- 每项必须保存 `parent_node_ids`，供 backward 归因。
- 八个节点全部连接到四个 β head；β 原型由 train-only 目标报告表征自发发现，
  只存在于 readout/checkpoint，不进入这十六个 Prompt。
- 八个 Layer2 语义行为在一次 embedding batch 中编码，`4×8` 亲和度先按节点
  减四头均值、再按 head 在节点轴做总体 z-score；节点轴 softmax、四个加权和
  与单位 β 残差通过向量化矩阵运算同时完成；head 汇聚不新增节点或模型调用。

Main Agent 只提交入口参数并接收 readout，不重新推理。

### 4.3 Readout

文本不能直接按普通数值相加。v1.5 的
\(\hat y_j=\sum_{h=1}^{4}\alpha_{j,h}\) 通过两层等价实现：

1. 一次编码八个 Layer2 节点语义；以四个冻结 β 原型计算 `4×8` 余弦亲和度。
   每个节点先减去四头共有亲和度，每个 head 再对八节点相对亲和度做总体
   z-score；以固定 `temperature=1` 在节点轴 softmax 后做矩阵乘法，将得到的
   节点混合与单位 β 原型等系数相加并 L2 归一化，同时得到四个 \(\alpha\)；再对
   四头等权聚合。β classifier 本身不调用 LLM，也不修改节点 Prompt。任一 head
   在 active 节点上的相对亲和度标准差退化时 fail closed；单节点消融必须在剩余
   七节点上重新执行完整中心化与标准化。
2. 对全部八节点的结构化语义原子执行同一确定性集合合并，β 权重只用于四个
   alpha 坐标与 backward 路由，不以浮点权重删除低权重原子：
   - 按稳定 ID、语义匹配和来源引用去重；
   - 冲突结论不自动选边，进入 `unresolved_conflicts`；
   - 合并后的每项保留贡献节点和父节点；
   - 排序只用冻结规则，不调用第 17 个 LLM。

训练 loss 在 decoder 前的 `ReportPlan` 上计算。自然语言 decoder 只承担表达，
另行记录 taste/盲选指标。

### 4.4 目标 \(y\)：金融报告八段压缩

目标报告和生成报告都用同一冻结 extractor/schema。目标 extractor 可以读取
目标全文，但其结果在生成结束前与网络完全隔离。源语料清洗、Topic/质量标注
和本节目标 extractor 均固定使用 `codex gpt-5.6-terra xhigh`；模型原始响应、
输入 hash、prompt hash 和 provider vintage 必须进入 staging manifest。

八段固定为：

1. `Primary Request and Intent`：研究请求、决策场景、范围、时点和期限。
2. `Key Market Concepts and Regime`：概念、市场状态、历史比较和假设。
3. `Reference Data and Evidence`：证据、数据视野、口径冲突和缺失。
4. `Core Conflicts`：力量、约束、主导力量、传导和反转。
5. `Causal Logic and Problem Solving`：节点、边、完整链、替代解释和逻辑缺口。
6. `Conclusions and Market Mapping`：结论、资产映射、方向、优先级和可行动性。
7. `Errors, Revisions, Invalidations and Pending Questions`：修正、反证、失效和
   未决问题。
8. `Current State, Provenance and Handoff`：主导判断、工作模型、来源、覆盖和
   下一步。

完整提示规范：

```text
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

输出必须严格符合 report_feature_pack.v1，且只包含以上八段。
```

### 4.5 PromptInitializer

初始 Prompt 不由另一个 LLM 自由生成。`PromptInitializer` 是确定性程序。

主种子：

\[
master\_seed =
uint64(SHA256(project\_id\Vert initializer\_seed\_spec\_version\Vert dataset\_hash
\Vert initializer\_version)[0:16])
\]

`initializer_seed_spec_version=1.5.0` 是通用八算子与 β 球面聚类初始化的语义
身份；v1.5.1 刻意不改变它，以便固定 Prompt、seed 与 β 原型生成规则，只隔离
readout 结构变量。当前 `spec_version=1.5.1` 与投影合同仍进入完整 config hash。
旧 v5 family 的 seed、prototype、Prompt 或示例顺序均不得复用，也不得把
v1.5.0 Trace 冒充 v1.5.1 运行。

节点种子：

\[
node\_seed(l,n)=uint64(HMAC\_SHA256(
master\_seed,\ "layer=l|node=n|context\_initializer.v1")[0:16])
\]

seed 不作为“你的随机数是 X”写入行为指令，只用于：

- β 球面聚类初始化与空簇/同分裁决。
- 稳定 probe、bootstrap 和 replay 顺序。
- backward 责任归因同分。

v1.5.0 不再用训练材料给 Workspace 节点发现角色。初始化先从代码和 config 中
读取以下固定、域无关的八算子基；中文说明是 Prompt 权重事实源，英文 ID 是稳定
坐标，二者均进入 hash：

| 坐标 | 通用算子 | 不可删减的语义核心 |
|---|---|---|
| O01 | `boundary_ontology` | 界定对象、边界、层级、状态变量与不变量；区分问题本体、观测表征和命名方式 |
| O02 | `epistemic_provenance` | 区分观察、陈述、推断与假设；追踪来源、可证程度、覆盖空缺和尺度兼容性 |
| O03 | `causal_counterfactual` | 寻找产生差异的生成机制；检验必要/充分关系、干预、反事实与替代路径 |
| O04 | `dialectical_constraint` | 同时表示相反作用、约束、支配关系和转化条件；定位当前瓶颈 |
| O05 | `temporal_dynamics` | 重建顺序、滞后、持续、衰减、循环、路径依赖与状态跃迁 |
| O06 | `system_hierarchy` | 连接局部与整体、层级与尺度；检查反馈、耦合、涌现、替代与外溢 |
| O07 | `falsification_residual` | 构造最强反例、竞争解释、失效条件和未知残差；禁止用不可证伪叙述填空 |
| O08 | `synthesis_decision` | 压缩为最小充分模型；排列结论优先级、条件、可检验预测和下一步选择，并保留未消解项 |

初始化规则：

1. Layer1/Layer2 的 node01～node08 分别绑定 O01～O08；对应两层的
   `operator_core` 必须逐字相同，任何差异 fail closed。
2. `operator_core`、正向操作、禁止操作和 learned rules 必须通过冻结域内词汇
   gate。gate 只检查语义 Prompt，不检查不可改写的工具函数标识符。
3. Layer1 immutable input transform 是“把原问题与当前可见材料送入算子”；
   Layer2 immutable input transform 是“把同一原问题与按稳定 node_id 排序的全部
   八个 Layer1 输出送入同一算子”。输入 transform 不属于 trainable context。
4. 两层 learned rules 独立：backward 可以让同一算子的一阶/二阶操作分别纠偏，
   但 patch 不得改写 `operator_id/operator_core` 或引入域内角色。
5. node seed 只控制 β 聚类初始化、同分、probe/replay 顺序和 patch 归因同分；
   不随机改写八算子定义，也不向 Prompt 注入伪随机观点。

四个 β 的初始化与 Workspace 分离：

1. 只读取 train-only 目标报告的冻结结构化表征；每篇报告一条向量，不读取
   historical-test/2022。
2. 不去除 Topic/域公共分量，因为本层的职责正是发现训练域内潜在问题分类；
   但不使用已有 Topic label 监督，也不把簇命名为人工类别。
3. 用 master seed 执行 `seeded_spherical_kmeans.v1`，固定 K=4，保存质心、成员
   document ID hash、迭代次数、空簇门和簇间距离；四个归一化质心即冻结
   `beta_prototypes`。
4. 每次 forward 一次编码八个 Layer2 语义行为；`4×8` 余弦亲和度先按节点减去
   四头均值，再按 head 在 active 节点轴做 `ddof=0` z-score；以
   `temperature=1.0` softmax 后，用单次矩阵乘法形成节点证据混合，并与单位
   train-only β 原型等系数残差相加后 L2 归一化。该投影没有 trainable 数值
   权重；训练期变化仍只来自 Prompt。中心化、标准化、temperature 与残差系数
   均冻结，不根据 G0 结果搜索。

初始化不是“Prompt embedding 低相关即通过”。v1.6.1 的
`G0_INIT_TRAINABILITY.v3` 必须在固定 train-only probe 上让 16 个节点各重复
三次，并同时执行：

1. **确定性质量合同门**：schema、PIT、引用、工具审计、稀疏通道、容量和输出
   可解析性全部通过；任何调用失败都不得用 embedding 距离抵消。
2. **16 节点存活门**：每个 probe 上，每个节点至少有 1/3 次重复产生通过质量
   合同的非空金融语义贡献；任何 dead node 都直接失败。
3. **算子同构与稳定分工门**：静态检查两层对应 `operator_core` 逐字相同、16 个
   Prompt 语义区不含冻结禁词；动态检查 Layer1 节点间行为距离的 bootstrap 95%
   下界大于同节点重复噪声的 95% 上界。
4. **四头非坍缩门**：每个 probe/repeat 中任意两个 Layer2 head 的行为向量余弦
   距离均严格大于 `1e-6`。旧版更强的 between-vs-within β 正交判据保留为诊断，
   不再是未训练 workflow 的入场条件。
5. **稠密投影八节点语义消融门**：逐一删除一个 Layer2 节点、对剩余七节点重新
   计算四头投影；该节点边际定义为四个 head 中
   `max distance(full_head,ablated_head)`。八节点在全部 probe/repeat 上均须严格
   大于 `1e-6`，证明每个通用算子至少改变一个域内结论坐标。
6. **PromptPatch 机械可训练门**：对 16 节点逐一施加不落盘的原子测试 patch，
   必须只有目标节点 `trainable_context` 与 prompt/context hash 变化；节点身份、
   operator core、β投影、immutable contract、工具权限、输出 schema 和其他15个Prompt
   完全不变。测试后丢弃临时状态，不调用模型、不写正式 checkpoint。
7. **重试可恢复性门**：逐节点审计原子 attempt ledger。attempt 1 必须没有反馈；
   每个后续 attempt 的 `retry_feedback_source_attempt/status/hash` 必须与紧邻上一条
   ledger 一致，错误文本必须先按冻结规则脱敏 source/document ID、URL、路径和
   长 hash，再做截断，且不得包含失败 payload、工具结果正文、target、隐藏数据
   或能还原这些对象的业务值。每个新 activation 的工具账本必须从空状态开始；最终成功
   payload 仍须独立通过全部质量合同。报告必须列出总尝试数、失败类别、恢复节点数
   和各节点成功尝试序号；ledger 缺口、跨尝试工具继承或反馈 hash 漂移均直接失败。

教师 FeaturePack 的目标原子覆盖、严格 β 正交、loss/业务分改善与 blind
preference 不进入 G0；它们只在完成训练的候选 checkpoint 上评价。G0 PASS 的
语义仅为“网络非退化且 backward 可作用”，不是“初始化模型已答对老师报告”。

行为距离只编码节点实际产出的任务语义内容。构造行为文本时必须先删除
`schema_version/node_id/layer_id/parent_node_ids` 等运行身份，以及每个原子的
`atom_id/confidence/source_document_ids`；这些字段继续分别接受 schema、引用和
工具账本审计，但不得进入行为 embedding。否则随机 atom ID、置信度小数和来源
编号会被误计为“算子差异”或“节点内随机噪声”，污染低相关硬门。四个 α head
直接由八个去身份行为向量与 β 原型稠密投影生成，保证 α 表示当前语义而不是
运行元数据。

以下 v4/v5 诊断只保留为 v1.4 历史，不再定义 active PromptInitializer：

2026-08-01 的首 probe 诊断验证了上述收紧的必要性：全局独占能力文字投影 v3
使 Layer1 通过（between 95% 下界 `0.2182` > within 95% 上界 `0.1751`），但
四头仍未通过（between 均值 `0.1058` < within 均值 `0.1184`）；其中 H01
within 为 `0.1953`，H03-H04 between 仅 `0.0586`。该结果只来自 1/4 probe，
明确标记为 `DIAGNOSTIC_FAIL_SUPERSEDED`，不得冒充正式 specialization gate。
审计显示各 head 仍在生成全部 atom type，且同节点跨 repeat 的工具 query/source
集合大幅漂移。因此下一候选必须同时启用稀疏输出通道与下述确定性查询合同，
通过同一固定 probe 门后才能继续正式训练。

稀疏输出投影 v4 随后完成了正式 4 probe × 3 repeat × 16 node 硬门。其
Layer1 分工门通过（between 95% 下界 `0.1273` > within 95% 上界 `0.1000`），
四个 Layer2 head 正交门也通过（between 95% 下界 `0.1209` > within 95%
上界 `0.1140`），但 head 内互补门 fail closed：八个 Layer2 节点的目标原子
覆盖依次为 `2/0/0/0/1/0/0/1`，四个 head 的联合覆盖仅为 `2/0/1/1`。Trace
审计表明这不是再次发生 head 同质化，而是三个可定位的输出投影问题：

1. 节点把 query 数量、截断、缺口审计和整篇历史报告复述混入研究原子，单个
   节点可生成 10～20 条复合长原子，语义粒度远大于老师的最小目标原子；
2. 四个中心通道虽互斥，但四个边界通道独立选型后遗漏 `causal_chain`，使五类
   可解释目标原子没有被 8 个 Layer2 节点完整覆盖；
3. 历史报告应作为 prior/baseline，节点却把最近一篇历史报告当成当前结论，
   没有优先投影接近 `target_asof` 的增量状态。

因此下一且最后一个初始化候选为
`global_contrastive_sparse_capacity_projection.v5`。它保持相同 train-only
聚类、prototype、node seed、2×8 拓扑、四个 head、固定 probe、空关键词
canonical 新闻查询和全部 loss 不变，只做以下确定性 Prompt/Harness 投影：

1. Layer1 先识别相对历史 baseline 的最近增量状态；Layer2 把八个父节点压缩为
   可由时点后老师报告核验的当期研究原子。工具审计元数据不得作为研究原子，
   除非它实质改变结论的可验证边界；
2. 每个原子只表达一个可判定命题。Conflict 只含一组相反力量及 binding
   constraint，CausalEdge 只含一条 `source→relation→target`，CausalChain 只含
   一条最短完整链，Conclusion 只含一个带 horizon 的结论；
3. 四个中心节点仍使用 train-only 全局独占 atom type；边界节点先把中心节点
   未覆盖的 atom type 按簇内相对偏离与 candidate seed 分配给最匹配的 head，
   再按既有互补 medoid 规则分配其余通道。最终 8 个节点必须覆盖
   `evidence/conflict/causal_edge/causal_chain/conclusion` 全部五类；
4. 从全部 train-only FeaturePack 计算各 atom type 的逐报告中位数，并除以被
   分配到该 type 的节点数后向上取整，得到每节点每通道的硬容量；Layer1 容量
   同理除以 8。`unresolved_conflicts` 最多保留两个最重要未决项。模型超过容量
   时该次调用失败并按既定 retry 重试，不做事后截断；
5. v4 的正式失败报告是 v5 的唯一父候选。若 v5 仍未通过同一 4×3 硬门，候选
   耗尽并 fail closed，不得降低门槛、换 probe 或查看 historical test/2022 回调。

v5 已于 2026-08-02 完成正式 4 probe × 3 repeat × 16 node 执行及 RTX PRO
5000 行为向量审计，结果为 `FAIL`，不是 Qoder、工具、schema、PIT 或 embedding
执行错误：

- Layer1 分工门通过：between 95% 下界 `0.1432` > within 95% 上界
  `0.1354`；
- Layer2 head 正交门未通过：between 均值 `0.1384`、95% 下界 `0.1280`，
  within 均值 `0.1162`、95% 上界 `0.1303`，置信区间重叠 `0.0023`；其中
  H01/H02 的重复内均值距离分别为 `0.1419/0.1343`，H04 为 `0.0740`，而
  H03-H04 的 head 间均值距离仅 `0.1043`；
- 八个 Layer2 节点均稳定生成被分配类型及固定容量，但目标原子覆盖依次为
  `2/0/0/0/2/0/0/1`，四个 head 的双节点正边际全部失败；四篇 probe 的教师
  FeaturePack 均包含全部五类原子，因此失败不能解释为教师类型缺失；
- 通过的一对一语义匹配只来自 evidence 与 conclusion，conflict、causal_edge、
  causal_chain 均为零。当前 coverage gate 因而同时度量了“初始化是否形成分工”
  与“未训练 workflow 是否已经命中隐藏教师答案”，两者在本次结果中不可分；
- 所有节点又被固定为相同的空关键词新闻查询。它提高 query/source 可复算性，
  但也禁止不同能力节点主动检索各自视角的市场证据，实际把 Harness 的一部分
  研究能力冻结在 backward 可优化范围之外；
- 报告 `report_hash=643dd9d7…3a77`，正式 specialization artifact
  `artifact_hash=bf991623…5252`，输入 Context
  `28d6f1ad…1eb9`。v4/v5 候选至此全部耗尽，后续任何新门控、query 合同或
  holdout probe 设计都必须先形成新 SPEC 版本，不能把本次失败事后改判为通过。

为区分“节点退化”与“门控定义错位”，同日又在相同 12 条正式 Trace 上做了
**只读诊断性 head 内节点消融**。对每个 head 的完整五类语义原子文本，分别
删除节点 A 或 B，并在 RTX PRO 5000 上用同一冻结 embedding 重新编码；节点的
边际贡献定义为 `cosine_distance(full_head, other_node_only)`。96 个单节点文本
与诊断任务输入的 SHA256 集合逐项完全相等，且所有八个节点在 12/12 次运行中
边际均严格为正：

| Head | 节点 A 平均边际（min） | 节点 B 平均边际（min） | A/B 语义距离均值 |
|---|---:|---:|---:|
| H01 / node01+02 | 0.03438（0.01810） | 0.12340（0.07297） | 0.21862 |
| H02 / node03+04 | 0.01985（0.01274） | 0.12102（0.04266） | 0.17654 |
| H03 / node05+06 | 0.04084（0.02562） | 0.08659（0.05487） | 0.18667 |
| H04 / node07+08 | 0.11026（0.05398） | 0.02328（0.01256） | 0.17547 |

因此 v5 的八个 Layer2 节点并未发生 dead-node 或 pair representation collapse；
尤其目标覆盖为零的 node07 仍有 `0.11026` 的平均语义边际。该结果证明当前
“目标原子正边际覆盖”不能作为**未训练初始化**的纯可训练性判据，它把老师答案
逼近提前成了入场条件。此诊断不改判旧 v5 specialization，不删除旧 fail-closed
记录；它构成 v1.4.1 将 `G0 可训练性门` 与训练后的 `checkpoint 能力门` 分离的
证据。正式
embedding job 为 `16bdc8d8…b3aa4`，`result_hash=2661219a…565`，向量文件
`sha256=00ee3828…a89`，运行设备为 GPU0
`NVIDIA RTX PRO 5000 72GB Blackwell`。

v1.5.0 不复用 v5 Prompt/seed 家族。旧 Trace、旧向量和 v1.4.2 已启动的节点调用
都只能用于历史审计；新协议必须在新 config namespace 中重新产生完整 4×3 Qoder
Trace、正式 Layer1/Layer2 节点向量、稠密四头向量与 G0 报告。G0 失败即 fail
closed，不回退旧角色 Prompt，也不允许看 historical-test/2022 后回调初始化。

节点 Prompt 模板：

```text
[Immutable Contract]
PIT、安全、引用、禁止记忆化和输出Schema；不可训练。

[Node Identity]
layer_id / node_id / node_seed / initializer_version。`node_seed` 必须以十进制整数
逐字写入实际 Prompt，只作为固定顺序与同分决策锚点，不得作为任务事实、
证据或引用来源。

[Universal Operator]
operator_id / operator_core / positive_operations / forbidden_shortcuts。对应的 Layer1
与 Layer2 节点逐字相同，且语义区通过域内词汇禁入门。

[Layer Input Transform]
Layer1=problem+visible_materials；Layer2=same_problem+all_layer1_outputs。该段不可训练。

[Output Channels]
由通用算子到结构原子类型的固定投影；只约束认识论操作，不表达域内角色。

[Learned Rules]
初始为空；只能由PromptOptimizer原子更新。

[Output Contract]
固定Evidence/Conflict/Causal/Conclusion结构。
```

初始化立即保存 `initialization_manifest`：master seed、16 个 node seed、八算子
定义/hash、两层同构校验、禁词表/hash、Prompt template/hash、四个 train-only β
原型及球面聚类 manifest、相对亲和度/节点轴标准化/单位β残差稠密投影合同、
probe IDs、行为距离/噪声置信区间、16 个 prompt hash 和 Topic registry version。
β manifest 只保存成员 document ID 的稳定 hash 与聚合统计，不把标题、正文或
簇名称写入 Prompt。首 Fold 训练不重新调用初始化器；后续 Fold 只热启动上一
年度 accepted Prompt checkpoint 与冻结 β 投影。

节点输出与中继的复用身份必须包含逐节点 `rendered_prompt_hash`；网络
`context_hash` 由 16 个完整 rendered Prompt hash 生成，而不是只哈希 learned
rules。模板、node seed、算子定义、layer input transform、β投影或 learned rule
任一变化都必须生成新身份，旧 Trace 不得跨身份复用。

### 4.6 Forward 输入隔离

对目标报告 \(D_j\)：

1. 输入窗口为 `[target_publish_ts-30 days, target_publish_ts)`。
2. 从四个资料矩阵中只读取 `ann_date < target_publish_ts` 的行；同刻一律不可见。
3. 排除目标 document_id、exact duplicate、near-duplicate、目标别名和修订版。
4. 生成网络只看 canonical Topic label/code、as-of 和通用任务。
5. 有源 Topic 直接使用 registry。
6. 无源 Topic 允许冻结隔离标签器读取目标标题，但只输出高层 Topic；数字、
   方向、看多看空、推荐和核心结论任一出现即拒绝。原始标题不传入网络。
7. 封版年早期已发布报告可进入后续样本窗口，但封版年不更新 Context。
8. 输入编译结果保存 `ContextBundle`、行级引用、矩阵版本和 bundle hash。

`ContextCompiler=uniform_pit_token_budget.v1` 是本版固定 Harness 的输入算子，
不属于可训练 Context：

1. 四个资料矩阵调用同一个 selector；不存在标题、正文的专用取数函数。
2. 只展开目标 `primary_topic_code` 和可选 `secondary_topic_code` 的非空 cell。
3. 先按 `document_id` 回放截面内最后可见版本，墓碑/空 cell 撤销旧版本。
4. 在每个 channel 内按 `(document_id,content_hash)` 精确去重；双 Topic 命中
   只保留一份文本，并保留全部命中 Topic 的审计字段。
5. 30 日窗口固定分为 `[0,3)、[3,7)、[7,14)、[14,30]` 四个时间带，按
   “每带取一条”的轮转顺序重复选择；带内按 `ann_date` 降序、
   `content_hash` 升序，既不学习权重也不做参数搜索。
6. 每个 channel 独立使用 12,000 个确定性估算 token，四通道总上限 48,000；
   单条记录上限由 `channel_budget / 4` 推导，不另设自由超参。
7. 超长文本只在 bundle 中做确定性 head-tail 截断，矩阵原 cell 与
   `content_hash` 不变；记录 `source_estimated_tokens/visible_estimated_tokens/
   truncated`，使信息损失可审计。
8. token 估计器固定为 `cjk_aware_estimator.v1`，不依赖 Provider tokenizer，
   避免同名模型静默换 tokenizer 改变训练样本。
9. 任何未使用预算不跨 channel 迁移，保证四通道信息容量等权且编译结果可复现。

该设计不是“标题矩阵专项消融”或任意 top-k 搜索。其业务目的只有两个：
把有限上下文容量公平分配给四种报告信息视角，并确保 30 日内的新近信息与较早
背景同时可见。未来若学习 token 分配、路由、时间带或工具调用，必须另立
强化学习 SPEC，不能在本深度学习基线中悄悄改变。

新闻 MCP 不复用该 selector，也不占用上述 48,000 token。v1.4 的工具调用主体、
边界与回放合同如下。

#### 4.6.1 样本级本地数据 Bash

- 运行器先通过 `MatrixAdapter + ContextCompiler` 生成当前样本的四通道 PIT
  快照，再把快照物化到该节点隔离 workspace 的 `data/`；Qoder 不挂载项目根、
  `.data/raw`、目标 FeaturePack、其他样本或 checkpoint 目录。
- 节点通过 Bash 运行冻结的 `python3 bin/query_local_data.py`；每节点每样本最多
  一次，结果最多 30,000 字符。基线初始化与 Prompt-only 深度学习阶段，样本请求
  会给出唯一 canonical argv：固定 30 日、无 channel/topic/keyword/document
  过滤、`match_mode=all`、`limit=20`。节点可以不调用，但一旦调用必须逐字复制
  canonical argv；query hash 不一致即使 PIT 合法也视为 activation 身份漂移。
- 查询器只读样本快照，稳定排序并输出 `query_hash/result_hash/document_ids`；
  audit 由运行器回收。直接访问 workspace 外路径、修改文件或调用网络均使样本
  失败。该 Bash 是“查询已获准矩阵快照”的 I/O 原语，不是绕过 matrix 层。
- CLI 必须清空 `user/project/local` settings sources，避免用户级 `Bash(*)` 或
  隐式插件扩大权限；两个 allow rule 必须编码在同一个 `--allowed-tools` 参数中，
  防止重复参数在 CLI 解析时互相覆盖。精确
  `Bash(<canonical argv 的 shell 字符串>)` 权限规则之外，还必须通过样本 workspace
  内的临时 Qoder runtime plugin 加载确定性 `PreToolUse` 守卫；该 plugin 只包含
  manifest、hook 声明和守卫脚本，使用 `--plugin-dir` 逐调用加载，不安装到用户
  目录、不声明 skill/agent/MCP，也不属于 AQH plugin 架构。守卫在命令执行前逐字
  比较 `tool_input.command`，并把命令 hash、允许/拒绝状态写入样本 workspace 的
  回收账本；守卫允许记录必须与查询器 audit 一一对应。任何其他 Bash、任一拒绝
  记录、漏记或数量不一致都使 activation 失败，不能由最终 JSON 正确或 Prompt
  自律抵消。
- “Bash 只查询一次样本快照”同时意味着绝对禁止用 Bash 做 JSON 构造、格式化、
  语法检查、打印或输出回显，也禁止 `cat/echo/python -c/heredoc/管道/重定向`、
  重复 canonical 查询及任何前后拼接；最终 `node_output.v1` 必须由模型直接作为
  response 返回。该项只是把既有唯一命令 allowlist 的含义写明，不新增行为约束。

#### 4.6.2 新闻 MCP

- Qoder 使用本次调用内联的 `--mcp-config`、`--strict-mcp-config` 与
  `--allowed-mcp-server-names aqh_market_data`；不读用户级或项目级隐式 MCP。
- 每节点每样本最多调用一次 `search_market_news`，也允许不调用。样本请求给出
  canonical 参数：`as_of=target_asof-1ns`、`lookback_days=30`、空关键词、
  `match_mode=all`、`limit=20`；一旦调用必须逐项复制。MCP 进程另注入本样本
  `target_asof`，并硬拒绝
  `resolved_as_of >= target_asof`，所以节点不能通过日期参数读取同刻或未来新闻。
- MCP 结果继续受条数、单条字符与总字符预算约束；每次调用保存
  `query_hash/result_hash/corpus_version/returned_document_ids`。节点引用新闻时，
  `source_document_ids` 必须来自实际返回项，不能凭空构造。

#### 4.6.3 Prompt 与工具状态

每个 Layer1/Layer2 节点 Prompt 都必须同时说明上述两种查询方式、PIT 截止、
调用预算、canonical query 和引用规则。工具 availability、schema、budget 与
server command 是冻结 Harness；是否调用以及如何把同一确定性检索结果转成结论
属于节点在当前 Prompt 下的 activation。改变关键词、窗口、截止或 limit 属于
未来 Harness/RL 路由课题，不进入当前深度学习基线。Backward 仍只能修改 Prompt
描述，不能修改工具代码、权限、预算、canonical query 或 MCP corpus。工具进程、
Bash 历史、query cache 和返回正文均不进入 checkpoint；只有合同 hash 与审计
ledger 进入 Trace。

### 4.7 Loss

\[
L=L_{fit}+L_{residual}+L_{orth}
\]

\[
L_{fit}=1-\cos(e(\hat y_{thesis}),e(y_{thesis}))
\]

\[
L_{residual}=1-F1_{symmetric}(
\text{matched explainable atoms of }\hat y,
\text{matched explainable atoms of }y)
\]

\[
L_{orth}=
\operatorname{mean}_{h\ne k}\cos(\tilde\beta_h,\tilde\beta_k)^2,
\qquad h,k\in\{1,2,3,4\}
\]

- `fit` 只衡量核心主旨方向。
- `residual` 衡量 Evidence、CausalEdge、CausalChain、Condition、Conflict 和
  Conclusion 的对称未覆盖，既惩罚漏项也惩罚无依据罗列。
- `orth` 使用一个自然月 batch/acceptance replay 内跨样本、跨重复得到的四个稳定
  行为中心；先去四头公共分量得到 \(\tilde\beta\)，不用 Prompt embedding 或
  initialization centroid 冒充训练期行为。
- `residual` 的生产态语义 matcher 固定使用 Sol xhigh；模型只返回同类型、
  一对一的可信 atom pair 与审计理由，确定性 `LossEngine` 独立计算
  precision、recall、F1 和 loss。
- `innovation_residual` 不反传。
- 节点塌缩、行为不稳定和严重失败作为硬门，不增加第四个加权 loss。

### 4.8 外部业务评价器

\[
S_{total}=0.20S_{data}+0.30S_{logic}+0.50S_{conflict}
\]

\[
S_{logic}=0.50S_{edge}+0.30S_{chain}+0.20S_{condition}
\]

数据覆盖：

1. 语义/embedding 只做候选召回。
2. 候选对强制检查实体、指标、时间、频率、单位、值、方向和比较口径。
3. `same_metric=1.0`、
   `same_concept_different_measure=0.70`、
   `valid_proxy=0.40`、
   `unrelated/contradictory=0`。
4. Hungarian 一对一匹配，防止一个答案证据覆盖多个目标证据。
5. 计算 precision、recall 和 F2。

核心矛盾匹配 forces、binding constraint、dominance、transmission、horizon 和
reversal。LLM 只判断冻结候选对，不直接输出总分。

### 4.9 Backward

训练目标是期望 loss：

\[
J(C)=\mathbb{E}_{\omega}[L(F(X;C,\omega),Y)]
\]

#### `optimizer.zero_grad()`

每个自然月 batch 开始：

- 读取月初冻结 checkpoint。
- 清空 16 个 `GradientBuffer`。
- 清空上一月 tool runtime/audit buffer，并为当前样本创建全新 workspace。
- batch 内 Context 不变。

#### `loss.backward()`

每篇目标完成后，将误差拆为：

- missing evidence / wrong evidence；
- missing edge / chain / condition；
- wrong core conflict / dominance；
- unsupported conclusion；
- duplicate contribution；
- explainable residual / innovation residual。

归因规则：

- 错误项归因给生成它的 Layer 2 节点。
- 漏项先分配给与目标项语义最近的稳定 \(\beta\) head，再在该 head 的八节点
  稠密权重、算子输出能力和历史边际覆盖上选择责任最大的 Layer2 节点；同分由
  node seed 决定。
- 重复项同时进入相关节点的正交 gradient。
- Layer2 虽读取全部 `parent_node_ids`，但 backward 只把责任传播给同一
  `operator_id` 的 Layer1 对应节点；否则一个错误会无差别污染八个通用算子。

每个节点输出：

```yaml
node_id: string
loss_type: string
positive_examples: [stable_atom_id]
negative_examples: [stable_atom_id]
missing_patterns: [string]
redundant_with_nodes: [node_id]
desired_behavior_delta: string
source_report_ids: [document_id]
confidence: number
```

自然月汇总不得把重复错误压成集合后丢失支持度。`NodeGradientSummary` 额外保存
`event_count/actionable_event_count/positive_constraint_count`，以及按
`loss_type`、`desired_behavior_delta` 的稳定计数。只有
`actionable_event_count>0` 的节点进入 Optimizer；同一节点已经正确命中的正向
事件仍随请求传入，作为 patch 不得破坏的行为约束。仅含 `positive_match` 或
`propagated_positive_match` 的节点不生成候选，这不是跳过 backward，而是避免
把“保持正确”误当成“必须修改”。

#### `optimizer.step()`

1. 固定独立 Optimizer Agent 为每个受损节点提出一个最小 PromptPatch。
2. patch 只能修改 `trainable_context` 中的一条原子规则。
3. patch 不得出现具体报告标题、document_id、日期、数字或单篇结论。
4. 每个 patch 独立在训练 replay buffer 上验证。
5. 接受条件：总 loss 降低、三个分项均不恶化、PIT/引用/记忆化/工具审计检查
   通过、严重失败率不提高、四头正交与八算子稠密消融边际不退化。
6. 多 patch 联合回放退化时执行确定性 backward elimination：先按个体
   `mean_delta_total` 从弱到强、同分按 `node_id` 排序，每次移除一个最弱 patch
   并重放剩余子集；接受第一个通过全部同一门限的最大子集。若所有多元素子集均
   失败，才回退到个体改善最大的已接受单 patch。
7. 原子保存完整网络 checkpoint。

**稀疏自然月分支**：当该月完成 forward 的唯一训练样本少于
`acceptance_replay_samples=4` 时，流程在 `loss.backward()` 后确定性终止为
`ATTRIBUTION_ONLY_NO_STEP`。本月 GradientBuffer、loss 分解、节点责任和输入
hash 仍写入只读 attribution artifact；随后强制满足：

- `PromptPatch count = 0`；
- `replay count = 0`，无 acceptance verdict；
- `optimizer_step_executed = false`；
- 月末 `context_hash == month_start_context_hash`；
- 不跨月补样、不复制样本、不把本月梯度带入下一月。

这不是 `INCONCLUSIVE` 或 `REJECTED` checkpoint：二者都意味着曾形成并评价候选
step；稀疏月根本没有候选 checkpoint。若实现层观察到任何 Prompt/context
变化，整月 run 必须 fail closed。

首版没有 momentum、学习率、半衰或 memory。

#### 外层 epoch 与 early stopping

一个 epoch 是 2016-06-26～2021-03-31 全部可更新自然月的一次按序重放。每个
epoch 从当前 `best_state` 开始；月内仍严格执行上述零梯度、逐篇 forward/
backward、月末 replay/step，不改变样本或月度流程。epoch 末将候选状态和
`best_state` 在固定 2021Q2 的 94 篇样本上各重复三次并交错比较：

\[
\Delta L^{epoch}_{j,r}=L(C_{candidate};j,r)-L(C_{best};j,r)
\]

- `ACCEPTED`：候选成为新的 best，patience 归零；下一 epoch 从新 best 开始。
- `REJECTED/INCONCLUSIVE`：候选不进入下一 epoch，恢复 best，patience 加一。
- patience 达到 3：训练停止并返回 best，而不是最后一个候选。
- 2021Q2 固定 `allow_backward=false`，PromptPatch/GradientBuffer/Context 更新数
  必须为零。
- 20 epoch 保险上限先到时不视为收敛，返回
  `AWAITING_MAX_EPOCH_ALIGNMENT` 并停止下游封版。

该事务式回滚是因为当前 Prompt 更新是 append-only：若让未通过验证的规则继续
成为下一 epoch 起点，它不能像连续权重那样自然撤销，会把验证过拟合永久写入
后续候选。epoch/batch 身份含 epoch 序号，使三次未改善是三个独立候选尝试，而
不是重复读取同一 cache。

### 4.10 随机性与 checkpoint 接受

旧、新 checkpoint 使用完全相同的报告集合，交错运行，每篇各重复三次：

\[
\Delta L_{j,r}=L_{new,j,r}-L_{old,j,r}
\]

新 checkpoint 只有同时满足以下条件才接受：

- 平均 \(\Delta L<0\)。
- 配对 bootstrap 95% 置信区间上界 < 0。
- 三个 loss 分项均不恶化。
- 严重错误率不提高。
- PIT、引用、Prompt 记忆化和 schema 门通过。

否则：

- `REJECTED`：显著退化。
- `INCONCLUSIVE`：改善没有超过随机噪声，保留旧 checkpoint。

节点与 head 专业化：

\[
\beta_h=\mathbb{E}_{j,r}[Embed(\alpha_{j,h,r})]
\]

\[
\sigma^2_{within,h}=Var_r[Embed(\alpha_{j,h,r})]
\]

只有 head 间差异的置信区间稳定大于 head 内重复随机波动，才认定 \(\beta\)
专业化；全部八个 Layer2 算子还必须在稠密投影中保持正消融边际。Prompt 文本
embedding 只写入诊断报表，绝不单独触发接受。

### 4.11 Checkpoint

```text
context_checkpoint/
├── graph_manifest.json
├── resolved_config.json
├── initialization_manifest.json
├── nodes/
│   ├── layer1_node01/
│   │   ├── immutable_contract_hash.txt
│   │   ├── trainable_context.md
│   │   └── universal_operator.json
│   └── ...
├── beta_projection_manifest.json
├── beta_behavior_centers.parquet
├── topic_registry_version.json
├── matrix_versions.json
├── model_vintage.json
├── loss_and_evaluator.json
├── optimizer_audit.jsonl
└── checkpoint_manifest.json
```

manifest 至少记录：

- `checkpoint_id/config_hash/dataset_hash`。
- `checkpoint_role=annual_accepted`、`serving_year`、
  `parent_checkpoint_id/parent_checkpoint_hash`；首 Fold 的 parent 显式为 null。
- 16 个 context/prompt hash。
- `train_asof/label_cutoff/serving_start/serving_end`。
- 四个资料矩阵和 Topic registry 版本。
- 本地 Bash/MCP 工具合同 hash、matrix snapshot hashes、MCP corpus versions，
  以及训练/replay 的 query/result audit ledger hash；不把工具返回正文写入
  checkpoint。
- qodercli 版本、模型名、provider metadata 和 canary vintage。
- extractor/evaluator/embedding/readout 版本。
- optimizer step、replay 样本和接受统计。

workspace、单篇全文和 GradientBuffer 不进入正式 checkpoint。

年度热启动只复制上一年度 **accepted** checkpoint 中的 16 个 Prompt 描述、
八算子身份与冻结 β 稠密投影，并生成新的 Fold state：

1. 校验 parent 的 `serving_end` 早于新 Fold 服务期、Prompt/hash/模型身份完整。
2. 新 Fold 可以在其训练窗口中使用已经滚入历史的信息，但先重新建立
   dataset/registry/config 身份；不得把 parent 的旧 config hash 冒充新 run。
3. 清空 GradientBuffer、replay cursor、样本 workspace、工具进程/查询历史、
   Optimizer runtime 和所有临时行为中心。v1.4 没有 momentum、半衰或 memory。
4. 保存 `parent_checkpoint_id/hash`、逐节点 parent/new prompt hash 与 β 投影
   hash；热启动前后 Prompt 与投影必须逐字/逐值一致，直到新 Fold 的第一个
   accepted patch（patch 仍只改变 Prompt）。
5. 若无合法 parent，不得静默冷启动；只有首 Fold 明示使用 PromptInitializer。

中继保护：

- `.resume` 原子保存 `epoch_index/next_month_index/current_state/best_state`、
  `best_context_hash/patience_count/epoch_records/month_records` 及当前待 embedding
  phase；中断后不得从 epoch 1 重跑。
- provider circuit 独立原子保存 OPEN/CLOSED generation、首次触发时点、触发
  attempt/envelope hash、后续事件集合与恢复 canary manifest hash。该运行门不进入
  Prompt checkpoint，但其 lineage 必须进入对应 stage outcome；OPEN 时不得绕过
  node/sample/月/epoch resume 创建新调用。
- 月完成后先保存 current state 和游标；epoch 验证完成后再事务式提交 best 或
  回滚。任何 state/hash/游标不一致均 fail closed。
- sample Trace 和 candidate/baseline Trace 回放比较完整 `_bundle_payload` 的
  canonical JSON hash；JSON 数组在 Python 内存中表现为 tuple 或 list 不构成内容
  漂移。该规则只消除序列化容器类型伪差异，任何字段、数组顺序、字符串、数字或
  `bundle_hash` 变化仍 fail closed，禁止靠删除 Trace 重新调用模型规避审计。
- 正式 annual checkpoint 只保存早停恢复后的 best；未通过 Q2 early-stop 门的
  epoch candidate 不得写成 `annual_accepted`。

v1.6.1-p3 只增加一次跨旧训练身份的**结构性 no-op 前缀迁移**，不放宽一般
resume 身份门。只有下列条件全部成立，才允许把当前 active `.resume` 重锚到
p3 身份并从下一自然月继续：

1. 目标必须是当前 `flash_baseline` p3 的精确 config/dataset/训练 anchor/model
   vintage/初始 Context；源必须命中 SPEC 冻结的 v1.6.0 resume、batch manifest
   与 attribution 文件 SHA256 白名单。其他身份仍直接 fail closed。
2. 源 cursor 只能位于 epoch 1 的起始连续前缀，`epoch_records=[]`、patience=0；
   源 current/best/initial Prompt hash、通用八算子、β原型和稠密 head 投影必须与
   当前 p3 初始化状态逐项相同。瞬态 β behavior centers、config 与 model vintage
   不复制到目标状态。
3. 每个被跳过月的 `batch_id/calendar_month/document_ids/sample_count` 必须与当前
   FormalCorpus 的同位置月批逐项相同，且 `sample_count <
   acceptance_replay_samples=4`。当前白名单只含 2016-06 的唯一文档，不允许把
   任意正常月份或非前缀月份标为 no-op。
4. 源月记录和 attribution 必须同时证明 `ATTRIBUTION_ONLY_NO_STEP`、
   `PromptPatch=0`、`replay=0`、`optimizer_step=false`、`context_updated=false`、
   `context_hash_before==context_hash_after==当前初始Context`；batch/attribution
   自身 hash 与源 resume 引用必须闭合。任一不一致都拒绝迁移，不能降级重跑或
   静默删除 resume。
5. 替换 active resume 前，先按源 bytes SHA256 将原文件逐字归档到
   `resume_migrations/<migration_id>/source.resume.json`，并写不可变 migration
   manifest，保存源/目标身份、源 batch/attribution 路径与 hash、全部 gate 结果、
   目标 cursor/resume hash。归档已存在时必须逐字一致，保证重启幂等。
6. 目标 state/current/best 全部使用当前 p3 初始化状态；目标 month record 明示
   `result_origin=verified_structural_noop_prefix_reuse`、当前模型未执行该月 forward、
   源 forward 未用于 optimizer、导入梯度数为0。源 GradientBuffer 只读保留，
   不跨月进入 2016-07。

因此，一般规则仍是“身份不一致即 fail closed”；上述动作不是加载旧 state 继续
优化，而是对已经由样本数阈值决定为恒等映射的历史游标做有证据、可逆审计的
重锚。若任何结构条件不成立，系统必须保留原 `.resume` 并停止等待人工处理。

- 每篇样本完成后原子保存 forward 状态。
- 每个自然月 step 后原子保存 Context、GradientBuffer 汇总、replay 状态和
  当前游标。
- 正式 checkpoint 完成后清理对应 `.resume`。
- resume 身份与 config/dataset/checkpoint hash 不一致时 fail closed。

### 4.12 模型消融

Flash 基线通过后执行两阶段消融：

1. `transfer`：保持同一 Flash Context checkpoint，只替换 workspace model，
   衡量 Context 跨底模迁移。
2. `native_retrain`：只有 transfer 有价值的候选，才从同一 initializer 原生
   重训，衡量能力上限与成本。

候选：

- `DeepSeek-V4-Pro`
- `GLM-5.2`
- `Kimi-K3`
- `codex -m gpt-5.6-sol --config reasoning-effort=high`

其中 Codex 候选属于“激活函数/节点模型”专项消融，不属于当前
`flash_baseline`。为避免只增加未启用候选也改变首 Fold 的 config hash，它只在
2022 统计完成、用户通过 `AWAITING_POST_2022_ALIGNMENT` checkpoint 后注册进
同一份 config 并生成新的独立 experiment identity；不得回写或重键当前基线。

除 `models.workspace.model` 外，dataset、seed、initial prompts、evaluator、
network、token budget、loss、样本顺序和 canary 协议保持不变。每个模型使用
独立 cache identity，禁止混合结果。

## 5 数据合约

### 5.1 四个同构报告矩阵

所有矩阵统一为：

\[
X^{(v)}:
(\text{ann\_date},\text{biz\_date},\text{document\_id})
\times \text{topic\_code}
\rightarrow \text{cell content}
\]

| 逻辑键 | 单元格内容 | 首版计划 matrix | 状态 |
|---|---|---|---|
| `title` | 标题文本 | `mac_cn_doc_research_pit_title` | `[代码完成/待Terra封版构建]` owner-derived |
| `body` | Article+Report统一清洗正文 | `mac_cn_doc_research_pit_body` | `[代码完成/待Terra封版构建]` owner-derived |
| `summary` | 完整八段 FeaturePack 的稳定序列化文本 | `mac_cn_doc_research_pit_summary` | `[代码完成/待Terra封版构建]` owner-derived |
| `reference` | EvidenceItem 的稳定序列化文本 | `mac_cn_doc_research_pit_reference` | `[代码完成/待Terra封版构建]` owner-derived |

结构硬约束：

- index 固定三层且顺序一致。
- columns 只包含 `topic_code`，四矩阵共享同一 Topic registry 快照。
- 每个单元格只对应一篇文档在一个 Topic 下的该视图内容。
- 一篇双 Topic 文档在同一行的两个 Topic 列写入相同视图内容。
- `source_v_id/author/title_source/source/hash` 等进入 sidecar
  `DocumentRegistry`，不进入矩阵列。
- 四个资料矩阵的 index 与 columns 必须逐项相等。
- 新 Topic 注册后四矩阵一起扩列；`effective_from` 前为空，封版年不倒填历史。
- 训练只通过 `MatrixAdapter(..., keep_ann=True)` 消费。
- 构建只通过 `BaseMatrix/MatrixRunner/MatrixBuilder`；禁止手写 parquet 或 md。
- 新闻不是第五个同构矩阵，不参与 index/columns 对齐，也不进入 TopicRegistry。

### 5.2 源矩阵与 owner-derived 矩阵

事实源 Word 事件先统一进入
`mac_cn_doc_research_word_pit_text`。标题、正文、摘要、参考四者都依赖同一
Terra Topic/清洗/八段 staging，因此四个正式资料矩阵均属于本研究
owner-derived matrix；不能把标题或正文绕过 TopicRegistry 单独构建。

owner-derived 规则：

- Terra xhigh 的语义清洗、Topic/质量标注和八段抽取首先进入带
  config/model/prompt/input hash 的冻结 staging artifact。
- 清洗输入先由确定性程序切成 `source_span_id`；Terra 只输出每个 span 的
  `keep/drop` 与理由。clean body 只能逐字拼接源 span，不接受生成式改写。
- 确定性校验器验证八段 schema、引用、document_id 和 PIT 后，才允许投影为
  summary/reference matrix。
- 最终训练消费者仍只读 MatrixAdapter，不直接读 staging cache。
- owner code 固定 `AGENT_MARKET_RESEARCH_TRAINING_V1_3`，必须保存 derivation、
  upstream matrices 和 rebuild hint。
- CP1 必须先验证 owner-derived 文本矩阵的 class-base 回放路径；未通过前不得
  用 CacheWriter 结果冒充矩阵。

### 5.3 市场新闻工具侧 PIT 检索语料与 MCP

#### 5.3.1 raw 事件合同

事实源是米筐交付的 Smartag 新闻分析 CSV。V4.2 中文手册确认新闻主体、事件、
公司、概念、产品、行业、事件-主体、人物和地区九类表，并规定每张表都有
`A/U/D` 操作状态。raw 固定落在
`ricequant/cn_news_smartag/<table>/{year}.parquet`：

- `A` 表示新增版本，`U` 表示更新后的可见版本，`D` 表示墓碑。
- raw 不按业务主键覆盖旧行；幂等键固定为
  `(source_file_sha256,source_row_number)`。
- 不同压缩包 SHA 可能承载逐行语义完全相同的重复交付。raw 仍保留两份交付
  血缘；matrix 先按表内全部业务字段的稳定序列摘要识别整包完全重复，按
  `(source_path_rel,source_file_sha256)` 字典序只保留一份。去除完全重复后仍在
  同一业务主键与 `news_ts` 出现不同语义版本，才定义为不可判定同刻冲突并
  quarantine；不得用本地 capture 顺序猜供应商先后。
- 新闻与标签按 `news_ts` 年分区；概念、事件、地区等字典按 `update_time`
  年分区。
- `capture_ts/source_file_name/source_path_rel/source_file_sha256/
  source_row_number` 只提供本地交付血缘，不进入矩阵单元格。
- 同一业务主键在截面 \(T\) 的状态按
  `(news_ts,capture_ts,source_path_rel,source_file_sha256,source_row_number)`
  排序后执行 A/U/D；最新状态为 D 时不进入矩阵。
- 同一 `news_ts` 跨文件冲突只能得到确定性本地顺序，不能证明供应商真实先后；
  readiness 必须报告此类冲突，非零时停在数据 checkpoint。

当前已经落地：

- `news_info`：25 个交付文件、30,517,283 行；实际 `news_ts` 覆盖起止为
  2014-01-01～2024-06-30。
- 八张标签表：200 个交付文件、166,510,921 行。
- `concept_dictionary/concept_stock/event_dictionary/region_dictionary`：
  43,360 行。
- 229 份 import manifest 全部为 `success`；13 张表的 manifest 行数与 116 个
  年分区 Parquet footer 行数逐表完全一致，总计 197,071,564 行。
- 交付文件名不是业务月份：`20231201.tar` 实际重复交付 2023-11，
  `20240101.tar` 才承载 2023-12，最后一个 `20240701.tar` 的实际最大
  `news_ts` 是 2024-06-30。覆盖判断只认 `news_ts`，不从文件名外推。

供应商交付中的新闻与标签当前全部是 `A`，但实现和测试仍必须保留 `U/D`
回放语义，不能把本批历史分布写成永久假设。
产品手册另提到国标、中信、申万行业扩展表但没有给字段结构，实际文件到达前
不注册、不猜字段。

第二个 source adapter 是米筐 `rqdatac_news` 的
`news.get_stock_news`，raw 数据集固定为
`ricequant/cn_cs_news_sentiment/{year}-{month}.parquet`：

- 从 `2024-07-01` 起接续 Smartag 实际覆盖至 2024-06-30 的历史段；该月由
  RiceQuant API 明确补齐，不冒充 Smartag 历史交付，也不制造跨源重叠。
  Smartag 另有 2023-01-01～2023-01-30 交付缺口，2023-01-31 起恢复可检索
  记录；当前没有相邻 API adapter 补齐该早期缺口。
- `ann_date=datetime`（米筐新闻时间戳），`biz_date=original_time`（新闻发布
  时间），raw 关联身份为 `(news_id,secu_code)`；检索文档身份按 `news_id`
  聚合为 `ricequant:api-news:{news_id}`，避免同一标题因关联多只股票重复占满
  Top-K。关联股票集合与去重数量作为可审计 side evidence 保留。
- raw 主键固定 `(secu_code,datetime,news_id)`；股票代码标准化为 SH/SZ 后缀。
- API 原生只提供标题，不提供摘要或正文；新闻级/公司级情绪及相关度只保留为
  raw 审计字段，不成为 Topic、训练标签、loss、权重或重要新闻排序捷径。
- AQH 增加 `capture_ts/source_api/query_start/query_end/pit_valid`；
  `pit_valid=False` 的时间倒挂记录必须 quarantine。
- 完整自然月最多 100 只股票一批，只在内存中聚合一个月；任一 batch 失败时
  整月不写，全市场整月空结果硬失败。封闭月默认跳过，当前开放月从月初重拉并
  原子替换，日常增量不得强制重拉全部历史月。
- 2026-08-01 对 5 个本地账号逐一执行最小查询，均返回
  `latest date allowed 20241231`；因此当前实际覆盖只到 2024-12-31。该授权
  水位恰好覆盖本研究最后一个封版年 2024；2025+ 仍是数据源层的真实限制，
  但位于项目 `research_end_exclusive=2025-01-01` 之外，不能再作为项目 blocker，
  也不能被表述为“2025 全年无新闻”。

#### 5.3.2 无 Topic 的检索语料

Smartag 当前 `news_info` 只提供标题与摘要，没有新闻正文。v1.3.0 将其构建为
matrix 层的工具侧、分区式 PIT 检索语料
`ricequant_cn_market_news_pit_search`；v1.2 的主动 Topic 新闻矩阵已废弃，
不再注册或构建：

```text
document_id = "ricequant:smartag:news:" + news_id
ann_date = news_ts
biz_date = news_original_ts
canonical_title = first_nonempty(news_title_cn, news_title)
summary = normalize_nullable_text(news_summary)
search_text = canonical_title + "\n\n" + summary
```

RiceQuant API 新闻使用同一 `MarketNewsItem` schema，但投影固定为：

```text
document_id = "ricequant:api-news:" + news_id
ann_date = datetime
biz_date = original_time
canonical_title = normalize_nullable_text(title)
summary = ""
search_text = canonical_title
related_secu_codes = sorted_unique(secu_code)
related_security_count = count_distinct(secu_code)
```

两个 adapter 必须先各自完成 PIT/quarantine，分别落
`ricequant_cn_market_news_pit_search` 与
`ricequant_cn_stock_news_pit_search`；查询器再把两个 source corpus version
哈希为联合 corpus version。MCP 不因来源类型加权。跨源若未来出现时间重叠，
只允许基于规范标题、业务
时间、来源和 URL 的确定性 duplicate sidecar 去重，不允许用 LLM 猜同一事件。

单条可检索记录包含：

| 字段 | 语义 | 是否返回给工具调用方 |
|---|---|---|
| `ann_date` | 新闻在数据源中的首次/本次可见时点 | 是 |
| `biz_date` | 原始新闻业务时点 | 是 |
| `document_id` | 稳定事件身份 | 是 |
| `title/summary/search_text` | 规范标题、摘要、检索文本 | title/summary 是，search_text 否 |
| `source/url` | 来源与原始链接 | 是 |
| `whitelist_flag` | 供应商白名单证据 | 是，作为排序解释 |
| `max_event_importance` | 截面可见事件标签中的最高重要度 | 是，作为排序解释 |
| `event_codes/event_names` | 截面可见事件标签集合；corpus 内以 ASCII Record Separator 稳定编码 | 是，解析后限长 |
| `related_secu_codes/related_security_count` | API 新闻关联股票集合与去重数量；Smartag 为空/0 | 数量作为排序解释，代码集合默认不返回 |
| `content_fingerprint64` | corpus 内的确定性内容指纹 | 是；不是密码学来源校验 |
| raw 捕获与文件血缘 | 重建/审计 | 否，保存在 sidecar manifest |

该语料与四个报告矩阵的区别是：没有 `topic_code` 轴，不形成固定特征通道，
不进入 `ContextCompiler`，也不要求与报告矩阵 index 对齐。它仍属于 matrix
数据层，MCP 只能调用公开检索适配器，不得直接读取 `.data/raw`。

构建与 PIT 规则：

1. Smartag raw 按年度/row-group、RiceQuant API raw 按月流式读取；禁止把全部
   历史新闻一次性转为 pandas。
2. 先按 §5.3.1 回放 `A/U/D`；查询截面只保留 `ann_date<=as_of` 的最后可见活动
   版本，墓碑撤销旧版本。
3. 先按整包业务字段序列摘要去除语义完全相同的重复交付，并在 manifest 记录
   重复 source、冗余行数和保留 source；该步骤只折叠交付副本，不覆盖 A/U/D。
4. 标题与摘要同时为空、`biz_date` 缺失、`ann_date<biz_date`、去除完全重复后
   仍无法确定同刻版本顺序的记录进入 quarantine；不以 capture time 或本地文件
   时间猜业务时点。
5. 事件标签只有在 `label.news_ts<=record.ann_date`，且对应事件字典
   `inclusion_date<=record.ann_date` 时才可贡献重要度；晚到标签或未来才纳入的
   字典项不回填早期新闻。没有合法重要度证据时证据为空，而不是丢弃新闻。
6. 不读取公司、人物、概念、地区或行业标签做 Topic 分类；不调用 LLM 打标签。
   RiceQuant 情绪、相关度和三分类权重同样不得参与 Topic 或训练。
7. RiceQuant API 同一 `(news_id,datetime)` 的标题、业务时点、来源或 URL 冲突
   时整体 quarantine；无冲突时按 `news_id` 聚合不同 `secu_code`，用去重股票
   数形成 `related_security_count`。该数只表示市场覆盖广度，不表示方向或情绪。
8. 语料按 `ann_date` 分区并按
   `(ann_date,document_id,content_fingerprint64)` 稳定排序，使日期过滤只扫描
   相交分区。
9. 构建必须生成 corpus version、源文件 hashes、重复交付计数、记录数、quarantine 分原因
   计数、字段统计和可重放命令；禁止手写 parquet 绕过 matrix runner。

#### 5.3.3 无状态检索合同

MCP 暴露一个只读工具：

```yaml
name: search_market_news
arguments:
  as_of: ISO-8601 date-or-datetime       # required
  lookback_days: integer                 # required, 1..3650
  keywords: [string]                     # optional; empty => important mode
  match_mode: all|any                    # default all
  limit: integer                         # default 20, max 100
result:
  resolved_window: object
  mode: keyword|important
  corpus_version: string
  query_hash: sha256
  result_hash: sha256
  items: [MarketNewsItem]
  truncated: boolean
```

日期语义固定为：

- `as_of` 为日期时，按 `Asia/Shanghai` 当日闭市端
  `23:59:59.999999` 解析；为带时区 timestamp 时先转换到该时区。
- 查询窗口为 `(resolved_as_of-lookback_days, resolved_as_of]`，筛选字段只用
  `ann_date`。`biz_date` 仅随结果返回，不替代可见时点。
- 服务禁止使用系统当前时间作为缺省值；缺 `as_of` 或 `lookback_days` 直接
  参数错误。
- `as_of` 解析结果不得晚于 `latest_supported_news_as_of=2024-12-31` 日终，
  且必须严格早于 `research_end_exclusive=2025-01-01 00:00:00`；越界直接
  `OUTSIDE_FROZEN_RESEARCH_HORIZON`，不得返回空列表让调用方误判为“没有新闻”。

关键词模式：

1. 对关键词和 `search_text` 做 Unicode NFKC、ASCII lowercase 与空白折叠；
   中文按字面子串匹配，不依赖英文分词器。
2. `all` 要求每个去重关键词至少命中一次，`any` 要求至少一个命中。
3. 排序不做不可解释加权，固定为：
   `全部关键词命中标题` → `标题命中关键词数` → `全文总命中次数` →
   `max_event_importance` → `whitelist_flag` → `ann_date` →
   `document_id`，均按前项优先的字典序排列。

无关键词的重要新闻模式：

1. 不做 Topic 过滤，也不把 1,700 万行主动注入上下文。
2. 排序固定为：
   `max_event_importance` → `whitelist_flag` → `distinct_event_count` →
   `related_security_count` → `有摘要` → `ann_date` → `document_id` 的字典序。
   Smartag 的 `related_security_count=0`；RiceQuant API 没有事件标签与白名单时，
   关联股票数是其唯一结构化市场广度证据，防止重要模式退化成纯“最新新闻”。
3. `whitelist_flag` 只是来源质量证据，不等同于事件重要性，因此不能覆盖更高
   `max_event_importance`；没有供应商重要度证据的新闻仍保留，并由白名单、摘要
   完整度和时间继续排序。

两种模式都必须：

- 先做 PIT/date filter，再做文本匹配与排序。
- 返回 title、summary、source、url、ann/biz date 和排序证据，不返回 raw 行。
- 单条工具输出标题最多 300 字符、摘要最多 1200 字符；匹配和排序仍使用 corpus
  中的完整规范文本，截断只作用于返回载荷并设置 `content_truncated=true`。
- 在 `limit` 之外再受 `max_result_chars=30000` 约束；因字符预算截断时显式
  返回 `truncated=true`，不得静默丢字段。
- 不保存 session、用户偏好、历史 query 或结果；同一 corpus version 与同一
  规范化参数产生相同 query/result hash。

#### 5.3.4 MCP 进程与训练边界

- 默认 transport、HTTP host/port 均来自唯一 `config.yaml`：
  `stdio` 与 `127.0.0.1:8765`；CLI 只允许显式覆盖。可选 Streamable HTTP 必须
  启用 `stateless_http`，不得创建跨请求会话。
- MCP 进程只持有只读 corpus adapter 与不可变 config，不持有对话 memory。
- MCP 返回的是被动证据，节点决定是否查询；“没有关键词”仅表示实际调用时使用
  重要新闻模式，不表示每个样本自动查询。
- v1.4 的 16 个 Workspace 节点均获得同一 MCP allowlist；每节点每样本最多一次，
  并由样本级 `max_as_of_exclusive=target_asof`、query/result audit 与引用 validator
  硬约束。MCP 结果若被节点用于结构化原子，会正常进入 fit/residual 评价；工具
  调用次数本身不是奖励、权重或新增 loss。
- 未来任何市场集只要接入同一 MCP，必须先提供独立 PIT corpus adapter；不得
  用一个巨型联合 prompt 代替检索层。

### 5.4 Article/Report 统一 Word 数据集

正文必须沿 [[SPEC_v0.58.0|v0 数据血缘]] 已验证的显式协议重建：

- Article v1：ArticleBody → Component(APP_ID=8) → Text。
- Article v2：ArticleBody → Component(APP_ID=3) → nested Article → Text。
- Article v3：Article.body_id → Text。
- Report：Report.structure_root → ItemStructure → Component/Text。
- `ann_date=biz_date=正式根 publish_ts`。
- `document_id` 是稳定行身份。
- `linyaheng`、显式损坏根和内部周报噪音规则继续沿用。
- OCR、视觉重建 `body_html` 和静态图片不得进入 body matrix。

旧 `mac_cn_doc_article_pit_text` 是 Article-only、字段式长表，只作为构建新
统一正文矩阵的已验证上游参考，不是 v1 四个资料矩阵之一。

### 5.5 TopicRegistry

```yaml
topic_code: stable_code
canonical_label: string
description: string
aliases: [string]
embedding: frozen_vector_ref
effective_from: timestamp
created_from: source_or_labeler
decision_lineage: object
registry_version: string
```

- 源 Article/Report Topic 先语义合并。
- 未标文档使用冻结标签器，最多输出 primary+secondary。
- Topic label 是开放词表；网络使用 Topic 描述向量，不学习固定 ID embedding。
- 封版年允许新增 code，但不修改模型、\(\beta\) 或 Context。
- 后续语义合并只增加 alias，不回收已服务 code。
- 目标标题抽象器与生成网络隔离；输出含数字、方向、推荐或结论时 fail closed。

### 5.6 DocumentRegistry

以 `document_id` 为键保存矩阵之外的审计字段：

```yaml
document_id: string
document_type: article/report
source_v_id: string
source: string
author: string_or_null
original_title: string_or_null
title_source: string
publish_ts: timestamp
content_hash: sha256
primary_topic_code: string
secondary_topic_code: string_or_null
exact_cluster_id: string
near_cluster_id: string_or_null
quality_status: string
```

Registry 只用于血缘、去重和审计，不作为额外文本特征偷渡给生成节点。

### 5.7 报告事件样本

`report_event_sample.v1`：

- 每篇 canonical Word 报告一个目标。
- 输入窗口 `[target_publish_ts-30d,target_publish_ts)`。
- 主 Topic 是任务入口，次 Topic 是条件。
- 一个双 Topic 报告仍只生成一个样本。
- exact duplicate 只留一个 canonical 目标。
- near-duplicate 簇不得跨 train/test/封版边界。
- 目标原文、标题、摘要、FeaturePack、embedding 和同簇文档均不可见。
- 目标完成评价后，可作为后续发布时间样本的历史输入。

### 5.8 时间切分

首 Fold：

1. 开发窗：2016-06-26 至 2021-12-31。
2. 可更新训练期固定为 2016-06-26 至 2021-03-31，共 798 篇。
3. 早停验证期固定为 2021-04-01 至 2021-06-30，共 94 篇；只能进行 epoch
   candidate 与 best 的只读配对评价，不参与 Prompt 初始化、β发现、embedding
   正式输入、backward、patch 或 replay。
4. 历史测试期固定为 2021-07-01 至 2021-12-31，共 150 篇；完全不参与 epoch
   数量和 Prompt 选择。
5. 2022 全年逐篇封版推理，共 672 篇；当前 Fold 的 Terra corpus 也在
   2022-12-31 截止。

后续整体前滚一年。任何阈值、Prompt、Topic 合并、embedding 选择和 Context
patch 只使用可更新训练集；Q2 只选择 epoch 数与 best，历史测试用于年度
checkpoint 的最终一次门控，封版年只报告一次。90%/10% 是用户给出的训练/测试
时间段近似描述，不覆盖上述明确的 Q1/Q2/H2 日历边界，也不再按实际文档数量
反推切点。

本研究只执行三个封版年：2022、2023、2024。最后一个封版年的所有样本、报告
输入与被动新闻查询都必须早于 `2025-01-01 00:00:00`；不会创建 2025 封版折，
也不会因为数据源在 2025+ 无权限而缩短任何已定义训练窗口。

### 5.9 数据 readiness

正式训练必须同时满足：

- 四个资料矩阵均存在且 `.md` 语义已读。
- 四资料矩阵 index/columns 完全一致。
- TopicRegistry 与四个资料矩阵列一致。
- DocumentRegistry 覆盖所有非空单元格。
- ContextCompiler 必须证明四通道同算法、同 12,000 token 预算、总估算 token
  不超过 48,000，且目标/同簇/同刻/未来记录为零。
- PIT、duplicate、target-title、视觉零进入、工具隔离和节点分工审计通过。

新闻 MCP 有独立 readiness，不作为第五个训练矩阵门：

- Smartag 已到文件均有成功 import manifest，A/U/D 同时点冲突为零或经用户
  checkpoint 处置。
- `ricequant_cn_market_news_pit_search` 的 corpus/version/分区/字段文档齐全，
  quarantine 逐原因计数且不进入可检索语料。
- Topic 字段、TopicRegistry hash、LLM 标签、情绪权重和用户会话状态在 corpus
  与 MCP response 中均为零。
- `as_of` 上界、右闭窗口、墓碑、晚到标签、关键词 all/any、无关键词重要度、
  limit/字符预算与同参数 hash 复现测试全部通过。
- MCP 只经 matrix 层 search adapter 读取，直接 raw 读取计数为零。
- RiceQuant API 月分区必须从 2024-07 连续覆盖到本研究要求的
  `latest_supported_news_as_of=2024-12-31`；每个封闭月只存在一个原子分区，
  主键重复为零，`pit_valid=False` 全部进入 quarantine。若实际末日早于该研究
  截面，readiness 必须记录 `BLOCKED_ENTITLEMENT`；若供应商限制只发生在
  `research_end_exclusive` 之后，则记录 source limitation，但不得阻塞本研究。
- Smartag/RiceQuant adapter 的来源边界、覆盖缺口、跨源重复计数和合并后的新
  corpus version 均进入 readiness；任一项未知不得宣称增量 MCP 已 READY。
- Smartag 重复交付必须区分 `exact_delivery_duplicate` 与
  `ambiguous_same_key_ts`；前者只折叠冗余副本并保留 source lineage，后者整体
  quarantine。两者计数未知或重复 source 未进入 manifest 时不得宣称 READY。

在资料训练 readiness 通过前只允许：

- 构建矩阵与 registry。
- 生成训练框架、initializer 和 dry-run fixture。
- 产出 readiness 报告。

新闻 MCP corpus readiness 已通过；v1.4 还要求样本级截止时点 canary、Qoder
strict MCP 配置、本地快照查询和工具 audit 回放全部通过后才可启动正式训练。
任何未封版工具结果不得生成 memory（本版也没有 memory 模块）。

2026-08-01 的 CP1M 增量验收已通过：229 份 raw import manifest 均为
`success`；30,517,283 条原始新闻先折叠 613,141 条整包语义完全重复交付，再将
266,297 条 `news_ts<news_original_ts` 记录进入 quarantine，普通同刻语义冲突
为零，最终 29,637,845 条进入 corpus；corpus version 为
`d6a8de6f…3429`。事件标签侧同步折叠一份整包重复、245,594 行。matrix 全库
结构审计 `680/680, findings=0`；关键词 `all/any`、无关键词排序、A/U/D 墓碑、
字典纳入日、PIT 上界、条数/字符预算、hash 重放和 MCP schema 均由自动测试
覆盖。该 CP1M 数据门已经通过；v1.4 仍须新增 Qoder 工具接入门后才授予
Workspace 节点正式调用权限。

### 5.10 Dependency 声明

当前不创建 BaseFactor `Dependency`。ContextNetwork 的输入合同为：

| logical input | matrix | window | PIT | 缺失处理 |
|---|---|---:|---|---|
| title | `mac_cn_doc_research_pit_title` | 30自然日/12k token | `ann_date<target_ts` | 空单元格保留 |
| body | `mac_cn_doc_research_pit_body` | 30自然日/12k token | 同上 | 超长只在bundle head-tail |
| summary | `mac_cn_doc_research_pit_summary` | 30自然日/12k token | 同上 | 缺失则正式样本阻塞 |
| reference | `mac_cn_doc_research_pit_reference` | 30自然日/12k token | 同上 | 缺失则正式样本阻塞 |

工具侧另有 `search_market_news → ricequant_cn_market_news_pit_search`，它不是
ContextNetwork Dependency，也没有固定 30 日窗口；每次调用显式提供
`as_of/lookback_days`。

### 5.11 数据妥协记录

| 问题 | 原计划 | v1值 | 影响 | 修复条件 |
|---|---|---|---|---|
| 历史起点 | `2016-01-01` | `2016-06-26` | 首Fold缺2016上半年 | 若源数据补齐，先升级SPEC/config再重建 |
| 市场文本接入 | 新闻作为主动矩阵或冷启动输入 | `v1.3.0` 改为不含 Topic 的按需 PIT MCP；`v1.4.0` 向16个节点开放受控调用 | 避免 1,700 万新闻撑爆上下文；Agent 只有主动查询时才获得有界结果 | 获得正文或其他市场源时新增 corpus adapter，不静默改现有语义 |
| 新闻历史连续性 | Smartag 后续包覆盖到 2024-07，API 原计划从 2024-08 接续 | 实际 `news_ts` 显示 Smartag 在 2023-01-01～30 与 2024-07 无数据；现已用相邻 API adapter 补齐 2024-07；API 连续覆盖至 2024-12-31 | 联合 MCP 在冻结研究范围内只保留 2023-01-01～30 的已声明来源缺口；2025+ 是右开研究终点之外的 source limitation，不解释成“无新闻” | 补齐早期供应商交付可独立重建；扩展 2025+ 权限不影响本研究结论 |

## 6 因子集声明

### 6.1 当前状态

未触发 BaseFactor。以下是研究组件，不是 factor.py 中的 Factor 类：

| 组件 | 稳定输出 | 上游 | 下游 | v1状态 |
|---|---|---|---|---|
| `MatrixPack` | 四矩阵PIT窗口 | MatrixAdapter | ContextCompiler | 四个 `2,594×5` 矩阵已构建；轴、Topic集合与PIT门通过 |
| `TopicRegistry` | 开放Topic坐标 | 仅训练期源Topic/冻结标签器 | MatrixPack/任务 | train-only 4个金融Topic+UNKNOWN已封存；旧12-code候选作废 |
| `ContextCompiler` | ≤48k token冻结输入包 | 四个同构报告矩阵 | ContextNetwork | 协议已冻结；旧实现尚未完整执行Topic过滤、时间带轮转和预算门，v1.4待升级验收 |
| `MarketNewsSearchCorpus` | 无Topic的PIT新闻事件 | Smartag raw/事件字典 | MarketNewsSearchAdapter | 29,637,845 条可检索事件；266,297 条时间倒挂隔离，613,141 条整包重复折叠 |
| `MarketNewsSearchAdapter` | 有界、确定性新闻结果 | MarketNewsSearchCorpus | MCP | 日期剪枝、中文子串、重要度字典序与hash |
| `MarketDataMCP` | `search_market_news` | MarketNewsSearchAdapter | 16个Workspace节点 | 无会话状态；v1.4样本级PIT截止与audit待实现/验收 |
| `TargetExtractor` | 八段FeaturePack | 目标全文 | Loss/Evaluator | 2,594 篇 Terra staging 已全部封版；两例 typed recovery 有独立审计 |
| `PromptInitializer` | 16节点初始Context | 固定八算子+train-only目标 | ContextNetwork | v1.5待实现两层同构算子、禁词门及4个β潜在问题原型 |
| `ContextNetwork` | 4个α与ReportPlan | MatrixPack/Checkpoint | Decoder/Loss | 2×8逐层并行、两层通用算子同构与四β对八节点稠密投影已实现并通过fixture；待正式probe门 |
| `FrozenDecoder` | `market_research_report.v1` | ReportPlan | Report | Qoder Flash冻结表达层与引用门已实现 |
| `PromptOptimizer` | PromptPatch/Checkpoint | GradientBuffer/Replay | ContextNetwork | Sol xhigh原子patch、配对bootstrap门已实现 |
| `ContextCheckpointStore` | checkpoint/resume | Context state/gradient | Run gate | 原子写、身份校验、幂等重放已实现 |
| `SemanticAtomMatcher` | 一对一语义原子候选 | ReportPlan/目标FeaturePack | LossEngine | Sol xhigh JSON合同、同类型/已知ID/一对一门已实现 |
| `BusinessEvaluator` | 30/50/20 ScoreCard | target/answer | Align | 仅有v0参考算法；v1.4正式评价器待实现和重验 |
| `DriftCanary` | model vintage | 固定canary | Run gate | 三条真实Qoder canary协议已验证；embedding胜者写回最终config后必须重跑并锁定新vintage |

### 6.2 未来 factor 化 gate

只有同时满足以下条件才允许新增 `factor.py`：

- 明确股票截面 universe。
- 明确每个 T 的数值 score。
- 明确方向、频率、Dependency 和缺失处理。
- 明确 ReportPlan 如何确定性映射到 score。
- 按 P13 定义 T0 信号、T+1 close 和单边千1.5费率。
- 用户批准新的 SPEC 版本。

## 7 Backtest参数表

### 7.1 当前 factor backtest 状态

| 参数 | 当前值 | 来源 | 备注 |
|---|---:|---|---|
| `enabled` | `false` | [研究态] | 当前无数值因子 |
| `rebalance_period` | `1` | [兼容占位] | 不得执行 |
| `entry_lag` | `1` | [P13占位] | 未来仍须T+1 close |
| `winsorize_sigma` | `None` | [显式不做] | 当前无score |
| `standardize` | `none` | [显式不做] | 当前无score |
| `n_groups` | `2` | [禁用态兼容占位] | `enabled=false`，不得执行或解释 |
| `direction` | `high` | [禁用态兼容占位] | `enabled=false`，不得执行或解释 |
| `min_listing_days` | `None` | [显式禁用] | 当前无股票池 |
| `exclude_st` | `false` | [显式禁用] | 当前无股票池 |
| `exclude_suspended` | `false` | [显式禁用] | 当前无股票池 |
| `exclude_untradeable` | `false` | [显式不做] | 当前无股票池 |
| `training_mode` | `none` | [研究态] | 不训练神经网络权重 |

### 7.2 Context 训练协议

| 参数 | 当前值 | 作用 |
|---|---:|---|
| `training_mode` | `context_train_and_infer` | 只更新Context |
| `outer_loop` | `multi_epoch_chronological` | one-pass仅作baseline；正式训练重复完整自然月序列 |
| `epoch_start_state` | `current_best_accepted_epoch_state` | 未改善epoch回滚；避免append-only规则污染 |
| `early_stop_validation` | `2021Q2 / 94 samples / read_only` | 只比较candidate与best，不backward |
| `early_stopping_patience` | `3` | 连续三次REJECTED或INCONCLUSIVE后恢复best并停 |
| `safety_max_epochs` | `20 / alignment_only` | 先命中则暂停，不得视为收敛或封版 |
| `batch_unit` | `natural_month` | 月末step |
| `sample_forward_repeats` | `1` | 训练样本单次forward |
| `checkpoint_accept_repeats` | `3` | 旧/新配对接受 |
| `max_patch_per_node_step` | `1` | 保守step size |
| `actionable_gradient_filter` | `error_event_required; positive_as_constraint` | 不为positive-only节点浪费patch/acceptance调用 |
| `joint_patch_selection` | `deterministic_backward_elimination` | 联合失败时寻找通过同一门限的最大子集 |
| `acceptance_replay_samples` | `4 deterministic medoids/month` | 固定算力下覆盖Topic/时间/语义；不做参数搜索 |
| `replay_shortage_policy` | `attribution_only_no_step` | 唯一样本少于4篇时只封存归因；禁止patch、跨月/放回补样、replay与step |
| `annual_warm_start` | `previous_accepted_checkpoint` | 首Fold使用initializer；后续只继承Prompt/八算子身份/β投影/lineage |
| `sealed_year_update_allowed` | `false` | 封版不更新 |
| `runtime_env` | `local_qodercli + aliyuncs_rtx5000_embedding` | 节点远端模型、本地编排；正式向量在资产002生成 |
| `workspace_tools` | `sample Bash + PIT news MCP` | 16节点同权限；decoder/control无权限 |
| `layer_execution` | `8-worker barrier_parallel → full_connection → 8-worker barrier_parallel` | 每层8 Agent同批；Layer2只读取完整Layer1 |
| `alpha_beta_head_execution` | `8-node embedding → 4×8 relative-affinity zscore → softmax → unit-beta residual dense batch` | 四头平级并行；全部读取八节点；无新增LLM节点 |
| `artifact_inputs` | `config+four_report_matrices+topic_registry+context_checkpoint+tool_contracts` | 新闻不自动注入，但实际调用审计属于样本Trace |

### 7.3 单一 Config 契约

唯一源文件为 `config.yaml`，运行时加载为冻结 `ProjectConfig`：

```python
class ContextNetwork:
    def __init__(self, cfg: ProjectConfig, ...): ...
    def forward(self, cfg: ProjectConfig, ...): ...

def build_samples(cfg: ProjectConfig, ...): ...
```

所有可执行 Harness 类构造器以 `cfg` 为首个显式参数；所有 public 方法以
`cfg` 为 `self` 后首个参数。方法必须验证传入 `config_hash == self.config_hash`。

配置规则：

- 代码不直接读取同义全局常量。
- 安全/PIT/schema 键可以写入配置用于审计，但 validator 锁定，不能关闭。
- 配置加载后不可变。
- 修改配置产生新 resolved config、hash、run 和产物命名空间。
- 结构键变化必须升级 experiment 或 SPEC，不得仅改 YAML 后冒充同一协议。
- 每个新变量同时增加 schema、默认/必填规则、hash 和根目录测试。
- 密钥不写配置；只记录环境变量名。

### 7.4 一键运行

计划入口：

```bash
.venv/bin/python3 \
  factor/panyue/agent_market_research_training/exploration/run_v1.py \
  --config factor/panyue/agent_market_research_training/config.yaml \
  --experiment flash_baseline \
  --stage all
```

阶段：

`validate → readiness → initialize/load → train → historical_test → seal →
sealed_inference → evaluate → align`。

v1.4 显式增加 `canary` 与 `fixture_dry_run`。`--stage all` 先执行 readiness、
tool canary 与 fixture：任一正式门未通过时以退出码 `2` 返回
`BLOCKED_BEFORE_FORMAL_TRAIN`；全部通过后依次完成首 Fold 初始化/训练、2021H2
历史测试、2022 年度 checkpoint 封版、2022 未见资料推理、统计与 align。
成功后以退出码 `0` 返回 `AWAITING_POST_2022_ALIGNMENT`，不得自动进入 2023 Fold。
所有长阶段按 sample/月 step 原子 resume；重启 `--stage all` 必须从同身份中继
继续，而不是重复产生已完成外部调用。

### 7.5 Qoder 节点协议

Workspace 节点调用最小协议：

```text
qodercli -p
  -m DeepSeek-V4-Flash
  --tools Bash
  --allowed-tools "Bash(<sample canonical command>),mcp__aqh_market_data__search_market_news"
  --mcp-config <本次样本内联stdio配置>
  --strict-mcp-config
  --allowed-mcp-server-names aqh_market_data
  --setting-sources ""
  --plugin-dir <isolated-workspace内的临时runtime-guard-plugin>
  --no-session-persistence
  --permission-mode dont_ask
  --output-format json
  --max-output-tokens <config>
  --max-model-request-retries 1
  --cwd <isolated-node-workspace>
```

- 完整业务输入通过当前调用显式传入。
- 节点只看隔离 workspace 的样本快照；不得读取项目、raw、目标或其他 run。
- 系统 Prompt 必须列出 Bash 本地数据查询和新闻 MCP 两种方式；本地查询/MCP
  实际调用受一次上限和 `target_asof` 硬门，不以提示词自律替代确定性校验。
- 系统 Prompt 必须把 request 中的 `node_id/layer_id/parent_node_ids`、输出数组掩码、
  item 上限、canonical 工具参数及全部 JSON 键集合声明为穷尽合同；模型不得改变
  数字/字符串类型、增加 placeholder/解释字段，且不得借 Bash 构造或校验最终 JSON。
- 每次调用记录 CLI version、模型名、输入/输出 hash、wall time、retry 和原始
  envelope，并回收工具 audit ledger。
- `session-id` 不是 sampling seed，不用于伪造可复现性。
- `models.workspace.max_attempts=12` 是 Workspace 节点级完整 activation 尝试
  上限；该值只使用首次干净 train-only G0 的真实调用校准：31 次调用中 23 次
  成功、8 次因工具审计或 payload schema 失败，经验单次失败率为 `8/31`。
  在失败独立这一仅用于容量估算、并不作为能力结论的近似下，原上限2使192节点
  G0至少一次耗尽的概率接近1；上限12使该概率约为 `1.7e-5`，同时几何截断的
  期望调用数仅由每节点 `1.258` 增至 `1.348`。所有原始失败、响应和违规率继续
  保存，G0不把失败尝试改写为成功，也不放宽 schema/PIT/引用/工具门。每次启动
  Qoder
  前必须先原子占用一次尝试并写 sidecar，进程崩溃或外层重启都不得返还。成功
  invocation 连同 payload/envelope/hash 写入同一 sidecar；若节点 resume 尚未来得及
  落盘，重启必须从 sidecar 回放，不再调用模型。
- 完整 activation 之间采用 `qoder_retry_feedback.v1`。attempt 1 的输入只有冻结
  业务 request；attempt `k>1` 在同一业务 request 后附加一份 canonical JSON，且
  该 JSON 只能从 attempt `k-1` 的 ledger 确定性生成：
  `attempt_number/previous_attempt_number/previous_status/previous_error/
  current_attempt_tool_state/required_response`。`previous_error` 只允许使用
  validator message；没有安全 validator message 时退化为固定失败类别。错误
  字符串在截断前必须确定性替换任意 source/document 标识符、URL、文件路径和
  长摘要 hash，分别使用冻结占位符；再截断为 512 字符。不得附加上一轮原始响应、
  失败 payload、工具结果正文、目标报告、其他隐藏输入或其可识别业务值。
- 后续 activation 是全新的无状态会话，Bash/MCP 计数与可引用工具结果从零开始；
  上一轮工具结果不能被当前响应引用。若仍需要外部证据，当前 attempt 必须重新
  调用工具并由当前工具 ledger 证明，或引用已经通过合同的父节点输出。模型必须
  返回完整替换 payload，validator 不把 object 强转为 string、不删除未知 ID、
  不补字段、不修 JSON。反馈只属于 ephemeral Harness 控制信号，不进入 Prompt、
  checkpoint、optimizer memory 或训练样本。
- 每条 attempt ledger 保存反馈 schema/source/status/hash；attempt 1 对应字段为空。
  反馈 hash、协议版本和冻结策略进入 runtime/config identity。因而 v1.6.0 的无方向
  重试 sidecar 只读保留，v1.6.1 不得从中续跑或回放成功结果。
- p3 在解析到非 success envelope 后，先执行独立供应商故障分类。只有 envelope
  同时满足 `result/error_during_execution/true`、`result is null or empty`、usage
  中 `input_tokens=output_tokens=0`、permission denial 为空，且 errors 命中 config
  冻结的网络传输签名，才把本 attempt 终态记为 `provider_transient_error`。分类器
  不读取业务 payload，也不把普通 provider/model error 猜成网络故障。
- `provider_transient_error` 已占用的当前 attempt 正常计数并原子落 ledger；随后
  立即打开 config-hash 级 run-wide circuit，禁止本节点进入下一 attempt。逐层
  barrier 仍等待已经提交的同批节点安全结束：成功节点照常保存 node resume，其他
  节点最多再落其已在途的一个结果；层完成后统一返回
  `AWAITING_PROVIDER_RECOVERY`。因此熔断不会破坏 8-worker barrier，也不会丢掉
  outage 前后的已成功中继。
- OPEN circuit 期间只有带内部恢复标记的固定五例 canary 可以调用 Qoder；该标记
  不进入业务 request，也不能由 Workspace Prompt 生成。canary 必须在打开时点后
  全部 5/5 PASS，并由确定性 circuit store 记录 manifest file hash 后才可 CLOSED。
  直接重跑 formal stage、沿用旧 canary 或手改状态文件均不能获得新 activation。
- 一次性 p2→p3 resume 不把旧 ledger 复制为新 ledger。每个已成功节点的 p3
  node-resume 保存 `result_origin=verified_runtime_control_reuse` 与源 resume/ledger
  相对路径及 hash；独立重建 p2 config/bundle/request/tool identity并用当前 validator
  复核 payload。G0 retry audit 分别统计 migrated source attempts 与 p3 live attempts。
  对六个无成功结果的 legacy outage ledger，迁移 manifest 必须证明其末尾至少11次
  连续满足同一零token故障签名；旧12次仍计入历史成本，但新的 p3 ledger 从 attempt
  1开始独立编号，不能把旧失败从审计中删除。
- 冻结 decoder 的完整 activation 重试使用同一反馈 schema 与截断规则；decoder
  没有工具权限，仍须声明 fresh tool state，并继续独立通过 envelope 与输出 schema。
- `--max-model-request-retries 1` 只处理同一个 Qoder 会话内部、同一模型请求在收到
  payload 前的可重试传输失败；它不改变 Prompt、父输出、工具结果或节点采样数。
  该值是独立 config 键，绝不能由 `max_attempts-1` 推导；否则 Workspace 上限校准
  会把单会话内部重试错误地放大为11次。
  permission denial、Bash 守卫拒绝、工具 audit 漂移、payload/schema 错误均属于该
  activation 的失败结果，仍消耗已占用尝试。达到十二次后 fail closed，不得靠重新
  执行 `--stage` 获得隐藏的额外采样。

### 7.6 Walk-forward

首 Fold 训练/历史测试结束后：

- 只有历史测试门通过的候选才保存为 `annual_accepted/serving_year=2022`；冻结
  initializer、八算子身份、16 个 Prompt、4个β原型与相对亲和度/单位β残差
  稠密投影、Topic registry、embedding、readout、
  extractor、evaluator、工具合同和 config。
- 在 2022 年逐篇推理。
- 2022 早期报告发布后可作为后续历史输入。
- 2022 产生的 loss、用户评价和市场结果不得更新当前 checkpoint。

若用户在审阅 2022 统计后批准继续，后续每年整体前滚，新 Fold 以上一年度
accepted checkpoint 热启动 Prompt；2022 数据只有在服务年结束并进入下一 Fold
的历史窗口后才可参加训练。至少三个连续封版年份通过，才允许启动 Harness
强化学习。
本研究的“至少三个”固定落在 2022、2023、2024；完成 2024 封版后即到达
`research_end_exclusive=2025-01-01`，不创建 2025 封版任务。

### 7.7 模型消融运行

| experiment | 唯一变化 | 目的 |
|---|---|---|
| `flash_baseline` | 无 | v1主协议 |
| `deepseek_v4_pro_transfer` | workspace model | Context迁移 |
| `glm_5_2_transfer` | workspace model | Context迁移 |
| `kimi_k3_transfer` | workspace model | Context迁移 |
| `codex_gpt_5_6_sol_high_transfer` | workspace executor/model=`codex/gpt-5.6-sol`，reasoning effort=`high` | “激活函数/节点模型”Context迁移 |
| `<winner>_native_retrain` | workspace model，从同一initializer重训 | 能力上限/成本 |

模型消融时 evaluator、target extractor 和 optimizer 控制模型不变。
Codex 候选的命令合同固定为
`codex -m gpt-5.6-sol --config reasoning-effort=high`；只有在 2022 后对齐明确批准
模型消融时，才把该 experiment 写入当前单一 config 并运行 canary。当前
DeepSeek-V4-Flash 首 Fold 与 2022 sealed inference 不因此改变 config hash。

## 8 Backtest预期

### 8.1 协议与数据硬门

| 指标 | 通过条件 |
|---|---:|
| `future_leakage_count` | `0` |
| `target_leakage_count` | `0` |
| `target_title_exposure_count` | `0` |
| `duplicate_cross_split_count` | `0` |
| `visual_training_payload_count` | `0` |
| `matrix_schema_mismatch_count` | `0` |
| `config_hash_mismatch_count` | `0` |
| `citation_dangling_count` | `0` |
| `checkpoint_manifest_missing_count` | `0` |

任一非零时对应样本/run 无效，不用平均分抵消。

### 8.2 初始化与 Context 学习接受门

`G0_INIT_TRAINABILITY.v3` 只在 train-only 固定 probe 上回答“该 2×8 workflow
是否具有可训练的非退化表示”，要求：确定性质量合同全过、16节点存活、Layer1
稳定分工、两层算子同构且Prompt语义禁词为零、四头两两不坍缩、八个 Layer2
节点在稠密四头投影中的语义消融边际严格为正、16节点 PromptPatch 机械可训练，
并且完整 activation 的错误反馈血缘、工具状态重置与最终独立校验全部可审计。
G0 明确不评价教师目标覆盖、训练后严格 β 正交、业务分或 blind preference。

`M1_TRAINED_2X8` 相对 `B1_INIT_2X8`：

- 配对平均 \(\Delta L<0\)。
- bootstrap 95% CI 上界 < 0。
- `L_fit/L_residual/L_orth` 任一不恶化。
- 严重错误率不提高。
- `S_data/S_logic/S_conflict` 任一不显著回撤。
- blind preference 胜率的置信区间下界 > 0.5。
- 节点间稳定差异显著高于节点内重复波动。
- 四个训练后 β head 的严格 between-vs-within 正交门通过，且教师目标原子覆盖与
  八算子稠密消融边际不低于初始化基线。

未超过随机噪声时结论必须是 `INCONCLUSIVE`，不得写成“略有提升”。

### 8.3 业务评价锚点

| 锚点 | 判定 | 来源 |
|---|---|---|
| A1 | 同指标异表述可匹配，实体/时间/单位/方向冲突得零 | 📖 用户评价决定 |
| A2 | 一个答案证据不能重复覆盖多个目标证据 | 📖 用户评价决定 |
| A3 | 边齐但完整链缺失时，`S_chain` 显著扣分 | 📖 用户逻辑公式 |
| A4 | 罗列矛盾但无binding constraint/dominance时核心矛盾不得高分 | 📖 用户评价决定 |
| A5 | 目标近重复一旦注入能抬分，并被leakage canary捕获 | 📖 v1隔离协议 |
| A6 | 同一Context重复输出方向和核心矛盾稳定 | 📖 随机性需求 |
| A7 | 节点低相关来自稳定between-node差异而非within-node噪声 | 📖 随机性需求 |
| A8 | 2022封版期间Context hash完全不变 | 📖 用户封版决定 |

### 8.4 Checkpoint 计划

| CP | 目标 | 产物 | Gate |
|---|---|---|---|
| CP0 | 冻结v1协议 | SPEC/config/manifest | v1.6.1：通用八算子、两层同构语义/不同输入、2×8逐层8并行、全连接barrier、四β对八节点相对亲和度标准化+单位β残差稠密单批投影；798篇多epoch更新、94篇Q2早停、patience=3、actionable梯度与联合子集回退；上一尝试确定性错误反馈且不继承payload/工具结果；G0与训练后能力门分离、年度accepted热启动、双只读工具、2022后强制停止 |
| CP1 | 四资料矩阵与registry | matrix/readiness report | `READY`：Terra 2,594/2,594；四矩阵均为 `2,594×5`；Topic/DocumentRegistry已封版 |
| CP1M | 新闻检索工具 | PIT corpus/adapter/MCP/readiness | corpus已`READY_FOR_FROZEN_STUDY_HORIZON`；v1.4待完成Qoder strict-MCP、样本截止和audit门；新闻不自动注入，只按需调用 |
| CP2 | 目标与split | 八段FeaturePack/split manifest | `READY`：train-update=798、early-stop-validation=94、historical-test=150、sealed-validation=672、excluded=880；dataset=`f292be76…eb72`、DocumentRegistry=`eb85c40b…e31`、TopicRegistry=`b48bbab9…870`，跨split近重复与同刻拆分均为0 |
| CP3 | 初始化与canary | 16 prompts/8算子/4β稠密投影manifest/model+tool vintage | 旧v5、v1.4.x、v1.5.x、v1.6.0无方向重试及v1.6.1-p1标识符泄漏运行只读保留；p2 已有82个成功节点和25,992条正式向量按p3 `verified_runtime_control_only`逐项迁移，6个legacy outage账本保留后开启新段；p3以严格供应商circuit、8+8逐层并行继续剩余4×3行为probe、稠密单节点消融、机械patch、禁词门、混合source/live attempt-ledger可恢复性、Bash/MCP时点与新鲜5/5 canary，通过G0 v3后才训练 |
| CP4 | 基础forward | B0/B1 reports/scorecards | 2×8/4头、decoder、双工具fixture通过；新闻仍不自动输入 |
| CP5 | 首Fold Context训练 | epoch/month gradient/patch/early-stop/annual checkpoint ledger | 798篇多epoch更新，Q2连续3次未改善早停并恢复best；随后2021H2门通过才产生`annual_accepted/serving_year=2022` |
| CP6 | 2022封版 | 672篇sealed reports/scorecards/statistics | Context/config/model/tool-contract hash全程零更新；完成后强制停 |
| CP7 | 三组能力比较 | capacity/learning attribution | 仅列为后续计划；CP6+align后必须先停，未经用户确认不得执行 |
| CP8 | 模型消融 | transfer/native retrain | 单变量、独立cache |
| CP9 | 多年验证与后续ADR | yearly scorecards/RL decision | 连续三年通过 |

### 8.5 当前 readiness 结论

- v0.58.0 exploration 已整体迁入版本目录，只读保留；v1 不从旧 memory
  流水线继续增量修改。
- 统一 Word 源矩阵 `mac_cn_doc_research_word_pit_text` 已构建为
  `6,983 × 34`，覆盖 `5,792` 篇 Article 与 `1,191` 篇 Report。
- 审计发现旧 TopicRegistry 候选读取了测试期与封版期标签，原 44→12 codes
  及其 staging 已作废但只读保留，不得复用。修复后，首 Fold corpus 为截至
  2022-12-31 的 2,594 篇文档；registry discovery 只读取截至 2021Q1 的训练期
  标签，新 registry 收敛为 3 个金融 Topic 加 `UNKNOWN`，版本为
  `b48bbab9…870`。2,594 条旧 staging 经确定性重校验迁移并全部封版，未重新
  调用 LLM；新 `corpus_config_hash=e72ec957…515a`、
  `pipeline_contract_hash=0fe53a39…149`、源矩阵 hash=`ce65c62d…2296`，未完成
  记录为 0。
- 四个 owner-derived 资料矩阵已按新 registry 原子重建为 `2,594×4`，共享
  `index=(ann_date,biz_date,document_id)` 与列
  `TOPIC_4AA036314DAB/TOPIC_C47F2E378E93/TOPIC_EEF84E4E58E3/UNKNOWN`；四轴
  完全一致、索引唯一且 `ann_date=biz_date`。DocumentRegistry 版本为
  `eb85c40b…e31`，数据集哈希为 `f292be76…eb72`；split 为 train-update 798、
  early-stop 94、historical test 150、sealed validation 672、excluded 880，
  跨 split 近重复和同刻拆分均为 0。四矩阵 DQ 均 PASS；约 28.82% 覆盖率告警
  来自每篇只占 1～2 个 Topic 单元格的设计稀疏性，不是缺失数据。
- Smartag `news_info` 30,517,283 行、八张标签 166,510,921 行与四张字典
  43,360 行已落地。旧 Topic 路由候选不再消费；无 Topic 的
  `ricequant_cn_market_news_pit_search` 已构建 29,637,845 条，折叠
  613,141 条整包完全重复交付并隔离 266,297 条时间倒挂记录，普通同刻冲突为
  0，corpus version 为 `d6a8de6f…3429`。
- RiceQuant API raw 已形成 2024-07～2024-12 六个月分区，共 1,378,312 个
  股票-新闻关联；主键重复为 0，1,920 个时间倒挂关联被隔离，271,885 个重复
  股票关联聚合后得到 1,104,507 篇可检索新闻。独立 corpus version 为
  `42d66562…bd27`，与 Smartag 合成的查询 corpus version 为
  `33a4a9de…081c`。Smartag 自身 2024-07 的交付缺口已由 API adapter 补齐；
  联合覆盖在冻结研究范围内仍有 2023-01-01～30 的已声明来源缺口，因此不得
  宣称全历史连续覆盖；2025+ 位于 `research_end_exclusive` 之外，不再是项目
  readiness 缺口。
- `search_market_news` 已通过真实 matrix 与 FastMCP 调用：2023-01-01～30
  缺口窗口返回 0；2024-07 全月现命中 193,683 条 RiceQuant API；
  2023-01-31～2023-02-02 命中 40,387 条 Smartag，2024-06-30 单日命中
  8,166 条 Smartag，2024-08-01～03 命中
  17,341 条 RiceQuant API。相同 8 月查询的 query/result hash 完全一致。
  Parquet row-group PIT 剪枝后单次实测 0.01～0.22 秒，六次真实 MCP 查询总耗时
  1.07 秒、峰值 RSS 622 MB、零 swap；新增 2024-07 全月查询连续两次分别耗时
  0.707/0.655 秒，query/result hash 均一致，进程峰值 RSS 370 MB、零 swap。
- 固定 2×8 ContextNetwork、等权 loss、Backward、
  PromptOptimizer、冻结 decoder、checkpoint/resume、双工具 Qoder runtime、行为
  probe 与正式 runner 已实现；`historical_test → seal → sealed_inference → evaluate
  → align` 的恢复边界和强制停止状态已有根目录回归测试。v1.5.0 已完成通用八
  算子、两层同构检查、Prompt禁词门、四β对八节点稠密投影、单算子反向传播和
  checkpoint 血缘改造；122项 v1 根目录 fixture 回归全过。首次真实 G0 依据
  31次train-only调用把Workspace有限尝试上限从2校准为12，并把单会话首包重试
  独立冻结为1。v1.5.0完整 config hash 为 `bc64816f…691d`，该 identity 已完成
  正式初始化向量、config/model/tool canary 与 G0：192/192 节点
  成功，唯一失败为旧 readout 的四头最小距离 `2.4967e-7 < 1e-6`，权重熵
  `0.99986`，其余质量、Layer1、存活、八节点消融和机械patch硬门全过。该
  v1.5.0 报告保持FAIL。v1.5.1按用户A/A改为相对亲和度标准化+单位β残差；只读
  反事实通过全部头/节点数值门。新完整 config hash 为
  `d0f49049…261c8`，corpus config hash 仍为 `e1615aa6…fefa`；必须以该 identity
  重跑正式 Qoder Trace 与 RTX 行为向量，不能把旧向量冒充 CP3/CP4。
- fixture 全链路明确 `formal_data_consumed=false`、`external_model_invoked=false`；
  同分 checkpoint 得到 `INCONCLUSIVE` 并保留旧 Context。
- v1.5.1 的 train-only embedding 输入曾冻结为 892 篇文档的 title/summary bundle；
  两个精确 revision 已在 RTX PRO 5000 完成两次确定性重复。Qwen3-Embedding-
  0.6B 的 maximin/MRR/R@1/Topic purity@5 分别为
  `0.1804855/0.1804855/0.1367713/0.7538407`，均高于 bge-m3；两候选
  `max_abs_repeat_delta=0`。胜者与 revision 已由 selection hash
  `043db98e…e065` 冻结，test/2022 读取数为 0。RiceQuant 新闻增量 corpus 与
  多源查询已完成到冻结研究边界。最终 config hash 为 `5c6e2c8e…6d0669`；config
  canary 3/3 通过，model-vintage hash 为 `d87318d1…d6d8d3`；readiness 返回
  `formal_ready=true`、0 blocker。该结论只属于旧 split，不能沿用旧 READY。
- v1.6.0 已以 798 篇 update-train-only 文档重建选型身份：dataset
  `f292be76…eb72`、bundle `78961a46…fd7`、protocol `4a0bc7a4…cf6`；test/sealed
  读取数为 0。RTX PRO 5000 双隔离进程各重复两次，Qwen3 的 maximin/MRR/R@1/
  Topic purity@5 为 `0.1535370/0.1535370/0.1140351/0.5793140`，bge-m3 的
  maximin 为 `0.1441514`，两者 repeat delta 均为0。Qwen3 以 selection hash
  `9499436f…549f` 冻结。v1.6.0 初始化/G0及 2016-06 稀疏月归因已完成；首次
  2016-07 正式训练在 56 个节点 sidecar、101 次尝试处安全中断。该运行确认
  无方向同输入重试会造成 8～10 次长尾且两节点仍未完成，因此产物只作 v1.6.1
  重试协议的 train-only 工程证据，不跨 identity 续跑。下一门改为 v1.6.1 最终
  config canary/readiness 与含 attempt-ledger 可恢复性审计的 G0 v3。
- v1.3.6 的最终 `--stage all` 曾按旧协议返回 exit 3 与
  `READY_AT_PRE_FORMAL_TRAINING_STOP`，同时确认旧版
  `fixture_passed=true`、`formal_training_started=false`。Smartag
  corpus/adapter/MCP、Terra、四资料矩阵、DocumentRegistry、embedding 选型及
  RiceQuant 2024-07～2024-12 adapter 均已通过并完整覆盖最后封版年；新闻
  2023-01-01～30 来源缺口继续显式保留。2025+ 已由用户冻结在研究范围之外。
  v1.6.1 保持 MCP 不自动送入 ContextBundle，全部16节点继续受控按需调用；
  正式训练在新 split/config/canary/tool fixture 与 G0 通过后启动。
- v1.6.1-p1 的真实 G0 已证明上一失败可产生有效定向纠错，但同时捕获一处
  fail-closed 安全缺口：引用 validator 的错误字符串原样携带了不可见新闻
  document_id。该 run 已中断，完整 config hash `1b26dace…548f0` 下的部分 G0
  只作诊断且禁止 resume。p2 先对 source/document ID、URL、路径和长 hash 做
  固定占位符替换，再生成反馈 hash；因此必须以新的完整 config identity 重跑
  canary、正式初始化向量和 G0，不能复用 p1 的成功节点或向量冒充 CP3。
- v1.6.1-p2 已完成正式 initialization embedding：25,992 条向量、job
  `b521b755…8277`、result hash `79e31fe6…ee3`、vector SHA256
  `1761634b…69d5`；随后 G0 在 88 个已启动节点中得到 82 个成功结果。第二个 probe
  的 repeat 02 Layer1 有 6 个节点在供应商故障窗口耗尽，其中 node01/02 各先有
  1 次真实 payload schema error、后接 11 次零token网络错误，另四个节点为 12 次
  零token网络错误；node03/node05 成功。同一 p2 identity 后续五例 canary 5/5
  PASS，故 p3 按用户 A 冻结 circuit 与一次性验证迁移。该事实不表示 G0 已通过：
  仍需完成其余 110 个 p3 live 节点、正式行为 embedding 和全部 G0 v3 硬门。

## 9 前视偏差清单

- [x] 四资料矩阵消费者只通过 MatrixAdapter；fixture 仅用显式内存 frame 测协议。
- [x] 新闻 MCP 只通过 matrix 层 search adapter；不得直接读取 raw。
- [x] 新闻查询强制显式 `as_of/lookback_days`，返回结果均满足
  `ann_date<=as_of`。
- [ ] Qoder样本级MCP额外满足`resolved_as_of < target_publish_ts`，拒绝同刻新闻。
- [ ] Bash只挂载当前样本的四矩阵PIT快照；项目、raw、target和其他样本零暴露。
- [ ] 每个实际Bash/MCP调用均有query/result hash，引用新闻ID必须来自实际返回项。
- [x] 同一 corpus version 与规范化参数的 query/result hash 可复现。
- [x] `ann_date < target_publish_ts`；同刻文档由 bundle test/canary 拒绝。
- [ ] 公告日 PIT 只认 `ann_date`/首次可见日，不能用业务期或终态更新时间替代。
- [ ] 当前没有未来收益标签；若未来 factor 化，未来收益只能事后评价且必须
  与 T0 信号、T+1 close 严格隔离。
- [ ] `topic_code` 横截面在同一 PIT 快照比较，不能混用不同可见时点的单元格。
- [ ] 业务日期不替代公告/首次可见日期。
- [ ] 快照表终态字段不得回填到早期 ann_date。
- [x] 目标 document/title/body/summary/reference/embedding 全隔离。
- [x] exact/near duplicate 不跨 split，不进入目标输入。
- [ ] 标题抽象器只输出 Topic，不输出数字、方向、推荐或结论。
- [ ] 目标 Topic 标签器与生成网络进程、输入和 cache 隔离。
- [x] embedding 选择只使用 train；v1.3.6 canary 已通过。
- [ ] v1.6.1正式 Prompt 初始化与β发现只读798篇train-update；八算子定义无域内词、两层对应语义逐字
  相同，并通过G0 v3的4头非坍缩/8节点稠密语义消融/机械PromptPatch/重试可恢复性门；严格β正交
  与教师覆盖只在训练后检查。
- [ ] v1.6.1 每层实际并发严格为8；Layer2每节点的parent_node_ids均为完整8个
  Layer1节点；四个β头都稠密读取8个Layer2节点，以相对亲和度标准化+单位β残差
  单批矩阵运算并行、无串行依赖。
- [ ] attempt 1 无错误反馈；后续 attempt 仅绑定紧邻上一失败及其确定性 hash，
  先脱敏source/document ID、URL、路径和长hash，不继承失败payload/工具结果或
  任何可识别业务值；每次工具状态重新置空，最终响应独立通过全部门。
- [ ] 严格零payload/零token供应商错误只消耗当前一次并打开run-wide circuit；
  OPEN后无正式新调用，且仅打开时点后的同身份canary 5/5可恢复。
- [ ] p2的82个成功节点均有不可变源ledger/resume hash、重建request/tool identity
  与当前validator证据；6个legacy outage账本未被改写，p3新段独立编号；25,992条
  embedding通过text/vector/manifest hash外部索引复用且正式重算数为0。
- [ ] 2021Q2 early-stop、历史 test 与 2022 均不参与 PromptPatch；Q2仅决定epoch best/patience。
- [ ] 2022 封版 Context/config/model vintage hash 不变。
- [ ] 新 Topic 在封版年只扩 registry/列，不回填历史或更新 Context。
- [x] 视觉、OCR、body_html 和静态图片零进入训练 payload。
- [x] PromptPatch 确定性 validator 拒绝样本标识与任何数字。
- [ ] evaluator 可以事后看 target，但结果不得改变封版输出。
- [ ] 模型消融只改变 workspace model，评价器不随之变化。
- [x] 2022 后“激活函数/节点模型”消融候选包含
  `codex -m gpt-5.6-sol --config reasoning-effort=high`；当前基线不提前注册运行态
  config，避免污染首 Fold identity。
- [x] qoder 模型别名漂移由真实三例 canary 分割 vintage。
- [x] checkpoint 强制记录 `train_asof/label_cutoff/serving_start/serving_end`。
- [x] 缺失或审计失败 checkpoint 不自动训练、不 fallback 到 heuristic。
- [x] 配置、dataset、checkpoint 与 model vintage 身份不一致即拒绝 resume。

## 历史经验

| 经验 | 类别 | 注入位置 | v1采用 |
|---|---|---|---|
| `ml_checkpoint_manifest_audit.md` | 方法经验 | SPEC.4.11/9 | checkpoint强制PIT与服务manifest |
| `ml_checkpoint_serving_lifecycle.md` | 方法经验 | SPEC.4.11/7.6 | 显式train/label/serving区间 |
| `ml_epoch_resume_checkpoint.md` | 方法经验 | SPEC.4.11 | 样本/月step原子resume |
| `low_vol_dividend_growth_pit_consumption.md` | 失败经验 | SPEC.5/9 | 训练只经MatrixAdapter |
| `event_table_snapshot_foresight_trap.md` | 失败经验 | SPEC.5/9 | 事件字段逐项可见时点审计 |
| `ml_factor_train_inference_boundary.md` | 失败经验 | SPEC.7/9 | 封版推理不隐式训练 |

> [历史经验] 本次按 `auto-factor-replicate / panyue / spec` 扫描 34 条，实际采用
> 上述 checkpoint 中继、manifest、服务区间、训练推理边界和事件 PIT 五条经验；
> 经验库没有直接覆盖“LLM Prompt 行为低相关”，因此该部分以 v1.4 固定探针、
> between-vs-within 统计门和2022封版实证作为新研究假设，不伪装成既有结论。

---

## 附录 A：v1 文件与产物边界

Git 事实源：

```text
factor/panyue/agent_market_research_training/
├── SPEC.md
├── SPEC_v0.58.0.md
├── config.yaml
├── manifest.json
├── ALIGN_REPORT.md
├── ALIGN_REPORT_v0.58.0.md
├── exploration_v0_58_0/       # 冻结旧代码，只读历史回放
└── exploration/               # v1.6.1 四矩阵/双工具/通用2×8逐层并行-4β相对亲和度稠密单批 + 定向重试/多epoch早停训练工程
```

运行产物通过项目路径解析器和 CacheWriter/MatrixRunner 管理，不在代码中手写
绝对路径。每个 run 至少保存：

- resolved config 与 config hash。
- dataset/matrix/registry hash。
- model vintage 与 canary。
- initialization/context checkpoint。
- node outputs、readout、loss、business score。
- PromptGradient、PromptPatch、接受/拒绝依据。
- resume 与完整审计 manifest。

## 附录 B：v1 禁止继承的旧资产

以下 v0 资产只作历史审计：

- L1/L2/L3 memory、半衰和晋级算法。
- v0 memory 候选与 2023 memory 消融结论。
- 旧 Codex/K3/default-model 生成报告。
- 旧单 Agent/keyword/no-memory cache。
- 旧 feature/split 中与 v1 四矩阵合同不一致的投影。
- v1.2.0 Smartag Topic 路由候选与新闻固定 ContextBundle 投影。

可复用的是源事实与确定性算法，不是旧实验结论：

- MAC raw 与显式正文血缘。
- Topic/TopicItem 关系。
- 文本清洗、稳定 ID、去重和引用校验方法。
- 金融八段 schema。
- 窄语义对 + 确定性 30/50/20 汇总算法。
