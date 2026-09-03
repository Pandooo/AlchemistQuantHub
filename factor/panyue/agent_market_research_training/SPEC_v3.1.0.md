# SPEC — agent_market_research_training

> 版本：v3.1.0  
> 状态：SPEC_FROZEN_IMPLEMENTATION_IN_PROGRESS  
> 研究性质：research_only，不创建 factor.py，不进入 standard  
> 上一版：[[SPEC_v3.0.0|v3.0.0 完整归档，只读]]  
> 更早版本：[[SPEC_v2.1.2|v2.1.2 完整归档]] · [[SPEC_v1.6.1|v1.6.1 完整归档]] · [[SPEC_v0.58.0|v0.58.0 完整归档]]

## 0 执行摘要

本研究把研究 Agent 的专业能力建模为可训练的 Prompt+Agent workflow。训练不修改
LLM 权重；可学习 checkpoint 是 13 个节点的高维 Prompt 与其通用方法规则。

v3.1.0 延续 v3.0.0 的 8→4→1 Forward 与 1→4→8 Backward，但针对首个正式
窗口暴露的两个问题做不兼容修正：节点不再注入大段项目运维规范；PromptPatch 不再
直接追加到 learned rules，而是由 13 个独立 Luna optimizer activation 对新旧规则做
语义融合后再原子更新。v3.0.0 的 approval、run、ledger 与 resume 全部只读保留，不能
冒充 v3.1.0 训练进度。

固定 Forward 计算图为：

```text
PIT PublicInput
    ↓
8 个 Workflow Agent（单层并行）
    ↓ 8/8 barrier
AnonymousSemanticFusionCompiler（确定性匿名融合）
    ↓ full connection
4 个 Alpha Agent（并行，每个输出一篇完整正式报告）
    ↓ 4/4 barrier
1 个 Beta Agent（一次输出恰好 4 个动态核心矛盾）
    ↓
Deterministic RichLoss Evaluator
```

Backward 固定为真正的反向分层消息传播：

```text
Beta Backward ×1
    ↓ 1/1 barrier，向 4 个 Alpha 发送 GradientPacket
Alpha Backward ×4（并行）
    ↓ 4/4 barrier，向 8 个 Workflow 节点发送 GradientPacket
Workflow Backward ×8（并行）
    ↓ 8/8 barrier
PreFusion PromptPatch Gate（确定性）
    ↓
RuleFusion Luna ×13（平级并行、全新 ephemeral activation）
    ↓ 13/13 barrier
PostFusion RuleSet Gate（确定性）
    ↓
13 份完整 fused rule set 统一门控并原子应用
```

每个 train/validation window 调用 13 次 Forward + 13 次 Backward + 13 次
RuleFusion，共 39 次；
inference window 只调用 13 次 Forward。四个 Alpha 初始 Prompt 主体逐字相同，
不预定义资产、行业、Topic 或角色。Beta 单次联合读取四篇 Alpha，动态抽象四个核心
矛盾。下游看不到上游节点身份，但隐藏 sidecar 保留完整信用分配血缘。

三项宏观 loss 固定等权：

\[
L_{total}=L_{\alpha}+L_r+L_{div}
\]

- \(L_\alpha\)：正式报告在 semantic / logic / evidence / style 四类冻结表示上的精度；
- \(L_r\)：非负单纯形 Alpha-Beta 语义反应函数的联合残差；
- \(L_{div}\)：移除目标公共主题后的 Alpha/Beta 多样性与 Beta 责任坍缩。

首 Fold 仍使用 2016—2020 训练、2021 验证、2022 未见推理。v3.1 首个 Fold 必须
从新的 compact profile 与经 Luna 初始融合的 v2 候选规则初始化；不得加载 v2/v3.0
Prompt checkpoint、resume 或调用缓存。
在真实 Luna/Sol canary 与 SPEC 对齐报告完成后，状态必须停在
`AWAITING_V3_FORMAL_TRAINING_APPROVAL`，由研究员人工确认后才能正式开训。2022 十二个月
推理与统计完成后再次停在 `AWAITING_POST_2022_ALIGNMENT`，不得自动滚动到 2023。

## 1 请求、哲学逻辑与研究边界

### 1.1 原始请求

目标是让 AQH Agent 在脱离研究员逐步指引后仍能：

1. 学习历史资料中的证据视野、市场状态、因果链和核心矛盾；
2. 把未知 Topic 与通用研究框架结合，写出可直接交付研究员的完整报告；
3. 通过多轮 Prompt-only 训练，把错误转为通用方法而非记住历史答案；
4. 通过并行多视角发现不同研究路径，同时保留严格的 PIT 与审计血缘；
5. 在封版 checkpoint 上处理未见年份，并以统一 loss 和业务指标评价泛化。

### 1.2 哲学映射

- Workflow 的可学习能力对应神经网络的表示学习能力；
- 13 个 Prompt 对应模型权重，PromptPatch 对应参数更新；
- 8 个 Workflow Agent 是方法论特征提取器；
- 4 篇 Alpha 是目标任务的正式工作结果；
- 4 个动态 Beta 是跨 Alpha 抽象的公共市场约束与核心矛盾；
- deterministic loss 是老师，指出事实、逻辑、证据、风格、残差与坍缩问题；
- GradientPacket 对应反向梯度消息，但不冒充可微分数值梯度；
- checkpoint 是 13 个 Prompt、规则、合同与训练状态的完整快照。

LLM 节点不是确定性激活函数。本研究不要求逐 token 复现，而要求：

1. 协议复现：输入、时点、模型、Prompt、schema、工具和调用账本可追溯；
2. Checkpoint 复现：13 个 Prompt 与规则 hash 完全一致；
3. 计算复现：融合、embedding、loss、反应函数、门控和统计可确定性重算；
4. 分布复现：窗口 loss、失败率和报告质量可重复测量。

seed 只用于初始化模板选择、稳定排序和 tie-break；不得宣称它能固定 LLM token 输出。

### 1.3 研究边界

- 本阶段训练 Context/Prompt，不训练底模权重。
- topology、schema、信息/时点边界、审计、checkpoint 和路由属于冻结 Harness。工具能力面
  采用 capability-open：节点可以自由选择、组合和反复调用执行环境中任何已可用工具，
  不设置工具白名单、角色白名单或工具调用次数硬上限。
- 根项目 `AGENTS.md` 只作为治理事实源；节点 Prompt 只能注入经版本化人工精简的
  `AQHResearchProfile`，不得复制数据运维、Web、Git、OSS、StateIndex、standard 入库、
  云训练或测试目录等与当前研究激活无关的规范。
- Harness 自主进化、工具安装/权限图变更和拓扑搜索属于后续强化学习课题；在当前冻结
  Harness 内如何选择和组合工具，属于本阶段 Prompt workflow 的可学习研究能力。
- LLM 只选择研究方法和生成文本；数值计算全部由 deterministic runner 完成。
- raw 永远不可被节点访问；正式数据只经 MatrixAdapter 和 PIT snapshot compiler。
- 新闻只通过无状态、PIT 受限 MCP 被动检索，不形成 Topic matrix。
- 图片、OCR 和图表像素不进入本版训练。
- v3 正式训练前必须人工 checkpoint；2022 完成后必须再次人工对齐。

### 1.4 v2 边界

v2.1.2 与 v3.0.0 的 SPEC、运行目录、checkpoint、resume、调用账本、训练曲线和错误
案例全部只读保留，不删除、不覆盖、不改写。v3.1：

允许在 hash 完全一致且有机械等价证明时复用：

- title/body/reference 三个 PIT matrix；
- WindowTeacherPack、FeaturePack、teacher atoms 与目标全文；
- Qwen teacher embedding；
- 窗口定义、业务评价器和新闻数据源；
- v2 错误案例与训练曲线。

禁止直接复用：

- v2 run identity、active resume、Forward/Backward 调用缓存；
- v2 Prompt state、Alpha/Beta 输出、RichLoss 摘要与 head 语义；
- v2 已提交窗口作为 v3 训练进度。

v2 learned rules 只能进入候选规则迁移器；确定性清洗和阈值去重只产生候选，不得直接
写入 Prompt。候选必须再经过 13 个节点各一次的 Luna RuleFusion、来源覆盖门、规则间
低相关门和内容安全门，才能成为 v3.1 初始化方法规则。迁移必须生成独立 manifest，
且不得修改源文件。

## 2 固定计算图、并发与调用合同

### 2.1 Forward barrier

1. Workflow 层 8 个节点必须在同一批次提交，最大并发 8；等待 8/8 成功。
2. 任一 Workflow 节点失败，匿名融合和所有 Alpha 不得启动。
3. 匿名融合器是纯确定性函数，不调用 LLM。
4. Alpha 层 4 个节点必须在同一批次提交，最大并发 4；等待 4/4 成功。
5. 任一 Alpha 失败，Beta 不得启动。
6. Beta 层只有 1 个节点；一次输出恰好 4 个核心矛盾。
7. 13 个 Forward 全部结束后，HiddenTeacher 才允许挂载给 evaluator/backward。

### 2.2 Backward barrier

1. Beta Backward 先单独运行，完成 1/1 barrier；
2. 四个 Alpha Backward 收到各自 Beta GradientPacket 后同批并行，完成 4/4 barrier；
3. 八个 Workflow Backward 收到经 Alpha 分配的 GradientPacket 后同批并行，完成
   8/8 barrier；
4. 禁止把 13 个 backward 同时启动；
5. 任一 backward 未成功，窗口不得应用任何 PromptPatch；成功诊断保留，整层按
   相同 identity resume；
6. validation 仍运行全部 13 个 backward，但只能诊断，apply_count 必须为 0。

### 2.3 RuleFusion barrier

1. 13 个 Backward 全部完成后，先由确定性 PreFusion Gate 校验候选 patch 的支持证据、
   通用性、PIT 与防记忆合同；
2. 13 个节点各启动一个全新的 `gpt-5.6-luna/high` ephemeral activation，同批并行，
   每个 activation 只读取本节点现有规则、候选 patch、候选门判定和规则 embedding
   相似度，不读取教师原文、其他节点规则或节点 Forward 产物；
3. 每个 activation 输出本节点完整的最小 fused rule set，而不是输出“追加一条”的
   操作指令；等待 13/13 成功后才进入 PostFusion Gate；
4. 每条输入规则与候选规则必须被一个输出规则显式吸收，来源 hash 恰好覆盖一次；
   输出最多四条规则，规则间独立性只在 `information_structure + operation` 的语义核心
   上评价，不能被三段通用合同文本掩盖；
5. PostFusion Gate 必须验证来源覆盖、输入语义保真、输出规则低相关、四段结构、实体/
   数字/原句泄漏与完整自哈希；任一节点失败则整窗 apply_count=0；
6. validation 也执行 13 次 RuleFusion 以产生诊断，但 fused rule set 不得写回 Prompt；
7. RuleFusion 调用拥有独立 schema、call identity、ledger 和 resume stage，不能复用
   Forward/Backward 会话；
8. 若 13/13 输出只在确定性 PostFusion 门被拒，runner 必须把违规规则对、来源保真或
   内容门的结构化反馈只送回被拒节点，已通过节点保留原 ledger；修复激活属于原 13 个
   逻辑 optimizer 调用的可审计重试，不增加可学习节点、不允许部分提交。每轮修复后仍以
   完整 13 份候选重新执行 PostFusion，受统一 `max_attempts` 与无进展循环保护约束。

### 2.4 调用数

| 阶段 | Forward | Backward | RuleFusion | 合计 |
|---|---:|---:|---:|---:|
| train window | 13 | 13 | 13 | 39 |
| validation window | 13 | 13，仅诊断 | 13，仅诊断 | 39 |
| inference window | 13 | 0 | 0 | 13 |

首 Fold 每 epoch 为 9 个实际训练窗口 + 2 个验证窗口，共 429 次调用。标准完整 Fold
若没有 skipped window，则为 12 × 39 = 468 次。2022 推理为 12 × 13 = 156 次。
此外，v2 候选规则只在每个新 config identity 的初始化阶段执行一次 13-call Luna
RuleFusion，不计入 epoch 调用数。表中统计逻辑节点调用数；schema、供应商或 PostFusion
反馈触发的物理重试单独记入 attempt/repair ledger，不改变 13/39/156 的计算图口径。

## 3 三层节点定义

### 3.1 Workflow 层：8 个方法论节点

节点只定义研究方法，不定义资产、行业、新闻、历史事件或固定 Beta。初始方向冻结为：

1. `evidence_coverage`：数据与证据覆盖；
2. `causal_integrity`：因果链和逻辑完整性；
3. `core_conflict`：核心矛盾与约束条件；
4. `regime_dynamics`：市场状态和时间演变；
5. `falsification`：反事实、反证与失效机制；
6. `cross_asset_transmission`：跨资产映射和经济传导；
7. `epistemic_synthesis`：认识论审计与综合检查；
8. `narrative_literary`：报告体裁、叙事和文学性。

前七个节点输出结构化的 evidence、causal_chains、conflicts、counter_evidence、
uncertainties、conclusions。第八个节点还必须输出抽象 `style_blueprint`：

- 篇章结构；
- 段落节奏；
- 论据到判断的过渡方式；
- 信息密度；
- 确定性与不确定性表达；
- 结论收束方式；
- 研究报告语言风格。

style_blueprint 不得复制历史原句，不得模仿具体作者或机构。

### 3.2 确定性匿名融合器

`AnonymousSemanticFusionCompiler` 接收完整 8 节点输出，生成两个互相隔离的对象。

模型可见：

```text
ModelVisiblePayload:
- evidence
- causal_chains
- conflicts
- counter_evidence
- uncertainties
- conclusions
- style_blueprint
```

隐藏审计：

```text
PrivateAuditEnvelope:
- anonymous_block_id
- source_node_id
- source_prompt_hash
- source_document_hashes
- tool_ledger
- content_hash
- downstream_attribution
```

融合器必须：

1. 从模型可见文本删除 node_id、agent 名、alpha/beta 标签和来源叙述；
2. 规范化空白后按语义块 content hash 去重；
3. 按 `(block_kind, content_hash)` 稳定排序，禁止用节点位置泄漏来源；
4. 为每个匿名块生成与节点身份无关的 opaque block id；
5. 按 config 的语义类别配额和节点覆盖优先级，确定性保留至多 48 个块；每块最多
   1200 字符，拼接统一上下文并保存预算、截断和去重统计；
6. 把来源映射写入隐藏 sidecar；
7. 下游 Alpha 只能读取 ModelVisiblePayload；
8. backward/evaluator 可通过 sidecar 还原信用分配。

不得为了匿名删除审计事实源，也不得把 sidecar 内容塞进 Alpha prompt。
配额只控制可见上下文容量，不是业务超参搜索；同类块先最大化尚未覆盖的 Workflow
节点，再按来源节点数、文档数、信息长度与 content hash 稳定选择。四个 Alpha 必须读取
截断后保留的全部块。

### 3.3 Alpha 层：4 篇正式报告

- 四个 Alpha 全连接读取相同的匿名融合结果；
- 四个 Alpha 初始 Prompt 主体必须字节级相同；
- 不为 Alpha 预定义市场、资产、行业、Topic、文体或结论方向；
- 每个 Alpha 输出一篇可直接交付研究员的完整、独立金融研究报告；
- Alpha 是正式工作结果，不是摘要、提纲或内部分析。

Alpha 双通道输出：

```text
Public:
- report_text

Private:
- evidence_refs
- causal_refs
- conflict_refs
- style_profile
- anonymous_block_refs
- claim_attribution
- invalidation_conditions
- unresolved_questions
- audit_metadata
```

公开正文不得出现 node/agent 编号、alpha/beta、Prompt、loss、embedding、训练、
“根据前序节点”或其他网络内部术语。Private refs 只能引用本次融合器给出的动态 enum；
不得构造不存在的 block id。

### 3.4 Beta 层：4 个核心矛盾

- 由 1 个 Beta Agent 联合读取四篇完整 Alpha 报告；
- 四篇报告在进入 Beta 前使用 opaque report id 匿名化，移除 Alpha node_id；
- 单次输出恰好 4 个动态核心矛盾卡；
- 每张卡表示跨 Alpha 抽象出的公共市场约束、主导力量或矛盾轴；
- 不预定义任何卡对应的资产、行业、Topic 或节点；
- 公开文本不得出现“基于 Alpha 一”“来自某报告节点”等网络信息；
- Private audit 保存每张 Beta 对四篇 Alpha 的 claim 责任映射。

每张核心矛盾卡至少包含：`conflict_text / force_a / force_b / binding_constraint /
transmission_path / horizon / invalidation_conditions / uncertainty`。模型输出的内部
责任引用必须由本次 opaque Alpha claim id 的原生 schema enum 约束。Alpha node、opaque
report/claim 与原始 claim 的映射只保存在 private sidecar，不进入 Beta request。

## 4 高维 Prompt、初始化与输出合同

### 4.1 Prompt 结构

每次节点激活先且只注入一份版本化 `AQHResearchProfile`，再注入本节点 Prompt。Profile
事实源固定为 `exploration/prompts/aqh_research_profile.v1.md`，长度上限 2400 字符，
必须只覆盖：中文 A 股研究身份、证据/推断/未知分离、PIT 与 teacher 防泄漏、因果链/
核心矛盾/反证/失效条件、工具自由但信息权限不扩张、结构化输出与可审计性。不得包含
raw/matrix 运维流程、Web、Git、OSS、StateIndex、standard 入库、云训练、测试目录或
项目模块路由。compiler 必须验证 profile 自身 hash、长度和必需语义条款，并证明完整
`AGENTS.md` 原文没有进入任何模型 request。

13 个节点的专属 Prompt 统一由以下八段组成：

1. Epistemic Objective；
2. Observation Procedure；
3. Evidence Standard；
4. Causal Reasoning Procedure；
5. Tool-use Strategy；
6. Counterfactual and Invalidation；
7. Synthesis Contract；
8. Learned Method Rules。

Workflow 八节点只在方法论 operator core 上不同；四个 Alpha 初始 Prompt 主体完全
相同；Beta 使用跨报告矛盾抽象 Prompt。seed 只从冻结词表中确定性选择等价措辞、排序
和 tie-break，不改变节点职责，也不制造 Alpha 初始差异。

`Learned Method Rules` 不是追加日志，而是当前 checkpoint 的完整最小方法规则集。每个
节点最多四条，按规则 semantic-core hash 稳定排序。Backward 产生的 PromptPatch 永远
不能直接进入该段；只有 RuleFusion 输出并通过 PostFusion Gate 的完整 rule set 才能
原子替换旧集合。

### 4.2 Learned Method Rule

进入 Prompt 的每条规则必须表达为：

```text
当遇到什么信息结构
→ 应执行什么观察、检验或推理操作
→ 如何区分证据与推断
→ 什么条件下判断失效
```

Prompt/PromptPatch 的方法规则正文禁止包含：

- document_id、node_id、hash、路径或 URL；
- 日期、年份、目标月份和数字；
- 资产代码；
- 人物、机构、政策、报告或新闻专名；
- 历史报告原句和单篇报告数值；
- 具体市场事件；
- 固定 Topic、Alpha 或 Beta 角色。

外层审计 envelope 可以包含 node_id、atom id 和 hash；禁止的是写入 checkpoint Prompt
的方法规则内容。

每条 fused rule 还必须在私有 envelope 中保存 `rule_hash` 与
`absorbed_source_rule_hashes`；所有旧规则和本窗候选 patch 的来源 hash 必须恰好被吸收
一次。该 provenance 不进入模型业务 Prompt。

### 4.3 原生 JSON Schema

所有节点继续输出 JSON，并使用 Codex 原生 JSON Schema 解码约束。RuleFusion 使用独立
`rule_fusion_output.v3` schema，输出 `node_id / fused_rules / source_absorption /
preserve_reason / audit_summary`，其中 fused_rules 为完整替换集而不是 patch。每次调用把本次合法
引用集合编译为节点专属 enum，包括：document hash、anonymous block id、Alpha claim
id、teacher atom id、GradientPacket target id、source rule hash。runner 仍执行二次
fail-closed validator。

输出合同分成同源双层：Codex API 接收其 Structured Outputs 明确支持的 Schema 子集；
完整研究合同仍保留 `uniqueItems`、字符串长度等服务端暂不支持的约束，并由 runner 在
本地二次验证。子集编译只能删除 config 冻结的“不受支持关键字”，不得删除动态 enum、
required、`additionalProperties:false`、类型、数组数量或数值边界。完整 Schema hash 与
原生子集 Schema hash 都进入调用 identity。服务端返回 `invalid_json_schema` 等确定性
4xx 合同错误时必须立即失败，不得消耗剩余重试预算。

任何自由生成的引用、越界引用、内部术语、缺少四个 Beta 或不完整 Alpha 报告均不得
进入下一个 barrier。

## 5 数据、窗口与 PIT 可见性

### 5.1 三个同构文本 matrix

三个 matrix 结构完全相同：

- index=`(ann_date,biz_date,document_id)`；
- columns=`topic_code`；
- 每个非空 cell 对应一篇报告在该 channel 的文本；
- title/body/reference 只改变 cell 内容，不改变取数逻辑；
- ann_date=biz_date=根报告 publish time；
- 不做未来填充和跨文档聚合。

基线 matrix：

| channel | matrix |
|---|---|
| title | mac_cn_doc_research_pit_title |
| body | mac_cn_doc_research_pit_body |
| reference | mac_cn_doc_research_pit_reference |

所有消费先读同名 `.md`，再经 `MatrixAdapter(..., keep_ann=True)`；禁止直接读取 parquet
或 raw。v2 hash 一致时可复用 matrix 与 FeaturePack。

### 5.2 WindowTeacherPack

PublicInputView 只包含目标月之前六个完整自然月的三 channel 文本；HiddenTeacherView
包含目标月全部 teacher-eligible 报告的 FeaturePack、atoms 和完整正文。

Forward 全程禁止看到目标报告：

- 标题、数量、Topic、document_id、正文、reference；
- HiddenTeacher FeaturePack 与 embedding；
- 目标月份之后的数据；
- backward 诊断和 v2 历史目标答案。

13 个 Forward 全部完成后才解封 HiddenTeacher。Backward 完整原文只存在于当前窗口
临时 teacher workspace，不得直接写入 Prompt。

### 5.3 首 Fold

训练目标月：

```text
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
```

验证目标月为 2021-06、2021-12；2022 推理为 01—12 每月一个窗口。

每个窗口：

- `target_start` 为目标月首日 00:00 Asia/Shanghai；
- `target_end` 为下一月首日，右开；
- `context_start=target_start-6个自然月`；
- `context_end=target_start`；
- 输入必须满足 `ann_date < target_start`；
- target 必须满足 `target_start <= publish_ts < target_end`。

2016-12 的物理 matrix 从 2016-06-26 起，compiler 必须记录此前 25 日 coverage gap，
不得补齐或外推。

## 6 PIT Research Sandbox

### 6.1 Workspace 结构

八个 Workflow Forward 节点获得独立、一次性 sandbox：

```text
/workspace/input/
  public_reports/
  pit_market_snapshot/
  evidence_table/
/workspace/tools/
  text_stats
  time_series_stats
  cross_section_stats
  regression
  correlation
/workspace/scratch/
  Agent 生成的 Python 脚本和临时结果
/workspace/audit/
  command_ledger.jsonl
  script_hashes.json
  data_access_ledger.jsonl
```

基线 `pit_market_snapshot` 由 reference matrix 中本窗口可见的结构化数值证据确定性抽取，
不擅自引入未获确认的新行情 matrix。以后增加数值 matrix 时只能在 config allowlist 中
注册，并由同一 snapshot compiler 在 `ann_date < target_start` 下物化；不改变节点代码。

### 6.2 权限

- 工具选择不设白名单。Workflow、Alpha、Beta、Backward 与 RuleFusion 都可在各自一次性
  sandbox 内自由使用执行环境中任何已可用工具，包括 Bash、Python、搜索/浏览、统计程序、
  MCP 及 runner 注入工具，也可自行编写 scratch 脚本；不得按角色关闭某类工具，也不得以
  固定调用次数终止一个仍在取得进展的节点。工具不扩张节点的信息权限，仍只能读取本层
  可见输入，只能写 `/workspace/scratch` 和 `/workspace/audit`；
- Workflow 读取 PIT 公开资料、参考证据和市场快照；Alpha 只读取匿名融合结果；Beta 只
  读取匿名 Alpha 报告包；Backward 只读取当前窗口训练 artifact、teacher 和 loss。允许
  工具不会把上游私有身份、其他层输入或未来信息暴露给下游；
- 新闻 MCP 继续严格要求 `resolved_as_of < target_start`；任何网络型工具取得的内容也必须
  能证明其在 `target_start` 前已公开，否则只记录为越界响应并不得进入节点上下文或产物；
- raw、项目根、完整 `.data`、目标月和未来路径由 OS sandbox 明确拒绝；
- 任一越界读取、未记账命令或输出 hash 缺失立即终止整个窗口。

实现使用独立临时目录、冻结 `sandbox-exec` profile、Codex ephemeral/ignore-user-config/
ignore-rules 与 JSONL 事件解析。隔离采用单层、进程感知的外部 Seatbelt：整棵进程树
共享精确的文件读写白名单，只有 Codex 原生客户端 `process-path` 获准读取登录凭据并
访问模型 API/本地新闻 broker。每次节点调用使用独立的临时 `CODEX_HOME`，只复制认证
与模型缓存并允许客户端初始化其 ephemeral state；Bash/Python 子进程因 process filter
不匹配而不能读取该目录，调用完成后目录整体销毁。Codex 内置二次 sandbox 必须关闭，避免 macOS 禁止嵌套 Seatbelt；这不改变
外层 OS 强制隔离。sandbox 内 Python 固定使用系统 `/usr/bin/python3`，不得引用已被
外层拒绝的项目 venv。`sandbox-exec` profile hash、运行时 allow-read 路径和 deny canary
必须进入 checkpoint。不得只依赖 Prompt 自律声称隔离。

### 6.3 工具审计

每个命令记录：argv、cwd、开始/结束时间、exit code、stdout/stderr hash、输入文件 hash、
输出文件 hash。scratch 中每个 `.py` 保存脚本 hash。数据访问 ledger 保存被读取逻辑表、
PIT 上界、行数与 payload hash；不把完整工具输出写入 Prompt checkpoint。

工具目录提供冻结的精简 `USAGE.md` 和 hash-based `.pyc` 便捷工具束，但这些命令不是
白名单。runner 只审计命令、脚本、数据访问和产物 hash，不审计“采用了哪一种工具”。
命令数、工具种类数与重试数仅作为可观测性指标，不得设置总量硬门；保护机制只针对整体
激活超时、重复输入输出 hash 且没有新增证据/产物的无进展循环、越界访问和未记账副作用。
网络仍是信息权限而非工具权限：浏览器、搜索和 MCP 可以自由调用，但只有满足本窗口 PIT
合同的响应才能被消费；不能证明历史可见性的响应 fail closed，而不是禁用整类工具。

## 7 Alpha 多视角精度

### 7.1 四类冻结表示

对每篇 Alpha 和每篇目标报告构建四类表示：

1. `semantic`：完整报告语义；
2. `logic`：核心矛盾、因果边、完整链、条件、失效与替代解释；
3. `evidence`：证据项、数据覆盖、单位、比较基准、冲突与缺失；
4. `style`：体裁、篇章、段落节奏、论据到判断的过渡、信息密度、不确定性和收束。

semantic / logic / evidence 使用冻结 Qwen embedding 并做 float32 L2 归一化。目标 logic
和 evidence 从 FeaturePack 冻结字段编译；Alpha logic/evidence 从其 private refs 对应的
匿名块、claim attribution 与 report_text 编译。不得让 LLM 直接给距离打分。

超过单次模型安全长度的表示文本，按段落优先、句子次级的确定性边界切成至多 6000 个
非空白字符的无重叠块；逐块 embedding 后按块的非空白字符数加权求和，再做 float32
L2 归一化。该规则用于覆盖完整文本，不按目标年拟合，也不允许静默截断尾部。

style 使用报告正文的冻结 16 维 deterministic StyleVector：

1. 每千字段落数；2. 每千字句子数；3. 平均句长；4. 句长离散度；
5. 平均段长；6. 标题密度；7. 数字密度；8. 证据标记密度；
9. 因果连接词密度；10. 转折/递进连接词密度；11. 不确定性词密度；
12. 确定性判断词密度；13. 条件词密度；14. 枚举密度；
15. 引用密度；16. 结论收束词密度。

所有分量用 SPEC 冻结的有界解析变换缩放到 `[0,1]`，再做 L2 归一化；不在目标年拟合
scaler。style blueprint 作为 Alpha 写作条件和审计信息，不替代实际 report_text 的
StyleVector。

StyleVector 解析器冻结为 Unicode 非空白字符计数、非空行段落、中文/英文句末符、
Markdown/中文序号标题、金融证据/因果/转折/不确定/确定/条件/结论词表及固定数字、枚举、
引号模式。每个原始计数或长度除以 config 中对应 cap 后截断到 `[0,1]`。

### 7.2 报告距离

四个子距离均为单位向量平方 L2，范围 `[0,4]`：

\[
D_x(u,v)=\lVert \operatorname{norm}(u)-\operatorname{norm}(v)\rVert_2^2
\]

\[
D_{report}
=\frac{D_{semantic}+D_{logic}+D_{evidence}+D_{style}}{4}
\]

\[
L_{\alpha}=\operatorname{mean}_k\min_{i=1,\ldots,4}
D_{report}(Y_k,\alpha_i)
\]

动态最近 Alpha 只在当前窗口 loss/attribution 使用，不形成跨窗口固定角色。四个子距离
不设置自由权重。

## 8 Alpha-Beta 语义反应函数

令四篇 Alpha 的 semantic unit vectors 为：

\[
A=[a_1,a_2,a_3,a_4]
\]

四个 Beta 核心矛盾的 semantic unit vectors 为：

\[
B=[b_1,b_2,b_3,b_4]
\]

对每个目标语义原子 \(y_k\)，runner 求解：

\[
\hat y_k=W^\alpha_kA+W^\beta_kB
\]

约束：

\[
W^\alpha_k,W^\beta_k\geq0,\qquad \sum W_k=1
\]

联合残差：

\[
L_r=\operatorname{mean}_k\lVert y_k-\hat y_k\rVert_2^2
\]

求解器固定使用批量 projected-gradient simplex solver：以均匀权重初始化，步长由
`2*lambda_max(X^T X)` 的倒数确定，每步执行确定性欧氏单纯形投影，达到冻结容差或
最大迭代停止。runner 同口径再解 Alpha-only 四维单纯形。LLM 不参与权重与 residual
数值计算。

每个原子保存：

- 完整 \(W^\alpha,W^\beta\)；
- nearest Alpha、nearest Beta；
- Alpha-only residual；
- Alpha+Beta residual；
- Beta 边际改善；
- 完全未覆盖标记；
- solver 收敛状态、迭代数和 KKT 误差。

`fully_uncovered` 不引入自由阈值：当该目标原子与全部四个 Alpha、四个 Beta 的最大
余弦相似度均不大于 0 时为 true，否则为 false。

## 9 去公共主题多样性与 Beta 坍缩

### 9.1 公共主题残差化

定义目标任务公共主题方向：

\[
q=\operatorname{norm}\left(\operatorname{mean}_k y_k\right)
\]

对 Alpha/Beta 文本向量移除公共主题投影：

\[
\tilde z=z-(z^\top q)q
\]

\[
L_A=\operatorname{mean}_{i\ne j}
\cos(\tilde a_i,\tilde a_j)^2
\]

\[
L_B=\operatorname{mean}_{i\ne j}
\cos(\tilde b_i,\tilde b_j)^2
\]

若某残差向量范数低于冻结 epsilon，说明该头只有公共主题、没有独立方向；任何包含该
退化向量的 pair penalty 固定为 1，而不是静默当成 0。

若目标原子均值本身的范数不高于 epsilon，公共主题方向记为零向量、跳过投影并记录
`degenerate_common_theme=true`；不得从节点顺序或随机数构造替代方向。

### 9.2 Beta 责任坍缩

从反应函数定义每个 Beta 的平均责任：

\[
m_j=\operatorname{mean}_k W^\beta_{k,j}
\]

若 \(\sum_jm_j\le\epsilon\)，固定 `L_collapse=1`。否则：

\[
p_j=\frac{m_j}{\sum_lm_l}
\]

\[
L_{collapse}=1-\frac{-\sum_jp_j\log p_j}{\log 4}
\]

该归一化熵损失在责任均匀时为 0、单一 Beta 独占时为 1；不设置阈值或可调权重。

### 9.3 总多样性与总 loss

\[
L_{div}=\frac{L_A+L_B+L_{collapse}}{3}
\]

\[
L_{total}=L_{\alpha}+L_r+L_{div}
\]

三个宏观项权重均固定为 1。禁止对原始 `[4 Alpha,4 Beta]` 做全体两两正交，因为 Beta
必须与部分 Alpha 保持合理语义关联。L_total 只用于 checkpoint/early stopping，
Backward 读取细粒度 RichLoss 与相关分量，不读取一个压缩后的 L_total 猜原因。

## 10 RichLossBundle v3

每个窗口至少保存：

### 10.1 Alpha 精度

- 四类报告距离和等权 D_report；
- Alpha 与目标报告动态匹配；
- 每篇目标报告未覆盖章节；
- 事实、逻辑、数据和文学性差异；
- 错误生成与缺失生成。

### 10.2 Alpha-Beta 反应函数

- 完整 \(W^\alpha,W^\beta\)；
- Alpha-only 与 Alpha+Beta residual；
- Beta 边际解释增益；
- 每个目标原子的责任归属、solver 状态与未覆盖标记。

### 10.3 多样性

- 原始与去主题后的 4×4 Alpha 相关矩阵；
- 原始与去主题后的 4×4 Beta 相关矩阵；
- 重复结论、重复矛盾和退化残差向量；
- Beta 责任分布、归一化熵和坍缩值。

### 10.4 信用分配

- Workflow 匿名块被哪些 Alpha claim 引用；
- Alpha claim 对每个 Beta 的贡献；
- Beta 对目标原子的贡献；
- 工具调用对最终 claim 的贡献；
- 未使用、错误、冗余或被误用的中间结果；
- schema、PIT、sandbox 和引用合同错误。

## 11 真正的反向消息传播

### 11.1 optimizer.zero_grad()

窗口开始时：

1. 清空所有 transient GradientPacket 与 direction buffer；
2. 保留上个已提交 checkpoint 的完整 fused learned method rule sets；
3. 清空工具会话和 teacher 访问状态；
4. 固结 13 个 Prompt hash；
5. 保存 `window_start_context_hash`。

### 11.2 Beta Backward ×1

输入：四篇 Alpha 完整报告、四个 Beta、目标核心矛盾卡和相关目标原文、反应函数残差、
Beta 原始/残差化相关矩阵、责任分布、遗漏/误生成/重复问题和 immutable contracts。

输出：

- Beta 节点自身 PromptPatch；
- 分别面向四个 Alpha 的 GradientPacket；
- preserve / missing / redundancy / desired_delta；
- 证据 atom 引用与 genericity 自检。

### 11.3 Alpha Backward ×4

每个 Alpha 接收：本头完整报告、动态匹配目标报告及完整原文、semantic/logic/evidence/
style 差异、Beta 返回的矛盾缺口、本头 residual、与其他 Alpha 的重复、本头引用的匿名
Workflow 块及隐藏 sidecar 映射。

输出：

- 本 Alpha PromptPatch；
- 面向相关 Workflow 节点的 GradientPacket；
- 应保留、删除、补充和重构的方法。

### 11.4 Workflow Backward ×8

每个节点接收：本节点原输出、脚本/数据/工具 ledger、Alpha 梯度消息、经 Alpha 传递的
Beta 矛盾缺口、被引用/未引用/误用内容、与其他 Workflow 的冗余、相关 teacher atoms
和当前窗口原文访问权。输出本节点的通用方法论 PromptPatch。

### 11.5 optimizer.step()

1. 13 个 backward 全部结束后才进入确定性 PreFusion Gate；
2. 每个 patch 最多提出一个原子方法增量；无可靠更新时必须输出 `preserve_only`；
3. 无论候选是接受、拒绝还是 preserve，均启动 13 个全新的 Luna RuleFusion activation；
   被拒绝节点只能融合旧规则并给出保留诊断，不能绕过门偷偷吸收候选；
4. 每个 RuleFusion activation 将本节点旧规则与合格候选压缩成最多四条完整 fused rules，
   并返回逐来源 hash 的吸收映射；
5. 13/13 barrier 后执行 PostFusion Gate。任一 PreFusion、schema、来源覆盖、语义保真、
   规则低相关、泄漏或引用 hard gate 失败，整窗 apply_count=0；
6. 全部门通过后，按稳定 node 顺序一次性原子替换 13 份完整 rule set；不得逐条 append，
   不得出现部分节点提交；
7. 保存每个 GradientPacket、PromptPatch、RuleFusion 调用、来源吸收、规则前后 hash 和
   `window_end_context_hash`；
8. validation 全流程 diagnostic_only，Prompt hash 前后必须一致。

对应关系为：`zero_grad()` 清空当前窗瞬态梯度消息但保留 checkpoint；`loss.backward()`
只生成分层 GradientPacket 与候选 PromptPatch；`optimizer.step()` 由 Luna 完成非可微
语义融合，再由 deterministic gate 审核并原子替换完整规则集。

## 12 Prompt 通用性、RuleFusion 与防记忆门

### 12.1 PreFusion PromptPatch Gate

候选 PromptPatch 接受门固定包含：

1. **实体检测**：冻结通用实体模式 + 当前 teacher/public proper-noun lexicon；
2. **数字/日期/ID 检测**：规则正文不得包含数字、日期、代码、hash、路径或 URL；
3. **长片段相似度**：与当前及历史 teacher 规范化文本做冻结长度 n-gram 和相似度检查；
4. **跨文档适用性**：至少两个独立错误原子，且来自至少两篇目标报告；
5. **跨 Topic 反事实泛化**：当前窗口存在多个 Topic 时，支持证据必须覆盖至少两个
   Topic；单 Topic 窗口的候选规则进入 deferred pool，不得当窗应用；
6. **语义冗余诊断**：与本节点现有规则和同层规则计算冻结 embedding 相似度，作为
   RuleFusion 输入；高相似候选不直接追加，而是要求融合进已有规则；
7. **独立错误支持**：support atoms 不得只是同一 claim 的重复切片；
8. **规则结构**：必须完整包含 information structure、operation、evidence/inference
   boundary 和 invalidation 四段。

所有阈值、正则版本、generic allowlist、实体词表 hash、embedding identity 和 deferred
候选状态来自 config/checkpoint。Patch 只能把通用方法写入 Prompt；teacher 原文和实体
永远留在窗口 artifact。

Backward 每次 activation 只暴露按 joint residual 降序、atom id 稳定打破并列后的前
48 个正残差 teacher atoms；这与原生 schema 的 48 项上限闭合。零残差 atom 不能作为
规则更新支持证据。若不足以满足跨原子/跨文档门，节点必须 `preserve_only`，不得用无关
atom 填充支持数。

### 12.2 RuleFusion 输入与模型职责

每个节点的 Luna activation 只读取：compact profile、本节点 operator core、本节点当前
完整规则集、一个候选 patch 及 PreFusion 判定、冻结 embedding 相似矩阵和动态 source
hash enum。它不得读取 teacher/public 原文、Forward 输出、其他节点规则或 loss 文本。

Luna 的职责是语义 optimizer，而非内容创作者：保留旧规则中仍有效的独立方法；把同义、
包含或互补的新旧规则融合成更短的上位规则；只有确有独立信息结构/操作时才保留多条；
不得删除任何输入方法语义，不得加入输入中没有的方法、事实、资产或事件。

### 12.3 PostFusion RuleSet Gate

13 份完整输出逐节点确定性检查：

1. **来源守恒**：所有可吸收旧规则 hash 与合格候选 hash 构成动态全集；每个来源恰好
   出现一次，不得遗漏、重复或引用越界；被 PreFusion 拒绝的候选不得被吸收；
2. **语义保真**：逐输入规则与其目标 fused rule 的冻结 embedding 相似度达到 config
   下限，并由 Luna 输出结构化 absorption rationale；
3. **规则内低相关**：只对 `information_structure + operation` 计算 embedding，不把
   evidence/inference boundary 与 invalidation 的通用合同文本混入；任意输出规则对超过
   config 上限必须继续融合，最多四条；
4. **Workflow 视角低相关**：对八个 Workflow 的 `operator core + fused semantic cores`
   计算节点中心；超阈值节点必须仍能由冻结 operator contract 证明职责不同。四个 Alpha
   初始 Prompt 字节级同构是刻意合同，不适用跨节点低相关门；
5. **结构与安全**：每条规则均含四段结构，且通过实体、数字、日期、ID、长原句、PIT、
   Topic/Alpha/Beta 固化和自哈希检查；
6. **原子性**：13/13 全通过才提交；任何失败均保留旧 checkpoint。

PostFusion 的拒绝不是静默丢弃或调阈值理由。runner 应把失败节点的阈值、违规 semantic-
core 对、低保真来源、内容门原因以及该节点上一版完整候选作为确定性修复反馈；只重试
失败节点，并在每轮之后把修复结果与未变节点重新组成 13 份完整候选复核。所有初始与修复
ledger 都进入 checkpoint，最终对外 `logical_call_count` 仍为 13；连续重复相同失败输出且
没有新增证据时按无进展保护失败关闭。

阈值、embedding identity、source enum、RuleFusion model/effort/schema/prompt hash 和两段
gate 版本全部进入 config、call identity 与 checkpoint。

## 13 单一 Config、模型与 Harness

所有变量来自 `config_v3.yaml`。所有 v3 public class/function 的第一参数必须是 config；
不得在模块级复制 topology、模型、窗口、预算、loss 或权限值。

冻结模型：

```yaml
models:
  workflow:
    executor: codex
    model: gpt-5.6-luna
    reasoning_effort: high
  alpha:
    executor: codex
    model: gpt-5.6-luna
    reasoning_effort: high
  beta:
    executor: codex
    model: gpt-5.6-luna
    reasoning_effort: high
  backward:
    executor: codex
    model: gpt-5.6-sol
    reasoning_effort: high
  rule_fusion:
    executor: codex
    model: gpt-5.6-luna
    reasoning_effort: high
```

Config 至少覆盖 topology、并发/barrier、模型、Prompt 模板、output schema、sandbox、
工具审计/无进展循环保护、loss/solver、embedding、数据窗口、checkpoint、retry/timeout、validation、
early stopping、Prompt gate 和人工批准状态。任何 config 变化生成全新 config hash/run
identity；除 SPEC 明示的 immutable 数据复用外，不兼容 identity 禁止读旧缓存。

## 14 Checkpoint、resume 与可观测性

### 14.1 v3 checkpoint

checkpoint 至少包含：

- 8 个 Workflow、4 个 Alpha、1 个 Beta 的完整 Prompt、规则和 hash；
- compact research profile 的源码、compiler、必需条款与编译结果 hash，并证明完整
  `AGENTS.md` 未进入 request；
- 四个 Alpha 初始 Prompt 字节级同构证明；
- 匿名融合器版本/hash 与隐藏 sidecar 合同；
- sandbox profile、工具合同、schema、模型和 reasoning effort hash；
- RichLoss、StyleVector、simplex solver、PreFusion/PostFusion gate identity；
- RuleFusion model/effort、system prompt、完整/原生 schema、来源 enum、13 份调用 ledger、
  source absorption 与 fused rule set hash；
- matrix、teacher、embedding 和窗口 identity；
- 每个 PromptPatch 与 GradientPacket 来源；
- train/validation 窗口、patience、best score 和错误统计；
- `prompt_update_cutoff / validation_label_cutoff / serving_start / serving_end`；
- run identity 与 v2/v3.0 incompatibility proof；旧 v3.0 run manifest、resume 与完整运行树
  必须按冻结 SHA256 在 preformal 和正式运行前后复核，不得被 v3.1 覆盖。

首个 accepted checkpoint：

- Prompt 更新数据截止 2020-12；
- checkpoint 选择只读评价截止 2021-12；
- serving_start=2022-01-01，serving_end=2022-12-31；
- 2022 推理不得重新拟合 embedding scaler、StyleVector 或 Prompt。

### 14.2 原子 resume

每个 window/barrier 结束后写一个完整 `.resume.json`：先写 `.tmp`，fsync 后
`os.replace`。resume 粒度至少到 epoch、phase、window、Workflow barrier、anonymous
fusion、Alpha barrier、Beta、loss、Beta backward、Alpha backward、Workflow backward、
PreFusion、RuleFusion 13/13 barrier、PostFusion/step。

相同 config/dataset/checkpoint/prompt/input/schema/model/effort/sandbox hash 的已完成调用
不得重复执行。部分 barrier 不得冒充完整 barrier。正式 annual checkpoint 后删除训练
active resume，但保留 manifest 引用；2022 使用独立 inference resume。

### 14.3 训练可观测性

每个 epoch 同时记录 train 与 validation 的 \(L_\alpha,L_r,L_{div},L_{total}\)，四类
报告距离、Beta 边际增益、责任熵、schema/tool/PIT 错误、调用重试和 patience。训练与
验证曲线必须同图展示，防止只看 best validation 掩盖过拟合。

> [历史经验] checkpoint 不只是 Prompt 文件；必须连同优化游标、best/patience、服务
> 区间、数据与合同身份一起原子保存，才能无损续训和机器审计。

## 15 v2 候选规则迁移

迁移流程：

```text
v2 learned rules
→ 读取只读源 checkpoint 并验证自哈希
→ 实体/日期/数字/ID/长原句清洗
→ 映射到 v3 的 13 个方法节点
→ 跨文档与跨 Topic 泛化检查
→ 与 v3 base rules 语义去重
→ candidate_rule_pool
→ PreFusion 初始化门
→ 13 个 Luna RuleFusion activation（一次性并行）
→ PostFusion 来源守恒/语义保真/低相关门
→ accepted_initial_fused_rule_sets / rejected / deferred
```

迁移 manifest 必须保存：源 checkpoint 路径与 SHA256、源规则数、每条目标节点、各门
判定、13 个 Luna 调用 identity/ledger、逐来源吸收、accepted/rejected/deferred 数、
目标 config hash 与结果 hash。确定性迁移器不得直接把候选写入 Prompt；不得把 v2 window
游标、loss、Prompt hash 或 provider cache 带入 v3。

高代价 embedding 复用必须用“源身份 + 内容 hash + 变换等价证明”机械审计；仅凭模型名
相同不得复用。

## 16 训练、验证、2022 推理与统计

### 16.1 Epoch 与 early stopping

1. v3 第一个 epoch 从 v3 base Prompt + 通过门控的候选通用规则开始；
2. 按时间升序执行 9 个实际训练窗口；
3. 每个训练窗口执行 13 Forward + 13 Backward + 13 RuleFusion + 原子 step；
4. 候选 Prompt 在 2021 两个验证窗口执行 13 Forward + 13 diagnostic Backward +
   13 diagnostic RuleFusion；
5. validation score 为两窗口 L_total 算术平均；
6. 候选 score 严格低于 best 才 ACCEPTED，否则 REJECTED 并回滚 best；
7. ACCEPTED 后 patience 清零，REJECTED 后 patience+1；
8. patience=3 时停止并恢复 best；
9. max_epochs 只是安全上限，先触达时停下对齐，不宣称收敛。

validation 产生的 GradientPacket、diagnosis 和 patch 不进入后续 Prompt。

### 16.2 2022 未见推理

accepted checkpoint 冻结后：

1. 逐月构建此前六个月 PublicInputView；
2. 目标月报告、数量和 Topic 完全隐藏；
3. 每月执行 8 Workflow → fusion → 4 Alpha → 1 Beta，共 13 次调用；
4. 不执行可更新 Backward，不修改 Prompt；
5. Forward 完成后才解封目标月 teacher 并计算 RichLoss；
6. 保存逐月、逐报告、逐原子、逐 Alpha/Beta 和信用分配结果；
7. 十二个月全部完成后生成年度统计；
8. 状态切为 `AWAITING_POST_2022_ALIGNMENT`。

### 16.3 2022 统计

至少输出：

- 每月报告数、空月、输入材料数、sandbox 命令数和 token 截断率；
- L_alpha、L_r、L_div、L_total 的月度分布与全年均值/中位数/分位数；
- semantic/logic/evidence/style 四类距离分布；
- 原始/残差化 Alpha/Beta 4×4 相关矩阵的月均、尾部和漂移；
- Alpha 动态覆盖报告数，不解释为固定角色；
- Beta 责任分布、熵、边际改善和坍缩月份；
- 八段 residual 类型、数量、距离和 Top 未覆盖模式；
- Workflow→Alpha→Beta→atom 信用分配；
- 新闻 MCP 调用率、命中率、时点违规和引用完整率；
- schema、sandbox、重试、超时和供应商错误；
- 逻辑还原、核心矛盾、数据提取覆盖三项业务分；
- 2021 validation 与 2022 unseen inference 的泛化差；
- 每个节点 PromptPatch→RuleFusion→完整 rule set 的演化历史、来源吸收、贡献、遗漏和
  失效迹象。

业务分沿用：

\[
S_{business}=0.30S_{logic}+0.50S_{conflict}+0.20S_{data}
\]

\[
S_{logic}=0.50S_{causal\_edge}+0.30S_{complete\_chain}
+0.20S_{condition\_failure}
\]

S_data 先做 entity/indicator/time/frequency/unit/value-direction/comparison 标准化，再用
字段兼容门、别名归一与 embedding 相似度匹配，不用文字相等。业务分只作外部解释，
不替代三项等权训练 loss。

## 17 Fixture、真实 canary 与验收门

v3.1 正式训练前必须机械验证以下 28 项：

1. Forward 并发峰值依次为 8、4、1；
2. Backward barrier 依次为 1、4、8；
3. RuleFusion 为 13 个全新 Luna activation 的单层并行 13/13 barrier；
4. train 与 validation 每窗调用数严格为 39；
5. inference 每窗调用数严格为 13；
6. compact profile 不超过 2400 字符且完整覆盖冻结必需语义条款；
7. 模型 request 不含完整 `AGENTS.md`，也不含 Web/Git/OSS/StateIndex/standard/云训练/
   测试目录等无关治理段；
8. 所有角色工具能力面开放，不存在工具/角色白名单或命令数 hard cap；全部调用有 ledger；
9. Alpha 正文不存在 node/agent/alpha/beta 等内部术语；
10. 下游模型可见上下文不存在 source_node_id；
11. hidden sidecar 能完整还原信用分配；
12. 四篇 Alpha 均为完整正式报告；
13. Beta 输出恰好四个核心矛盾；
14. 文学性节点输出 style_blueprint；
15. L_alpha、L_r、L_div 均由 runner 确定性计算；
16. 不使用原始八文本全相关惩罚；
17. Beta 责任矩阵与单纯形约束闭合；
18. Forward 期间 HiddenTeacher 读取数为 0；
19. sandbox 不能读取 raw、项目根、目标月或未来数据；
20. 网络响应只有 PIT 可证明部分能进入上下文；
21. PromptPatch 和 fused rules 不包含历史实体和文本记忆；
22. v2 候选初始化确实经过 13 次 Luna RuleFusion，初始规则每节点不超过四条；
23. PostFusion 来源 hash 恰好覆盖、输入语义保真且 semantic cores 通过低相关门；
24. validation 产生 13 份 Backward 与 13 份 RuleFusion 诊断但 Prompt hash 不变；
25. 任一 PreFusion/Backward/RuleFusion/PostFusion 失败时 13 份 rule set 全部不应用；
26. resume 后不重复已完成模型调用；
27. v2/v3.0 artifact SHA256 保持不变；
28. 新 run identity 与所有 v2/v3.0 identity 完全不同。

Fixture 必须使用小型三矩阵和确定性假 runtime 完整跑通
8→4→1→loss→1→4→8→13 RuleFusion→atomic step。随后真实 canary 必须分别验证 Luna
Workflow/Alpha/Beta、Sol 三层 Backward 与 Luna RuleFusion 的精确 model、effort、原生
schema、动态 enum、compact profile、工具开放合同和 sandbox。canary 不是正式训练数据，
不得写入 Prompt checkpoint。

完成 28 项、真实 canary 和 `ALIGN_REPORT_v3.1.0.md` 后，runner 必须返回成功硬停止：

```text
status=AWAITING_V3_FORMAL_TRAINING_APPROVAL
formal_training_started=false
```

真实 canary 的验收对象是 39 个逻辑调用最终全部闭合、每个调用的物理 attempt 数位于
`[1, models.runtime.max_attempts]`、没有 terminal failure，且 schema、PIT、sandbox、工具
审计与 diagnostic-only 检查全部通过；不要求 39 个调用均一次生成成功。Schema 或本地合同
纠错必须完整进入 attempt ledger，并在 ALIGN 中汇总发生重试的逻辑调用数、额外物理尝试数
和最大 attempt。`models.runtime.max_attempts` 只约束单个模型响应的合同修复，不是节点内部
工具调用次数上限；工具调用仍按 capability-open 合同只观察、不设总量硬门。

只有研究员明确确认后，主任务才能写入一次性 approval artifact 并启动
`train-through-2022`。完成 2022 统计前不得宣称年度门完成。

## 18 一键运行、状态机与版本记录

目标入口：

```bash
.venv/bin/python3 \
  factor/panyue/agent_market_research_training/exploration/run_v3.py \
  --config factor/panyue/agent_market_research_training/config_v3.yaml \
  --stage readiness

.venv/bin/python3 \
  factor/panyue/agent_market_research_training/exploration/run_v3.py \
  --config factor/panyue/agent_market_research_training/config_v3.yaml \
  --stage preflight-through-alignment

# 仅在人工批准 artifact 已存在后
.venv/bin/python3 \
  factor/panyue/agent_market_research_training/exploration/run_v3.py \
  --config factor/panyue/agent_market_research_training/config_v3.yaml \
  --stage train-through-2022
```

状态机：

```text
V3_SPEC_FROZEN
→ V3_IMPLEMENTATION_IN_PROGRESS
→ V3_FIXTURE_PASSED
→ V3_REAL_CANARY_PASSED
→ AWAITING_V3_FORMAL_TRAINING_APPROVAL
→ V3_FORMAL_TRAINING_IN_PROGRESS
→ V3_ANNUAL_CHECKPOINT_ACCEPTED
→ V3_2022_INFERENCE_IN_PROGRESS
→ AWAITING_POST_2022_ALIGNMENT
```

版本记录：

| 版本 | 日期 | 变更 |
|---|---|---|
| v3.1.0 | 2026-08-04 | 保留 v3.0 数据/teacher 资产但以新身份重建 Prompt 训练：完整 AGENTS 注入改为 ≤2400 字符 compact research profile；每窗在 13 Backward 后新增 13 路并行 Luna RuleFusion，以来源守恒、语义保真和 semantic-core 低相关门原子替换完整规则集；工具合同改为 capability-open / information-closed，删除工具白名单与命令数 hard cap；v3.0 approval/run/resume 只读保留 |
| v3.1.0-impl.1 | 2026-08-04 | 真实初始 RuleFusion canary 发现新 schema 缺通用 `schema_version`，19 次返回均被本地合同拒绝且未更新 Prompt；补齐常量字段并提升 output contract identity，失败 ledger 只读保留后以新 config identity 重跑 |
| v3.1.0-impl.2 | 2026-08-04 | 第二次真实初始 RuleFusion 暴露空来源节点自审语义歧义：`workflow_node08` 在 12 次 schema-valid 输出中持续把空集保真/低相关报告为 false，13/13 barrier 原子拒绝且 Prompt 未更新；现将空来源严格定义为 `fused_rules=[]`、`source_absorption=[]`、保真/低相关空集真值为 true、未新增方法为 false，并编译进动态原生 Schema，提升 output contract identity 后重跑 |
| v3.1.0-impl.3 | 2026-08-04 | 第三次真实初始化的 13 个 Luna schema 调用全部成功，但 Workflow 五与 Alpha 一/三/四的 semantic-core 最高相似度仍高于冻结上限，PostFusion 正确原子拒绝；补齐 optimizer 闭环：确定性门仅向失败节点回传违规对与上一候选，复用其余成功 ledger 做局部修复，再以完整 13 份规则复核，不放宽低相关阈值、不丢弃既有结果 |
| v3.1.0-impl.4 | 2026-08-04 | 移除真实 canary “39 个逻辑调用必须零重试”的旧门：验收改为 39/39 最终成功、物理 attempt 不越过统一 `max_attempts`、无 terminal failure 且全部 schema/PIT/sandbox/工具审计闭合；合同纠错只做可观测性统计，`max_attempts` 不得被解释为工具调用上限 |
| v3.0.0 | 2026-08-04 | 不兼容重建为 8 Workflow→匿名融合→4 完整 Alpha 报告→1 Beta/4 核心矛盾；四视角 Alpha loss、非负单纯形 Alpha-Beta 反应函数、去公共主题多样性、1→4→8 Backward、受控 PIT Sandbox、高维 Prompt 通用性门；v2 只读归档，首 Fold 重新训练 |
| v3.0.0-impl.1 | 2026-08-04 | 明确完整本地 Schema 与 OpenAI Structured Outputs 支持子集的双层合同；确定性 4xx 不重试，不改变研究语义或冻结拓扑 |
| v3.0.0-impl.2 | 2026-08-04 | 接受研究员对 Alpha 报告 Prompt 的人工微调，并把 `harness.prompt_template_version` 提升为独立修订；旧 preformal 证据只读保留，旧 ALIGN 归档为 `ALIGN_REPORT_v3.0.0_prompt_a6731cf7.md`，当前 Prompt 以新 config/run identity 重过 fixture、真实 canary 与 ALIGN 后方可训练 |
| v3.0.0-impl.3 | 2026-08-04 | 修复 sandbox 工具源码审计的命令段归属：只拒绝读取器直接读取 `research_tools.pyc`，不再把“执行工具 + 读取 scratch 结果”的同一 shell 行误判为展开工具束；失败 canary ledger 保留，sandbox 协议修订后以新 config identity 重跑 |
| v3.0.0-impl.4 | 2026-08-04 | 依据研究员确认，将工具合同调整为“工具自由、信息受限”：四类节点均可在本层 PIT sandbox 内自由使用可用工具，便捷工具不构成白名单；只保留层级输入、未来信息、网络、读写根与完整审计约束 |

## 历史经验

| 经验 | 类别 | 注入位置 | v3 采用方式 |
|---|---|---|---|
| [[experience/auto-factor-replicate/panyue/entries/ml_epoch_resume_checkpoint|长训练原子 resume]] | 方法 | §14 | 每个 barrier 原子写完整 Prompt/游标/best/patience 状态 |
| [[experience/auto-factor-replicate/panyue/entries/ml_checkpoint_manifest_audit|checkpoint 机器审计]] | 方法 | §14 | 强制数据、合同、服务区间、Prompt 与 run identity manifest |
| [[experience/auto-factor-replicate/panyue/entries/ml_checkpoint_serving_lifecycle|checkpoint 服务区间]] | 方法 | §14/§16 | 明确更新/选择截止与 2022 serving 区间 |
| [[experience/auto-factor-replicate/panyue/entries/ml_factor_train_inference_boundary|训练推理分离]] | 失败 | §16 | 推理不得隐式训练或更新 Prompt |
| [[experience/auto-factor-replicate/panyue/entries/pt_cache_hash_equivalence_audit|缓存 hash 等价证明]] | 成功 | §1/§15 | v2 matrix/FeaturePack/embedding 只在机械等价证明后复用 |
| [[experience/auto-factor-replicate/panyue/entries/low_vol_dividend_growth_pit_consumption|双 index PIT 消费]] | 失败 | §5/§6 | MatrixAdapter 唯一入口，禁止手写 groupby/ffill |
| [[experience/auto-factor-replicate/panyue/entries/event_table_snapshot_foresight_trap|事件表终态前视]] | 失败 | §5/§17 | snapshot 字段逐项以真实可见时点锚定，越界 hard fail |
| [[experience/auto-factor-replicate/panyue/entries/ml_train_val_overfit_monitor|train/val 过拟合监控]] | 方法 | §14/§16 | 同口径双曲线、gap 与 best 增量联合审查 |
| [[experience/auto-factor-replicate/panyue/entries/ml_training_observability|训练可观测性]] | 方法 | §14/§16 | 结构化 epoch/window metrics，不依赖自然语言日志 |
