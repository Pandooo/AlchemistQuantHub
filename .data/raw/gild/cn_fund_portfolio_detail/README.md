---
matrix_schema:
  ann_date_col: infopubldate
  biz_date_col: reportdate
  symbol_col: fundcode
  form: OOTV
  object1_col: fundcode
  object2_col: stockcode
  indicator_col: investtype
  snapshot_date_col: reportdate
  value_col: ratioinnv
  state_semantics: disclosed_portfolio_snapshot
  missing_semantics: absence_unknown_not_zero
  field_roles:
    ann_date: infopubldate
    biz_date: reportdate
    symbol: fundcode
    object1: fundcode
    object2: stockcode
    indicator: investtype
    value: ratioinnv
    snapshot_date: reportdate
---

# cn_fund_portfolio_detail — 公募基金股票组合明细 (半年报/年报全持仓)

> 导航: [[raw/gild/README|← 聚源]] · [[raw/gild/FIELD_INDEX|字段索引]]

基金半年报/年报披露的全持仓 A 股明细 (非仅前10), 含 infopubldate 支持严格 PIT, 按年分区.

## 1. 数据来源

| 项 | 值 |
|---|---|
| 数据库 | 聚源 JYDB |
| 主表 | MF_StockPortfolioDetail (table_id=483) |
| 导出脚本 | gild_export.py (key=fund_portfolio_detail) |

## 2. 覆盖范围

| 维度 | 范围 |
|---|---|
| 市场 | A 股公募基金 x A 股股票 (不含港股) |
| 时间 | reportdate 2001-12 ~ 2025-12; infopubldate 2002-03 ~ 2026-03 |
| 频率 | 半年 (6-30 半年报 + 12-31 年报, 无 Q1/Q3) |

## 3. 数据组织形式

**OOTV (Object x Object x Time x Value)** — 基金 x 股票 x 报告期. infopubldate 全量非空, 可做严格 PIT.

## 4. 主键与唯一性

业务主键: `(fundcode, reportdate, serialnumber)`. 注意 (fundcode, reportdate, stockcode) 存在 ~1,072 行重复 (转型/合并基金).

## 5. 注意事项

1. 仅半年报+年报, 无 Q1/Q3 季报数据; 季频需依赖 cn_fund_portfolio
2. ratioinnv 为百分比口径 (0.0436=4.36%), 与 cn_fund_bond_portfolio_detail 小数口径不一致
3. 港股完全未覆盖 (SQL 过滤 StockInnerCode<1000000)
4. stockexchange='OTHER' 实际为北交所 920xxx, SQL 未映射 'BJ'
5. 早期数据极稀 (2001 仅 159 行), 2006+ 后才有完整披露

## 6. 数据量速览

| 指标 | 值 |
|---|---|
| 行数 | 9,901,537 |
| 列数 | 13 |
| 唯一基金数 | 10,639 |
| 2024 年行数 | ~1,254,000 |

## 5. 字段表 (官方主表 15 列, 本地导出 13 列, 含 SQL JOIN 注入 5 列 + 主表 8 列)

> 列名(本地): parquet 列实际名 (Oracle → pandas 后小写化, JOIN 派生列自定义命名).
> 备注列 `[注N]` 对应 §11 备注集; `[注α]` 为 gild_export 通过 JOIN 注入的衍生列.
> 主表 `MF_StockPortfolioDetail` 共 15 列 (含 ID/InsertTime/XGRQ/JSID 等元字段).

| 列名(官方) | 列名(本地) | 类型 | 可空 | 中文名 | 备注 | 是否导出 |
|---|---|---|---|---|---|---|
| `SecuCode` | `fundcode` | object | 否 | 基金代码 | [注α] SQL JOIN `SecuMain fm` 注入 (`fm.SecuCode`), 过滤 `fm.SecuCategory=8` (公募基金); 6 位主代码 | 是 |
| `SecuAbbr` | `fundabbr` | object | 否 | 基金简称 | [注α] SQL JOIN `SecuMain fm` 注入 (`fm.SecuAbbr`) | 是 |
| `ID` | — | number(19) | 否 | ID | 聚源内部行 ID, 未导出 | 否 |
| `InnerCode` | — | number(10) | 否 | 基金内部编码 | [注1] 已通过 JOIN 解析为 `fundcode`, 不再保留原始 InnerCode | 否 |
| `TransCode` | — | number(10) | 是 | 基金转型统一编码 | 未导出; 跨转型对齐需另查 `MF_CodeRelationshipNew` | 否 |
| `InfoPublDate` | `infopubldate` | datetime64[us] | 是 | 信息发布日期 | 本地全量非空 — 严格 PIT 切分的唯一锚, 公告时滞 ≤ T+60 日 (半年报) / ≤ T+90 日 (年报) | 是 |
| `ReportDate` | `reportdate` | datetime64[us] | 否 | 报告期 | 6-30 (半年报) / 12-31 (年报) 为主, ~0.2% 行为非标准月日 (清算 / 转型 / 上市公告) | 是 |
| `InvestType` | `investtype` | int64 | 否 | 投资类型 | [注2] 1=综合 / 2=积极 / 3=指数 / 4=境内 / 5=港股通; 本地实测仅观察到 1/2/3 (港股通过 SQL 过滤剔除) | 是 |
| `SerialNumber` | `serialnumber` | int64 | 否 | 序号 | 持仓排名 (按 marketvalue 降序), 同一 `(fundcode, reportdate)` 内从 1 起 | 是 |
| `StockInnerCode` | `stockcode` | object | 否 | 股票内部代码 (官方) → 股票交易代码 (本地) | [注3] 官方为 InnerCode (number); 本地 SQL `JOIN SecuMain stk ON spd.StockInnerCode = stk.InnerCode` 取 `stk.SecuCode` 落盘; SQL `StockInnerCode < 1000000` 过滤港股 | 是 |
| — | `stockabbr` | object | 是 | 股票简称 | [注α] SQL JOIN `SecuMain stk` 注入 (`stk.SecuAbbr`) | 是 |
| — | `stockexchange` | object | 是 | 股票交易所 | [注α] SQL `CASE stk.SecuMarket` 派生 — 83→SH / 90→SZ / 其他→OTHER (含北交所 920xxx 与三板 400xxx) | 是 |
| `SharesHolding` | `sharesholding` | int64 | 是 | 持股数量(股) | 单位"股" (含港股通若有也按股而非手); 官方覆盖率 100% | 是 |
| `ChangeOfSharesHolding` | `changeofsharesholding` | float64 | 是 | 较上期持仓量变动 | 正=增仓, 负=减仓, NaN=首次披露或上期无该持仓; 官方覆盖率 92.01% | 是 |
| `MarketValue` | `marketvalue` | float64 | 是 | 估值/市值(元) | 报告期末持仓市值 (估值口径); 官方覆盖率 100% | 是 |
| `RatioInNV` | `ratioinnv` | float64 | 是 | 占资产净值比例 | **百分比口径** (0.0436 表示 4.36% — 与 `cn_fund_bond_portfolio_detail` 的小数口径不一致! 见 §6); 官方覆盖率 100% | 是 |
| `InsertTime` | — | date | 是 | 插入时间 | 未导出 (聚源入库时间) | 否 |
| `XGRQ` | — | date | 否 | 更新日期 | 未导出 (聚源更新时间) | 否 |
| `JSID` | — | number(19) | 否 | JSID | 未导出 (聚源内部主键) | 否 |

**字段覆盖审计**:
- 官方主表 15 列 → 本地导出主表 8 列 (`InfoPublDate / ReportDate / InvestType / SerialNumber / StockInnerCode→stockcode / SharesHolding / ChangeOfSharesHolding / MarketValue / RatioInNV`, 含 InnerCode 与 StockInnerCode 解析后丢弃原始数值, 实导 8 列)
- 通过 JOIN `SecuMain × 2` 注入 4 列衍生 (`fundcode / fundabbr / stockabbr / stockexchange`; `stockcode` 也由 JOIN 解析的 SecuCode 替换)
- 本地共 13 列
- 未导出: `ID`, `InnerCode` (已解析), `TransCode`, `InsertTime`, `XGRQ`, `JSID` — 其中 `TransCode` 缺失影响转型基金跨期对齐 (见 §10)

## 已知限制

- [matrix-build 注意 2026-05-29] raw 是基金 x 股票 x 报告期的 OOTV 持仓披露。转 matrix 时必须保留基金维度和报告期/PIT；未披露股票不能被旧持仓 ffill。
