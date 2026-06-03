# A股一致预测数据表

Wind 数据库中 A 股卖方一致预测汇总表。按 EST_DT 年份分区（by_year）。

---

## AShareConsensusData — 万得一致预测汇总

- **业务主键**: `S_INFO_WINDCODE, EST_DT, EST_REPORT_DT, CONSEN_DATA_CYCLE_TYP`
- **规模参考**: 80+ 列, ~91万行/年, ~358MB/年
- **分区方式**: by_year（按 EST_DT 年份）

### CONSEN_DATA_CYCLE_TYP 枚举

| 值 | 含义 |
|----|------|
| 263001000 | 30天滚动 |
| 263002000 | 90天滚动 |
| 263003000 | 180天滚动 |
| 263004000 | 大事后180天 |

### 关键指标分组

**EPS 预测**:
- EPS_AVG, EPS_MEDIAN, EPS_DEV, EPS_MAX, EPS_MIN

**营收预测**:
- MAIN_BUS_INC_AVG, MAIN_BUS_INC_MEDIAN, MAIN_BUS_INC_DEV

**净利润预测**:
- NET_PROFIT_AVG, NET_PROFIT_MEDIAN, NET_PROFIT_DEV

**EBIT / EBITDA**:
- EBIT_AVG, EBITDA_AVG

**每股指标**:
- S_EST_AVGCPS (每股现金流), S_EST_AVGDPS (每股股利), S_EST_AVGBPS (每股净资产)

**回报率**:
- S_EST_AVGROA, S_EST_AVGROE

**营业利润**:
- S_EST_AVGOPERATINGPROFIT

**上调/下调/维持计数**:
- *_UPGRADE, *_DOWNGRADE, *_MAINTAIN

**预测机构数**:
- S_EST_EPSINSTNUM, S_EST_MAINBUSINCINSTNUM, S_EST_NETPROFITINSTNUM

### SQL 模板

```sql
SELECT * FROM AShareConsensusData
WHERE SUBSTR(EST_DT, 1, 4) = '{year}'
ORDER BY S_INFO_WINDCODE, EST_DT, EST_REPORT_DT
```

**存储路径**: `.data/raw/wind/cn_eq_stock_consensus/{year}.parquet`

---

## AShareConsensusRollingData — 万得滚动一致预测全表

- **业务主键**: 通常按 `S_INFO_WINDCODE, EST_DT, ROLLING_TYPE` 定位；导入后需以实际重复检查为准
- **用途**: 旧版基础因子池 Wind FY1/FY2 营收/净利润同比预测，旧脚本使用 `ROLLING_TYPE='YOY'` / `'YOY2'` 并按每月 `max(EST_DT)` 取最新值
- **分区方式**: by_year（按 EST_DT 年份）
- **导出策略**: `SELECT *` 全表导出，不只抽取旧因子当前用到的 `NET_PROFIT` / `EST_OPER_REVENUE` 字段，避免信息降维

### SQL 模板

```sql
SELECT * FROM AShareConsensusRollingData
WHERE SUBSTR(EST_DT, 1, 4) = '{year}'
ORDER BY S_INFO_WINDCODE, EST_DT, ROLLING_TYPE
```

**存储路径**: `.data/raw/wind/cn_eq_stock_consensus_rolling/{year}.parquet`
