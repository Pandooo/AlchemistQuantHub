---
matrix_schema:
  ann_date_col: infopubldate
  biz_date_col: enddate
  symbol_col: secu_code
  form: OTV
  field_roles:
    ann_date: infopubldate
    biz_date: enddate
    symbol: secu_code
---

# derived/pit — 财务衍生 (FCFF/EBIT等)

> 导航: [[raw/gild/README|← 聚源]] · [[raw/gild/cn_eq_stock_fininfo/FIELD_INDEX|字段索引]] · [[raw/gild/cn_eq_stock_fininfo/README|↑ cn_eq_stock_fininfo]] · [[raw/gild/cn_eq_stock_fininfo/derived/README|↑ derived]]
> 下游 matrix: [[matrix/gild_cn_eq_stock_fininfo_is_mrq_infopubldate_days_annual|is_mrq_infopubldate_days_annual]] · [[matrix/gild_cn_eq_stock_fininfo_is_q_infopubldate_days|is_q_infopubldate_days]] · [[matrix/gild_cn_eq_stock_fininfo_is_q_npparentcompanyowners|is_q_npparentcompanyowners]]

聚源衍生指标: FCFF/FCFE/EBIT/EBITDA/非经常性损益/扣非净利润/营运资本, 含 *ttm 后缀列。

## 1. 数据来源

| 项 | 值 |
|---|---|
| 数据库 | 聚源 JYDB |
| 源表 | LC_FSDerivedData |
| 导出 key | `derived_pit` |
| LB JOIN | BulletinType(1311), IfAdjusted(1188), AccountingStandards(1455) |

## 2. 覆盖范围

| 维度 | 范围 |
|---|---|
| 市场 | A 股全市场 (含科创板, 不含北交所) |
| 时间 | 1990-2026 |
| 频率 | 季报级 |
| 口径 | PIT 原始 |

## 3. 数据组织形式

OTV `(secu_code, enddate, infopubldate)` — PIT 多版本, 按年分区。

## 4. 主键与唯一性

业务主键: `(secu_code, enddate, infopubldate)`

## 5. 注意事项

1. Type B 跨市场表, 已含科创板。
2. EBIT = 利润总额+财务费用净额 (比 Wind 偏小)。
3. FCFF = OCF-CapEx (不加回利息)。
4. 含 *ttm 后缀列。

## 6. 数据量速览

| 指标 | 值 |
|---|---|
| 列数 | 59 |
| 单年行数 (2025) | 18,847 |
| 年文件数 | 37 |

## 7. 字段表

### 元数据列 (16 列)

| 列名 | 类型 | 说明 |
|---|---|---|
| secu_code | large_string | 证券代码 |
| secu_market | int64 | 交易所代码 (83=SH, 90=SZ) |
| id | int64 | 聚源行ID |
| companycode | int64 | 公司代码 |
| infopubldate | timestamp[us] | 信息发布日期 (PIT锚点) |
| infosource | large_string | 信息来源 |
| bulletintype | large_string | 公告类型 (10预报/20定期/60新准则/70临时) |
| enddate | timestamp[us] | 报告期截止日 |
| ifadjusted | int64 | 是否调整 (2=未调整) |
| accountingstandards | int64 | 会计准则 (1=新, 9=旧) |
| updatetime | timestamp[us] | 聚源更新时间 |
| jsid | int64 | JSID (聚源内部序列) |
| inserttime | timestamp[us] | 聚源写入时间 |
| bulletin_type_name | large_string | 公告类型名 (LB=1311派生) |
| if_adjusted_name | large_string | 调整状态名 (LB=1188派生) |
| accounting_standards_name | large_string | 会计准则名 (LB=1455派生) |

### 业务列 (43 列)

| 列名 | 类型 | 说明 |
|---|---|---|
| interestfreecliabilities | double | 无息流动负债 |
| interestfreenoncl | double | 无息非流动负债 |
| interestbeardebt | double | 带息债务 |
| netdebt | double | 净债务 |
| totalpaidincapital | double | 实收资本合计 |
| workingcaital | double | 营运资本 |
| networkingcaital | double | 净营运资本 |
| nettangibleassets | double | 有形净资产 |
| retainedearnings | double | 留存收益 |
| nonrecurringprofitloss | double | 非经常性损益 |
| npdeductnonrecurringpl | double | 扣除非经常性损益后净利润 |
| grossprofit | double | 毛利润 |
| netincomefromoperating | double | 经营活动净收益 |
| netincomefromvaluechange | double | 价值变动净收益 |
| ebit | double | EBIT(息税前利润) |
| ebitda | double | EBITDA |
| totaloperatingrevenuettm | double | 营业总收入(TTM) |
| totaloperatingcostttm | double | 营业总成本(TTM) |
| operatingrevenuettm | double | 营业收入(TTM) |
| operatingcostttm | double | 营业成本(TTM) |
| operatingpayoutttm | double | 营业支出(TTM) |
| grossprofitttm | double | 毛利润(TTM) |
| operatingexpensettm | double | 销售费用(TTM) |
| administrationexpensettm | double | 管理费用(TTM) |
| financialexpensettm | double | 财务费用(TTM) |
| assetimpairmentlossttm | double | 资产减值损失(TTM) |
| nifromoperatingttm | double | 经营净收益(TTM) |
| nifromvaluechangettm | double | 价值变动净收益(TTM) |
| operatingprofitttm | double | 营业利润(TTM) |
| nonoperatingnetincomettm | double | 营业外净收入(TTM) |
| ebitttm | double | EBIT(TTM) |
| totalprofitttm | double | 利润总额(TTM) |
| netprofitttm | double | 净利润(TTM) |
| npparentcompanyownersttm | double | 归母净利润(TTM) |
| fcff | double | 企业自由现金流(FCFF) |
| fcfe | double | 股权自由现金流(FCFE) |
| currentaccruedda | double | 当期折旧与摊销 |
| saleservicerendercashttm | double | 销售商品收到现金(TTM) |
| netoperatecashflowttm | double | 经营现金流净额(TTM) |
| netinvestcashflowttm | double | 投资现金流净额(TTM) |
| netfinancecashflowttm | double | 筹资现金流净额(TTM) |
| netcashflowttm | double | 现金流量净额(TTM) |
| randdttm | double | 研发费用(TTM) |
