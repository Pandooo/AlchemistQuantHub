---
name: backtest
description: 因子回测工具。基于 quant_core.strategy.RQAlphaPlusRunner 三阶段流水线 (pre→engine→post)，输出 RQAlphaPlus NAV + IC/IR/分组等因子核心观察指标 + 业务嗅探节 (单调性 / 极端指标 SUSPECT)。触发词：/auto-factor:backtest、回测、跑因子
argument-hint: [factor_name] [--round rN]
allowed-tools: [Read, Glob, Grep, Bash, Write, Edit, AskUserQuestion]
# ── 流程编排 (详见 /auto-factor:factor) ──
phase: 3
depends-on: ["construct 已产出 factor.py + score.parquet"]
produces: ["factor/research/{user}/{name}/rounds/r{N}/BACKTEST_REPORT.md"]
next: /auto-factor:align 或 /auto-factor:standard
skip-allowed: false
---

# /auto-factor:backtest — 回测执行 (Phase 3)

> **流程位置**: Phase 3 — 上一步: `/auto-factor:construct` | 下一步: 条件路由（§5）
> **交互模式**: 全自动三阶段流水线 + 业务嗅探, 仅在 ASK 触发点中断。

> **前视防御依据**: 因子值计算的前视防御由 `quant_core.factor.execute._build_window_data` 物理切片 (`[T-window+1, T]`) + `validators.validate_factor` AST 检测 (.shift 负数 / bfill / merge) 共同保证, 不需独立 phase. 业务嗅探节 (§2.3) 检测"好得离谱"的间接信号 (单调性紊乱 / 极端 IC/Sharpe / 累计 IC 斜率), 触发 SUSPECT 阻止 `factor-standard` 入库.

---

## §1 前置准备

### 1.1 前置条件

- `factor/research/{user}/{name}/SPEC.md` 存在（路径从 `_path_index.yaml` 获取）
- `factor/research/{user}/{name}/` 下因子代码已通过 `construct` 阶段 (validate_factor 静态通过 + execute_factor 跑通)
- 信号数据已生成

### 1.2 轮次管理

回测结果写入 `factor/research/{user}/{name}/rounds/r{N}/`，与 align 共享轮次号。

| 场景 | 处理 |
|------|------|
| 当前轮次不存在 | `next_round_dir()` 创建 |
| 当前轮次无 BACKTEST_REPORT.md | 复用当前轮次 |
| 当前轮次已有 BACKTEST_REPORT.md | 创建新轮次 |

使用 `save_round_metadata()` 更新 phases: `{"backtest": "done"}`。

### 1.3 回测区间对齐（不可跳过）

1. Read SPEC.md §4 "回测区间与预期"，提取起止日期
2. 验证信号数据时间范围与 SPEC 一致（允许因预热略晚，不得早于或自行缩短/延长）
3. 不一致 → **停止**，AskUserQuestion 报告偏差

> **禁止凭臆想设定回测区间** — 唯一合法来源是 SPEC.md §4。

---

## §2 三阶段流水线

```
rounds/r{N}/
├── strategy_for_factor.py          ★ 因子→策略适配 (init + handle_bar 包装)
│
├── pre_backtest.py   ──→  WeightFrame + 价格面板 + benchmark
│                          │
│                     quant_core.strategy.RQAlphaPlusRunner.run()
│                          │
│                          ▼
│                       NavFrame
│                          │
├── post_backtest.py  ←────┘ + factor.score (来自 construct cache)
│         │
│         ├── nav.csv, ic_series.csv, groups_{5,10,20}.csv, statistic_*.csv
│         ├── factor_ic_stats.json   ← ★ 因子 8 字段核心产物
│         ├── charts/*.png           ← 图表 (quant_core.report 模块, M2+ 待补)
│         ├── _metadata.json
│         └── BACKTEST_REPORT.md
```

每轮回测在 `rounds/r{N}/` 下生成 **3 个脚本** + 完整产物。核心引擎: `quant_core.strategy.RQAlphaPlusRunner`。

> **核心设计**:
> - 走 RQAlphaPlus 风格 (init + handle_bar), 在 round 内构建 `strategy_for_factor.py` 临时适配器, 不污染 `strategy/standard/`
> - 产物在 RQAlpha NAV 之外额外输出 **8 字段因子核心观察指标** (metadata / params / summary / statistics / ic / returns / performance / checks), 供 align 与 standard 阶段消费

### ★ 模板使用规则（铁律）

**Phase A (strategy_for_factor.py + pre_backtest.py)**:
1. **必须基于** `templates/strategy_for_factor.py` + `templates/pre_backtest.py` 生成，禁止从头自写
2. `strategy_for_factor.py`: 因子→策略适配, 类继承 `quant_core.strategy.StrategyBase`, 实现 `init(context)` + `handle_bar(context, bar_dict)`; 内部读取 construct 阶段的 `score.parquet` 转 `WeightFrame`
3. `pre_backtest.py`: agent 只需填充 `[CUSTOMIZE]` 配置常量 + 3 个数据函数：
   - `load_factor_score()` → 因子值 DataFrame (来自 `.data/cache/<user>_factor_<name>/score.parquet`)
   - `factor_to_weight_frame()` → `WeightFrame` (按 SPEC §3 仓位逻辑, 通常 top-K + 等权 / 按因子值加权)
   - `load_market_data()` → `(prices, benchmark_prices)` — **benchmark_prices 不可为 None**
4. `main()` / `_run_engine()` 禁止修改 — 自动调用 RQAlphaPlusRunner + 无条件保存基准

**Phase B (post_backtest.py)**:
1. **必须基于** `templates/post_backtest.py` 生成，禁止从头自写
2. 输出输出 **8 字段核心产物结构** (见 §2.2)
3. **图表暂用通用 matplotlib** — 长期方案是 `quant_core.report.blocks` 模块 (M2+ 待补, 当前用通用 matplotlib + 注释占位)
4. Agent 只需定制标 `[CUSTOMIZE]` 的函数, 不可改 `generate_factor_metrics()` / `generate_report()` / `main()`

### 2.1 Phase A: strategy_for_factor.py + pre_backtest.py

#### 2.1.1 strategy_for_factor.py — 因子→策略适配 (★ 核心改造)

**为什么需要这个文件**:
- RQAlphaPlus 风格回测需要 init + handle_bar 入口, 不能直接吃 SignalFrame
- 但因子研究阶段**不应**污染 `strategy/standard/` (那是策略库), 也不应注册临时策略到全局
- 解法: 在 `rounds/r{N}/strategy_for_factor.py` 写**临时局部策略类** (继承 StrategyBase), 仅本轮回测使用; 不入策略库, 不暴露 outside

**模板** (`templates/strategy_for_factor.py`):

```python
"""临时因子→策略适配器 — 仅本轮回测使用, 不入 strategy/standard/."""
from quant_core.strategy.strategy_base import StrategyBase
from quant_core.strategy.weight_frame import WeightFrame
import pandas as pd


class FactorBacktestStrategy(StrategyBase):
    strategy_code = "FACTOR_BT_{factor_name}_{round}"
    tags = {"category": "factor_backtest", "is_temporary": True}

    def __init__(self, weight_frame: WeightFrame):
        self._weights = weight_frame
        self._target_idx = 0

    def init(self, context):
        context.universe = list(self._weights.symbols)
        self._dates = list(self._weights.dates)

    def handle_bar(self, context, bar_dict):
        # 根据当前日期对齐到 weight_frame 的最近一行 (T+1 滞后由调用方处理)
        current = str(context.current_date)
        if current not in self._dates:
            return
        weights_today = self._weights.weights.loc[current]
        for sym, w in weights_today.items():
            if pd.notna(w) and w != 0:
                context.positions[sym] = float(w)
```

#### 2.1.2 pre_backtest.py — 信号→权重 + 跑回测

**模板**: `templates/pre_backtest.py`

**职责**:
1. 加载因子值（从 construct 阶段的 `.data/cache/<user>_factor_<name>/score.parquet`）
2. 因子值 → WeightFrame（按 SPEC §3 仓位逻辑: top-K / 分位 / 加权）
3. 加载市场数据（价格面板 + 基准, 走 MatrixAdapter / 真实价格 matrix）
4. 实例化 `FactorBacktestStrategy(weight_frame)` + 调 `RQAlphaPlusRunner.run()`
5. 保存 NavFrame 到轮次目录

**agent 需定制的 TODO 函数**:

| 函数 | 职责 | 输入来源 |
|------|------|---------|
| `load_factor_score()` | 加载 score.parquet | construct cache |
| `factor_to_weight_frame()` | 因子值→权重 | SPEC §3 仓位管理 + signal_to_weight 工具 |
| `load_market_data()` | 加载价格 + benchmark | MatrixAdapter (close + 指数 close) |

**引擎调用约束**:
- 入口必须是 `WeightFrame`（已 validate）
- `RQAlphaPlusRunner.run(weight_frame, prices, costs=CostModel(stamp_tax=..., commission=...))`
- 成本参数从 SPEC §4 提取
- benchmark_nav 通过 `kwargs.benchmark_nav` 传入 (用于绘超额收益 / 跑赢基准统计)

**Phase A 输出** (保存到轮次目录):

| 文件 | 内容 | 来源 |
|------|------|------|
| `_nav.parquet` | 日度净值 + drawdown + 收益 | `NavFrame` |
| `_trade_log.csv` | 调仓变动 | RQAlpha order log |
| `_backtest_config.json` | 回测参数配置 | SPEC §4 |
| `position_weights.parquet` | 持仓权重明细 | `WeightFrame` |
| `benchmark_nav.parquet` | 基准净值序列 | 基准价格归一化 |

### 2.2 Phase B: post_backtest.py — 因子核心指标输出

**模板**: `templates/post_backtest.py`

**职责**:
1. 读取 Phase A 输出 (`_nav.parquet`, `_backtest_config.json`)
2. 读取 construct cache (`score.parquet`, `ic.parquet`, `groups.parquet`)
3. 调 `quant_core.scorer.{ic_score, ir_score, grouping_test}` 算因子核心指标
4. 输出 **因子 8 字段核心产物结构**:

#### 8 字段产物结构

```python
# rounds/r{N}/factor_quick_check.json
{
    "ok": True,
    "metadata": {                          # ① factor_cls.metadata
        "factor_code": "MOMENTUM_1M",
        "factor_name": "一个月动量",
        "category": "MOMENTUM",
        "version": "0.1.0",
        ...
    },
    "params": {                            # ② 回测参数
        "pool": "HS300",
        "start_date": "2014-01-01",
        "end_date": "2024-12-31",
        "horizon": 5,
        "window_label": "5日窗口",
        "universe_size": 300,
        "date_count": 2671
    },
    "summary": {                           # ③ 核心 4 大指标 (★)
        "coverage": 0.96,
        "missing_rate": 0.04,
        "min": -1.5,
        "max": 1.8,
        "mean": 0.02,
        "latest_date": "2024-12-31",
        "avg_window_ic": 0.045,            # ★ IC mean
        "annualized_icir": 0.85,           # ★ ICIR (年化)
        "long_short_total_return": 1.23    # ★ 多空累计收益
    },
    "statistics": {                        # ④
        "histogram": {"bins": [...], "counts": [...]},
        "coverage_series": {"dates": [...], "values": [...]},
        "latest_distribution": {"top": [...], "bottom": [...]}
    },
    "ic": {                                # ⑤
        "horizon": 5,
        "label": "5日窗口",
        "series": {"dates": [...], "values": [...], "cumulative": [...]}
    },
    "returns": {                           # ⑥ 5/10 分组净值 (核心)
        "group_nav_5": {"dates": [...], "groups_nav": [...], "long_short_nav": [...]},
        "group_nav_10": {...},
        "group_bar_5": {"groups": [...]},   # 各组累计收益
        "group_bar_10": {...}
    },
    "performance": {                       # ⑦ 分组性能表
        "group_5": [{"group": 1, "ann_return": 0.18, "sharpe": 1.2, "max_dd": -0.15}, ...],
        "group_10": [...]
    },
    "checks": {                            # ⑧ 校验
        "syntax": "passed",
        "template": "passed",
        "shape": "passed",
        "correlation_with_reference_value": None
    }
}
```

#### 输出文件集

| 文件 | 内容 | 数据源 |
|------|------|--------|
| `factor_quick_check.json` | ★ 8 字段产物 | quant_core.scorer + post-处理 |
| `nav.csv` | 多头/空头/多空净值（含费/不含费） | NavFrame + grouping |
| `groups_5.csv` / `groups_10.csv` / `groups_20.csv` | N 分组净值 | grouping_test |
| `ic_series.csv` | IC + rank_ic 时序 | ic_score |
| `factor_ic_stats.json` | IC 统计汇总 | ic_score 后处理 |
| `statistic_by_year.csv` | 分年度统计 | NavFrame.summary 分年聚合 |
| `statistic_all.csv` | 全区间统计 | NavFrame.summary |
| `period_returns.csv` | 每期收益率 | NavFrame.returns |
| `daily_returns.csv` | 日度收益分解 (多头/空头/多空) | NavFrame |
| `_metadata.json` | 元数据 + phase 状态 | save_round_metadata() |
| `BACKTEST_REPORT.md` | 完整报告 (含图表嵌入) | template + Phase A/B 数据 |

#### 图表 (★ 临时方案: 通用 matplotlib, M2+ 改 quant_core.report.blocks)

| 图表 | 描述 |
|------|------|
| `charts/long_nav.png` | 多头净值 + 基准 + 超额收益 (主图) + 回撤 (副图) |
| `charts/long_short_nav.png` | 多/空/多空对比 + 多空回撤 |
| `charts/groups_nav.png` | N 分组净值, 颜色深浅排序 |
| `charts/groups_cum.png` | 分组累计收益柱状图 |
| `charts/cumulative_ic.png` | 累计 IC |
| `charts/annual_heatmap.png` | 月度收益热力图 |

> **AQH 当前状态**: `quant_core.report.blocks` 模块 (combined_nav_chart / groups_nav_chart 等) 待 M2+ 补; 当前阶段用通用 matplotlib 实现, 加 `# TODO: M2+ 接 quant_core.report.blocks` 注释。报告内容规范见 `references/report_template.md`。

### 2.3 多子因子模式（条件执行）

当 SPEC 声明 `因子模式: 多因子` 时，一篇报告包含多个独立子因子，每个子因子独立回测。

#### 目录结构

```
r{N}/
├── factors/
│   ├── {sub_factor_name_1}/        # 与单因子完全一致的产物结构
│   │   ├── factor_quick_check.json
│   │   ├── nav.csv / groups_*.csv / ic_series.csv ...
│   │   └── BACKTEST_REPORT.md
│   ├── {sub_factor_name_2}/
│   └── ...
├── factor_performance.csv          # 汇总: 各子因子核心指标横向对比
└── _metadata.json                  # factor_mode: "multi_factor", sub_names, representative
```

#### 并行构建

各子因子彼此独立——因子计算、引擎调用、结果标准化均无跨子单元状态依赖。`pre_backtest.py` 和 `post_backtest.py` **必须以并行方式构建**：

```python
from common.parallel import pstarmap

# Phase A: 并行执行所有子因子的回测
results = pstarmap(run_single_backtest, [(name, cfg) for name in sub_names])

# Phase B: 并行生成所有子因子的标准化输出
pstarmap(generate_sub_outputs, [(name, round_dir / "factors" / name) for name in sub_names])
```

> 使用 `common.parallel` 的 `pmap`/`pstarmap`/`papply` 实现进程级并行，自动利用多核。

#### 汇总与元数据

```yaml
# _metadata.json
factor_mode: "multi_factor"
sub_names: ["sub_a", "sub_b", "sub_c"]
representative: "sub_b"          # 最优子因子 (按 ICIR 排序)
phases: {"backtest": "done"}
```

`factor_performance.csv` 横向对比表 (子因子名 × 核心指标):

| factor | avg_window_ic | annualized_icir | long_short_total_return | sharpe | max_dd |
|---|---|---|---|---|---|

> 完整目录结构见 `references/output_structure.md`。
> 数据格式见 `references/data_format.md`。

---

## §3 配套工具

| 工具 | 用途 |
|------|------|
| `templates/strategy_for_factor.py` | ★ 因子→策略适配器模板 (StrategyBase + init/handle_bar) |
| `templates/pre_backtest.py` | Phase A 模板 (agent 定制 3 个 TODO 函数: load_factor_score / factor_to_weight_frame / load_market_data) |
| `templates/post_backtest.py` | Phase B 模板 (输出 8 字段产物) |
| `scripts/run_backtest.py` | 独立引擎入口 (兼容旧流程) |
| `scripts/generate_report.py` | 独立报告生成 (兼容旧流程) |
| `scripts/factor_quick_check.py` | ★ 计算 8 字段产物 (引用 quant_core.scorer) |

> 输出目录结构: `references/output_structure.md`
> 数据文件格式: `references/data_format.md`
> 报告内容规范: `references/report_template.md`

### 关键 quant_core 接口

```python
from quant_core.strategy import RQAlphaPlusRunner, WeightFrame, NavFrame
from quant_core.strategy.backtest_runner import CostModel
from quant_core.strategy.signal_to_weight import signal_to_weight  # top-K / rank / score / quantile
from quant_core.scorer import ic_score, ir_score, grouping_test
from quant_core.data.adapter import MatrixAdapter
```

### 2.3 业务嗅探 (post_backtest 自动)

**目的**: 检测"好得离谱"的间接信号 (前视防御由 quant_core.factor.execute + validators 保证, 这里专注业务级 SUSPECT).

**调用**:

```python
from agent.skills.factor.backtest.scripts.sanity_check import run_all_checks, render_markdown_section

report = run_all_checks(
    group_nav=groups_df,       # rounds/r{N}/groups.parquet
    ic_series=ic_series,       # rounds/r{N}/ic_series.parquet
    metrics={                  # 来自 post_backtest 算出的指标
        "rank_ic_mean": ...,
        "rank_icir": ...,
        "ls_annual": ...,
        "ls_sharpe": ...,
        "ls_calmar": ...,
        "long_annual": ...,
    },
    ascending=False,           # 因子方向 (默认 G1=最大)
)

# 写进 BACKTEST_REPORT.md 末段
report_md += render_markdown_section(report)

# SUSPECT 触发标记 (factor-standard 入库 gate)
if report["has_suspect"]:
    save_round_metadata(round_dir, phases={"backtest_suspect": True, "breaches": report["suspect_breaches"]})
```

**4 个嗅探函数**:

| 函数 | 检测 | 触发条件 |
|---|---|---|
| `check_group_monotonicity` | 分组净值整体单调性 / 中间组紊乱 / G1-G2 跳跃异常 | pairwise<60% / 中间<40% / jump>3× → WARN |
| `check_group_direction` | G1 是否确实是最优组 | 方向倒转 → WARN |
| `check_ic_cumulative_slope` | 累计 IC 年化斜率 | >0.50/年 → SUSPECT |
| `check_extreme_metrics` | rank_ic / ICIR / Sharpe / Calmar / 年化超阈值 | 任一项 → SUSPECT |

**SUSPECT 阈值** (A股因子经验):

| 指标 | 阈值 | 依据 |
|---|---|---|
| rank_ic_mean | >0.10 | 典型好因子 0.03-0.08 |
| rank_icir | >2.5 | 非高频几乎不可能 |
| ls_annual | >0.25 | 月频截面天花板 |
| ls_sharpe / ls_calmar | >3.0 | 同上 |
| long_annual | >0.30 | 超全市场均值+30% |
| ic_cumulative_slope | >0.50 | 正常组 ~0.3 |

**gate**: BACKTEST_REPORT 含 SUSPECT 时, `factor-standard` skill 入库前必须排查上游 (quant_core.scorer / quant_core.strategy 实现) 或确认业务合理性。

---

## §4 ASK 触发点

| 触发条件 | 行为 |
|---------|------|
| 回测区间与 SPEC 不一致 | 停止，报告偏差 |
| ICIR / Sharpe 超出 SPEC §4 预期上界 2× | 触发业务嗅探 SUSPECT, 不直接终止, 但写入 BACKTEST_REPORT 阻 standard |
| IC 方向与 SPEC 经济逻辑相反 | 停止 (因子写反), 排查正负号 |
| 净值连续性检查发现缺口/跳变 | 报告异常 + 可能原因 |
| factor_quick_check 8 字段任一为空 | 停止, 排查 scorer 输入对齐 |
| 业务嗅探 SUSPECT (§2.3) | BACKTEST_REPORT 末段记录, 阻 standard 入库 |

---

## §5 下一步路由

backtest 完成后, 自动进入下一阶段:

| 条件 | 路由 | 说明 |
|------|------|------|
| 业务嗅探 SUSPECT 触发 | 询问用户 → 修代码 / 排查 quant_core / 确认业务合理性 | 阻 standard, 直至 SUSPECT 解决或显式覆盖 |
| 有研报 + 显著差距 | 询问用户 → `/auto-factor:align --mode full` | 差距分析后可迭代 construct |
| 结果可接受 或 无研报 | 询问用户 → `/auto-factor:standard` | 入库 `factor/standard/<cat>/<name>/v{N}/` |

> **完整流程**: spec → construct → backtest → align → standard. align 完成后并行触发 standard / experience / ops 三路旁路由 (详见 `/auto-factor:factor` 路由表)。