---
matrix_schema:
  ann_date_col: infopubldate
  biz_date_col: enddate
  symbol_col: reportarea
  form: OTV
  field_roles:
    ann_date: infopubldate
    biz_date: enddate
    symbol: reportarea
---

# cn_macro_gdp — 国内生产总值 (GDP)

> 导航: [[raw/gild/README|← 聚源]] · [[raw/gild/FIELD_INDEX|字段索引]]

中国 GDP 全口径数据 (1952 至今): GDP 总值/分产业 (一/二/三产+工业)/同比增速/人均 GDP。全国口径 (ReportArea=1), 不含省市分项。

## 1. 数据来源

| 项 | 值 |
|---|---|
| 数据库 | 聚源 JYDB |
| 主表 | `ED_GrossDomesticProduct` (table_id=576) |
| 导出脚本 | gild_export.py (key=macro_gdp) |

## 2. 覆盖范围

| 维度 | 范围 |
|---|---|
| 地区 | 全国 (ReportArea=1) |
| 时间 | 1952-12-31 ~ 2026-03-31 |
| 频率 | 季度 / 年度 (reportperiod: 3=期末累计, 9=年度) |

## 3. 数据组织形式

**OTV 时序快照** — 主键 `(enddate, reportperiod, adjustmark)`, 16 个指标列 (GDP 总值/分产业/同比/人均)。非面板 (全国口径, province 全 NULL)。

## 4. 主键与唯一性

业务主键: `(enddate, reportperiod, adjustmark)` — 无重复。

## 5. 注意事项

1. 金额列单位为**百万元** (非亿元), 同比增速单位为 %
2. 人均 GDP 单位为元/人
3. 未导出收入法/支出法分解 (消费/投资/净出口), 需扩展 SQL
4. 未导出建筑业 GDP, 第二产业明细仅工业
5. 早期 (1952-1978) `infopubldate` 多为 NaT, PIT 处理需特殊考虑
6. 全国口径, 不含省市级 GDP

## 6. 数据量速览

| 指标 | 值 |
|---|---|
| 行数 | 306 |
| 列数 | 16 |
