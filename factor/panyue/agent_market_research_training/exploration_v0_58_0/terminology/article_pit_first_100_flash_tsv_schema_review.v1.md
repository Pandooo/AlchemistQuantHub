# PIT 最早 100 篇 Article：DeepSeek-V4-Flash 窄 TSV Schema 稳定性

## 结论

`DeepSeek-V4-Flash` 在成功返回内容后，窄 TSV schema 稳定：20 个最终有效批次、
342 条候选全部满足 5 列协议。模型服务本身不稳定，首轮只有 12/20 批成功，
其余批次需要退避重跑；因此不能把“模型服务超时”和“schema 不合规”合并成一个
失败指标。

窄 schema 可以用于全量管线的候选提名层，但不能直接形成表达资产：

- 模型只返回 `document_id|surface_text|normalized_phrase|category|confidence`；
- 标题、发布时间、原文语境和解释由确定性程序或后续评价阶段补齐；
- 逐字绑定失败时只允许做可逆的引号形态纠偏，纠偏后保存 canonical 原文表面词；
- 普通概念误收仍然较多，必须保留独立评价门；
- 12/20 批触及 20 条上限，5 篇/批存在候选截断风险。

## 冻结口径

- 样本：canonical Article 按 `(publish_ts ASC, source_root_id ASC)` 排序的最早
  100 篇，与上一轮评价样本完全相同；
- 批次：20 批，每批连续 5 篇；
- 模型：`DeepSeek-V4-Flash`；
- 业务提示：`professional_phrase_candidates.tsv.v1`；
- 系统提示：`professional_phrase_candidates.tsv.system.v1`；
- 工具：`qodercli` 非交互模式、禁用工具、无会话持久化；
- 单批上限：20 条。

## 结果

| 指标 | 结果 |
|---|---:|
| 首轮 provider 成功 | 12/20，60.00% |
| 首轮成功输出的纯 schema 合规 | 12/12，100.00% |
| 首轮成功耗时中位数 | 137.439 秒 |
| 最终覆盖（含重跑） | 20/20，100.00% |
| 首轮即成功 / 第一次重跑 / 第二次重跑 | 12 / 6 / 2 批 |
| 最终候选行 | 342 |
| 5 列结构合规 | 342/342，100.00% |
| 原文逐字命中 | 337/342，98.54% |
| 可逆引号纠偏 | 5/342，1.46% |
| 纠偏后原文绑定 | 342/342，100.00% |
| 触及 20 条上限 | 12/20 批 |
| 对上一轮 97 条 accepted 资产的严格归一词召回 | 69/97，71.13% |
| 忽略标点后的归一词召回 | 70/97，72.16% |

5 条原文绑定纠偏均为引号差异：

| 模型表面词 | canonical 原文表面词 |
|---|---|
| `"深V"` | `“深V”` |
| `假的"深V"` | `假的“深V”` |
| `"真龙"` | `“真龙”` |
| `方向靠研究，路径靠"预案"` | `方向靠研究，路径靠“预案”` |
| `MSCI大考` | `MSCI“大考”` |

## 解释

富 JSON 的主要 schema 风险来自模型同时生成长语境、解释和引号转义。改成窄 TSV
后，这类序列化错误消失，说明“宽提名、窄输出、确定性装配”是正确方向。

但本轮不能据此认定 Flash 已经适合直接跑全量：

1. 首轮 provider 可用率只有 60%，全量任务必须按批次保存 checkpoint，并按
   provider timeout → 退避重跑 → 单路重跑的顺序恢复；
2. 60% 的批次触及候选上限，且对上一轮 accepted 资产只召回约 72%，下一轮应
   测试 3 篇/批或自适应拆批；
3. schema 合规只证明输出可解析，不证明候选值得进入表达资产。普通金融概念、
   临时判断和过长句仍要由独立类型评价器淘汰。

## 产物

- 提示词：
  `exploration/prompts/professional_phrase_candidates.tsv.v1.txt`
- 系统提示：
  `exploration/prompts/professional_phrase_candidates.tsv.system.v1.txt`
- 确定性结果：
  `.data/cache/panyue_agent_market_research_training_phrases/article_pit_first_100_flash_tsv_schema_v1/`

