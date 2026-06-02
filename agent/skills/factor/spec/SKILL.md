---
name: spec
description: 因子规约工具。将因子想法/研报转化为精确的 SPEC.md 规约文件。触发词：/auto-factor-replicate:spec、新因子、SPEC对齐、因子规约
argument-hint: [factor_name]
allowed-tools: [Read, Glob, Grep, Bash, Write, Edit, AskUserQuestion, Agent]
# ── 流程编排 (详见 /auto-factor-replicate:factor) ──
phase: 1
depends-on: []
produces: ["factor/research/{user}/{name}/SPEC.md"]
next: /auto-factor-replicate:align --mode spec-only 或 /auto-factor-replicate:construct  # 条件路由
skip-allowed: false  # 入口阶段, 不可跳过
---

# /auto-factor-replicate:spec — 因子规约 (Phase 1)

> **流程位置**: Phase 1 — 入口 | 下一步: 条件路由（见 §4.3）
> **流程总控**: `/auto-factor-replicate:factor` 查看全局流程和因子状态

## 概述

将因子想法、研报、或口头描述转化为精确的 SPEC.md 规约文件。通过苏格拉底式对话（类似量化因子路演），逐步澄清经济逻辑、参数定义、因子构建、Backtest 参数、回测预期和前视偏差风险。

- **输入**: 研报 PDF / 因子想法描述 / 持仓数据 / 现有代码
- **输出**: `factor/research/{user}/{factor_name}/SPEC.md`

---

## §0 SPEC.md 与 quant_core.factor 的强对齐 (本 skill 设计基础)

SPEC.md 是 factor.py 的"合约文件" — **它的每个字段最终落地到 `quant_core.factor` 提供的某个 API**, 不是自由作文. 对齐关系如下:

| SPEC 字段 | quant_core.factor 落点 | 校验脚本 |
|---|---|---|
| header **factor_code / factor_name / author / version / category / market / frequency / description** (§2.1) | `BaseFactor.{factor_code/factor_name/...}` 8 个 class 字段 (`base.py`) | `validate_spec.py` 结构校验 + `validate_factor()` 代码校验 |
| `SPEC.3` 因子参数词汇表 + header `frequency` | `execute_factor` 内部 `_filter_rebal_dates` 控制 score 计算频率 (`execute.py`)；公式参数进入 `Factor.calc()` / `PostProcess` / `Dependency.window` | `validate_spec.py` 参数标注校验 + `validate_factor()` 代码校验 |
| `SPEC.4` 因子定义的公式 / 伪代码 / 时序 | `Factor.calc(self, data)` 或 `calc(self, data, *, data_meta=None)` 实现 (签名由 `validators._validate_class` 检查; `data_meta` 含 `FieldMeta` resample 元信息) | `validate_factor()` |
| `SPEC.5` 数据合约的字段名 + matrix 名 + mask 声明 | `Dependency(field, window)` + `Mask(field, rule, value, applies_to)` (`base.py`)；`MatrixAdapter.get_matrix(matrix_name)` (`data.adapter`) | `validate_spec.py` matrix 引用存在性 + align skill 比对 SPEC ↔ factor.py |
| `SPEC.6` 因子集声明 | `FactorRunner.run_many(factors, score_dir, start, end, universe, ...)` 按 `FactorDependencyGraph`/registry 拓扑顺序跑多 Factor / matrix_derived 上游 | `validate_spec.py` 的 `check_factor_set_declaration` |
| `SPEC.7` Backtest 参数表 | `FactorScoreBacktestParams(...)` + `run_score_backtest(score_path, output_dir, params, ...)` (`backtest.py`); `rebalance_period` 替代 legacy `horizons` | `validate_spec.py` 结构校验 + `post_spec_check.py` 参数表回检 |
| `SPEC.8` Backtest 预期 + 中间锚点 | 读取 `run_score_backtest()` 标准产物 (`summary.parquet` / `ic_series.parquet` / `group_nav.parquet` 等) 后由 align(full) 对账 | **`align/scripts/spec_diff.py` 区间判定 (仅 align(full), construct 不验)** |
| `SPEC.9` 前视清单 | `BaseFactor.calc` 内部 + `Dependency.window` lookback anchor 保证 | `validate_factor()` 代码合规 (AST 扫 .shift 负数 / bfill / merge) + backtest 业务嗅探 (单调性 / 极端 IC/Sharpe SUSPECT) |
| factor.py 加载 | `load_factor_class(file_path)` (`factor_class_registry.py`) | scaffold.py / run_checkpoints.py / spec_diff.py 入口 |
| 因子发现 (research + standard) | `FactorClassRegistry().discover()` (`factor_class_registry.py`) — research + standard 均走动态扫盘; 持久化状态在 StateIndex | §1.2 因子族检测 |
| factor.py 模板 | `DEFAULT_TEMPLATE / render_default_template` (`templates.py`) | scaffold.py 渲染 |

**新调用骨架 (score → backtest 两段式)**:

```python
from quant_core.factor import FactorRunner
from quant_core.factor.backtest import FactorScoreBacktestParams, run_score_backtest

runner = FactorRunner(user=user, factor_name=factor_name)
score_results = runner.run_many(
    factors,
    score_dir=round_dir / "factors",
    start=spec_cfg["start"],
    end=spec_cfg["end"],
    universe=spec_cfg.get("universe"),
)

for factor_code in score_results:
    run_score_backtest(
        round_dir / "factors" / factor_code / "score.parquet",
        round_dir / "factors" / factor_code,
        FactorScoreBacktestParams(**spec_cfg["backtest"]),
    )
```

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

> **literature 与研究阶段解耦**: 文献池只负责"这篇研报是否在研究队列里 (triage/research/discard 三态)", **不**记录"基于该研报的因子目前处于什么研究阶段 (researching/archived/paused 等)"。research 是否真正发生由 `factor/research/<author>/<factor_name>/` 目录的存在性反映, 不在文献池冗余。

**历史依赖报告闭包（研报复现必须）**:

1. 通读主报告的前言/相关研究/模型设定/参数说明/脚注/参考文献, 搜索 "沿用" / "详见" / "参考" / "系列之" / "参数取自" 等依赖线索。
2. 发现依赖报告后, 先检查依赖报告是否已入文献池；未入池则按上方流程补入。
3. 读取依赖报告中与本策略有关的参数、数据处理、调仓口径、模型结构和历史实验结论；不能只记录标题。
4. 在 `SPEC.1 来源` 增加"依赖报告"表, 至少包含: `doc_id / 标题 / 依赖内容 / 影响章节 / 已读状态`。
5. 依赖报告给出的参数、Backtest 口径或历史结论必须流入 `SPEC.3` / `SPEC.4` / `SPEC.7` / `SPEC.8` 或 `SPEC.9`; 若读后判定无关, 在表中写明"无直接参数影响"。

> 目的: 避免只复现主报告而漏掉系列报告里的模型历史、参数默认值、消融设定和回测口径。缺依赖报告时 SPEC 只能标 `blocked_by_dependency_report`, 不进入 construct。

### §1.2 因子族检测 (走 FactorClassRegistry 动态发现)

SPEC 创建时检查是否属于已有因子族, **走 `quant_core.factor.FactorClassRegistry` 动态发现**, 不依赖手工维护的 `_path_index.yaml`:

```python
from quant_core.factor import FactorClassRegistry

reg = FactorClassRegistry()
reg.discover(refresh=True)  # 扫 factor/research/ + factor/standard/
existing = reg.list_factors()  # 返 [FactorEntry(factor_code, factor_name, category, source, user, path, factor_cls), ...]
```

**步骤**:
1. 从 `existing` 按 source=research / standard 分类
2. 按 `SPEC.1 来源` 报告的"机构"字段 + `existing[i].path` 下 SPEC.md 的"作者/机构"字段, 匹配同作者/同机构因子
3. 发现同系列 → 读对应 `existing[i].path` 的 SPEC 参数 + `quant_core/factor/ops/` 共享算子, 列出参数对比
4. AskUserQuestion: "检测到同系列 {factors}, 共享参数取值为 {对比}, 本因子是否沿用?"

**缺失参数处理**:
- 同系列有该参数 → 引用并标注"沿用系列值"
- 同系列也标了"假设" → AskUserQuestion 请用户统一
- **禁止**独立假设不同值

确认后在 SPEC header 标注 `> **因子族**: {family_id}`。

> **状态管理**: 所有因子状态由 StateIndex (SQLite) 统一管理, scanner 从 factor.py 类属性扫入。research 因子有 `manifest.json` 记录 `pipeline_method`; 路径定位走 `FactorClassRegistry.discover()` 动态扫盘.

### §1.3 框架选择 — 不可跳过

SPEC 编写前, 必须判定因子的**架构路径**, 此判定决定 SPEC 结构 (是否需要 `SPEC.6` 因子集声明的 matrix_derived 子段).

**步骤**:

1. **画计算拓扑**: 从用户输入/研报中提取 `输入数据 → [中间产物] → 终端产物` 的计算图 (文字描述即可)
2. **判定框架**: 基于计算图, 对照三种 origin 的设计初衷:

| origin | 设计初衷 | 适用 |
|---|---|---|
| `research_replication` | **终端因子** — 研报核心结论, 独立具备研究评估价值 | 单阶段 calc() 内完成; 或中间结果不需要独立追溯/复用 |
| `matrix_derived` | **中间因子** — 为终端因子服务, 独立可追溯/可复用/可测试 | 满足三条: 角色=中间过程 + 本质=宽表因子化 + 目标=非独立研究终点 (详见 §2.8) |
| `self_built` | **自研因子** — 无研报对照 | 用户自研 |

3. **确认**: 计算图仅 1 层或中间结果是临时变量 → 记录 `single_stage`, 跳到 §1.4. 计算图 ≥2 层且中间产物满足 matrix_derived 三条件 → AskUserQuestion 确认 `multi_stage` (需 `SPEC.6` matrix_derived 子段)
4. **记录到 SPEC header**: `架构路径: single_stage / multi_stage` + `架构依据: {拓扑描述}`

> multi_stage 决策影响: §1.4 经验检索 concern 增加 `matrix_derived`; `SPEC.6` 必填且需 matrix_derived 子段; `SPEC.4` 因子定义分层描述; `SPEC.5` 数据合约分层引用 factor_code.
>
> 历史教训: 某因子按研报线性叙事写 single-stage SPEC, construct 才发现应为 multi_stage, 导致 SPEC 全面重写.

### §1.4 历史经验检索（不可跳过）

每次执行 spec skill 时，必须在编写 SPEC 前检索历史经验库，将相关经验前置注入。

**检索流程**:

1. **提取因子特征**: 从用户输入/研报中提取因子类型、资产类型、关键技术手段、数据源
2. **执行检索**: 按 [[agent/skills/factor/experience/references/retrieval_protocol.md|retrieval_protocol.md]] 检索协议，调 `quant_core.experience.ExperienceRetriever.retrieve(user, phase="spec", concern=...)`, concern 含因子特征关键词 **+ §1.3 架构路径关键词** (multi_stage 时加 `matrix_derived architecture` / `multi_stage` / `框架选择`)
3. **审阅结果**: 主进程过滤弱匹配
4. **内联注入**: 将相关经验以 `[历史经验]` 标注注入 SPEC 对应章节:
   - 失败经验 → `SPEC.9` 前视偏差清单
   - 成功经验 → `SPEC.4` 因子定义 / `SPEC.5` 数据合约
   - 理论经验 → `SPEC.2` 经济逻辑

5. **SPEC 末尾汇总**: 追加 `## 历史经验` 汇总表（标签/类别/注入位置/建议）
6. **记录引用**: 调用 `cite_experience.py`; 无匹配时记录检索范围和扫描条数

### §1.5 配套工具

| 工具 | 用途 | 用法 |
|------|------|------|
| [[agent/skills/factor/spec/scripts/validate_spec.py\|validate_spec.py]] | 结构合规校验 (必填章节齐 + BaseFactor 8 字段齐 + 📖/[假设] 标注规范 + `SPEC.7` Backtest 参数表 + `SPEC.8` 锚点存在性 + 来源类型一致性 + 数据合约引用 matrix 校验) — 不验数值, 仅验结构 | `.venv/bin/python3 agent/skills/factor/spec/scripts/validate_spec.py factor/research/{user}/{name}/SPEC.md` |
| [[agent/skills/factor/spec/scripts/post_spec_check.py\|post_spec_check.py]] | §4.1 强制回检 (9 类深度内容检查: 摘录页码 + 参数跨章节一致 + Backtest 参数表 + 预期数值范围 + 锚点页码 + 数据合约/因子定义一致 + 前视清单覆盖 + 暂停/废弃一致 + `SPEC.5` 字段语义 Task C 验证) | `.venv/bin/python3 agent/skills/factor/spec/scripts/post_spec_check.py factor/research/{user}/{name}/SPEC.md` |

> 退出码: 0=PASS / 1=路径错 / 2=FAIL / 3=PASS_WITH_WARN. `--strict` 模式 WARN 也算失败.

### §1.6 数据子助理 (auto-data-ops) 委派 — Task A 盘点 + Task C 语义验证

讨论数据需求时优先匹配本地缓存. **数据结构随管线迭代频繁变化** — 主 agent 不得预设数据源列表 / 路径结构 / 字段名 / 分区方式. 委派 auto-data-ops subagent 现场探索 (Read-only).

**默认路径**: 单字段 / 少量需求, 主 agent 直接调 `quant_core.data.adapter.MatrixCatalog.get_by_field(...)` 现场查, 不委派.

**委派 auto-data-ops** 两种任务:

| 任务 | 触发 | 子任务输入 | 返回 |
|---|---|---|---|
| **Task A 数据可用性盘点** | `SPEC.5` 数据需求 ≥ 6 项 / 多源混合 / 上下文压力大 | 需求清单 (资产/字段/频率/区间/口径) | 每项 HIT / PARTIAL / MISS + 补齐源建议 |
| **Task C 字段语义 sample 验证** ⭐ | `SPEC.5` 含切片字段 (e.g. `con_year=base` / `standard=9` / `enddate.month=12`) **或** 切换数据源 (Wind→gogoal 类) | (matrix_name + `SPEC.4` 因子定义 + 1-2 个 sample) | 对每个 sample: matrix 值 / raw 同条件全行 / 切片推断 / 语义判定 ✅⚠️❌ |

**调用模板** — 用 Agent 工具 + `subagent_type="auto-data-ops"`, 描述任务类型 (A 或 C) + 输入. **不要在 AskUser 选项里列固定源名/路径示例**, 由 subagent 动态给出.

**主 agent 消化**:
- Task A: HIT → 写入 `SPEC.5`; PARTIAL → AskUser 确认补齐; MISS → AskUser 选源 → `/auto-data:{源}` 落数据 → 复验
- Task C: ✅ → `SPEC.5` 末尾追加"语义验证记录"; ⚠️/❌ → AskUser: 改 `SPEC.4` 因子定义 vs 重 build matrix

**Task C 价值**: 若 spec 阶段委派 Task C 抽 1 个 (stock, date) 样本对照字段语义, 可提前发现字段含义误读 (如 FY0/FY1 混淆、滚动窗口不一致), 避免到 construct/backtest 才暴露.

**已知限制维护**: subagent 反馈某数据集缺预期字段/频率 → 在对应数据集 README "已知限制"章节追加一行.

---

## §2 SPEC 文件规范 (文件格式与内容要求)

> **编号约定**: SPEC 模板章节使用**纯整数顶级编号**（无 § 前缀, 无 .X 子嵌套）, 引用时写 `SPEC.4` 等. skill 自身章节继续用 `§N`. 二者区分明确, 不再混淆.

### §2.1 标题格式 (与 BaseFactor 注册字段一一对应)

SPEC header 必填 8 字段, 与 `quant_core.factor.BaseFactor` 子类的 8 个 class 字段 (factor_code / factor_name / author / version / category / market / frequency / description) **强制一一对应**. construct skill `scaffold.py` 直接从 header 提取生成 factor.py, 零手工翻译.

**模板**: `templates/spec_header.md` — 含完整 markdown 块 + 命名规则 + 单/多因子模式说明.

### §2.2 SPEC 章节清单 (9 个顶级整数章节)

SPEC.md 文档结构扁平化, 全部使用整数顶级章节. 触发条件汇总见 §3.3.

| SPEC 章节 | 内容 | 触发 | skill 内详述 |
|---|---|---|---|
| `SPEC.1 来源` | 报告标题/作者/地址/关键摘录/暂停/废弃 + 📖/[假设] 溯源标注 | research_replication 必填 | §2.3 |
| `SPEC.2 经济逻辑` | 市场低效来源 / 持续 / 失效条件 | 必填 | §2.4 |
| `SPEC.3 参数词汇表` | 因子公式/后处理/数据窗口参数的含义、单位、当前值、约束、📖/[假设] 标注 | 必填 | §2.5 |
| `SPEC.4 因子定义` | 公式 + 伪代码 + 时间对齐 + 口径歧义消融 + 代码方向声明 | 必填 | §2.6 |
| `SPEC.5 数据合约` | matrix 字段映射 + Dependency/Mask 声明 + 字段语义交叉验证 + 数据源切换对照 | 必填 | §2.7 |
| `SPEC.6 因子集声明` | 多因子声明 + matrix 衍生角色标注 (依赖拓扑/锚点/容忍度) | 条件 | §2.8 |
| `SPEC.7 Backtest 参数表` | `FactorRunner.run_many` score 参数 + `FactorScoreBacktestParams` 非默认参数结构化声明 | 必填 | §2.9 |
| `SPEC.8 Backtest 预期` | 预期 IC/IR/年化/换手/回撤范围 + 中间验证锚点 | 必填 | §2.10 |
| `SPEC.9 前视偏差清单` | 泄露点逐项列举 | 必填 | (基于 SPEC.4 自动生成) |

### §2.3 SPEC.1 来源 (含溯源标注)

研报复现因子 `SPEC.1` 必含: 报告标题 / 文献 ID / 作者 / 地址 / 复现起止 / 关键摘录 / 依赖报告表 / 暂停 / 废弃状态. 自研 / matrix_derived 标 "自研" 或 "matrix 衍生".

**模板**: `templates/source_block.md` — 含完整 markdown 块 + 暂停/废弃语义 + literature 解耦说明.

**溯源标注 (研报复现强制)**:
- 凡来自原文的参数 / 公式 / 设计决策必标 `📖 + 页码/章节`. 假设值标 `[假设]`. 实现细节不标.
- 范围: 标原文明确给出的内容 (参数值 / 公式 / 筛选条件 / 经济逻辑 / 频率区间). 不标变量名 / 框架选择 / 性能优化.

| 实践 | good practice | bad practice |
|------|---------|---------|
| 原文参数 | `lookback=20 📖 p8 §3.1` | `lookback=20` (无标注) |
| 假设值 | `min_list_days=180 [假设] 原文未指定` | `min_list_days=180` (与原文规定混淆) |
| 实现细节 | 不标 | 给变量名加 📖 (污染标注体系) |

**状态变更触发**:
- `SPEC.5 数据合约` 发现缺口无法短期解决 → `暂停推进: 是`
- 多轮回测仍显著偏离原文且无修复路径 → `是否废弃: 是`

### §2.4 SPEC.2 经济逻辑

`SPEC.2` 必含: 市场低效来源, 为何持续, 何时失效. agent 追问"为什么", 不接受纯统计描述.

### §2.5 SPEC.3 参数词汇表 (含周期参数)

`SPEC.3` 列全部参数: 精确含义 / 单位 / 当前值 / 约束 / 📖/[假设] 标注.

**周期参数声明** (与 `BaseFactor.frequency` 互补):

| 周期类型 | 归属 | 消费方 |
|---------|------|------|
| 因子值刷新周期 | header `frequency` (D/W/M/Q/Y) | `execute_factor` 自动 filter score 日期 |
| 公式窗口 / 滞后窗口 | `SPEC.3` 参数 (如 `lookback_window`) | `Dependency.window` / `Factor.calc()` |
| 后处理参数 | `SPEC.3` 参数 (如 winsorize sigma / neutralize field) | `BaseFactor.post_processing` |
| 品种筛选更新周期 | `SPEC.3` 参数 `universe_refresh` | strategy skill |
| 资金再平衡周期 | `SPEC.3` 参数 `cash_rebalance` | strategy skill |

**规则**:
- 因子值刷新 ≠ 调仓/收益评价窗口; 调仓与收益评价口径统一写入 `SPEC.7 Backtest 参数表`
- `SPEC.3` 只收录因子构造自身所需参数; `FactorScoreBacktestParams` 参数不要混在这里
- 因子定义中任一周期、窗口未说明 → AskUserQuestion 追问

### §2.6 SPEC.4 因子定义 (含口径歧义消融 + 代码方向声明)

`SPEC.4` 必含数学公式 + 伪代码 + 时间对齐声明. agent 对每个时间操作追问"T 时刻能用哪些数据".

**口径歧义消融** (research_replication 必填): 原文未明确但影响结果的实现选项, 必须显式记录消融决策.

| 实践 | good practice | bad practice |
|------|---------|---------|
| 公式形式 | 列 ≥ 2 种实现方案 + 选定理由 + 📖 标注 | 默认用"看起来更标准"的形式, 不记录其他可能 |
| 边界值 | 标 `[假设]` + 假设依据 | 当作原文规定不标注 |
| 时序对齐 | 明确写 "T 时刻可见 ann_date ≤ T 的数据" | 模糊写 "用最新数据" |
| 未决项 | 标 `[待消融]` → construct 前 AskUser | 默认实现, 不暴露歧义 |

> 历史教训语义: 公式形式中"差分 vs 比率"、"TTM vs 单季"、"直接除 vs 双分支" 等歧义会导致量级差异. 不在 SKILL 中固化具体案例 — 由 `.data/experience/` 沉淀实际遇到的失败案例.

**代码方向声明** (强制): 凡涉及 "排序方向 / 分组顺序 / 取负号 / 反向操作", **必须显式声明与 pandas/numpy 库默认的关系**.

| 场景 | SPEC 描述 | pandas/numpy 默认 | 必须显式声明 |
|---|---|---|---|
| 分组 (`pd.qcut`) | "组 0 = 因子最大" | 升序 (组 0 = 最小) | `code: N_GROUPS - 1 - pd.qcut(...)` |
| 排名 (`rank`) | "排名 1 = 因子最大" | 升序 | `code: rank(ascending=False)` |
| 符号反向 | "因子 = -(预测偏差)" | 自然方向 | `code: -predicted_value` |
| 时序 shift | "T 月信号 → T+1 月收益" | 当期 (无 shift) | `code: returns.shift(-1)` |

### §2.7 SPEC.5 数据合约 (含 Dependency / Mask / 字段交叉验证 + 数据源切换)

`SPEC.5` 描述每步 input shape → output shape, 用现有数据验证 shape 预期.

**字段语义交叉验证 (写入前强制)**: 写入字段映射前, 必须读 matrix `.md` 元数据, 验证 SPEC 标注语义与 `.md` 描述匹配.

**流程**:
1. 对每个 matrix 字段: `Read .data/matrix/<name>.md` (或 `grep` 检索)
2. 核对: 字段含义 / 单位 / 口径 / 频率 是否与 SPEC 预期一致
3. 不匹配 → `AskUserQuestion` (SPEC 预期 vs matrix 实际 vs 建议修正)
4. matrix 不存在 → 标注 `[缺]` + 写入数据缺口表

| 实践 | good practice | bad practice |
|------|---------|---------|
| 字段语义 | 读 .md 确认含义 + 单位 | 仅凭字段名推断 (字段名相似但语义不同的高频错误源) |
| 字段对照 | 列原研报源字段 vs 实际 matrix 字段 + 语义差异 | 直接套, 不记录差异 |
| 缺口处理 | 标 `[缺]` + 路由 `/auto-data:matrix-build` | 假设存在, construct 才发现 |

**数据源切换对照** (research_replication + 实际数据源 ≠ 原文数据源时必填):

`SPEC.5` 子段必含切换对照表 (原字段 / 实际字段 / 语义差异 / 影响评估). 模板: `templates/data_source_switch.md`.

**为什么必填**: 数据源差异是 align 阶段归因最大变量, 提前列差异避免 backtest/align 时从头猜.

**Dependency 声明**: 每个进入 `calc(data)` 的字段必须写明 `field / matrix_name / window / 频率 / PIT 口径 / 缺失处理 / 是否 intraday_1min / 是否 sparse_ffill / 是否 industry dummy`.

**Mask 声明 (可选, 但触发即必填)**:
- 触发: 因子作者或原文要求在计算前过滤 ST / 停牌 / 涨跌停 / 一字板 / 流动性下限
- 写法: mask 名 / 用途 / matrix 字段 / rule / value / applies_to / 备注
- 落点: `BaseFactor.masks = (Mask(field, rule, value, applies_to, name), ...)`; `execute_factor` 在 calc 前注入, mask 字段本身不进 `data` dict
- `rule`: `eq` / `ne` / `gt` / `lt` / `ge` / `le` / `isin` / `notna` / `isna` / `Callable[[DataFrame], DataFrame]`

**与 BaseFactor 落点**: `SPEC.5` 字段名 + matrix 名 → `Dependency(field, window)` / `Mask(...)` + `MatrixAdapter.get_matrix(matrix_name)`. 校验: `validate_spec.py` 验 matrix 引用存在性.

### §2.8 SPEC.6 因子集声明 (条件触发, 合并多因子 + matrix 衍生)

**触发**: (单 factor.py 内含 ≥ 2 个 Factor 类) **OR** (任一 Factor 类 `origin = "matrix_derived"` / `架构路径 = multi_stage`).

**模板**: `templates/multi_factor_declaration.md` (基础多因子) + `templates/matrix_derived_declaration.md` (matrix_derived 子部分).

**结构**: `SPEC.6` 统一列出所有 Factor 类, 按 origin 区分字段:

| 字段 | 所有 Factor 必填 | 仅 matrix_derived 追加 |
|---|---|---|
| 类名 / factor_code / factor_name | ✅ | — |
| category / frequency / description | ✅ | — |
| origin (research_replication / matrix_derived / self_built) | ✅ | — |
| 上游依赖 (factor_code 列表) | — | ✅ (multi_stage 依赖拓扑) |
| 下游消费方 (factor_code 列表) | — | ✅ |
| 锚点值 (optional) | — | 原文有则录 |
| 容忍度 (optional) | — | 默认 IC ±2% / IR ±0.5 |

**核心约束**:
- 主类必须命名为 `Factor` (与 header 8 字段对应)
- 各 Factor 共享 author / market, factor_code 全局唯一
- multi_stage 时上游依赖必须形成 DAG (无循环), 由 `FactorDependencyGraph` 校验

**matrix_derived 判定规则** (三条同时满足, §1.3 框架选择引用):
1. **角色**: 被**终端因子**引用的中间数据处理过程, 非流程末端
2. **本质**: 对宽表数据做横截面降维打分, 输出 (date × symbol) 单一指标矩阵
3. **目标**: 非研报核心结论, 单独评估时不构成独立研究

**典型场景** (matrix_derived): 中性化 / 截面 winsorize / 多 raw matrix 加权聚合 / 历史指标多窗口聚合.

**反例 (不是 matrix_derived)**: 研报核心因子复现 → `research_replication`; 自研创新因子 → `self_built`; 任何作为终端产物用于回测/策略评估的因子.

**强制回检** (`validate_spec.py:check_factor_set_declaration`):
- factor.py 多 Factor 类 OR 含 `origin="matrix_derived"` → `SPEC.6` 必填
- `SPEC.6` 列出的 factor_code 必须在 factor.py 实际存在
- matrix_derived 类必须声明上游依赖

**与下游 skill 关系**:
- backtest: FactorRunner 按 Dependency 拓扑排序, matrix_derived 上游先跑, score 落 `rounds/r[N]/factors/<FC>/`
- align: 锚点对账容忍度差异化 (research_replication 严格 / matrix_derived 宽松)
- standard: 入库后拆散为独立 `<cat>/<factor_code_lower>/` 目录

### §2.9 SPEC.7 Backtest 参数表 (score 参数 + backtest.py 参数 + runtime 输入)

`SPEC.7` 是 backtest skill 的唯一参数契约。所有会传给 `FactorRunner.run_many(...)` 或 `FactorScoreBacktestParams(...)`、以及模型类因子的 runtime artifact 输入，必须在这里用表格结构化声明并标注来源。

**模板**: `templates/backtest_params.md`.

**score 计算参数 (传给 `FactorRunner.run_many`)**:
- `start` / `end`: score 计算起止日期，必须显式给出
- `universe` 或 `ids`: 二选一；不得同时给
- `close_field`: 建议显式写出，用于 score 阶段日期/标的对齐
- `adj_factor_field`: 默认米筐复权因子；按原文需要特殊复权 matrix 时显式写 matrix 名, 原文明确不复权写 `不复权` / `raw`
- `score_dir` / `stage`: 由 backtest skill 按 round 自动派生，通常无需写入 SPEC
- `skip_post`: 仅做后处理消融时声明；常规复现不写

**Backtest 参数 (传给 `FactorScoreBacktestParams`)**:
- 必填: `rebalance_period`; 它是收益评价窗口/持有期，替代 legacy `horizons`
- 必须显式: `winsorize_sigma` / `standardize`; `adj_factor_field` 默认米筐复权因子, 只有特殊口径才显式覆盖
- 非默认必填: `benchmark` / `benchmark_field` / `n_groups` / `universe` / `start` / `end` / `entry_lag` / `fuzzy_rebalance_start` / `direction` / `neutralize_industry` / `industry_scheme` / `industry_field` / `min_listing_days` / `exclude_st` / `exclude_suspended` / `exclude_untradeable` / `close_field` / `tradeable_field` / `st_field` / `suspended_field` / `listed_date_field` / `autocorr_lags` / `require_universe_preprocess`

**Runtime / artifact inputs (模型类因子, SPEC.7.4)**:
- `training_mode`: `none` / `inference_only` / `train_and_infer` / `train_only`
- `runtime_env`: `local` / `featurize` / 其他执行环境
- `artifact_inputs`: checkpoint、权重、词表、registry key；`training_mode=inference_only` 时必填
- `required_env`: 必需环境变量名；不得把 artifact 路径只藏在环境变量里

**规则**:
- 不再把 `horizons` 写成主参数；旧报告写 `T+1 → T+11` 时，换算为 `rebalance_period=10, entry_lag=1`
- `n_groups` / `entry_lag` / `direction` 即使采用默认值，也建议显式列出来源，避免复现口径被默认值悄悄改写
- `score.adj_factor_field` 与 `backtest.adj_factor_field` 默认解析为米筐复权因子。原文明确不复权时写 `不复权` / `raw`, 或运行时用 `--disable-adj-factor`。
- `winsorize_sigma` / `standardize` 必须显式写当前值。若因子值已在 `BaseFactor.post_processing` 完成对应处理, backtest 端写 `winsorize_sigma=None` / `standardize=none` 作为显式 no-op, 禁止依赖 runner 默认值。
- `BaseFactor.post_processing` 定义"因子是什么"; `FactorScoreBacktestParams` 定义"如何评价/排序这个因子"。同一类 winsorize / neutralize / standardize 不得在两个阶段无说明重复执行；若处理域不同 (如全市场定义因子, hs300 池内 rank 分组), 必须在 `SPEC.7.2.1 截面处理阶段声明` 写清楚。
- 模型/checkpoint 因子必须在 SPEC.7.4 写 `training_mode` 与 `artifact_inputs`；运行产物会落 `runtime_inputs.json` 供 align 和 standard 审计。
- 行业中性、ST/停牌/上市天数剔除若被启用，必须同时在 `SPEC.5` 写对应 matrix 依赖或数据缺口
- `SPEC.7` 只描述参数，不写预期 IC/IR/年化等结果判断；这些进入 `SPEC.8`

### §2.10 SPEC.8 Backtest 预期 (含中间验证锚点)

`SPEC.8` 只保留预期结果与锚点: 预期 IC/IR/年化/换手率/回撤范围 + 中间验证锚点. 参数口径全部写入 `SPEC.7`.

**预期范围**: 即异常检测基线, **必须确认**. AskUserQuestion 追问合理 IC/IR/换手率范围.

**中间验证锚点 (研报复现必填)**: 嵌入原文表格数值 (单期回归 β / R² / 系数 t 值等) 作为终态回测之外的多层验证证据.

**★ 锚点验证阶段归属**:
- ❌ spec / construct skill **不验**锚点数值
- ✅ align(full) skill **统一对账** — 走 [[agent/skills/factor/align/scripts/spec_diff.py|spec_diff.py]] 读取 `run_score_backtest()` 标准产物后与 `SPEC.8` 锚点 + 预期区间一并对比

**为什么**: construct 不对结果数值负责. 若锚点在 construct 就 stop, 会因数据源差异 / 实现细节差异等非代码 bug 反复 abort. align(full) 一次性归因.

---

## §3 对话引导 (SPEC 编写过程中)

### §3.1 算子术语对齐 (只读参考)

quant_core 保留一组已有共享算子 (markdown 公式描述, 见 `quant_core/factor/ops/operators/*.md` + `catalog.yaml` 的 semantic_aliases). `SPEC.4` 中每个金融指标优先与已有算子语义对齐:

1. 查 `quant_core/factor/ops/catalog.yaml` 的 `semantic_aliases` 找 canonical 算子名
2. **匹配到** → 用 canonical 名 (e.g. `MA / REF / CSRANK / TTM`), 并在 SPEC.4 写清等价公式
3. **未匹配到** → 不新增共享算子; 在 SPEC.4 定义本因子的局部术语 / 公式 / pandas 等价写法
4. **禁止**同一指标用不同名称

> P8 算子是公式文档不是 API: agent 看 markdown 公式自己生成 pandas/numpy 代码.

### §3.2 ASK 触发点 (语义模糊)

- 模糊时间概念 ("最近的数据") → 追问具体时长
- 多种合理实现方式 → 列 2-3 方案比较
- 未提及预期收益范围 → 追问合理 IC/IR/换手率范围
- 数据缺口 → 排除品种还是替代数据
- 逻辑自相矛盾 → 指出矛盾点
- 同系列因子参数冲突 → 列差异请用户确认
- 编写过程中发现计算拓扑与 §1.3 判定不一致 → 追问是否需要重新审视架构决策
- **跨报告方法/参数依赖**: 研报中明确提到某方法、模型、参数取值、数据处理流程等依赖于其他报告 (如 "详见 XX 报告" / "沿用 XX 的方法" / "参数取自 XX") → 停下来提醒用户该依赖关系, AskUserQuestion: (1) 列出被引用报告的标题/描述 (2) 询问是否需要将被引用报告关联到当前研究 (入文献池 + SPEC.1 追加引用) (3) 请用户提供被引用报告的 PDF 地址或文件路径. 目的: 避免方法/参数缺失上下文导致实现偏差

### §3.3 内部流程条件触发清单 (SPEC 章节是否触发的判定)

SPEC 编写过程中, agent 必须按因子属性判定以下章节是否触发. 触发条件命中 → 对应 SPEC 章节必填; 未触发 → 跳过.

| 触发条件 | 触发判定来源 | 触发后必填 SPEC 章节 | skill 内详述 |
|---------|------------|-------------------|------------|
| 研报来源 | header `origin = research_replication` | `SPEC.1` 来源 + 溯源标注; `SPEC.4` 口径歧义消融; `SPEC.8` 中间锚点 | §2.3 / §2.6 / §2.10 |
| 数据源切换 | 实际数据源 ≠ 原研报数据源 | `SPEC.5` 数据源切换对照表 | §2.7 |
| matrix 字段缺口 | `SPEC.5` 引用字段不存在 | `[缺]` 标注 + 数据缺口表 → 路由 `/auto-data:matrix-build` | §2.7 |
| 数据过滤需求 | 原文/作者要求过滤 ST / 停牌 / 涨跌停 / 流动性下限 | `SPEC.5` Mask 声明 | §2.7 |
| 因子集 (多因子 OR 多阶段) | factor.py 内 ≥ 2 个 Factor 类 OR `架构路径 = multi_stage` (§1.3 判定) OR `origin = "matrix_derived"` | `SPEC.6` 因子集声明 (多因子基础 + matrix_derived 子段) | §2.8 |
| Backtest 非默认参数 | 报告/用户指定调仓、建仓延迟、分组数、基准、行业中性、过滤、复权等口径 | `SPEC.7` Backtest 参数表 | §2.9 |

**回检**: §4.1 强制回检阶段, agent 走查本表, 触发条件命中但相应 SPEC 章节未填 → FAIL.

---

## §4 完稿流程 (SPEC 初稿完成后)

### §4.1 强制回检（不可跳过）

SPEC 初稿完成后，生成确认摘要之前：

**自动化回检 (必跑)**:
```bash
# 1. 结构合规校验 (必填章节齐 + BaseFactor 8 字段齐 + 标注规范)
.venv/bin/python3 agent/skills/factor/spec/scripts/validate_spec.py \
    factor/research/{user}/{name}/SPEC.md

# 2. 深度内容回检 (9 类: 摘录页码 + 参数跨章节 + Backtest参数表 + 数值范围 + 锚点 + 数据合约 + 前视 + 暂停/废弃 + SPEC.5 字段语义 Task C)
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

### §4.2 确认门控

回检通过后，用户逐项确认：

```
【SPEC 确认请求】
架构路径: [single_stage / multi_stage + 拓扑描述] ✓/✗
SPEC.1 来源: [研报标题/自研/衍生] ✓/✗
SPEC.2 经济逻辑: [总结] ✓/✗
SPEC.3 参数: [关键参数] ✓/✗
SPEC.4 因子定义: [公式摘要 + 口径消融] ✓/✗
SPEC.5 数据合约: [shape + 字段交叉验证] ✓/✗
SPEC.6 因子集声明: [单因子/多因子/matrix_derived + 拓扑] ✓/✗
SPEC.7 Backtest参数: [rebalance_period + n_groups + entry_lag + 非默认参数] ✓/✗
SPEC.8 Backtest预期: [IC/IR/收益/换手/回撤 + 中间锚点] ✓/✗
SPEC.9 前视清单: [N 项] ✓/✗
历史经验: [N 条匹配, M 条内联] ✓/✗
触发章节: [SPEC.5 mask / SPEC.6 / SPEC.7 按 §3.3 触发条件勾选] ✓/✗
```

### §4.3 确认后路由

- **有研报来源** (`research_replication`) → AskUserQuestion: "先做 [[agent/skills/factor/align/SKILL.md|align]] `--mode spec-only` 对齐，还是直接 [[agent/skills/factor/construct/SKILL.md|construct]]？"
- **自研** (`self_built`) → 推荐 [[agent/skills/factor/construct/SKILL.md|construct]]
- **matrix 衍生** (`matrix_derived`) → 先生成/确认 BaseFactor `factor.py`, 再走 [[agent/skills/factor/standard/SKILL.md|standard]] `--origin matrix_derived` 简化分支 (跳过研报 align)

---

## §5 关联资源

| 类型 | 资源 | 用途 |
|------|------|------|
| 脚本 (本 skill) | [[agent/skills/factor/spec/scripts/validate_spec.py\|validate_spec.py]] | SPEC.md 结构合规校验 (§1.5 / §4.1) |
| 脚本 (本 skill) | [[agent/skills/factor/spec/scripts/post_spec_check.py\|post_spec_check.py]] | 9 类深度内容回检 (§1.5 / §4.1) |
| 脚本 (跨 skill) | [[agent/skills/factor/align/scripts/spec_diff.py\|spec_diff.py]] | align(full) 锚点对账 (§2.10) |
| 模板 | `templates/spec_header.md` | SPEC header 8 字段模板 (§2.1) |
| 模板 | `templates/spec_full.md` | SPEC.1-9 完整骨架模板 (§2.2) |
| 模板 | `templates/source_block.md` | SPEC.1 来源 + 溯源标注模板 (§2.3) |
| 模板 | `templates/data_source_switch.md` | SPEC.5 数据源切换对照模板 (§2.7) |
| 模板 | `templates/multi_factor_declaration.md` | SPEC.6 多因子声明模板 (§2.8) |
| 模板 | `templates/matrix_derived_declaration.md` | SPEC.6 matrix_derived 子段模板 (§2.8) |
| 模板 | `templates/backtest_params.md` | SPEC.7 Backtest 参数表模板 (§2.9) |
| skill (下游) | [[agent/skills/factor/construct/SKILL.md\|construct]] | 主线下一步 (§4.3) |
| skill (下游) | [[agent/skills/factor/align/SKILL.md\|align]] | spec-only 对齐 (§4.3) |
| skill (下游) | [[agent/skills/factor/standard/SKILL.md\|standard]] | matrix_derived 简化分支 (§4.3) |
| reference (跨 skill) | [[agent/skills/factor/experience/references/retrieval_protocol.md\|retrieval_protocol.md]] | 经验前视检索协议 (§1.4) |
| Subagent | `auto-data-ops` (Task A / Task C) | 数据盘点 / 字段语义验证 (§1.6) |
| Subagent | `quant-spec-auditor` | spec-only 增强审计 (由 align §2.1 调度) |
| Python API | `quant_core.factor.BaseFactor` 8 字段 | SPEC header → factor.py 落点 (§0) |
| Python API | `quant_core.factor.FactorClassRegistry().discover()` | 因子族检测动态发现 (§1.2) |
| Python API | `quant_core.factor.ops` + `operators/*.md` + `catalog.yaml` | 算子术语对齐 (§3.1) |
| Python API | `quant_core.data.adapter.MatrixCatalog` | 数据可用性盘点 (§1.6) |
| Python API | `quant_core.experience.ExperienceRetriever` | 经验前视检索 (§1.4) |
| 派生产物 | `factor/research/{user}/{name}/SPEC.md` | 本 skill 主输出 |
| 派生产物 | StateIndex `factor_standard` 实体 | 因子族检测扫盘源 (§1.2) |
