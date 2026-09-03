---
name: construct
description: 策略构建工具。从 SPEC.md 全自动生成 strategy.py (含 prepare() hook)，逐步验证 checkpoint，输出构建摘要。触发词：/auto-strategy-replicate:construct、构建策略、施工
argument-hint: [strategy_name]
allowed-tools: [Read, Glob, Grep, Bash, Write, Edit, AskUserQuestion]
# ── 流程编排 (详见 /auto-strategy-replicate:strategy) ──
phase: 2
depends-on: ["/auto-strategy-replicate:spec → SPEC.md"]
produces: ["strategy/{user}/{category}/{name}/exploration/strategy.py"]
next: /auto-strategy-replicate:backtest
skip-allowed: true
---

# /auto-strategy-replicate:construct — 策略构建 (Phase 2)

> **流程位置**: Phase 2 — 上一步: `/auto-strategy-replicate:spec` | 下一步: `/auto-strategy-replicate:backtest`
> **交互模式**: 全自动施工, 用户触发后等结果. 仅多次自动修复仍失败时才请用户决策.

---

## §0 可用 quant_core.strategy + rqalpha 工具栈 (本 skill 强制依赖, 不自写替代)

| API | 模块 | 用途 | 本 skill 落点 |
|---|---|---|---|
| `StrategyBase` | `quant_core.strategy` | 策略基类, 8 元数据字段 + `prepare()` hook + 5 个 rqalpha 约定方法 (init / before_trading / open_auction / handle_bar / handle_tick / after_trading) | `strategy.py` 子类化 |
| `StrategyRunner` | `quant_core.strategy` | 策略编排调度器; 解析 SPEC → prepare() → 委托 RQAlphaPlusRunner → 包装 StrategyResult | `run_checkpoints.py` 调用 |
| `StrategyResult` | `quant_core.strategy` | 回测产物包装 (BacktestResult + metrics + run_id) | construct CP 验证目标 |
| `BacktestConstraints` (+ `PriceLimitConfig / SuspensionConfig / STConfig / DelistConfig / DividendConfig / SplitConfig`) | `quant_core.data.rqalpha_bridge` | 回测约束配置, 数据驱动按需启用 (off/matrix/derived) | StrategyRunner 透传 |
| `MatrixDataSource` / `MatrixDataMod` | `quant_core.data.rqalpha_bridge` | rqalpha 数据适配 (matrix → AbstractDataSource); 通过 `lib` 字符串延迟加载 | runner 内部用, **strategy.py 不直接 import** |
| `MatrixAdapter` / `MatrixCatalog` | `quant_core.data.matrix` | matrix 统一查询 / 反查 | **strategy.py `prepare()` 内 import + 实例化** (handle_bar 禁用); CP1 数据盘点 + exploration 脚本也用 |
| `MatrixAdapter.load_panel` | `quant_core.data.matrix` | dense 日频 matrix 消费 (行情类, ann==biz) | **prepare() 预加载行情 panel → self._xxx** |
| `MatrixAdapter.load_state_panel` | `quant_core.data.matrix` | 稀疏 PIT matrix → dense 日频 panel (财务/事件) — PIT 安全 | **prepare() 预加载 PIT panel → self._xxx**; handle_bar `self._xxx.loc[:context.now].iloc[-1]` 截面消费 |
| `MatrixAdapter.state_at` | `quant_core.data.matrix` | 单截面 PIT 查询 | **prepare() 取静态截面**; 或调仓极稀疏时在 handle_bar 调仓分支内 `self._ma.state_at(name, T)` (仍 PIT 安全) |
| `MatrixAdapter.get_matrix` | `quant_core.data.matrix` | 取整张 matrix (静态宽表 / 多 index 双层) | **prepare() 取静态信息** (e.g. listed_date 一行宽表) |
| `MatrixAdapter.get_matrix(name, keep_ann=True)` | `quant_core.data.matrix` | 双 index matrix 保留 `MultiIndex(ann_date, biz_date)` 完整 PIT 历史 — "任意截面 S 回看 K 个已披露报告期"类多截面消费 (e.g. 月末判断"最近 3 个已披露财年 CFO 为正") | **prepare() 一次 IO 加载 → self._xxx**; handle_bar 调仓分支对截面 S 做 `ann_date<=S` 过滤 + 按 biz_date 取最新版本 (禁逐截面调 `get_matrix(T=S)` 重复全表 IO) |
| `MatrixAdapter.load_raw_view` | `quant_core.data.matrix` | raw OOTV 非持久化 view (过宽表不落盘) | exploration 脚本 |
| `rqalpha.apis.*` (`order_target_percent / order_target_portfolio / order_value / order_shares / history_bars / get_position / scheduler / logger`) | `rqalpha.apis` (5.6.5) | rqalpha 约定 API; 策略代码内 `from rqalpha.apis import ...` 用 | `strategy.py` 内调用 |
| [[agent/skills/strategy/spec/scripts/validate_spec.py\|validate_spec.py]] / [[agent/skills/strategy/spec/scripts/post_spec_check.py\|post_spec_check.py]] | `agent/skills/strategy/spec/scripts/` | SPEC 结构 + 深度合规 (前置) | §2.0 前置门控 |

**铁律 (按生命周期分层 — 不要把 prepare 当成 handle_bar 的延伸)**:

- `strategy.py` 顶部 import 区允许:
  - `from quant_core.strategy import StrategyBase`
  - `from rqalpha.apis import order_target_percent, history_bars, ...` (下单/数据 API)
  - `from quant_core.data.matrix import MatrixAdapter`  ← ★ **prepare() 内使用, 不在 handle_bar 内调用**
- ❌ 严禁自写 importlib / 自启动 event loop / 自实现订单撮合 / 自跑 cumprod NAV — 这些**全部由 StrategyRunner + RQAlphaPlusRunner + rqalpha 接管** (违 P1)
- ❌ 严禁 import `MatrixDataSource / MatrixDataMod` (rqalpha 内部 mod, runner 已挂)
- ❌ 严禁 `pd.read_parquet('.data/matrix/...')` / `pd.read_parquet('.data/cache/...')` — 跳过 MatrixAdapter 的 PIT 切片 (违 P3)

#### prepare() vs handle_bar 数据访问对照 (硬区分)

| 生命周期 | 触发时机 | 允许的数据访问 | 禁用 | 前视安全保证 |
|---|---|---|---|---|
| `prepare(self, context)` | rqalpha event loop **启动前**, 由 StrategyRunner 调用一次 | ✅ `MatrixAdapter.load_panel(name, start, end)` (行情) / `load_state_panel(name, calendar)` (财务/事件 PIT) / `state_at(name, T)` / `get_matrix(name, T=)` / `get_matrix(name, keep_ann=True)` (多截面回看 K 报告期, 一次 IO) → 存 `self._xxx` | ❌ `pd.read_parquet` / 自己对双 index matrix 做 ffill/resample 展开 (那是 load_state_panel 的职责) / 逐截面循环调 `get_matrix(T=S)` (每截面重复全表 IO, 78 月度截面 ≈ 19 min — 用 keep_ann=True 替代) | adapter 自动按 ann_date≤T 切, panel 索引就是"截面 T 可见的最新信息"; keep_ann 路径消费端自行 `ann_date<=S` 过滤 (与逐截面结果一致, 有单测保证) |
| `handle_bar(self, context, bar_dict)` | 每根 bar 触发 | ✅ `history_bars(obid, N, "1d", ...)` / `bar_dict[obid]` / `context.portfolio` / `self._xxx.loc[context.now]` (prepare 预存 panel 的截面切片) | ❌ MatrixAdapter / pd.read_parquet / 任何 `self._panel.tail()` / `self._panel.sort_values()` 等不按 `context.now` 切片的全量访问 | rqalpha 物理切片 + panel.loc[context.now] PIT 切片 |

> **历史教训**: 曾因把"strategy.py 不 import 数据层"理解成"prepare 也不能 import" → 转头 `pd.read_parquet` 绕过, 反而违反 P3 (跳过 matrix PIT 切片). 修正认知: **prepare 是 MatrixAdapter 的合法且唯一正确落点**; 禁的是"运行时事件回放中临时去读外部全量"而不是"启动前预加载".

> **★ DataFrame 回测路径硬约束** (仅 exploration 探索脚本 — 不走 rqalpha, 走自跑 DataFrame 时):
> - ❌ 禁止 `df.groupby(level=0).last()` + `resample('D').ffill()` — PIT 不安全, 覆盖率灾难
> - ✅ 必须用 `MatrixAdapter().load_state_panel(name, calendar=...)` 或 `.state_at(name, T)`
> - ✅ 行情类用 `MatrixAdapter().load_panel(name, start=..., end=...)`

---

## §1 前置准备

### §1.1 前置条件

- `strategy/{user}/{category}/{name}/SPEC.md` 存在, 且 StateIndex 可发现对应条目
- SPEC 已通过 [[agent/skills/strategy/spec/scripts/validate_spec.py|validate_spec.py]] (9 类) + [[agent/skills/strategy/spec/scripts/post_spec_check.py|post_spec_check.py]] (10 类) 校验 — 见 spec SKILL §1.5

### §1.2 配套工具

| 工具 | 用途 | 用法 |
|------|------|------|
| [[agent/skills/strategy/construct/scripts/scaffold.py\|scaffold.py]] | 从 SPEC.md header 渲染 `strategy.py` (StrategyBase 子类, 含 prepare() hook + 8 元数据字段) | `.venv/bin/python3 agent/skills/strategy/construct/scripts/scaffold.py strategy/{user}/{category}/{name}/SPEC.md` |
| [[agent/skills/strategy/construct/scripts/run_checkpoints.py\|run_checkpoints.py]] | 走 StrategyRunner 跑 CP1-3 (短区间空跑 → 完整区间跑通 → 约束模式跑通) | `.venv/bin/python3 agent/skills/strategy/construct/scripts/run_checkpoints.py strategy/{user}/{category}/{name} [--round rN]` |

---

## §2 前置检查 (施工前逐项通过)

施工前三项检查按序执行, 全部 PASS 后进入 §4 施工执行.

### §2.1 数据可用性盘点

检查策略所需数据 (SPEC.5 数据合约) 是否已在本地 matrix 中可用.

**数据结构随管线迭代频繁变化** — 主 agent 不得预设数据源清单 / 缓存路径结构 / 字段分区方式.

**默认路径 — 主 agent 直接调 matrix skill 盘点** (适合 ≤ 5 项数据需求):

读 [[agent/skills/data/matrix/SKILL.md|matrix SKILL]] §4 search 章节, 直接 import `MatrixCatalog.suggest / search_md / get_by_field` 现场盘点. 同时确认 SPEC.5 / §7 内的 `<source>_cn_eq_*` matrix unique_name 都能在 catalog 找到.

**可选: 委派 auto-data-ops subagent** (仅 SPEC.5 数据需求 ≥ 6 项 / 多源混合 / 上下文压力大): 见 spec SKILL §1.6 调用模板, 模板内只要求 read-only, 不执行 fetch / build.

**输出格式**: `[x]` HIT / `[~]` PARTIAL / `[ ]` MISS — 需求描述 — 访问信息或缺失说明.

**资产列表与 universe**:
```python
from quant_core.data.universe import Universe

universe = Universe.hs300()                              # / csi500 / csi1000
universe = Universe.custom(["000001.XSHE", ...])         # 自定义
members = universe.members_for_date("2024-12-31")
```

### §2.2 SPEC.7 约束数据就绪度检查

针对 SPEC.7 (回测约束声明) 每个 matrix 模式子项, 检查对应数据 matrix 是否存在:

| 子项 | mode=matrix 时检查 | mode=derived 时检查 | mode=off 时 |
|---|---|---|---|
| price_limit | `limit_up_field` + `limit_down_field` 在 catalog | `prev_close` 字段在 stock_fields 映射中 | 无需检查 |
| suspension | `field` 在 catalog | `volume` 字段在 stock_fields 映射中 | 无需检查 |
| st / delist | `field` 在 catalog | (无 derived) | 无需检查 |
| dividend / split | `matrix_name` 在 catalog | (无 derived) | 无需检查 |
| volume_limit_pct / slippage_bps | rqalpha 原生, 无数据需求 | — | — |

缺失 → AskUser: 把对应 mode 降级到 `off` (暴露偏差方向) vs 接入数据后再继续 (路由 `/auto-data:{源}`).

### §2.3 算子术语对齐 (只读参考, 与 factor.construct 同款)

策略 §3 信号定义引用了 `quant_core/factor/ops/operators/*.md` 共享算子时:
1. Read `quant_core/factor/ops/catalog.yaml` — 确认引用的算子全部存在
2. 按 P8: 算子是公式文档, agent 看 markdown 公式自己生成 pandas/numpy 代码, **不调用算子函数** (没有)
3. 缺失 → 不创建共享算子; 回到 SPEC.4 补本策略局部术语 / 公式 / pandas 等价写法, strategy.py 内直接实现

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
2. 将实现逻辑与 SPEC 逐条比对: 公式 / 参数值 / 调仓时点 / 买卖方向 / order_* API 选择 / 数据合约 / `SPEC.6` 约束 mode / `SPEC.7` 集成参数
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

**P0 铁律 4 条**:

| 规则 | 原因 | Good Practice |
|---|---|---|
| ★ **单文件 strategy.py, 严禁单文件 DataFrame 风格** | rqalpha 事件驱动撮合 + 前视防御依赖 StrategyBase 子类解耦; 单文件 (signal.py / backtest.py / pipeline.py / *_pipeline.py) 走自跑 DataFrame → 失去 rqalpha 撮合 + universe 加载 + 前视防御 | strategy.py 放 StrategyBase 子类 + prepare() hook + 5 个生命周期方法; 回测由 StrategyRunner 编排 (解析 SPEC → prepare() → RQAlphaPlusRunner) |
| ★ **handle_bar 不访问外部数据; prepare 必经 MatrixAdapter** | handle_bar 内读 matrix/parquet 会拿到未来日; 但 prepare 由 StrategyRunner 在 rqalpha event loop **启动前**调用一次, 是预加载 panel 的**唯一正确入口** | **prepare()**: `from quant_core.data.matrix import MatrixAdapter` → `load_panel / load_state_panel / state_at / get_matrix(T=)` → 存 `self._xxx`; **handle_bar()**: 只用 `history_bars / bar_dict / context / self._xxx.loc[context.now]`; **任何位置禁** `pd.read_parquet('.data/...')` |
| ★ **handle_bar 只调 history_bars + bar_dict + context + self._xxx.loc[context.now]** | rqalpha 已物理切片防前视; prepare 预存 panel 也必须按 `context.now` 切而非全量排序 | 想看任意历史就调 `history_bars(obid, N, "1d", fields)`, rqalpha 保证返回 bar 之前; 想用 prepare 预算 panel 就 `self._panel.loc[:context.now]` 或 `.iloc` 找 ≤T 的最后一行 |
| ★ **调仓时点用 `context.now` 自判, 不用未来日历** | scheduler 模式可用但要在 init 内 `context.scheduler.run_*` | handle_bar 内 `if context.now.month != context.last_rebal_month: ...` |

> **★ DataFrame 风格反模式 (历史教训)**: 早期复现曾出现"signal.py 单文件直接消费 matrix → groupby/ffill → np.where 生成持仓 → cumprod NAV"的实现 (类似 AAQ/Quantopian DataFrame 风格). 表面跑通但 PIT 不安全 + 撮合假设缺失 + 与 quant_core.strategy 工具链脱节 + standardize 入库失败. 一律拒绝该模式, 重写为 strategy.py (StrategyBase 子类 + prepare() hook).

### §3.2 P1 工程规范 — 必须遵守

#### quant_core / rqalpha 接口复用

```python
# ✅ Good — strategy.py 内允许的 import
from quant_core.strategy import StrategyBase
from quant_core.data.matrix import MatrixAdapter             # ★ 仅 prepare() 内调用 — 加载 panel 存 self._xxx; handle_bar 禁用
from rqalpha.apis import order_target_percent, history_bars, order_target_portfolio
from rqalpha.apis import get_position, get_positions

# ❌ Bad — 跳过 PIT / 自实现引擎 / 用错入口
import pandas as pd
pd.read_parquet(".data/matrix/xxx.parquet")                  # 跳过 MatrixAdapter PIT 切片 (违 P3)
from quant_core.data.rqalpha_bridge import MatrixDataSource  # rqalpha 内部 mod, runner 自己挂
from quant_core.strategy.rqalpha_runner import RQAlphaPlusRunner  # strategy.py 不需要 (StrategyRunner 接管)
from rqalpha.api import order                                # ★ rqalpha 5.x 已迁 rqalpha.apis
```

#### 其他 P1 规范

| 规范 | 说明 |
|---|---|
| strategy.py 输出 | Strategy 类 (StrategyBase 子类) — `prepare / init / handle_bar` 必, `before_trading / after_trading / open_auction / handle_tick` 选; 8 元数据字段 (strategy_code / strategy_name / author / version / category / market / frequency / description) |
| SPEC 同步更新 | 代码改动涉及公式 / 参数 / 约束 mode / 下单 API 选择时立即更新 SPEC (`SPEC.3` 参数 + `SPEC.4` 信号 + `SPEC.6` 约束 + `SPEC.7` 集成 四处对齐) |
| 参数命名一致性 | SPEC.3 词汇表标注的参数名, 代码必须用该名称 (e.g. `context.lookback` 对应 SPEC.3 `lookback`) |
| 跨策略共享逻辑 | MA / REF / WINSORIZE 等优先参考 `quant_core.factor.ops/operators/*.md` 已有公式 (P8: 看公式手写 pandas); 缺失时在 SPEC / strategy.py 内局部实现 |

#### 时间参数化 (由 StrategyRunner 接管, 不写 main 环境变量)

> **已废弃**: strategy.py 不自写环境变量读 (`STRAT_START_YEAR` 等). 任意 start/end / 资金 / benchmark / 约束 / 字段映射全部走 `StrategyRunner.run(spec_md_path=..., start_date=..., end_date=..., ...)` 参数 — StrategyRunner 自动从 SPEC.md 解析 §4/§5/§6 参数.

---

## §4 施工执行

### §4.1 策略代码骨架 (单文件: strategy.py)

scaffold 自动渲染. 每个策略 `exploration/` 含一个文件 `strategy.py`:

#### `strategy.py` — Strategy 类定义

```python
# strategy/{user}/{category}/{name}/exploration/strategy.py
"""
Strategy: {strategy_code}
SPEC: (see SPEC.md)
"""

from __future__ import annotations

import pandas as pd
from rqalpha.apis import history_bars, order_target_percent, update_universe

from quant_core.data.matrix import MatrixAdapter    # ★ 仅 prepare() 内调用; handle_bar 禁用
from quant_core.strategy import StrategyBase


class Strategy(StrategyBase):
    strategy_code = "{STRATEGY_CODE}"
    strategy_name = "{STRATEGY_NAME}"
    author = "{author}"
    version = "0.1.0"
    category = "{rotation|timing|active|...}"
    market = "CN_STOCK"
    frequency = "D"
    description = "{description}"
    origin = "research_replication"
    tags = {
        "horizon": "{D|W|M|Q|Y}",
        "asset": "{stock|sector|bond|commodity|fund|multi_asset|futures|options}",
        "turnover": "{low|mid|high}",
    }

    def prepare(self, context: dict) -> None:
        """rqalpha event loop **启动前** 由 StrategyRunner 调用一次.

        ★ MatrixAdapter 的唯一合法落点 — 把所需 matrix 一次性加载到 self._xxx panel,
          handle_bar 时按 self._xxx.loc[context.now] 切片消费 (PIT 安全).

        context["spec_params"] 含 SPEC 提取的 dates / cash / benchmark / universe / constraints.
        context.get("matrix_root") 缺省 ".data/matrix".
        """
        spec = context["spec_params"]
        matrix_root = context.get("matrix_root") or ".data/matrix"
        ma = MatrixAdapter(matrix_root)

        # ── 行情类 (ann==biz, dense 日频) — load_panel ──
        # self._close = ma.load_panel("ricequant_cn_eq_stock_quote_1d_close",
        #                             start=spec.get("start_date"), end=spec.get("end_date"))
        # self._adj   = ma.load_panel("ricequant_cn_eq_stock_quote_1d_adj_factor")

        # ── 财务/事件类 (PIT 双 index, ann_date<=biz_date) — load_state_panel ──
        # calendar = pd.bdate_range(spec.get("start_date"), spec.get("end_date"))
        # self._np_ttm = ma.load_state_panel("ricequant_cn_eq_stock_fin_is_pit_net_profit_ttm",
        #                                    calendar=calendar)
        # — load_state_panel 自动 ann_date<=T groupby biz_date.last, panel 索引就是
        #   "截面 T 时刻可见的最新信息", handle_bar 内 .loc[context.now] 直接拿即可

        # ── 财务多报告期回看 (任意截面 S 回看 K 个已披露报告期) — get_matrix(keep_ann=True) ──
        # self._cfo_pit = ma.get_matrix("ricequant_cn_eq_stock_fin_cf_pit_cfo",
        #                               T=spec.get("end_date"), keep_ann=True)
        # — 一次 IO 保留 MultiIndex(ann_date, biz_date) 完整 PIT 历史; 调仓日截面 S:
        #   visible = self._cfo_pit[self._cfo_pit.index.get_level_values("ann_date") <= S]
        #   panel_S = (visible.reset_index("ann_date", drop=True)
        #              .groupby(level=0).agg(每列最后非空))   # == get_matrix(T=S) 截面
        #   recent_k = panel_S.tail(K)                        # 最近 K 个已披露报告期
        # — ❌ 禁逐截面循环 ma.get_matrix(name, T=S) (每截面重复全表 IO + groupby, 78
        #   月度截面 ≈ 19 min); ❌ 禁对 keep_ann 结果做 ffill/resample 展开到日历
        #   (那是 load_state_panel 的职责)

        # ── 静态/单截面 — get_matrix / state_at ──
        # self._listed = ma.get_matrix("ricequant_cn_cs_basicinfo_listed_date")  # 一行宽表
        # 调仓极稀疏且 matrix 极大时, 可改在 handle_bar 调仓分支内调 ma.state_at(name, T)
        # — 仍 PIT 安全 (只读截面 ≤T); 把 adapter 存 self._ma = ma 复用避免每根 bar 重建

        # ── universe / 标量参数 ──
        # self._universe_obids = spec.get("universe", [])
        pass

    def init(self, context):
        """rqalpha 初始化 (一次性, 禁访问外部数据 — 数据加载在 prepare)."""
        context.universe_obid = getattr(self, "_universe_obids", [])
        context.lookback = {N}                # 来自 SPEC.3 参数
        context.top_n = {N}
        context.last_rebal_month = None

    def handle_bar(self, context, bar_dict):
        """每根 bar 触发. 实现 SPEC §3 信号逻辑 + §7 集成.

        ★ 禁用 MatrixAdapter / pd.read_parquet — 历史窗口走 history_bars,
          prepare 预存的 panel 走 self._xxx.loc[context.now] 截面切片.
        """
        # 1. 调仓时点判断
        if context.now.month == context.last_rebal_month:
            return
        context.last_rebal_month = context.now.month

        T = context.now

        # 2A. 行情类 — history_bars (rqalpha 物理切片防前视)
        scores = {}
        for obid in context.universe_obid:
            prices = history_bars(obid, context.lookback + 1, "1d", "close")
            if prices is None or len(prices) < context.lookback + 1:
                continue
            scores[obid] = prices[-1] / prices[0] - 1

        # 2B. (可选) 财务/事件 — prepare 预存 panel 按 T 切片 (PIT)
        # snapshot = self._np_ttm.loc[:T].iloc[-1]   # 截面 T 时刻可见的最新 TTM 净利润
        # 再 reindex(context.universe_obid) 喂入打分逻辑 ...

        # 3. 排名 + 选 top_n
        ranked = sorted(scores.items(), key=lambda kv: -kv[1])
        top = set(obid for obid, _ in ranked[:context.top_n])

        # 4. 下单
        weight = 1.0 / max(len(top), 1)
        for obid in context.universe_obid:
            order_target_percent(obid, weight if obid in top else 0.0)
```

> **★ strategy.py 只定义 Strategy 类, 严禁写 `if __name__ == "__main__"` 自跑!** 跑回测统一由 `StrategyRunner.run(Strategy, spec_md_path=...)` 调度.

> **★ prepare() hook = MatrixAdapter 的唯一合法落点** (按职责对号入座):
> - **加载什么**: 行情/分钟 → `load_panel(name, start, end)`; 财务/事件 PIT → `load_state_panel(name, calendar=...)`; 静态宽表 → `get_matrix(name)`; 单截面 PIT → `state_at(name, T)` (留 handle_bar 调仓日); 多截面回看 K 个已披露报告期 → `get_matrix(name, T=end_date, keep_ann=True)` (一次 IO 保留双 index)
> - **存到哪里**: `self._xxx` 属性 (NOT `context.xxx` — context 不持久)
> - **怎么消费 (handle_bar 内)**: `self._xxx.loc[context.now]` 或 `self._xxx.loc[:context.now].iloc[-1]` 做截面切片 — 等价于"截面 T 时刻可见的最新信息" (PIT 安全); keep_ann 双 index panel 则按 `ann_date <= context.now` 过滤后 groupby biz_date 取最新版本 (与逐截面 `get_matrix(T)` / `state_at` 结果一致, 单测保证)
> - **常见反模式**:
>   - ❌ `pd.read_parquet('.data/matrix/xxx.parquet')` → 跳过 PIT 切片 (违 P3) → 应改 MatrixAdapter
>   - ❌ prepare 里 `top_10 = panel.sort_values().tail(10)` → 没按 T 切, 全区间排名泄漏未来 → 排名必须放 handle_bar 按 context.now 切片后做
>   - ❌ 把 prepare 当 init 的延伸 (只放 universe 参数 / 全空 pass) 然后在 handle_bar 临时去读 matrix → 低效又危险 → 该预加载就预加载
>   - ❌ 调仓日循环 `ma.get_matrix(name, T=S)` 逐截面取"已披露报告期面板" → 每截面重复全表 IO + groupby (实测单截面 ~15s, 78 月度截面 ≈ 19 min, construct/backtest 各付一次) → prepare 内 `keep_ann=True` 一次加载, 截面内存切片

#### ★ 多策略模式 (单 strategy.py 多 Strategy 类)

AQH 支持单文件多策略, 适合 SPEC.8 声明的对照实验 / 参数化变体. 工作流跟 factor 多因子模式一致:

1. **SPEC.8 声明子策略表** — 列每个 Strategy 的 `类名 / strategy_code / strategy_name / tags / description`
2. **scaffold 自动渲染** — `scaffold.py` 解析 SPEC header, 生成含多 Strategy 类的 strategy.py (每个类有独立 prepare() + handle_bar)
3. **逐类跑 run_checkpoints** — StrategyRunner 逐类调度, 每个 Strategy 独立 CP1-3, 输出按 strategy_code 分组的汇总表

### §4.2 Checkpoint 协议 (1-3)

全自动运行, 不暂停. 失败时 AI 自行修复后重跑. 结果写入 `rounds/r{N}/CONSTRUCT_LOG.md`. 默认开新轮; 当本轮已被 exploration 预计算产物占用 (如 `rounds/r{N}/results/panel/` 预计算面板) 时, 用 `--round rN` 复用该轮写 CONSTRUCT_LOG 并指回 latest, 避免与同轮面板/回测产物割裂 (语义对齐 backtest `run_backtest.py --round`).

#### Checkpoint 1: 短区间空跑 (数据通)

| 维度 | 说明 |
|---|---|
| **执行** | 用 SPEC §4 起始日开始的 5 个交易日, 跑 StrategyRunner.run(spec_md_path=..., start_date=A, end_date=A+5d) |
| **记录** | `StrategyResult.portfolio` 行数 / handle_bar 触发次数 (≥1) / 是否生成 1 笔以上 trade |
| **PASS** | portfolio.shape[0] ≥ 1 (rqalpha event loop 跑通); 无异常; 数据加载无报错 |
| **常见失败** | matrix 字段映射缺失 → 检查 SPEC.5 vs `default_mapping.yaml`; obid 不在 universe → 主 agent 调 `MatrixCatalog.suggest()`; benchmark 缺数据 → 替换或置 None |
| **不验** | ★ NAV / sharpe / trades 数量是否合理 — 归 `/auto-strategy-replicate:align --mode full` |

#### Checkpoint 2: 完整区间跑通 (代码通)

若 SPEC 明确声明 factor/cell 级动态截止日，strategy 模块可提供
`resolve_strategy_backtest_windows(strategy_classes=..., spec_path=...)`。checkpoint
入口先调用该确定性钩子，CP2/CP3 使用主 Strategy 类解析出的实际结束日；CP1 仍只跑
起始后的短区间，且不得超过动态结束日。未声明钩子的策略继续使用 SPEC 固定日期。

| 维度 | 说明 |
|---|---|
| **执行** | SPEC §4 完整起止区间, 跑 StrategyRunner.run(spec_md_path=..., constraints=BacktestConstraints.optimistic()) (CP2 用乐观无约束, 排除约束误触发掩盖代码 bug) |
| **记录** | trades 数 / unit_net_value 起止 / 是否出现 RuntimeError / portfolio 完整覆盖区间 |
| **PASS** | run 无异常; portfolio.index 覆盖 SPEC §4 区间 ≥95%; trades ≥ 1; nav 非全 NaN |
| **常见失败** | order_target_percent 对未上市 / 已退市 obid 报错 → 在 handle_bar 内加 `if obid not in context.portfolio.positions and bar_dict.get(obid) is None: continue` 防御; benchmark 缺数据 → 跟 CP1 同 |
| **不验** | ★ sharpe / cum_return / 单调性 — 归 align |

#### Checkpoint 3: 约束模式跑通 (SPEC.7 约束按需启用)

| 维度 | 说明 |
|---|---|
| **执行** | 用 SPEC.7 声明的目标模式 (realistic / strict / 自定义) 再跑一次完整区间 |
| **记录** | trades 数 vs CP2 / unit_net_value vs CP2 / 拒单原因 (rqalpha system log 抽样) |
| **PASS** | run 无异常; trades 数 ≤ CP2 (约束生效会拒掉部分单子); BacktestConstraints 配置全部生效 (matrix 模式数据可读) |
| **常见失败** | matrix 字段不存在 → 该 mode 降为 off; price_limit 把所有日子打成涨停 → 检查 `prev_close` 字段单位; suspension derived_zero_volume 触发率 100% → 检查 volume 字段 |
| **不验** | ★ "约束开启后净值是否更合理" — 归 align |

> **★ construct 边界**: 3 个 CP 全部仅验**结构性 (StrategyRunner 跑通 + StrategyResult 字段非空 + 区间覆盖) + 轻量合理性 (trades > 0 / nav 非 NaN / 约束生效)**. 与 SPEC §4 预期区间 + §4.3 锚点 + 约束开关下的数值偏差**全部归 align(full)** (走 `agent/skills/strategy/align/scripts/spec_diff.py`).

### §4.3 经验辅助 (第二次修复前触发)

当 Checkpoint 自动修复 1 次仍失败时, 第二次修复前触发经验检索:

1. **触发条件**: 首次自动修复后 re-run 仍 FAIL
2. **执行检索**: 引用 [[agent/skills/strategy/experience/references/retrieval_protocol.md|retrieval_protocol.md]] Subagent 调用模板, `phase="construct"`, `concern` 描述失败模式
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
  strategy/{user}/{category}/{name}/exploration/strategy.py
  strategy/{user}/{category}/{name}/rounds/r{N}/CONSTRUCT_LOG.md
```

### §4.5 ASK 触发点

- SPEC.4 信号实现方式有多种且影响结果 → 列 2-3 方案差异
- 数据加载后 universe 覆盖率 <95% → 实际 vs SPEC, 排除还是替代
- SPEC.7 某约束 matrix 字段不存在 → AskUser 选: mode 降级 `off` 接受偏差 / 接入数据 / 跳过该约束
- SPEC.7 下单 API 与策略性质不匹配 (例: 配 `order_target_percent` 但策略要按手数) → 提示改 SPEC.7
- 计算复杂度超本机能力 (单次 >30min) → 检查 history_bars 调用频次 / 减小 universe

---

## §5 rqalpha 参数暴露面 (RQAlphaPlusRunner.run kwargs 索引)

RQAlphaPlusRunner.run 命名暴露 ~24 个常用参数 (覆盖 rqalpha 总 ~60 项的 40%); 其余通过 `extra_config` / `extra_mods` 透传任意字段.

| 类别 | 参数 | 说明 |
|---|---|---|
| 区间/资金 | `start_date / end_date / initial_cash / stock_starting_cash / future_starting_cash / init_positions` | 区间, 主账户初始资金, 分账户, 初始持仓 |
| 基准/universe | `benchmark / universe` | 基准 obid + universe 限定 |
| 撮合 (sys_simulation) | `frequency / matching_type / slippage_model` | 频率 / 撮合方式 (current_bar/vwap/next_bar) / 滑点模型 (PriceRatio/TickSize) |
| 成本 (费率铁律 P13) | `single_side_cost / use_flat_rate_cost` | 默认单边千 1.5 对称含税纯比例 (use_flat_rate_cost=True); `commission_multiplier / tax_multiplier` 仅逃生口 (use_flat_rate_cost=False) 生效 |
| 账户 (sys_accounts) | `stock_t1 / dividend_reinvestment / validate_cash` | T+1 开关 / 分红再投资 / 现金风控 (做空时关) |
| 输出 (sys_analyser) | `strategy_name / output_file / report_save_path / log_level / plot / plot_save_file` | 报告名 / 结果 pickle / CSV 报告目录 / 日志级 / 图 |
| 数据合约 | `matrix_root / stock_fields / index_fields / listed_date_mapping` | matrix 根 + 字段映射覆盖 |
| 回测约束 | `constraints` | BacktestConstraints 实例 (含 7 项约束) |
| 逃生口 | `extra_config / extra_mods` | 透传任意 rqalpha config / mod 字段 |

**未直接暴露但可通过 extra_mods 透传的常用项** (用例罕见时):
- `sys_accounts`: financing_rate / futures_settlement_price_type / auto_switch_order_value / validate_stock_position / validate_future_position
- `sys_transaction_cost`: cn_stock_min_commission / pit_tax
- `sys_risk`: validate_price / validate_is_trading / validate_self_trade
- `sys_simulation`: liquidity_limit (tick) / management_fee 等 rqalpha 内部 mod 字段, 详见 rqalpha 官方文档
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
| [[agent/skills/strategy/backtest/SKILL.md\|backtest]] | 默认 | 完整回测 (Phase 3): 跑 SPEC.9 区间, 输出 sharpe / maxdd / turnover / 分年度 + 业务嗅探 |
| [[agent/skills/strategy/align/SKILL.md\|align]] `--mode full` | 研报复现 (条件触发) | 数值对账: 跑 RQAlphaPlusRunner 后与 SPEC.9 预期 + §4.3 锚点对比, 4 层归因 |

> **完整流程**: construct → backtest → align → standard. construct CP1-3 仅验代码可跑通 + BacktestResult 结构合规, **不构成策略有效性判断**. 前视防御由 rqalpha 事件驱动 + history_bars 物理切片 + StrategyBase 0 数据耦合保证. 数值对账归 align(full).

---

## §7 关联资源

| 类型 | 资源 | 用途 (对应章节) |
|------|------|----------------|
| 脚本 (本 skill) | [[agent/skills/strategy/construct/scripts/scaffold.py\|scaffold.py]] | SPEC.md → strategy.py 骨架渲染 (含 prepare() + 8 元数据) (§1.2 / §4.1) |
| 脚本 (本 skill) | [[agent/skills/strategy/construct/scripts/run_checkpoints.py\|run_checkpoints.py]] | 走 StrategyRunner 跑 CP1-3 (§1.2 / §4.2) |
| 脚本 (跨 skill) | [[agent/skills/strategy/spec/scripts/validate_spec.py\|validate_spec.py]] / [[agent/skills/strategy/spec/scripts/post_spec_check.py\|post_spec_check.py]] | SPEC 结构 + 深度合规前置 (§1.1) |
| skill (上游) | [[agent/skills/strategy/spec/SKILL.md\|spec]] | SPEC.md 来源 (Phase 1) |
| skill (下游) | [[agent/skills/strategy/backtest/SKILL.md\|backtest]] | 完整回测 + 业务嗅探 (§6) |
| skill (下游) | [[agent/skills/strategy/align/SKILL.md\|align]] | 数值对账 (§6) |
| skill (跨插件) | [[agent/skills/data/matrix/SKILL.md\|matrix]] | 数据缺口补齐 (§2.1) |
| reference (跨域) | `quant_core/factor/ops/catalog.yaml` + `operators/*.md` | 已有算子公式只读参考 (§2.3 算子术语对齐) |
| reference (跨 skill) | [[agent/skills/strategy/experience/references/retrieval_protocol.md\|retrieval_protocol.md]] | CP 失败时经验辅助 (§4.3) |
| Subagent | `auto-data-ops` | 大批量数据盘点 (§2.1) |
| Python API | `quant_core.strategy` (StrategyBase / StrategyRunner / StrategyResult / BacktestConstraints) | 策略主类与调度入口 (§0 / §4) |
| Python API | `quant_core.strategy.registry.load_strategy_classes` | strategy.py 多 Strategy 子类加载 (§0) |
| Python API | `quant_core.data.matrix.MatrixAdapter` (load_panel / load_state_panel / state_at / get_matrix) | ★ prepare() 内合法落点 — 加载 panel 到 self._xxx (§0 / §3.1) |
| Python API | `quant_core.data.rqalpha_bridge.BacktestConstraints` (+ PriceLimit/Suspension/ST/Delist/Dividend/Split Config) | 回测约束配置 (§2.2 / SPEC §6) |
| Python API | `rqalpha.apis` (order_target_percent / history_bars / get_position / scheduler / logger) | handle_bar 内允许的下单 / 数据 API (§0) |
| 派生产物 | `strategy/{user}/{cat}/{name}/exploration/strategy.py` | 单文件主产物 (§4.1) |
| 派生产物 | `strategy/{user}/{cat}/{name}/rounds/r{N}/CONSTRUCT_LOG.md` | CP1-3 结果摘要 (§4.4) |
| 派生产物 | `rounds/r{N}/_metadata.json.phases.construct` | round 状态 |
| 派生产物 | `rounds/latest -> r{N}` | 最新研究轮次指针, 由 `quant_core.utils.round_manager.next_round_dir()` 维护 |
