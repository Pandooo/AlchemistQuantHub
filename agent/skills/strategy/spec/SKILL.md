---
name: strategy
description: 策略规约工具。将策略想法/研报转化为精确的 SPEC.md 规约文件。触发词：/auto-strategy:spec、新策略、SPEC对齐、策略规约
argument-hint: [strategy_name]
allowed-tools: [Read, Glob, Grep, Bash, Write, Edit, AskUserQuestion]
# ── 流程编排 (详见 /auto-strategy:strategy) ──
phase: 1
depends-on: []
produces: ["strategy/research/{user}/{name}/SPEC.md"]
next: /auto-strategy:align 或 /auto-strategy:construct  # 条件路由
skip-allowed: false  # 入口阶段, 不可跳过
---

# /auto-strategy:spec — 策略规约 (Phase 1)

> **流程位置**: Phase 1 — 入口 | 下一步: 条件路由（见 §4.4）
> **流程总控**: `/auto-strategy:strategy` 查看全局流程和策略状态

## 概述

将策略想法、研报、或口头描述转化为精确的 SPEC.md 规约文件。通过苏格拉底式对话（类似量化策略路演），逐步澄清经济逻辑、参数定义、信号构建、回测预期和前视偏差风险。

- **输入**: 研报 PDF / 策略想法描述 / 持仓数据 / 现有代码
- **输出**: `strategy/research/{user}/{name}/SPEC.md`

---

## 一、前置准备（SPEC 编写前）

### 1.1 目录定位

SPEC 创建前必须确认策略类别，据此确定目录位置：

| 策略类别 | 目录名 |
|----------|--------|
| 因子 | `factor` |
| 择时 | `timing` |
| 工具 | `tool` |
| 因子+择时 | `hybrid` |

**目标路径**: `strategy/research/{user}/{name}/SPEC.md`

> 资产类型仅作为 SPEC header 元数据保留（`> **资产类型**: ...`），不影响目录位置。

**研报入池前置检查（研报复现必须）**:

用户提供研报 PDF 时，SPEC 创建前必须确认该报告已在文献池中：

1. 在 `.data/literature/catalog/manual/index.csv` 中按标题/机构/文件名检索
2. **命中** → 记录 `doc_id`，继续后续步骤
3. **未命中** → 先完成入池再继续：
   - 将 PDF 复制到 `.data/literature/docs/manual/`（命名: `{日期}_{机构}_{领域}_{作者}_{标题}.pdf`）
   - 调用 `PoolManager().add_to_triage(doc_id, source="manual", title=...)` 入 triage 池, 经 review 后 `promote_to_research(doc_id, summary)` 入 research 池
   - 在 `index.csv` 追加记录（补全 author/institution/tags 等元数据）
   - 入池完成后将 `doc_id` 透传到 SPEC header 的 `文献ID` 字段

> **literature 与研究阶段解耦**: 文献池只负责"这篇研报是否在研究队列里 (triage/research/discard 三态)", **不**记录"基于该研报的策略目前处于什么研究阶段 (researching/archived/paused 等)"。research 是否真正发生由 `strategy/research/<name>/` 目录的存在性反映, 不在文献池冗余。

### 1.2 策略族检测

SPEC 创建时检查是否属于已有策略族：

1. 读取 `research/_path_index.yaml` 获取全部策略列表
2. 在同类别目录下 grep SPEC.md 的"作者/机构"字段，匹配同作者或同机构策略
3. 发现同系列 → 读取已有 SPEC 参数、公式 markdown 算子，列出参数对比
4. AskUserQuestion: "检测到同系列 {strategies}，共享参数取值为 {对比}，本策略是否沿用？"

**缺失参数处理**:
- 同系列有该参数 → 引用并标注"沿用系列值"
- 同系列也标了"假设" → AskUserQuestion 请用户统一
- **禁止**独立假设不同值

确认后在 SPEC header 标注 `> **策略族**: {family_id}`。

### 1.3 历史经验检索（不可跳过）

每次执行 strategy skill 时，必须在编写 SPEC 前检索历史经验库，将相关经验前置注入。

**检索流程**:

1. **提取策略特征**: 从用户输入/研报中提取策略类型、资产类型、关键技术手段、数据源
2. **执行检索**: 引用 `agent/skills/strategy/experience/references/retrieval_protocol.md` 中的 Subagent 调用模板，传入 `phase="spec"` + `concern`: 策略特征关键词
3. **审阅结果**: 主进程过滤弱匹配
4. **内联注入**: 将相关经验以 `[历史经验]` 标注注入 SPEC 对应章节:
   - 失败经验 → §6 前视偏差清单
   - 成功经验 → §3 信号定义 / §5 数据合约
   - 理论经验 → §1 经济逻辑

   ```markdown
   > [历史经验] **[PIT面板]** — 基本面因子必须用 merge_asof(direction='backward') 构建 PIT 面板
   > 来源: pit_panel_merge_asof | 类别: 成功经验
   ```

5. **SPEC 末尾汇总**: 追加 `## 历史经验` 汇总表（标签/类别/注入位置/建议）
6. **记录引用**: 调用 `cite_experience.py`; 无匹配时记录检索范围和扫描条数

### 1.4 工具策略识别

检测关键词: "跑不同参数"、"换因子再跑"、"框架"、"工具" → AskUserQuestion 确认。

确认为工具策略时 SPEC 必须包含:
1. 头部标记: `> **策略类别**: 工具`
2. 可变维度（因子集、样本池、窗口等）
3. 固定维度（模型类型、损失函数等）

---

## 二、SPEC 规范（文件格式与内容要求）

### 2.1 标题格式

```markdown
# SPEC — {strategy_name}（{策略类型}）

> **用途**：人与助理在动代码之前对齐逻辑的"合约文件"。
> **策略类别**: 因子 / 择时 / 工具     ← 三选一
> **策略模式**: 多因子 / 多策略          ← 可选; 一篇报告含多个独立因子填"多因子"、含多个独立策略填"多策略"; 省略即单一模式
> **资产类型**: 股票 / 商品期货 / 债券 / 可转债 / 基金 / 多资产    ← 按实际填写（指数按底层资产归类）
> **研究类型**: reproduction          ← 可选, 默认 reproduction; 见 §2.2 取值表
> **来源报告**: {报告简称}（{机构}）    ← 研报复现必须; 自研不需要
> **文献ID**: {doc_id}                 ← 研报复现必须; 从 prompt 参数透传, 用于 literature↔research 双向溯源
> **策略族**: {family_id}              ← 可选; 同机构系列研报标注
```

> **命名规则**: `strategy_name` 使用 snake_case（蛇形命名），全小写英文+下划线，如 `relative_pricing_factor`、`crowding_warning`。

#### 子策略/子因子命名（多因子/多策略模式必填）

当 `策略模式` 为 `多因子` 或 `多策略` 时，SPEC 必须在正文中**预先列出所有子策略的英文标识符**，以确保归档后 `index.yaml` 的 `children` 字段命名统一。

规则：
1. **在 SPEC 因子/策略定义章节**（通常 §2 或 §3）列出子策略清单表，每项包含 `英文标识 | 中文名 | 类型`
2. 英文标识使用 snake_case，与归档后 `results/factors/{name}/` 或 `results/signals/{name}/` 的目录名一致
3. 代码中创建子目录时必须使用 SPEC 中定义的标识符，禁止临时起名

示例（多因子模式）：
```markdown
> **策略模式**: 多因子

### §2.3 因子清单

| 标识符 | 中文名 | 类型 | 说明 |
|--------|--------|------|------|
| `chip_distri_pg` | 获利盘比例 | factor | 筹码分布类-PG |
| `chip_distri_tl` | 套牢盘比例 | factor | 筹码分布类-TL |
| `turnover_decomp` | 换手分解因子 | factor | 异质信念类 |
```

示例（多策略模式）：
```markdown
> **策略模式**: 多策略

### §2.3 策略清单

| 标识符 | 中文名 | 类型 | 说明 |
|--------|--------|------|------|
| `timing_macro` | 宏观择时 | timing | 基于利差信号 |
| `timing_vol` | 波动率择时 | timing | 基于隐含波动率 |
```

> **为什么必须预定义**: 归档后 `index.yaml` 会自动扫描 `results/factors/` 和 `results/signals/` 目录生成 `children` 字段。如果代码中的目录名与 SPEC 不一致，会导致 children 标识符无法与 SPEC 对应、Web 前端展示缺少中文名。

### 2.2 研究类型 (research_type)

研究类型决定该策略归档后的下游用途。写入 SPEC header 后，archive skill 会将其同步到 `strategy/standard/catalog.yaml`，供 auto-product:product-promote 检索时按 role 过滤。

| research_type | 用途 | 下游 product_role | 启动方式 |
|---|---|---|---|
| `reproduction` (默认) | 单一研究报告复现 | `factor` (按需) | 现状, 无需特殊配置 |
| `exploration` | 探索性研究 (无原始报告) | `factor` (按需) | 现状, 无需特殊配置 |
| `fof_research` | FOF 市场研究 → 产出赛道模板 | `track_template` | 阶段 4 主推 |
| `optimizer_research` | 优化器研究 → 产出 cvxpy 替代 | `optimizer` | 阶段 4 主推 |
| `attribution_research` | 归因器研究 | `attribution` | 阶段 4 主推 |
| `risk_research` | 风险评估器 | `risk` | 阶段 4 |
| `monitor_research` | 监控决策器 | `monitor` | 阶段 4 |
| `cost_research` | 交易/冲击成本模型 | `cost_model` | 阶段 4 |
| `seed` | MVP 启动种子 (人工预装) | 多种 | auto-product 阶段 0; 标 `seed_note` 待覆盖 |

**对 archive 的影响**: 默认 reproduction → catalog 写 reproduction; 显式标注 → 直接采用; seed → catalog 显示"MVP 启动种子"。

**与 product-promote 的协作**: product-promote 门槛无 research_type 强制要求，但**强烈推荐**特定角色工具走对应 *_research 类型。

### 2.3 必填章节

| SPEC 章节 | 内容 | AI行为 |
|------|------|--------|
| §0 来源 | 报告标题/作者/地址/关键摘录/暂停/废弃状态 | **研报复现必填**; 自研标注"自研" |
| §1 经济逻辑 | 市场低效来源, 为何持续, 何时失效 | 追问"为什么", 不接受纯统计描述 |
| §2 参数词汇表 | 精确含义/单位/当前值/约束 | 举反例求证歧义; 追问所有周期参数 |
| §3 信号定义 | 数学公式 + 伪代码 + 时间对齐声明 | 对每个时间操作追问"T时刻能用哪些数据" |
| §4 回测区间与预期 | 起止日期、频率、预期指标范围 | **必须确认**, 范围即异常检测基线 |
| §4.3 中间验证锚点 | 原文表格 → 中间产物对齐证据 | **研报复现必填**; 自研跳过; 详见 §2.6 |
| §5 数据合约 | 每步 input shape → output shape | 用现有数据验证 shape 预期 |
| §6 前视偏差清单 | 逐项列举泄露点 | 基于信号定义自动生成 |

### 2.4 来源章节格式（研报复现，SPEC §0）

```markdown
## 来源
- **报告标题**: {title}
- **中文名**: {中文简称}     ← 用于显示和检索的中文标签
- **文献ID**: {doc_id}     ← 从 prompt 参数透传
- **作者/机构**: {author}
- **地址**: {PDF/URL}
- **复现起止时间**: {YYYY-MM-DD} ~ {YYYY-MM-DD}
- **关键章节摘录**:
  - 第X页 (§N): {摘录}
  - 第Y页 (表M): {摘录}
- **暂停推进**: 否          ← 是/否; 数据不足等导致无法继续时标"是"
- **暂停原因**: —           ← 暂停时必须写明具体原因
- **是否废弃**: 否          ← 可选字段; 研究已终止且不会恢复时标"是"
- **废弃原因**: —           ← 废弃时必须写明具体原因
```

> **暂停 vs 废弃**：暂停 (paused) 是临时阻塞，条件解除后可恢复；废弃 (abandoned) 是永久终止。同一策略不应同时标两者，abandoned 优先。

> **状态变更规则**:
> - `§5 数据合约` 发现数据缺口无法短期解决 → `暂停推进: 是`
> - 多轮回测仍显著偏离论文且无修复路径 → `是否废弃: 是`
>
> **literature 解耦**: 策略的暂停/废弃状态**只**记录在本 SPEC.md 头部, **不**回写到文献池. 文献池仅追踪研报本身在研究队列中的位置 (triage/research/discard), 与具体策略的研究进度解耦. 若整篇研报判定为"无价值不再追", 则单独调 `PoolManager().discard_from_any(doc_id, reason)` 把研报本身丢进 discard 池.

### 2.5 来源溯源标注（研报复现必须）

SPEC 中每个来自原文的参数值、公式、设计决策都必须标注出处，区分"原文规定"和"实现者补充"。

**标注格式**: `📖` + 页码/章节号。参数表: `📖 p8 §3.1`; 公式后: `（📖 p12 公式(5)）`; 无出处不标注（即为实现者补充）；假设值标 `[假设]`。

**标注范围**: 仅标原文明确给出的内容（参数值、公式、筛选条件、经济逻辑、频率区间），不标实现细节（变量名、框架选择、性能优化）。

```markdown
| `lookback` | 交易日 | 换手率均值窗口 | 20 | >0 | 📖 p8 §3.1 |
| `min_list_days` | 交易日 | 新股最短上市天数 | 180 | >0 | [假设] 原文未指定 |
```

### 2.6 中间验证锚点（研报复现必须）

研报复现要求 SPEC §4.3 嵌入原文表格数值作为中间锚点，在 construct/debug 各 checkpoint 阶段做逐级对齐，避免只在终态回测才发现链路偏差。

**完整规范**: 详见 `agent/skills/strategy/spec/references/intermediate_anchors.md`。

### 2.7 周期参数引导

策略中的定期维护操作各有独立周期，必须逐一确认：

| 周期类型 | 示例 |
|---------|------|
| 调仓周期 | 每根bar/日度/周度/月度 |
| 品种筛选更新周期 | 月末更新、季度更新 |
| 波动率/风险参数更新周期 | 每日滚动/月末快照 |
| 资金再平衡周期 | 与调仓同步/独立月度 |

原文/用户未说明更新周期 → 必须 AskUserQuestion 追问。不同周期间的时序关系也需明确。

---

## 三、对话引导（编写过程中）

### 3.1 数据缓存优先

讨论数据需求时优先匹配本地缓存。**数据结构随管线迭代频繁变化**——主 agent 不得预设任何数据源列表、路径结构、字段名、分区方式或源间分工假设。

**默认路径 — 主 agent 直接调 quant_core.data 工具盘点** (适合单字段 / 少量需求):

```python
from quant_core.data.adapter import MatrixCatalog
from quant_core.data.field_registry import get_data_field_spec
cat = MatrixCatalog()
matrices = cat.get_by_field("close")    # 字段反查
```

**可选: 委派 auto-data-ops subagent 做 read-only 盘点** (Agent 工具, `subagent_type="auto-data-ops"`)
**仅在 SPEC §5 数据需求 ≥ 6 项 / 多源混合 / 上下文压力大时使用**. subagent **只做盘点不做执行** — fetch / matrix-build 等执行任务由主 agent 自己干.

调用模板 (不要贴实际路径示例, 避免锚定偏差):

```
任务: 为策略 {策略名} 做本地数据可用性盘点 (read-only, 不要拉取新数据)。

SPEC 雏形的数据需求:
  - 需求 A: {资产范围 / 字段 / 频率 / 时间范围 / 特殊口径}
  - 需求 B: ...

请对每项需求独立判断:
  (a) 本地缓存是否已有可直接消费的数据? 如有, 给出完整访问信息
  (b) 若缺失或仅部分覆盖, 说明缺什么, 并给出建议补充源

返回精简清单: 每项 HIT / PARTIAL / MISS + 可操作下一步。
禁止 Write/Edit; 若需验证覆盖范围可读取 parquet 元信息但不要 pandas 加载全量。
```

**主 agent 对返回的消化**:

1. **HIT** → 将完整访问信息原样写入 SPEC §5 数据合约
2. **PARTIAL** → SPEC §5 记录现状 + 建议补充源，AskUserQuestion 确认方案
3. **MISS** → AskUserQuestion: 选建议源 / 其他源 / 替代口径 / 跳过 / 暂停 SPEC
4. 用户选定 → 路由到 `/auto-data:{源}` 落数据 → 重新委派 subagent 复验

> **禁止预设硬编码**: 主 agent 不要在 AskUser 选项里列固定源名、路径示例或推断源间分工。由 subagent 动态给出。

**已知限制维护**: subagent 反馈某数据集缺预期字段/频率 → 在对应数据集 README "已知限制"章节追加一行。

### 3.2 公式术语对齐（强制）

1. 对 SPEC 涉及的每个金融指标，运行 `python skills/quant_core/factor/ops/scripts/formula_lookup.py "{指标名}"`
2. **匹配到** → 使用 canonical 名; 发现新别名 → SPEC 完成后 `/auto-factor:ops --action formula-update`
3. **未匹配到** → SPEC 中正常定义; 完成后 `/auto-factor:ops --action formula-add`
4. **禁止**同一指标使用不同名称

### 3.3 ASK 触发点

以下情况必须 AskUserQuestion：

- 模糊时间概念（"最近的数据"）→ 追问具体时长
- 多种合理实现方式 → 列 2-3 方案比较
- 未提及预期收益范围 → 追问合理 Calmar/Sharpe 范围
- 数据缺口 → 排除品种还是替代数据
- 逻辑自相矛盾 → 指出矛盾点
- 同系列策略参数冲突 → 列出差异请用户确认

---

## 四、完稿流程（SPEC 初稿完成后）

### 4.1 强制回检（不可跳过）

SPEC 初稿完成后，生成确认摘要之前：

1. 重新通读原始来源
2. 逐章对照：参数值、公式、筛选条件、执行价格、周期时序
3. 来源溯源检查（研报复现）：📖 标注是否完整、[假设] 是否标记
4. 遗漏 → 直接补充; 模糊 → AskUserQuestion
5. **历史经验交叉检查**: 对照 §1.3 检索到的历史经验，确认 SPEC 中是否已采纳相关建议；遗漏的经验建议在此补充

```
【SPEC 回检报告】
✅ 已覆盖：[关键点]
⚠️ 新补充：[回检中补充的内容]
❓ 待确认：[需用户澄清的点]
```

### 4.2 文献池与研究阶段解耦 (不再有文献回写)

**已废弃**: SPEC 写入磁盘后**不再**调 `pm.link_strategy()` 把策略状态回写到文献池.

**理由**:
- 文献池 (`.data/literature/pools/*.parquet`) 只记录"研报本身在研究队列里的位置" (triage/research/discard 三态), 与具体策略的研究阶段无关
- 策略是否真正存在由 `strategy/research/<name>/` 目录的存在性反映, 不在文献池冗余
- 策略的研究阶段 (researching/standardized/paused/abandoned) 由 SPEC.md 头部 + `strategy/research/_path_index.yaml` + `strategy/standard/catalog.yaml` 记录, 不污染文献池

**SPEC.md `文献ID` 字段的作用**:
- 仅作为**单向引用** — 策略知道自己源于哪篇研报
- 文献池**不知道**策略存在 — 反向查询走"扫 `strategy/research/*/SPEC.md` 的 `文献ID` 字段"

**例外**: 若整篇研报判定为"无价值不再追" (与策略状态独立的判断), 单独调:

```python
from agent.skills.shared.literature.pool_manager import PoolManager
PoolManager().discard_from_any(doc_id, reason="...")
```

把**研报本身**从 triage/research 池移到 discard 池. 这是对**研报**的判断, 不是对**策略**的判断.

### 4.3 确认门控

回检通过后，用户逐项确认：

```
【SPEC 确认请求】
1. 经济逻辑: [总结] ✓/✗
2. 参数语义: [关键参数] ✓/✗
3. 信号定义: [公式摘要] ✓/✗
4. 回测区间: [范围 + 预期] ✓/✗
5. 数据合约: [shape] ✓/✗
6. 前视清单: [N项] ✓/✗
7. 历史经验: [N条匹配, M条内联] ✓/✗
```

### 4.4 确认后路由

- **有研报来源** → AskUserQuestion: "先做 `/auto-strategy:align --mode spec-only` 对齐，还是直接 `/auto-strategy:construct`？"
- **自研** → 推荐 `/auto-strategy:construct`

---
