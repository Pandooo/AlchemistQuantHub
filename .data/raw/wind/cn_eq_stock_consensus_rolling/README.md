---
matrix_schema:
  ann_date_col: est_dt
  biz_date_col: est_dt
  symbol_col: wind_code
  form: OTV
  field_roles:
    ann_date: est_dt
    biz_date: est_dt
    symbol: wind_code
---

# cn_eq_stock_consensus_rolling — A股滚动一致预测全表

> 导航: [[raw/wind/README|← Wind]] · [[raw/wind/FIELD_INDEX|字段索引]]
> 下游 matrix: [[matrix/wind_cn_eq_stock_consensus_rolling_net_profit_yoy|net_profit_yoy]] · [[matrix/wind_cn_eq_stock_consensus_rolling_net_profit_yoy2|net_profit_yoy2]] · [[matrix/wind_cn_eq_stock_consensus_rolling_est_oper_revenue_yoy|est_oper_revenue_yoy]] · [[matrix/wind_cn_eq_stock_consensus_rolling_est_oper_revenue_yoy2|est_oper_revenue_yoy2]]

## 概述

- **来源**: Wind 金融终端 Oracle 落地库，表 `AShareConsensusRollingData`
- **导出脚本**: `agent/skills/data/wind/scripts/wind_export.py --only consensus_rolling`
- **内容**: A 股滚动一致预测全表，包含滚动类型、净利润、营业收入、EPS、PE/PB/PEG/ROE 等预测字段。
- **主键**: `(wind_code, est_dt, rolling_type)`；导入验证按该主键通过。
- **规模**: 38,441,284 行，20 列，38 个年度文件。

## 目录结构

```text
cn_eq_stock_consensus_rolling/
├── 1990.parquet
├── 1991.parquet
├── ...
├── 2026.parquet
└── 2027.parquet
```

按 `est_dt` 年份分区；1990-1998 与 2026-2027 当前为空或近空分区，保留以对齐远端导出结构。

## 关键字段

| 列名 | Wind 字段 | 类型 | 说明 |
|---|---|---|---|
| wind_code | S_INFO_WINDCODE | string | Wind 代码 |
| est_dt | EST_DT | string/datetime | 一致预测日期 |
| rolling_type | ROLLING_TYPE | string | 滚动类型，如 FY0/FY1/FY2/FY3/FTTM/CAGR/YOY/YOY2 |
| net_profit | NET_PROFIT | float64 | 滚动一致预测净利润 |
| est_oper_revenue | EST_OPER_REVENUE | float64 | 滚动一致预测营业收入 |
| est_eps | EST_EPS | float64 | EPS |
| est_pe | EST_PE | float64 | PE |
| est_peg | EST_PEG | float64 | PEG |
| est_pb | EST_PB | float64 | PB |
| est_roe | EST_ROE | float64 | ROE |
| est_cfps | EST_CFPS | float64 | 每股现金流 |
| est_dps | EST_DPS | float64 | 每股股利 |
| est_bps | EST_BPS | float64 | 每股净资产 |
| est_ebit | EST_EBIT | float64 | EBIT |
| est_ebitda | EST_EBITDA | float64 | EBITDA |
| est_total_profit | EST_TOTAL_PROFIT | float64 | 利润总额 |
| est_oper_profit | EST_OPER_PROFIT | float64 | 营业利润 |
| est_oper_cost | EST_OPER_COST | float64 | 营业成本 |
| benchmark_yr | BENCHMARK_YR | float64 | 基准年度 |
| est_baseshare | EST_BASESHARE | float64 | 基准股本 |

## 使用限制

- raw 层保留 Wind 原始表结构，不在 raw 层筛选 `rolling_type` 或字段。
- legacy 因子消费层按旧脚本选择 `YOY` / `YOY2` 及 `net_profit` / `est_oper_revenue`。
- 旧脚本 Wind FY1 SQL 存在特殊口径：用 `rolling_type='YOY'` 选每月最新日期，但 JOIN 时取 `rolling_type='YOY2'` 的值；复现时以旧代码事实源为准。
