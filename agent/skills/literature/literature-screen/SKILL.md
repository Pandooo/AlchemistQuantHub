---
name: literature-screen
description: 文献清单筛选工具。更新清单、基于规则筛选、分流到初检池/废弃池。触发词：/auto-literature:literature-screen
argument-hint: "[--source gangtise|manual] [--since YYYY-MM-DD]"
allowed-tools: [Read, Glob, Grep, Bash, Write, Edit, WebFetch]
phase: forward
depends-on:
  - ".data/literature/config.yaml 已配置筛选规则 + 数据源凭证"
  - "数据源可达 (gangtise / manual 等)"
produces:
  - ".data/literature/triage/<doc_id>/ (入初检池)"
  - ".data/literature/discard/<doc_id>/ (入废弃池)"
---

# /auto-literature:literature-screen — 清单筛选

## 用途

从数据源拉取增量清单, 按规则筛选: 通过的报告放入初检池 (triage), 未通过的放入废弃池 (discard)。

## 输入

- `--source`: 指定来源 (`gangtise` / `manual`), 默认全部
- `--since`: 增量起始日期 (YYYY-MM-DD), 默认从上次筛选时间戳

## 输出

- 更新 `.data/literature/pools/triage.parquet` (新增通过的条目)
- 更新 `.data/literature/pools/discard.parquet` (新增废弃的条目)
- 输出日志: 新增 N 条 / 通过 M 条 / 废弃 K 条

## 执行步骤

### Step 1: 读取筛选规则

Read `.data/literature/config.yaml`, 获取:

- `screen_rules.categories_include` — 类别白名单 (空 = 不限)
- `screen_rules.min_pages` — 最低页数阈值
- `screen_rules.keywords_exclude` — 关键词黑名单
- `screen_rules.keywords_include` — 关键词白名单 (可选, config 中未定义时视为不限)
- `screen_rules.brokers_include` — 机构白名单 (可选, config 中未定义时视为不限)

**Agent 不可自行修改规则文件**。如果认为规则需要调整, 应通过 AskUserQuestion 向用户建议。

### Step 2: 加载清单

```python
from agent.skills.literature.literature import UnifiedCatalog

catalog = UnifiedCatalog()
entries = catalog.list_all(source=source, date_start=since)
```

### Step 3: 检查已处理状态

收集所有已在池中的 doc_id, 跳过已处理的条目:

```python
from agent.skills.literature.literature import PoolManager

pm = PoolManager()
existing = set()
for pool_name in ("triage", "discard", "research"):
    df = pm._read_pool(pool_name)
    if not df.empty:
        existing.update(df["doc_id"].tolist())
```

### Step 4: 三层筛选

对每条未处理的清单条目 (status=new), 按以下三层规则依次判断:

#### 第一层: 硬性条件过滤

不满足的直接废弃:

1. **类别过滤**: 条目类别不在 `[quant, futures, options, wealthManagement, 金融工程]` 中 → 废弃, 原因 "不满足类别要求"
2. **页数过滤**: 仅当 `report_pages > 0` (有页数信息) 时判断: `report_pages < 10` → 废弃, 原因 "页数不足 (低于10页)"。**无页数信息 (report_pages=0) 的报告不因此废弃**, 放行到后续环节由标题语义和粗读 agent 判断。

来源不限、机构不限、日期不限。

#### 第二层: 关键词排除

对通过第一层的报告, 检查标题是否包含定期汇报类关键词:

- 包含以下关键词的直接废弃: **周报、晨报、日报、月报、季报、跟踪、周评、盘点、早报、收评**
- 废弃原因: "定期汇报类报告, 无独立研究价值"

#### 第三层: 标题语义筛选

对通过前两层的报告, 对标题进行语义判断:

- **通过条件**: 标题描述了一个具体的量化研究主题 (因子构建、策略回测、模型设计等)
- **废弃条件**: 标题过于宽泛、纯综述性、纯市场观点、无明确研究对象
- 这一层可以**相对宽松**, 将更严格的判断交给粗读环节
- 废弃原因需具体说明: 如 "标题过于宽泛, 缺乏具体研究对象"

**处理完成条件**: 所有 status=new 的条目都已处理完毕 (全部进入 triage 或 discard), 本次筛选即结束。

### Step 5: 写入池

```python
from agent.skills.literature.literature import PoolManager

pm = PoolManager()

# 通过的 → triage
pm.add_to_triage(
    doc_id=entry["doc_id"],
    source=entry["source"],
    title=entry["title"],
    screened_by="agent",
    screen_reason="关键词命中: xxx",
    priority="normal",
)

# 未通过的 → discard
pm.add_to_discard(
    doc_id=entry["doc_id"],
    source=entry["source"],
    title=entry["title"],
    discarded_by="agent",
    discard_phase="screen",
    reason="页数不足 / 黑名单命中 / ...",
)
```

### Step 6: 输出摘要

```
筛选完成:
- 扫描: {total} 条 ({source})
- 跳过 (已处理): {skipped} 条
- 通过 → triage: {passed} 条
- 废弃 → discard: {failed} 条

通过的报告 (前5条):
1. {title} ({institution}, {publish_date}) — 原因: {reason}
...
```

## 注意事项

- 三层筛选是**串行**的: 第一层失败直接废弃, 不进第二/三层
- 处理速度: gangtise 一次拉取可能数千条, 三层筛选大部分由规则完成 (只有第三层语义需 LLM 判断), 整体可控
- 配额: 单次 screen 不调用外部 API (gangtise/manual catalog 已在 `.data/literature/catalog/`), 无配额消耗

## 上下游

- 上游: `.data/literature/catalog/` (gangtise parquet + manual CSV)
- 下游: `literature-review` 从 triage 取条目继续粗读
