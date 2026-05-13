---
name: construct
description: 策略构建工具。从 SPEC.md 全自动生成策略代码 (strategy.py + run.py)，逐步验证 checkpoint，输出构建摘要。触发词：/auto-strategy:construct、构建策略、施工
argument-hint: [strategy_name]
allowed-tools: [Read, Glob, Grep, Bash, Write, Edit, AskUserQuestion]
# ── 流程编排 (详见 /auto-strategy:strategy) ──
phase: 2
depends-on: ["/auto-strategy:spec → SPEC.md"]
produces: ["strategy/research/{user}/{category}/{name}/exploration/strategy.py", "strategy/research/{user}/{category}/{name}/exploration/run.py"]
next: /auto-strategy:backtest
skip-allowed: true
---

# /auto-strategy:construct — 策略构建 (Phase 2)

> **流程位置**: Phase 2 — 上一步: `/auto-strategy:spec` | 下一步: `/auto-strategy:backtest`
> **交互模式**: 全自动施工, 用户触发后等结果. 仅多次自动修复仍失败时才请用户决策.

---

## §0 可用 quant_core.strategy + rqalpha 工具栈 (本 skill 强制依赖, 不自写替代)

| API | 模块 | 用途 | 本 skill 落点 |
|---|---|---|---|
| `StrategyBase` | `quant_core.strategy` | 策略基类, strategy_code + tags + 5 个 rqalpha 约定方法 (init / before_trading / open_auction / handle_bar / handle_tick / after_trading) | `strategy.py` 子类化 |
| `RQAlphaPlusRunner` | `quant_core.strategy` | ★ 策略回测 runner; 包装 `rqalpha.run_func`, 自动注入 MatrixDataMod + 透传 BacktestConstraints | `run.py` 入口 + `run_checkpoints.py` 调用 |
| `BacktestResult` | `quant_core.strategy` | 回测产物 (nav / portfolio / summary / positions / trades / raw) | construct CP 验证目标 |
| `BacktestConstraints` (+ `PriceLimitConfig / SuspensionConfig / STConfig / DelistConfig / DividendConfig / SplitConfig`) | `quant_core.data.rqalpha_bridge` | 回测约束配置, 数据驱动按需启用 (off/matrix/derived) | `run.py` 配 `constraints=BacktestConstraints.realistic()` 等 |
| `MatrixDataSource` / `MatrixDataMod` | `quant_core.data.rqalpha_bridge` | rqalpha 数据适配 (matrix → AbstractDataSource); 通过 `lib` 字符串延迟加载 | runner 内部用, **strategy.py 不直接 import** |
| `MatrixAdapter` / `MatrixCatalog` | `quant_core.data.adapter` | matrix 统一查询 / 反查; CP1 数据可用性盘点用 | `run_checkpoints.py` 内部用 |
| `rqalpha.apis.*` (`order_target_percent / order_target_portfolio / order_value / order_shares / history_bars / get_position / scheduler / logger`) | `rqalpha.apis` (5.6.5) | rqalpha 约定 API; 策略代码内 `from rqalpha.apis import ...` 用 | `strategy.py` 内调用 |
| `validate_spec.py / post_spec_check.py` | `agent/plugins/auto-strategy/skills/spec/scripts/` | SPEC 结构 + 深度合规 (前置) | §2.0 前置门控 |

**铁律**:
- agent 在 `strategy.py` / `run.py` 中**只**从 `quant_core.strategy` 导入 StrategyBase + `quant_core.data.rqalpha_bridge` 导入 BacktestConstraints + `rqalpha.apis` 导入下单/数据 API
- ❌ 严禁自写 importlib / 自启动 event loop / 自实现订单撮合 / 自跑 cumprod NAV — 这些**全部由 RQAlphaPlusRunner + rqalpha 接管** (违 P1)
- ❌ 严禁在 `strategy.py` 内 import `MatrixAdapter / MatrixDataSource / MatrixDataMod` (策略与数据源强隔离, 见 spec SKILL §0)

---

## §1 前置准备

### §1.1 前置条件

- `strategy/research/{user}/{category}/{name}/SPEC.md` 存在 (走目录扫盘动态发现; `_path_index.yaml` 范式已废弃)
- SPEC 已通过 `validate_spec.py` (9 类) + `post_spec_check.py` (10 类) 校验 — 见 spec SKILL §1.5

### §1.2 配套工具

| 工具 | 用途 | 用法 |
|------|------|------|
| `scripts/scaffold.py` | 从 SPEC.md header + §7 + §8 渲染 `strategy.py` (StrategyBase 子类) + `run.py` (RQAlphaPlusRunner.run() 调用) 双骨架 | `.venv/bin/python3 agent/plugins/auto-strategy/skills/construct/scripts/scaffold.py strategy/research/{user}/{category}/{name}/SPEC.md` |
| `scripts/run_checkpoints.py` | 走 RQAlphaPlusRunner 跑 CP1-3 (短区间空跑 → 完整区间跑通 → 结构合规) | `.venv/bin/python3 agent/plugins/auto-strategy/skills/construct/scripts/run_checkpoints.py strategy/research/{user}/{category}/{name}` |

---

## §2 前置检查 (施工前逐项通过)

施工前三项检查按序执行, 全部 PASS 后进入 §4 施工执行.

### §2.1 数据可用性盘点

检查策略所需数据 (SPEC §5 数据合约) 是否已在本地 matrix 中可用.

**数据结构随管线迭代频繁变化** — 主 agent 不得预设数据源清单 / 缓存路径结构 / 字段分区方式.

**默认路径 — 主 agent 直接调 matrix-build skill 盘点** (适合 ≤ 5 项数据需求):

读 `agent/skills/data/matrix-build/SKILL.md` §4 search 章节, 直接 import `MatrixCatalog.suggest / search_md / get_by_field` 现场盘点. 同时确认 SPEC §5 / §7 内的 `<source>_cn_eq_*` matrix unique_name 都能在 catalog 找到.

**可选: 委派 auto-data-ops subagent** (仅 SPEC §5 数据需求 ≥ 6 项 / 多源混合 / 上下文压力大): 见 spec SKILL §1.6 调用模板, 模板内只要求 read-only, 不执行 fetch / build.

**输出格式**: `[x]` HIT / `[~]` PARTIAL / `[ ]` MISS — 需求描述 — 访问信息或缺失说明.

**资产列表与 universe**:
```python
from quant_core.data.universe import Universe

universe = Universe.hs300()                              # / csi500 / csi1000
universe = Universe.custom(["000001.XSHE", ...])         # 自定义
members = universe.members_for_date("2024-12-31")
```

### §2.2 SPEC §7 约束数据就绪度检查

针对 SPEC §7 (回测约束声明) 每个 matrix 模式子项, 检查对应数据 matrix 是否存在:

| 子项 | mode=matrix 时检查 | mode=derived 时检查 | mode=off 时 |
|---|---|---|---|
| price_limit | `limit_up_field` + `limit_down_field` 在 catalog | `prev_close` 字段在 stock_fields 映射中 | 无需检查 |
| suspension | `field` 在 catalog | `volume` 字段在 stock_fields 映射中 | 无需检查 |
| st / delist | `field` 在 catalog | (无 derived) | 无需检查 |
| dividend / split | `matrix_name` 在 catalog | (无 derived) | 无需检查 |
| volume_limit_pct / slippage_bps | rqalpha 原生, 无数据需求 | — | — |

缺失 → AskUser: 把对应 mode 降级到 `off` (暴露偏差方向) vs 接入数据后再继续 (路由 `/auto-data:{源}`).

### §2.3 算子术语对齐 (强制, 与 factor.construct 同款)

策略 §3 信号定义引用了 `quant_core/factor/ops/operators/*.md` 共享算子时:
1. Read `quant_core/factor/ops/catalog.yaml` — 确认引用的算子全部存在
2. 按 P8: 算子是公式文档, agent 看 markdown 公式自己生成 pandas/numpy 代码, **不调用算子函数** (没有)
3. 缺失 → `/auto-factor:ops --action operator-add` 创建后引用

### §2.4 计算性能评估

策略回测属于事件驱动状态机 (handle_bar 间状态依赖), **单策略内部不可并行**. 性能瓶颈和路由策略:

| 复杂度信号 | 预估本地耗时 | 行动 |
|---|---|---|
| 日频 + ≤500 obid + 1d frequency | < 30s | 本地 |
| 日频 + 全市场 (5000+) + 1d | 1-5 min | 本地 |
| 日频 + 全市场 + history_bars 频繁调用 | 5-30 min | 本地 (确认 history_bars 必要性) |
| 分钟频 (M2.x 后启用) | 数十分 - 小时 | 待 1m matrix 接入后再说 |
| 多策略 / 参数网格 ≥ 50 个独立 run | 累乘单跑时间 | M2.x 写 `ParameterSweepRunner` 用 `multiprocessing.Pool` 并发 (单策略内仍串行) |

**禁止**: 单策略内 handle_bar 间手动并行 (rqalpha 撮合状态机不允许).

---

## §3 施工规则 (P0/P1 两级)

### §3.1 P0 铁律 — 违反即停工

#### SPEC 强制对齐 (每次动代码前)

1. Read SPEC.md 全文, 确认当前版本
2. 将实现逻辑与 SPEC 逐条比对: 公式 / 参数值 / 调仓时点 / 买卖方向 / order_* API 选择 / 数据合约 / §7 约束 mode / §8 集成参数
3. 发现偏差 → **停止施工** → AskUserQuestion 说明: SPEC 定义 / 实现意图 / 差异影响
4. 确认后先更新 SPEC (含版本记录), 再写代码

#### ★ Strategy.handle_bar 是"事件驱动状态机"模型 — 写法决定前视风险

**核心概念**: `handle_bar(self, context, bar_dict)` 在每根 bar 由 rqalpha 调度器**单次**触发. 当 bar 的 `bar_dict[obid]` 是该 bar 的 BarObject (已含 OHLCV + 启用 price_limit 时还有 limit_up/down); `context.portfolio` 是上一根 bar settlement 后的状态. 因此:

> 只要 handle_bar **只读 bar_dict[obid] 当时值 + history_bars 取过去窗口 + context 状态**, **不直接访问外部 DataFrame / matrix 文件**, 策略计算自然规避前视风险.

```python
class Strategy(StrategyBase):
    def init(self, context):
        context.lookback = 60
        context.last_rebal_month = None

    def handle_bar(self, context, bar_dict):
        from rqalpha.apis import history_bars, order_target_percent

        # ✅ bar 当时点: 用 bar_dict[obid] (rqalpha 已切到当 bar)
        cur_close = bar_dict["000001.XSHE"].close

        # ✅ 历史窗口: history_bars 物理切到 bar 之前 N 根 (rqalpha 内部保证不含未来)
        prices = history_bars("000001.XSHE", context.lookback + 1, "1d", "close")

        # ✅ context 状态: 上一根 bar settlement 之后的累积
        cash = context.portfolio.cash

        # ❌ 严禁直接读外部 matrix / parquet (可能含未来日)
        # df = pd.read_parquet("/path/.data/matrix/xxx.parquet")
```

**P0 铁律仅 3 条**:

| 规则 | 原因 | Good Practice |
|---|---|---|
| ★ **strategy.py 不 import 数据层模块** | 数据层可能拿全量历史, 含未来 | 不 `from quant_core.data.adapter import ...`; 不 `pd.read_parquet`; 不 import MatrixDataSource |
| ★ **handle_bar 只调 history_bars + bar_dict + context** | rqalpha 已物理切片防前视 | 想看任意历史就调 `history_bars(obid, N, "1d", fields)`, rqalpha 保证返回 bar 之前 |
| ★ **调仓时点用 `context.now` 自判, 不用未来日历** | scheduler 模式可用但要在 init 内 `context.scheduler.run_*` | handle_bar 内 `if context.now.month != context.last_rebal_month: ...` |

### §3.2 P1 工程规范 — 必须遵守

#### quant_core / rqalpha 接口复用

```python
# ✅ Good — strategy.py 内允许的 import
from quant_core.strategy import StrategyBase
from rqalpha.apis import order_target_percent, history_bars, order_target_portfolio
from rqalpha.apis import get_position, get_positions

# ✅ Good — run.py 内允许的 import
from quant_core.strategy import RQAlphaPlusRunner, BacktestConstraints
from quant_core.data.rqalpha_bridge import PriceLimitConfig, SuspensionConfig
from .strategy import Strategy

# ❌ Bad — 策略层不 import 数据层 / 自实现引擎
from quant_core.data.adapter import MatrixAdapter            # 数据耦合
from quant_core.strategy.rqalpha_runner import RQAlphaPlusRunner  # strategy.py 内不需要
from rqalpha.api import order                                # ★ rqalpha 5.x 已迁 rqalpha.apis
```

#### 其他 P1 规范

| 规范 | 说明 |
|---|---|
| strategy.py 输出 | Strategy 类 — `init / handle_bar` 必, `before_trading / after_trading / open_auction / handle_tick` 选 |
| run.py 输出 | 一个 `main()` 函数返回 `BacktestResult`; CLI 入口 `if __name__ == "__main__": main()` |
| SPEC 同步更新 | 代码改动涉及公式 / 参数 / 约束 mode / 下单 API 选择时立即更新 SPEC (参数表 + §3 + §7 + §8 三处对齐) |
| 参数命名一致性 | SPEC §2 词汇表标注的参数名, 代码必须用该名称 (e.g. `context.lookback` 对应 SPEC §2 `lookback`) |
| 跨策略共享逻辑 | MA / REF / WINSORIZE 等走 `quant_core.factor.ops/operators/*.md` 公式 (P8: 看公式手写 pandas), 禁止 strategy/research/ 下重复实现 |

#### 时间参数化 (由 RQAlphaPlusRunner.run 接管, 不写 main 环境变量)

> **已废弃**: strategy.py / run.py 不自写环境变量读 (`STRAT_START_YEAR` 等). 任意 start/end / 资金 / benchmark / 约束 / 字段映射全部走 `RQAlphaPlusRunner.run(start_date=..., end_date=..., ...)` 参数 — `incremental_ready` 等价于"通过 RQAlphaPlusRunner 接口任意区间可重跑" (standard skill 验证).

---

## §4 施工执行

### §4.1 策略代码骨架 (双文件: strategy.py + run.py)

scaffold 自动渲染. 每个策略 `exploration/` 含两个文件:

#### `strategy.py` — Strategy 类定义

```python
# strategy/research/{user}/{category}/{name}/exploration/strategy.py
"""
Strategy: {strategy_code}
SPEC: strategy/research/{user}/{category}/{name}/SPEC.md (v{N})
"""

from __future__ import annotations

from rqalpha.apis import history_bars, order_target_percent

from quant_core.strategy import StrategyBase


class Strategy(StrategyBase):
    strategy_code = "{STRATEGY_CODE}"        # UPPER_SNAKE, 与 SPEC §2.1 header 同
    tags = {                                  # 与 SPEC header tags 4 必填一一对应
        "category": "{rotation|timing|enhancement|active|arbitrage|tool}",
        "horizon": "{D|W|M|Q|Y}",
        "asset": "{stock|sector|bond|commodity|fund|multi_asset|futures|options}",
        "turnover": "{low|mid|high}",
    }

    def init(self, context):
        """一次性初始化: 注入 universe / 参数 / 状态."""
        context.universe_obid = [...]         # 来自 SPEC §5 universe
        context.lookback = {N}                # 来自 SPEC §2 参数
        context.top_n = {N}
        context.last_rebal_month = None       # 调仓时点状态

    def handle_bar(self, context, bar_dict):
        """每根 bar 触发. 实现 SPEC §3 信号定义 + 下单方式 + 调仓时点."""
        # 1. 调仓时点判断 (SPEC §3.X 代码方向声明)
        if context.now.month == context.last_rebal_month:
            return
        context.last_rebal_month = context.now.month

        # 2. 信号计算 (history_bars 取历史窗口, rqalpha 物理切片防前视)
        scores = {}
        for obid in context.universe_obid:
            prices = history_bars(obid, context.lookback + 1, "1d", "close")
            if prices is None or len(prices) < context.lookback + 1:
                continue
            scores[obid] = prices[-1] / prices[0] - 1   # 简单动量

        # 3. 排名 + 选 top_n (SPEC §3.X 排名方向: descending)
        ranked = sorted(scores.items(), key=lambda kv: -kv[1])
        top = set(obid for obid, _ in ranked[:context.top_n])

        # 4. 下单 (SPEC §7.4 选定的 order_* API)
        weight = 1.0 / max(len(top), 1)
        for obid in context.universe_obid:
            order_target_percent(obid, weight if obid in top else 0.0)
```

> **★ strategy.py 只定义 Strategy 类, 严禁写 `if __name__ == "__main__"` 自跑!** 跑回测统一由 `run.py` 走 `RQAlphaPlusRunner.run()` 调度.

#### `run.py` — 回测入口

```python
# strategy/research/{user}/{category}/{name}/exploration/run.py
"""
Run: {strategy_code}
SPEC §4 回测区间 + §7 约束 + §8 集成 一一对应到 RQAlphaPlusRunner.run() 参数.
"""

from __future__ import annotations

from quant_core.strategy import RQAlphaPlusRunner, BacktestConstraints, BacktestResult

from .strategy import Strategy


def main(**overrides) -> BacktestResult:
    """跑一次回测; **overrides 透传给 RQAlphaPlusRunner.run() 覆盖默认值."""
    runner = RQAlphaPlusRunner()
    kwargs = dict(
        # SPEC §4 回测区间 + 初始资金 + benchmark
        start_date="{YYYY-MM-DD}",
        end_date="{YYYY-MM-DD}",
        initial_cash={initial_cash},
        benchmark="{benchmark_obid}",          # 或 None
        universe=[...],                         # SPEC §5 数据合约 universe
        # SPEC §7 回测约束 (mode 由 SPEC 选定)
        constraints=BacktestConstraints.realistic(),    # 或 .optimistic() / .strict(...)
        # SPEC §8 集成细节
        commission_multiplier=1.0,
        log_level="error",
    )
    kwargs.update(overrides)
    return runner.run(Strategy(), **kwargs)


if __name__ == "__main__":
    result = main()
    print(f"total_returns: {result.summary.get('total_returns'):.4f}")
    print(f"sharpe: {result.nav.sharpe:.3f}")
    print(f"maxdd: {result.nav.max_drawdown:.4f}")
    print(f"trades: {len(result.trades)}")
```

#### ★ 多策略模式 (单 strategy.py 多 Strategy 类)

AQH 支持单文件多策略, 适合 SPEC §2.10 声明的对照实验 / 参数化变体. 工作流跟 factor 多因子模式一致:

1. **SPEC §2.10 声明子策略表** — 列每个 Strategy 的 `类名 / strategy_code / strategy_name / tags / description`
2. **scaffold 自动渲染** — `scaffold.py` 解析 §2.10, 生成多 Strategy 类 strategy.py + 多 run.py
3. **逐类跑 run_checkpoints** — 每个 Strategy 独立 CP1-3, 输出按 strategy_code 分组的汇总表

### §4.2 Checkpoint 协议 (1-3)

全自动运行, 不暂停. 失败时 AI 自行修复后重跑. 结果写入 `rounds/r{N}/CONSTRUCT_LOG.md`.

#### Checkpoint 1: 短区间空跑 (数据通)

| 维度 | 说明 |
|---|---|
| **执行** | 用 SPEC §4 起始日开始的 5 个交易日, 跑 RQAlphaPlusRunner.run(start=A, end=A+5d) |
| **记录** | `BacktestResult.portfolio` 行数 / handle_bar 触发次数 (≥1) / 是否生成 1 笔以上 trade |
| **PASS** | portfolio.shape[0] ≥ 1 (rqalpha event loop 跑通); 无异常; 数据加载无报错 |
| **常见失败** | matrix 字段映射缺失 → 检查 SPEC §5 vs `default_mapping.yaml`; obid 不在 universe → 主 agent 调 `MatrixCatalog.suggest()`; benchmark 缺数据 → 替换或置 None |
| **不验** | ★ NAV / sharpe / trades 数量是否合理 — 归 `/auto-strategy:align --mode full` |

#### Checkpoint 2: 完整区间跑通 (代码通)

| 维度 | 说明 |
|---|---|
| **执行** | SPEC §4 完整起止区间, 跑 RQAlphaPlusRunner.run(constraints=BacktestConstraints.optimistic()) (CP2 用乐观无约束, 排除约束误触发掩盖代码 bug) |
| **记录** | trades 数 / unit_net_value 起止 / 是否出现 RuntimeError / portfolio 完整覆盖区间 |
| **PASS** | run 无异常; portfolio.index 覆盖 SPEC §4 区间 ≥95%; trades ≥ 1; nav 非全 NaN |
| **常见失败** | order_target_percent 对未上市 / 已退市 obid 报错 → 在 handle_bar 内加 `if obid not in context.portfolio.positions and bar_dict.get(obid) is None: continue` 防御; benchmark 缺数据 → 跟 CP1 同 |
| **不验** | ★ sharpe / cum_return / 单调性 — 归 align |

#### Checkpoint 3: 约束模式跑通 (SPEC §7 约束按需启用)

| 维度 | 说明 |
|---|---|
| **执行** | 用 SPEC §7 声明的目标模式 (realistic / strict / 自定义) 再跑一次完整区间 |
| **记录** | trades 数 vs CP2 / unit_net_value vs CP2 / 拒单原因 (rqalpha system log 抽样) |
| **PASS** | run 无异常; trades 数 ≤ CP2 (约束生效会拒掉部分单子); BacktestConstraints 配置全部生效 (matrix 模式数据可读) |
| **常见失败** | matrix 字段不存在 → 该 mode 降为 off; price_limit 把所有日子打成涨停 → 检查 `prev_close` 字段单位; suspension derived_zero_volume 触发率 100% → 检查 volume 字段 |
| **不验** | ★ "约束开启后净值是否更合理" — 归 align |

> **★ construct 边界**: 3 个 CP 全部仅验**结构性 (run 跑通 + BacktestResult 字段非空 + 区间覆盖) + 轻量合理性 (trades > 0 / nav 非 NaN / 约束生效)**. 与 SPEC §4 预期区间 + §4.3 锚点 + 约束开关下的数值偏差**全部归 align(full)** (走 `agent/skills/strategy/align/scripts/spec_diff.py`).

### §4.3 经验辅助 (第二次修复前触发)

当 Checkpoint 自动修复 1 次仍失败时, 第二次修复前触发经验检索:

1. **触发条件**: 首次自动修复后 re-run 仍 FAIL
2. **执行检索**: 引用 `agent/skills/strategy/experience/references/retrieval_protocol.md` Subagent 调用模板, `phase="construct"`, `concern` 描述失败模式
3. **匹配到经验** → 应用建议修复
4. **修复成功** → 摘要标注: `PASS (经验辅助: [标签] → 修复动作)`
5. **仍失败** → AskUserQuestion, 附带经验检索结果
6. **记录引用**: `cite_experience.py --phase construct`

> 仅在"自动修复 1 次失败后"才触发 subagent, 避免无谓开销.

### §4.4 构建摘要

```
【构建摘要】 {strategy_name}

Checkpoint 1 (短区间空跑):  PASS — 5 trading days, portfolio rows=5, handle_bar fired 5x
Checkpoint 2 (完整跑通):    PASS — {start}~{end}, trades={N}, nav start=1.0000 end={X.XXXX}
Checkpoint 3 (约束模式):    PASS — constraints=realistic, trades={M} (vs CP2: {N}), 拒单 {N-M} 单

生成文件:
  strategy/research/{user}/{category}/{name}/exploration/strategy.py
  strategy/research/{user}/{category}/{name}/exploration/run.py
  strategy/research/{user}/{category}/{name}/rounds/r{N}/CONSTRUCT_LOG.md
```

### §4.5 ASK 触发点

- SPEC §3 信号实现方式有多种且影响结果 → 列 2-3 方案差异
- 数据加载后 universe 覆盖率 <95% → 实际 vs SPEC, 排除还是替代
- SPEC §7 某约束 matrix 字段不存在 → AskUser 选: mode 降级 `off` 接受偏差 / 接入数据 / 跳过该约束
- SPEC §8 下单 API 与策略性质不匹配 (例: 配 `order_target_percent` 但策略要按手数) → 提示改 SPEC §8
- 计算复杂度超本机能力 (单次 >30min) → 检查 history_bars 调用频次 / 减小 universe

---

## §5 rqalpha 参数暴露面 (RQAlphaPlusRunner.run kwargs 索引)

RQAlphaPlusRunner.run 命名暴露 ~24 个常用参数 (覆盖 rqalpha 总 ~60 项的 40%); 其余通过 `extra_config` / `extra_mods` 透传任意字段.

| 类别 | 参数 | 说明 |
|---|---|---|
| 区间/资金 | `start_date / end_date / initial_cash / stock_starting_cash / future_starting_cash / init_positions` | 区间, 主账户初始资金, 分账户, 初始持仓 |
| 基准/universe | `benchmark / universe` | 基准 obid + universe 限定 |
| 撮合 (sys_simulation) | `frequency / matching_type / slippage_model` | 频率 / 撮合方式 (current_bar/vwap/next_bar) / 滑点模型 (PriceRatio/TickSize) |
| 成本 (sys_transaction_cost) | `commission_multiplier / tax_multiplier` | 佣金 / 印花税 乘数 |
| 账户 (sys_accounts) | `stock_t1 / dividend_reinvestment / validate_cash` | T+1 开关 / 分红再投资 / 现金风控 (做空时关) |
| 输出 (sys_analyser) | `strategy_name / output_file / report_save_path / log_level / plot / plot_save_file` | 报告名 / 结果 pickle / CSV 报告目录 / 日志级 / 图 |
| 数据合约 | `matrix_root / stock_fields / index_fields / listed_date_mapping` | matrix 根 + 字段映射覆盖 |
| 回测约束 | `constraints` | BacktestConstraints 实例 (含 7 项约束) |
| 逃生口 | `extra_config / extra_mods` | 透传任意 rqalpha config / mod 字段 |

**未直接暴露但可通过 extra_mods 透传的常用项** (用例罕见时):
- `sys_accounts`: financing_rate / futures_settlement_price_type / auto_switch_order_value / validate_stock_position / validate_future_position
- `sys_simulation`: signal (信号模式跳撮合直接成交) / liquidity_limit (tick) / management_fee
- `sys_transaction_cost`: cn_stock_min_commission / pit_tax
- `sys_risk`: validate_price / validate_is_trading / validate_self_trade
- `base`: margin_multiplier / round_price / future_info / forced_liquidation / custom_trading_days_a_year
- `extra`: enable_profiler / context_vars / log_file / locale

例: 期货策略关 stock_t1 同时改保证金乘数:
```python
result = strat.run(
    ...,
    stock_t1=False,
    extra_config={"base": {"margin_multiplier": 1.5}},
    extra_mods={"sys_risk": {"validate_cash": False}},
)
```

---

## §6 下一步路由

construct 完成 (CP 1-3 全 PASS) 后, 自动进入下一阶段:

| 下一步 | 条件 | 说明 |
|---|---|---|
| `/auto-strategy:backtest` | 默认 | 完整回测 (Phase 3): 跑 SPEC §4 区间, 输出 sharpe / maxdd / turnover / 分年度 + 业务嗅探 |
| `/auto-strategy:align --mode full` | 研报复现 (条件触发) | 数值对账: 跑 RQAlphaPlusRunner 后与 SPEC §4 预期 + §4.3 锚点对比, 4 层归因 |

> **完整流程**: construct → backtest → align → standard. construct CP1-3 仅验代码可跑通 + BacktestResult 结构合规, **不构成策略有效性判断**. 前视防御由 rqalpha 事件驱动 + history_bars 物理切片 + StrategyBase 0 数据耦合保证. 数值对账归 align(full).
