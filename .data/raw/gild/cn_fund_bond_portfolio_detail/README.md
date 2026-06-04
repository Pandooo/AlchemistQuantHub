---
matrix_schema:
  ann_date_col: infopubldate
  biz_date_col: reportdate
  symbol_col: fund_code
  form: OOTV
  object1_col: fund_code
  object2_col: bond_code
  indicator_col: if_convertible
  snapshot_date_col: reportdate
  value_col: ratio_in_nv
  state_semantics: topn_disclosed_portfolio_snapshot
  missing_semantics: absence_unknown_not_zero
  field_roles:
    ann_date: infopubldate
    biz_date: reportdate
    symbol: fund_code
    object1: fund_code
    object2: bond_code
    indicator: if_convertible
    value: ratio_in_nv
    snapshot_date: reportdate
---

# cn_fund_bond_portfolio_detail — 公募基金债券组合明细 (重仓)

> 导航: [[raw/gild/README|← 聚源]] · [[raw/gild/FIELD_INDEX|字段索引]]

基金各报告期重仓债券明细 (重仓债券/转股期可转债/ABS), 含 infopubldate 支持 PIT, 按年分区+增量缓冲.

## 1. 数据来源

| 项 | 值 |
|---|---|
| 数据库 | 聚源 JYDB |
| 主表 | MF_BondPortifolioDetail (table_id=480) |
| 导出脚本 | gild_export.py (key=fund_bond_portfolio_detail) |

## 2. 覆盖范围

| 维度 | 范围 |
|---|---|
| 市场 | A 股公募基金 x 全市场债券 (国债/政金债/信用债/可转债/ABS) |
| 时间 | reportdate 2002-12 ~ 2026-04; infopubldate 2003-01 ~ 2026-04 |
| 频率 | 季度 (Q1/Q3 仅前10大; Q2/Q4 较全) |

## 3. 数据组织形式

**OOTV (Object x Object x Time x Value)** — 基金 x 债券 x 报告期. if_convertible 分三档 (0=重仓/1=转股期可转债/2=ABS), 各自独立排序 serialnumber.

## 4. 主键与唯一性

业务主键: `(fund_code, reportdate, serialnumber, if_convertible)` — 四元组无重复.

## 5. 注意事项

1. 仅重仓 N 名, 非全量债券持仓; 与 cn_fund_asset_allocation 债券占比有 5-10% 缺口
2. if_convertible 三档可能重复 (同一债券在 =0 和 =1 各出现一次), 不可 sum 全表
3. ratio_in_nv 为小数口径 (0.01=1%), 与 cn_fund_portfolio_detail 百分比口径不一致
4. bond_exchange 历史归类不全: 2024 前 IB 标签覆盖薄, 大量银行间归入 OTHER
5. 早期数据极稀 (2002 仅 10 行), 2006+ 后才有批量披露

## 6. 数据量速览

| 指标 | 值 |
|---|---|
| 行数 | ~1,937,001 |
| 列数 | 12 |
| 年文件总行数 | 1,871,054 |
| 2024 年行数 | 306,800 |

## 5. 字段表 (官方主表 14 列, 本地导出 12 列, 含 SQL JOIN 注入 5 列 + 主表 7 列)

> 列名(本地): parquet 列实际名 (Oracle → pandas 后小写化, JOIN 派生列自定义命名).
> 备注列 `[注N]` 对应 §9 备注集; `[注α]` 为 gild_export 通过 JOIN 注入的衍生列.
> 主表 `MF_BondPortifolioDetail` 共 14 列 (含 ID/InsertTime/XGRQ/JSID 等元字段).

| 列名(官方) | 列名(本地) | 类型 | 可空 | 中文名 | 备注 | 是否导出 |
|---|---|---|---|---|---|---|
| `SecuCode` | `fund_code` | object (large_string) | 否 | 基金代码 | [注α] SQL JOIN `SecuMain fm` 注入 (`fm.SecuCode`), 过滤 `fm.SecuCategory=8` (公募基金); 6 位主代码 | 是 |
| `SecuAbbr` | `fund_abbr` | object (large_string) | 否 | 基金简称 | [注α] SQL JOIN `SecuMain fm` 注入 (`fm.SecuAbbr`) | 是 |
| `ID` | — | number(19) | 否 | ID | 聚源内部行 ID, 未导出 | 否 |
| `InnerCode` | — | number(10) | 否 | 基金内部编码 | [注1] 已通过 JOIN 解析为 `fund_code`, 不再保留原始 InnerCode | 否 |
| `TransCode` | — | number(10) | 是 | 基金转型统一编码 | 未导出; 跨转型对齐需另查 `MF_CodeRelationshipNew` | 否 |
| `InfoPublDate` | `infopubldate` | datetime64[us] | 是 | 信息发布日期 | 本地全量非空 — 严格 PIT 切分的唯一锚, 公告时滞 ≤ T+60 日 (半年报) | 是 |
| `ReportDate` | `reportdate` | datetime64[us] | 否 | 报告期 | 季末 (3/6/9/12 月末) 为主; 含 < 0.2% 非季末 (上市公告 / 转型 / 清算) | 是 |
| `SerialNumber` | `serialnumber` | int64 | 否 | 序号 | 持仓排名; 同一 `(fund_code, reportdate)` 内, 按 `if_convertible` 分类各自从 1 排起 | 是 |
| `BondCode` | `bond_code` | object (large_string) | 是 | 债券内部代码 (官方) → 债券交易代码 (本地) | [注2] 官方为 InnerCode (number); 本地 SQL `JOIN SecuMain bnd ON bpd.BondCode = bnd.InnerCode` 取 `bnd.SecuCode` 落盘 | 是 |
| — | `bond_abbr` | object (large_string) | 是 | 债券简称 | [注α] SQL JOIN `SecuMain bnd` 注入 (`bnd.SecuAbbr`) | 是 |
| — | `bond_exchange` | object (large_string) | 是 | 债券交易市场 | [注α] SQL `CASE bnd.SecuMarket` 派生 — 83→SH / 90→SZ / 87,89→IB / 其他→OTHER (含历史银行间) | 是 |
| `HoldVolume` | `shares_holding` | float64 | 是 | 持有数量(张) | 整张数 (含面值 100/张, 单位 "张"); 官方覆盖率 99.57% | 是 |
| `MarketValue` | `market_value` | float64 | 是 | 市值(元) | 报告期末持仓市值; 官方覆盖率 100% | 是 |
| `RatioInNV` | `ratio_in_nv` | float64 | 是 | 占资产净值比例 | 小数口径 (0.01 = 1%); **注意与 `cn_fund_portfolio_detail` 百分比口径区别**; 官方覆盖率 100% | 是 |
| `IfInConvertibleTerm` | `if_convertible` | int64 | 否 | 是否转股期可转债或 ABS | [注3] 0=重仓债券 / 1=转股期可转债 / 2=ABS; 三档枚举, 同一基金报告期内各自独立排序 SerialNumber | 是 |
| `InsertTime` | — | date | 是 | 插入时间 | 未导出 (聚源入库时间) | 否 |
| `XGRQ` | — | date | 否 | 更新日期 | 未导出 (聚源更新时间) | 否 |
| `JSID` | — | number(19) | 否 | JSID | 未导出 (聚源内部主键) | 否 |

**字段覆盖审计**:
- 官方主表 14 列 → 本地导出主表 7 列 (`InfoPublDate / ReportDate / SerialNumber / BondCode / HoldVolume / MarketValue / RatioInNV / IfInConvertibleTerm`, 含 InnerCode 解析后丢弃, 故 main 表实导 7 列)
- 通过 JOIN `SecuMain × 2` 注入 5 列 (`fund_code / fund_abbr / bond_abbr / bond_exchange`; `bond_code` 也是 JOIN 解析后的 SecuCode)
- 本地共 12 列
- 未导出: `ID`, `InnerCode` (已解析), `TransCode`, `InsertTime`, `XGRQ`, `JSID` — 其中 `TransCode` 缺失影响转型基金跨期对齐 (见 §7)

## 已知限制

- [matrix-build 注意 2026-05-29] raw 是基金 x 债券 x 报告期的 OOTV 持仓披露。转 matrix 时必须保留基金/债券/分类维度；未披露债券不能被旧持仓 ffill。
