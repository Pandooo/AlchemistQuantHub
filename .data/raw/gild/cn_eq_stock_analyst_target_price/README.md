---
matrix_schema:
  ann_date_col: caldate
  biz_date_col: enddate
  symbol_col: secucode
  form: OTV
  field_roles:
    ann_date: caldate
    biz_date: enddate
    symbol: secucode
---

# cn_eq_stock_analyst_target_price — A 股个股一致目标价 (90 日滚动)

> 导航: [[raw/gild/README|← 聚源]] · [[raw/gild/FIELD_INDEX|字段索引]]

聚源 C_EX_TargetPrice (table_id=1081), 各研究机构对个股目标价格的统计 (原始 + 除权后两套口径)。

## 1. 数据来源

| 项 | 值 |
|---|---|
| 数据库 | 聚源 JYDB |
| 主表 | C_EX_TargetPrice (table_id=1081) |
| 导出脚本 | gild_export.py (key=analyst_target_price), 固定 StatisPeriod=90 + StatisType='d' |

## 2. 覆盖范围

| 维度 | 范围 |
|---|---|
| 市场 | A 股 (SH/SZ, 含科创板, 不含北交所) |
| 时间 | 2006-2026 |
| 频率 | 日频 (含非交易日), 90 日滚动窗口 |

## 3. 数据组织形式

OTV — 每股票每自然日 1 行。按 enddate 年份分区 `{YYYY}.parquet`。
两套并列口径: 原始目标价 (targetpriceavg/max/min/median/sd) + 除权后目标价 (extarpriavg/max/min/median/sd)。
覆盖广度: ntargetprice (条数) / norgtargetprice (机构数) / nresearcher (研究员数)。

## 5. 主键与唯一性

业务主键: `(secucode, enddate)` — 已固定 statisperiod=90 + statistype='d'。

## 6. 注意事项

1. 本地仅 90 日窗口, 需要其他窗口须扩展 SQL 重拉。
2. 跨除权日比较应用除权后 `extarpri*` 系列, 原始 `targetprice*` 不复权。
3. `targetpricesd`/`extarprisd` 缺失率 ~38% (单条目标价时无法算 SD)。
4. `CalDate` 一般比 `EndDate` 晚 1 日, 复盘时按 CalDate 防 look-ahead。
5. 部分个股阶段性无卖方覆盖, 表现为分区内无该 secucode 行 (非 NaN)。

## 7. 数据量速览

| 指标 | 值 |
|---|---|
| 列数 | 21 (官方 20 + 派生 exchange) |
| 有效数据起始 | 2005 (2006-04 起密集) |
| 1990-2004 | 空 schema 占位 |

## 字段定义

官方 26 列, 本地 SQL 导出 21 列 (剔除 ID / InnerCode / SecuAbbr / UpdateTime / JSID / InsertTime 6 列纯运维列, 补 1 列派生 `exchange`).
本地列名统一 lowercase (匹配 pandas / parquet 习惯).

| 列名(官方) | 列名(本地) | 类型 | 可空 | 中文名 | 备注 | 是否导出 |
|---|---|---|---|---|---|---|
| ID | — | number(19) | Y | ID | 物理主键, 业务无关 | 否 |
| EndDate | enddate | date | N | 截止日期 | [注1] 截止日期 (EndDate): 小于当前日期的任意自然日; 每日计算一次. | 是 |
| InnerCode | — | number(10) | N | 证券代码 (内码) | [注2] 与"证券主表(SecuMain)"中的"证券内部编码(InnerCode)"关联, 得到证券的交易代码、简称等. | 否 (join 后丢弃) |
| StatisPeriod | statisperiod | number(10) | N | 统计周期时间间隔 | 本地固定取 `90` (90 日窗) | 是 |
| StatisType | statistype | varchar2(2) | N | 统计周期类型 | [注3] 统计周期 (StatisType): d-日, m-月, y-年; 暂仅支持统计周期为 d, 且间隔为 30、60、90、180 的查询维度. 本地固定取 `d`. | 是 |
| SecuCode | secucode | varchar2(10) | Y | 证券代码 | 来自 SecuMain.SecuCode (6 位 A 股代码) | 是 (经 SecuMain join) |
| SecuAbbr | — | varchar2(20) | Y | 证券简称 | 简称非主键, 由前端按需取 | 否 |
| TargetPriceAvg | targetpriceavg | number(18,4) | Y | 平均目标价(元) | 原始 (未除权) | 是 |
| ExTarPriAvg | extarpriavg | number(18,4) | Y | 平均目标价(除权后)(元) | 除权后 | 是 |
| TargetPriceMax | targetpricemax | number(18,4) | Y | 最高目标价(元) | — | 是 |
| ExTarPriMax | extarprimax | number(18,4) | Y | 最高目标价(除权后)(元) | — | 是 |
| TargetPriceMin | targetpricemin | number(18,4) | Y | 最低目标价(元) | — | 是 |
| ExTarPriMin | extarprimin | number(18,4) | Y | 最低目标价(除权后)(元) | — | 是 |
| TargetPriceMedian | targetpricemedian | number(18,4) | Y | 中位数目标价(元) | — | 是 |
| ExTarPriMedian | extarprimedian | number(18,4) | Y | 中位数目标价(除权后)(元) | — | 是 |
| TargetPriceSD | targetpricesd | number(18,4) | Y | 目标价标准差 | value_rate 62.19% (单条目标价时不可算 SD, 故 NA) | 是 |
| ExTarPriSD | extarprisd | number(18,4) | Y | 目标价标准差(除权后) | value_rate 62.19% | 是 |
| NTargetPrice | ntargetprice | number(10) | Y | 目标价次数 | 90 日内目标价条数 | 是 |
| NOrgTargetPrice | norgtargetprice | number(10) | Y | 目标价机构数 | 涉及不同研究所机构数 | 是 |
| NResearcher | nresearcher | number(10) | Y | 目标价研究员数 | value_rate 91.95% (早期研究员未必登记) | 是 |
| RemovetheMaxandMin | removethemaxandmin | number(18,4) | Y | 去除最高最低平均目标价(元) | 极值剔除后均值, 非"条数" (旧 README 错注); 单条时退化为 NaN | 是 |
| ExReMaxandMin | exremaxandmin | number(18,4) | Y | 去除最高最低平均目标价(除权后)(元) | 同上, 除权后版本 | 是 |
| CalDate | caldate | date | N | 计算日期 | 聚源在 CalDate 当天对 EndDate 窗口做的快照, 通常 CalDate ≈ EndDate+1 | 是 |
| UpdateTime | — | date | Y | 修改时间 | 数据库行级更新戳 | 否 |
| JSID | — | number(19) | Y | JSID | 聚源内部 ID | 否 |
| InsertTime | — | date | Y | 发布时间 | 入库时间戳 | 否 |

额外派生列:
| 列名(本地) | 类型 | 中文名 | 备注 |
|---|---|---|---|
| `exchange` | str | 交易所 | 由 SecuMain.SecuMarket 映射: 83→SH (含主板/科创板/北证除外), 90→SZ (含主板/创业板). 本地实测仅见 SH/SZ. |

## 备注汇总

- **[注1] EndDate**: 小于当前日期的任意自然日; 每日计算一次. → 非交易日也会出现.
- **[注2] InnerCode**: 关联 SecuMain.InnerCode 取 SecuCode/SecuAbbr.
- **[注3] StatisType**: d-日 / m-月 / y-年; 实际仅 d 模式且间隔 30/60/90/180. 本地仅落 d+90.
