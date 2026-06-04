---
matrix_schema:
  ann_date_col: infopubldate
  biz_date_col: infopubldate
  symbol_col: secucode
  form: OOTV
  object1_col: secucode
  object2_col: standard
  start_date_col: infopubldate
  end_date_col: canceldate
  indicator_col: industry
  visibility_semantics: effective_date_assumed_no_separate_announcement_date
  state_semantics: interval_classification_state
  missing_semantics: explicit_no_classification_after_state_expand
  field_roles:
    ann_date: infopubldate
    biz_date: infopubldate
    symbol: secucode
    object1: secucode
    object2: standard
    indicator: industry
    start_date: infopubldate
    end_date: canceldate
---

# cn_eq_stock_industry — 公司行业划分历史

> 导航: [[raw/gild/README|← 聚源]] · [[raw/gild/FIELD_INDEX|字段索引]]
> 下游 matrix: [[matrix/gild_cn_eq_stock_industry_sw1_firstindustrycode|sw1_firstindustrycode]]

A 股上市公司在多家行业划分体系 (证监会 / 中信 / 申万 / GICS / 国证 / 中证 / 聚源 / AMAC 等) 下的所属行业历史快照. 同一只股票在不同 Standard 下有多条记录, 通过 IfPerformed 区分当前生效 (1) 与历史 (2). 来源聚源 LC_ExgIndustry + LC_STIBExgIndustry (科创板补拉合并).

## 时间语义

- `ann_date`: `infopubldate`。raw 未导出独立公告/发布日期, 当前以区间生效日近似可见日。
- `biz_date`: `infopubldate`。该字段同时表示状态区间起点；区间终点为 `canceldate`。
- 下游 matrix metadata 必须保留 `visibility_semantics=effective_date_assumed_no_separate_announcement_date`; 如未来补到真实公告日, 需要重建对应 matrix。

## 1. 数据来源

| 项    | 值                                                                                            |
| ---- | -------------------------------------------------------------------------------------------- |
| 数据库  | 聚源 JYDB                                                                                      |
| 主表   | LC_ExgIndustry (table_id=292) + LC_STIBExgIndustry (科创板)                                     |
| 辅表   | LC_ExgIndChange (申万 2021 版变更追溯, Standard=41)                                                 |
| 导出脚本 | gild_export.py (key=industry_class + industry_change) + gild_starboard_backfill.py (STIB 补拉) |

## 2. 覆盖范围

| 维度 | 范围 |
|---|---|
| 市场 | 沪深 A 股全市场 (含科创板), SecuCategory=1, SecuMarket IN (83, 90) |
| 时间 | infopubldate 1984-05-09 ~ 2026-05-11 (含历史回溯入库) |
| 频率 | 日更新, 含 26 套行业分类标准 (10 套活跃) |

## 3. 数据组织形式

OOTV (Object1 x Object2 x Time -> Value) — Object1=个股 (secucode), Object2=行业划分标准 (standard), Time=infopubldate (生效起点), Value=行业归属 (industry 编码 + 一/二/三/四级 code/name). 消费时必须先按 standard 过滤.

## 4. 目录结构

    cn_eq_stock_industry/
    ├── classification.parquet   # 行业划分全量 (124,602 行 x 18 列)
    ├── change.parquet           # 申万 2021 版变更追溯 (9,752 行 x 18 列)
    └── README.md

## 5. 主键与唯一性

业务主键: `(secucode, standard, infopubldate)`

classification.parquet 124,602 行 100% 唯一. change.parquet 与 classification.parquet 在 standard 维度互不重叠 (后者不含 41), 直接 concat 无冲突.

## 6. 注意事项

1. Standard=41 申万 2021 版不在 classification.parquet, 必须读 change.parquet
2. 多级行业层级不齐: 一/二/三/四级 value_rate 100/90/67/51, 不同 standard 最深层级不同
3. 历史记录 (ifperformed=2) 必须配合 canceldate 才能确定有效区间; 部分早期记录无 canceldate
4. 数据稀疏度跨 standard 差异极大, 部分老标准仅 400-1700 行
5. 科创板已通过 LC_STIBExgIndustry 补拉合并 (8,851 行), 字段差异 IfExecuted <-> IfPerformed
6. 常用活跃标准: 37=中信 2019 / 38=申万新 / 22=证监会 2012 / 40=中证 2021

## 7. 数据量速览

| 指标 | 值 |
|---|---|
| 行数 (classification) | 124,602 |
| 行数 (change) | 9,752 |
| 列数 | 18 |
| 文件大小 | 1.58 MB + 0.21 MB |
| 标准数 | 26 (含 41), 活跃 10 套 |
| 交易所分布 | SZ 74,102 / SH 50,500 |
| ifperformed=1 (当前生效) | 85,033 行 |

## 已知限制

- [matrix-build 注意 2026-05-29] raw 是个股 x 行业标准 x 生效时间的 OOTV 区间/事件归属。转 matrix 必须先按 standard 过滤并生成 event_state_snapshot；无归属股票的显式 NaN 不得被 ffill 覆盖。
