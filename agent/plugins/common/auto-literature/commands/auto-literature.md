---
name: auto-literature
description: 文献运维流程总控。扫描资料库状态、路由到对应 skill 执行清单筛选与粗读评估。触发词：/auto-literature、文献运维、资料库
argument-hint: [action] [options]
allowed-tools: [Read, Glob, Grep, Bash, AskUserQuestion]
---

# /auto-literature — 文献运维总控

## 用途

管理外部研报 / 文献的获取、筛选和消费, 为中游因子 / 策略研究复现提供素材。

## 命令格式

```
/literature                      → 资料库状态仪表盘
/literature status               → 资料库状态仪表盘
/literature arxiv [options]      → 路由到 arxiv skill (arXiv 检索/查看/下载)
/literature screen [options]     → 路由到 screen skill (清单筛选)
/literature review [options]     → 路由到 review skill (粗读评估)
```

## 执行模式

**路由分发**: 解析用户命令, 路由到对应 skill 执行, 不做具体文献操作。

## 流程链

```
screen (清单筛选) → [triage 非空?] → review (粗读评估) → [值得?] → research.parquet
                                                      ↓
                                                  discard.parquet
```

## 执行步骤

### Step 0: 读取资料库状态

**必须首先执行**: Read `.data/literature/config.yaml` 和三池 parquet 文件。

### Step 1: 解析命令

从用户输入提取:
- **action**: `status` / `screen` / `review`
- **options**: 额外参数 (传给 skill)

### Step 2: 路由表

| 命令模式 | 路由目标 | 说明 |
|---|---|---|
| `/literature` (无参) | 状态仪表盘 | 展示三池统计 + 最近操作 |
| `/literature status` | 状态仪表盘 | 同上 |
| `/literature arxiv` | `/auto-literature:literature-arxiv` | arXiv 检索/查看/下载: 拉论文 → 落 catalog → 入 triage |
| `/literature screen` | `/auto-literature:literature-screen` | 清单筛选: 拉新增 → 规则筛选 → 分流 |
| `/literature review` | `/auto-literature:literature-review` | 粗读评估: 下载正文 → 评估 → 分流 |

### Step 3: 状态仪表盘

当命令为 `/literature` 或 `/literature status` 时:

1. 读取 `.data/literature/pools/{triage,research,discard}.parquet`
2. 调用 `agent.skills.literature.literature.PoolManager().get_stats()` 获取统计
3. 输出摘要:

```
| 池 | 数量 | 最近操作 |
|----|------|---------|
| 初检池 (triage) | 15 | 2026-05-09 Agent 筛选 |
| 研究池 (research) | 8 | 2026-05-09 Agent 粗读推荐 |
| 废弃池 (discard) | 42 | 2026-05-08 Agent 粗读 |
```

> 研究池**只反映"值得研究"的候选**, 不区分"已分配 / 未分配 / 已完成"; 是否真正研究, 看 `factor/<n>` 或 `strategy/<n>` 目录是否存在。

4. 显示清单层概况: gangtise 条目数 + manual 条目数

### Step 4: 路由执行与后续引导

**screen skill 完成后**:

```
---
筛选完成: 新增 N 条, 通过 M 条 → triage, 废弃 K 条 → discard

下一步 (建议): triage 非空时执行粗读评估:
   /literature review
---
```

**review skill 完成后**:

```
---
粗读完成: 评估 N 条, 通过 M 条 → research, 废弃 K 条 → discard

research 池有 X 条候选文献, 可派发到 auto-factor-replicate 或 auto-strategy-replicate plugin
启动研究复现 (走对应 plugin 的 spec → construct 流程); 已研究的条目无需在池中标记。
---
```

## 上下游

- 上游: 用户指令 / web 文献库页面触发 / cron (定期 screen)
- 下游: research 池条目 → `auto-factor-replicate` / `auto-strategy-replicate` 派发研究复现

## 关键文件

- 配置: `.data/literature/config.yaml`
- 三池: `.data/literature/pools/{triage,research,discard}.parquet`
- 共享代码: `agent/skills/literature/literature/`
- 子 skill: `agent/skills/literature/literature_{screen,review}/SKILL.md`
