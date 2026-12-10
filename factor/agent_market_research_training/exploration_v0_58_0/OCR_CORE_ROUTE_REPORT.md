# Apple Vision × 裁剪 OCR-2 核心信息实验

## 结论

固定18页实测支持把生产候选收敛为：

```text
Apple Vision 全量识别
  → 确定性页面分类与困难字段路由
  → 仅裁剪正文/图例/表格困难区域给本地 OCR-2
  → 以 Apple 字段为锚做字段级或 token 级融合
```

这条路线把总墙钟耗时从旧全页双引擎的1733.95秒降到729.13秒，降低
57.95%。Apple页面类型判断18/18正确；10页进入OCR-2、8页Apple直接通过。
OCR-2在10/10困难页都提供了真信息，但其整段核心输出只有4/10可直接使用，
所以不能把“裁剪后更短”误解成“可以整段替换”。

Cantus因用户实际账单被排除，不再是生产候选。Apple Vision与下载到本地的
DeepSeek-OCR-2没有qodercli/API逐次token账单，但仍有本机CPU时间、内存和电力
成本。

## 测试契约

- 样本：沿用 `OCR_FUSION_ADJUDICATION.json` 冻结的18页和原图SHA256。
- 核心字段：正文原字、页面类型、图例、表格内容。
- 排除字段：坐标刻度、曲线值、走势、解释、来源、页脚。
- Apple输入：既有 `.accurate`、`zh-Hans/en-US` 识别结果及bounding box。
- OCR-2输入：Apple框驱动的裁剪合成图，官方固定revision、CPU BF16兼容层、
  官方 `<image>\nFree OCR.`。
- 裁剪图不增强、不补字、不加提示文字；不相邻区域按原页从上到下用白色间隔
  拼接。

## 路由结果

| 路由 | 页数 | 页面 |
|---|---:|---|
| 大型数值表 | 3 | A04、A06、A11 |
| 图例缺口/正文确定性异常/低置信标题 | 5 | A05、A07、A08、A09_P01、A09_P06 |
| 市场看板异常行 | 2 | A16、A17 |
| Apple直接通过 | 8 | A10、A12–A15、A18–A20 |

固定样本的页面类型构成为3张大型表、6张时序图和9张市场看板。没有柱状图和
散点图，因此不能把本次结论外推到bar/scatter。

## 质量裁定

| 页面 | OCR-2真实增益 | 不能整段采用的原因 | 允许采用 |
|---|---|---|---|
| A04 | 完整概念主题表 | 无核心错误 | 表格候选 |
| A05 | 修复正文错字、恢复两组图例 | 泄漏少量排除字段 | 正文异常token、图例 |
| A06 | 恢复多数表格文字和数字 | 漏中证500、铝两行；跨列表头未展开 | 与Apple按行/单元格取并集 |
| A07 | 修复右图两组图例 | 正文末句截断，输出轴信息 | 只采用图例 |
| A08 | 修复4.32/6.58正文并补创业板图例 | 输出排除的轴数字 | 正文异常token、图例 |
| A09_P01 | 补创业板换手率图例 | 正文截断 | 只采用缺失图例 |
| A09_P06 | 修复“境外资金：A50折价率收窄” | 正文截断并带来源/轴值 | 只采用标题 |
| A11 | 完整恢复21行表格 | 跨列表头需确定性展开 | 表格候选 |
| A16 | 修复“上涨”“净减持36亿元” | 臆测裁切左列为“问题/策略” | 只替换Apple第三列异常片段 |
| A17 | 修复98%/90% | 把“换手率”写成“携手率” | 只替换数字token |

汇总：

- 真增益：10/10路由页。
- 整段核心输出可直接使用：4/10。
- 核心内容遗漏：4/10。
- 新增实质错误字段：2/10。
- 字段级融合可用：10/10，但必须执行下面的粒度门。

## 性能

| 方案 | Apple页数 | OCR-2页数 | 总耗时 | 平均到每个原始页 |
|---|---:|---:|---:|---:|
| 旧Apple + 全页OCR-2 | 18 | 18 | 1733.95秒 | 96.33秒 |
| Apple + 条件裁剪OCR-2 | 18 | 10 | 729.13秒 | 40.51秒 |

新方案中Apple总耗时9.18秒，OCR-2总耗时719.95秒。裁剪图页通常约49–76秒；
大型表因输出更长为57–126秒，所以真实成本主要由“路由率×页面类型”决定。

## 生产融合门

1. Apple是字段、位置与行集合事实锚点。
2. 正文异常只能替换已命中的词或数字token，OCR-2不得重写完整段落。
3. 图例缺失只能在已识别图标题下增加图例字段。
4. 大表以Apple行集合为底，OCR-2按行名和列位置补单元格；OCR-2缺行不能删除
   Apple行，新增未知行/列不能自动采用。
5. OCR-2产生的轴值、曲线、趋势、解释、来源和页脚一律丢弃。
6. 数字、正负号、单位、日期或金融方向冲突保持未决，不自动选边。

因此，OCR-2的角色不是“第二份报告文本”，而是Apple结果上的局部纠错器。

## 可复现入口

```bash
# 生成18页页面分类、10页路由计划和裁剪图
.venv/bin/python3 \
  factor/panyue/agent_market_research_training/exploration/benchmark_ocr_core_route.py

# 对裁剪图运行本地OCR-2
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

路由计划、裁剪图、OCR-2原始输出和运行manifest位于
`.data/cache/panyue_agent_market_research_training_ocr_core_route/`。逐页人工
裁定见 `OCR_CORE_ROUTE_ADJUDICATION.json`。全部产物与canonical正文、
FeaturePack、训练标签和memory隔离。
