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

# is/pit — 利润表 (PIT 多版本)

> 导航: [[raw/gild/README|← 聚源]] · [[raw/gild/cn_eq_stock_fininfo/FIELD_INDEX|字段索引]] · [[raw/gild/cn_eq_stock_fininfo/README|↑ cn_eq_stock_fininfo]] · [[raw/gild/cn_eq_stock_fininfo/is/README|↑ is]]
> 下游 matrix: [[matrix/gild_cn_eq_stock_fininfo_is_mrq_infopubldate_days_annual|is_mrq_infopubldate_days_annual]] · [[matrix/gild_cn_eq_stock_fininfo_is_q_infopubldate_days|is_q_infopubldate_days]] · [[matrix/gild_cn_eq_stock_fininfo_is_q_npparentcompanyowners|is_q_npparentcompanyowners]]

聚源 PIT 量化版利润表, 年初至今累计, 含科创板。单季度值见 is/q, TTM 值见 is/ttm。

## 1. 数据来源

| 项 | 值 |
|---|---|
| 数据库 | 聚源 JYDB |
| 源表 | PIT_IncomeState |
| 导出 key | `is` |
| LB JOIN | 同 BS |

## 2. 覆盖范围

| 维度 | 范围 |
|---|---|
| 市场 | A 股全市场 (含科创板, 不含北交所) |
| 时间 | 1990-2026 |
| 频率 | 季报级 |
| 口径 | PIT 原始 (年初至今累计) |

## 3. 数据组织形式

OTV `(secu_code, enddate, infopubldate)` — PIT 多版本, 按年分区。

## 4. 主键与唯一性

业务主键: `(secu_code, enddate, infopubldate)`
口径过滤: `IfMerged=1, IfAdjusted=2`

## 5. 注意事项

1. IS 是损益累计类, 原始值为年初至今累计。
2. PIT 表已内含科创板。
3. LB 派生列: bulletin_type_name, if_merged_name, enterprise_type_name, info_source_code_name。

## 6. 数据量速览

| 指标 | 值 |
|---|---|
| 列数 | 120 |
| 单年行数 (2025) | 21,326 |
| 年文件数 | 37 |

## 7. 字段表

### 元数据列 (23 列)

| 列名 | 类型 | 说明 |
|---|---|---|
| secu_code | large_string | 证券代码 |
| secu_market | int64 | 交易所代码 (83=SH, 90=SZ) |
| id | int64 | 聚源行ID |
| companycode | int64 | 公司代码 |
| infopubldate | timestamp[us] | 信息发布日期 (PIT锚点) |
| actpubltime | timestamp[us] | 实际发布时间 |
| bulletindate | timestamp[us] | 公告日期 |
| bulletintype | int64 | 公告类型 (10预报/20定期/60新准则/70临时) |
| infosourcecode | int64 | 信息来源代码 (LB=2181) |
| enddate | timestamp[us] | 报告期截止日 |
| ifmerged | int64 | 是否合并 (1=合并, 2=母公司) |
| ifadjusted | int64 | 是否调整 (2=未调整) |
| ifcomplete | int64 | 是否完整 (LB=1444) |
| enterprisetype | int64 | 企业类型 (99一般/13银行/31券商/33保险/35信托) |
| inserttime | timestamp[us] | 聚源写入时间 |
| updatetime | timestamp[us] | 聚源更新时间 |
| jsid | int64 | JSID (聚源内部序列) |
| bulletin_type_name | large_string | 公告类型名 (LB=1311派生) |
| if_merged_name | large_string | 合并名 (LB=1189派生) |
| if_adjusted_name | large_string | 调整状态名 (LB=1188派生) |
| if_complete_name | large_string | 完整标志名 (LB=1444派生) |
| enterprise_type_name | large_string | 企业类型名 (LB=1414派生) |
| info_source_code_name | large_string | 信息来源名 (LB=2181派生) |

### 业务列 (97 列)

| 列名 | 类型 | 说明 |
|---|---|---|
| totaloperatingrevenue | double | 营业总收入 |
| operatingrevenue | double | 营业收入 |
| netinterestincome | double | 利息净收入 |
| interestincome | double | 利息收入 |
| interestexpense | double | 利息支出 |
| premiumsearned | double | 已赚保费 |
| premiumsincome | double | 保险业务收入 |
| reinsuranceincome | null | 分保费收入 |
| reinsurance | null | 减:分出保费 |
| unearnedpremiumreserve | null | 提取未到期责任准备金 |
| netcommissionincome | double | 手续费及佣金净收入 |
| commissionincome | double | 手续费及佣金收入 |
| commissionexpense | double | 手续费及佣金支出 |
| guaranteeincome | double | 保证收入 |
| otheroperatingrevenue | double | 其他业务收入 |
| specialitemsor | double | 营业收入特殊项目 |
| adjustmentitemsor | double | 营业收入调整项目 |
| totaloperatingcost | double | 营业总成本 |
| totalocinimpairloss | double | 营业总成本 |
| totalocnoinimpairloss | double | 营业成本(不含减值损失) |
| operatingpayout | double | 营业支出 |
| refundedpremiums | double | 退保金 |
| preinsurrsrv | double | 提取保险责任准备金 |
| extractfuturerisk | double | 提取期货风险准备金 |
| withdrawguaranteereser | double | 提取担保赔偿准备金 |
| guarantcomprsrv | double | 保证补偿准备金 |
| netclaimincurred | double | 赔付支出净额 |
| compensationexpense | null | 赔付总支出 |
| amortizationexpense | null | 减:摊回赔付支出 |
| netpremiumreserve | double | 保单红利支出 |
| premiumreserve | null | 提取保险责任准备金 |
| amortizationpremiumreserve | null | 减:摊回保险责任准备金 |
| policydividendpayout | double | 保户红利支出 |
| reinsurancecost | double | 分保费用 |
| otheroperatingcost | double | 其他业务成本 |
| operatingcost | double | 减:营业成本 |
| operatingtaxsurcharges | double | 税金及附加 |
| operatingexpense | double | 减:销售费用 |
| totaladminexpense | double | 管理费用合计 |
| administrationexpense | double | 管理费用 |
| operatingandadminexpense | double | 业务及管理费 |
| amortizationreinsurancecost | null | 减:摊回分保费用 |
| randd | double | 研发费用 |
| financialexpense | double | 财务费用 |
| interestfinexp | double | 财务费用:利息费用 |
| interestincomefin | double | 财务费用:利息收入 |
| explorationcost | double | 勘探费用 |
| specialitemstoc | double | 营业成本特殊项目 |
| adjustmentitemstoc | double | 营业成本调整项目 |
| otherrevenue | double | 其他收益 |
| investincome | double | 投资收益 |
| investincomeassociates | double | 对联营/合营企业的投资收益 |
| amortisedcostincome | double | 以摊余成本计量的金融资产终止确认收益 |
| exchangeincome | double | 汇兑收益 |
| netopenhedgeincome | double | 净敞口套期收益 |
| fairvaluechangeincome | double | 公允价值变动收益 |
| creditimpairmentp | double | 信用减值损失 |
| assetimpairmentlossp | double | 资产减值损失(利润表版) |
| assetdealincome | double | 资产处置收益 |
| otheritemseffectingop | null | 影响营业利润其他项目 |
| adjusteditemseffectingop | double | 营业利润调整项目 |
| operatingprofit | double | 营业利润 |
| nonoperatingincome | double | 营业外收入 |
| nonoperatingexpense | double | 营业外支出 |
| noncurrentassetssdealloss | null | 其中:减:非流动资产处置净损失 |
| otheritemseffectingtp | null | 影响利润总额其他项目 |
| adjusteditemseffectingtp | double | 利润总额调整项目 |
| totalprofit | double | 利润总额 |
| uncertainedinvestmentlosses | null | 未确认投资损失 |
| incometaxcost | double | 所得税 |
| otheritemseffectingnp | null | 影响净利润其他项目 |
| adjusteditemseffectingnp | double | 净利润调整项目 |
| netprofit | double | 净利润 |
| opersustnetp | double | 持续经营净利润 |
| disconopernetp | double | 终止经营净利润 |
| npparentcompanyowners | double | 归属于母公司所有者的净利润 |
| npcparentcompanyowners | double | 归母净利润(含其他权益) |
| npothereqinstruments | double | 其他权益工具持有者的综合收益 |
| minorityprofit | double | 少数股东损益 |
| otheritemseffectingnpp | null | 归母净利润特殊项目 |
| adjusteditemseffectingnpp | double | 归母净利润调整项目 |
| othercompositeincome | double | 其他综合收益 |
| ociparentcompanyowners | double | 归属母公司其他综合收益 |
| ociminorityowners | double | 少数股东其他综合收益 |
| otheritemseffectingci | null | 综合收益特殊项目 |
| adjusteditemseffectingci | double | 综合收益调整项目 |
| totalcompositeincome | double | 综合收益总额 |
| ciparentcompanyowners | double | 综合收益总额(母公司) |
| cicparentcompanyowners | double | 归属母公司综合收益 |
| ciothereqinstruments | double | 其他权益工具持有者综合收益 |
| ciminorityowners | double | 综合收益总额(少数股东) |
| adjusteditemseffectingpci | double | 综合收益归属调整项目 |
| basiceps | double | 基本每股收益 |
| dilutedeps | double | 稀释每股收益 |
| specialfieldremark | large_string | 特殊字段备注 |
| datamark | int64 | 数据标记 |
| updatemark | int64 | 更新标记 |
