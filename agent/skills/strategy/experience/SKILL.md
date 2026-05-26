---
name: experience
description: 经验沉淀工具。在每次策略归档后，把本次研究过程中的成功经验、失败经验和理论经验沉淀到长期经验文档；也提供 audit 动作对经验池做健康审计（合并同类、剔除 corner case、发现冲突/过期）。触发词：/auto-strategy-replicate:experience、经验沉淀、研究复盘、经验审计
argument-hint: [strategy_name | --action audit] [--version vN]
allowed-tools: [Read, Glob, Grep, Bash, Write, Edit, AskUserQuestion]
# ── 流程编排 (详见 /auto-strategy-replicate:strategy) ──
phase: null  # 旁路由，非固定阶段
depends-on: ["/auto-strategy-replicate:standard → 归档版本"]
produces: [".data/experience/auto-strategy-replicate/{user}/entries/{tag_slug}.md", ".data/experience/auto-strategy-replicate/{user}/strategies/{name}_{version}.md", ".data/experience/auto-strategy-replicate/{user}/events/{date}_{strategy}_{version}.jsonl", ".data/experience/auto-strategy-replicate/{user}/AUDIT_REPORT.md (action=audit)"]
next: null
skip-allowed: false  # 归档后的经验沉淀不可跳过
---

# /auto-strategy-replicate:experience — 经验沉淀

> **流程位置**: 归档旁路由 — 上一步: `/auto-strategy-replicate:standard` | 与 quant_core/factor/ops/因子化(auto-factorize) 并行
> **前置检查**: 当前策略必须已有归档版本。无归档版本则拒绝执行，建议先跑 `/auto-strategy-replicate:standard`。

## §1 Action 分派

本 skill 支持两种动作 (通过 `--action` 指定，默认 `add`):

| action | 适用场景 | 产出 |
|--------|---------|------|
| `add` (默认) | 新归档后沉淀本次经验 | 更新 `entries/`、`SUMMARY.md`、`strategies/{name}_{ver}.md`、`events/` |
| `audit` | 经验池膨胀后做健康体检 | 生成 `.data/experience/auto-strategy-replicate/{user}/AUDIT_REPORT.md` + 人工决策清单 |

Action 路由:
- 命令形如 `/auto-strategy-replicate:experience {strategy_name}` → 走 **add** 流程 (Step 1 ~ Step 6)
- 命令形如 `/auto-strategy-replicate:experience --action audit` → 走 **audit 流程** (见文末"审计动作"一节)
- 触发词含"审计/audit/合并/精简"时优先识别为 audit

## §2 用途与产物布局

将单次策略研究过程中的有效做法、失败教训、可抽象复用的理论认识，沉淀成可跨策略复用的长期经验资产。

### §2.1 产物文件清单

| 层级 | 文件 | 角色 |
|------|------|------|
| 团队总 (跨 pipeline / 跨 user) | `.data/experience/INDEX.md` | 总索引, 列各 `(pipeline, user)` 行 + 统计 + 链向 SUMMARY |
| 用户概要 (per pipeline) | `.data/experience/auto-strategy-replicate/{user}/SUMMARY.md` | 用户经验概要 (frontmatter 统计 + 条目索引表) |
| 单条经验 | `.data/experience/auto-strategy-replicate/{user}/entries/{tag_slug}.md` | 单条经验详情 (按用户隔离) |
| 策略版本笔记 | `.data/experience/auto-strategy-replicate/{user}/strategies/{name}_{version}.md` | 单策略版本笔记 (汇总该策略全部经验) |
| 事件日志 | `.data/experience/auto-strategy-replicate/{user}/events/{YYYYMMDD}_{strategy}_{version}.jsonl` | 追加写入, 多人安全并发 |
| 引用日志 | `.data/experience/auto-strategy-replicate/citations.jsonl` | append-only, 程序化写入 |

### §2.2 ★ 总分关系 + wiki-link 关联拓扑 (硬约束)

经验池是一个图: **总 (INDEX) → 分 (SUMMARY) → 细 (entries / strategies)**, 各层之间**必须用 wiki-link 双向关联**, 任何新生成或修改的文件必须保持图的连通性 (不允许出现孤儿条目 / 单向断链).

```
┌──────────────────────────────────────────────────────────────────┐
│ INDEX.md (团队总索引)                                              │
│   │  下行: 每行 (pipeline, user) 用 [[{pipeline}/{user}/SUMMARY|...]] │
│   ▼                                                                │
│ SUMMARY.md (per user/pipeline 概要)                                │
│   │  上行: 顶部导航 [[../../INDEX|经验总索引]]                       │
│   │  下行: 条目索引表每行 [[entries/{tag_slug}|...]]                │
│   │      策略版本表每行 [[strategies/{name}_{version}|...]]         │
│   ▼                                                                │
│ entries/*.md (单条经验)        strategies/*.md (策略版本笔记)       │
│   │  上行: 顶部导航 [[../SUMMARY|← 经验摘要]]                       │
│   │  横向: 兄弟条目 (同 tag / 同 strategy) [[sibling_entry|说明]]    │
│   │  下行: strategy 笔记 → 引用 [[entries/{tag_slug}|...]]          │
└──────────────────────────────────────────────────────────────────┘
```

**5 条强约束** (与 [[agent/skills/factor/experience/SKILL.md|factor/experience]] §2.2 同款):

1. **INDEX → SUMMARY**: `INDEX.md` 中每行 (pipeline, user) 必须包含 `[[{pipeline}/{user}/SUMMARY|user 名]]` wiki-link, 不允许纯文本
2. **SUMMARY → INDEX**: `SUMMARY.md` 顶部"导航"行必须含 `[[../../INDEX|经验总索引]]` 反向链
3. **SUMMARY → entries / strategies**: SUMMARY 内的条目索引表 / 策略版本表每行必须用 `[[entries/{slug}|tag]]` / `[[strategies/{name}_{version}|name vN]]` wiki-link, 不允许纯文本文件名
4. **entries / strategies → SUMMARY**: entry / strategy 笔记顶部必须有"导航"行含 `[[../SUMMARY|← 经验摘要]]` 反向链
5. **entries 横向兄弟链**: 同 tag / 同 strategy 的兄弟 entry 必须互相 wiki-link, 防止形成多个互不连通的小簇

**孤儿检测**:

- entry 文件存在但未在 SUMMARY 表中 → SUMMARY 漏录, 必须补
- SUMMARY 列出但 entry 文件不存在 → 死链, 必须删表行或恢复文件
- strategies/ 笔记不引用任何 entry → 失败, 策略笔记应至少 link 1 条相关 entry
- 非 `{pipeline}/{user}/` 路径下的 .md → 必须挂载到某个 SUMMARY 或 INDEX, 不允许游离

**审计入口**: `--action audit` 启动时 (§9), [[agent/skills/strategy/experience/scripts/audit_experience.py|audit_experience.py]] 必须输出 "wiki-link 断链清单" 段.

## §3 用户隔离 + 管线 (pipeline) 隔离

经验池按 **pipeline** + **user** 两级隔离, 避免不同研究范式和多人协作交叉污染:

- 用户标识: 优先 `git config user.name`, 回退到 `$USER`
- pipeline 取值: `auto-strategy-replicate` (默认策略管线) / 未来 `auto-strategy-*` / `auto-factor-*` / `shared`
- 完整路径形如 `.data/experience/{pipeline}/{user}/...`
- 每位用户每个 pipeline 的经验存放在 `.data/experience/{pipeline}/{user}/` 下 (含 entries/、strategies/ 子目录), 互不干扰
- `.data/experience/INDEX.md` 为团队总索引, 各用户 `SUMMARY.md` 统计独立维护
- 旧 `domain=factor|strategy` 只作为脚本兼容别名, 事实源为 `pipeline`

### §3.1 pipeline 路由规则

| caller | 默认 pipeline | 可读 pipeline |
|---|---|---|
| auto-strategy-replicate 系列 skill (strategy/spec/construct/backtest/align/standard/experience) | `auto-strategy-replicate` | `auto-strategy-replicate` + `shared` |
| auto-factor-replicate 系列 skill | `auto-factor-replicate` | `auto-factor-replicate` + `shared` |

显式 `--pipeline shared` 写入跨管线共享经验; entry frontmatter 加 `cross_domain_eligible: true|false` 控制可见性.

## §4 前置条件

- `strategy/standard/catalog.yaml` 中存在该策略 (已标准化入库)
- 当前策略已有可读的标准化材料和研究轮次报告
- 至少能读到以下材料中的两类:
  - `strategy/research/{user}/{name}/SPEC.md`
  - 最新 `CONSTRUCT_LOG.md`
  - 最新 `BACKTEST_REPORT.md`
  - 最新 `ALIGN_REPORT.md`
  - 归档版本目录中的 `REPORT.md` / `config.yaml`

## §5 经验分类规则

### §5.1 成功经验

记录本次研究中**明确提升了结果质量、稳定性、可复现性或执行效率**的做法。

常见来源:
- 修复某个前视偏差或边界错误后，结果更可信
- 调整数据对齐、股票池、频率、交易成本后，结果更接近论文或更稳定
- 引入更好的调试流程、共享组件、验证顺序，显著减少返工

**写法要求**:
- 说明"做了什么改进"
- 说明"为什么有效"
- 说明"适用于什么场景"

### §5.2 失败经验

记录本次研究中**证伪了、踩坑了、代价较高但不值得复用**的做法。

常见来源:
- 某种参数/样本/实现方式导致结果失真
- 某个数据假设在真实缓存中不成立
- 过度复杂化、过度拟合、错误对齐、错误升维等

**写法要求**:
- 说明"失败做法或错误判断"
- 说明"失败的根因"
- 说明"以后如何规避"

### §5.3 理论经验

抽象出可跨策略迁移的**策略思想、建模原则、研究方法论**，而不是仅复述本次实验细节。

常见来源:
- 哪类 alpha 逻辑在什么数据频率上更容易失效
- 哪类因子适合做日频，哪类更适合低频截面
- 研究过程中应该先对齐什么，再对齐什么

**写法要求**:
- 必须抽象到"下一篇研报也能复用"
- 尽量写成原则、判据、方法顺序
- 避免只写具体参数值

## §6 执行步骤 (action=add)

### Step 1: 确定用户身份并初始化经验文档骨架

先确定当前用户:

```bash
USER_NAME=$(git config user.name 2>/dev/null || echo "$USER")
```

再运行初始化脚本:

入口脚本 [[agent/skills/strategy/experience/scripts/bootstrap_experience.py|bootstrap_experience.py]]:

```bash
.venv/bin/python3 agent/skills/strategy/experience/scripts/bootstrap_experience.py --strategy {name} --user "$USER_NAME" [--version vN]
```

作用:
- 确保 `.data/experience/INDEX.md` 存在
- 确保用户目录结构存在: `.data/experience/auto-strategy-replicate/{user}/entries/`、`.data/experience/auto-strategy-replicate/{user}/strategies/`、`.data/experience/auto-strategy-replicate/{user}/SUMMARY.md`
- 为当前用户和策略版本创建经验笔记模板: `.data/experience/auto-strategy-replicate/{user}/strategies/{name}_{version}.md`
- 自动推断最新归档版本（若未显式传 `--version`）

### Step 2: 收集本次研究证据

至少通读以下材料:

1. `strategy/research/{user}/{name}/SPEC.md`
2. 最新轮次报告（DEBUG/BACKTEST/ALIGN）
3. 当前归档版本目录中的 `REPORT.md` / `config.yaml`

目标不是重写报告，而是回答三个问题:
- 这次**哪些改进**真正让结果更可信或更接近目标？
- 这次**哪些尝试/假设**被证明不成立？
- 这次能抽象出哪些**跨策略可复用原则**？

### Step 3: 更新单策略经验笔记

在 `.data/experience/auto-strategy-replicate/{user}/strategies/{name}_{version}.md` 中补全三类内容:

- `## 成功经验`
- `## 失败经验`
- `## 理论经验`

要求:
- 每类 1-3 条，高于 3 条时合并同类项
- 每条必须有"结论 + 原因/证据 + 复用建议/规避建议"
- 不写空话，不复制报告大段原文

### Step 4: 写入 entries

将当前策略版本中**新增且不重复**的经验，写入 `.data/experience/auto-strategy-replicate/{user}/entries/{tag_slug}.md`:

- 每条经验一个文件，文件名为标签的 slug（如 `buffer机制` → `buffer机制.md`）
- 文件包含 frontmatter（tag、category、contributor、sources、keywords）
- 语义重复的经验不重复创建文件，改为更新已有 entry 补充适用策略/证据
- 相近经验优先合并成更高层原则
- 如果当前经验推翻了旧经验，必须在旧 entry 中追加"修正说明"

### Step 4.5: 更新 SUMMARY.md

更新 `.data/experience/auto-strategy-replicate/{user}/SUMMARY.md`:
- frontmatter 中的统计数字（total/success/failure/theory/last_updated）
- 条目索引表追加新增 entry 行

### Step 4.6: 更新 INDEX.md

更新 `.data/experience/INDEX.md` 中对应用户行的统计数字

### Step 5: 写入事件日志

将本次经验沉淀追加写入事件日志:

```bash
echo '{"timestamp": "...", "user": "...", "strategy": "...", "version": "...", "action": "experience_added", "categories": {"success": N, "failure": N, "theory": N}}' >> .data/experience/auto-strategy-replicate/{user}/events/{YYYYMMDD}_{strategy}_{version}.jsonl
```

事件日志规则:
- 文件路径: `.data/experience/auto-strategy-replicate/{user}/events/{YYYYMMDD}_{strategy}_{version}.jsonl`
- 每行一条 JSON 记录，追加写入（append-only），确保多人并发安全
- `timestamp` 使用 ISO 8601 格式
- `categories` 记录本次各类经验的新增条数

### Step 5.5: 结构化标签维护

确保每条新增经验的 entry 文件 frontmatter 中包含 `keywords` 字段，用于检索协议的关键词匹配:

```yaml
keywords: [PIT面板, merge_asof, 财务数据, 前视偏差]
```

### Step 5.6: 运行引用统计

入口脚本 [[agent/skills/strategy/experience/scripts/citation_stats.py|citation_stats.py]]:

```bash
.venv/bin/python3 agent/skills/strategy/experience/scripts/citation_stats.py
```

如有晋升候选（3+ 引用）或强烈建议固化条目（5+ 引用），在摘要中标注。

### Step 6: 输出复盘摘要

结束时给出简短总结:

```text
【经验沉淀摘要】 {strategy_name} / {version} (by {user})

成功经验: +N
失败经验: +N
理论经验: +N

经验库已更新:
- .data/experience/auto-strategy-replicate/{user}/entries/ (新增/更新 N 个文件)
- .data/experience/auto-strategy-replicate/{user}/strategies/{name}_{version}.md
- .data/experience/auto-strategy-replicate/{user}/SUMMARY.md
- .data/experience/INDEX.md
- .data/experience/auto-strategy-replicate/{user}/events/{YYYYMMDD}_{strategy}_{version}.jsonl
```

## §7 经验库结构说明

```
.data/experience/
├── INDEX.md                          # 团队总索引
├── auto-strategy-replicate/          # 当前默认策略管线; 未来可并列 auto-strategy-*
│   ├── citations.jsonl               # pipeline 引用日志 (append-only, 程序化写入)
│   └── {user}/                       # 用户目录 (如 panyue/)
│       ├── SUMMARY.md                # 用户经验概要 + 条目索引 (含 frontmatter 统计)
│       ├── entries/                  # 单条经验详情 (per-entry markdown)
│       │   ├── pit_panel_merge_asof.md
│       │   └── buffer机制.md
│       ├── strategies/               # 策略版本详细经验笔记
│       │   ├── porter_five_forces_v1.md
│       │   └── sae_index_timing_v1.md
│       └── events/                   # 事件日志 (按日期+策略分文件)
└── auto-factor-replicate/            # 因子复现管线经验
```

### §7.1 entry 文件格式 (含强制 wiki-link 导航行)

每个 entry 顶部**必须**包含导航行 (向上指 SUMMARY + 横向兄弟链, 见 §2.2):

```markdown
---
tag: "PIT面板"
category: 成功经验
contributor: panyue
sources: "porter_five_forces_alpha / v1_20260331"
keywords: [PIT面板, merge_asof, 财务数据, 前视偏差]
---

# [PIT面板] merge_asof 是基本面因子防前视偏差的标准做法

- 来源策略: porter_five_forces_alpha / v1_20260331
- 结论: ...
- 适用: ...
```

## §8 AskUserQuestion 触发点

仅在以下情况询问用户:

- 成功/失败归因存在两种以上合理解释，且会影响长期经验方向
- 当前经验与既有长期经验明显冲突，需要人工裁决
- 归档材料不足，无法区分"实现问题"还是"理论失效"

其余情况默认由 AI 自主归纳并更新文档。

---

## §9 审计动作 (`--action audit`)

### §9.1 为何需要审计

经验池随着策略数量线性增长，长期下会出现:

1. **同类冗余** — 多条 entry 共用一个 tag 或描述同一现象，检索时噪声累积
2. **corner case 泛化不足** — 某条经验只在一个策略的特殊场景成立，挂到通用 tag 下会误导后续策略
3. **经验冲突** — 新经验已修正/推翻老经验，但老 entry 未追加"修正说明"，读者看到矛盾
4. **时效过期** — 涉及具体数据源 schema、接口签名、已删除的共享组件，底层变了经验就失效
5. **单策略沉没成本** — 整条 entry 只引用过 1 次且来源单一，既没被复用也没被推翻，属于僵尸条目
6. **元数据漂移** — `keywords` 缺失或与标题严重不符，检索协议失效

> 目标: 让经验池保持**高信噪比**，新策略读 entries/ 时拿到的是可直接套用的原则，而不是考古材料。

### §9.2 审计判据 (6 条)

| 编号 | 判据 | 触发阈值 | 处置动作 |
|------|------|---------|---------|
| A1 | **同类可合并** | 同 `tag` 多文件、或标题/结论 fuzzy 相似度 ≥ 70% | 合并为一条主 entry，其余并入 `## 更新` 章节并追加"来源策略" |
| A2 | **corner case 过度个性化** | 仅单一策略来源 + 仅针对特定数据/场景/参数、且结论中含具体数值或专名 | 降级到该策略的 `strategies/{name}_{ver}.md`，从 entries/ 移除或改写为通用原则 |
| A3 | **经验冲突未标注** | 两条 entry 结论互相否定 (grep 关键词交叉) | 在老 entry 追加"修正说明"并指向新 entry，或二选一淘汰 |
| A4 | **时效过期** | 涉及已删除模块/字段/组件 (grep 源码 0 命中) | 标注"已过期"并移入归档子目录 `entries/_deprecated/`，保留 reference |
| A5 | **僵尸条目** | 创建 ≥ 30 天、citations.jsonl 0 引用、且仅单策略来源 | 列入"候选淘汰"清单，由 AI + 用户二次确认 |
| A6 | **元数据缺失** | `keywords` 为空或只含 tag 本身；frontmatter 字段缺失 | 补全 keywords (从标题和结论抽 3-5 个关键词) |

### §9.3 审计执行步骤

#### Step A1: 运行审计脚本

入口脚本 [[agent/skills/strategy/experience/scripts/audit_experience.py|audit_experience.py]]:

```bash
USER_NAME=$(git config user.name 2>/dev/null || echo "$USER")
.venv/bin/python3 agent/skills/strategy/experience/scripts/audit_experience.py --user "$USER_NAME" --pipeline auto-strategy-replicate
```

脚本作用:
- 扫描 `.data/experience/auto-strategy-replicate/{user}/entries/*.md`
- 解析 frontmatter (tag / category / sources / keywords)
- 按 tag 分组统计重复
- 计算标题两两 fuzzy 相似度 (difflib SequenceMatcher, ≥0.7 视为高相似)
- 读取 `.data/experience/auto-strategy-replicate/citations.jsonl`，标出 0 引用 + 单策略来源的条目
- 检查 keywords 是否缺失或过短
- 输出 `.data/experience/auto-strategy-replicate/{user}/AUDIT_REPORT.md`，内含:
  - 汇总: 总数 / 候选合并组数 / 候选 corner case / 候选僵尸
  - 表格 1: 同 tag 多文件列表 (A1)
  - 表格 2: 高相似度对 (A1)
  - 表格 3: 可疑 corner case 条目 (A2)
  - 表格 4: 0 引用僵尸条目 (A5)
  - 表格 5: keywords 缺失条目 (A6)

#### Step A2: AI 解读报告并形成处置清单

通读 AUDIT_REPORT.md，对每个候选组给出明确建议:

- **merge**: 合并的源/目标文件 + 合并后的主标题
- **demote**: 从 entries/ 降级到某策略版本笔记
- **deprecate**: 移入 `entries/_deprecated/` 并追加过期说明
- **patch-keywords**: 补全 keywords 字段
- **keep**: 无需处理的原因 (如虽然 0 引用但理论价值高)

**禁止**: 无证据下删除整条 entry。所有淘汰都走 `_deprecated/` 保留。

#### Step A3: AskUserQuestion 人工裁决

对以下情况必须问用户:
- A3 经验冲突: 哪条是正确结论，哪条要追加"修正说明"
- A5 僵尸条目: 是否同意淘汰 (展示标题 + 来源 + 创建日期)
- A2 corner case: 是否降级到单策略笔记 (避免误删有价值的具体经验)

其余 A1/A4/A6 由 AI 自主执行。

#### Step A4: 执行处置

- 合并: Edit 主 entry 追加 "## 更新 (YYYY-MM-DD, source_strategy)" 章节，再 `rm` 被合并文件
- 降级: 将 entry 内容 append 到 `strategies/{name}_{ver}.md` 的对应类别下，再从 entries/ 删除
- 标记过期: 创建 `entries/_deprecated/` 目录，mv 文件，在 frontmatter 加 `deprecated: true` 和 `deprecated_at`
- 补 keywords: Edit frontmatter 仅改 keywords 行

每次处置后同步更新:
- `SUMMARY.md` 的 frontmatter 统计 + 索引表 (删行或改链接)
- `INDEX.md` 对应用户行的总数

#### Step A5: 写入事件日志

```
{"timestamp": "...", "user": "...", "action": "experience_audit",
 "merged": N, "demoted": N, "deprecated": N, "patched_keywords": N, "reviewed": total}
```

事件文件: `.data/experience/auto-strategy-replicate/{user}/events/{YYYYMMDD}_audit.jsonl`

#### Step A6: 输出审计摘要

```text
【经验池审计摘要】 user={user} 审计日期={date}

审前: N 条 entry
处置:
  - 合并: M1 组 (减少 K1 个文件)
  - 降级到单策略笔记: M2 条
  - 标记过期: M3 条
  - 补全 keywords: M4 条
  - 保留 (0 引用但高价值): M5 条
审后: N' 条 entry (净减 Δ)

详细报告: .data/experience/auto-strategy-replicate/{user}/AUDIT_REPORT.md
```

### §9.4 审计频率建议

- 经验条目数突破 100 / 150 / 200 的整十位时，触发一次审计
- 每 30 个新增 entry 或每季度人工跑一次
- 当一个 tag 下文件数 ≥ 3 时立即审计该组 (由 add 流程 Step 4 触发提示)

---

## §10 关联资源

| 类型 | 资源 | 用途 |
|------|------|------|
| 脚本 (本 skill) | [[agent/skills/strategy/experience/scripts/bootstrap_experience.py\|bootstrap_experience.py]] | 初始化用户经验库目录结构 (Step 1) |
| 脚本 (本 skill) | [[agent/skills/strategy/experience/scripts/audit_experience.py\|audit_experience.py]] | 经验池审计 (Step A1) |
| 脚本 (本 skill) | [[agent/skills/strategy/experience/scripts/citation_stats.py\|citation_stats.py]] | 引用热度统计 (Step 5.6) |
| reference (本 skill) | [[agent/skills/strategy/experience/references/retrieval_protocol.md\|retrieval_protocol.md]] | 经验检索 subagent 调用协议 — 被 spec / construct / align 跨 skill 引用 |
| skill (上游触发) | [[agent/skills/strategy/align/SKILL.md\|align]] | 命中陷阱时触发 add 流程 |
| skill (上游触发) | [[agent/skills/strategy/standard/SKILL.md\|standard]] | 新版本就绪时触发 add 流程 |
| skill (检索方) | [[agent/skills/strategy/spec/SKILL.md\|spec]] / [[agent/skills/strategy/construct/SKILL.md\|construct]] / [[agent/skills/strategy/align/SKILL.md\|align]] | 按 retrieval_protocol 检索经验 |
| skill (跨管线) | [[agent/skills/factor/experience/SKILL.md\|factor/experience]] | 因子复现管线经验 (cross_domain_eligible 时可读) |
| Python API | `quant_core.experience.ExperienceRetriever` | 经验检索后端 |
| 派生产物 | `.data/experience/auto-strategy-replicate/{user}/entries/{tag_slug}.md` | 单条经验详情 |
| 派生产物 | `.data/experience/auto-strategy-replicate/{user}/strategies/{name}_{version}.md` | 单策略版本笔记 |
| 派生产物 | `.data/experience/auto-strategy-replicate/{user}/SUMMARY.md` | 用户经验概要 + 条目索引 |
| 派生产物 | `.data/experience/auto-strategy-replicate/{user}/AUDIT_REPORT.md` | 审计报告 (action=audit) |
| 派生产物 | `.data/experience/auto-strategy-replicate/{user}/events/{YYYYMMDD}_{strategy}_{version}.jsonl` | 事件日志 (append-only) |
| 派生产物 | `.data/experience/auto-strategy-replicate/citations.jsonl` | 引用日志 (append-only) |
| 派生产物 | `.data/experience/INDEX.md` | 团队总索引 |

所有脚本路径前缀: `agent/skills/strategy/experience/`.
