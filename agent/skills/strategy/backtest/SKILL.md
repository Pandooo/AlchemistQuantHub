---
name: backtest
description: 策略回测工具. 走 StrategyRunner 跑 strategy.py 所有 Strategy 类 → rounds/r{N}/strategies/{STRATEGY_CODE}/ 标准产物. 触发词：/auto-strategy-replicate:backtest、回测、跑策略
argument-hint: "[strategy_name] [--round rN]"
allowed-tools: [Read, Glob, Grep, Bash, Write, Edit, AskUserQuestion]
# ── 流程编排 (详见 /auto-strategy-replicate:strategy) ──
phase: 3
depends-on:
  - "construct 已产出 strategy.py + rounds/r{N}/CONSTRUCT_LOG.md (CP1-3 PASS)"
produces:
  - "strategy/{user}/{cat}/{name}/rounds/r{N}/strategies/{STRATEGY_CODE}/  ← 单策略产物"
  - "strategy/{user}/{cat}/{name}/rounds/r{N}/BACKTEST_REPORT.md  ← round 顶层汇总"
next: /auto-strategy-replicate:align 或 /auto-strategy-replicate:standard
skip-allowed: false
---

# /auto-strategy-replicate:backtest — 回测执行 (Phase 3)

> **流程位置**: Phase 3 — 上一步: `/auto-strategy-replicate:construct` | 下一步: 条件路由 (§5)
> **交互模式**: 全自动单 Phase 流水线, 仅在 ASK 触发点中断.
>
> - **strategy.backtest**: **策略本身就是输出** — StrategyRunner 跑 strategy.py 所有 Strategy 类 (SPEC 解析 → prepare() → RQAlphaPlusRunner) 直接产 NAV / portfolio / trades / summary, 无中间评估层
>
> **隔离原则**: 多策略类各自一个 `strategies/{STRATEGY_CODE}/` 隔离目录, 互不污染, 可单独重跑.

> **前视防御依据**: rqalpha event loop + `history_bars` 物理切片 + `StrategyBase` 0 数据耦合 三道保险已保证 (见 construct §3.1 P0 铁律), 不需独立 phase. 业务嗅探 (§2.5) 检测"好得离谱"的间接信号 (Sharpe / Calmar / 年化 / maxdd 极端 / 单日跳变), 触发 SUSPECT 阻止 `strategy-standard` 入库.

---

## §0 可用 quant_core.strategy + rqalpha 工具栈

| API | 模块 | 用途 | 本 skill 落点 |
|---|---|---|---|
| `StrategyRunner` | `quant_core.strategy` | 策略编排调度器: 解析 SPEC → prepare() → 委托 RQAlphaPlusRunner → 包装 StrategyResult | `scripts/run_backtest.py` 主入口 |
| `StrategyResult` | `quant_core.strategy` | 回测产物包装 (BacktestResult + metrics + run_id), 代理 .nav / .portfolio / .trades / .positions / .summary | 产物落盘的源 |
| `BacktestConstraints` | `quant_core.strategy` (re-export from `data.rqalpha_bridge`) | 回测约束 (price_limit / suspension / ...) | SPEC §6 透传, 跟 construct CP3 一致 |
| `NavFrame` | `quant_core.strategy` | 净值序列 + 派生指标 (sharpe / maxdd / calmar) | `StrategyResult.nav` |
| `concurrent.futures.ProcessPoolExecutor` | `concurrent.futures` | 多策略并行 (标准库进程池) | `run_backtest.py` 多 Strategy 并行 |
| `scripts/sanity_check.py` | (本 skill) | 业务嗅探 (sharpe/calmar/年化/maxdd/turnover 阈值 + 单日跳变) | 写入 BACKTEST_REPORT 末段 |

**铁律**:
- ❌ 严禁在 `rounds/r{N}/` 内写 `pre_backtest.py` / `post_backtest.py` 等中间脚本 — `strategy.py` 已经够了, StrategyRunner 编排 prepare() + RQAlphaPlusRunner 直接产标准产物
- ❌ 严禁手写 matplotlib 跑订单撮合 / 自算 NAV — 走 StrategyRunner 即可
- ❌ 严禁修改 SPEC §4 区间凭直觉跑 — 唯一合法来源是 SPEC.md (StrategyRunner 自动解析)
- ❌ 严禁在 strategy.py 用 `try/except Exception` 兜 `order_target_percent` 之类下单 API 的报错 (吞掉所有错误掩盖问题). selected/tradable universe 不一致是已知兼容场景 — 一律走 `self.filter_tradable(selected)`:
  - 自动 `.SZ/.SH → .XSHE/.XSHG`
  - 自动剔除 MatrixDataSource 行情 matrix 无列的标的 (退市 / 数据缺口)
  - 调用方拿到的 obid 列表对 `order_target_percent` 是安全的, 不再需要异常兜底

---

## §1 前置准备

### §1.1 前置条件

- `strategy/{user}/{cat}/{name}/SPEC.md` 存在 + 通过 `validate_spec.py` / `post_spec_check.py`
- `exploration/strategy.py` 存在 + 通过 `/auto-strategy-replicate:construct` (CP1-3 全 PASS)
- `rounds/r{N}/CONSTRUCT_LOG.md` 存在 + 总体 PASS

### §1.2 轮次复用 (沿用 construct 创建的 r{N})

backtest **不创建新轮次**, 直接复用 construct 在 `rounds/r{N}/` 已创建的目录.

| 场景 | 处理 |
|---|---|
| 当前 r{N}/ 无 strategies/ | 在该 r{N}/ 下直接跑 |
| 当前 r{N}/ 已有 strategies/ | AskUserQuestion 确认: 覆盖 vs 新 round (回 construct 重建 r{N+1}) |

完成后用 `save_round_metadata()` 更新 phases:

```json
{
  "phases": {
    "construct": "done",
    "backtest": "done"
  },
  "strategy_codes": ["MAIN_STRATEGY", "VARIANT_A", "VARIANT_B"],
  "backtest_suspect": false,
  "suspect_breaches": []
}
```

### §1.3 回测区间对齐 (不可跳过)

1. Read SPEC.md §4 "回测区间与预期", 提取固定起止日期，或读取明确声明的动态截止日策略 + 初始资金 + benchmark
2. 默认由 StrategyRunner 从 SPEC.md 自动解析 §4/§5/§6 参数；若 SPEC 明确声明 factor/cell 级动态截止日，strategy 模块可实现 `resolve_strategy_backtest_windows(strategy_classes=..., spec_path=...)`，由主入口在启动进程池前一次性解析并把每个 `end_date` 显式传给 StrategyRunner
3. 验证可用 matrix 数据覆盖固定区间或每个动态解析区间；动态策略必须输出可审计的市场水位、因子水位、最后信号日和实际结束日
4. 不一致 → **停止**, AskUserQuestion 报告偏差

> **禁止凭臆想设定回测区间** — 固定日期或动态解析公式都必须先写入 SPEC。动态钩子只能实现 SPEC 已确认的确定性公式，不能静默缩短区间或根据回测结果选择终点；未声明钩子的策略仍完全沿用 StrategyRunner 的固定日期行为。

### §1.4 `--skip-existing` 与净值中继的边界

`--skip-existing` 只用于**任务级断点续跑**：发现某个 `strategies/{code}/summary.json` 已存在时跳过该账户，继续运行尚未完成的其他账户。它不读取期末现金、持仓、策略上下文或待执行订单，**不是净值中继参数**。

当前通用 backtest skill 尚未提供可审计的跨截止日状态中继。虽然底层 `RQAlphaPlusRunner` 有 `init_positions`，但只有初始持仓不足以恢复现金、单位净值基数、策略内部状态、停牌递延队列及边界公司行动。任何“从旧截止日继续到新截止日”的需求必须满足以下二选一：

1. 从 SPEC 起始日完整重放到新截止日；或
2. 由具体策略声明并实现完整的 relay checkpoint，且通过“全区间一次性回测 vs 前段+中继后段”的交易、持仓、费用和 NAV 一致性回归。

没有合格 checkpoint 时必须 fail closed；禁止仅用 `init_positions`、目标权重或重新归一化的后段 NAV 做近似拼接。

---

## §2 主任务 — 策略回测 (RQAlphaPlusRunner)

### §2.1 流程

```
rounds/r{N}/
├── CONSTRUCT_LOG.md                ← construct 已产出
├── strategies/                     ★ backtest 隔离区
│   ├── {STRATEGY_CODE_1}/          # strategy.py 主 Strategy 类 (类名 Strategy)
│   │   ├── nav.csv                 # date, unit_net_value, daily_return, drawdown
│   │   ├── portfolio.parquet       # rqalpha 日级 (cash / market_value / total_value / ...)
│   │   ├── trades.csv              # 成交记录 (datetime / order_book_id / side / quantity / price / ...)
│   │   ├── positions.parquet       # 日级持仓快照
│   │   ├── summary.json            # rqalpha sys_analyser summary (含 sharpe / maxdd / annualized_returns / turnover 等)
│   │   ├── benchmark_nav.csv       # 基准净值 (有 benchmark 才有)
│   │   ├── statistic_all.csv       # 全区间统计 (sharpe / maxdd / calmar / annualized / cumulative)
│   │   ├── statistic_by_year.csv   # 分年度统计
│   │   ├── BACKTEST_REPORT.md      # 单策略报告 (含业务嗅探节)
│   │   └── charts/
│   │       ├── long_nav.png        # factor 风格净值 + 回撤组合图
│   │       ├── nav.png             # legacy 别名, 同 long_nav 风格
│   │       ├── drawdown.png        # 策略/基准/超额回撤序列
│   │       ├── annual_table_actual.png  # 年度收益/超额/回撤汇总
│   │       ├── annual_heatmap.png  # 月度收益热力图
│   │       ├── rolling_metrics.png # 63d/252d 滚动收益 + 回撤
│   │       ├── portfolio_exposure.png # 仓位/现金/NAV
│   │       ├── trade_activity.png  # 月度成交笔数/金额/成本
│   │       ├── position_count.png  # 持仓数量/集中度
│   │       └── summary_snapshot.png # summary 核心指标快照
│   ├── {STRATEGY_CODE_2}/          # 多策略时第二个 Strategy 类
│   ├── ...
│   └── _summary.csv                # 横向对比 (各 Strategy × 关键指标)
└── BACKTEST_REPORT.md              ★ round 顶层汇总
```

**StrategyRunner 调度** (每个 Strategy 类独立跑一次):

```python
from quant_core.strategy import StrategyRunner
from quant_core.strategy.registry import load_strategy_classes

# 加载 strategy.py 所有 StrategyBase 子类
strategy_classes = load_strategy_classes("exploration/strategy.py")
# → [Strategy, VariantA, VariantB, ...]  (Strategy 排首位)

runner = StrategyRunner()
run_windows = _resolve_declared_run_windows(strategy_classes, spec_path)  # 主入口内部可选模块钩子
for strategy_cls in strategy_classes:
    strat_dir = round_dir / "strategies" / strategy_cls.strategy_code
    strat_dir.mkdir(parents=True, exist_ok=True)
    # StrategyRunner 自动: 解析 SPEC → prepare() → RQAlphaPlusRunner → StrategyResult
    window = run_windows.get(strategy_cls.strategy_code, {})
    result = runner.run(strategy_cls, spec_md_path=spec_path, **window)
    save_strategy_artifacts(result, strat_dir)   # nav.csv / portfolio.parquet / trades.csv / ...
    run_sanity_check(result, strat_dir)          # 写入 BACKTEST_REPORT 末段
```

### §2.2 多策略并行

多 Strategy 类时 (SPEC.8 声明子策略), 各 Strategy 计算彼此独立, **必须**并行:

```python
from quant_core.strategy import StrategyRunner
from quant_core.strategy.registry import load_strategy_classes

runner = StrategyRunner()

def run_single_strategy(strategy_cls, round_dir, runner, spec_path):
    """单个 Strategy 类的完整 backtest 流水线."""
    strat_dir = round_dir / "strategies" / strategy_cls.strategy_code
    strat_dir.mkdir(parents=True, exist_ok=True)
    result = runner.run(strategy_cls, spec_md_path=spec_path)
    save_strategy_artifacts(result, strat_dir)
    run_sanity_check(result, strat_dir)
    return strategy_cls.strategy_code, result.summary

for cls in strategy_classes:
    run_single_strategy(cls, round_dir, runner, spec_path)
```

> 使用 `concurrent.futures.ProcessPoolExecutor` 并行多策略, 函数必须模块级 (非 lambda/闭包) — pickle 序列化要求.

**汇总产物** `strategies/_summary.csv`:

| strategy_code | annual_return | sharpe | max_drawdown | calmar | turnover | trades | suspect |
|---|---|---|---|---|---|---|---|
| MAIN_STRATEGY | 0.18 | 1.32 | -0.15 | 1.20 | 0.45 | 88 | false |
| VARIANT_A | 0.12 | 1.08 | -0.18 | 0.67 | 0.62 | 156 | false |

### §2.3 单策略目录产物

每个 `strategies/{STRATEGY_CODE}/` 下完整产物 (从 `BacktestResult` 解构):

| 文件 | 内容 | 数据源 |
|---|---|---|
| `nav.csv` | date, unit_net_value, daily_return, drawdown | `BacktestResult.nav` |
| `portfolio.parquet` | 日级组合 (cash / market_value / total_value / units / static_total_value / ...) | `BacktestResult.portfolio` |
| `trades.csv` | datetime / order_book_id / side / quantity / price / transaction_cost / ... | `BacktestResult.trades` |
| `positions.parquet` | 日级持仓快照 | `BacktestResult.positions` |
| `summary.json` | rqalpha sys_analyser summary 全字段 | `BacktestResult.summary` |
| `benchmark_nav.csv` | 基准净值 (有 benchmark) | `BacktestResult.nav.benchmark_nav` |
| `statistic_all.csv` | 全区间核心指标 | NavFrame 派生 + summary |
| `statistic_by_year.csv` | 分年度 (annual_return / sharpe / maxdd / win_rate / turnover) | `_compute_yearly_stats(portfolio)` |
| `BACKTEST_REPORT.md` | 单策略报告 (含图表引用 + 业务嗅探节) | 模板渲染 |
| `charts/long_nav.png` / `charts/nav.png` | factor 风格净值 + 回撤组合图 (策略 + 基准 + 超额) | `quant_core.strategy.charts` |
| `charts/drawdown.png` | 策略 / 基准 / 超额回撤序列 | `quant_core.strategy.charts` |
| `charts/annual_table_actual.png` | 年度收益 / 基准 / 超额 / 最大回撤 | `quant_core.strategy.charts` |
| `charts/annual_heatmap.png` | 月度收益热力图 | `quant_core.strategy.charts` |
| `charts/rolling_metrics.png` | 63d/252d 滚动年化收益 + 252d 回撤 | `quant_core.strategy.charts` |
| `charts/portfolio_exposure.png` | 市值仓位 / 现金比例 / 单位净值 | `quant_core.strategy.charts` |
| `charts/trade_activity.png` | 月度成交笔数 / 成交金额 / 交易成本 | `quant_core.strategy.charts` |
| `charts/position_count.png` | 持仓数量 / HHI 集中度 | `quant_core.strategy.charts` |
| `charts/summary_snapshot.png` | rqalpha summary 核心指标快照 | `quant_core.strategy.charts` |

### §2.4 关键 quant_core 接口

```python
from quant_core.strategy import (
    StrategyRunner,
    StrategyResult,
    BacktestConstraints,
    NavFrame,
)
from quant_core.strategy.registry import load_strategy_classes
```

### §2.5 业务嗅探 (写入 BACKTEST_REPORT.md 末段)

**目的**: 检测"好得离谱"的间接信号 (前视防御由 rqalpha + StrategyBase + history_bars 保证).

```python
from agent.skills.strategy.backtest.scripts.sanity_check import run_all_checks, render_markdown_section

report = run_all_checks(result)  # 接 StrategyResult (代理 BacktestResult 接口)

# 写入 strategies/{STRATEGY_CODE}/BACKTEST_REPORT.md 末段
report_md += render_markdown_section(report)

# SUSPECT 触发 → 记入 _metadata.json
if report["has_suspect"]:
    save_round_metadata(round_dir,
                        phases={"backtest_suspect": True,
                                "breaches": report["suspect_breaches"]})
```

**5 个嗅探函数 + 7 个 SUSPECT 阈值** (策略口径):

| 函数 | 检测 | 触发 |
|---|---|---|
| `check_extreme_metrics` | sharpe / calmar / 年化收益 / 多头年化 超阈值 | 任一 → SUSPECT |
| `check_unrealistic_drawdown` | cum_return 高但 maxdd 极小 (太顺畅) | maxdd 绝对值 < 2% 且 cum > 30% → SUSPECT |
| `check_nav_jumps` | NAV 单日变动 (撮合 bug / 数据穿越) | 单日 \|ret\| > 20% → SUSPECT |
| `check_turnover_sanity` | 年化换手率 | > 50 → WARN (高频策略需另开 frequency) |
| `check_trade_count` | 总成交笔数 | 0 笔 → WARN (策略未生效); >50000 → WARN |

| 指标 | 阈值 | 依据 |
|---|---|---|
| sharpe | > 5.0 | A 股选股策略天花板典型 2-3 |
| calmar | > 5.0 | 同上 |
| annualized_return | > 0.50 | 50% 年化非高频几乎不可能 |
| long_annual_return | > 0.40 | 多头年化 >40% 警惕 |
| max_drawdown 绝对值 vs cum_return | maxdd < 2% 且 cum > 30% | "太顺畅", 几乎一定是穿越数据 |
| 单日 \|nav 收益率\| | > 0.20 | 个股单日涨跌停 ±10%, 整组合 >20% 几乎必是 bug |
| 年化换手率 | > 50 | 月频策略典型 0.5-2, 周频 2-10 |

**gate**: 任一 BACKTEST_REPORT 含 SUSPECT → round `_metadata.json.backtest_suspect = true` → `/auto-strategy-replicate:standard` 入库前必须排查上游或确认业务合理性.

### §2.7 策略交付门控 (量级异常检测)

> backtest 完成后、生成 BACKTEST_REPORT 之前, 强制做量级异常检测.
> 目的: 抓 PIT bug / universe 缺失 / 基准错位等灾难级问题, **不约束数据源差异导致的正常偏移**.

| 指标 | 通过条件 | 说明 |
|------|---------|------|
| 年化收益 | 与原文同数量级 (不差 10x) | 量级断崖 (e.g. 4% vs 18%) = 必有 bug |
| 最大回撤 | 不超原文 3x | 量级断崖 (e.g. -49% vs -17%) = 必有 bug |
| 实际调仓期 | > 理论期 × 80% | 偏低 = universe / pool 大量为空 |

**不约束**: IR 精确值 / 跟踪误差 / 换手率范围 / 分层形状 (这些是数据源差异导致正常偏移, 不抓)

**门控判定**:
- 全部通过 → 正常生成 BACKTEST_REPORT.md, 进入 §3 顶层汇总
- 任一 FAIL → `AskUserQuestion` 报告异常指标 + 可能原因 (PIT 消费? 基准缺失? universe 不稳定?), 等用户决策是否继续

> **与 §2.5 业务嗅探的关系**: §2.5 抓"好得离谱"的间接信号 (sharpe > 5 / maxdd 不合理小 等); §2.7 抓"量级断崖"的对锚点偏差 (实测 vs SPEC.9 锚点同数量级与否). 二者正交并行.

---

## §3 round 顶层汇总 (rounds/r{N}/BACKTEST_REPORT.md)

backtest 完成后生成顶层报告 (类似 factor.backtest §4 但单 Phase):

```
rounds/r{N}/BACKTEST_REPORT.md
├── §1 概览
│   - 策略列表 (strategies/_summary.csv 横向表)
│   - 业务嗅探汇总 (任一 SUSPECT 高亮)
├── §2 各策略详细结果
│   - 每个 Strategy 单独子节, 链接到 strategies/{STRATEGY_CODE}/BACKTEST_REPORT.md
├── §3 原文锚点对比 (来源类型 = research_replication 时)
│   - SPEC.9 中间锚点 中间锚点 vs 实际 NAV / 分年度指标
│   - SPEC.9 预期区间 vs 实际指标
│   - 偏差汇总 → /auto-strategy-replicate:align(full) 时使用
└── §4 下一步
    - SUSPECT 触发 → 修代码 / 排查 quant_core / 显式覆盖
    - 有差距 → /auto-strategy-replicate:align(full)
    - 可接受 → /auto-strategy-replicate:standard
```

---

## §4 ASK 触发点

| 触发条件 | 行为 |
|---|---|
| 回测区间与 SPEC.9 不一致 | 停止, 报告偏差 |
| 某 Strategy 全程零交易 / portfolio_rows = 0 | 停止, 排查 handle_bar 逻辑或 universe |
| 业务嗅探 SUSPECT | 写入 BACKTEST_REPORT, 阻 standard |
| 与 SPEC.9 预期反向 (e.g. 预期年化 +15%, 实际 -10%) | 停止 (策略写反), 排查代码方向 (SPEC.4 代码方向 代码方向声明) |
| 单日 NAV 跳变 > 20% | 报告异常 + 排查 (数据穿越 / 撮合 bug / 涨跌停未限) |
| 多策略中部分失败 | 单独失败的策略报告 + 让其他继续 vs 全部回滚 |
| 当前 r{N} 已有 strategies/ 产物 | 覆盖当前 r{N} vs 新建 r{N+1} (回 construct) |

---

## §5 下一步路由

backtest 完成后:

| 条件 | 路由 | 说明 |
|---|---|---|
| 业务嗅探 SUSPECT | 询问用户 → 修代码 / 排查 quant_core / 显式覆盖 | 阻 standard 直至 SUSPECT 解决 |
| 结果异常 (指标超 SPEC 预期 2×+ / 单调反向) | [[agent/skills/strategy/align/SKILL.md\|align]] `--mode full` | 走 align 4 层归因 (DATA / IMPLICIT / CODE) |
| 有研报 + 显著差距 | 询问用户 → [[agent/skills/strategy/align/SKILL.md\|align]] `--mode full` | 差距分析后可迭代 construct |
| 结果可接受 或 无研报 | 询问用户 → [[agent/skills/strategy/standard/SKILL.md\|standard]] | 入库 `.data/strategy/code/<cat>/<name>/v{N}/` |

> **完整流程**: spec → construct → backtest → align(条件) → standard.
> **backtest 边界**: 跑 `RQAlphaPlusRunner` 落标准产物 + 业务嗅探. 不做数值对账 (归 align), 无独立 debug 阶段.

---

## §6 关联资源

| 类型 | 资源 | 用途 (对应章节) |
|---|---|---|
| 脚本 (本 skill) | [[agent/skills/strategy/backtest/scripts/run_backtest.py\|run_backtest.py]] | ★ 主入口 — 加载 strategy.py 全部 Strategy 类 → StrategyRunner → 落 strategies/ (§2.1) |
| 脚本 (本 skill) | [[agent/skills/strategy/backtest/scripts/sanity_check.py\|sanity_check.py]] | 业务嗅探 (5 函数 + 7 阈值, §2.5) |
| 脚本 (本 skill) | [[agent/skills/strategy/backtest/scripts/generate_report.py\|generate_report.py]] | 顶层 BACKTEST_REPORT.md 生成 (§3) |
| reference (本 skill) | `references/output_structure.md` | 输出目录结构 |
| reference (本 skill) | `references/data_format.md` | 数据文件格式规范 |
| reference (本 skill) | `references/report_template.md` | BACKTEST_REPORT 模板 |
| skill (上游) | [[agent/skills/strategy/spec/SKILL.md\|spec]] | SPEC.md 契约源 (§1.3 区间) |
| skill (上游) | [[agent/skills/strategy/construct/SKILL.md\|construct]] | strategy.py + rounds/r{N}/ 创建 (§1.1) |
| skill (下游) | [[agent/skills/strategy/align/SKILL.md\|align]] | 数值对账归 align(full) (§5) |
| skill (下游) | [[agent/skills/strategy/standard/SKILL.md\|standard]] | 入库 (§5) |
| skill (跨插件) | [[agent/skills/compute/featurize/SKILL.md\|featurize]] | 多策略 / 参数网格云 GPU 加速 (§2.4) |
| Python API | `quant_core.strategy.StrategyRunner` | 主调度: 解析 SPEC → prepare() → RQAlphaPlusRunner → StrategyResult (§0 / §2.1) |
| Python API | `quant_core.strategy.StrategyResult` | 回测产物包装 (代理 .nav / .portfolio / .trades / .positions / .summary) (§2.3) |
| Python API | `quant_core.strategy.BacktestConstraints` (re-export from `data.rqalpha_bridge`) | 回测约束子配置 (§0 / SPEC §6 透传) |
| Python API | `quant_core.strategy.NavFrame` | 净值序列 + 派生指标 (sharpe / maxdd / calmar) (§2.4) |
| Python API | `quant_core.strategy.registry.load_strategy_classes` | strategy.py 全部 Strategy 子类加载 (§2.1 / §2.2) |
| Python API | `concurrent.futures.ProcessPoolExecutor` | 多策略并行 (进程池) (§2.2) |
| 派生产物 | `rounds/r{N}/strategies/{STRATEGY_CODE}/` | 单策略隔离目录 (nav/portfolio/trades/positions/summary/statistic_*/BACKTEST_REPORT/charts, §2.3) |
| 派生产物 | `rounds/r{N}/strategies/_summary.csv` | 多策略横向对比 (§2.2) |
| 派生产物 | `rounds/r{N}/BACKTEST_REPORT.md` | round 顶层汇总 (§3) |
| 派生产物 | `rounds/r{N}/_metadata.json.{phases.backtest, backtest_suspect, suspect_breaches}` | round 状态 (§1.2 / §2.5) |
| 派生产物 | `rounds/latest -> r{N}` | 当前回测轮次指针, 默认轮次由 `round_manager.get_current_round_dir()` 读取并回写 |

> **设计**: 不在 rounds/r{N}/ 写 pre_backtest.py / post_backtest.py 等中间脚本. 策略代码 `strategy.py` 已是 construct 阶段交付物, backtest 直接调 StrategyRunner (编排 SPEC 解析 + prepare() + RQAlphaPlusRunner) 跑通即可, 无需二次脚手架.
