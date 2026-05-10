---
name: spec
description: 因子规约工具。将因子想法/研报转化为精确的 SPEC.md 规约文件。触发词：/auto-factor:spec、新因子、SPEC对齐、因子规约
argument-hint: [factor_name]
allowed-tools: [Read, Glob, Grep, Bash, Write, Edit, AskUserQuestion]
# ── 流程编排 (详见 /auto-factor:factor) ──
phase: 1
depends-on: []
produces: ["factor/research/{user}/{name}/SPEC.md"]
next: /auto-factor:align 或 /auto-factor:construct  # 条件路由
skip-allowed: false  # 入口阶段, 不可跳过
---

# /auto-factor:spec — 因子规约 (Phase 1)

> **流程位置**: Phase 1 — 入口 | 下一步: 条件路由（见 §4.4）
> **流程总控**: `/auto-factor:factor` 查看全局流程和因子状态

## 概述

将因子想法、研报、或口头描述转化为精确的 SPEC.md 规约文件。通过苏格拉底式对话（类似量化因子路演），逐步澄清经济逻辑、参数定义、信号构建、回测预期和前视偏差风险。

- **输入**: 研报 PDF / 因子想法描述 / 持仓数据 / 现有代码
- **输出**: `factor/research/{user}/{factor_name}/SPEC.md`

---

## 一、前置准备（SPEC 编写前）

### 1.1 目录定位

SPEC 创建前确认因子作者用户，据此确定目录位置：

**目标路径**: `factor/research/{user}/{factor_name}/SPEC.md`

> 资产类型作为 SPEC header 元数据保留（`> **资产类型**: ...`），不影响目录位置。

**研报入池前置检查（研报复现必须）**:

用户提供研报 PDF 时，SPEC 创建前必须确认该报告已在文献池中：

1. 在 `.data/literature/catalog/manual/index.csv` 中按标题/机构/文件名检索
2. **命中** → 记录 `doc_id`，继续后续步骤
3. **未命中** → 先完成入池再继续：
   - 将 PDF 复制到 `.data/literature/docs/manual/`（命名: `{日期}_{机构}_{领域}_{作者}_{标题}.pdf`）
   - 调用 `PoolManager().add_to_triage(doc_id, source="manual", title=...)` 入 triage 池, 经 review 后 `promote_to_research(doc_id, summary)` 入 research 池
   - 在 `index.csv` 追加记录（补全 author/institution/tags 等元数据）
   - 入池完成后将 `doc_id` 透传到 SPEC header 的 `文献ID` 字段

> **literature 与研究阶段解耦**: 文献池只负责"这篇研报是否在研究队列里 (triage/research/discard 三态)", **不**记录"基于该研报的因子目前处于什么研究阶段 (researching/archived/paused 等)"。research 是否真正发生由 `factor/research/<name>/` 目录的存在性反映, 不在文献池冗余。

### 1.2 因子族检测

SPEC 创建时检查是否属于已有因子族：

1. 读取 `factor/research/_path_index.yaml` 获取全部因子列表
2. 在 `factor/research/` 下 grep SPEC.md 的"作者/机构"字段，匹配同作者或同机构因子
3. 发现同系列 → 读取已有 SPEC 参数、`quant_core/factor/ops/` 共享算子，列出参数对比
4. AskUserQuestion: "检测到同系列 {factors}，共享参数取值为 {对比}，本因子是否沿用？"

**缺失参数处理**:
- 同系列有该参数 → 引用并标注"沿用系列值"
- 同系列也标了"假设" → AskUserQuestion 请用户统一
- **禁止**独立假设不同值

确认后在 SPEC header 标注 `> **因子族**: {family_id}`。

### 1.3 历史经验检索（不可跳过）

每次执行 spec skill 时，必须在编写 SPEC 前检索历史经验库，将相关经验前置注入。

**检索流程**:

1. **提取因子特征**: 从用户输入/研报中提取因子类型、资产类型、关键技术手段、数据源
2. **执行检索**: 引用 `skills/factor/experience/references/retrieval_protocol.md` 中的 Subagent 调用模板，传入 `phase="spec"` + `concern`: 因子特征关键词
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

> **AQH 当前状态**: experience skill 与经验库 `.data/experience/` 尚未迁入 (M2+ 计划)。检索流程在经验库就绪后立即生效。

---

## 二、SPEC 规范（文件格式与内容要求）

### 2.1 标题格式

```markdown
# SPEC — {factor_name}

> **用途**：人与助理在动代码之前对齐逻辑的"合约文件"。
> **因子模式**: 单因子 / 多因子          ← 可选; 一篇研报含多个独立子因子填"多因子"; 省略即单因子
> **资产类型**: 股票 / 商品期货 / 债券 / 可转债 / 基金 / 多资产    ← 按实际填写（指数按底层资产归类）
> **来源类型**: research_replication / matrix_derived  ← research_replication=研报复现; matrix_derived=基于matrix公式直接衍生
> **来源报告**: {报告简称}（{机构}）    ← 研报复现必须; 自研/衍生不需要
> **文献ID**: {doc_id}                 ← 研报复现必须; 从 prompt 参数透传, 用于 literature↔research 双向溯源
> **因子族**: {family_id}              ← 可选; 同机构系列研报标注
```

> **命名规则**: `factor_name` 使用 snake_case（蛇形命名），全小写英文+下划线，如 `relative_pricing_factor`、`crowding_warning`。

#### 子因子命名（多因子模式必填）

当 `因子模式` 为 `多因子` 时，SPEC 必须在正文中**预先列出所有子因子的英文标识符**，以确保归档后 `index.yaml` 的 `children` 字段命名统一。

规则：
1. **在 SPEC 因子定义章节**（通常 §2 或 §3）列出子因子清单表，每项包含 `英文标识 | 中文名 | 类型`
2. 英文标识使用 snake_case，与归档后 `results/factors/{name}/` 的目录名一致
3. 代码中创建子目录时必须使用 SPEC 中定义的标识符，禁止临时起名

示例：
```markdown
> **因子模式**: 多因子

### §2.3 子因子清单

| 标识符 | 中文名 | 类型 | 说明 |
|--------|--------|------|------|
| `chip_distri_pg` | 获利盘比例 | factor | 筹码分布类-PG |
| `chip_distri_tl` | 套牢盘比例 | factor | 筹码分布类-TL |
| `turnover_decomp` | 换手分解因子 | factor | 异质信念类 |
```

> **为什么必须预定义**: 归档后 `index.yaml` 会自动扫描 `results/factors/` 目录生成 `children` 字段。如果代码中的目录名与 SPEC 不一致，会导致 children 标识符无法与 SPEC 对应、Web 前端展示缺少中文名。

### 2.2 必填章节

| SPEC 章节 | 内容 | AI行为 |
|------|------|--------|
| §0 来源 | 报告标题/作者/地址/关键摘录/暂停/废弃状态 | **研报复现必填**; 自研/衍生标注"自研"或"matrix 衍生" |
| §1 经济逻辑 | 市场低效来源, 为何持续, 何时失效 | 追问"为什么", 不接受纯统计描述 |
| §2 参数词汇表 | 精确含义/单位/当前值/约束 | 举反例求证歧义; 追问所有周期参数 |
| §3 信号定义 | 数学公式 + 伪代码 + 时间对齐声明 | 对每个时间操作追问"T时刻能用哪些数据" |
| §4 回测区间与预期 | 起止日期、频率、预期 IC/IR/换手率范围 | **必须确认**, 范围即异常检测基线 |
| §4.3 中间验证锚点 | 原文表格 → 中间产物对齐证据 | **研报复现必填**; 自研/衍生跳过; 详见 §2.6 |
| §5 数据合约 | 每步 input shape → output shape | 用现有数据验证 shape 预期 |
| §6 前视偏差清单 | 逐项列举泄露点 | 基于信号定义自动生成 |

### 2.3 来源章节格式（研报复现，SPEC §0）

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

> **暂停 vs 废弃**：暂停 (paused) 是临时阻塞，条件解除后可恢复；废弃 (abandoned) 是永久终止。同一因子不应同时标两者，abandoned 优先。

> **状态变更规则**:
> - `§5 数据合约` 发现数据缺口无法短期解决 → `暂停推进: 是`
> - 多轮回测仍显著偏离论文且无修复路径 → `是否废弃: 是`
>
> **literature 解耦**: 因子的暂停/废弃状态**只**记录在本 SPEC.md 头部, **不**回写到文献池. 文献池仅追踪研报本身在研究队列中的位置 (triage/research/discard), 与具体因子的研究进度解耦. 若整篇研报判定为"无价值不再追", 则单独调 `PoolManager().discard_from_any(doc_id, reason)` 把研报本身丢进 discard 池.

### 2.4 来源溯源标注（研报复现必须）

SPEC 中每个来自原文的参数值、公式、设计决策都必须标注出处，区分"原文规定"和"实现者补充"。

**标注格式**: `📖` + 页码/章节号。参数表: `📖 p8 §3.1`; 公式后: `（📖 p12 公式(5)）`; 无出处不标注（即为实现者补充）；假设值标 `[假设]`。

**标注范围**: 仅标原文明确给出的内容（参数值、公式、筛选条件、经济逻辑、频率区间），不标实现细节（变量名、框架选择、性能优化）。

```markdown
| `lookback` | 交易日 | 换手率均值窗口 | 20 | >0 | 📖 p8 §3.1 |
| `min_list_days` | 交易日 | 新股最短上市天数 | 180 | >0 | [假设] 原文未指定 |
```

### 2.5 中间验证锚点（研报复现必须）

研报复现要求 SPEC §4.3 嵌入原文表格数值作为中间锚点，在 construct/debug 各 checkpoint 阶段做逐级对齐，避免只在终态回测才发现链路偏差。

**完整规范**: 详见 `skills/factor/spec/references/intermediate_anchors.md` (M2+ 计划补充)。

### 2.6 周期参数引导

因子中的定期维护操作各有独立周期，必须逐一确认：

| 周期类型 | 示例 |
|---------|------|
| 调仓周期 | 每根bar/日度/周度/月度 |
| 品种筛选更新周期 | 月末更新、季度更新 |
| 因子值刷新周期 | 每日滚动/月末快照 |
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
任务: 为因子 {因子名} 做本地数据可用性盘点 (read-only, 不要拉取新数据)。

SPEC 雏形的数据需求:
  - 需求 A: {资产范围 / 字段 / 频率 / 时间范围 / 特殊口径}
  - 需求 B: ...

请对每项需求独立判断:
  (a) 本地 matrix/cache 是否已有可直接消费的数据? 如有, 给出完整访问信息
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

### 3.2 算子术语对齐（强制）

quant_core 维护一组共享算子 (markdown 公式描述, 见 `quant_core/factor/ops/operators/*.md` + `catalog.yaml` 的 semantic_aliases)。SPEC 中每个金融指标必须与算子库语义对齐。

1. 对 SPEC 涉及的每个金融指标，查 `quant_core/factor/ops/catalog.yaml` 的 `semantic_aliases` 找 canonical 算子名
2. **匹配到** → 使用 canonical 算子名（如 `MA / REF / CSRANK / TTM`）; 发现新别名 → SPEC 完成后 `/auto-factor:ops --action alias-update`
3. **未匹配到** → SPEC 中正常定义指标; 完成后 `/auto-factor:ops --action operator-add` 提议新算子（产出 `quant_core/factor/ops/operators/<NAME>.md`）
4. **禁止**同一指标使用不同名称

> **算子是公式文档, 不是 API** (P8): agent 看 markdown 公式自己生成 pandas/numpy 代码; 数据飞轮 = 增量描述公式 (`/auto-factor:ops`)

### 3.3 ASK 触发点

以下情况必须 AskUserQuestion：

- 模糊时间概念（"最近的数据"）→ 追问具体时长
- 多种合理实现方式 → 列 2-3 方案比较
- 未提及预期收益范围 → 追问合理 IC/IR/换手率范围
- 数据缺口 → 排除品种还是替代数据
- 逻辑自相矛盾 → 指出矛盾点
- 同系列因子参数冲突 → 列出差异请用户确认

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

**已废弃**: SPEC 写入磁盘后**不再**调 `pm.link_factor()` 把因子状态回写到文献池.

**理由**:
- 文献池 (`.data/literature/pools/*.parquet`) 只记录"研报本身在研究队列里的位置" (triage/research/discard 三态), 与具体因子的研究阶段无关
- 因子是否真正存在由 `factor/research/<name>/` 目录的存在性反映, 不在文献池冗余
- 因子的研究阶段 (researching/standardized/paused/abandoned) 由 SPEC.md 头部 + `factor/research/_path_index.yaml` + `factor/standard/catalog.yaml` 记录, 不污染文献池

**SPEC.md `文献ID` 字段的作用**:
- 仅作为**单向引用** — 因子知道自己源于哪篇研报
- 文献池**不知道**因子存在 — 反向查询走"扫 `factor/research/*/SPEC.md` 的 `文献ID` 字段"

**例外**: 若整篇研报判定为"无价值不再追" (与因子状态独立的判断), 单独调:

```python
from agent.skills.shared.literature.pool_manager import PoolManager
PoolManager().discard_from_any(doc_id, reason="...")
```

把**研报本身**从 triage/research 池移到 discard 池. 这是对**研报**的判断, 不是对**因子**的判断.

### 4.3 确认门控

回检通过后，用户逐项确认：

```
【SPEC 确认请求】
1. 经济逻辑: [总结] ✓/✗
2. 参数语义: [关键参数] ✓/✗
3. 信号定义: [公式摘要] ✓/✗
4. 回测区间: [范围 + 预期 IC/IR] ✓/✗
5. 数据合约: [shape] ✓/✗
6. 前视清单: [N项] ✓/✗
7. 历史经验: [N条匹配, M条内联] ✓/✗
```

### 4.4 确认后路由

- **有研报来源** (`research_replication`) → AskUserQuestion: "先做 `/auto-factor:align --mode spec-only` 对齐，还是直接 `/auto-factor:construct`？"
- **自研** (`research_replication` 但无研报) → 推荐 `/auto-factor:construct`
- **matrix 衍生** (`matrix_derived`) → 推荐直接 `/auto-factor:standard --origin matrix_derived` (简化分支, 跳过 construct/debug/backtest/align 直接落 standard)

---
