# PIT 最早 100 篇 Article：专业短语模型与 TSV v2 对照

## 结论

候选层继续采用“窄 TSV + 确定性原文绑定”，但模型职责按两个不同目标拆开：

- `Kimi-K3` 是首轮业务 schema 最稳定的候选模型：20/20 批一次通过，
  407/407 行逐字绑定原文。
- `DeepSeek-V4-Flash` 的纯 5 列 TSV 结构稳定，但业务 schema 首轮不稳定：
  初始 20 批中 15 批一次通过；错误全部被确定性校验器拦截。
- Flash 的候选召回和吞吐优于 Kimi：对既有 97 条 machine accepted 资产的
  归一词召回为 73/97，Kimi 为 67/97；首轮响应中位数分别为 126.699 秒和
  188.924 秒。
- 生产路由因此不把“schema 最稳”与“主提名器”混成一个结论：
  Flash 作为高召回主提名器，Kimi 只接管 Flash 在两次业务纠偏后仍失败的批次；
  最终全量类型评价和词典说明也由Kimi-K3三进程执行，不再使用GLM-5.2。

Flash 在自动纠偏和递归拆批后形成 26 个有效叶子批、432 条候选 occurrence，
最终叶子业务 schema 合规率 26/26。父批或中间批一旦被拆分就只保留审计记录，
不与叶子结果重复计数。

## 冻结口径

- 样本：canonical Article 按 `(publish_ts ASC, source_root_id ASC)` 排序的最早
  100 篇。
- 候选协议：
  `document_id|surface_text|normalized_phrase|category|confidence`。
- 业务提示：`professional_phrase_candidates.tsv.v2`。
- 系统提示：`professional_phrase_candidates.tsv.system.v1`。
- 单文档切片上限：8,000 字符，重叠 80 字符。
- 初始批次：最多 5 篇、24,000 字符。
- 单批候选上限：30；达到上限必须递归拆批，父批结果不进入最终候选表。
- 合规判定：不仅检查 5 列、类型和置信度，还检查 `document_id` 属于当前附件，
  `surface_text` 能在该文档当前切片中逐字定位。
- 确定性纠偏只允许引号字形或引号插入/删除的可逆恢复，不做语义模糊匹配。

Flash 使用正式生产切片器，因此 100 篇形成 101 个初始 unit；Kimi 使用同一
100 篇冻结附件进行模型对照。文档集合完全相同，只有一篇长文的附件切片边界不同。

## v2 结果

| 指标 | DeepSeek-V4-Flash | Kimi-K3 |
|---|---:|---:|
| provider 首轮成功 | 20/20 | 20/20 |
| 纯 5 列 TSV 结构合规 | 20/20 | 20/20 |
| 初始批业务 schema 首轮合规 | 15/20，75.00% | 20/20，100.00% |
| 全部实际调用首轮业务合规 | 26/32，81.25% | 20/20，100.00% |
| 最终有效叶子合规 | 26/26，100.00% | 20/20，100.00% |
| 最终 candidate occurrence | 432 | 407 |
| 归一短语数 | 379 | 312 |
| 原文 exact | 415 | 407 |
| 可逆引号恢复 | 17 | 0 |
| 初始批触及 30 条上限 | 5/20 | 0/20 |
| 既有 97 条 accepted 召回 | 73/97，75.26% | 67/97，69.07% |
| 首轮响应中位数 | 126.699 秒 | 188.924 秒 |

响应时间是在同机并发运行下的观测值，只用于估算管线吞吐，不解释为模型质量。

## Flash 的错误与恢复

32 次实际调用中有 6 个批次首轮业务 schema 失败：

1. 1 批将 15 位 Article ID 的前导零截短，导致整批
   `unknown_document_id`。
2. 5 批出现至少一条 `surface_not_bound`，即模型改写了原文或把短语绑定到
   错误文档。
3. 未出现列数、表头、Markdown 围栏、非法类别或非法置信度错误。

初始 20 批的 5 个失败批均在携带逐行错误的第二次调用后修复。触顶拆分产生的
一个子批连续两次仍有原文绑定错误，管线继续二分该子批，两个更小叶子均通过。
因此最终没有静默丢弃或伪造修复，也没有失败叶子。

## 与 TSV v1 的关系

TSV v1 已证明“宽提名、窄输出、确定性装配”优于富 JSON。v2 进一步：

- 强调逐篇扫描，避免第一篇耗尽整批额度；
- 强制逐字复制完整 `document_id` 和原文表面词；
- 将上限从 20 提高到 30；
- 达到上限或业务 schema 无法修复时递归缩小输入。

Flash 对既有资产的归一词召回由 v1 的 70/97 提升到 73/97，初始触顶批由
12/20 降为 5/20。Kimi v2 则保持 20/20 首轮合规，候选从 v1 的 316 条增加到
407 条，召回从 65/97 提升到 67/97。

## 生产门

全量运行采用以下门控：

1. Flash 首次提名。
2. provider 失败按退避策略重跑；业务 schema 失败携带确定性逐行错误重跑。
3. Flash 用尽两次业务尝试仍失败时，同一输入交给 Kimi。
4. 任一模型输出达到 30 条，父批标记 superseded 并递归拆分。
5. 只有未触顶且业务 schema 合规的叶子进入 `candidate_occurrence`。
6. 候选归并后由 Kimi-K3 做独立类型评价与说明；普通金融概念不能因重复出现而自动晋级。

## 生产并发上限

全量运行的`DeepSeek-V4-Flash`并发固定为4。运行至127个有效checkpoint后做过
一次可续跑的8路扩容试验：

- 同一模型、prompt、输入hash和checkpoint协议均未改变；
- 首个观察窗新增8批为0/8有效，随后live cache最多同时出现14个failed
  checkpoint；
- provider错误均为首个payload等待60秒超时，尚未取得模型业务响应，因此不属于
  TSV或原文绑定schema失败；
- 回退4路后，失败checkpoint按相同batch ID自动重跑并逐个覆盖；有效checkpoint
  达147时，live failed恢复为0。

因此4路是当前服务条件下经过验证的生产并发上限。失败文件不计入Web有效进度，
也不会被续跑逻辑当作可复用结果；未经新的容量实验，不提高`--workers`。

## 首个全量 Kimi 接管样本

全量运行批次`8c7c47ad94bbfdeee50f0f8c`首次实际触发模型接管。该批包含4篇
Article和1篇Report，共4,976字符：

1. Flash首次输出10行，其中1行把Article ID重复拼接为
   `mac:article:000mac:article:...`；
2. 携带逐行错误纠偏后，Flash第二次输出13行，又把
   `mac:report:000000000010311`错写为同数字的Article ID；
3. 两次均由`unknown_document_id`确定性拦截，没有错误行进入候选表；
4. 同一冻结附件随即交给Kimi-K3，首次返回10行，10/10通过ID和原文绑定，
   响应耗时89.092秒。

Flash失败checkpoint和Kimi有效checkpoint分别保留在各自模型目录。Web全局进度
按`batch_id`聚合：任一模型有效即视为该批已解决，但模型级统计仍保留Flash失败，
避免fallback成功掩盖主模型错误。

随后批次`9d27cd20a4a037e7ae2d9360`验证了自动watcher路径：

- Flash首次把5篇Article的15位根ID统一少抄3个前导零，15/15行均被
  `unknown_document_id`拦截；
- 第二次已修复ID，但30行中仍有1行`surface_not_bound`，因此整批不以29条
  部分有效结果降级通过；
- watcher在30秒扫描窗内交给Kimi，首次返回19行并19/19合规，耗时149.960秒；
- 全局未解决失败始终为0，Flash的两轮错误继续保留在模型级审计。

批次`3255abe33cece7df67bba07d`进一步覆盖“连续触顶但仍有坏行”的情况：
Flash两次均输出30行，每次各有1条`surface_not_bound`，没有以29/30部分通过；
watcher交给Kimi后首次返回28行并28/28合规，耗时270.272秒。

## 既有词形回扫

模型对照之后增加了独立的确定性召回门。前100篇v1中97个machine accepted词组
只以canonical surface forms作为seed，在当前运行范围内逐字回扫；旧decision
不会继承。

前100篇实测得到298个seed exact occurrence，其中207个不是Flash v2已定位的
occurrence。去重合并后候选由432增至639、归并组由379增至403，并覆盖既有
97/97词形。403组在该前100篇实验中仍全部交给GLM评价与说明，因此该步骤不是
白名单或破格晋级；该实验裁决不继承到最终全语料资产。

## 前100篇增强候选的历史评价结果

GLM-5.2 曾对回扫后的403个归并组完成同一套类型化评价：

| 决策 | 数量 |
|---|---:|
| accepted_jargon | 65 |
| accepted_expression | 24 |
| accepted_alias | 16 |
| borderline_jargon | 35 |
| borderline_expression | 56 |
| borderline_alias | 9 |
| rejected | 198 |

共205个 accepted/borderline 词组进入词典说明阶段，`meaning_in_context`、
`use_when` 和 `do_not_use_when` 均为205/205完整；没有必要补充编辑推断的37项
以空 `inference` 表示。评价分11批完成，403/403逐ID覆盖；其中一次provider
调用达到900秒超时，退避重试后同批40/40通过。说明分7批完成，205/205逐ID覆盖，
没有schema重试。

旧资产裁决没有被继承。97个seed词形经本轮GLM重新评价后，82个继续落在
accepted/borderline，15个被拒绝；seed新增的24个归并组中15个保留、9个拒绝。
因此seed只修复候选召回，不构成晋级通道。

确定性验收同时确认：

- 639/639 occurrence 的 `surface_text` 均能按保存的字符偏移逐字回到canonical
  原文；
- 403个 `phrase_id` 在group、evaluation和asset三张表中一一对应且无重复；
- rejected条目的说明字段保持为空，不混入可供生成期使用的词典内容；
- 评价审计表保留全部18个批次及上述一次provider失败，不以最终成功覆盖失败历史。

## 全语料生产收尾

前100篇对照冻结候选schema和路由后，生产扩展到全部canonical报告：

- 6,983篇文档中4,835篇有正文并进入抽取，2,148篇保留为
  `missing_content`；
- Flash主提名、Kimi三进程接管与递归拆批得到1,120个有效叶子批、
  17,276条基础occurrence；165个触顶父/中间批只留审计，最终失败叶子和未解
  触顶批均为0；
- 97个旧accepted词形只作为逐字seed回扫，新增2,047条不重复occurrence；
  统一候选为19,323条、9,766个归并词组；
- 最终评价、分类和释义全部由Kimi-K3三进程完成，不再使用GLM-5.2；
  245/245个评价批、151/151个说明批均schema合法且逐ID完整；
- 最终资产为accepted 2,645、borderline 1,876、rejected 5,245。

确定性验收确认19,323/19,323条occurrence的字符偏移与canonical正文逐字一致，
group/evaluation/asset三表的9,766个phrase_id一一对应。旧97个seed经Kimi重新
裁决后有7个被拒绝，证明seed没有形成白名单。完整审阅、审计与Web消费资产位于
`.data/cache/panyue_agent_market_research_training_phrases/`。

## 产物

- Flash 完整 checkpoint、候选与批次审计：
  `.data/cache/panyue_agent_market_research_training_phrases/article_pit_first_100_deepseek_flash_tsv_v2/`
- Kimi v2 原始响应、逐批校验、候选行与统一对照表：
  `.data/cache/panyue_agent_market_research_training_phrases/article_pit_first_100_model_comparison_v2/`
- 生产脚本：
  `exploration/build_professional_phrases.py`
- 候选与校验实现：
  `exploration/professional_phrases.py`
