# 经验检索协议 (Retrieval Protocol)

> **单源定义**: 本文件是经验检索的唯一权威协议。spec/construct/align 三个 skill 引用本文件执行检索，不重复定义。

---

## 1. Main Agent 检索流程

main agent 直接调用 `quant_core.experience.ExperienceRetriever` 执行检索 (不委派 subagent):

```python
from quant_core.experience import ExperienceRetriever, ExperienceStore

store = ExperienceStore(pipeline=current_pipeline)
retriever = ExperienceRetriever(store)
matches = retriever.retrieve(
    user=current_user,
    phase="spec",           # spec / construct / align
    concern="PIT 前视偏差 财务数据",  # 空格分隔关键词
    max_results=5,
    cross_user=True,        # 当前用户匹配不足时扩展检索其他用户
)
# matches: [{"entry_file", "tag", "category", "title", "relevance"}]
```

### 上下文变量

| 变量 | 来源 | 说明 |
|------|------|------|
| `user` | `git config user.name` | 当前用户 |
| `phase` | 当前执行阶段 | spec / construct / align |
| `concern` | 阶段特定 | spec: 因子特征 + 架构路径; construct: 失败模式; align: 差距特征 |

---

## 2. 检索流程

```
ExperienceRetriever.retrieve()
    │
    ├─ 1. 读 SUMMARY.md 索引 → entries/*.md frontmatter keywords
    │
    ├─ 2. 关键词匹配 → 按相关性排序 top-N
    │
    ├─ 3. cross_user=True → 扩展到其他用户目录
    │
    └─ 4. 返回 matched[]
```

### 匹配维度 (5 维)

按以下维度评估相关性 (任一命中即为候选):

| 维度 | 示例 |
|------|------|
| **因子/策略类型相似** | 同为截面因子、同为择时 |
| **数据源相同** | 同用 gild 财务数据、同用 ricequant 行情 |
| **问题模式相似** | 同为前视偏差、同为数据对齐问题 |
| **技术手段相关** | 同涉及 merge_asof、同涉及 rolling |
| **来源相关** | 同一因子族、同机构研报 |

---

## 3. 调用方集成规则

各 skill 引用本协议后，按以下步骤集成:

### Step 1: 审阅

main agent 审阅 matched 列表，过滤弱匹配。

### Step 2: 格式化

将审阅通过的经验格式化为 `[历史经验]` 标注块:

```markdown
> [历史经验] **[标签]** — 建议内容
> 来源: entry_file | 类别: 成功经验
```

### Step 3: 记录引用

对每条实际使用的经验，调用 `CitationLogger` 记录:

```python
from quant_core.experience import CitationLogger

logger = CitationLogger(pipeline=current_pipeline)
logger.cite(
    entry_file=match["entry_file"],
    tag=match["tag"],
    factor_name=current_factor,
    phase=phase,
    user=current_user,
)
```

### Step 4: 整合

根据阶段不同，将经验整合到对应位置:
- **spec 阶段**: 内联注入 SPEC 各章节 + 末尾 `## 历史经验` 汇总表
- **construct 阶段**: 应用经验建议修复 checkpoint 失败
- **align 阶段**: 整合到 ALIGN_REPORT 的 `## 经验启示` 章节

---

## 4. 无匹配处理

当 matched 为空时:
- 不视为错误，正常继续流程
- 在对应位置记录检索范围:

```markdown
> [历史经验] 无匹配 — 检索范围: {user}, 扫描 {n} 条
```

---

## 5. 性能说明

- `ExperienceRetriever` 在 main agent 进程内直接执行, 无 subagent 开销
- 经验库增长到 500+ 条时, `ExperienceStore.search()` 可扩展 keyword 索引加速
