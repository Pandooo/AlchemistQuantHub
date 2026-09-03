# Codex Luna low 核心裁剪配对报告

## 结论

`gpt-5.6-luna` 普通项目 Agent 在 `model_reasoning_effort=low` 下明显优于此前的
Qwen 候选，但没有超过本地 DeepSeek-OCR-2，因此不进入图片语义化生产链。

在完全相同的 10 张困难裁剪图上，Luna 与 OCR-2 都做到 10/10 页提供真增益、
4/10 页存在核心遗漏、4/10 页整页核心输出安全、10/10 页可在 Apple 字段锚定下
吸收局部字段；Luna 的实质错误为 3/10，OCR-2 为 2/10。Luna 的三个错误分别是：

- A06 把“酒店、度假村与豪华游轮”改成“国防、军工与豪华游轮”，并漏掉完整
  第二换手率子列。
- A16 把“能源指数上涨”写成“能源指数上证”。
- A17 正确读出“换手率、98%、90%”，但给无表头单行虚构了两列表头。

生产路线保持：Apple Vision 全量低成本初筛 → 确定性困难区域裁剪 →
本地 OCR-2 → Apple 字段锚定的 token/字段级融合。Luna 不作为默认二阶段，
也不作为 OCR-2 失败后的自动回退。

## 实验协议

- 样本：复用 `apple_bbox_core_crop.v1` 的固定 10 张 PNG，不重新挑样本。
- 人工事实源：逐页查看对应完整原始 PNG，不用模型结果互相当真值。
- 模型：`gpt-5.6-luna`。
- 运行形态：AQH 项目内 normal agent，保留 AGENTS、配置和 hooks。
- 推理配置：`-c model_reasoning_effort=low`。
- 会话与权限：逐页 `--ephemeral --sandbox read-only --json`，单 worker。
- 输入隔离：只给裁剪 PNG 与固定客观字段提示，不给 Apple/OCR-2/Qwen 输出、
  报告上下文或既有裁定。
- 输出：固定 JSON Schema，只允许页面类型、标题、正文、表格、图例和不可辨认项。
- 污染门：真实 command/file/tool item 判污染；传输层 error 只记可靠性事件。

固定提示 SHA256 为
`03aab87f2f38c7838a769ee4d59dd28be2f208ede587778751d70a8f035fb9f1`，
Schema SHA256 为
`6b84aeee5054fcdbdea2d0af7c84933dfcbdb82a52cab542bd811881b7b7f2eb`。

## 质量结果

| 指标 | Luna low | OCR-2 | 判断 |
|---|---:|---:|---|
| 首轮成功 | 9/10 | 10/10 | Luna 较差 |
| 最终 schema 合法 | 10/10 | 10/10 | 持平 |
| 上下文污染 | 0/10 | 不适用 | Luna 通过隔离门 |
| 真增益 | 10/10 | 10/10 | 持平 |
| 实质错误字段 | 3/10 | 2/10 | Luna 较差 |
| 核心遗漏 | 4/10 | 4/10 | 持平 |
| 整页核心安全 | 4/10 | 4/10 | 持平 |
| Apple 锚定字段级可用 | 10/10 | 10/10 | 持平 |

Luna 有两处局部优势：A06 找回 OCR-2 漏掉的“中证500”和“铝”两行；A17
没有把“换手率”误成“携手率”。但这些优势没有改变整页门控结果，因为 A06
同时出现更严重的行业名幻觉和整列遗漏，A17 又虚构了表头。

## 可靠性与消耗

首轮 A06 在服务端流连续中断并重试 5 次后失败，耗时 622.45 秒且没有
`turn.completed` usage；完全相同输入定向重试后 30.71 秒成功。A07 经历
WebSocket 断线和 HTTPS 回退，但最终事件流没有工具访问，不属于上下文污染。

| 口径 | 墙钟 |
|---|---:|
| Luna 最终成功记录累计 | 609.72 秒 |
| Luna 废弃 A06 失败调用 | 622.45 秒 |
| Luna 全部模型调用实际累计 | 1232.17 秒 |
| Apple + Luna（只看最终记录） | 618.90 秒 |
| Apple + Luna（计入失败） | 1241.35 秒 |
| Apple + 本地裁剪 OCR-2 | 729.13 秒 |

只看最终成功记录时，Apple+Luna 比 Apple+OCR-2 快 15.12%；计入真实发生的
A06 失败后，反而慢 70.25%。生产评估必须采用后者，不能把废弃调用从成本中删掉。

最终成功记录的 CLI usage 为：

- input tokens：266,258
- cached input tokens：25,344
- output tokens：6,209
- reasoning output tokens：2,379

这仍只是下限，因为 A06 失败调用没有 usage。low reasoning 把显式推理输出压低，
却没有消除 normal agent 每页约 2.6 万 input tokens 的项目上下文注入。本文不
根据 token 自行估算货币价格。

## 产物与边界

- 逐页裁定：`CODEX_LUNA_CORE_ROUTE_ADJUDICATION.json`
- 运行脚本：`benchmark_codex_vision.py`
- 固定提示：`prompts/objective_image_core_extract.codex_normal.v1.txt`
- 固定 Schema：`prompts/objective_image_core_extract.v1.schema.json`
- 运行 cache：
  `.data/cache/panyue_agent_market_research_training_codex_luna_core_route/`

所有输出继续隔离于 canonical 正文、FeaturePack、训练标签和 memory。
