# ALIGN REPORT — agent_market_research_training（历史 v0.58.0）

> 历史对齐报告：本文件只证明 v0 数据恢复、Web 回放、视觉实验和 memory
> 试验的历史状态。当前 v1 协议与 checkpoint 见
> [[SPEC|SPEC v1.0.0]] 和 [[ALIGN_REPORT|v1 对齐报告]]。

## Apple Vision × Codex Luna low 核心裁剪裁定

`CP1_CODEX_LUNA_CORE_ROUTE_REJECTED_KEEP_LOCAL_OCR2`。按SPEC v0.31.4至
v0.31.7冻结协议，复用v0.31.1完全相同的10张困难裁剪PNG及SHA256，以完整
原始PNG人工裁定。模型固定为项目内普通Agent `gpt-5.6-luna`，按用户要求显式
使用`-c model_reasoning_effort=low`；逐页ephemeral、read-only、单worker及
JSON Schema，只接收裁剪图与客观字段提示，不接收Apple/OCR-2/Qwen结果或报告
上下文。

首轮9/10成功；A06因服务端流连续中断失败一次，完全相同输入定向重试后成功。
A07的WebSocket断线与HTTPS回退属于传输可靠性事件，事件流没有command/file/
tool访问，不构成上下文污染。最终10/10 schema合法、0/10上下文污染。

人工逐页裁定为真增益10/10、实质错误3/10、核心遗漏4/10、整页核心安全4/10、
Apple锚定字段级可用10/10。A06找回OCR-2漏掉的“中证500”和“铝”，但虚构
“国防、军工与豪华游轮”且漏掉完整第二换手率子列；A16把“上涨”写成“上证”；
A17正确恢复“债转股换手率、98%、90%”，但给无表头单行虚构两列表头。相比
OCR-2的真增益10/10、错误2/10、遗漏4/10、整页安全4/10、字段级可用10/10，
Luna未形成质量优势。

最终成功记录累计609.72秒；废弃A06失败调用另耗622.45秒，实际模型调用累计
1232.17秒。叠加Apple后为1241.35秒，比Apple+裁剪OCR-2的729.13秒慢70.25%。
成功记录CLI usage下限为input 266,258、cached input 25,344、output 6,209、
reasoning output 2,379 tokens；A06失败调用没有usage，故不能把这些数字视为
实验总消耗。

结论：Luna low明显优于Qwen候选，但不通过生产替换门，也不作为OCR-2失败后的
自动回退。生产继续使用Apple全量首层+本地OCR-2条件裁剪+Apple字段锚定融合。
证据见`exploration/CODEX_LUNA_CORE_ROUTE_REPORT.md`、
`exploration/CODEX_LUNA_CORE_ROUTE_ADJUDICATION.json`及独立cache
`.data/cache/panyue_agent_market_research_training_codex_luna_core_route/`；
未写canonical正文、FeaturePack、训练标签或memory。

## Apple Vision × Qwen3.8-Max-Preview 核心裁剪裁定

`CP1_QWEN_CORE_ROUTE_REJECTED_KEEP_LOCAL_OCR2`。按SPEC v0.31.2预注册协议，
复用v0.31.1完全相同的18页Apple结果、10个困难页、裁剪PNG和SHA256，只把
二阶段从本地OCR-2替换为qodercli `Qwen3.8-Max-Preview`。输入直接使用PNG，
固定`--reasoning-effort max`、禁工具、无会话、单worker；输出只允许页面
类型、标题/正文原字、图例和表格。逐页结论以完整原始PNG为准。

首轮8/10成功；A05与A16均因
`Network attempt failed at response_headers`失败，各一次原输入重试后取得
10/10合法JSON。但人工裁定仅5/10页有真增益、4/10页新增实质性错误字段、
8/10页遗漏核心内容、1/10页整页可直接采用、5/10页可在Apple字段锚定下吸收
局部字段。A05虚构OCR训练流水线，A11虚构Apple季度业绩，A16虚构Apple
Intelligence，三页输出与原图完全无关；A06/A08对清晰页面整页拒识；A07将
原文“偏低的水平”改为“安全水平”。A17正确恢复“债转股换手率、98%、90%”，
但以`columns:[null,null]`表示无表头，现有顶层schema校验没有捕获嵌套偏差。

最终成功记录墙钟累计794.75秒，两次废弃失败调用另耗时138.90秒，Qwen实际
调用累计933.65秒；叠加Apple 9.18秒后为942.83秒，比Apple+裁剪OCR-2的
729.13秒慢29.31%。成功envelope报告API时间累计534.69秒，但input/output
token与cost均为0，不能代替用户实际账单。

结论：Qwen候选不通过生产门，不进入默认二阶段，也不作为OCR-2失败后的自动
升级。生产继续使用Apple全量初筛+本地OCR-2条件裁剪+Apple字段锚定融合。证据见
`exploration/QWEN_CORE_ROUTE_REPORT.md`、
`exploration/QWEN_CORE_ROUTE_ADJUDICATION.json`与独立cache
`.data/cache/panyue_agent_market_research_training_qwen_core_route/`；未写
canonical正文、FeaturePack、训练标签或memory。

## Apple Vision × 裁剪 OCR-2 核心信息裁定

`CP1_OCR_CORE_ROUTE_PASS_WITH_APPLE_ANCHORED_FIELD_GATE`。按SPEC v0.31.1
§5.1.11，在既有固定18页及原图SHA256上复用Apple observation，只保留正文、
页面类型、图例和表格内容四类核心字段。坐标刻度、曲线值、趋势、主观解释、
来源和页脚不进入评分。Apple根据文本、confidence与bounding box确定性识别
页面并触发大型数值表、图例缺口、低置信标题和核心词形/数值异常区域；OCR-2
只读取这些区域的无增强裁剪合成图。

Apple页面类型判断18/18正确；10页进入OCR-2，8页直接通过。Apple总耗时
9.18秒，10张裁剪图OCR-2总耗时719.95秒，新管线合计729.13秒、平均
40.51秒/原始页。旧固定18页Apple+全页OCR-2合计1733.95秒、平均
96.33秒/页，墙钟耗时降低57.95%。Apple与本地OCR-2没有qodercli/API逐次
token账单，但仍消耗本机CPU时间、内存和电力。

人工逐页看原图裁定后，OCR-2在10/10路由页提供真增益，但整段核心输出仅
4/10可直接使用。A06大表漏掉“中证500”和“铝”两行；A07、A09_P01、
A09_P06截断正文；A16把被裁切的左分组列臆测成“问题/策略”；A17正确恢复
98%/90%，却把Apple正确的“换手率”改成“携手率”。因此裁剪降低成本和
搜索空间，但没有消除生成式OCR的遗漏与猜测。

结论：通过低成本条件路由能力检查，但绑定**Apple字段锚定门**。OCR-2不得
整页、整段或整表替换Apple；正文只做异常token纠错，图例只补到已有图标题，
大表以Apple行集合为底按行/单元格取并集，未知行列与排除字段一律拒绝。
本样本没有bar/scatter，不能外推。证据见
`exploration/OCR_CORE_ROUTE_REPORT.md`、
`exploration/OCR_CORE_ROUTE_ADJUDICATION.json`及独立cache
`.data/cache/panyue_agent_market_research_training_ocr_core_route/`；未写
canonical正文、FeaturePack、训练标签或memory。

## GLM-5.2 × Cantus 固定18页图片客观信息裁定

`CP1_QODER_VISION_BENCHMARK_PASS_WITH_ATTACHMENT_AND_CONFLICT_GATE`。按
SPEC v0.29.3 §5.1.10，在 `OCR_FUSION_ADJUDICATION.json` 冻结的18页原图上
以同一提示词、`--reasoning-effort max` 测试 qodercli `GLM-5.2` 与
`Cantus`。原始PNG哈希保持人工真值锚点；模型输入采用等比例
`jpeg_q90_max1300.v1`，不裁切、不增强、不叠加OCR。输出只允许直接可见的
标题、正文、表格、图例、坐标轴、来源与页脚，不允许趋势概括或投资解释。

人工逐页看原图裁定后，GLM-5.2为8页complete、5页mostly、2页partial、
3页poor，可用13/18，未发现实质性金融幻觉；但A12/A13只恢复行名、A20只恢复
孤立单元格，且时序图常遗漏中间日期。Cantus为15页complete、2页mostly、
1页unavailable，可用17/18；17个视觉页中有1页实质性错误：A16把“能源指数
上涨”写成“能源指数上证”。A11另有columns与rows长度不一致的结构错误，
A17–A19均把“产业资本”截成“产业资”。

两模型的调用链均出现附件路径可见但像素未注入。首次可消费结果分别为
GLM 13/18、Cantus 14/18；每个失败页最多一次强制重试后，GLM获得18/18视觉
结果，Cantus为17/18，A20两次均无像素。因此成功退出与schema合法不能作为
视觉推理成功判据，生产必须检查visual payload、保留页级重试预算并提供回退。

最终采用记录中，GLM平均118.78秒/页、总计2,138.09秒，Cantus平均32.54秒/页、
总计585.76秒；计入废弃调用的实际协议耗时分别为2,421.59秒和791.15秒。
相较既有Apple约0.46秒/页与OCR-2 CPU约87.25秒/页，本节当时的能力结论是
Cantus可作为Apple困难页的二阶段候选。该结论已被v0.31.0用户实际账单成本
决策废止；Cantus与GLM均不进入当前生产路由，只保留历史研究证据。

结论：能力检查通过，但必须绑定**像素到达、表格结构、数字、金融方向**四类
确定性门。任何输出仍只是候选视觉证据，不写canonical正文、FeaturePack、
训练标签或memory。逐页证据见
`exploration/QODER_VISION_BENCHMARK_REPORT.md`与
`exploration/QODER_VISION_ADJUDICATION.json`；运行产物隔离在
`.data/cache/panyue_agent_market_research_training_qoder_vision_benchmark/protocol_v4/`。

## Apple Vision × OCR-2 Article ID≤20 全量互证

`CP1_ARTICLE_ID_LE_20_OCR_FUSION_PASS_WITH_ROUTING_GATE`。按 SPEC v0.26.0
§5.1.9 对 canonical Article 根ID 3–20的18篇正式报告进行全量盘点；17篇包含
图片，共64个图片出现位置，63个本地可访问，按文件SHA256去重后为62张唯一
图片。唯一不可访问项A13_P03是历史Windows YNote本地路径，明确标记
`relative_unmapped`，没有使用同名或相邻图片替代。

Apple Vision与DeepSeek-OCR-2均完成62/62张、失败0。Apple总推理28.45秒，
单图均值0.46秒；OCR-2采用官方固定revision、`Free OCR`和CPU BF16兼容层，
最终采用结果总推理5,409.58秒、单图均值87.25秒，约为Apple的190倍。A11首轮
1,024-token输出在大表中途截断，已保存原记录并用2,048 tokens单页重试；若计入
废弃推理，OCR-2实际实验耗时5,517.21秒，约为Apple的194倍。62张均验证了断点
续跑，重复启动时pending为0。

确定性互证得到1,572个一致行对、973个Apple单边候选、614个OCR-2单边候选、
421个数值冲突和8个金融方向冲突；35/62页存在数值冲突、6/62页存在方向冲突，
去重后共39/62页至少有一种冲突。因此单边候选并集不是命中率，也不得自动写入
正文。方向门实际捕获了`超卖→超买`、`净增持→净减持`、
`止涨下跌→上涨下跌`等会反转金融含义的错误。

18页固定人工裁定集中，7页（38.9%）确认两引擎互补提高真实客观信息覆盖，
包括大表、旋转坐标轴和Apple零覆盖页；11页（61.1%）出现OCR-2新增假字段，
未经看图不能安全采用。A4_P06是明确正例：Apple返回0条，OCR-2恢复标题、
正文、图例、横纵轴、来源和页脚；A5_P01、A9_P01、A14_P01、A18_P01等则分别
出现跨面板复制、虚构刻度/图例和买卖方向反转。

结论：互证能力通过，但**只允许条件路由，不允许全量自动合并**。生产设计应为
Apple全量首层，按零/低覆盖、大表断裂、旋转轴缺失和数字碎裂路由困难页至
OCR-2；OCR-2单边字段保持候选，数字、单位、日期、正负号和方向冲突必须拒绝
自动采用或进入原图复核。Apple位置框继续作为位置事实源。完整证据见
`exploration/OCR_FUSION_ID_LE_20_REPORT.md`及
`exploration/OCR_FUSION_ADJUDICATION.json`。全部推理与融合结果隔离在独立
cache，未修改raw、canonical正文、FeaturePack或训练标签。

## DeepSeek-OCR-2 同图基准对齐

`CP1_REPORT_IMAGE_OCR_BENCHMARK_PARTIAL_PASS`。已按 SPEC v0.25.0 §5.1.8
下载固定 revision 的官方 DeepSeek-OCR-2 3.389B 权重，权重SHA256为
`d8ff67a424ba6f4dd077885eb9d6a05d2537e76fe5491f0e2a9b712f8c8870fa`；
Python 3.12/PyTorch 2.6 runtime、设备兼容代码镜像、源/目标代码hash和原始输出
均在独立cache留痕，未改写raw、canonical正文或训练标签。

Apple M4 Pro的MPS BF16兼容路径未通过：`Free OCR`产生数字乱码，Markdown
模式返回空输出；同权重CPU BF16恢复正常，故MPS结果不得消费。CPU三页实测中，
A4_P1完整恢复10行、7列表格，60/60数值单元格正确；A9_P6恢复27/27旋转横轴
日期和2/2图例，但遗漏左轴；A5_P1左面板横轴10/10，右面板仅2/10并错误复制
左图时间轴，另新增不存在的8.0和10%刻度。CPU单页耗时83.9–121.9秒、
峰值RSS约8.4–8.7GB，对应Apple Vision独立进程0.43–0.75秒。

结论与逐项证据见
`exploration/OCR_BENCHMARK_REPORT.md`。当前只通过“能力有效”检查，不通过
“本机工业化”检查；官方CUDA后端尚未测试，因此保持PARTIAL PASS。后续若进入
生产，应采用Apple Vision全量首层、OCR-2困难页路由，并对面板坐标、轴序列、
新增数字和跨面板重复执行确定性审计。

## 结论

`CP1_PRE2020_TANGXIAODONG_VISUAL_ENRICHMENT_PASS`。按正式根
`Article.V_PUBLISH_TIME < 2020-01-01`、`root_content_char_count <= 100`、
源 Text 有序图片数 `>= 20` 对 `tangxiaodong` 的 659 篇历史 Article/Report
做全量筛查，共命中 21 篇；6 篇已有视觉正文，新增 Article
657/659/660/663/664/665/666/667/668/669/670/672/673/677/678 共 15 篇、
775 页完成逐页 Apple Vision OCR 与人工语义重建。15 篇全部通过
Article/Text 身份、完整图片 URL 页序、页数和 HTML SHA256 确定性绑定，
canonical 均为 `body_html_source=visual_transcription`，Web 用根 V_ID
逐篇唯一命中、返回 34—92 张原图与 `quality_status=ok`。本轮未调用
qodercli、未运行机器标签。

15 篇的语义正文不是 OCR 原文堆叠，而是按核心结论、证据链、投资映射与
失效条件重建。Article 657 封面时间为 2016 年 2 月、早于 MAC
2017-02-06 发布时间，属于旧报告晚入库；Article 668 正文主动声明主要复用
2013 年报告和历史数据，已标记为历史方法框架而非 2018 年即时判断；Article
673 和 677 的最新显式数据日分别为 2019-06-12 和 2019-12-10，均早于正式
发布时间。15 篇 `pit_review_status` 均为 `passed_no_future_content`。

既有 `CP1_IMAGE_ARTICLE_BODY_HTML_ENRICHMENT_PASS_WITH_PIT_BLOCK` 结论继续
有效：Article 662 /
Text 2071《A股风格指数构建框架》的35页图片报告已重建为详细 canonical
正文，覆盖13类指数的构建规则、关键公式、调仓口径与15页完整绩效表。35张源图
顺序、Article/Text 身份与 HTML SHA256 均通过确定性绑定；Web 按
`000000000000662` 唯一回放，详情为 `quality_status=ok`。

该报告不能直接作为2017-12-29的训练样本：根 `V_PUBLISH_TIME` 和封面均为
2017-12，但报告截图明确包含截至2018-04-26/27的数据，且源图在2019年才写入
OSS。正文继续用于回放与人工审计，provenance 已写入
`pit_review_status=blocked_temporal_conflict`；在人工裁定真实可见时间前，
训练、检索和 walk-forward 必须排除，且不得自动改写根发布时间。

项目关系文档 `### Topic`
区段中的 66 行完整 Topic 表已由 data skill 确定性解析，来源区段
SHA256=`8a72ed0489b43c56f573e92f01bcdd540084cc42615d03f37c911471512bb9c0`。
解析结果先生成标准 MAC staging package，再经 manifest/MD5、分区和全源主键
审计执行单表 `partial_full` 原子安装。当前 raw 13 表齐全，共 1,694,935 行；
所有表空主键和重复主键均为 0。

canonical 重建后，2,480 条 `direct_topic_id` 与 2,486 条
`topic_item_membership` 边全部 `resolved=true`，仍覆盖 2,483 篇文档；215 个
原空标题已经按 Topic+版本恢复，仅余 5 个没有可解析 Topic 标题的空标题。
按用户确认的语料口径，canonical 另剔除四位指定作者的周度工作报告 65 篇、
三代正文回放后仍为 `missing` 的损坏周度工作报告 78 篇，以及损坏 Article
`000000000000371` 1 篇；raw 不删除这些源记录。

MAC 回放列表和详情已经展示可复制的
根 `V_ID`，列表搜索也可按 `V_ID`/`document_id` 精确定位。详情在 Article 仍标记
`missing` 且 canonical `content_text` 为空时，会尝试读取同一 cache 行的
`body_html`，在服务端剥离标签和 script/style 后返回纯文本，并标明
`body_html_fallback`；这一兼容回放不改写 parquet、content hash 或训练质量状态。

Article 655 /
Text 2047《看好基建，战略性布局资本品》原正文是39张有序PPT截图，现已逐页
视觉复核并生成9,692字符的详细文字报告。派生 `article.body_html` 带
Article ID、Text ID、39个完整有序图片URL、页数和HTML SHA256溯源；构建器
只有在源 Text 确实属于该 Article、解码成功且图片URL逐项相等时才合并。
Oracle raw、`root_metadata_json.v_body_html` 和原始图片HTML均未修改。

本轮按同一协议继续完成 Article 656 / Text 2060
《关于2017年A股市场、制造业的思考》28页和 Article 658 / Text 2063
《买入优秀的“中国制造”（二）》34页逐页视觉复原。两篇分别生成4,650和
6,037字符 canonical `content_text`，原28/34张图片及顺序完整保留；详情API
均返回 `quality_status=ok`、`support_recovered` 和
`content_display_source=canonical_content_text`。第二篇源封面可见
“2016年4月”，但正文数据截止2017-03-24且 Article 发布于2017-03-28；正文
显式记录该源版本异常，PIT仍严格使用 `Article.V_PUBLISH_TIME`。

v0.15.0 再完成 Article 671 / Text 2088《探讨Q2市场状态》45页和
Article 676 / Text 2097《从当前估值的极端分化谈起》56页逐页复原，
分别生成7,888和10,891字符 canonical `content_text`。两篇正文不是原始
OCR堆叠：Article 671按“完整上涨波段→趋势上涨/高位震荡/趋势下跌→仓位与
风格”重组；Article 676保留原报告“三项结论+三项启发”结构，并在二次终审中
校正基金份额单位、行业两两相对PB口径、回购/减持统计、微软回购时间边界及
ETF流动性风险主体。101张源图及顺序全部保留，未调用 qodercli、未运行训练标签。

v0.16.0 完成 Article 661 / Text 2069《2018年投资策略：资产的流动性是首要
考量》49页逐页复原。根记录原先只从 Text 2068 取得90字摘要，真正正文是
v1 `Article → ArticleBody → Component(APP_ID=8) → Text 2069` 的49张有序
图片；本轮严格区分两条来源，将图片正文按“配置盘与交易盘→全球资产定位→
历史抱团→2018年周期与政策→流动性优先策略”重组为8,228字符恢复正文。
canonical 同时保留90字摘要和49张原图，详情API返回8,318字符完整
`content_text`、`visual_transcription` 来源和 `quality_status=ok`，未调用
qodercli、未运行训练标签。

v0.17.0 完成 Article 662 / Text 2071《A股风格指数构建框架》35页逐页复原。
报告完整保留价值、成长、周期、五档规模、动量、动量交价值/成长、反转、
低波动、公募基金持仓和QFII持仓共13类指数的样本空间、筛选方式、等权规则、
调仓频率和历史结果；15个绩效页均逐项记录策略、中证500、沪深300的区间收益、
年化收益和最大回撤。v1 Component/Text、根 `V_BODY_HTML` 与 v3 BodyID/Text
三种正文载体实际指向同一35图序列，canonical 只绑定一份页序列，不把它们重复
拼接。源页中的 `LOW VOLALITILITY`、成长页英文标题和总市值单位异常均显式保留
并说明，未调用 qodercli、未运行训练标签。

Topic 与 TopicItem 已加入 MAC exporter、raw 合约、canonical corpus、Web API
和回放页；直接 Topic、TopicItem 反向成员、APP_ID 类型分派和缺失标题恢复均已
在全量数据上完成对齐，不再等待远端 Topic 下载。

Article 三代正文协议继续保持上一版结论。v0.8.0 之前把
`Component.V_APP_ID` 忽略后再按跨表相同 ID 猜类型，导致大量合法 Text 因
Article/Chart 的 ID 碰撞被误判为 ambiguous。v0.8.0 已按源系统历史演进冻结
三代协议：

1. v1 `Article → ArticleBody → Component(APP_ID=8) → Text`
2. v2 `Article → ArticleBody → Component(APP_ID=3) → Article → ... → Text`
3. v3 `Article.V_BODY_ID → Text`

`tangxiaodong` 当前 `missing=53`；其中 Article 仅余 1 篇，另 52 篇是
Report/PPT。
机器打标仍暂停，剩余 Report/PPT、Article 14416 源关系缺口和本地 v2
nested Article 缺口完成审计后
再进入 feature prepare。

## Topic 文档 Full 导入与语料排除对齐

| SPEC v0.14.0 契约 | 实际结果 | 结果 |
|---|---|---|
| 只解析固定 Topic 区段 | `### Topic` 至 `#### Topic_Item` 内唯一 `text` block | PASS |
| 固定字段与主键 | 14 列顺序一致；66 个 15 位 `V_ID` 唯一 | PASS |
| 来源可追溯 | manifest 保存文档相对路径、区段名、区段/表 SHA256 | PASS |
| 不直接写 raw | 临时 staging parquet → 标准 importer `partial_full` | PASS |
| raw 原子闭合 | 13表、1,694,935行；空主键0、重复主键0 | PASS |
| Topic 关系解析 | direct 2,480 + membership 2,486，全部 resolved | PASS |
| 缺失标题恢复 | `topic_version=215`；无法恢复的空标题仅余5篇 | PASS |
| 指定作者内部周报 | `panyue/zuoyafei/fengdong/yanghaiquan` 共65篇剔除 | PASS |
| 损坏周度工作报告 | `content_recovery_status=missing` 共78篇剔除，包含10004/10057/10061 | PASS |
| 显式损坏复盘 | Article 371 从 canonical 剔除、raw 保留 | PASS |
| Web 回放 | 4个指定损坏 V_ID 搜索结果均为0；Topic恢复标题可按 V_ID 回放 | PASS |

## TopicItem 单表 Full 导入对齐

| SPEC v0.12.0 契约 | 实际结果 | 结果 |
|---|---|---|
| manifest/MD5 校验 | 1 文件、12,801 行、MD5一致 | PASS |
| 单表 full 原子覆盖 | `partial_full` 只替换 TopicItem，原11表保持 | PASS |
| 逻辑键压实 | 4个冲突组删除4个旧/重复行，保留12,797行 | PASS |
| 压实可审计 | partition manifest 保存 source/deduplicated/group计数 | PASS |
| raw 全源审计 | v0.12 导入时12表、1,694,869行、空主键0、重复主键0 | PASS |
| APP_ID 分派 | 11,416条 Article(APP_ID=3)，1,381条 Report(APP_ID=6)，未知0 | PASS |
| canonical 关系边 | 2,486条 membership edge，覆盖2,483篇，新增3篇纯反向成员 | PASS |
| Topic 标题解析 | v0.14 Topic表到达后2,486条边全部 resolved | PASS |

## V_ID 与 BodyHTML 回放对齐

| SPEC v0.11.0 契约 | 实现 | 结果 |
|---|---|---|
| replay index 保存根 `source_root_id` | canonical `report_corpus.v7` 在 Article/Report 轻量索引加入该列 | PASS |
| 旧索引兼容 | 后端只从已校验的 `mac:article/report:<V_ID>` document_id 补出根 ID | PASS |
| V_ID 人工定位 | 列表与详情显示可复制的 Article/Report V_ID；搜索覆盖根 ID 与 document_id | PASS |
| 待复原时检查 body_html | 仅 Article、`missing`、空 `content_text` 三项同时满足时触发 | PASS |
| 不执行历史 HTML | 服务端 HTMLParser 只生成 text；忽略 script/style/noscript/template，API 不返回原 HTML | PASS |
| 不伪造语料完成状态 | 返回 `body_html_fallback_used/content_display_source`，页面仍显示“待复原/待语料重建” | PASS |
| canonical 重建路径 | 源 `V_BODY_HTML` 由 builder 同步投影为 `content_text`；正式 enrichment 同步写正文和血缘 | PASS |

## 图片型 Article Forward / Align

| SPEC v0.10.0 / v0.13.0 / v0.15.0 / v0.16.0 / v0.17.0 契约 | 实现 | 结果 |
|---|---|---|
| 不修改 Oracle raw | enrichment 只保存在 research 项目；canonical 构建时派生合并 | PASS |
| 保留原始图片证据 | `content_html` 分别保留 Text 2047/2060/2063/2069/2088/2097/2071 的39/28/34/49/45/56/35张原图 | PASS |
| 写入 Article body_html | Article 655/656/658/661/671/676/662 的语义HTML分别为17,971/7,180/10,569/11,201/9,506/13,914/15,511字符 | PASS |
| 来源身份绑定 | 七份manifest逐项绑定Article、Text、标题、发布时间和图片数 | PASS |
| 图片顺序绑定 | 构建时对七组共286个源URL执行完整有序相等校验 | PASS |
| 2020年前短正文多图筛查 | `tangxiaodong` 659篇中21篇命中；既有6篇，新增15篇/775页 | PASS |
| v0.24 批次身份绑定 | 15份manifest逐项绑定Article、Text、标题、发布时间与34—92页图片 | PASS |
| v0.24 批次图片顺序 | 构建时对15组共775个源URL执行完整有序相等校验 | PASS |
| v0.24 批次PIT | 15篇均为`passed_no_future_content`；旧报告晚入库与历史资料复用另行说明 | PASS |
| Article 656 内容hash | HTML SHA256=`5c43ca62af11b81e80a3b27d92fbc576573f872ffa467c10e3d4ba356e961ae5` | PASS |
| Article 658 内容hash | HTML SHA256=`cb8e9728edf83e0f01becca91362a5d683182e08b44fbd185b7def0d3ee3e907` | PASS |
| Article 661 内容hash | HTML SHA256=`5cb2221d415c40d7e9bd3f9a070c40d223792e415724defee58b5d5f2fb71106` | PASS |
| Article 671 内容hash | HTML SHA256=`913385b08b369fe02574fdff141ed97182734251c4e5ce3e3daa091f6395d5d7` | PASS |
| Article 676 内容hash | HTML SHA256=`a3051f89d15d301ae347c6d3099686d9cde528260ac2cfac1caee235bbcd1753` | PASS |
| Article 662 内容hash | HTML SHA256=`1b53cfc323f853a504aa383ed303dbcbf7b2e1a31024730ad88d49da4d8e9988` | PASS |
| 重复存储载体去重 | v1 Text、根 `V_BODY_HTML`、v3 BodyID/Text 的35图顺序一致，只计一份 canonical 页序列 | PASS |
| 视觉正文时间门 | 最新显式数据日2018-04-27晚于根发布时间；标记 `blocked_temporal_conflict`，回放可用但训练禁用 | PASS |
| Oracle事实字段 | `root_metadata_json.v_body_html` 仍为源值；Article 658 的封面日期冲突不覆盖发布时点 | PASS |
| 训练仍暂停 | 本轮未调用qodercli，未运行机器标签 | PASS |
| Web可回放 | Article 661/662 API分别返回8,318/7,850字符 canonical 正文、`quality_status=ok`，V_ID搜索均唯一命中 | PASS |

## Topic Forward 对齐

| SPEC v0.9.0 契约 | 实现 | 结果 |
|---|---|---|
| MAC raw 扩为 Topic/TopicItem 13 表 | exporter、manifest、raw partition/catalog/importer 全部注册 `mac_topic` 与 `mac_topic_item` | PASS |
| 根直接分类 | `Article/Report.V_TOPIC_ID → Topic.V_ID`，零 ID 不建边 | PASS |
| TopicItem 反向成员 | `APP_ID=3 → Article`、`APP_ID=6 → Report`，其他 APP_ID 仅审计不猜测 | PASS |
| 两路合并但保留血缘 | `topic_ids_json` 去重；`topic_relations_json` 和 edges 分别保存 `direct_topic_id/topic_item_membership` | PASS |
| 根标题优先 | 非空 `V_TITLE` 不被 Topic 覆盖 | PASS |
| 空标题恢复 | 直接 Topic 优先，再按 TopicItem priority/Topic ID；生成 `Topic.title_第[version]期` | PASS（样例） |
| Topic 不进入正文 | 仅修改 meta/回放标题和分类，`content_text` 不变 | PASS |
| Topic 不改变 PIT | `publish_ts` 和排序继续只使用根 `V_PUBLISH_TIME` | PASS |
| 11→13 表迁移兼容 | TopicItem 先到时允许显式 deferred；Topic 到达后自动闭合 | PASS |
| 实际 Topic 覆盖与标题恢复 | 4,966条分类边全部resolved；215个标题恢复 | PASS |

## Article 协议对齐

| SPEC v0.9.0 继承契约 | 实现 | 结果 |
|---|---|---|
| `APP_ID=8` 确定性指向 Text | 不再执行跨表唯一命中；即使同 ID 存在于 Chart/Article 也读取 Text | PASS |
| `APP_ID=3` 确定性指向 Article | nested Article 递归展开 ArticleBody/Component/BodyID | PASS |
| nested Article cycle gate | Article ID 重入即停止并写 `article_cycle_or_repeat` | PASS |
| v3 inline Text | `Article.V_BODY_ID → Text.V_ID` | PASS |
| 其他 APP_ID 保守解析 | 仅未知协议继续做实体主键唯一命中；零/多命中留 audit | PASS |
| 存储版本可追溯 | 新增 `content_storage_versions_json`，Web 显示 v1/v2/v3 标签 | PASS |
| Article PIT 锚点 | `publish_ts` 只取正式根 `Article.V_PUBLISH_TIME` | PASS |
| PIT 排序 | Article cache 按 `V_PUBLISH_TIME, V_ID` 稳定排序；不使用 create/update time | PASS |
| 排除 `linyaheng` | 7,449 篇仍只在 corpus 层排除，raw 与审计保留 | PASS |
| 先清洗后打标 | Qoder 任务保持停止，旧 FeaturePack 不作为当前语料结果消费 | PASS |

## 当前语料结果

- article / report / chart: 5,792 / 1,191 / 181,079
- documents / blocks: 6,983 / 17,243
- 当前 13 表 validate edges / warning / error: 35,503 / 5,604 / 0
  - 根 `V_TOPIC_ID` resolved edge：2,480
  - TopicItem membership resolved edge：2,486，覆盖2,483篇
- 当前 Topic ID 非空文档：2,483；其中3篇只由 TopicItem 补出
- Topic+版本恢复标题：215；剩余空标题：5
- 空文字正文: 2,111
- `linyaheng` 排除: 7,449
- 指定作者周度工作报告排除: 65
- 损坏周度工作报告排除: 78
- 显式损坏文档排除: 1（Article 371）
- 旧解析器 warning/error: 6,550 / 0；协议修正后减少 627 条 warning
- `APP_ID=8` 全 raw 共 2,536 条，2,536 条均精确命中 Text
- 当前 Article 中 869 篇实际命中 v2 协议；另有 1,600 条
  `missing_nested_article`，原因是当前本地 Article raw 仍是旧导出器的正式根
  快照，而不是源库没有正文

## tangxiaodong 审计

- 总文档: 827（Article 714；Report 113；损坏 Article 371 已排除）
- `root_only`: 753
- `support_recovered`: 21
- `missing`: 53

Article 714 篇：

- 可取得文字正文: 713
- v1 命中: 689
- v3 命中: 24
- 无文字正文: 1
  - Article 14416《公募基金行业的三个趋势性特征-20220106》当前没有可见的正文 Text/HTML 链

Report/PPT 113 篇：

- 原生 Structure/Text 正文: 45
- `structure_root_text_fallback`: 16
- 待复原: 52

上一版 Article `missing=396` 是解析错误，不是数据缺失；本轮仅修正确定性协议便
恢复 389 篇。剩余 52 篇 PPT 继续按 Report/Structure 协议单独处理，不能用
同标题 Article 自动替代。

## PIT 审计

- 5,792 / 5,792 篇 Article 的 `publish_ts` 与
  `root_metadata_json.v_publish_time` 完全一致
- Article parquet 物理顺序与 `V_PUBLISH_TIME, V_ID` 升序完全一致
- Article `missing_publish_time`: 0
- Web 倒序回放显示的是同一 `publish_ts`，未使用 `V_UPDATE_TIME` 改写报告时点
- Article 662 虽保持根 `publish_ts=2017-12-29T05:15:00`，但正文最新显式数据
  日为2018-04-27；该冲突已进入 enrichment provenance 并阻断训练资格，不能把
  “根字段一致”误当作“正文真实可见时间已通过”。

## 验证

- v0.31.1核心路由断言：固定18页、页面类型18/18正确、10页OCR-2路由、
  8页Apple直接通过；10份裁剪OCR-2记录均成功，人工裁定真增益10/10、
  整段核心输出安全4/10、字段级候选可用10/10
- v0.31.1性能对齐：Apple 9.18秒 + 裁剪OCR-2 719.95秒 =
  729.13秒；旧Apple + 全页OCR-2 = 1733.95秒；总耗时降低57.95%
- v0.31.1 `benchmark_ocr_core_route.py` /
  `benchmark_report_ocr.py`：Python `ruff` PASS，`py_compile` PASS
- v0.26 OCR互证产物断言：64个出现位置、63个可访问位置、62张唯一图片、
  62份Apple记录、62份OCR-2记录、62份融合记录及18页人工裁定全部一致；
  A11主记录确认采用2,048-token重试结果
- v0.26 `benchmark_ocr_fusion.py`：Python `ruff` PASS，`py_compile` PASS
- v0.26 SPEC validator：PASS；post-spec-check 为 PASS_WITH_WARN（0 FAIL、
  5 WARN，均为本研究型SPEC的研报页码、参数词表和回测模板提示）
- `pytest`: 42 PASS（包含 Topic MD 解析、单表 partial-full 原子导入、
  TopicItem 逻辑键压实、语料排除、visual body_html、V_ID 搜索、
  body_html 安全回退与 Web/feature 回归）
- Article 661 修复后定向回归：`tests/test_mac_report_corpus.py` 与
  `tests/test_web_mac_reports.py` 共30 PASS
- Python `ruff --select E,F,I`: PASS
- Python `py_compile`: PASS
- SPEC validator: PASS
- DataReports 定向 ESLint: PASS
- Ant Design API lint: PASS
- Web storage 回放：Article 662 返回7,850字符完整 canonical 正文、
  `visual_transcription` 来源、`quality_status=ok`、0条未解析引用，并可用 V_ID
  唯一定位；DataReports 定向 ESLint 通过
- Web storage 回放：Article 661 返回8,318字符完整 canonical 正文、
  `visual_transcription` 来源、`support_augmented`、`quality_status=ok`、
  0条未解析引用，并可用 V_ID 唯一定位
- v0.24 全量构建：5,792 Article、1,191 Report、181,079 Chart、
  311,609 Image、16,167 blocks、47,713 edges，errors=0
- v0.24 Web storage 回放：15篇新增正文按根 V_ID 均唯一命中，
  `content_display_source=canonical_content_text`、
  `body_html_source=visual_transcription`、`quality_status=ok`；返回原图数
  与manifest逐篇一致，合计775页
- v0.24 定向回归：`tests/test_mac_report_corpus.py` 与
  `tests/test_web_mac_reports.py` 共34 PASS；SPEC validator PASS；
  `manifest.json` UTF-8/JSON 解析 PASS
- 全站 TypeScript build 仍被既有的 Highstock、FactorQuickCheck 和
  StrategyBacktest 类型错误阻断；DataReports 定向检查无错误

## 尚未通过的 checkpoint

1. 完整 Article 补齐后，回放当前 1,600 条
   `APP_ID=3` 精确指向但本地缺少的 nested Article；源库有内容，本地不能用同
   ID Text/Chart 碰撞代替。
2. Article 14416 当前没有可见 Text/HTML 正文链；只能继续查找显式源关系，
   不允许用同标题、时间邻近或跨表 ID 碰撞自动接文。
3. 单独复核 52 篇 PPT 的 Report/Structure 历史存储；该问题不应再归因到
   Article 三代协议。
4. 上述 checkpoint 完成前，不恢复机器标签、不生成 gold、不进入 CP2 retrieval。
