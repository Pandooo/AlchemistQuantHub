# Agent 市场研究训练探索脚本（冻结 v0.58.0）

> **归档状态**: `read_only_history`
>
> **归档清单**: `ARCHIVE_MANIFEST.json`
>
> **当前实现**: `../exploration/`
>
> 本目录于 2026-07-31 从原 `exploration/` 整体移动封存。v1 运行时代码不得
> import 本目录；下文命令只用于复核 v0 数据血缘、旧实验和历史报告，不代表
> 当前训练协议。

本目录不连接 Oracle，也不读取 `.data/raw`。自 SPEC v0.32.0 起，训练主链只
消费 `.data/matrix/mac_cn_doc_article_pit_text`；canonical MAC cache 继续供
Web 回放、关系审计和历史视觉 benchmark 使用，不再作为训练正文事实源。

图片、OCR、视觉转录和静态资产已经退出训练、检索、FeaturePack 与 memory
主链。下文保留的视觉命令均是历史实验回放，不代表当前生产训练路线。

## 流程

```text
build_mac_report_corpus.py
  → 完整 MAC raw 支持行
  → Article v1/v2/v3 存储协议回放 / V_PUBLISH_TIME PIT排序
  → Topic/Topic_Item 分类勾稽 / Topic+版本号缺失标题恢复
  → linyaheng 排除 / 显式血缘正文复原
  → matrix/mac/article_text_pit.py
  → mac_cn_doc_article_pit_text
     (ann_date=biz_date=Article.V_PUBLISH_TIME；
      document_id为第三层行身份；一行一篇；允许同刻多篇)
  → build_training_features.py
  → OriginalDocument / source span / retrieval chunk
  → codex gpt-5.6-sol/xhigh ReportFeaturePack
  → Evidence / CausalEdge / CausalChain / Conflict / Conclusion / split
```

历史图片回放仍可在 `corpus_enrichments/` 放置逐页人工复核的
`mac_article_<id>.html` 与同名 JSON manifest。构建器会严格校验
Article ID、源 Text ID、完整有序图片 URL 列表、图片数量和 HTML
SHA256 后，才把正文写入派生 `article.body_html`；原始图片 HTML
继续保留，不修改 Oracle raw。图片正文补全不调用 qodercli，也不触发
训练标签，也不会进入 `mac_cn_doc_article_pit_text`。

## Article 文本 PIT matrix

构建入口：

```bash
.venv/bin/python3 -m quant_core.matrix build \
  mac_cn_doc_article_pit_text --force
```

读取入口必须保留完整 PIT 历史：

```python
from quant_core.matrix import MatrixAdapter

articles = MatrixAdapter().get_matrix(
    "mac_cn_doc_article_pit_text",
    T="2025-12-31 23:59:59",
    keep_ann=True,
)
```

不得省略 `keep_ann=True`：matrix 索引是
`MultiIndex(ann_date,biz_date,document_id)`，同刻 Article 共享前两层但完整
三层索引唯一。对这种带额外行身份层的 PIT 长表，默认读取会 fail closed，避免
静默折叠文档。基础 matrix 保留空正文并用
`has_text/is_text_trainable` 标记，不应用 80-token、年份或报告类型等研究阈值。
如果修复的是历史正文，必须全量 `build --force`；日常增量只适合新增发布文档。

2020 年前 `tangxiaodong` 图片型报告的批量审计固定使用
`Article.V_PUBLISH_TIME < 2020-01-01`、根正文不超过 100 字、源 Text
有序图片不少于 20 页三个条件。全量 659 篇历史 Article/Report 中命中
21 篇；6 篇此前已完成视觉正文，新增的 Article
657/659/660/663/664/665/666/667/668/669/670/672/673/677/678 共
15 篇、775 页已按同一 enrichment 协议补齐。正文是逐页 OCR 后的语义
重建，不是 OCR 原文堆叠；每篇 manifest 继续保存完整 URL 页序、OCR
页数、PIT 复核状态和 HTML SHA256。

静态图片与 Oracle raw 使用独立搬运链。清单默认只保留 canonical 报告实际引用
的图片，不搬未引用的历史封面或 Office/PDF 附件。先运行
`build_mac_report_corpus.py` 生成
`.data/cache/panyue_corpus_agent_market_research_training_mac/static_asset_inventory.parquet`，
再把该清单和 canonical `mac_static_export.py` 一起放入授权内网执行：

```bash
python3 mac_static_export.py export \
  --inventory ./static_asset_inventory.parquet \
  --work-dir ./mac_static_work \
  --output-dir ./mac_static_packages
```

脚本以 SQLite 记录下载状态，可原目录续跑；`.png` 优先尝试同键 `.svg`。
默认包保存二进制，若内网流程要求 Base64，可附加 `--include-base64`。下载包
回传后用 `mkt_import.py ... --prefix mac_static_export` 校验并安装，Web
只通过静态 alias 白名单和受控 API 回放，不直接请求内网 URL。

若旧静态导出任务仍在运行，不要覆盖其脚本、inventory 或工作目录，也不要直接
全量启动新清单。把更新后的脚本另存为 `mac_static_export_v2.py`，新清单另存
为 `static_asset_inventory_v2.parquet`；原 `static_asset_inventory.parquet`
继续供旧任务使用，并作为 canonical `request_id` 排除集合：

```bash
# 第一步只审计，不下载；当前数据预期为 internal 25,605、重叠 25,492、
# 净新增 113。若远端旧清单不同，以命令实际打印值为准。
python3 mac_static_export_v2.py export \
  --inventory ./static_asset_inventory_v2.parquet \
  --exclude-inventory ./static_asset_inventory.parquet \
  --work-dir ./mac_static_work_v2_delta \
  --output-dir ./mac_static_packages_v2_delta \
  --source-scope internal \
  --plan-only

# 核对后去掉 --plan-only，下载的只会是新清单减旧清单
python3 mac_static_export_v2.py export \
  --inventory ./static_asset_inventory_v2.parquet \
  --exclude-inventory ./static_asset_inventory.parquet \
  --work-dir ./mac_static_work_v2_delta \
  --output-dir ./mac_static_packages_v2_delta \
  --source-scope internal
```

`--exclude-inventory` 可重复传入多份旧清单，排除在状态库初始化和网络请求之前
完成；审计结果同时持久化到新工作目录的 `selection_audit.json`。

公网图片可在本机先行处理，且不会初始化或访问任何内网 locator：

```bash
.venv/bin/python3 agent/skills/data/mkt/scripts/mac_static_export.py export \
  --inventory .data/cache/panyue_corpus_agent_market_research_training_mac/static_asset_inventory.parquet \
  --work-dir .data/cache/panyue_corpus_agent_market_research_training_mac/external_static_work \
  --output-dir .data/cache/panyue_corpus_agent_market_research_training_mac/external_static_packages \
  --source-scope external \
  --include-external \
  --include-base64
```

本轮公网清单7,138项，成功安装7,095项到 `.data/static/http/`；Base64
兼容载荷保存到 `.data/static/base64/`。37个FlowUs过期签名、5个飞书失效
异步码和1个有道500保留为失败审计，不以占位图冒充原图。

正式训练语义调用统一走 `codex exec`。每次调用使用隔离临时 cwd、
`--ephemeral --sandbox read-only --json --output-last-message`，完整业务输入
通过 stdin 内联；事件流出现真实 command/file/tool item 时 fail closed。模型
不能直接写 cache，所有结果由确定性解析器校验后通过 `CacheWriter` 落盘。

自 SPEC v0.56.0 起，训练主链默认协议固定为
`gpt-5.6-sol / model_reasoning_effort=xhigh`。报告生成、target/answer 分段
抽取、训练 memory 提炼、semantic judge 以及 no-memory/memory 两臂都必须在
manifest 中保存执行器、模型和推理强度。命令行省略相关参数也会解析到该协议；
正式运行仍建议显式传入。K3与更早隐式默认模型 cache 只保留为协议试运行，
不能与 Codex 结果交叉比较。

生成报告的一次性八段抽取容易因长 JSON 截断，target 与 answer 两侧统一改用
`build_segmented_extraction.py` 按 `1/2/3 → 5 → 4 → 6 → 7/8` 依赖图分段，
每段独立 checkpoint，八段全通过后才确定性合并。Codex 输入必须同时内联
`prompts/report_feature_section.system.v2.txt`；该系统提示把模型固定为
非交互抽取器，防止 repair 阶段把附件中的“上游 JSON/错误”误解为需要通过
Read/Bash 另行访问的文件。完整输入通过 stdin 直接内联，不再使用只暴露临时
路径、依赖默认 Agent 读文件的 `--attachment` 协议。
第5/6/7/8段仍读取完整带span原文，但上游sections只传
`section_upstream_catalog.v2`确定性语义与ID目录，避免把相同source span和引用
数组重复塞入长上下文；引用校验继续针对内存中的完整上游结果执行。

目标报告必须从既有 Article PIT 特征 cache 读取同一份
OriginalDocument/source span，保留原 `document_id`，并写入独立 target cache：

```bash
.venv/bin/python3 \
  factor/panyue/agent_market_research_training/exploration/build_segmented_extraction.py \
  --source-feature-root .data/cache/panyue_corpus_agent_market_research_training_features \
  --source-document-id mac:article:000000000017402 \
  --llm-model gpt-5.6-sol \
  --llm-reasoning-effort xhigh
```

评价器默认读取这份同协议 target cache；旧的一次性目标 FeaturePack 只保留为
历史抽取证据，不再作为本轮评分目标。

两臂 FeaturePack 全部有效后，用独立 Codex Sol xhigh 会话执行结构语义评价：

```bash
.venv/bin/python3 \
  factor/panyue/agent_market_research_training/exploration/build_semantic_evaluation.py \
  --judge-model gpt-5.6-sol \
  --judge-reasoning-effort xhigh
```

评价器只让模型判断 Evidence/Edge/Chain/Condition/Conflict 候选对的0–4离散
子分；char-TFIDF只负责候选召回，Hungarian一对一配对、F2/F1和最终
`30% logic + 50% conflict + 20% data` 均由确定性程序计算。首轮目标标签仍是
机器FeaturePack，ScoreCard必须保留`machine_proxy_uncalibrated`状态。
数值、日期和方向性EvidenceItem还必须在其answer source span前后40 token内
命中generation manifest允许的`[chunk_id]`；否则该EvidenceItem在配对前封锁为
0分并写入`groundedness_audit.parquet`，不能靠引用生成文本自身获得grounded分。

首轮正式训练与冻结验证已经完成，结论见
`MEMORY_VALIDATION_REPORT.md`。2021 keyword误差被确定性编译为64张ErrorCard，
Codex压缩为7条L1；冻结2023消融中，L1使`S_data +0.03783`、
`S_logic +0.01817`，但`S_conflict -0.06587`、`S_total -0.01992`，
因此bundle判定`failed_to_improve`。7条memory全部保持L1，不晋级、不按本次
bundle结果修改单条半衰或计数，也不允许读取2023误差后改写并重跑同一目标。

对应入口：

```bash
.venv/bin/python3 \
  factor/panyue/agent_market_research_training/exploration/build_training_memory.py \
  --evaluation-root \
  .data/cache/panyue_agent_market_research_training_r1_train_2021_codex_sol_xhigh_semantic_evaluation_v2 \
  --llm-model gpt-5.6-sol \
  --llm-reasoning-effort xhigh

.venv/bin/python3 \
  factor/panyue/agent_market_research_training/exploration/build_memory_validation_generation.py \
  --retrieval-root \
  .data/cache/panyue_agent_market_research_training_r1_keyword_baseline \
  --memory-root \
  .data/cache/panyue_agent_market_research_training_r1_train_2021_codex_sol_xhigh_l1_memory_v1

.venv/bin/python3 \
  factor/panyue/agent_market_research_training/exploration/build_memory_validation_summary.py
```

专业表达摘录使用独立提示
`prompts/professional_phrase_extract.v1.txt`。首轮只读取
`Article.V_ID=3..20` 的18篇 resolved canonical Article，通过
`qodercli -m GLM-5.2` 生成语义候选，再由确定性步骤逐字验证短语、最短充分
语境与 `document_id/title/publish_ts/content_hash` 绑定。审阅稿位于
`terminology/article_v_id_le_20_phrase_review.v1.md`。该支线不生成
ReportFeaturePack、不写训练 memory，也不解除机器标注暂停。

扩大到 PIT 最早100篇 Article 后，提名器改用
`DeepSeek-V4-Flash`，并必须同时加载
`prompts/professional_phrase_extract.deepseek_v4_flash.system.v1.txt` 防止模型
把抽取任务再次委派给命令。报告按 PIT 连续每5篇一批；Flash 输出高召回候选
JSON，`GLM-5.2` 只用窄 TSV 做专名/表达/行话概念的类型化裁决，确定性代码负责
证据绑定、语境重建和最终落表。摘要见
`terminology/article_pit_first_100_phrase_review.v1.md`，完整结果位于
`.data/cache/panyue_agent_market_research_training_phrases/article_pit_first_100_v1/`。

Flash 的富 JSON schema 之后又以相同 100 篇、相同 20 个五篇批次测试了窄 TSV
协议。候选模型只返回
`document_id|surface_text|normalized_phrase|category|confidence`，其余字段由
确定性代码装配。成功返回的 12/12 个首轮批次、最终 342/342 行均满足 5 列协议；
5 条引号差异从 canonical 原文可逆恢复后，原文绑定为 342/342。模型服务首轮只有
12/20 批成功，其余批次通过退避重跑恢复；12/20 批触及 20 条候选上限，因此
全量方案仍需比较缩小批次与其他模型。完整测试见
`terminology/article_pit_first_100_flash_tsv_schema_review.v1.md`，产物位于
`.data/cache/panyue_agent_market_research_training_phrases/article_pit_first_100_flash_tsv_schema_v1/`。

TSV v2 继续在相同 PIT 最早100篇比较 `GLM-5.2`、`DeepSeek-V4-Pro`、
`Kimi-K3` 和 `DeepSeek-V4-Flash`。Kimi 首轮业务schema为20/20，属于schema
最稳模型；Flash初始首轮为15/20，但确定性逐行纠偏与递归拆批后有效叶子26/26，
并以73/97的既有资产召回高于Kimi的67/97。生产路由因此采用Flash主提名、
两次失败后Kimi接管。前100篇曾用GLM完成评价，仅作为历史提示实验；最终全量
资产按用户决定改为Kimi统一评价和说明。完整对照见
`terminology/article_pit_first_100_phrase_model_comparison.v2.md`，可审计原始响应
与指标位于
`.data/cache/panyue_agent_market_research_training_phrases/article_pit_first_100_model_comparison_v2/`。

全量候选抽取使用可续跑checkpoint；不加`--force`时复用输入、模型和prompt hash
一致的有效批次：

```bash
.venv/bin/python3 \
  factor/panyue/agent_market_research_training/exploration/build_professional_phrases.py \
  --model DeepSeek-V4-Flash \
  --fallback-model Kimi-K3 \
  --workers 4 \
  --fallback-workers 3 \
  --provider-attempts 2 \
  --schema-attempts 2 \
  --fallback-provider-attempts 2 \
  --fallback-schema-attempts 1 \
  --max-unit-chars 8000 \
  --batch-documents 5 \
  --batch-chars 24000 \
  --candidate-limit 30
```

`DeepSeek-V4-Flash` 的生产并发固定为4。全量运行至127个有效checkpoint后曾以
同一输入和prompt从checkpoint试升至8路；首个观察窗新增8批为0/8有效，随后
最多同时出现14个provider failed checkpoint，错误均为首个payload等待60秒
超时。恢复4路后失败checkpoint会按相同batch ID原位重跑，至147个有效
checkpoint时已全部恢复为0失败。该实验没有拿到模型业务响应，不计入schema
合规率；未重新做服务容量验证前不得把`--workers`提高到4以上。

全量候选完成后，先用前100篇已通过词形做当前运行范围内的逐字回扫，再统一评价。
seed只增加候选与证据，不继承历史裁决：

```bash
.venv/bin/python3 \
  factor/panyue/agent_market_research_training/exploration/augment_professional_phrase_candidates.py

.venv/bin/python3 \
  factor/panyue/agent_market_research_training/exploration/build_professional_phrase_assets.py \
  --model Kimi-K3 \
  --workers 3 \
  --timeout 450 \
  --provider-attempts 1 \
  --schema-attempts 2 \
  --evaluation-batch-size 40 \
  --description-batch-size 30
```

资产管线存在`candidate_occurrence_augmented.parquet`时优先消费该表，否则回退
`candidate_occurrence.parquet`。前100篇实测seed新增207个未重复occurrence，
432→639、词组379→403，并恢复既有97/97词形；该结果只用于验证seed机制。

全量运行共盘点6,983篇canonical文档，其中4,835篇具备正文并进入抽取、2,148篇
保留为`missing_content`。Flash主提名、Kimi三进程接管和递归拆批形成1,120个
有效叶子批、17,276条基础occurrence；165个触顶父/中间批只留审计，失败叶子与
未解触顶批均为0。97个旧accepted词形只作为surface seed逐字回扫，不继承裁决；
新增2,047条不重复occurrence后，统一候选为19,323条、9,766组。

最终评价、分类和释义全部使用Kimi-K3三进程，不再使用GLM-5.2。245/245个评价
批和151/151个说明批均通过schema与逐ID覆盖校验，形成：

- accepted 2,645：jargon 1,507、expression 690、alias 448；
- borderline 1,876：jargon 599、expression 1,064、alias 213；
- rejected 5,245。

全部19,323条occurrence按字符偏移逐字回到canonical正文；9,766个phrase_id在
group/evaluation/asset三表一一对应。accepted/borderline的含义、适用和禁用
语境完整，rejected说明字段为空但保留淘汰理由与证据。旧97个seed经Kimi重评后
有7个被拒绝，确认seed不是白名单。

最终产物位于
`.data/cache/panyue_agent_market_research_training_phrases/`。Web只读审阅页为
`/data/professional-phrases`，可按accepted/borderline/rejected、类型、支持强度
和关键词筛选，并查看逐篇PIT原文证据与根document_id。

DeepSeek-OCR-2 仅用于 SPEC.5.1.8 的图片客观信息 benchmark，不属于上面的
FeaturePack 语义标注，也不写回 canonical 正文。模型权重与 Python 3.12 runtime
保存在独立 `.data/cache`；Apple Silicon 运行时由脚本生成带补丁 manifest 的
MPS 代码镜像，官方权重保持不变：

```bash
.data/cache/panyue_agent_market_research_training_deepseek_ocr2/runtime/bin/python \
  factor/panyue/agent_market_research_training/exploration/benchmark_report_ocr.py \
  --sample-id A5_P1 \
  --prompt-mode free
```

当前同图实测结论见
[`OCR_BENCHMARK_REPORT.md`](./OCR_BENCHMARK_REPORT.md)：CPU结果有效，MPS结果
不可用，官方CUDA后端待补测。

SPEC v0.26.0 将互证范围扩展到 canonical Article 根ID≤20的全部图片引用。
`benchmark_ocr_fusion.py` 按正文页序建立出现清单，对相同文件SHA256只推理一次，
再把 Apple Vision / OCR-2 / 融合结果回填到每个 Article 页序。主实验只使用
OCR-2 官方 `Free OCR`，不重复运行 Markdown 版面提示；融合输出
`consensus / apple_only / ocr2_only / numeric_conflict /
directional_conflict / unavailable`，模型并集只表示候选召回上界，不表示真实
命中率。

```bash
# 1. 冻结 Article≤20 图片出现清单和哈希去重清单
.venv/bin/python3 \
  factor/panyue/agent_market_research_training/exploration/benchmark_ocr_fusion.py \
  prepare

# 2. 低成本 Apple Vision 全量基线
.venv/bin/python3 \
  factor/panyue/agent_market_research_training/exploration/benchmark_ocr_fusion.py \
  apple

# 3. DeepSeek-OCR-2 CPU 逐图断点续跑
.data/cache/panyue_agent_market_research_training_deepseek_ocr2/runtime/bin/python \
  factor/panyue/agent_market_research_training/exploration/benchmark_ocr_fusion.py \
  ocr2 --device cpu --max-new-tokens 1024

# 4. 确定性互证、冲突标记和人工裁定模板
.venv/bin/python3 \
  factor/panyue/agent_market_research_training/exploration/benchmark_ocr_fusion.py \
  fuse
```

本轮所有 checkpoint 位于
`.data/cache/panyue_agent_market_research_training_ocr_fusion_id_le_20/`，不写回
canonical 正文、FeaturePack 或训练标签。

全量结论见
[`OCR_FUSION_ID_LE_20_REPORT.md`](./OCR_FUSION_ID_LE_20_REPORT.md)：
62张唯一图片均完成双引擎推理；18页人工裁定中7页获得真实召回增益，11页同时
引入需看图排除的新错误。生产只采用“Apple全量首层 + 困难页OCR-2条件路由 +
数字/方向冲突门”，不采用全量自动并集。

SPEC v0.29.3 又在相同18页固定裁定集上测试了 qodercli 的 `GLM-5.2` 与
`Cantus`，两者均使用 `--reasoning-effort max` 和同一份纯客观信息 JSON
提示。为避免大PNG只传入路径而没有注入像素，最终附件协议固定为等比例
`jpeg_q90_max1300.v1`；原始PNG及其SHA256仍是人工裁定事实源。

```bash
.venv/bin/python3 \
  factor/panyue/agent_market_research_training/exploration/benchmark_qoder_vision.py \
  --models GLM-5.2 Cantus \
  --workers 2
```

完整结果见
[`QODER_VISION_BENCHMARK_REPORT.md`](./QODER_VISION_BENCHMARK_REPORT.md) 和
`QODER_VISION_ADJUDICATION.json`。Cantus可用页17/18，17个有视觉结果的页面
中1页出现实质性方向字段错误；GLM-5.2可用页13/18、实质性幻觉0，但主要通过
主动留空降低风险。该生产候选已被SPEC v0.31.0的实际账单成本决策废止；
GLM/Cantus只保留为历史能力与附件协议证据，不进入生产路由。

SPEC v0.31.1 将生产实验收敛为 Apple Vision 全量首层与本地OCR-2条件裁剪。
`benchmark_ocr_core_route.py` 复用固定18页Apple observation，只识别正文、
页面类型、图例和表格内容；坐标轴、曲线、趋势、解释、来源和页脚不参与核心
评分。脚本按大型数值表、图例缺口、低置信标题及确定性词形/数字异常触发，
并用Apple bounding box生成局部合成图：

```bash
# 1. 生成页面分类、路由计划和裁剪图
.venv/bin/python3 \
  factor/panyue/agent_market_research_training/exploration/benchmark_ocr_core_route.py

# 2. 只对10张困难裁剪图运行本地OCR-2
.data/cache/panyue_agent_market_research_training_deepseek_ocr2/runtime/bin/python \
  factor/panyue/agent_market_research_training/exploration/benchmark_report_ocr.py \
  --sample-manifest \
  .data/cache/panyue_agent_market_research_training_ocr_core_route/crop_samples.json \
  --output-root \
  .data/cache/panyue_agent_market_research_training_ocr_core_route/ocr2 \
  --prompt-mode free \
  --device cpu \
  --max-new-tokens 2048
```

实测页面类型18/18正确，10页路由OCR-2、8页Apple直接通过；总耗时729.13秒，
较旧全页双引擎1733.95秒降低57.95%。OCR-2在10/10困难页提供真增益，但整段
核心输出仅4/10可直接使用。因此生产只允许以Apple字段为锚的token/字段纠错、
图例补充和大表行/单元格取并集，禁止整页、整段或整表替换。完整结果见
[`OCR_CORE_ROUTE_REPORT.md`](./OCR_CORE_ROUTE_REPORT.md) 与
`OCR_CORE_ROUTE_ADJUDICATION.json`。

SPEC v0.31.3 又用完全相同的10张裁剪PNG测试了
`Qwen3.8-Max-Preview --reasoning-effort max`。输入不转码、不加入Apple/OCR-2
文字，模型只允许返回页面类型、标题/正文、图例和表格：

```bash
.venv/bin/python3 \
  factor/panyue/agent_market_research_training/exploration/benchmark_qoder_vision.py \
  --models Qwen3.8-Max-Preview \
  --sample-manifest \
  .data/cache/panyue_agent_market_research_training_ocr_core_route/crop_samples.json \
  --output-root \
  .data/cache/panyue_agent_market_research_training_qwen_core_route \
  --prompt-path \
  factor/panyue/agent_market_research_training/exploration/prompts/objective_image_core_extract.v1.txt \
  --schema-mode core \
  --input-protocol direct \
  --prompt-version objective_image_core_extract.v1 \
  --workers 1
```

首轮8/10成功，两页各一次网络失败重试后才取得10/10合法JSON。完整原图裁定
只有5/10页有真增益、4/10页新增实质错误、8/10页有核心遗漏，整页安全仅1/10；
A05/A11/A16生成了与原图完全无关的成套内容。含失败与重试的Apple+Qwen耗时
942.83秒，比Apple+裁剪OCR-2慢29.31%。因此Qwen不进入默认或自动升级生产
路由。完整结果见
[`QWEN_CORE_ROUTE_REPORT.md`](./QWEN_CORE_ROUTE_REPORT.md) 与
`QWEN_CORE_ROUTE_ADJUDICATION.json`。

SPEC v0.31.7 最后以相同10张裁剪PNG测试项目内普通Codex Agent：
`gpt-5.6-luna`，显式使用
`-c model_reasoning_effort=low`，保留AQH项目AGENTS/hooks，但固定read-only、
ephemeral、单worker和JSON Schema。模型只收到裁剪图与客观字段提示；事件流中
真实command/file/tool item会判为上下文污染，传输层error只计可靠性事件。

```bash
.venv/bin/python3 \
  factor/panyue/agent_market_research_training/exploration/benchmark_codex_vision.py
```

首轮9/10成功，A06网络失败后以完全相同输入定向重试成功；最终10页均schema
合法且没有工具污染。完整原图裁定为真增益10/10、实质错误3/10、核心遗漏
4/10、整页安全4/10、Apple锚定字段级可用10/10。该结果没有超过OCR-2：
后者对应为10/10、2/10、4/10、4/10、10/10。计入A06失败后，
Apple+Luna实际耗时1241.35秒，比Apple+OCR-2慢70.25%；成功记录usage下限为
input 266,258、cached input 25,344、output 6,209、reasoning output 2,379
tokens。因此Luna不进入生产二阶段或自动回退。完整结果见
[`CODEX_LUNA_CORE_ROUTE_REPORT.md`](./CODEX_LUNA_CORE_ROUTE_REPORT.md) 与
`CODEX_LUNA_CORE_ROUTE_ADJUDICATION.json`。

## Article PIT 文本与专业短语特征流水线

先只验证确定性数据阶段：

```bash
.venv/bin/python3 \
  factor/panyue/agent_market_research_training/exploration/build_training_features.py \
  --skip-llm
```

完整运行（默认会调用 Qoder）：

```bash
.venv/bin/python3 \
  factor/panyue/agent_market_research_training/exploration/build_training_features.py \
  --qoder-workers 4 \
  --llm-model gpt-5.6-sol \
  --llm-reasoning-effort xhigh
```

自 SPEC v0.36.0 起，脚本不再接受旧 canonical cache 作为训练输入。默认通过
`MatrixAdapter` 在 `T=2025-12-31 23:59:59.999999999`、
`keep_ann=True` 下读取 Article matrix；可用 `--matrix-as-of` 显式冻结其他
截面。专业短语同时从既有资产 cache 读取，但每条 occurrence 必须重新逐字命中
当前 matrix 的 `content_text`，不能沿用旧 Web/canonical 正文。

短语输出分为：

- `phrase_occurrences_pit.parquet`：逐字 Article 证据；目标报告自身命中只用于
  标签/评价，历史检索必须严格满足 `publish_ts < target_publish_ts`；
- `phrase_assets_pit.parquet`：只有全部源 occurrence 都已锚定原生 Article，
  且 `available_after_ts < target_publish_ts` 时，accepted/borderline 的词义与
  使用边界才可暴露；
- `phrase_projection_audit.parquet`：PPT、截面外记录、视觉正文专有词和
  incomplete asset 的隔离原因。

默认先对全量语料执行 prepare，再从 2016–2025 的合格 canonical 文档中按
`stratified_label_sample.v1` 确定性选择 100 篇机器预标；其他文档保持
`pending`。只有明确进行后续全量机器预标实验时才使用 `--label-all`。

用独立输出目录做小样本 smoke：

```bash
.venv/bin/python3 \
  factor/panyue/agent_market_research_training/exploration/build_training_features.py \
  --max-documents 1 \
  --output-root /tmp/aqh_agent_training_feature_smoke
```

正常续跑不需要附加参数：相同
`document_hash + prompt_version + extractor_version` 的合法 FeaturePack 会复用，
selected 的 failed/pending 会重试，未入选 pending 不调用 Qoder。`--force`
才会重标所选文档。为防止全量 cache 被缩成子集，`--max-documents` 或
`--document-id` 不能覆盖已有全量输出；小样本必须使用新的 `--output-root`。

关键输出除八段扁平特征表外，还包括：

- `label_sample_manifest.parquet`：100篇分层选择依据与顺序；
- `phrase_occurrences_pit.parquet`：原生 Article 逐字术语证据；
- `phrase_assets_pit.parquet`：带最晚源证据时点和 fail-closed 门的术语资产；
- `phrase_projection_audit.parquet`：旧资产向 matrix 投影的逐项审计；
- `feature_replay_index.parquet`：Web 列表轻量索引；
- `feature_build_summary.parquet`：最近一次构建和标签进度摘要。

2026-07-29 的 2025 年末全量确定性快照为：5,517 篇 Article、383,543 个
20-token span、22,362 个结构 chunk；19,323 条旧 occurrence 中 16,387 条可
逐字锚定原生 Article，去重后为 16,386 个位置证据。9,766 个全语料资产中
3,566 个 accepted/borderline 满足全部源证据原生门，其中 2,004 个 accepted
可进入后续冷启动候选；142 条只存在于旧视觉正文的 occurrence 已隔离。

## 质量边界

- exact duplicate 形成确定性簇；SimHash 只标记近重复候选，不自动删除。
- 缺发布时间、短/空正文、解码问题和未解析关系均进入 audit，不静默丢弃。
- 图片、Chart、OCR 和视觉转录在 Article matrix schema 与本特征 cache 中均为
  零进入；旧视觉资产只供 Web 回放和历史 benchmark。
- Qoder 输出属于机器预标；经过分层抽样和人工 adjudication 后才能成为 gold。
