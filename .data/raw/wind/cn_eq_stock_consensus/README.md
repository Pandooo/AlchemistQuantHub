---
matrix_schema:
  ann_date_col: est_dt
  biz_date_col: est_report_dt
  symbol_col: wind_code
  form: OTV
  field_roles:
    ann_date: est_dt
    biz_date: est_report_dt
    symbol: wind_code
---

# cn_eq_stock_consensus — A股卖方一致预测汇总

> 导航: [[raw/wind/README|← Wind]] · [[raw/wind/FIELD_INDEX|字段索引]]
> 下游 matrix: [[matrix/wind_cn_eq_stock_consensus_eps_avg_fy1_90d|eps_avg_fy1_90d]] · [[matrix/wind_cn_eq_stock_consensus_eps_avg_fy2_90d|eps_avg_fy2_90d]] · [[matrix/wind_cn_eq_stock_consensus_eps_dev_fy1_90d|eps_dev_fy1_90d]]

## 概述

- **来源**: Wind 金融终端 Oracle 落地库，表 `AShareConsensusData`
- **导出脚本**: `scripts/wind_consensus_export.py`
- **内容**: 卖方分析师一致预测汇总（EPS/营收/净利润/EBIT/EBITDA/ROE/ROA 等），含均值/中位数/标准差/极值/上调下调计数
- **主键**: `(wind_code, est_dt, est_report_dt, consen_data_cycle_typ)`
- **规模**: 11,369,763 行, 91 列, 22 个年度文件, 1.39 GB

## 目录结构

```
cn_eq_stock_consensus/
├── 2005.parquet   (208,568 rows)
├── 2006.parquet   (333,316 rows)
├── ...
├── 2025.parquet   (913,215 rows)
└── 2026.parquet   (138,721 rows)
```

按 `est_dt` 年份分区。

## 关键字段

### 元数据字段

| 列名 | 类型 | 说明 |
|------|------|------|
| wind_code | string | Wind 代码 (如 600519.SH) |
| est_dt | datetime | 一致预测日期 |
| est_report_dt | datetime | 预测目标报告期 |
| consen_data_cycle_typ | string | 滚动周期: 263001000=30天, 263002000=90天, 263003000=180天, 263004000=大事后180天 |
| num_est_inst | float64 | 预测机构数 |
| s_est_baseshare | float64 | 基准股本 |
| s_est_yeartype | string | 年度类型: FY1/FY2/FY3 |

### 预测指标 (均值/中位数/标准差/极值)

| 指标组 | 字段前缀 | 统计量 |
|--------|---------|--------|
| EPS | eps_ | avg, median, dev, max, min |
| 营业收入 | main_bus_inc_ | avg, median, dev, max, min |
| 净利润 | net_profit_ | avg, median, dev, max, min |
| EBIT | ebit_ | avg, median, dev, max, min |
| EBITDA | ebitda_ | avg, median, dev, max, min |
| 每股现金流 | s_est_*cps | avg, median, std, max, min |
| 每股股利 | s_est_*dps | avg, median, std, max, min |
| 每股净资产 | s_est_*bps | avg, median, std, max, min |
| 利润总额 | s_est_*ebt | avg, median, std, max, min |
| ROA | s_est_*roa | avg, median, std, max, min |
| ROE | s_est_*roe | avg, median, std, max, min |
| 营业利润 | s_est_*operatingprofit | avg, median, std, max, min |
| 营业成本 | s_est_*oc | avg, median, std, max, min |

### 上调/下调/维持计数

| 列名 | 说明 |
|------|------|
| main_bus_inc_upgrade / downgrade / maintain | 营收预测上调/下调/维持机构数 |
| net_profit_upgrade / downgrade / maintain | 净利润预测上调/下调/维持机构数 |

### 各指标预测机构数

| 列名 | 说明 |
|------|------|
| s_est_epsinstnum | EPS 预测机构数 |
| s_est_mainbusincinstnum | 营收预测机构数 |
| s_est_netprofitinstnum | 净利润预测机构数 |
| s_est_*instnum | 其余各指标预测机构数 (共 13 个) |

## 数据质量

- 0 重复行 (按主键)
- 日期已转为 datetime (原始 YYYYMMDD 字符串)
- 部分指标存在空值 (如 EBIT 覆盖率约 59%, DPS 覆盖率约 66%)

## 使用示例

```python
import pandas as pd

# 加载单年
df = pd.read_parquet(".cache/wind/cn_eq_stock_consensus/2024.parquet")

# 仅 90 天滚动周期
df90 = df[df["consen_data_cycle_typ"] == "263002000"]

# 某股票一致预期 EPS 时间序列
stock = df90[df90["wind_code"] == "600519.SH"].sort_values("est_dt")
print(stock[["est_dt", "est_report_dt", "eps_avg", "eps_median", "s_est_yeartype"]])
```

## 使用指引

### 本数据集可覆盖的场景

本数据集来自 Wind `AShareConsensusData` 表，包含 **预测汇总值**（均值/中位数/极值）和 **预测调整方向**（上调/下调/维持），足以覆盖以下典型场景：

1. **一致预期因子构建**: 9 类预测指标（EPS/营收/净利润/EBIT/EBITDA/ROE/ROA/BPS/DPS），可直接构造估值因子（如 E/P = eps_avg / close）或增长因子（FY2/FY1 - 1）
2. **预期修正信号**: 利用 `upgrade/downgrade/maintain` 计数构造修正情绪指标，如 `revision_sentiment = (upgrade - downgrade) / (upgrade + downgrade + maintain)`
3. **FY→RY 滚动年预期重构**: 通过 `s_est_yeartype` (FY1/FY2/FY3) 和 `est_report_dt` 进行前后半段拆分与滚动加权

### 本数据集无法覆盖的场景

- **综合评级得分 / 买入-持有-卖出推荐**: 分析师的投资评级（如买入/增持/中性/减持/卖出）及其汇总得分不在本表中，来自 Wind 的 `AShareConsensusRollingData` 或个股分析师明细表
- **个别分析师维度**: 本表为机构汇总，无法拆分到单个分析师的预测

### 关于"是否需要单独的分析师评级数据"

在行业轮动等 GP 因子挖掘场景中，**通常不需要**单独获取分析师评级数据。原因：
1. 评级得分本质上是对基本面预期的滞后总结，信息量低于本数据集中的预测数值和调整方向
2. 预测修正情绪指标（`revision_sentiment`）与评级得分高度相关，可作为替代
3. GP 引擎在 60+ 指标中搜索，少数指标缺失对整体效果影响极小

仅当策略核心逻辑直接依赖评级得分（如"评级上调事件驱动"型策略）时，才需要单独获取。

## 已知限制

- `consen_data_cycle_typ` 中 263004000 (大事后180天) 含义特殊，一般分析中使用 263001000(30天)/263002000(90天)/263003000(180天) 即可
- EBIT/EBITDA 覆盖率约 59%，小市值股票覆盖较差
