# 延长回测模式 (`/auto-strategy-replicate:standard --extend`)

> **触发**: `/auto-strategy-replicate:standard --extend {strategy_name}` 或 "延长回测"
> **用途**: 基于已冻结的代码和参数，将回测区间统一延长至标准周期（2005-01-01 至最新可用数据），结果写入同版本 `results_extended/` 目录。

## 为什么需要

研报的回测区间通常截止于报告发布年份（如 2005-2019）。策略复现归档后，代码和参数已冻结不可变。延长回测用**完全相同的冻结代码**跑更长的历史数据，验证策略的样本外表现。

## 执行步骤

1. **定位归档版本**: 读取 `.data/strategy/code/{cat}/{name}/{name}/` 下最新版本（或用户指定版本）
2. **加载冻结代码**: 从 `code/` 目录读取策略脚本，从 `SPEC.md` 读取参数
3. **设置回测区间**: 起始日期 2005-01-01，结束日期为当前最新可用数据日期
4. **执行回测**: 使用冻结代码和参数运行回测，**不做任何参数调整**
5. **写入结果**: 产出写入同版本目录下的 `results_extended/`
6. **股票池维度扩展**: 如果 `factor.parquet` 存在（因子策略），对标准池列表（000300.SH、000016.SH、000905.SH、000906.SH）逐一计算分组净值和 IC 序列，写入 `results_extended/pools/{code}/`，并更新 `_metadata.json` 的 `pools` 字段。使用 `scripts/compute_pool_results.py` 或 `common/pool_groups.py` 中的计算逻辑。

```
.data/strategy/code/{cat}/{name}/{name}/v{N}_{timestamp}/
├── SPEC.md                # 不变
├── code/                  # 不变
├── results/               # 原始回测结果（不变）
└── results_extended/      # 延长回测结果（新增）
    ├── _metadata.json
    ├── BACKTEST_REPORT.md
    ├── statistic_all.csv          # 全局汇总（跨子策略）
    ├── statistic_by_year.csv      # 全局分年统计
    ├── charts/                    # 全局图表
    │
    │  -- 单标的策略：文件直接平铺 --
    ├── nav.csv
    ├── signal.csv
    ├── benchmark_nav.csv
    ├── ...
    │
    │  -- 多标的择时策略：signals/ 子目录 --
    ├── signals/                   # 每个标的一个子目录
    │   ├── {signal_name}/         # 如 csi500, csi1000 等
    │   │   ├── nav.csv            # 标准格式（同单标的）
    │   │   ├── signal.csv
    │   │   ├── benchmark_nav.csv
    │   │   ├── daily_returns.csv
    │   │   ├── turnover.csv
    │   │   ├── statistic_by_year.csv
    │   │   ├── statistic_all.csv
    │   │   └── _metadata.json     # 含 index_name, benchmark_code
    │   └── .../
    │
    │  -- 多因子策略：factors/ 子目录 --
    ├── factors/                   # 每个因子一个子目录
    │   ├── {factor_name}/         # 标准因子文件集
    │   │   ├── nav.csv
    │   │   ├── groups_10.csv
    │   │   ├── ic_series.csv
    │   │   └── ...
    │   └── .../
    │
    │  -- 因子策略股票池扩展 --
    └── pools/                     # 各标准池预计算数据
        ├── 000300.SH/
        │   ├── groups_10.csv
        │   └── ic_series.csv
        ├── 000016.SH/
        ├── 000905.SH/
        └── 000906.SH/
```

## 输出结构约束

`results_extended/` 的文件结构 **必须** 与正常回测轮次完全一致，遵循以下两份规范：

- **数据文件格式**: `agent/skills/strategy/backtest/references/data_format.md`
- **目录结构**: `agent/skills/strategy/backtest/references/output_structure.md`

### 单级 vs 多级结构判定

根据策略产出的子组件数量选择输出结构：

| 条件 | 输出结构 | 示例 |
|------|---------|------|
| 单标的/单因子 | **平铺** — 文件直接放 `results_extended/` 根目录 | 单指数择时、单因子选股 |
| 多标的择时 | **signals/** — 每个标的一个子目录 | 多指数择时（sae_index_timing） |
| 多因子 | **factors/** — 每个因子一个子目录 | 技术因子库（strategy_mode: multi_factor） |
| 多策略 | **strategies/** — 每个策略一个子目录 | 多策略报告（strategy_mode: multi_strategy） |

**判定规则**：
- SPEC 中声明多个独立标的（如 4 个指数各自产生信号）→ 使用 `signals/` 子目录
- SPEC 中声明 `策略模式: 多因子` → 使用 `factors/` 子目录
- SPEC 中声明 `策略模式: 多策略` → 使用 `strategies/` 子目录
- 其余情况 → 平铺

**Web 框架兼容性**（必须遵守）：
- `signals/{name}/` 子目录内的文件使用**标准名称**（`nav.csv` 而非 `nav_{name}.csv`），Web 归档页面通过 `archive_service.py` 的子策略检测逻辑（扫描 `signals/` 下含 `nav.csv` + `statistic_all.csv` 的子目录）自动注册为 timing 类型子策略
- `factors/{name}/` 同理，子目录含 `groups_10.csv` 等标准因子文件时自动注册为 factor 类型子策略
- 每个子目录内**必须**包含独立的 `_metadata.json`（含 `oos_start`、`benchmark_code` 等），供图表 source_code 读取
- 根目录的 `_metadata.json`、`BACKTEST_REPORT.md`、`statistic_all.csv`、`charts/` 保留作为全局汇总

### 按策略类型的必选文件

**因子策略** (`strategy_type == "factor"`):
- `_metadata.json`, `nav.csv`, `factor.parquet`, `groups_5.csv`, `groups_10.csv`, `groups_20.csv`
- `pools/{code}/groups_10.csv`, `pools/{code}/ic_series.csv`（每个标准池，步骤 6 生成）
- `ic_series.csv`, `statistic_by_year.csv`, `statistic_all.csv`, `period_returns.csv`, `factor_ic_stats.json`
- `position_weights.parquet`, `benchmark_nav.csv`, `daily_returns.csv`
- `charts/`: `long_nav.png`, `short_nav.png`, `ls_nav.png`, `group_nav.png`, `cumulative_ic.png`

**择时策略** (`strategy_type == "timing"`):
- `_metadata.json`, `nav.csv`, `statistic_by_year.csv`, `statistic_all.csv`
- `turnover.csv`, `signal.csv`
- `benchmark_nav.csv`, `daily_returns.csv`
- `charts/`: `long_nav.png`, `short_nav.png`, `ls_nav.png`

> 以上文件清单为**每个子策略**（或平铺根目录）的必选集。多级结构时，每个 `signals/{name}/` 或 `factors/{name}/` 内均需包含完整文件集。

### `_metadata.json` 延长回测专属字段

根目录 `_metadata.json`：
```json
{
  "extended": true,
  "original_range": "2014-01-01 ~ 2019-12-31",
  "extended_range": "2005-01-01 ~ 2025-12-31",
  "oos_start": "2020-01-01"
}
```

子目录 `signals/{name}/_metadata.json`（多标的时额外字段）：
```json
{
  "strategy_type": "timing",
  "extended": true,
  "oos_start": "2020-01-01",
  "index_name": "csi500",
  "benchmark_code": "000905"
}
```

- `oos_start`（out-of-sample start）：原始报告回测结束日期的下一天，即样本外区间的起点。从 SPEC.md 的 `回测起止` 字段解析原始结束日期得到。此字段用于前端图表标注样本内/样本外分界线。

## 报告要求

`BACKTEST_REPORT.md` 应包含：
- 全区间（2005-最新）的完整回测指标
- 原始区间 vs 样本外区间的对比表（年化收益、Sharpe、最大回撤等）
- 明确标注哪些年份属于样本外

## 注意事项

- **禁止修改** `code/`、`results/`、`SPEC.md` 等已冻结内容
- 如果 `results_extended/` 已存在，先确认用户是否要覆盖
- 数据源不足时（如某些数据只覆盖到 2010 年），用 AskUserQuestion 告知用户实际可用范围
- 存档管理页面的分析框架将默认使用 `results_extended/` 的数据（如果存在）
