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

# derived/ttm — TTM 全维度衍生 (盈利/杜邦/周转)

> 导航: [[raw/gild/README|← 聚源]] · [[raw/gild/cn_eq_stock_fininfo/FIELD_INDEX|字段索引]] · [[raw/gild/cn_eq_stock_fininfo/README|↑ cn_eq_stock_fininfo]] · [[raw/gild/cn_eq_stock_fininfo/derived/README|↑ derived]]
> 下游 matrix: [[matrix/gild_cn_eq_stock_fininfo_is_mrq_infopubldate_days_annual|is_mrq_infopubldate_days_annual]] · [[matrix/gild_cn_eq_stock_fininfo_is_q_infopubldate_days|is_q_infopubldate_days]] · [[matrix/gild_cn_eq_stock_fininfo_is_q_npparentcompanyowners|is_q_npparentcompanyowners]]

聚源官方 TTM 全维度衍生: 193列含盈利/成长/运营/现金/杜邦分解/增长率(yoy)/周转率(trate)。

## 1. 数据来源

| 项 | 值 |
|---|---|
| 数据库 | 聚源 JYDB |
| 源表 | FIN_TTMDerivative |
| 导出 key | `derived_ttm` |
| LB JOIN | 无 (仅 mark 列) |

## 2. 覆盖范围

| 维度 | 范围 |
|---|---|
| 市场 | A 股全市场 (含科创板, 不含北交所) |
| 时间 | 1990-2026 |
| 频率 | 季报级 |
| 口径 | 官方 TTM |

## 3. 数据组织形式

OTV `(secu_code, enddate, mark)` — 按 enddate 年份分区。

## 4. 主键与唯一性

业务主键: `(secu_code, enddate, mark)`

## 5. 注意事项

1. **无** BulletinType/IfMerged/IfAdjusted, 仅 mark 列。
2. 193 列, fininfo 中最宽。
3. 2026-05-18 重构新增。

## 6. 数据量速览

| 指标 | 值 |
|---|---|
| 列数 | 193 |
| 单年行数 (2025) | 31,854 |
| 年文件数 | 37 |

## 7. 字段表

### 元数据列 (10 列)

| 列名 | 类型 | 说明 |
|---|---|---|
| secu_code | large_string | 证券代码 |
| secu_market | int64 | 交易所代码 (83=SH, 90=SZ) |
| id | int64 | 聚源行ID |
| companycode | int64 | 公司代码 |
| infopubldate | timestamp[us] | 信息发布日期 (PIT锚点) |
| enddate | timestamp[us] | 报告期截止日 |
| mark | int64 | TTM标记 |
| inserttime | timestamp[us] | 聚源写入时间 |
| updatetime | timestamp[us] | 聚源更新时间 |
| jsid | int64 | JSID (聚源内部序列) |

### 业务列 (183 列)

| 列名 | 类型 | 说明 |
|---|---|---|
| totaloperatingrevenue | double | 营业总收入 |
| operatingrevenue | double | 营业收入 |
| operatingcost | double | 减:营业成本 |
| operatingpayout | double | 营业支出 |
| totaloperatingcost | double | 营业总成本 |
| grossprofit | double | 毛利润 |
| operatingexpense | double | 减:销售费用 |
| administrationexpense | double | 管理费用 |
| financialexpense | double | 财务费用 |
| randd | double | 研发费用 |
| periodexpense | double | 期间费用 |
| totalcostexpense | double | 营业总成本(含三费) |
| operatingtaxsurcharges | double | 税金及附加 |
| investincome | double | 投资收益 |
| investincomeassociates | double | 对联营/合营企业的投资收益 |
| fairvaluechangeincome | double | 公允价值变动收益 |
| assetimpairmentloss | double | 资产减值损失(旧) |
| operatingprofit | double | 营业利润 |
| nonoperatingincome | double | 营业外收入 |
| totalprofit | double | 利润总额 |
| incometaxcost | double | 所得税 |
| netprofit | double | 净利润 |
| npparentcompanyowners | double | 归属于母公司所有者的净利润 |
| npcparentcompanyowners | double | 归母净利润(含其他权益) |
| minorityprofit | double | 少数股东损益 |
| nonrecurringprofitloss | double | 非经常性损益 |
| netprofitcut | double | 扣非净利润 |
| netincomefromoperating | double | 经营活动净收益 |
| netincfromvaluechange | double | 价值变动净收益 |
| netinterestexpense | double | 利息净支出 |
| ebit | double | EBIT(息税前利润) |
| ebitda | double | EBITDA |
| ebit_positive | double | EBIT(正值) |
| ebitda_positive | double | EBITDA(正值) |
| ebiat | double | EBIAT(息税后利润) |
| prefinexpop | double | 财务费用前营业利润 |
| nonoperatingprofit | double | 营业外利润 |
| netnonoperating | double | 营业外净收入 |
| goodssaleservrendcash | double | 销售商品收到现金 |
| othcashinrelope | double | 其他经营现金流入 |
| suopcashinflow | double | 经营现金流入小计 |
| goodsservicescashpaid | double | 购买商品/接受劳务支付的现金 |
| staffbehalfpaid | double | 支付给职工以及为职工支付的现金 |
| otheroperatecashpaid | double | 支付其他与经营活动有关的现金 |
| netoperatecashflow | double | 经营活动产生的现金流量净额 |
| fixinoasaccash | double | 购建固定资产支付的现金 |
| fixinotadiscash | double | 处置固定资产收到的现金 |
| netcashfromsubcompany | double | 取得子公司及其他营业单位支付的现金净额 |
| netinvestcashflow | double | 投资活动产生的现金流量净额 |
| netfinancecashflow | double | 筹资活动产生的现金流量净额 |
| cashequivalentincrease | double | 现金及现金等价物净增加额 |
| currentaccruedda | double | 当期折旧与摊销 |
| enterprisefcf | double | 企业自由现金流 |
| shareholderfcf | double | 股东自由现金流 |
| eps | double | 每股收益 |
| epscut | double | 扣非每股收益 |
| totaloperaterevenueps | double | 每股营业总收入 |
| mainincomeps | double | 每股主营收入 |
| operprofitps | double | 每股营业利润 |
| ebitps | double | 每股EBIT |
| ebitdaps | double | 每股EBITDA |
| opercashflowps | double | 每股经营现金流 |
| cashflowps | double | 每股现金流 |
| enterprisefcfps | double | 每股企业自由现金流 |
| shareholderfcfps | double | 每股股东自由现金流 |
| roe | double | ROE(净资产收益率) |
| roecut | double | ROE(扣非) |
| roa_ebit | double | ROA(EBIT口径) |
| roa | double | ROA(总资产收益率) |
| roacut | double | ROA(扣非) |
| roic | double | ROIC(投入资本回报率) |
| grossincomeratio | double | 毛利率 |
| netprofitratio | double | 净利率 |
| salescostratio | double | 销售成本率 |
| toperatingcosttotor | double | 营业总成本/营业总收入 |
| totalprofitcostratio | double | 成本费用利润率 |
| operatingexpenserate | double | 销售费用率 |
| adminiexpenserate | double | 管理费用率 |
| financialexpenserate | double | 财务费用率 |
| randdexpenserate | double | 研发费用率 |
| periodcostsrate | double | 期间费用率 |
| assetimpalosstotor | double | 资产减值损失/营业总收入 |
| assetilosstooprofit | double | 资产减值损失/营业利润 |
| taxratio | double | 所得税率 |
| operatingprofitmargin | double | 营业利润率 |
| operatingprofittotor | double | 营业利润/营业总收入 |
| prefinexpoptoor | double | 财务费用前营业利润/营业总收入 |
| toproftooperrevenue | double | 利润总额/营业收入 |
| nptotor | double | 净利润/营业总收入 |
| nppctoor | double | 归母净利润/营业总收入 |
| ebittotor | double | EBIT/营业总收入 |
| ebitdatotor | double | EBITDA/营业总收入 |
| opercashintoduedebt | double | 经营现金流入/到期债务 |
| entireliabtoebitda | double | 全部负债/EBITDA |
| operprofittocl | double | 营业利润/流动负债 |
| operprofittotl | double | 营业利润/总负债 |
| ebittointebeardebt | double | EBIT/带息负债 |
| ebitdatointbeardebt | double | EBITDA/带息负债 |
| ebitdatofinexp | double | EBITDA/财务费用 |
| opercashtocurrentdebt | double | 经营现金流/流动负债 |
| opercashflowtotl | double | 经营现金流/总负债 |
| nocftointerestbeardebt | double | 经营净现金流/带息负债 |
| opercashflowtocl | double | 经营现金流/流动负债 |
| nocftonetdebt | double | 经营净现金流/净债务 |
| nocftototalnoncurlia | double | 经营净现金流/非流动负债 |
| netnofcftocliability | double | 净非经营现金流/流动负债 |
| netnofcftotliability | double | 净非经营现金流/总负债 |
| opercashpsgrowrate | double | 每股经营现金流增长率 |
| torgrowrate | double | 营业总收入增长率 |
| operatingrevenueyoy | double | 营业收入同比增长 |
| operatingcostgrowrate | double | 营业成本增长率 |
| toopcostgrowrate | double | 营业总成本增长率 |
| randdexpensegrowrate | double | 研发费用增长率 |
| grossprofitgrowrate | double | 毛利润增长率 |
| operprofitgrowrate | double | 营业利润增长率 |
| totalprofitgrowrate | double | 利润总额增长率 |
| netprofityoy | double | 净利润同比增长 |
| npparentcompanyyoy | double | 归母净利润同比增长 |
| npparentcompanycutyoy | double | 扣非归母净利润同比增长 |
| saleserrendercashyoy | double | 销售商品收到现金同比增长 |
| goodssercashpaidyoy | double | 购买商品支付现金同比增长 |
| staffbehalfpaidyoy | double | 支付给职工现金同比增长 |
| netoperatecashflowyoy | double | 经营现金流净额同比增长 |
| suopcashinflowyoy | double | 经营现金流入同比增长 |
| investcashgrowrate | double | 投资现金流增长率 |
| financingcashgrowrate | double | 筹资现金流增长率 |
| casheqincreaseyoy | double | 现金等价物增加额同比增长 |
| naoryoy | double | 净资产同比增长 |
| grossincomeratioyoy | double | 毛利率同比变动 |
| netprofitcashcoveryoy | double | 净利润现金覆盖率同比 |
| inventorytrate | double | 存货周转率 |
| artrate | double | 应收账款周转率 |
| billartrate | double | 应收票据及应收账款周转率 |
| contraassettrate | double | 合同资产周转率 |
| advpaytrate | double | 预付款项周转率 |
| currenttrate | double | 流动资产周转率 |
| fixedassettrate | double | 固定资产周转率 |
| totalfixedatrate | double | 固定资产合计周转率 |
| intangibleatrate | double | 无形资产周转率 |
| noncurrentatrate | double | 非流动资产周转率 |
| totalassettrate | double | 总资产周转率 |
| accountspayablestrate | double | 应付账款周转率 |
| notaccpayabletrate | double | 应付票据及应付账款周转率 |
| conliabtrate | double | 合同负债周转率 |
| advancerecetrate | double | 预收款项周转率 |
| curliatrate | double | 流动负债周转率 |
| noncurliatrate | double | 非流动负债周转率 |
| equitytrate | double | 权益周转率 |
| workingcaitaltrate | double | 营运资本周转率 |
| netopercftotoassets | double | 经营净现金流/总资产 |
| operatingrevecashcover | double | 营业收入现金覆盖率 |
| netprofitcashcover | double | 净利润现金覆盖率 |
| capitalexpendituretodm | double | 资本支出/折旧摊销 |
| cashrateofsales | double | 销售现金比率 |
| netopercftotooperreve | double | 经营净现金流/营业总收入 |
| nocftooperatingni | double | 经营净现金流/经营净收益 |
| nocftooperatingprof | double | 经营净现金流/营业利润 |
| nocftoebitda | double | 经营净现金流/EBITDA |
| netopercfratio | double | 经营现金流比率 |
| netinvestcfratio | double | 投资现金流比率 |
| netfinacfratio | double | 筹资现金流比率 |
| freecashflowtonppc | double | 自由现金流/归母净利润 |
| dividend | double | 股利总额 |
| dividendcover | double | 股利覆盖倍数 |
| cashdividendcover | double | 现金股利覆盖倍数 |
| dividendps | double | 每股股利 |
| accrectoor | double | 应收账款/营业总收入 |
| mainprofitproportion | double | 主营利润比重 |
| prefinexpoptotp | double | 财务费用前营业利润/利润总额 |
| operatingnitotp | double | 经营净收益/利润总额 |
| valuechangenitotp | double | 价值变动净收益/利润总额 |
| investrassociatestotp | double | 联营合营投资收益/利润总额 |
| investrtotp | double | 投资收益/利润总额 |
| nonoprototp | double | 营业外利润/利润总额 |
| nonopeinctonp | double | 营业外收入/净利润 |
| netnonoperaincometotp | double | 营业外净收入/利润总额 |
| taxestotp | double | 所得税/利润总额 |
| nonrecurrglproportion | double | 非经常性损益占比 |
| npcuttotp | double | 扣非净利润/利润总额 |
| npcuttonppc | double | 扣非净利润/归母净利润 |
| nptotp_dupont | double | 净利润/利润总额(杜邦) |
| tptoebit_dupont | double | 利润总额/EBIT(杜邦) |
| nppctonp_dupont | double | 归母净利润/净利润(杜邦) |
