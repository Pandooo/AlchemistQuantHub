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
    "backtest_strategies": "done|skipped"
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

### §2.1 路径合约速查表 (Phase A + Phase B 共用)

| 路径 | 角色 | 写入方 | 消费方 |
|---|---|---|---|
| `factor/research/{user}/{name}/rounds/r{N}/` | round 根 | construct 创建 | backtest / align / standard |
| `rounds/r{N}/_metadata.json` | round 状态 (phases/factor_codes/strategy_codes/backtest_suspect) | construct + backtest 增量更新 (`quant_core.utils.round_manager.save_round_metadata`) | align / standard gate |
| `rounds/r{N}/BACKTEST_REPORT.md` | 顶层汇总 (§4) | backtest 末尾生成 | 用户审阅 |
| `rounds/r{N}/factors/{FACTOR_CODE}/` | 单因子隔离目录 | FactorRunner | align / standard cache 第三层 |
| `rounds/r{N}/factors/{FACTOR_CODE}/factor_quick_check.json` | 8 字段标准产物 (§2.4) | FactorRunner | align / standard 入库门槛 |
| `rounds/r{N}/factors/{FACTOR_CODE}/FACTOR_REPORT.md` | 单因子报告 (走 `templates/factor_report.md`, 见 §2.6) | backtest pipeline | 用户 + align |
| `rounds/r{N}/factors/{FACTOR_CODE}/charts/*.png` | 6 图 (§2.2, `scripts/charts.py:render_factor_charts`) | charts.py | FACTOR_REPORT 嵌入 |
| `rounds/r{N}/factors/_summary.csv` | 多 Factor 横向 (§2.3) | backtest pipeline | 用户 + align |
| `rounds/r{N}/strategies/{STRATEGY_CODE}/` | 单策略隔离目录 (条件: §3 触发) | RQAlphaPlusRunner | align |
| `rounds/r{N}/strategies/_summary.csv` | 多策略横向 (§3.5) | backtest pipeline | 用户 + align |

### §2.1.1 流程图

```
rounds/r{N}/
├── factors/                         ← Phase A 隔离区
│   ├── {FACTOR_CODE_1}/             # factor.py 主 Factor 类
│   │   ├── score.parquet            # FactorResult.factor_values
│   │   ├── forward_returns.parquet  # FactorResult.forward_returns (各 horizon)
│   │   ├── ic.parquet               # FactorResult.ic 时序 (各 horizon)
│   │   ├── groups_5.parquet / groups_10.parquet / groups_20.parquet
│   │   ├── coverage_series.parquet  # FactorResult.coverage_series
│   │   ├── factor_quick_check.json  # ★ 8 字段产物 (§2.4)
│   │   ├── FACTOR_REPORT.md         # 单因子核心指标 + 业务嗅探节
│   │   ├── charts/                  # 图表 (累计 IC / 分组净值 / 多空净值 / 月度热力)
│   │   └── _replay/                 # ReplayCache 暂存 (parquet, hash 命中跳过重算)
│   ├── {FACTOR_CODE_2}/
│   └── _summary.csv                 # 横向对比 (各 Factor × 核心指标)
└── _metadata.json
```

**FactorRunner 调度** (每个 Factor 类独立跑一次):

```python
from quant_core.factor import load_factor_classes, FactorRunner, ReplayCache
from common.parallel import pstarmap

factor_classes = load_factor_classes("factor/research/{user}/{name}/exploration/factor.py")
runner = FactorRunner()

def run_single_factor(factor_cls, round_dir, spec_cfg):
    factor_dir = round_dir / "factors" / factor_cls.factor_code
    factor_dir.mkdir(parents=True, exist_ok=True)
    result = runner.run(
        factor=factor_cls,
        start=spec_cfg["start"], end=spec_cfg["end"],
        universe=spec_cfg["universe"],
        horizons=(1, 5, 20),
        n_groups=10,
        save_cache=True,                                       # 落 .data/cache 第三层
        replay_cache=ReplayCache(root=factor_dir / "_replay"), # round 暂存
    )
    save_factor_artifacts(result, factor_dir)
    return factor_cls.factor_code, result.metrics

# 各 Factor 独立 → 进程级并行 (无跨子状态依赖)
results = pstarmap(run_single_factor,
                    [(cls, round_dir, spec_cfg) for cls in factor_classes])
```

> `common.parallel.pstarmap` 进程级并行, 函数必须模块级 (pickle 序列化要求).

### §2.2 单因子目录产物 (★ 详细清单 — 来自 FactorResult 字段映射)

`FactorResult` 含 12 字段, 全部落地为对应文件:

| FactorResult 字段 | 类型 | 落地文件 | 用途 |
|---|---|---|---|
| `factor_values` | pd.DataFrame (date × symbol) | `score.parquet` | 因子值面板; align 锚点对账 + standard cache 第三层 |
| `forward_returns` | dict[horizon → DataFrame] | `forward_returns.parquet` (multi-horizon stack) | 各 horizon 远期收益; debug 用 |
| `ic` | dict[horizon → {ic_series, ic_mean, ic_std, t_stat, n}] | `ic.parquet` (各 horizon 一份) | IC 时序; align §3.1.1 终态锚点 |
| `groups` | dict[horizon → {group_navs, monotonicity, spread}] | `groups_5.parquet` / `groups_10.parquet` / `groups_20.parquet` | 分组净值; 业务嗅探 §2.5 + align |
| `ir` | dict[horizon → float] | 嵌入 `factor_quick_check.json.summary` | IR 各 horizon |
| `annualized_icir` | dict[horizon → float] | 嵌入 `factor_quick_check.json.summary` | ICIR 年化各 horizon |
| `coverage_series` | pd.Series | `coverage_series.parquet` | 每日 universe 覆盖率; 数据质量监控 |
| `metrics` | dict[str, Any] | 嵌入 `factor_quick_check.json.summary` / `performance` | 综合 metrics dump |
| `cache_paths` | dict[str, str] | 嵌入 `_metadata.json.cache_paths` | 第三层 cache 路径回写 |
| `from_cache` | bool | 嵌入 `_metadata.json` | 本次是否命中 ReplayCache |
| `run_id` | str | 嵌入 `_metadata.json` | RunRecord 关联 ID |
| `duration_ms` | int | 嵌入 `_metadata.json` | 性能监控 |

**生成图表** (调本 skill `scripts/charts.py:render_factor_charts(round_dir, factor_code)` 一次性生成全套, 仅依赖 matplotlib + pandas + numpy):

| 图表 | 数据源 | 渲染函数 |
|---|---|---|
| `charts/cumulative_ic.png` | `ic.parquet` 累计 IC + mean IC / 年化 ICIR | `cumulative_ic_chart` |
| `charts/groups_nav.png` | `groups_10.parquet` N 分组净值 (RdYlGn 渐变 + G_top 回撤副图) | `groups_nav_chart` |
| `charts/long_short_nav.png` | `groups_10.parquet` G_N-G_1 多空净值 + 回撤右轴 | `long_short_nav_chart` |
| `charts/annual_heatmap.png` | `groups_10.parquet` G_top 月度收益年×月矩阵 | `annual_heatmap_chart` |
| `charts/factor_distribution.png` | `score.parquet` 末截面 hist + 时序 mean/std | `factor_distribution_chart` |
| `charts/coverage_series.png` | `coverage_series.parquet` 覆盖率 + 60% 阈值线 | `coverage_series_chart` |

> 缺失产物的图静默跳过. CLI: `python scripts/charts.py <round_dir> <FACTOR_CODE>`.

### §2.3 多 Factor 横向汇总 (`factors/_summary.csv`)

```
| factor_code | avg_window_ic | annualized_icir | long_short_total_return | ls_sharpe | max_dd | suspect |
| MAIN_FACTOR | 0.045         | 0.85            | 1.23                    | 1.32      | -0.18  | false   |
| SUB_A       | 0.038         | 0.72            | 0.95                    | 1.05      | -0.22  | false   |
```

### §2.4 `factor_quick_check.json` — 8 字段标准化产物

每个 `factors/{FACTOR_CODE}/factor_quick_check.json` 含 8 段, 供 align / standard 消费:

```python
{
  "ok": True,
  "metadata": {                          # ① factor_cls 8 字段
    "factor_code": "...", "factor_name": "...", "category": "...",
    "version": "...", "market": "...", "frequency": "...",
    "author": "...", "description": "...",
  },
  "params": {                            # ② 回测参数
    "pool": "HS300", "start_date": "2014-01-01", "end_date": "2024-12-31",
    "horizons": [1, 5, 20], "n_groups": 10,
    "universe_size": 300, "date_count": 2671,
  },
  "summary": {                           # ③ 核心指标聚合 (★ standard 入库门槛指标)
    "coverage": 0.96, "missing_rate": 0.04,
    "factor_min": -1.5, "factor_max": 1.8, "factor_mean": 0.02,
    "avg_window_ic": {"1d": 0.012, "5d": 0.028, "20d": 0.045},     # IC mean 各 horizon
    "icir_window": {"1d": 0.3, "5d": 0.6, "20d": 0.85},            # IR 各 horizon
    "annualized_icir": {"1d": 4.7, "5d": 4.2, "20d": 3.5},         # ICIR 年化
    "long_short_total_return": 1.23,                                # 多空累计 (Q10-Q1)
    "long_short_annualized_return": 0.082,                          # 多空年化
    "long_short_sharpe": 1.32,
    "long_short_max_drawdown": -0.18,
    "long_short_calmar": 0.45,
    "long_annualized_excess": 0.067,                                # 多头年化超额 (vs 等权)
  },
  "statistics": {                        # ④ 因子值分布统计
    "histogram": {"bins": [...], "counts": [...]},
    "coverage_series": {"dates": [...], "values": [...]},
    "latest_distribution": {"top": [(sym, value), ...], "bottom": [...]},
    "monotonicity_5": 0.92, "monotonicity_10": 0.87, "monotonicity_20": 0.78,
  },
  "ic": {                                # ⑤ IC 详细 (默认 horizon)
    "horizon": 20, "label": "20日窗口",
    "series": {"dates": [...], "values": [...], "cumulative": [...]},
    "t_stat": 2.8, "p_value": 0.005, "n_periods": 132,
  },
  "returns": {                           # ⑥ 分组净值 (5/10 主, 20 备)
    "group_nav_5": {"dates": [...], "groups_nav": [[...], ...], "long_short_nav": [...]},
    "group_nav_10": {...},
    "group_bar_5": {"groups": ["Q1", "Q2", ...], "cum_returns": [...]},
    "group_bar_10": {...},
  },
  "performance": {                       # ⑦ 分组性能矩阵
    "group_5":  [{"group": "Q1", "ann_return": 0.18, "sharpe": 1.2, "max_dd": -0.15, "calmar": 1.2}, ...],
    "group_10": [...],
  },
  "checks": {                            # ⑧ 校验 + suspect 标记
    "syntax": "passed", "template": "passed", "shape": "passed",
    "correlation_with_reference_value": null,
    "suspect": false,
    "suspect_breaches": [],
  }
}
```

### §2.6 FACTOR_REPORT.md 模板

每个 `factors/{FACTOR_CODE}/FACTOR_REPORT.md` 走 `templates/factor_report.md` 模板, 由 backtest pipeline 在 Phase A 末尾自动渲染填充:

- §1 核心指标对照表 (从 `factor_quick_check.json.summary` + SPEC §4 锚点)
- §2 各 horizon IC (从 `ic.parquet`)
- §3 分组单调性 (从 `groups_10.parquet` + `factor_quick_check.json.performance`)
- §4 业务嗅探 (`scripts/sanity_check.py:render_markdown_section`, 见 §2.5)
- §5 原文锚点对账 (条件: research_replication)
- §6 charts 索引 (链接 §2.2 落地 6 图)
- §7 下一步路由建议

模板字段未填时保留 `{placeholder}`, 由 align 阶段补全. 模板修改需经 skill PR review.

### §2.5 业务嗅探 (写入 FACTOR_REPORT.md 末段)

**目的**: 检测"好得离谱"的间接信号 (前视防御由 quant_core 已保证, 这里专注业务 SUSPECT).

`agent/skills/factor/backtest/scripts/sanity_check.py` 提供:

```python
from agent.skills.factor.backtest.scripts.sanity_check import run_all_checks, render_markdown_section

report = run_all_checks(
    group_nav=groups_10_df,
    ic_series=ic_series,
    metrics={"rank_ic_mean": ..., "rank_icir": ...,
             "ls_annual": ..., "ls_sharpe": ..., "ls_calmar": ...,
             "long_annual": ...},
    ascending=False,
)
report_md += render_markdown_section(report)  # 写 FACTOR_REPORT.md 末段
if report["has_suspect"]:
    save_round_metadata(round_dir, phases={"backtest_suspect": True,
                                            "breaches": report["suspect_breaches"]})
```

**4 嗅探函数 + 6 SUSPECT 阈值**:

| 函数 | 检测 | 触发 |
|---|---|---|
| `check_group_monotonicity` | 分组净值单调性 / 中间组紊乱 / G1-G2 跳跃 | pairwise<60% / 中间<40% / jump>3× → WARN |
| `check_group_direction` | G1 是否最优组 | 方向倒转 → WARN |
| `check_ic_cumulative_slope` | 累计 IC 年化斜率 | >0.50/年 → SUSPECT |
| `check_extreme_metrics` | rank_ic / ICIR / Sharpe / Calmar / 年化超阈值 | 任一 → SUSPECT |

| 指标 | 阈值 | 依据 |
|---|---|---|
| rank_ic_mean | >0.10 | 典型好因子 0.03-0.08 |
| rank_icir | >2.5 | 非高频几乎不可能 |
| ls_annual | >0.25 | 月频截面天花板 |
| ls_sharpe / ls_calmar | >3.0 | 同上 |
| long_annual | >0.30 | 超全市场均值+30% |
| ic_cumulative_slope | >0.50 | 正常组 ~0.3 |

**SUSPECT gate**: 任一 FACTOR_REPORT 含 SUSPECT → round `_metadata.json.backtest_suspect = true` → `/auto-factor:standard` 入库前必须排查或显式覆盖.

---

## §3 Phase B — 策略复现 (可选, RQAlphaPlus)

> **触发**: `rounds/r{N}/strategy.py` 存在 (由 construct §4.3 生成). 无 → Phase B skipped.
> **当前状态**: scripts/templates 待重构. agent 跑 Phase B 时按本节文档直接调 `quant_core.strategy.RQAlphaPlusRunner` 即可.

### §3.1 流程与目录结构

```
rounds/r{N}/
├── strategy.py                         # construct 阶段生成的 N 个策略 class
├── strategies/                         ← Phase B 隔离区
│   ├── {STRATEGY_CODE_1}/              # strategy.py 第一个策略 class
│   │   ├── _backtest_config.json       # 回测参数 (从 SPEC §4 + 构造参数)
│   │   ├── nav.parquet                 # NavFrame 序列化 (含 nav / benchmark_nav)
│   │   ├── portfolio.parquet           # BacktestResult.portfolio 时序
│   │   ├── positions.parquet           # BacktestResult.positions 持仓快照
│   │   ├── trades.parquet              # BacktestResult.trades 交易记录
│   │   ├── strategy_quick_check.json   # 策略 8 字段产物 (§3.3)
│   │   ├── statistic_all.csv           # 全区间统计
│   │   ├── statistic_by_year.csv       # 分年度统计
│   │   ├── BACKTEST_REPORT.md          # 单策略报告
│   │   └── charts/                     # NAV / 回撤 / 持仓变化 / 月度热力
│   ├── {STRATEGY_CODE_2}/
│   └── _summary.csv                    # 多策略横向对比
└── _metadata.json
```

### §3.2 RQAlphaPlus 调用

```python
from quant_core.strategy import RQAlphaPlusRunner, BacktestResult, NavFrame
from common.parallel import pstarmap

def run_single_strategy(strategy_cls, round_dir, spec_cfg, factor_cache_dir):
    """单策略完整 Phase B 流水线."""
    strat_dir = round_dir / "strategies" / strategy_cls.strategy_code
    strat_dir.mkdir(parents=True, exist_ok=True)

    # 实例化策略 + 注入 Phase A 因子 cache
    strategy = strategy_cls()
    strategy._factor_cache_dir = factor_cache_dir   # 由 strategy.init() 内部读取

    runner = RQAlphaPlusRunner()
    result: BacktestResult = runner.run(
        strategy=strategy,
        start_date=spec_cfg["start"],
        end_date=spec_cfg["end"],
        initial_cash=spec_cfg.get("initial_cash", 1_000_000),
        benchmark=spec_cfg.get("benchmark", "000300.XSHG"),
        universe=spec_cfg["universe"],
        frequency=spec_cfg.get("frequency", "1d"),
        matching_type="current_bar",
        slippage_model="PriceRatioSlippage",
        commission_multiplier=spec_cfg.get("commission_mult", 1.0),
        tax_multiplier=spec_cfg.get("tax_mult", 1.0),
        stock_t1=True,
        plot=False,
        log_level="error",
        matrix_root=".data/matrix",
    )
    save_strategy_artifacts(result, strat_dir)
    return strategy_cls.strategy_code, result.summary

results = pstarmap(run_single_strategy,
                    [(cls, round_dir, spec_cfg, factor_cache_dir) for cls in strategy_classes])
```

### §3.2.1 并行模型 (硬约束)

`RQAlphaPlusRunner.run()` **自身不带并行** — 内部走 `rqalpha.run_func()` 单线程同步.
RQAlpha 框架用 **全局 config + Mod 注册表 + 事件总线**, 不可重入, 同进程内不能并发跑多个回测.

Phase B 并行只能在**进程级**:
- 每个进程**独立实例化** `RQAlphaPlusRunner()`, 不共享, 不跨进程传递
- 每个进程**独立 rqalpha config + Mod 注册** — 子进程 fork 前不要 import rqalpha (避免父进程污染)
- `run_single_strategy` 必须**模块级函数** (`pstarmap` multiprocessing pickle 要求)
- `factor_cache_dir` 通过参数透传 — 子进程内 strategy 自行读, 不依赖共享内存
- 失败隔离: 单进程异常不影响其他进程; `pstarmap` 收集异常后主进程汇总
- 资源上限: 子进程数 ≤ `min(CPU 核数, strategy 数, 内存 / 单实例占用)`

> 同进程同步多次调用 `RQAlphaPlusRunner.run()` 是允许的 (RQAlpha 内部每次重置), 但慢; 生产推荐进程级.

### §3.3 单策略产物 (★ 详细清单 — 来自 BacktestResult + NavFrame 字段映射)

`BacktestResult` 含 6 大字段, 全部落地:

| BacktestResult 字段 | 类型 | 落地 | 用途 |
|---|---|---|---|
| `nav` | NavFrame (`nav: Series` + `benchmark_nav: Series` + `annualizer: int`) | `nav.parquet` (含两列) | NAV 时序; align 锚点对账 + standard NAV |
| `portfolio` | pd.DataFrame (date × {cash, market_value, total_value, ...}) | `portfolio.parquet` | 组合时序; 月度归因 |
| `summary` | dict[str, Any] (RQAlpha 原生 summary) | 嵌入 `strategy_quick_check.json.summary` | 全区间指标 |
| `positions` | pd.DataFrame (date × symbol × qty/weight) | `positions.parquet` | 持仓时序; 调仓分析 |
| `trades` | pd.DataFrame (datetime × symbol × side × qty × price × cost) | `trades.parquet` | 交易明细; 换手率 / 滑点分析 |
| `raw` | dict[str, Any] | 嵌入 `strategy_quick_check.json.raw_metadata` | RQAlpha 原始 result dict (debug 用) |

**NavFrame 计算属性** (`summary()` 调用产生):

| 属性 | 含义 |
|---|---|
| `annualized_return` | 年化收益率 |
| `annualized_vol` | 年化波动率 |
| `sharpe` | 夏普比率 |
| `calmar` | Calmar 比率 |
| `max_drawdown` | 最大回撤 |
| `drawdown` | 回撤时序 |
| `returns` | 收益时序 |
| `cum_return` | 累计收益 |

### §3.4 `strategy_quick_check.json` — 策略 8 字段标准化产物

每个 `strategies/{STRATEGY_CODE}/strategy_quick_check.json` 含 8 段:

```python
{
  "ok": True,
  "metadata": {                          # ① strategy_cls 元数据
    "strategy_code": "TopK_Equal", "based_on_factor": "MAIN_FACTOR",
    "tags": {"category": "factor_replication", "is_temporary": True},
  },
  "params": {                            # ② 回测参数
    "start_date": "...", "end_date": "...", "benchmark": "000300.XSHG",
    "initial_cash": 1000000, "frequency": "1d",
    "commission_mult": 1.0, "tax_mult": 1.0, "stock_t1": True,
    "universe_size": ..., "trading_days": ...,
  },
  "summary": {                           # ③ NAV 核心指标 (全区间)
    "total_return": ..., "annualized_return": ...,
    "annualized_vol": ..., "sharpe": ..., "calmar": ...,
    "max_drawdown": ..., "max_drawdown_duration_days": ...,
    "win_rate_daily": ..., "win_rate_monthly": ...,
    "vs_benchmark": {
      "alpha_annualized": ..., "beta": ...,
      "information_ratio": ..., "tracking_error": ...,
      "excess_return": ..., "excess_max_drawdown": ...,
    },
  },
  "statistics": {                        # ④ 时序统计
    "nav_series": {"dates": [...], "strategy": [...], "benchmark": [...]},
    "drawdown_series": {"dates": [...], "values": [...]},
    "returns_distribution": {"bins": [...], "counts": [...]},
    "monthly_returns_matrix": {"year_month": [...], "strategy": [...], "benchmark": [...]},
  },
  "trading": {                           # ⑤ 调仓与交易
    "rebalance_count": ..., "avg_holding_days": ...,
    "turnover_annualized": ..., "turnover_per_rebalance": ...,
    "total_commission": ..., "total_tax": ..., "total_slippage": ...,
    "buy_trades": ..., "sell_trades": ...,
  },
  "positions": {                         # ⑥ 持仓特征
    "avg_holdings": ..., "max_holdings": ..., "min_holdings": ...,
    "concentration_top10_pct": ..., "concentration_top20_pct": ...,
    "industry_distribution": {...},      # 行业分布 (条件: SPEC 提供行业映射)
    "market_cap_quintile": {...},        # 市值分位分布
  },
  "performance": {                       # ⑦ 分时期表现
    "by_year": [{"year": 2014, "return": ..., "sharpe": ..., "max_dd": ..., "win_rate": ...}, ...],
    "by_month": [...],
    "rolling_sharpe_252d": {"dates": [...], "values": [...]},
  },
  "checks": {                            # ⑧ 校验
    "shape": "passed", "no_lookahead": "passed",
    "cash_balance_check": "passed",
    "anomalies": [],                     # 净值跳变 / 大额回撤 / 异常调仓 等
  }
}
```

### §3.5 多策略横向汇总 (`strategies/_summary.csv`)

```
| strategy_code  | based_on_factor | annual_return | sharpe | max_dd | calmar | win_rate | turnover | alpha  | ir   |
| TopK_Equal     | MAIN_FACTOR     | 0.18          | 1.32   | -0.15  | 1.20   | 0.56     | 0.45     | 0.067  | 0.85 |
| Q5_Q1          | MAIN_FACTOR     | 0.12          | 1.08   | -0.18  | 0.67   | 0.52     | 0.62     | 0.045  | 0.62 |
```

### §3.6 策略复现 vs 标准策略 (边界)

| 维度 | 策略复现 (本 phase) | 标准策略 (strategy/standard/) |
|---|---|---|
| 位置 | rounds/r{N}/strategies/{STRATEGY_CODE}/ | strategy/standard/{cat}/{name}/v{N}/ |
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
.venv/bin/python3 agent/plugins/auto-factor/skills/backtest/scripts/validate_artifacts.py \
    factor/research/{user}/{name}/rounds/r{N} \
    --horizons 21,63,126

# Phase B — strategy 产物校验 (有 strategy.py 才跑)
.venv/bin/python3 agent/plugins/auto-factor/skills/backtest/scripts/validate_strategy_artifacts.py \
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

**round 顶层**: `_metadata.json` (含 `phases.backtest_factors`) + `BACKTEST_REPORT.md` (FAIL) + `factors/_summary.csv` (WARN).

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

**Phase B 三种合法状态**:
1. `_metadata.json.phases.backtest_strategies = "skipped"` + 无 `strategy.py` → ✅ 跳过 (无配套策略)
2. `phases.backtest_strategies = "done"` + 有 `strategy.py` + `strategies/` 齐 → ✅ 校验产物
3. 有 `strategy.py` 但 phase 不是 'skipped'/'done' → ❌ FAIL (Phase B 未跑或失败)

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
| `sanity_check.py` | `agent/plugins/auto-factor/skills/backtest/scripts/sanity_check.py` | 业务嗅探 (4 函数 + 6 阈值, 写入 FACTOR_REPORT 末段) |
| `charts.py` | `agent/plugins/auto-factor/skills/backtest/scripts/charts.py` | Phase A 图表渲染 (6 图: 累计 IC / 分组净值 / 多空净值 / 月度热力 / 因子分布 / 覆盖率); 入口 `render_factor_charts(round_dir, factor_code)`; CLI `python scripts/charts.py <round_dir> <FACTOR_CODE>`. 支持新 (ic_{h}d.parquet / groups_{h}d_group_navs.parquet) + 老 (ic.parquet / groups_10.parquet) 两种命名 |
| `validate_artifacts.py` | `agent/plugins/auto-factor/skills/backtest/scripts/validate_artifacts.py` | ★ **Phase A 产物强制回检** (§3.7) — 校验 round 顶层 (_metadata.json + BACKTEST_REPORT.md + _summary.csv) + 每个 factor 子目录 (score / coverage / forward_returns × N / ic × N / groups × N × 4 / factor_quick_check.json 8 字段 / FACTOR_REPORT.md / 6 图). FAIL 阻 align/standard. CLI `python scripts/validate_artifacts.py <round_dir> [--horizons 21,63,126] [--strict]` |
| `validate_strategy_artifacts.py` | `agent/plugins/auto-factor/skills/backtest/scripts/validate_strategy_artifacts.py` | ★ **Phase B 产物强制回检** (§3.7) — 校验每个 strategy 子目录 (nav / portfolio / positions / trades 4 parquet / _backtest_config + strategy_quick_check 8 字段 2 json / statistic_all + by_year 2 csv / BACKTEST_REPORT.md / 4 图) + tags.is_temporary 检查. 兼容三种状态: phase=skipped 合法跳过 / phase=done 必须齐全 / strategy.py 存在但 phase 不正确 → FAIL. CLI `python scripts/validate_strategy_artifacts.py <round_dir> [--strict] [--skip-if-no-strategy-py]` |
| `templates/factor_report.md` | `agent/plugins/auto-factor/skills/backtest/templates/factor_report.md` | FACTOR_REPORT 模板 (7 节, §2.6 详述), 由 backtest pipeline 自动填充 |
| `references/data_format.md` | `agent/plugins/auto-factor/skills/backtest/references/data_format.md` | 数据格式规范 (read-only 参考) |
| `quant_core.factor.FactorRunner` | `quant_core/factor/runner.py` | Phase A 调度: 逐日 calc + 多 horizon IC + 分组 + 8 字段产物 |
| `quant_core.strategy.RQAlphaPlusRunner` | `quant_core/strategy/rqalpha_runner.py` | Phase B 调度 (单进程串行, 多策略走 `common.parallel.pstarmap` 进程级并行, 见 §3.2.1) |
| `quant_core.utils.round_manager` | `quant_core/utils/round_manager.py` | `save_round_metadata` (phases 增量 merge) / `next_round_dir` / `get_current_round_dir` |

> **当前状态**: backtest pipeline 入口脚本待后续重新构建. agent 跑 backtest 时按 §2 / §3 直接调 `FactorRunner` 和 `RQAlphaPlusRunner`, 走 `charts.py` 生成图表 + `factor_report.md` 模板填充.
