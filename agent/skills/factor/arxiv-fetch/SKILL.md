---
name: arxiv-fetch
description: 物理论文获取与初筛。下载 arXiv 论文、提取元信息、判断可量化性。触发词：/auto-factor-physics:arxiv-fetch、下载论文、arXiv
argument-hint: [arxiv_url | arxiv_id | pdf_path | topic]
allowed-tools: [Read, Glob, Grep, Bash, Write, Edit, AskUserQuestion]
phase: 0.1
depends-on: []
produces:
  - ".data/literature/arxiv/{arxiv_id}/ (PDF + 元信息)"
  - "factor/research/{user}/{name}/ 目录初始化 (可选)"
next: /auto-factor-physics:physics-extract
skip-allowed: true
---

# /auto-factor-physics:arxiv-fetch — 论文获取与初筛 (Phase 0.1)

> **流程位置**: Phase 0.1 — 入口 | 下一步: `physics-extract`
> **可跳过**: 已有本地 PDF 或纯理论模式时跳过

## §1 概述

从 arXiv 获取物理/数学论文, 提取元信息 (标题/作者/摘要/分类), 做可量化性初筛。

与 `auto-literature` 的区别: arxiv-fetch 聚焦于单篇论文的获取 + 物理可量化性预判, 不做文献池管理。

## §2 输入判断

| 输入类型 | 处理 |
|---------|------|
| arXiv URL (`arxiv.org/abs/XXXX.XXXXX`) | 解析 ID → 下载 PDF |
| arXiv ID (`XXXX.XXXXX`) | 直接下载 PDF |
| 本地 PDF 路径 | 跳过下载, 直接分析 |
| 主题描述 (引号包裹) | 跳过下载, 由 agent 基于已有知识分析 → 进入 physics-extract |

## §3 执行步骤

### 3.1 论文获取

```bash
# arXiv PDF 下载 (如输入为 URL/ID)
curl -L "https://arxiv.org/pdf/{arxiv_id}" -o .data/literature/arxiv/{arxiv_id}/paper.pdf
```

元信息提取 (arXiv API):
- 标题、作者、摘要、主分类 (math-ph / cond-mat / stat-mech / q-fin 等)
- 保存到 `.data/literature/arxiv/{arxiv_id}/meta.json`

### 3.2 可量化性初筛

快速浏览论文, 判断是否含有可量化为金融因子的物理/数学内容:

| 检查项 | 正面信号 | 负面信号 |
|--------|---------|---------|
| 公式密度 | 含明确的数学公式, 可作用于时间序列 | 纯理论推导, 无可计算公式 |
| 数据映射 | 论文变量可映射到 OHLCV / 财务数据 | 变量仅适用于物理实验数据 |
| 时间尺度 | 特征时间 ≥ 日频 (可降频到交易频率) | 仅纳秒/微秒级现象 |
| 计算复杂度 | O(n) ~ O(n log n) 可向量化 | O(n³) 或需要蒙特卡洛仿真 |

初筛结论:
- **PROCEED** → 继续到 physics-extract
- **MARGINAL** → AskUserQuestion: "论文可量化性存疑: {reason}. 要继续提取还是跳过?"
- **SKIP** → 记录原因, 结束

### 3.3 研究目录初始化 (可选)

如果初筛通过, 可预创建 `factor/research/{user}/{name}/` 目录:
- 创建 `manifest.json` (pipeline_method = auto-factor-physics)
- 记录 `arxiv_id` + 论文元信息

## §4 产物

| 产物 | 路径 | 说明 |
|------|------|------|
| PDF | `.data/literature/arxiv/{arxiv_id}/paper.pdf` | 论文原文 |
| 元信息 | `.data/literature/arxiv/{arxiv_id}/meta.json` | 标题/作者/摘要/分类 |
| 初筛结论 | 内存传递给 physics-extract | PROCEED / MARGINAL / SKIP |

## §5 关联资源

| 类型 | 资源 | 用途 |
|------|------|------|
| 专属脚本 | [[agent/skills/factor/arxiv-fetch/scripts/fetch_arxiv.py\|fetch_arxiv.py]] | arXiv 论文下载 + 元信息提取 (API + PDF) |
| 专属脚本 | [[agent/skills/factor/arxiv-fetch/scripts/quantifiability_screen.py\|quantifiability_screen.py]] | 4 维可量化性初筛 (公式/映射/时间/复杂度) |
| 跨插件 | `auto-literature` | 文献池管理 (如需批量管理论文) |
| 文献目录 | `.data/literature/arxiv/` | arXiv 论文存储 |
