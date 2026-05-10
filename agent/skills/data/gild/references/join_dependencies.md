# 聚源表关联依赖

> 基于数据字典 API 的 `remark` 字段系统提取。
> 搬运 SQL 必须包含所有必要 JOIN，否则无法解码编码字段。

## 关联模式分类

| 模式 | 说明 | 典型场景 |
|------|------|---------|
| SecuMain JOIN | 所有业务表 → SecuMain，获取 SecuCode / SecuAbbr / exchange | 几乎所有表 |
| 双 SecuMain JOIN | 同一 SQL 需两次 JOIN SecuMain（如基金+股票、指数+成分股） | MF_KeyStockPortfolio, LC_IndexComponent |
| CT_SystemConst | 常量字段解码，WHERE 筛选已知值即可，无需 JOIN | IfMerged, IfAdjusted, SecuMarket |
| LC_AreaCode | 地区编码解码 | LC_StockArchives.State/CityCode |
| CT_IndustryType | 行业编码解码 | LC_StockArchives.InduCSRC |
| 关联机构表 | 基金管理人/托管人名称 | MF_FundArchives |

## 逐表依赖

### LC_StockArchives (286) — A股基本信息

| 字段 | 关联表 | 关联字段 | 说明 |
|------|--------|---------|------|
| CompanyCode | SecuMain | CompanyCode | **必须** — 获取 SecuCode, exchange |
| State | LC_AreaCode | AreaInnerCode | 省份名称（可选） |
| InduCSRC | CT_IndustryType | IndustryNum | 证监会行业分类（可选，Standard=1 时 LB=1） |
| CityCode | LC_AreaCode | AreaInnerCode | 城市名称（可选） |
| RegArea | LC_AreaCode | AreaInnerCode | 区县名称（可选） |

### LC_BalanceSheetAll (270) — 资产负债表

| 字段 | 关联表 | LB 值 | 说明 |
|------|--------|-------|------|
| CompanyCode | SecuMain | — | **必须** — 获取 SecuCode, exchange |
| IfMerged | CT_SystemConst | LB=1189 | 1=合并, 2=母公司（WHERE 筛选） |
| IfAdjusted | CT_SystemConst | LB=1188 | 1=是, 2=否（WHERE 筛选） |
| AccountingStandards | CT_SystemConst | LB=1455 | 1=新会计准则(2007), 9=旧 |
| EnterpriseType | CT_SystemConst | LB=1414 | 13=银行, 31=券商, 35=保险, 99=一般 |
| InfoSourceCode | CT_SystemConst | LB=2181 | 信息来源（通常不导出） |
| BulletinType | CT_SystemConst | LB=1311 | 公告类别（通常不导出） |

> LC_IncomeStatementAll (269) 和 LC_CashFlowStatementAll (271) 的关联依赖与资产负债表相同。

### MF_FundArchives (463) — 基金基本信息

| 字段 | 关联表 | LB 值/字段 | 说明 |
|------|--------|-----------|------|
| InnerCode | SecuMain | InnerCode | **必须** — 获取基金 SecuCode |
| InvestAdvisorCode | MF_InvestAdvisorOutline | InvestAdvisorCode | 基金管理人名称 |
| TrusteeCode | MF_TrusteeOutline | TrusteeCode | 基金托管人名称 |
| Type | CT_SystemConst | LB=1210 | 运作方式: 1=封闭, 2=开放, 4=ETF |
| FundTypeCode | CT_SystemConst | LB=1249 | 基金类别: 1101=股票型, 1103=混合型 |
| InvestmentType | CT_SystemConst | LB=1094 | 7=指数型, 16=非指数型 |
| InvestStyle | CT_SystemConst | LB=1093 | 投资风格 |
| FundNature | CT_SystemConst | LB=1485 | 1=常规, 2=QDII, 3=互认 |

### MF_KeyStockPortfolio (487) — 基金重仓股

| 字段 | 关联表 | 说明 |
|------|--------|------|
| InnerCode | SecuMain (sm1) | **必须** — 基金代码/简称 |
| StockInnerCode | SecuMain (sm2) | **必须** — 股票代码/简称（双 JOIN） |
| InvestType | CT_SystemConst | LB=1090: 1=综合, 2=积极, 3=指数 |

### LC_IndexBasicInfo (295) — 指数基本信息

| 字段 | 关联表 | 说明 |
|------|--------|------|
| IndexCode | SecuMain | InnerCode → 获取指数 SecuCode |
| PubOrgCode | LC_InstiArchive | CompanyCode → 发布机构名称（可选） |
| IndexType | CT_SystemConst | LB=1266: 10=综合, 30=规模 |
| WAMethod | CT_SystemConst | LB=1265: 加权方式 |

### LC_IndexComponent (251) — 指数成分进出

| 字段 | 关联表 | 说明 |
|------|--------|------|
| IndexInnerCode | SecuMain (sm1) | **必须** — 指数代码（双 JOIN） |
| SecuInnerCode | SecuMain (sm2) | **必须** — 成分股代码（双 JOIN） |
| SecuMarket | CT_SystemConst | LB=201: 83=上交所, 90=深交所 |

### LC_IndexComponentsWeight (296) — 指数权重

| 字段 | 关联表 | 说明 |
|------|--------|------|
| IndexCode | SecuMain (sm1) | **必须** — 指数代码（双 JOIN） |
| InnerCode | SecuMain (sm2) | **必须** — 成分股代码（双 JOIN） |

### ED_ConsumerPriceIndex (558) — CPI

| 字段 | 关联表 | LB 值 | 说明 |
|------|--------|-------|------|
| ReportPeriod | CT_SystemConst | LB=1074 | 11=上年同月, 12=上年同期, 21=上月=100 |
| ReportArea | CT_SystemConst | LB=1076 | 1=全国, 2=城市, 3=农村 |

> 无 SecuMain JOIN — 宏观数据无证券编码。

### ED_ProducerPIForMP (560) — PPI

| 字段 | 关联表 | LB 值 | 说明 |
|------|--------|-------|------|
| ReportPeriod | CT_SystemConst | LB=1074 | 同 CPI |
| ReportArea | CT_SystemConst | LB=1076 | 1=全国 |
| IndexType | CT_SystemConst | LB=1271 | 1001=工业结构分类, 1005=国民经济行业 |
| IndexCode | CT_Product | ProductCode (ProductCategory IN 323,325) | 行业指数代码 |

### Bond_SAPYieldCurve (1131) — 收益率曲线

| 字段 | 关联表 | LB 值 | 说明 |
|------|--------|-------|------|
| CurveCode | CT_SystemConst | LB=1448 | 曲线代码 |
| YieldTypeCode | CT_SystemConst | LB=1449 | 1=到期 |
| StepTypeCode | CT_SystemConst | LB=1550 | 99=标准待偿期 |

> 无 SecuMain JOIN — 收益率曲线无证券编码。

### LC_FSPerformedLetters (2266) — 业绩快报

| 字段 | 关联表 | LB 值 | 说明 |
|------|--------|-------|------|
| CompanyCode | SecuMain | — | **必须** — 获取 SecuCode, exchange |
| InfoSourceCode | CT_SystemConst | LB=2181 | 120107=业绩快报, 120108=更正后 |
| PeriodMark | CT_SystemConst | LB=1074 | 2=季度, 3=期末累计 |
| IfNew | CT_SystemConst | LB=999 | 1=是, 2=否 |

### LC_PerformanceForecast (223) — 业绩预告

| 字段 | 关联表 | LB 值 | 说明 |
|------|--------|-------|------|
| CompanyCode | SecuMain | — | **必须** — 获取 SecuCode, exchange |
| ForcastType | CT_SystemConst | LB=1158 | 1=预亏 3=预盈 4=预增 7=减亏 8=预降 |
| ForecastObject | CT_SystemConst | LB=1505 | 10=累计利润 20=累计收入 30=累计EPS |

### LC_BalanceSheetPSCN (2393) / LC_IncomeStatementPSCN (2387) — 财务附注

| 字段 | 关联表 | LB 值 | 说明 |
|------|--------|-------|------|
| CompanyCode | SecuMain | — | **必须** — 获取 SecuCode |
| ItemCategory | CT_SystemConst | LB=1041 | 附注科目类别 |
| ItemCode | CT_SystemConst | LB=1041 | 附注科目代码 |

## SQL 模板原则

1. **始终 JOIN SecuMain** — 除宏观/收益率表外，所有表必须 JOIN SecuMain 解码证券代码
2. **双 JOIN 场景** — 基金持仓、指数成分等需 alias（sm1 = 基金/指数, sm2 = 股票）
3. **常量字段用 WHERE** — IfMerged=1, IfAdjusted=2 等直接在 WHERE 中过滤，无需 JOIN CT_SystemConst
4. **描述性常量可选 JOIN** — 如需导出 EnterpriseType 的中文含义，可 LEFT JOIN CT_SystemConst
5. **地区/行业解码通常不导出** — State, InduCSRC 等在本地做维度分析时再解码
