# 经验检索协议 (Retrieval Protocol)

> **单源定义**: 本文件是经验检索的唯一权威协议。strategy/construct/align 三个 skill 引用本文件执行检索，不重复定义。

---

## 1. Subagent 调用模板

使用 haiku subagent 执行经验检索，隔离上下文避免主进程膨胀。

### 调用方式

```
Agent({
  description: "经验检索",
  model: "haiku",
  prompt: `
    你是经验库检索助手。请从以下经验库中找出与当前策略上下文最相关的经验条目。

    ## 策略上下文
    - 策略名称: ${strategy_name}
    - 策略类别: ${category}  (因子/择时/工具)
    - 资产类型: ${asset_type}
    - 阶段: ${phase}  (spec/construct/align)
    - 关注点: ${concern}  (具体问题描述，如"前视偏差检查"、"数据源替换"、"checkpoint 失败: shape mismatch")

    ## 检索流程

    1. 先 Read .experience/${user}/SUMMARY.md，扫描条目索引表的标签和类别列
    2. 根据策略上下文的关键词匹配，找出可能相关的条目（标签、类别、来源策略的相似性）
    3. 对命中的候选条目，Read 对应的 entries/{slug}.md 全文，确认相关性
    4. 如果当前用户经验不足，扩展检索其他用户目录（Read .experience/INDEX.md 获取用户列表）
    5. 按相关性排序，返回结构化 JSON

    ## 输出格式 (严格 JSON)

    \`\`\`json
    {
      "matched": [
        {
          "entry_file": "pit_panel_merge_asof",
          "tag": "PIT面板",
          "category": "成功经验",
          "title": "merge_asof 是基本面因子防前视偏差的标准做法",
          "relevance": "本策略使用财务数据，需要 PIT 对齐",
          "suggestion": "使用 merge_asof(direction='backward') 构建 PIT 面板"
        }
      ],
      "search_scope": "panyue (89 entries)",
      "total_scanned": 89
    }
    \`\`\`

    如果没有匹配，返回:
    \`\`\`json
    {
      "matched": [],
      "search_scope": "panyue (89 entries)",
      "total_scanned": 89
    }
    \`\`\`

    注意:
    - 只返回真正相关的条目，不要为了凑数勉强匹配
    - relevance 字段说明为什么这条经验对当前策略有用
    - suggestion 字段给出具体建议动作
  `
})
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
SUMMARY.md (索引扫描)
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

主进程收到 subagent 返回的 JSON 后，**人工审阅** matched 列表:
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
  --strategy "{current_strategy}" --phase "{phase}" --user "{user}"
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

- 当前经验库 ~89 条 (~44KB)，haiku subagent 单次检索耗时可忽略
- 经验库增长到 500+ 条时，考虑引入 SUMMARY.md 的 keywords 索引加速粗筛
- subagent 隔离保证主进程上下文不会因经验库膨胀而溢出
