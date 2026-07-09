# 输出目录结构

每次回测创建新轮次目录（backtest/align 共享轮次号）。
**Web 仪表板依赖以下文件进行可视化**，按类别分为必选和条件必选：

```
strategy/{user}/{name}/rounds/
├── r1/
│   ├── _metadata.json              # [必选] 轮次元数据（含 strategy_type, backtest_start/end）
│   ├── BACKTEST_REPORT.md          # [必选] 回测报告（含图表引用）
│   ├── CONSTRUCT_LOG.md            # [可选] construct CP1-3 日志 (本轮 construct 跑过)
│   ├── ALIGN_REPORT.md             # [可选] 如本轮跑了 align
│   │
│   │  -- 因子策略文件（strategy_type == "factor"）--
│   ├── factor.parquet              # [因子必选] 全量因子值
│   ├── nav.csv                     # [因子必选] 多头/空头/多空净值（含费/不含费）
│   ├── groups_5.csv                # [因子必选] 5分组 net nav
│   ├── groups_10.csv               # [因子必选] 10分组 net nav
│   ├── groups_20.csv               # [因子必选] 20分组 net nav
│   ├── ic_series.csv               # [因子必选] IC 时序
│   ├── statistic_by_year.csv       # [因子必选] 分年度统计
│   ├── statistic_all.csv           # [因子必选] 全回测区间统计
│   ├── period_returns.csv          # [因子必选] 每调仓周期多头/空头/ls收益率
│   ├── factor_ic_stats.json        # [因子必选] 因子IC统计汇总
│   │
│   │  -- 择时策略文件（strategy_type == "timing"）--
│   ├── nav.csv                     # [择时必选] 多头/空头/多空净值（含费/不含费）
│   ├── statistic_by_year.csv       # [择时必选] 分年度统计
│   ├── statistic_all.csv           # [择时必选] 全回测区间统计
│   ├── turnover.csv                # [择时必选] 每期换手率
│   ├── position_summary.csv        # [择时必选] 持仓集中度摘要
│   ├── signal.csv                  # [择时必选] 历史信号值
│   │
│   │  -- 股票池维度扩展（因子策略，延长回测时生成）--
│   ├── pools/                      # [因子可选] 各标准池预计算数据
│   │   ├── 000300.SH/              # 沪深300
│   │   │   ├── groups_10.csv       # 该池下的 10 分组 net nav
│   │   │   └── ic_series.csv       # 该池下的 IC 序列
│   │   ├── 000016.SH/              # 上证50
│   │   ├── 000905.SH/              # 中证500
│   │   └── 000906.SH/              # 中证800
│   │
│   │  -- 图表（charts/）--
│   └── charts/
│       ├── long_nav.png            # [必选] 多头净值 + 最大回撤组合图
│       ├── short_nav.png           # [必选] 空头净值 + 最大回撤组合图
│       ├── ls_nav.png              # [必选] 多空ls净值 + 最大回撤组合图
│       ├── group_nav.png           # [因子必选] 分组净值图
│       └── cumulative_ic.png       # [因子必选] 累计IC图
├── r2/
│   └── ...
└── latest -> r2                    # symlink 指向最新轮次
```

## 多子策略模式

当 SPEC.md 声明 `> **策略模式**: 多因子` 或 `> **策略模式**: 多策略` 时，一篇报告包含多个独立子单元，每个子单元需要独立回测。

### 多因子 (`strategy_mode: "multi_factor"`)

```
rounds/r{N}/
├── _metadata.json              # [必选] 新增字段: strategy_mode, sub_names, representative
├── BACKTEST_REPORT.md          # [必选] 汇总报告（含所有因子对比）
├── factor_performance.csv      # [必选] 全因子汇总统计（IC/IR/多空收益等）
├── factors/                    # [必选] 每因子一个子目录
│   ├── Money_Flow/             # 子目录名 = 因子名
│   │   ├── groups_10.csv       # 标准因子文件（完整集合）
│   │   ├── groups_5.csv
│   │   ├── groups_20.csv
│   │   ├── ic_series.csv
│   │   ├── nav.csv
│   │   ├── daily_returns.csv
│   │   ├── statistic_all.csv
│   │   ├── statistic_by_year.csv
│   │   ├── period_returns.csv
│   │   ├── factor_ic_stats.json
│   │   └── benchmark_nav.csv
│   ├── RSI/
│   │   └── ...（同上）
│   └── .../
└── charts/                     # 代表因子的图表
```

### 多策略 (`strategy_mode: "multi_strategy"`)

```
rounds/r{N}/
├── _metadata.json              # [必选] 新增字段: strategy_mode, sub_names, representative
├── BACKTEST_REPORT.md          # [必选] 汇总报告（含所有策略对比）
├── strategy_performance.csv    # [必选] 全策略汇总统计
├── strategies/                 # [必选] 每策略一个子目录
│   ├── momentum/               # 子目录名 = 策略名
│   │   ├── nav.csv             # 标准文件集（因子/择时视子策略类型而定）
│   │   ├── statistic_all.csv
│   │   ├── statistic_by_year.csv
│   │   ├── daily_returns.csv
│   │   ├── benchmark_nav.csv
│   │   ├── position_weights.parquet
│   │   └── ...                 # 因子子策略额外: groups_*.csv, ic_series.csv 等
│   ├── mean_revert/
│   │   └── ...（同上）
│   └── .../
└── charts/                     # 代表策略的图表
```

### 通用规则

- 每个子目录包含与对应类型的单一策略完全一致的标准文件集
- `_metadata.json` 必须包含 `"strategy_mode"`、`"sub_names": [列表]`、`"representative": "最优子单元名"`
- 汇总 CSV 汇总所有子单元核心指标，提供横向对比视图
- 各子单元彼此独立，回测脚本应以 `concurrent.futures.ProcessPoolExecutor` 并行执行
- Web 框架根据子目录路径独立展示每个子单元

## 轮次管理

- 使用 `quant_core.utils.round_manager.next_round_dir()` 创建新轮次
- 使用 `quant_core.utils.round_manager.get_current_round_dir()` 获取当前轮次
- 使用 `quant_core.utils.round_manager.save_round_metadata()` 写入/更新元数据
- 如果当前轮次已存在但还没有 BACKTEST_REPORT.md（例如本轮只写入了 checkpoint 快照），则复用当前轮次
- 如果当前轮次已有 BACKTEST_REPORT.md，则创建新轮次
