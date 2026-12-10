# Apple Vision + Qwen3.8-Max-Preview 核心裁剪实验

## 结论

`Qwen3.8-Max-Preview` 不适合替换本地 OCR-2，也不适合作为 OCR-2 失败后的
自动升级层。

在与 OCR-2 完全相同的10张困难裁剪图上，Qwen只有5页提供真实增益，4页新增
实质性错误字段，8页遗漏核心内容，整页输出可直接使用的只有 A04。尤其
A05、A11、A16不是轻微OCR错误，而是生成了与原图完全无关的成套内容。JSON
合法、视觉payload非空和模型成功退出均无法拦截这种错误。

因此当前生产候选保持不变：

```text
Apple Vision 全量初筛
  → 确定性困难页路由与核心区域裁剪
  → 本地 OCR-2 条件复核
  → Apple 字段锚定的 token / 图例 / 单元格级吸收
```

Qwen只保留为研究证据，不进入默认二阶段或自动升级路由。

## 实验协议

- 固定样本：SPEC v0.31.1的18页原图、10个Apple困难页及相同裁剪PNG SHA256。
- 模型：qodercli `Qwen3.8-Max-Preview`。
- 推理：`--reasoning-effort max`、禁工具、无会话、单worker。
- 输入：直接传入裁剪PNG，不缩放、不转JPEG、不附加Apple/OCR-2文字。
- 输出：`objective_image_core_extract.v1`，只允许页面类型、标题/正文原字、
  图例、表格和不可辨认项。
- 人工事实源：完整原始PNG；不以裁剪图、Apple、OCR-2或Qwen自评作gold。
- 隔离：未写canonical正文、FeaturePack、训练标签或memory。

运行入口：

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

## 逐页裁定

| 页 | 真增益 | 错误字段 | 核心遗漏 | 整页安全 | Apple锚定可用 | 原图裁定 |
|---|---:|---:|---:|---:|---:|---|
| A04 | 是 | 否 | 否 | 是 | 是 | 10行7列表、正文和标题完整正确 |
| A05 | 否 | 是 | 是 | 否 | 否 | 虚构文档OCR训练流水线，和超买指标原图完全无关 |
| A06 | 否 | 否 | 是 | 否 | 否 | 对清晰正文与大型市场表整页拒识 |
| A07 | 是 | 是 | 是 | 否 | 是 | 图例正确；把“偏低的水平”改成“安全水平” |
| A08 | 否 | 否 | 是 | 否 | 否 | 对清晰换手率正文、数字与图例整页拒识 |
| A09_P01 | 是 | 否 | 是 | 否 | 是 | 两组图例正确；遗漏创业板仍处偏低水平 |
| A09_P06 | 是 | 否 | 是 | 否 | 是 | 标题/图例正确；遗漏回到2015年初水平 |
| A11 | 否 | 是 | 是 | 否 | 否 | 把21行市场表虚构为Apple FY2025Q4业绩 |
| A16 | 否 | 是 | 是 | 否 | 否 | 把行业/产业资本看板虚构为Apple Intelligence |
| A17 | 是 | 否 | 否 | 否 | 是 | 文字和98%/90%正确；`columns:[null,null]`不合嵌套契约 |

汇总：

- 真增益：5/10。
- 实质性错误字段：4/10。
- 核心遗漏：8/10。
- 整页核心输出安全：1/10。
- Apple字段锚定后局部可用：5/10。
- 整页无关内容：3/10。
- 清晰页面整页拒识：2/10。
- 嵌套结构偏差：1/10。

## 可靠性与耗时

首轮只有8/10成功。A05与A16均返回
`Network attempt failed at response_headers`；各保留一次同输入重试后才获得
合法JSON。最终10个成功记录的墙钟累计794.75秒，成功envelope报告的API时间
累计534.69秒。两次废弃失败调用另消耗138.90秒，因此Qwen实际调用累计
933.65秒。

复用的Apple首层耗时9.18秒，Apple+Qwen合计942.83秒；同一组Apple+裁剪
OCR-2为729.13秒。计入失败与重试后，Qwen方案墙钟慢29.31%，同时召回和幻觉
均劣于OCR-2。

qoder成功envelope把input/output token和cost全部报告为0，这与用户账单不可
核对，不能解释为免费。实际货币成本只能以用户Qoder账单为准，本报告标记为
未知。

## 工程含义

本实验暴露了三类不能靠顶层schema解决的问题：

1. **视觉内容串样或先验生成**：A05/A11/A16的JSON完全合法，却不是原图内容。
2. **主动留空不稳定**：A06/A08拒识清晰内容，而相近清晰度页面又输出长表。
3. **嵌套结构绕过**：A17的顶层字段合法，但`columns`含null，现有浅校验未捕获。

即使未来再次测试云视觉模型，也必须新增原图锚定的内容冲突门、嵌套表schema门
和逐页失败预算，不能以“合法JSON + 非空视觉字段”作为可用判据。完整机器记录
在
`.data/cache/panyue_agent_market_research_training_qwen_core_route/`，逐页人工
裁定见 `QWEN_CORE_ROUTE_ADJUDICATION.json`。
