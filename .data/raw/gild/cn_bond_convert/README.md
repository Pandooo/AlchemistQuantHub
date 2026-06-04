---
matrix_schema:
  ann_date_col: update_time
  biz_date_col: end_date
  symbol_col: stock_code
  form: OTV
  field_roles:
    ann_date: update_time
    biz_date: end_date
    symbol: stock_code
---

# cn_bond_convert — 可转债基本信息

> 导航: [[raw/gild/README|← 聚源]] · [[raw/gild/FIELD_INDEX|字段索引]]

沪深交易所全部可转换债券 (含已到期/退市/存续) 的静态档案: 发行人/正股/债券要素/上市退市里程碑/转股条款/赎回信息/最新状态等。

## 1. 数据来源

| 项 | 值 |
|---|---|
| 数据库 | 聚源 JYDB |
| 主表 | `Bond_ConBDBasicInfo` (table_id=757) + `Bond_Code` (table_id=802) |
| 导出脚本 | gild_export.py (key=bond_convert_basic) |

## 2. 覆盖范围

| 维度 | 范围 |
|---|---|
| 市场 | 沪深交易所 (常规可转债 + 分离交易可转债 + 可交换公司债) |
| 时间 | start_date 1991-08-11 ~ 2026-04-30 (快照, 无时间序列) |
| 频率 | 快照 (snapshot) |

## 3. 数据组织形式

**OV** — 一行一只可转债的基本档案快照。无连续时间维度。`latest_conv_price`/`latest_status` 仅最新值, 历史变化需走专题表。

## 4. 主键与唯一性

业务主键: `inner_code` — 1,586 行完全唯一。`bond_code` 单列不唯一 (存在跨市场代码重用 `126002`), 关联请配合 `exchange` 或用 `inner_code`。

## 5. 注意事项

1. `Bond_ConBDBasicInfo.SecuCode/SecuAbbr` 是**正股**代码, 非转债; 本地已区分为 `bond_code`/`bond_abbr` (转债) vs `stock_code`/`stock_abbr` (正股)
2. `latest_conv_price`/`latest_coupon_rate`/`latest_status` 仅 snapshot, 历史变化走 `LC_ConvBDPrice` 等专题表
3. `actual_issue_size` 单位为**百万元**, 非元或亿元
4. `call_protection_years` dtype 为 object (含 None), 使用前需 `pd.to_numeric(errors='coerce')`
5. SQL JOIN Bond_Code 限 `SecuMarket IN (83, 90)`, 发行中/发行失败转债被过滤
6. 状态分布: 存续 408 行, 已到期 1,178 行; 沪市 739, 深市 847

## 6. 数据量速览

| 指标 | 值 |
|---|---|
| 行数 | 1,586 |
| 列数 | 34 (来自 cb) + 5 (来自 bc) |

## 字段定义

> 列: `列名(官方) | 列名(本地) | 类型 | 可空 | 中文名 | 备注 | 是否导出`
> 备注列保留官方 `[注N]` 编号 + 完整中文枚举映射。本地命名遵循 snake_case, 与官方 PascalCase 一一对应。

### Group: Bond_Code 列 (bc.*) — 5 字段

| 列名(官方) | 列名(本地) | 类型 | 可空 | 中文名 | 备注 | 是否导出 |
|---|---|---|---|---|---|---|
| SecuCode | bond_code | varchar2(10) | True | 债券代码 | 可转债交易代码 (6 位数字); **不唯一**, 跨市场可能重用, 关联请配 `exchange` 或用 `inner_code` | ✅ |
| SecuAbbr | bond_abbr | varchar2(100) | True | 债券简称 | 例: "南化转债" "国投转债" | ✅ |
| (派生) | exchange | varchar2(2) | True | 交易所 | SQL 派生: `CASE bc.SecuMarket WHEN 83 THEN 'SH' WHEN 90 THEN 'SZ' END`; SQL WHERE 已固定 `SecuMarket IN (83, 90)`, 实测无 NULL | ✅ |
| ListedDate | bond_listed_date | date | True | 上市日期 (Bond_Code) | Bond_Code 视角的上市日; 25 NULL (尚未上市的发行中转债) | ✅ |
| DelistDate | bond_delist_date | date | True | 摘牌日 (Bond_Code) | 620 NULL (存续中); 与 `delist_date` 同源不同表 | ✅ |
| MainCode | — | number(10) | False | 统一内部编码 | [注1] 不同市场同一债券共享; 本表未导出 (转债通常单市场上市, 用 `inner_code` 足够) | ❌ |
| InnerCode | — | number(10) | False | 债券内部编码 (Bond_Code 侧) | [注2] 与 Bond_ConBDBasicInfo.InnerCode 关联键; 本表通过 cb.InnerCode 导出, 未独立保留 bc.InnerCode | ❌ |
| CompanyCode | — | number(10) | True | 公司代码 (Bond_Code 侧) | [注3] 本表通过 cb.CompanyCode 导出 | ❌ |
| ChiSpelling / ExtendedAbbr / ExtendedSpelling / ChiName / ChiNameAbbr / EngName / EngNameAbbr | — | varchar2 | True | 拼音 / 扩位 / 全称 / 英文等多语种简称 | 本表未导出 (消费侧通常只用 bond_abbr) | ❌ |
| IssueYear / IssuePhase | — | number(10) | True | 债券年度 / 期次 | 未导出 | ❌ |
| Currency | — | number(10) | True | 计量货币 | [注4] LB=1068, 1420-人民币元; 本表未导出, 沪深可转债全部为人民币元 | ❌ |
| SecuMarket | (派生 exchange) | number(10) | True | 证券市场 | [注5] LB=201; 本表仅作 WHERE 过滤 + CASE 派生 exchange, 未保留原值 | ❌ |
| ListedSector | — | number(10) | True | 上市板块 | [注6] LB=207; 未导出 | ❌ |
| ListedState | — | number(10) | True | 上市状态 | [注7] LB=1176; 未导出 (用 cb.LatestStatus 替代) | ❌ |
| Issuer | — | varchar2(200) | True | 发行人 (Bond_Code 侧) | 本表通过 cb.Issuer 导出 | ❌ |
| IssuerNature / IssuerCode / GuarantorCode / CreatOrgCode / OriginatorCode / ManagerCode / CustodyCode | — | number(10) | True | 发行人/担保/管理机构系列代码 | [注8-9] 未导出 (Bond_Code 这些字段对可转债不强相关, 担保信息走 cb.Guarantor 文本列, 但本地也未导出 cb 的担保细节列) | ❌ |
| InterestEndDate | — | date | True | 到期日 (Bond_Code 派生) | [注10] 本表用 cb.EndDate / cb.EarlyMaturityDate / cb.StopConvDate 分别导出, 未引此派生字段 | ❌ |
| BondNature | — | number(10) | True | 债券类别 | [注11] LB=1243; 本表 SQL 已限定可转债 (Bond_ConBDBasicInfo), BondNature=10 恒定, 未导出 | ❌ |
| BondTypeLevel1 / BondTypeLevel1Desc / BondTypeLevel2 / BondTypeLevel2Desc | — | number(10) / varchar2(50) | True | 债券分类 | [注12-13] 同上, 可转债场景固定值, 未导出 | ❌ |
| UpdateTime / JSID | — | date / number(19) | False | Bond_Code 更新时间 / JSID | 未导出 (用 cb.UpdateTime 即可) | ❌ |

### Group: Bond_ConBDBasicInfo 列 (cb.*) — 34 字段

#### Sub-group: 当事人 / 关联标识

| 列名(官方) | 列名(本地) | 类型 | 可空 | 中文名 | 备注 | 是否导出 |
|---|---|---|---|---|---|---|
| InnerCode | inner_code | number(10) | False | 内部代码 (可转债) | [注1] 与 Bond_Code.InnerCode 关联; ★ **本地业务唯一主键**, 1586 行完全唯一 | ✅ |
| StockInnerCode | stock_inner_code | number(10) | True | 对应基础股票内部代码 | [注2] 与 SecuMain.InnerCode 关联得正股代码 / 简称; 本地以 float64 落, 含 NaN (极少数无对应正股的转债, 如可交换债的基础证券不在 SecuMain) | ✅ |
| SecuCode | stock_code | varchar2(10) | True | 对应基础股票证券代码 | **★ 这是正股代码, 不是可转债代码**; cb.SecuCode 直出 | ✅ |
| SecuAbbr | stock_abbr | varchar2(100) | True | 对应基础股票证券简称 | **★ 这是正股简称, 不是可转债简称** | ✅ |
| CompanyCode | company_code | number(10) | True | 发行人公司代码 | [注6] 与 LC_InstiArchive.CompanyCode 关联取企业信息 | ✅ |
| Issuer | issuer | varchar2(200) | True | 发行人 | 全称文本, 例: "中国民生银行股份有限公司" | ✅ |
| BondForm | bond_form | number(10) | False | 债券形式 | [注3] LB=1413; 取值: **1-常规债券, 2-分离交易可转债, 4-可交换公司债券**; 本地实测分布 1: 1097, 2: 21, 4: 468 | ✅ |
| LatestStatus | latest_status | number(10) | False | 最新状态 | [注5] **1-发行中, 2-存续中, 3-已到期, 4-发行失败**; 本地实测 2: 408, 3: 1178 (无 1/4, 因 SQL JOIN Bond_Code 需 SecuMarket IN (83,90), 发行失败转债未上市故不在 Bond_Code) | ✅ |

#### Sub-group: 债券要素

| 列名(官方) | 列名(本地) | 类型 | 可空 | 中文名 | 备注 | 是否导出 |
|---|---|---|---|---|---|---|
| InitialInfoPublDate | initial_info_publ_date | date | True | 首次信息发布日期 | 本地 0 NULL, 1991-08-11 ~ 2026-04-27 | ✅ |
| StartDate | start_date | date | True | 起息日 (债券期限起始日) | 本地 0 NULL | ✅ |
| EndDate | end_date | date | True | 到期日 (债券期限截止日) | 合约到期日, 本地 0 NULL | ✅ |
| EarlyMaturityDate | early_maturity_date | date | True | 实际到期日 | NULL = 按合约 end_date 到期; 非空 = 提前赎回 / 强赎 / 回售完成等导致提前结束 | ✅ |
| Maturity | maturity_years | number(5,2) | True | 债券期限 (年) | 别名为 `maturity_years` 以避免和 maturity_mode 混淆 | ✅ |
| ActualIssueSize | actual_issue_size | number(19,4) | True | 实际发行规模 (百万元) | ★ 单位为**百万元**, 不是元 | ✅ |
| ParValue | par_value | number(19,4) | True | 初始债券面值 (元) | 可转债一般为 100 元 | ✅ |
| IssueVolume | issue_volume | number(16,0) | True | 发行张数 (张) | int64 落地 | ✅ |
| CouponRate | coupon_rate | number(9,6) | True | 初始票面年利率 (%) | 单位百分比, 直读数值 (例: 0.2 表示 0.2%) | ✅ |
| LatestCouponRate | latest_coupon_rate | number(18,6) | True | 最新票面利率 (%) | 累进利率债券随付息年度变化; 单位百分比 | ✅ |

#### Sub-group: 转股 / 赎回信息

| 列名(官方) | 列名(本地) | 类型 | 可空 | 中文名 | 备注 | 是否导出 |
|---|---|---|---|---|---|---|
| InitialConvPrice | initial_conv_price | number(19,4) | True | 初始转股价 (元) | 发行披露时的初始转股价 | ✅ |
| LatestConvPrice | latest_conv_price | number(19,4) | True | 最新转股价 (元) | ★ snapshot 字段, 随下修 / 派息分红除权调整, 历史值不保留 (要看时序需走 LC_ConvBDPrice 或 Bond_ConBDConvParam) | ✅ |
| ConvTermStartDate | conv_term_start_date | date | True | 转换期起始日 | 一般为上市后 6 个月; value_rate 97.85% (少数尚未进入转股期或废止的转债为 NULL) | ✅ |
| ConvTermEndDate | conv_term_end_date | date | True | 转换期截止日 | 转股期结束日 | ✅ |
| LastConvDate | last_conv_date | date | True | 最后转股日 | value_rate 97.85% | ✅ |
| StopConvDate | stop_conv_date | date | True | 停止转股日 (提前到期) | value_rate 54.83%, 触发强赎或回售时填充 | ✅ |
| MaturityMode | maturity_mode | number(10) | True | 到期退出方式 | [注10] **1-转股, 2-赎回, 3-到期, 4-回售**; 本地实测 1: 209, 2: 825, 3: 86, 4: 22, NaN: 444 (NaN 多为存续中转债, 退出方式未定) | ✅ |
| CreditRating | credit_rating | varchar2(50) | True | 初始债券信用级别 | 字母评级, 例: AAA / AA+ / AA / AA- / A+; 部分尾缀 `sti` 表示稳定展望; 403 行 NULL (历史评级未维护) | ✅ |
| CallPriceEnd | call_price_end | number(9,4) | True | 赎回价 (到期赎回, 元/张) | 到期赎回价 (一般含最后一年补偿利息), 例: 110 元 / 107 元 | ✅ |
| CallProtection | call_protection_years | number(9,6) | True | 赎回保护期 (年) | 别名为 `call_protection_years`; ★ 本地 dtype 为 `object` (源 number(9,6) 经 oracledb Decimal 序列化), 用前需 `pd.to_numeric(..., errors='coerce')`; value_rate 0% (官方该字段几乎无值, 大量 None) | ✅ |

#### Sub-group: 上市 / 退市里程碑 (cb.* 视角, 与 bc.ListedDate/DelistDate 同源不同表)

| 列名(官方) | 列名(本地) | 类型 | 可空 | 中文名 | 备注 | 是否导出 |
|---|---|---|---|---|---|---|
| ListedDate | listed_date | date | True | 上市起始日 (cb 侧) | 与 `bond_listed_date` (bc 侧) 实测一致, 保留双源便于校验 | ✅ |
| TradeEndDate | trade_end_date | date | True | 摘牌日 | 与 delist_date 略有不同 (摘牌 vs 停止交易, 业务上一般同日) | ✅ |
| LastTradingDate | last_trading_date | date | True | 最后交易日 | 退市整理期的最后交易日 | ✅ |
| DelistDate | delist_date | date | True | 停止交易日 (cb 侧) | 与 `bond_delist_date` (bc 侧) 同源不同表 | ✅ |

#### Sub-group: 维护字段

| 列名(官方) | 列名(本地) | 类型 | 可空 | 中文名 | 备注 | 是否导出 |
|---|---|---|---|---|---|---|
| InsertTime | insert_time | date | True | 插入时间 | 入库时间, 比 update_time 早 | ✅ |
| UpdateTime | update_time | date | False | 更新时间 | 本地最新 2026-05-12 20:35:41, 时间锚点 | ✅ |

#### Sub-group: Bond_ConBDBasicInfo 未导出列 (52 列)

> Bond_ConBDBasicInfo 官方 86 列, 本地导出 34 列。未导出 52 列按主题归类:

| 主题 | 字段 | 未导出原因 |
|---|---|---|
| 内部 ID | `ID` (order_id=1), `JSID` (84) | DB 内部主键 / 记录序列, 不参与业务 |
| 分组标题占位 | order_id 10/31/57/62/70/85 几个 `name` 为空的"分组标题伪行" | 官方字典里的分类标签, 不是真字段 |
| 当事人扩展 | `CBEmbeddedOption` (附属权证) [注4], `IndustryCode` (证监会行业) [注7], `IssuerFirstArea/Code`, `IssuerSecondArea/Code` (省/市级区域), `Guarantor` (担保人文本, varchar2(1000)), `GuaranteeMethod` (担保方式), `MultiGuarantor` (再担保人), `CounGuarantor` (反担保人), `CRAs` (评级人 varchar2(1000)), `CRACode` [注8], `Sponsor` (保荐人), `LeadUnderwriter` (主承销商), `FirstDateOfDeliPeriod`, `EndDateOfDeliPeriod` (退市整理期首末日) | 担保 / 评级 / 主承销等明细字段量大且使用频率低, 当前消费侧未覆盖 |
| 计息细节 | `PrefAltSizeRatio` (原股东配售占比), `CompoundMethod` [注11] (计息方式), `IntPaymentMethod` [注12] (付息方式), `CouponFreq` (付息频率), `RedemptionMethod` [注13] (兑付方式), `IncrsCouponMargin` (累进利率递增额), `RedeemOfInterest` (到期利息补偿), `CompRate` (补偿利率), `IntPaymentDescription` (支付机制说明), `InterestItem` (利息条款 clob), `InterestFormula` [注14] (利息公式) | 计息精细化字段, 当前回测不依赖, clob 大字段加载昂贵 |
| 浮动利率 | `RateIfFloat` [注15], `FRNRefRateText` [注18], `FRNMargin`, `MinAnnualRate`, `RateAdjustMode` [注19] | 可转债极少为浮动利率 (主要为固定累进), 未导出 |
| 状态与上市平台 | `BondOtherState` [注16] (10-发行失败), `OPMaturity` (含权特殊期限), `IfGuaranteedSettle` [注17] (是否担保交收), `ListedMarket` (上市交易平台文本), `TradeType` [注20] (交易方式), `PricingMethod` [注21] (净价/全价计价) | 大量为常量或冗余字段 (PricingMethod 几乎都是 10-净价) |
| 历史遗留 | `ConvStkAbbrName` [注22] (转股简称, 已停更), `ConvCode` [注23] (转股申报代码, 已停更, 上交所 2018-05-24 起改为"现券代码+业务类型") | 历史字段, 不再维护 |
| 其他 | `PrimalGuarRatio` (初始担保比例 value_rate 17.67%), `IfIssuedUnspec` [注24] (是否向不特定对象发行, 2020 注册制后字段), `ListedEndDate` (上市截止日 value_rate 57.1%) | 使用频率低 |

> 如未来研究需要担保 / 计息细节 / 浮动利率参数, 直接在 `_sql_bond_convert_basic()` SQL 加列重出 (snapshot 全量覆盖, 无增量包袱)。

## 备注汇总

> 含义按"字段-字典-枚举"组织。已在字段表内逐字段对齐, 此处汇总便于反查。

| 注号 | 字段 | 关联表/常量库 | 摘要 |
|---|---|---|---|
| 注1 (cb) | InnerCode | Bond_Code.InnerCode | 关联 Bond_Code 取转债交易代码 / 简称 (本地已 JOIN, 见 SQL) |
| 注2 (cb) | StockInnerCode | SecuMain.InnerCode | 关联 SecuMain 取正股代码 / 简称 (本地已通过 cb.SecuCode/SecuAbbr 直出, 未独立 JOIN SecuMain) |
| 注3 (cb) | BondForm | CT_SystemConst (LB=1413 AND DM IN (1,2,4)) | 1-常规债券, 2-分离交易可转债, 4-可交换公司债券 |
| 注4 (cb) | CBEmbeddedOption | SecuMain.InnerCode | 附属权证关联; 本地未导出 |
| 注5 (cb) | LatestStatus | (固定常量) | 1-发行中, 2-存续中, 3-已到期, 4-发行失败 |
| 注6 (cb) | CompanyCode | LC_InstiArchive.CompanyCode | 发行人企业资料; 本地未 JOIN |
| 注7 (cb) | IndustryCode | CT_IndustryType.IndustryNum | 证监会行业分类; 本地未导出 |
| 注8 (cb) | CRACode | LC_InstiArchive.CompanyCode | 评级机构资料; 本地未导出 |
| 注9 (cb) | CreditRatingCode | CT_SystemConst (LB=1372) | 740-D 至 1000-AAA+; 本地用 `credit_rating` (字母直读) 替代 |
| 注10 (cb) | MaturityMode | (固定常量) | 1-转股, 2-赎回, 3-到期, 4-回售 |
| 注11 (cb) | CompoundMethod | CT_SystemConst (LB=1213) | 1-单利(固定利率), 3-浮动利率, 4-累进利率, 5-贴现, 6-无序利率; 未导出 |
| 注12 (cb) | IntPaymentMethod | CT_SystemConst (LB=1168) | 1-每年付息, 2-半年付息, 3-到期一次还本付息, 4-按季付息, 5-按月付息; 未导出 |
| 注13 (cb) | RedemptionMethod | CT_SystemConst (LB=1546) | 1-一次还本, 2-固定摊还型 ...; 未导出 |
| 注14 (cb) | InterestFormula | (固定常量, 公告披露) | 1-(lv/付息次数)*(计息天数/付息期实际总天数); 6-lv*计息天数/365 (不考虑闰年) ...; 未导出 |
| 注15 (cb) | RateIfFloat | (固定常量) | 1-是, 2-否; 未导出 |
| 注16 (cb) | BondOtherState | (固定常量) | 10-发行失败; 未导出 |
| 注17 (cb) | IfGuaranteedSettle | CT_SystemConst (LB=999) | 1-是, 2-否; 未导出 |
| 注18 (cb) | FRNRefRateText | CT_SystemConst (LB=1012) | 浮动利率基准枚举; 未导出 |
| 注19 (cb) | RateAdjustMode | CT_SystemConst (LB=1469) | 1-调息日始用新利息 (分段计息) 等; 未导出 |
| 注20 (cb) | TradeType | (固定常量) | 1-匹配成交; 2-协商成交; 未导出 |
| 注21 (cb) | PricingMethod | CT_SystemConst (LB=1517) | 10-净价交易, 20-全价交易; 未导出 |
| 注22 (cb) | ConvStkAbbrName | (历史字段) | 上交所 2018-05-24 起停更, 仅保留历史; 未导出 |
| 注23 (cb) | ConvCode | (历史字段) | 同上, 已停更; 未导出 |
| 注24 (cb) | IfIssuedUnspec | (固定常量) | 1-是, 2-否 (注册制后区分公开与定向发行); 未导出 |
| 注1 (bc) | MainCode | (自映射) | 同一债券跨市场统一编码; 未导出 |
| 注2 (bc) | InnerCode | (自映射) | 同一债券跨市场每市场一码; 通过 cb.InnerCode 等价导出 |
| 注3 (bc) | CompanyCode | (说明) | ABS 展示原始权益人/发起机构代码, 其他展示发债人; 未导出 |
| 注4 (bc) | Currency | CT_SystemConst (LB=1068) | 1420-人民币元; 沪深可转债恒为 1420, 未导出 |
| 注5 (bc) | SecuMarket | CT_SystemConst (LB=201) | 83-上交所, 90-深交所; 已通过派生 `exchange` 体现 |
| 注6 (bc) | ListedSector | CT_SystemConst (LB=207) | 1-主板, 6-创业板 ...; 未导出 |
| 注7 (bc) | ListedState | CT_SystemConst (LB=1176) | 1-上市, 3-暂停, 5-终止, 9-其他; 未导出 (用 cb.LatestStatus) |
| 注8 (bc) | IssuerNature | CT_SystemConst (LB=1414) | 13-商业银行, 99-一般企业 ...; 未导出 |
| 注9 (bc) | IssuerCode | (说明) | 未导出 |
| 注10 (bc) | InterestEndDate | (派生说明) | 依次取实际到期日 / 债券截止日; 未导出 |
| 注11 (bc) | BondNature | CT_SystemConst (LB=1243) | 10-可转换债券 (本表恒定值); 未导出 |
| 注12 (bc) | BondTypeLevel1 | (固定常量) | 2200-可转债, 2300-分离交易可转债, 3500-可交换公司债券; 未导出 (用 cb.BondForm 等价) |
| 注13 (bc) | BondTypeLevel2 | (固定常量) | 2200-可转债, 2300-分离交易可转债; 未导出 |

## 已知限制

- [matrix-build 注意 2026-05-29] 本数据集为静态/当前快照或冻结快照。可转 OV/字典 matrix，但不得作为历史回测中的历史状态、历史归属或历史资格直接回填；需要历史状态时应寻找事件/区间源或重新按历史日期拉取。
