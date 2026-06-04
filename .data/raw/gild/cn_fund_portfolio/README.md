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
  state_semantics: topn_disclosed_portfolio_snapshot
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

# cn_fund_portfolio — 公募基金重仓股票组合 (季报前10)

> 导航: [[raw/gild/README|← 聚源]] · [[raw/gild/FIELD_INDEX|字段索引]]

基金季报披露的前 10 大重仓 A 股持仓快照: 股票代码/持股数/市值/占净值比, 按年分区.

## 1. 数据来源

| 项 | 值 |
|---|---|
| 数据库 | 聚源 JYDB |
| 主表 | MF_KeyStockPortfolio (table_id=487) |
| 导出脚本 | gild_export.py (key=fund_portfolio) |

## 2. 覆盖范围

| 维度 | 范围 |
|---|---|
| 市场 | A 股公募基金 x A 股股票 (StockInnerCode<1000000, 不含港股) |
| 时间 | reportdate 2001-12 ~ 2026-06; infopubldate 2002-01-23 ~ 2026-06-03 |
| 频率 | 季度 (3-31/6-30/9-30/12-31, 含 <1% 非标准期) |

## 3. 数据组织形式

**OOTV (Object x Object x Time x Value)** — 基金 x 股票 x 报告期, 长表. investtype 区分综合/积极/指数投资.

## 4. 主键与唯一性

业务主键: `(fundcode, reportdate, serialnumber, investtype, stockcode, infopubldate)`.

## 5. 注意事项

1. `infopubldate` 已落地, 可做严格 PIT; `reportdate` 仅为业务报告期.
2. 仅 A 股 (SQL 过滤 StockInnerCode<1000000), 港股重仓需另建表
3. 仅前 10 重仓, 全持仓需走 cn_fund_portfolio_detail (半年报/年报)
4. serialnumber 最大值 56, 默认前 10 处理时需 serialnumber<=10 过滤
5. stockexchange 出现 OTHER (历史少量非沪深记录)
6. `changeofsharesholding` 早期覆盖不完整, 2001 年全空, 2002 年空值率较高; 策略使用时需过滤空值或结合持仓差分兜底.

## 6. 数据量速览

| 指标 | 值 |
|---|---|
| 行数 | 2,277,301 |
| 列数 | 13 |
| 唯一基金数 | 11,189 |
| 唯一股票数 | 5,658 |

## 6. 字段定义

> 列对齐: **官方 MF_KeyStockPortfolio 共 16 列, 本地导出 13 列 (含 5 列从 SecuMain JOIN 派生)**。
>
> 未导出/派生替代列共 8 列 (含被 SecuMain 派生列替代的 2 列):
> - `ID`, `InnerCode`*, `TransCode`, `InfoSource`, `StockInnerCode`*, `InsertTime`, `XGRQ`, `JSID`
> - `*` 标注的两列已被 SecuMain JOIN 派生的可读代码 (FundCode/StockCode) 替代, 业务等价

### 6.1 直接来自 MF_KeyStockPortfolio 的列 (8 列)

| 列名 (官方) | 列名 (本地) | 类型 (官方) | 可空 | 中文名 | 备注 | 是否导出 |
|---|---|---|---|---|---|---|
| `ID` | — | `number(19)` | 否 | ID | 主键 ID, 业务无用 | 否 |
| `InnerCode` | `fundcode` / `fundabbr` (派生) | `number(10)` | 否 | 基金内部编码 | [注 1] 与 SecuMain.InnerCode 关联得到基金交易代码/简称; 当基金交易代码非主代码时, 与 MF_CodeRelationshipNew 关联 (CodeDefine=21) 取主代码 | 否 (经派生) |
| `TransCode` | — | `number(10)` | 是 | 基金转型统一编码 | 基金转型场景使用, 当前不导出 | 否 |
| `InfoPublDate` | `infopubldate` | `date` | 是 | 信息发布日期 | 季报披露日期; 本地全量非空, PIT 锚点 | 是 |
| `InfoSource` | — | `varchar2(100)` | 是 | 信息来源 | 披露公告来源描述, 业务弱相关 | 否 |
| `ReportDate` | `reportdate` | `date` | 否 | 报告期 | 季报截止日; 主键之一 | 是 |
| `SerialNumber` | `serialnumber` | `number(10)` | 是 | 序号 | 持仓排名 (1 起); 主键之一; 历史观测最大值 18 (个别基金披露超 10 只重仓) | 是 |
| `StockInnerCode` | `stockcode` / `stockabbr` / `stockexchange` (派生) | `number(10)` | 否 | 股票内部代码 | [注 2] 当 StockInnerCode<1000000 时关联 SecuMain (A 股); 1000000~2000000 时关联 HK_SecuMain (港股); 本表 SQL 已显式过滤 `<1000000`, 仅 A 股 | 否 (经派生) |
| `SharesHolding` | `sharesholding` | `number(18,4)` | 是 | 持股数量(股) | 持有股数 (股) | 是 |
| `ChangeOfSharesHolding` | `changeofsharesholding` | `number(18,0)` | 是 | 较上期持仓量变动 | 与上一报告期持仓数差额; 正=增仓, 负=减仓, 空值多为早期或首次披露 | 是 |
| `MarketValue` | `marketvalue` | `number(19,4)` | 是 | 市值(元) | 报告期持仓市值 (元); 个别新发/清盘期记录可为空 | 是 |
| `RatioInNV` | `ratioinnv` | `number(18,6)` | 是 | 占资产净值比例 | 持仓占基金资产净值的比例 (小数, 如 0.0346 = 3.46%); 个别新发/清盘期记录可为空 | 是 |
| `InvestType` | `investtype` | `number(10)` | 否 | 投资类型 | [注 3] 与 CT_SystemConst 关联 (LB=1090, DM IN (1,2,3)): 1=综合投资, 2=积极投资, 3=指数投资 | 是 |
| `InsertTime` | — | `date` | 是 | 插入时间 | DB 操作时间戳, 业务无用 | 否 |
| `XGRQ` | — | `date` | 否 | 更新时间 | DB 操作时间戳, 业务无用 | 否 |
| `JSID` | — | `number(19)` | 否 | JSID | 内部 JSID, 业务无用 | 否 |

### 6.2 从 SecuMain JOIN 派生的列 (5 列, 替代 InnerCode / StockInnerCode)

| 列名 (本地) | 来源 | 类型 (本地) | 可空 | 中文名 | 备注 | 是否导出 |
|---|---|---|---|---|---|---|
| `fundcode` | `fm.SecuCode` (fm=SecuMain ON InnerCode, SecuCategory=8) | `object` (str) | 否 | 基金代码 | 6 位基金交易代码, 如 `000001`; 本批 nunique=7706 | 是 |
| `fundabbr` | `fm.SecuAbbr` | `object` (str) | 否 | 基金简称 | 如 `华夏成长混合A` | 是 |
| `stockcode` | `stk.SecuCode` (stk=SecuMain ON StockInnerCode, A 股段) | `object` (str) | 否 | 股票代码 | 6 位 A 股交易代码; 本批 nunique=3990 | 是 |
| `stockabbr` | `stk.SecuAbbr` | `object` (str) | 否 | 股票简称 | 如 `航天电器` | 是 |
| `stockexchange` | `CASE stk.SecuMarket WHEN 83 THEN 'SH' WHEN 90 THEN 'SZ' ELSE 'OTHER' END` | `object` (str) | 否 | 交易所 | `SH` (上交所) / `SZ` (深交所) / `OTHER` (其他历史小众市场, 占比极低) | 是 |

### 6.3 本地 dtypes (pandas)

| 列 | dtype |
|---|---|
| `fundcode` | `object` |
| `fundabbr` | `object` |
| `infopubldate` | `datetime64[us]` |
| `reportdate` | `datetime64[us]` |
| `serialnumber` | `int64` |
| `investtype` | `int64` |
| `stockcode` | `object` |
| `stockabbr` | `object` |
| `stockexchange` | `object` |
| `sharesholding` | `float64` |
| `changeofsharesholding` | `float64` |
| `marketvalue` | `float64` |
| `ratioinnv` | `float64` |

### 6.4 备注/枚举汇总

- **[注 1] InnerCode → SecuMain (基金)**: `SecuCategory = 8` 筛公募基金; 转型基金主代码切换需走 `MF_CodeRelationshipNew (CodeDefine=21)`; 当前 SQL 直接用 InnerCode, 转型代码切换未处理 (历史样本中转型基金可能有重复或断点)
- **[注 2] StockInnerCode → SecuMain/HK_SecuMain**: `<1000000` A 股, `1000000-2000000` 港股; SQL 已用 `ksp.StockInnerCode < 1000000` 过滤掉港股, 港股重仓需另建表
- **[注 3] InvestType 枚举**: 1=综合投资, 2=积极投资, 3=指数投资 (源自 CT_SystemConst LB=1090)

## 已知限制

- [matrix-build 注意 2026-05-29] raw 是基金 x 股票 x 报告期的 OOTV 重仓披露，Q1/Q3 与 Q2/Q4 覆盖口径不同。转 matrix 时必须保留基金维度和报告期/PIT，不得把未披露持仓直接解释为 0。
