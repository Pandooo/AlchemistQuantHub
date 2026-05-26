# 经验检索协议 (Retrieval Protocol)

> **单源定义**: 本文件是经验检索的唯一权威协议。strategy/construct/align 三个 skill 引用本文件执行检索，不重复定义。

---

## 1. Main Agent 检索流程

main agent 直接调用 `quant_core.experience.ExperienceRetriever` 执行检索, 经验路径按 pipeline 隔离:

```python
from quant_core.experience import ExperienceRetriever, ExperienceStore

store = ExperienceStore(pipeline="auto-strategy-replicate")
retriever = ExperienceRetriever(store)
matches = retriever.retrieve(
    user=current_user,
    phase=phase,
    concern=concern,
    max_results=5,
    cross_user=True,
)
```

### 上下文变量说明

| 变量 | 来源 | 说明 |
|------|------|------|
| `strategy_name` | SPEC.md 头部 | 策略名 |
| `category` | SPEC.md `策略类别` | 因子/择时/工具 |
| `asset_type` | SPEC.md `资产类型` | 股票/期货/... |
| `phase` | 当前执行阶段 | spec/construct/align |
| `concern` | 阶段特定 | spec: 策略特征; construct: 失败模式; align: 差距特征 |
| `user` | git config user.name | 当前用户 |

---

## 2. 检索流程

```
.data/experience/auto-strategy-replicate/{user}/SUMMARY.md (索引扫描)
    │
    ├─ 关键词命中 → Read entries/*.md 确认
    │                    │
    │                    ├─ 相关 → 加入 matched[]
    │                    └─ 不相关 → 跳过
    │
    └─ 命中不足 → 扩展到 INDEX.md → 其他用户 SUMMARY.md
```

### 匹配维度

按以下维度评估相关性（任一命中即为候选）:

| 维度 | 示例 |
|------|------|
| **策略类型相似** | 同为截面因子、同为择时 |
| **数据源相同** | 同用 gild 财务数据、同用 gild 行情 |
| **问题模式相似** | 同为前视偏差、同为数据对齐问题 |
| **技术手段相关** | 同涉及 merge_asof、同涉及 rolling |
| **来源策略相关** | 同一策略族、同机构研报 |

---

## 3. 调用方集成规则

各 skill 引用本协议后，按以下步骤集成:

### Step 1: 审阅

main agent 收到检索结果后，**人工审阅** matched 列表:
- 确认每条经验确实与当前场景相关
- 过滤掉弱匹配（勉强沾边但实际无指导意义的条目）

### Step 2: 格式化

将审阅通过的经验格式化为 `[历史经验]` 标注块:

```markdown
> [历史经验] **[标签]** — 建议内容
> 来源: entry_file | 类别: 成功经验
```

### Step 3: 记录引用

对每条实际使用的经验，调用 cite_experience.py 记录:

```bash
.venv/bin/python3 agent/skills/strategy/experience/scripts/cite_experience.py \
  --entry "{entry_file}" --tag "{tag}" \
  --strategy "{current_strategy}" --phase "{phase}" --user "{user}" \
  --pipeline auto-strategy-replicate
```

### Step 4: 整合

根据阶段不同，将经验整合到对应位置:
- **spec 阶段**: 内联注入 SPEC 各章节 + 末尾 `## 历史经验` 汇总表
- **construct 阶段**: 应用经验建议修复 checkpoint 失败
- **align 阶段**: 整合到 ALIGN_REPORT 的 `## 经验启示` 章节

---

## 4. 无匹配处理

当 `matched` 为空时:
- 不视为错误，正常继续流程
- 在对应位置记录检索范围和扫描条数:

```markdown
> [历史经验] 无匹配 — 检索范围: {search_scope}, 扫描 {total_scanned} 条
```

---

## 5. 性能考量

- 当前经验库可由 `ExperienceStore(pipeline="auto-strategy-replicate")` 直接检索
- 经验库增长到 500+ 条时，考虑引入 SUMMARY.md 的 keywords 索引加速粗筛
- 经验库增长到 500+ 条时，考虑在 `quant_core.experience` 增加关键词索引
