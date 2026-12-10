# TEXT INTEGRITY AUDIT — agent_market_research_training v4.0.0

> 触发：三个 v4 Matrix 构建完成后，`tensor` 编译在首个真实窗口 fail closed
> （`正文/八段缺失: document_id=mac:article:000000000000656`）。
> 按研究员指示，先回 MAC 核查正文链条是否真实为空，再决定剔除或补齐。

> **【2026-08-06 修订 — 原 §1 结论被推翻】** 研究员确认此前多个会话已有部分解决
> 但未收尾（意见 6 中继完成）：训练期 9 篇图片型 Article
> (656/659/662/663/664/667/670/677/678) 存在**已逐页人工复核的视觉转录 enrichment**
> （`exploration_v0_58_0/corpus_enrichments/`，hash 绑定），属可补缺口，原结论
> 「没有可补的 matrix 缺口」不成立——这 9 篇的 raw 正文链虽空，但视觉转录恢复链
> 未被 v1 word matrix 装载（`research_document_pit.py` 曾以
> `article_body_html_enrichments={}` 排除）。最终处置：
>
> - **supplement=9**：word matrix v1→v1.1 按 allowlist 装载转录正文，Terra 对该
>   9 篇重清洗（corpus_semantics 1.2.0→1.2.1）；
> - **demote=168**：2022 年 167 篇调研纪要/业绩点评空壳 + 训练期
>   `mac:article:000000000000358` root_only 碎片，在 v4 投影层降为空行
>   （DROP_NOISE 等价）；
> - eligible 1701→1533。
>
> 处置清单（hash 自封）：`approvals/TEXT_INTEGRITY_DISPOSITION_v4.0.0.json`
> （content_sha256 `1eb096e651f01cebdf189a9f8b38e7f378babe909041be23fc1cbc21d7dd2ad0`）。
> 合同细节见 SPEC v4.2.0 §4.5。以下正文保留为当时的审计事实记录，其中 §1 的判定
> 结论以本修订块为准。

## 1. 结论（已被 2026-08-06 修订块推翻，保留原文）

**没有可补的 matrix 缺口。177 篇全部属于源头无有效正文，不是 Terra 投影或 matrix 构建丢失。**

1701 篇 `RESEARCH_ELIGIBLE` 中 177 篇缺 body 或缺八段摘要，回溯到 MAC 源身份表
`mac_cn_doc_research_word_pit_text` 后严格二分：

| 类 | 篇数 | raw 事实 | 判定 |
|---|---:|---|---|
| A `raw_empty` | 153 | `has_text=False`、`content_char_count=0`、`content_recovery_status=missing` | 正文链条真实为空 |
| B `root_only_stub` | 24 | `content_recovery_status=root_only`，中位 20 字符（最短 8，最长 797） | 有字但无研究正文 |

A 类的 `missing` 不是"没试过恢复"：`MacReportCorpusBuilder` 已依次尝试
`article_body_html_visual_transcription`、`article_parent_content_record`、
`structure_root_text_fallback`、`structure_root_children_fallback` 全部恢复路径，
仍无可训练文字，并已在构建审计里记为 `empty_document` warning。

B 类逐篇取样后确认，`root_only` 的那点文字是标题复述、目录索引、内部沟通语或图表页
标题，例如：

```text
[ 34字] mac:article:000000000000667 《探讨长期投资的回报来源》
        本篇报告试图回答的问题：当前时点基于长期视角买入，应该挑选什么品种。
[ 20字] mac:article:000000000015172 《中科软、泛微网络调研反馈20221110》
        中科软、泛微网络调研反馈20221110
[195字] mac:report:000000000010790 《地产全景跟踪》
        1. 拿地：土地均价及溢价率 / 1. 拿地：土地成交面积及出让金 / 2. 销售：推盘及去化 …
[797字] mac:article:000000000000358 《周度A股思考：探讨长期投资的回报来源(第93期)》
        又到打分时点，Q3市场极差，销售同事压力也极大。如果客户认为我们策略研究有意义，恳请一定打分支持…
```

Terra 的抽取式清洗（source-span keep/drop）把这些判为无实质研究内容，因此 body 为空。
换言之 B 类同样没有可供模型推理的正文，只是"空"的形式不同。

## 2. 影响面

| 类 | train_update (2017-01 ~ 2021-06) | unseen 2022 | 合计 |
|---|---:|---:|---:|
| A `raw_empty` | 1 | 152 | 153 |
| B `root_only_stub` | 9 | 15 | 24 |
| **合计** | **10** | **167** | **177** |

- 训练期仅 10 篇（首窗 `2016-07`~`2017-01` 仅 1 篇），对训练样本几乎无影响；
- 2022 只读推理期 167 篇，占该年 716 篇 eligible 的 23%，其中 161 篇 Topic 为
  `EQUITY_SECTOR_COMPANY`——这是 2022 年该库大量"调研反馈 / 业绩点评"类短记录的集中体现。

## 3. 待研究员确认（已于 2026-08-06 确认，见顶部修订块）

研究员未采纳「177 篇全部剔除」：其中 9 篇以视觉转录补齐（supplement），其余 168 篇
剔除（demote）。生效清单为 `approvals/TEXT_INTEGRITY_DISPOSITION_v4.0.0.json`。

原候选清单（含 document_id、发布日、Topic、raw 字符数、恢复状态、标题与正文摘录）：

- `TEXT_INTEGRITY_CANDIDATES_v4.0.0.json`
- `TEXT_INTEGRITY_CANDIDATES_v4.0.0.csv`

确认这 177 篇为损坏 / 空壳记录后，处理方式为：在 v4 Matrix 投影层把它们降为空行
（等价于不进模型轴、不进 loss、不进 backward），Topic Registry 与 held-out 分类结果
完全不动——`topic` scope 指纹不变，已冻结结果继续按血缘继承，无需重跑任何模型调用。
eligible 由 1701 降为 1524。

在研究员确认前，不修改 SPEC 参数、不缩短窗口、不放宽 tensor 的三通道合同。

## 4. 复核方式

```bash
.venv/bin/python3 - <<'PY'
import pandas as pd
from quant_core.matrix import MatrixAdapter
src = MatrixAdapter().get_matrix(
    "mac_cn_doc_research_word_pit_text",
    T=pd.Timestamp("2022-12-31 23:59:59.999999999"),
    keep_ann=True,
)
docs = src.index.get_level_values("document_id").astype(str)
hit = src[docs == "mac:article:000000000000656"]
print(hit[["has_text", "content_char_count", "content_recovery_status"]].to_string())
PY
```
