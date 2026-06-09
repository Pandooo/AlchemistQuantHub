---
matrix_schema:
  ann_date_col: enddate
  biz_date_col: enddate
  symbol_col: varietyinnercode
  form: OTV
  field_roles:
    ann_date: enddate
    biz_date: enddate
    symbol: varietyinnercode
---

# cn_fut_wr_stat — 期货仓单统计 (按品种)

> 导航: [[raw/gild/README|← 聚源]] · [[raw/gild/FIELD_INDEX|字段索引]]

国内商品期货交易所按品种维度的日度仓单数据 (注册/注销/有效预报) + 上期所/能源中心周度库存, 全量单文件.

## 1. 数据来源

| 项 | 值 |
|---|---|
| 数据库 | 聚源 JYDB |
| 主表 | Fut_WRStatByOption (table_id=960) |
| 导出脚本 | gild_export.py (key=fut_wr_stat) |

## 2. 覆盖范围

| 维度 | 范围 |
|---|---|
| 市场 | SHFE/INE/DCE/CZCE/GFEX 五大交易所 |
| 时间 | enddate 2005-04 ~ 2026-05 |
| 频率 | 日度 (reportperiod=5) + 周度 (reportperiod=6) 混合 |

## 3. 数据组织形式

**OTV (Object x Time x Value)** — Object=品种 (optioncode), Time=enddate. 同一品种同一日可能同时存在日度+周度两条记录, reportperiod 必须参与去重.

## 4. 主键与唯一性

业务主键: `(optioncode, enddate, reportperiod)` — 品种 x 截止日期 x 统计期间.

## 5. 注意事项

1. 库存类字段 (stockprior/stockcurrent/availablestock*) >93% 为 NULL, 仅上期所+能源中心周度有值
2. reportperiod 必须参与去重, 同一 (品种,日期) 可同时存在日度+周度
3. wrqprediction (有效预报) 70.5% 为 NULL, 非所有品种都发布
4. 广期所 (ExchangeCode=17) 实际存在但官方字典注 1 未列举
5. 周度记录主要来自上期所 (12,675) + 能源中心 (1,296)

## 6. 数据量速览

| 指标 | 值 |
|---|---|
| 行数 | 216,968 |
| 列数 | 19 |
| 日度行数 | 201,679 |
| 周度行数 | 15,289 |
| 文件大小 | ~1.6 MB |

## 5. 字段定义

> 列名(本地) 为 Oracle SQLAlchemy 拉取后全部小写; 字典官方拼写见"列名(官方)"。

| 列名(官方) | 列名(本地) | 类型 | 可空 | 中文名 | 备注 | 是否导出 |
|---|---|---|---|---|---|---|
| ID | — | number(19) | 否 | 行 ID | 内部主键 | ✗ |
| VarietyInnerCode | varietyinnercode | number(10) | 是 | 品种内部编码 | — | ✓ |
| EndDate | enddate | date | 否 | 截止日期 | — | ✓ |
| ExchangeCode | exchangecode | number(10) | 否 | 交易所代码 | [注1] | ✓ |
| (派生) | exchange_name | varchar | — | 交易所名称 | `CT_SystemConst LB=1324` 解码; 官方字典无此列 | ✓ |
| ReportPeriod | reportperiod | number(10) | 否 | 数据统计期间 | [注2] | ✓ |
| (派生) | report_period_name | varchar | — | 统计期间名称 | `CT_SystemConst LB=1074` 解码; 官方字典无此列 | ✓ |
| OptionCode | optioncode | number(10) | 否 | 品种代码 | [注3] | ✓ |
| OptionName | optionname | varchar2(20) | 是 | 品种名称 | 例: 铜 / 铝 / 黄金 | ✓ |
| —(分节标题"仓单数据") | — | — | — | — | 字典分隔行, 无字段 | ✗ |
| UnitCode | unitcode | number(10) | 是 | 单位代码 | [注4] | ✓ |
| UnitName | unitname | varchar2(20) | 是 | 单位名称 | 例: 吨 / 千克 / 手 / 张 / 桶 | ✓ |
| WRQPrior | wrqprior | number(18,4) | 是 | 上期仓单量 | value_rate≈99.96% | ✓ |
| WRQIncrease | wrqincrease | number(18,4) | 是 | 仓单增加量 | — | ✓ |
| WRQWriteOff | wrqwriteoff | number(18,4) | 是 | 仓单注销量 | — | ✓ |
| WRQCurrent | wrqcurrent | number(18,4) | 是 | 本期仓单量 | — | ✓ |
| WRQPrediction | wrqprediction | number(18,4) | 是 | 有效预报量 | 字典 value_rate≈29.45% (本地 NULL≈70.5%) | ✓ |
| —(分节标题"库存数据") | — | — | — | — | 字典分隔行, 无字段 | ✗ |
| StockPrior | stockprior | number(18,4) | 是 | 上期库存小计 | 仅上期所/能源中心周度有值 (本地 NULL≈94.3%) | ✓ |
| StockCurrent | stockcurrent | number(18,4) | 是 | 本期库存小计 | 同上 | ✓ |
| AvailableStockPrior | availablestockprior | number(18,4) | 是 | 上期可用库容量 | 仅上期所/能源中心周度有值 (本地 NULL≈93.6%) | ✓ |
| AvailableStockCurrent | availablestockcurrent | number(18,4) | 是 | 本期可用库容量 | 同上 | ✓ |
| UpdateTime | — | date | 否 | 更新时间 | 维护字段, 未导出 | ✗ |
| JSID | — | number(19) | 否 | JSID | 内部维护 | ✗ |

**官方列 22 个; 本地导出 17 列业务字段 + 2 列派生解码 (`exchange_name` / `report_period_name`) = 19 列; 官方字典中 5 列 (ID / 分节"仓单数据" / 分节"库存数据" / UpdateTime / JSID) 未导出**。
