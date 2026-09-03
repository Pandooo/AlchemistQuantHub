# CRSP CIZ 2.0 数据合约

本参考只在首次接入、schema漂移或新增字段时读取。实际WRDS schema snapshot优先于本文候选名。

## 格式边界

CRSP已停止更新legacy FIZ/SIZ，正式主线使用CIZ 2.0。CIZ将旧版单一代码拆成可读字段，并把部分日行情、复权因子、distribution和delist拆到不同表。不得把旧版 `dsf/dsedist/dsedelist` 与CIZ字段无审计拼接。

官方参考：

- CRSP CIZ迁移公告：https://wrds-www.wharton.upenn.edu/pages/data-announcements/changes-to-crsp-data/
- CIZ 2.0数据库指南：https://www.crsp.org/wp-content/uploads/guides/CRSP_US_Stock_%26_Indexes_Database_Guide_Flat_File_Format_2.0.pdf
- SIZ到CIZ交叉表：https://www.crsp.org/crsp_pdf/crsp-us-stock-indexes-databases-siz-to-ciz-cross-reference-guide/
- WRDS MFA：https://wrds-www.wharton.upenn.edu/pages/about/log-in-to-wrds-using-two-factor-authentication/

## 候选表与必要字段

字段比较一律大小写不敏感；最终raw保留WRDS返回的真实列名。

### StkSecurityInfoHist

必要：`PERMNO`及身份有效期字段。

目标字段：

- `PERMNO/PERMCO`
- `SecInfoStartDt/SecInfoEndDt`
- `SecurityType/SecuritySubType/ShareType/USIncFlg/IssuerType`
- `PrimaryExch/TradingStatusFlg`
- `Ticker/CUSIP/SecurityNm/IssuerNm`

普通股分类由下游参数配置，初始推荐条件为美国注册普通股；ETF、ETN、基金、ADR/ADS、权证、right、unit、优先股、债券和unknown均保留在raw。

### StkDlySecurityData / StkDlySecurityPrimaryData

必要：`PERMNO/DlyCalDt`。

目标字段：

- nominal/primary OHLC与price flag
- `DlyRet/DlyRetx`
- `DlyVol`
- `DlyCap/DlyShrOut/DlyFloatShrQty`
- 交易/退市聚合flag

CIZ aggregate return可能已纳入delisting return。正式接入必须抽样核对 `DlyDelFlg`、`DlyRet` 与 `StkDelists.DelRet`，不得再次叠加DLRET造成双计。

### StkDlyCumulativeAdjFactor

必要：

- `PERMNO`
- `DlyCalDt`
- `DlyCumFacPr`
- `DlyCumFacShr`

模型样本以T为锚，只使用截至T已生效事件形成的相对因子。penny判定始终使用名义未复权close，不使用累计复权历史价。

### StkDistributions

自然键候选：`PERMNO + DisExDt + DisSeqNbr`。

目标字段：

- `DisOrdinaryFlg/DisType/DisFreqType/DisPaymentType/DisDetailType/DisTaxType`
- `DisDivAmt/DisFacPr/DisFacShr`
- `DisDeclareDt/DisExDt/DisRecordDt/DisPayDt`
- `DisPERMNO/DisPERMCO`

拆股、反拆、送股、rights、现金、换股等全部保留；下游按事件类型决定price/share/volume factor与total-return处理。

### StkDelists

必要：`PERMNO/DelistingDt/DelRet`。

目标字段：

- `DelRet/DelRetMissType`
- `DelActionType/DelStatusType/DelReasonType/DelPaymentType`
- `DelPERMNO/DelPERMCO`
- `DelNextDt/DelNextPrc/DelAmtDt/DelDivAmt`

`DelRetMissType`及CRSP特殊缺失状态必须原样保留。CIZ没有与legacy `DLRETX`完全等价的独立字段时，不得自行制造；应以CIZ字段为准并在matrix文档说明。

## Schema gate

schema snapshot至少检查：

1. CRSP schema有USAGE权限；
2. 五类核心数据均找到CIZ表；
3. necessary columns完整；
4. table/column清单SHA固定；
5. 记录WRDS/CRSP可见最大业务日期；
6. 记录订阅缺口和便利视图替代；
7. schema发生漂移时停止raw更新，先更新本参考、source contract和SPEC。

## Universe参数化边界

raw/matrix应提供足够状态，不实现具体策略阈值：

- `penny_price_threshold`
- `new_listing_min_sessions`
- `long_halt_min_sessions`
- 允许交易所集合
- 允许security/share type集合
- Chapter 11、OTC、退市预警的禁买/退出策略

阈值进入US ABCM的配置、run identity和审计产物，不进入CRSP原始事实。
