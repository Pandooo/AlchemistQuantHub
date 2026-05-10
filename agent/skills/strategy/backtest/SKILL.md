---
name: backtest
description: 回测执行工具。三阶段标准化流水线 (pre→engine→post)，生成统计/图表/报告到轮次目录。触发词：/auto-strategy:backtest、回测、跑策略
argument-hint: [strategy_name] [--round rN]
allowed-tools: [Read, Glob, Grep, Bash, Write, Edit, AskUserQuestion]
# ── 流程编排 (详见 /auto-strategy:strategy) ──
phase: 4
depends-on: ["信号数据已生成"]
produces: ["strategy/research/{user}/{name}/rounds/r{N}/BACKTEST_REPORT.md"]
next: /auto-strategy:align 或 /auto-strategy:standard
skip-allowed: false
soft-depends: ["/auto-strategy:debug → DEBUG_REPORT.md"]
---

# /auto-strategy:backtest — 回测执行 (Phase 4)

> **流程位置**: Phase 4 — 上一步: `/auto-strategy:debug` | 下一步: 条件路由（§5）
> **交互模式**: 全自动三阶段流水线，仅在 ASK 触发点中断。

---

## §1 前置准备

### 1.1 前置条件

- `strategy/research/{user}/{name}/SPEC.md` 存在（路径从 `_path_index.yaml` 获取）
- 策略代码已通过 `/auto-strategy:debug` 验证（建议，非强制；无 DEBUG_REPORT.md 时报告标注"未经前视偏差验证"）
- 信号数据已生成

### 1.2 轮次管理

回测结果写入 `strategy/research/{user}/{name}/rounds/r{N}/`，与 debug/align 共享轮次号。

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
├── pre_backtest.py   ──→  WeightFrame + 市场数据
│                          │
│                     RQAlphaPlusRunner.run()
│                          │
│                          ▼
│                       NavFrame
│                          │
├── post_backtest.py  ←────┘
│         │
│         ├── nav.csv, statistic_*.csv, ic_series.csv, ...
│         ├── charts/*.png
│         ├── _metadata.json
│         └── BACKTEST_REPORT.md
```

每轮回测在 `rounds/r{N}/` 下生成两个脚本，搭配 `quant_core.strategy.unified.RQAlphaPlusRunner` 完成完整流水线。

### ★ 模板使用规则（铁律）

**Phase A (pre_backtest.py)**:
1. **必须基于** `templates/pre_backtest.py` 生成，禁止从头自写
2. Agent 只需填充 `[CUSTOMIZE]` 配置常量 + 3 个数据函数：
   - `load_signals()` → 信号 DataFrame
   - `signal_to_weights()` → `{"long_weights": df, "short_weights": df|None, "rebalance_dates": idx}` — **因子策略必须返回 short_weights**
   - `load_market_data()` → `(prices, benchmark_prices)` — **benchmark_prices 不可为 None**
3. `main()` / `_run_engine()` 禁止修改 — 自动三腿回测(因子) + 无条件保存基准

**Phase B (post_backtest.py)**:
1. **必须基于** `templates/post_backtest.py` 生成，禁止从头自写
2. **图表禁止自写 matplotlib** — `generate_charts()` 已开箱即用，调用 `quant_core.report.blocks.*` (M2+ 待补) 标准积木
3. Agent 只需定制标 `[CUSTOMIZE]` 的函数
4. `generate_charts()` / `generate_report()` / `main()` 函数禁止修改

### 2.1 Phase A: pre_backtest.py — 信号→持仓 + 回测执行

**模板**: `templates/pre_backtest.py`

**职责**:
1. 加载策略信号（从 exploration 代码产出）
2. 信号 → WeightFrame（按 SPEC §3 仓位逻辑转换）
3. 加载市场数据（价格面板 + 基准，从 `.cache/`）
4. 调用 `RQAlphaPlusRunner.run()` 执行回测
5. 保存引擎输出到轮次目录

**agent 需定制的 TODO 函数**:

| 函数 | 职责 | 输入来源 |
|------|------|---------|
| `load_signals()` | 加载信号 DataFrame | exploration/*.py |
| `signal_to_weights()` | 信号→目标权重 | SPEC §3 仓位管理 |
| `load_market_data()` | 加载价格面板+基准 | .cache/ |

**引擎调用约束**:
- 入口必须是 `WeightFrame`（已 validate），严禁传入 signal/score/alpha 字段
- `freq` 参数一键切换年化基础（`"1d"` → 252, `"1mo"` → 12, 等）
- `SimpleBpsCost(bps=N)` 的 bps 从 SPEC 费率参数提取

**Phase A 输出** (保存到轮次目录):

| 文件 | 内容 | 来源 |
|------|------|------|
| `_nav_table.csv` | 日度净值/收益/回撤 | `nav.nav_table()` |
| `_trade_log.csv` | 调仓变动日志 | `nav.trade_log()` |
| `_backtest_config.json` | 回测参数配置 | SPEC §4 |
| `position_weights.parquet` | 持仓权重明细 | WeightFrame |
| `benchmark_nav.csv` | 基准净值序列 | 基准价格归一化 |
| `factor.parquet` | 全量因子值 (因子策略) | 信号 DataFrame |

### 2.2 Phase B: post_backtest.py — 结果标准化

**模板**: `templates/post_backtest.py` — 复制到 `rounds/r{N}/` 后仅定制 `[CUSTOMIZE]` 函数

**开箱即用（禁止修改）**: `generate_charts()` / `generate_report()` / `generate_statistics()` / `generate_daily_returns()`

**需要 agent 定制**: `generate_nav_csv()` / `generate_factor_outputs()` / `generate_timing_outputs()` / `generate_funnel_data()` 等

**职责**:
1. 读取 Phase A 输出（`_nav_table.csv`, `_backtest_config.json`）
2. 按策略类型生成标准化文件
3. 生成图表到 `charts/`（调用 `quant_core.report.blocks.*` (M2+ 待补) 积木，禁止自写 matplotlib）
4. 撰写 BACKTEST_REPORT.md（必须嵌入图表）
5. 更新 `_metadata.json`

**输出文件集** (详细格式见 `references/data_format.md`):

#### 因子策略

| 文件 | 内容 |
|------|------|
| `nav.csv` | 多头/空头/多空净值（含费/不含费） |
| `groups_{5,10,20}.csv` | N 分组净值 |
| `ic_series.csv` | IC 时序 (ic + rank_ic) |
| `statistic_by_year.csv` | 分年度统计 |
| `statistic_all.csv` | 全区间统计 |
| `period_returns.csv` | 每期收益率 |
| `factor_ic_stats.json` | IC 统计汇总 |
| `daily_returns.csv` | 日度收益率分解 |

#### 择时策略

| 文件 | 内容 |
|------|------|
| `nav.csv` | 多头/空头/多空净值 |
| `statistic_by_year.csv` | 分年度统计 (rank_ic 留空) |
| `statistic_all.csv` | 全区间统计 (rank_ic 留空) |
| `turnover.csv` | 每期换手率 |
| `position_summary.csv` | 持仓集中度摘要 |
| `signal.csv` | 历史信号值 |
| `daily_returns.csv` | 日度收益率分解 |

#### 图表 — 通用必选（所有策略）

| 图表 | 积木函数 | 说明 |
|------|---------|------|
| `charts/long_nav.png` | `combined_nav_chart` | 多头合并净值图: 主图=策略+基准(左轴)+超额收益(右轴), 副图=回撤面积 |
| `charts/short_nav.png` | `short_nav_chart` | 空头净值图: 有空头同long_nav样式, 无空头输出空白占位 |
| `charts/long_short_nav.png` | `long_short_nav_chart` | 多空对比: 主图=多头(红)+空头(蓝)+多空(深色), 副图=多空回撤 |
| `charts/funnel.png` | `funnel_chart` | 选股漏斗诊断 |
| `charts/annual_table_actual.png` | `annual_table_actual` | 年度实际业绩表 |
| `charts/annual_table_diff.png` | `annual_table_diff` | 差距矩阵 (实际 vs SPEC) |
| `charts/annual_heatmap.png` | `annual_heatmap` | 月度收益热力图 |

#### 图表 — 因子策略额外

| 图表 | 积木函数 | 说明 |
|------|---------|------|
| `charts/groups_nav.png` | `groups_nav_chart` | 分组净值 (combined_nav样式, 颜色深浅排序, 副图G1回撤) |
| `charts/groups_cum.png` | `groups_cumulative_bar` | 分组累计收益柱状图 |
| `charts/cumulative_ic.png` | `cumulative_ic_chart` | 累计IC |

#### 图表 — 择时策略额外

| 图表 | 积木函数 | 说明 |
|------|---------|------|
| `charts/pool_size.png` | `pool_size_chart` | 选股池规模 vs 选中数 |
| `charts/position_timeline.png` | `position_timeline_chart` | 仓位档位时序 + 信号 |

> 所有积木函数定义在 `quant_core/factor/ops/report/blocks/` 下，预设组合见 `templates/block_presets.yaml`。
> 报告内容规范见 `references/report_template.md`。
> **禁止**只写文字不嵌入图表。

### 2.3 多子策略模式（条件执行）

当 SPEC 声明 `策略模式: 多因子` 或 `策略模式: 多策略` 时，一篇报告包含多个独立子单元，每个子单元需要独立回测。

#### 目录结构

| 策略模式 | 子目录 | 示例 |
|---------|--------|------|
| 多因子 | `r{N}/factors/{factor_name}/` | `factors/Money_Flow/`, `factors/RSI/` |
| 多策略 | `r{N}/strategies/{strategy_name}/` | `strategies/momentum/`, `strategies/mean_revert/` |

每个子目录包含与单因子/单策略完全一致的标准文件集（详见 §2.2 输出文件集）。

#### 并行构建

各子单元彼此独立——信号计算、引擎调用、结果标准化均无跨子单元状态依赖。pre_backtest.py 和 post_backtest.py **必须以并行方式构建**：

```python
from common.parallel import pstarmap

# Phase A: 并行执行所有子单元的回测
results = pstarmap(run_single_backtest, [(name, cfg) for name in sub_names])

# Phase B: 并行生成所有子单元的标准化输出
pstarmap(generate_sub_outputs, [(name, round_dir / sub_dir / name) for name in sub_names])
```

> 使用 `common.parallel` 的 `pmap`/`pstarmap`/`papply` 实现进程级并行，自动利用多核。

#### 汇总与元数据

轮次根目录生成汇总文件 + 扩展元数据：

| 产物 | 多因子 | 多策略 |
|------|--------|--------|
| 汇总统计 | `factor_performance.csv` | `strategy_performance.csv` |
| `_metadata.json` 字段 | `strategy_mode: "multi_factor"` | `strategy_mode: "multi_strategy"` |
| 子单元列表 | `sub_names: ["Money_Flow", ...]` | `sub_names: ["momentum", ...]` |
| 代表子单元 | `representative: "最优因子名"` | `representative: "最优策略名"` |

> 完整目录结构见 `references/output_structure.md`。
> 数据格式见 `references/data_format.md`。

---

## §3 配套工具

| 工具 | 用途 |
|------|------|
| `templates/pre_backtest.py` | Phase A 模板（agent 定制三个 TODO 函数） |
| `templates/post_backtest.py` | Phase B 模板（标准化输出生成） |
| `templates/block_presets.yaml` | 图表积木预设组合 |
| `scripts/run_backtest.py` | 独立引擎入口（兼容旧流程） |
| `scripts/generate_report.py` | 独立报告生成（兼容旧流程） |

> 输出目录结构: `references/output_structure.md`
> 数据文件格式: `references/data_format.md`
> 报告内容规范: `references/report_template.md`

---

## §4 ASK 触发点

| 触发条件 | 行为 |
|---------|------|
| 回测区间与 SPEC 不一致 | 停止，报告偏差 |
| Calmar/Sharpe 超出 SPEC 预期上界 2× | 建议先跑 debug 重新验证 |
| 净值连续性检查发现缺口/跳变 | 报告异常 + 可能原因 |

---

## §5 下一步路由

| 条件 | 路由 | 说明 |
|------|------|------|
| 结果异常 (超预期 2×+) | `/auto-strategy:debug` | 可能前视偏差，强烈建议重新验证 |
| 有研报 + 显著差距 | 询问用户 → `/auto-strategy:align --mode full` | 差距分析后可迭代 construct |
| 结果可接受 或 无研报 | 询问用户 → `/auto-strategy:standard` | 推荐归档 |
