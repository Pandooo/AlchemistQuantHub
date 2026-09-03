# DeepSeek-OCR-2 历史金融报告图片基准

> 日期：2026-07-27  
> SPEC：v0.25.0 §5.1.8  
> 结论：`CPU_VALID / MPS_INVALID / CUDA_PENDING`

## 1. 实验对象

- 模型：`deepseek-ai/DeepSeek-OCR-2`
- revision：`aaa02f3811945a91062062994c5c4a3f4c0af2b0`
- 权重 SHA256：
  `d8ff67a424ba6f4dd077885eb9d6a05d2537e76fe5491f0e2a9b712f8c8870fa`
- 参数量：3,389,119,360
- 权重体积：约 6.32 GiB
- 本机：Apple M4 Pro（20核GPU），24 GiB统一内存
- runtime：Python 3.12.9、PyTorch 2.6.0、Transformers 4.46.3
- 官方提示：
  - `Free OCR.`
  - `<|grounding|>Convert the document to markdown.`

模型、独立runtime、兼容代码镜像和全部原始输出分别位于：

```text
.data/cache/panyue_agent_market_research_training_deepseek_ocr2/
.data/cache/panyue_agent_market_research_training_ocr_benchmark/
```

测试没有改写 MAC raw、canonical Article/Report、`body_html` 或训练标签。

## 2. 后端兼容性

官方实现只提供 CUDA/FlashAttention 路径。本机 MPS 镜像只做以下设备替换：

1. `Tensor.cuda()` 改为 `Tensor.to(model_device)`。
2. CUDA autocast 改为当前设备 BF16 autocast。
3. `images_seq_mask` 跟随 `inputs_embeds.device`。
4. MPS未实现的抗锯齿双三次上采样按PyTorch提示回退CPU。

原始权重和官方模型目录没有修改，源/目标代码hash及全部替换规则保存在
`AQH_MPS_PATCH_MANIFEST.json`。

实测结果：

| 后端 | 提示 | A5_P1结果 | 判定 |
|---|---|---|---|
| MPS BF16 patch | Free OCR，64 token | 11.780秒；输出连续数字乱码 | FAIL |
| MPS BF16 patch | Markdown，64 token | 5.458秒；空输出 | FAIL |
| CPU BF16 patch | Free OCR，完整 | 83.863秒；正常中文和图表文字 | PASS |
| CPU BF16 patch | Markdown，128 token | 88.239秒；正常文字和布局坐标 | PASS |

同一权重、同一图片、同一提示下CPU恢复正常，说明下载权重和提示有效；
当前MPS推理结果不可用，不能用于质量评价或生产。

## 3. 三页同图实测

### 3.1 A4_P1：10行概念主题表

DeepSeek CPU Markdown：

- 耗时：121.915秒。
- 峰值RSS：8.73 GB。
- 标题：1/1。
- 正文：完整。
- 表头：7/7。
- 行名：10/10。
- 数值单元格：60/60，逐项对照原图完全一致。
- 表格结构：完整HTML table。
- 来源文字：完整。
- 无新增数字或主观解读。

Apple Vision：

- 独立进程wall time：0.75秒。
- 文字和单元格基本完整，但“换手率”出现错字，`-3.74%` 被污染为
  `-3.74%6`，多个数值含分裂空格或额外句点，需要后处理重建表格。

结论：OCR-2在表格结构和单元格纯净度上明显优于该页Apple Vision，但约慢
163倍。

### 3.2 A9_P6：单面板A50折溢价率时序图

DeepSeek CPU Free OCR：

- 耗时：93.072秒。
- 峰值RSS：8.38 GB。
- 标题和正文：完整，`-3.22% / -4.83% / 2015年初`均正确。
- 图例：2/2。
- 横轴日期：27/27，从`10/04`到`16/10`完整。
- 右轴百分比：7/7，从`15%`到`-15%`完整。
- 左轴数值：0/6，整体遗漏。
- 来源、底部说明和页码：完整。
- 无趋势解读和新增数字。

Apple Vision：

- 独立进程wall time：0.43秒。
- 标题把“境外资金”识别为“城外發金”。
- 图例基本正确。
- 左轴可靠识别4/6，右轴5/7。
- 27个旋转横轴日期中仅`13/01`可可靠直接使用，其余为碎片或乱码。

结论：OCR-2显著解决了单面板旋转横轴，但仍可能整组遗漏一侧纵轴；本页约慢
216倍。

### 3.3 A5_P1：左右双面板超买时序图

DeepSeek CPU Free OCR：

- 耗时：83.863秒。
- 峰值RSS：8.55 GB。
- 标题、正文、4条图例和显式`95% / 90% / 80% / 20%-80%`均正确。
- 左面板横轴：10/10。
- 左面板左右轴：完整。
- 右面板横轴：仅2/10命中；错误复制了左面板的`12/01...`时间轴。
- 右面板额外输出不存在的`8.0`左轴刻度和`10%`右轴刻度。
- 没有输出趋势解释，但存在跨面板错配与新增刻度。

Apple Vision：

- 独立进程wall time：0.46秒。
- 标题、显式百分比、图题、图例及左右轴刻度大体可用。
- 两个面板的旋转横轴日期均没有形成可靠序列。

结论：OCR-2能读旋转时间轴，但复杂双面板存在严重的跨面板污染，输出不能
未经面板坐标校验直接并入正文；本页约慢182倍。

## 4. 当前判断

1. **OCR-2能力真实存在**：CPU结果证明它能恢复传统OCR难以处理的旋转时间轴，
   并能直接恢复高质量表格结构。
2. **不是无条件更准**：单面板时间轴很好，双面板却发生整段复制和新增刻度；
   视觉语言OCR仍有结构性幻觉。
3. **当前Mac不可工业化**：
   - MPS结果错误；
   - CPU单页84–122秒、约8–9GB RSS；
   - Apple Vision同页0.43–0.75秒。
4. **合理路由**：
   - Apple Vision继续承担全量文字、显式数字和坐标框提取；
   - 只把表格重建失败、旋转轴缺失等困难页交给官方CUDA版OCR-2；
   - OCR-2结果必须按面板bounding box回查原图，并对新增数字、跨面板重复和
     轴序列连续性做确定性审计。
5. **仍待验证**：当前没有NVIDIA GPU，不能用MPS/CPU吞吐替代官方CUDA实测。
   在CUDA后端完成同样8图测试前，不对生产吞吐下最终结论。

## 5. 复现入口

```bash
.data/cache/panyue_agent_market_research_training_deepseek_ocr2/runtime/bin/python \
  factor/panyue/agent_market_research_training/exploration/benchmark_report_ocr.py \
  --sample-id A9_P6 \
  --prompt-mode free \
  --device cpu \
  --max-new-tokens 512
```

关键原始结果：

- `raw/deepseek_ocr2/cpu_patch/markdown/A4_P1.txt`
- `raw/deepseek_ocr2/cpu_patch/free/A5_P1.txt`
- `raw/deepseek_ocr2/cpu_patch/free/A9_P6.txt`
- `raw/deepseek_ocr2/mps_patch/free/A5_P1.txt`
- `apple_vision/A4_P1.txt`
- `apple_vision/A5_P1.txt`
- `apple_vision/A9_P6.txt`
