---
name: strategy
description: 策略规约工具。将策略想法/研报转化为精确的 SPEC.md 规约文件。触发词：/auto-strategy-replicate:spec、新策略、SPEC对齐、策略规约
argument-hint: [strategy_name]
allowed-tools: [Read, Glob, Grep, Bash, Write, Edit, AskUserQuestion]
# ── 流程编排 (详见 /auto-strategy-replicate:strategy) ──
phase: 1
depends-on: []
produces: ["strategy/research/{user}/{name}/SPEC.md"]
next: /auto-strategy-replicate:align 或 /auto-strategy-replicate:construct  # 条件路由
skip-allowed: false  # 入口阶段, 不可跳过
---

# /auto-strategy-replicate:spec — 策略规约 (Phase 1)

> **流程位置**: Phase 1 — 入口 | 下一步: 条件路由（见 §4.4）
> **流程总控**: `/auto-strategy-replicate:strategy` 查看全局流程和策略状态

## 概述

将策略想法、研报、或口头描述转化为精确的 SPEC.md 规约文件。通过苏格拉底式对话（类似量化策略路演），逐步澄清经济逻辑、参数定义、信号构建、撮合细节、约束条件、回测预期和前视偏差风险。

- **输入**: 研报 PDF / 策略想法描述 / 持仓数据 / 现有代码
- **输出**: `strategy/research/{user}/{name}/SPEC.md`

---

## §0 SPEC.md 与 quant_core.strategy + rqalpha 工具链的强对齐 (本 skill 设计基础)

SPEC.md 是 `strategy.py` 的 **"合约文件"** — 它的每个字段最终落地到 `quant_core.strategy` 或 `rqalpha` 提供的某个 API, 不是自由作文. 对齐关系如下:

| SPEC 字段 | 落点 (quant_core.strategy / rqalpha / rqalpha_bridge) | 文件位置 |
|---|---|---|
| §2.1 header **strategy_code / strategy_name / author / version / category / asset / horizon / turnover / description** | `StrategyBase.strategy_code` + `StrategyBase.tags` (4 必填: category/horizon/asset/turnover) | `quant_core/strategy/strategy_base.py` |
| §3 信号定义 (公式 + 伪代码 + 方向声明 + **前视清单子段**) | `StrategyBase.handle_bar(self, context, bar_dict)` 或 `handle_tick`; 前视清单作为信号定义的衍生检查 (T+1 持仓 / 调仓边界 / 未来收益) 列在 §3 末尾子段 | rqalpha 约定函数, 详见 §2.9 |
| §3 买卖点配置 (下单方式) | `rqalpha.apis.order_*` 系列 API: `order_percent / order_value / order_shares / order_target_percent / order_target_value / order_target_portfolio` | `.venv/.../rqalpha/apis/api_base.py` |
| §3 调仓时点 (init 内 scheduler 配置) | `context.scheduler.run_daily / run_weekly / run_monthly` (或在 handle_bar 内自行判断) | rqalpha scheduler mod |
| §4 回测区间 + 初始资金 + benchmark | `RQAlphaPlusRunner.run(strategy, start_date, end_date, initial_cash, benchmark, ...)` | `quant_core/strategy/rqalpha_runner.py` |
| §4.3 中间锚点 (研报数值) | `BacktestResult.{summary, nav, portfolio, trades}` 字段值 | **`align` skill 统一对账, spec/construct 不验** |
| §5 数据合约 (字段 + matrix 名 + universe) | `RQAlphaPlusRunner.run(stock_fields=..., index_fields=..., universe=..., matrix_root=...)` → `MatrixDataSource` 通过 `MatrixAdapter.get_matrix(matrix_name)` 读 | `quant_core/data/rqalpha_bridge/data_source.py` + `default_mapping.yaml` |
| §6 回测约束声明 ⭐新增 | `BacktestConstraints(price_limit / suspension / st / delist / dividend / split / volume_limit_pct / slippage_bps)` 各子配置 | `quant_core/data/rqalpha_bridge/constraints.py` |
| §7 rqalpha 集成细节 ⭐新增 | `RQAlphaPlusRunner.run()` 完整参数清单 (frequency / commission_multiplier / extra_mods / log_level / plot / ...) | `quant_core/strategy/rqalpha_runner.py` |
| strategy.py 加载 | rqalpha 通过 `run_func(init=..., handle_bar=...)` 收 class 方法绑定的闭包 (主类必须命名 `Strategy`, 与 factor 的 `Factor` 同款) | `quant_core/strategy/rqalpha_runner.py:_bind` |
| 策略发现 (research + standard) | 扫盘 `strategy/research/<user>/<cat>/<name>/strategy.py` + `strategy/standard/<cat>/<name>/v{N}/strategy.py` (标准 catalog.yaml 由 standard skill 维护) | (未来) `StrategyRegistry`, 当前手工 |

**铁律**: SPEC 写完 ≠ 写完, 必须满足:
1. 结构合规 (必填章节齐 + tags 4 必填齐 + 📖/[假设] 标注规范) — 见 §1.5 配套工具
2. **可直接喂给 StrategyRunner.run() 跑通** — `SPEC §5` 数据合约 + `SPEC §6` 回测约束 + `SPEC §7` rqalpha 集成 三段一起决定 run() 的完整参数字典. construct skill scaffold 据此生成 strategy.py (含 prepare() hook + 8 元数据字段).

> **SPEC 章节编号 (规整后)**: §0 来源 / §1 经济逻辑 / §2 参数表 / §3 信号定义 (含前视清单子段) / §4 回测区间 + §4.3 锚点 / §5 数据合约 / §6 回测约束 / §7 rqalpha 集成.
> 旧版 `§6 前视清单` 独立章节已并入 §3 信号定义末尾的"前视清单"子段 (其内容是信号定义的衍生检查, 不需独立成章). §7/§8 顺移到 §6/§7.

---

## §1 前置准备 (SPEC 编写前)

### §1.1 目录定位

**目标路径**: `strategy/research/{user}/{category}/{name}/SPEC.md`

`category` 取值 (与 `strategy/standard/_tags_schema.yaml` 对齐, 必填):

| category | 含义 | 典型例 |
|---|---|---|
| `rotation` | 轮动 / 多空截面 | 行业轮动, 风格轮动 |
| `timing` | 仓位择时 (单标的或资产 beta) | 双均线, 动量择时, 波动率择时 |
| `enhancement` | 指数增强 / Smart Beta | 沪深300增强 |
| `active` | 主动选股组合 | 多因子选股 |
| `arbitrage` | 套利 / 价差 | ETF 折溢价, 跨期套利 |
| `tool` | 工具策略 (参数化框架, 不直接交易) | 多因子打分框架 |

> 资产类型 (`asset`) 作为 SPEC header 元数据, 不影响目录位置. 若同 category 下需要二级细分由 `name` 表达.

**研报入池前置检查（研报复现必须）**:

用户提供研报 PDF 时, SPEC 创建前必须确认该报告已在文献池中:

1. 在 `.data/literature/catalog/manual/index.csv` 中按标题/机构/文件名检索
2. **命中** → 记录 `doc_id`, 继续后续步骤
3. **未命中** → 先完成入池再继续:
   - 将 PDF 复制到 `.data/literature/docs/manual/` (命名: `{日期}_{机构}_{领域}_{作者}_{标题}.pdf`)
   - 调用 `PoolManager().add_to_triage(doc_id, source="manual", title=...)` 入 triage 池, 经 review 后 `promote_to_research(doc_id, summary)` 入 research 池
   - 在 `index.csv` 追加记录 (补全 author/institution/tags 等元数据)
   - 入池完成后将 `doc_id` 透传到 SPEC header 的 `文献ID` 字段

> **literature 与研究阶段解耦**: 文献池只负责"这篇研报是否在研究队列里 (triage/research/discard 三态)", **不**记录"基于该研报的策略目前处于什么研究阶段". research 是否真正发生由 `strategy/research/<author>/<cat>/<strategy_name>/` 目录的存在性反映, 不在文献池冗余.

### §1.2 策略族检测 (扫盘动态发现)

SPEC 创建时检查是否属于已有策略族, **走目录扫盘 + SPEC.md 头解析**, 不依赖已废弃的 `_path_index.yaml`:

```python
import glob, yaml, re
from pathlib import Path

specs = []
for p in glob.glob("strategy/research/*/*/*/SPEC.md") + glob.glob("strategy/standard/*/*/v*/SPEC.md"):
    txt = Path(p).read_text(encoding="utf-8")
    # 提取 header 8 字段 (strategy_code/strategy_name/author/category/...)
    m = re.search(r"strategy_code[^`]*`(\w+)`", txt)
    specs.append({"path": p, "code": m.group(1) if m else None, "raw": txt[:2000]})
```

**步骤**:
1. 按 `category` 分组, 找同 category 同 author / 同 来源报告机构 的策略
2. 同系列 → 读对应 SPEC 的参数 + 共享算子, 列出参数对比
3. AskUserQuestion: "检测到同系列 {strategies}, 共享参数取值为 {对比}, 本策略是否沿用?"

**缺失参数处理**:
- 同系列有该参数 → 引用并标注 "沿用系列值"
- 同系列也标了 "假设" → AskUserQuestion 请用户统一
- **禁止** 独立假设不同值

确认后在 SPEC header 标注 `> **策略族**: {family_id}`.

> **派生索引维护**: `strategy/standard/catalog.yaml` 由 standard skill 完稿时调用 rebuild 自动维护. research 策略有 `manifest.json` 记录 `pipeline_method`, `strategy/research/catalog.yaml` 由 `/auto-strategy-replicate:strategy` 重建；`_path_index.yaml` 范式已废弃.

### §1.3 历史经验检索 (不可跳过)

每次执行 spec skill 时, 必须在编写 SPEC 前检索历史经验库, 将相关经验前置注入.

**检索流程**:

1. **提取策略特征**: 从用户输入/研报中提取 (策略类型 / 资产类型 / 调仓频率 / 关键技术手段 / 数据源)
2. **执行检索**: 引用 [[agent/skills/strategy/experience/references/retrieval_protocol.md|retrieval_protocol.md]] 中的 Subagent 调用模板, 传入 `phase="spec"` + `concern`: 策略特征关键词
3. **审阅结果**: 主进程过滤弱匹配
4. **内联注入**: 将相关经验以 `[历史经验]` 标注注入 SPEC 对应章节:
   - 失败经验 → `SPEC.10` 前视清单 / `SPEC.6` 回测约束
   - 成功经验 → `SPEC.4` 信号定义 / `SPEC.5` 数据合约 / `SPEC.7` rqalpha 集成
   - 理论经验 → `SPEC.2` 策略逻辑

   ```markdown
   > [历史经验] **[T+1 持仓]** — rqalpha 默认 T+1, 当日买入次日才能卖. 高频策略需 stock_t0=True 或改用 future
   > 来源: t_plus_1_constraint | 类别: 理论经验
   ```

5. **SPEC 末尾汇总**: 追加 `## 历史经验` 汇总表（标签 / 类别 / 注入位置 / 建议）
6. **记录引用**: 调用 `cite_experience.py`; 无匹配时记录检索范围和扫描条数

### §1.4 工具策略识别 (strategy 特有)

检测关键词: "跑不同参数" / "换因子再跑" / "框架" / "工具" → AskUserQuestion 确认.

确认为工具策略时 SPEC 必须包含:
1. header 标 `category: tool` + `research_type: <对应 *_research>` (见 §2.2)
2. 可变维度 (因子集 / 样本池 / 窗口等) 显式列出
3. 固定维度 (模型类型 / 损失函数 / 约束 等) 显式列出
4. **§8 rqalpha 集成细节** 说明工具策略如何在 RQAlphaPlusRunner 之上做参数循环 (典型: 多进程 ParameterSweepRunner 包装 N 个独立 run())

### §1.5 配套工具

| 工具 | 用途 | 用法 |
|------|------|------|
| [[agent/skills/strategy/spec/scripts/validate_spec.py\|validate_spec.py]] | 结构合规校验 9 类 (必填章节齐 + StrategyBase header 9 字段齐 + tags 4 必填取值合法 + 📖/[假设] 标注 + §4.3 锚点数 + §3 前视清单子段 ≥3 条 + §6 BacktestConstraints 子项齐 + §7 rqalpha 集成块齐 + matrix 引用存在) | `.venv/bin/python3 agent/skills/strategy/spec/scripts/validate_spec.py strategy/research/{user}/{category}/{name}/SPEC.md` |
| [[agent/skills/strategy/spec/scripts/post_spec_check.py\|post_spec_check.py]] | §4.1 强制深度回检 10 类 (§0 摘录 + §2↔§3 参数跨章节 + §4 预期指标范围 + §4.3 锚点页码 + §5↔§3 数据合约一致 + §3 前视清单覆盖 + §0 暂停/废弃一致 + §5 Task C 语义验证 + §6 BacktestConstraints mode 深检 + §7 rqalpha API 合法性) | `.venv/bin/python3 agent/skills/strategy/spec/scripts/post_spec_check.py strategy/research/{user}/{category}/{name}/SPEC.md` |

> 退出码: 0=PASS / 1=路径错 / 2=FAIL / 3=PASS_WITH_WARN. `--strict` 模式 WARN 也算失败.
>
> fixture 见 `scripts/fixtures/spec_pass.md` (合规) / `spec_fail.md` (故意缺章节, 验脚本捕获能力).

### §1.6 数据子助理 (auto-data-ops) 委派 — Task A 盘点 + Task C 语义验证

讨论数据需求时优先匹配本地缓存. **数据结构随管线迭代频繁变化** — 主 agent 不得预设数据源列表 / 路径结构 / 字段名 / 分区方式.

**默认路径**: 单字段 / 少量需求, 主 agent 直接调 `quant_core.data.adapter.MatrixCatalog.get_by_field(...)` 现场查.

**委派 auto-data-ops** 两种任务:

| 任务 | 触发 | 子任务输入 | 返回 |
|---|---|---|---|
| **Task A 数据可用性盘点** | `SPEC.5` 数据需求 ≥ 6 项 / 多源混合 / 上下文压力大 | 需求清单 (资产 / 字段 / 频率 / 区间 / 口径) | 每项 HIT / PARTIAL / MISS + 补齐源建议 |
| **Task C 字段语义 sample 验证** ⭐ | `SPEC.5` 含切片字段 / 切换数据源 | (matrix_name + `SPEC.4` 描述 + 1-2 个 sample) | 对每个 sample: matrix 值 / raw 同条件全行 / 切片推断 / 语义判定 ✅⚠️❌ |

**调用模板** — 用 Agent 工具 + `subagent_type="auto-data-ops"`, 描述任务类型 (A 或 C) + 输入. **不要在 AskUser 选项里列固定源名 / 路径示例**, 由 subagent 动态给出.

**主 agent 消化**:
- Task A: HIT → 写入 `SPEC.5`; PARTIAL → AskUser 确认补齐; MISS → AskUser 选源 → `/auto-data:{源}` 落数据 → 复验
- Task C: ✅ → `SPEC.5` 末尾追加 "语义验证记录"; ⚠️/❌ → AskUser: 改 `SPEC.4` 描述 vs 重 build matrix

**已知限制维护**: subagent 反馈某数据集缺预期字段 / 频率 → 在对应数据集 README "已知限制" 章节追加一行.

---

## §2 SPEC 文件规范 (文件格式与内容要求)

### §2.1 标题格式 (与 StrategyBase 注册字段一一对应)

SPEC header 必填字段, 与 `quant_core.strategy.StrategyBase` 子类的 `strategy_code` + `tags` (4 必填) **强制一一对应**. construct skill scaffold 直接从 header 提取生成 strategy.py, 零手工翻译.

```markdown
# SPEC — {strategy_name_snake}

> **用途**: 人与助理在动代码之前对齐逻辑的"合约文件".
>
> **★ StrategyBase 注册字段 (必填, 与 strategy.py Strategy 类一一对应)**:
> - **strategy_code**: `SECTOR_ROTATION_V1`        ← UPPER_SNAKE, 全局唯一索引, cache / standard 入库 key
> - **strategy_name**: `行业轮动策略`              ← 中文名, web 前端展示
> - **author**: `panyue`                           ← 与 strategy/research/{user}/ 目录一致
> - **version**: `0.1.0`                            ← SemVer, SPEC 每次 fork 同步 bump
> - **category**: `rotation`/`timing`/`enhancement`/`active`/`arbitrage`/`tool`   ← StrategyBase.tags.category, 影响 standard 入库目录
> - **horizon**: `D`/`W`/`M`/`Q`                    ← StrategyBase.tags.horizon, 持仓周期 / 调仓粒度
> - **asset**: `stock`/`sector`/`bond`/`commodity`/`fund`/`multi_asset`           ← StrategyBase.tags.asset, 资产范围
> - **turnover**: `low`/`mid`/`high`                ← StrategyBase.tags.turnover, 年化换手率档位
> - **description**: `一句话经济逻辑`               ← ≤ 80 字, web 前端摘要
>
> **★ SPEC 独有字段 (StrategyBase 无)**:
> - **来源类型**: `research_replication` / `self_designed` / `tool_framework`   ← 来源分类
> - **来源报告**: `{报告简称}（{机构}）`              ← 研报复现必须; 自研留空
> - **文献ID**: `{doc_id}`                            ← 研报复现必须; 从 prompt 透传, 用于 literature↔research 单向溯源
> - **策略族**: `{family_id}`                         ← 可选; 同机构系列研报标注
> - **研究类型 (research_type)**: `reproduction` (默认) / `exploration` / `fof_research` / ...   ← 详见 §2.2
```

> **命名规则**:
> - `strategy_name_snake` (目录名 + SPEC 文件名) 用 snake_case 全小写, 如 `sector_rotation` / `dual_ma_timing`
> - `strategy_code` 用 UPPER_SNAKE_CASE — 派生关系: `strategy_code = strategy_name_snake.upper() + "_V" + major_version`
> - 例: 目录 `strategy/research/panyue/rotation/sector_rotation/` ↔ `strategy_code = "SECTOR_ROTATION_V1"`

> **单策略 vs 多策略**:
> - **单策略**: SPEC header 字段对应**唯一** Strategy 类 (类名 `Strategy`)
> - **多策略**: header 对应**主策略**, 同 strategy.py 含其他 Strategy 子类 — 详见 §2.7

### §2.2 研究类型 (research_type)

研究类型决定该策略归档后的下游用途. archive skill 会将其同步到 `strategy/standard/catalog.yaml`, 供 auto-product:product-promote 检索时按 role 过滤.

| research_type | 用途 | 下游 product_role | 启动方式 |
|---|---|---|---|
| `reproduction` (默认) | 单一研究报告复现 | `strategy` (按需) | 现状, 无需特殊配置 |
| `exploration` | 探索性研究 (无原始报告) | `strategy` (按需) | 现状, 无需特殊配置 |
| `fof_research` | FOF 市场研究 → 产出赛道模板 | `track_template` | 阶段 4 主推 |
| `optimizer_research` | 优化器研究 | `optimizer` | 阶段 4 主推 |
| `attribution_research` | 归因器研究 | `attribution` | 阶段 4 主推 |
| `risk_research` | 风险评估器 | `risk` | 阶段 4 |
| `monitor_research` | 监控决策器 | `monitor` | 阶段 4 |
| `cost_research` | 交易 / 冲击成本模型 | `cost_model` | 阶段 4 |
| `seed` | MVP 启动种子 (人工预装) | 多种 | 标 `seed_note` 待覆盖 |

### §2.3 SPEC 章节清单 (10 个顶级整数章节)

> **编号约定**: SPEC 模板章节使用**纯整数顶级编号** (无 § 前缀, 无 .X 子嵌套), 引用时写 `SPEC.N`. skill 自身章节继续用 `§N`. 二者区分明确, 不再混淆.

SPEC.md 文档结构扁平化, 全部使用整数顶级章节. 触发条件汇总见 §3.4.

| SPEC 章节 | 内容 | 触发 | skill 内详述 |
|---|---|---|---|
| `SPEC.1 来源` | 报告标题/作者/地址/关键摘录/暂停/废弃 + 📖/[假设] 溯源标注 | research_replication 必填 | §2.4 |
| `SPEC.2 策略逻辑` | 市场低效来源 / 持续 / 失效条件 | 必填 | §2.5 |
| `SPEC.3 参数词汇表` | 含义/单位/当前值/约束 + 周期参数 | 必填 | §2.6 |
| `SPEC.4 信号定义 + 调仓` | 公式 + 伪代码 + 时间对齐 + 语义决策表 + 代码方向声明 + 调仓时点 + 买卖方向 | 必填 | §2.7 |
| `SPEC.5 数据合约` | rqalpha 字段 ↔ matrix unique_name + universe + 字段语义交叉验证 + 数据源切换对照 | 必填 | §2.8 |
| `SPEC.6 回测约束` | BacktestConstraints 7 项 (price_limit/suspension/st/delist/dividend/split/volume_limit_pct/slippage_bps) | 必填 | §2.9 |
| `SPEC.7 rqalpha 集成` | StrategyBase 类骨架 + handle_bar 频率 + 调仓时点 + 下单 API + run() 参数 + context 状态 | 必填 | §2.10 |
| `SPEC.8 策略集声明` | 多策略 / 工具策略子策略清单 | 条件 | §2.11 |
| `SPEC.9 回测区间与预期` | 起止 + initial_cash + benchmark + sharpe/maxdd/turnover/calmar/年化 + 中间验证锚点 | 必填 | §2.12 |
| `SPEC.10 前视偏差清单` | T+1 持仓 / 调仓边界 / 未来收益对齐 等泄露点 | 必填 | (基于 SPEC.4 自动生成) |

### §2.4 SPEC.1 来源 (含溯源标注)

研报复现策略 `SPEC.1` 必含: 报告标题 / 文献 ID / 作者 / 地址 / 复现起止 / 关键摘录 / 暂停 / 废弃状态. 自研 / 工具策略标 "自研" 或 "tool_framework".

**模板**: `templates/source_block.md`. 字段清单 — 报告标题 / 中文名 / 文献ID / 作者 / 地址 / 复现起止 / 关键摘录 (≥3 条带页码) / 暂停推进 + 原因 / 是否废弃 + 原因.

**溯源标注 (研报复现强制)**:
- 凡来自原文的参数 / 公式 / 设计决策必标 `📖 + 页码/章节`. 假设值标 `[假设]`. 实现细节 (变量名 / 框架选择) 不标.

| 实践 | good practice | bad practice |
|---|---|---|
| 原文参数 | 参数表行末加 `📖 p8 §3.1` | 无标注, 与实现者补充混淆 |
| 假设值 | 行末加 `[假设] 原文未指定` | 当作原文规定不标注 |
| 实现细节 | 不标 | 给变量名加 📖 (污染标注体系) |

**状态变更触发**:
- `SPEC.5` 数据合约缺口无法短期解决 → `暂停推进: 是`
- 多轮回测仍显著偏离原文且无修复路径 → `是否废弃: 是`
- **literature 解耦**: 策略的暂停 / 废弃状态**只**记录在本 SPEC 头部, **不**回写到文献池.

### §2.5 SPEC.2 策略逻辑

`SPEC.2` 必含: 市场低效来源, 为何持续, 何时失效. agent 追问"为什么", 不接受纯统计描述.

### §2.6 SPEC.3 参数词汇表 (含周期参数)

`SPEC.3` 列全部参数: 精确含义 / 单位 / 当前值 / 约束 / 📖/[假设] 标注.

**周期参数声明** (策略多周期协调):

| 周期类型 | SPEC.3 字段 | 消费方 |
|---|---|---|
| 调仓周期 | `rebal_period` (e.g. 月末 / 周末 / D) | strategy.py `handle_bar` 内自判 |
| 品种筛选更新周期 | `universe_refresh` (e.g. 月末更新 / 季度更新) | strategy.py before_trading |
| 资金再平衡周期 | `cash_rebalance` (e.g. 与调仓同步 / 独立月度) | strategy.py 内自判 |
| handle_bar 频率 | `handle_bar_frequency` (1d/1m/tick) | SPEC.7 集成细节; 当前 MatrixDataSource 仅 1d |

**规则**: 任一周期未说明 → AskUserQuestion. 周期间时序关系需 `SPEC.4` 明确.

### §2.7 SPEC.4 信号定义 + 调仓 (含语义决策表 + 代码方向声明)

`SPEC.4` 必含: 数学公式 + 伪代码 + 时间对齐声明 + 买卖方向 + 调仓时点逻辑. agent 对每个时间操作追问"T 时刻能用哪些数据".

**语义决策表** (research_replication 必填): 原文未明确但影响结果的实现选项, 必须显式记录消融决策.

| 实践 | good practice | bad practice |
|---|---|---|
| 信号口径 | 列 ≥ 2 种方案 + 选定理由 + 📖 标注 | 默认用"看起来更标准"的形式 |
| 数据源替代 | 列原源 vs 实际源, 标注语义差异 | 直接用可用源, 不记录差异 |
| 调仓时点 | 明确"T 月末信号 → T+1 月首交易日开盘买入" | 模糊写"月末调仓" |
| 未决项 | 标 `[待消融]` → construct 前 AskUser | 默认实现, 不暴露歧义 |

**代码方向声明** (强制): 凡涉及"排序方向 / 分组顺序 / 取负号 / 反向操作 / 买卖方向", **必须显式声明与 pandas / numpy / rqalpha API 默认行为的关系**.

| 场景 | SPEC 描述 | 默认行为 | 必须显式声明 |
|---|---|---|---|
| 排名方向 | "排名 1 = 因子最大" | pandas rank 升序 | `code: rank(ascending=False)` |
| 分组方向 | "组 0 = 多头" | pd.qcut 升序 | `code: N_GROUPS - 1 - pd.qcut(...)` |
| 信号符号 | "信号 > 0 看多" | 自然方向 | 信号正 → `order_target_percent(obid, +w)`; 负 → 清仓 / 做空 (`allow_short`) |
| pct_change | "T 月信号 → T+1 月收益" | 当期收益 | `code: returns.shift(-1)` |
| handle_bar 触发 | "月末调仓" | rqalpha 每日触发 | `init` 内 `context.last_rebal_month` + `handle_bar` 内自判 |

> 历史教训: 排名 / 信号方向声明缺失 → 实现反向 → 全程倒置回测. 具体案例见 `.data/experience/`.

### §2.8 SPEC.5 数据合约 (含字段交叉验证 + 数据源切换)

`SPEC.5` 描述 rqalpha 字段名 ↔ matrix unique_name 映射 + universe + 区间.

**字段语义交叉验证 (写入前强制)**: 写入字段映射前, 必须读 matrix `.md` 元数据, 验证 SPEC 标注语义与 `.md` 描述匹配.

**流程**:
1. 对每个 matrix 字段: `Read .data/matrix/<name>.md` (或 `grep` 检索)
2. 核对: 字段含义 / 单位 / 口径 / 频率 是否与 SPEC 预期一致
3. 不匹配 → `AskUserQuestion`
4. matrix 不存在 → 标注 `[缺]` + 数据缺口表

| 实践 | good practice | bad practice |
|---|---|---|
| 字段语义 | 读 .md 确认含义 + 单位 | 仅凭字段名推断 (字段名相似但语义不同的高频错误源) |
| 字段对照 | 列原研报源字段 vs 实际 matrix 字段 + 语义差异 | 直接套, 不记录差异 |
| 缺口处理 | 标 `[缺]` + 路由 `/auto-data:matrix-build` | 假设存在, construct 才发现 |

**数据源切换对照** (research_replication + 实际数据源 ≠ 原文数据源时必填):

`SPEC.5` 子段必含切换对照表 (原字段 / 实际字段 / 语义差异 / 影响评估), 重点 OHLCV / 复权 / 行业分类 / 指数成分.

**为什么必填**: 数据源差异是 align 阶段归因最大变量, 提前列差异避免 backtest / align 时从头猜.

### §2.9 SPEC.6 回测约束 (BacktestConstraints)

`SPEC.6` 用 `BacktestConstraints` 子配置形式列本策略需要的约束. **数据驱动**: 有数据则该约束生效, 无则降级为 `optimistic` 全关.

**SPEC 字段 ↔ Python dataclass 对应** (`quant_core/data/rqalpha_bridge/constraints.py`):

| SPEC.6 子项 | dataclass | mode 取值 | matrix 模式数据需求 |
|---|---|---|---|
| 价格约束 | `PriceLimitConfig` | `off` / `matrix` / `derived` | `limit_up_field` + `limit_down_field` (date×secucode) |
| 撮合-停牌 | `SuspensionConfig` | `off` / `matrix` / `derived_zero_volume` | `field` (date×secucode bool) |
| universe-ST | `STConfig` | `off` / `matrix` | `field` (date×secucode bool) |
| universe-退市 | `DelistConfig` | `off` / `matrix` | `field` (snapshot, secucode→delist 日) |
| 分红 | `DividendConfig` | `off` / `matrix` | `matrix_name` (事件流) |
| 拆股 | `SplitConfig` | `off` / `matrix` | `matrix_name` (事件流) |
| 单笔体量限制 | `BacktestConstraints.volume_limit_pct` (float / None) | None=关 / float | rqalpha 原生 |
| 滑点 | `BacktestConstraints.slippage_bps` (float) | 0=关 / float | rqalpha 原生 |
| 佣金乘数 | `commission_multiplier` (float) | 1.0=默认 / 自定义 | StrategyRunner 透传 rqalpha `stock_commission_multiplier` (仅缩放佣金, 不缩放印花税) |
| extra_mods | `extra_mods` (dict) | Python dict literal | StrategyRunner 透传 rqalpha mod 覆盖, 如 `{"sys_transaction_cost": {"pit_tax": True}}` |

**目标模式** (顶层选 1, 再覆盖单项): `realistic` (推荐生产) / `optimistic` (全关) / `strict` (要求全 matrix 数据).

**SPEC 必答 (每子项)**:
1. mode 选哪个? (off / matrix / derived / derived_zero_volume)
2. 选 matrix → 提供哪些 matrix unique_name?
3. 选 derived → 关键参数 (板别 % / 阈值) 是否沿用默认?
4. 约束**不开启时**的偏差方向 + 量级估计

**§6.5 commission 设置**: 声明 `commission_multiplier` 值 (StrategyRunner 自动解析). rqalpha 基础佣金率 = 0.0008/side, multiplier 仅缩放佣金不缩放印花税. 例: multiplier=1.875 → 双边 40bps (千四). 需说明与报告目标费率的偏差方向.

**§6.6 extra_mods (可选)**: 以 Python 代码块声明 `extra_mods = {...}`, StrategyRunner 用 `ast.literal_eval` 安全解析. 典型用例: `pit_tax=True` (印花税按政策时点适用).

完整 markdown 模板与 `realistic` / `optimistic` / `strict` 默认值见 `templates/backtest_constraints.md`.

### §2.10 SPEC.7 rqalpha 集成 (策略类骨架 + 调仓 + 下单 + run())

`SPEC §7` 必含 StrategyRunner / RQAlphaPlusRunner 的所有非默认参数 + 策略类的方法骨架, 让 construct skill 直接 scaffold `strategy.py` (含 prepare() hook + 8 元数据字段).

> **★ 单文件 strategy.py**: construct 产出**必须**是 `strategy.py` (StrategyBase 子类, 含 prepare() + handle_bar). 严禁产出 DataFrame 风格单文件 (e.g. `signal.py` / `backtest.py` / `pipeline.py`) — 这类形式无法走 rqalpha 事件驱动撮合, 前视防御丧失, 与 quant_core.strategy 工具链脱节. 回测由 StrategyRunner 编排 (SPEC 解析 → prepare() → RQAlphaPlusRunner).

**SPEC.7 内容清单**:

| 子项 | 必填内容 |
|---|---|
| 策略类骨架 | `class Strategy(StrategyBase)`: strategy_code / tags / init / before_trading / handle_bar / `_rebalance` 等自定义方法 (规范见 `templates/strategy_class_skeleton.md`) |
| handle_bar 频率 | `1d` 默认; 是否调 `history_bars(obid, window, fields)`; 是否用 `handle_tick` (当前 MatrixDataSource 不支持) |
| 调仓时点 | A. `context.scheduler.run_monthly(...)` (依赖 mod_scheduler) / B. `handle_bar` 内 `context.now` 自判 (推荐); 二选一 |
| 下单 API | `order_target_percent` / `order_target_portfolio` / `order_value` / `order_shares` 等选一, 按用途选 (规范见 `templates/order_api_table.md`) |
| run() 参数 | `start_date` / `end_date` / `initial_cash` / `benchmark` / `universe` / `frequency` / `commission_multiplier` / `log_level` / `matrix_root` / `stock_fields` / `constraints` (见 §2.9) / `extra_mods` / `plot` |
| context 状态字段 | rqalpha 注入: `portfolio` / `now` / `universe` / `run_info` 等; 自定义: 策略 `init` 写入 (`universe_obid` / `last_rebal_month` / 等) |

完整骨架 + run() 调用模板见 `templates/rqalpha_integration.md`.

### §2.11 SPEC.8 策略集声明 (条件触发)

**触发**: (单 strategy.py 内含 ≥ 2 个 Strategy 类) **OR** (`research_type ∈ {fof_research / tool_framework / risk_research / ...}` 等需多子策略组合的类型).

**SPEC.8 内容**: 子策略清单 + 各类元信息 (标识符 / 中文名 / category / 一句话用途).

**核心约束**:
- 主类必须命名为 `Strategy` (与 header 字段对应)
- 各子 Strategy 共享 author / market, strategy_code 全局唯一
- 标识符 snake_case, 与归档后目录名一致

完整模板见 `templates/multi_strategy_declaration.md`.

### §2.12 SPEC.9 回测区间与预期 (含中间锚点)

`SPEC.9` 必含: 起止日期 / `initial_cash` / `benchmark` / 预期 sharpe / maxdd / turnover / calmar / 年化 / 中间验证锚点.

**预期范围**: 即异常检测基线, **必须确认**. AskUserQuestion 追问合理范围.

**中间验证锚点 (研报复现必填)**: 嵌入原文表格数值 (关键年份累计收益 / 月度最大回撤 / 单期换手率等) 作为终态回测之外的多层验证证据.

**★ 锚点验证阶段归属**:
- ❌ spec / construct skill **不验**锚点数值
- ✅ align(full) skill **统一对账** — 跑 RQAlphaPlusRunner.run() 后与 `SPEC.9` 锚点 + 预期区间一并对比

**为什么**: construct 不对结果数值负责. 若锚点在 construct 就 stop, 会因数据源 / 实现细节差异反复 abort. align(full) 是数值偏离的唯一仲裁点.

---

## §3 对话引导 (SPEC 编写过程中)

> **§3.1 代码方向声明 已合入 §2.7** (与 SPEC.4 信号定义同源, 避免双处维护).

### §3.1 算子术语对齐 (强制)

quant_core 维护共享算子库 (markdown 公式描述, 见 `quant_core/factor/ops/operators/*.md` + `catalog.yaml` 的 semantic_aliases). `SPEC.4` 中每个金融指标必须与算子库语义对齐:

1. 查 `quant_core/factor/ops/catalog.yaml` 的 `semantic_aliases` 找 canonical 算子名
2. **匹配到** → 用 canonical 名; 发现新别名 → 完成后 `/auto-factor-replicate:ops --action alias-update`
3. **未匹配到** → 完成后 `/auto-factor-replicate:ops --action operator-add` 提议新算子
4. **禁止**同一指标用不同名称

> P8 算子是公式文档不是 API: agent 看 markdown 公式自己生成 pandas/numpy 代码.

### §3.2 rqalpha API 对齐 (强制)

`SPEC.4` 信号定义 + `SPEC.7` 集成细节中提到的 rqalpha API 必须验证:

1. **下单 API** — 落 `rqalpha.apis.order_* / order_target_*`. 不允许在 SPEC 出现 "rqalpha 不存在的方法名".
2. **数据 API** — `history_bars(obid, bar_count, frequency, fields, skip_suspended=...)`. 验证 `fields` 参数对应 MatrixDataSource 实际可提供的字段 (open/high/low/close/volume/total_turnover/prev_close + 启用 price_limit 时含 limit_up/limit_down).
3. **scheduler API** — 通过 `context.scheduler.run_*`, 不能顶层 `from rqalpha.apis import scheduler` (rqalpha 5.x 不导出).
4. **context 字段** — 见 §2.10 模板; 不允许调 SPEC 未声明的 context 字段.

不确定时调用 `Bash`: `.venv/bin/python3 -c "from rqalpha.apis import {API}; print({API})"` 现场验证.

### §3.3 ASK 触发点 (语义模糊)

- 模糊时间概念 ("最近的数据") → 追问具体时长
- 多种合理实现方式 → 列 2-3 方案比较
- 未提及预期收益范围 → 追问合理 sharpe / maxdd / calmar / turnover 范围
- 数据缺口 → 排除品种还是替代数据
- 逻辑自相矛盾 → 指出矛盾点
- 同系列策略参数冲突 → 列差异请用户确认
- `SPEC.6` 约束选项未声明 → 追问每项 mode (尤其 price_limit / suspension / volume_limit_pct)
- `SPEC.7` 下单 API 未声明 → 追问 order_target_percent vs order_target_portfolio vs order_value
- **跨报告方法/参数依赖**: 研报中明确提到某方法、模型、参数取值、数据处理流程等依赖于其他报告 (如 "详见 XX 报告" / "沿用 XX 的方法" / "参数取自 XX") → 停下来提醒用户该依赖关系, AskUserQuestion: (1) 列出被引用报告的标题/描述 (2) 询问是否需要将被引用报告关联到当前研究 (入文献池 + SPEC.1 追加引用) (3) 请用户提供被引用报告的 PDF 地址或文件路径. 目的: 避免方法/参数缺失上下文导致实现偏差

### §3.4 内部流程条件触发清单 (SPEC 章节是否触发的判定)

SPEC 编写过程中, agent 必须按策略属性判定以下章节是否触发. 触发条件命中 → 对应 SPEC 章节必填; 未触发 → 跳过.

| 触发条件 | 触发判定来源 | 触发后必填 SPEC 章节 | skill 内详述 |
|---|---|---|---|
| 研报来源 | header `来源类型 = research_replication` | `SPEC.1` 来源 + 溯源标注; `SPEC.4` 语义决策表; `SPEC.9` 中间锚点 | §2.4 / §2.7 / §2.12 |
| 数据源切换 | 实际数据源 ≠ 原研报数据源 | `SPEC.5` 数据源切换对照表 | §2.8 |
| matrix 字段缺口 | `SPEC.5` 引用字段不存在 | `[缺]` 标注 + 数据缺口表 → 路由 `/auto-data:matrix-build` | §2.8 |
| 多策略 / 工具策略 | strategy.py 内 ≥ 2 个 Strategy 类 OR `research_type ∈ {tool_framework / fof_research / ...}` | `SPEC.8` 策略集声明 | §2.11 |
| handle_bar 频率 ≠ 1d | `SPEC.7` 声明 1m / tick | 验证当前 MatrixDataSource 支持度 + 改用 1d 兜底 | §2.10 |
| 调仓时点 = scheduler | `SPEC.7` 选项 A (mod_scheduler) | 显式声明 mod_scheduler 启用 + 备选 B 兜底 | §2.10 |

**回检**: §4.1 强制回检阶段, agent 走查本表, 触发条件命中但相应 SPEC 章节未填 → FAIL.

---

## §4 完稿流程 (SPEC 初稿完成后)

### §4.1 强制回检（不可跳过）

SPEC 初稿完成后, 生成确认摘要之前:

**自动化回检 (必跑)**:
```bash
# 1. 结构合规校验 (9 类)
.venv/bin/python3 agent/skills/strategy/spec/scripts/validate_spec.py \
    strategy/research/{user}/{category}/{name}/SPEC.md

# 2. 深度内容回检 (10 类)
.venv/bin/python3 agent/skills/strategy/spec/scripts/post_spec_check.py \
    strategy/research/{user}/{category}/{name}/SPEC.md
```

二者退出码 ≠ 0 → 停止 + 修正 SPEC + 重跑直至 PASS (或 PASS_WITH_WARN 经用户授权放行).

**人工回检 (脚本兜不住的判断)**:
1. 重新通读原始来源
2. 逐章对照: 参数值 / 公式 / 筛选条件 / 执行价格 / 周期时序
3. 来源溯源检查 (研报复现): 📖 标注是否完整、[假设] 是否标记
4. **`SPEC.6` 约束完整性检查**:
   - 每个 BacktestConstraints 子项是否有 mode 选项
   - matrix 模式是否列出具体 matrix unique_name
   - off 模式是否标注偏差方向 / 量级
5. **`SPEC.7` 集成细节完整性检查**:
   - handle_bar 频率是否声明
   - 下单 API 选择是否明确
   - run() 参数表是否齐全 (start/end/initial_cash/benchmark/universe/constraints 必填)
   - 是**单文件 strategy.py** (StrategyBase 子类 + prepare() hook; 绝不允许 signal.py / backtest.py / pipeline.py 等 DataFrame 风格)
6. **历史经验交叉检查**: 对照 §1.3 检索到的历史经验, 确认 SPEC 中是否已采纳; 遗漏的在此补充
7. 遗漏 → 直接补充; 模糊 → AskUserQuestion

```
【SPEC 回检报告】
✅ 已覆盖: [关键点]
⚠️ 新补充: [回检中补充的内容]
❓ 待确认: [需用户澄清的点]
脚本输出: validate_spec={PASS/PASS_WITH_WARN/FAIL} / post_spec_check={PASS/PASS_WITH_WARN/FAIL}
```

### §4.2 文献池与研究阶段解耦 (不再有文献回写)

**已废弃**: SPEC 写入磁盘后**不再**调 `pm.link_strategy()` 把策略状态回写到文献池.

**理由**:
- 文献池只记录"研报本身在研究队列里的位置" (triage/research/discard 三态)
- 策略是否真正存在由 `strategy/research/<author>/<cat>/<strategy_name>/` 目录的存在性反映
- 策略的研究阶段 (researching/standardized/paused/abandoned) 由 SPEC.md 头部 (`暂停推进` / `是否废弃`) + `strategy/standard/catalog.yaml` 记录

**SPEC.md `文献ID` 字段的作用**:
- 仅作为**单向引用** — 策略知道自己源于哪篇研报
- 文献池**不知道**策略存在 — 反向查询走"扫 `strategy/research/*/SPEC.md` 的 `文献ID` 字段"

**例外**: 整篇研报判定为"无价值不再追":
```python
from agent.skills.literature.literature.pool_manager import PoolManager
PoolManager().discard_from_any(doc_id, reason="...")
```

### §4.3 确认门控

回检通过后, 用户逐项确认:

```
【SPEC 确认请求】
SPEC.1 来源: [研报标题/自研/tool] ✓/✗
SPEC.2 策略逻辑: [总结] ✓/✗
SPEC.3 参数: [关键参数 + 周期] ✓/✗
SPEC.4 信号 + 调仓: [公式 + 买卖方向 + 调仓时点 + 语义决策] ✓/✗
SPEC.5 数据合约: [matrix 字段 + universe + 字段交叉验证] ✓/✗
SPEC.6 回测约束: [price_limit/suspension/volume/slippage 配置摘要] ✓/✗
SPEC.7 rqalpha 集成: [handle_bar 频率 / 下单 API / 调仓时点 / 双文件] ✓/✗
SPEC.9 回测预期: [区间 + sharpe/maxdd/turnover + 中间锚点] ✓/✗
SPEC.10 前视清单: [N 项] ✓/✗
历史经验: [N 条匹配, M 条内联] ✓/✗
触发章节: [SPEC.8 按 §3.4 触发条件勾选] ✓/✗
```

### §4.4 确认后路由

- **有研报来源** (`research_replication`) → AskUserQuestion: "先做 [[agent/skills/strategy/align/SKILL.md|align]] `--mode spec-only` 对齐, 还是直接 [[agent/skills/strategy/construct/SKILL.md|construct]]?"
- **自研** (`self_designed`) → 推荐 [[agent/skills/strategy/construct/SKILL.md|construct]]
- **工具策略** (`tool_framework`) → 推荐 [[agent/skills/strategy/construct/SKILL.md|construct]] (scaffold 时需指定 `--mode tool`)

---

## §5 关联资源

| 类型 | 资源 | 用途 |
|------|------|------|
| 脚本 (本 skill) | [[agent/skills/strategy/spec/scripts/validate_spec.py\|validate_spec.py]] | SPEC.md 结构合规校验 9 类 (§1.5 / §4.1) |
| 脚本 (本 skill) | [[agent/skills/strategy/spec/scripts/post_spec_check.py\|post_spec_check.py]] | 10 类深度内容回检 (§1.5 / §4.1) |
| 脚本 (跨 skill) | [[agent/skills/strategy/align/scripts/spec_diff.py\|spec_diff.py]] | align(full) 锚点对账 (§2.12) |
| 模板 | `templates/source_block.md` | SPEC.1 来源 + 溯源标注 (§2.4) |
| 模板 | `templates/backtest_constraints.md` | SPEC.6 BacktestConstraints 模板 + 3 套默认值 (§2.9) |
| 模板 | `templates/strategy_class_skeleton.md` | SPEC.7 StrategyBase 类骨架 (§2.10) |
| 模板 | `templates/order_api_table.md` | SPEC.7 下单 API 规范 (§2.10) |
| 模板 | `templates/rqalpha_integration.md` | SPEC.7 rqalpha 集成完整骨架 (§2.10) |
| 模板 | `templates/multi_strategy_declaration.md` | SPEC.8 多策略声明模板 (§2.11) |
| fixture | `scripts/fixtures/spec_pass.md` / `spec_fail.md` | 校验脚本 fixture (§1.5) |
| skill (下游) | [[agent/skills/strategy/construct/SKILL.md\|construct]] | 主线下一步 (§4.4) |
| skill (下游) | [[agent/skills/strategy/align/SKILL.md\|align]] | spec-only 对齐 (§4.4) |
| reference (跨 skill) | [[agent/skills/strategy/experience/references/retrieval_protocol.md\|retrieval_protocol.md]] | 经验前视检索协议 (§1.3) |
| Subagent | `auto-data-ops` (Task A / Task C) | 数据盘点 / 字段语义验证 (§1.6) |
| Subagent | `quant-spec-auditor` | spec-only 增强审计 (由 align §2.1 调度) |
| Python API | `quant_core.strategy.StrategyBase` (含 8 元数据 + tags + prepare/init/handle_bar) | SPEC header → strategy.py 落点 (§0 / §2.1) |
| Python API | `quant_core.strategy.RQAlphaPlusRunner` | SPEC §4/§5/§6/§7 → run() 参数化执行入口 (§0 / §2.10) |
| Python API | `quant_core.data.rqalpha_bridge.BacktestConstraints` (+ 子配置) | SPEC §6 落点 (§2.9) |
| Python API | `quant_core.data.adapter.MatrixCatalog` | 数据可用性盘点 (§1.6) |
| Python API | `rqalpha.apis.*` (order_target_percent / history_bars / scheduler) | SPEC §7 引用 API 校验 (§3.2) |
| Python API | `quant_core.factor.ops` + `operators/*.md` + `catalog.yaml` | 算子术语对齐 (§3.1) |
| 派生产物 | `strategy/research/{user}/{category}/{name}/SPEC.md` | 本 skill 主输出 |
| 派生产物 | `strategy/standard/catalog.yaml` | 策略族检测扫盘源 (§1.2) |
| 文献池入口 | `.data/literature/catalog/manual/index.csv` + `.data/literature/docs/manual/` | 研报入池前置 (§1.1) |
| 文献池工具 | `agent.skills.shared.literature.pool_manager.PoolManager` | triage → research promote / discard (§1.1 / §4.2)
