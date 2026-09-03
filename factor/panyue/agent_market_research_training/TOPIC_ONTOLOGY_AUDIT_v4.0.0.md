# Topic Ontology CP0 审计 — v4.0.0

> 状态：APPROVED_WITH_REFINEMENTS  
> 对齐：[[SPEC|v4.0.0 SPEC]] §3、§17  
> 数据入口：`.data/matrix/mac_cn_doc_research_pit_title`，仅通过 `quant_core.matrix.MatrixAdapter` 查询  
> 语义拟合截止：`ann_date < 2021-07-01`  
> 生成日期：2026-08-05

## 1. 审计目的

本审计只回答三个 CP0 问题：

1. 当前 `UNKNOWN` 在训练截止日前实际有多少材料；
2. 候选新增 Topic 是否在 train-only 文档中有可见证据；
3. v4 应只重分 `UNKNOWN`，还是应对全部 train-eligible 文档重新分类。

本文件不生成 `document_topic_map`，不修改 matrix，不冻结 TopicRegistry，也不读取
2021-07-01 之后的文本内容来命名或拟合 Topic。关键词只用于标题层证据盘点，不能作为
最终文档标签。

## 2. 数据与方法

查询合同：

```text
matrix = mac_cn_doc_research_pit_title
index  = (ann_date, biz_date, document_id)
columns = TOPIC_4AA036314DAB / TOPIC_C47F2E378E93 /
          TOPIC_EEF84E4E58E3 / UNKNOWN
consumer = MatrixAdapter.get_matrix(..., keep_ann=True)
fit_cutoff = 2021-07-01 exclusive
```

现有 TopicRegistry 映射：

| 旧 code | 旧标签 | v4 候选迁移 |
|---|---|---|
| `TOPIC_C47F2E378E93` | A股市场策略与行情点评 | `CN_EQ_STRATEGY` |
| `TOPIC_4AA036314DAB` | 中国宏观数据与事件研究 | `CN_MACRO` |
| `TOPIC_EEF84E4E58E3` | 海外宏观数据与事件研究 | `GLOBAL_MACRO` |
| `UNKNOWN` | 未知或非研究主题 | 不再作为模型轴 |

审计分两步：

1. 统计物理行、非空 cell 和多列投影；
2. 在 `ann_date < 2021-07-01` 的标题中，以候选 Topic 的高精度词组查找语义线索。

第二步是 recall-oriented 证据搜索，不是分类器。标题可能一词多义，例如“复苏基金”中的
基金不是公募基金；因此所有计数都需要人工或正文/八段双路分类确认。

## 3. 旧 matrix 结构事实

| 指标 | 结果 |
|---|---:|
| 物理文档行 | 2,594 |
| 非空 Topic cell | 2,989 |
| 因多 Topic 投影产生的额外 cell | 395 |
| 恰好一列非空的行 | 2,197 |
| 两列非空的行 | 396 |
| 零列非空的异常行 | 1 |
| `UNKNOWN` 非空行 | 954 |

旧 matrix 已经机械证明 secondary Topic 会复制文档。v4 的 primary-only 规则是必要修复，
不能复用旧列投影。

`UNKNOWN` 按年份分布：

| 年份 | UNKNOWN 行 |
|---:|---:|
| 2016 | 0 |
| 2017 | 2 |
| 2018 | 0 |
| 2019 | 2 |
| 2020 | 4 |
| 2021 | 146 |
| 2022 | 800 |

其中只有 18 行满足 `ann_date < 2021-07-01`。其余 936 行属于 historical-test 或 unseen
时期，不能参与 Topic 发现、原型拟合或命名。它们数量可以用于泄漏风险审计，但文本内容
不能成为 train-only ontology 的数据证据。

## 4. Train-only UNKNOWN 的 18 个标题

| ann_date | document_id | title |
|---|---|---|
| 2017-03-28 | `mac:article:000000000000658` | 买入优秀的“中国制造”（二） |
| 2017-09-03 | `mac:article:000000000000660` | 关于中长期的思考：从实物资产到人力资本 |
| 2019-05-05 | `mac:article:000000000000672` | 自上而下的研究实践 |
| 2019-12-30 | `mac:article:000000000000678` | 自上而下的水泥研究框架 |
| 2020-08-26 | `mac:article:000000000000708` | 国债期货观察 |
| 2020-09-09 | `mac:article:000000000000722` | 资金面跟踪框架 |
| 2020-11-18 | `mac:article:000000000011116` | 人民银行周诚君：现在没有多少降息空间 |
| 2020-12-30 | `mac:article:000000000013740` | 银行间交易清算速度分析与交易对手选择(2020版本) |
| 2021-02-02 | `mac:article:000000000011125` | 简要信息,高举中国特色社会主义伟大旗 |
| 2021-04-25 | `mac:article:000000000001342` | 宏观与利率周报 |
| 2021-05-16 | `mac:article:000000000001396` | 宏观与利率周报 |
| 2021-05-30 | `mac:article:000000000001415` | 宏观与利率周报 |
| 2021-06-06 | `mac:article:000000000001455` | 宏观与利率周报 |
| 2021-06-14 | `mac:article:000000000001513` | 宏观与利率周报 |
| 2021-06-20 | `mac:article:000000000001555` | 宏观与利率周报 |
| 2021-06-25 | `mac:article:000000000010002` | 周度工作报告 |
| 2021-06-26 | `mac:article:000000000010021` | 周度工作报告 |
| 2021-06-27 | `mac:article:000000000010023` | 周度工作报告 |

标题层可以直接确认：

- 国内固收与利率是稳定新增候选；
- 资金面有明确研究框架材料；
- 银行间清算/交易对手是交易执行候选；
- 至少三篇周度工作报告是严格噪音；
- 行业、方法论、公共转载等剩余材料必须读正文/八段后再判，不能靠标题硬分。

## 5. 全部 train-only 文档的候选 Topic 线索

训练截止日前共有 916 篇文档。仅查 `UNKNOWN` 会漏掉已被旧三 Topic 吸收的新主题。

| v4 候选 Topic | 标题线索数 | UNKNOWN 内线索 | 解释 |
|---|---:|---:|---|
| `CN_RATES` | 44 | 7 | 大量国债期货、债市观点、利率报告旧归中国宏观或 A股策略 |
| `FUNDING_LIQUIDITY` | 10 | 2 | 资金面、流动性、融资类材料多旧归中国宏观 |
| `EXECUTION_MICROSTRUCTURE` | 1 | 1 | 训练期仅清算速度/交易对手标题提供直接证据，低支持 |
| `EQUITY_SECTOR_COMPANY` | 40 | 2 | 行业框架、公司、财报、周期等大量旧归 A股策略/中国宏观 |
| `FUND_STYLE` | 2 个词面命中 | 0 | 仅“公募基金行为”可靠；“复苏基金发债计划”为同词异义，低支持 |

代表性错位：

| title | 旧列 | v4 候选语义 |
|---|---|---|
| 国债期货观察 | 中国宏观 / UNKNOWN | 国内固收与利率 |
| 债市观点 | 中国宏观 / 海外宏观 | 国内固收与利率 |
| 资金面紧张，央行操作更多体现放长线稳定资金意图 | 中国宏观 | 资金面、回购与融资 |
| 自上而下的水泥研究框架 | UNKNOWN | 权益行业与个股 |
| 行业配置&研究框架探讨 | A股策略 | 权益行业与个股 |
| 关于公募基金行为的大数据特征 | A股策略 | 基金研究与资产风格 |
| 银行间交易清算速度分析与交易对手选择 | UNKNOWN | 交易执行与市场微观结构 |

## 6. 结论

### 6.1 不能只重分 UNKNOWN

若只处理 18 条 train-only UNKNOWN：

- `CN_RATES` 会遗漏大部分国债期货/债市观点；
- `EQUITY_SECTOR_COMPANY` 会遗漏大部分行业与公司研究；
- `FUND_STYLE` 唯一可靠 train-only 样本仍留在旧 A股策略；
- 旧三 Topic 的语义边界继续污染新八轴。

因此，CP0 若批准 T=8，v4 分类器必须对全部 916 篇 train-eligible 文档重新执行
primary/secondary/noise 分类；“重新聚合 UNKNOWN”只能描述问题来源，不能成为算法范围。

### 6.2 T=8 是人类先验本体，不是八簇数据结论

训练数据能充分支持利率、权益行业，部分支持资金面；交易执行和基金风格在 train-only
标题中很稀疏。若仍冻结 T=8，正确表述应是：

```text
研究员事前定义八个互相独立的业务轴
+ train-only 文档用于价值门、原型拟合和分类
+ 聚类只检查漏项/重叠
```

这不构成未来信息泄漏，因为 Topic 定义来自研究员世界观，而不是从 2021 下半年/2022
文本反推。对于低支持 Topic，原型只能使用冻结定义与 train-only 证据；禁止借用未来
样本补原型。

### 6.3 推荐 CP0 决策

推荐保留八轴，但把 SPEC §3 的算法范围修正为“全量 train-eligible 文档重分类”，并在
TopicRegistry 为每个 Topic 记录：

```text
ontology_source = human_prior | existing_verified
train_support_count
prototype_source_hashes
low_support_flag
```

低支持不删除 Topic，也不引入参数搜索；它只进入可观测性，真实训练仍由 `M_Y` 自然
mask。若研究员不接受人类先验本体，则必须把交易执行/基金风格合并或延后，不能声称
八类由 train-only UNKNOWN 自动发现。

## 7. CP0 人工决议

研究员于 2026-08-05 确认 SPEC 整体无重大问题，并以以下合同有条件通过 CP0：

1. 冻结 SPEC 中八个 Topic 名称、code 与轴序；
2. 八轴属于研究员事前业务本体，允许低支持 Topic；
3. 对全部 train-eligible 文档重新分类，不只处理 UNKNOWN；
4. 未来数据只能分配已有 Topic，不能参与原型或本体更新；
5. 所有周度工作报告均为噪音并进入 `DROP_NOISE`；
6. Topic 聚合按年度 PIT 扩展窗生成累计快照，由 `qodercli -m DeepSeek-V4-Flash`
   执行；每个新年度都对“此前全部可见报告 + 本年新增报告”完整重聚类，不做逐年独立聚类；
7. 每个累计快照的最终聚类至少包含 3 篇不同报告，不足 3 篇或无法分类的残余进入
   `UNKNOWN`；
8. `UNKNOWN` 与 `DROP_NOISE` 都不作为模型轴；`UNKNOWN` 不参与 loss/backward，只向
   Student/Inference Workflow 提供 PIT 安全的只读检索，`DROP_NOISE` 对所有节点不可见。

本审计自此只作为 CP0 provenance。正式 map 必须由年度 Qoder 聚合器生成，再通过
`min_cluster_documents=3`、embedding 一致性审计、PIT 和 Registry gate；embedding 不与
Qoder 平票决定标签。

> 口径纠正（2026-08-05）：旧 config hash
> `140da914082cbb09ed6099e5a7699cf43f9260be47bdcec4dbf7622e7a92f737`
> 将各年度新增报告独立聚类，不符合研究员确认的增量聚类定义。其结果仅保留失败审计；
> 新 Registry 必须按累计集合 `S_y` 重新生成，并以 `(snapshot_year, document_id)` 保存映射。
