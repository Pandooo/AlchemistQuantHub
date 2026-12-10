# SPEC — agent_market_research_training

> 版本：v4.4.6  
> 状态：SPEC_FROZEN_CP0_CP1_CP2_APPROVED  
> 研究性质：research_only，不创建 factor.py，不进入 standard  
> 上一版：[[SPEC_v4.4.5|v4.4.5 完整归档，只读]]  
> 更早版本：[[SPEC_v4.4.4|v4.4.4]] · [[SPEC_v4.4.3|v4.4.3]] · [[SPEC_v4.4.2|v4.4.2]] · [[SPEC_v4.4.1|v4.4.1]] · [[SPEC_v4.4.0|v4.4.0]] · [[SPEC_v4.3.0|v4.3.0]] · [[SPEC_v4.2.0|v4.2.0]] · [[SPEC_v4.1.0|v4.1.0]] · [[SPEC_v4.0.0|v4.0.0]] · [[SPEC_v3.1.0|v3.1.0]] · [[SPEC_v3.0.0|v3.0.0]] · [[SPEC_v2.1.2|v2.1.2]] · [[SPEC_v1.6.1|v1.6.1]] · [[SPEC_v0.58.0|v0.58.0]]

## 0. 执行摘要与当前硬门

本研究训练的不是底模权重，而是一个由 16 个 `Prompt + Agent + Workspace` 节点组成的
Skill Bundle 网络。Skill Bundle 是本阶段的可学习参数；Harness 是承载 LLM 的固定环境，
其强化学习式自我进化留给后续课题。

v4 的参数地址空间仍可记为 `2 × 8 = 16`：第一组是 8 个 Workflow 节点，第二组是
4 个 Beta 与 4 个 Alpha 节点。实际依赖图是 `Workflow[8] → Beta[4] → Alpha[4]`；
四个 Beta 并行、四个 Alpha 并行，每个下游节点全连接读取八个 Workflow 输出，
Alpha 还固定读取与自己配对的 Beta。

```mermaid
flowchart LR
    D["三个PIT文档Matrix<br/>title/body/summary"] --> TA["Topic Aggregation<br/>清洗、发现、分类、冻结"]
    TA --> R["TopicRegistry v4<br/>冻结T=8"]
    R --> X["历史特征<br/>X[2,I,T]"]
    R --> Y["未来一个月目标<br/>Y[2,1,T]"]

    X --> SW["Student Workflow<br/>8个Skill节点并行"]
    SW --> SB["Student Beta<br/>4个Skill节点并行"]
    SW --> SA["Student Alpha<br/>4个Skill节点并行"]
    SB --> SA

    Y --> TW["隔离Target Pass<br/>同一Checkpoint"]
    TW --> TB["Bʸ[T,4]"]
    TW --> TAA["Aʸ[T,4]"]

    SA --> LOSS["6个冻结Loss Evaluator"]
    SB --> LOSS
    TB --> LOSS
    TAA --> LOSS
    Y --> LOSS

    LOSS --> ATOM["RichLossAtom Router"]
    ATOM --> OPT["16个独立Backward Optimizer"]
    OPT --> GATE["确定性Bundle Gate"]
    GATE --> CKPT["原子Skill Bundle Checkpoint"]
```

本版冻结以下总原则：

1. 三个宏观损失项等权，均为 `1`，不搜索权重；
2. Topic 对应资产轴，`document_id` 对应行情时点上的观测，一切文本 matrix 同构；
3. Context 不是把全部文本塞入 Prompt，而是可寻址 Tensor Handle 加自由工具检索；
4. 工具采用 `capability-open / information-closed`：可自由选择和反复使用已注册工具，
   工具调用数没有 hard cap；信息时点、目标泄漏和写入边界仍 fail closed；
5. 不引入记忆半衰、L1/L2/L3 晋级或独立实时 memory。首个基线只训练完整 Skill Bundle；
6. 默认 LLM 协议为 `qodercli / DeepSeek-V4-Flash`（16 节点 / Target / Evaluator /
   Optimizer 统一）。`codex / gpt-5.6-sol / xhigh` 及其他模型只作为以后有业务问题
   定义的消融对象，不做无意义参数搜索；
7. 金融结构化数据查询必须从 `.data` 开始，并经 MatrixAdapter/BaseMatrix；`.data`
   局部缺 README 只能登记文档缺口，不能作为绕过 `.data` 的理由；
8. 正式长跑直接投递云端 GPU，采用 detached/asynchronous 模式；调度命令返回 job/run
   identity 后主进程继续工作，不阻塞等待训练结束；
9. v3.1 的 SPEC、代码、运行、checkpoint、ledger 和 ALIGN 全部只读保留。v4 不从空白
   数据工程重做，但任何旧资产只有经过 hash 与语义等价审计后才能复用；
10. 完成首个年度 accepted checkpoint 和 2022 未见资料推理统计后，状态必须停在
    `AWAITING_POST_2022_ALIGNMENT`，不得自动训练 2023。

CP0 已于 2026-08-05 由研究员有条件批准。批准同时冻结以下三项增量约束：

```text
1. 所有周度工作报告一律 DROP_NOISE；
2. Topic 聚合按年度 PIT 扩展窗生成累计快照，主聚合器固定为 qodercli / DeepSeek-V4-Flash；
   每个新年度都用“此前全部可见报告 + 本年新增报告”重新聚类，不做逐年独立聚类；
3. 每个累计快照的最终聚类至少包含 3 篇不同报告；不足 3 篇及无法稳定分类的残余报告进入 UNKNOWN，
   不参与 loss/backward，只向 Student/Inference Workflow 开放只读检索。
```

八个 Topic 的名称、`topic_code`、轴序和边界已经通过 CP0。

2026-08-06 研究员在 [[DATA_COVERAGE_AUDIT_v4.0.0|数据覆盖审计]] 与 Matrix 投影审计基础上
批准四项增量决策，一并冻结进本版：

```text
1. CP1 数据覆盖采用方案 B：首个 train-update 目标月由 2016-01 延后到 2017-01，
   六个月历史窗与一个月目标窗不缩短；第一窗 2016-07-01 起被有效语料完整覆盖，
   不引入稀疏 mask，也不回放已剔除的公共原文噪音；
2. CP2 静态三 Matrix 投影冻结为 birth_snapshot_primary：每篇报告采用首次进入
   Registry 时的 primary Topic，保持 ann=biz=publish；跨快照重分类只留在
   Registry 审计，不回写 Matrix；
3. 年度训练控制器参数冻结：max_epochs=10；patience=3；跑满 max_epochs 仍未
   early stop 时硬停 `AWAITING_MAX_EPOCH_ALIGNMENT`；provider 安全闸门为
   100,000 物理 turn，超限 fail closed 停在 `AWAITING_PROVIDER_BUDGET_ALIGNMENT`；
4. 16 节点 / Target / Evaluator / Optimizer 的默认执行协议由 codex / gpt-5.6-sol /
   xhigh 切换为 qodercli / DeepSeek-V4-Flash；codex 协议降级为日后有业务问题
   定义的消融候选。
```

当前状态为 `V4_TOPIC_REGISTRY_BUILDING`（文本完整性收尾执行中）：2026-08-06 研究员
在 [[TEXT_INTEGRITY_AUDIT_v4.0.0|文本完整性审计]] 基础上确认此前多个会话遗留的收尾
方案并要求中继完成，本版一并冻结两项增量决策：

```text
5. 文本完整性处置（研究员意见 6，中继收尾）：
   ① supplement=9 —— 2017-2019 年 9 篇图片型 Article
      (656/659/662/663/664/667/670/677/678) 使用已逐页人工复核的视觉转录
      enrichment（hash 绑定，page_by_page_reviewed）补齐正文；
   ② demote=168 —— 2022 年 167 篇调研纪要/业绩点评类空壳记录 + 训练期 1 篇
      root_only 碎片 (mac:article:000000000000358) 判定为无研究正文的损坏/空壳
      记录，按 §3.2「已由人工指定损坏或剔除的报告」进入 DROP_NOISE 等价处置：
      在 v4 Matrix 投影层降为空行，不进模型轴、不进 loss、不进 backward；
   ③ train-eligible 由 1701 降为 1533（v4.1.x 口径，锚定 codex 时代 Topic 判断）；
      决策 6 TopicRegistry 重跑后按 v4.4.0 重基线为 1724 降为 1589（剔除名单不变，
      其中 33 篇在投影出生快照口径下已非 train-eligible——30 篇 `DROP_NOISE`、
      3 篇 `UNKNOWN`，含 358 号碎片文档其出生快照即 `DROP_NOISE`——降行对其为
      备案空操作）；处置清单以
      hash 自封工件 `approvals/TEXT_INTEGRITY_DISPOSITION_v4.1.1.json` 为唯一事实源
      （v4.0.0 因决策 7 控制面切换 re-freeze，仅 supplement_semantics 措辞
      terra→qodercli；v4.1.1 因决策 6 重跑重基线计数，supplement/demote 清单与
      v4.1.0 逐篇一致），经 config 绑定消费（见 §4.5）；
   ④ supplement 662 人工覆盖（2026-08-07 研究员决策）：qodercli 重清洗将
      mac:article:000000000000662《A股风格指数构建框架》整篇判为 `reject`
      （有正文、无八段摘要）。研究员复核正文后裁定：「摘要可为空，正文必须有，
      因此该报告可以进入后续流程，请给该报告生成八段摘要」——人工覆盖其
      quality_status 为可用（usable），不重跑清洗判断，复用既有 annotation 的
      kept spans 仅补跑一次八段摘要（FeaturePack）生成；覆盖与补跑全程记入
      staging `recovery_audit_json`。覆盖后口径不变：supplement 9 篇名单不变，
      「body/summary 必须非空」硬门不变；
   ⑤ 处置外空壳并入剔除（2026-08-07 研究员决策「并入剔除名单（推荐）」）：
      决策 6 TopicRegistry 重跑后，② 处置清单之外另有 58 篇空壳文档
      （正文 src_chars≤20、控制面判 insufficient）在新 Topic 判断下进入
      train-eligible——57 篇 unseen_2022（2022-10-23～2022-12-21）+
      mac:article:000000000000655（2016-10-13 train_update）——与 ② 空壳
      同类，并入剔除名单：demote 168→226、train-eligible 1589→1531；
      supplement 9 篇与 ③ 备案 33 篇口径不变；处置清单重基线为
      `approvals/TEXT_INTEGRITY_DISPOSITION_v4.1.2.json`（supplement 与
      v4.1.1 逐字节一致，demote 追加 58 条），经 config 绑定消费（见 §4.5）；
   ⑥ 标题党残篇并入剔除（2026-08-07 研究员决策「并入剔除名单（推荐）」）：
      v4.1.2 投影复核发现 mac:article:000000000011174（2021-03-24 CN_MACRO
      《国常会：提升制造业研发投资税费扣除比例，两项直达货币政策工具延续到年底》）
      正文仅为标题回声（src_chars=35）、控制面判 insufficient、无八段摘要——
      与 ②⑤ 空壳同类，并入剔除名单：demote 226→227、train-eligible
      1531→1530；supplement 9 篇与 ③ 备案 33 篇口径不变；处置清单重基线为
      `approvals/TEXT_INTEGRITY_DISPOSITION_v4.1.3.json`（supplement 与
      v4.1.2 逐字节一致，demote 追加 1 条）；投影发布门同步由「清单外空正文
      eligible 文档 fail closed」扩展为「清单外空正文或空八段 eligible 文档
      fail closed」，使该类残篇在投影层即被拒，不再留待 tensor 编译发现；
   ⑦ UNKNOWN 目录内容指纹漂移处置（2026-08-07 研究员决策「恢复冻结口径
      （推荐）」）：CP4 真实演练被 UNKNOWN 目录内容指纹门 fail closed 拦下
      ——冻结目录 35 行中 7 篇文档的 content_hash 与当前 v1 matrix 重算值
      不一致。逐字节复核确认两类根因：(i) 6 篇（43/382/435/622/632/707）
      为纯序列化漂移——2026-08-06 staging 重定稿（§4.5② 迁移 finalize）
      使 316 篇文档 clean_body 末尾多一个换行符，当时未同步重建四个 v1
      matrix；TopicRegistry 冻结（2026-08-07 01:01）冻结的仍是旧矩阵形态
      （正文无尾换行）；08-07 为 ④ 662 覆盖重建 staging documents 与矩阵
      时尾换行进入矩阵。带八段摘要文档的 digest 不含正文，与冻结文本逐字节
      一致；无摘要文档仅差尾换行——语义零变化，embedding 与主题归属基础
      不变（同一尾换行问题共影响 916 篇冻结指纹中的 316 篇，其中 310 篇
      不在 UNKNOWN 目录内）；(ii) 662 系 ④ 人工覆盖（补跑八段摘要，
      summary 由空转非空）发生在 Topic 冻结之后，属合法内容变更，指纹本应
      更新。处置冻结为两条：
      a. v1 四通道 matrix 投影层对单元格文本统一执行尾部空白去除（rstrip）
         规范化，恢复冻结时刻序列化口径；v1 四通道与 v4 三通道 matrix 重建、
         投影重发后，316 篇漂移文档（含目录内 6 篇）指纹全部回对齐冻结工件，
         TopicRegistry / embedding / heldout 冻结工件保持有效，无需重新嵌入；
      b. 662 单独以 hash-bound 修订工件
         `approvals/UNKNOWN_CATALOG_CONTENT_HASH_AMENDMENT_v4.1.0.json`
         追认（目录指纹→修订指纹，basis 锚定 ④ 研究员裁定原文与 Topic
         冻结身份），经 config
         `data.matrix_contract.unknown_catalog_content_hash_amendment`
         （path + sha256）绑定；UNKNOWN 目录指纹门仅在修订工件覆盖该
         (document_id, 目录指纹) 且重算值等于修订指纹时放行，其余情形仍
         fail closed（见 §4.4、§4.5④）；
   ⑧ Workflow Topic 闭合前移与会话内反馈修复（2026-08-07 研究员决策「修复
      持久化缺陷 + 反馈修复循环（推荐）」）：CP4 真实演练 Student Workflow
      barrier 未闭合——8 个 Workflow session 中 falsifiability 与
      regime_dynamics 两个节点输出 items 只覆盖 4 个 Topic（漏
      FUNDING_LIQUIDITY 一篇有证据 Topic 与 EXECUTION_MICROSTRUCTURE /
      EQUITY_SECTOR_COMPANY / FUND_STYLE 三个零证据 Topic），harness 按 §8.2
      「必须逐 Topic 输出」合同 fail closed，6 个合规 session 已持久化，
      Beta/Alpha 未启动。复核发现实现缺陷：Topic 闭合校验位于成功 ledger
      持久化之后，不合规 payload 被当作成功 activation 落盘，直接 resume
      会确定性回放同一不合规响应——与 §9.1「成功 session 保留、resume 只
      重试失败 identity」原意相悖。处置冻结为三条：
      a. Topic 闭合校验前移至成功 ledger 持久化判定之内：forward 各层节点
         （Workflow/Beta/Alpha）的响应只有先通过逐 Topic 覆盖闭合（§8.2，
         含零证据 Topic 的「无证据」项），才允许作为成功 activation 持久化；
         不合规 payload 永不进入成功 ledger；
      b. 闭合失败在同一会话内修复：harness 以新增 `contract_repair` 反馈字段
         （列明缺失/多余 topic_code）发起同一逻辑 session 的下一轮请求，每轮
         请求与结果均进 ledger；闭合修复轮次上限取已冻结
         `models.node_runtime.max_attempts=3`（含首轮），耗尽仍不合规则该
         session fail closed、barrier 不闭合；任何修复轮不得放松覆盖闭合、
         Topic 轴序或证据合同（与 §4.1 CP1「失败-反馈-ledger」模式同构）；
      c. 本次已误持久化的 2 个不合规 ledger（falsifiability、regime_dynamics）
         作废并移入 `real_canary/quarantine/` 隔离区留存审计，不计入成功
         activation；6 个合规 ledger 保留并可被确定性回放；
   ⑨ Evaluator 防泄漏门禁收窄至目标原文 + evaluator 三路径闭合接入
      （2026-08-07 研究员决策「收窄门禁到原文（推荐）」）：CP4 真实演练续跑
      走过 Workflow（8/8 闭合，其中 2 个 session 经 ⑧ 修复循环救回）→ Beta →
      Alpha → Target pass，在 loss 的 Alpha evaluator barrier fail closed——
      alpha_judge_04/CN_MACRO 与 alpha_judge_01/FUNDING_LIQUIDITY 两个
      evaluator payload 的 gap 文本逐字包含目标文档 `ann_date`（后者还含
      `document_id`），触发「RichLossAtom 复制目标原文/身份」门禁。逐案复核
      确认：evaluator 是在指出学生漏引了哪篇窗口内授权文档（该文档本就在
      学生 eligible 集合内、学生经 TensorTool 可访问而未引用），引用的是
      文档身份元数据而非原文内容，body/summary 原文复制并未发生；这类
      「漏引哪篇」定位正是 atom 应承载的训练信号。处置冻结为三条：
      a. 防泄漏门禁收窄：`RichLossAtom` 防复制校验的 forbidden 集合只含目标
         文档 `body`/`summary` 原文逐字片段；`document_id`/`ann_date` 等身份
         元数据移出禁止清单——窗口内目标文档对学生本就 PIT 可见，atom 引用
         其身份作为定位锚点不构成目标泄漏（§11.1「具体日期」条款相应修订，
         改为不禁止窗口内授权文档的身份引用）；
      b. evaluator 三路径（alpha judge / reaction / correlation）接入 ⑧ 的
         闭合修复机制：payload 校验（distance 取值、授权 evidence 子集、
         gap/delta 非空、收窄后的原文防复制）前移至成功 ledger 持久化判定
         之内，不合规 payload 永不进成功 ledger；同一会话内按
         `contract_repair` 反馈修复，轮次上限同一
         `models.node_runtime.max_attempts=3`（含首轮），耗尽 fail closed；
      c. 本次 2 个触发门禁的 evaluator payload 在新口径下合规（仅含身份
         元数据），其 ledger 保留有效、可确定性回放，不移交隔离区；
6. qodercli 双 pin 升级：models.topic_aggregation 与 models.node_runtime 的
   expected_cli_version 由 1.1.9 升为 1.1.15；接受由此产生的 Topic scope 血缘
   断裂，TopicRegistry 在新 identity 下用 qodercli 1.1.15 / DeepSeek-V4-Flash
   重跑，不做 lineage-rebind 豁免；
7. 全链路 agent 节点统一 qodercli / DeepSeek-V4-Flash（2026-08-06 研究员指令
   「所有 agent 节点均替换成 qodercli DeepSeek-V4-Flash」）：v1 语料控制面
   data.semantic_cleaning_and_labeling 与 models.control 四角色
   （data_cleaner_labeler / target_extractor / optimizer / semantic_judge）的
   executor 由 codex 切换为 qodercli，模型由 gpt-5.6-terra / gpt-5.6-sol 切换为
   DeepSeek-V4-Flash，reasoning_effort 置 none；控制面输出合同由 Codex 原生
   JSON Schema 解码改为 qodercli JSON envelope + Schema 内嵌提示 + 事后
   jsonschema/确定性校验器双重 fail-closed 校验，重试预算不变；2585 篇既有
   staging 记录按 §4.5② 确定性迁移继承（不重放 LLM），仅 9 篇 supplement 用
   qodercli 全新清洗；v1 workspace/decoder expected_cli_version 1.1.9→1.1.15，
   models.control.runtime 新增 expected_cli_version=1.1.15 pin；v1 config schema
   agent_context_network.v1.6.1→v1.7.0（spec_version 1.6.1→1.7.0），
   corpus_semantics_version 保持 1.2.1（抽取式清洗合同不变，模型身份已由
   corpus_config_hash 的 models.control 路径承载）。
```

由于源 body matrix 内容与双 pin 同时变化，此前 `V4_FIXTURE_PASSED` 所绑定的
config identity 已失效；TopicRegistry 重聚合、三个 v4 Matrix 重建、CP3 fixture 与
runtime canary 必须在新 identity 下全部重跑，之后才回到 CP4 真实 canary 与 CP5
人工正式训练批准。决策 7 的 v1 控制面切换使 `corpus_config_hash` 再次变化：
staging 必须在新 corpus identity 下按 §4.5② 从既有完成 staging 再执行一次确定性
迁移（2585 篇继承 + 9 篇 supplement 源修订豁免），9 篇由 qodercli 全新清洗后
finalize，四个 v1 matrix 随后重建。

## 1. 研究目标、哲学映射与边界

### 1.1 目标

目标是让 AQH Agent 在脱离研究员逐步指引后仍能：

1. 学习历史资料中的证据视野、市场状态、因果链和核心矛盾；
2. 把未见任务与通用研究框架结合，生成可直接交付研究员的金融报告；
3. 通过多轮非权重训练，把错误转为通用方法，而不是记住历史答案；
4. 通过并行多视角展开研究岔路，并用稳定损失老师做信用分配；
5. 用上一年度 accepted checkpoint 热启动下一年度训练，在封版 checkpoint 上评价
   未见年份泛化。

### 1.2 神经网络到 Agent Workflow 的映射

| 深度学习概念 | v4 映射 |
|---|---|
| 输入张量 | PIT 文档 Tensor Handle `X[2,I,T]` |
| 神经元 | 一次 LLM Agent activation |
| 权重 | 16 份完整 Skill Bundle |
| 非线性激活 | LLM 在冻结 Role Contract 下的研究行为 |
| 隐层表示 | `H_W[T,8]` |
| Beta 头 | 四个核心矛盾解释 `H_B[T,4]` |
| Alpha 头 | 四组命题研究报告 `H_A[T,4]` |
| 标签 | 未来一个月目标报告 `Y[2,1,T]` |
| 损失函数 | 六个冻结 evaluator + deterministic aggregation |
| 梯度 | 可路由、可审计的 RichLossAtom |
| `zero_grad` | 清空本窗瞬态 Atom/Patch/工具态 |
| `backward` | 16 个 optimizer 独立生成 SkillBundlePatch |
| `step` | 16/16 Bundle Gate 后原子提交 |
| checkpoint | 16 Bundle + TopicRegistry + config + optimizer/run 状态 |

反应函数的业务含义是：研究能力 `β` 从跨 Topic 历史资料中抽象出核心矛盾，研究结论
`α` 围绕该矛盾生成可验证报告；损失函数作为老师指出覆盖、逻辑、矛盾、残差和冗余。

### 1.3 Harness 与 Skill Bundle 的边界

Harness 冻结：

- topology、barrier、并发；
- 信息可见性、PIT、target isolation；
- 工具注册、sandbox、审计、schema、retry；
- TensorTool、AtomRouter、checkpoint 和原子提交协议。

Skill Bundle 可训练：

- `SKILL.md` 的 Method Block；
- `references/` 中可泛化的方法论；
- `scripts/` 中确定性研究辅助程序；
- `templates/` 中输出组织模板。

Harness 的工具安装、权限图、拓扑搜索和自我进化属于后续强化学习课题。本阶段只研究
在固定 Harness 内，workflow 如何通过 Skill Bundle 学会观察、理解和解释市场。

### 1.4 不确定性、seed 与可复现性

LLM 不是固定 activation；相同 seed、Prompt 和输入也不保证逐 token 相同。v4 不虚构
数值神经网络式的完全复现，而冻结四层可复现性：

1. **协议复现**：模型、effort、Prompt、schema、工具、输入 hash 和调用 ledger 完整；
2. **Checkpoint 复现**：16 份 Bundle、config、TopicRegistry 与 optimizer hash 相同；
3. **计算复现**：matrix join、mask、数值聚合、路由和门控可确定性重算；
4. **分布复现**：在冻结 canary 上重复 activation，记录 loss、schema 成功率和观点稳定度。

初始 Prompt 由统一生成器创建：

```text
node_seed = SHA256(global_seed || node_id || bundle_schema_version)
canonical_role_contract
+ node_operator_contract
+ seed选择的等价方法顺序/措辞
→ semantic-independence gate
→ frozen initial bundle
```

seed 通过稳定 PRNG 选择等价模板、检查顺序和 tie-break，使初始 Prompt 可重建；不把一个
随机数字当作神经网络权重，也不宣称它固定模型输出。四个 Alpha 的初始化禁止因 seed
产生文风差异：除 node id 和 Beta binding 外其 Bundle 内容保持一致。

Workflow 与 Beta 的低相关初始化使用无参数搜索的自原型门：删除公共 Role Contract 后，
每个节点的 Method Core 必须与自己的冻结 operator prototype 最相似，且不得与其他节点
出现相同 semantic-core hash。失败时由 PromptInitializer 依据节点的正向职责和禁止替代
职责重新生成，不通过验证集调阈值。Alpha 刻意同构，不适用该门；其差异来自四个 Beta。

### 1.5 明确不做

- 不训练或微调底模权重；
- 不在 v4 首基线加入 memory 半衰、晋级池和实时 memory；
- 不把图片、OCR 或图表像素作为学习输入；
- 不把新闻做成 Topic matrix；新闻只通过无状态 PIT MCP 被动检索；
- 不让 LLM 直接进行数值聚合、hash、矩阵构建或 checkpoint 判断；
- 不在当前课题做 Harness 强化学习；
- 不为得到更好 loss 搜索 Topic 数、loss 权重、节点数或无业务含义的超参组合。

## 2. v3.1 归档与 v4 资产迁移

v3.1 活跃 SPEC 已逐字归档为 `SPEC_v3.1.0.md`，归档时 SHA256 为：

```text
b6e067cb1cd37584ef3477f51c9063590eb6a320e6cff5cff509cbb547e8410a
```

v4 与 v3.1 的拓扑、Topic 轴、输入语义、目标语义、loss 和 optimizer 均不兼容，因此：

| 资产 | v4 处理 |
|---|---|
| v3.1 run/resume/window 游标 | 禁止加载为 v4 进度 |
| v3.1 13-node Prompt checkpoint | 禁止直接加载为 16-node checkpoint |
| v3.1 Forward/Backward/RuleFusion 输出 | 只读回归案例，不冒充 v4 结果 |
| 原始文档与清洗正文 | hash/时点/语义等价后复用 |
| title/body/summary 的已封版单文档内容 | 逐文档等价后复用，不复用旧 Topic 列投影 |
| 八段 FeaturePack | schema 与 prompt 语义完整时 canonicalize 后复用；缺段则重抽取 |
| embedding | 模型、预处理、内容 hash 和归一化完全一致后复用 |
| v3 方法规则 | 进入 LegacyMethodCandidatePool；映射到新节点并过防记忆/低相关门，不能直接写入 |
| v3 canary/失败 ledger | 作为 v4 fixture 与回归样例 |

这实现“不从头跑、不抛弃已有结果”，但不把不兼容产物伪装成可热启动权重。首个 v4
checkpoint 从新 16-node Bundle 加经门控的 legacy 方法候选初始化；从下一年度开始，只有
Topic 轴、Bundle schema 和 Harness identity 均兼容时才加载上一年 accepted checkpoint。

## 3. Topic Aggregation Layer

Topic 聚合属于数据标注与特征工程，不是第 17 个可训练 Forward 节点。

它的职责是：

1. 固定使用 CP0 批准的八个 Topic 轴；
2. 对每个年度 PIT 累计快照内的全部 train-eligible 文档重新执行价值门、聚合与分类，而不是
   只处理当年新增文档或旧 `UNKNOWN`；
3. 删除全部周度工作报告、平台流水账、公共原文搬运和纯系统需求；
4. 冻结 TopicRegistry、document map 与 Topic 轴顺序；
5. 未来报告只分配已有 Topic；无法稳定分类的进入 `UNKNOWN`，不动态改变模型维度；
6. 为 `UNKNOWN` 建立独立、PIT 安全、Workflow-only 的只读目录，不把它变成第九个 Topic。

### 3.1 冻结八 Topic 本体

| 轴序 | 状态 | topic_code | Topic | 主要内容和样例 |
|---:|---|---|---|---|
| 1 | 冻结 | `CN_EQ_STRATEGY` | A股市场策略与行情点评 | A股趋势、市场状态、周/月策略、异动点评 |
| 2 | 冻结 | `CN_MACRO` | 中国宏观数据与事件研究 | 国内增长、通胀、政策、经济数据和事件 |
| 3 | 冻结 | `GLOBAL_MACRO` | 海外宏观数据与事件研究 | 海外经济、央行政策、国际数据和事件 |
| 4 | 冻结 | `CN_RATES` | 国内固收与利率策略 | 国债期货、利率框架、债券组合、利率周报 |
| 5 | 冻结 | `FUNDING_LIQUIDITY` | 资金面、回购与融资研究 | 资金面、融资天花板、质押券、回购、流动性预警 |
| 6 | 冻结 | `EXECUTION_MICROSTRUCTURE` | 交易执行与市场微观结构 | 成交基准、成本、活跃度、限价、X-Bond、成交量预测 |
| 7 | 冻结 | `EQUITY_SECTOR_COMPANY` | 权益行业与个股研究 | 行业框架、公司调研、财报、新股、个股建议 |
| 8 | 冻结 | `FUND_STYLE` | 基金研究与资产风格 | 基金池、标签、风格识别、主题基金、基金评价 |

以上 `topic_code` 由 CP0 批准，并通过 Registry version 管理；同一 Registry version 内
不得改名或换轴。非模型状态只有：

- `UNKNOWN`：有研究内容，但年度聚类不足 3 篇、无法稳定映射或证据不足；
- `DROP_NOISE`：确定不进入任何学习或只读研究语料。

### 3.2 噪音规则

直接进入 `DROP_NOISE`：

- **所有周度工作报告**，不区分作者、部门、标题变体或是否含少量市场文字；
- 纯任务进度、部门协作、系统上线记录；
- 不含市场机制、数据或研究结论的纯交易流程需求；
- 公共网站转载、政府报告原文和新闻搬运；
- 测试文档、平台更新日志；
- 正文不足以形成研究逻辑的短指令；
- 已由人工指定损坏或剔除的报告（当前生效清单：
  `approvals/TEXT_INTEGRITY_DISPOSITION_v4.0.0.json` 的 demote=168，见 §4.5）。

不得仅按标题删除。X-Bond、限价指令、交易成本等内容若含市场机制和量化证据，应归入
`EXECUTION_MICROSTRUCTURE`。

### 3.3 四阶段聚合算法

#### A. 研究价值门

输入为 `title + body + eight_section_summary`，输出：

```text
RESEARCH_ELIGIBLE | UNKNOWN | DROP_NOISE
```

判定需覆盖研究问题、市场机制/约束、数据证据、结论/决策含义和是否仅为工作流水。
LLM 输出理由与证据 span；确定性 validator 检查 schema、引用和状态一致性。

#### B. 年度 PIT 聚合

聚合按 `ann_date.year` 从早到晚运行。先定义本年增量与累计可见集合：

```text
N_y = {
  document |
  year_start(y) <= ann_date < min(year_end_exclusive(y), fit_cutoff)
}

S_y = Union(N_k for k <= y)
      filtered by ann_date < min(year_end_exclusive(y), fit_cutoff)

R_y = QoderCluster(S_y, frozen_topic_axis)
```

因此若 2017 快照有 10 篇、2018 新增 15 篇，`R_2018` 必须对累计 25 篇完整重聚类，
不得只对新增 15 篇独立聚类后拼接。2021 快照只允许读取 `ann_date < 2021-07-01`。
任何年度调用都只能读取 `S_y`、`R_{y-1}` 及其之前的审计状态，不得读取后续年度文档、
目标数量或未来聚类结果。`R_{y-1}` 只提供父状态和漂移审计，不冻结历史文档标签；
`R_y` 可以基于扩展后的累计语料重新分配旧文档，但不得回写或覆盖已封存的 `R_{y-1}`。

主聚合器固定为：

```yaml
executor: qodercli
model: DeepSeek-V4-Flash
mode: annual_pit_topic_aggregation
```

累计快照报告过多时使用有审计账本的 map-reduce：先按 `ann_date, document_id` 稳定分批生成候选簇，
再由同一模型合并候选簇，最后由确定性 runner 重新计数和校验成员。Qoder 只基于冻结八类
定义做聚合、命名解释和映射，不搜索 K，也不能创建第九个模型 Topic。

为避免长快照在单次 reducer 中发生上下文拥塞与 `all-UNKNOWN` 语义坍缩，reduce 采用
冻结轴分层归并：当 map 批次数不超过 `2 × batch_worker_count` 时，允许一次全局 reconcile；
超过时，每 `batch_worker_count` 个稳定 map 批次组成一个 shard，由 Qoder 在 shard 内完成
逐文档一致性复核；随后同一模型只读取八轴 shard prototype、rationale 与计数，生成全局
Topic rationale，逐文档成员则由 deterministic runner 按同一 `topic_code` 做无损并集。
全局 prototype reducer 不重新生成 document_id，也不能把成员移入未出现的新轴。任一 shard
只要 map 中至少有一篇 `RESEARCH_ELIGIBLE`，却把全部成员无证据降为 `UNKNOWN`，即判定为
semantic collapse 并重试。所有旧单体 reducer 失败响应仍保留在 ledger 中，不进入 Registry。
`models.topic_aggregation.max_attempts=3` 是单个不可变 request-hash ledger segment 的 schema
修复次数，不是整个聚类任务的 hard cap。若一个 segment 耗尽但请求仍未得到合规响应，runner
必须保留该 segment，按 `__round_NNN` 创建同一 request 的后续修复 segment 并继续；已成功的
map/shard/global 调用仍按 request hash 复用。`harness.tools.hard_call_limit=null` 时修复 round 不设
固定总数，但每次失败、反馈和成本都必须进入 ledger，且任何 round 都不能放松覆盖闭合、单一
secondary、冻结轴或 semantic-collapse 门。

年度累计快照 `(snapshot_year, topic_code)` 聚类必须包含至少 3 篇不同报告。若某个冻结 Topic
在累计集合 `S_y` 中只有 1–2 篇候选，其 Topic 轴仍然保留但该快照为空，这 1–2 篇报告进入 `UNKNOWN`；
无法稳定映射、证据不足或聚合残余同样进入 `UNKNOWN`。该门槛固定为业务规则
`min_cluster_documents=3`，不作为超参搜索对象。

冻结 embedding 只做三个确定性审计：簇内凝聚度、簇间近邻污染和跨年度标签漂移。
embedding 结果可以触发人工/机器审计告警，但不能与 Qoder 平票，也不能越过 3 篇门槛
强制赋类。

#### C. 文档分类与年度簇映射

每篇文档输出：

```text
primary_topic_code
secondary_topic_code|null
confidence
classification_reason
evidence_spans
noise_status
qoder_cluster_id
qoder_route
embedding_audit
annual_cluster_size
```

Qoder 按冻结 Topic 定义对年度簇和成员分类；确定性 validator 检查证据 span、唯一成员、
年度边界、聚类计数和 topic code。低置信度、schema 无法修复、embedding 审计显示严重
污染且 Qoder 复核仍无法消歧时进入 `UNKNOWN`。训练 matrix 只使用通过年度 3 篇门槛的
`primary_topic_code`；secondary 仅供检索和审计，禁止复制到第二列后重复计权。

#### D. 冻结与年度增量

TopicRegistry 至少记录：

```text
registry_version
topic_axis_order
topic_definitions
fit_cutoff
source_matrix_hashes
aggregation_prompt_hash
qodercli_version
qoder_model_and_protocol
annual_slice_ledger_hash
min_cluster_documents
embedding_model_and_preprocess
classifier_model_and_schema
document_topic_map_hash
noise_policy_version
unknown_catalog_hash
```

Registry 同时保存每个累计快照的 `snapshot_year/snapshot_cutoff`、本年新增量、累计输入量、
累计输入文档 hash、Qoder prompt/request/response hash、候选簇、最终成员、聚类大小、
逐文档映射和 `R_{y-1}→R_y` 父子关系。同一 `document_id` 可以在不同快照拥有不同标签，
所以映射主键是 `(snapshot_year, document_id)`，不得把多快照压扁成一个无时点 map。
历史测试和未来推理只能
逐篇分配已有 Topic；不能用 2021 下半年或 2022 报告反向命名训练期 Topic，也不能等待
整年结束后改写当年推理标签。只有下一年度滚动训练开始前，才能使用此前已经可见的完整
年度生成新 Registry；Topic 数或轴顺序变化是结构变化，不可直接加载旧 checkpoint。

2026-08-05 生成的旧 config hash `140da914...a92f737` 使用了“各年度文档独立聚类”错误口径；
其 2016–2018 年度结果和 ledger 仅保留为失败审计，禁止进入 Registry、matrix、loss 或 backward。

## 4. `.data` 数据事实源与三个同构 Matrix

### 4.1 `.data` 硬入口

所有金融结构化数据查询遵循：

```text
.data matrix metadata / StateIndex
→ MatrixAdapter 查询
→ 缺失时检查 .data raw FIELD_INDEX/注册信息
→ 经 auto-data + BaseMatrix 补建
```

`.data` 某级没有 README 时：

1. 记录 `metadata_gap`；
2. 读取最近可用的 matrix `.md`、FIELD_INDEX、StateIndex contract 或上游代码事实源；
3. 继续以 `.data` 为唯一金融结构化数据入口；
4. 不得因缺 README 改用项目外文件、临时 CSV、手写 parquet 或 LLM 记忆。

现有 v1 matrix 元数据已确认：结构同构、覆盖 2016-06-26 至 2022-12-31，但 secondary
Topic 会重复投影。v4 不原地覆盖，以独立名称重建：

| channel | v4 matrix |
|---|---|
| title | `mac_cn_doc_researchv4_pit_title` |
| body | `mac_cn_doc_researchv4_pit_body` |
| summary | `mac_cn_doc_researchv4_pit_summary` |

三个 matrix 必须通过 `matrix/mac/` 下同一个 BaseMatrix 类与
`python -m quant_core.matrix build` 构建；禁止直接 `df.to_parquet`。

### 4.2 同构单元格合同

三个 matrix 完全同形：

```text
index   = (ann_date, biz_date, document_id)
columns = frozen topic_code axis
cell    = one report, one channel text
```

硬约束：

- `ann_date = biz_date = root report publish time`；
- 同一 `document_id` 在三个 matrix 的 index 和 primary Topic 列完全一致；
- 每行最多一个 Topic 列非空；
- 单元格对应一篇 report/article 统一 word 文档，不聚合多篇；
- 不做未来填充、跨文档拼接或 secondary Topic 复制；
- `UNKNOWN`、`DROP_NOISE` 不进入八个训练列；
- 所有消费先读同名 `.md`，再走 `MatrixAdapter(..., keep_ann=True)`；
- matrix hash、class hash、TopicRegistry hash 和 source document map hash 进入 checkpoint。

跨快照标签投影已由研究员于 2026-08-06 冻结为 `projection_policy: birth_snapshot_primary`：
静态三 matrix 采用每篇文档**出生快照**（其 `ann_date` 所属首个累计快照）的 primary
Topic 投影，保持 `ann=biz=publish`，早期报告不带入后续快照的未来 taxonomy；跨快照
重分类（20 篇）只保留在 Registry 审计账本中，不回写 matrix。备选口径
`final_2021_primary` 与 `versioned_label_event` 已否决，不得混用。该口径写入 config
`data.matrix_contract.projection_policy` 并列入 immutable_paths 同级冻结面；构建流程
以发布制 staging pointer（`published_matrix_projection.json`，含 config_hash 与
projection_hash 链）为唯一投影事实源，pointer 缺失或 hash 不匹配时 BaseMatrix
fail closed。

v4 不消费旧 reference matrix。参考数据已经结构化在完整八段 summary 的第三段；新闻和
以后新增市场集以无状态工具接入，不扩张文档 Tensor 的 Topic 轴。

### 4.3 标题融合

title 只参加确定性 Join，不构成第三输入 channel。正文 channel 固定为：

```text
[topic]*[title_or_empty]*[YYYY-MM-DD]

正文
```

缺标题时：

```text
[topic]**[YYYY-MM-DD]

正文
```

日期取 `ann_date`；topic 使用 Registry 的展示名。Join 失败、重复标题或三 matrix index
不一致均 fail closed。

### 4.4 UNKNOWN 只读旁路

`UNKNOWN` 不物化为第九个 Topic 列，也不进入 `X/Y/M_X/M_Y`。Harness 依据冻结
`document_topic_map`，从同一批已注册 `.data` 文档 matrix 中按 `document_id` 构建
`UnknownCorpusHandle`；禁止回读 raw、项目外文件或 LLM 会话记忆。

该 Handle 只保存可寻址目录和内容 hash，不复制训练 Tensor。每条记录至少包含
`document_id/ann_date/biz_date/title/body/summary/unknown_reason/content_hash/registry_version`。
它必须遵守当前 window 的 `ann_date < target_start`，并为每次读取写 coverage ledger。
`DROP_NOISE` 不进入该 Handle，也不向任何节点开放。

UNKNOWN 目录内容指纹门（按当前 v1 matrix 重算 `{title, body, summary}` 的
canonical hash 与目录 `content_hash` 逐行比对）只接受两种通过：与目录值一致，
或命中 config 绑定的 hash-bound 修订工件
`approvals/UNKNOWN_CATALOG_CONTENT_HASH_AMENDMENT_v4.1.0.json`（§0 决策 5⑦b；
当前仅含 mac:article:000000000000662 一篇，basis 为决策 5④ 人工覆盖）。
修订工件的 path + sha256 由 config
`data.matrix_contract.unknown_catalog_content_hash_amendment` 绑定；工件 hash
漂移、修订对象不在目录内、目录指纹与工件登记不符、重算值不等于修订指纹，
一律 fail closed。

### 4.5 文本完整性处置合同（补 9 + 剔 168）

2026-08-06 研究员确认（意见 6 中继收尾）：

> 这个问题在早前的多个对话中有过部分解决，但是最终没有收尾，你需要找一下中间遗留
> 工作中继完成：2017 部分缺失报告使用可视化转录的结果补齐；2022 的调研纪要等丢弃；
> 其他部分基于 root 查询出来的碎片化低信息密度的报告也丢弃。

由此推翻 `TEXT_INTEGRITY_AUDIT_v4.0.0.md` 原结论「没有可补的 matrix 缺口」，冻结
以下三层修订：

**① 源事件表修订（word matrix v1 → v1.1）**：`mac_cn_doc_research_word_pit_text`
升级 v1.1，仅对 9 篇 supplement 文档按 allowlist 装载
`exploration_v0_58_0/corpus_enrichments/` 的视觉转录 enrichment
（schema `mac_article_body_html_enrichment.v1`，`body_html_sha256` hash 绑定，
`review_status=page_by_page_reviewed`）；其余全部行必须与 v1 逐字节等价。
allowlist 之外的 enrichment 文件（另外 13 篇非 supplement 文档）不装载。

**② staging 修订（corpus_semantics 1.2.0 → 1.2.1，控制面 qodercli）**：冻结
staging 迁移仅对 9 篇 supplement 重新执行抽取式清洗与八段 FeaturePack；其余文档
source_record_hash 不变、结果原样迁移；迁移工件必须记录 9 篇的源修订豁免。
清洗控制面按 §0 决策 7 统一为 `qodercli / DeepSeek-V4-Flash / effort=none`
（原 `codex / gpt-5.6-terra / xhigh` 协议随控制面切换退役）：输出合同由 Codex
原生 JSON Schema 解码改为 qodercli JSON envelope + 输出 Schema 内嵌系统提示 +
事后 jsonschema 校验，下游 `validate_document_annotation` /
`TerraTargetExtractor.validate` 确定性校验器保持不变、fail closed。控制面切换
使 `corpus_config_hash` 变化，2585 篇既有完成记录经确定性迁移继承（旧 LLM 审计
原样保留，`llm_reinvoked=false`），不伪装为新的模型调用。四个 v1 matrix 重建后，
除 9 篇 supplement 由空转非空外，其余单元格必须逐元素等价。

p2→p3 单变量迁移证明相应扩展：`runtime_control_base_hash` 在移除
provider_circuit 块之外，还必须把
`runtime.provider_circuit_breaker.migration.approved_non_circuit_deltas`
显式声明的唯一已批准修订（`project.corpus_semantics_version`
target=`1.2.1` → source=`1.2.0`）回代后才与 p2 `source_config_hash` 比较；
未声明的任何差异或 target 值不符仍 fail closed。p2 正式向量挂载的
dataset_hash / result_hash / 字节级校验门全部不变——本次 9 篇正文修订会使
dataset_hash 漂移，p2 向量按既有合同自然不再被挂载，不新增豁免。

**③ v4 投影处置（demote=227）**：处置清单唯一事实源为
`approvals/TEXT_INTEGRITY_DISPOSITION_v4.1.3.json`（hash 自封；v4.0.0 因
§0 决策 7 re-freeze，仅 supplement_semantics 措辞变更；v4.1.1 因 §0 决策 6
TopicRegistry 重跑重基线计数，supplement/demote 清单与 v4.1.0 逐篇一致；
v4.1.2 因 §0 决策 5⑤ 处置外 58 篇空壳并入，demote 168→226，supplement 与
v4.1.1 逐字节一致；v4.1.3 因 §0 决策 5⑥ 标题党残篇 111174 并入，demote
226→227，supplement 与 v4.1.2 逐字节一致），经 config
`data.matrix_contract.text_integrity_disposition`（path + sha256）绑定进入
config identity。v4 投影发布时 fail closed 校验：

- supplement 9 篇在 body/summary channel 必须非空，否则拒绝发布（662 经 §0 决策 5④
  人工覆盖 reject 为可用并补跑八段摘要后，与其余 8 篇同样满足本门）；
- demote 227 篇中当前 train-eligible 的 194 篇降为全空行（等价 `DROP_NOISE`：不进
  模型轴、不进 loss、不进 backward、不进 UNKNOWN Handle），Topic Registry 审计账本
  保留其历史分类记录；其余 33 篇在投影出生快照口径下已非 train-eligible（30 篇
  `DROP_NOISE`、3 篇 `UNKNOWN`，含 358 号碎片文档其出生快照即 `DROP_NOISE`），本就
  不进训练，降行为备案空操作，逐篇记入投影审计且篇数必须与 disposition
  `demote_already_ineligible_count` 闭合；
- train-eligible 由 1724 降为 1530；tensor 编译的「正文/八段缺失」三通道合同
  不放宽；
- disposition 工件 sha256 与 config pin 不匹配、清单文档缺失、备案篇数不闭合或
  出现清单外空正文或空八段 eligible 文档时，一律 fail closed。

**④ v1 matrix 投影文本规范化（2026-08-07，§0 决策 5⑦a）**：四个 v1 资料
matrix 的 staging 投影在单元格写入口径上统一执行尾部空白去除（rstrip）——
该口径即 TopicRegistry 冻结时刻（2026-08-07 01:01）的矩阵序列化形态；
2026-08-06 staging 重定稿引入的正文尾换行属序列化回归，经本规范化在投影层
吸收，staging 记录本身不改动、v1 正式轨消费的 records 身份不变。规范化后
重建的四个 v1 matrix 与三个 v4 matrix 使 916 篇冻结指纹文档中的 316 篇漂移
全部回对齐（662 经 §4.4 修订工件追认）；矩阵构建类
`matrix/derived/agent_market_research_training.py` 版本 v1.2.0→v1.2.1。

## 5. 完整金融报告八段压缩

summary cell 是完整、稳定序列化的 `ReportFeaturePack`，不是普通摘要。目标和生成报告
使用同一冻结 extractor/schema；旧 FeaturePack 只有通过字段完整性、span 引用和 schema
canonicalization 后才能复用。

八段固定为：

1. Primary Request and Intent；
2. Key Market Concepts and Regime；
3. Reference Data and Evidence；
4. Core Conflicts；
5. Causal Logic and Problem Solving；
6. Conclusions and Market Mapping；
7. Errors, Revisions, Invalidations and Pending Questions；
8. Current State, Provenance and Handoff。

### 5.1 规范提示词原文

```text
你是隔离运行的金融研究报告结构化压缩器。你的任务是把当前消息中的一篇金融研究报告，
压缩为详细、可追溯、可用于训练和评价的八段式 ReportFeaturePack。压缩结果必须足够
完整，使另一个 Agent 在看不到原文时仍能理解报告如何从证据走到结论；同时不得补写
原文没有的信息。

输入：
- document_id
- title
- publish_ts
- report_type
- authors_or_institution
- full_text
- source_span_map

通用要求：
1. 严格站在 publish_ts 时点，只使用当时原报告包含的信息，不用事后知识修正。
2. 事实、数字、方向判断、因果边、核心矛盾和结论必须引用合法 source_span_id。
3. 原文未写明时输出 null、unknown 或 unresolved，不得猜测。
4. 保留 surface_text，同时抽取 standardized_concept，以兼容同义表达。
5. 明确区分报告事实、作者判断和结构化归纳，不把归纳伪装成原文事实。
6. 保留反证、限定条件、失效机制、被否定路线和报告内部修正。
7. 不以整篇摘要代替结构化抽取；关键主张必须进入 claim_coverage_ledger。
8. 不输出自由展开的隐含思维过程，只输出结构化八段和简短 coverage_audit。

第一段 Primary Request and Intent / 研究请求与意图：
- report_objective：报告试图回答什么问题；
- decision_context：服务什么投资、市场判断或研究决策；
- scope：市场、资产、行业、公司和区域；
- as_of_boundary：可见信息边界；
- horizons：短、中、长期尺度；
- explicit_questions：原文明确问题；
- implicit_questions：只有证据充分时填写的隐含问题。

第二段 Key Market Concepts and Regime / 关键概念与市场状态：
- concepts：术语、变量、专题和标准化概念；
- market_regime：增长、通胀、流动性、风险偏好、政策、盈利等状态；
- regime_evidence_refs：支持状态判断的证据；
- historical_comparisons：原文使用的历史阶段或横向比较；
- assumptions：报告成立依赖的显式假设。

第三段 Reference Data and Evidence / 参考数据与证据：
- evidence_items：逐项包含 evidence_id, surface_text, standardized_concept,
  entity_scope, indicator, source, time_range, frequency, unit,
  value_or_direction, comparison_basis, evidence_role, source_span_ids, confidence；
- data_coverage_map：按宏观、流动性、政策、产业、盈利、估值、交易行为、海外、
  风险事件等视野标记 covered/not_covered/not_applicable；
- evidence_conflicts：来源、时间或口径冲突；
- missing_data：报告承认缺失且会影响结论的数据。

第四段 Core Conflicts / 核心矛盾：
- conflict_cards：逐项包含 conflict_id, force_a, force_b, binding_constraint,
  dominant_force, transmission_path, time_horizon, resolution, reversal_signals,
  evidence_refs, source_span_ids；
- primary_conflict_id：只能有一个当前最核心矛盾；无法判断时为 null；
- conflict_hierarchy：主矛盾与次级矛盾的依赖；
- unresolved_conflicts：未解决或自相矛盾部分。

第五段 Causal Logic and Problem Solving / 因果逻辑与问题求解：
- causal_nodes：原因、中介变量和结果；
- causal_edges：逐项包含 edge_id, source_node, relation, target_node, sign, lag,
  conditions, failure_conditions, evidence_refs, source_span_ids；
- complete_chains：从初始驱动到市场/资产结论的完整因果路径；
- alternatives_considered：被否定、弱化或未选择的解释；
- problem_solving_process：如何排除替代解释、处理证据冲突并形成判断；
- logic_gaps：缺边、跳步、循环论证或证据不足位置。

第六段 Conclusions and Market Mapping / 结论与市场映射：
- conclusions：逐项包含 conclusion_id, claim, horizon, confidence, evidence_refs,
  causal_chain_refs, conflict_refs, source_span_ids；
- asset_mapping：对市场、风格、行业、资产或因子的映射；
- direction_and_magnitude：只保留原文明示的方向与幅度；
- priority_order：结论优先级；
- actionability：可观察、可验证、可进一步因子化的结论；
- non_conclusions：原文明确不支持的结论。

第七段 Errors, Revisions, Invalidations and Pending Questions / 修正、失效与未决问题：
- corrections：内部对先前判断、数据或方法的修正；
- disputed_claims：存在反证、口径争议或证据冲突的主张；
- invalidation_conditions：使因果链、核心矛盾或结论失效的条件；
- reversal_signals：需要持续观察的反转指标；
- pending_questions：未解决但会改变判断的问题；
- all_material_claims：列出所有影响结论的主张 ID，并标记进入 evidence/conflict/
  causal/conclusion 的位置，不得只保留支持最终结论的主张。

第八段 Current State, Provenance and Handoff / 当前状态、溯源与交接：
- current_dominant_view：截至报告时点的主导判断；
- current_working_model：用最短文字表达“数据→因果→矛盾→结论”；
- provenance：document_id, title, publish_ts, report_type, authors_or_institution,
  extractor_version, prompt_version；
- source_span_index：本次引用过的全部 source_span_id；
- compression_coverage：covered_claim_count, total_material_claim_count,
  uncovered_claim_ids；
- uncertainty_register：无法确认、无法对齐或可能丢失的信息；
- next_step：由 pending_questions 或 reversal_signals 推导的下一项验证动作；没有则 null。

coverage_audit 只回答：是否覆盖核心章节、数值和方向是否有来源、是否保留未解决冲突、
是否区分事实/推断/结论、是否存在可能影响结论的未压缩信息。

输出必须严格符合 report_feature_pack.v4，只包含 coverage_audit 与以上八段，不增加第九段。
```

### 5.2 Extractor 隔离与完整性

- target 与 answer 使用同版 prompt/schema，但独立运行；
- Student Forward 不得调用 target extractor；
- 每个 source span 引用必须命中当前文档 span map；
- 缺任一核心段、悬空引用、document_id/publish_ts 不一致均无效；
- 长报告允许按依赖图分段抽取并确定性合并，但最终八段语义和 schema 不得缩水；
- 旧 schema canonicalization 只能重排/补默认空字段，不得用 LLM 改写旧内容；
- summary matrix 写入稳定 JSON 文本，同时保存 extractor/prompt/schema/content hash。

## 6. 两通道特征 Tensor 与目标 Tensor

### 6.1 Student 特征

对窗口 `w`：

\[
X_w\in Text^{2\times I_w\times T},\qquad T=8
\]

通道固定为：

1. 融合标题后的报告正文；
2. 完整八段 ReportFeaturePack。

原 v1/v2 atom 输入 channel 删除。`RichLossAtom` 只属于 backward 梯度消息。

对于 Topic `t`：

```text
history = [target_start - 6 calendar months, target_start)
filter  = ann_date < target_start
order   = ann_date DESC, document_id ASC
report_no = 1...N_t
I_w = max(N_1...N_T)
```

不足 `I_w` 的 Topic 使用空 cell，并生成：

\[
M_X\in\{0,1\}^{I_w\times T}
\]

正文与八段必须同时存在；缺八段先补标，不能退化为单通道。

### 6.2 目标集

\[
Y_w\in Text^{2\times1\times T}
\]

目标期为 `[target_start, target_start + 1 calendar month)`。每个 Topic：

- 无报告：`M_Y[t]=0`；
- 一篇：直接选中；
- 多篇：按 `ann_date DESC, document_id ASC` 取第一篇。

`M_Y` 只能进入 Loss/Backward。Student Forward 不得看到目标是否存在、数量、标题、
document_id 或 mask。所有 Topic 都无目标时，记录 `SKIPPED_NO_TARGET`，不更新 Bundle。

### 6.3 FeatureTensorHandle

数百万字符不能一次注入 Prompt。节点收到：

```text
FeatureTensorHandle
+ report catalog
+ addressable cells
+ cross-topic retrieval tools
+ window boundary
```

冻结工具接口：

- `list_reports(topic_code)`；
- `read_cell(topic_code, report_no, channel)`；
- `search_tensor(query, topic_codes, channels)`；
- `read_timeline(start, end, topic_codes)`；
- `read_document(document_id)`；
- `coverage_status()`。

Workflow-only 的 UNKNOWN 只读接口：

- `list_unknown_reports(start, end)`；
- `search_unknown(query, start, end)`；
- `read_unknown_document(document_id)`；
- `unknown_coverage_status()`。

每个返回值绑定 window、matrix、cell 和 content hash；任何越过 `target_start` 的读取失败。
所有 cell 可访问，但无需预注入；节点通过工具自主形成证据路径，并保存 coverage ledger。
UNKNOWN 接口只在 Student/Inference Workflow workspace 注册；Beta、Alpha、Target Pass、
Evaluator 和 Optimizer 均不可读取。

## 7. 工具开放合同

工具自由是研究能力的一部分，不应被机械次数上限削弱。

### 7.1 能力开放

- 每个 Student、Target、Evaluator 和 Optimizer activation 可自由选择、组合和反复调用
  其信息边界内当前 Harness 注册的全部研究工具；
- 一般研究工具不按角色设置白名单，不因达到固定命令数终止仍在获得新证据的节点；
  CP0 明确要求的 `UnknownCorpusHandle` 是唯一数据平面例外，只向 Student/Inference
  Workflow 开放只读访问；
- TensorTool、无状态新闻 MCP、Python/shell scratch、确定性统计与校验 runner 都可用；
- 节点可以自行编写当前 sandbox 内的临时脚本；
- `models.runtime.max_attempts` 只约束模型响应/schema 修复，不是工具调用上限。

### 7.2 信息与副作用封闭

工具自由不扩张信息权限：

- Student 只能读历史 `X` 和 `ann_date < target_start` 的外部信息；
- Student/Inference Workflow 可额外只读 PIT 安全的 `UNKNOWN`；其余层不可读取；
- Target Pass 只能读 `Y`，使用隔离只读 workspace；
- Evaluator 可读完成后的 Student/Target 产物与目标；
- Optimizer 只读 RichLossAtom，不读目标原文；
- raw、未注册项目路径、其他节点可写目录和未来数据由 sandbox 拒绝；
- 金融结构化数据工具只能查询 `.data`/MatrixAdapter 物化视图；
- 新闻 MCP 响应必须证明 `resolved_as_of < target_start` 才能消费；
- 写入只允许 scratch/audit，Optimizer 另可写自己候选 patch staging；
- 越界读取、目标泄漏、未授权写入或未记账副作用立即终止窗口。

### 7.3 预算与循环控制

```yaml
tools:
  access_policy: all_registered
  hard_call_limit: null
  advisory_threshold_start: 30
  advisory_expansion: geometric
  continue_while_progress: true
```

30 次只是第一条 telemetry 提醒。超过后阈值按 `30→60→120→240→...` 自动扩展，
不需要人工批准，也不构成失败。runner 记录新证据 hash、已覆盖 cell、生成 artifact 和
查询范围变化。只在以下情况停止：

1. PIT/target 泄漏或未授权副作用；
2. 不可恢复的 schema/安全合同错误；
3. provider activation deadline；
4. 完全相同的工具输入与输出 hash 形成无进展循环。

工具调用总量只进入 ledger 和成本统计，不进入 loss，也不作为模型优劣的直接评价。

## 8. 16 个 Skill Bundle

### 8.1 目录合同

每个节点：

```text
node/
├── SKILL.md
├── references/
├── scripts/
└── templates/
```

| 部分 | 参数语义 | Backward 允许修改 |
|---|---|---|
| `SKILL.md` | Role + Prompt + 方法步骤 | 只改 Method Block |
| `references/` | 长期通用方法论 | 添加/合并通用经验与失败模式 |
| `scripts/` | 确定性工具 | 添加/修改检索、整理、校验、计算脚本 |
| `templates/` | 输出结构 | 调整观点卡、矛盾卡和报告模板 |

`SKILL.md` 分为冻结 Role Contract 与可训练 Method Block。节点编号、输入输出 shape、
核心人格、PIT、安全、目标隔离和 schema 均不可训练。

### 8.2 Workflow 八节点

\[
W_i(X)\rightarrow Text^{T\times1},\qquad
H_W=[W_1,\ldots,W_8]\in Text^{T\times8}
\]

| # | node_id | 人格 | 冻结核心问题 |
|---:|---|---|---|
| 1 | `evidential_coverage` | 证据覆盖度 | 是否覆盖时间、主体、变量和不同来源？ |
| 2 | `causal_integrity` | 因果链完整性 | 驱动到结果是否完整，是否混淆相关与因果？ |
| 3 | `core_conflict` | 核心矛盾 | 主导张力、利益冲突或绑定约束是什么？ |
| 4 | `regime_dynamics` | 状态演化与切换 | 当前状态如何延续、失稳或切换？ |
| 5 | `falsifiability` | 可证伪性 | 什么事实会推翻或修正判断？ |
| 6 | `cross_asset_transmission` | 跨资产传导 | 冲击如何在股票、债券、商品、汇率间传播？ |
| 7 | `historical_analogue_analysis` | 历史相似状态 | 哪些历史状态相似，差异为何影响可迁移性？ |
| 8 | `epistemic_narrative_synthesis` | 认识论与叙事 | 如何分离事实、推断、未知并形成克制叙事？ |

每个节点可横向访问全部八个 Topic，但必须逐 Topic 输出。W7 还必须输出候选历史状态、
相似变量、关键差异、可迁移部分和类比失效条件。W8 还必须输出已知事实、证据推断、
未知信息、置信度与叙事组织方式。

Workflow 输出的每项 material claim 必须标记
`evidence_provenance = MODEL_TOPIC | UNKNOWN_AUX | MIXED`，并列出对应 evidence hash。
`UNKNOWN_AUX` 只允许提供探索线索和跨专题旁证，不能伪装成有监督目标证据。

### 8.3 Beta 四节点

\[
B_i(H_W)\rightarrow Text^{T\times1},\qquad H_B\in Text^{T\times4}
\]

四个节点并行、全连接读取 `H_W`。每个 Topic 的核心矛盾必须：

- 不超过 200 个中文字符且不超过 1000 token；
- 包含两种相反力量或约束；
- 包含失效或反转条件；
- 引用其所依据的 Workflow view/evidence hash。

初始化方法锚：

1. 约束和稀缺性；
2. 对立力量与反馈循环；
3. 预期、定价与现实的差距；
4. 状态切换与失效边界。

锚只定义观察方法，不预定义市场结论。`L_corr` 约束四个解释不冗余。

### 8.4 Alpha 四节点

\[
A_i(H_W,B_i)\rightarrow Text^{T\times1},\qquad H_A\in Text^{T\times4}
\]

固定配对：

```text
A1 ← [H_W, B1]
A2 ← [H_W, B2]
A3 ← [H_W, B3]
A4 ← [H_W, B4]
```

Alpha 只能围绕对应 Beta 命题写报告，不可替换命题。四个初始 Bundle 除节点 id 和
Beta binding 外字节级一致；训练后独立演化。

每个窗口生成 64 个 Workflow 观点、32 个 Beta 矛盾、32 篇 Alpha 报告。四个 Alpha
session 并行；每个 session 内按 Topic 稳定顺序执行八个 shard，不在一个 response 中
强塞八篇长报告。每篇公开报告不得出现 node、Alpha/Beta、Prompt、loss 或训练内部术语。

## 9. Student Forward、Target Pass 与并行 Barrier

### 9.1 Student

```text
Workflow 8 sessions parallel
→ 8/8 barrier
→ Beta 4 sessions parallel
→ 4/4 barrier
→ Alpha 4 sessions parallel（各自8 topic shards）
→ 4/4 barrier
```

任一 barrier 未闭合，下游不得启动。成功 session 的 ledger、tool result 和输出保留，
resume 只重试失败 identity；不能因为一个节点失败而丢弃已完成结果。逐 Topic 覆盖
闭合（§8.2）是成功 activation 的持久化前提：不合规响应不进入成功 ledger，由
harness 在同一会话内按 `contract_repair` 反馈修复，轮次上限
`models.node_runtime.max_attempts=3`（含首轮），耗尽 fail closed（§0 决策 5⑧）。

### 9.2 隔离 Target Pass

Student 全部完成后，使用窗口开始时同一份冻结 Bundle：

\[
Y\rightarrow H_W^y\rightarrow H_B^y\rightarrow H_A^y
\]

保存：

\[
H_B^y\in Text^{T\times4},\qquad H_A^y\in Text^{T\times4}
\]

Target Pass 使用隔离只读 workspace，不更新任何 Bundle。原始目标只对 Target Pass 与
Evaluator 可见；Optimizer 只读去记忆化 RichLossAtom。无目标 Topic 由 `M_Y` 跳过，
但不向 Student 暴露该事实。

## 10. 六个冻结 Evaluator 与 Rich Loss

六个 evaluator 为：四个 Alpha Judge、一个 Reaction Judge、一个 Beta Correlation Judge。
Evaluator Prompt、schema、模型和版本在每个 checkpoint 周期内冻结，不参与 backward。

### 10.1 Alpha 主观语义距离

四个 Judge 各负责一个 Alpha 头：

\[
d^A_{t,a}=Judge^A_a(Y_t,A_{t,a})\in[0,1]
\]

\[
L_{MSE}=\frac{1}{4|\Omega|}
\sum_{t\in\Omega}\sum_{a=1}^{4}(d^A_{t,a})^2
\]

Judge 评价行文结构、证据覆盖、因果逻辑、核心判断、条件/失效机制和不确定性。该项
不使用 embedding 冒充语义质量。每个离散分数必须附结构化 gap 与 evidence hash。

### 10.2 语义反应函数

Reaction Judge 比较：

```text
Student = [H_B, H_A]
Target  = [H_Bʸ, H_Aʸ]
```

\[
L_R=MeanDistance([H_B,H_A],[H_B^y,H_A^y])
\]

评价核心矛盾、研究结论、矛盾到报告的传导关系和无法解释的目标残差。

### 10.3 Beta 非冗余损失

\[
L_{corr}=\frac{1}{6|\Omega|}
\sum_{t\in\Omega}\sum_{b<b'}SemanticOverlap(B_{t,b},B_{t,b'})
\]

它评价四种解释是否重复，不要求事实层面互相否定。

### 10.4 总损失

\[
L_{total}=L_{MSE}+L_R+L_{corr}
\]

三项权重都为 `1`。LLM 只输出冻结离散评分和差异 Atom；mask、均值、平方、求和与
最终 loss 均由 deterministic runner 完成。

### 10.5 UNKNOWN 梯度防火墙

`UNKNOWN` 只提供 Workflow 层无状态只读上下文，严格不参与监督和反向更新：

1. `UNKNOWN` 文档不进入 `Y/M_Y/Ω`，也不进入 Target Pass；
2. Workflow 对每项 material claim 声明 evidence provenance；
3. 只由 `UNKNOWN_AUX` 支持的 claim 从六个 evaluator 的评分域中剔除，不产生 loss；
4. `MIXED` claim 只保留 `MODEL_TOPIC` 证据后评价；无法确定性拆分时整项剔除；
5. AtomRouter 断言 `atom.evidence_hashes ∩ unknown_content_hashes = ∅`，命中即 fail closed；
6. UNKNOWN 的读取次数、覆盖率和引用只进入独立审计 ledger，不进入 optimizer view。

因此 UNKNOWN 可以扩展 Workflow 的观察范围，但不会因任何 UNKNOWN 内容改变
SkillBundlePatch；它既不是弱标签，也不是半监督样本。

### 10.6 外部业务评价

业务分不参与训练 loss，只用于 2021 historical test 与 2022 unseen 解释：

\[
S_{business}=0.30S_{logic}+0.50S_{conflict}+0.20S_{data}
\]

\[
S_{logic}=0.50S_{causal\_edge}+0.30S_{complete\_chain}
+0.20S_{condition\_failure}
\]

`S_data` 先规范化 entity、indicator、time、frequency、unit、value/direction 与 comparison，
再以字段兼容门、别名图和 embedding/语义匹配评价目标与生成报告参考数据交集，不使用
字符串相等。逻辑和核心矛盾由独立冻结语义 Judge 对八段结构化对象匹配；原始证据 span
用于校验，不允许 Judge 只凭文风给高分。

## 11. RichLossAtom 与 Backward

### 11.1 Atom 合同

```text
atom_id
window_id
topic_code
source_loss
target_node_ids
observed_gap
desired_delta
preserve_requirement
evidence_hashes
severity
confidence
suggested_slot
workflow_broadcast
```

路由：

- Alpha 只接收目标为自己的 Atom；
- Beta 只接收目标为自己的 Atom；
- 八个 Workflow 可访问完整 Atom 集并按冻结人格自选相关意见；
- Atom 存储可分页查询，不能 top-k 丢弃；
- 分页是上下文调度，不是删数据；全部 Atom 都可被寻址并进入 coverage ledger；
- Atom 不携带目标原句、专有实体结论或可复制答案；窗口内目标文档的
  document_id/ann_date 等身份元数据允许引用，仅作定位锚点（决策 5⑨a），
  目标文档 body/summary 原文逐字片段仍一律禁止。
- Atom 不携带 UNKNOWN 内容、摘要或其 content hash；UNKNOWN 审计 ledger 与梯度 ledger
  物理分离。

### 11.2 16 个独立 Optimizer

每个 Forward 节点对应一个 optimizer agent。

`optimizer.zero_grad()`：

- 清空当前窗口临时 Atom、Patch、scratch 和工具状态；
- 保留上一 accepted checkpoint；
- 冻结 config、TopicRegistry 和 16 个 Bundle hash；
- 保存 window-start identity。

`loss.backward()`：

- 六个 evaluator 生成 RichLoss；
- deterministic AtomRouter 编译 16 个梯度视图；
- 16 个 optimizer 并行读取各自视图并生成 `SkillBundlePatch`。

`optimizer.step()` 依次检查：

1. Patch Schema；
2. 仅写本节点 staging；
3. target/Topic/实体/日期/原句记忆泄漏；
4. Role Contract 与节点 binding 未被篡改；
5. Method Block 是可泛化方法；
6. references 不含单篇答案；
7. templates 保持输出合同；
8. scripts 静态检查和根目录 tests 通过；
9. Workflow/Beta 自原型职责仍成立，未语义坍缩；
10. 16 份 Bundle 完整性与新旧 hash。

16/16 全通过才原子提交；任一失败整窗不更新，但成功诊断、候选 patch 和 ledger 保留，
resume 只修复失败节点。v4 不设置 RuleFusion；语义融合就是各自 Bundle Optimizer 的职责。

## 12. 单一 Config、模型与调用口径

### 12.1 Config-first

所有变量来自 `config_v4.yaml`。所有 public class/function 的第一个业务参数必须是
`config`；实例方法在 `self` 后第一个参数为 config，或由构造器绑定同一 immutable
config object。不得在模块级复制 topology、模型、Topic、窗口、loss、权限或预算常量。

Config 至少覆盖：

```text
experiment identity
topic registry / axis / cutoff / annual PIT slices / min_cluster_documents
matrix names and hashes
window/split/mask
16 node bundles and seeds
models/provider/effort
parallelism/barriers/topic shards
tensor tools and news MCP
qodercli Topic aggregation and UNKNOWN read-only corpus
sandbox/information boundaries
tool telemetry and no-progress detector
evaluator/loss/router
optimizer/gates
checkpoint/resume
cloud GPU dispatch
validation/early stopping
approval artifacts
```

任何 config 变更产生新 config hash 和 run identity。需要做有业务意义的结构或模型消融
时，只生成派生 config 并一键重跑；禁止在代码中散落分支。

### 12.2 默认模型与未来消融

正式默认：

```yaml
models:
  topic_aggregation: {executor: qodercli, model: DeepSeek-V4-Flash}
  workflow: {executor: qodercli, model: DeepSeek-V4-Flash, tools: [Bash, Read, Glob, Grep]}
  beta: {executor: qodercli, model: DeepSeek-V4-Flash, tools: []}
  alpha: {executor: qodercli, model: DeepSeek-V4-Flash, tools: []}
  target_pass: {executor: qodercli, model: DeepSeek-V4-Flash, tools: []}
  evaluator: {executor: qodercli, model: DeepSeek-V4-Flash, tools: []}
  optimizer: {executor: qodercli, model: DeepSeek-V4-Flash, tools: []}
```

研究员于 2026-08-06 冻结：Topic 聚合与全部 forward / loss / backward 节点统一使用
`qodercli / DeepSeek-V4-Flash`。同日按 §0 决策 7 把 v1 语料控制面
（data.semantic_cleaning_and_labeling 与 models.control 四角色）也统一切换为
`qodercli / DeepSeek-V4-Flash / effort=none`，至此项目内不再有任何 codex 现役
执行协议。同日冻结 CLI 版本双 pin：`models.topic_aggregation`
与 `models.node_runtime` 的 `expected_cli_version` 统一为 `1.1.15`（原 1.1.9），
v1 的 `models.workspace/decoder` 与 `models.control.runtime` 同步 pin `1.1.15`；
runtime-audit 校验实际 CLI 版本与 pin 一致，漂移即 fail closed；本次升级带来的
Topic scope 血缘断裂已被研究员接受，TopicRegistry 按新 pin 重跑（§0 决策 6）。
executor 只是 `exploration_v4/executors.py` 注册表中的
适配器名（qodercli / claude / codex），切换 CLI agent 只改 config 的 executor/model，
不改 harness 代码。每个 role 的工具面由自己的 tools 列表声明：`[]` 表示硬禁用（权限
模式自动降为 dont_ask，任何工具调用被自动拒绝）；非空列表为显式白名单，且该类角色
强制要求外层沙箱生效。`codex / gpt-5.6-sol / xhigh`、DeepSeek-V4-Pro、GLM-5.2 和
Kimi-K3 仅作为未来有业务意义的消融候选；只有存在明确质量、稳定性、延迟或成本假设时
才运行，不做供应商参数空间搜索。

### 12.3 逻辑 session 与物理 turn

| 阶段 | 逻辑 Agent Session |
|---|---:|
| Student Forward | 16 |
| Target Pass | 16 |
| Loss Evaluator | 6 |
| Backward Optimizer | 16 |
| 合计 | 54 |

Workflow/Beta 可以在一次逻辑 session 中返回八个短结果；Alpha 与 Alpha evaluator 需要
按 Topic 分片。ledger 同时记录：

```text
logical_agent_sessions
physical_model_turns
tool_calls
topic_shards
retry_attempts
input_tokens
output_tokens
```

## 13. 云端 GPU 与异步长跑

正式 embedding、批量语义特征和 deterministic evaluator 的可 GPU 部分直接使用云端
GPU；CPU 只允许 fixture/selftest fallback。正式历史训练由云调度入口投递：

```text
local preflight
→ upload immutable config/code/data manifest
→ submit cloud GPU job --detach
→ return job_id/run_id/log_uri/resume_uri
→ main agent continues without blocking wait
```

硬约束：

- 不用阻塞 shell 等待云任务结束；使用 detached process/scheduler 与周期性状态读取；
- 投递前必须通过 config、matrix、TopicRegistry、Bundle 与代码 hash 审计；
- 云端只消费同步后的 `.data` matrix/cache 和代码，不读取 raw；
- 训练按 window/barrier 原子 resume，实例中断后从最后完整 barrier 继续；
- 不因主对话结束关停在训 GPU；任何停止/替换在训任务必须先报告 job identity、进度、
  已花成本与零杀替代，并获得用户确认；
- GPU 训练数据与 embedding batch 常驻 device，避免逐 step host/device 搬运；
- 调度状态和结构化 metrics 写入可恢复 run state，旧 logs 不作为永久事实源。

## 14. Checkpoint、热启动与原子 Resume

Checkpoint 至少包含：

```text
config_hash
topic_registry_version
topic_axis_order
topic_fit_cutoff
document_topic_map_hash
annual_topic_cluster_ledger_hash
unknown_catalog_hash
feature_matrix_hashes
16 complete Skill Bundle directories and hashes
bundle_schema_version
initialization seeds and generator hash
harness/tool capability manifest
model/provider protocol
loss evaluator versions
window/epoch/split state
optimizer and early-stop state
train_asof/label_cutoff
serving_start/serving_end
```

年度热启动：

1. 同一 Topic 轴、Bundle schema、Harness 和模型协议下，下一年度从上一年 accepted
   checkpoint 热启动；
2. active resume 优先于 annual warm start；
3. Topic 数/顺序变化时禁止直接加载，必须新结构初始化并显式迁移通用方法；
4. 第一个 v4 年没有兼容的 v4 predecessor，只能从新 Bundle + legacy candidate gate 初始化；
5. inference 缺 checkpoint 时 fail closed，不得现场训练或 heuristic fallback。

每个 barrier 后写完整 `.resume`：先写 tmp、fsync、`os.replace`。resume identity 包含
config、dataset、TopicRegistry、Bundle、input、schema、model、sandbox 和 tool manifest
hash。相同 identity 的已完成调用不重复执行；部分 barrier 不冒充完整 barrier。

## 15. 首 Fold、历史测试与 2022 未见推理

### 15.1 冻结时间语义

按既定“历史训练/测试 + 封版模型未见验证”设计，第一个模型年为 2021：

```text
train-update target months : 2017-01 ... 2021-06
historical-test            : 2021-07 ... 2021-12
sealed unseen inference    : 2022-01 ... 2022-12
```

每个 target month 使用此前六个自然月 `X` 和当月 `Y`。train-update 才能更新 Bundle；
historical-test 只评价、选择 checkpoint，不更新；2022 使用 accepted checkpoint 纯推理。

原设计首个 target month 为 2016-01，但 `.data` 覆盖审计
（`DATA_COVERAGE_AUDIT_v4.0.0.md`）确认有效语料真实起点为 2016-06-26，2016-01 target
需要最早 2015-07 的历史上下文，缺口 361 天且不可由 raw 重建。研究员于 2026-08-06 按
“修数据 / 改区间 / 标记数据妥协”三方案确认采用**方案 B（改区间）**：首个 train-update
目标月延后到 2017-01，其首窗历史 2016-07-01 起被完整覆盖；六个月 context 与一个月
target 窗口均不缩短，无任何数据妥协参数。该决策已写入 config
`data.windows.train_update_start = 2017-01-01` 并进入 config identity。

### 15.2 Epoch 与 accepted checkpoint

1. 从 annual warm start 或 v4 初始化 Bundle 开始；
2. 按 target month 升序遍历 train-update；
3. 每个窗口执行 Student、Target、6 Evaluator、16 Optimizer 和 atomic step；
4. epoch 末用 2021-07 至 2021-12 全部窗口做 historical-test；
5. test `L_total` 严格改善才 accepted，否则回滚上一 best；
6. patience、max epochs 和 provider 安全预算来自 config，并进入 checkpoint。研究员于
   2026-08-06 冻结现值：`max_epochs=10`；`patience=3`（historical-test 连续 3 次未严格
   改善即停在当前 accepted checkpoint）；跑满 max_epochs 仍未触发 patience 时不自动
   接受也不自动续跑，硬停 `AWAITING_MAX_EPOCH_ALIGNMENT`；provider 安全预算
   `max_physical_turns=100000`（安全闸门而非目标预算：单窗全链 138 次物理 activation，
   一个 epoch ≈ 8,280 次，10 epoch ≈ 82,800 次，加 2022 只读推理 ≈ 528 次，计划量约
   83.3k），超限即 fail closed 停在 `AWAITING_PROVIDER_BUDGET_ALIGNMENT` 等人工复核
   吞吐与成本；
7. 达到 early stop 或安全上限后形成首个年度 checkpoint；安全上限先到只表示停下审计，
   不虚构收敛。

### 15.3 2022 未见推理

accepted checkpoint 封版后：

1. 逐月构建此前六个月 FeatureTensorHandle；
2. Forward 不知道目标存在性；
3. 只运行 Student 16 sessions，不运行 Target/Backward 更新；
4. Student 完成后解封当月 Y，运行只读 Target Pass 和 6 Evaluator 生成评价；
5. Prompt、Bundle、TopicRegistry、evaluator 和 scaler 全年不变；
6. 保存逐月、逐 Topic、逐头、逐 Atom 和工具 coverage；
7. 十二个月统计完成后状态切为 `AWAITING_POST_2022_ALIGNMENT`。

## 16. 可观测性与 2022 统计

每个 window/epoch：

- `L_MSE/L_R/L_corr/L_total`；
- 每 Topic 的 train/test/unseen loss；
- 每 Alpha/Beta 头的 loss；
- Beta 两两重叠矩阵；
- Atom 数量、路由和类型；
- Bundle Patch 接受/拒绝原因；
- 每节点 cell/Topic/time coverage；
- train-test gap 与年度漂移；
- 每年度/Topic 的聚类样本数、Qoder 聚合失败率、embedding 污染告警和 `UNKNOWN` 比例；
- UNKNOWN Workflow 只读调用覆盖率及梯度防火墙剔除数；
- logical sessions、physical turns、tool calls、重试与 token；
- schema、PIT、sandbox、provider 和 GPU/resume 状态。

2022 年度报告至少输出：

- 每月目标报告数、空 Topic、输入文档数和 matrix coverage；
- 四项 loss 的均值、中位数、分位数、月度曲线和 Topic 分布；
- 四个 Alpha 的报告质量、四个 Beta 的责任、重叠和坍缩月份；
- `S_logic/S_conflict/S_data/S_business` 及子项；
- 因果边、完整链、条件/失效、参考数据命中和未覆盖模式；
- Workflow→Beta→Alpha→Atom 信用分配；
- 新闻 MCP 调用率、命中率、PIT 违规和引用完整率；
- 工具调用分布、coverage 与 loss 的关系，但不把调用少直接视为更优；
- 2021 historical-test 与 2022 unseen 的泛化差；
- 16 个 Bundle 从初始化到 accepted checkpoint 的完整演化和 hash。

## 17. 验收门与实施顺序

### 17.1 Checkpoint gates

| Gate | 人/机 | 通过条件 |
|---|---|---|
| CP0 Topic ontology | 人 | **已通过**：冻结八类名称、code、轴序；全部周报剔除；年度 Qoder 聚合；每簇至少 3 篇；残余 UNKNOWN 仅供 Workflow 只读 |
| CP1 Data coverage | 机+必要时人 | **已通过（2026-08-06，方案 B）**：首个 train-update 目标月改为 2017-01，首窗历史 2016-07-01 起完整覆盖；无数据妥协参数（见 §15.1 与 `DATA_COVERAGE_AUDIT_v4.0.0.md`） |
| CP2 Registry/Matrix | 机 | **已通过（2026-08-06）**：train-only Registry、`birth_snapshot_primary` primary-only 三 matrix、hash/PIT 闭合（见 §4.2） |
| CP3 Fixture | 机 | **已通过**：小数据完整跑通 16→target→6 loss→16 backward→atomic step |
| CP4 Real canary | 机 | 真实 qodercli/DeepSeek-V4-Flash、工具、32 Alpha、target isolation 全部闭合 |
| CP5 Formal training | 人 | 审阅 ALIGN 后批准云端正式长跑 |
| CP6 Annual checkpoint | 机 | 首个 accepted checkpoint 完整可审计 |
| CP7 2022 alignment | 人 | 2022 十二月未见推理和统计完成后共同决定下一步 |

### 17.2 v4 canary 最低验收

1. v3.1 archive SHA256 不变；
2. 新 run identity 与全部 v3 identity 不同；
3. Topic discovery 不读取 fit cutoff 之后文档；
4. Topic 聚合按年度 PIT 扩展窗顺序运行，使用 Qoder/DeepSeek-V4-Flash；每个快照重聚类全部
   累计可见报告，任何最终簇不少于 3 篇；
5. 全部周度工作报告进入 `DROP_NOISE`；
6. 每文档只投影 primary Topic 一次；
7. `UNKNOWN` 不进入八列、目标、loss 或 Atom，只能由 Workflow 通过只读 Handle 访问；
8. title/body/summary index 与非空列完全一致；
9. 全部金融结构化查询有 `.data`/MatrixAdapter ledger；
10. `X[2,I,8]`、`Y[2,1,8]` 和 mask shape 正确；
11. Student 看不到 `M_Y`、目标标题、数量或存在性；
12. Workflow/Beta/Alpha 并发峰值分别为 8/4/4；
13. Target Pass 使用 Student window-start Bundle 且只读；
14. 每窗输出 64 Workflow、32 Beta、32 Alpha；
15. 四个 Alpha 初始 Bundle 除 binding/id 外一致；
16. Workflow/Beta 初始 Method Core 通过自原型门；
17. 六个 evaluator 身份冻结；
18. 三个宏观 loss 权重严格为 1；
19. LLM 不执行 deterministic 数值聚合；
20. Atom 可分页全量访问，无 top-k 丢弃；
21. Optimizer 不读取目标原文或 UNKNOWN；
22. 16/16 失败时 Bundle 零更新；
23. 成功节点 ledger 在失败恢复时复用，不丢弃已有结果；
24. 除 CP0 明确冻结的 UNKNOWN 信息边界外，所有一般注册工具对各节点开放；
25. 工具调用超过 30 只扩展 telemetry 阈值，不触发冻结；
26. 越界工具读取与未授权写入 fail closed；
27. 32 篇 Alpha 均为完整报告且无内部术语；
28. resume 不重复已完成物理调用；
29. config 是所有公共入口的首个业务参数；
30. cloud GPU dispatch 为 detached，返回 job/run identity 后不阻塞；
31. train/test/unseen 的 matrix、Registry、Bundle 与 evaluator hash 全部可追溯。

### 17.3 实施顺序

1. 完成并归档 CP0 八 Topic 人工批准；
2. 审计 `.data` 对目标历史区间的覆盖；
3. 对 fit cutoff 前全部 train-eligible 文档按年度 PIT 扩展窗生成累计快照并运行 Qoder 重聚类；
4. 完成价值门、累计快照最少 3 篇门槛、UNKNOWN 旁路、embedding 审计和 Registry 冻结；
5. 用 BaseMatrix 重建独立 v4 title/body/summary；
6. 构建 FeatureTensorCompiler、TensorTool 和 coverage ledger；
7. 初始化 8 Workflow、4 Beta、4 Alpha Bundle；
8. 实现 Student/Target 双 Pass 与 barrier resume；
9. 实现 6 evaluator、RichLossAtom 和业务评价；
10. 实现 16 Bundle Optimizer 与原子提交；
11. 跑 synthetic fixture；
12. 跑真实 canary，重点检查 Topic、泄漏、工具开放和 32 Alpha；
13. 生成 ALIGN_REPORT_v4.1.0，等待人工正式训练批准；
14. 通过 auto-compute 异步投递云端 GPU；
15. 训练至首个年度 accepted checkpoint；
16. 完成 2022 未见推理与统计，硬停止等待共同对齐。

## 18. 目标入口与状态机

v4 实现必须落在独立 `exploration_v4/`，不得把 v3 `exploration/` 原地改造成 v4。
目标入口：

```bash
.venv/bin/python3 \
  factor/panyue/agent_market_research_training/exploration_v4/run_v4.py \
  --config factor/panyue/agent_market_research_training/config_v4.yaml \
  --stage topic-audit

.venv/bin/python3 \
  factor/panyue/agent_market_research_training/exploration_v4/run_v4.py \
  --config factor/panyue/agent_market_research_training/config_v4.yaml \
  --stage preflight-through-alignment

# 仅在 CP5 approval artifact 存在后，异步投递云端
.venv/bin/python3 \
  factor/panyue/agent_market_research_training/exploration_v4/run_v4.py \
  --config factor/panyue/agent_market_research_training/config_v4.yaml \
  --stage train-through-2022 \
  --cloud-gpu --detach
```

状态机：

```text
V4_SPEC_DRAFT
→ AWAITING_TOPIC_ONTOLOGY_APPROVAL
→ V4_TOPIC_REGISTRY_BUILDING
→ AWAITING_DATA_COVERAGE_DECISION（仅缺数时；已于 2026-08-06 按方案 B 通过）
→ V4_DATA_READY
→ V4_IMPLEMENTATION_IN_PROGRESS
→ V4_FIXTURE_PASSED（当前）
→ V4_REAL_CANARY_PASSED
→ AWAITING_V4_FORMAL_TRAINING_APPROVAL
→ V4_CLOUD_TRAINING_IN_PROGRESS
→ V4_ANNUAL_CHECKPOINT_ACCEPTED
→ V4_2022_UNSEEN_INFERENCE_IN_PROGRESS
→ AWAITING_POST_2022_ALIGNMENT
```

`V4_CLOUD_TRAINING_IN_PROGRESS` 另有两个 fail-closed 硬停旁路态（与 pre/post training
停止态同级，均需人工对齐后才能继续）：`AWAITING_MAX_EPOCH_ALIGNMENT`（跑满
max_epochs 仍未触发 patience）与 `AWAITING_PROVIDER_BUDGET_ALIGNMENT`（物理 turn
超过 provider 安全预算）。

## 19. 历史经验

| 经验 | v4 注入位置 |
|---|---|
| [[experience/auto-factor-replicate/panyue/entries/ml_checkpoint_manifest_audit|checkpoint manifest 机器审计]] | §14 |
| [[experience/auto-factor-replicate/panyue/entries/ml_epoch_resume_checkpoint|长训练原子 resume]] | §13/§14 |
| [[experience/auto-factor-replicate/panyue/entries/ml_checkpoint_serving_lifecycle|checkpoint 服务区间]] | §14/§15 |
| [[experience/auto-factor-replicate/panyue/entries/ml_training_observability|训练可观测性]] | §16 |
| [[experience/auto-factor-replicate/panyue/entries/ml_factor_train_inference_boundary|训练推理分离]] | §14/§15 |
| [[experience/auto-factor-replicate/panyue/entries/pt_cache_hash_equivalence_audit|旧资产 hash 等价复用]] | §2 |
| [[experience/auto-factor-replicate/panyue/entries/low_vol_dividend_growth_pit_consumption|双 index PIT 消费]] | §4/§6 |
| [[experience/auto-factor-replicate/panyue/entries/event_table_snapshot_foresight_trap|终态字段前视陷阱]] | §3/§4 |

## 20. 版本记录

| 版本 | 日期 | 变更 |
|---|---|---|
| v4.4.6 | 2026-08-07 | 冻结研究员决策「收窄门禁到原文（推荐）」（§0 决策 5⑨）：real-canary 增量重跑推进至 Alpha evaluator barrier，fail closed 拦下 2 个 evaluator payload——alpha_judge_04/CN_MACRO 与 alpha_judge_01/FUNDING_LIQUIDITY 在 gap 分析中逐字引用目标文档 ann_date/document_id（学生漏引窗口内授权文档），属身份元数据引用而非原文复制。复核确认 evaluator 三路径与 ⑧ 修复前的 Workflow 同属「持久化先于校验」缺陷类。处置：(a) 防泄漏门禁收窄——forbidden 集合只含目标 body/summary 原文逐字片段，document_id/ann_date 身份元数据移出禁止清单（§11.1「具体日期」条款相应修订为不禁止窗口内授权文档身份引用）；(b) evaluator 三路径（alpha judge / reaction / correlation）接入 ⑧ 闭合修复机制——payload 校验（distance 取值、授权 evidence 子集、gap/delta 非空、收窄后原文防复制）前移至成功 ledger 持久化判定之内，同会话 `contract_repair` 反馈修复、上限 `max_attempts=3`（含首轮）、耗尽 fail closed；(c) 2 个触发旧门禁的 evaluator payload 在新口径下合规，ledger 保留有效、可确定性回放、不移交隔离区。改动限于 harness 编排层与门禁口径，runtime/ledger 协议身份不变（§9.1）。v4.4.5 归档为 `SPEC_v4.4.5.md`（SHA256 `35f67e4177c85706c1af5867fb9a65036b6ca632765a08737a6738ae1a4af461`） |
| v4.4.5 | 2026-08-07 | 冻结研究员决策「修复持久化缺陷 + 反馈修复循环（推荐）」（§0 决策 5⑧）：CP4 真实演练 Student Workflow barrier 未闭合——falsifiability / regime_dynamics 两节点输出仅覆盖 4/8 Topic（漏 1 篇有证据 FUNDING_LIQUIDITY + 3 个零证据 Topic），harness 按 §8.2 合同 fail closed（6 合规 session 已持久化，Beta/Alpha 未启动）。复核发现 Topic 闭合校验位于成功 ledger 持久化之后，不合规 payload 被误当成功 activation 落盘、resume 会确定性回放——与 §9.1 原意相悖。处置：(a) 闭合校验前移为成功持久化前提（不合规 payload 永不进成功 ledger）；(b) 同一会话内 `contract_repair` 反馈修复（列明缺失/多余 topic_code，逐轮进 ledger），轮次上限取已冻结 `models.node_runtime.max_attempts=3`（含首轮），耗尽 fail closed，任何轮不放松覆盖闭合；(c) 2 个误持久化 ledger 作废移入 `real_canary/quarantine/`，6 个合规 ledger 保留回放。改动限于 harness 编排层，runtime/ledger 协议身份不变（§9.1）。v4.4.4 归档为 `SPEC_v4.4.4.md`（SHA256 `141fe27c2d080d8ec563ef52c929516f34bb32838fac7b7222d3be8b2ad9e184`） |
| v4.4.4 | 2026-08-07 | 冻结研究员决策「恢复冻结口径（推荐）」（§0 决策 5⑦）：CP4 真实演练被 UNKNOWN 目录内容指纹门 fail closed 拦下——冻结目录 7 篇文档 content_hash 与当前 v1 matrix 重算值不一致；逐字节复核确认 6 篇（43/382/435/622/632/707）为纯序列化漂移（08-06 staging 重定稿使 316 篇正文末尾多一个换行符、当时未重建矩阵、冻结后重建才带入，带摘要文档 digest 与冻结文本逐字节一致，语义零变化），第 7 篇 662 系决策 5④ 人工覆盖发生在 Topic 冻结后的合法内容变更。处置：(a) v1 四通道 matrix 投影层统一 rstrip 规范化恢复冻结时刻序列化口径（§4.5④），v1/v4 matrix 重建 + 投影重发后 316 篇指纹全部回对齐冻结工件，TopicRegistry/embedding/heldout 无需重跑重嵌；(b) 662 以 hash-bound 修订工件 `approvals/UNKNOWN_CATALOG_CONTENT_HASH_AMENDMENT_v4.1.0.json` 追认（basis 锚定决策 5④ 裁定原文），config `data.matrix_contract.unknown_catalog_content_hash_amendment` 绑定，UNKNOWN 指纹门按（document_id, 目录指纹→修订指纹）放行、其余 fail closed（§4.4）。v4.4.3 归档为 `SPEC_v4.4.3.md`（SHA256 `deff478f9297cfe3cc51dfe648dc7d74ec079c7d3c18c09d76d2ec728d85aa39`） |
| v4.4.3 | 2026-08-07 | 冻结研究员决策「并入剔除名单（推荐）」（§0 决策 5⑥）：v4.1.2 投影复核发现 mac:article:000000000011174（2021-03-24 CN_MACRO《国常会：提升制造业研发投资税费扣除比例，两项直达货币政策工具延续到年底》）正文仅为标题回声（src_chars=35）、控制面判 insufficient、无八段摘要，与既有空壳同类，并入剔除名单：demote 226→227、活动降行 193→194、train-eligible 1531→1530；supplement 9 篇与备案 33 篇口径不变；处置工件升 v4.1.3（supplement 与 v4.1.2 逐字节一致，demote 追加 1 条，§4.5③）；投影发布门同步扩展为「清单外空正文或空八段 eligible 文档 fail closed」。v4.4.2 归档为 `SPEC_v4.4.2.md`（SHA256 `e09a3d2deac38b6ddae57f09addf66045ad25de8565ebfba090ee9baf8aa4d8b`） |
| v4.4.2 | 2026-08-07 | 冻结研究员决策「并入剔除名单（推荐）」（§0 决策 5⑤）：§0 决策 6 TopicRegistry 重跑后，处置清单之外另有 58 篇空壳文档（正文 src_chars≤20、控制面判 insufficient）在新 Topic 判断下进入 train-eligible——57 篇 unseen_2022（2022-10-23～2022-12-21）+ mac:article:000000000000655（2016-10-13 train_update）——与既有空壳同类，并入剔除名单：demote 168→226、活动降行 135→193、train-eligible 1589→1531；supplement 9 篇与备案 33 篇口径不变；处置工件升 v4.1.2（supplement 与 v4.1.1 逐字节一致，demote 追加 58 条，§4.5③）。v4.4.1 归档为 `SPEC_v4.4.1.md`（SHA256 `c8f442b0d51a8f03c578837739c5c0d65c54bec2bc8f65471e3585c0490bcf46`） |
| v4.4.1 | 2026-08-07 | 冻结研究员对 supplement 662 的人工覆盖决策（§0 决策 5④）：qodercli 重清洗将 mac:article:000000000000662《A股风格指数构建框架》整篇判 `reject`（有正文、无八段摘要），投影硬门「supplement 9 篇 body/summary 非空」因此被触发；研究员复核正文后裁定「摘要可为空，正文必须有，因此该报告可以进入后续流程，请给该报告生成八段摘要」——人工覆盖 quality_status 为 usable、不重跑清洗判断、复用既有 annotation kept spans 仅补跑一次 FeaturePack 生成，全程记 staging `recovery_audit_json`；supplement 9 篇名单与投影硬门不变。v4.4.0 归档为 `SPEC_v4.4.0.md`（SHA256 `9f607e1977f59cc1fe4f186e8e906087649716ab71861caeada9ae65a4a3621e`） |
| v4.4.0 | 2026-08-07 | 处置重基线（研究员批准「168 篇名单不变」）：§0 决策 6 TopicRegistry 在 qodercli 1.1.15 / DeepSeek-V4-Flash 下重跑后，train-eligible 判断相对 codex 时代合法漂移（fit 净 +5、heldout 净 +20），disposition 升 v4.1.1——`eligible_before` 1701→1724、`eligible_after` 1533→1589，supplement 9 篇与 demote 168 篇清单与 v4.1.0 逐篇一致；demote 中 33 篇在投影出生快照（birth_snapshot_primary）口径下已非 train-eligible（30 篇 DROP_NOISE、3 篇 UNKNOWN，含 358 号碎片文档其出生快照即 DROP_NOISE、后续快照曾判 RESEARCH_ELIGIBLE），降行对其为备案空操作并新增 `demote_already_ineligible_count`=33 闭合校验（§0 决策 5③、§4.5③）；投影门相应改为「demote∩train-eligible 执行降行 + 备案篇数闭合」。config 仅 `data.matrix_contract.text_integrity_disposition` pin 变更（不在 Topic lineage scope），已冻结 Topic/embedding/heldout 工件经 lineage 继承无需重跑。v4.3.0 归档为 `SPEC_v4.3.0.md`（SHA256 `3e81c2f8ad42d098dae8b9a46593a50421b94ac1da932ad342657226da3e9081`） |
| v4.3.0 | 2026-08-06 | 冻结研究员指令「所有 agent 节点均替换成 qodercli DeepSeek-V4-Flash」（§0 决策 7）：v1 语料控制面 data.semantic_cleaning_and_labeling 与 models.control 四角色 executor codex→qodercli、模型 gpt-5.6-terra/gpt-5.6-sol→DeepSeek-V4-Flash、reasoning_effort→none；输出合同改为 qodercli JSON envelope + Schema 内嵌提示 + jsonschema/确定性校验器双重 fail-closed（§4.5②、§12.2）；2585 篇既有 staging 记录确定性迁移继承、仅 9 篇 supplement 用 qodercli 全新清洗；处置工件 re-freeze 为 `approvals/TEXT_INTEGRITY_DISPOSITION_v4.1.0.json`（仅 supplement_semantics 措辞 terra→qodercli）；v1 workspace/decoder expected_cli_version 1.1.9→1.1.15、models.control.runtime 新增 expected_cli_version=1.1.15；v1 config schema agent_context_network.v1.6.1→v1.7.0；corpus_semantics_version 保持 1.2.1。v4.2.0 归档为 `SPEC_v4.2.0.md`（SHA256 `16ce7664a7205a431b35ab909ab492c5e4d22724` 前缀，完整值 `16ce7664a7205a431bb7ab3c498efdc3c7d563471b35ab909ab492c5e4d22724`） |
| v4.2.0 | 2026-08-06 | 冻结两项研究员决策：① 文本完整性处置（意见 6 中继收尾，推翻 TEXT_INTEGRITY_AUDIT_v4.0.0 原结论）：supplement=9 篇图片型 Article 用逐页人工复核视觉转录补齐（word matrix v1→v1.1 allowlist 装载，corpus_semantics 1.2.0→1.2.1 仅对 9 篇 Terra 重清洗）；demote=168 篇（2022 年 167 篇空壳 + 训练期 358）在 v4 投影层降为空行，train-eligible 1701→1533；处置清单 hash 自封为 `approvals/TEXT_INTEGRITY_DISPOSITION_v4.0.0.json` 并经 config `data.matrix_contract.text_integrity_disposition` 绑定（§0 决策 5、§3.2、§4.5）；② qodercli 双 pin `expected_cli_version` 1.1.9→1.1.15，接受 Topic scope 血缘断裂并在新 identity 下重跑 TopicRegistry（§0 决策 6、§12.2）。状态回退至 V4_TOPIC_REGISTRY_BUILDING，fixture/canary 须在新 identity 重跑。v4.1.0 归档为 `SPEC_v4.1.0.md`（SHA256 `d001c6b9ef4fe65e041dfe5fa44cee1e9ecfa0e74e635df55ff588fc9bc2c0e2`） |
| v4.1.0 | 2026-08-06 | 冻结四项研究员决策：① CP1 数据覆盖按方案 B 通过，首个 train-update 目标月 2016-01→2017-01（§15.1）；② 跨快照投影冻结为 `birth_snapshot_primary`，发布制 staging pointer 为唯一投影事实源（§4.2）；③ 训练策略冻结 max_epochs=10 / patience=3 / AWAITING_MAX_EPOCH_ALIGNMENT / provider 安全预算 100k 物理 turn（§15.2、§18）；④ 全节点执行器由 codex/gpt-5.6-sol/xhigh 切换为 qodercli/DeepSeek-V4-Flash，codex 降为消融候选（§0 原则 6、§12.2）。CP1/CP2/CP3 标记通过，状态推进至 V4_FIXTURE_PASSED。v4.0.0 归档为 `SPEC_v4.0.0.md`（SHA256 `07f1134ca589c965aaf7b809aa40a5b4d64ca1c02ec0930cd2790aa567a6701a`） |
| v4.0.0-draft.5 | 2026-08-05 | 明确 Topic 聚合 `max_attempts=3` 是单 ledger segment 的修复预算，不是任务 hard cap；耗尽后保留原账本并以 `__round_NNN` 续建同 request 修复段，严格门不降级，已成功调用继续复用 |
| v4.0.0-draft.4 | 2026-08-05 | 累计快照 reducer 改为冻结八轴的分层 map-reduce：大快照先做可控 shard reconcile，再由 Qoder 合并 shard prototype，成员由确定性同轴并集；加入 eligible→all-UNKNOWN 语义坍缩门，保留但拒绝 2018 单体 reducer 的越界 ID 与全 UNKNOWN 失败响应 |
| v4.0.0-draft.3 | 2026-08-05 | 纠正 Topic 年度口径：由“各年独立聚类”改为年度 PIT 扩展窗累计快照；每年用此前全部可见报告加本年增量完整重聚类，三篇门按累计快照判断；旧 config hash `140da914...` 全部结果降为失败审计并以新 run identity 重建 |
| v4.0.0-draft.2 | 2026-08-05 | CP0 有条件通过：冻结八 Topic；所有周度工作报告统一剔除；Topic 改为年度 PIT 切片并由 qodercli/DeepSeek-V4-Flash 聚合；最终年度簇至少 3 篇，残余进入 UNKNOWN；UNKNOWN 仅供 Workflow 只读并设置 loss/backward 梯度防火墙；实现状态进入 Topic Registry 构建 |
| v4.0.0-draft.1 | 2026-08-05 | 不兼容重建为 8 Workflow→4 Beta→4 Alpha 的 16 Bundle 网络；加入 train-only 八 Topic Aggregation、primary-only 三同构 matrix、`X[2,I,8]`/`Y[2,1,8]`、隔离 Target Pass、6 evaluator、等权 Rich Loss、16 optimizer 与原子 Bundle checkpoint；工具改为 capability-open/information-closed，无调用 hard cap；`.data` 为金融结构化数据硬入口；正式运行通过云端 GPU detached 调度；v3.1 完整归档，等待人工确认 Topic ontology |
