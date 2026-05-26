---
name: standard
description: 策略标准化入库工具 — 把策略产物按 strategy/standard/<cat>/<name>/v{N}/ 标准包结构入库, 接入数据维护管线 (cache 第三层) + 注册定时跑批. 触发词：/auto-strategy-replicate:standard、标准化、入库、定版
argument-hint: [strategy_name] [--bump major|minor|patch]
allowed-tools: [Read, Glob, Grep, Bash, Write, Edit, AskUserQuestion]
# ── 流程编排 (详见 /auto-strategy-replicate:strategy) ──
phase: 5
depends-on: ["align(full) 通过 (有研报) | backtest 通过 (自研)"]
produces:
  - "strategy/standard/<cat>/<name>/v{N}/ (strategy.py + SPEC.md + tags.yaml + metrics.json + MANIFEST.json + tests/)"
  - "{paths.cache.strategy}/{category}/{name}/ (nav / returns / positions / meta.md)"
  - "data/pipeline/sources/strategy_standard/registry.yaml (注册到管线)"
next: /auto-strategy-replicate:experience  # 旁路由
skip-allowed: false
data_env:
  matrix_inputs: []                 # 由 strategy.py.matrix_inputs 解析得来
  cache_inputs: []                  # 由 strategy.py.cache_inputs 解析 (引用因子 cache)
  cache_outputs:
    - "{paths.cache.strategy}/{category}/{strategy_name}/nav.parquet"
    - "{paths.cache.strategy}/{category}/{strategy_name}/returns.parquet"
    - "{paths.cache.strategy}/{category}/{strategy_name}/positions.parquet"
    - "{paths.cache.strategy}/{category}/{strategy_name}/meta.md"
  prevent_self_loop: true
  origin: any                       # research_replication | self_research
---

# /auto-strategy-replicate:standard — 策略标准化入库 (Phase 4)

> **核心定位**: 把已通过验证的策略冻结为不可变 standard 版本 + 接入数据维护管线 + 进入 cache 第三层 + 注册定时跑批. **不是简单归档**, 是把策略真正"上架"为持续生产 NAV 的资产.
>
> **强约束**: 标准化作业**必须**通过 `scripts/standardize.py` 执行. 文字描述无强约束力, 脚本是唯一执行通道.

---

## §1 用途与适用

### §1.1 标准化的四个目的

| # | 目的 | 落地形态 |
|---|------|---------|
| 1 | **冻结代码 + 规约** | `strategy/standard/<cat>/<name>/v{N}/` 不可变包 (含 sha256 MANIFEST) |
| 2 | **沉淀核心指标** | `metrics.json` (年化 / 夏普 / 最大回撤 / 月胜率 / 换手 / 容量等) |
| 3 | **接入数据维护管线** | `data/pipeline/sources/strategy_standard/registry.yaml` 注册策略, 后续增量管线维护 NAV |
| 4 | **进入 cache 第三层 + 定时跑批** | `{paths.cache.strategy}/{category}/{name}/` 落库 + cron 注册 (gateway 待补) |

### §1.2 双路径适用性

| 路径 | 适用场景 | 上游 |
|------|---------|------|
| **research_replication** | 研报复现策略, 走完整 5 步流水线 | spec → construct → backtest → align (全 PASS) |
| **self_research** | 自研策略 (无研报对齐需求), 走 4 步 | spec → construct → backtest (跳过 align) |

> 与 factor/standard 的 matrix_derived 不同 — 策略不存在"由 matrix 公式直接衍生"短路径, 任何策略都需要至少跑 backtest 验证 NAV.

---

## §2 前置条件

### §2.1 通用前置 (双路径都需)

- ✅ `strategy/research/catalog.yaml` 能反查到 `strategy/research/{user}/{category}/{name}/SPEC.md`, 且对应 `manifest.json#pipeline_method` 完整
- ✅ `strategy.py` 实现了 `quant_core.strategy.strategy_base.StrategyBase` 子类 + 完整 RQAlphaPlus 生命周期 (`init` / `before_trading` / `handle_bar` / `after_trading`)
- ✅ `matrix_inputs` + `cache_inputs` 数据就绪 (主 agent 调 `MatrixCatalog.get_by_field()` 自检 PASS; 大批量需求可委派 auto-data-ops 做 read-only 盘点)
- ✅ `rounds/r{N}/CONSTRUCT_LOG.md` 存在 + 总体 PASS (CP1-3 全 PASS)
- ✅ `rounds/r{N}/BACKTEST_REPORT.md` 存在 + `_metadata.json.phases.backtest = "done"`

### §2.2 research_replication 额外前置

- ✅ `rounds/r{N}/ALIGN_REPORT.md` 存在 + `phases.align = "done"` (差距 < 5%)

### §2.2.A 上游因子验证状态检查

策略标准化前, 检查所有上游因子 (SPEC.5 cache_inputs 引用的 factor standard) 的验证状态:

| 上游因子状态 | 策略入库行为 |
|---|---|
| `strategy_validated` / `accepted_with_residual` | ✅ 直接通过 |
| `provisional_pass` | ⚠️ `AskUserQuestion`: "上游因子 {name} 仅 provisional_pass (无原文单因子锚点), 是否允许策略入库?" |
| `pending` | ❌ 拒绝入库, 路由 `/auto-factor-replicate:backtest` 先验证上游因子 |

**检查方式**: 读上游因子 `factor/standard/<style>/<name>/latest/MANIFEST.json` 的 `validation_status` 字段.

### §2.3 失败路由

| 失败 | 路由 |
|------|------|
| matrix / 因子 cache 缺失 | 路由 [[agent/skills/data/matrix-build/SKILL.md\|matrix-build]] 或 [[agent/skills/factor/standard/SKILL.md\|factor/standard]] 先准备 |
| backtest 未跑 | 拒绝标准化, 路由 [[agent/skills/strategy/backtest/SKILL.md\|backtest]] |
| construct CP 未通过 | AskUserQuestion: 修复 vs 跳过 (标注 audit_status: construct_skipped) |
| align 差距 > 5% (research_replication) | 拒绝, 路由 [[agent/skills/strategy/align/SKILL.md\|align]] `(full)` 复审 |

---

## §3 标准包结构 (strategy/standard/&lt;cat&gt;/&lt;name&gt;/v{N}/)

```
strategy/standard/<category>/<name>/
├── latest -> v{N}                  # symlink 指向最新版本
└── v{N}/
    ├── strategy.py                 # P11 StrategyBase 子类 + init/before_trading/handle_bar/after_trading
    ├── SPEC.md                     # 规约 (research_replication 完整 / self_research 同)
    ├── tags.yaml                   # 元数据 (origin / category / market / frequency / capacity / horizon)
    ├── metrics.json                # 年化 / 夏普 / 最大回撤 / 月胜率 / 换手 / 容量 / 归因等
    ├── MANIFEST.json               # 文件清单 + sha256 + audit_status
    ├── sub_strategies/             # ★ 子策略 (有则随主策略打包, 见 §5)
    │   └── <sub_name>/
    │       ├── strategy.py
    │       └── SPEC.md
    └── tests/
        └── test_contract.py        # 契约测试 (verify_standard.py 自动生成)
```

### §3.1 各文件职责

| 文件 | 职责 | 生成方式 |
|------|------|---------|
| `strategy.py` | StrategyBase 子类 + init/handle_bar 等 | 复制自 research/exploration/strategy.py |
| `SPEC.md` | 公式 + 数据合约 + 锚点 + 局限 | 复制自 research/SPEC.md |
| `tags.yaml` | origin + category + market + frequency + capacity + horizon | `standardize.py` 生成 |
| `metrics.json` | 8 字段 (metadata/params/summary/statistics/nav/returns/performance/attribution) | 复用 backtest 产物 / 重跑 quant_core.scorer + quant_core.attribution |
| `MANIFEST.json` | strategy_code / origin / source_path / files+sha256 / audit_status | `standardize.py` 自动 |
| `tests/test_contract.py` | 契约测试 | `verify_standard.py` 模板生成 |

---

## §4 双路径分支

### §4.1 research_replication 路径 (主线)

**触发**: align(full) 通过 + 用户确认.

**步骤** (全部由 `standardize.py --origin research_replication` 执行, §7 详细列表):

```
Step 1: 读 strategy/research/{user}/{name}/ + rounds/r{N}/ 主轮次产物
Step 2: 检子策略 (sub_strategies/ 目录, 详见 §5) — 有则递归处理
Step 3: 分配 v{N+1}
Step 4: 复制 strategy.py + SPEC.md (+ 子策略)
Step 5: 抽 metrics (8 字段)
Step 6: 生成 tags.yaml (origin = research_replication)
Step 7: 算 sha256 + 写 MANIFEST.json
Step 8: 生成 tests/test_contract.py
Step 9: 落 {paths.cache.strategy}/{category}/{name}/ (nav/returns/positions/meta.md)
Step 10: 注册 data/pipeline/sources/strategy_standard/registry.yaml
Step 11: 跑 verify_standard.py (7/7 PASS 才继续)
Step 12: 更新 latest -> v{N+1} symlink
Step 13: 输出标准化报告 + 路由 experience 旁路由
```

### §4.2 self_research 路径 (简化分支)

**触发**: 自研策略, 无研报对齐需求.

与 4.1 完全相同, 仅:
- 跳过 align(full) 前置校验
- tags.origin = self_research
- SPEC.md 无需含原文锚点段

### §4.3 双路径对比

| 维度 | research_replication | self_research |
|------|---------------------|----------------|
| 入口 | rounds/r{N}/ + ALIGN_REPORT 通过 | rounds/r{N}/ (无 align) |
| SPEC 强度 | 完整 (含原文锚点) | 完整 (无原文锚点段) |
| 是否走 align | ✅ | ✗ |
| metrics 来源 | backtest 产物复用 | 同 |
| tags.origin | research_replication | self_research |

> **共用入库路径**: 双路径都进 `strategy/standard/<cat>/<name>/v{N}/`. origin 仅作为 tags.yaml 标记, 不影响目录结构.

---

## §5 ★ 子策略管理 (单独章节)

> **触发**: 主策略的 `cache_inputs` 引用了子策略 cache (策略组合 / 多空对冲), 或 `sub_strategies/` 目录存在.

### §5.1 子策略识别 (强约束 — 必须脚本检测)

`standardize.py` **强制**扫描:

1. `strategy/research/{user}/{name}/exploration/sub_strategies/` 目录
2. `strategy.py` 中的 `cache_inputs` 中的子策略 CacheRef
3. 二者必须**完全一致** — 不一致 raise SubStrategyMismatchError

### §5.2 子策略的标准化处理

**核心规则**: 子策略**不**独立成 standard 包, 随主策略一起入主包的 `sub_strategies/` 子目录:

```
strategy/standard/<cat>/<main_name>/v{N}/
├── strategy.py                   # 主策略
├── SPEC.md                       # 主策略 SPEC (含 §3 子策略清单)
├── tags.yaml                     # 含 sub_strategies: [name_1, name_2] 字段
├── metrics.json                  # 主策略 metrics
├── MANIFEST.json                 # 含 sub_strategies 段, 每个子策略 sha256
└── sub_strategies/               # ★ 子策略整体复制 (无独立 v{N})
    └── {sub_name}/
        ├── strategy.py
        └── SPEC.md
```

### §5.3 子策略 vs 因子层 sub_factors 区别

| 维度 | factor/standard sub_factors | strategy/standard sub_strategies |
|------|---------------------------|----------------------------------|
| 何时拆 | 中间量被多因子复用 / 计算成本高 | 多空对冲 / 策略组合 / 风险预算配置 |
| 输出 | 截面分数 (date×symbol DataFrame) | 仓位 (WeightFrame) 或 NAV |
| 升级语义 | 子改动 → 主因子 v+1 | 子改动 → 主策略 v+1 |
| 复合用途 | 主因子的中间量 | 多空对冲 / 风险平价组合的腿 |

### §5.4 标准化时的子策略专项提示

`standardize.py` Step 2 后必须 AskUserQuestion:

```
本次标准化检测到 {N} 个子策略: [name_1, name_2, ...]

子策略标准化策略:
[1] 随主策略整体打包 (推荐)
[2] 跳过子策略, 仅入主策略 (主策略代码必须保证可独立运行)
[3] 取消标准化, 先回 construct 重检子策略设计
```

---

## §6 接入数据维护管线 (cache 第三层 + 定时跑批)

### §6.1 数据管线注册

[[agent/skills/strategy/standard/scripts/standardize.py|standardize.py]] Step 10 调用 [[agent/skills/strategy/standard/scripts/register_pipeline.py|register_pipeline.py]]:

```yaml
# data/pipeline/sources/strategy_standard/registry.yaml
strategies:
  - strategy_code: "MOMENTUM_HS300"
    standard_path: "strategy/standard/timing/momentum_hs300/v1/"
    user: "lty"
    cache_root: ".data/cache/strategy/"   # 来自 config/settings.yaml paths.cache.strategy
    indicators: ["nav", "returns", "positions"]
    matrix_inputs:
      - field: "close"
        matrix_name: "gild_cn_eq_index_quote_1d_close"
    cache_inputs:
      - factor_code: "MOMENTUM_1M"
        user: "lty"
        indicator: "score"
    incremental_ready: true
    schedule: "30 21 * * *"          # 每日 21:30 跑批 (gateway 待补)
    origin: research_replication
    registered_at: "2026-05-10"
```

### §6.2 incremental_ready 判定

`strategy.py` 必须能通过 `StrategyRunner.run(strategy, start_date=..., end_date=..., ...)` 参数化重跑任意区间:

| 条件 | 判定方式 | incremental_ready |
|------|---------|------------------|
| 不在策略代码内硬编码 start/end, 由 standard pipeline 传参 | `verify_standard.py` 加载策略并检查 runner 调用契约 | ✅ true |
| 策略代码内硬编码日期 / 资金 / benchmark 且无法覆盖 | 静态扫描 + dry-run 失败 | ❌ false (拒绝标准化) |

### §6.3 cache 第三层

> **三层 cache 体系** (与 factor/standard §6.3 对齐):
> - **第一层** — 临时计算缓存 (research/exploration 内部)
> - **第二层** — backtest round 级中间产物 (`rounds/r{N}/`)
> - **第三层** — 标准策略持续生产 NAV (`{paths.cache.strategy}/{style}/{name}/`, 全局共享; `paths.cache.strategy` 来自 `config/settings.yaml`)

```
.data/cache/strategy/timing/momentum_hs300/
├── nav.parquet                  # 日度净值 + 累计收益
├── returns.parquet              # 日度收益
├── positions.parquet            # 持仓权重明细
├── attribution.parquet          # 归因结果 (Brinson / Barra, M2+ 待补)
├── meta.md                      # lineage
└── _registry.json               # 标准化元数据
```

### §6.4 定时跑批 (gateway 待补)

> ⚠️ **当前状态**: gateway 调度功能尚未建好. 标准化时仅在 registry.yaml 注册 schedule, 实际 cron 触发由 gateway 落地后启用.

**目标态执行链路** (与 factor/standard §6.4 同构, strategy 在 factor 之后跑):

```
gateway cron (每日 21:30, 在 factor cron 21:00 之后, 等因子 score 完整)
  ↓
读 data/pipeline/sources/strategy_standard/registry.yaml
  ↓
对每个 incremental_ready=true 的策略:
  1. 检 cache 已有边界 (nav.parquet 最新日期)
  2. 计算 start_date = (last_date + 1), end_date = T
  3. 调 StrategyRunner.run(strategy, start_date=..., end_date=...) 跑增量
  4. 增量结果 append 到 cache
  5. 重算 attribution (基于完整时间序列)
  6. emit 结果对象 落 `{paths.cache.strategy}/{style}/{name}/`
```

---

## §7 standardize.py 强约束流程

> **铁律**: 标准化**不允许 agent 手工 cp/mv/Edit**. 必须走 [[agent/skills/strategy/standard/scripts/standardize.py|standardize.py]] 入口.

### §7.1 入口脚本

```bash
# research_replication 路径
.venv/bin/python3 agent/skills/strategy/standard/scripts/standardize.py {strategy_name} \
    --origin research_replication \
    --user $(git config user.name) \
    [--bump major|minor|patch]

# self_research 路径
.venv/bin/python3 agent/skills/strategy/standard/scripts/standardize.py {strategy_name} \
    --origin self_research \
    --user $(git config user.name)

# dry-run 模式 (仅校验)
... --dry-run

# 校验已存在的标准包
.venv/bin/python3 agent/skills/strategy/standard/scripts/verify_standard.py strategy/standard/timing/momentum_hs300/v1/
```

### §7.2 13 步原子事务

| 步骤 | 调用脚本 / 函数 | 职责 |
|------|---------------|------|
| 1 | `_check_preconditions()` | §2 前置校验 |
| 2 | `_check_sub_strategies()` | §5 子策略识别 + 提示 |
| 3 | `_alloc_version()` | 分配 v{N+1} |
| 4 | `_copy_code()` | 复制 strategy.py + SPEC.md (+ 子策略) |
| 5 | `_extract_metrics()` | 抽 8 字段 metrics |
| 6 | `_gen_tags()` | 生成 tags.yaml |
| 7 | `_gen_manifest()` | sha256 + MANIFEST.json |
| 8 | `_gen_tests()` | 生成 tests/test_contract.py |
| 9 | `_write_cache()` | 落 .data/cache/ |
| 10 | [[agent/skills/strategy/standard/scripts/register_pipeline.py\|register_pipeline.py]] | 注册 registry.yaml |
| 11 | [[agent/skills/strategy/standard/scripts/verify_standard.py\|verify_standard.py]] | §8 7 项验证 |
| 12 | `_bump_latest_symlink()` | 更新 latest -> v{N+1} |
| 13 | `_emit_report()` | 输出报告 + 路由 experience |

任一步失败 → 自动 rollback (删已写文件) + 退出码 1. 不允许部分成功.

---

## §8 验证与编目 (verify_standard.py 7 项检查)

```bash
.venv/bin/python3 agent/skills/strategy/standard/scripts/verify_standard.py {standard_path}
```

| # | 检查项 | PASS 标准 |
|---|--------|----------|
| 1 | 5 必需文件齐 | strategy.py / SPEC.md / tags.yaml / metrics.json / MANIFEST.json |
| 2 | strategy.py P11 合规 | import 仅 quant_core.* / 标准库 / numpy / pandas |
| 3 | tags.yaml schema | origin / category / market / frequency / capacity / horizon |
| 4 | MANIFEST sha256 | 文件清单 sha256 与实际一致 |
| 5 | metrics 8 字段完整度 | metadata/params/summary/statistics/nav/returns/performance/attribution |
| 6 | incremental_ready | strategy.py 含 4 个时间环境变量 |
| 7 | StrategyBase 接口 | 含 init/handle_bar (before_trading/after_trading 可选) |

### §8.2 编目 (catalog.yaml)

[[agent/skills/strategy/standard/scripts/build_catalog.py|build_catalog.py]] 重建 `strategy/standard/catalog.yaml`:

```yaml
strategies:
  - strategy_code: "MOMENTUM_HS300"
    name: momentum_hs300
    category: timing
    standard_path: "strategy/standard/timing/momentum_hs300/v1/"
    origin: research_replication
    user: lty
    audit_status: pending
    metrics_summary:
      annualized_return: 0.18
      sharpe: 1.5
      max_drawdown: -0.12
      win_rate_monthly: 0.62
```

---

## §9 ASK 触发点

| 触发条件 | 行为 |
|---------|------|
| 子策略识别命中 | AskUser: 整体打包 / 跳过 / 取消标准化 |
| `incremental_ready=false` | AskUser: 自动改 strategy.py 加环境变量 vs 用户手工修 |
| metrics 缺字段 | AskUser: 重跑 backtest 补 vs 标注缺失继续 |
| 已有同 strategy_code 的 v{N} | AskUser: bump major / minor / patch |
| tags.yaml category 推断不确定 | AskUser: 列候选让用户选 |
| audit_status: construct_skipped | 标注 + 提示 "construct CP1-3 未跑通, 慎用" |

---

## §10 下一步路由

标准化完成 (verify_standard.py 7/7 PASS) 后, AskUserQuestion:

```
策略标准化完成. v{N} 已落 strategy/standard/<cat>/<name>/.

经验沉淀 — 把本次研究/标准化的成功/失败/理论经验写入 .data/experience/auto-strategy-replicate/{user}/
→ /auto-strategy-replicate:experience

是否执行?
[A] 执行 (推荐)
[B] 跳过 (后续手动跑)
```

> **禁止**: standardize.py 完成后直接结束对话, 必须引导用户走 experience 旁路由.

---

## §11 禁忌

- ❌ **手工 cp / mv / Edit 文件** 完成标准化 (必须走 standardize.py)
- ❌ **跳过 verify_standard.py** 直接发布
- ❌ **construct CP1-3 未通过 + research_replication 路径强行标准化** (必须用户授权 audit_status: construct_skipped)
- ❌ **子策略独立成 standard 包** (必须随主策略打包)
- ❌ **incremental_ready=false 策略无人工授权直接入管线**
- ❌ **修改已发布 v{N}** (必须 bump v{N+1}, 历史版本不可变)
- ❌ **跳过 experience 旁路由**

---

## §12 关联资源

> 本表是页脚汇总, 覆盖正文 wiki-link 引用的全部资源 + 上下游 skill + Python API + 派生产物. 脚本类资源附调用入口 (script-driven 强约束: 标准化必须走脚本, 详见 §7).

| 类型 | 资源 | 用途 (对应章节) | 调用入口 |
|------|------|----------------|----------|
| 脚本 (本 skill) | [[agent/skills/strategy/standard/scripts/standardize.py\|standardize.py]] | 标准化主入口 — 双路径 13 步原子事务 (§7) | 主入口 (CLI) |
| 脚本 (本 skill) | [[agent/skills/strategy/standard/scripts/register_pipeline.py\|register_pipeline.py]] | 注册 registry.yaml (§6.1) | standardize 内部 Step 10 |
| 脚本 (本 skill) | [[agent/skills/strategy/standard/scripts/verify_standard.py\|verify_standard.py]] | 7 项契约检查 (§8) | 独立 CLI + standardize 内部 Step 11 |
| 脚本 (本 skill) | [[agent/skills/strategy/standard/scripts/build_catalog.py\|build_catalog.py]] | 重建 catalog.yaml (§8.2) | 标准化后 / 手动 |
| skill (上游) | [[agent/skills/strategy/spec/SKILL.md\|spec]] | SPEC.md 契约源 (§2.1) | — |
| skill (上游) | [[agent/skills/strategy/construct/SKILL.md\|construct]] | strategy.py + CONSTRUCT_LOG (§2.1) | — |
| skill (上游) | [[agent/skills/strategy/backtest/SKILL.md\|backtest]] | rounds/r{N}/ + BACKTEST_REPORT (§2.1) | — |
| skill (上游) | [[agent/skills/strategy/align/SKILL.md\|align]] | research_replication 路径 align(full) 通过 (§2.2) | — |
| skill (上游) | [[agent/skills/data/matrix-build/SKILL.md\|matrix-build]] | matrix 数据就绪 (§2.1 / §2.3 失败路由) | — |
| skill (上游) | [[agent/skills/factor/standard/SKILL.md\|factor/standard]] | 上游因子入库 (cache_inputs 引用, §2.2.A) | — |
| skill (下游) | [[agent/skills/strategy/experience/SKILL.md\|experience]] | 旁路由经验沉淀 (§10) | — |
| Python API | `quant_core.strategy.StrategyBase` | strategy.py 唯一允许的基类 (§2.1 / §8) | — |
| Python API | `quant_core.strategy.StrategyRunner.run(strategy, start_date=..., end_date=..., ...)` | 增量管线参数化重跑入口 (§6.2 incremental_ready) | — |
| 派生产物 | `strategy/standard/<cat>/<name>/v{N}/{strategy.py + SPEC.md + tags.yaml + metrics.json + MANIFEST.json + tests/ + sub_strategies/}` | 标准包 (§3) | — |
| 派生产物 | `strategy/standard/catalog.yaml` | 全局索引 (§8.2) | — |
| 派生产物 | `data/pipeline/sources/strategy_standard/registry.yaml` | 管线注册 (§6.1) | — |
| 派生产物 | `{paths.cache.strategy}/{category}/{name}/{nav,returns,positions,attribution,meta.md,_registry.json}` | cache 第三层 (§6.3) | — |
| 派生产物 | `strategy/standard/<cat>/<name>/latest -> v{N}` symlink | 当前活跃版本指针 (§3) | — |
