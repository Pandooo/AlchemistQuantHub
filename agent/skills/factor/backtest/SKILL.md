---
name: backtest
description: 因子回测工具。Phase A 因子值硬任务 (FactorRunner 跑 factor.py 所有 Factor 类 → rounds/r{N}/factors/) + Phase B 策略复现可选任务 (RQAlphaPlus 跑 strategy.py 所有策略 class → rounds/r{N}/strategies/). 触发词：/auto-factor:backtest、回测、跑因子
argument-hint: [factor_name] [--round rN]
allowed-tools: [Read, Glob, Grep, Bash, Write, Edit, AskUserQuestion]
phase: 3
depends-on:
  - "construct 已产出 factor.py + rounds/r{N}/ 目录"
  - "rounds/r{N}/strategy.py (条件 — 若 SPEC 含配套策略)"
produces:
  - "factor/research/{user}/{name}/rounds/r{N}/factors/{FACTOR_CODE}/   ← Phase A 硬产物"
  - "factor/research/{user}/{name}/rounds/r{N}/strategies/{STRATEGY_CODE}/   ← Phase B 条件产物"
  - "factor/research/{user}/{name}/rounds/r{N}/BACKTEST_REPORT.md   ← round 顶层汇总"
next: /auto-factor:align 或 /auto-factor:standard
skip-allowed: false
---

# /auto-factor:backtest — 回测执行 (Phase 3)

> **流程位置**: Phase 3 — 上一步: `/auto-factor:construct` | 下一步: 条件路由 (§5)
> **交互模式**: 自动两阶段流水线, 仅在 ASK 触发点中断.

> **双任务设计**:
> 1. **Phase A 因子值计算 (硬任务)** — `FactorRunner.run()` 跑 factor.py 所有 Factor 类 (主 + 子 + matrix 衍生), 输出 score / ic / groups / 8 字段产物. 每个 Factor 一个隔离目录.
> 2. **Phase B 策略复现 (可选任务, 仅当 strategy.py 存在)** — `RQAlphaPlusRunner.run()` 跑 strategy.py 所有策略 class, 输出 NAV / 持仓 / 交易 / 8 字段策略指标. 每个策略一个隔离目录. 复现结果**不入** `strategy/standard/`, 仅用于"与原报告锚点对比 + 评价因子".

> **前视防御**: 因子层由 `quant_core.factor.execute._build_window_data` 物理切片 + `validators.validate_factor` AST 检测共同保证, 不需独立 phase. §2.5 业务嗅探检测"好得离谱"的间接信号 (单调性紊乱 / 极端 IC/Sharpe / 累计 IC 斜率) 触发 SUSPECT 阻止 `factor-standard` 入库.

---

## §1 前置准备

### §1.1 前置条件

- `factor/research/{user}/{name}/SPEC.md` 存在 (经 `FactorRegistry().discover()` 动态发现)
- `exploration/factor.py` 已通过 construct CP0-2 (validate / dry-load / 5-bar smoke)
- `rounds/r{N}/` 已由 construct 创建 (含 `_metadata.json`, `phases.construct = "done"`)
- 可选: `rounds/r{N}/strategy.py` — Phase B 触发条件

### §1.2 轮次复用

backtest **不创建新轮次**, 直接复用 construct 创建的 r{N}.

| 当前 r{N}/ 状态 | 处理 |
|---|---|
| 无 factors/ 且无 strategies/ | 直接在该 r{N}/ 下跑 |
| 已有 factors/ 或 strategies/ | AskUserQuestion: 覆盖 vs 新 round (调 construct 重建 r{N+1}) |

完成后用 `save_round_metadata()` 更新 phases:

```json
{
  "phases": {
    "construct": "done",
    "backtest_factors": "done",
    "backtest_strategies": "done|skipped|failed"
  },
  "factor_codes": ["MAIN_FACTOR", "SUB_A"],
  "strategy_codes": ["TopK_Equal", "QuintileSpread"],
  "backtest_suspect": false,
  "suspect_breaches": []
}
```

### §1.3 回测区间对齐 (不可跳过)

1. Read SPEC.md §4 提取起止日期
2. 验证 matrix 数据覆盖 SPEC 区间 (允许预热略晚, 不得早于或缩短)
3. 不一致 → 停止, AskUserQuestion 报告偏差

> 唯一合法来源是 SPEC.md §4, 禁止凭臆想设定回测区间.

---

## §2 Phase A — 因子值计算 (硬任务, FactorRunner)

### §2.1 调度: 多因子按依赖拓扑跑

`exploration/factor.py` 含全部 Factor 类 (research_replication + matrix_derived + self_built, 由 `origin` 字段区分). FactorRunner 内部自动按 Dependency 拓扑排序, matrix_derived 上游先跑, 下游 research_replication 通过 data_loader 自动读取上游 score.

```python
from quant_core.factor.runner import FactorRunner
from quant_core.factor.registry import load_factor_classes

factor_classes = load_factor_classes("factor/research/{user}/{name}/exploration/factor.py")

runner = FactorRunner(user="{user}", factor_name="{name}")
results = runner.run_many(
    factors=factor_classes,
    score_dir=round_dir / "factors",   # rounds/r[N]/factors/
    stage="research",                  # "research" / "standard"
    start=spec_start, end=spec_end,
    universe=Universe.all_market(),
    horizons=(21, 63, 126),
    n_groups=10,
)
# results: dict[factor_code → FactorResult]
```

**data_loader 优先级** (内置, 自动):

1. 本次 run_many 内 factor (本批 score_dir/<FC>/score.parquet)
2. FactorRegistry (已 standard 入库, 走 `.data/cache/<cat>/<factor_code_lower>/score.parquet`)
3. MatrixCatalog (matrix 名)

**阶段感知路径**:
- `stage="research"`: rounds/r[N]/factors/<FC>/ > .data/cache/<cat>/<FC>/
- `stage="standard"`: 仅 .data/cache/<cat>/<FC>/

### §2.2 路径合约速查表 (Phase A + Phase B 共用)

| 路径 | 角色 | 写入方 | 消费方 |
|---|---|---|---|
| `rounds/r{N}/` | round 根 | construct 创建 | backtest / align / standard |
| `rounds/r{N}/_metadata.json` | round 状态 (phases / factor_codes / backtest_suspect) | construct + backtest 增量更新 | align / standard gate |
| `rounds/r{N}/BACKTEST_REPORT.md` | 顶层汇总 (§4) | backtest 末尾生成 | 用户审阅 |
| `rounds/r{N}/factors/<FACTOR_CODE>/` | 单因子隔离目录 (所有 origin 平等) | FactorRunner | align / standard |
| `rounds/r{N}/factors/_summary.csv` | 多 Factor 横向 (含 origin 列) | backtest pipeline | 用户 + align |
| `rounds/r{N}/strategies/<STRATEGY_CODE>/` | 单策略隔离目录 (条件: §3 触发) | RQAlphaPlusRunner | align |
| `rounds/r{N}/strategies/_summary.csv` | 多策略横向 (§3.5) | backtest pipeline | 用户 + align |

> 单因子目录的完整产物清单 (score / coverage / forward_returns × N / ic × N / groups × N × 4 / factor_quick_check.json / FACTOR_REPORT.md / 6 图) 详见 `templates/artifacts_spec.md`.

### §2.3 FactorRunner 调用细节

`FactorRunner.run_many` 内部对每个 factor 调 `run()`:

```python
result = runner.run(
    factor=factor_cls,
    start=spec_cfg["start"], end=spec_cfg["end"],
    universe=spec_cfg["universe"],
    horizons=(21, 63, 126),
    n_groups=10,
    data_loader=...,                     # run_many 注入的 loader (自动识别 factor_code vs matrix)
    replay_cache=ReplayCache(root=factor_dir / "_replay"),
)
```

每个 factor 跑完后, score 落 `score_dir/<FACTOR_CODE>/score.parquet`. 后续 factor 的 Dependency("<UPSTREAM_FC>") 通过 data_loader 自动读取.

### §2.4 产物清单与图表 (见 templates/artifacts_spec.md)

详细清单引到模板:
- 单因子目录 12-16 个文件 (FactorResult 字段 → 落地映射)
- 6 张图表 (cumulative_ic / groups_nav / long_short_nav / annual_heatmap / factor_distribution / coverage_series)
- `factor_quick_check.json` 8 段标准结构 (metadata 含 origin / params / summary / statistics / ic / returns / performance / checks)
- 业务嗅探 (sanity_check) 4 函数 + 6 SUSPECT 阈值

完整规范见 `templates/artifacts_spec.md`.

### §2.5 SUSPECT gate

任一 FACTOR_REPORT 含 SUSPECT → round `_metadata.json.backtest_suspect = true` → `/auto-factor:standard` 入库前必须排查或显式覆盖.

**origin 差异化**: matrix_derived 因子可放宽 `ls_annual` / `ls_sharpe` 阈值 (通常不直接做策略, 高 spread 是预期的极端股票放大).

---

## §3 Phase B — 策略复现 (可选, RQAlphaPlus)

> **触发**: `rounds/r{N}/strategy.py` 存在 (由 construct §4.3 生成). 无 → Phase B skipped.

### §3.1 调度

通过 `RQAlphaPlusRunner` 跑每个策略 class:

```python
from quant_core.strategy import RQAlphaPlusRunner, BacktestResult
from common.parallel import pstarmap

def run_single_strategy(strategy_cls, round_dir, spec_cfg, factor_cache_dir):
    strat_dir = round_dir / "strategies" / strategy_cls.strategy_code
    strat_dir.mkdir(parents=True, exist_ok=True)
    strategy = strategy_cls()
    strategy._factor_cache_dir = factor_cache_dir   # Phase A 产出的 factor cache

    runner = RQAlphaPlusRunner()
    result: BacktestResult = runner.run(
        strategy=strategy,
        start_date=spec_cfg["start"], end_date=spec_cfg["end"],
        initial_cash=spec_cfg.get("initial_cash", 1_000_000),
        benchmark=spec_cfg.get("benchmark", "000300.XSHG"),
        universe=spec_cfg["universe"],
        frequency=spec_cfg.get("frequency", "1d"),
        matching_type="current_bar",
        slippage_model="PriceRatioSlippage",
        commission_multiplier=spec_cfg.get("commission_mult", 1.0),
        tax_multiplier=spec_cfg.get("tax_mult", 1.0),
        stock_t1=True, plot=False, log_level="error",
        matrix_root=".data/matrix",
    )
    save_strategy_artifacts(result, strat_dir)
    return strategy_cls.strategy_code, result.summary

results = pstarmap(run_single_strategy,
                    [(cls, round_dir, spec_cfg, factor_cache_dir) for cls in strategy_classes])
```

### §3.2 并行模型 (硬约束)

`RQAlphaPlusRunner.run()` **自身不带并行** — 内部走 `rqalpha.run_func()` 单线程同步. RQAlpha 框架用全局 config + Mod 注册表 + 事件总线, 不可重入, 同进程内不能并发跑多个回测.

Phase B 并行只能在**进程级**:
- 每个进程独立实例化 `RQAlphaPlusRunner()`, 不共享
- 每个进程独立 rqalpha config + Mod 注册 — 子进程 fork 前不要 import rqalpha (避免父进程污染)
- `run_single_strategy` 必须模块级函数 (`pstarmap` pickle 要求)
- `factor_cache_dir` 通过参数透传 — 子进程内 strategy 自行读
- 失败隔离: 单进程异常不影响其他进程
- 资源上限: 子进程数 ≤ `min(CPU 核数, strategy 数, 内存 / 单实例占用)`

### §3.3 产物清单 (见 templates/artifacts_spec.md §5)

详细清单引到模板:
- 单策略目录 9 个文件 (nav / portfolio / positions / trades / strategy_quick_check / statistic / BACKTEST_REPORT) + 4 图
- `BacktestResult` 字段 → 落地映射
- `strategy_quick_check.json` 8 段标准结构 (metadata / params / summary / statistics / trading / positions / performance / checks)
- 多策略横向汇总 `strategies/_summary.csv` 格式

### §3.4 策略复现 vs 标准策略 (边界)

| 维度 | 策略复现 (本 phase) | 标准策略 (strategy/standard/) |
|---|---|---|
| 位置 | rounds/r{N}/strategies/<STRATEGY_CODE>/ | strategy/standard/<cat>/<name>/v{N}/ |
| 持久性 | 临时, 仅本轮 | 长期资产, 版本化 |
| tags.is_temporary | True | (无) |
| 入库流程 | 不入库 | 走 `/auto-strategy:standard` |
| 用途 | 与原报告锚点对比 / 评价因子有效性 | 生产策略 |

> Phase B 的 strategy.py 不暴露给 strategy/standard/, 也不被其他研究引用. 唯一目的是"复现原文的策略评估口径", 让 align 阶段能横向对比.

---

## §3.7 ★ 产物强制回检 (backtest 末尾必跑, 阻 align/standard)

Phase A + Phase B 完成后**必须**调 2 个 validate 脚本; 任一失败禁止进入 align/standard.

```bash
# Phase A — factor 产物校验 (硬任务, 一定跑)
.venv/bin/python3 agent/skills/factor/backtest/scripts/validate_artifacts.py \
    factor/research/{user}/{name}/rounds/r{N} \
    --horizons 21,63,126

# Phase B — strategy 产物校验 (有 strategy.py 才跑)
.venv/bin/python3 agent/skills/factor/backtest/scripts/validate_strategy_artifacts.py \
    factor/research/{user}/{name}/rounds/r{N}
```

退出码: 0=PASS / 2=FAIL (有 ❌, 必须修复) / 3=PASS_WITH_WARN (有 ⚠️).

**校验清单** (按 factor 子目录, 与 §2.1 路径合约速查表一一对应):

| 必备产物 | 来源 |
|---|---|
| `score.parquet` (factor_values) | FactorResult.factor_values |
| `coverage_series.parquet` | FactorResult.coverage_series |
| `forward_returns_{h}d.parquet` (each horizon) | FactorResult.forward_returns |
| `ic_{h}d.parquet` (each horizon) | FactorResult.ic |
| `groups_{h}d_{group_navs/group_returns/long_short_nav/long_short_returns}.parquet` (each horizon × 4) | FactorResult.groups |
| `factor_quick_check.json` (含 8 字段 + metadata 8 字段) | §2.4 8 字段产物 |
| `FACTOR_REPORT.md` | §2.6 模板 |
| `charts/cumulative_ic.png` + `groups_nav.png` + `long_short_nav.png` + `annual_heatmap.png` + `factor_distribution.png` + `coverage_series.png` (6 图) | §2.2 charts.py |

**round 顶层**: `_metadata.json` (含 `phases.backtest_factors`) + `BACKTEST_REPORT.md` 为必备 (缺失 FAIL); `factors/_summary.csv` 缺失 WARN.

**suspect 提示**: `_metadata.json.backtest_suspect=True` → WARN, 提示用户决策 (修代码 / 排查 quant_core / 显式覆盖).

### Phase B (strategy) 校验清单 — `validate_strategy_artifacts.py`

| 必备产物 (按 strategy 子目录) | 来源 |
|---|---|
| `nav.parquet` (NavFrame: strategy + benchmark) | BacktestResult.nav |
| `portfolio.parquet` | BacktestResult.portfolio |
| `positions.parquet` | BacktestResult.positions |
| `trades.parquet` | BacktestResult.trades |
| `_backtest_config.json` (回测参数) | strategy 配置 |
| `strategy_quick_check.json` (8 字段: metadata/params/summary/statistics/trading/positions/performance/checks) | §3.4 标准 |
| `statistic_all.csv` + `statistic_by_year.csv` | 全区间 + 分年度统计 |
| `BACKTEST_REPORT.md` | 单策略报告 |
| `charts/{nav_drawdown/position_change/monthly_heatmap/cumulative_excess}.png` | 4 图 |

**Phase B 状态**:
1. `_metadata.json.phases.backtest_strategies = "skipped"` + 无 `strategy.py` → ✅ 跳过 (无配套策略)
2. `phases.backtest_strategies = "done"` + 有 `strategy.py` + `strategies/` 齐 → ✅ 校验产物
3. `phases.backtest_strategies = "failed"` 或有 `strategy.py` 但 phase 不是 `done` → ❌ FAIL (Phase B 未跑或失败)

**tags.is_temporary 检查**: strategy_quick_check.metadata.tags.is_temporary 必须为 True (Phase B 复现策略不入 strategy/standard/), 否则 WARN.

---

## §4 round 顶层汇总 (`rounds/r{N}/BACKTEST_REPORT.md`)

Phase A + Phase B 完成后生成顶层报告:

```
§1 概览
   - 因子列表 (factors/_summary.csv 横向表)
   - 策略列表 (strategies/_summary.csv 横向表, 有 Phase B 才有)
§2 因子核心结果 (Phase A)
   - 各 Factor 单独子节, 链接到 factors/{FACTOR_CODE}/FACTOR_REPORT.md
   - 业务嗅探汇总 (任一 SUSPECT 高亮)
§3 策略复现结果 (Phase B, 条件)
   - 各 Strategy 子节, 链接到 strategies/{STRATEGY_CODE}/BACKTEST_REPORT.md
   - 关键 NAV 指标横向对比
§4 原文锚点对比 (来源类型 = research_replication)
   - SPEC §4.3 中间锚点 vs 实际 factor_quick_check 数值
   - SPEC §0 原文策略指标 vs 实际 strategy_quick_check 数值
   - 偏差汇总 → align(full) 时使用
§5 下一步
   - SUSPECT → 修代码 / 排查 quant_core / 显式覆盖
   - 差距 → /auto-factor:align(full)
   - 可接受 → /auto-factor:standard
```

---

## §5 ASK 触发点

| 触发条件 | 行为 |
|---|---|
| Phase A 区间与 SPEC 不一致 | 停止, 报告偏差 |
| Phase A 某 Factor 全 NaN / shape=0 | 停止, 排查 calc 或 dependencies |
| Phase A 业务嗅探 SUSPECT | 写入 FACTOR_REPORT, 阻 standard |
| Phase A IC 方向与 SPEC 经济逻辑相反 | 停止 (因子写反), 排查正负号 |
| Phase A factor_quick_check 8 字段任一空 | 停止, 排查 scorer 输入对齐 |
| Phase B strategy.py 存在但 SPEC 不要求 | 跳过 vs 强制跑 |
| Phase B NavFrame 净值跳变 / 大幅断裂 | 报告异常 + 可能原因 |
| Phase B 多策略中部分失败 | 单独失败 vs 全部回滚 |
| 当前 r{N} 已有 factors/strategies 产物 | 覆盖当前 r{N} vs 新建 r{N+1} |

---

## §6 下一步路由

| 条件 | 路由 | 说明 |
|---|---|---|
| Phase A 业务嗅探 SUSPECT | 询问用户 → 修代码 / 排查 quant_core / 显式覆盖 | 阻 standard 直至解决 |
| 有研报 + Phase A / Phase B 显著差距 | 询问用户 → `/auto-factor:align --mode full` | 差距分析后可迭代 construct |
| 可接受 或 无研报 | 询问用户 → `/auto-factor:standard` | 入库 |

> **完整流程**: spec → construct → backtest → align → standard.
> **backtest 边界**: Phase A 因子值硬任务 (factors/) + Phase B 策略复现可选 (strategies/). Phase B 不入 strategy/standard/.

---

## §7 配套工具

| 工具 | 位置 | 用途 |
|---|---|---|
| ★ `run_pipeline.py` | `agent/skills/factor/backtest/scripts/run_pipeline.py` | **Phase A + 条件 Phase B 标准入口** — 从 SPEC.md 解析参数, 对 factor.py 所有 BaseFactor 子类跑完整流水线 (FactorRunner → 产物落地 → factor_quick_check → sanity_check → FACTOR_REPORT → charts → _summary.csv → _metadata.json); round 下存在 `strategy.py` 时继续调 RQAlphaPlusRunner 生成 `strategies/` 产物. CLI 见下方用法. |
| `sanity_check.py` | `agent/skills/factor/backtest/scripts/sanity_check.py` | 业务嗅探 (4 函数 + 6 阈值, 写入 FACTOR_REPORT 末段) |
| `charts.py` | `agent/skills/factor/backtest/scripts/charts.py` | Phase A 图表渲染 (6 图: 累计 IC / 分组净值 / 多空净值 / 月度热力 / 因子分布 / 覆盖率); 入口 `render_factor_charts(round_dir, factor_code)`; CLI `python scripts/charts.py <round_dir> <FACTOR_CODE>`. 支持新 (ic_{h}d.parquet / groups_{h}d_group_navs.parquet) + 老 (ic.parquet / groups_10.parquet) 两种命名 |
| `validate_artifacts.py` | `agent/skills/factor/backtest/scripts/validate_artifacts.py` | ★ **Phase A 产物强制回检** (§3.7) — 校验 round 顶层 (_metadata.json + BACKTEST_REPORT.md + _summary.csv) + 每个 factor 子目录 (score / coverage / forward_returns × N / ic × N / groups × N × 4 / factor_quick_check.json 8 字段 / FACTOR_REPORT.md / 6 图). FAIL 阻 align/standard. CLI `python scripts/validate_artifacts.py <round_dir> [--horizons 21,63,126] [--strict]` |
| `validate_strategy_artifacts.py` | `agent/skills/factor/backtest/scripts/validate_strategy_artifacts.py` | ★ **Phase B 产物强制回检** (§3.7) — 校验每个 strategy 子目录 (nav / portfolio / positions / trades 4 parquet / _backtest_config + strategy_quick_check 8 字段 2 json / statistic_all + by_year 2 csv / BACKTEST_REPORT.md / 4 图) + tags.is_temporary 检查. 兼容三种状态: phase=skipped 合法跳过 / phase=done 必须齐全 / strategy.py 存在但 phase 不正确 → FAIL. CLI `python scripts/validate_strategy_artifacts.py <round_dir> [--strict] [--skip-if-no-strategy-py]` |
| `templates/factor_report.md` | `agent/skills/factor/backtest/templates/factor_report.md` | FACTOR_REPORT 模板 (7 节, §2.6 详述), 由 backtest pipeline 自动填充 |
| `references/data_format.md` | `agent/skills/factor/backtest/references/data_format.md` | 数据格式规范 (read-only 参考) |
| `quant_core.factor.FactorRunner` | `quant_core/factor/runner.py` | Phase A 调度: 逐日 calc + 多 horizon IC + 分组 + 8 字段产物 |
| `quant_core.strategy.RQAlphaPlusRunner` | `quant_core/strategy/rqalpha_runner.py` | Phase B 调度 (单进程串行, 多策略走 `common.parallel.pstarmap` 进程级并行, 见 §3.2.1) |
| `quant_core.utils.round_manager` | `quant_core/utils/round_manager.py` | `save_round_metadata` (phases 增量 merge) / `next_round_dir` / `get_current_round_dir` |

### §7.1 Phase A Pipeline 用法

```bash
# 标准调用 — start/end 从 SPEC.md §2.1 自动解析, user/factor_name 从路径推断
.venv/bin/python3 agent/skills/factor/backtest/scripts/run_pipeline.py \
    --factor-py factor/research/{user}/{name}/exploration/factor.py \
    --round-dir factor/research/{user}/{name}/rounds/r{N} \
    --spec-md   factor/research/{user}/{name}/SPEC.md

# 完整参数 (覆盖 SPEC 解析)
.venv/bin/python3 agent/skills/factor/backtest/scripts/run_pipeline.py \
    --factor-py factor/research/{user}/{name}/exploration/factor.py \
    --round-dir factor/research/{user}/{name}/rounds/r{N} \
    --spec-md   factor/research/{user}/{name}/SPEC.md \
    --start 2010-01-01 --end 2023-12-31 \
    --horizons 21,63,126 --n-groups 10 \
    --universe all_market \
    --user panyue --factor-name my_factor \
    --stage research

# 只跑部分因子 (factor_code 子串匹配)
.venv/bin/python3 agent/skills/factor/backtest/scripts/run_pipeline.py \
    --factor-py ... --round-dir ... --spec-md ... \
    --filter MAIN_FACTOR

# 后台执行 + 日志
nohup .venv/bin/python3 agent/skills/factor/backtest/scripts/run_pipeline.py \
    --factor-py ... --round-dir ... --spec-md ... \
    > factor/research/{user}/{name}/rounds/r{N}/backtest.log 2>&1 &
```

Pipeline 单次执行覆盖 §2 完整产物链: FactorRunner.run() → 产物落地 (12-16 parquet) → factor_quick_check.json → sanity_check → FACTOR_REPORT.md → 6 图 → _summary.csv → _metadata.json.

> agent 跑 backtest 时应优先调用此 pipeline 脚本, 而非手动拼装 FactorRunner 调用.
