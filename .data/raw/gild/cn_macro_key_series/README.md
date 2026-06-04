---
matrix_schema:
  ann_date_col: pub_date
  biz_date_col: end_date
  ann_date_fallback_col: end_date
  visibility_semantics: pub_date_primary_end_date_delay_fallback
  symbol_col: indicator_code
  form: OTV
  field_roles:
    ann_date: pub_date
    biz_date: end_date
    symbol: indicator_code
---

# cn_macro_key_series — 关键宏观指标时序快照

> 导航: [[raw/gild/README|← 聚源]] · [[raw/gild/FIELD_INDEX|字段索引]]

策略所需核心宏观快照: GDP 累计同比 + CPI 同比 + 工业增加值 (3 套口径), 共 5 个精选指标堆叠到单一 parquet。与 `cn_macro_data/` 同源同 schema。

## 1. 数据来源

| 项 | 值 |
|---|---|
| 数据库 | 聚源 JYDB (产品 13 新版宏观库) |
| 主表 | `C_ED_MacroIndicatorData` (table_id=1017) + `C_ED_IndicatorMain` (table_id=1042) |
| 导出脚本 | gild_export.py (key=macro_key_series) |

## 2. 覆盖范围

| 指标 | 时间 | 频率 |
|---|---|---|
| GDP(不变价):累计同比:季 | 1953~ | 季度 |
| 规模以上工业增加值:实际累计同比:月 | 1998~ | 月度 |
| 规模以上工业增加值(1-2月填充):当期同比:月 | 1990~ | 月度 |
| 规模以上工业增加值:累计同比:月 | 1990~ | 月度 |
| CPI(上年同月=100):月 | 1987~ | 月度 |

## 3. 数据组织形式

**OTV** — indicator_code × end_date × data_value。5 个指标堆叠在单一 parquet 内, 通过 `indicator_code` 区分。

## 4. 主键与唯一性

业务主键: `(indicator_code, end_date)`

## 5. 注意事项

1. `ann_date` 以 `pub_date` 为主；`pub_date` 早期缺失明显 (CPI 51% NaT, GDP 22% NaT), 自动构建时必须显式派生可见日 fallback (如 `end_date` + 业务延迟), 不能直接把 `end_date` 当公告日
2. `biz_date` 为 `end_date` (数据归属期)；存在 `pub_date` 与 `end_date` 极端倒挂 (历史回填行, lag 数千日), PIT 严格场景需识别
3. `power_number` 全为 0, 数据已按聚源标准单位呈现 (同比%/指数)
4. 指标 110000261 的 1 月值为 1-2 月累计填充, 非真实当月
5. 新增指标需修改 SQL 的 `IndicatorCode IN (...)` 列表后重跑

## 6. 数据量速览

| 指标 | 值 |
|---|---|
| 行数 | 1,734 |
| 列数 | 6 |
| 指标数 | 5 |

## 6. 字段表 — `all.parquet`

> 来源 SQL: `SELECT d.IndicatorCode, m.IndicatorName, d.EndDate, d.InfoPublDate, d.DataValue, d.PowerNumber FROM C_ED_MacroIndicatorData d JOIN C_ED_IndicatorMain m ON d.IndicatorCode = m.IndicatorCode WHERE d.IndicatorCode IN (110002855, 110000002, 110000261, 110000262, 110000239) ORDER BY d.IndicatorCode, d.EndDate`

`C_ED_MacroIndicatorData` 字段 (官方 8 列):

| 列名(官方) | 列名(本地) | 类型 | 可空 | 中文名 | 备注 | 是否导出 |
|---|---|---|---|---|---|---|
| `d.ID` | — | number(19) | 否 | ID | 聚源内部行主键, 不导出 | 否 |
| `d.IndicatorCode` | `indicator_code` | number(10) | 否 | 指标代码 | [注1] 关联 `C_ED_IndicatorMain.IndicatorCode` 取元信息 | 是 |
| `d.InfoPublDate` | `pub_date` | date | 是 | 信息发布日期 | value_rate≈80.59% (字典); 本目录 NaT 集中在历史早期, 见 §10.2 | 是 |
| `d.EndDate` | `end_date` | date | 是 | 截止日期 | 数据归属期 (月末/季末) | 是 |
| `d.DataValue` | `data_value` | number(28,6) | 是 | 指标数据 | 实际数值, 需结合 PowerNumber 还原量纲 | 是 |
| `d.PowerNumber` | `power_number` | number(5) | 是 | 量纲系数 | [注2] 10 的幂次, 本目录全为 0 (按聚源标准单位呈现) | 是 |
| `d.UpdateTime` | — | date | 否 | 更新时间 | 聚源内部更新戳, 不导出 | 否 |
| `d.JSID` | — | number(19) | 否 | JSID | 聚源内部 ID, 不导出 | 否 |

`C_ED_IndicatorMain` 字段 (JOIN 取一列, 官方 19 列):

| 列名(官方) | 列名(本地) | 类型 | 可空 | 中文名 | 备注 | 是否导出 |
|---|---|---|---|---|---|---|
| `m.IndicatorName` | `indicator_name` | varchar2(300) | 是 | 指标名称 | JOIN 取出, 与 `indicator_code` 一一映射 | 是 |
| `m.IndicatorCode` | — | number(10) | 否 | 指标代码 | JOIN key, 已通过 `d.IndicatorCode` 落字段 | 否 |
| `m.ID` / `m.InfoSourceCode` / `m.InfoSource` / `m.PowerNumber` / `m.IndiDimension` / `m.IndiCategory` / `m.IndiState` / `m.BeginDate` / `m.EndDate` / `m.UnitCode` / `m.UnitCodeReport` / `m.DisclosureFrequency` / `m.DataTable` / `m.IndiRemark` / `m.UpdateTime` / `m.JSID` / `m.InsertTime` | — | — | — | 完整指标元数据 | [注3]~[注10] 各维度释义请查 `cn_macro_indicators/` 或本节末"备注捕获" | 否 |

**对齐统计**: 两源表官方合计 27 列 (8 + 19), 本地导出 6 列, 未导出 21 列均为聚源内部元字段或维度信息
(后者完整副本在 `cn_macro_indicators/`)。
