---
name: literature-review
description: 文献粗读评估工具。下载报告正文、快速评估研究价值、分流到研究池/废弃池。触发词：/auto-literature:literature-review
argument-hint: [--doc-id ID] [--batch N]
allowed-tools: [Read, Glob, Grep, Bash, Write, Edit, WebFetch]
phase: forward
depends-on:
  - "/auto-literature:literature-screen 已分流出 triage 池"
  - ".data/literature/config.yaml 已配置 (review.max_batch_size 等)"
produces:
  - ".data/literature/research/<doc_id>/ (入研究池)"
  - ".data/literature/discard/<doc_id>/ (入废弃池)"
---

# /auto-literature:literature-review — 粗读评估

## 用途

从初检池 (triage) 取出报告, 下载正文, 快速评估是否值得深入研究: 值得的放入研究池 (research), 不值得的放入废弃池 (discard)。

## 输入

- `--doc-id`: 指定评估单条文献 (可选)
- `--batch`: 单次最大评估数量, 默认从 `.data/literature/config.yaml` 的 `review.max_batch_size` 读取

## 输出

- 更新 `.data/literature/pools/research.parquet` (提升的条目, 附带评估摘要)
- 更新 `.data/literature/pools/discard.parquet` (废弃的条目, 附带原因)
- 从 `.data/literature/pools/triage.parquet` 移除已处理的条目

## 执行步骤

### Step 1: 获取待评估列表

```python
from agent.skills.literature.literature import PoolManager

pm = PoolManager()
queue = pm.get_triage_queue()
```

如果 triage 为空, 输出提示并退出:

```
初检池为空, 无待评估文献。可先执行 /literature screen 进行清单筛选。
```

### Step 2: 逐条处理 (一篇一篇来)

**核心原则**: 每次只处理一篇报告, 处理完立即标记结果 (promote 或 discard), 然后再取下一篇。**不要批量读取后统一标记**。

循环流程:

```
while True:
    1. 从 triage 取第一条 pending 状态的条目
    2. 如果没有 pending 条目了 → 退出循环
    3. mark_reading(doc_id)
    4. 下载/读取正文
    5. 评估
    6. 立即 promote_to_research() 或 discard_from_any()
    7. 输出这一篇的评估结果
    8. 继续下一篇
```

对每条文献, 依次执行以下子步骤:

#### 2a. 标记状态为 reading

```python
pm.mark_reading(doc_id)
```

Web 前端会实时显示 "粗读中" 状态。

#### 2b. 获取正文

- **gangtise 来源**: 检查 `.data/literature/docs/gangtise/{doc_id}.md` 是否存在
  - 存在: 直接读取
  - 不存在: 通过 gangtise 下载客户端 (M2.5 接入) 下载, 保存到 `.data/literature/docs/gangtise/{doc_id}.md`
- **manual 来源**: 读取 `.data/literature/docs/manual/{file_path}` (PDF 需先抽取关键页文本; 用 `pdftotext` 或类似工具)

#### 2c. 快速评估

Read 正文, 基于以下规则判断是否值得深入研究:

**通过条件 (推荐研究)**:
- 筛选逻辑清晰、结构合理、有明确量化结果的研究报告
- 包含具体的信号定义 / 公式 / 交易规则, 且有回测验证
- **不考虑数据限制**: 即便 `.data/raw/` 当前没有所需数据, 后续可以通过 `auto-data` 补充, 这不是拒绝的理由

**废弃条件**:
- 文献综述式报告: 仅罗列他人研究, 无原创方法论
- 定期跟踪式报告: 策略跟踪周报、因子监控月报等
- 市场回顾式报告: 仅分析已发生的行情, 无可复现的前瞻性策略
- 纯定性分析: 无量化信号、无回测框架

**废弃时必须标记具体原因**, 如 "文献综述, 无原创方法论"。

**评估输出格式**:

```
评估: {title}
- 报告类型: [原创研究/综述/跟踪/回顾]
- 策略类型: [factor/timing/tool/hybrid/unknown]
- 数据需求: [daily_ohlc,financial,analyst_consensus,tick,minute,fund_holdings,macro,commodity_futures,...] ← 逗号分隔标签
- 策略逻辑: [清晰/模糊/无] {简述}
- 回测结果: [完整/部分/无] {简述}
- 与已有策略重复度: [低/中/高] {与哪个已有策略相似}
- 结论: [推荐研究 / 不推荐]
- 摘要: {一句话总结策略核心逻辑, 供研究池引用}
```

> **数据标签写入**: 评估完成后, 将 `策略类型` 和 `数据需求` 回写到 `.data/literature/catalog/manual/index.csv` 对应行的 `strategy_type` 和 `data_tags` 列。

#### 2d. 立即分流 (评估完当即标记, 不等批量)

**推荐研究** → 立即提升到研究池:

```python
pm.promote_to_research(doc_id=doc_id, summary="...", by="agent")
```

**不推荐** → 立即废弃:

```python
pm.discard_from_any(doc_id=doc_id, reason="...", by="agent")
```

#### 2e. 输出单篇结果后继续下一篇

```
[1/N] {title} → 推荐研究 (摘要: ...)
[2/N] {title} → 废弃 (原因: ...)
...
```

### Step 3: 全部完成后输出摘要

```
粗读评估完成:
- 评估: {total} 条
- 推荐研究 → research: {promoted} 条
- 不推荐 → discard: {discarded} 条
- triage 剩余: {remaining} 条

不推荐的报告:
1. {title} — 原因: {reason}
...
```

## 注意事项

- 粗读评估**不需要**给出完整的复现方案, 只需判断是否值得投入精力
- 遇到模棱两可的情况, **倾向于保留** (放入研究池), 避免错过优质报告
- 评估过程中如果发现筛选规则需要调整, 通过 AskUserQuestion 向用户建议

### API 额度耗尽处理

正文下载失败时, 区分两类错误:

**可跳过的临时错误** (网络超时、单篇 404 等):
- 跳过该条目, 保留其 triage 状态不变, 在最终摘要中列出跳过原因
- 继续处理下一条

**不可恢复的额度错误** (token 额度用完、积分不足、API 配额耗尽、账户欠费等):
- 关键词识别: `insufficient balance`, `quota exceeded`, `credits exhausted`, `余额不足`, `积分不足`, `额度已用完` 等
- **立即停止整个任务**, 不再尝试后续条目 (后续条目同样会失败, 继续无意义)
- 将当前正在处理的条目恢复为 triage 中的 pending 状态 (未完成评估, 不应丢失)
- 输出已完成的评估摘要 + 明确的错误说明:

```
⚠ API 额度不足, 任务提前终止
- 已完成评估: {done} 条 (research: {promoted}, discard: {discarded})
- 未处理: {remaining} 条 (保留在 triage 中)
- 错误信息: {error_detail}
- 建议: 充值后重新执行 /auto-literature:literature-review 继续处理
```

- 然后通过 AskUserQuestion 通知用户额度耗尽情况

## 上下游

- 上游: `literature-screen` 推送的 triage 条目
- 下游: research 池条目 → `auto-factor-replicate` / `auto-strategy-replicate` 派发研究复现; research 池本身**不维护**研究状态 (不再有 link_strategy / assign_worker), 是否真正研究由 `factor/research/<n>` 或 `strategy/research/<n>` 目录存在性反映
