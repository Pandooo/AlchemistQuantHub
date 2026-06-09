---
matrix_schema:
  ann_date_col: infopubldate
  biz_date_col: enddate
  symbol_col: secucode
  form: OTV
  field_roles:
    ann_date: infopubldate
    biz_date: enddate
    symbol: secucode
---

# cn_eq_stock_forecast — A 股业绩预告

> 导航: [[raw/gild/README|← 聚源]] · [[raw/gild/FIELD_INDEX|字段索引]]

聚源 LC_PerformanceForecast (table_id=223) + LC_STIBPerformForecast (科创板), 上市公司对未来报告期业绩的预计情况。

## 1. 数据来源

| 项 | 值 |
|---|---|
| 数据库 | 聚源 JYDB |
| 主表 | LC_PerformanceForecast (table_id=223) + LC_STIBPerformForecast (table_id=2514) |
| 导出脚本 | gild_export.py (key=forecast) |

## 2. 覆盖范围

| 维度 | 范围 |
|---|---|
| 市场 | A 股 (主板+创业板 1998 起; 科创板 2019 起合并) |
| 时间 | 1998-2026 (含少量前瞻到 2030) |
| 频率 | 事件型, 随业绩预告披露 |

## 3. 数据组织形式

OTV + 事件型 — 一行 = 一次披露 x 一个预计对象。按 enddate 年份分区 `{YYYY}.parquet`。
含预计类型 (预增/预亏/预盈/预降等) + 预计对象 (累计利润/收入/EPS 等) + 上下限 + 同比增幅。

## 4. 主键与唯一性

业务主键: `(secucode, enddate, infopubldate, forecastobject)`
注意: `(secucode, enddate, infopubldate)` 不唯一 — 同次披露多对象会撞键。

## 5. 注意事项

1. 按 `forecastobject` 分视图消费: 利润 (10/13/40/43), 收入 (20/23/70/73), EPS (30/33)。
2. 预计幅度有两套: 披露口径 (`egrowthratefloor/ceiling`) 和计算口径 (`egrowratefloorc/ceilc`, 推荐)。
3. 2024 起样本量下降, 是监管放宽强制披露范围, 非数据缺失。
4. STIB 与主表 schema 不对称 (STIB 多 8 列), 跨年 concat 需对齐列。
5. 历史脏数据: 消费时应硬过滤 `secucode.str.match(r'^(00|30|60|68)\d{4}$')`。

## 6. 数据量速览

| 指标 | 值 |
|---|---|
| 列数 | 24-33 (随年份/STIB 合并变化) |
| 总行数 | ~244,639 |
| 覆盖股票数 | ~6,028 |

## 字段定义

主表 `LC_PerformanceForecast` 共 **30 列**, STIB 表 `LC_STIBPerformForecast` 共 **20 列**, 本地按主表 SQL 导出 22 列 + 派生 `exchange` + STIB `t.*` 多带 8~9 列, 合计 32~33 列。下表以**主表 30 列** + STIB 差异 + 本地派生列为骨架。

| 列名(官方) | 列名(本地) | 类型 | 可空 | 中文名 | 备注 | 是否导出 |
|---|---|---|---|---|---|---|
| `ID` | `id` | number(19) | N | ID | 主键 (内部 ID); 主表 SQL 未取, 由 STIB `t.*` 携入 → 主板行 NaN, STIB 行有值 | ✓ (STIB only) |
| `CompanyCode` | `companycode` | number(10) | N | 公司代码 | [注 1] 关联 SecuMain 取交易代码/简称; 主表已 JOIN 替换为 secucode, 此原始列由 STIB `t.*` 携入 → 主板行 NaN | ✓ (STIB only) |
| `InfoPublDate` | `infopubldate` | date | N | 信息发布日期 | PIT 关键字段 — 所有下游消费应基于此切时间 | ✓ |
| `EndDate` | `enddate` | date | N | 业绩预计报告期 | 文件分区键 | ✓ |
| `ForcastType` | `forcasttype` | number(10) | Y | 业绩预计类型 | [注 2] 1-预亏 / 2-不确定 / 3-预盈 / 4-预增 / 5-预平 / 6-经营计划 / 7-减亏 / 8-预降 / 9-减增 / 18-减降 (`CT_SystemConst LB=1158`); 实际观测分布: 预增 / 预亏 / 预降为主 | ✓ |
| — (LB=1158 派生) | `forcast_type_name` | string | Y | 业绩预计类型中文 | 主表 SQL `LEFT JOIN CT_SystemConst LB=1158`; STIB 路径未 JOIN → 本地 fill 兜底 | ✓ (派生) |
| `ResultStatement` | `resultstatement` | varchar2(50) | Y | 业绩预计结果说明 | 短文本: 例如 "归属于上市公司股东的净利润变动-191%至-171%" | ✓ |
| `ForcastContent` | `forcastcontent` | clob | Y | 业绩预计内容描述 | 主表官方 value_rate=0.7%, **主表 SQL 不导出 (CLOB 过大)**; STIB `t.*` 默认携入 → 主板行 NaN, STIB 行 ~95% 有值 | ✓ (STIB only) |
| — (官方分组列) | — | — | N | "具体预计值" 分组锚点 | order_id=8, 官方分组标题, 无字段值 | ✗ |
| `ForecastObject` | `forecastobject` | number(10) | Y | 预计对象 | [注 3] 10-累计利润 / 13-季度利润 / 20-累计收入 / 23-季度收入 / 30-累计 EPS / 33-季度 EPS / 40-累计扣非归母 / 43-季度扣非归母 / 50-累计非经常 / 53-季度非经常 / 60-归母权益 / 70-累计扣除后营收 / 73-季度扣除后营收 (`CT_SystemConst LB=1505`) | ✓ |
| — (LB=1505 派生) | `forecast_object_name` | string | Y | 预计对象中文 | 主表 SQL `LEFT JOIN CT_SystemConst LB=1505`; STIB 路径未 JOIN → 本地 fill 兜底 | ✓ (派生) |
| `EValueFloor` | `evaluefloor` | number(19,4)/(23,8) | Y | 预计对象值起始(元) | [注 4] `ForecastObject IN (50,53,60)` 时使用 (扣非/权益); STIB 表精度 (23,8) 比主表 (19,4) 高 | ✓ |
| `EValueCeiling` | `evalueceiling` | number(19,4)/(23,8) | Y | 预计对象值截止(元) | [注 5] 同上 | ✓ |
| `EGrowthRateFloor` | `egrowthratefloor` | number(23,8) | Y | 预计幅度起始(披露)(%) | [注 6] 公告原文披露值 | ✓ |
| `EGrowRateFloorC` | `egrowratefloorc` | number(23,8) | Y | 预计幅度起始(计算)(%) | [注 7] 公式: `(预计起始 - 上年同期) / |上年同期| * 100`; 覆盖率最高 (77%), 推荐使用 | ✓ |
| `EGrowthRateCeiling` | `egrowthrateceiling` | number(23,8) | Y | 预计幅度截止(披露)(%) | [注 8] 公告原文披露值 | ✓ |
| `EGrowthRateCeilC` | `egrowthrateceilc` | number(23,8) | Y | 预计幅度截止(计算)(%) | [注 9] 公式: `(预计截止 - 上年同期) / |上年同期| * 100` | ✓ |
| `EEarningFloor` | `eearningfloor` | number(19,4) | Y | 预计收入起始(元) | [注 10] `ForecastObject IN (20,23,70,73)` 时使用 | ✓ |
| `EEarningCeiling` | `eearningceiling` | number(19,4) | Y | 预计收入截止(元) | [注 11] 同上 | ✓ |
| `LastEarning` | `lastearning` | number(19,4) | Y | 上年同期收入(元) | [注 12] 同上 | ✓ |
| `EProfitFloor` | `eprofitfloor` | number(19,4) | Y | 预计净利润起始(元) | [注 13] `ForecastObject IN (10,13,40,43)` 时使用; 本地覆盖率最高 (53.7%) | ✓ |
| `EProfitCeiling` | `eprofitceiling` | number(19,4) | Y | 预计净利润截止(元) | [注 14] 同上 | ✓ |
| `LastProfit` | `lastprofit` | number(19,4) | Y | 上年同期净利润(元) | [注 15] 同上 | ✓ |
| `EEPSFloor` | `eepsfloor` | number(23,8) | Y | 预计每股收益起始(元) | [注 16] `ForecastObject IN (30,33)` 时使用 | ✓ |
| `EEPSCeiling` | `eepsceiling` | number(23,8) | Y | 预计每股收益截止(元) | [注 17] 同上 | ✓ |
| `LastEPS` | `lasteps` | number(23,8) | Y | 上年同期基本每股收益(元) | [注 18] 同上 | ✓ |
| `InsertTime` | `inserttime` | date | Y | 发布时间 | 源端插入时间; 主表 SQL 未取, 由 STIB `t.*` 携入 → 主板行 NaT | ✓ (STIB only) |
| `XGRQ` | — | date | N | 更新时间 | 源端行更新时间; 主表 SQL 未取 | ✗ |
| `JSID` | `jsid` | number(19) | N | JSID | 内部序列; 主表 SQL 未取, 由 STIB `t.*` 携入 → 主板行 NaN | ✓ (STIB only) |
| `AnnouncementTag` | — | number(10) | Y | 公告标签 | [注 19] **官方标注: 废弃字段** (1=15:30 前公告, 2=15:30 后公告); 不导出 | ✗ |
| `ForcastReason` | — | number(10) | Y | 业绩预计原因 | 主表/STIB 均未导出 (官方未给字典) | ✗ |
| `NPYOYConsistentForecast` | — | number(18,4) | Y | 一致预期净利润增幅(%) | [注 20] **官方标注: 废弃字段**; 不导出 | ✗ |

**STIB 表 (LC_STIBPerformForecast) 额外/差异字段**:

| 列名(官方) | 列名(本地) | 类型 | 可空 | 中文名 | 备注 | 是否导出 |
|---|---|---|---|---|---|---|
| `LastSum` | `lastsum` | number(23,8) | Y | 上年同期金额(元) | STIB 独有 — 通用上年同期值字段, 不按 ForecastObject 分桶 (主表则分 lastearning/lastprofit/lasteps 三套); 主板行 NaN | ✓ (STIB only) |
| `AID` | `aid` | number(19) | Y | 公告 ID | STIB 独有; 官方 value_rate=0%, 实测全 NaN | ✓ (STIB only, 实际无值) |
| `UpdateTime` | `updatetime` | date | N | 更新日期 | STIB 独有; 主表对应字段 XGRQ 未导出, 故本地仅 STIB 行有值 | ✓ (STIB only) |
| — (STIB SQL 携) | `secumarket` | float | Y | 证券所属市场 (派生) | 2025+ STIB SQL 显式选 `sm.SecuMarket`; 仅 STIB 行有值 (=83.0), 主板行 NaN; 2024 及之前未携入 | ✓ (2025+) |
| — (主表 SQL 派生) | `exchange` | string | N | 交易所派生 | 主表 SQL `CASE sm.SecuMarket WHEN 83 THEN 'SH' WHEN 90 THEN 'SZ' END`; STIB 路径走 `t.*` 未拼 → 本地 fill `'SH'` 兜底 | ✓ (派生) |

## 备注汇总

| 编号 | 字段 | 内容 |
|---|---|---|
| 注 1 | `CompanyCode` | 公司代码 (CompanyCode): 与"证券主表 (SecuMain)"中的"公司代码 (CompanyCode)"关联, 得到上市公司的交易代码、简称等. |
| 注 2 | `ForcastType` | 业绩预计类型 (ForcastType): 1-预亏, 2-不确定, 3-预盈, 4-预增, 5-预平, 6-经营计划, 7-减亏, 8-预降, 9-减增, 18-减降. 可与系统常量表的 DM 字段关联, 令 LB=1158 AND DM IN(1,2,3,4,5,6,7,8,9,18). 其中"2-预警"对应"2-不确定". |
| 注 3 | `ForecastObject` | 预计对象 (ForecastObject): 与 (CT_SystemConst) 表中的 DM 字段关联, 令 LB=1505, 得到预计对象的具体描述: 10-累计利润, 13-季度利润, 20-累计收入, 23-季度收入, 30-累计每股收益, 33-季度每股收益, 40-累计扣除非经常性损益后归属母公司净利润, 43-季度扣除非经常性损益后归属母公司净利润, 50-累计非经常性损益, 53-季度非经常性损益, 60-归母股东权益, 70-累计扣除后营业收入, 73-季度扣除后营业收入. |
| 注 4 | `EValueFloor` | 预计对象值起始(元) (EValueFloor): 为预计对象 (ForecastObject) IN (50,53,60) 时, 预计指标的公告原始披露起始值. |
| 注 5 | `EValueCeiling` | 预计对象值截止(元) (EValueCeiling): 为预计对象 (ForecastObject) IN (50,53,60) 时, 预计指标的公告原始披露截止值. |
| 注 6 | `EGrowthRateFloor` | 预计幅度起始(披露)(%): 为公告原始披露数据. |
| 注 7 | `EGrowRateFloorC` | 预计幅度起始(计算)(%) (EGrowRateFloorC): 依据披露预计值做计算, 计算公式: 预计幅度起始(计算)(%) = (预计起始 - 上年同期值) / \|上年同期值\| * 100. |
| 注 8 | `EGrowthRateCeiling` | 预计幅度截止(披露)(%): 为公告原始披露数据. |
| 注 9 | `EGrowthRateCeilC` | 预计幅度截止(计算)(%) (EGrowthRateCeilC): 依据披露预计值做计算, 计算公式: 预计幅度截止(计算)(%) = (预计截止 - 上年同期值) / \|上年同期值\| * 100. |
| 注 10 | `EEarningFloor` | 预计收入起始(元) (EEarningFloor): 展示收入类指标, 即预计对象 (ForecastObject) IN (20,23,70,73) 的预计起始值. |
| 注 11 | `EEarningCeiling` | 预计收入截止(元) (EEarningCeiling): 展示收入类指标, 即预计对象 (ForecastObject) IN (20,23,70,73) 的预计截止值. |
| 注 12 | `LastEarning` | 上年同期收入(元) (LastEarning): 展示收入类指标, 即预计对象 (ForecastObject) IN (20,23,70,73) 的上年同期值. |
| 注 13 | `EProfitFloor` | 预计净利润起始(元) (EProfitFloor): 展示利润类指标, 即预计对象 (ForecastObject) IN (10,13,40,43) 的预计起始值. |
| 注 14 | `EProfitCeiling` | 预计净利润截止(元) (EProfitCeiling): 展示利润类指标, 即预计对象 (ForecastObject) IN (10,13,40,43) 的预计截止值. |
| 注 15 | `LastProfit` | 上年同期净利润(元) (LastProfit): 展示利润类指标, 即预计对象 (ForecastObject) IN (10,13,40,43) 的上年同期值. |
| 注 16 | `EEPSFloor` | 预计每股收益起始(元) (EEPSFloor): 展示每股收益类指标, 即预计对象 (ForecastObject) IN (30,33) 的预计起始值. |
| 注 17 | `EEPSCeiling` | 预计每股收益截止(元) (EEPSCeiling): 展示每股收益类指标, 即预计对象 (ForecastObject) IN (30,33) 的预计截止值. |
| 注 18 | `LastEPS` | 上年同期基本每股收益(元) (LastEPS): 展示每股收益类指标, 即预计对象 (ForecastObject) IN (30,33) 的上年同期值. |
| 注 19 | `AnnouncementTag` | 本字段为**废弃字段**, 公告标签 (AnnouncementTag): 1-15:30 前公告, 2-15:30 后公告. |
| 注 20 | `NPYOYConsistentForecast` | 本字段为**废弃字段**, 一致预期净利润增幅 (NPYOYConsistentForecast) = (预测净利润平均值(t 年) / 最近年度财报披露的归属母公司净利润 - 1) * 100%. |
