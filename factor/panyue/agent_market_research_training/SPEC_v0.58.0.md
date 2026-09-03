# SPEC — agent_market_research_training（历史 v0.58.0）

> 历史版本：本文件已冻结，仅供审计与数据血缘参考。当前研究协议见
> [[SPEC|SPEC v1.0.0 随机上下文网络]]；本文件中的 memory、半衰、L1/L2/L3、
> Codex 主模型与旧消融结论不得进入 v1 实验。

> **用途**: 将 AQH Agent 的“专业能力提升”转化为可复现、可度量、可滚动验证的非权重训练研究计划。
>
> **研究态声明**: 本项目当前是 `factor/` 下的研究容器，不是可交易因子。`factor.py`、FactorRunner、因子回测和 standard 入库均被 construct gate 阻断；只有未来明确“输入 → 数值型截面信号 → 交易含义”并先升级本 SPEC，才允许进入 construct。
>
> **BaseFactor 兼容注册字段（用于 StateIndex 识别研究项目，不代表已有 BaseFactor）**:
> - **factor_code**: `AGENT_MARKET_RESEARCH_TRAINING`
> - **factor_name**: `A股市场研究Agent非权重训练`
> - **author**: `panyue`
> - **version**: `0.58.0`
> - **category**: `other`
> - **market**: `CN_STOCK`
> - **frequency**: `D`
> - **description**: `通过历史A股报告、PIT检索、结构化loss与可衰减memory，提高固定底模的市场研究和因子研究能力`
>
> **SPEC 独有字段**:
> - **来源类型**: `self_built`
> - **来源报告**: `近十年A股市场回顾、研究专题、季度展望、年度展望等历史报告`
> - **文献ID**: `—`
> - **因子族**: `agent_research_training`
> - **风格预分类**: `research_infrastructure`
> - **架构路径**: `multi_stage`
> - **architecture_path**: `multi_stage`
> - **架构依据**: `MAC按更新时间分区/增量合并 → Article三代原生文本协议回放(v1 Component/App8/Text；v2 Component/App3/Article递归；v3 BodyID/Text) → Topic/Topic_Item分类勾稽与缺失标题恢复 → 正式根筛选/噪音剔除 → mac_cn_doc_article_pit_text(ann_date=biz_date=Article.V_PUBLISH_TIME，document_id为第三层行身份，一行一篇、允许同刻多文档) → 确定性清洗/切片 → 专业短语候选摘录/逐字证据绑定/语境门控检索 → 100篇分层Qoder八段预标与断点续跑 → 特征表展开与Web审计 → PIT检索 → 报告生成 → 三分量loss → memory更新 → 年度walk-forward；图片、OCR与视觉转录仅保留为Web回放和历史实验资产，不进入训练、检索、FeaturePack或memory主链`
> - **研究状态**: `research_only`
> - **construct_gate**: `blocked_until_quantitative_factor_output_is_defined_and_spec_approved`

## 1 来源

### 1.1 原始问题

AQH Agent 已经能够完成“研究报告 → 因子”和“研究员想法 → 策略”的初次构建，但脱离用户逐步指引后，尚不能稳定完成因子升级、路线分叉、失败归因和持续迭代。问题不是单纯缺少更多提示词，而是缺少一套可学习、可检索、可验证和可遗忘的外部认知系统。

本项目研究固定底模的非权重后训练：

1. 把研究员认可的历史报告转化为可检索的语料、特征与评测标签。
2. 用历史时点重建问题，在严格的 PIT 边界内让 Agent 独立生成报告。
3. 将生成报告与同一时点的目标报告压缩到同一结构后，计算可解释 loss。
4. 将稳定、可泛化的纠偏经验沉淀为训练 memory；将生产反馈沉淀为实时 memory。
5. 通过年度 walk-forward 训练和日常生产反馈，持续减少重复错误。
6. 在训练机制稳定后，将同样的方法扩展到因子研究的多分支 workflow。

### 1.2 用户已确认的设计决策

- 记忆不能依赖先验内容分类；内容标签和关系必须在抽取后形成。
- 所有 memory 使用同一 schema、排序、半衰、刷新和降级规则，不存在永久固定或特权记忆。
- `L1/L2/L3` 是生命周期状态而不是内容类别：
  - `L1`: 从样本、错误或反馈中提炼出的候选经验。
  - `L2`: 等待跨样本验证的晋级池。
  - `L3`: 通过验证、允许进入冷启动上下文的 active set。
- 晋级和降级由稳定算法完成，不要求用户逐条参与。
- AGENTS.md 的系统约束仍由确定性审计器直接执行；若确认发生 P0–P14 同级硬约束事件，可让该事件对应的经验绕过 L2 进入 L3，但它进入 L3 后仍和所有 memory 一样衰减、刷新和降级，不永久固定。
- 不在本阶段构建新 plugin。研究先在本目录持续进行，结论稳定后再决定是否反哺 plugin、skill 或 `quant_core`。
- 原始文本、meta、chunk 是同一报告的三种投影，不是三个互相割裂的数据集。
- 主方案采用结构化 chunk；固定 20-token chunk 只保留为消融基线。20-token 可以作为原子证据 span，但不作为默认语义检索单元。
- 总评分权重固定为：
  - 逻辑还原 `30%`
  - 核心矛盾捕捉 `50%`
  - 数据提取覆盖度 `20%`
- 逻辑评分固定为：

  \[
  S_{logic}
  =0.50S_{edge}
  +0.30S_{chain}
  +0.20S_{condition}
  \]

- 年度再训练时保留历史训练 memory，不直接注入上一封版周期的实时 memory；实时 memory 先转化为候选样本和标签，重新经过训练/验证后才可进入训练 memory。
- 下一阶段训练输入固定为文本优先：图片多模态理解的低召回和幻觉风险当前不可接受。图片、OCR、视觉转录及静态资产退出训练/检索/标签/memory 主链，只保留为 Web 回放、数据勾稽和历史 benchmark 证据。
- Article 的正式消费入口升级为 class-base matrix `mac_cn_doc_article_pit_text`；每篇正式发布 Article 一行，索引为 `MultiIndex(ann_date,biz_date,document_id)`，前两层均等于 `Article.V_PUBLISH_TIME`，第三层是行身份。同一发布时间允许多篇文档，完整索引仍唯一；消费必须显式 `keep_ann=True`。
- 后续非权重训练的默认执行器固定为 `codex exec`，模型固定为
  `gpt-5.6-sol`，`model_reasoning_effort=xhigh`。报告生成、target/answer
  八段抽取、训练 memory 提炼、语义 judge 以及 no-memory/memory 两臂都必须
  显式记录并使用同一协议。Codex 在隔离临时目录中无会话运行；任何真实
  shell/file/tool 事件均视为上下文污染并拒绝结果。不同模型、推理强度或执行器
  产生的报告/FeaturePack 只能作为协议试运行审计，不能进入同一增益比较。

### 1.3 研究边界

**本期包含**:

- Oracle 历史报告清洗方案和数据契约。
- 报告八段压缩与结构化特征 schema。
- PIT 安全的 hybrid retrieval。
- 生成—压缩—评分—memory 更新的 forward/backward。
- 年度 walk-forward、停止条件、消融实验和生产期反馈。
- 为未来多分支 factor workflow 定义接口。

**本期不包含**:

- 不实现或训练新的 LLM 权重。
- 不构建新 plugin。
- 不修改 AGENTS.md；MAC 业务逻辑仍留在 canonical data skill 与
  `matrix/mac/`。为支持 raw 的嵌套滚动分区，允许在 `quant_core` 增加默认关闭的
  通用 `loader.recursive` 能力，不下沉任何 MAC 专属规则。
- 不创建 `factor.py`，不输出股票截面 score。
- 不进行 factor backtest 或 standard 入库。
- 不把 Obsidian 当成向量数据库。

### 1.4 依赖报告

| doc_id | 标题 | 依赖内容 | 影响章节 | 已读状态 |
|---|---|---|---|---|
| — | 用户认可的近十年A股报告语料 | 训练集、验证集和目标报告 | SPEC.4–9 | MAC 快照已盘点；训练窗口与合格样本待 CP1 特征审计 |

### 1.5 版本记录

| SPEC 版本 | 日期 | 变更 |
|---|---|---|
| `v0.1.0` | 2026-07-24 | 固化语料三投影、八段压缩、三分量loss、平级memory、年度walk-forward和research-only gate |
| `v0.2.0` | 2026-07-24 | 冻结 MAC Article/Report 11表导出、递归关系图、Word/PPT组装和 cache 原始语料契约 |
| `v0.3.0` | 2026-07-24 | 冻结样例先行的清洗、原子span、结构chunk、Qoder CLI八段标注、扁平特征表、断点续跑和年度split构建契约 |
| `v0.3.1` | 2026-07-25 | 将 MAC 11表从 MKT exporter 拆为独立 `mac_export.py` 和独立连接配置；保持 dataset key、raw 落点及下游 cache 契约不变 |
| `v0.4.0` | 2026-07-25 | 将 MAC 提升为独立 raw source `.data/raw/mac/`；冻结表目录级快照更新，以及 article/report/chart 三个原始集合契约 |
| `v0.4.1` | 2026-07-25 | 基于全量快照实证补充 `Article.V_BODY_ID → Text.V_ID` 正文边；Structure 审计只将递归栈内重入判为 cycle |
| `v0.4.2` | 2026-07-25 | 兼容 Report 存储迁移：Structure 根存在时递归展开；根不在 Structure 但精确命中 Text 时按 Text 根恢复，并记录 schema fallback |
| `v0.5.0` | 2026-07-25 | 将 MAC raw 改为滚动一年日分区、历史年度分区和显式 undated 分区；增量包按主键原子 upsert，并增加 article/report Web 只读回放契约 |
| `v0.6.0` | 2026-07-25 | 冻结首轮100篇确定性分层机器预标、Qoder并发/断点续跑、FeaturePack扁平表轻量索引及Web只读审计契约；优化全量结构chunk与span重叠计算但不改变切片语义 |
| `v0.7.0` | 2026-07-25 | 暂停机器标注并回到语料清洗；从训练语料确定性剔除 `linyaheng`；MAC raw 改为保留完整 Article/ArticleBody/Structure 支持行，以显式父子血缘复原 `tangxiaodong` 历史正文；禁止用同标题或跨表 ID 碰撞自动接文 |
| `v0.8.0` | 2026-07-27 | 按源系统历史演进冻结 Article 三代正文协议：`APP_ID=8 → Text`、`APP_ID=3 → Article` 递归、`V_BODY_ID → Text`；取消对这两个 APP_ID 的跨表唯一命中猜测；Article 的 PIT 时间与排序只使用正式根 `V_PUBLISH_TIME` |
| `v0.9.0` | 2026-07-27 | 将 Topic/Topic_Item 纳入 MAC 第12/13张 raw 表；冻结 Article/Report 的直接 Topic 与 Topic_Item 反向成员关系、`APP_ID=3/6` 类型分派、缺失根标题的 Topic+版本号恢复规则及 Web 血缘展示 |
| `v0.10.0` | 2026-07-27 | 冻结纯图片 Article 的人工视觉重建协议：不修改 Oracle raw，保留原始图片 HTML，将逐页复核生成的详细文字作为带 Article/Text/图片URL/页数/hash 溯源的 canonical `body_html` enrichment；首个样本为 Article 655 / Text 2047《看好基建，战略性布局资本品》 |
| `v0.11.0` | 2026-07-27 | 回放列表和详情显式展示可复制的根 `V_ID`；为待复原 Article 增加只读 `body_html → plain text` 兼容回退及来源标识，不执行历史 HTML、不改变 canonical 质量状态 |
| `v0.12.0` | 2026-07-27 | 冻结 MAC 单表 full 包的原子覆盖协议：目标表以源端 full 快照完整替换，未导出的既有表保持不变；Topic/TopicItem 在 11→13 表迁移期允许分批到达；TopicItem 逻辑复合键冲突按最新 `V_UPDATE_TIME` 确定性压实并记录去重计数 |
| `v0.13.0` | 2026-07-27 | 按 v0.10.0 逐页视觉重建协议继续修复 Article 656 / Text 2060《关于2017年A股市场、制造业的思考》（28页）与 Article 658 / Text 2063《买入优秀的“中国制造”（二）》（34页）；保留源图片和 Oracle 字段，正文、图片顺序、页数及 hash 进入 canonical enrichment 溯源 |
| `v0.14.0` | 2026-07-27 | 冻结 Topic 文档快照导入与内部周报噪音规则：从本项目 MAC 关系文档的 Topic 全量表区段确定性解析，记录源区段/hash 后复用单表 full 原子导入；canonical 剔除 Article 371、四位指定作者的周度工作报告，以及所有正文仍为 missing 的周度工作报告 |
| `v0.15.0` | 2026-07-27 | 按 v0.10.0 协议逐页复原 Article 671 / Text 2088《探讨Q2市场状态》（45页）与 Article 676 / Text 2097《从当前估值的极端分化谈起》（56页）；正文按原报告逻辑重组，并以完整有序图片 URL、PIT 发布时间和 HTML SHA256 绑定后进入 canonical `body_html` |
| `v0.16.0` | 2026-07-27 | 按 v0.10.0 协议逐页复原 Article 661 / Text 2069《2018年投资策略：资产的流动性是首要考量》（49页）；严格区分 Text 2068 的90字摘要与 Text 2069 的纯图片正文，重建正文以完整有序图片 URL、PIT 发布时间和 HTML SHA256 绑定后进入 canonical `body_html` |
| `v0.17.0` | 2026-07-27 | 按同一协议逐页复原 Article 662 / Text 2071《A股风格指数构建框架》（35页），覆盖13类指数的构建规则与15页完整绩效表；v1 Text、根 `V_BODY_HTML` 与 v3 BodyID Text 解析为同一有序图片序列，不重复拼接。因图中数据晚于根 `V_PUBLISH_TIME`，新增视觉正文时间冲突门：正文可回放，但在人工裁定真实可见时间前不得进入 PIT 训练样本 |
| `v0.18.0` | 2026-07-27 | 将 Image 纳入 MAC 第14张表：远端 exporter 保留原 `V_PATH` 并搬运内网图片的 base64/MIME/SHA256/字节数/状态；canonical 增加 Image block/image集合和独立 `source_graph_status`，Web 用校验后的 base64 替代不可达内网 URL。量化拆分 Report“文字缺失”617篇：376篇 Structure/Text 根断链、228篇 Text 根已回放但无文字、13篇 Structure 树存在但叶子不完整；Image 只修复可勾稽的视觉叶子，不猜接376篇断根报告 |
| `v0.19.0` | 2026-07-27 | 纠正 Image 资产边界：`T_MAC_APP_IMAGE` raw 只保留 Oracle 原字段，不再写入 Base64 或下载状态；exporter 将 `V_PATH` 归一化为 MinIO bucket/object key，在开发环境通过 `10.71.10.43:9000` 读取，优先探测同键 `.svg`，并把二进制按 `static/software/<object_key>` 独立打包。本地 importer 校验后安装到 `.data/static/software/`；canonical 只保存静态相对路径与文件校验元数据，Web 通过受限静态资产接口回放。 |
| `v0.20.0` | 2026-07-27 | 将静态搬运从14表 `mac_export.py` 解耦为 inventory 驱动的独立 `mac_static_export.py`：清单合并 canonical Article 所有 `img src`、全量 CustomChart 派生封面和可选 Image.V_PATH，先按规范化 alias 去重，下载后再按 SHA256 识别内容重复；CustomChart 文件名使用 `int(V_ID)` 去前导零但保留15位源 ID。新增 `<table chart-id>` 显式勾稽，修复新式 Article 图表引用漏计。远端支持二进制文件包和可选 Base64 传输、失败续跑与邮件分片；本地以 manifest 为 allowlist 安装到 `.data/static`，Web 重写图片源而不是让浏览器访问原内网域名。 |
| `v0.21.0` | 2026-07-27 | 按用户确认的 MinIO 镜像契约收口图片存储：`mac_export.py` 在导出 Image raw 时可首轮搬运其 `V_PATH`，`mac_static_export.py` 继续负责 canonical 全量图片补漏；两者均只传二进制和索引，不传 Base64。MinIO 对象必须按 `.data/static/[bucket]/[resolved_object_key]` 同构落地，不再以内容哈希路径替代对象路径；SHA256 只用于完整性校验和重复审计。开发环境固定可将网关 URL 改写为 `http://10.71.10.43:9000`，PNG 仅在实际探测到同键 SVG 时切换后缀。 |
| `v0.22.0` | 2026-07-27 | 按最新图片修复任务统一为单一静态链：`mac_export.py` 只导出14张 Oracle raw 表，所有 Article HTML、全量 CustomChart cover 与可选 Image.V_PATH 均由 canonical inventory 驱动的 `mac_static_export.py` 搬运。下载前按 canonical locator 去重；MinIO 继续按 bucket/object key 镜像落地，其他内网 URL 使用确定性 URL 命名空间。默认传二进制；如内网交接需要“获取 Base64 图片编码”，可附加 `--include-base64` 生成逐对象 Base64 兼容载荷，本地 importer 必须验证其与二进制 SHA256/bytes 一致，Base64 不进入 raw/canonical/Web JSON。 |
| `v0.23.0` | 2026-07-27 | 增加按 `source_scope` 独立导出，公网图可通过 `--source-scope external --include-external` 在本地先行下载，不遍历内网对象。公网二进制按 request ID 安装到 `.data/static/http/`；`--include-base64` 生成的逐内容 SHA256 去重载荷在校验后持久化到 `.data/static/base64/`，但 Web 仍使用受控二进制静态响应。首轮共识别7,138个公网 locator，成功本地化7,095个；37个过期FlowUs签名、5个失效飞书异步码和1个有道500保留为失败审计。 |
| `v0.24.0` | 2026-07-27 | 冻结2020年前 `tangxiaodong` 短正文多图 Article 的批量视觉重建范围：以正式根 `V_PUBLISH_TIME < 2020-01-01`、`root_content_char_count <= 100`、源 `content_html` 有序图片数 `>= 20` 为确定性筛选条件；21篇命中中6篇已有 `visual_transcription`，其余 Article 657/659/660/663/664/665/666/667/668/669/670/672/673/677/678 共15篇、775页逐页识别并生成语义正文。每篇继续独立绑定 Article/Text、完整图片顺序、PIT时点与HTML SHA256，不调用Qoder、不触发训练标签。 |
| `v0.25.0` | 2026-07-27 | 增加 DeepSeek-OCR-2 与 Apple Vision 的同图客观信息对照实验：固定官方权重 revision、8张历史金融PPT样本和两种官方提示，记录原始输出、耗时、设备、字符/表格/图例/时间轴覆盖与幻觉；OCR结果只进入独立 benchmark cache，不直接写回 canonical 正文或训练标签。 |
| `v0.26.0` | 2026-07-27 | 将 Apple Vision × DeepSeek-OCR-2 互证实验扩展到 canonical Article 根ID≤20的全部图片引用：按正文页序建立出现清单、按文件SHA256去重推理并回填到每个引用；Apple负责带框高召回，OCR-2 Free OCR负责独立文本证据，确定性融合只输出一致、单边候选、数值冲突与方向语义冲突，不把模型并集当真值；固定人工看图裁定集用于衡量真实命中增益，全部结果仍与canonical正文和训练标签隔离。 |
| `v0.27.0` | 2026-07-27 | 增加专业表达学习支线：用 Qoder GLM-5.2 从 canonical 原文摘录市场行话、成语化研究表达和作者凝练短语，强制逐字证据与 document_id/hash 反向校验，分离普通概念/方法/实体；生成期仅按语境可选召回，短语质量不替代数据、逻辑和核心矛盾评分。首轮 V_ID 3–20 的18篇样本形成11个严格候选、6个边界候选和5个拒绝样例，未发现A类组合简称。 |
| `v0.28.0` | 2026-07-27 | 将专业语言测试扩展到按 `V_PUBLISH_TIME,V_ID` PIT升序冻结的最早100篇Article。五篇分批对照显示 GLM-5.2 复杂JSON首轮合规率35%，DeepSeek-V4-Flash原提示20%，加入禁止委派/命令输出的角色约束后为85%；Flash作为高召回提名器，GLM改用窄TSV完成275个词义无遗漏裁决。冻结“短语身份门+语境质量/确定性重建”双层证据协议，以及专名/简称、专业表达、市场行话概念三条平级类型门；形成97个机器通过、42个边界候选，仍非人工gold。 |
| `v0.29.0` | 2026-07-27 | 在v0.26固定的18页人工OCR裁定集上增加qodercli `GLM-5.2`与`Cantus`视觉客观信息对照：两个模型统一使用`--reasoning-effort max`、禁工具、无会话、同一JSON提示，只允许摘录标题、正文原字、表格、图例、坐标轴、来源和不可辨认项；逐页与原图及Apple/OCR-2既有结果比较新增真信息、遗漏和幻觉，模型输出继续隔离于canonical正文、FeaturePack、训练标签和memory。 |
| `v0.29.1` | 2026-07-27 | 首轮并发实测发现Qoder默认编码Agent系统提示会让GLM-5.2/Cantus尝试调用已禁用的Read工具，产生“先读取图片”而非视觉结果；保留首轮记录作为工程失败证据，增加两个模型共用的`objective_image_extract.system.v2`纯视觉系统提示，明确附件像素已直接可见、禁止工具叙述和文件路径输出。正式质量比较只使用protocol_v2结果，首轮失败单列为默认运行时适配风险。 |
| `v0.29.2` | 2026-07-27 | protocol_v2发现A12–A20九张0.87–2.14MB PNG在两个模型中均只传入路径、未注入像素；为隔离qodercli附件传输上限与模型质量，protocol_v3将全部18张源图统一无缩放、无裁剪转为JPEG quality 95，记录源/派生hash、字节数和尺寸，两个模型只读取同一派生附件，人工裁定仍看原始PNG。protocol_v1/v2保留为运行时适配审计，最终视觉质量只比较protocol_v3。 |
| `v0.29.3` | 2026-07-27 | protocol_v3的A12 smoke显示449KB无缩放JPEG可被GLM读取、Cantus仍只收到路径，证明附件阈值具有模型差异。最终protocol_v4统一将18张图转为最长边不超过1300px、保持纵横比、不裁剪的JPEG quality 90，使输入尺度接近前九张已成功原图并压低附件字节；源图仍是人工裁定事实源。protocol_v1–v3只报告传输/系统提示适配，最终召回与幻觉只使用protocol_v4。 |
| `v0.30.0` | 2026-07-28 | 冻结专业短语候选 TSV v2 与全量生产路由。相同 PIT 最早100篇上，Kimi-K3 首轮业务schema 20/20、逐字绑定407/407，为schema最稳模型；DeepSeek-V4-Flash初始首轮业务schema 15/20，但经逐行纠偏、触顶/失败递归拆批后有效叶子26/26，形成432条候选，对既有97条machine accepted召回73条，高于Kimi的67条，且响应中位数126.699秒低于188.924秒。生产采用Flash高召回提名→两次失败后Kimi接管→GLM-5.2统一类型评价/说明；只接受未触顶且document_id/原文逐字绑定合规的叶子，父批仅留审计。 |
| `v0.30.1` | 2026-07-28 | 增加既有machine-accepted原文词形的确定性全语料回扫门。种子只使用前100篇v1中97个accepted词组的canonical surface forms，在当前运行`selected_for_run`范围内逐字定位并重建document_id/span/PIT/context，不继承旧decision；与Flash occurrence去重合并后仍必须重新经过GLM统一类型评价与说明。前100篇实测新增207个未重复occurrence，432→639、归并组379→403，并恢复既有97/97词形；资产管线优先消费`candidate_occurrence_augmented`，无增强表时才回退基础候选。 |
| `v0.31.0` | 2026-07-28 | 用户按实际账单否决Cantus进入生产，qodercli视觉模型仅保留历史实验结论。生产候选回到“Apple Vision全量首层 + DeepSeek-OCR-2条件补漏”，并把视觉任务收缩为标题/正文原字、图表类型、图例和表格内容；坐标刻度、曲线数值反演、趋势描述、主观解读、来源和页脚不参与核心评分。新增Apple空间框驱动的困难页路由与区域裁剪实验：只把大数值表、缺失/破碎图例、低置信标题和确定性词形/数值异常区域送入OCR-2，比较全页与裁剪推理的召回、假字段和墙钟耗时。 |
| `v0.31.1` | 2026-07-28 | 完成固定18页 Apple 全量 + OCR-2 核心区域路由实测：页面类型18/18正确，10页进入OCR-2、8页Apple直接通过；新管线总耗时729.13秒，较旧全页双引擎1733.95秒降低57.95%。OCR-2在10/10困难页提供真增益，但整段核心输出仅4/10可直接使用，另有4页正文/表格遗漏、2页新增错误字段。因此生产融合进一步冻结为“Apple字段锚定”：OCR-2只能按已有字段做token纠错、补图例或按行/单元格取并集，禁止整页、整段、整表替换；bar/scatter仍为未覆盖样本。 |
| `v0.31.2` | 2026-07-28 | 增加 Apple Vision + qodercli `Qwen3.8-Max-Preview` 核心区域配对实验。复用v0.31.1完全相同的18页Apple结果、10页路由决定与裁剪PNG SHA256，只把二阶段模型从本地OCR-2替换为Qwen；固定`--reasoning-effort max`、禁工具、无会话、单路运行及新的核心字段JSON提示，仅允许输出页面类型、标题/正文原字、图例和表格。逐页与原图裁定真增益、遗漏、错误字段、Apple锚定融合可用性和耗时；实际货币成本只引用用户Qoder账单，不以墙钟时间伪装。实验结果继续隔离于canonical正文、FeaturePack、训练标签和memory。 |
| `v0.31.3` | 2026-07-28 | 完成 Apple + `Qwen3.8-Max-Preview` 固定10张核心裁剪图实测。首轮8/10成功，A05/A16均因`Network attempt failed at response_headers`失败；各一次重试后10/10取得合法JSON。人工逐页对完整原图裁定仅5/10有真增益、4/10有实质性错误字段、8/10有核心遗漏、1/10整页核心输出可直接使用、5/10可在Apple锚定下吸收局部字段。A05/A11/A16输出与原图完全无关的成套内容，A06/A08对清晰页面整页拒识，A07把原文“偏低的水平”改写为“安全水平”；A17内容正确但产生`columns:[null,null]`嵌套结构偏差。含失败调用与重试的Qwen墙钟累计933.65秒，加Apple为942.83秒，较Apple+裁剪OCR-2的729.13秒慢29.31%。qoder envelope的token和cost均返回0，不能代替用户账单。结论：Qwen不进入默认或升级生产路由，继续保留Apple全量+本地OCR-2条件复核。 |
| `v0.31.4` | 2026-07-28 | 增加项目内普通Codex Agent `gpt-5.6-luna`核心裁剪配对实验。严格复用v0.31.1的10张裁剪PNG及完整原图裁定，不读取Apple文字或OCR-2/Qwen结果；保留项目AGENTS/hooks与默认`xhigh`以代表真实normal agent，固定read-only、ephemeral、单路和JSON Schema。事件流若出现命令、文件读取或其他工具调用，视为可能访问既有裁定证据并从视觉质量分母剔除。与OCR-2比较真增益、错误字段、遗漏、整页安全、Apple锚定融合可用性、首轮可靠性、墙钟、CLI usage tokens及实际账单；结果隔离于canonical正文、FeaturePack、训练标签和memory。 |
| `v0.31.5` | 2026-07-28 | 按用户最新指令将Codex Luna实验的reasoning effort从默认`xhigh`改为显式`-c model_reasoning_effort=low`，以评价低推理成本下的图片客观抽取。变更发生在任何模型调用之前：首次A17冒烟因CLI提示参数顺序错误在0.27秒内退出，未建立模型turn、未产生usage token，只作为wrapper调试记录，不计首轮模型可靠性。其余样本、提示、JSON Schema、工具污染门、人工裁定和成本口径保持v0.31.4不变。 |
| `v0.31.6` | 2026-07-28 | Codex Luna low首轮执行后修正事件审计语义：A07的`item.type=error`仅记录WebSocket断线与HTTPS回退，不代表命令、文件或工具访问，不能误判为上下文污染；只有真实command/file/tool类item才触发污染门。A06因网络流中断重试5次后失败，允许以完全相同的图片hash、提示hash、schema hash、模型和low配置做一次定向重试；补充单样本入口只为避免重跑已完成样本，不改变实验输入或裁定口径。 |
| `v0.31.7` | 2026-07-28 | 完成Codex Luna low固定10页人工裁定。首轮9/10成功，A06网络失败一次后同输入重试成功；最终10/10 schema合法且无工具污染。Luna在10/10页提供真增益，但3/10页新增实质错误、4/10页核心遗漏、整页安全4/10、Apple锚定字段级可用10/10；未超过OCR-2的2/10错误、4/10遗漏、4/10整页安全。成功记录累计609.72秒；计入A06失败的实际模型调用为1232.17秒，Apple+Luna实际1241.35秒，较Apple+OCR-2的729.13秒慢70.25%。usage下限为input 266,258、cached input 25,344、output 6,209、reasoning output 2,379 tokens，失败调用无usage。Luna不进入生产二阶段或自动回退，生产路线保持Apple+本地OCR-2。 |
| `v0.32.0` | 2026-07-28 | 根据多轮视觉实验的低召回、幻觉与成本实证，将图片/OCR/视觉转录从训练、检索、FeaturePack和memory主链移除，只保留Web回放与历史benchmark。新增Article原生文本PIT matrix `mac_cn_doc_article_pit_text`：仅按三代显式文本协议和源生`V_BODY_HTML`纯文本投影组装；一行一篇，索引为`(ann_date,biz_date,document_id)`，前两层均等于`Article.V_PUBLISH_TIME`，完整索引唯一且消费必须`keep_ann=True`。matrix保留空正文审计行，不继承80-token研究阈值；历史正文修复需`build --force`。为嵌套raw分区增加默认关闭的通用`loader.recursive`；`MatrixAdapter`允许PIT长表保留额外行身份层，并在省略`keep_ann=True`时fail closed。 |
| `v0.33.0` | 2026-07-28 | 完成专业短语全语料支线。6,983篇canonical文档中4,835篇具备正文并参与抽取；DeepSeek-V4-Flash主提名、Kimi-K3三进程接管失败批，递归拆分触顶父批后得到17,276条基础occurrence，0失败叶子、0未解触顶批。前100篇97个旧accepted词形仅作为逐字seed回扫，不继承旧裁决；增强后为19,323条occurrence、9,766个归并词组。最终专业性评价、类型裁决和语境说明全部由Kimi-K3三进程完成，不再使用GLM-5.2；245/245评价批、151/151说明批schema与逐ID覆盖均有效，形成2,645个accepted、1,876个borderline和5,245个rejected资产。Web新增专业短语只读页，展示模型链、抽取进度、裁决筛选、使用边界和逐篇原文证据。 |
| `v0.35.0` | 2026-07-29 | 将 PPT 空正文审计拆成“`V_STRUCTURE_ROOT_ID` 字段为空”“root ID 在 Structure 中断链”“显式 Image-only”“CustomChart-only”等互斥原因，新增 `structure_root_id`、`report_root_resolution` 与 `ppt_replay_audit` 旁路审计投影。Web 详情统一追加 HTML 图片、显式 Image 叶子和该 Report 已引用的 CustomChart 封面；只使用静态 allowlist 中已校验资产，未回传资产显示待搬运计数，不直连内网。当前快照 1,191 篇 Report 中字段为空 0 篇、Structure 根断链 376 篇、显式 Image-only 0 篇、仅 CustomChart 视觉内容 9 篇。跨表同值仍不得作为 Image 血缘。 |
| `v0.36.0` | 2026-07-29 | 冻结 Article PIT matrix → 特征 cache 的唯一输入契约，并将专业短语资产改造为可审计的 PIT 投影：每条 occurrence 必须重新逐字锚定当前 matrix 原生正文，PPT、视觉转录和无法锚定的旧 occurrence 隔离；目标报告内命中只作标签/评价，不进入该目标的生成上下文；历史检索只允许 `occurrence.publish_ts < target_publish_ts`。全语料归并后的 accepted/borderline 裁决、词义和使用边界只有在其全部源 occurrence 均已重新锚定且 `max(source_publish_ts) < target_publish_ts` 时才可作为语义资产暴露；否则只保留逐字 occurrence，不把事后汇总结论伪装成历史先验。2025年末快照产出5,517篇Article、383,543个span、22,362个chunk、16,387条原生术语occurrence与2,004个accepted冷启动候选；首个分层样本Qoder八段抽取一次通过。 |
| `v0.37.0` | 2026-07-29 | 冻结 CP2 首个 no-memory 检索冒烟：目标使用标题中性的 Article `mac:article:000000000017402`《2023Q2资产配置委员会会议纪要》，问题由显式研究任务提供，不从目标正文、摘要或 FeaturePack 反推。keyword baseline 在 `publish_ts < target_publish_ts` 后做 BM25 候选50、取前12个上下文块，并排除目标 exact/near cluster；术语不做独立全库猜测，只从最终检索块的原生 source span 命中中投影，且资产继续满足 `available_after_ts < target_publish_ts`。先产出可复现的 retrieval manifest 与 leakage audit，再允许 ReportGenerator 消费。 |
| `v0.38.0` | 2026-07-29 | 冻结首个生成对照：同一 qodercli 默认底模、同一显式问题、同一 as-of 与同一 `report_generation.no_memory.v1` 提示分别运行 `control_no_context` 和 `keyword_context_no_memory`。两臂均不注入 L1/L2/L3；control 不给任何历史证据，keyword arm 只读取 hard gate 通过的12个 chunk和10个可见术语。生成脚本不读取目标 OriginalDocument/FeaturePack；keyword arm 的引用必须逐项命中检索包 chunk_id，悬空引用 fail closed。两臂随后用同版八段 extractor 压缩，才进入统一 evaluator。 |
| `v0.39.0` | 2026-07-29 | 记录 answer 一次性八段抽取的真实失败并冻结分段执行拓扑。两臂报告生成均首轮成功，但 keyword answer 抽取首轮600秒无返回；control 首轮返回77,264字符、JSON在第871行截断，唯一repair再超时，故两臂均不得进入 evaluator。新执行器不缩短报告、不删八段字段：先并行抽取1/2/3段，再按 `3→5→4→6` 的引用依赖传递已验证ID，最后并行抽取7/8段；每段只返回窄 `report_feature_section.v1`，逐段校验source span与上游引用，八段全通过后由确定性程序合并成原 `report_feature_pack.v1`。 |
| `v0.40.0` | 2026-07-29 | 分段抽取真实运行的前10段通过后，Qoder默认编码Agent在keyword结论段和control第7段的repair中无视`--tools ""`，输出虚构的Read/Bash调用并尝试访问并不存在的`upstream.json/previous_output.md/errors.json`，确定性解析器正确拒绝且下游被阻断。新增`report_feature_section.system.v1`纯抽取系统提示，明确附件内容已直接提供、所有上游与错误都在同一附件内，并禁止工具/路径/步骤输出；section checkpoint新增system prompt版本，provider重试固定为1。既有已验证section继续按相同schema/input hash复用，只重跑failed/blocked段。 |
| `v0.41.0` | 2026-07-29 | 纯抽取system prompt的首次恢复运行证明qodercli `--attachment`没有把文本内联给替换默认Agent后的模型：四个末段均报告“只能看到路径”，其中一段还返回了与输入无关的招商蛇口2025半年报，全部被schema/document_id门拒绝。输入协议改为`qoder_stdin_inline.v1`：取消临时附件和路径引用，将业务指令、完整生成报告、source span、上游已验证JSON、上次输出与错误直接经stdin交给模型；禁工具system prompt保持不变。checkpoint增加input protocol版本，先复用合法旧段验证失败段，稳定后全量force复跑以统一运行协议。 |
| `v0.42.0` | 2026-07-29 | 根据源库升级 DDL 修正 PPT Structure 事实源：废弃的 `MAC.T_MAC_APP_STRUCTURE(V_COMPONENT_ID/V_TEXT_ID)` 不再导出，`mac_structure` 切换到 `MAC.T_MAC_APP_ITEM_STRUCTURE(V_ITEM_ID/V_APP_ID)`，raw 目录名仍为 `structure`。新版回放按 ItemStructure 自身的 `APP_ID=2/3/7/8/9` 显式分派 Chart/Article/Component/Text/Image，并继续按 `V_PARENT_ID/V_INDEX` 递归；旧字段只作为已有本地快照的兼容读取，不再是远端事实源。v0.35 的 376 篇断链结论保留为“旧废弃表快照诊断基线”，新表 full 导入后必须重建 corpus 和 `ppt_replay_audit` 再给最终数量。 |
| `v0.43.0` | 2026-07-29 | 冻结CP3首版结构语义评价器，避免整篇相似度和LLM直接报总分。target/answer的Evidence、CausalEdge、CausalChain、Condition/Failure与Conflict先以双向char-TFIDF候选召回降低配对规模，再由独立`Kimi-K3`窄TSV judge对每个候选对输出0–4离散子分和冲突标志；候选相似度不进入最终分数。确定性程序使用Hungarian一对一匹配，Evidence按`same_metric=1.0 / same_concept_different_measure=0.70 / valid_proxy=0.40 / unrelated或contradictory=0`计算F2；Edge、Chain、Condition和Conflict按冻结子权重计算对称precision/recall F1。最终严格汇总`S_logic=0.50 edge+0.30 chain+0.20 condition`、`S_conflict=0.30 forces+0.30 constraint+0.25 dominance+0.15 reversal`及`S_total=0.30 logic+0.50 conflict+0.20 data`。该轮target仍是机器FeaturePack，结果标记`machine_proxy_uncalibrated`，不得冒充100份人工gold后的正式能力结论。 |
| `v0.44.0` | 2026-07-29 | 全量stdin同协议复跑的1/2/3/5段均通过，但两臂第4段连续把`complete_chains.chain_id`或`causal_nodes`写入`ConflictCard.transmission_path`，确定性引用门拒绝并阻断6/7/8段。按既有ConflictCard schema消除提示歧义：`transmission_path`只能引用上游`causal_edges[].edge_id`字符串数组，禁止chain/node/自由文本；repair错误直接列出悬空值和允许edge ID集合。只让第4段及其下游input hash失效，不重跑已验证1/2/3/5段。 |
| `v0.45.0` | 2026-07-29 | 完成 `T_MAC_APP_ITEM_STRUCTURE` 首次 full 导入与回放审计并将 canonical 升至 `report_corpus.v13`：132,685 行新 Structure 使 1,191 篇 Report 中 1,190 篇精确命中 Structure、1篇保留 Text fallback，旧表产生的376篇根断链降为0。实证补齐 ItemStructure 图片协议：`APP_ID=22` 的3,099个唯一目标有3,084个精确命中 Image，节点均为 grid + fill/scale 图片展示语义；唯一 `APP_ID=14` 也精确命中历史 SVG Image。因此冻结 ItemStructure `APP_ID=14/22 → Image`，与 Component 的 `APP_ID=9 → Image` 分开记录关系，不以无类型跨表碰撞替代协议。 |
| `v0.46.0` | 2026-07-29 | 同协议恢复运行中两臂第4段均通过，但control第6段把`causal_edges[].edge_id`写入`conclusions[].causal_chain_refs`；首次错误只截断展示20个悬空值，repair误以为未展示的edge ID可保留，第二次仍被引用门拒绝。按既有Conclusion schema明确：`causal_chain_refs`只能引用上游`complete_chains[].chain_id`，`conflict_refs`只能引用上游`conflict_cards[].conflict_id`，没有对应链时输出空数组；repair错误同时列出全部悬空值和允许ID集合。keyword第8段单次600秒超时只保留失败checkpoint，增量续跑，不改变超时或报告内容。 |
| `v0.47.0` | 2026-07-29 | 补全结构语义评价器的跨进程断点审计：恢复运行除复用`pair_judgments`中的同hash合法pair外，还必须读取并保留既有`judge_batches`原始响应/错误记录；新批次追加写入，不能因本次没有待评pair或只重跑失败pair而把此前batch审计覆盖为空。该修复不改变候选、pair score、Hungarian匹配或30/50/20公式。 |
| `v0.48.0` | 2026-07-29 | 评价前审计发现目标报告仍使用旧的一次性`qodercli_feature_extractor.v1`，两组answer使用分段`qodercli_feature_section_extractor.v1`；最终JSON schema相同不能消除抽取拓扑偏差。分段执行器增加prepared feature source模式，可从既有特征cache按唯一`document_id`读取OriginalDocument/span/chunk/dedup，不重做或改写正文，并对目标报告执行完全相同的`1/2/3→5→4→6→7/8`、system prompt和stdin协议。首轮评价的target root改为独立同协议cache；target与answer八段都合法且协议/模型版本一致前，评价器不得启动。 |
| `v0.49.0` | 2026-07-29 | 两次keyword第8段均在600秒超时，实测输入164,368 bytes，其中上游1–6段JSON占104,806字符并与完整带span原文重复；control第6段输入也达106,479 bytes并超时。后续段继续读取同一完整报告与完整source span map，但上游传输改为确定性`section_upstream_catalog.v1`：第6段只传Evidence/Edge/Chain/Conflict的合法ID与结论所需语义，第7/8段传1–6段的目标、状态、证据、链、矛盾和结论目录；删除重复`source_span_ids/evidence_refs`及非引用大字段。验证器仍使用内存中的完整上游JSON，八段schema和引用门不变；该投影同时用于target/answer并进入input hash。 |
| `v0.50.0` | 2026-07-29 | 修复分段抽取的中断安全性：旧实现发现input hash变化后，先把既有合法row覆盖为pending，再等待Qoder；进程若在模型返回前中断，会丢失可审计的旧checkpoint并被迫重算。新实现对待重跑但尚未完成的section继续在物理checkpoint中保留上一row，仅在新future完成后原子替换；内存中的`valid_sections`仍只接受当前hash合法row，旧row不会参与下游或最终FeaturePack。首次修复前的主动中断已使同协议answer目录10个合法row丢失，因此本轮需完整重跑一次，之后中断不再造成同类损失。 |
| `v0.51.0` | 2026-07-29 | 将SPEC.4.7的`unsupported_numeric_claim`落实到首版评价：程序先硬校验target/answer的prompt、extractor和Qoder模型协议一致；再对answer EvidenceItem的数值、日期与方向性事实，从其source span向前后40 token查找`[chunk_id]`，并只接受生成manifest允许的chunk引用。需要引用但未命中的EvidenceItem进入`groundedness_audit`，在Hungarian前封锁该answer evidence的全部pair score；样本不整体失效，正对应“该claim计零”。control无检索引用，因此其敏感事实不能靠自引生成文本获得grounded分。该门只使用已生成报告、answer span和PIT检索manifest，不读取目标正文。 |
| `v0.52.0` | 2026-07-29 | 两臂第5段因果抽取在完全相同的600秒上限同时超时；实测附件分别为50,366/67,153 bytes，其中上游完整Evidence JSON占25,227/33,215 bytes，并与23,040/31,825 bytes的完整source-span原文重复。将上游确定性投影升级为`section_upstream_catalog.v2`：第5段继续读取完整报告及全部source span，但只接收Evidence的合法ID、标准概念、指标、时间、方向/值、比较口径和证据角色；重复surface text/source refs以及只服务证据段的coverage/conflict/missing大字段不再重复传输。验证器仍使用完整上游对象，输出schema、证据范围和引用门不变。另修正`qoder_attempts`语义：单次运行时/网络/超时错误只在达到配置尝试上限后终止，未达上限时以同一冻结输入自动重试；每次失败仍独立受timeout约束。 |
| `v0.53.0` | 2026-07-30 | CP3首次语义评价在11小时内只得到174/1,048个合法pair，余874个全部是Qoder网络/首包/流空闲超时，0个TSV、pair覆盖或业务schema错误；两臂因此被`semantic_judge_incomplete`正确判为invalid，零分不得解释为能力。恢复运行保持同一1,048候选集合、Kimi-K3、judge prompt和pair input hash，复用174个合法判断；只将运行调度改为单worker、10 pair小批、每批最多3次尝试，减少三并发与长输出对连接稳定性的放大。批大小和并发是运行容错参数，不进入pair语义或30/50/20评分。 |
| `v0.54.0` | 2026-07-30 | 首个2023Q2 no-memory评价完成：keyword相对control的`S_total`仅提升0.01094，数据覆盖+0.23457、逻辑+0.01550，但核心矛盾-0.08125；该结果只作为冻结的未见验证基线，禁止读取其target误差后再向同一目标注入memory。首轮训练样本固定为更早的`mac:article:000000000010649`（2021-09-03《股票策略周报》），研究问题固定为“截至2021年9月3日，A股未来一个月的核心矛盾、市场风格、主要行业机会、风险情景与应对策略是什么？”；只从该训练样本的target/answer误差提炼L1。随后冻结memory快照，在不读取2023目标FeaturePack、匹配结果或错误卡的前提下生成2023 memory arm，与既有2023 keyword no-memory做同口径验证。 |
| `v0.55.0` | 2026-07-30 | 按用户决定将后续训练默认模型冻结为显式`Kimi-K3`。报告生成、target/answer分段抽取、memory提炼、no-memory与memory两臂均须使用并持久化同一模型；qodercli隐式默认值不再构成有效训练协议。v0.54及此前未显式指定模型的2021/2023产物只保留为协议试运行审计，不参与最终能力增益结论。首轮正式实验须以K3重跑2021训练样本并仅由其误差形成L1；随后以K3在冻结2023样本同时重跑no-memory基线和memory arm，禁止把旧默认模型基线与K3结果交叉比较。另将分段上游投影参数与既有实现对齐为`section_upstream_catalog.v2`。 |
| `v0.56.0` | 2026-07-30 | 用户观察到K3算力瓶颈后，将正式训练协议再次替换为`codex exec / gpt-5.6-sol / model_reasoning_effort=xhigh`。v0.55刚生成的两份2021 K3报告与全部更早默认模型产物降级为协议运行审计，不继续抽取、不形成memory、不参与能力增益比较。生成、target/answer分段抽取、memory提炼、语义judge、2021训练与2023双臂验证均从生成阶段按Codex同协议重跑。Codex固定`--ephemeral`、隔离临时cwd、read-only sandbox、JSON事件审计和最终消息文件；出现真实command/file/tool事件时结果fail closed，避免Normal Agent读取项目目标或既有裁定。正式生成与八段抽取提示同步升级为`report_generation.no_memory.v2`和`report_feature_section.system.v2`，输入只称“当前消息内联内容”，不再保留可能诱发文件读取的“附件/qodercli”措辞。语义judge按30个候选对/批传输以摊薄Codex固定启动开销；首批30对一次通过且此前分段抽取4并发全净后固定3 worker，最终pair仍按ID确定性排序。pair集合、逐对离散评分与30/50/20确定性聚合公式不变，失败批可按10条恢复。 |
| `v0.57.0` | 2026-07-30 | Codex Sol xhigh 2021 no-memory训练基线完成后冻结首版L1学习算法。MemoryLearner只读取2021 `keyword_context_no_memory`的ScoreCard、groundedness、匹配与未匹配项，不读取2023 target/FeaturePack/旧误差。确定性ErrorCard按漏项、冗余、低保真匹配和无引用证据生成并限额；Codex只把ErrorCard压缩为3–8条跨样本可执行经验，memory_id、证据引用、激活分、半衰和snapshot hash由程序生成。单样本候选保持L1；2023仅以`l1_validation_candidate`模式做冻结消融，不等同L3生产冷启动，也不因bundle整体正增益自动晋级单条memory。 |
| `v0.58.0` | 2026-07-30 | 首轮冻结2023消融完成并得到负结论：相对同协议no-memory，L1 bundle使`S_data +0.03783`、`S_logic +0.01817`，但`S_conflict -0.06587`、`S_total -0.01992`、loss增加0.01992，citation grounded rate从1.0降至0.90909。核心矛盾退化主要来自constraint -0.07143和dominance -0.18254；condition也退化-0.03392。1,391个pair全部有效，51个judge batch中50个首试通过、1个以同输入第3次通过，事件审计全净。该bundle未达到总分正增益、主分量回撤与引用率门槛，7条候选全部保持L1、半衰和计数不变；不读取2023误差改写memory并重跑同一目标，也不把bundle失败归因到单条经验。 |

### 1.6 推进状态

- **暂停推进**: 否
- **暂停机器标注**: 否；Article matrix 输入迁移、全量文本/术语 PIT 特征审计
  和首个 Qoder 冒烟均已通过，当前按100篇冻结样本逐步校准
- **专业短语支线**: 用户已单独授权推进；不生成 ReportFeaturePack、不写训练
  memory，不受上面的 FeaturePack 机器标注暂停影响；全语料资产构建与 Web
  审计已完成
- **是否废弃**: 否
- **已完成 checkpoint**:
  `CP1_ARTICLE_TEXT_MATRIX_BUILD_AND_PIT_AUDIT`、
  `CP1_CORPUS_AUDIT`、`CP1_FEATURE_PIPELINE_MATRIX_MIGRATION`
- **当前 checkpoint**: `CP1_LABEL_CALIBRATION`
- **下一 checkpoint**: `CP2_RETRIEVAL_AND_NO_MEMORY_BASELINE`

## 2 经济逻辑

### 2.1 专业能力的可操作定义

本项目不把“专业能力”定义成金融术语数量，而定义为三个可观察能力：

1. **看见什么**：能否覆盖目标报告所使用的关键数据、市场对象、时间窗口和比较基准。
2. **如何推理**：能否从证据恢复因果边、完整因果链以及成立/失效条件。
3. **理解什么最重要**：能否识别相互竞争的力量、真正的约束条件、当前主导力量和反转信号。

三项能力分别对应 `S_data`、`S_logic`、`S_conflict`。它们比整篇文本的余弦相似度更接近“像研究员一样思考”。

### 2.2 非权重训练的状态

固定底模参数为 \(W_0\)，本项目实际优化的是外部状态：

\[
\Theta_t =
\{C_t, I_t, R_t, P_t, M_t^{train}, M_t^{online}, E_t\}
\]

其中：

- \(C_t\): 已清洗、去重、带 PIT 元数据的报告语料。
- \(I_t\): 关键词、graph、dense embedding 等索引。
- \(R_t\): 召回、融合、rerank 和正文展开策略。
- \(P_t\): 冷启动上下文编译器与提示协议。
- \(M_t^{train}\): 通过历史训练/验证得到的训练 memory。
- \(M_t^{online}\): 封版后由生产反馈形成的实时 memory。
- \(E_t\): 固定版本的特征抽取器、评价器、阈值和校准参数。

“学习”不是更新 \(W_0\)，而是让 \(\Theta_t\) 在未见年份和未见主题上的 loss 下降。

### 2.3 数据空间

“发布日期 × 专题”二维图只作为人类可视化：

- 横轴发布日期是硬 PIT 边界。
- 纵轴专题是可重叠的多标签/graph，不是互斥类别。
- embedding 位于独立的高维语义空间，不能压成二维纵轴。

检索必须同时满足时间可用性、主题相关性、语义相关性和证据完整性。

### 2.4 Obsidian 的角色

Obsidian vault 负责：

- 标准 Markdown 原文与特征文档的可读载体。
- wiki-link、backlink、tag 和 graph 导航。
- 研究员检查、修改和追溯证据。
- 对关键词/属性查询提供一层可解释检索。

Obsidian 核心能力不等于 dense embedding 检索。语义向量索引和 rerank 必须由独立、可复现的检索层提供；Obsidian graph 信号只作为 hybrid retrieval 的一个特征。

### 2.5 为什么可能持续有效

- 固定底模已经具备通用语言和推理能力，主要短板是领域证据、市场时点、评判尺度与组织方式。
- 历史报告提供研究员真实使用过的数据视野、因果链和矛盾结构。
- PIT walk-forward 将“背答案”与“学会方法”分开。
- 平级、可衰减的 memory 避免一次错误经验永久污染系统。
- 统一 loss 让训练阶段与生产阶段使用同一把尺子。

### 2.6 失效条件

- 目标报告或其近重复在生成前泄漏。
- 同一报告的标题/摘要直接暴露结论。
- 目标和答案使用不同的特征抽取协议。
- judge 与 generator 共享同一偏差且没有校准样本。
- `S_data` 只奖励召回、不惩罚无依据的数据罗列。
- memory 只累积不衰减，或不同来源享有永久特权。
- 验证集参与 memory 更新或调参。
- 只在训练年份降低 loss，未见年份无改善。

## 3 参数词汇表

> `📖 用户决定` 表示已由用户明确；`[假设] 研究初值` 表示首轮实验预注册值，可通过训练集消融选择，但不得查看 test fold 后修改。

### 3.1 语料与切片

| 参数 | 含义 | 当前值 | 约束 | 来源 |
|---|---|---:|---|---|
| `corpus_horizon` | 历史语料跨度 | 约10年 | 以实际盘点为准 | 📖 用户决定 |
| `start_date_repro` | 首轮计划语料起点 | `2016-01-01` | CP1按实际完整覆盖修订 | [假设] 约十年窗口 |
| `end_date_repro` | 首轮计划语料终点 | `2025-12-31` | 使用最后一个完整自然年 | [假设] 约十年窗口 |
| `report_types` | 报告类型 | 市场回顾/专题/季度展望/年度展望等 | 允许多标签 | 📖 用户决定 |
| `semantic_chunk_tokens_min` | 默认语义块下限 | `200` | 按标题/段落/表格边界 | [假设] 研究初值 |
| `semantic_chunk_tokens_max` | 默认语义块上限 | `500` | 超长段落二次切分 | [假设] 研究初值 |
| `chunk_overlap_tokens` | 相邻块重叠 | `20–40` | 不跨报告 | [假设] 研究初值 |
| `atomic_span_tokens` | 原子证据/消融切片 | `20` | 不作为主检索单元 | 📖 用户原方案+消融 |
| `dedup_near_threshold` | 近重复聚类阈值 | 由100份标注集校准 | 不直接把余弦当概率 | [假设] 研究初值 |
| `cleaner_version` | 文本规范化版本 | `report_cleaner.v1` | NFKC、控制符与空白规范化，不摘要、不改写语义 | [假设] 实现契约 |
| `tokenizer_version` | 切片计数器 | `aqh_zh_lexical.v1` | CJK单字、字母数字串和标点的确定性近似token | [假设] 实现契约 |
| `near_dedup_hamming` | SimHash近重复候选阈值 | `<=3/64bit` | 仅标记候选簇，不在校准前自动删除 | [假设] 研究初值 |
| `minimum_document_tokens` | 短文档审计线 | `80` | 仅进入质量标签，不静默丢弃 | [假设] 研究初值 |
| `training_input_modality` | 训练主链输入模态 | `text_only` | 图片/OCR/视觉转录不得进入 OriginalDocument、Chunk、FeaturePack 或 memory | 📖 用户决定 |
| `article_text_matrix` | Article 正式消费入口 | `mac_cn_doc_article_pit_text` | 一行一篇；消费必须 `T=...` 且 `keep_ann=True` | 📖 用户决定 |
| `article_text_policy` | 正文来源策略 | `oracle_text_graph_only_v1` | 三代显式文本协议 + 源生 `V_BODY_HTML` 纯文本；不接项目侧视觉 enrichment | 📖 用户决定 |

### 3.2 检索

| 参数 | 含义 | 当前值 | 约束 | 来源 |
|---|---|---:|---|---|
| `meta_candidate_k` | meta 候选数 | `50` | 仅可见时点前 | [假设] 研究初值 |
| `keyword_candidate_k` | BM25/关键词候选数 | `50` | 仅可见时点前 | [假设] 研究初值 |
| `bm25_k1` | keyword baseline 词频饱和 | `1.2` | CP2前固定，不看目标得分修改 | [假设] 标准BM25初值 |
| `bm25_b` | keyword baseline 文档长度归一化 | `0.75` | CP2前固定，不看目标得分修改 | [假设] 标准BM25初值 |
| `dense_candidate_k` | dense 候选数 | `50` | 仅可见时点前 | [假设] 研究初值 |
| `rerank_chunk_k` | 最终证据块 | `12` | 必须保留来源引用 | [假设] 研究初值 |
| `expand_full_doc_k` | 可主动展开的全文数 | `3` | 由 evidence gap 触发 | [假设] 研究初值 |
| `retrieval_fusion` | 候选融合 | `RRF + calibrated reranker` | 不把原始相似度当概率 | [假设] 研究初值 |

### 3.2.1 Codex 标注执行

| 参数 | 含义 | 当前值 | 约束 | 来源 |
|---|---|---:|---|---|
| `llm_executor` | 正式训练LLM执行器 | `codex exec` | 生成、抽取、memory与judge统一；历史Qoder产物只作审计 | 📖 用户最新决定 |
| `training_llm_default_model` | 后续非权重训练默认模型 | `gpt-5.6-sol` | 所有正式训练角色及两臂须显式持久化；禁止跨模型比较 | 📖 用户最新决定 |
| `training_llm_reasoning_effort` | 正式训练推理强度 | `xhigh` | 生成、抽取、memory、judge与比较两臂保持一致 | 📖 用户最新决定 |
| `codex_mode` | 调用方式 | `exec --ephemeral --sandbox read-only --json --output-last-message` | 隔离临时cwd；真实command/file/tool事件即污染失败 | [假设] 实现契约 |
| `llm_attempts` | schema 失败后的最大调用次数 | `2` | 首次抽取 + 一次带错误信息的修复；CLI保留`qoder_attempts`兼容别名 | [假设] 研究初值 |
| `llm_timeout_seconds` | 单文档超时 | `600` | 超时进入 audit，可续跑；CLI保留`qoder_timeout_seconds`兼容别名 | [假设] 研究初值 |
| `llm_checkpoint_every` | 标注检查点频率 | `1 document` | 每篇完成后更新 CacheWriter parquet | [假设] 实现契约 |
| `feature_prompt_version` | 八段提示版本 | `report_feature_pack.v1` | target/answer 必须同版 | [假设] 实现契约 |
| `section_extractor_version` | 八段窄schema执行器 | `report_feature_section.v1` | 只改变执行拓扑；最终仍合并为report_feature_pack.v1 | [假设] CP2长输出失败修复 |
| `section_system_prompt_version` | 八段窄schema非交互系统提示 | `report_feature_section.system.v2` | 当前消息内联输入；禁Read/Bash/tool_call与虚构旁路文件 | [假设] Codex协议收口 |
| `section_input_protocol` | 八段窄schema输入传输 | `codex_stdin_ephemeral.v1` | 完整输入经stdin内联；隔离临时cwd且不依赖文件路径 | [假设] Codex协议收口 |
| `section_upstream_projection` | 后续段上游目录投影 | `section_upstream_catalog.v2` | 完整原文/span不删；第5段与末段只接收确定性上游语义/ID目录，验证仍用完整上游 | [假设] CP2尾延迟修复 |
| `generator_prompt_version` | 首个报告生成提示版本 | `report_generation.no_memory.v2` | control/context两臂同版；目标正文零进入；只读取当前消息内联输入 | [假设] Codex协议收口 |
| `generator_arms` | 首个生成对照 | `control_no_context, keyword_context_no_memory` | 同底模/问题/as-of；两臂memory均为none | [假设] CP2对照契约 |
| `memory_error_arm` | L1错误来源臂 | `keyword_context_no_memory` | 只学习未来memory实际叠加的检索基线；control仅作检索消融 | [假设] v0.57训练拓扑 |
| `memory_error_types` | 确定性ErrorCard类型 | `missing_target, extra_answer, low_fidelity, ungrounded_evidence` | 不让LLM自行决定哪些误差进入训练 | [假设] v0.57稳定算法 |
| `memory_low_fidelity_threshold` | 低保真匹配阈值 | `0.60` | 在读取2023前冻结；pair_score低于阈值才形成卡片 | [假设] v0.57研究初值 |
| `memory_error_cap_per_domain_type` | 单域单类错误上限 | `8` | 按severity降序、stable error_id排序，避免大域淹没其他能力 | [假设] v0.57上下文预算 |
| `memory_candidate_count` | 单次L1候选数 | `3–8` | 必须跨样本可执行、无样本专有事实、至少引用1张ErrorCard | [假设] v0.57上下文预算 |
| `memory_initial_half_life_days` | L1初始半衰 | `180` | 与统一生命周期算法一致 | 📖 用户确认的统一记忆规则 |
| `memory_validation_injection_mode` | 2023消融注入模式 | `l1_validation_candidate` | 仅验证候选，不等同L3生产冷启动 | [假设] v0.57防越级 |
| `memory_validation_token_budget` | 候选memory注入预算 | `1200 tokens` | activation_score降序、memory_id稳定排序；不得携带市场事实 | [假设] v0.57上下文预算 |
| `machine_label_sample_size` | 首轮机器预标规模 | `100` | 全量 prepare；只对样本调用 Qoder，其余保持 pending | 📖 SPEC.5.7 的100份校准计划 |
| `label_selector_version` | 分层选择器 | `stratified_label_sample.v1` | 年份×报告类型×Word/PPT×密度×质量状态，稳定 hash 轮询 | [假设] 实现契约 |
| `llm_workers` | Codex 并发数 | `2` | 正式训练默认2并发；CLI保留`qoder_workers`兼容别名 | [假设] 当前工作站资源约束 |
| `phrase_extractor_model` | 专业语言高召回提名模型 | `DeepSeek-V4-Flash` | 模型只返回5列候选TSV；业务schema由确定性程序验证 | [假设] 100篇v2对照实验 |
| `phrase_fallback_model` | 主提名器最终失败接管模型 | `Kimi-K3` | Flash用尽两次业务纠偏仍失败才调用；不与Flash无条件做全量并集 | [假设] 100篇v2对照实验 |
| `phrase_evaluator_model` | 专业语言严格裁决模型 | `Kimi-K3` | 最终全量只返回稳定ID、整数分数、route和短原因的窄TSV；不再使用GLM-5.2 | 📖 用户决定+全量实测 |
| `phrase_description_model` | 专业语言语境说明模型 | `Kimi-K3` | 只对accepted/borderline生成含义、适用与禁用语境；rejected说明字段保持空 | 📖 用户决定+全量实测 |
| `phrase_asset_workers` | 统一评价与说明并发 | `3` | qodercli三进程；单批失败保留checkpoint并按同输入重跑 | 📖 用户决定 |
| `phrase_prompt_version` | 专业短语候选提示版本 | `professional_phrase_candidates.tsv.v2` | 与原始响应、prompt hash和校验结果共同持久化 | [假设] 100篇v2对照实验 |
| `phrase_system_prompt_version` | 非交互角色约束版本 | `professional_phrase_candidates.tsv.system.v1` | 禁止委派、命令和Markdown围栏；只允许5列TSV或NO_CANDIDATE | [假设] 100篇v2对照实验 |
| `phrase_max_unit_chars` | 单个原文unit字符上限 | `8000` | 长文按原文边界切片并保留80字符重叠；span仍映射到全文 | [假设] 100篇v2生产切片 |
| `phrase_batch_documents` | 初始单批报告数 | `5` | 同时不超过24000字符；避免长上下文淹没低频短语 | [假设] 100篇v2实验 |
| `phrase_candidate_limit` | 单批短语候选上限 | `30` | 达到上限必须递归拆批，父批不进入最终候选表 | [假设] 100篇v2实验 |
| `phrase_seed_source` | 确定性词典种子 | 前100篇v1的97个machine accepted surface forms | 只提供原文候选，不继承旧decision，不视作人工gold | [假设] 100篇seed回扫实验 |
| `phrase_seed_scan_version` | 种子回扫版本 | `professional_phrase_seed_scan.v1` | 仅扫描当前`selected_for_run`；必须逐字命中并保存PIT/span/context | [假设] 实现契约 |
| `vision_qoder_models` | 视觉客观信息候选模型 | `GLM-5.2,Cantus` | 同一18页、同一提示、`reasoning-effort=max` | 📖 用户指定 |
| `vision_qoder_prompt_version` | 视觉提示版本 | `objective_image_extract.v2` | v1客观字段提示 + v2纯视觉system prompt；禁止主观解读 | [假设] 实验契约 |
| `vision_qoder_timeout_seconds` | 单图超时 | `600` | 超时保留失败checkpoint，不静默重试为其他模型 | [假设] 实验契约 |
| `vision_qoder_input_protocol` | 图片附件协议 | `jpeg_q90_max1300.v1` | 保持纵横比、最长边≤1300、不裁剪；裁定看源PNG | [假设] qodercli传输实测 |
| `vision_production_primary` | 历史视觉实验首层 | `Apple Vision OCR` | 已退出训练主链；仅保留 benchmark/回放证据 | 📖 用户最新决策 |
| `vision_production_secondary` | 历史视觉实验补漏 | `DeepSeek-OCR-2 cropped Free OCR` | 已退出训练主链；不得写入文本 matrix | 📖 用户最新决策 |
| `vision_core_fields` | 图片核心信息范围 | `main_text,page_type,legends,table_content` | 不含坐标刻度、曲线反演、趋势解读、来源/页脚 | 📖 用户决定 |
| `vision_core_route_version` | 困难页/区域路由 | `apple_core_gap_route.v1` | 只使用Apple文本、confidence、bounding box和确定性规则 | [假设] 实验契约 |
| `vision_core_crop_version` | OCR-2裁剪协议 | `apple_bbox_core_crop.v1` | 保留原图hash、裁剪坐标和合成顺序；不增强、不补字 | [假设] 实验契约 |
| `vision_core_fusion_granularity` | OCR-2生产融合粒度 | `apple_anchored_field_or_token` | 禁止整页/整段/整表替换；大表按行/单元格取并集 | [假设] v0.31.1实测门 |
| `vision_core_qoder_candidate` | 核心区域云模型候选 | `Qwen3.8-Max-Preview` | 与OCR-2复用同一10张裁剪图，`reasoning-effort=max` | 📖 用户指定 |
| `vision_core_qoder_prompt_version` | 核心区域视觉提示 | `objective_image_core_extract.v1` | 只含page_type/title/body_text/table/legends/unreadable | [假设] 配对实验契约 |
| `vision_core_codex_candidate` | 普通Codex视觉候选 | `gpt-5.6-luna` | 项目内normal agent、显式`model_reasoning_effort=low`、相同10张裁剪图 | 📖 用户指定 |
| `vision_core_codex_protocol` | Codex视觉调用协议 | `codex_normal_agent_core.v1` | read-only、ephemeral、JSON Schema；发生工具调用即判污染 | [假设] 配对实验契约 |

### 3.3 评价

| 参数 | 含义 | 当前值 | 约束 | 来源 |
|---|---|---:|---|---|
| `weight_logic` | 逻辑还原权重 | `0.30` | 固定 | 📖 用户决定 |
| `weight_conflict` | 核心矛盾权重 | `0.50` | 固定 | 📖 用户决定 |
| `weight_data` | 数据覆盖权重 | `0.20` | 固定 | 📖 用户决定 |
| `logic_edge_weight` | 因果边权重 | `0.50` | 固定 | 📖 用户决定 |
| `logic_chain_weight` | 完整链权重 | `0.30` | 固定 | 📖 用户决定 |
| `logic_condition_weight` | 条件/失效机制权重 | `0.20` | 固定 | 📖 用户决定 |
| `data_f_beta` | coverage 的 F-beta | `2` | 召回优先但惩罚罗列 | [假设] 研究初值 |
| `gold_feature_pack_n` | 人工校准报告数 | `100` | 按年份/类型分层 | [假设] 研究初值 |
| `gold_pair_split` | 校准/验证/审计 | `60/20/20` | audit 子集不可调参 | [假设] 研究初值 |
| `semantic_evaluator_version` | 首版结构语义评价器 | `semantic_structural_evaluator.v1` | LLM只判候选对；总分由确定性程序计算 | [假设] CP3冒烟 |
| `semantic_judge_model` | 候选对语义judge | `gpt-5.6-sol,xhigh` | 与generator独立会话、独立提示且不看arm；模型版本相同不代表角色或输入共享 | 📖 用户最新决定 |
| `semantic_score_grid` | judge子分取值 | `0,1,2,3,4` | 程序除以4；禁止自由连续总分 | [假设] 稳定输出 |
| `semantic_candidate_topk` | target→answer候选数 | `5` | char-TFIDF只召回，不参与得分 | [假设] 首轮算力约束 |
| `semantic_candidate_reverse_topk` | answer→target候选数 | `2` | 与正向候选取并集 | [假设] 首轮召回保护 |
| `semantic_judge_batch_size` | 单次窄TSV候选对 | `30` | Codex每次固定启动开销较高；每个pair_id仍恰好返回一次，失败批可换10条恢复 | [假设] Codex协议传输优化 |
| `semantic_judge_workers` | judge并发数 | `3` | Codex首批30对一次通过且分段抽取4并发全净；最终pair按ID确定性排序 | [假设] Codex协议吞吐实测 |
| `semantic_judge_attempts` | 单批运行时尝试 | `3` | 同一冻结输入重试，不改变语义标签 | [假设] v0.53网络恢复口径 |
| `data_semantic_class_weights` | 数据语义类别分值 | `1.00/0.70/0.40/0/0` | 顺序为same metric/same concept/proxy/unrelated/contradictory | [假设] 待gold校准 |
| `grounding_span_window_tokens` | claim引用邻域 | `40` | 只接受generation manifest允许的chunk_id；不跨报告 | [假设] 首轮确定性引用门 |

### 3.4 memory 生命周期

| 参数 | 含义 | 当前值 | 约束 | 来源 |
|---|---|---:|---|---|
| `memory_initial_half_life_days` | 初始半衰期 | `180` | 所有来源相同 | [假设] 研究初值 |
| `memory_min_half_life_days` | 最短半衰期 | `30` | 不永久固定 | [假设] 研究初值 |
| `memory_max_half_life_days` | 最长半衰期 | `1460` | 不永久固定 | [假设] 研究初值 |
| `l1_to_l2_support` | 普通候选最少独立支持 | `2` | 不同报告/任务 | [假设] 研究初值 |
| `l2_to_l3_valid_folds` | 晋级需改善的年份fold | `2` | 无分量显著退化 | [假设] 研究初值 |
| `memory_min_gain` | 晋级最小总分增益 | `0.01` | validation 上测量 | [假设] 研究初值 |
| `memory_component_tolerance` | 单分量最大允许退化 | `0.02` | logic/conflict/data 任一项 | [假设] 研究初值 |

### 3.5 训练停止

| 参数 | 含义 | 当前值 | 约束 | 来源 |
|---|---|---:|---|---|
| `max_memory_epochs` | 单年最大 memory 迭代轮数 | `10` | 只看 train/validation | [假设] 研究初值 |
| `early_stop_patience` | 验证集无改善容忍轮数 | `3` | test 不参与 | [假设] 研究初值 |
| `annual_refit` | 年度滚动训练 | `true` | 实时memory先转候选样本 | 📖 用户决定 |
| `online_memory_direct_rollover` | 实时memory直接进入下年训练 | `false` | 必须重走验证 | 📖 用户决定 |

## 4 因子定义

### 4.1 当前输出定义

当前研究输出不是股票因子：

\[
\operatorname{ResearchAgent}(Q,T,\Theta)
\rightarrow
\{\text{Report}, \text{FeaturePack}, \text{ScoreCard}, \text{Trace}\}
\]

- \(Q\): 在历史时点可合法构造的研究问题。
- \(T\): 严格的 as-of 时间。
- `Report`: Agent 生成的市场报告。
- `FeaturePack`: 八段压缩后的结构化表示。
- `ScoreCard`: 三分量得分、hard gate 与误差分解。
- `Trace`: 检索、全文展开、memory 注入和引用链。

若未来要输出可交易信号，必须新增：

1. 数值型截面输出定义。
2. 高/低值方向与经济含义。
3. matrix Dependency。
4. P13 时点和费率口径。
5. FactorRunner/backtest/standard 契约。

### 4.2 Forward：数据到报告

#### F1. 报告标准化

每篇报告生成三种投影：

1. `OriginalDocument`: 去重后的完整 Markdown 正文和完整元数据。
2. `ReportFeaturePack`: 八段压缩、EvidenceItem、ConflictCard、CausalGraph 和来源 span。
3. `RetrievalChunk`: 结构化语义块及其 embedding；20-token atomic span 仅用于证据定位和消融。

三种投影共享稳定 `doc_id`、`content_hash`、`dedup_cluster_id` 和 `publish_ts`。
Article 的 `publish_ts` 必须原样来自正式根
`MAC.T_MAC_APP_ARTICLE.V_PUBLISH_TIME`，不得用 Article/Text/Component 的
`V_CREATE_TIME` 或 `V_UPDATE_TIME` 回填；这些更新时间只参与 raw 增量运维，
不参与报告 PIT 排序。

#### F2. 历史问题重建

对目标报告 \(D_i\)：

1. 仅使用不会泄漏结论的标题、发布日期、报告类型和公开背景构造 \(Q_i\)。
2. 若标题包含结论，先由固定 neutralizer 改写为中性问题。
3. 目标报告、同源摘要、翻版、近重复、后续修订和引用其结论的材料全部从检索库排除。
4. 检索过滤 `publish_ts < target_publish_ts`；同日材料只有具备可靠时分秒且早于目标时点才可见，否则一律不可见。

#### F3. Hybrid retrieval

候选信号：

- meta 语义匹配。
- BM25/关键词匹配。
- dense chunk 匹配。
- Obsidian wiki-link/backlink/graph 邻接。
- 日期距离、报告类型、专题和来源质量。

先做时间硬过滤，再并行召回，通过 RRF 合并，最后使用固定 reranker。最终上下文仅注入 top-k 证据块及其引用；完整正文不默认注入，Agent 只有在证据不足时才主动展开少量全文。

#### F4. 冷启动上下文

冷启动上下文由以下内容编译：

1. AGENTS.md 系统级约束。
2. 当前任务和 as-of 边界。
3. 通过生命周期门控的 L3 training memory。
4. 当前封版周期允许使用的 L3 online memory。
5. 本次检索到的证据块目录。
6. 输出 schema、引用规则和 hard gate。

“检索证据”是任务级上下文，不属于全局冷启动 memory。

### 4.3 统一特征 schema

#### EvidenceItem

```yaml
evidence_id: stable_id
surface_text: 原报告中的短证据概述
economic_concept: 标准化经济概念
entity_scope: 市场/资产/行业/公司/区域
indicator: 指标或可观察变量
source: 数据或观点来源
time_range: 证据覆盖期
frequency: 日/周/月/季/年/事件
value_or_direction: 数值、变化方向或状态
comparison_basis: 同比/环比/历史分位/横向比较
evidence_role: 驱动/约束/验证/反证/背景
source_spans: [span_id]
confidence: 0_to_1_calibrated
```

#### CausalEdge

```yaml
edge_id: stable_id
source_node: 原因
relation: 推动/抑制/传导/反馈/条件化
target_node: 结果
sign: positive/negative/mixed
lag: 时间滞后
conditions: [成立条件]
failure_conditions: [失效条件]
evidence_refs: [evidence_id]
```

#### ConflictCard

```yaml
conflict_id: stable_id
force_a: 力量A
force_b: 力量B
binding_constraint: 真正约束
dominant_force: 当前主导力量
transmission_path: [causal_edge_id]
time_horizon: 作用期限
resolution: 当前如何演化或解决
reversal_signal: [可观察反转信号]
evidence_refs: [evidence_id]
```

### 4.4 数据覆盖评分

文字相等不用于判断数据命中。目标和答案的 EvidenceItem 先做候选召回，再由固定 cross-encoder/NLI 分类：

- `same_metric`: 同指标，来源表述可不同，满分。
- `same_concept_different_measure`: 同概念但度量不同，部分得分。
- `valid_proxy`: 合理代理变量，低权重得分。
- `unrelated`: 不得分。
- `contradictory_scope`: 时间、实体、单位或方向冲突，得分为零。

候选对还必须通过时间、实体、方向、单位和比较基准的确定性检查。最终用最大权重二分图/Hungarian matching 做一对一对齐，禁止一个答案 EvidenceItem 重复覆盖多个目标 EvidenceItem。

令目标证据权重为 \(w_i\)，匹配得分为 \(m_i\)：

\[
Recall_w =
\frac{\sum_i w_i m_i}{\sum_i w_i}
\]

\[
Precision_w =
\frac{\sum_j \hat{w}_j \hat{m}_j}{\sum_j \hat{w}_j}
\]

\[
S_{data}=F_2(Precision_w, Recall_w)
\]

F2 让覆盖优先，但通过 grounded precision 防止为了覆盖率无依据地罗列数据。

### 4.5 逻辑还原评分

目标和答案由同一版本 extractor 转成 CausalGraph：

\[
S_{logic}
=0.50S_{edge}
+0.30S_{chain}
+0.20S_{condition}
\]

- \(S_{edge}\): 因果节点语义对齐后，比较关系、方向、滞后和证据支持。
- \(S_{chain}\): 比较从驱动到市场结论的完整路径；只匹配零散边不能替代完整链。
- \(S_{condition}\): 比较成立条件、边界、失效机制和反转触发。

图匹配先做节点语义对齐，再做结构匹配，不直接计算整篇文本相似度。

### 4.6 核心矛盾评分

\[
S_{conflict}
=0.30S_{forces}
+0.30S_{constraint}
+0.25S_{dominance}
+0.15S_{reversal}
\]

- \(S_{forces}\): 是否识别相互竞争的主要力量。
- \(S_{constraint}\): 是否找到真正的 binding constraint，而不是复述现象。
- \(S_{dominance}\): 是否判断当前主导力量、传导路径和时间尺度。
- \(S_{reversal}\): 是否给出可观察的解决/反转条件。

ConflictCard 使用一对一最大权重匹配。若答案罗列许多矛盾但未识别主导力量，`S_dominance` 接近零。

### 4.7 总 loss 与 hard gate

\[
S_{total}
=0.30S_{logic}
+0.50S_{conflict}
+0.20S_{data}
\]

\[
L_{semantic}=1-S_{total}
\]

hard gate 不被平均分抵消：

| hard gate | 判定 | 结果 |
|---|---|---|
| `future_leakage` | 使用目标时点之后的报告/数据 | 样本无效，`loss=1` |
| `target_leakage` | 目标正文、摘要或近重复进入生成上下文 | 样本无效，`loss=1` |
| `unsupported_numeric_claim` | 数值、日期或方向性事实没有 evidence 引用 | 对应 claim 计零并记录 groundedness 错误 |
| `citation_contradiction` | 引用与结论的实体/时间/方向冲突 | 对应 claim 计零 |
| `schema_failure` | 八段压缩无法解析或引用悬空 | 样本无效，重新抽取一次；仍失败则 `loss=1` |
| `model_protocol_mismatch` | 两臂或target/answer未使用并持久化同一`codex/gpt-5.6-sol/xhigh`协议 | 样本无效，不计算跨协议增益 |

最终 ScoreCard 必须同时保存：

- 三个主分量及子分量。
- hard gate。
- target/answer 匹配对。
- 未覆盖目标项。
- 无依据答案项。
- evaluator、extractor、prompt 和索引版本。

#### 4.7.1 首版结构语义评价器

CP3 冒烟不把整篇报告或完整 FeaturePack 直接交给 judge 报总分。评价单位固定
为 target/answer 的结构化项：

1. `EvidenceItem`；
2. `CausalEdge`；
3. `CausalChain`；
4. 从 edge/chain 展开的 `condition` 与 `failure_condition`；
5. `ConflictCard`。

候选生成使用中文字符2–4 gram TF-IDF：每个 target 保留前5个 answer，每个
answer反向保留前2个 target，再合并规范化概念完全一致候选。这个相似度只用于
减少 judge 配对量，不写入任何 pair score。核心矛盾和完整链数量较小时允许全
笛卡尔候选，避免候选器漏掉无字面重合的语义同义项。

`gpt-5.6-sol/xhigh` judge 每批只读候选对 JSONL，并按固定9列竖线TSV返回
`pair_id / verdict / score_a..score_e / contradiction / rationale`。所有子分
只能取整数0–4；程序校验 pair_id 完整覆盖、无重复、无额外行。judge 不看
arm 名称、不看BM25分数、不看最终总分，也不能改变 target/answer ID。

确定性配对与汇总：

- Evidence verdict 权重：
  `same_metric=1.00`、
  `same_concept_different_measure=0.70`、
  `valid_proxy=0.40`、
  `unrelated=0`、
  `contradictory_scope=0`。scope/time/direction/comparison-basis 子分的均值
  作为兼容系数；`contradiction=true` 时 pair 直接为0。Hungarian最大化pair
  总分，再以 target/answer 两侧均匀权重计算 precision、recall 和 `F2`。
- Edge pair =
  `0.25 source_node + 0.25 target_node + 0.20 relation +
  0.15 sign_lag + 0.15 evidence_support`。
- Chain pair =
  `0.20 initial_driver + 0.50 ordered_path +
  0.20 terminal_conclusion + 0.10 conditions`。
- Condition pair =
  `0.80 semantic_meaning + 0.20 condition_kind`；target/answer同时无条件时为1，
  只有一侧为空时为0。
- Conflict pair 直接保留
  `forces/constraint/dominance/reversal` 四个子分；Hungarian按
  `0.30/0.30/0.25/0.15` 加权总分选配对，再在同一配对上分别计算四个对称F1。
- Edge、Chain、Condition 的集合分均采用
  `2 * matched_score_sum / (target_count + answer_count)`；这等价于均匀权重下
  precision/recall的调和平均，既惩罚漏项，也惩罚无关罗列。

首次结果必须标记 `machine_proxy_uncalibrated`：目标 FeaturePack 和 pair judge
均尚未用100份人工gold完成校准。它可以比较同一生成器、同一目标、同一judge下
两个arm的方向性差异，但不能据此声称专业能力已被正式证明。

### 4.8 Backward：误差到 memory

每个错误先被归纳为可执行经验：

```yaml
memory_id: stable_id
statement: 可执行、可验证的经验
trigger_pattern: 何时调用
recommended_action: 应采取的动作
anti_pattern: 要避免的动作
evidence_refs: [sample_id_or_rule_event]
provenance_scope: training/online
lifecycle_state: L1/L2/L3
created_at: timestamp
last_validated_at: timestamp
half_life_days: number
activation_score: number
success_count: number
failure_count: number
validation_folds: [year]
conflicts_with: [memory_id]
```

memory 不按“成功/失败/理论”等内容先验分桶。tag、topic、关系和冲突在抽取后生成。

#### 生命周期算法

激活分：

\[
A_m(t)=
\sum_k q_k\cdot 2^{-\frac{t-t_k}{H_m}}
\]

- \(q_k\) 由证据质量、独立样本数和 validation 增益组成。
- 初始半衰期 `180` 天。
- 验证成功后半衰期最多翻倍至 `1460` 天。
- 验证失败后半衰期减半，最低 `30` 天。

晋级/降级：

1. 新经验进入 L1。
2. 普通 L1 在两个独立样本重复出现，或一次确定性消融证明 validation 有正增益后，进入 L2。
3. L2 在至少两个年度 validation fold 上使 `S_total` 提升不少于 `0.01`，且任一主分量退化不超过 `0.02`，进入 L3。
4. 确定性审计器确认发生 AGENTS.md P0–P14 同级硬约束事件时，对应经验可直接进入 L3；该条仍使用相同半衰和降级算法，不永久固定。
5. L3 连续两个审计周期低于激活阈值或带来负增益，降回 L2；L2 也可降回 L1。
6. 相互冲突的 memory 不通过删除解决，保留冲突边，由适用条件和验证表现决定注入。

### 4.9 完整金融报告八段压缩提示

以下提示词是 `report_feature_pack_prompt.v1` 的规范原文。它同时用于目标报告和 Agent 生成报告；两者必须使用同一版本。`<analysis>` 只允许输出覆盖审计摘要，不要求也不保存自由展开的隐含思维过程。

```text
你的任务是把一篇金融研究报告压缩为详细、可追溯、可用于训练评价的八段式 ReportFeaturePack。
请特别关注报告的研究意图、引用数据、市场状态、核心矛盾、因果逻辑、结论边界、修正与未决问题。
压缩结果必须足够完整，使另一个 Agent 在看不到原报告的情况下，仍能理解报告如何从证据走到结论；同时不得补写原文没有的信息。

输入：
- document_id
- title
- publish_ts
- report_type
- authors_or_institution
- full_text
- optional_taxonomy
- optional_source_span_map

通用要求：
1. 严格使用 publish_ts 当时可见的信息；不要用事后知识修正原报告。
2. 事实、数字、方向判断、因果边、核心矛盾和结论必须引用 source_span_id。
3. 原文没有写明时输出 null、unknown 或 unresolved，不要猜测。
4. 同一个概念可以有不同表述。保留 surface_text，同时抽取 standardized_concept。
5. 区分“报告事实”“作者判断”“你的结构化归纳”；不得把归纳伪装成原文事实。
6. 保留反证、限定条件、失效机制、被否定的路线和报告内部修正。
7. 不以整篇摘要代替结构化抽取；所有关键主张都必须进入 claim_coverage_ledger。
8. 输出只能包含一个 <analysis> 块和一个 <report_feature_pack> JSON 块。

在最终结果前，用 <analysis> 标签输出简短覆盖审计。该块只写：
- 是否覆盖全部核心章节；
- 是否每个数值和方向判断都有来源；
- 是否存在相互冲突但尚未解决的主张；
- 是否区分事实、推断和结论；
- 是否存在无法压缩而可能影响结论的信息。
不要在 <analysis> 中输出自由展开的逐步思维过程。

最终输出严格包含以下八段，不增加第九段：

1. Primary Request and Intent / 研究请求与意图
   - report_objective：报告试图回答什么问题。
   - decision_context：服务什么投资、市场判断或研究决策。
   - scope：市场、资产、行业、公司、区域。
   - as_of_boundary：报告可见时间边界。
   - horizons：短/中/长期时间尺度。
   - explicit_questions：原文明确问题。
   - implicit_questions：只有在证据充分时填写的隐含问题。

2. Key Market Concepts and Regime / 关键概念与市场状态
   - concepts：术语、变量、专题和标准化概念。
   - market_regime：增长、通胀、流动性、风险偏好、政策、盈利等状态。
   - regime_evidence_refs：支持状态判断的证据。
   - historical_comparisons：原文使用的历史阶段或横向比较。
   - assumptions：报告成立所依赖的显式假设。

3. Reference Data and Evidence / 参考数据与证据
   - evidence_items：逐项输出 EvidenceItem：
     evidence_id, surface_text, standardized_concept, entity_scope,
     indicator, source, time_range, frequency, value_or_direction,
     comparison_basis, evidence_role, source_span_ids, confidence。
   - data_coverage_map：按宏观、流动性、政策、产业、盈利、估值、
     交易行为、海外、风险事件等视野列出 covered/not_covered/not_applicable。
   - evidence_conflicts：不同来源、时间或口径之间的冲突。
   - missing_data：原报告承认缺失但会影响结论的数据。

4. Core Conflicts / 核心矛盾
   - conflict_cards：逐项输出：
     conflict_id, force_a, force_b, binding_constraint, dominant_force,
     transmission_path, time_horizon, resolution, reversal_signals,
     evidence_refs, source_span_ids。
   - primary_conflict_id：只能指定一个当前最核心矛盾；若原文无法判断则为 null。
   - conflict_hierarchy：主矛盾与次级矛盾的依赖关系。
   - unresolved_conflicts：报告未解决或自相矛盾的部分。

5. Causal Logic and Problem Solving / 因果逻辑与问题求解
   - causal_nodes：原因、中介变量、结果。
   - causal_edges：逐项输出：
     edge_id, source_node, relation, target_node, sign, lag,
     conditions, failure_conditions, evidence_refs, source_span_ids。
   - complete_chains：从初始驱动到市场/资产结论的完整因果路径。
   - alternatives_considered：报告考虑过但否定、弱化或未选择的解释。
   - problem_solving_process：报告如何排除替代解释、处理数据矛盾并形成判断。
   - logic_gaps：缺边、跳步、循环论证或证据不足的位置。

6. Conclusions and Market Mapping / 结论与市场映射
   - conclusions：逐项输出：
     conclusion_id, claim, horizon, confidence, evidence_refs,
     causal_chain_refs, conflict_refs, source_span_ids。
   - asset_mapping：结论对市场、风格、行业、资产或因子的映射。
   - direction_and_magnitude：仅保留原文明确给出的方向和幅度。
   - priority_order：报告结论的优先级。
   - actionability：哪些结论可观察、可验证、可进一步因子化。
   - non_conclusions：原文明确不支持的结论。

7. Errors, Revisions, Invalidations and Pending Questions / 修正、失效与未决问题
   - corrections：报告内部对先前判断、数据或方法的修正。
   - disputed_claims：存在反证、口径争议或证据冲突的主张。
   - invalidation_conditions：使因果链、核心矛盾或结论失效的条件。
   - reversal_signals：需要持续观察的反转指标。
   - pending_questions：报告未解决但会改变判断的问题。
   - all_material_claims：列出报告所有会影响结论的主张ID，
     并标记已进入 evidence/conflict/causal/conclusion 的哪一处；
     不允许只保留与最终结论一致的主张。

8. Current State, Provenance and Handoff / 当前状态、溯源与交接
   - current_dominant_view：截至报告时点的主导判断。
   - current_working_model：用最短文字说明“数据→因果→矛盾→结论”。
   - provenance：
     document_id, title, publish_ts, report_type, authors_or_institution,
     extractor_version, prompt_version。
   - source_span_index：本次引用过的全部 source_span_id。
   - compression_coverage：
     covered_claim_count, total_material_claim_count, uncovered_claim_ids。
   - uncertainty_register：无法确认、无法对齐或可能丢失的信息。
   - next_step：与报告当前工作直接相关、且由 pending_questions 或
     reversal_signals 推导出的下一项验证动作；没有则为 null。

严格 JSON schema：
<report_feature_pack>
{
  "schema_version": "report_feature_pack.v1",
  "document_id": "...",
  "sections": {
    "1_primary_request_and_intent": {},
    "2_key_market_concepts_and_regime": {},
    "3_reference_data_and_evidence": {},
    "4_core_conflicts": {},
    "5_causal_logic_and_problem_solving": {},
    "6_conclusions_and_market_mapping": {},
    "7_errors_revisions_invalidations_pending": {},
    "8_current_state_provenance_handoff": {}
  }
}
</report_feature_pack>
```

### 4.10 抽取与评价隔离

- generator 不读取目标报告。
- extractor 可以在生成完成后分别读取目标报告和生成报告。
- target 与 answer 使用相同 prompt/schema，但独立运行。
- 对关键样本执行双抽取；若结构差异超过阈值，交给固定 adjudicator。
- evaluator 不输出笼统的“像/不像”，只处理 EvidenceItem、CausalGraph 和 ConflictCard 的匹配。
- 100份人工 FeaturePack 用于校准抽取、语义对匹配和 judge 偏差；audit 子集不可用于改 prompt。

### 4.11 专业表达摘录与生成期语境门控

专业表达学习是语言呈现层，不改变 SPEC.2.1 对专业能力的定义，也不增加总 loss
分量。报告仍先满足数据覆盖、逻辑还原和核心矛盾；短语不能为证据缺失、逻辑跳步
或错误结论加分。

首轮实验使用 `Article.V_ID=3..20` 的18篇 resolved canonical Article，
通过 `qodercli -m GLM-5.2` 和
`exploration/prompts/professional_phrase_extract.v1.txt` 摘录候选。候选只允许：

1. 市场共同命名或组合简称；
2. 具有固定市场机制含义的行业行话；
3. 能压缩研究逻辑的成语化、俗语化或交易台表达；
4. 作者自定义但边界明确、可以迁移的凝练短语。

普通金融名词、标准技术指标、研究方法、市场实体分类和泛化修辞不得混入同一
词库；它们进入各自的概念本体或标签表，通过关系连接。

Qoder 输出不是合法证据。确定性校验器必须用绑定 `document_id` 对 canonical
正文执行逐字匹配，并核对 title、publish_ts、source span 和 content hash。
短语身份与引文质量分开：

1. `document_id + surface_text + title + publish_ts` 任一不匹配即拒绝，不能用模型
   置信度覆盖。
2. 身份通过但 `evidence_context` 因引号、空白或截句不精确时，允许从 canonical
   正文按短语位置确定性重建最短充分语境，并记录 `context_reconstructed=true`。
3. 原始语境命中率继续单独报告，重建不得回改模型 grounding 指标。

首轮实测中模型对“区间思维”和“赚钱效应”给出正确引文但错误 document_id；
100篇实验中又出现“周期搭台，成长唱戏”“维稳窗口”短语身份正确、完整语境因
引号规范化失败，两种错误证明身份门和语境质量不能合并。

每个合法候选至少保存：

```yaml
phrase_id: sha256(normalized_phrase + sense_id)
surface_forms: [原文逐字形式]
normalized_phrase: 归一词形
sense_id: 同形词义编号
meaning_in_context: 原文直接支持的含义
inference: 编辑或行业常识推断
use_when: 允许使用的语境
do_not_use_when: 失效或误用条件
evidence_refs: [document_id, publish_ts, source_span_id, content_hash]
observed_document_count: 独立报告数
observed_author_count: 独立作者数
first_seen_ts: 最早证据
last_seen_ts: 最近证据
extractor_model: DeepSeek-V4-Flash
fallback_model: Kimi-K3
prompt_version: professional_phrase_candidates.tsv.v2
system_prompt_version: professional_phrase_candidates.tsv.system.v1
identity_validation_status: exact_match_passed/failed
context_validation_status: exact/context_reconstructed/failed
```

生成期先按专题、市场状态、资产和时间尺度检索，再通过 `use_when` 与
`do_not_use_when` 过滤。允许返回零条，禁止为了“去 AI 味”强制插入；同一段只
使用一个真正压缩逻辑的表达，并在 trace 中保存 phrase_id 和证据，但正文通常
不展示词源引用。生成后审计误用、堆砌、时代错配和脱离原文含义。

首轮审阅材料保存于
`exploration/terminology/article_v_id_le_20_phrase_review.v1.md`：11个严格候选、
6个边界候选、5个拒绝样例；未发现“茅指数”式 A 类共同命名。该结果只用于校准
抽取边界，不写入训练 memory，也不解除当前 FeaturePack 机器标注暂停状态。

第二轮材料保存于
`exploration/terminology/article_pit_first_100_phrase_review.v1.md`，完整结构化
结果位于
`.data/cache/panyue_agent_market_research_training_phrases/article_pit_first_100_v1/`。
100篇正文生成330条原始提名，310条通过身份门，归并为275个词义；类型化裁决后
16个专名/简称、42个专业表达、39个市场行话概念通过，共97个 machine accepted，
另有42个边界候选。

类型是抽取后的检索投影，不是 memory 先验分类，也不产生生命周期特权：

- 专名/简称门评价共同指代、非字面命名、指代清晰和时间边界；
- 专业表达门评价非普通性、逻辑压缩、含义边界、市场专业性和迁移性；
- 市场行话概念门评价行话辨识度、稳定机制、概念边界和可操作性；
- 出现次数、独立作者数和跨阶段支持单列 `support_state`，不与词义合法性混为
  一个分数。

模型输出协议采用“高召回提名、窄输出、确定性组装”：Flash/Kimi 候选层读取
原文只返回
`document_id|surface_text|normalized_phrase|category|confidence`；最终
Kimi 评价层只返回稳定 phrase_id 的窄 TSV。丰富 schema、原文 span、hash、
route、证据聚合和 decision 全由确定性代码组装。

第三轮以相同PIT最早100篇测试候选TSV v2。Kimi-K3的20个初始批全部首轮业务
schema合规，407条均逐字命中原文；Flash的纯5列结构20/20合规，但加入
document_id和逐字原文门后首轮仅15/20。Flash的5个初始失败批均经携带逐行错误
的第二次调用修复；触顶拆批后的一个子批连续两次仍失败，继续二分后两个叶子
通过，最终有效叶子26/26、候选432条。Flash对既有97条machine accepted归一词
召回73条，高于Kimi的67条。因此“schema最稳模型”明确为Kimi，但全量主提名器
仍用召回更高且更快的Flash，Kimi只接管无法修复的批次。完整证据见
`exploration/terminology/article_pit_first_100_phrase_model_comparison.v2.md`。

为避免新提示词对已知有效词形产生回归遗漏，候选层之后增加确定性seed回扫：
读取前100篇v1中97个machine accepted词组的canonical surface forms，只在当前
运行`document_manifest.selected_for_run=true`的正文中逐字扫描。新增 occurrence
保存seed来源、旧裁决审计字段、document_id、全文位置、PIT状态和上下文，但旧
裁决不进入本轮决策列。前100篇回扫得到298个seed exact occurrence，其中207个
为Flash基础候选未覆盖，合并后639个occurrence、403个词组，并恢复97/97既有
词形。该轮403组曾经过GLM统一评价，只作为前100篇提示与seed协议的历史对照；
这一步提高召回，不构成永久白名单，也不把GLM裁决继承到最终全语料资产。

全语料生产继续使用同一候选TSV v2与确定性证据门。6,983篇canonical文档中，
4,835篇有正文并进入抽取，2,148篇以`missing_content`保留在manifest。Flash
主提名与Kimi接管共同完成1,120个有效叶子批；165个触及30条上限的父/中间批
被递归拆分并只保留审计，最终无失败叶子、无未解触顶批，形成17,276条基础
occurrence。97个历史machine-accepted词形仅作为surface seed逐字回扫：
新增2,047条不重复occurrence，合并后为19,323条、9,766个归并词组；旧decision
不进入本轮裁决。

最终专业性评价、类型裁决和语境说明不再使用GLM-5.2，统一由
`qodercli -m Kimi-K3`三进程执行。245个评价批与151个说明批全部通过schema和
逐ID覆盖校验，得到：

| 决策 | 数量 |
|---|---:|
| `accepted_jargon` | 1,507 |
| `accepted_expression` | 690 |
| `accepted_alias` | 448 |
| `borderline_jargon` | 599 |
| `borderline_expression` | 1,064 |
| `borderline_alias` | 213 |
| `rejected` | 5,245 |

accepted合计2,645，borderline合计1,876。全部19,323条occurrence均能按保存的
字符偏移逐字回到canonical正文；group/evaluation/asset三表的9,766个phrase_id
一一对应。accepted/borderline的`meaning_in_context/use_when/do_not_use_when`
完整，rejected说明字段为空但保留评价理由和原文证据。前100篇97个seed经Kimi
重新裁决后有7个被拒绝，证明旧裁决没有形成白名单。

## 5 数据合约

### 5.1 数据接入边界

Oracle 中的文本不能由 factor 研究代码直接读取。正式实验前必须由匹配的数据源 skill 完成：

1. 源表、字段、权限、发布日期语义和正文格式盘点。
2. 去重前的 raw 落地及字段字典。
3. 将可消费的文本和标签转入项目允许的数据层。
4. 生成可追溯 `doc_id`、`source_record_id` 和 `content_hash`。

MAC 数据当前通过 `auto-data:mkt` 的 canonical `mac_export.py` 搬运。该脚本与
`mkt_export.py` 的连接配置、DATASETS 和输出包相互隔离：MAC 使用独立 JSON
配置或 `MAC_ORACLE_*` 环境变量，MKT exporter 不包含任何 `mac_*` 数据集。
本地导入后，MAC 作为独立 raw source 落在 `.data/raw/mac/`，不再嵌套于 MKT。
首次 full snapshot 在 manifest/MD5 全部通过后完成分区化安装；后续
incremental package 只传输时间窗口内发生变化的行，本地按表主键 upsert，
重新压实受影响分区并在全源校验通过后原子切换。更新不得简单追加 parquet，
不得让同一主键跨分区保留多个版本。
已存在合规 raw base 时，允许为新增或需要完整对账的单张/部分表接收
`export_mode=full` 包：包内目标表按源端 full 快照完整替换，未包含的 base 表
原样进入新 source；整个 source 重新分区、生成数据字典并通过主键与根状态审计
后再原子切换。该模式不是 incremental upsert，目标表中源端已删除的主键也会
随 full 覆盖消失。11→13 表迁移期间 `Topic` 与 `TopicItem` 可分批到达；
缺失的一张保持显式 optional/migration 状态，不伪造空表。
若 `Topic` 的完整快照已经作为竖线分隔的全量文本表保存在本项目
`MAC库核心数据表以及其相应关系.md` 的 `### Topic` 区段，可由 data skill
确定性解析为单表 full staging 包；解析器必须校验固定 14 列、15 位主键唯一性、
行数和字段顺序，并把源文档相对路径、区段名和区段 SHA256 写入 package
manifest。之后仍须经过与 Oracle 导出包完全相同的 manifest/文件 hash 校验、
raw 分区和 source 原子切换，不允许脚本绕过 importer 直接写 raw parquet。
`factor/.../exploration` 只调用 canonical 构建器，不建立 Oracle 连接、不读取
`.data/raw`。

#### 5.1.1 完整 raw 与正式发布根节点

raw 必须保留复原报告所需的历史支持行，正式发布过滤移动到 canonical corpus
构建阶段：

- `Article`、`ArticleBody` 和 `ItemStructure` full snapshot 保存源表完整行，不在
  Oracle 导出 SQL 中先裁掉非正式根或孤立历史节点。
- `Report` 仍可只导出正式发布根；其正文支持表 `ItemStructure/Component/Text`
  必须是完整快照或具有等价覆盖。
- corpus 输出中的 Article/Report 根使用相同确定性过滤：

```text
V_VISIBLE = '1'
AND numeric(V_VALID_ID) >= 7
AND numeric(V_LEVEL_ID) <= 4
```

`V_PUBLISH_TIME` 缺失不静默删除，而是在本地 audit 中标记；这样可区分“状态为
已发布但时间脏数据”和真正未发布记录。raw snapshot 审计分别报告
`formal_root_count` 与 `support_row_count`，不再把非正式 Article 支持行视为
过滤违规。

#### 5.1.2 MAC 源表与 raw 落点

| dataset key | Oracle 表 | 主键 | 分区时间 |
|---|---|---|---|
| `mac_article` | `MAC.T_MAC_APP_ARTICLE` | `V_ID` | 原生 `V_UPDATE_TIME`；完整源表，含正式根与历史/内容支持行 |
| `mac_article_body` | `MAC.T_MAC_APP_ARTICLE_BODY` | `V_ARTICLE_ID,V_COMPONENT_ID` | 所属任意 Article 的 `V_UPDATE_TIME`；完整连接表 |
| `mac_report` | `MAC.T_MAC_APP_REPORT` | `V_ID` | 原生 `V_UPDATE_TIME` |
| `mac_structure` | `MAC.T_MAC_APP_ITEM_STRUCTURE` | `V_ID` | 原生 `V_UPDATE_TIME`；完整源表，按 `V_ITEM_ID/V_APP_ID` 显式连接内容实体 |
| `mac_component` | `MAC.T_MAC_APP_COMPONENT` | `V_ID` | 原生 `V_UPDATE_TIME` |
| `mac_text` | `MAC.T_MAC_APP_TEXT` | `V_ID` | 原生 `V_UPDATE_TIME` |
| `mac_chart` | `MAC.T_MAC_APP_CHART` | `V_ID` | 原生 `V_UPDATE_TIME` |
| `mac_chart_custom` | `MAC.T_MAC_APP_CHART_CUSTOM` | `V_ID` | 原生 `V_UPDATE_TIME` |
| `mac_filter` | `MAC.T_MAC_APP_FILTER` | `V_ID` | 原生 `V_UPDATE_TIME` |
| `mac_filter_control` | `MAC.T_MAC_APP_FILTER_CONTROL` | `V_FILTER_ID,V_CONTROL_ID` | Filter/Control 两端 `V_UPDATE_TIME` 的最大值 |
| `mac_control` | `MAC.T_MAC_APP_CONTROL` | `V_ID` | 原生 `V_UPDATE_TIME` |
| `mac_topic` | `MAC.T_MAC_APP_TOPIC` | `V_ID` | 原生 `V_UPDATE_TIME` |
| `mac_topic_item` | `MAC.T_MAC_APP_TOPIC_ITEM` | `V_TOPIC_ID,V_ITEM_ID,V_APP_ID`（逻辑复合键） | 原生 `V_UPDATE_TIME` |
| `mac_image` | `MAC.T_MAC_APP_IMAGE` | `V_ID` | 原生 `V_UPDATE_TIME`；raw 只保留 Oracle 原字段，`V_PATH` 对应文件独立进入 static 资产包 |

每张表的 parquet 都只包含 Oracle 原字段的小写投影；分区信息只存在于目录和
manifest，不向源表行注入伪字段。Image 也不得写入 Base64、下载 URL、下载状态
或文件 hash 等传输字段，原始 `V_PATH` 不做覆盖。raw 目录契约为：

```text
.data/raw/mac/<table>/
├── history/year=YYYY/data.parquet
├── recent/date=YYYY-MM-DD/data.parquet
├── undated/data.parquet
└── README.md
```

静态图片二进制不属于 raw 表。`mac_export.py` 只搬运14张 Oracle 表，不访问
MinIO 或内部图片站点。`mac_static_export.py` 消费 canonical 生成的静态资产
清单，在内网独立搬运 Article HTML、全量 CustomChart cover 与可选 Image.V_PATH。
静态包使用独立 package kind 和本地路径/索引契约：

```text
.data/static/
├── software/
│   └── <resolved_minio_object_key>
├── http/
│   └── <url_request_id>/<filename>
├── inline/
│   └── <request_id>.<ext>
├── mac_static_asset_index.parquet
└── manifests/
    └── <export_id>.json
```

静态包与 Oracle raw 包使用独立 manifest 和 package kind。static 文件不能
回写进 raw parquet。默认包只传二进制和索引；`--include-base64` 可额外生成
兼容传输文件，但 importer 必须逐对象验证其与二进制 SHA256/bytes 一致，
Base64 不进入 raw、canonical cache 或 Web JSON。MinIO 文件的相对路径是稳定
对象身份；payload SHA256 仅作下载完整性校验、内容重复审计和变更识别，不建立
`objects/<sha256>` 存储层，也不把多个不同 MinIO key 合并成一个本地文件。

- 以本次导入 `as_of_date` 为锚，`update_time < as_of_date - 1 year` 的行进入
  `history/year=YYYY`；最近滚动一年进入 `recent/date=YYYY-MM-DD`。
- 每次增量更新后执行滚动压实：越过一年边界的日分区并入对应年度文件。
- 原生或派生更新时间无法解析的行进入 `undated`，不得用当前日期伪装。
- incremental package 必须声明半开区间 `[since, until)`；有原生更新时间的
  表在 Oracle 侧按该窗口过滤。两张无原生更新时间的关系表按关联端更新时间
  拉取，并至少定期执行一次 full snapshot 对账，以捕获孤立删除或未触发父表
  时间更新的关系变化。
- 本地合并以各表主键为唯一键，incoming 同键覆盖旧行；整库或单表/部分表 full
  snapshot 对其覆盖范围允许删除已不在源端的主键，incremental package 不推断
  删除。
- `TopicItem` 的复合键是源业务逻辑键而非 Oracle 物理唯一约束。full 包若同一
  `V_TOPIC_ID,V_ITEM_ID,V_APP_ID` 出现多行，按可解析的
  `V_UPDATE_TIME` 升序后保留最新一行；时间相同且整行相同的重复按源顺序稳定
  保留末行。压实前行数、去重行数和冲突组数必须写入 partition manifest；
  其他表的 full snapshot 出现主键重复仍视为错误，不套用该规则。

表结构事实源为 [MAC库核心数据表以及其相应关系.md](./MAC库核心数据表以及其相应关系.md)。

#### 5.1.3 跨表关系图

Word：

```text
正式发布 Article 根
  ├─ v1: ArticleBody(article_id, component_id, order)
  │       → Component(app_id = 8, item_id)
  │       → Text(v_id = item_id)
  ├─ v2: ArticleBody(article_id, component_id, order)
  │       → Component(app_id = 3, item_id)
  │       → Article(v_id = item_id)
  │       → ArticleBody → Component → Article/Text ...（递归，带 cycle gate）
  └─ v3: Article.v_body_id
          → Text(v_id = body_id)
```

这三条是 MAC Article 的历史存储协议，不是模糊恢复规则。`V_APP_ID` 先规范为
整数后确定性分派：

- `8` 只解释为 Text；即使相同 `V_ITEM_ID` 在 Chart/Article 等表中碰巧存在，
  也不得改判或标为 ambiguous。
- `3` 只解释为嵌套 Article；沿该 Article 自身的 ArticleBody/Component 或
  `V_BODY_ID` 继续递归，直到 Text，Article ID 重入时停止并记录 cycle。
- 其他 APP_ID 才允许按实体主键集合做保守解析；零命中和多重命中进入
  unresolved audit。

`V_ABSTRACT_ID`、`V_BODY_HTML` 和 `V_CUSTOM_IDS` 是同一 Article 的补充显式边，
继续保留，但不用于替代上述三代正文主链。`V_PARENT_ID` 只用于确认源表中确有
父子支持行的额外血缘，不作为 v2 的替代路径。

Article 文档的 PIT 锚点与排序键固定为正式根 `Article.V_PUBLISH_TIME`：

- nested Article、ArticleBody、Component、Text 的创建/更新时间不得改变根报告
  的 `publish_ts` 或排序；
- `V_PUBLISH_TIME` 缺失时保留文档并标记 `missing_publish_time`，排序置后，且
  不得进入 PIT 训练样本；
- 相同发布时间以正式根 `V_ID` 做稳定次序，不使用更新时间打破并列。

PPT：

```text
Report(structure_root_id)
  → ItemStructure(id,parent_id,index) 递归遍历（优先）
  → ItemStructure(parent_id = structure_root_id) 显式孤儿子树（根行缺失时的可审计恢复）
  → ItemStructure(item_id,app_id)
      APP_ID=2 → Chart / CustomChart（要求两表唯一命中）
      APP_ID=3 → nested Article
      APP_ID=7 → Component
      APP_ID=8 → Text
      APP_ID=9/14/22 → Image
  → Component(item_id,app_id) 按同一显式协议继续展开
  → unresolved（未知 APP_ID、缺失 ITEM_ID 或目标不存在）

Report 的新版存储存在兼容分支：

```text
当 structure_root_id 不存在于 Structure，
但精确存在于 Text.V_ID：
Report → Text(structure_root_id)
```

该分支必须记录 `structure_root_text_fallback`；若 Structure 与 Text 同时存在，
始终优先 Structure，不以跨表 ID 碰撞改变原有结构语义。
```

共同扩展：

```text
Text(decoded HTML) → data-card引用 → Chart/CustomChart
Text(decoded HTML) → table[chart-id] → CustomChart
CustomChart.parent_id → source Chart
Chart/CustomChart.filter_id → Filter
Filter → FilterControl → Control
```

`table[chart-id]` 是新式 Article 的显式图表引用。属性中的值使用去前导零的
十进制 ID，而 `CustomChart.V_ID` 使用15位零填充；勾稽时只对该属性执行
`zfill(15)` 并要求精确命中 CustomChart，不放宽全局 15 位 ID 解析器。以
Article `000000000029942` 为锚，必须命中
`000200000178457` 至 `000200000178460` 四个 CustomChart。

ItemStructure 和 Component 均优先按 `V_APP_ID` 显式分派，不允许忽略
`V_APP_ID` 后在多张实体表中碰撞猜类型。唯一例外是 `APP_ID=2` 同时覆盖
Chart/CustomChart，因 ItemStructure 没有 `V_IS_CUSTOM`，必须要求
`V_ITEM_ID` 在两表中恰好唯一命中；零命中和多重命中进入 unresolved audit。
旧 `MAC.T_MAC_APP_STRUCTURE` 的 `V_COMPONENT_ID/V_TEXT_ID` 仅用于读取
已经落地的历史快照，不再定义远端事实源或新增数据的拼装语义。

Image 关系与静态资产搬运：

```text
ItemStructure(APP_ID=9/14/22).item_id → Image.V_ID
ItemStructure(APP_ID=7).item_id → Component.V_ID
Component.item_id → Image.V_ID（实际唯一命中）
Text(decoded HTML).img.src → Image.V_PATH
canonical Article HTML.img.src ─┐
全量 CustomChart.V_ID派生封面 ──┼→ static_asset_inventory
Image.V_PATH（可选）─────────────┘
static_asset_inventory → mac_static_export → .data/static + alias index
```

- `APP_ID=7` 在实测数据中是 Report 组件的通用空间，不能被先验写死为 Image；
  必须继续按实际主键唯一命中判型。
- `V_PATH` 与 Article `img src` 可能是
  `http://pmsweb.southernfund.com:8080/pms-web/commonagent/minio/software/...`
  或 `static/...` 相对路径；可证明属于 MinIO 的 alias 必须归一化为 bucket
  `software` 下相同的 object key。外部 HTTP、data URI、blob、本机路径和无法
  证明 base 的相对路径分别分类，不把它们猜成 MinIO key。
- 每个 `CustomChart.V_ID` 无论 `V_COVER_ID` 是否为空，都派生
  `static/image/chart/cover/cover_chart_{int(V_ID)}_0.png`。文件名必须去掉
  Oracle 15位 ID 的前导零，同时在 inventory 保留原始 `V_ID`。
- 下载前按 canonical locator 合并 Article/Image/CustomChart alias；下载后可按
  payload SHA256 标记内容重复，但每个 MinIO key 仍按
  `.data/static/<bucket>/<resolved_object_key>` 独立保存，其他内网 URL 按
  request ID 进入 `.data/static/http/`，data URI 进入 `.data/static/inline/`。
  旧式带时间戳/query 的 cover 与新式 cover 不做无依据合并。
- inventory 的 `source_scope` 是确定性网络分流字段。允许使用
  `--source-scope external --include-external` 只下载公网 HTTP 图片；该模式
  不得初始化、探测或重试 internal locator。公网图片与内部 HTTP 图片统一按
  request ID 进入 `.data/static/http/`，原始 URL 继续保存在 alias index。
- `--include-base64` 生成的 `payloads.jsonl.gz` 必须以 SHA256 去重，并在 importer
  中逐字节对照二进制对象。校验通过后持久化到 `.data/static/base64/` 作为兼容
  载荷；它不进入 raw、canonical 语料或 Web 报告 JSON。Web 仍从 allowlist index
  解析并响应二进制图片，避免 Base64 放大接口负载。
- 开发环境默认从 `http://10.71.10.43:9000/software/<object_key>` 读取；
  endpoint/bucket 可配置，不依赖开发机解析 `pmsweb.southernfund.com`。
- 当源 key 以 `.png` 结尾时，先探测同键 `.svg`；若 SVG 存在则保存为实际
  `.svg` object key，否则回退原 PNG。不得只改后缀而不验证对象存在。
- 约19.5万候选必须使用逐项状态、失败重试和断点续跑；单个404/历史坏链接不得
  使全部成功文件作废。每个对象以临时文件加原子替换落盘；SHA256、MIME、
  字节数、源 key/URL、实际 key、状态和错误写入独立 static manifest。
- importer 先完成 tar 路径、文件 hash、MIME/bytes 和 alias 引用校验，再按
  manifest 逐项原子安装文件，并原子更新 allowlist index。未进入 index 的孤立
  文件 Web 不可访问。

正文复原不得使用以下弱关系自动接文：

- 仅因 `V_ID` 在另一张表中碰巧相等；
- 仅因标题相同或近似；
- 仅因 uploader、创建时间或更新时间接近；
- 仅因某 Text 的 `V_PARENT_ID` 数值等于报告根，但没有已冻结的表语义支持。

这些候选只能进入 recovery audit，不能进入 `content_text`。同标题的其他报告可供
人工对照，但不得替代目标报告原文。

Topic 分类与标题恢复：

```text
Article/Report.V_TOPIC_ID → Topic.V_ID
Topic.V_ID → Topic_Item.V_TOPIC_ID
Topic_Item(V_APP_ID=3).V_ITEM_ID → Article.V_ID
Topic_Item(V_APP_ID=6).V_ITEM_ID → Report.V_ID
```

- 根节点 `V_TOPIC_ID` 与 Topic_Item 反向成员关系是互补事实源；合并时按 Topic
  ID 去重，但必须分别保留 `direct_topic_id` / `topic_item_membership` 血缘。
- `Topic_Item.V_APP_ID=3` 只解释为 Article，`V_APP_ID=6` 只解释为 Report；
  其他 APP_ID 不猜类型，进入 `unknown_topic_item_app` audit。
- 根节点存在非空 `V_TITLE` 时始终使用原始标题，Topic 只提供分类元数据。
- 根节点 `V_TITLE` 为空时，按“根 `V_TOPIC_ID` 原始顺序优先、Topic_Item
  `V_PRIORITY` 与 Topic ID 稳定排序”选择首个可解析的非空 Topic 标题，并生成
  `{Topic.V_TITLE}_第[{Article/Report.V_VERSION}]期`。若版本号缺失，只使用
  Topic 标题并记录 `topic_title_missing_version`；若 Topic 不存在或标题为空，
  保持根标题为空并进入 audit，不使用相似标题猜测。
- Topic 仅改变报告 meta/回放标题和分类，不进入 `content_text`，也不得改变
  Article 的根 `V_PUBLISH_TIME` PIT 锚点。

#### 5.1.4 可消费语料落点

canonical MAC 构建器读取 raw 后，通过 `CacheWriter` 写入：

```text
.data/cache/panyue_corpus_agent_market_research_training_mac/
├── article.parquet
├── report.parquet
├── report_replay_index.parquet
├── ppt_replay_audit.parquet
├── chart.parquet
├── image.parquet
├── static_asset_inventory.parquet
├── documents.parquet
├── blocks.parquet
├── edges.parquet
├── audit.parquet
├── meta.md
└── CORPUS_AUDIT.md
```

- `article`: 一行一份正式发布 Article，包含完整拼装正文、根元数据、块顺序、
  hash 和质量计数；正文同时覆盖 `V_BODY_ID → Text`、`V_BODY_HTML`、
  `ArticleBody → Component`、abstract 和 custom ids；它是
  `documents[document_type=word]` 的稳定显式投影。
- `report`: 一行一份正式发布 Report，递归展开 Structure 后保留完整拼装正文、
  根元数据、块顺序、hash 和质量计数；它是
  `documents[document_type=ppt]` 的稳定显式投影。
- `report_replay_index`: article/report 的轻量 Web 索引，只保存根
  `source_root_id`、标题、作者、发布时间、正文字符数、短预览、质量计数和
  content hash，不复制完整正文。
- `ppt_replay_audit`: Report 的确定性空正文/根关系审计投影，至少保存
  `source_root_id/structure_root_id/report_root_resolution/blank_reason`、
  标题、发布时间、块计数和关系状态。`blank_reason=image_only` 只允许由
  已回放的显式 Image block 得出，不允许用 Image 表中的同值主键推断。
- `chart`: `Chart + CustomChart` 全量联合集合，保留两表全部原始列，并增加
  `dataset_chart_type/source_table/source_chart/filter/control/document_refs/hash`
  等确定性上下文；未被正式报告引用的图表也保留。
- `image`: Image 全量索引集合，不保存二进制或 Base64；每张图增加
  `dataset_static_relative_path/content_type/sha256/bytes`、本地资产校验状态、
  直接 Image block 与 Text HTML path 的报告引用及 hash。
- `static_asset_inventory`: 按 canonical locator 去重后的远端下载请求清单；
  合并 Article `content_html/body_html` 的全部 `img src`、全量 CustomChart
  派生封面和可选 Image.V_PATH，保存源 alias、文档/CustomChart/Image 引用、
  fetch kind、MinIO bucket/object key 与确定性 request ID，不保存图片载荷。
- `documents`: article/report 的兼容联合视图，一行一份正式发布 Word/PPT。
- `blocks`: 一行一个有序 Text/Chart/CustomChart/heading/unknown block，保留原始 payload 和 source row。
- `edges`: 一行一条跨表关系，含关系类型、顺序路径和 resolved 状态。
- `audit`: 表覆盖、根过滤、语料排除、正文复原、孤儿、循环、base64 解码、
  引用缺失和发布时间缺失统计。

article/report/documents/replay index 增加轻量、确定性的正文血缘字段：

- `source_title`: 根节点原始 `V_TITLE`；
- `title_source`: `root_title / topic_version / topic_without_version / missing`；
- `topic_ids_json`: 直接关系与 Topic_Item 关系合并去重后的 Topic ID；
- `topic_titles_json`: 已解析的 Topic 标题；
- `topic_relations_json`: 每条分类关系的来源、APP_ID、优先级、解析状态和 Topic
  状态元数据；
- `content_storage_versions_json`: 实际命中的
  `v1_component_text / v2_component_article / v3_inline_text`；
- `root_content_char_count`: 仅正式根显式边可得的正文字符数；
- `recovered_content_char_count`: 从通过校验的支持行补回的正文字符数；
- `content_recovery_status`: `root_only / support_augmented / support_recovered / missing`；
- `content_recovery_methods_json`: 实际采用的显式复原规则；
- `support_record_ids_json`: 被采用的支持行 ID。
- `structure_root_id`: Report 根行原始 `V_STRUCTURE_ROOT_ID`；Article 为空。
- `report_root_resolution`: Report 根解析分支：
  `structure / text_fallback / orphan_children_fallback /
  missing_structure_root_id / missing_structure`；Article 为空。该字段区分
  “字段本身为空”和“字段非空但关系断裂”，两者不得混称。
- `image_block_count`: Structure/Component 精确回放出的 Image 叶子数量。
- `source_graph_status`: `resolved / partial / unresolved / missing_structure /
  empty`，描述关系图是否走通；它与是否抽到训练文字的
  `content_recovery_status` 正交。
- `replay_issue_types_json`: 该文档关系回放的确定性 warning/error 类型集合。
- `body_html`: Article 根的可消费正文 HTML。优先使用经过校验的图片型报告
  enrichment；没有 enrichment 时使用源生 `V_BODY_HTML` 的解码结果。
- `body_html_source`: `visual_transcription / source_v_body_html / none`，不得把
  视觉重建内容伪装成 Oracle 源字段。
- `body_html_provenance_json`: 视觉重建绑定的 Article ID、Text ID、图片 URL、
  页数、生成方式、复核状态和内容 hash；源生 `V_BODY_HTML` 只记录源字段血缘。

此 cache 是 Web 回放、关系审计和历史视觉 benchmark 的旁路消费入口；raw 仅由
data skill 与 class-base matrix 构建器读取。v0.32.0 后训练主链的唯一 Article
入口是 `mac_cn_doc_article_pit_text`，不得从该 cache 的
`body_html/body_html_source` 反向补充训练正文。

#### 5.1.6 训练语料清洗与 `tangxiaodong` 历史正文复原

1. `linyaheng` 是本训练项目确认的公共原文/政府报告噪音 uploader。raw 完整
   保留，但其 Article/Report 根不得进入 article、report、documents、
   report_replay_index 和后续 feature cache；每个排除根写
   `excluded_uploader_noise` audit，汇总数写入 CORPUS_AUDIT。
2. 内部周度工作汇报不是本项目需要学习的市场研究内容。raw 继续完整保留；
   canonical 对标题（优先根 `V_TITLE`）包含“周度工作报告”的文档执行两条
   确定性排除：
   - uploader 为 `panyue / zuoyafei / fengdong / yanghaiquan` 时全部排除；
   - 不限 uploader，只要三代协议回放后
     `content_recovery_status=missing`，即视为已损坏周度工作报告并排除。
   每个排除根分别记录 `excluded_internal_weekly_work_report` 或
   `excluded_damaged_weekly_work_report` audit。当前快照中后一规则应精确命中
   Article `000000000010004 / 000000000010057 / 000000000010061`。
3. Article `000000000000371`《每日复盘》已由用户确认为损坏样本，按显式根
   排除表从 canonical 与下游 feature cache 剔除，记录
   `excluded_explicit_damaged_document`；该规则不删除 raw。
4. 源库实际用户名为 `tangxiaodong`；用户输入的 `tangxiaodng` 视为同一目标的
   拼写误差，不作为另一个账户。
5. 复原顺序固定为：
   - Article 先按三代协议确定性回放：
     `ArticleBody → Component(APP_ID=8) → Text`、
     `ArticleBody → Component(APP_ID=3) → Article → ... → Text`、
     `Article.V_BODY_ID → Text`；三者可在同一根中同时出现并按
     ArticleBody 顺序合并；
   - 正式根自身的 `abstract/body_html/custom_ids` 或 Report 的
     `Structure/Text` 作为补充显式边；
   - Article 中 `V_PARENT_ID` 明确指向正式根、uploader 一致且发布时间不突破
     根报告 PIT 边界的内容支持行，再沿其明确正文边展开；
   - Report 的 Structure 根行缺失、但完整 Structure 表中存在
     `V_PARENT_ID = V_STRUCTURE_ROOT_ID` 的直接子节点时，从这些显式孤儿子树继续
     递归，并记录 `structure_root_children_fallback`；
   - 其他 Text/Article/同标题报告仅列为候选，不自动接文。
6. 每篇 `tangxiaodong` Article/Report 都必须在 corpus audit 中有
   `native/recovered/partial/missing` 状态和原始/最终字符数。`missing` 不得由
   摘要、图表配置或相邻报告伪造正文。
7. 源库中的正文并非普遍缺失，而是跨三代协议存储。当前本地快照可直接验证
   v1/v3；若 v2 的 `APP_ID=3` 精确指向的 nested Article 因旧导出 SQL 未进入
   本地 raw，必须用 v0.7+ exporter full 重导完整 Article 表后再回放，不得把
   同 ID 的 Text/Chart 碰撞当作 nested Article 替代。
6. 对“Text 解码成功、HTML 含图片、纯文本字符为 0”的图片型 Article：
   - 原始 Text HTML 与全部图片 URL 必须继续作为源证据保留，不能被 OCR 或重写
     文本覆盖；
   - 允许在研究目录保存经过逐页视觉复核的详细 HTML 报告及机读 provenance，
     由项目侧入口显式传给 canonical builder；
   - enrichment 必须绑定正式根 Article ID、源 Text ID、按原顺序排列的图片
     URL、页数、HTML SHA-256、生成方法和复核状态；任一关键绑定不一致时拒绝
     合并并进入 audit；
   - canonical `article.body_html` 写入重建 HTML，`content_text` 写入其纯文本
     投影，`content_html` 同时保留原图 HTML 与重建 HTML；
   - `root_metadata_json.v_body_html` 仍保持 Oracle 原值，不得因 enrichment
     改写 raw 事实；恢复方法记录为 `article_body_html_visual_transcription`；
   - 机器 OCR、LLM 改写或未经逐页复核的摘要不能直接成为训练正文。本协议下的
     首个样本由用户明确要求人工视觉重建，不调用 Qoder 标注流程。
   - 同一 Article 若在 v1 Text、根 `V_BODY_HTML` 与 v3 BodyID Text 中保存了
     相同图片，必须分别解码并验证其有序 URL 序列相等；enrichment 只绑定一份
     canonical 页序列，不能把多个载体串接成重复页。
   - 逐页复核还必须提取报告中明确出现的最新数据日期。若该日期晚于正式根
     `V_PUBLISH_TIME`，或其他源证据表明正文是晚到修订版，provenance 必须写入
     `source_temporal_anomaly=true`、`latest_explicit_data_date`、
     `pit_review_status=blocked_temporal_conflict` 和排除原因。该正文允许用于
     Web 回放与人工审计，但在裁定真实可见时间前不得进入训练、检索或
     walk-forward；不得为了消除冲突自动改写根发布时间。

#### 5.1.5 Web 只读回放

Web 作为旁路由，只读取上述 cache，不直接读取 raw。提供：

- `GET /api/data/mac-reports`: 在 article/report 联合集上按类型、关键词和分页
  返回根 `source_root_id`、标题、标题来源、Topic、发布时间、更新时间、作者、
  正文长度及质量计数；关键词同时检索根 `V_ID`、`document_id` 和解析后的
  Topic 标题；支持按 `report_root_resolution` 筛选 PPT 根解析分支，便于直接
  定位根字段为空或 Structure 根断链清单。旧 replay index 缺
  `source_root_id` 时，只允许从已校验的
  `mac:article:<V_ID>` / `mac:report:<V_ID>` 稳定 document_id 解析，不读取 raw。
- `GET /api/data/mac-reports/{document_id}`: 返回单篇元数据和完整
  `content_text`；正文为空时显式返回质量状态。对
  `content_recovery_status=missing` 且 `content_text` 为空的 Article，服务端
  可以读取同一 canonical cache 行的 `body_html`，通过确定性 HTML 解析器生成
  纯文本回放。返回
  `content_display_source=canonical_content_text/body_html_fallback/
  canonical_images/none`、
  `body_html_available` 和 `body_html_fallback_used`；不得把 `body_html` 原文
  返回为可执行 DOM。
- 详情按 `document_id` 从 canonical `blocks.parquet + image.parquet` 查找直接
  Image 叶子，从 `static_asset_inventory.parquet` 查找该 Report 已引用的
  CustomChart 派生封面，并用 `.data/static/mac_static_asset_index.parquet`
  的已验证 alias 对齐 Text HTML 图片；三类来源按最终 URL 稳定去重并尽量保持
  block/引用顺序。匹配成功时把原 `img src` 重写为受限
  `/api/data/mac-static/<asset_path>` URL。静态端点只服务 allowlist 中
  SHA256/bytes/MIME 已通过的文件，拒绝 `..`、绝对路径、symlink 越界和未登记
  文件；SVG 增加 `nosniff` 与限制性 CSP。浏览器不访问原内网站点。详情同时
  返回去重后的 `content_image_reference_count`、
  `content_image_unavailable_count`；尚未回传到静态白名单的 internal 引用
  只计数并提示待搬运，不生成不可达 URL。
  原始 `content_html/body_html` 仍不返回、不注入 DOM。
- `/data/reports`: article/report 切换、搜索、分页、列表选择、Topic/标题血缘和
  纯文本正文回放；列表和详情展示可复制的根 `Article/Report V_ID`，Report
  详情额外展示 `structure_root_id/report_root_resolution`。无文字但有可用图片
  时显示视觉回放说明和统一图片画廊；只有引用尚未搬运时显示待搬运提示。若触发
  `body_html_fallback`，页面同时保留“待复原”语料状态并标明
  “BodyHTML 临时回放”，避免将兼容展示误认为 canonical 语料已完成重建。

回放页不执行抽取、不修改数据、不调用 LLM；HTML 原文暂不直接注入 DOM，避免
不可信历史内容参与页面脚本执行。`body_html` 兼容回退只改变本次 API 的展示
文本，不改写 parquet、`content_hash`、`content_recovery_status` 或训练输入；
正式训练仍需重跑 canonical builder，使正文血缘和质量状态一致。回放页只用于
快速检查组装结果和报告大概内容。

#### 5.1.7 Report 回放失败的实证拆分

废弃 `MAC.T_MAC_APP_STRUCTURE` 的旧14表快照曾把1,191篇正式 Report 中
376篇诊断为 Structure 根断链，并使654篇 `content_text` 为空。该结论仅作为
迁移前基线，不再代表当前事实。

2026-07-29 导入 `MAC.T_MAC_APP_ITEM_STRUCTURE` full snapshot（132,685行）
并按 `APP_ID=14/22 → Image` 补齐显式图片协议后，确定性重建结果为：

1. `V_STRUCTURE_ROOT_ID` 字段本身为空：0篇。
2. 根 ID 在 ItemStructure 中断链：0篇；1,190篇精确命中 Structure，1篇保留
   Text fallback。
3. 1,191篇中1,180篇已有训练文字，11篇无文字。
4. 11篇无文字的互斥原因：CustomChart-only 6篇、空 Text 1篇、
   Image-only 1篇、无有效叶子的测试报告3篇。
5. Report 图状态：resolved 506篇、partial 682篇、empty 3篇、unresolved 0篇。
6. Image-only 报告为 `000000000012256`《特朗普与哈里斯团队政策》；
   `APP_ID=22` 精确指向 Image `000000000254152`，但静态文件尚未进入 allowlist，
   Web 只显示“1个图片引用待搬运”，不直连内网地址，也不把图片伪装成文字正文。
7. ItemStructure 图片协议共发现 `APP_ID=22` 3,100条引用（3,099个唯一目标），
   其中3,084个目标精确存在于 Image、15个源目标已缺失；`APP_ID=14` 的唯一目标
   也精确命中历史 SVG Image。缺失目标保留 `missing_image` audit，不猜接。

上述明细由 `ppt_replay_audit.parquet` 按同一固定算法产出；Web 与人工审计均
读取该派生事实，不重新猜测主键关系。当前正式文档共引用11,586个 Image，
静态 inventory 为70,805项；未进入静态 allowlist 的图片只计数并等待后续搬运。

因此页面必须同时展示 `content_recovery_status` 与 `source_graph_status`：
前者回答“有没有训练文字”，后者回答“Report→Structure→Component→叶子是否
走通”。不得因能显示图片就把视觉报告标为已有语义正文。

#### 5.1.8 DeepSeek-OCR-2 同图对照实验

本实验只回答“视觉语言OCR是否能以可接受成本补足传统OCR在二维版面、表格和
旋转时间轴上的缺口”，不承担报告主观解读，也不改变 SPEC.5.1.6 的人工复核门。

- 模型固定为官方 `deepseek-ai/DeepSeek-OCR-2`，revision 固定为
  `aaa02f3811945a91062062994c5c4a3f4c0af2b0`；权重与独立 Python 3.12 runtime
  落在 `.data/cache/panyue_agent_market_research_training_deepseek_ocr2/`。
- 主测试集固定为先前 Apple Vision / Qwen 客观抽取使用的8张历史金融PPT：
  Article 4两张表格页、Article 5两张超买时序页、Article 8换手率与股东净增减持
  页、Article 9超卖与A50折价页。每张图片保存稳定样本ID、源路径、SHA256和尺寸。
- DeepSeek-OCR-2 分别使用官方 `<image>\nFree OCR.` 与
  `<image>\n<|grounding|>Convert the document to markdown.` 两种提示；
  禁止添加市场解读、趋势判断或买卖建议提示。
- Apple Vision 基线固定为 `VNRecognizeTextRequest` 的 `.accurate`、
  `zh-Hans/en-US` 与语言校正；基线与候选均保存逐图 wall time 和未改写原始输出。
- 确定性评价至少覆盖：标题、正文显式数字、表格行名/数值单元格、图例、横轴
  日期范围、无图依据新增内容，以及单图耗时和峰值内存。模型论文指标不能替代
  AQH 同图实测。
- 官方实现仅声明 CUDA/FlashAttention 路径。本机 Apple Silicon 测试允许在不
  修改原始权重和官方模型目录的前提下，生成可审计的 MPS 兼容代码镜像；所有
  替换规则、源/目标代码SHA256、PyTorch版本和设备必须写入运行 manifest。
  MPS结果标记为 `compatibility_backend=mps_patch`，不得冒充官方CUDA吞吐。
- 输出写入
  `.data/cache/panyue_agent_market_research_training_ocr_benchmark/`；失败、
  OOM、不支持算子和超时同样是有效实验结果。OCR输出不得直接进入
  `article.body_html`、`content_text`、FeaturePack或训练标签。

#### 5.1.9 Apple Vision × OCR-2 全量互证实验

本实验回答“低成本 Apple OCR 与高成本 OCR-2 相互校验后，是否能提高历史金融
图片中客观文字、图例、时间尺度、图类型和核心数字的真实命中”，不输出趋势、
市场含义、主观解释或投资结论。

- 总体固定为当前 canonical `article.parquet` 中可解析为整数且
  `source_root_id <= 20` 的正式 Article，并按 `content_html` 中的原始 `img`
  顺序枚举全部图片引用。`body_html` 只用于发现不在 `content_html` 中的新引用，
  相同 URL 不重复计页。
- 每个出现位置保存 Article ID、标题、页序、原始 URL、静态 request ID、本地
  相对路径、文件 SHA256、尺寸和可用状态。相同文件 SHA256 只执行一次模型推理，
  但结果必须投影回每个 Article/页序，不能因去重丢失文档血缘。
- 本快照预审计为18篇 Article、64个图片引用；63个引用已本地化，对应62份唯一
  图片内容；另1个是无法搬运的历史 Windows YNote 本机路径。不可访问项作为覆盖
  缺口进入统计，不以相邻图片或同标题报告替代。
- Apple 基线继续固定 `VNRecognizeTextRequest` `.accurate`、
  `zh-Hans/en-US`、语言校正，保存每行原文、confidence 和归一化 bounding box。
  OCR-2 主实验固定官方 `<image>\nFree OCR.` 提示；Markdown 提示只属于
  SPEC.5.1.8 的表格/布局消融，不在本轮62图主实验重复执行，避免把成本翻倍后
  混淆“互证”与“版面重建”。
- 融合先对两侧文本做 NFKC、空白/常见全半角标点归一化，再执行一对一近似匹配。
  数字、百分比、日期、单位和正负号必须保留原始 token 并使用更严格的精确比较；
  不允许只因周边中文相似就把不同数字判为一致。
- 每项只允许进入以下状态：
  - `consensus`：两侧文字或客观 token 一致；
  - `apple_only`：仅 Apple 命中，保留其 confidence 与框；
  - `ocr2_only`：仅 OCR-2 命中，作为待看图候选；
  - `numeric_conflict`：相似上下文中数字、日期、百分比、单位或符号冲突；
  - `directional_conflict`：相似上下文中出现超买/超卖、增持/减持、上涨/下跌、
    流入/流出等可确定的方向反义词冲突；
  - `unavailable`：源图片不可访问或任一引擎失败。
- 两模型一致只能提高置信度，不能证明内容正确；两模型并集只能称为“候选召回
  上界”，不得称为命中率。真实增益必须来自固定人工看图裁定集，至少覆盖既有
  A4_P1表格、A5_P1双面板、A9_P6单面板三个锚点，以及按 Article ID/页序稳定
  哈希抽取的表格、单图时序、多面板、纯文字/混合版面样本。人工记录 Apple
  基线真阳性、OCR-2新增真阳性、OCR-2新增假阳性、融合保留/拒绝结果。
- 全量报告至少输出：图片可用率、双引擎成功率、文本一致覆盖、数字一致/冲突、
  方向语义冲突、Apple-only/OCR2-only候选量、人工裁定的增量召回与新增错误、
  逐引擎耗时、去重节省推理次数和估算总成本。没有人工裁定时只能报告互证覆盖，
  不能下“命中提高”的结论。
- 输出固定写入
  `.data/cache/panyue_agent_market_research_training_ocr_fusion_id_le_20/`，
  采用逐图原子 checkpoint，可断点续跑。结果不得写入
  `article.body_html`、`content_text`、FeaturePack、训练标签或 memory。

#### 5.1.10 GLM-5.2 × Cantus 视觉客观信息对照

本实验回答 qodercli 中的通用多模态模型能否在 Apple Vision 与 OCR-2 之外，
提高金融PPT客观信息召回并降低新增幻觉。它复用 v0.26 已看图裁定的18页，不另选
容易样本，也不把模型自评当真值。

- 测试集固定为 `OCR_FUSION_ADJUDICATION.json` 的18个 `occurrence_id`，图片
  必须通过 v0.26 `occurrences.json` 的本地路径与 SHA256 定位。任一文件hash
  漂移时拒绝运行，不用相邻页替代。
- 模型固定为 qodercli 当前可用的 `GLM-5.2` 与 `Cantus`。两个模型都使用
  `--reasoning-effort max`、`-p`、`--tools ""`、`--output-format json`、
  `--no-session-persistence`、同一图片附件和同一提示；不得为某个模型单独修改
  提示或追加上下文。
- qodercli 默认编码Agent系统提示可能诱导模型先调用 `Read`。正式 protocol_v2
  必须为两个模型共同加载 `objective_image_extract.system.v2`，明确附件像素
  已直接作为视觉输入、禁止工具调用/工具叙述/文件路径输出并立即返回JSON。
  protocol_v1 的委派、schema失败和超时结果完整保留，只计运行时适配风险，不与
  protocol_v2 的视觉质量混为同一分母。
- protocol_v2 实测中，A12–A20九张0.87–2.14MB PNG在两个模型中均只暴露本地
  路径、没有实际像素；schema合法的“整图不可见”不算视觉成功。正式
  protocol_v3 对全部18张源图统一执行 `jpeg_q95_no_resize.v1`：保持原始宽高，
  不裁剪、不增强、不叠加OCR，只转为JPEG quality 95以降低附件大小。逐图保存
  原PNG hash/bytes、派生JPEG hash/bytes与转换工具版本；两个模型必须使用同一
  派生文件。人工真值裁定继续查看原PNG，不能以派生图替代源证据。
- protocol_v3的A12 smoke进一步显示，449KB、1622×940的无缩放q95 JPEG能被
  GLM读取但Cantus仍只收到路径。最终protocol_v4统一使用
  `jpeg_q90_max1300.v1`：最长边超过1300时等比缩小到1300，较小图片不放大，
  JPEG quality 90，不裁剪、不锐化、不增强、不叠加OCR。转换后必须校验最长边、
  纵横比误差与字节数并记录manifest；两个模型只能读取同一派生附件。最终视觉
  质量统计只使用protocol_v4，v1–v3只作为运行时适配审计。
- 固定提示 `objective_image_extract.v1` 只允许输出图片中直接可见的
  `title/body_text/table/legends/x_axis/y_axis/source/footer/unreadable`。
  禁止趋势描述、因果关系、市场含义、买卖建议、基于常识补全、坐标插值和跨面板
  复制。看不清必须进入 `unreadable`，不能猜测。
- qodercli 外层 envelope、模型原始字符串、解析后的JSON、wall time、退出码、
  CLI版本、模型名、reasoning effort、提示hash、图片hash逐图保存。JSON失败或
  字段越界同样计为模型失败，不由Agent手工修正原始输出。
- 评价单位继续是标题、显式正文、表格单元、图例、X/Y轴、来源/页脚等客观信息
  组。每页由人工看原图记录：正确组、部分正确组、遗漏组、错误新增组，以及
  `material_hallucination`（数字、日期、单位、方向、图例、面板归属或字段含义
  被实质改写）。
- 报告至少比较四引擎的页级完整/部分覆盖、18页中带实质幻觉的页数、已知锚点
  A4_P1/A5_P1/A9_P6表现、平均/中位耗时和JSON合规率。因为 Apple/OCR-2 旧裁定
  只保存页级判例而非逐单元gold，本轮不能伪造字符级 precision/recall；“召回
  提高/幻觉降低”只依据逐页原图裁定。
- 输出固定写入
  `.data/cache/panyue_agent_market_research_training_qoder_vision_benchmark/`，
  protocol_v1保留在根下，v2/v3保留在同名子目录，正式质量结果进入
  `protocol_v4/`；逐模型逐图原子checkpoint，可断点续跑。实验不解除
  FeaturePack机器标注暂停，结果不得写入 `article.body_html`、`content_text`、
  FeaturePack、训练标签或 memory。

#### 5.1.11 Apple Vision × 裁剪 OCR-2 核心信息实验

本实验替代 v0.29 的 qodercli 生产候选。用户已根据实际账单确认 Cantus 成本
不可接受；GLM-5.2 与 Cantus 的结果只保留为研究证据，不进入生产路由。

核心任务严格收缩为：

1. `main_text`：图片中直接可见的主标题、正文和图注原字，不总结、不改写；
2. `page_type`：`table/time_series/bar/scatter/text/mixed/unknown`，只描述版面
   类型，不描述曲线走势；
3. `legends`：图中直接可见的系列名、指标名和左右轴归属文字；
4. `table_content`：表头、行名和可见单元格原值。

坐标轴刻度、逐点时序值、曲线方向、趋势、主观市场解释、投资结论、来源和页脚
不进入核心召回/幻觉评分。Apple/OCR-2原始输出仍完整保存，裁剪只影响核心任务
候选，不删除源证据。

测试集继续使用 v0.26/v0.29 的18页固定原图及SHA256。先复用Apple Vision原始
observation，再用确定性 `apple_core_gap_route.v1` 判断是否需要OCR-2：

- 大数值表：页面判为table且Apple数字token不少于20；
- 图例缺口：图标题数量大于合法图例数量，或图例confidence低且存在破碎字符；
- 主标题风险：页面首个主标题confidence低于0.5；
- 核心文本异常：命中冻结的词形/数值异常规则，例如数字前出现明显替代字、
  净增减持词干损坏、历史分位超过有效范围；规则只触发复核，不直接改字。

未触发路由的页面只使用Apple。触发后不把整页再次送入OCR-2，而是依据Apple
bounding box生成 `apple_bbox_core_crop.v1`：

- 大表保留标题、正文与完整表格区域，移除来源/页脚；
- 时序图只拼接标题/正文、图标题和图例附近区域，移除绘图区、坐标刻度与页脚；
- 文本异常只裁剪异常行及同行标签；多个不相邻区域按原页从上到下顺序垂直拼接，
  使用纯白分隔，不增加任何说明文字。

每个裁剪保存源图SHA256、像素坐标、裁剪SHA256、宽高、字节数、路由原因和
区域顺序。OCR-2固定官方revision、CPU兼容后端与 `<image>\nFree OCR.`；不增加
语义提示。全页旧结果作为耗时/召回对照，正式核心候选只使用裁剪结果。

融合仍是保守候选制：

- Apple与OCR-2文字及数字一致时提高置信度；
- OCR-2补回的表格/图例只作为目标区域候选；
- 数字、日期、正负号、单位或金融方向冲突不得自动选边；
- OCR-2对未请求区域的输出一律丢弃；
- 自动修正、同义改写和基于语法猜字均禁止。

报告必须分别给出：18页页面类型命中、Apple核心页级覆盖、路由页数、裁剪后
OCR-2新增真信息/假字段、最终候选核心覆盖、全页与裁剪推理耗时，以及bar/scatter
等样本未覆盖边界。结果写入独立
`.data/cache/panyue_agent_market_research_training_ocr_core_route/`，不得写入
canonical正文、FeaturePack、训练标签或memory。

固定18页实测结果如下：

- Apple页面类型判定18/18正确；10页触发OCR-2，8页直接使用Apple。
- Apple总耗时9.18秒；10张裁剪图OCR-2总耗时719.95秒，新管线合计
  729.13秒、平均40.51秒/原始页。旧18页Apple+全页OCR-2合计1733.95秒、
  平均96.33秒/页，因此墙钟耗时降低57.95%。本地运行没有qodercli/API
  token账单，但仍消耗CPU时间与内存。
- 10/10路由页均得到真增益；OCR-2整段核心输出只有4/10可直接使用。A06大表
  漏掉两行；A07、A09_P01、A09_P06截断正文；A16臆测被裁切的左侧分组列，
  A17把“换手率”写成“携手率”。
- 因此融合门升级为Apple字段锚定：正文只替换命中的异常token；缺图例只增加
  对应图标题下的图例字段；大表保留Apple行集合并按行/单元格吸收OCR-2候选；
  OCR-2新建的未知列、未知行、未对齐正文和排除字段全部拒绝。禁止整页、整段、
  整表替换。
- 本样本含3张大型表、6张时序图和9张市场看板；bar、scatter为0张，结论不得
  外推到柱状图或散点图。

#### 5.1.12 Apple Vision × Qwen3.8-Max-Preview 核心信息配对实验

本实验回答“在Apple路由和核心裁剪已经固定后，Qwen3.8-Max-Preview能否以可
接受的实际账单成本，比本地OCR-2提高字段召回并降低幻觉”。它不是对Qwen重新
挑选容易页面，也不允许变更路由阈值。

- 样本严格复用5.1.11的18页Apple结果、10个路由页和
  `apple_bbox_core_crop.v1`裁剪PNG；逐图校验
  `.data/cache/panyue_agent_market_research_training_ocr_core_route/crop_samples.json`
  的路径和SHA256。Qwen不读取Apple OCR文字或OCR-2结果，只读取相同裁剪像素，
  避免提示泄漏。
- 模型固定为qodercli当前可用的`Qwen3.8-Max-Preview`，调用固定
  `--reasoning-effort max`、`-p`、`--tools ""`、`--output-format json`、
  `--no-session-persistence`、`--permission-mode dont_ask`和单worker。
  每页独立checkpoint；provider失败不自动切换模型。
- 输入直接使用已冻结裁剪PNG，不再次缩放、转JPEG、锐化或增加Apple文字。
  qodercli必须通过visual payload gate；只收到路径、无像素证据的成功envelope
  仍判失败。
- 提示固定为`objective_image_core_extract.v1`，顶层仅允许
  `schema_version/page_type/title/body_text/table/legends/unreadable`。
  坐标轴、曲线、趋势、解释、来源、页脚和图片外补全均禁止输出。
- 评价继续看原始完整PNG而不是裁剪图或模型自评。逐页记录标题/正文、图例、
  表格行列的真实增益、遗漏、错误新增、whole-output核心安全性和
  Apple锚定字段级融合可用性；没有逐字符gold时不伪造字符级precision/recall。
- 性能报告区分Apple耗时、Qwen墙钟时间、envelope中的API时间以及用户实际账单。
  qodercli未返回可核对价格时，只报告耗时并明确货币成本未知；不得按token估价
  代替账单。
- 输出固定写入
  `.data/cache/panyue_agent_market_research_training_qwen_core_route/`，不得覆盖
  既有GLM/Cantus全图实验或OCR-2裁剪实验，也不得写入canonical正文、
  FeaturePack、训练标签或memory。
- 实测首轮8/10成功；A05与A16均在响应头阶段网络失败，各一次原输入重试后
  才取得合法JSON。成功记录墙钟累计794.75秒；计入两次失败调用78.55秒和
  60.35秒、以及成功重试后，Qwen全部实际调用累计933.65秒，叠加既有Apple
  9.18秒后为942.83秒，比Apple+裁剪OCR-2的729.13秒慢29.31%。
- 人工以完整原图裁定：5/10页提供真增益，4/10页新增实质性错误字段，8/10页
  存在核心遗漏，整页核心输出仅A04一页可直接采用；5/10页尚可在Apple字段
  锚定下吸收局部结果。A05、A11、A16是与原图完全无关的成套内容；A06、A08
  对肉眼清晰的正文/大表整页拒识；A07将原文“偏低的水平”改为“安全水平”。
  A17虽正确恢复“债转股换手率、98%、90%”，却以
  `columns:[null,null]`表示无表头，暴露现有顶层schema校验不能替代嵌套结构门。
- qoder envelope对10个成功记录均把input/output token和cost报为0，与用户账单
  不可核对，因此货币成本仍标记未知。基于召回、幻觉、尾延迟和实际调用次数，
  本候选不进入默认二阶段，也不作为OCR-2失败后的自动升级；生产路线维持Apple
  全量首层+本地OCR-2条件裁剪，并继续禁止任何生成式OCR整页替换。

#### 5.1.13 Apple Vision × Codex gpt-5.6-luna Normal Agent 配对实验

本实验回答“保留AQH项目约束的普通Codex Agent，能否在同一困难核心裁剪集上
超过本地OCR-2”。用户提供的单页命令显示Luna能够正确恢复标题、正文、图类型、
图例和核心数字，但单次报告`tokens used=28,019`；该正例只证明值得配对测试，
不能代替固定样本裁定。

- 样本、路由和人工事实源完全沿用5.1.11：10张
  `apple_bbox_core_crop.v1` PNG直接作为模型输入，逐图校验路径与SHA256，最终
  仍对照完整原始PNG。不得根据Luna单页结果重新选择样本。
- 调用固定为项目工作目录中的
  `codex -c model_reasoning_effort=low -m gpt-5.6-luna exec`普通Agent形态，
  保留项目AGENTS、用户配置和hooks，并记录CLI版本与实际报告的reasoning
  effort。用户已明确把示例中的默认`xhigh`改为`low`；每页使用独立
  `--ephemeral`会话、`--sandbox read-only`、`--json`、单worker及固定
  output schema。
- Luna只接收裁剪图片与`objective_image_core_extract.v1`提示，不接收Apple
  observation、OCR-2/Qwen输出、逐页裁定或正文上下文。提示明确禁止工具调用、
  文件读取、网络访问和项目检索。事件流若出现真实command/file/tool item，
  即使最终JSON正确也标记`context_contaminated=true`，不进入视觉质量比较；
  传输层`error` item只记作可靠性事件，不等同于访问项目上下文。
- 顶层和嵌套结构必须同时通过JSON Schema：page_type枚举、字符串数组、legend
  对象、table columns字符串数组及rows的string/null单元格均校验；合法JSON和
  非空payload不能替代原图内容裁定。
- 逐页继续记录真增益、实质错误字段、核心遗漏、whole-output核心安全性及
  Apple锚定字段级融合可用性；特别复核A06/A11大型表、A16涨跌/净增减持方向、
  A17“换手率”与98%/90%，以及裁剪边缘处是否使用常识补全不可见文字。
- 成本分别记录CLI墙钟、首轮失败/重试、`turn.completed` usage中的
  input/cached/output tokens和用户实际账单。tokens不是货币价格；若CLI usage
  与账单不能核对，报告两者但不自行估价。
- 输出固定隔离在
  `.data/cache/panyue_agent_market_research_training_codex_luna_core_route/`。
  在逐页裁定完成前不得改动生产路线；无论结果如何均不得直接写canonical正文、
  FeaturePack、训练标签或memory。
- 在正式模型调用前，A17首次wrapper冒烟因PROMPT参数位于CLI不可接受的位置，
  返回`Reading prompt from stdin... No prompt provided via stdin.`，0.27秒退出且
  usage为空。该记录不属于模型失败；修复只允许调整参数顺序与显式low配置，
  不得修改图片、提示内容或schema后再挑结果。
- low首轮A06因服务端流连续中断而失败；只允许用同一输入、同一配置定向重试
  A06一次。A07虽出现WebSocket断线及HTTPS回退事件，但事件流只有
  `agent_message`与传输`error`，没有任何工具访问，按本版本更正为非污染结果。
- 最终人工裁定：10/10页有真增益，3/10页有实质错误，4/10页有核心遗漏，
  4/10页整页安全，10/10页可在Apple字段锚定下吸收局部结果。A06虚构
  “国防、军工与豪华游轮”并漏掉完整第二换手率子列；A16把“上涨”写成
  “上证”；A17虽正确恢复“换手率、98%、90%”，但虚构了两列表头。
  该质量不优于OCR-2，且计入A06网络失败后实际墙钟显著更高，因此不改变
  Apple全量首层+本地OCR-2条件裁剪的生产路线。

#### 5.1.14 Article 原生文本 PIT matrix

自 v0.32.0 起，5.1.8–5.1.13 的视觉结论全部冻结为历史 benchmark；其中任何
OCR、模型输出、人工视觉转录或 `body_html` enrichment 都不得进入下一阶段
训练主链。正式 Article 文本入口为：

```text
.data/raw/mac/article
  + article_body
  + component
  + text
  + topic
  + topic_item
→ matrix/mac/article_text_pit.py::MacArticleTextPitMatrix
→ .data/matrix/mac_cn_doc_article_pit_text/
```

构建契约：

1. 只沿 SPEC.5.1.3 冻结的 v1/v2/v3 显式文本边、根 Article 的
   `V_ABSTRACT_ID`、源生 `V_BODY_HTML` 纯文本投影和 Topic 关系组装；不得传入
   `article_body_html_enrichments`。
2. 继续执行 `linyaheng`、显式损坏根和内部周报等 canonical 噪音规则。
3. 一行一篇正式 Article；索引固定为
   `MultiIndex(ann_date,biz_date,document_id)`。前两层都等于正式根
   `Article.V_PUBLISH_TIME`，不以 `V_UPDATE_TIME` 回填或排序；第三层
   `document_id` 是稳定行身份，完整三层索引必须唯一。
4. 同一发布时间可有多篇 Article，它们共享前两层时间轴但以第三层区分；不得
   人为增加纳秒、改写业务时间或聚合。消费端固定使用
   `MatrixAdapter.get_matrix("mac_cn_doc_article_pit_text", T=..., keep_ann=True)`；
   对带额外行身份层的 PIT 长表，默认 `keep_ann=False` 必须 fail closed，禁止
   静默折叠同刻文档。
5. matrix 保留空正文行并提供 `has_text/is_text_trainable`，不在基础数据层应用
   `minimum_document_tokens=80`、报告类型或年份等研究阈值。缺失
   `V_PUBLISH_TIME` 属于 PIT 硬错误，构建失败而非静默剔除。
6. `training_text=title + 空行 + content_text`；正文字符数、非空白字符数、
   行数、三代存储命中、恢复状态、Topic 和关系审计字段均为确定性特征。
   HTML、图片 URL、Image block、静态路径、OCR 结果和视觉 provenance 不出现在
   schema 中。
7. MAC raw 使用 `history/year=...`、`recent/date=...` 等嵌套分区；matrix raw
   loader 通过显式 `recursive=true` 读取。该开关默认关闭，其他数据源行为不变。
8. 新发布文档可走日常 update。若历史 Article/Text 被修复，虽然 raw 的
   `V_UPDATE_TIME` 变新，但 matrix 的物理分区仍由旧 `V_PUBLISH_TIME` 决定；
   必须执行全量 `build --force`，不能依赖 append 更新旧日文件。

2026-07-28 首次全量构建与审计快照：

- 共 5,792 篇 Article、33 个值列，时间覆盖
  `2016-06-26 09:57:00`–`2026-07-24 16:04:55`；完整三层索引唯一。
- 4,293 篇含原生正文，1,499 篇空正文留作后续合格性审计；241 个发布时间存在
  同刻多文档，共涉及 530 行，均由第三层 `document_id` 无损保留。
- 与 Web canonical cache 对照：5,770 篇非视觉 enrichment Article 的
  `content_text` 逐篇完全一致；22 篇 `visual_transcription` Article 均未继承
  视觉正文，matrix 仅保留其中 645 个原生文本字符，5 篇保持空正文。
- PIT 边界探针 `2018-10-09 09:18:00`：截面前 1ns 为 377 篇，截面时点为
  379 篇，准确新增同刻两篇；省略 `keep_ann=True` 确定性抛错。
- matrix governance audit 无 finding；目标 DQ 通过（索引唯一、单调、无 NaN/Inf）。
  全库 data-align 中该 matrix 与 `raw/mac/*` 的 scoped issue 为 0；全库仍有
  其他数据源既存 raw README 缺失等错误，不属于本项目改动范围。

### 5.2 OriginalDocument

每份完整 Markdown 至少包含：

```yaml
schema_version: report_document.v1
doc_id: stable_id
title: string
publish_ts: ISO-8601
report_type: [multi_label]
authors: [string]
institution: string_or_null
source: source_id
source_record_id: string
content_hash: sha256
dedup_cluster_id: stable_id
revision_of: doc_id_or_null
language: zh-CN
```

正文保留标题层级、段落、表格标题、图注、脚注和页码/offset 映射。清洗不得用摘要替换正文。

### 5.3 MetaDocument

```yaml
doc_id: stable_id
neutral_title: 不泄漏结论的标题
original_title: 原标题
publish_ts: ISO-8601
report_types: [multi_label]
topics: [post_extracted_multi_label]
entities: [market/asset/industry/company]
summary: 事实性短摘要
core_questions: [question]
regime_tags: [tag]
content_hash: sha256
```

meta 用于候选召回，不是目标答案。目标报告的 meta 和其近重复必须在生成阶段一并隔离。

### 5.4 RetrievalChunk

```yaml
chunk_id: stable_id
doc_id: stable_id
section_path: [heading]
chunk_type: paragraph/table/caption/list/mixed
token_start: int
token_end: int
text: string
context_prefix: document_title + section_path + local_summary
atomic_span_ids: [span_id]
publish_ts: ISO-8601
content_hash: sha256
embedding_model_version: string
```

默认 200–500 token，20–40 token overlap。表格、图注和其解释段应尽量保持在同一 chunk；不得因固定 token 长度切断表头与数据。

### 5.5 ReportFeaturePack

使用 SPEC.4.9 的八段提示生成。FeaturePack 是训练标签和评价中间表示，不替代 OriginalDocument。

### 5.6 SplitManifest

每次实验冻结：

```yaml
split_id: stable_id
corpus_snapshot: content_hash
index_snapshot: version
target_doc_ids: [doc_id]
excluded_doc_ids_by_target: {target_doc_id: [doc_id]}
train_years: [year]
validation_year: year
test_year: year
prompt_version: string
extractor_version: string
evaluator_version: string
memory_snapshot: version
training_llm_executor: codex
training_llm_model: gpt-5.6-sol
training_llm_reasoning_effort: xhigh
```

### 5.7 特征集标注

100份人工校准集按以下维度分层：

- 年份。
- 市场回顾/专题/季度展望/年度展望。
- 牛熊/震荡和宏观 regime。
- 数据密集型/逻辑密集型报告。
- 不同机构和写作风格。

标注对象：

1. EvidenceItem 及重要性权重。
2. 同指标/同概念不同度量/代理/无关/冲突的语义对。
3. CausalEdge、完整链和条件。
4. ConflictCard 和主矛盾。
5. source span 与 claim 的 groundedness。

双人标注分歧进入 adjudication；不以单个 LLM 的自我评价直接当 gold。

### 5.8 存储投影

- Obsidian: 原文、FeaturePack、memory 的人类可读 Markdown 投影和 graph。
- 关键词索引: 标题、正文、字段、tag 的 BM25/FTS。
- dense 索引: chunk embedding。
- 状态/版本: 数据库或 manifest，记录 snapshot、prompt、模型和 hash。
- 大型索引、向量和运行结果不进入 Git；研究目录只保存代码、SPEC、轻量配置和结论。

具体向量引擎不在 CP0 先验指定；CP2 使用同一接口比较候选引擎，以 Recall@k、nDCG@k、PIT违规率、延迟、可重建性和资源占用选定。此选择是工程 benchmark，不改变检索算法的语义契约。

### 5.9 样例先行的特征流水线

项目侧入口为 `exploration/build_training_features.py`。v0.32.0 后它应只读取
`mac_cn_doc_article_pit_text` matrix，不直接读取 raw，也不把 Web replay cache
作为训练事实源，并通过 `CacheWriter` 写入
`panyue_corpus_agent_market_research_training_features`。

默认研究快照以 `T=2025-12-31 23:59:59.999999999` 调用
`MatrixAdapter.get_matrix(..., keep_ann=True)`，与首轮
`start_date_repro=2016-01-01`–`end_date_repro=2025-12-31` 对齐。未来生产或新增
数据研究可以显式传入更晚的 `T`，但每次输出必须记录 matrix 名、截面时间和
输入快照 hash；不得通过直接读取 matrix 物理 parquet 绕过 `MatrixAdapter`。

流水线固定为四阶段：

1. **prepare**：
   - 以 Article text matrix 的 `document_id/title/content_text/publish_ts` 构建
     有序正文；读取时必须 `keep_ann=True`；
   - 对标题、正文和 block 文本做 NFKC、控制符、换行和空白规范化；
   - 生成完整 Markdown、稳定 clean hash、20-token 原子 span；
   - 生成 200–500 token 结构 chunk，30-token overlap 只用于超长 block；
   - exact hash 形成确定性重复簇，64-bit SimHash 只标记近重复候选，不自动删除。
2. **label**：
   - 将带 `source_span_id` 的全文和 `report_feature_pack.v1` 提示完整内联到
     `codex exec` 标准输入；
   - 固定 `gpt-5.6-sol/xhigh`、`--ephemeral`、隔离临时 cwd、read-only sandbox
     和 JSON 事件审计；Codex 不能直接写项目数据文件；
   - 确定性解析器检查事件流与最终消息文件，提取
     `<report_feature_pack>` JSON；
   - 校验八段键、`document_id`、schema 版本和 source span 引用；失败仅允许一次
     repair 调用，仍失败则保留原始响应和 audit，不伪造标签。
3. **flatten**：
   - 从合法 FeaturePack 确定性展开 meta、EvidenceItem、CausalEdge、
     complete chain、ConflictCard、conclusion 和 claim coverage 表；
   - LLM 负责语义抽取，ID、hash、引用完整性、扁平化、计数和质量门由脚本负责。
4. **split**：
   - 按 `publish_ts` 生成年份字段和候选年度 walk-forward assignments；
   - split 只引用 doc_id/hash/年份，不把 target FeaturePack 放进生成上下文；
   - 缺发布时间、空正文、短正文、悬空引用、LLM失败和近重复均保留审计状态。

专业短语在 prepare 后追加两种平级投影，不把“术语类别”先验写进 memory：

1. `phrase_occurrences_pit` 是逐字证据表。每条旧 occurrence 必须先按
   `document_id` 勾稽 Article matrix，再在当前 `content_text` 中逐字定位；
   发布时间必须与 matrix 的 `ann_date=biz_date` 一致。PPT、2025年末截面之后
   的记录、视觉正文专有词和无法逐字定位的记录进入 projection audit，不进入
   训练特征。
2. occurrence 的可见时间就是其所属 Article 的 `publish_ts`。作为历史检索证据
   时固定使用严格小于目标时点的过滤；与目标报告同文或同刻的 occurrence 均
   不可见。目标报告自身命中的短语只用于事后标签、专业语言覆盖度和 evaluator，
   不得放进生成 prompt。
3. `phrase_assets_pit` 保存全语料归并资产及其最晚源证据时点
   `available_after_ts=max(source occurrence publish_ts)`。accepted 可作为冷启动
   术语候选，borderline 只作审计/消融，rejected 不进生成上下文。
4. 由于资产裁决、词义和 `use_when/do_not_use_when` 是对整个归并组的事后总结，
   只有 `all_source_occurrences_native=true` 且
   `available_after_ts < target_publish_ts` 时，这些语义字段才可暴露给该目标；
   任一源 occurrence 来自 PPT、视觉正文、未来或无法锚定时，整条资产语义
   fail closed，只保留已验证的逐字 occurrence。不得用“至少一个历史命中”替代
   “全部证据已在当时可见”。
5. 物理层不为每个 target 展开巨大笛卡尔表；retriever 在运行时依据
   `publish_ts/available_after_ts`、document_id 和 near-duplicate exclusion
   生成目标级可见视图，并把 cutoff、候选数和排除原因写入 run manifest。

输出契约：

```text
.data/cache/panyue_corpus_agent_market_research_training_features/
├── original_documents.parquet
├── source_spans.parquet
├── retrieval_chunks.parquet
├── phrase_occurrences_pit.parquet
├── phrase_assets_pit.parquet
├── phrase_projection_audit.parquet
├── dedup_clusters.parquet
├── label_sample_manifest.parquet
├── feature_packs.parquet
├── meta_documents.parquet
├── evidence_items.parquet
├── causal_edges.parquet
├── causal_chains.parquet
├── conflict_cards.parquet
├── conclusions.parquet
├── split_assignments.parquet
├── feature_audit.parquet
├── feature_replay_index.parquet
├── feature_build_summary.parquet
├── meta.md
└── FEATURE_AUDIT.md
```

`--skip-llm` 允许先完成 prepare/split 并把文档标记为 `pending`，不生成伪
FeaturePack。默认运行使用 Qoder；已存在且
`document_hash + prompt_version + extractor_version` 相同的合法标注自动复用，
`--force` 才重标。

#### 5.9.1 首轮机器预标选择与续跑

首轮不是对 14,576 篇语料无差别调用 LLM，而是“全量确定性 prepare + 100 篇
分层机器预标”：

1. 首轮候选限定在 `start_date_repro=2016-01-01` 至
   `end_date_repro=2025-12-31`，并排除空正文、缺发布时间、低于
   `minimum_document_tokens=80` 和非近重复簇 canonical 文档；这些记录仍保留
   在全量 prepare/audit 中，只是不消耗首轮 Qoder 校准额度。其他质量问题保留
   为分层维度，不因 `review` 状态整体删除。
2. 在 Qoder 调用前，从原文确定性计算年份、报告类型、Word/PPT、数据密度、
   逻辑密度和质量状态；密度仅用于抽样覆盖，不作为语义 gold。
3. 以
   `publish_year × primary_report_type × document_type × density_profile × quality_status`
   为 stratum，各 stratum 内按
   `sha256(selector_version + corpus_snapshot + document_id)` 排序，再做稳定轮询，
   直到选满 100 篇。
4. 输出 `label_sample_manifest`，保存选择版本、stratum、样本顺序、选择 hash 和
   corpus snapshot。未选中的文档在 `feature_packs` 中保持 `pending`，不伪造空标签。
5. Qoder 可并发执行，但每篇调用仍是独立的无会话任务；只有主进程能够写
   checkpoint。中断后复用相同 hash/版本的 `valid`，重试 `failed` 和未完成的
   selected `pending`。
6. 首轮 100 篇是机器预标校准候选，不自动成为 gold。待八段标签形成后，再按
   抽取出的 regime、数据/逻辑密度和写作风格检查覆盖；不足的 stratum 通过新增
   样本补齐，不删除既有样本。

结构 chunk 的优化只允许消除重复扫描：同一超长 block 的 span overlap 必须由
`span.token_start < chunk.token_end AND span.token_end > chunk.token_start`
等价判定，chunk 边界、overlap token 数和 source span 集合不得改变。

#### 5.9.2 Web 标签与特征集审计

Web 继续作为只读旁路由，只读取 feature cache，不执行 prepare、Qoder 或
flatten。提供：

- `GET /api/data/training-features/summary`：最近构建时间、语料/切片/样本/
  valid/failed/pending 和各扁平特征表数量。
- `GET /api/data/training-features`：按状态、是否入选、年份、报告类型和关键词
  分页读取轻量 `feature_replay_index`。
- `GET /api/data/training-features/{document_id}`：按 document_id 谓词读取
  FeaturePack 八段、meta、EvidenceItem、CausalEdge/Chain、ConflictCard、
  Conclusion 与该文档 audit。
- `/data/training-features`：展示构建摘要、标签进度、分层样本、文档列表及
  八段/证据/因果/矛盾/结论/审计详情。

`feature_replay_index` 只保存列表与聚合字段，不复制完整 Markdown、FeaturePack
或 raw response；详情由服务端按 document_id 从对应 parquet 读取。页面不得将
历史 HTML、模型原始响应或 FeaturePack 字符串作为可执行 DOM 注入。

### 5.10 CP2 no-memory 检索冒烟

首个检索冒烟固定使用
`mac:article:000000000017402`《2023Q2资产配置委员会会议纪要》作为目标。该
标题只给出时间、会议类型和研究范围，不包含资产方向或核心结论；研究问题由
运行参数显式提供，不能读取目标 OriginalDocument、摘要、FeaturePack 或术语
命中后自动生成。首个问题冻结为：

> 站在2023年4月13日，面向资产配置委员会，对2023年第二季度国内外宏观环境、
> A股、债券、商品与组合配置的核心矛盾、关键证据、传导链和风险情景进行独立
> 研判。不得假设已知当日会议纪要的结论。

keyword/no-memory baseline 的确定性检索契约：

1. 先以目标精确发布时间做 `publish_ts < target_publish_ts` 硬过滤，再做任何
   文本打分；同刻和未来 chunk 不得进入候选。
2. 从 `dedup_clusters` 读取目标 `near_cluster_id`，排除同 cluster 全部文档；
   目标 document_id、clean hash 和 source span 均不得出现在候选或最终上下文。
3. BM25 使用本项目冻结的 `aqh_zh_lexical.v1` tokenizer，在可见 chunk 上生成
   `keyword_candidate_k=50`；首个 baseline 尚无已校准 reranker，按 BM25 分数、
   `publish_ts`、`chunk_id` 稳定排序取 `rerank_chunk_k=12`。该结果只叫
   `keyword_baseline`，不得伪称 hybrid 或 rerank 已完成。
4. 专业短语不对问题独立做全库语义匹配。只保留其 canonical occurrence 的
   `source_span_ids` 与最终12个 chunk 的 `atomic_span_ids` 有交集者，再勾稽
   `phrase_assets_pit`；必须同时满足 `cold_start_eligible=true` 和
   `available_after_ts < target_publish_ts`。
5. 输出候选表、最终上下文、可见术语表和 run manifest。确定性 hard gate 至少
   检查 future/same-time、target document、near duplicate、target span、
   phrase availability 五类泄漏；任一非零时 ReportGenerator fail closed。
6. 此阶段不注入 L1/L2/L3 memory，因此只能评价“固定底模 + PIT 证据/术语”的
   no-memory 能力。只有后续使用同一问题、同一检索快照和同一 evaluator 比较
   memory arm，才可把差异归因于非权重训练。

检索 hard gate 通过后，首个生成实验固定两臂：

- `control_no_context`：只给显式问题、as-of、报告结构与禁止伪造证据约束；
- `keyword_context_no_memory`：在完全相同输入上追加12个检索 chunk和由其
  source span 勾稽出的可见 accepted 术语。

两臂显式使用相同 `codex/gpt-5.6-sol/xhigh`、输出上限和
`report_generation.no_memory.v2`，均声明 `memory_snapshot=none`。生成进程只
读取 retrieval cache，不能打开特征 cache 的 target OriginalDocument、
FeaturePack 或扁平目标表。context arm 至少引用一个 `[chunk_id]`，且全部引用
必须属于 run manifest 的最终 context；control 不要求外部引用，但不得虚构
“根据某报告/某数据库”的不可验证来源。只有生成报告持久化后，独立 extractor
才可读取报告文本并以 `report_feature_pack.v1` 生成 answer FeaturePack。

一次性八段抽取在首个两臂实测中不具备稳定吞吐，后续 answer extractor 固定为
以下依赖图，而不是放宽 schema 或增加超时：

```text
section 1 ─┐
section 2 ─┼─ parallel
section 3 ─┘
section 3 → section 5 causal
section 3 + 5 → section 4 conflict
section 3 + 5 + 4 → section 6 conclusion
sections 1..6 → sections 7 / 8 parallel
8 verified sections → deterministic merge → report_feature_pack.v1
```

每个 section 继续读取同一完整生成报告与同一 source span map，但只输出自己的
固定 key 和字段。后续 section 的内联消息只追加上游已验证 JSON，以保证
`evidence_refs/causal_chain_refs/conflict_refs` 可检查；不能让模型重新改写上游
ID。任一段失败时整篇 answer FeaturePack 保持 failed，不用其他段的局部结果
计算 loss。

### 5.10 首轮 L1 学习与冻结消融

首轮 MemoryLearner 是“确定性误差编译 → LLM经验压缩 → 确定性memory封装”，
不是让模型自由复盘整篇目标报告。

1. **输入隔离**：只读取2021训练样本的
   `keyword_context_no_memory` ScoreCard、matched/unmatched、groundedness和
   target/answer结构项。2023 target、FeaturePack、pair judgment、旧实验误差和
   事后行情均禁止读取。
2. **ErrorCard编译**：
   - target侧未匹配项 → `missing_target`，severity=`1.0`；
   - answer侧未匹配项 → `extra_answer`，severity=`0.60`；
   - 已匹配但`pair_score < 0.60` → `low_fidelity`，
     severity=`1-pair_score`；
   - groundedness中`pair_score_blocked=true` →
     `ungrounded_evidence`，severity=`1.0`。
   每个`domain × error_type`按severity降序、stable error_id升序保留最多8张；
   payload只保留评价所需的结构字段，不包含整篇原文。
3. **经验压缩**：Codex Sol xhigh在单次隔离调用中输出3–8条经验。每条只能描述
   可复用的`statement / trigger_pattern / recommended_action / anti_pattern`，
   至少引用1个合法error_id；不得包含document_id、四位年份、样本标题、目标报告
   专有数值或把memory当市场事实。
4. **确定性封装**：
   - `memory_id = sha256(statement + trigger + action + anti_pattern)[:24]`；
   - `lifecycle_state=L1`、`provenance_scope=training`、
     `half_life_days=180`、`success_count=failure_count=0`、
     `validation_folds=[]`；
   - 初始质量
     \(q_m=\min(1,0.6\bar{s}+0.4\min(1,\log_2(1+n)/3))\)，其中
     \(\bar{s}\)为所引ErrorCard平均severity，\(n\)为独立ErrorCard数；
     创建时`activation_score=q_m`；
   - snapshot按`activation_score desc, memory_id asc`排序并由内容hash冻结。
5. **2023消融注入**：L1平时不进入生产冷启动。为验证候选是否有用，2023
   memory arm以`l1_validation_candidate`模式读取冻结snapshot，只把trigger、
   action和anti-pattern作为研究流程约束注入，禁止把memory作为数据来源或引用。
   no-memory与memory两臂使用相同问题、PIT检索包、生成提示、模型、reasoning、
   extractor和judge；唯一差异是该memory块。
6. **不越级晋级**：一次bundle消融无法归因到单条经验，因此无论bundle总分是否
   提升，本轮单条memory都保持L1。只有后续逐条/留一消融证明独立正增益，或第二个
   独立样本重复出现，才按生命周期算法进入L2；L3仍需至少两个年度fold。

## 6 因子集声明

### 6.1 当前状态

未触发 BaseFactor。以下是研究组件，不是 factor.py 中的 Factor 类：

| 组件 | 稳定输出 | 上游 | 下游 | 当前状态 |
|---|---|---|---|---|
| `ArticleTextMatrix` | PIT Article 文本长表 | MAC六表原生文本关系图 | CorpusBuilder | v0.32.0 已构建并通过PIT审计 |
| `CorpusBuilder` | Original/Meta/Chunk/PIT Phrase | `mac_cn_doc_article_pit_text` + 逐字术语证据 | Retriever | v0.34.0 切换与审计中 |
| `FeatureExtractor` | ReportFeaturePack | Original/Generated Report | Evaluator | Codex分段协议首轮24段全净，仍待gold校准 |
| `PITRetriever` | Evidence bundle | Meta/Chunk/Graph | Generator | keyword PIT首轮消融完成，hybrid尚待CP2 |
| `ReportGenerator` | Generated Report | Q/Context/Memory | FeatureExtractor | Codex Sol xhigh配对生成完成 |
| `LifecycleEvaluator` | ScoreCard/Loss | Target/Answer FeaturePack | MemoryLearner | 2021/2023首轮proxy评价完成，仍为machine_proxy_uncalibrated |
| `MemoryLearner` | L1/L2/L3 snapshot | Error cards | ContextCompiler | 7条L1完成，2023 bundle负增益，不晋级 |
| `WorkflowExplorer` | Branch ledger | Research question | Future factor research | 延后 |

### 6.2 未来 factor 化 gate

只有同时满足以下条件才允许新增 `factor.py`：

- 明确截面 symbol universe。
- 明确每个 T 的数值 score。
- 明确经济方向、频率、Dependency、PIT 和缺失处理。
- 定义 report/memory 输出如何确定性映射到 score。
- 新版本 SPEC 获得用户 checkpoint 审核。

## 7 Backtest参数表

### 7.1 当前 factor backtest 状态

| 参数 | 当前值 | 来源 | 备注 |
|---|---:|---|---|
| `enabled` | `false` | [研究态] | 当前无数值型因子 |
| `rebalance_period` | `1` | [研究态兼容占位] | 仅用于现有SPEC校验器解析；`enabled=false`，不得执行 |
| `entry_lag` | `1` | [研究态兼容占位] | 仅用于现有SPEC校验器解析；未来若启用仍须遵循P13 |
| `winsorize_sigma` | `None` | [显式不做] | 当前无 score |
| `standardize` | `none` | [显式不做] | 当前无 score |
| `min_listing_days` | `None` | [显式不做] | 当前不使用股票池 |
| `exclude_st` | `false` | [显式不做] | 当前不使用股票池 |
| `exclude_suspended` | `false` | [显式不做] | 当前不使用股票池 |
| `exclude_untradeable` | `false` | [显式不做] | 当前不使用股票池 |
| `training_mode` | `none` | [研究态] | 不训练模型权重 |

### 7.2 非权重训练评测参数

| 参数 | 当前值 | 用途 |
|---|---:|---|
| `target_visibility` | `after_generation_only` | 防目标泄漏 |
| `retrieval_cutoff` | `< target_publish_ts` | PIT |
| `test_update_allowed` | `false` | test 不进入 memory |
| `annual_walk_forward` | `true` | 按年份外推 |
| `min_prior_years` | `3` | 测试年前至少三年历史训练语料 |
| `validation_span_years` | `1` | 测试年前一年验证 |
| `test_span_years` | `1` | 未见年份测试 |
| `self_consistency_runs` | `2` | 关键样本抽取稳定性 |
| `max_memory_epochs` | `10` | 单fold迭代上限 |
| `early_stop_patience` | `3` | validation 停止 |

### 7.3 年度 walk-forward

对每个可评估年份 \(Y\)：

1. `train`: 所有年份 \(\le Y-2\) 的合规样本。
2. `validation`: \(Y-1\)。
3. `test`: \(Y\)。
4. 训练和 memory 选择只使用 train/validation。
5. 超参数、prompt、阈值和 memory snapshot 冻结后只运行一次 test。
6. 选定算法后，生产快照可使用截至 \(Y-1\) 的全部历史资料重新拟合外部状态，但不得使用 \(Y\) 的目标报告。

若某年份前序报告不足三年或样本数不足，fold 不成立，不通过扩大未来可见范围补样本。

### 7.4 年度热启动和实时 memory

- 每年从固定底模 + 历史已验证 training memory 启动。
- 上一生产周期的 online memory 不直接注入年度训练。
- online memory 转化为候选题目、FeaturePack 修订、错误标签或反例。
- 候选重新进入普通 train/validation 后，才可生成新的 training memory。
- training/online 是 provenance，不改变 memory 的半衰和晋级待遇。

### 7.5 生产期

封版后：

1. 每日按固定任务模板和临时问题生成报告。
2. 立即执行自评：引用、schema、三分量 proxy 和 hard gate。
3. 用户反馈转为结构化 label，不直接改 L3。
4. 可在事后加入 outcome audit，但市场结果只作为独立诊断，不替代 30/50/20 的研究质量 loss。
5. 所有线上实验记录 prompt/index/memory snapshot，保证可回放。

### 7.6 消融矩阵

| 实验轴 | A | B | C |
|---|---|---|---|
| chunk | 固定20 token | 200–500结构块 | 结构块+late/contextual chunk |
| retrieval | keyword | dense | keyword+dense+graph+rerank |
| context | 只注入chunk | chunk+按需全文 | 全文直接注入 |
| memory | 无memory | 仅training | training+当期online |
| feature | 全文相似度 | Evidence+Logic | Evidence+Logic+Conflict |
| branch | 单路线 | 并行分支无共享 | branch ledger+消融裁决 |

test fold 只用于最终报告，不用于选择 A/B/C。

## 8 Backtest预期

### 8.1 研究终态预期

| 指标 | 最低门槛 | 说明 |
|---|---:|---|
| `future_leakage_rate` | `0` | 任一泄漏直接失败 |
| `target_leakage_rate` | `0` | 目标及近重复不可见 |
| `schema_valid_rate` | `>= 99%` | 一次重试后 |
| `citation_grounded_rate` | `>= 95%` | 数字与方向性事实 |
| `S_total_gain_vs_no_memory` | `>= 0.05` | 未见年份平均 |
| `S_logic_regression` | `>= -0.02` | 不以牺牲逻辑换总分 |
| `S_conflict_regression` | `>= -0.02` | 主权重不得退化 |
| `S_data_regression` | `>= -0.02` | 视野不得退化 |
| `cross_year_positive_rate` | `>= 70%` | test年份中相对baseline正增益 |
| `memory_ablation_gain` | `>= 0.02` | 移除L3后总分应显著下降 |

这些是首版研究 gate，不是承诺的生产效果。最终阈值只能在 gold calibration 与 validation 上修订，不能根据 test 结果追调。

### 8.2 中间验证锚点

| 锚点 | 判定 | 产物 |
|---|---|---|
| A1 | 同一指标不同来源能满分匹配，口径冲突得零 | semantic-pair audit |
| A2 | 一个答案证据不能覆盖多个目标证据 | Hungarian matching audit |
| A3 | 零散因果边齐全但缺完整链时，`S_chain` 显著扣分 | causal graph fixture |
| A4 | 罗列多个矛盾但未识别主导力量时，`S_conflict` 不高 | conflict fixture |
| A5 | 加入目标近重复可显著抬分且被 leakage gate 捕获 | leakage canary |
| A6 | 无效 memory 会因 validation 负增益或半衰而降级 | lifecycle replay |
| A7 | AGENTS 硬约束事件可直接L3，但随后仍能正常衰减降级 | constraint-event replay |
| A8 | annual online memory 不直接进入下一年训练上下文 | snapshot diff |

### 8.3 Checkpoint 与产物

| CP | 目标 | 必需产物 | 通过条件 |
|---|---|---|---|
| CP0 | 冻结研究协议 | SPEC/manifest | 本版本 |
| CP1 | 语料盘点与特征化 | corpus profile/dedup/Feature audit | 日期、类型、来源、缺失可解释；Qoder schema 可续跑 |
| CP2 | 特征与检索 | 100份gold/retrieval benchmark | PIT=0违规，hybrid优于baseline |
| CP3 | evaluator | pair/graph/conflict calibration | 人工audit达到门槛 |
| CP4 | 单年训练 | memory epoch ledger | validation可早停、可回放 |
| CP5 | 多年walk-forward | yearly scorecards | test增益与稳定性过门 |
| CP6 | 生产shadow | daily report/online memory | 不污染年度训练 |
| CP7 | factor workflow | branch ledger experiment | 多分支优于单路线 |
| CP8 | 反哺决策 | ADR/迁移建议 | 再决定plugin/skill/quant_core |

### 8.4 多分支 factor workflow（后续研究）

CP7 只在 CP5 通过后启动：

1. 从一个因子研究问题生成 branch tree。
2. 每个分叉写明 hypothesis、唯一变化项、所需数据、预期结果和停止条件。
3. 分支 Agent 独立执行，不共享未验证结论。
4. 叶子节点使用相同 scorecard 和 deterministic runner 结果。
5. 用逐项消融、Pareto frontier 和稳健性选择路线，不凭单次最优指标。
6. 失败分支也转为 L1 候选经验，避免后续重复踩坑。

该 workflow 未来必须继续遵循 P1：LLM 负责假设、路由与解释，因子值、IC、优化和归因由 `quant_core` runner 完成。

## 9 前视偏差清单

- [ ] **目标正文隔离**: 生成完成前，目标 Original/Meta/Chunk/FeaturePack 均不可见。
- [ ] **近重复隔离**: 目标报告摘要、路演版、翻版、修订版、引用其结论的后续报告一并排除。
- [ ] **时间边界**: retrieval 必须满足 `publish_ts < target_publish_ts`；日期精度不足时保守排除同日文档。
- [ ] **标题泄漏**: 包含结论的标题必须 neutralize，neutralizer 版本随 split 冻结。
- [ ] **标签泄漏**: 由完整目标正文抽取的 topic、summary、conflict、embedding 不得进入生成阶段。
- [ ] **索引泄漏**: 向量索引和 BM25 snapshot 必须按 fold 重建或做等价的严格可见性过滤。
- [ ] **memory 泄漏**: validation/test 样本产生的 memory 不得回流到同一 fold 的生成。
- [ ] **judge 泄漏**: evaluator 可以事后看 target，但 evaluator 结果不得改变已封版 test 输出。
- [ ] **年度泄漏**: 当年 online memory 不得直接作为下一年度训练 memory；必须转候选并重走验证。
- [ ] **修订时间**: 使用报告修订版时，以修订公开时间为可见时点，不沿用原报告日期。
- [ ] **数据发布日期**: EvidenceItem 使用真实可见/公告时间，不把业务期当可见时间。
- [ ] **人工标注隔离**: gold audit 子集不参与 prompt、阈值和超参数调整。
- [ ] **全文展开审计**: Agent 主动访问的完整文档也必须记录并通过 PIT/去重过滤。
- [ ] **生产结果隔离**: 事后市场表现只用于 outcome audit，不反向篡改原时点目标报告。

---

## 附录 A：首轮执行顺序

1. `CP1_ARTICLE_TEXT_MATRIX`: 构建并审计
   `mac_cn_doc_article_pit_text`，确认原生文本覆盖、同刻多文档由第三层身份
   完整保留、PIT 截断与视觉字段零进入。
2. `CP1_CORPUS_AUDIT`: 从 Article text matrix 实现清洗、切片、去重候选和质量审计。
3. 固化 `report_document.v1`，将原始文本转为标准 Markdown，并生成原子 span 与结构 chunk。
4. 通过 Qoder CLI 先做机器预标，抽取 100份分层样本进入人工校准，形成 gold FeaturePack。
5. 构建 keyword/dense/graph 候选检索 benchmark。
6. 实现 target neutralization、PIT split 和 leakage canary。
7. 实现 Evidence/Logic/Conflict evaluator。
8. 运行 no-memory baseline。
9. 运行 L1→L2→L3 memory epochs 与消融。
10. 运行年度 walk-forward。
11. 通过后进入生产 shadow，再研究多分支 factor workflow。

## 附录 B：研究产物目录约定

计划中的后续文件（本版本尚未创建）：

```text
factor/panyue/agent_market_research_training/
├── SPEC.md
├── manifest.json
├── exploration/
│   ├── build_mac_report_corpus.py
│   ├── build_training_features.py
│   ├── training_features.py
│   ├── prompts/
│   │   └── report_feature_pack.v1.txt
│   ├── corpus_audit/
│   ├── retrieval/
│   ├── evaluator/
│   └── memory/
└── rounds/
    ├── r1/
    ├── r2/
    └── ...
```

每个 round 至少保存：

- `RUN_MANIFEST.json`: corpus/index/prompt/evaluator/memory snapshot。
- `SCORECARD.json`: 三分量和 hard gate。
- `ERROR_CARDS.jsonl`: 未覆盖、错配、逻辑缺边和矛盾误判。
- `MEMORY_DELTA.jsonl`: 候选、晋级、降级及依据。
- `ALIGN_REPORT.md`: 与本 SPEC 的一致性。

所有计算型指标必须由确定性脚本生成；Agent 只负责解释、归因和路线选择。
