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
2. **可直接喂给 RQAlphaPlusRunner.run() 跑通** — SPEC §5 数据合约 + §6 约束声明 + §7 集成细节 三段一起决定 `run()` 的完整参数字典. construct skill scaffold 据此生成 strategy.py + run.py.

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

> **literature 与研究阶段解耦**: 文献池只负责"这篇研报是否在研究队列里 (triage/research/discard 三态)", **不**记录"基于该研报的策略目前处于什么研究阶段". research 是否真正发生由 `strategy/research/<name>/` 目录的存在性反映, 不在文献池冗余.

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

> **派生索引维护**: `strategy/standard/catalog.yaml` 由 standard skill 完稿时调用 rebuild 自动维护. research 策略**无独立索引文件**.

### §1.3 历史经验检索 (不可跳过)

每次执行 spec skill 时, 必须在编写 SPEC 前检索历史经验库, 将相关经验前置注入.

**检索流程**:

1. **提取策略特征**: 从用户输入/研报中提取 (策略类型 / 资产类型 / 调仓频率 / 关键技术手段 / 数据源)
2. **执行检索**: 引用 `agent/skills/strategy/experience/references/retrieval_protocol.md` 中的 Subagent 调用模板, 传入 `phase="spec"` + `concern`: 策略特征关键词
3. **审阅结果**: 主进程过滤弱匹配
4. **内联注入**: 将相关经验以 `[历史经验]` 标注注入 SPEC 对应章节:
   - 失败经验 → §3 信号定义 (前视清单子段) / §6 约束声明
   - 成功经验 → §3 信号定义 / §5 数据合约 / §7 rqalpha 集成
   - 理论经验 → §1 经济逻辑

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
| `scripts/validate_spec.py` | 结构合规校验 9 类 (必填章节齐 + StrategyBase header 9 字段齐 + tags 4 必填取值合法 + 📖/[假设] 标注 + §4.3 锚点数 + §3 前视清单子段 ≥3 条 + §6 BacktestConstraints 子项齐 + §7 rqalpha 集成块齐 + matrix 引用存在) | `.venv/bin/python3 agent/plugins/auto-strategy/skills/spec/scripts/validate_spec.py strategy/research/{user}/{category}/{name}/SPEC.md` |
| `scripts/post_spec_check.py` | §4.1 强制深度回检 10 类 (§0 摘录 + §2↔§3 参数跨章节 + §4 预期指标范围 + §4.3 锚点页码 + §5↔§3 数据合约一致 + §3 前视清单覆盖 + §0 暂停/废弃一致 + §5 Task C 语义验证 + §6 BacktestConstraints mode 深检 + §7 rqalpha API 合法性) | `.venv/bin/python3 agent/plugins/auto-strategy/skills/spec/scripts/post_spec_check.py strategy/research/{user}/{category}/{name}/SPEC.md` |

> 退出码: 0=PASS / 1=路径错 / 2=FAIL / 3=PASS_WITH_WARN. `--strict` 模式 WARN 也算失败.
>
> fixture 见 `scripts/fixtures/spec_pass.md` (合规) / `spec_fail.md` (故意缺章节, 验脚本捕获能力).

### §1.6 数据子助理 (auto-data-ops) 委派 — Task A 盘点 + Task C 语义验证

讨论数据需求时优先匹配本地缓存. **数据结构随管线迭代频繁变化** — 主 agent 不得预设数据源列表 / 路径结构 / 字段名 / 分区方式.

**默认路径**: 单字段 / 少量需求, 主 agent 直接调 `quant_core.data.adapter.MatrixCatalog.get_by_field(...)` 现场查.

**委派 auto-data-ops** 两种任务:

| 任务 | 触发 | 子任务输入 | 返回 |
|---|---|---|---|
| **Task A 数据可用性盘点** | SPEC §5 数据需求 ≥ 6 项 / 多源混合 / 上下文压力大 | 需求清单 (资产 / 字段 / 频率 / 区间 / 口径) | 每项 HIT / PARTIAL / MISS + 补齐源建议 |
| **Task C 字段语义 sample 验证** ⭐ | SPEC §5 含切片字段 / 切换数据源 | (matrix_name + SPEC §3 描述 + 1-2 个 sample) | 对每个 sample: matrix 值 / raw 同条件全行 / 切片推断 / 语义判定 ✅⚠️❌ |

**调用模板** — 用 Agent 工具 + `subagent_type="auto-data-ops"`, 描述任务类型 (A 或 C) + 输入. **不要在 AskUser 选项里列固定源名 / 路径示例**, 由 subagent 动态给出.

**主 agent 消化**:
- Task A: HIT → 写入 SPEC §5; PARTIAL → AskUser 确认补齐; MISS → AskUser 选源 → `/auto-data:{源}` 落数据 → 复验
- Task C: ✅ → SPEC §5 末尾追加 "语义验证记录"; ⚠️/❌ → AskUser: 改 SPEC §3 描述 vs 重 build matrix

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

### §2.3 必填章节

| SPEC 章节 | 内容 | AI 行为 |
|------|------|--------|
| §0 来源 | 报告标题 / 作者 / 地址 / 关键摘录 / 暂停 / 废弃状态 | **研报复现必填**; 自研标注 "自研" |
| §1 经济逻辑 | 市场低效来源, 为何持续, 何时失效 | 追问 "为什么", 不接受纯统计描述 |
| §2 参数词汇表 | 精确含义 / 单位 / 当前值 / 约束 | 举反例求证歧义; 追问所有周期参数 |
| §3 信号定义 + 买卖点 + **前视清单子段** | 数学公式 + 伪代码 + 时间对齐 + 下单方式声明 + §3.末尾 前视清单 ≥ 3 条 (T+1 持仓 / 调仓边界 / 未来收益) | 对每个时间操作追问 "T 时刻能用哪些数据"; 信号定义后自动生成前视清单子段 |
| §4 回测区间与预期 | 起止日期 / 初始资金 / benchmark / 预期 sharpe/maxdd/turnover/calmar/年化 | **必须确认**, 范围即异常检测基线 |
| §4.3 中间锚点 | 原文表格 → 中间产物对齐证据 | **研报复现必填**; 自研跳过; 详见 §2.6 |
| §5 数据合约 | rqalpha 字段名 ↔ matrix unique_name, universe, 区间 | 用现有数据验证可读性 (§1.6 Task A) |
| ⭐ §6 回测约束声明 | BacktestConstraints 7 项 (price_limit / suspension / st / delist / dividend / split / volume_limit_pct + slippage_bps) | 跟数据可得性挂钩 (见 §2.8) |
| ⭐ §7 rqalpha 集成细节 | handle_bar 频率 / scheduler / 下单 API / context 状态 / commission / extra_mods | 跟 §3 信号定义打通 (见 §2.9) |

### §2.4 来源章节格式 (研报复现, SPEC §0)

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

> **暂停 vs 废弃**: 暂停 (paused) 是临时阻塞, 条件解除后可恢复; 废弃 (abandoned) 是永久终止. 同一策略不应同时标两者, abandoned 优先.

> **状态变更规则**:
> - `§5 数据合约` 发现数据缺口无法短期解决 → `暂停推进: 是`
> - 多轮回测仍显著偏离论文且无修复路径 → `是否废弃: 是`
>
> **literature 解耦**: 策略的暂停 / 废弃状态**只**记录在本 SPEC.md 头部, **不**回写到文献池.

### §2.5 来源溯源标注 (研报复现必须)

每个来自原文的参数值 / 公式 / 设计决策都必须标注出处, 区分 "原文规定" 和 "实现者补充".

**标注格式**: `📖` + 页码 / 章节号. 参数表: `📖 p8 §3.1`; 公式后: `（📖 p12 公式(5)）`; 无出处不标注 (即为实现者补充); 假设值标 `[假设]`.

**标注范围**: 仅标原文明确给出的内容 (参数值 / 公式 / 筛选条件 / 经济逻辑 / 频率区间), 不标实现细节 (变量名 / 框架选择 / 性能优化).

```markdown
| `rebal_period` | 月 | 调仓周期 | 月度末 | — | 📖 p8 §3.1 |
| `top_n_sectors` | — | 持有行业数 | 3 | >0 | 📖 p10 表3 |
| `risk_free_rate` | 年化 | 无风险利率 | 0.025 | >=0 | [假设] 原文未指定 |
```

### §2.6 中间验证锚点 (研报复现必须)

研报复现要求 SPEC §4.3 嵌入原文表格数值作为中间锚点 (e.g. 关键年份的累计收益 / 月度最大回撤 / 单期换手率), 作为终态回测之外的多层验证证据.

**★ 锚点验证阶段归属**:
- ❌ spec / construct skill **不验**锚点数值 (construct 仅验代码可跑通 + BacktestResult 结构合规)
- ✅ align(full) skill **统一对账**锚点 — 跑 RQAlphaPlusRunner.run() 后与 SPEC §4.3 + §4 预期区间一并对比

**为什么**: construct 不对结果数值负责. 若锚点在 construct 阶段就 stop, 会因数据源 / 实现细节差异反复 abort. align(full) 是数值偏离的唯一仲裁点.

**完整规范**: `references/intermediate_anchors.md`.

### §2.7 数据源切换对照表 (SPEC §5 条件触发, research_replication + 切换源时必填)

**触发**: SPEC 来源类型 = `research_replication` 且实际数据源 ≠ 原研报数据源 (单数据源同源复现无需本段).

**模板内容**: 列 (原字段 / 实际字段 / 语义差异 / 影响评估), 重点是 OHLCV / 复权 / 行业分类 / 指数成分 等可能产生口径差的字段.

**为什么必填**: 数据源差异是 align 阶段差距归因最大变量, 提前列差异避免 backtest / align 时从头猜.

### §2.8 回测约束声明 (SPEC §6 章节模板, ⭐ 新增重点)

SPEC §6 必须用 BacktestConstraints 子配置形式列出本策略需要的约束. **数据驱动**: 用户能提供数据则该约束生效, 不能则降级为乐观无约束 (跟 `BacktestConstraints.optimistic()` 一致).

**SPEC 字段 ↔ Python dataclass 对应** (`quant_core/data/rqalpha_bridge/constraints.py`):

| SPEC §6 子项 | dataclass | mode 取值 | matrix 模式数据需求 |
|---|---|---|---|
| §6.1 price_limit | `PriceLimitConfig` | `off` / `matrix` / `derived` | `limit_up_field` + `limit_down_field` (date×secucode) |
| §6.2 suspension | `SuspensionConfig` | `off` / `matrix` / `derived_zero_volume` | `field` (date×secucode bool) |
| §6.3 st | `STConfig` | `off` / `matrix` | `field` (date×secucode bool) |
| §6.3 delist | `DelistConfig` | `off` / `matrix` | `field` (snapshot, secucode→delist 日) |
| §6.4 dividend | `DividendConfig` | `off` / `matrix` | `matrix_name` (事件流) |
| §6.4 split | `SplitConfig` | `off` / `matrix` | `matrix_name` (事件流) |
| §6.2 volume_limit_pct | `BacktestConstraints.volume_limit_pct` (float 或 None) | None=关 / float | rqalpha 原生, 无需新数据 |
| §6.2 slippage_bps | `BacktestConstraints.slippage_bps` (float) | 0=关 / float | rqalpha 原生, 无需新数据 |

```markdown
## §6 回测约束声明

**目标模式**: `realistic` (推荐生产复现用; 等价 `BacktestConstraints.realistic()`) / `optimistic` (M2 兼容, 全关; 等价 `BacktestConstraints.optimistic()`) / `strict` (要求全 matrix 数据, 等价 `BacktestConstraints.strict(...)`)

### §6.1 价格约束 (PriceLimitConfig)
- mode: `derived`  (用 prev_close × 板别 % 推算, 不需新数据)
- board_pcts: 默认 (主板 ±10% / 创业板 ±20% / 科创板 ±20% / 北交所 ±30%)
- 备选 matrix 模式: 如有 `<source>_cn_eq_stock_quote_1d_limit_up/down` 字段则切 `matrix`, 填 `limit_up_field` + `limit_down_field`

### §6.2 撮合约束 (SuspensionConfig + volume_limit_pct + slippage_bps)
- suspension.mode: `derived_zero_volume`  (volume=0/NaN 推断停牌)
  - 备选 matrix 模式: `field=<source>_cn_eq_stock_extra_1d_is_suspended`
- volume_limit_pct: `0.05`  (单笔成交 ≤ 当日总量 5%)
- slippage_bps: `2.0`  (千分之 0.2 价格滑点)

### §6.3 universe 过滤 (STConfig + DelistConfig)
- st.mode: `off`  (M2 暂无 is_st matrix; 接入后切 matrix, 填 `field`)
- delist.mode: `off`  (M2 暂无 delistdate matrix; 接入后切 matrix, 填 `field`)

### §6.4 分红 / 拆股 (DividendConfig + SplitConfig)
- dividend.mode: `off` (matrix 暂用后复权 close, NAV 含分红; 接入事件流后切 matrix, 填 `matrix_name`)
- split.mode: `off`
```

**每项约束 SPEC 必答**:
1. mode 选哪个? (off / matrix / derived / derived_zero_volume)
2. 选 matrix → 提供哪些 matrix unique_name?
3. 选 derived → 关键参数 (板别 % / 阈值) 是否沿用默认?
4. 该约束**不开启时**的偏差方向 + 量级估计 (e.g. "停牌不接入 → 选股策略偏乐观 1-2%")

### §2.9 rqalpha 集成细节 (SPEC §7 章节模板, ⭐ 新增重点)

SPEC §7 必须列出 RQAlphaPlusRunner.run() 的所有非默认参数 + 策略类的方法骨架, 让 construct skill 能直接 scaffold strategy.py + run.py.

```markdown
## §7 rqalpha 集成细节

### §7.1 策略类方法骨架 (StrategyBase 子类)

```python
class Strategy(StrategyBase):
    strategy_code = "SECTOR_ROTATION_V1"
    tags = {"category": "rotation", "horizon": "M", "asset": "sector", "turnover": "mid"}

    def init(self, context):
        # 初始化 universe / 参数 / 状态
        context.universe_obid = [...]
        context.lookback = 60
        context.top_n = 3
        # 调仓时点: 月末最后一根 bar
        context.last_rebal_month = None

    def before_trading(self, context):
        # 可选: 每日开盘前预计算 (e.g. 刷新动量打分)
        pass

    def handle_bar(self, context, bar_dict):
        # 每根 bar 触发; 用 context.now 判断是否调仓时点
        if context.now.month != context.last_rebal_month:
            self._rebalance(context)
            context.last_rebal_month = context.now.month

    def _rebalance(self, context):
        # 自定义方法: 计算目标权重, 下单
        from rqalpha.apis import order_target_percent, history_bars
        # ...
        for obid, w in target_weights.items():
            order_target_percent(obid, w)
```

### §7.2 handle_bar 频率
- **frequency**: `1d` (默认; 也支持 `1m` / `tick`, 当前 MatrixDataSource 仅 1d)
- **handle_bar 中是否需要调 history_bars?** 是 / 否
  - 是: 列出每次调用的 (obid / window / fields)
- **是否用 handle_tick** (tick 级回测)? 是 / 否 (当前 MatrixDataSource 不支持 tick, 强制 否)

### §7.3 调仓时点 (init 内 scheduler 或 handle_bar 内自判)
- 选项 A: `context.scheduler.run_monthly(self._rebal, tradingday=-1)` (每月末)
- 选项 B: handle_bar 内用 `context.now` 自判 (推荐, 不依赖 mod_scheduler)
- 本策略选: __

### §7.4 下单方式 (rqalpha.apis.order_*)

| 用途 | API | SPEC 选择 |
|---|---|---|
| 按比例下单 (个股) | `order_percent(obid, pct)` | □ |
| 按市值下单 | `order_value(obid, cash)` | □ |
| 目标持仓比例 (推荐) | `order_target_percent(obid, pct)` | ☒ |
| 目标持仓市值 | `order_target_value(obid, value)` | □ |
| 批量目标组合 (推荐多标的) | `order_target_portfolio(target_dict)` | □ |
| 按股数 | `order_shares(obid, n)` | □ |

### §7.5 RQAlphaPlusRunner.run() 参数清单 (run.py scaffold 用)

```python
result = Strategy().run(
    start_date="2018-01-01",
    end_date="2024-12-31",
    initial_cash=10_000_000,            # 初始资金
    benchmark="000300.XSHG",            # 基准 obid; None 不算超额
    universe=[...],                     # 限定加载的 obid 列表 (节省内存); None=全市场
    frequency="1d",                     # 1d (当前唯一支持)
    commission_multiplier=1.0,          # 佣金倍数 (1.0=万三佣金 + 千一印花税)
    log_level="error",                  # verbose/info/warning/error
    matrix_root=None,                   # matrix 根目录, None=用 MatrixAdapter 默认 (.data/matrix)
    stock_fields=None,                  # 覆盖默认字段映射 (default_mapping.yaml); 部分覆盖即可
    index_fields=None,
    listed_date_mapping=None,
    constraints=BacktestConstraints.realistic(),   # 见 §6
    extra_mods=None,                    # 自定义 rqalpha mod 配置
    plot=False,                         # sys_analyser 是否出图
)
```

### §7.6 context 状态字段

策略代码可在 init/before_trading/handle_bar 中读写以下 context 字段:

| 字段 | 来源 | 用途 |
|---|---|---|
| `context.portfolio.cash` | rqalpha 注入 | 当前现金 |
| `context.portfolio.market_value` | rqalpha 注入 | 持仓市值 |
| `context.portfolio.total_value` | rqalpha 注入 | 组合总市值 |
| `context.portfolio.positions` | rqalpha 注入 | dict[obid → Position] |
| `context.now` | rqalpha 注入 | 当前 datetime |
| `context.universe` | rqalpha 注入 | 当前订阅集合 |
| `context.run_info` | rqalpha 注入 | start/end/frequency/run_type 等只读 |
| `context.<自定义>` | 策略 init 写 | 自定义状态 (universe_obid / 参数 / 上次调仓日 等) |
```

> **§3 末尾"前视清单"子段建议** (原 §6 前视清单内容并入此处):
> ```markdown
> ### §3.X 前视清单 (≥3 条)
> - [ ] T+1 持仓时序: 信号生效时点是次根 bar, 不能用信号日开盘价撮合
> - [ ] 调仓时点: 用 `context.now` 判断, 不能用未来信息
> - [ ] 未来收益对齐: history_bars 物理切片到 t, 不含 t+1
> ```

### §2.10 多策略声明 (跨章节, 条件触发)

**触发**: 单 strategy.py 内含 ≥ 2 个 Strategy 类 (e.g. 一篇研报多子策略 / 对照实验 / 参数变体).

**模板** (在 SPEC §2 或 §3 范围内列子策略清单):
```markdown
### §2.x 子策略清单

| 标识符 | 中文名 | 类型 | 说明 |
|--------|--------|------|------|
| `timing_macro` | 宏观择时 | timing | 基于利差信号 |
| `timing_vol` | 波动率择时 | timing | 基于隐含波动率 |
```

**核心约束**:
- 主类必须命名为 `Strategy` (与 header 字段对应)
- 各子 Strategy 共享 author / market, strategy_code 全局唯一
- 标识符使用 snake_case, 与归档后 `results/strategies/{name}/` 目录名一致

---

## §3 对话引导 (SPEC 编写过程中)

### §3.1 代码方向 vs 库默认 显式声明 (强制)

SPEC §3 信号定义中, 凡涉及 "排序方向 / 分组顺序 / 取负号 / 反向操作 / 买卖方向", **必须显式声明与 rqalpha API 默认行为的关系**, 避免代码踩坑.

| 场景 | SPEC 默认描述 | rqalpha API 默认 | 必须显式声明 |
|---|---|---|---|
| 分组方向 | "组 0 = 因子最大 (多头)" | pd.qcut 升序 (组 0 = 最小) | `code: N_GROUPS - 1 - pd.qcut(sig, N_GROUPS, labels=False)` |
| 排名方向 | "排名 1 = 因子最大" | rank 升序 (rank 1 = 最小) | `code: rank(ascending=False)` |
| 因子值正负 | "因子值越高越买入" | 自然方向 | 在 §3 方向声明小段明示 |
| 买卖方向 | "看多信号 → 买入" | `order_target_percent(obid, +1)` = 全仓买入 | 信号 > 0 时调正参数; 信号 < 0 → 空仓 (`+0`) 或做空 (`-1`, 需 allow_short) |
| pct_change | "T 月信号 → T+1 月收益" | 当期收益 (无 shift) | `code: returns.shift(-1)` |
| handle_bar 触发 | "月末调仓" | rqalpha 每日触发 handle_bar | init 内 `context.last_rebal_month` + handle_bar 内自判 |

**SPEC 写法** — 在 §3 信号定义末尾加 "方向声明" 小段, 直接给伪代码:

```markdown
### §3.X 代码方向声明 (实现时必须显式)

- 排名方向: SPEC 排名 1 = 动量最高 (多头). pandas rank 默认相反, 实现需 `rank(ascending=False)`.
- 买卖方向: 排名前 top_n 调 `order_target_percent(obid, 1/top_n)`; 不在 top_n 中调 `order_target_percent(obid, 0)` 清仓.
- 调仓时点: handle_bar 内 `if context.now.month != context.last_rebal_month` 自判, 不依赖 scheduler mod.
```

**历史教训**: 旧 sector_rotation 策略 SPEC §3 写 "排名前 3 = 多头", 实现用 rank 默认升序 → 选了倒数 3 名 → 整个回测反向.

### §3.2 算子术语对齐 (强制)

quant_core 维护共享算子库 (markdown 公式描述, 见 `quant_core/factor/ops/operators/*.md` + `catalog.yaml` 的 semantic_aliases). SPEC 中每个金融指标必须与算子库语义对齐:

1. 查 `quant_core/factor/ops/catalog.yaml` 的 `semantic_aliases` 找 canonical 算子名
2. **匹配到** → 用 canonical 名 (e.g. `MA / REF / CSRANK / TTM`); 发现新别名 → 完成后 `/auto-factor:ops --action alias-update`
3. **未匹配到** → 完成后 `/auto-factor:ops --action operator-add` 提议新算子
4. **禁止** 同一指标用不同名称

> P8 算子是公式文档不是 API: agent 看 markdown 公式自己生成 pandas/numpy 代码.

### §3.3 rqalpha API 对齐 (强制)

SPEC §3 信号定义 + §8 集成细节中提到的 rqalpha API 必须验证:

1. **下单 API** — 落 `rqalpha.apis.order_* / order_target_*`. 不允许在 SPEC 出现 "rqalpha 不存在的方法名".
2. **数据 API** — `history_bars(obid, bar_count, frequency, fields, skip_suspended=...)`. 验证 `fields` 参数对应 MatrixDataSource 实际可提供的字段 (open/high/low/close/volume/total_turnover/prev_close + 启用 price_limit 时含 limit_up/limit_down).
3. **scheduler API** — 通过 `context.scheduler.run_*`, 不能顶层 `from rqalpha.apis import scheduler` (rqalpha 5.x 不导出).
4. **context 字段** — 见 §2.10 §8.6 表; 不允许调 SPEC 未声明的 context 字段.

不确定时调用 `Bash`: `.venv/bin/python3 -c "from rqalpha.apis import {API}; print({API})"` 现场验证.

### §3.4 ASK 触发点

- 模糊时间概念 ("最近的数据") → 追问具体时长
- 多种合理实现方式 → 列 2-3 方案比较
- 未提及预期收益范围 → 追问合理 sharpe / maxdd / calmar / turnover 范围
- 数据缺口 → 排除品种还是替代数据
- 逻辑自相矛盾 → 指出矛盾点
- 同系列策略参数冲突 → 列出差异请用户确认
- **§6 约束选项未声明** → 追问每项 mode (尤其 price_limit / suspension / volume_limit_pct)
- **§7 下单 API 未声明** → 追问 order_target_percent vs order_target_portfolio vs order_value

---

## §4 完稿流程 (SPEC 初稿完成后)

### §4.1 强制回检（不可跳过）

SPEC 初稿完成后, 生成确认摘要之前:

**自动化回检 (必跑)**:
```bash
# 1. 结构合规校验 (9 类)
.venv/bin/python3 agent/plugins/auto-strategy/skills/spec/scripts/validate_spec.py \
    strategy/research/{user}/{category}/{name}/SPEC.md

# 2. 深度内容回检 (10 类)
.venv/bin/python3 agent/plugins/auto-strategy/skills/spec/scripts/post_spec_check.py \
    strategy/research/{user}/{category}/{name}/SPEC.md
```

二者退出码 ≠ 0 → 停止 + 修正 SPEC + 重跑直至 PASS (或 PASS_WITH_WARN 经用户授权放行).

**人工回检 (脚本兜不住的判断)**:
1. 重新通读原始来源
2. 逐章对照: 参数值 / 公式 / 筛选条件 / 执行价格 / 周期时序
3. 来源溯源检查 (研报复现): 📖 标注是否完整、[假设] 是否标记
4. **§6 约束完整性检查**:
   - 每个 BacktestConstraints 子项是否有 mode 选项
   - matrix 模式是否列出具体 matrix unique_name
   - off 模式是否标注偏差方向 / 量级
5. **§7 集成细节完整性检查**:
   - handle_bar 频率是否声明
   - 下单 API 选择是否明确
   - run() 参数表是否齐全 (start/end/initial_cash/benchmark/universe/constraints 必填)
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
- 策略是否真正存在由 `strategy/research/<name>/` 目录的存在性反映
- 策略的研究阶段 (researching/standardized/paused/abandoned) 由 SPEC.md 头部 (`暂停推进` / `是否废弃`) + `strategy/standard/catalog.yaml` 记录

**SPEC.md `文献ID` 字段的作用**:
- 仅作为**单向引用** — 策略知道自己源于哪篇研报
- 文献池**不知道**策略存在 — 反向查询走"扫 `strategy/research/*/SPEC.md` 的 `文献ID` 字段"

**例外**: 整篇研报判定为"无价值不再追":
```python
from agent.skills.shared.literature.pool_manager import PoolManager
PoolManager().discard_from_any(doc_id, reason="...")
```

### §4.3 确认门控

回检通过后, 用户逐项确认:

```
【SPEC 确认请求】
1. 经济逻辑: [总结] ✓/✗
2. 参数语义: [关键参数] ✓/✗
3. 信号定义 + 方向声明 + 前视清单子段: [公式 / 买卖方向 / 前视 N 项] ✓/✗
4. 回测区间 + 预期: [范围 + sharpe/maxdd/turnover] ✓/✗
5. 数据合约: [matrix 字段 + universe] ✓/✗
6. ★ 回测约束 (§6): [price_limit/suspension/volume/slippage 配置摘要] ✓/✗
7. ★ rqalpha 集成 (§7): [handle_bar 频率 / 下单 API / 调仓时点] ✓/✗
8. 历史经验: [N条匹配, M条内联] ✓/✗
```

### §4.4 确认后路由

- **有研报来源** (`research_replication`) → AskUserQuestion: "先做 `/auto-strategy:align --mode spec-only` 对齐, 还是直接 `/auto-strategy:construct`?"
- **自研** (`self_designed`) → 推荐 `/auto-strategy:construct`
- **工具策略** (`tool_framework`) → 推荐 `/auto-strategy:construct` (scaffold 时需指定 `--mode tool`)

---
