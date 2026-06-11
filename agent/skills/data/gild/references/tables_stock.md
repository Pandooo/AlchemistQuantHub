# A 股相关表映射

## ⚠️ P0 — 科创板数据分表 (2026-04-21 发现)

**本文档中所有以 `WHERE SecuCategory = 1 AND SecuMarket IN (83, 90)` 过滤的 SQL 模板, 实际上都只覆盖主板/创业板/中小板, 不含科创板 (688xxx/689xxx)**。原因: 聚源将科创板物理分表到独立的 `LC_STIB*` 系列 (product 489)。

**受影响表 (凡"不含科创板"标注或 LC_*/QT_* + SecuCategory=1 过滤)**:
LC_BalanceSheetAll / LC_IncomeStatementAll / LC_CashFlowStatementAll / LC_DIndicesForValuation / LC_MainSHListNew / LC_SHNumber / LC_Dividend / LC_ShareStru / LC_ExecutivesHoldings / LC_RewardStat / LC_LeaderPosition / LC_ExgIndustry / LC_SuppCustDetail / LC_FSPerformedLetters / LC_PerformanceForecast / LC_BalanceSheetPSCN / LC_IncomeStatementPSCN / LC_FSDerivedData / LC_SpecialTrade / LC_SuspendResumption / QT_DailyQuote / QT_PriceLimit / QT_StockAdjustFactor

**对应的 STIB 独立表**: 科创板 SQL 已内嵌到 `scripts/gild_export.py` DATASETS 的 `stib_sql_fn` 字段 (2026-04-28 升级, 原独立脚本已废弃)。

**硬约束**: 本文档中所有 SQL 模板**都不要手动放宽 WHERE 加入 SecuCategory=44**, 因为主表本身不含科创板数据。正确做法是**并拉 STIB 独立表**, 详见 SKILL.md "🚨 P0" 章节。

### STIB 表对应速查 (A 股主表 → 科创板独立表)

| 主表 | STIB 对应表 | 字段差异要点 | 补拉 key |
|------|------------|------------|---------|
| LC_StockArchives | LC_STIBStockArchives (2459) | Province→State, City→CityCode, LegalPersonRepr→LegalRepr, AExtendedAbbr→AShareAbbr; 无 AStockCode/InduCSRC; 独有 UnprofitableMark/SpecialVoteMark/RedChipMark/CreditCode | stock_basic |
| LC_BalanceSheetAll | LC_STIBBalanceSheet (2489) | 字段 235/237, 科目同名; 无 BulletinType | bs |
| LC_IncomeStatementAll | LC_STIBIncomeState (2500) | 同上, 170/175 字段 | is |
| LC_CashFlowStatementAll | LC_STIBCashFlowState (2505) | 同上, 173/174 字段 | cf |
| LC_FSDerivedData | LC_STIBDerivedData (2512) | 无 BulletinType, 排序改 EndDate+InfoPublDate | fin_derived |
| LC_BalanceSheetPSCN | LC_STIBBalanceSheetPS (2497) | ItemName→ProjectName, ItemCode→ItemType | notes_bs |
| LC_IncomeStatementPSCN | LC_STIBIncomeStatePS (2495) | 同上 | notes_is |
| LC_ExgIndustry | LC_STIBExgIndustry (2492) | IfPerformed→IfExecuted; 独有 EffectiveDate | industry_class |
| LC_FSPerformedLetters | LC_STIBPerformLetters (2506) | 较一致 | express |
| LC_PerformanceForecast | LC_STIBPerformForecast (2514) | 较一致 | forecast |
| LC_ShareStru | LC_STIBShareStru (2462) | 61/77 字段 (少 16) | share_stru |
| LC_ExecutivesHoldings | LC_STIBExeHoldReward (2451) | **无 Position 代码字段** (只有 PositionDescription), AnnualReward→TotalYearPay | exec_holdings |
| LC_RewardStat | LC_STIBRewardStat (2446) | 较一致 | reward_stat |
| LC_LeaderPosition | LC_STIBLeaderPosition (2470) | **无 CompanyCode**, 用 RID JOIN LC_STIBLeaderIntroduce (2458) 反查 | leader_position |
| LC_LeaderIntroduce | LC_STIBLeaderIntroduce (2458) | 22 列, 含 CompanyCode+LeaderName+PersonalCode | leader_introduce |
| LC_MainSHListNew | LC_STIBMainSHList (2513) | SHNo→SHSN, SHList→SHName, PCTOfFloatShares→PCTOfAFloatShares, SHKindCode→SHID; 独有 VotingRightsVol/PrefShareWithVotRight/RefinanceLoanShare (科创板差异化表决权) | top10_shareholders |
| LC_SHNumber | LC_STIBSHNumber (2488) | AHoldPropPAccount→AHoldProportionPAccount (字段缩写差异) | holder_num |
| QT_DailyQuote | LC_STIBDailyQuote (2443) | 字段同名 | stock_quote_1d |
| QT_PriceLimit | LC_STIBPriceLimit (3599) | 字段同名 | price_limit |
| QT_StockAdjustFactor | LC_STIBAdjustingFactor (2457) | 字段同名, 独有 RatioAdjustingFactor/AccuCashDivi | stock_adj_factor |
| LC_DIndicesForValuation | LC_STIBDIndiForValue (2508) | **PE→PETTM, DividendRatioLYR→DividendRatioTTM** | valuation_1d |
| LC_Dividend | LC_STIBDividend (2516) | 较一致 | dividend |
| LC_SuspendResumption | LC_STIBSuspendResume (2444) | **停/复牌拆成独立行** (SuspendResumpType=1/2), 主表合并模型不一致 | suspension |
| LC_SuppCustDetail | (不存在) | 聚源科创板库未落此表, 已联系数据提供商 | — |

### 跨市场表 (源表本身含科创板, 主表 WHERE 过滤掉)

这些表**本身收录科创板**, 但 `gild_export.py` 的 `WHERE sm.SecuCategory=1` 过滤把科创板剔除了。补拉用 `SUBSTR(SecuCode,1,3) IN ('688','689')` 精准拉回:

| 源表 | 主表 key | 补拉 key | 备注 |
|------|---------|---------|------|
| C_EX_Stock | analyst_rating | analyst_rating | 分析师评级 90d 统计 |
| C_EX_TargetPrice | analyst_target_price | analyst_target_price | 目标价 90d |
| C_EX_DataStock | consensus | consensus | 一致预期 |
| C_RR_ProfitForecast | profit_forecast | profit_forecast | 单篇研报盈利预测 |
| LC_FreeFloat | free_float | free_float | 自由流通股本 (源表是否含科创板待 probe 验证) |
| LC_SpecialTrade | st_history | st_history | 科创板无 ST 预期返回 0 行 |

---

## 1. 基本信息

### SecuMain — 证券主表
- **用途**: 所有证券的编码枢纽，获取 InnerCode ↔ SecuCode 映射
- **关联字段**: InnerCode (PK), CompanyCode
- **过滤条件**: `SecuCategory = 1 AND SecuMarket IN (83, 90)` (A 股)
- **核心字段**: SecuCode, SecuAbbr, SecuMarket, ListedDate, ListedState, ListedSector

### LC_StockArchives — 公司概况
- **用途**: A 股公司基本信息（联系方式、注册信息、行业分类等）
- **关联字段**: CompanyCode → SecuMain.CompanyCode
- **字段数**: 60
- **核心字段**:

| 字段 | 中文名 | 类型 | 说明 |
|------|--------|------|------|
| CompanyCode | 公司代码 | number(10) | 关联 SecuMain |
| ChiName | 公司中文名称 | varchar2(200) | |
| EstablishmentDate | 公司成立日期 | date | |
| LegalRepr | 法人代表 | varchar2(100) | |
| State | 省份 | number(10) | 常量 CT_SystemConst |
| InduCSRC | 证监会行业 | number(10) | 常量 CT_SystemConst |
| AShareAbbr | A股证券简称 | varchar2(100) | |
| AStockCode | A股证券代码 | varchar2(10) | |
| BriefIntroText | 公司简介 | clob | |

### 关联依赖

| 字段 | 关联表 | 关联字段 | 说明 |
|------|--------|---------|------|
| CompanyCode | **SecuMain** | CompanyCode | **必须** — 获取 SecuCode, exchange |
| State | LC_AreaCode | AreaInnerCode | 省份中文名（可选 LEFT JOIN） |
| InduCSRC | CT_IndustryType | IndustryNum (Standard=1) | 证监会行业分类名（可选 LEFT JOIN） |
| CityCode | LC_AreaCode | AreaInnerCode | 城市中文名（可选 LEFT JOIN） |

### 搬运 SQL — A股基本信息

```sql
SELECT
    sm.SecuCode        AS secu_code,
    sm.SecuAbbr        AS secu_abbr,
    CASE sm.SecuMarket WHEN 83 THEN 'SH' WHEN 90 THEN 'SZ' END AS exchange,
    sm.ListedDate      AS listed_date,
    sm.ListedState     AS listed_state,
    sa.ChiName         AS company_name,
    sa.EstablishmentDate AS setup_date,
    sa.State           AS province,         -- 省份编码，需 JOIN LC_AreaCode 解码
    sa.InduCSRC        AS industry_csrc,    -- 行业编码，需 JOIN CT_IndustryType 解码
    sa.LegalRepr       AS legal_repr,
    sa.AStockCode      AS a_stock_code
FROM SecuMain sm
JOIN LC_StockArchives sa ON sm.CompanyCode = sa.CompanyCode
WHERE sm.SecuCategory = 1
  AND sm.SecuMarket IN (83, 90)  -- 沪深 A 股
ORDER BY sm.SecuCode
```

> **注**: State/InduCSRC 导出为编码值。如需中文名，可额外 LEFT JOIN：
> - `LEFT JOIN LC_AreaCode ac ON sa.State = ac.AreaInnerCode` → `ac.AreaName`
> - `LEFT JOIN CT_IndustryType ci ON sa.InduCSRC = ci.IndustryNum AND ci.Standard = 1` → `ci.IndustryName`

**存储**: `.data/raw/gild/cn_eq_stock_basicinfo/all.parquet`

---

## 2. 财务报表

### LC_BalanceSheetAll — 资产负债表（新会计准则）
- **字段数**: 239
- **关联字段**: CompanyCode → SecuMain.CompanyCode
- **报告期**: EndDate
- **核心筛选**: `IfMerged = 1`（合并报表）, `IfAdjusted = 2`（调整前）
- **数据范围**: 1989-12-31 至今

**元数据字段**:

| 字段 | 中文名 | 说明 |
|------|--------|------|
| CompanyCode | 公司代码 | 关联 SecuMain |
| EndDate | 截止日期 | 报告期 (YYYY-MM-DD) |
| InfoPublDate | 信息发布日期 | 实际披露日期 |
| IfMerged | 是否合并 | 1=合并, 2=母公司 |
| IfAdjusted | 是否调整 | 1=调整前, 2=调整后 |
| AccountingStandards | 会计准则 | |
| EnterpriseType | 报表格式类型 | 1=一般, 2=银行, 3=券商, 4=保险 |

**核心科目（部分）**:

| 字段 | 中文名 |
|------|--------|
| CashEquivalents | 货币资金 |
| TotalCurrentAssets | 流动资产合计 |
| TotalFixedAsset | 固定资产合计 |
| IntangibleAssets | 无形资产 |
| GoodWill | 商誉 |
| TotalAssets | 资产总计 |
| TotalCurrentLiab | 流动负债合计 |
| TotalNonCurrentLiab | 非流动负债合计 |
| TotalLiab | 负债合计 |
| TotalShareholderEquity | 所有者权益合计 |
| MinorityEquity | 少数股东权益 |
| TotalLiabAndEquity | 负债和所有者权益合计 |

### LC_IncomeStatementAll — 利润表（新会计准则）
- **字段数**: 175
- **关联/过滤**: 同资产负债表

**核心科目（部分）**:

| 字段 | 中文名 |
|------|--------|
| TotalOperatingRevenue | 营业总收入 |
| OperatingRevenue | 营业收入 |
| OperatingCost | 营业成本 |
| OperatingProfit | 营业利润 |
| TotalProfit | 利润总额 |
| IncomeTaxExpense | 所得税费用 |
| NetProfit | 净利润 |
| NPParentCompanyOwners | 归属于母公司所有者的净利润 |
| BasicEPS | 基本每股收益 |
| DilutedEPS | 稀释每股收益 |

### LC_CashFlowStatementAll — 现金流量表（新会计准则）
- **字段数**: 182
- **关联/过滤**: 同资产负债表

**核心科目（部分）**:

| 字段 | 中文名 |
|------|--------|
| GoodsSaleServiceRenderCash | 销售商品、提供劳务收到的现金 |
| SubTotalOperateCashInflow | 经营活动现金流入小计 |
| SubTotalOperateCashOutflow | 经营活动现金流出小计 |
| NetOperateCashFlow | 经营活动产生的现金流量净额 |
| SubTotalInvestCashInflow | 投资活动现金流入小计 |
| SubTotalInvestCashOutflow | 投资活动现金流出小计 |
| NetInvestCashFlow | 投资活动产生的现金流量净额 |
| SubTotalFinanceCashInflow | 筹资活动现金流入小计 |
| SubTotalFinanceCashOutflow | 筹资活动现金流出小计 |
| NetFinanceCashFlow | 筹资活动产生的现金流量净额 |
| CashEquivalentIncrease | 现金及现金等价物净增加额 |

### 关联依赖（三张表通用）

| 字段 | 关联表 | 说明 |
|------|--------|------|
| CompanyCode | **SecuMain** | **必须** — 获取 SecuCode, exchange |
| IfMerged | CT_SystemConst (LB=1189) | 1=合并, 2=母公司 → WHERE 筛选 |
| IfAdjusted | CT_SystemConst (LB=1188) | 1=是, 2=否 → WHERE 筛选 |
| AccountingStandards | CT_SystemConst (LB=1455) | 1=新准则(2007), 9=旧 → WHERE 筛选 |
| EnterpriseType | CT_SystemConst (LB=1414) | 13=银行, 31=券商, 35=保险, 99=一般 → 导出原值 |

### 搬运 SQL — 财务报表

```sql
-- 资产负债表 (按年导出: WHERE YEAR(EndDate) = {year})
SELECT
    sm.SecuCode           AS secu_code,
    CASE sm.SecuMarket WHEN 83 THEN 'SH' WHEN 90 THEN 'SZ' END AS exchange,
    bs.EndDate            AS end_date,
    bs.InfoPublDate       AS info_pub_date,
    bs.IfMerged           AS if_merged,
    bs.EnterpriseType     AS enterprise_type,  -- LB=1414: 99=一般,13=银行,31=券商,35=保险
    bs.CashEquivalents, bs.TotalCurrentAssets, bs.TotalAssets,
    bs.TotalCurrentLiab, bs.TotalNonCurrentLiab, bs.TotalLiab,
    bs.TotalShareholderEquity, bs.MinorityEquity
    -- ... 其余字段根据需要添加
FROM LC_BalanceSheetAll bs
JOIN SecuMain sm ON bs.CompanyCode = sm.CompanyCode
WHERE sm.SecuCategory = 1 AND sm.SecuMarket IN (83, 90)
  AND bs.IfMerged = 1       -- 合并报表 (LB=1189)
  AND bs.IfAdjusted = 2     -- 调整前 (LB=1188)
  AND YEAR(bs.EndDate) = {year}
ORDER BY sm.SecuCode, bs.EndDate
```

**存储结构**:
```
.data/raw/gild/cn_eq_stock_fininfo/
├── bs/MRQ/{year}.parquet    # 资产负债表 (时点值)
├── is/MRQ/{year}.parquet    # 利润表 (年初至今累计)
└── cf/MRQ/{year}.parquet    # 现金流量表 (年初至今累计)
```

---

## 3. 财务报表附注

> **注意**: 数据字典 API 分类树 (ID=138) 仅返回 8 张表，但实际存在 20+ 张附注明细表。
> 完整结构需查看数据字典页面中的关系图 (见 `_raw/fininfo_notes_structure.png`)。
> 表 ID 集中在 412-438 范围，另有 2387/2393/2607 三张新版表。

### 附注体系概览

聚源附注分为**两代**:
- **旧版** (ID 412-438): 按科目拆分的独立表，每张表一个科目（如货币资金、应收账款）
- **新版** (ID 2387/2393): 中国会计准则统一格式，行式存储（一张表覆盖所有科目）

**推荐**: 新版表 (PSCN) 结构更统一，适合批量处理；旧版表字段更丰富，适合深度分析。

### 旧版 — 资产负债表附注 (按科目拆分)

| ID | 表名 | 中文名 | 字段数 |
|----|------|--------|-------|
| 436 | LC_BalanceSheetPS | 资产负债表附注（总表） | 24 |
| 421 | LC_MoneyFunds | 货币资金 | 14 |
| 433 | LC_TradingFinancialAssets | 交易性金融资产 | 13 |
| 420 | LC_AccountReceivable | 应收账款 | 73 |
| 423 | LC_Prepayment | 预付帐款 | 43 |
| 417 | LC_OtherReceivables | 其他应收款 | 73 |
| 418 | LC_Inventory | 存货 | 37 |
| 432 | LC_AvailableForSaleFS | 可供出售金融资产 | 13 |
| 434 | LC_HTMInvestment | 持有至到期投资 | 13 |
| 431 | LC_IntangibleAssetNew | 无形资产 | 27 |
| 435 | LC_FixedAssetsDepreciation | 固定资产及折旧明细 | 36 |
| 437 | LC_OtherAssets | 其他资产 | 20 |
| 419 | LC_AccountPayable | 应付帐款 | 43 |
| 424 | LC_Advances | 预收帐款 | 43 |
| 413 | LC_OtherPayables | 其他应付款 | 46 |
| 430 | LC_WagesPayable | 应付职工薪酬 | 15 |
| 422 | LC_CapitalReserve | 资本公积 | 32 |
| 427 | LC_SurplusReserve | 盈余公积 | 17 |
| 428 | LC_AssetDevalProviNew | 资产减值准备 | 21 |

### 旧版 — 利润表附注

| ID | 表名 | 中文名 | 字段数 |
|----|------|--------|-------|
| 438 | LC_IncomeStatementPS | 利润表附注（总表） | 13 |
| 412 | LC_FinancialExpense | 财务费用 | 27 |
| 429 | LC_FairValueChangeIncome | 公允价值变动收益 | 12 |

### 新版 — 中国会计准则统一格式

#### LC_BalanceSheetPSCN (2393) — 资产负债表附注
- **字段数**: 26
- **结构**: 行式存储（每行一个附注项目），非列式
- **优势**: 一张表覆盖所有科目，统一 ItemCategory + ItemCode 编码

| 字段 | 中文名 | 说明 |
|------|--------|------|
| CompanyCode | 公司代码 | |
| EndDate | 截止日期 | |
| ItemCategory | 附注类别 | 常量 |
| ItemCode | 附注项目编码 | 常量 |
| ItemName | 附注项目名称 | |
| OpeningBalance | 期初余额 | |
| EndingBalance | 期末余额 | |
| CurrentIncrease | 本期增加 | |
| CurrentDecrease | 本期减少 | |

#### LC_IncomeStatementPSCN (2387) — 利润表附注
- **字段数**: 17
- **结构**: 同上，行式存储

### 其他

#### LC_IntangibleAsset (426) — 主营业务与产品_工业产权等无形资产
- **字段数**: 12

#### LC_IntAssetsDetail (2607) — 公司研发投入与产出
- **字段数**: 22
- **核心字段**: ExpensedRDInput (费用化研发), CapitalizedRDInput (资本化研发), TotalRDInput (研发总投入), RDStaffNum (研发人员数)

**存储**: `.data/raw/gild/cn_eq_stock_fininfo/notes/{year}.parquet`

---

## 3.5 主营业务构成

### LC_MainOperIncome (361) — 主营业务构成 (按行业/产品/地区)

- **字段数**: 37
- **关联字段**: CompanyCode → SecuMain.CompanyCode
- **报告期**: EndDate
- **数据范围**: 1998-12-31 至今
- **覆盖范围**: 主板/创业板/中小板（**不含科创板，且聚源无对应 STIB 表**）
- **口径筛选**: IfMerged=1（合并报表）+ IfAdjusted=2（未调整），与三张报表保持一致
- **更新频率**: 季更新（季报/半年报/年报）

**分类方式 Classification (CT_SystemConst LB=1046)**:

| DM | 中文名 |
|----|-------|
| 10 | 按行业 |
| 20 | 按产品 |
| 30 | 按地区 ← global_pricing_power_v2 主要关注 |

**关键字段**:

| 字段 | 中文名 | 说明 |
|------|--------|------|
| Classification | 分类方式 | 10=按行业 20=按产品 30=按地区 |
| Project | 经营项目名称 | 地区/产品名称原文，如"境内""中国境外""海外"等 |
| RegionAndBusiness | 地区与业务性质 | **暂不维护，实际可能全 NULL**，策略端通过 Project 文本判断 |
| SN | 序号 | 同一 EndDate+Classification 下的行序 |
| Level | 所属层级 | 0=合计 1=一级 2=二级 99=其中项(不参与求和) |
| MainOperIncome | 主营业务收入(元) | 核心字段 |
| MainOperCost | 主营业务成本(元) | |
| GrossProfit | 毛利率 | |
| InfoPublDate | 信息发布日期 | PIT 时间戳，**可能为 NULL** |

**注意**:
- InfoPublDate 可能为 NULL（无 PIT 信息），需下游做 fallback 或过滤
- Level=99 为"其中项"，**不参与合计运算**，下游需特殊处理
- 数据量预估：~200K 行 / 全历史

**存储**: `.data/raw/gild/cn_eq_stock_main_oper_income/{year}.parquet`

**gild_export.py key**: `main_oper_income`

---

## 4. 业绩快报与业绩预告

### LC_FSPerformedLetters (2266) — 业绩快报(全)
- **字段数**: 107
- **关联字段**: CompanyCode → SecuMain.CompanyCode
- **报告期**: EndDate
- **数据范围**: 2003-12-31 至今
- **特点**: 包含本期值、上年同期值、期初值、同比变动 4 组数据

**元数据字段**:

| 字段 | 中文名 | 说明 |
|------|--------|------|
| CompanyCode | 公司代码 | 关联 SecuMain |
| InfoPublDate | 信息发布日期 | PIT 关键字段 |
| EndDate | 截止日期 | 报告期 |
| Mark | 合并调整标志 | 固定=2(合并未调整) |
| PeriodMark | 日期标志 | 2=季度, 3=期末累计 |
| IfNew | 是否最新 | 1=是, 2=否 |

**核心本期值字段**:

| 字段 | 中文名 |
|------|--------|
| OperatingRevenue | 营业总收入/营业收入/主营业务收入(元) |
| OperatingProfit | 营业利润(元) |
| TotalProfit | 利润总额(元) |
| NPParentCompanyOwners | 归属母公司净利润(元) |
| NetProfitCut | 扣除非经常性损益后归母净利润(元) |
| BasicEPS | 基本每股收益 |
| ROE | 净资产收益率(摊薄)(%) |
| WROE | 净资产收益率(加权)(%) |
| TotalAssets | 总资产(元) |
| SEWithoutMI | 归属母公司股东权益(元) |
| NAPS | 每股净资产(元) |

**同比变动字段**: 对应本期值均有 YOY 后缀同比字段

### 关联依赖

| 字段 | 关联表 | 说明 |
|------|--------|------|
| CompanyCode | **SecuMain** | **必须** — 获取 SecuCode, exchange |
| InfoSourceCode | CT_SystemConst (LB=2181) | 120107=业绩快报, 120108=更正后 |
| PeriodMark | CT_SystemConst (LB=1074) | 2=季度, 3=期末累计 |
| IfNew | CT_SystemConst (LB=999) | 1=是, 2=否 |

**存储**: `.data/raw/gild/cn_eq_stock_express/{year}.parquet`

---

### LC_PerformanceForecast (223) — 业绩预告
- **字段数**: 30
- **关联字段**: CompanyCode → SecuMain.CompanyCode
- **报告期**: EndDate (预计目标报告期)
- **数据范围**: 1998-12-31 至今
- **特点**: 包含预告类型、预计净利润/收入/EPS 的上下限范围

**核心字段**:

| 字段 | 中文名 | 说明 |
|------|--------|------|
| CompanyCode | 公司代码 | 关联 SecuMain |
| InfoPublDate | 信息发布日期 | PIT 关键字段 |
| EndDate | 业绩预计报告期 | 预告目标期 |
| ForcastType | 业绩预计类型 | LB=1158: 1=预亏 3=预盈 4=预增 7=减亏 8=预降 |
| ForecastObject | 预计对象 | LB=1505: 10=累计利润 20=累计收入 30=累计EPS |
| EProfitFloor | 预计净利润起始(元) | 利润类指标 |
| EProfitCeiling | 预计净利润截止(元) | 利润类指标 |
| LastProfit | 上年同期净利润(元) | 利润类指标 |
| EGrowthRateFloor | 预计幅度起始(披露)(%) | 原始披露值 |
| EGrowRateFloorC | 预计幅度起始(计算)(%) | 聚源计算值 |
| EGrowthRateCeiling | 预计幅度截止(披露)(%) | 原始披露值 |
| EGrowthRateCeilC | 预计幅度截止(计算)(%) | 聚源计算值 |
| EEarningFloor / EEarningCeiling | 预计收入起始/截止(元) | 收入类指标 |
| EEPSFloor / EEPSCeiling | 预计EPS起始/截止(元) | EPS类指标 |

**废弃字段** (不导出): AnnouncementTag, ForcastReason, NPYOYConsistentForecast

### 关联依赖

| 字段 | 关联表 | 说明 |
|------|--------|------|
| CompanyCode | **SecuMain** | **必须** — 获取 SecuCode, exchange |
| ForcastType | CT_SystemConst (LB=1158) | 预告类型中文名 |
| ForecastObject | CT_SystemConst (LB=1505) | 预告对象中文名 |

**存储**: `.data/raw/gild/cn_eq_stock_forecast/{year}.parquet`

---

## 5. 股本结构与市值

### LC_ShareStru (302) — 公司股本结构变动
- **字段数**: 80
- **关联字段**: CompanyCode → SecuMain.CompanyCode
- **截止日期**: EndDate (每次股本变动一条记录)
- **数据范围**: 1990-12-10 至今
- **更新频率**: 不定时更新

**核心字段**:

| 字段 | 中文名 | 说明 |
|------|--------|------|
| TotalShares | 总股本(股) | |
| Ashares | A股(股) | |
| AFloats | 流通A股(股) | |
| RestrictedAShares | 有限售流通A股(计算)(股) | 聚源依据股权登记日计算 |
| NonResiSharesJY | 无限售流通A股(计算)(股) | 聚源计算 |
| RestrictAShareP | 有限售流通A股(披露)(股) | 公告原始披露 |
| NonRestrictedShares | 无限售流通A股(披露)(股) | 公告原始披露 |
| NonListedShares | 未流通A股(股) | |
| BsharesTotal | B股(股) | |
| Hshares | H股(股) | |
| RestrictedShares | 有限售条件流通股(股) | 股改后披露格式 |
| ManagementShares | 高管股(股) | |
| ForeignHolding | 外资持股(股) | |
| FloatShare | 流通股份(股) | 股改前披露格式 |
| ChangeType | 变动原因类别 | LB=1022: 1=A股发行, 2=B股发行, ... |
| ChangeReason | 变动原因说明 | |

### 关联依赖

| 字段 | 关联表 | 说明 |
|------|--------|------|
| CompanyCode | **SecuMain** | **必须** — 获取 SecuCode, exchange |
| ChangeType | CT_SystemConst (LB=1022) | 变动原因中文名 |
| ParValueCurrencyUnit | CT_SystemConst (LB=1068) | 面值货币单位 |

**存储**: `.data/raw/gild/cn_eq_stock_sharestru/all.parquet`

---

### LC_FreeFloat (2555) — 自由流通股本
- **字段数**: 22
- **关联字段**: InnerCode → SecuMain.InnerCode
- **变动日期**: ChangeDate
- **数据范围**: 2005-01-01 至今
- **更新频率**: 日更新

**核心字段**:

| 字段 | 中文名 | 说明 |
|------|--------|------|
| TotalAShare | A股总股本(股) | |
| AFloats | 流通A股(股) | |
| InactiveFloats | 非自由流通股本(股) | |
| GovInactFloats | 国有股东持有非自由流通股本(股) | |
| NonGovInactFLoats | 境内非国有股东持有非自由流通股本(股) | |
| ForgnInactFloats | 外资股东持有非自由流通股本(股) | |
| FreeFloats | 自由流通股本(股) | 实际可交易的流通股 |
| FreeFloatRatio | 自由流通比例(%) | = FreeFloats / TotalAShare × 100 |
| AdjFreeFloatRatio | 自由流通比例(归档后)(%) | 按规则分级靠档 |
| AdjFreeFloats | 自由流通股本(归档后)(股) | = TotalAShare × AdjFreeFloatRatio |
| ChangeType | 变动类型 | LB=2222: 1=新股上市, 2=增发, ... |
| IfCompBhv | 是否公司行为 | 1=公司行为, 2=非公司行为 |

### 关联依赖

| 字段 | 关联表 | 说明 |
|------|--------|------|
| InnerCode | **SecuMain** | **必须** — 获取 SecuCode, exchange |
| ChangeType | CT_SystemConst (LB=2222) | 变动类型中文名 |

**存储**: `.data/raw/gild/cn_eq_stock_freefloat/all.parquet`

---

### LC_DIndicesForValuation (276) — 公司估值分析日指标
- **字段数**: 51
- **关联字段**: InnerCode → SecuMain.InnerCode
- **日期**: TradingDay (日度)
- **数据范围**: 1990-12-19 至今 (A股，不含科创板)
- **更新频率**: 日更新

**市值字段**:

| 字段 | 中文名 | 计算公式 |
|------|--------|---------|
| TotalMV | 总市值 | 收盘价 × 最新总股本 |
| TotalMV2 | 公司总市值 | A股价×A股 + B股价×B股×汇率 + H股价×H股×汇率 + NPS×其余 |
| TotalASMV | A/B股总市值 | A股价×A股合计 |
| NegotiableMV | A/B股流通市值 | A股价×流通A股 |

**估值字段**:

| 字段 | 中文名 | 说明 |
|------|--------|------|
| PELYR | 静态市盈率 | 总市值 / 去年净利润 |
| PE | 滚动市盈率(TTM) | 总市值 / 最近4季净利润 |
| PETTMCut | 扣非后滚动市盈率 | 总市值 / 最近4季扣非净利润 |
| ForwardPEQA | 动态市盈率(季度外推) | |
| ForwardPEHR | 动态市盈率(历史占比) | |
| PEG | PEG | PE_TTM / 3年EPS复合增长率 |
| PB | 市净率 MRQ | 总市值 / 最新定报净资产 |
| PBLF | 市净率 LF | 总市值 / 最新公告净资产 |
| PS / PSTTM | 静态/滚动市销率 | |
| PCF / PCFTTM | 静态/滚动市现率(经营现金流) | |
| DividendRatioLYR | 静态股息率(%) | |
| DividendRatio | 滚动股息率(%) | |
| EnterpriseValueW | 企业价值(含货币) | 公司总市值+负债-无息负债 |
| EnterpriseValueN | 企业价值(剔除货币) | 同上-货币资金 |
| EVToEBITDA | 企业价值倍数 | |

### 关联依赖

| 字段 | 关联表 | 说明 |
|------|--------|------|
| InnerCode | **SecuMain** | **必须** — 获取 SecuCode, exchange |

### tushare 交叉验证映射

| 聚源字段 | tushare字段 | 说明 |
|---------|-----------|------|
| TotalMV | total_mv | 总市值 (聚源单位:元, tushare:万元) |
| NegotiableMV | circ_mv | 流通市值 (聚源单位:元, tushare:万元) |
| PE | pe_ttm | 滚动市盈率 |
| PELYR | pe | 静态市盈率 |
| PB | pb | 市净率 |
| PSTTM | ps_ttm | 滚动市销率 |
| DividendRatio | dv_ttm | 滚动股息率 |

> **注意**: 聚源市值单位为元，tushare 为万元，交叉验证时需除以 10000。

**存储**: `.data/raw/gild/cn_eq_stock_valuation_1d/{year}.parquet`

---

## 6. 人力资源（管理层薪酬与任职）

### LC_ExecutivesHoldings (216) — 公司报告期管理层持股及报酬
- **字段数**: 39
- **关联字段**: CompanyCode → SecuMain.CompanyCode
- **报告期**: EndDate
- **数据范围**: 1989-12-31 至今
- **更新频率**: 季更新

**核心字段**:

| 字段 | 中文名 | 说明 |
|------|--------|------|
| CompanyCode | 公司代码 | 关联 SecuMain |
| InfoPublDate | 信息发布时间 | 公告日 |
| EndDate | 截止日期 | 报告期 |
| LeaderName | 领导姓名 | |
| PositionDescription | 职位描述 | 文本 (如"总经理、代财务总监") |
| Position | 职位 | LB=1182: 1=董事长, 10=总经理/总裁, 15=财务总监/总会计师 |
| IfIn | 在任与否 | LB=999: 1=是, 2=否 |
| ShareAmount | 期末持股数(股) | |
| AnnualReward | 年度报酬/报酬总额(元) | **核心: 现金报酬** |
| CurrencyUnit | 货币单位 | LB=1068 |
| IfOtherPay | 是否在股东单位领取报酬 | LB=999 |

### 关联依赖

| 字段 | 关联表 | 说明 |
|------|--------|------|
| CompanyCode | **SecuMain** | **必须** — 获取 SecuCode, exchange |
| Position | CT_SystemConst (LB=1182) | 职位代码名称 |
| CurrencyUnit | CT_SystemConst (LB=1068) | 货币单位名称 |

**存储**: `.data/raw/gild/cn_eq_stock_exec_holdings/{year}.parquet`

---

### LC_RewardStat (218) — 公司管理层报酬统计
- **字段数**: 14
- **关联字段**: CompanyCode → SecuMain.CompanyCode
- **报告期**: EndDate
- **数据范围**: 2001-12-31 至今
- **更新频率**: 季更新

**核心字段**:

| 字段 | 中文名 | 说明 |
|------|--------|------|
| CompanyCode | 公司代码 | 关联 SecuMain |
| InfoPublDate | 信息发布日期 | 公告日 |
| EndDate | 截止日期 | 报告期 |
| TotalYearPay | 报酬总额(元) | 管理层薪酬总额 |
| NumPayManagers | 领取报酬的管理层人数 | |
| High3Directors | 前三名董事报酬(元) | **→ SPEC: Salary_3_Director** |
| High3Managers | 前三名高管报酬(元) | **→ SPEC: Salary_3_Executives** |
| TotalIndeSupeYearPay | 独立董事津贴(元/人) | |
| TotalIndeSubsidy | 独立董事津贴总额(元) | |

**存储**: `.data/raw/gild/cn_eq_stock_reward_stat/all.parquet`

---

### LC_LeaderPosition (221) — 公司领导人任职情况
- **字段数**: 17
- **关联字段**: CompanyCode → SecuMain.CompanyCode
- **数据范围**: 全历史
- **更新频率**: 不定时更新

**核心字段**:

| 字段 | 中文名 | 说明 |
|------|--------|------|
| CompanyCode | 公司代码 | 关联 SecuMain |
| LeaderName | 姓名 | |
| PersonalCode | 人员编码 | 跨公司追踪同一人 |
| Position | 职位名称 | 文本 (公告原始披露值) |
| PositionCode | 职位代码 | LB=1182: **1=董事长, 10=总经理/总裁, 15=财务总监** |
| PositionType | 职位类别 | LB=1420: 10=董事会, 20=监事会, 30=经营层 |
| BeginningDate | 任职起始日 | **→ SPEC: begin_date** |
| EndDate | 任职截止日 | **→ SPEC: end_date** |
| ChangeType | 变动原因类别 | LB=1338: 10=委任, 21=辞职, 40=换届, 等 |
| IfPosition | 在任与否 | 1=在任, 2=离任, 3=候选, 4=候选未当选 |

### PositionCode 枚举 (LB=1182, SPEC CEO/CFO/CHA 映射)

| 代码 | 职位 | SPEC 角色映射 |
|------|------|-------------|
| 1 | 董事长 | **CHA** |
| 2 | 副董事长 | — |
| 3 | 董事 | — |
| 4 | 独立董事 | — |
| 5 | 董事会秘书 | — |
| 10 | 总经理/总裁 | **CEO** |
| 15 | 财务总监/总会计师 | **CFO** |

> **注**: SPEC §2.2 中 CEO/CFO 还包含更多文本变体 (如"代CEO", "首席财务官" 等)。
> 可先用 PositionCode 做主映射，再用 Position 文本字段补充匹配。

**存储**: `.data/raw/gild/cn_eq_stock_leader_position/all.parquet`

---

### LC_LeaderIntroduce (220) — 公司领导人介绍
- **字段数**: 22
- **关联字段**: CompanyCode → SecuMain.CompanyCode
- **更新频率**: 不定时更新

**核心字段**:

| 字段 | 中文名 | 说明 |
|------|--------|------|
| LeaderName | 姓名 | |
| PersonalCode | 人员编码 | 跨公司追踪 |
| Position | 职位 | LB=1182 |
| LeaderGender | 性别 | LB=1234: 1=男, 2=女 |
| BirthYM | 出生年月 | |
| LeaderDegree | 学历 | LB=1154 |
| InDate | 上任日期 | |
| OffDate | 离任日期 | |
| Background | 背景介绍 | CLOB (不导出) |

> 该表为领导人简历快照，适合补充分析；核心任职变动跟踪以 LC_LeaderPosition 为准。

---

## 7. 股东与股本（前十大股东）

### LC_MainSHListNew (314) — 股东名单(新)
- **字段数**: 65
- **关联字段**: CompanyCode → SecuMain.CompanyCode
- **截止日期**: EndDate (报告期末)
- **数据范围**: 1992-06-30 至今
- **更新频率**: 不定时更新

**核心字段**:

| 字段 | 中文名 | 说明 |
|------|--------|------|
| CompanyCode | 公司代码 | 关联 SecuMain |
| EndDate | 截止日期 | 报告期 |
| InfoPublDate | 信息发布日期 | 公告日 |
| InfoTypeCode | 信息类别编码 | **1=前十大股东, 2=前十流通股东** |
| SHNo | 股东排名 | 1~10 |
| SHList | 股东名称 | 公告原始披露值 |
| SHAttribute | 股东属性 | LB=1783: 1=自然人, 2=企业, 3=证券品种 |
| HoldSum | 持股数(股) | **→ SPEC: hold_amount** |
| PCTOfTotalShares | 占总股本比例(%) | **→ SPEC: hold_ratio** |
| PCTOfFloatShares | 占流通A股比例(%) | |
| HoldChangeType | 持股变动类型 | 1=不变, 2=增加, 3=减少, 4=新进 |
| HoldSumChange | 持股数量增减(股) | |

**存储**: `.data/raw/gild/cn_eq_stock_top10holders/{year}.parquet`

---

### LC_SHNumber (308) — 股东户数

- **字段数**: 71
- **关联字段**: CompanyCode → SecuMain.CompanyCode
- **截止日期**: EndDate (报告期末, 季度频率)
- **数据范围**: 1991-01-01 至今
- **更新频率**: 不定时更新（随季报披露）
- **描述**: 反映公司全体股东、A股、B股、H股、CDR 股东的持股情况及历史变动
- **计算公式**（聚源已预计算）:
  1. 户均持股比例 = (股本 / 股东总户数) / 股本 × 100%
  2. 相对上一期报告期户均持股比例变化 = 本期 - 上期
  3. 户均持股数季度增长率 = (本季度 / 上季度 − 1) × 100%

**核心字段（A 股口径）**:

| 字段 | 中文名 | 说明 |
|------|--------|------|
| CompanyCode | 公司代码 | 关联 SecuMain |
| EndDate | 截止日期 | 报告期末 |
| InfoPublDate | 信息发布日期 | PIT 用 |
| ASHNum | A股股东户数 | 单位: 户 |
| AAverageHoldSum | A股户均持股数 | 股/户 |
| **AHoldProportionPAccount** | **A股户均持股比例(%)** | **→ SPEC: holder_avgpctchange 的原料字段** |
| AProportionChange | A股户均比例环比变化 | 已计算 |
| AAvgHoldSumGRQuarter | A股户均持股数季度增长率 | % |
| AAvgHoldSumGRHalfAYear | A股户均持股数半年增长率 | % |

**全体股东口径（备查）**: SHNum / AverageHoldSum / HoldProportionPAccount / ProportionChange 等同名去 A 前缀。

**无限售 A 股口径**: AF 前缀 (AFAverageHoldSum / AFHoldProportionPAccount 等)。

**存储**: `.data/raw/gild/cn_eq_stock_holdnum/{year}.parquet`

**应用**: research/factor/stacking_ensemble_alpha 因子 holder_avgpctchange = YoY(AHoldProportionPAccount)

---

## 8. 日行情与复权因子

### QT_DailyQuote (5) + QT_StockAdjustFactor (2627) — 合并导出
- **源表**: QT_DailyQuote (日行情, 13列) LEFT JOIN QT_StockAdjustFactor (复权因子, 7列)
- **关联字段**: InnerCode → SecuMain.InnerCode
- **日期字段**: TradingDay
- **数据范围**: 1990-12-19 至今
- **更新频率**: 日更新
- **合并策略**: LEFT JOIN on (InnerCode, TradingDay = ExDiviDate)，用 `LAST_VALUE IGNORE NULLS` 窗口函数将复权因子从除权日向后填充到每个交易日，NVL 默认 1（未发生过除权的股票）
- **用法**: 后复权价 = close_price × adj_factor

**导出字段**:

| 导出列名 | 源字段 | 类型 | 说明 |
|----------|--------|------|------|
| secu_code | SecuMain.SecuCode | varchar | 证券代码 |
| secu_abbr | SecuMain.SecuAbbr | varchar | 证券简称 |
| exchange | SecuMain.SecuMarket | varchar | SH/SZ |
| trading_day | QT_DailyQuote.TradingDay | date | 交易日 |
| prev_close | PrevClosePrice | number(10,4) | 昨收盘(元) |
| open_price | OpenPrice | number(10,4) | 今开盘(元) |
| high_price | HighPrice | number(10,4) | 最高价(元) |
| low_price | LowPrice | number(10,4) | 最低价(元) |
| close_price | ClosePrice | number(10,4) | 收盘价(元) |
| turnover_volume | TurnoverVolume | number(20,0) | 成交量(股) |
| turnover_value | TurnoverValue | number(19,4) | 成交金额(元) |
| turnover_deals | TurnoverDeals | number(10) | 成交笔数 |
| adj_factor | QT_StockAdjustFactor.AdjustingFactor | number(19,6) | 比例复权因子 (逐日填充, 默认1) |

**存储**: `.data/raw/gild/cn_eq_stock_quote_1d/{year}.parquet`

---

## 9. 股票涨跌停价

### QT_PriceLimit (3305)
- **源表**: QT_PriceLimit (涨跌停价, 15列)
- **关联字段**: InnerCode → SecuMain.InnerCode
- **日期字段**: TradingDay
- **数据范围**: 1990-12-19 至今
- **更新频率**: 日更新 (盘前提供)
- **信息来源**: 上交所/深交所/北交所每日盘前信息接口文件
- **导出键**: `price_limit`

**核心字段**:

| 字段 | 源字段 | 类型 | 说明 |
|------|--------|------|------|
| secu_code | SecuMain.SecuCode | varchar | 证券代码 |
| exchange | SecuMain.SecuMarket | varchar | SH/SZ |
| trading_day | QT_PriceLimit.TradingDay | date | 交易日 |
| prev_close | PrevClosePrice | number(19,4) | 前收盘(元) |
| up_limit | PriceCeiling | number(19,4) | 涨停价(元) |
| down_limit | PriceFloor | number(19,4) | 跌停价(元) |

**存储**: `.data/raw/gild/cn_eq_stock_price_limit/{year}.parquet`

---

## 10. 融资与分红

### LC_Dividend — 公司分红
- **用途**: A股历次分红预案及实施，含派现、送股、转增、面值拆分
- **关联字段**: InnerCode → SecuMain.InnerCode
- **数据范围**: 1990-12-31 至今
- **更新频率**: 不定时
- **维度**: 以分红事件为维度，一次分红一条记录
- **关键常量**:
  - EventProcedure (LB=1059): 1000=意向, 1001=预案, 1004=决案, 3131=方案实施, 3305=放弃
  - IfDividend: 0=否, 1=是, 8=对价, 24=重整计划, 25=特殊分红, 26=面值拆分, 99=其他分红

**核心字段**:

| 字段 | 中文名 | 类型 | 说明 |
|------|--------|------|------|
| InnerCode | 证券内部编码 | number(10) | → SecuMain |
| EndDate | 截止日期 | date | 分红对应的财务年度截止日 |
| EventProcedure | 事件进程 | number(10) | 3131=方案实施 |
| IfDividend | 是否分红 | number(10) | 1=是, 26=面值拆分 |
| BonusShareRatio | 送股比例 | number(18,8) | 10送X |
| TranAddShareRaio | 转增股比例 | number(18,8) | 10转增X |
| CashDiviRMB | 派现(含税) | number(18,8) | 10派X元(人民币) |
| ActualCashDiviRMB | 实派(税后) | number(18,8) | 10派X元(人民币) |
| RightRegDate | 股权登记日 | date | |
| ExDiviDate | 除权除息日 | date | |
| ExDiviRefPrice | 除权除息参考价 | number(19,8) | 元 |
| BonusShareArrivalDate | 送转股到账日 | date | |
| BonusShareListDate | 送转股上市日 | date | |
| ToAccountDate | 股息到帐日 | date | |
| DiviBase | 分红股本基数 | number(16,0) | 股 |
| SharesAfterDivi | 送转后总股本 | number(16,0) | 股 |
| TotalCashDiviComRMB | 公司合计派现金额 | number(19,4) | 元 |
| BonusSHRatioAdjusted | 送股比例(除权价用) | number(18,8) | |
| TranAddRatioAdjusted | 转增比例(除权价用) | number(18,8) | |
| CashDiviRMBAdjusted | 派现(除权价用) | number(18,8) | |

**存储**: `.data/raw/gild/cn_eq_stock_dividinfo/all.parquet`

---

## 11. 分析师评级（评级统计 + 目标价）

> 以下两张表均为聚源预计算的统计表（非原始研报流水），按统计截止日 EndDate 每日更新。
> 统计窗口仅取 **StatisPeriod=90, StatisType='d'**（90日滚动），SPEC 约定口径。
> 关联键为 **InnerCode → SecuMain.InnerCode**（不同于财务表的 CompanyCode）。

### C_EX_Stock (1091) — 个股评级统计

- **字段数**: 30
- **关联字段**: InnerCode → SecuMain.InnerCode
- **截止日期**: EndDate（统计区间的截止日，每日滚动计算）
- **数据范围**: 2005-01-01 至今
- **更新频率**: 日更新
- **统计窗口支持**: d+30/60/90/180（**本平台固定取 90d**）

**核心字段**:

| 字段 | 中文名 | 类型 | 说明 |
|------|--------|------|------|
| InnerCode | 证券内码 | number(10) | 关联 SecuMain |
| EndDate | 截止日期 | date | 统计区间截止日 |
| StatisPeriod | 统计周期时间间隔 | number(10) | **取 90** |
| StatisType | 统计周期 | varchar2(2) | **取 'd'** |
| **StandardScore** | **评级标准分** | number(8,3) | **买入=1 / 增持=2 / 中性=3 / 减持=4 / 卖出=5；越小越看多** |
| **RatingNum** | **评级总数量(次)** | number(10) | 区间内全部评级报告数 |
| **RatingAdd** | **评级提高次数** | number(10) | **→ SPEC: rating_change 上调分子** |
| **RatingReduce** | **评级调低次数** | number(10) | **→ SPEC: rating_change 下调分子** |
| RatingRetain | 评级维持次数 | number(10) | |
| RatingFirst | 区间首次评级次数 | number(10) | |
| BuyNum | 买入评级数量(次) | number(10) | |
| AddNum | 增持评级数量(次) | number(10) | |
| NeutralNum | 中性评级数量(次) | number(10) | |
| ReduceNum | 减持评级数量(次) | number(10) | |
| SellNum | 卖出评级数量(次) | number(10) | |
| OrgBuy | 最新买入评级机构数 | number(10) | 截至截止日当前持有的机构数 |
| RatingOrgNum | 评级机构总数 | number(10) | |
| RatingReNum | 评级研究员数 | number(10) | |
| LatestRatingDate | 最近评级日期 | date | |
| CalDate | 计算日期 | date | 实际计算日（≈ EndDate + 1 个工作日）|

**关联依赖**:

| 字段 | 关联表 | 说明 |
|------|--------|------|
| InnerCode | **SecuMain** | **必须** — 获取 SecuCode, exchange |

**存储**: `.data/raw/gild/cn_eq_stock_analyst_rating/{year}.parquet`

---

### C_EX_TargetPrice (1081) — 个股目标价统计

- **字段数**: 26
- **关联字段**: InnerCode → SecuMain.InnerCode
- **截止日期**: EndDate（统计区间的截止日，每日滚动计算）
- **数据范围**: 2006-04-01 至今
- **更新频率**: 日更新
- **统计窗口支持**: d+30/60/90/180（**本平台固定取 90d**）

**核心字段**:

| 字段 | 中文名 | 类型 | 说明 |
|------|--------|------|------|
| InnerCode | 证券代码 | number(10) | 关联 SecuMain |
| EndDate | 截止日期 | date | 统计区间截止日 |
| StatisPeriod | 统计周期时间间隔 | number(10) | **取 90** |
| StatisType | 统计周期 | varchar2(2) | **取 'd'** |
| **TargetPriceAvg** | **平均目标价(元)** | number(18,4) | **→ SPEC: rating_targetprice 原料** |
| **ExTarPriAvg** | **平均目标价(除权后)(元)** | number(18,4) | 复权价口径 |
| TargetPriceMax | 最高目标价(元) | number(18,4) | |
| TargetPriceMin | 最低目标价(元) | number(18,4) | |
| TargetPriceMedian | 中位数目标价(元) | number(18,4) | |
| TargetPriceSD | 目标价标准差 | number(18,4) | 分歧度指标 |
| NTargetPrice | 目标价次数 | number(10) | |
| NOrgTargetPrice | 目标价机构数 | number(10) | |
| NResearcher | 目标价研究员数 | number(10) | |
| RemovetheMaxandMin | 去极值平均目标价(元) | number(18,4) | |
| CalDate | 计算日期 | date | |

**关联依赖**:

| 字段 | 关联表 | 说明 |
|------|--------|------|
| InnerCode | **SecuMain** | **必须** — 获取 SecuCode, exchange |

**存储**: `.data/raw/gild/cn_eq_stock_analyst_target_price/{year}.parquet`

> **注**: construct 阶段将 `analyst_rating` 和 `analyst_target_price` 合并为单一 `cn_eq_stock_analyst_rating` 目录，
> 或分开两个目录后在代码中 JOIN。SPEC §5.2 已声明两表合并存储为同一 dataset_key 方案。
> 若采用分开存储方案，construct 阶段需按 (secucode, enddate) JOIN 两个 dataset。

## 股份回购 (2026-06-11 接入, 交叉验证米筐 cn_cs_buy_back)

| 表 | 字典ID | 用途 | 关键字段 |
|---|---|---|---|
| LC_Buyback | 312 | 回购方案 (计划级, 1994至今, 含科创板) | ID (计划主键) / BuybackPurpose (LB=2560 结构化目的: 1/2/3/5-激励类, 9-业绩补偿, 6-市值管理) / EventProcedure (LB=1059, 1022-实施完成) / **WriteOffPublDate (注销公告书发布日)** / ChangeRegDate (工商登记日) / BuybackSum/BuybackMoney/Percentage (实际) / Volume·Value Floor/Ceiling (计划区间→完成率) / ShareType (LB=1040, 5-流通A股 6-B股) |
| LC_BuybackAttach | 319 | 逐次回购进度明细 | BuybackID→LC_Buyback.ID / InfoPublDate / 本次·累计数量/资金/价格区间 |

- **关联键**: CompanyCode (非 InnerCode) JOIN SecuMain — 一司多证券时注意 ShareType 区分回购标的
- **vs 米筐 cn_cs_buy_back**: 米筐无计划ID/无结构化目的 (purpose 自由文本, 召回率 71%)/write_off 为登记日; 聚源全部结构化且注销时点更早 (公告书发布日)
- export keys: `lc_buyback` / `lc_buyback_attach` (snapshot, 支持 -i 增量)
