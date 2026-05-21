---
name: spec
description: 因子规约工具。将因子想法/研报转化为精确的 SPEC.md 规约文件。触发词：/auto-factor:spec、新因子、SPEC对齐、因子规约
argument-hint: [factor_name]
allowed-tools: [Read, Glob, Grep, Bash, Write, Edit, AskUserQuestion, Agent]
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

## §0 SPEC.md 与 quant_core.factor 的强对齐 (本 skill 设计基础)

SPEC.md 是 factor.py 的"合约文件" — **它的每个字段最终落地到 `quant_core.factor` 提供的某个 API**, 不是自由作文. 对齐关系如下:

| SPEC 字段 | quant_core.factor 落点 | 校验脚本 |
|---|---|---|
| §2.1 header **factor_code / factor_name / author / version / category / market / frequency / description** | `BaseFactor.{factor_code/factor_name/...}` 8 个 class 字段 (`base.py`) | `validate_spec.py` 结构校验 + `validate_factor()` 代码校验 |
| §2.6 周期参数 `BaseFactor.frequency` | `execute_factor` 内部 `_filter_rebal_dates` 自动过滤调仓日 (`execute.py`) | quant_core 内置 |
| §2.10 mask 声明 (ST/停牌/涨跌停过滤) | `BaseFactor.masks = (Mask(field, rule, value, applies_to), ...)` (`base.py`); `execute_factor` 在 calc 前自动注入 (`execute.py`) | `validate_spec.py` matrix 引用存在性 + align skill 比对 SPEC ↔ factor.py |
| §5 数据合约的字段名 + matrix 名 | `Dependency(field, window)` (`base.py`) + `MatrixAdapter.get_matrix(matrix_name)` (`data.adapter`) | `validate_spec.py` matrix 引用存在性 |
| §3 信号定义的公式 | `Factor.calc(self, data)` 或 `calc(self, data, *, data_meta=None)` 实现 (签名由 `validators._validate_class` 检查; `data_meta` 含 `FieldMeta` resample 元信息) | `validate_factor()` |
| §4 回测区间 + 预期 IC/IR/年化 | `FactorRunner.run(start, end, horizons, n_groups)` (`runner.py`) → `FactorResult` | `spec_diff.py` 与实测对比 |
| §4.3 中间锚点 | `FactorResult.{ic, ir, groups, metrics}` 字段值 | **`align/scripts/spec_diff.py` 区间判定 (仅 align(full), construct 不验)** |
| §6 前视清单 | `BaseFactor.calc` 内部 + `Dependency.window` lookback anchor 保证 | `validate_factor()` 代码合规 (AST 扫 .shift 负数 / bfill / merge) + backtest 业务嗅探 (单调性 / 极端 IC/Sharpe SUSPECT) |
| factor.py 加载 | `load_factor_class(file_path)` (`registry.py`) | scaffold.py / run_checkpoints.py / spec_diff.py 入口 |
| 因子发现 (research + standard) | `FactorRegistry().discover()` (`registry.py`) — research 走动态扫盘, standard 走 `factor/standard/catalog.yaml` | spec §1.2 因子族检测 + standard skill rebuild_catalog |
| factor.py 模板 | `DEFAULT_TEMPLATE / render_default_template` (`templates.py`) | scaffold.py 渲染 |

**铁律**: SPEC 写完 ≠ 写完, 必须能通过 `validate_spec.py` (SPEC 文档合规) + `validate_factor.py` 风格的 quant_core 代码合规, 后续 scaffold 渲染的 factor.py 才合规.

---

## §1 前置准备 (SPEC 编写前)

### §1.1 目录定位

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

### §1.2 因子族检测 (走 FactorRegistry 动态发现)

SPEC 创建时检查是否属于已有因子族, **走 `quant_core.factor.FactorRegistry` 动态发现**, 不依赖手工维护的 `_path_index.yaml`:

```python
from quant_core.factor import FactorRegistry

reg = FactorRegistry()
reg.discover(refresh=True)  # 扫 factor/research/ + factor/standard/
existing = reg.list_factors()  # 返 [FactorEntry(factor_code, factor_name, category, source, user, path, factor_cls), ...]
```

**步骤**:
1. 从 `existing` 按 source=research / standard 分类
2. 按 SPEC §0 来源报告的"机构"字段 + `existing[i].path` 下 SPEC.md 的"作者/机构"字段, 匹配同作者/同机构因子
3. 发现同系列 → 读对应 `existing[i].path` 的 SPEC 参数 + `quant_core/factor/ops/` 共享算子, 列出参数对比
4. AskUserQuestion: "检测到同系列 {factors}, 共享参数取值为 {对比}, 本因子是否沿用?"

**缺失参数处理**:
- 同系列有该参数 → 引用并标注"沿用系列值"
- 同系列也标了"假设" → AskUserQuestion 请用户统一
- **禁止**独立假设不同值

确认后在 SPEC header 标注 `> **因子族**: {family_id}`。

> **派生索引维护**: `factor/standard/catalog.yaml` 由 `FactorRegistry.rebuild_catalog()` 自动维护 (在 standard skill 完稿时调用). research 因子**无独立索引文件** — `_path_index.yaml` 范式已废弃, 走 `FactorRegistry.discover()` 动态扫盘.

### §1.3 框架选择 — 不可跳过

SPEC 编写前, 必须判定因子的**架构路径**, 此判定决定 SPEC 结构 (是否需要 §2.7 + §2.8).

**步骤**:

1. **画计算拓扑**: 从用户输入/研报中提取 `输入数据 → [中间产物] → 终端产物` 的计算图 (文字描述即可)
2. **判定框架**: 基于计算图, 对照三种 origin 的设计初衷:

| origin | 设计初衷 | 适用 |
|---|---|---|
| `research_replication` | **终端因子** — 研报核心结论, 独立具备研究评估价值 | 单阶段 calc() 内完成; 或中间结果不需要独立追溯/复用 |
| `matrix_derived` | **中间因子** — 为终端因子服务, 独立可追溯/可复用/可测试 | 满足三条: 角色=中间过程 + 本质=宽表因子化 + 目标=非独立研究终点 (详见 §2.8) |
| `self_built` | **自研因子** — 无研报对照 | 用户自研 |

3. **确认**: 计算图仅 1 层或中间结果是临时变量 → 记录 `single_stage`, 跳到 §1.4. 计算图 ≥2 层且中间产物满足 matrix_derived 三条件 → AskUserQuestion 确认 `multi_stage` (需 §2.7 + §2.8)
4. **记录到 SPEC header**: `架构路径: single_stage / multi_stage` + `架构依据: {拓扑描述}`

> multi_stage 决策影响: §1.4 经验检索 concern 增加 `matrix_derived`; §2.7/§2.8 必填; §3 信号分层描述; §5 数据合约分层引用 factor_code.
>
> 历史教训: hf_tech_factor r1 — 按研报线性叙事写 single-stage SPEC, construct 才发现应为 multi_stage, 导致 SPEC 全面重写.

### §1.4 历史经验检索（不可跳过）

每次执行 spec skill 时，必须在编写 SPEC 前检索历史经验库，将相关经验前置注入。

**检索流程**:

1. **提取因子特征**: 从用户输入/研报中提取因子类型、资产类型、关键技术手段、数据源
2. **执行检索**: 按 `agent/skills/factor/experience/references/retrieval_protocol.md` 检索协议，调 `quant_core.experience.ExperienceRetriever.retrieve(user, phase="spec", concern=...)`, concern 含因子特征关键词 **+ §1.3 架构路径关键词** (multi_stage 时加 `matrix_derived architecture` / `multi_stage` / `框架选择`)
3. **审阅结果**: 主进程过滤弱匹配
4. **内联注入**: 将相关经验以 `[历史经验]` 标注注入 SPEC 对应章节:
   - 失败经验 → §6 前视偏差清单
   - 成功经验 → §3 信号定义 / §5 数据合约
   - 理论经验 → §1 经济逻辑

5. **SPEC 末尾汇总**: 追加 `## 历史经验` 汇总表（标签/类别/注入位置/建议）
6. **记录引用**: 调用 `cite_experience.py`; 无匹配时记录检索范围和扫描条数

### §1.5 配套工具

| 工具 | 用途 | 用法 |
|------|------|------|
| `scripts/validate_spec.py` | 结构合规校验 (必填章节齐 + BaseFactor 8 字段齐 + 📖/[假设] 标注规范 + §4.3 锚点存在性 + 来源类型一致性 + 数据合约引用 matrix 校验) — 不验数值, 仅验结构 | `.venv/bin/python3 agent/skills/factor/spec/scripts/validate_spec.py factor/research/{user}/{name}/SPEC.md` |
| `scripts/post_spec_check.py` | §4.1 强制回检 (8 类深度内容检查: 摘录页码 + 参数跨章节一致 + 预期数值范围 + 锚点页码 + 数据合约/信号一致 + 前视清单覆盖 + 暂停/废弃一致 + §5 字段语义 Task C 验证) | `.venv/bin/python3 agent/skills/factor/spec/scripts/post_spec_check.py factor/research/{user}/{name}/SPEC.md` |

> 退出码: 0=PASS / 1=路径错 / 2=FAIL / 3=PASS_WITH_WARN. `--strict` 模式 WARN 也算失败.

### §1.6 ★ 数据子助理 (auto-data-ops) 委派 — Task A 盘点 + Task C 语义验证

讨论数据需求时优先匹配本地缓存. **数据结构随管线迭代频繁变化** — 主 agent 不得预设数据源列表 / 路径结构 / 字段名 / 分区方式. 委派 auto-data-ops subagent 现场探索 (Read-only).

**默认路径**: 单字段 / 少量需求, 主 agent 直接调 `quant_core.data.adapter.MatrixCatalog.get_by_field(...)` 现场查, 不委派.

**委派 auto-data-ops** 两种任务:

| 任务 | 触发 | 子任务输入 | 返回 |
|---|---|---|---|
| **Task A 数据可用性盘点** | SPEC §5 数据需求 ≥ 6 项 / 多源混合 / 上下文压力大 | 需求清单 (资产/字段/频率/区间/口径) | 每项 HIT / PARTIAL / MISS + 补齐源建议 |
| **Task C 字段语义 sample 验证** ⭐ | SPEC §5 含切片字段 (e.g. `con_year=base` / `standard=9` / `enddate.month=12`) **或** 切换数据源 (Wind→gogoal 类) | (matrix_name + SPEC §3 描述 + 1-2 个 sample) | 对每个 sample: matrix 值 / raw 同条件全行 / 切片推断 / 语义判定 ✅⚠️❌ |

**调用模板** — 用 Agent 工具 + `subagent_type="auto-data-ops"`, 描述任务类型 (A 或 C) + 输入. **不要在 AskUser 选项里列固定源名/路径示例**, 由 subagent 动态给出.

**主 agent 消化**:
- Task A: HIT → 写入 SPEC §5; PARTIAL → AskUser 确认补齐; MISS → AskUser 选源 → `/auto-data:{源}` 落数据 → 复验
- Task C: ✅ → SPEC §5 末尾追加"语义验证记录"; ⚠️/❌ → AskUser: 改 SPEC §3 描述 vs 重 build matrix

**Task C 价值**: 若 spec 阶段委派 Task C 抽 1 个 (stock, date) 样本对照字段语义, 可提前发现字段含义误读 (如 FY0/FY1 混淆、滚动窗口不一致), 避免到 construct/backtest 才暴露.

**已知限制维护**: subagent 反馈某数据集缺预期字段/频率 → 在对应数据集 README "已知限制"章节追加一行.

---

## §2 SPEC 文件规范 (文件格式与内容要求)

### §2.1 标题格式 (与 BaseFactor 注册字段一一对应)

SPEC header 必填 8 字段, 与 `quant_core.factor.BaseFactor` 子类的 8 个 class 字段 (factor_code / factor_name / author / version / category / market / frequency / description) **强制一一对应**. construct skill `scaffold.py` 直接从 header 提取生成 factor.py, 零手工翻译.

**模板**: `templates/spec_header.md` — 含完整 markdown 块 + 命名规则 + 单/多因子模式说明.

### §2.2 必填章节

| SPEC 章节 | 内容 | AI行为 |
|------|------|--------|
| §0 来源 | 报告标题/作者/地址/关键摘录/暂停/废弃状态 | **研报复现必填**; 自研/衍生标注"自研"或"matrix 衍生" |
| §1 经济逻辑 | 市场低效来源, 为何持续, 何时失效 | 追问"为什么", 不接受纯统计描述 |
| §2 参数词汇表 | 精确含义/单位/当前值/约束 | 举反例求证歧义; 追问所有周期参数 |
| §3 信号定义 | 数学公式 + 伪代码 + 时间对齐声明 | 对每个时间操作追问"T时刻能用哪些数据" |
| §4 回测区间与预期 | 起止日期、频率、预期 IC/IR/换手率范围 | **必须确认**, 范围即异常检测基线 |
| §4.3 中间验证锚点 | 原文表格 → 中间产物对齐证据 | **研报复现必填**; 自研/衍生跳过; 详见 §2.6 |
| §5 数据合约 | 每步 input shape → output shape | 用现有数据验证 shape 预期 |
| §2.10 数据过滤 mask (可选) | ST/停牌/涨跌停等过滤声明 (mask 字段 + rule + applies_to) | **可选**, 落 `BaseFactor.masks`; 详见 §2.10 |
| §6 前视偏差清单 | 逐项列举泄露点 | 基于信号定义自动生成 |

### §2.3 来源章节格式 (研报复现, SPEC §0)

研报复现因子 SPEC.md 必填 `## 来源` 章节 (报告标题 / 文献 ID / 作者 / 地址 / 复现起止 / 关键摘录 / 暂停 / 废弃状态). 自研 / matrix_derived 因子标注 "自研" 或 "matrix 衍生" 即可.

**模板**: `templates/source_block.md` — 含完整 markdown 块 + 暂停/废弃语义 + literature 解耦说明.

**状态变更触发**:
- `§5 数据合约` 发现数据缺口无法短期解决 → `暂停推进: 是`
- 多轮回测仍显著偏离论文且无修复路径 → `是否废弃: 是`

### §2.4 来源溯源标注（研报复现必须）

SPEC 中每个来自原文的参数值、公式、设计决策都必须标注出处，区分"原文规定"和"实现者补充"。

**标注格式**: `📖` + 页码/章节号。参数表: `📖 p8 §3.1`; 公式后: `（📖 p12 公式(5)）`; 无出处不标注（即为实现者补充）；假设值标 `[假设]`。

**标注范围**: 仅标原文明确给出的内容（参数值、公式、筛选条件、经济逻辑、频率区间），不标实现细节（变量名、框架选择、性能优化）。

```markdown
| `lookback` | 交易日 | 换手率均值窗口 | 20 | >0 | 📖 p8 §3.1 |
| `min_list_days` | 交易日 | 新股最短上市天数 | 180 | >0 | [假设] 原文未指定 |
```

### §2.5 中间验证锚点（研报复现必须）

研报复现要求 SPEC §4.3 嵌入原文表格数值作为中间锚点 (e.g. 单期回归 β / R² / 系数 t 值), 作为终态回测之外的多层验证证据.

**★ 锚点验证阶段归属** (本次约束):
- ❌ spec / construct skill **不验**锚点数值 (construct 仅验代码可跑通 + FactorResult 结构合规)
- ✅ align(full) skill **统一对账**锚点 — 走 `agent/skills/factor/align/scripts/spec_diff.py` 跑 FactorRunner 后与 SPEC §4.3 + §4 预期区间一并对比

**为什么**: construct 不对结果数值负责. 若锚点在 construct 阶段就 stop, 会因数据源差异 / 实现细节差异等非代码 bug 反复 abort. align(full) 一次性归因 (`[DATA]` / `[IMPLICIT]` / `[CODE]` 等), 是数值偏离的唯一仲裁点.

**完整规范**: 详见 `skills/factor/spec/references/intermediate_anchors.md` (后续补充)。

### §2.6 周期参数引导 (与 BaseFactor.frequency 互补)

`BaseFactor.frequency` (§2.1 header) 只覆盖 **因子值刷新周期** (D/W/M/Q/Y, quant_core.factor.execute_factor 据此过滤调仓日). 其他三个周期需在 SPEC §2 参数表中单独列出 (BaseFactor 不直接支持, 由 backtest/strategy 阶段消费):

| 周期类型 | 归属 | 示例 |
|---------|------|------|
| **因子值刷新周期** | `BaseFactor.frequency` (header 字段) | `D`/`W`/`M`/`Q`/`Y` — runner 自动 filter |
| 调仓周期 | SPEC §2 参数 `rebal_period` | 每根 bar / 日度 / 周度 / 月度 — backtest skill 消费 |
| 品种筛选更新周期 | SPEC §2 参数 `universe_refresh` | 月末更新 / 季度更新 — strategy skill 消费 |
| 资金再平衡周期 | SPEC §2 参数 `cash_rebalance` | 与调仓同步 / 独立月度 — strategy skill 消费 |

**规则**:
- 因子值刷新周期 = 调仓周期 (最常见) → header `frequency=M` + 参数表 `rebal_period=月度` 一致填写
- 因子值刷新 ≠ 调仓 (如周度刷新月度调仓) → 二者独立填写, 在 §3 信号定义中明确时序对齐
- 原文/用户未说明任一周期 → 必须 AskUserQuestion 追问 (不同周期间的时序关系也需明确)

---

### §2.7 多因子声明 (条件触发, 多因子模式必填)

**触发**: 单 factor.py 内含 ≥ 2 个 Factor 类 (e.g. 一篇研报多子因子 / 对照实验 / 参数化变体).

**模板**: `templates/multi_factor_declaration.md`. 触发时复制模板到 SPEC §2.7 + 填写每个 Factor 类的 (类名 / factor_code / factor_name / category / frequency / description).

**核心约束** (详见模板):
- 主类必须命名为 `Factor` (与 header 8 字段对应)
- 各 Factor 共享 author / market, factor_code 全局唯一

### §2.8 matrix-derived 因子声明 (条件触发)

> **框架选择在 §1.3 完成**。本节仅指导如何编写 matrix_derived 声明内容 — 不是决策点。如果 §1.3 判定为 `multi_stage`, 本节必填。

**matrix_derived 因子判定规则** (三条同时满足, §1.3 引用):

1. **角色**: 是被**终端因子** (research_replication / self_built) 引用的**中间数据处理过程**, 不是流程末端的最终产物
2. **本质**: 对一批**宽表数据**做**因子化** (横截面降维打分), 输出 (date × symbol) 单一指标矩阵; 数据源限于 `.data/matrix/` 或 `.data/cache/` 中正常维护的宽表
3. **目标**: 不是研报核心结论或人工期望构建的最终产物 — 单独评估时不构成独立研究目标 (e.g. "中性化版本" / "winsorize 截面" / "高频日聚合 indicator" 是 matrix_derived; "复现这个研报因子" 不是, 即便实现上有变形也归 research_replication)

**典型场景**:
- 中性化 (raw factor + industry + log_mv → OLS 残差)
- 截面 winsorize ±3σ
- 多 raw matrix 加权聚合 (e.g. 1min OHLCV → daily 高频指标)
- 历史指标多窗口聚合 (e.g. 衰减加权)

**反例 (不是 matrix_derived)**:
- 研报核心因子复现 → `research_replication` (即便依赖多个 matrix)
- 自研创新因子 → `self_built`
- 任何作为终端产物用于回测/策略评估的因子, 即便公式形态简单

**触发**: 任一 Factor 类 `origin = "matrix_derived"`, 或 research_replication 主因子的 Dependency 引用其他 factor_code.

**模板**: `templates/matrix_derived_declaration.md`. 触发时复制模板到 SPEC §2.8 + 列出:
- §2.8.1 因子组清单 (组名 / 因子数 / 类型 / 上游依赖 / 下游消费方)
- §2.8.2 因子明细 (每个含 factor_code / 公式 / 依赖 / frequency / 下游消费方 / 锚点值 optional)
- §2.8.3 容忍度声明 (optional, 默认 matrix_derived IC ±2% / IR ±0.5)

**强制回检** (`validate_spec.py:check_matrix_derived_declaration`):
- factor.py 中存在 `origin = "matrix_derived"` 的 Factor 类 → 强制 SPEC 必须有 §2.8
- §2.8 列出的 matrix_derived factor_code 必须在 factor.py 中实际存在
- 锚点值字段 optional — 原文有则录, 没有则空

**与下游 skill 的关系**:
- backtest: FactorRunner 自动按 Dependency 拓扑排序, matrix_derived 上游先跑, score 落 `rounds/r[N]/factors/<FC>/`
- align: §3.1 锚点对账兼容 matrix_derived, 容忍度差异化 (research_replication 严格 / matrix_derived 宽松)
- standard: matrix_derived 可走简化标准化路径, 入库后同样拆散为独立 `<cat>/<factor_code_lower>/` 目录

### §2.9 数据源切换对照表 (条件触发, research_replication + 切换源时必填)

**触发**: SPEC 来源类型 = `research_replication` 且实际数据源 ≠ 原研报数据源 (单数据源同源复现无需本段).

**模板**: `templates/data_source_switch.md`. 触发时复制模板到 SPEC §5 子段 + 填写 (原字段 / 实际字段 / 语义差异 / 影响评估).

**为什么必填**: 数据源差异是 align 阶段差距归因最大变量, 提前列差异避免 backtest/align 时从头猜.

### §2.10 数据过滤 mask 声明 (条件触发, ST/停牌/涨跌停等过滤时必填)

**触发**: 因子作者或原文要求在计算前过滤 ST / 停牌 / 涨跌停 / 一字板 / 流动性下限等异常状态.

**与 §5 数据合约的关系**: §5 描述"需要哪些 dep 数据进 calc"; §2.10 描述"哪些 (date, symbol) 进入计算前要 NaN 化". mask 数据本身也是 matrix, 但**不**进 calc data dict — 仅作过滤器.

**SPEC 写法**: 在 SPEC §2.10 列出每条 mask 声明:

```markdown
### §2.10 数据过滤 mask 声明

| mask 名 | 用途 | matrix 字段 | rule | value | applies_to | 备注 |
|---|---|---|---|---|---|---|
| st_excl | 剔除 ST/退市 | `gild_cn_eq_stock_st_flag` | `eq` | `1` | `()` 全局 | OTV → 日历 ffill |
| suspend | 剔除停牌 | `ricequant_cn_eq_stock_suspended_1d` | `eq` | `1` | `()` 全局 | 日频 dense |
| limit_up_yz | 剔除涨停一字板 | (callable rule) | callable | — | `("close",)` | high==low & close==up_limit |
```

**落地映射** (写到 factor.py):

```python
masks = (
    Mask(field="gild_cn_eq_stock_st_flag", rule="eq", value=1, name="st_excl"),
    Mask(field="ricequant_cn_eq_stock_suspended_1d", rule="eq", value=1, name="suspend"),
)
```

**rule 取值**: `eq` / `ne` / `gt` / `lt` / `ge` / `le` / `isin` / `notna` / `isna` / `Callable[[DataFrame], DataFrame]`.

**applies_to 语义**: `()` 默认全局 (对所有 Dependency 字段生效, intraday_1min dep 当前版本跳过); `("close",)` 仅 mask 指定字段.

**为什么独立列出**: (1) SPEC 直读看得到过滤策略, 不用钻代码; (2) align skill 可直接比对 SPEC §2.10 ↔ factor.py `BaseFactor.masks` 一致; (3) 数据缺口时 (mask matrix 未 build) 早预警, 不到 construct 才报错.

**与 PostProcess 的区分**: mask 是 calc **输入**二维数据的"行/位置过滤器"; post_processing 是 calc **输出**截面的"分布调整器" (winsorize/neutralize/standardize). 两者职责正交, 都在 §3 信号定义之外独立声明.

**常用 mask matrix 现状** (factor/README.md 同步维护):

| mask 类型 | matrix 字段 | 当前状态 |
|---|---|---|
| ST | `gild_cn_eq_stock_st_flag` | **缺**, 需 `/auto-data:matrix-build` 由 raw/gild/cn_eq_stock_st build |
| 停牌 | `ricequant_cn_eq_stock_suspended_1d` | **缺**, 需 build (raw 有) |
| 跌停价 | `gild_cn_eq_stock_price_limit_down_limit` | ✅ 已就绪 |
| 涨停价 | `gild_cn_eq_stock_price_limit_up_limit` | **缺**, 需 build (raw 有 up_limit 字段) |

数据缺口不阻塞 SPEC 撰写, 但在 construct 阶段会因 `Dependency`/`Mask` 字段 dry-load 失败暴露 — SPEC §2.10 提前列出可让用户/agent 一次性把数据缺口补齐.

## §3 对话引导 (SPEC 编写过程中)

### §3.1 代码方向 vs 库默认 显式声明 (强制)

SPEC §3 信号定义中, 凡涉及 "排序方向 / 分组顺序 / 取负号 / 反向操作", **必须显式声明与 pandas/numpy 库默认的关系**, 避免代码踩坑.

| 场景 | SPEC 默认描述 | pandas/numpy 默认 | 必须显式声明 |
|---|---|---|---|
| 分组 (`pd.qcut`) | "组 0 = 因子最大 (多头)" | 升序 (组 0 = 最小) | `code: N_GROUPS - 1 - pd.qcut(sig, N_GROUPS, labels=False)` |
| 排名 (`rank`) | "排名 1 = 因子最大" | 升序 (rank 1 = 最小) | `code: rank(ascending=False)` 或 `len(x) - rank(x) + 1` |
| 符号 (因子值取负) | "因子 = -(预测偏差)" | 自然方向 | `code: -predicted_value` |
| pct_change | "T 月信号 → T+1 月收益" | 当期收益 (无 shift) | `code: returns.shift(-1)` |

**SPEC 写法**: 在 §3 信号定义末尾加"方向声明"小段, 直接给伪代码 + 与库默认对照:

```markdown
### §3.X 代码方向声明 (实现时必须显式)

- 分组方向: SPEC 组 0 = 多头 (因子最大). pd.qcut 默认相反, 实现需 `N_GROUPS - 1 - pd.qcut(...)`
- 收益对齐: T 月末信号 → T+1 月收益. 需 `returns.shift(-1)` 后 corr(signal, returns)
```

**注意**: SPEC 组方向声明必须在实现中显式处理, pd.qcut 默认升序与 "组 0 = 因子最大" 相反, 若不翻转会导致 spread 算反.

### §3.2 算子术语对齐 (强制)

quant_core 维护一组共享算子 (markdown 公式描述, 见 `quant_core/factor/ops/operators/*.md` + `catalog.yaml` 的 semantic_aliases). SPEC 中每个金融指标必须与算子库语义对齐:

1. 查 `quant_core/factor/ops/catalog.yaml` 的 `semantic_aliases` 找 canonical 算子名
2. **匹配到** → 用 canonical 名 (e.g. `MA / REF / CSRANK / TTM`); 发现新别名 → 完成后 `/auto-factor:ops --action alias-update`
3. **未匹配到** → 完成后 `/auto-factor:ops --action operator-add` 提议新算子
4. **禁止**同一指标用不同名称

> P8 算子是公式文档不是 API: agent 看 markdown 公式自己生成 pandas/numpy 代码.

### §3.3 ASK 触发点

- 模糊时间概念 ("最近的数据") → 追问具体时长
- 多种合理实现方式 → 列 2-3 方案比较
- 未提及预期收益范围 → 追问合理 IC/IR/换手率范围
- 数据缺口 → 排除品种还是替代数据
- 逻辑自相矛盾 → 指出矛盾点
- 同系列因子参数冲突 → 列出差异请用户确认
- 编写过程中发现计算拓扑与 §1.3 判定不一致 → 追问是否需要重新审视架构决策

---

## §4 完稿流程 (SPEC 初稿完成后)

### §4.1 强制回检（不可跳过）

SPEC 初稿完成后，生成确认摘要之前：

**自动化回检 (必跑)**:
```bash
# 1. 结构合规校验 (必填章节齐 + BaseFactor 8 字段齐 + 标注规范)
.venv/bin/python3 agent/skills/factor/spec/scripts/validate_spec.py \
    factor/research/{user}/{name}/SPEC.md

# 2. 深度内容回检 (8 类: 摘录页码 + 参数跨章节 + 数值范围 + 锚点 + 数据合约 + 前视 + 暂停/废弃 + §5 字段语义 Task C)
.venv/bin/python3 agent/skills/factor/spec/scripts/post_spec_check.py \
    factor/research/{user}/{name}/SPEC.md
```

二者退出码 ≠ 0 → 停止 + 修正 SPEC + 重跑直至 PASS (或 PASS_WITH_WARN 经用户授权放行).

**人工回检 (脚本兜不住的判断)**:
1. 重新通读原始来源
2. 逐章对照：参数值、公式、筛选条件、执行价格、周期时序
3. 来源溯源检查（研报复现）：📖 标注是否完整、[假设] 是否标记
4. 遗漏 → 直接补充; 模糊 → AskUserQuestion
5. **历史经验交叉检查**: 对照 §1.4 检索到的历史经验，确认 SPEC 中是否已采纳相关建议；遗漏的经验建议在此补充

```
【SPEC 回检报告】
✅ 已覆盖：[关键点]
⚠️ 新补充：[回检中补充的内容]
❓ 待确认：[需用户澄清的点]
脚本输出：validate_spec={PASS/WARN/FAIL}, post_spec_check={PASS/WARN/FAIL}
```

### §4.2 文献池与研究阶段解耦 (不再有文献回写)

**已废弃**: SPEC 写入磁盘后**不再**调 `pm.link_factor()` 把因子状态回写到文献池.

**理由**:
- 文献池 (`.data/literature/pools/*.parquet`) 只记录"研报本身在研究队列里的位置" (triage/research/discard 三态), 与具体因子的研究阶段无关
- 因子是否真正存在由 `factor/research/<name>/` 目录的存在性反映, 不在文献池冗余
- 因子的研究阶段 (researching/standardized/paused/abandoned) 由 SPEC.md 头部 (`暂停推进` / `是否废弃`) + `FactorRegistry().discover()` 动态发现 + `factor/standard/catalog.yaml` 记录, 不污染文献池

**SPEC.md `文献ID` 字段的作用**:
- 仅作为**单向引用** — 因子知道自己源于哪篇研报
- 文献池**不知道**因子存在 — 反向查询走"扫 `factor/research/*/SPEC.md` 的 `文献ID` 字段"

**例外**: 若整篇研报判定为"无价值不再追" (与因子状态独立的判断), 单独调:

```python
from agent.skills.shared.literature.pool_manager import PoolManager
PoolManager().discard_from_any(doc_id, reason="...")
```

把**研报本身**从 triage/research 池移到 discard 池. 这是对**研报**的判断, 不是对**因子**的判断.

### §4.3 确认门控

回检通过后，用户逐项确认：

```
【SPEC 确认请求】
0. 架构路径: [single_stage / multi_stage + 拓扑描述] ✓/✗
1. 经济逻辑: [总结] ✓/✗
2. 参数语义: [关键参数] ✓/✗
3. 信号定义: [公式摘要] ✓/✗
4. 回测区间: [范围 + 预期 IC/IR] ✓/✗
5. 数据合约: [shape] ✓/✗
6. 前视清单: [N项] ✓/✗
7. 历史经验: [N条匹配, M条内联] ✓/✗
```

### §4.4 确认后路由

- **有研报来源** (`research_replication`) → AskUserQuestion: "先做 `/auto-factor:align --mode spec-only` 对齐，还是直接 `/auto-factor:construct`？"
- **自研** (`self_built`) → 推荐 `/auto-factor:construct`
- **matrix 衍生** (`matrix_derived`) → 先生成/确认 BaseFactor `factor.py`, 再走 `/auto-factor:standard --origin matrix_derived` 简化分支 (跳过研报 align)
