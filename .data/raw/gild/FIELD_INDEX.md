# 聚源数据库 (JYDB) 字段索引

> 导航: [[raw/gild/README|← 聚源]]

> 由 `/auto-data:gild` skill 在数据搬运后维护。

## [[raw/gild/cn_eq_stock_basicinfo/README|cn_eq_stock_basicinfo]]— A 股基本信息

来源: SecuMain + LC_StockArchives
主键: `secu_code`

| 列名 | 聚源字段 | 类型 | 说明 |
|------|---------|------|------|
| secu_code | SecuMain.SecuCode | string | 证券代码 (如 600519) |
| secu_abbr | SecuMain.SecuAbbr | string | 证券简称 |
| exchange | SecuMain.SecuMarket | string | 交易所 (SH/SZ) |
| listed_date | SecuMain.ListedDate | date | 上市日期 |
| listed_state | SecuMain.ListedState | int | 上市状态 |
| company_name | LC_StockArchives.ChiName | string | 公司全称 |
| setup_date | LC_StockArchives.EstablishmentDate | date | 成立日期 |
| province | LC_StockArchives.State | int | 省份 (常量) |
| industry_csrc | LC_StockArchives.InduCSRC | int | 证监会行业 (常量) |
| legal_repr | LC_StockArchives.LegalRepr | string | 法人代表 |
| a_stock_code | LC_StockArchives.AStockCode | string | A股代码 |

## [[raw/gild/cn_fund_basicinfo/README|cn_fund_basicinfo]]— 公募基金基本信息

来源: SecuMain + MF_FundArchives
主键: `secucode`

| 列名 | 聚源字段 | 类型 | 说明 |
|------|---------|------|------|
| secucode | SecuMain.SecuCode | string | 基金代码 |
| secuabbr | SecuMain.SecuAbbr | string | 基金简称 |
| listeddate | SecuMain.ListedDate | date | 上市日期 |
| securitycode | MF_FundArchives.SecurityCode | string | 基金代码 |
| type | MF_FundArchives.Type | int | 运作方式: 1=封闭,2=开放,3=LOF,4=ETF |
| fundtypecode | MF_FundArchives.FundTypeCode | int | 类别代码: 1101=股票,1103=混合 |
| fundtype | MF_FundArchives.FundType | string | 基金类别 (文本) |
| fundnature | MF_FundArchives.FundNature | int | 性质: 1=常规,2=QDII,3=互认 |
| investmenttype | MF_FundArchives.InvestmentType | int | 7=指数型,8=优化指数型,16=非指数型 |
| investstyle | MF_FundArchives.InvestStyle | int | 投资风格 (常量) |
| performancebenchmark | MF_FundArchives.PerformanceBenchMark | string | 业绩比较基准 |
| floattype | MF_FundArchives.FloatType | int | 发售方式 (常量) |
| foundedsize | MF_FundArchives.FoundedSize | float | 设立规模 (份) |
| establishment_date | MF_FundArchives.EstablishmentDate | date | 设立日期 |
| expire_date | MF_FundArchives.ExpireDate | date | 存续截止日 |
| last_operation_date | MF_FundArchives.LastOperationDate | date | 最后运作日 |
| manager | MF_FundArchives.Manager | string | 基金经理 |
| invest_advisor_code | MF_FundArchives.InvestAdvisorCode | int | 管理人编码 |
| trustee_code | MF_FundArchives.TrusteeCode | int | 托管人编码 |
| if_initiating_fund | MF_FundArchives.IfInitiatingFund | int | 是否发起式: 1=否,2=是 |
| if_pension_target | MF_FundArchives.IfPensionTarget | int | 是否养老目标: 1=是,2=否 |
| if_fof | MF_FundArchives.IfFOF | int | 是否FOF: 1=是,2=否 |

## [[raw/gild/cn_eq_index_basicinfo/README|cn_eq_index_basicinfo]]— 指数基本信息

来源: SecuMain + LC_IndexBasicInfo
主键: `index_code`

| 列名 | 聚源字段 | 类型 | 说明 |
|------|---------|------|------|
| index_code | SecuMain.SecuCode | string | 指数代码 |
| index_abbr | SecuMain.SecuAbbr | string | 指数简称 |
| exchange | SecuMain.SecuMarket | string | 交易所 (SH/SZ) |
| pub_org | LC_IndexBasicInfo.PubOrgName | string | 发布机构 |
| pub_date | LC_IndexBasicInfo.PubDate | date | 发布日期 |
| base_date | LC_IndexBasicInfo.BaseDate | date | 基期 |
| base_point | LC_IndexBasicInfo.BasePoint | float | 基点 |
| wa_method | LC_IndexBasicInfo.WAMethod | int | 加权方式 (常量) |
| index_type | LC_IndexBasicInfo.IndexType | int | 指数类别 (常量) |
| component_sum | LC_IndexBasicInfo.ComponentSum | int | 成份数量 |
| abstract | LC_IndexBasicInfo.IndexAbstract | string | 指数简介 |
| end_date | LC_IndexBasicInfo.EndDate | date | 终止日期 |

## [[raw/gild/cn_eq_stock_fininfo/README|cn_eq_stock_fininfo]]— A 股财务报表 (PIT 重构)

来源: PIT_BalanceSheet / PIT_IncomeState / PIT_CashFlowState (聚源量化版, 含科创板)
主键: `(secu_code, enddate, infopubldate, bulletintype)` — 口径 IfMerged=1, IfAdjusted=2

存储结构:
```
cn_eq_stock_fininfo/
├── bs/pit/{year}.parquet          ← PIT_BalanceSheet (37 年, 223 列)
├── is/pit/{year}.parquet          ← PIT_IncomeState (37 年)
├── is/q/{year}.parquet            ← PIT_QIncomeState (官方单季)
├── is/ttm/{year}.parquet          ← PIT_IncomeStateTTM (官方 TTM)
├── cf/pit/{year}.parquet          ← PIT_CashFlowState (30 年)
├── cf/q/{year}.parquet            ← PIT_QCashFlowState (官方单季)
├── cf/ttm/{year}.parquet          ← PIT_CashFlowStateTTM (官方 TTM)
├── derived/pit/{year}.parquet     ← LC_FSDerivedData (FCFF/FCFE/EBIT/EBITDA)
├── derived/ttm/{year}.parquet     ← FIN_TTMDerivative (官方 TTM 衍生)
├── notes_fixed_assets/{year}      ← LC_FixedAssetsDepreciation
├── notes_intangible_assets/{year} ← LC_IntangibleAsset
├── notes_intangible_assets_new/{year} ← LC_IntangibleAssetNew
├── notes_int_assets_detail/{year} ← LC_IntAssetsDetail
└── notes_financial_expense/{year} ← LC_FinancialExpense
```

公共元数据字段 (PIT_* 表):

| 列名 | 聚源字段 | 类型 | 说明 |
|------|---------|------|------|
| secu_code | SecuMain.SecuCode | string | 证券代码 |
| secu_market | SecuMain.SecuMarket | int | 交易所代码 |
| infopubldate | InfoPublDate | date | 披露日期 (PIT 用) |
| bulletindate | BulletinDate | date | 公告日 |
| bulletintype | BulletinType | int | 公告类型 (10预报/20定期/60新准则定期/70临时) — PIT_Q/TTM 无此列 |
| enddate | EndDate | date | 报告期末 |
| ifmerged | IfMerged | int | 1=合并, 2=母公司 |
| ifadjusted | IfAdjusted | int | 2=未调整 (固定过滤) |
| enterprisetype | EnterpriseType | int | 99=一般, 13=银行, 31=券商, 33=保险, 35=信托 |

业务字段汇总:
- BS: ~200 业务字段 (cashequivalents, totalassets, totalliability, ...)
- IS: ~100 业务字段 (totaloperatingrevenue, netprofit, basiceps, ...)
- CF: ~170 业务字段 (netoperatecashflow, netinvestcashflow, ...)

> 完整字段映射见 [[raw/gild/cn_eq_stock_fininfo/FIELD_INDEX.md|财务字段索引]]

## [[raw/gild/cn_eq_stock_fininfo_wind/README|cn_eq_stock_fininfo_wind]]— A 股财务报表 Wind schema 视图

来源: gild PIT_BalanceSheet / PIT_IncomeState / PIT_CashFlowState → 衍生管道
主键: `(secucode, enddate, infopubldate)`
映射配置: `data_pipeline/sources/gild/cn_eq_stock_fininfo_wind/mapping.yaml`

> 子表 (bs/is/cf × pit/q/ttm + derived + notes) 的完整字段索引见 [[raw/gild/cn_eq_stock_fininfo/FIELD_INDEX.md|财务字段索引]]

## [[raw/gild/cn_fund_portfolio/README|cn_fund_portfolio]]— 基金重仓股

来源: MF_KeyStockPortfolio + SecuMain (基金) + SecuMain (股票)
主键: `(fundcode, reportdate, serialnumber, investtype, stockcode, infopubldate)`

| 列名 | 聚源字段 | 类型 | 说明 |
|------|---------|------|------|
| fundcode | SecuMain.SecuCode (基金) | string | 基金代码 |
| fundabbr | SecuMain.SecuAbbr (基金) | string | 基金简称 |
| infopubldate | MF_KeyStockPortfolio.InfoPublDate | date | 信息发布日期 (PIT 锚点) |
| reportdate | MF_KeyStockPortfolio.ReportDate | date | 报告期 |
| serialnumber | MF_KeyStockPortfolio.SerialNumber | int | 持仓排名 |
| investtype | MF_KeyStockPortfolio.InvestType | int | 投资类型: 1=综合, 2=积极, 3=指数 |
| stockcode | SecuMain.SecuCode (股票) | string | 股票代码 |
| stockabbr | SecuMain.SecuAbbr (股票) | string | 股票简称 |
| stockexchange | SecuMain.SecuMarket CASE | string | 交易所 |
| sharesholding | MF_KeyStockPortfolio.SharesHolding | float | 持有股数 |
| changeofsharesholding | MF_KeyStockPortfolio.ChangeOfSharesHolding | float | 较上期持仓量变动 |
| marketvalue | MF_KeyStockPortfolio.MarketValue | float | 持有市值 |
| ratioinnv | MF_KeyStockPortfolio.RatioInNV | float | 占净值比例 |

## [[raw/gild/cn_fund_asset_allocation/README|cn_fund_asset_allocation]]— 基金资产配置

来源: MF_AssetAllocation + SecuMain
主键: `(fundcode, reportdate, assettypecode)`

| 列名 | 聚源字段 | 类型 | 说明 |
|------|---------|------|------|
| fundcode | SecuMain.SecuCode | string | 基金代码 |
| fundabbr | SecuMain.SecuAbbr | string | 基金简称 |
| reportdate | MF_AssetAllocation.ReportDate | date | 报告期 |
| assettypecode | MF_AssetAllocation.AssetTypeCode | int | 资产类型代码 |
| assettype | MF_AssetAllocation.AssetType | string | 资产类型 (股票/债券/银行存款等) |
| marketvalue | MF_AssetAllocation.MarketValue | float | 市值 (元) |
| ratiointotalasset | MF_AssetAllocation.RatioInTotalAsset | float | 占总资产比 |
| ratioinnv | MF_AssetAllocation.RatioInNV | float | 占净值比 |

## [[raw/gild/cn_eq_index_members/README|cn_eq_index_members]]— 指数成分进出

来源: LC_IndexComponent + SecuMain (指数) + SecuMain (股票)
主键: `(index_code, stock_code, in_date)`

| 列名 | 聚源字段 | 类型 | 说明 |
|------|---------|------|------|
| index_code | SecuMain.SecuCode (指数) | string | 指数代码 |
| index_abbr | SecuMain.SecuAbbr (指数) | string | 指数简称 |
| stock_code | SecuMain.SecuCode (股票) | string | 成分股代码 |
| stock_abbr | SecuMain.SecuAbbr (股票) | string | 成分股简称 |
| stock_exchange | SecuMain.SecuMarket (股票) | string | 交易所 (SH/SZ) |
| in_date | LC_IndexComponent.InDate | date | 纳入日期 |
| out_date | LC_IndexComponent.OutDate | date | 剔除日期 (NULL=当前) |
| flag | LC_IndexComponent.Flag | int | 1=当前, 2=历史 |

## [[raw/gild/hk_eq_index_members/README|hk_eq_index_members]]— 港股指数成分进出

来源: HK_IndexComponent + (SecuMain / HK_SecuMain 双 LEFT JOIN)
主键: `(indexcode, stockcode, indate)`

| 列名 | 聚源字段 | 类型 | 说明 |
|------|---------|------|------|
| indexcode | SecuMain.SecuCode / HK_SecuMain.SecuCode (指数) | string | 指数代码 |
| indexabbr | SecuMain.SecuAbbr / HK_SecuMain.SecuAbbr (指数) | string | 指数简称 |
| stockcode | SecuMain.SecuCode / HK_SecuMain.SecuCode (成分股) | string | 成分股代码 |
| stockabbr | SecuMain.SecuAbbr / HK_SecuMain.SecuAbbr (成分股) | string | 成分股简称 |
| stockexchange | CASE on SecuMarket | string | HK/SH/SZ/OTHER |
| indate | HK_IndexComponent.InDate | date | 纳入日期 |
| outdate | HK_IndexComponent.OutDate | date | 剔除日期 (NULL=当前成分) |
| flag | HK_IndexComponent.Flag | int | 1=当前成分, 0=已退出 |

## [[raw/gild/cn_eq_index_weight/README|cn_eq_index_weight]]— 指数成分股权重

来源: LC_IndexComponentsWeight + SecuMain
主键: `(index_code, stock_code, end_date)`

| 列名 | 聚源字段 | 类型 | 说明 |
|------|---------|------|------|
| index_code | SecuMain.SecuCode (指数) | string | 指数代码 |
| stock_code | SecuMain.SecuCode (股票) | string | 成分股代码 |
| stock_exchange | SecuMain.SecuMarket (股票) | string | 交易所 |
| end_date | LC_IndexComponentsWeight.EndDate | date | 权重日期 |
| weight | LC_IndexComponentsWeight.Weight | float | 权重 (%) |

## [[raw/gild/cn_macro_data/README|cn_macro_data]]— 宏观指标数据

来源: C_ED_MacroIndicatorData + C_ED_IndicatorMain + C_ED_IndicatorTree (产品13-新版宏观库)
主键: 按 L1 根分类聚合

存储结构:
```
.cache/gild/cn_macro_data/
├── key_macro.parquet              # 重点宏观指标
├── macro_general.parquet          # 宏观综合数据
├── customs_trade.parquet          # 海关贸易数据
├── industry_finance.parquet       # 行业财务数据
├── regional_economy.parquet       # 区域经济数据
└── new_macro_modules.parquet      # 新宏观数据-按模块分
```

| 列名 | 来源 | 类型 | 说明 |
|------|------|------|------|
| indicator_code | C_ED_MacroIndicatorData.IndicatorCode | int | 指标代码 |
| indicator_name | C_ED_IndicatorMain.IndicatorName | string | 指标名称 |
| end_date | C_ED_MacroIndicatorData.EndDate | date | 数据日期 |
| data_value | C_ED_MacroIndicatorData.DataValue | float | 指标值 |
| info_publ_date | C_ED_MacroIndicatorData.InfoPublDate | date | 发布日期 |
| frequency_name | C_ED_IndicatorMain.DisclosureFrequency | string | 频率 (日/周/月/季/年) |
| unit_name | C_ED_IndicatorMain.UnitCode | string | 单位 |

## [[raw/gild/cn_eq_stock_st/README|cn_eq_stock_st]]— ST/退市历史

来源: LC_SpecialTrade + CT_SystemConst (LB=1185)
主键: `(secucode, specialtradetime, specialtradetype)`

| 列名 | 聚源字段 | 类型 | 说明 |
|------|---------|------|------|
| secucode | SecuMain.SecuCode | string | 证券代码 |
| secuabbr | SecuMain.SecuAbbr | string | 证券简称 |
| exchange | SecuMain.SecuMarket | string | 交易所 (SH/SZ) |
| infopubldate | LC_SpecialTrade.InfoPublDate | date | 信息发布日 |
| securityabbr | LC_SpecialTrade.SecurityAbbr | string | 变更后简称 |
| specialtradetype | LC_SpecialTrade.SpecialTradeType | int | 特殊处理类型 (常量) |
| special_trade_type_name | CT_SystemConst.MS | string | 类型名称 (ST/*ST/退市等) |
| specialtradetime | LC_SpecialTrade.SpecialTradeTime | date | 变更日期 |
| specialtradeexplain | LC_SpecialTrade.SpecialTradeExplain | string | 说明 |
| specialtradereason | LC_SpecialTrade.SpecialTradeReason | string | 原因 |

## [[raw/gild/cn_eq_stock_industry/README|cn_eq_stock_industry]]— 行业分类历史

来源: LC_ExgIndustry + CT_SystemConst (LB=1081)
主键: `(secucode, standard, infopubldate)`

| 列名 | 聚源字段 | 类型 | 说明 |
|------|---------|------|------|
| secucode | SecuMain.SecuCode | string | 证券代码 |
| secuabbr | SecuMain.SecuAbbr | string | 证券简称 |
| exchange | SecuMain.SecuMarket | string | 交易所 (SH/SZ) |
| infopubldate | LC_ExgIndustry.InfoPublDate | date | 信息发布日 |
| infosource | LC_ExgIndustry.InfoSource | string | 信息来源 |
| standard | LC_ExgIndustry.Standard | int | 行业划分标准 (1=证监会, 3=中信, 9=申万, ...) |
| standard_name | CT_SystemConst.MS | string | 标准名称 |
| industry | LC_ExgIndustry.Industry | int | 所属行业编码 |
| ifperformed | LC_ExgIndustry.IfPerformed | int | 是否执行: 1=当前, 2=历史 |
| canceldate | LC_ExgIndustry.CancelDate | date | 取消日期 |
| firstindustrycode | LC_ExgIndustry.FirstIndustryCode | string | 一级行业代码 |
| firstindustryname | LC_ExgIndustry.FirstIndustryName | string | 一级行业名称 |
| secondindustrycode | LC_ExgIndustry.SecondIndustryCode | string | 二级行业代码 |
| secondindustryname | LC_ExgIndustry.SecondIndustryName | string | 二级行业名称 |
| thirdindustrycode | LC_ExgIndustry.ThirdIndustryCode | string | 三级行业代码 |
| thirdindustryname | LC_ExgIndustry.ThirdIndustryName | string | 三级行业名称 |
| fourthindustrycode | LC_ExgIndustry.FourthIndustryCode | string | 四级行业代码 |
| fourthindustryname | LC_ExgIndustry.FourthIndustryName | string | 四级行业名称 |

## [[raw/gild/cn_eq_stock_suspension/README|cn_eq_stock_suspension]]— 历史停牌数据

来源: LC_SuspendResumption + SecuMain + CT_SystemConst (LB=1654, LB=2546)
主键: `(secucode, suspenddate)`

| 列名 | 聚源字段 | 类型 | 说明 |
|------|---------|------|------|
| secucode | SecuMain.SecuCode | string | 证券代码 |
| secuabbr | SecuMain.SecuAbbr | string | 证券简称 |
| exchange | SecuMain.SecuMarket | string | 交易所 (SH/SZ) |
| suspenddate | LC_SuspendResumption.SuspendDate | date | 停牌日期 |
| suspendtime | LC_SuspendResumption.SuspendTime | string | 停牌时间 |
| resumptiondate | LC_SuspendResumption.ResumptionDate | date | 复牌日期 |
| resumptiontime | LC_SuspendResumption.ResumptionTime | string | 复牌时间 |
| suspendreason | LC_SuspendResumption.SuspendReason | string | 停牌原因 |
| suspendstatement | LC_SuspendResumption.SuspendStatement | int | 停牌事项 (常量 LB=1654) |
| suspend_statement_name | CT_SystemConst.MS (LB=1654) | string | 停牌事项名称 |
| suspendterm | LC_SuspendResumption.SuspendTerm | string | 停牌期限 |
| suspendtype | LC_SuspendResumption.SuspendType | int | 期限类型 (常量 LB=2546) |
| suspend_type_name | CT_SystemConst.MS (LB=2546) | string | 期限类型名称 |
| resumptionstatement | LC_SuspendResumption.ResumptionStatement | string | 复牌说明 |
| infopubldate | LC_SuspendResumption.InfoPublDate | date | 信息发布日 |

## [[raw/gild/cn_macro_indicators/README|cn_macro_indicators]]— 宏观指标元数据

来源: C_ED_IndicatorMain + C_ED_IndicatorTree (产品13-新版宏观库)

### meta.parquet — 指标主表 (34.2 万条)

| 列名 | 聚源字段 | 类型 | 说明 |
|------|---------|------|------|
| indicatorcode | C_ED_IndicatorMain.IndicatorCode | int | 指标代码 |
| indicatorname | C_ED_IndicatorMain.IndicatorName | string | 指标名称 |
| infosourcecode | C_ED_IndicatorMain.InfoSourceCode | int | 信息来源代码 |
| infosource | C_ED_IndicatorMain.InfoSource | string | 信息来源 |
| indicategory | C_ED_IndicatorMain.IndiCategory | int | 指标类别 |
| indi_category_name | C_ED_IDXSystemConst.MS | string | 类别名称 |
| indistate | C_ED_IndicatorMain.IndiState | int | 状态 (1=有效) |
| begindate | C_ED_IndicatorMain.BeginDate | date | 数据起始日 |
| enddate | C_ED_IndicatorMain.EndDate | date | 数据截止日 |
| unitcode | C_ED_IndicatorMain.UnitCode | int | 单位代码 |
| unit_name | C_ED_IDXSystemConst.MS | string | 单位名称 |
| unitcodereport | C_ED_IndicatorMain.UnitCodeReport | int | 披露单位代码 |
| unit_report_name | C_ED_IDXSystemConst.MS | string | 披露单位名称 |
| powernumber | C_ED_IndicatorMain.PowerNumber | int | 量纲 |
| disclosurefrequency | C_ED_IndicatorMain.DisclosureFrequency | int | 频率代码 |
| frequency_name | C_ED_IDXSystemConst.MS | string | 频率名称 (日/周/月/季/年) |
| datatable | C_ED_IndicatorMain.DataTable | int | 数据表 (1=宏观, 2=海关, 3=行业财务, 4=区域) |
| indidimension | C_ED_IndicatorMain.IndiDimension | int | 指标维度 |
| indiremark | C_ED_IndicatorMain.IndiRemark | string | 备注 |

### tree.parquet — 指标分类树 (73 万条)

| 列名 | 聚源字段 | 类型 | 说明 |
|------|---------|------|------|
| nodecode | C_ED_IndicatorTree.NodeCode | int | 节点代码 |
| nodename | C_ED_IndicatorTree.NodeName | string | 节点名称 |
| nodeabbr | C_ED_IndicatorTree.NodeAbbr | string | 节点简称 |
| chispelling | C_ED_IndicatorTree.ChiSpelling | string | 中文拼音 |
| parentnode | C_ED_IndicatorTree.ParentNode | int | 父节点代码 |
| brotherno | C_ED_IndicatorTree.BrotherNo | int | 兄弟排序 |
| levelnumber | C_ED_IndicatorTree.LevelNumber | int | 层级 |
| notecategory | C_ED_IndicatorTree.NoteCategory | int | 0=根, 1=中间, 2=叶(指标) |
| nodestate | C_ED_IndicatorTree.NodeState | int | 1=有效 |
| versioncode | C_ED_IndicatorTree.VersionCode | int | 版本代码 |

## [[raw/gild/cn_eq_stock_express/README|cn_eq_stock_express]]— A股业绩快报

来源: LC_FSPerformedLetters (JOIN SecuMain)
主键: `(secucode, enddate, infopubldate)`

| 列名 | 聚源字段 | 类型 | 说明 |
|------|---------|------|------|
| secucode | SecuMain.SecuCode | string | 证券代码 |
| infopubldate | LC_FSPerformedLetters.InfoPublDate | datetime | 信息发布日期 (PIT) |
| enddate | LC_FSPerformedLetters.EndDate | datetime | 截止日期 (报告期) |
| periodmark | LC_FSPerformedLetters.PeriodMark | int | 2=季度, 3=期末累计 |
| ifnew | LC_FSPerformedLetters.IfNew | int | 1=最新, 2=否 |
| npparentcompanyowners | LC_FSPerformedLetters.NPParentCompanyOwners | float | 归属母公司净利润(元) |
| netprofitcut | LC_FSPerformedLetters.NetProfitCut | float | 扣非归母净利润(元) |
| operatingrevenue | LC_FSPerformedLetters.OperatingRevenue | float | 营业收入(元) |
| basiceps | LC_FSPerformedLetters.BasicEPS | float | 基本每股收益 |
| roe | LC_FSPerformedLetters.ROE | float | 净资产收益率(摊薄)(%) |
| wroe | LC_FSPerformedLetters.WROE | float | 净资产收益率(加权)(%) |
| totalassets | LC_FSPerformedLetters.TotalAssets | float | 总资产(元) |
| naps | LC_FSPerformedLetters.NAPS | float | 每股净资产(元) |
| npcownersyoy | LC_FSPerformedLetters.NPCOwnersYOY | float | 归母净利润同比(%) |

> 完整 103 列含本期值/上年同期值/期初值/同比变动 4 组

## [[raw/gild/cn_eq_stock_forecast/README|cn_eq_stock_forecast]]— A股业绩预告

来源: LC_PerformanceForecast (JOIN SecuMain + CT_SystemConst)
主键: `(secucode, enddate, infopubldate)`

| 列名 | 聚源字段 | 类型 | 说明 |
|------|---------|------|------|
| secucode | SecuMain.SecuCode | string | 证券代码 |
| exchange | SecuMain.SecuMarket | string | 交易所 (SH/SZ) |
| infopubldate | LC_PerformanceForecast.InfoPublDate | datetime | 信息发布日期 (PIT) |
| enddate | LC_PerformanceForecast.EndDate | datetime | 业绩预计目标报告期 |
| forcasttype | LC_PerformanceForecast.ForcastType | int | 预告类型: 1=预亏 3=预盈 4=预增 7=减亏 8=预降 |
| forcast_type_name | CT_SystemConst (LB=1158) | string | 预告类型中文名 |
| forecastobject | LC_PerformanceForecast.ForecastObject | int | 预计对象: 10=累计利润 20=累计收入 30=累计EPS |
| forecast_object_name | CT_SystemConst (LB=1505) | string | 预计对象中文名 |
| eprofitfloor | LC_PerformanceForecast.EProfitFloor | float | 预计净利润起始(元) |
| eprofitceiling | LC_PerformanceForecast.EProfitCeiling | float | 预计净利润截止(元) |
| lastprofit | LC_PerformanceForecast.LastProfit | float | 上年同期净利润(元) |
| egrowthratefloor | LC_PerformanceForecast.EGrowthRateFloor | float | 预计幅度起始(披露)(%) |
| egrowratefloorc | LC_PerformanceForecast.EGrowRateFloorC | float | 预计幅度起始(计算)(%) |
| egrowthrateceiling | LC_PerformanceForecast.EGrowthRateCeiling | float | 预计幅度截止(披露)(%) |
| egrowthrateceilc | LC_PerformanceForecast.EGrowthRateCeilC | float | 预计幅度截止(计算)(%) |
| eearningfloor | LC_PerformanceForecast.EEarningFloor | float | 预计收入起始(元) |
| eearningceiling | LC_PerformanceForecast.EEarningCeiling | float | 预计收入截止(元) |
| eepsfloor | LC_PerformanceForecast.EEPSFloor | float | 预计EPS起始(元) |
| eepsceiling | LC_PerformanceForecast.EEPSCeiling | float | 预计EPS截止(元) |

## [[raw/gild/cn_eq_stock_sharestru/README|cn_eq_stock_sharestru]]— 股本结构变动

来源: LC_ShareStru + SecuMain + CT_SystemConst (LB=1022)
主键: `(secucode, end_date)`

| 列名 | 聚源字段 | 类型 | 说明 |
|------|---------|------|------|
| secucode | SecuMain.SecuCode | string | 证券代码 |
| secuabbr | SecuMain.SecuAbbr | string | 证券简称 |
| exchange | SecuMain.SecuMarket | string | 交易所 (SH/SZ) |
| end_date | LC_ShareStru.EndDate | date | 截止日期 (股本变动日) |
| info_pub_date | LC_ShareStru.InfoPublDate | date | 信息发布日 |
| per_value | LC_ShareStru.PerValue | float | 每股面值 |
| total_shares | LC_ShareStru.TotalShares | int | 总股本(股) |
| ashares | LC_ShareStru.Ashares | int | A股(股) |
| a_floats | LC_ShareStru.AFloats | int | 流通A股(股) |
| restricted_a_shares | LC_ShareStru.RestrictedAShares | int | 有限售流通A股(计算)(股) |
| non_resi_shares_jy | LC_ShareStru.NonResiSharesJY | int | 无限售流通A股(计算)(股) |
| restrict_a_share_p | LC_ShareStru.RestrictAShareP | int | 有限售流通A股(披露)(股) |
| non_restricted_shares | LC_ShareStru.NonRestrictedShares | int | 无限售流通A股(披露)(股) |
| non_listed_shares | LC_ShareStru.NonListedShares | int | 未流通A股(股) |
| bshares_total | LC_ShareStru.BsharesTotal | int | B股(股) |
| hshares | LC_ShareStru.Hshares | int | H股(股) |
| restricted_shares | LC_ShareStru.RestrictedShares | int | 有限售条件流通股(股) |
| management_shares | LC_ShareStru.ManagementShares | int | 高管股(股) |
| foreign_holding | LC_ShareStru.ForeignHolding | int | 外资持股(股) |
| float_share | LC_ShareStru.FloatShare | int | 流通股份(股) |
| a_float_listed | LC_ShareStru.AFloatListed | int | 已上市流通A股(含高管股)(股) |
| change_type | LC_ShareStru.ChangeType | int | 变动原因类别 (LB=1022) |
| change_type_name | CT_SystemConst.MS | string | 变动原因中文名 |
| change_reason | LC_ShareStru.ChangeReason | string | 变动原因说明 |

> 完整 43 列含国家持股/法人持股/战略投资者配售/GDR/优先股等细分项

## [[raw/gild/cn_eq_stock_freefloat/README|cn_eq_stock_freefloat]]— 自由流通股本

来源: LC_FreeFloat + SecuMain + CT_SystemConst (LB=2222)
主键: `(secucode, change_date)`

| 列名 | 聚源字段 | 类型 | 说明 |
|------|---------|------|------|
| secucode | SecuMain.SecuCode | string | 证券代码 |
| secuabbr | SecuMain.SecuAbbr | string | 证券简称 |
| exchange | SecuMain.SecuMarket | string | 交易所 (SH/SZ) |
| change_date | LC_FreeFloat.ChangeDate | date | 股本变动日期 |
| info_pub_date | LC_FreeFloat.InfoPublDate | date | 信息发布日 |
| change_type | LC_FreeFloat.ChangeType | int | 变动类型 (LB=2222) |
| change_type_name | CT_SystemConst.MS | string | 变动类型中文名 |
| if_comp_bhv | LC_FreeFloat.IfCompBhv | int | 是否公司行为 (1=是, 2=否) |
| total_a_share | LC_FreeFloat.TotalAShare | float | A股总股本(股) |
| a_floats | LC_FreeFloat.AFloats | float | 流通A股(股) |
| inactive_floats | LC_FreeFloat.InactiveFloats | float | 非自由流通股本(股) |
| gov_inact_floats | LC_FreeFloat.GovInactFloats | float | 国有股东持有非自由流通股本(股) |
| non_gov_inact_f_loats | LC_FreeFloat.NonGovInactFLoats | float | 境内非国有股东持有非自由流通股本(股) |
| forgn_inact_floats | LC_FreeFloat.ForgnInactFloats | float | 外资股东持有非自由流通股本(股) |
| natur_persn_inact_floats | LC_FreeFloat.NaturPersnInactFloats | float | 自然人股东持有非自由流通股本(股) |
| othr_shar_hld_inact_floats | LC_FreeFloat.OthrSharHldInactFloats | float | 其他类型股东持有非自由流通股本(股) |
| free_floats | LC_FreeFloat.FreeFloats | float | 自由流通股本(股) |
| free_float_ratio | LC_FreeFloat.FreeFloatRatio | float | 自由流通比例(%) |
| adj_free_float_ratio | LC_FreeFloat.AdjFreeFloatRatio | float | 自由流通比例(归档后)(%) |
| adj_free_floats | LC_FreeFloat.AdjFreeFloats | float | 自由流通股本(归档后)(股) |

## [[raw/gild/cn_eq_stock_valuation_1d/README|cn_eq_stock_valuation_1d]]— 每日估值指标

来源: LC_DIndicesForValuation + SecuMain
主键: `(secucode, trading_day)`

| 列名 | 聚源字段 | 类型 | 说明 |
|------|---------|------|------|
| secucode | SecuMain.SecuCode | string | 证券代码 |
| exchange | SecuMain.SecuMarket | string | 交易所 (SH/SZ) |
| trading_day | LC_DIndicesForValuation.TradingDay | date | 交易日 |
| total_mv | LC_DIndicesForValuation.TotalMV | float | 总市值 = 收盘价x总股本 |
| total_mv2 | LC_DIndicesForValuation.TotalMV2 | float | 公司总市值 (A+B+H+NPS) |
| total_asmv | LC_DIndicesForValuation.TotalASMV | float | A/B股总市值 |
| negotiable_mv | LC_DIndicesForValuation.NegotiableMV | float | A/B股流通市值 |
| pelyr | LC_DIndicesForValuation.PELYR | float | 静态市盈率 (LYR) |
| pe | LC_DIndicesForValuation.PE | float | 滚动市盈率 (TTM) |
| pettm_cut | LC_DIndicesForValuation.PETTMCut | float | 扣非后滚动市盈率 |
| forward_pe_qa | LC_DIndicesForValuation.ForwardPEQA | float | 动态市盈率(季度外推) |
| forward_pe_hr | LC_DIndicesForValuation.ForwardPEHR | float | 动态市盈率(历史占比) |
| peg | LC_DIndicesForValuation.PEG | float | PEG |
| pb | LC_DIndicesForValuation.PB | float | 市净率 MRQ |
| pblf | LC_DIndicesForValuation.PBLF | float | 市净率 LF |
| ps | LC_DIndicesForValuation.PS | float | 静态市销率 |
| psttm | LC_DIndicesForValuation.PSTTM | float | 滚动市销率 |
| pcf | LC_DIndicesForValuation.PCF | float | 静态市现率(经营现金流) |
| pcfttm | LC_DIndicesForValuation.PCFTTM | float | 滚动市现率(经营现金流) |
| pcfs | LC_DIndicesForValuation.PCFS | float | 静态市现率(现金流净额) |
| pcfsttm | LC_DIndicesForValuation.PCFSTTM | float | 滚动市现率(现金流净额) |
| dividend_ratio_lyr | LC_DIndicesForValuation.DividendRatioLYR | float | 静态股息率(%) |
| dividend_ratio | LC_DIndicesForValuation.DividendRatio | float | 滚动股息率(%) |
| enterprise_value_w | LC_DIndicesForValuation.EnterpriseValueW | float | 企业价值(含货币资金) |
| enterprise_value_n | LC_DIndicesForValuation.EnterpriseValueN | float | 企业价值(剔除货币资金) |
| ev_to_ebitda | LC_DIndicesForValuation.EVToEBITDA | float | 企业价值倍数 |
| ev_to_or | LC_DIndicesForValuation.EVToOR | float | 企业价值/营业收入 |

## [[raw/gild/cn_eq_stock_top10holders/README|cn_eq_stock_top10holders]]— 前十大股东名单

来源: LC_MainSHListNew
主键: `secucode + exchange + enddate + infotypecode + shserial`

| 列名 | 聚源字段 | 类型 | 说明 |
|------|---------|------|------|
| secucode | SecuMain.SecuCode | str | 证券代码 |
| exchange | SecuMain.SecuMarket | str | 交易所 (SH/SZ) |
| enddate | EndDate | datetime | 截止日期(报告期) |
| infopubldate | InfoPublDate | datetime | 信息发布日期 |
| infotypecode | InfoTypeCode | int | 1=前十大股东, 2=前十流通股东 |
| shno | SHNo | int | 股东编号 |
| shserial | SHSerial | int | 股东序号(1-10) |
| shlist | SHList | str | 股东名称 |
| shattribute | SHAttribute | int | 股东属性 |
| shkindcode | SHKindCode | int | 股东类别代码 |
| shkind | SHKind | str | 股东类别名称 |
| shtypecode | SHTypeCode | float | 股东性质代码 |
| shtype | SHType | str | 股东性质名称 |
| holdsum | HoldSum | int | 持股数量(股) |
| restrainedtshare | RestrainedTShare | float | 持有限售股(股) |
| unstintedtshare | UnstintedTShare | float | 持有无限售股(股) |
| holdchangetype | HoldChangeType | int | 持股变动类型(1=增,2=减,3=不变,4=新进) |
| holdsumchange | HoldSumChange | float | 持股变动数量 |
| holdsumchangerate | HoldSumChangeRate | float | 持股变动比例(%) |
| pctoftotalshares | PCTOfTotalShares | float | 占总股本比例(%) |
| pctoffloatshares | PCTOfFloatShares | float | 占流通股比例(%) |
| pctofnrshares | PCTOfNRShares | float | 占无限售流通股比例(%) |
| holdasharesum | HoldAShareSum | float | 持A股数量 |
| holdbsharesum | HoldBShareSum | float | 持B股数量 |
| holdhsharesum | HoldHShareSum | float | 持H股数量 |
| pledgeinvolvedsum | PledgeInvolvedSum | float | 质押涉及股数 |
| freezeinvolvedsum | FreezeInvolvedSum | float | 冻结涉及股数 |
| connectionrelation | ConnectionRelation | str | 关联关系说明 |

## [[raw/gild/cn_eq_stock_leader_position/README|cn_eq_stock_leader_position]]— 领导人任职情况

来源: LC_LeaderPosition
主键: `secucode + exchange + personalcode + beginningdate + positioncode`

| 列名 | 聚源字段 | 类型 | 说明 |
|------|---------|------|------|
| secucode | SecuMain.SecuCode | str | 证券代码 |
| exchange | SecuMain.SecuMarket | str | 交易所 (SH/SZ) |
| leadername | LeaderName | str | 领导人姓名 |
| personalcode | PersonalCode | float | 个人代码 |
| birthym | BirthYM | datetime | 出生年月 |
| birthyminfo | BirthYMInfo | str | 出生年月(文本) |
| position | Position | str | 职位名称 |
| positioncode | PositionCode | int | 职位代码(LB=1182) |
| position_code_name | CT_SystemConst.MS | str | 职位代码名称 |
| positiontype | PositionType | int | 职位类型(LB=1420) |
| position_type_name | CT_SystemConst.MS | str | 职位类型名称 |
| candidacydate | CandidacyDate | datetime | 候选日期 |
| beginningdate | BeginningDate | datetime | 任职起始日期 |
| enddate | EndDate | datetime | 任职结束日期 |
| changereason | ChangeReason | str | 变更原因 |
| changetype | ChangeType | float | 变更类型(LB=1338) |
| change_type_name | CT_SystemConst.MS | str | 变更类型名称 |
| ifposition | IfPosition | int | 是否在任(1=在任) |

## [[raw/gild/cn_eq_stock_reward_stat/README|cn_eq_stock_reward_stat]]— 管理层报酬统计

来源: LC_RewardStat
主键: `secucode + exchange + enddate`

| 列名 | 聚源字段 | 类型 | 说明 |
|------|---------|------|------|
| secucode | SecuMain.SecuCode | str | 证券代码 |
| exchange | SecuMain.SecuMarket | str | 交易所 (SH/SZ) |
| infopubldate | InfoPublDate | datetime | 信息发布日期 |
| enddate | EndDate | datetime | 截止日期(报告期) |
| totalyearpay | TotalYearPay | float | 年度报酬总额(元) |
| numpaymanagers | NumPayManagers | float | 领取薪酬管理人员数 |
| high3directors | High3Directors | float | 前三名董事报酬(元) |
| high3managers | High3Managers | float | 前三名高管报酬(元) |
| totalindesupeyearpay | TotalIndeSupeYearPay | float | 独立监事年度报酬(元) |
| totalindesubsidy | TotalIndeSubsidy | float | 独立董事津贴(元) |
| statement | Statement | str | 备注说明 |

## [[raw/gild/cn_eq_stock_exec_holdings/README|cn_eq_stock_exec_holdings]]— 管理层持股及报酬

来源: LC_ExecutivesHoldings
主键: `secucode + exchange + enddate + sequencenumber`

| 列名 | 聚源字段 | 类型 | 说明 |
|------|---------|------|------|
| secucode | SecuMain.SecuCode | str | 证券代码 |
| exchange | SecuMain.SecuMarket | str | 交易所 (SH/SZ) |
| infopubldate | InfoPublDate | datetime | 信息发布日期 |
| enddate | EndDate | datetime | 截止日期(报告期) |
| sequencenumber | SequenceNumber | int | 序号 |
| leadername | LeaderName | str | 领导人姓名 |
| positiondescription | PositionDescription | str | 职位描述(原文) |
| position | Position | object | 职位代码 |
| position_name | CT_SystemConst.MS | object | 职位名称 |
| ifin | IfIn | int | 是否在任(1=在任) |
| shareamountbeginning | ShareAmountBeginning | float | 期初持股数(股) |
| shareamount | ShareAmount | float | 期末持股数(股) |
| indirectshares | IndirectShares | float | 间接持股数 |
| holdasharesum | HoldAShareSum | float | 持A股数量 |
| holdbsharesum | HoldBShareSum | float | 持B股数量 |
| holdhsharesum | HoldHShareSum | float | 持H股数量 |
| changereason | ChangeReason | str | 变动原因 |
| changetype | ChangeType | float | 变动类型 |
| changemethod | ChangeMethod | float | 变动方式 |
| annualreward | AnnualReward | float | 年度薪酬(元) |
| subsidy | Subsidy | float | 津贴(元) |
| currencyunit | CurrencyUnit | float | 货币单位 |
| ifotherpay | IfOtherPay | float | 是否有其他薪酬 |
| sharesexercisable | SharesExercisable | object | 可行权股份数 |
| sharesexercised | SharesExercised | object | 已行权股份数 |
| exerciseprice | ExercisePrice | object | 行权价格 |

## [[raw/gild/cn_eq_index_quote/README|cn_eq_index_quote]]— 股票指数日行情

来源: QT_IndexQuote + SecuMain
主键: `secu_code` + `trading_day`

| 列名 | 聚源字段 | 类型 | 说明 |
|------|---------|------|------|
| secu_code | SecuMain.SecuCode | str | 指数代码 |
| secu_abbr | SecuMain.SecuAbbr | str | 指数简称 |
| exchange | SecuMain.SecuMarket | str | 交易所 (SH/SZ) |
| trading_day | QT_IndexQuote.TradingDay | datetime | 交易日 |
| prev_close | QT_IndexQuote.PrevClosePrice | float | 前收盘 |
| open_price | QT_IndexQuote.OpenPrice | float | 开盘价 |
| high_price | QT_IndexQuote.HighPrice | float | 最高价 |
| low_price | QT_IndexQuote.LowPrice | float | 最低价 |
| close_price | QT_IndexQuote.ClosePrice | float | 收盘价 |
| turnover_volume | QT_IndexQuote.TurnoverVolume | float | 成交量 |
| turnover_value | QT_IndexQuote.TurnoverValue | float | 成交额 |
| change_pct | QT_IndexQuote.ChangePCT | float | 涨跌幅 (%) |

## [[raw/gild/cn_eq_index_valuation/README|cn_eq_index_valuation]]— 指数估值指标

来源: LC_IndexDerivative + SecuMain
主键: `secu_code` + `trading_day`

| 列名 | 聚源字段 | 类型 | 说明 |
|------|---------|------|------|
| secu_code | SecuMain.SecuCode | str | 指数代码 |
| secu_abbr | SecuMain.SecuAbbr | str | 指数简称 |
| exchange | SecuMain.SecuMarket | str | 交易所 (SH/SZ/OT) |
| trading_day | LC_IndexDerivative.TradingDay | datetime | 交易日 |
| total_mv | LC_IndexDerivative.TotalMV | float | 指数总市值 (元) |
| negotiable_mv | LC_IndexDerivative.NegotiableMV | float | 流通市值 (元) |
| free_float_mv | LC_IndexDerivative.FreeFloatMV | float | 自由流通市值 (元) |
| pe_ttm | LC_IndexDerivative.PE_TTM | float | 滚动市盈率 |
| pe_lyr | LC_IndexDerivative.PE_LYR | float | 静态市盈率(LYR) |
| pb_lf | LC_IndexDerivative.PB_LF | float | 市净率(LF) |
| pb_mrq | LC_IndexDerivative.PB_MRQ | float | 市净率(MRQ) |
| pcf_lyr | LC_IndexDerivative.PCF_LYR | float | 静态市现率(LYR) |
| pcf_ttm | LC_IndexDerivative.PCF_TTM | float | 滚动市现率 |
| ps_lyr | LC_IndexDerivative.PS_LYR | float | 静态市销率(LYR) |
| ps_ttm | LC_IndexDerivative.PS_TTM | float | 滚动市销率 |
| dividend_ratio | LC_IndexDerivative.DividendRatio | float | 滚动股息率(%) |
| dividend_ratio_lyr | LC_IndexDerivative.DividendRatioLYR | float | 静态股息率(%) |
| dividend_ratio_lyr2 | LC_IndexDerivative.DividendRatioLYR2 | float | 静态股息率(报告期)(%) |
| dividend_ratio2 | LC_IndexDerivative.DividendRatio2 | float | 滚动股息率(报告期)(%) |
| pe_ttm_ex_neg | LC_IndexDerivative.PE_TTM_ExNeg | float | 滚动PE剔除负值 |
| pe_lyr_ex_neg | LC_IndexDerivative.PE_LYR_ExNeg | float | 静态PE剔除负值 |
| pb_lf_ex_neg | LC_IndexDerivative.PB_LF_ExNeg | float | PB(LF)剔除负值 |
| pb_mrq_ex_neg | LC_IndexDerivative.PB_MRQ_ExNeg | float | PB(MRQ)剔除负值 |
| pcf_lyr_ex_neg | LC_IndexDerivative.PCF_LYR_ExNeg | float | 静态PCF剔除负值 |
| pcf_ttm_ex_neg | LC_IndexDerivative.PCF_TTM_ExNeg | float | 滚动PCF剔除负值 |
| risk_premium | LC_IndexDerivative.RiskPremium | float | 风险溢价(%) |
| risk_premium_div_lyr | LC_IndexDerivative.RiskPremium_DivLYR | float | 风险溢价(静态股息率)(%) |
| risk_premium_div | LC_IndexDerivative.RiskPremium_Div | float | 风险溢价(滚动股息率)(%) |
| risk_premium_ratio | LC_IndexDerivative.RiskPremium1 | float | 风险溢价(比值) |
| risk_premium_div_lyr_ratio | LC_IndexDerivative.RiskPremium_DivLYR1 | float | 风险溢价(静态股息率)(比值) |
| risk_premium_div_ratio | LC_IndexDerivative.RiskPremium_Div1 | float | 风险溢价(滚动股息率)(比值) |
| peg | LC_IndexDerivative.PEG | float | 历史PEG |
| loss_nc | LC_IndexDerivative.LossNC | int | 亏损成份股数量 |
| index_nc | LC_IndexDerivative.IndexNC | int | 成份股数量 |

## [[raw/gild/cn_fi_rate/README|cn_fi_rate]]— 中债登国债+政金债收益率曲线

来源: Bond_CBYieldCurve (CB = ChinaBond, 中债登)
主键: `end_date` + `curve_code` + `yield_type_code` + `years_to_maturity`

| 列名 | 聚源字段 | 类型 | 说明 |
|------|---------|------|------|
| end_date | Bond_CBYieldCurve.EndDate | datetime | 交易日 |
| curve_code | Bond_CBYieldCurve.CurveCode | int | 曲线代码: 10=中债国债 / 12=中债政策性金融债 |
| curve_type | Bond_CBYieldCurve.CurveType | str | 中文名 |
| yield_type | Bond_CBYieldCurve.YieldType | str | 到期 / 即期 |
| yield_type_code | Bond_CBYieldCurve.YieldTypeCode | int | 1=到期 (YTM) / 2=即期 |
| years_to_maturity | Bond_CBYieldCurve.YearsToMaturity | float | 待偿期 (年) |
| yield_rate | Bond_CBYieldCurve."YIELD" | float | 收益率 (小数, 0.025 = 2.5%) |

## [[raw/gild/cn_fi_ccdc_index/README|cn_fi_ccdc_index]]— 中债指数行情

来源: Bond_CBIndexQuote + SecuMain
主键: `secu_code` + `trading_day`

| 列名 | 聚源字段 | 类型 | 说明 |
|------|---------|------|------|
| secu_code | SecuMain.SecuCode | str | 指数代码 |
| chi_name | SecuMain.ChiName | str | 指数中文名 |
| trading_day | Bond_CBIndexQuote.TradingDay | datetime | 交易日 |
| close_price | Bond_CBIndexQuote.ClosePrice | float | 全价指数收盘 |
| prev_close | Bond_CBIndexQuote.PrevClosePrice | float | 全价指数前收 |
| change_pct | Bond_CBIndexQuote.ChangePCT | float | 全价指数涨跌幅 (%) |
| net_price_index | Bond_CBIndexQuote.NetPriceIndex | object | 净价指数 |
| pre_net_price_index | Bond_CBIndexQuote.PreNetPriceIndex | object | 净价指数前值 |
| net_price_change_pct | Bond_CBIndexQuote.NetPriceChangePCT | float | 净价涨跌幅 (%) |
| dirty_price_index | Bond_CBIndexQuote.DirtyPriceIndex | object | 脏价指数 |
| index_close_price | Bond_CBIndexQuote.IndexClosePrice | float | 财富指数收盘 |
| index_prev_close | Bond_CBIndexQuote.IndexPrevClose | float | 财富指数前收 |
| index_change_pct | Bond_CBIndexQuote.IndexChangePCT | float | 财富指数涨跌幅 (%) |
| ytm | Bond_CBIndexQuote.YTM | float | 到期收益率 (%) |
| duration | Bond_CBIndexQuote.Duration | float | 久期 |
| total_mv | Bond_CBIndexQuote.TotalMV | float | 总市值 (万元) |

## [[raw/gild/cn_fi_index_quote/README|cn_fi_index_quote]]— 债券指数日行情

来源: QT_IndexQuote + SecuMain (过滤债券类指数)
主键: `secu_code` + `trading_day`

| 列名 | 聚源字段 | 类型 | 说明 |
|------|---------|------|------|
| secu_code | SecuMain.SecuCode | str | 指数代码 |
| secu_abbr | SecuMain.SecuAbbr | str | 指数简称 |
| chi_name | SecuMain.ChiName | str | 指数中文全称 |
| trading_day | QT_IndexQuote.TradingDay | datetime | 交易日 |
| prev_close | QT_IndexQuote.PrevClosePrice | float | 前收盘 |
| open_price | QT_IndexQuote.OpenPrice | float | 开盘价 |
| high_price | QT_IndexQuote.HighPrice | float | 最高价 |
| low_price | QT_IndexQuote.LowPrice | float | 最低价 |
| close_price | QT_IndexQuote.ClosePrice | float | 收盘价 |
| turnover_volume | QT_IndexQuote.TurnoverVolume | float | 成交量 |
| turnover_value | QT_IndexQuote.TurnoverValue | float | 成交额 |
| change_pct | QT_IndexQuote.ChangePCT | float | 涨跌幅 (%) |

## [[raw/gild/cn_macro_key_series/README|cn_macro_key_series]]— 宏观关键序列

来源: LC_MacroIndexData (精选关键指标)
主键: `indicator_code` + `end_date`

| 列名 | 聚源字段 | 类型 | 说明 |
|------|---------|------|------|
| indicator_code | LC_MacroIndexData.IndicatorCode | int | 指标代码 |
| indicator_name | LC_MacroIndexData.IndicatorName | str | 指标名称 |
| end_date | LC_MacroIndexData.EndDate | datetime | 数据截止日期 |
| pub_date | LC_MacroIndexData.PubDate | datetime | 发布日期 |
| data_value | LC_MacroIndexData.DataValue | float | 指标值 |
| power_number | LC_MacroIndexData.PowerNumber | int | 量纲幂次 |

## [[raw/gild/cn_eq_stock_quote_1d/README|cn_eq_stock_quote_1d]]— A股个股日行情 + 复权因子

来源: QT_DailyQuote LEFT JOIN QT_StockAdjustFactor
主键: `secu_code` + `trading_day`

| 列名 | 聚源字段 | 类型 | 说明 |
|------|---------|------|------|
| secu_code | SecuMain.SecuCode | string | 证券代码 (如 600519) |
| secu_abbr | SecuMain.SecuAbbr | string | 证券简称 |
| exchange | SecuMain.SecuMarket | string | 交易所 (SH/SZ) |
| trading_day | QT_DailyQuote.TradingDay | datetime | 交易日 |
| prev_close | QT_DailyQuote.PrevClosePrice | float | 昨收盘 (元) |
| open_price | QT_DailyQuote.OpenPrice | float | 今开盘 (元) |
| high_price | QT_DailyQuote.HighPrice | float | 最高价 (元) |
| low_price | QT_DailyQuote.LowPrice | float | 最低价 (元) |
| close_price | QT_DailyQuote.ClosePrice | float | 收盘价 (元) |
| turnover_volume | QT_DailyQuote.TurnoverVolume | int | 成交量 (股) |
| turnover_value | QT_DailyQuote.TurnoverValue | float | 成交金额 (元) |
| turnover_deals | QT_DailyQuote.TurnoverDeals | int | 成交笔数 |
| adj_factor | QT_StockAdjustFactor.AdjustingFactor | float | 比例复权因子 (逐日填充, 默认1) |

## [[raw/gild/cn_eq_stock_dividinfo/README|cn_eq_stock_dividinfo]]— 公司分红

来源: LC_Dividend JOIN SecuMain
主键: `(secucode, enddate, eventprocedure)`

| 列名 | 聚源字段 | 类型 | 说明 |
|------|---------|------|------|
| secucode | SecuMain.SecuCode | string | 证券代码 |
| secuabbr | SecuMain.SecuAbbr | string | 证券简称 |
| exchange | SecuMain.SecuMarket | string | 交易所 (SH/SZ) |
| enddate | LC_Dividend.EndDate | datetime | 分红基准日/报告期末 |
| eventprocedure | LC_Dividend.EventProcedure | int | 事件进程 |
| ifdividend | LC_Dividend.IfDividend | int | 是否分红 |
| schemetype | LC_Dividend.SchemeType | int | 方案类型 (10正常/20修正) |
| latestinfopubldate | LC_Dividend.LatestInfoPublDate | datetime | 最新公告日 |
| bonusshareratio | LC_Dividend.BonusShareRatio | float | 送股比例 (每10股) |
| tranaddshareraio | LC_Dividend.TranAddShareRaio | float | 转增比例 (每10股) |
| cashdivirmb | LC_Dividend.CashDiviRMB | float | 每股派现 (元, 税前) |
| actualcashdivirmb | LC_Dividend.ActualCashDiviRMB | float | 每股实际派现 (元, 税后) |
| rightregdate | LC_Dividend.RightRegDate | datetime | 股权登记日 |
| exdividate | LC_Dividend.ExDiviDate | datetime | 除权除息日 |
| totalcashdivicomrmb | LC_Dividend.TotalCashDiviComRMB | float | 现金分红总额 (万元) |
| divibase | LC_Dividend.DiviBase | float | 分红基数 (万股) |

## [[raw/gild/cn_eq_stock_adj_factor/README|cn_eq_stock_adj_factor]]— 股票复权因子快照

来源: QT_StockAdjustFactor JOIN SecuMain
主键: `(secu_code, ex_divi_date)`

| 列名 | 聚源字段 | 类型 | 说明 |
|------|---------|------|------|
| secu_code | SecuMain.SecuCode | string | 证券代码 |
| adj_factor | QT_StockAdjustFactor.AdjustingFactor | float | 比例复权因子 |
| ex_divi_date | QT_StockAdjustFactor.ExDiviDate | datetime | 除权除息日 |

## [[raw/gild/cn_fi_index_basicinfo/README|cn_fi_index_basicinfo]]— 债券指数基本信息

来源: Bond_IndexBasicInfo
主键: `(secu_code)`

| 列名 | 聚源字段 | 类型 | 说明 |
|------|---------|------|------|
| secu_code | SecuCode | string | 指数代码 |
| secu_abbr | SecuAbbr | string | 指数简称 |
| chi_name | ChiName | string | 指数全称 |
| index_type | IndexType | int | 指数类型 |
| pub_org | PubOrg | string | 发布机构 |
| pub_date | PubDate | datetime | 发布日期 |
| base_date | BaseDate | datetime | 基期日期 |
| base_point | BasePoint | float | 基期点数 |
| component_sum | ComponentSum | float | 成分数 |

## [[raw/gild/cn_fund_nav/README|cn_fund_nav]]— 基金净值

来源: MF_NetValue + MF_AdjustingFactor
主键: `(fundcode, enddate)`

| 列名 | 聚源字段 | 类型 | 说明 |
|------|---------|------|------|
| fundcode | SecuMain.SecuCode | string | 基金代码 |
| fundabbr | SecuMain.SecuAbbr | string | 基金简称 |
| enddate | MF_NetValue.EndDate | datetime | 净值日期 |
| unitnv | MF_NetValue.UnitNV | float | 单位净值 |
| accumulatedunitnv | MF_NetValue.AccumulatedUnitNV | float | 累计净值 |
| nv | MF_NetValue.NV | float | 资产净值 |
| dailyprofit | MF_NetValue.DailyProfit | float | 日收益 (货基) |
| latestweeklyyield | MF_NetValue.LatestWeeklyYield | float | 最新7日年化 (货基) |
| nvdailygrowthrate | MF_NetValue.NVDailyGrowthRate | float | 日增长率 |
| growthratefactor | MF_AdjustingFactor.GrowthRateFactor | float | 增长率复权因子 |
| reinvestratefactor | MF_AdjustingFactor.ReinvestRateFactor | float | 再投资复权因子 |

## [[raw/gild/cn_fund_share/README|cn_fund_share]]— 基金份额变动

来源: MF_SharesChange
主键: `(fundcode, enddate, statperiod)`

| 列名 | 聚源字段 | 类型 | 说明 |
|------|---------|------|------|
| fundcode | SecuMain.SecuCode | string | 基金代码 |
| statperiod | MF_SharesChange.StatPeriod | string | 统计周期 |
| startdate | MF_SharesChange.StartDate | datetime | 起始日 |
| enddate | MF_SharesChange.EndDate | datetime | 截止日 |
| startshares | MF_SharesChange.StartShares | float | 期初份额 |
| endshares | MF_SharesChange.EndShares | float | 期末份额 |
| applyingshares | MF_SharesChange.ApplyingShares | float | 申购份额 |
| redeemshares | MF_SharesChange.RedeemShares | float | 赎回份额 |

## [[raw/gild/cn_fund_manager/README|cn_fund_manager]]— 基金经理变更

来源: MF_FundManagerNew
主键: `(fundcode, personalcode, accessiondate)`

| 列名 | 聚源字段 | 类型 | 说明 |
|------|---------|------|------|
| fundcode | SecuMain.SecuCode | string | 基金代码 |
| personalcode | MF_FundManagerNew.PersonalCode | int | 人员编码 |
| name | MF_FundManagerNew.Name | string | 姓名 |
| accessiondate | MF_FundManagerNew.AccessionDate | datetime | 上任日期 |
| dimissiondate | MF_FundManagerNew.DimissionDate | datetime | 离任日期 |
| incumbent | MF_FundManagerNew.Incumbent | int | 是否在任 |
| managementtime | MF_FundManagerNew.ManagementTime | float | 管理年限 |
| performance | MF_FundManagerNew.Performance | float | 任职回报 |

## [[raw/gild/cn_fut_wr_stat/README|cn_fut_wr_stat]]— 期货仓单统计

来源: Fut_WarehouseReceipt
主键: `(optioncode, enddate, reportperiod)`

| 列名 | 聚源字段 | 类型 | 说明 |
|------|---------|------|------|
| optioncode | Fut_WarehouseReceipt.OptionCode | int | 品种代码 |
| optionname | Fut_WarehouseReceipt.OptionName | string | 品种名称 |
| enddate | Fut_WarehouseReceipt.EndDate | datetime | 统计日期 |
| exchangecode | Fut_WarehouseReceipt.ExchangeCode | int | 交易所代码 |
| exchange_name | 映射 | string | 交易所名称 |
| wrqcurrent | Fut_WarehouseReceipt.WRQCurrent | float | 当期仓单量 |
| wrqprior | Fut_WarehouseReceipt.WRQPrior | float | 上期仓单量 |
| stockcurrent | Fut_WarehouseReceipt.StockCurrent | float | 当期库存 |
| stockprior | Fut_WarehouseReceipt.StockPrior | float | 上期库存 |

## [[raw/gild/cn_macro_gdp/README|cn_macro_gdp]]— GDP 数据

来源: ED_GDPQuarterly
主键: `(enddate, reportperiod, adjustmark)`

| 列名 | 聚源字段 | 类型 | 说明 |
|------|---------|------|------|
| enddate | ED_GDPQuarterly.EndDate | datetime | 截止日期 |
| reportperiod | ED_GDPQuarterly.ReportPeriod | int | 报告期 |
| adjustmark | ED_GDPQuarterly.AdjustMark | int | 调整标记 |
| gdp | ED_GDPQuarterly.GDP | float | GDP (亿元) |
| gdpgrowthyoy | ED_GDPQuarterly.GDPGrowthYOY | float | GDP同比增长率 |
| primaryindustrygdp | ED_GDPQuarterly.PrimaryIndustryGDP | float | 第一产业 |
| secondindustrygdp | ED_GDPQuarterly.SecondIndustryGDP | float | 第二产业 |
| thirdindustrygdp | ED_GDPQuarterly.ThirdIndustryGDP | float | 第三产业 |
| gdppercapita | ED_GDPQuarterly.GDPPerCapita | float | 人均GDP |

## [[raw/gild/cn_macro_price/README|cn_macro_price]]— 宏观价格指标

来源: ED_ConsumerPriceIndex / ED_ProducerPIForMP
主键: `(enddate, reportperiod)`

| 列名 | 聚源字段 | 类型 | 说明 |
|------|---------|------|------|
| enddate | EndDate | datetime | 截止日期 |
| reportperiod | ReportPeriod | int | 报告期 |
| cpi | ED_ConsumerPriceIndex.CPI | float | CPI 总指数 |
| cpifood | ED_ConsumerPriceIndex.CPIFood | float | 食品CPI |
| cpimeatpoultry | ED_ConsumerPriceIndex.CPIMeatPoultry | float | 畜肉CPI |
| cpihousing | ED_ConsumerPriceIndex.CPIHousing | float | 居住CPI |

## [[raw/gild/cn_eq_stock_price_limit/README|cn_eq_stock_price_limit]]— A股涨跌停价

来源: QT_PriceLimit JOIN SecuMain
主键: `(secu_code, trading_day)`

| 列名 | 聚源字段 | 类型 | 说明 |
|------|---------|------|------|
| secu_code | SecuMain.SecuCode | string | 证券代码 |
| exchange | SecuMain.SecuMarket | string | 交易所 (SH/SZ) |
| trading_day | QT_PriceLimit.TradingDay | datetime | 交易日 |
| prev_close | QT_PriceLimit.PrevClosePrice | float64 | 前收盘价 |
| up_limit | QT_PriceLimit.PriceCeiling | float64 | 涨停价 |
| down_limit | QT_PriceLimit.PriceFloor | float64 | 跌停价 |

## [[raw/gild/hk_eq_stock_basicinfo/README|hk_eq_stock_basicinfo]]— 港股证券基础信息

来源: HK_SecuMain + HK_StockArchives
主键: `innercode`

| 列名 | 聚源字段 | 类型 | 说明 |
|------|---------|------|------|
| innercode | HK_SecuMain.InnerCode | int | 聚源内部编码 |
| secucode | HK_SecuMain.SecuCode | string | 证券代码 |
| secuabbr | HK_SecuMain.SecuAbbr | string | 证券简称 |
| chiname | HK_StockArchives.ChiName | string | 中文全称 |
| engname | HK_StockArchives.EngName | string | 英文全称 |
| secucategory | HK_SecuMain.SecuCategory | int | 证券类别码 (1=普通股) |
| listeddate | HK_SecuMain.ListedDate | datetime | 上市日期 |
| listedstate | HK_SecuMain.ListedState | int | 上市状态 (1=在市) |
| listedsector | HK_SecuMain.ListedSector | int | 板块 (主板/创业板) |
| companycode | HK_StockArchives.CompanyCode | int | 公司代码 |
| business | HK_StockArchives.Business | string | 主营业务 |

## [[raw/gild/hk_eq_stock_adj_factor/README|hk_eq_stock_adj_factor]]— 港股复权因子

来源: HK_AdjustingFactor
主键: `(secucode, exdate)`

| 列名 | 聚源字段 | 类型 | 说明 |
|------|---------|------|------|
| secucode | HK_SecuMain.SecuCode | string | 证券代码 |
| secuabbr | HK_SecuMain.SecuAbbr | string | 证券简称 |
| exdate | HK_AdjustingFactor.ExDate | datetime | 除权除息日 |
| ratioadjustingfactor | HK_AdjustingFactor.RatioAdjustingFactor | float | 比例复权因子 |

## [[raw/gild/hk_eq_stock_quote_1d/README|hk_eq_stock_quote_1d]]— 港股日行情

来源: QT_HKDailyQuote + HK_SecuMain
主键: `(secucode, tradingday)`

| 列名 | 聚源字段 | 类型 | 说明 |
|------|---------|------|------|
| secucode | HK_SecuMain.SecuCode | string | 证券代码 |
| secuabbr | HK_SecuMain.SecuAbbr | string | 证券简称 |
| tradingday | QT_HKDailyQuote.TradingDay | datetime | 交易日 |
| prevcloseprice | QT_HKDailyQuote.PrevClosePrice | float | 昨收盘 (HKD) |
| openprice | QT_HKDailyQuote.OpenPrice | float | 开盘价 |
| highprice | QT_HKDailyQuote.HighPrice | float | 最高价 |
| lowprice | QT_HKDailyQuote.LowPrice | float | 最低价 |
| closeprice | QT_HKDailyQuote.ClosePrice | float | 收盘价 |
| turnovervolume | QT_HKDailyQuote.TurnoverVolume | int | 成交量 (股) |
| turnovervalue | QT_HKDailyQuote.TurnoverValue | float | 成交金额 |
| change | QT_HKDailyQuote.Change | float | 涨跌 |
| changepct | QT_HKDailyQuote.ChangePct | float | 涨跌幅 (%) |

## [[raw/gild/hk_eq_stock_valuation_1d/README|hk_eq_stock_valuation_1d]]— 港股日度估值指标

来源: QT_HKDailyValuationIndex + HK_SecuMain
主键: `(secucode, tradingday)`

| 列名 | 聚源字段 | 类型 | 说明 |
|------|---------|------|------|
| secucode | HK_SecuMain.SecuCode | string | 证券代码 |
| tradingday | QT_HKDailyValuationIndex.TradingDay | datetime | 交易日 |
| closeprice | QT_HKDailyValuationIndex.ClosePrice | float | 收盘价 |
| hkstkshares | QT_HKDailyValuationIndex.HKStkShares | float | 总股本 |
| hkstkmv | QT_HKDailyValuationIndex.HKStkMV | float | 总市值 |
| negotiablemv | QT_HKDailyValuationIndex.NegotiableMV | float | 流通市值 |
| turnoverrate | QT_HKDailyValuationIndex.TurnoverRate | float | 换手率 (%) |
| peratio | QT_HKDailyValuationIndex.PERatio | float | PE (静态年报) |
| fpe | QT_HKDailyValuationIndex.FPE | float | 前瞻 PE |
| pettm | QT_HKDailyValuationIndex.PETTM | float | PE TTM |
| ps | QT_HKDailyValuationIndex.PS | float | PS (静态) |
| psttm | QT_HKDailyValuationIndex.PSTTM | float | PS TTM |
| pb | QT_HKDailyValuationIndex.PB | float | PB |
| pcf | QT_HKDailyValuationIndex.PCF | float | PCF (静态) |
| pcfttm | QT_HKDailyValuationIndex.PCFTTM | float | PCF TTM |
| dividendratiofy | QT_HKDailyValuationIndex.DividendRatioFY | float | 股息率 (财年) |
| dividendratiorw | QT_HKDailyValuationIndex.DividendRatioRW | float | 滚动股息率 |
| yvolatility | QT_HKDailyValuationIndex.YVolatility | float | 年化波动率 |

## [[raw/gild/hk_eq_stock_fininfo/bs/README|hk_eq_stock_fininfo/bs]]— 港股资产负债表 (竖表)

来源: HK_BalanceSheet + HK_SecuMain
主键: `(secucode, enddate, projectname, itemname, ifmerged, ifadjusted, periodmark)`
筛选: `IfMerged=1 AND IfAdjusted=2`

关键列: `projectname` (业务科目), `itemname` (原始科目), `amountatbegin`, `amountatend`, `itemtype` (1=资产/2=负债/3=权益), `financialitem` (科目编码)

## [[raw/gild/hk_eq_stock_fininfo/is/README|hk_eq_stock_fininfo/is]]— 港股利润表 (竖表)

来源: HK_IncomeStatement + HK_SecuMain
主键: `(secucode, enddate, projectname, ifmerged, ifadjusted, periodmark)`
筛选: `IfMerged=1 AND IfAdjusted=2`

关键列: `projectname`, `thisperiodaccount`, `lastperiodaccount`, `itemtype`

> 注意: 无 `itemname`/`financialitem` 字段 (与 bs/cf 不一致, 聚源 DDL 如此)

## [[raw/gild/hk_eq_stock_fininfo/cf/README|hk_eq_stock_fininfo/cf]]— 港股现金流量表 (竖表)

来源: HK_CashFlowStatement + HK_SecuMain
主键: `(secucode, enddate, projectname, itemname, ifmerged, ifadjusted, periodmark)`
筛选: `IfMerged=1 AND IfAdjusted=2`

关键列: `projectname`, `itemname`, `thisperiodaccount`, `lastperiodaccount`, `itemtype` (1=经营/2=投资/3=筹资)

## [[raw/gild/hk_eq_stock_fininfo/fin_index/README|hk_eq_stock_fininfo/fin_index]]— 港股财务主要指标 (横表)

来源: HK_CompanyFinIndex + HK_SecuMain
主键: `(secucode, enddate, periodmark, ifadjusted)`

核心列分组:
- 每股: `epsbasic, eps`
- 资产负债: `totalassets, currentassets, totalliability, totalshareholderequity, sharecapital, reserves`
- 利润: `operatingincome, operatingprofit, earningbeforetax, earningaftertax, profittoshareholders, dividend`
- 现金流: `netoperatecashflow, netinvestcashflow, netfinancecashflow, netcashflow, cashequivalentendper`

## [[raw/gild/cn_cm_opt_iv/README|cn_cm_opt_iv]]— 商品期权隐含波动率 (全品种)

来源: Opt_DailyQuote + Opt_OptionContract
主键: `(trade_date, contract_code)`

| 列名 | 聚源字段 | 类型 | 说明 |
|------|---------|------|------|
| trade_date | Opt_DailyQuote.TradingDate | datetime | 交易日 |
| contract_code | Opt_OptionContract.ContractCode | int | 合约内部代码 |
| trading_code | Opt_OptionContract.TradingCode | string | 合约交易代码 |
| underlying_name | Opt_OptionContract.ULAName | string | 底层品种名 |
| strike_price | Opt_OptionContract.StrikePrice | float | 行权价 |
| contract_type | Opt_OptionContract.ContractType | int | 合约类型 (1=认购/2=认沽) |
| close_price | Opt_DailyQuote.ClosePrice | float | 收盘价 |
| settle_price | Opt_DailyQuote.SettlePrice | float | 结算价 |
| implied_volatility | Opt_DailyQuote.ImpliedVolatility | float | 聚源预计算 IV (十进制) |
| volume | Opt_DailyQuote.Volume | int | 成交量 |
| open_interest | Opt_DailyQuote.OpenInterest | int | 持仓量 |

## [[raw/gild/cn_cm_fut_variety/README|cn_cm_fut_variety]]— 商品期货品种规格

来源: Fut_FuturesContract (表 665)
主键: `variety_inner_code`

| 列名 | 聚源字段 | 类型 | 说明 |
|------|---------|------|------|
| variety_inner_code | Fut_FuturesContract.VarietyInnerCode | int | 品种内部编码 |
| variety_name | — | str | 品种名称 (如"螺纹钢期货") |
| trading_code | Fut_FuturesContract.TradingCode | str | 交易代码 (RB/MA/I) |
| exchange_code / exchange_name | Fut_FuturesContract.Exchange | int/str | 交易所代码/名称 |
| contract_type / contract_type_name | Fut_FuturesContract.ContractType | int/str | 合约类型 (1=商品期货) |
| product_code / product_name | — | int/str | CT_Product 品种代码 |
| contract_multi | Fut_FuturesContract.ContractMulti | str | 交易单位/合约乘数 (文字) |
| price_unit | Fut_FuturesContract.PriceUnit | str | 报价单位 |
| min_change_unit | Fut_FuturesContract.MinChangeUnit | str | 最小变动价位 |
| daily_limit | Fut_FuturesContract.DailyLimit | str | 每日涨跌幅规则 |
| contract_month | — | str | 合约月份规则 |
| night_trading_time | — | str | 夜盘时间描述 |
| last_trading_date_rule | — | str | 最后交易日规则 |
| delivery_date_rule | — | str | 交割日期规则 |
| margin_ratio | Fut_FuturesContract.MarginRatio | float | 合约交易保证金率 |
| contract_state | — | int | 品种状态 |

## [[raw/gild/cn_cm_fut_contract/README|cn_cm_fut_contract]]— 商品期货合约

来源: Fut_ContractMain (表 953, 筛选 ContractType=1, IfReal=1, 国内 5 大交易所)
主键: `contract_inner_code`

| 列名 | 聚源字段 | 类型 | 说明 |
|------|---------|------|------|
| contract_inner_code | Fut_ContractMain.InnerCode | int | 合约内部编码 |
| contract_code / contract_abbr | ContractCode/Abbr | str | 合约代码 (如 RB2501) / 简称 |
| exchange_code / exchange_name | Exchange | int/str | 交易所代码/名称 |
| product_code / product_name | — | int/str | 品种代码/名称 |
| trading_code | TradingCode | str | 品种交易代码 (RB/MA) |
| contract_type / contract_type_name | ContractType | int/str | 合约类型 (1=商品期货) |
| delivery_year / delivery_month | — | str | 交割年/月 |
| effective_date | EffectiveDate | date | 合约上市日 |
| last_trading_date | LastTradingDate | date | 最后交易日 |
| delivery_date | DeliveryDate | date | 交割日期 |
| last_delivery_date | LastDeliveryDate | date | 最后交割日 |
| contract_state | ContractState | int | 合约状态 |
| contract_multiplier / contract_multiplier_desc | ContractMultiplier | int/str | 合约乘数 (数值+描述) |
| price_unit | PriceUnit | str | 报价单位 |
| min_change_unit | MinChangeUnit | str | 最小变动价位 |
| initial_margin_ratio / min_margin_ratio | — | float | 最初/最低交易保证金率 (%) |

## [[raw/gild/cn_cm_fut_quote_1d/README|cn_cm_fut_quote_1d]]— 商品期货合约日行情

来源: Fut_DailyQuote (JOIN Fut_ContractMain/Fut_FuturesContract)
主键: `(trade_date, contract_inner_code)`

| 列名 | 聚源字段 | 类型 | 说明 |
|------|---------|------|------|
| trade_date | Fut_DailyQuote.TradingDate | datetime | 交易日 |
| contract_code | Fut_ContractMain.ContractCode | str | 合约代码 (RB2501) |
| contract_inner_code | Fut_DailyQuote.InnerCode | int | 合约内部编码 |
| variety_name | Fut_FuturesContract.VarietyName | str | 品种名 |
| exchange_code / exchange_name | — | int/str | 交易所代码/名称 |
| product_code / product_name | — | int/str | 品种代码/名称 |
| main_contract_mark | Fut_DailyQuote.MainContractMark | int | 主力合约标识 (1=主力) |
| continuum_mark | Fut_DailyQuote.ContinuumMark | int | 连续合约标识 |
| prev_settle / open / high / low / close / settle | — | float | 昨结/OHLC/结算 |
| volume / open_interest / oi_change | — | int | 成交量/持仓量/持仓变化 |
| turnover | — | float | 成交额 |

## [[raw/gild/cn_eq_stock_consensus/README|cn_eq_stock_consensus]]— A 股一致预期

来源: 聚源 C_MainFunction_Factor (多分析师聚合)
主键: `(secucode, caldate, forecastyear, statisperiod, statistype)`

覆盖 22 类预测指标 (EPS / BPS / OCFPS / DPS / OpIncome / OpCost / OpProfit / TotalProfit / NetProfit / PNetProfit / EBIT / EBITDA / ROE / ROA / ROIC / PE / PB / PS / EV / GrossProfitRate / DividenRatio), 每类 5 个分位数 (min/max/avg/med/sd)

| 列名 | 类型 | 说明 |
|------|------|------|
| exchange | str | 交易所代码 |
| id / jsid | int | 聚源主键/更新标识 |
| enddate | datetime | 预测截止日期 |
| caldate | datetime | 统计日期 |
| updatetime | datetime | 数据最后更新时间 |
| innercode | int | 证券内部编码 |
| secucode / secuabbr | str | 证券代码/简称 |
| forecastyear | int | 预测年度 |
| statisperiod | int | 统计期长度 (如 30d/90d/180d) |
| statistype | str | 统计类型 |
| {metric}{min\|max\|avg\|med\|sd} | float | 22 类指标 x 5 统计量 = 110 列 |

## [[raw/gild/cn_eq_stock_profit_forecast/README|cn_eq_stock_profit_forecast]]— A 股分析师个股盈利预测明细

来源: 聚源 C_RProfitForecast (每条研报一行, 未聚合)
主键: `(innercode, forecastyear, orgcode, writingdate, oid)`

| 列名 | 类型 | 说明 |
|------|------|------|
| id / oid / jsid | int | 聚源主键/研报 ID/更新标识 |
| innercode | int | 证券内部编码 |
| secucode / secuabbr | str | 证券代码/简称 |
| forecastyear | int | 预测年度 |
| title | str | 研报标题 |
| orgcode / orgnameabbr / orgname | int/str | 发布机构代码/简称/全称 |
| writingdate | datetime | 研报撰写日期 |
| ifforecast | int | 是否预测 (1=是) |
| currencyunit | str | 货币单位 (CNY/HKD/USD) |
| eps / bps / ocfps / dps | float | 每股预测值 |
| opincome / opcost / opprofit / totalprofit / netprofit / pnetprofit | float | 利润表预测 |
| ebit / ebitda | float | EBIT/EBITDA 预测 |
| roe / roa / roic | float | 回报率预测 |
| pe / pb / ps / ev | float | 估值指标预测 |
| grossprofitrate / dividenratio | float | 毛利率/分红率 |
| rating | str/int | 评级 |
| targetprice_min / targetprice_max / targetprice_avg | float | 目标价 |

## [[raw/gild/cn_eq_stock_suppcust/README|cn_eq_stock_suppcust]]— A 股前五大供应商/客户

来源: 聚源 LC_SupplierAndCustomer
主键: `(secucode, enddate, relationtype, serialnumber)`

| 列名 | 类型 | 说明 |
|------|------|------|
| secucode | str | 证券代码 |
| exchange | str | 交易所 |
| infopubldate | datetime | 披露日期 (PIT 对齐字段) |
| enddate | datetime | 报告期 |
| relationtype | int | 关系类型 (1=供应商, 2=客户) |
| serialnumber | int | 排名 (1-5 为前五大) |
| relatedpartyname | str | 关联方名称 |
| tradingvalue | float | 交易金额 (元) |
| ratio | float | 占比 (%) |
| remark | str | 备注 |

## [[raw/gild/us_eq_stock_basicinfo/README|us_eq_stock_basicinfo]]— 美股基础信息

来源: 聚源 US_SecuMain
主键: `secucode`

| 列名 | 类型 | 说明 |
|------|------|------|
| innercode | int | 证券内部编码 |
| secucode / engname / chiname | str | 代码/英文名/中文名 |
| secuabbr | str | 简称 |
| secucategory / secu_category_name | int/str | 证券类别代码+名称 |
| secumarket / secu_market_name | int/str | 交易所代码+名称 |
| listedsector | int | 上市板块 |
| listeddate / delistingdate | datetime | 上市/退市日期 |
| listedstate / listed_state_name | int/str | 上市状态 |
| companycode | int | 公司编码 |
| isin | str | ISIN 编码 |

## [[raw/gild/cn_eq_opt_quote_1d/README|cn_eq_opt_quote_1d]]— ETF/股指期权日行情 + 合约信息

来源: Opt_DailyQuote (891) JOIN Opt_OptionContract (887), SecuMain (标的)
主键: `(trading_code, trade_date)`

| 列名 | 类型 | 说明 |
|------|------|------|
| trade_date | date | 交易日期 |
| trading_code | str | 合约交易代码 |
| contract_code | int | 合约编码 |
| contract_abbr | str | 合约简称 |
| exchange_code | int | 交易所 (83=上交所 90=深交所 51=中金所) |
| exchange_name | str | 交易所名称 |
| ula_type | int | 标的类型 (2=ETF期权 4=股指期权) |
| ula_type_name | str | 标的类型名称 |
| contract_type | int | 合约种类 (2=认购 3=认沽) |
| contract_type_name | str | 认购/认沽 |
| exercise_style | int | 执行方式 (10=欧式 20=美式) |
| exercise_style_name | str | 执行方式名称 |
| strike_price | float | 行权价格 |
| listing_date | date | 合约挂牌日期 |
| expiration_date | date | 到期日 |
| last_trading_date | date | 最后交易日 |
| delist_date | date | 合约摘牌日期 |
| contract_state | int | 合约状态 (10=交易 11=停牌 12=摘牌) |
| ula_inner_code | int | 标的内部编码 |
| ula_name | str | 标的名称 |
| ula_code | str | 标的证券代码 (含.SH/.SZ 后缀) |
| prev_settle | float | 前结算价 |
| open / high / low / close | float | OHLC |
| settle | float | 结算价 |
| volume | float | 成交量 (手) |
| turnover | float | 成交额 (元) |
| open_interest | float | 持仓量 |
| oi_change | float | 持仓量变化 |
| exercise_quantity | float | 行权量 |
| implied_volatility | float | 隐含波动率 |

## [[raw/gild/cn_eq_opt_greeks_1d/README|cn_eq_opt_greeks_1d]]— ETF/股指期权每日希腊字母

来源: Opt_DailyGreeks (893) JOIN Opt_OptionContract (887), SecuMain
主键: `(contract_code, trade_date)`

| 列名 | 类型 | 说明 |
|------|------|------|
| trade_date | date | 交易日期 |
| info_pub_date | date | 信息发布日 |
| contract_code | int | 合约编码 (主键) |
| trading_code | str | 合约交易代码 |
| contract_abbr | str | 合约简称 |
| ula_type | int | 标的类型 (2=ETF期权 4=股指期权) |
| ula_type_name | str | 标的类型名称 |
| contract_type | int | 合约种类 (2=认购 3=认沽) |
| contract_type_name | str | 合约种类名称 |
| ula_inner_code | int | 标的内部编码 |
| ula_name | str | 标的名称 |
| ula_code | str | 标的证券代码 (含 .SH/.SZ 后缀) |
| strike_price | float | 行权价格 |
| expiration_date | date | 到期日 |
| delta | float | Delta (认购正/认沽负, 范围 ~[-1,1]) |
| gamma | float | Gamma (正值) |
| vega | float | Vega (正值) |
| theta | float | Theta (一般负值) |
| rho | float | Rho (认购正认沽负) |

## [[raw/gild/cn_eq_fut_quote_1d/README|cn_eq_fut_quote_1d]]— 股指期货日行情

来源: Fut_TradingQuote (957) JOIN Fut_ContractMain, SecuMain (标的指数)
主键: `(contract_code, trade_date)`

| 列名 | 类型 | 说明 |
|------|------|------|
| trade_date | date | 交易日期 |
| contract_code | str | 合约代码 (如 IF2410) |
| exchange_code | int | 交易所代码 (20=中金所) |
| exchange_name | str | 中国金融期货交易所 |
| underlying_inner_code | int | 标的内部编码 |
| underlying_code | str | 标的指数代码 (000300/000016/000905/000852) |
| underlying_name | str | 标的指数名称 |
| series_flag | int | 合约序列 (1=当月 2=下月 3=隔季 4=下季) |
| main_contract_mark | int | 主力合约标志 (1=主力) |
| listing_date | date | 合约上市日期 |
| last_trading_date | date | 最后交易日 |
| delivery_date | date | 交割日期 |
| prev_settle | float | 前结算价 |
| prev_close | float | 前收盘价 |
| open / high / low / close | float | OHLC |
| settle | float | 结算价 |
| volume | float | 成交量 (手) |
| open_interest | float | 持仓量 (手) |
| oi_change | float | 持仓量变化 (手) |
| turnover | float | 成交金额 (元) |
| change_from_prev_settle | float | 收盘较前结算涨跌 |
| change_pct_from_prev_settle | float | 收盘较前结算涨跌幅 (%) |
| basis | float | 基差 = 期货收盘 - 现货收盘 |
| basis_annual_yield | float | 年化贴水率 (%) |
| contract_root | str | 品种根代码 (IF/IH/IC/IM) |
| remaining_term | int | 剩余期限 (自然日数) |

## [[raw/gild/cn_eq_fut_member_rank/README|cn_eq_fut_member_rank]]— 股指期货席位持仓排名

来源: Fut_MemberRankByContract (959)
主键: `(contract_code, trade_date, member_name, indicator_code)`

| 列名 | 类型 | 说明 |
|------|------|------|
| trade_date | date | 交易日期 |
| contract_code | str | 合约代码 (如 IF2410) |
| exchange_code | int | 交易所代码 (20=中金所) |
| exchange_name | str | 中国金融期货交易所 |
| indicator_code | int | 指标代码 (3=持买仓量 4=持卖仓量) |
| indicator_name | str | 指标名称 |
| rank | int | 名次 (1-20) |
| member_name | str | 会员简称 (期货公司名称) |
| member_code | str | 会员号 |
| volume | float | 持买/持卖仓量 (手) |
| volume_change | float | 较上期增减量 (手) |
| contract_root | str | 品种根代码 (IF/IH/IC/IM) |

## [[raw/gild/us_eq_stock_quote_1d/README|us_eq_stock_quote_1d]]— 美股日行情

来源: 聚源 US_DailyQuote
主键: `(secucode, tradingday)`

| 列名 | 类型 | 说明 |
|------|------|------|
| secucode | str | 证券代码 |
| secumarket | int | 交易所代码 |
| tradingday | datetime | 交易日 |
| open / high / low / close | float | OHLC |
| prevcloseprice | float | 昨收 |
| volume | float | 成交量 |
| turnovervalue | float | 成交额 |
| changepct | float | 涨跌幅 (%) |

## cn_idx_capflow_1d — 指数资金流动日频

来源: Index_CapitalFlow (tid=4219) JOIN SecuMain
主键: `(index_code, trading_day)`

| 列名 | 类型 | 说明 |
|------|------|------|
| index_code | str | 指数代码 |
| index_name | str | 指数简称 |
| trading_day | date | 交易日期 |
| buy_value_xl | float | 超大单买入金额(元) |
| sell_value_xl | float | 超大单卖出金额(元) |
| buy_value_l | float | 大单买入金额(元) |
| sell_value_l | float | 大单卖出金额(元) |
| buy_value_m | float | 中单买入金额(元) |
| sell_value_m | float | 中单卖出金额(元) |
| buy_value_s | float | 小单买入金额(元) |
| sell_value_s | float | 小单卖出金额(元) |
| net_buy_value | float | 净流入金额(元) |
| finance_value | float | 融资余额(元) |
| finance_buy_value | float | 融资买入额(元) |
| security_value | float | 融券余额(元) |
| hk_holdratio | float | 沪深港通持股比例(%) |
| hk_stock_change_rd | float | 沪深港通持股日变动股数 |
| hk_mv_change_rd | float | 沪深港通持股日变动市值(元) |

## [[raw/gild/cn_eq_stock_toplist_1d/README|cn_eq_stock_toplist_1d]]— 全市场股票龙虎榜

来源: LC_7PercentChange (主板) + LC_STIBOpTradInfo/LC_STIBOpTradInfoAtta (科创板)
主键: `(board, secu_code, trading_day, serial_num, stat_type)`

两源共有列 (核心):

| 列名 | 类型 | 说明 |
|------|------|------|
| board | str | 'main' 或 'stib' |
| secu_code | str | 证券代码 |
| secu_abbr | str | 证券简称 |
| exchange | str | 交易所 (SH/SZ/BJ) |
| trading_day | date | 交易截止日期 |
| trading_start_date | date | 交易起始日期 |
| abnormal_type | Int64 | 异动类型代码 |
| sales_dept_name | str | 营业部名称 |
| bo_code | Int64 | 营业部编号 |
| broker_code | Int64 | 所属券商编号 |
| broker_name | str | 所属券商名称 |
| buy_sum | float | 营业部买入金额(元) |
| sale_sum | float | 营业部卖出金额(元) |
| turnover_volume | float | 成交量 |
| turnover_value | float | 成交金额(元) |
| stat_type | Int64 | 统计方式 (10=买卖 11=买入 13=卖出) |
| stat_type_name | str | 统计方式名称 |
| serial_num | Int64 | 席位序号 |

主板独有列: accu_buy_sum, accu_sale_sum, turnover_prop, total_buy_sale_sum, change_pct, change_pct_offset, fluctuating_amplitude, turnover_rate, buying_ratio, selling_ratio, investor_type, investor_type_name
科创独有列: abnormal_type_des, abnormal_value, net_buy_sum, total_buy_sum, total_sale_sum

## [[raw/gild/cn_eq_stock_blocktrade_1d/README|cn_eq_stock_blocktrade_1d]]— 大宗交易成交明细

来源: LC_BlockTrading (tid=3655) JOIN SecuMain + CT_SystemConst
主键: `(secu_code, trading_day, serial_number)`

| 列名 | 类型 | 说明 |
|------|------|------|
| secu_code | str | 证券代码 |
| exchange | str | 交易所 (SH/SZ/BJ) |
| trading_day | date | 交易日期 |
| serial_number | Int64 | 序号 |
| trading_type | Int64 | 大宗交易方式 (1=协议 2=盘后定价) |
| trading_type_name | str | 大宗交易方式名称 |
| turnover_price | float | 成交价格(元) |
| turnover_value | float | 成交金额(元) |
| turnover_volume | float | 成交量(股) |
| pre_close_discount_rate | float | 相对昨收折价率(%) |
| close_discount_rate | float | 相对收盘折价率(%) |
| buy_sales_dept | str | 买入营业部名称 |
| buy_bo_code | Int64 | 买入营业部编号 |
| sell_sales_dept | str | 卖出营业部名称 |
| sell_bo_code | Int64 | 卖出营业部编号 |
| if_exclusive_trading | Int64 | 是否专场 (1=是 2=否) |

## cn_eq_toplist_attach — 境内股票交易公开营业部信息 (从表)

来源: CS_StockFluctuAttach (表名待确认)
主键: 待确认

> PENDING — 需在聚源 Oracle 环境执行 ALL_TAB_COMMENTS 查询定位表名和字段

## [[raw/gild/cn_eq_stock_capflow_1d/README|cn_eq_stock_capflow_1d]]— A股个股交易资金流向

来源: QT_TradingCapitalFlow (tid=21)
主键: `(secu_code, trading_day)`
档位阈值: s<4万, m=[4万,20万), l=[20万,100万), xl>=100万

| 列名 | 类型 | 说明 |
|------|------|------|
| secu_code | str | 证券代码 |
| secu_abbr | str | 证券简称 |
| exchange | str | 交易所 (SH/SZ/BJ) |
| trading_day | date | 交易日 |
| buy_value_s / sell_value_s | float | 小单买/卖金额 (元) |
| buy_volume_s / sell_volume_s | float | 小单买/卖量 (股) |
| buy_value_m / sell_value_m | float | 中单买/卖金额 |
| buy_volume_m / sell_volume_m | float | 中单买/卖量 |
| buy_value_l / sell_value_l | float | 大单买/卖金额 |
| buy_volume_l / sell_volume_l | float | 大单买/卖量 |
| buy_value_xl / sell_value_xl | float | 超大单买/卖金额 |
| buy_volume_xl / sell_volume_xl | float | 超大单买/卖量 |

## [[raw/gild/cn_eq_stock_margin_stat_1d/README|cn_eq_stock_margin_stat_1d]]— 融资融券全市场日度汇总

来源: MT_TradingStat (tid=946)
主键: `trading_day`

| 列名 | 类型 | 说明 |
|------|------|------|
| trading_day | date | 交易日期 |
| finance_buy_value | float | 融资买入额(元) |
| finance_value | float | 融资余额(元) |
| finance_refund_value | float | 融资偿还额(元) |
| security_volume | float | 融券余量(股) |
| security_value | float | 融券余额(元) |
| security_sell_volume | float | 融券卖出量(股) |
| trading_value | float | 融资融券余额(元) |
| negotiable_mv | float | A股流通市值(万元) |
| turnover_value | float | A股成交金额(万元) |

## [[raw/gild/cn_eq_stock_holdnum/README|cn_eq_stock_holdnum]]— A股股东户数

来源: LC_SHNumber + LC_STIBSHNumber (科创板)
主键: `(secucode, enddate)`

| 列名 | 类型 | 说明 |
|------|------|------|
| secucode | str | 证券代码 |
| exchange | str | 交易所 |
| enddate | date | 统计截止日 |
| infopubldate | date | 信息披露日 (PIT 锚点) |
| numapproximark | int | 约数标识 (1=户数估值) |
| shnum | int | 股东总户数 |
| averageholdsum | float | 户均持股数 (股) |
| holdproportionpaccount | float | 户均持股比例 |
| proportionchange | float | 户均持股比例变化 |
| avgholdsumgrquarter / proportiongrquarter | float | 季度环比增长率 |
| avgholdsumgrhalfayear / proportiongrhalfayear | float | 半年环比增长率 |
| ashnum / aaverageholdsum / aholdproportionpaccount | — | A 股口径 (a 前缀) |
| aproportionchange / aavgholdsumgrquarter / aproportiongrquarter | — | A 股季度环比 |
| aavgholdsumgrhalfayear / aproportiongrhalfayear | — | A 股半年环比 |
| afaverageholdsum / afholdproportionpaccount / afproportionchange | — | A 股流通口径 (af 前缀) |
| afavgholdsumgrquarter / afproportiongrquarter | — | A 股流通季度环比 |
| afavgholdsumgrhalfayear / afproportiongrhalfayear | — | A 股流通半年环比 |
| staffshnum | int | 职工股户数 (旧数据) |

## [[raw/gild/cn_eq_stock_holding_stat/README|cn_eq_stock_holding_stat]]— A股股东持股统计

来源: LC_StockHoldingSt (当前授权库无 LC_STIBStockHoldingSt)
主键: `(secu_code, enddate, ann_date, source_table, source_jsid)`

| 列名 | 类型 | 说明 |
|------|------|------|
| secu_code | str | 证券代码 |
| exchange | str | 交易所 |
| ann_date | datetime | 构造 PIT 可见日: COALESCE(InsertTime, StatDate, UpdateTime, EndDate) |
| source_jsid | int | 聚源源表 JSID |
| source_table | str | 来源表名，当前全为 LC_StockHoldingSt |
| id / innercode / companycode | int | 聚源内部键 |
| enddate | date | 统计截止日 / 报告期 |
| institutionsholdings / fundsholdings / qfiiholdings | float | 机构 / 基金 / QFII 持股数量基础口径 |
| institutionsholdingsa / fundsholdingsa / qfiiholdingsa | float | 机构 / 基金 / QFII 持股数量 A 口径 |
| institutionsholdingst / fundsholdingst / qfiiholdingst | float | 机构 / 基金 / QFII 持股数量 T 口径 |
| institutionsholdprop* / fundsholdprop* / qfiiholdprop* | float | 对应持股比例字段族，含基础/A/T 口径 |
| insurancecorpsholdingst / socialsecurityfundholdt / enterpriseannuitiesholdt | float | 保险 / 社保 / 企业年金持股数量 T 口径 |
| securitiescorpsholdingst / trustcompaniesholdingst / financecompholdingst | float | 券商 / 信托 / 财务公司持股数量 T 口径 |
| top10stockholdersamount / top10stockholdersprop | float | 前十大股东合计持股数量 / 比例 |
| updatetime / inserttime / statdate | datetime | 聚源更新时间 / 入库时间 / 统计日期 |

## [[raw/gild/cn_eq_stock_analyst_rating/README|cn_eq_stock_analyst_rating]]— A股分析师评级统计

来源: C_EX_Stock (跨市场表, 含科创板)
主键: `(secucode, enddate, statisperiod, statistype)`

| 列名 | 类型 | 说明 |
|------|------|------|
| secucode / exchange / enddate | — | 证券 + 截止日 |
| statisperiod | int | 统计周期 (日) |
| statistype | str | 统计类型 |
| standardscore | float | 综合评分 (1=强买 ~ 5=强卖) |
| ratingnum | int | 评级总数 (报告数) |
| ratingadd / ratingretain / ratingreduce / ratingfirst | int | 上调/维持/下调/首次覆盖 数 |
| buynum / addnum / neutralnum / reducenum / sellnum | int | 买入/增持/中性/减持/卖出 评级数 |
| orgbuy / orgadd / orgneutral / orgreduce / orgsell | int | 机构口径 评级数 |
| ratingorgnum | int | 覆盖机构数 |
| ratingrenum | int | 分析师报告数 |
| latestratingdate | date | 最新评级日期 |
| caldate | date | 计算日 |

## [[raw/gild/cn_eq_stock_analyst_target_price/README|cn_eq_stock_analyst_target_price]]— A股目标价统计

来源: C_EX_TargetPrice
主键: `(secucode, enddate, statisperiod, statistype)`

| 列名 | 类型 | 说明 |
|------|------|------|
| secucode / exchange / enddate | — | 证券 + 截止日 |
| statisperiod / statistype | — | 统计周期 / 类型 |
| targetpriceavg / extarpriavg | float | 均值 (剔除前/剔除后) |
| targetpricemax / extarprimax | float | 最大值 |
| targetpricemin / extarprimin | float | 最小值 |
| targetpricemedian / extarprimedian | float | 中位数 |
| targetpricesd / extarprisd | float | 标准差 |
| ntargetprice | int | 目标价条数 |
| norgtargetprice | int | 涉及机构数 |
| nresearcher | int | 涉及分析师数 |
| removethemaxandmin / exremaxandmin | int | 剔除条数/剔除后有效条数 |
| caldate | date | 计算日 |

## [[raw/gild/cn_fund_portfolio_detail/README|cn_fund_portfolio_detail]]— 基金持仓明细

来源: `MF_StockPortfolioDetail` + `SecuMain`
主键: `(fundcode, reportdate, stockcode)`

| 列名 | 类型 | 说明 |
|------|------|------|
| fundcode | string | 基金代码 |
| fundabbr | string | 基金简称 |
| infopubldate | datetime | 信息发布日 (PIT 锚) |
| reportdate | datetime | 报告期 |
| serialnumber | int | 持仓排名 |
| investtype | int | 投资类型 (1=股/2=债/...) |
| stockcode | string | 股票代码 |
| stockabbr | string | 股票简称 |
| stockexchange | string | 交易所 (SH/SZ/BJ/HK) |
| sharesholding | float | 持有股数 |
| changeofsharesholding | float | 持股变动 |
| marketvalue | float | 持有市值 (元) |
| ratioinnv | float | 占基金净值比例 (%) |

> Q1/Q3 仅前 10 大重仓; 半年报 (Q2)/年报 (Q4) 才有全持仓

## [[raw/gild/cn_fund_bond_portfolio_detail/README|cn_fund_bond_portfolio_detail]]— 基金债券持仓明细

来源: `MF_BondPortifolioDetail` + `SecuMain`
主键: `(fund_code, report_date, serial_number)`

| 列名 | 类型 | 说明 |
|------|------|------|
| fund_code | string | 基金代码 |
| fund_abbr | string | 基金简称 |
| infopubldate | datetime | 信息发布日 (PIT 锚) |
| reportdate | datetime | 报告期 |
| serialnumber | int | 持仓排名 |
| bond_code | string | 债券代码 |
| bond_abbr | string | 债券简称 |
| bond_exchange | string | 交易市场 (SH/SZ/IB/OTHER) |
| shares_holding | float | 持有数量 (张) |
| market_value | float | 市值 (元) |
| ratio_in_nv | float | 占净值比例 |
| if_convertible | int | 0=重仓债券, 1=转股期可转债, 2=ABS |

## [[raw/gild/cn_fund_future_portfolio_detail/README|cn_fund_future_portfolio_detail]]— 基金期货持仓明细

来源: `MF_FundFuturesDetail` + `SecuMain` + `Fut_ContractMain`
主键: `(fund_code, report_date, serial_number)`

| 列名 | 类型 | 说明 |
|------|------|------|
| fund_code | string | 基金代码 |
| fund_abbr | string | 基金简称 |
| infopubldate | datetime | 信息发布日 (PIT 锚) |
| reportdate | datetime | 报告期 (季末) |
| serialnumber | int | 持仓排名 |
| contract_code | string | 期货合约交易代码 (如 IF2506) |
| contract_name | string | 期货合约全称 |
| contract_short_code | string | 合约简码 |
| contract_type | int | 22=股指期货, 76=国债期货 |
| direction | int | 1=多, 2=空 |
| contracts_held | float | 持仓量 (手) |
| market_value | float | 合约市值 (元) |
| fair_value_change | float | 公允价值变动 (元) |

## [[raw/gild/hk_eq_stock_industry/README|hk_eq_stock_industry]]— 港股行业分类

来源: `HK_ExgIndustry` + `SecuMain`
主键: `(secucode, standard, excutedate)`

| 列名 | 类型 | 说明 |
|------|------|------|
| secucode | string | 证券代码 (港股 5 位) |
| secuabbr | string | 证券简称 |
| companycode | int | 聚源公司内码 |
| standard | int | 分类标准 (100=恒生行业分类) |
| industrynum | int | 行业编号 |
| industryname | string | 行业名称 |
| industrynameabbr | string | 行业名称缩写 |
| industrycode | string | 行业代码 |
| fatherindustrycode | string | 父级行业代码 |
| classification | int | 层级 (1=一级/2=二级/3=三级) |
| excutedate | datetime | 分类生效日期 |
| canceldate | datetime | 分类撤销日期 (NULL=仍有效) |
| ifexecuted | int | 1=当前有效, 2=已撤销 |
| updatetime | datetime | 记录更新时间 |

## [[raw/gild/cn_bond_convert/README|cn_bond_convert]]— 可转债基本信息

来源: `Bond_ConBDBasicInfo` + `Bond_Code`
主键: `bond_code`

| 列名 | 类型 | 说明 |
|------|------|------|
| bond_code | string | 可转债交易代码 (如 113050) |
| bond_abbr | string | 可转债简称 |
| exchange | string | 上市交易所 (SH/SZ) |
| bond_listed_date | datetime | 可转债上市日 |
| bond_delist_date | datetime | 可转债摘牌日 |
| inner_code | int | 聚源内部代码 |
| stock_inner_code | int | 正股内部代码 |
| stock_code | string | 正股证券代码 |
| stock_abbr | string | 正股简称 |
| company_code | int | 发行人公司代码 |
| issuer | string | 发行人名称 |
| latest_status | int | 1=发行中/2=存续中/3=已到期/4=发行失败 |
| bond_form | int | 债券形式 (1=常规/2=分离交易/4=可交换) |
| initial_info_publ_date | datetime | 首次信息发布日期 |
| start_date | datetime | 起息日 |
| end_date | datetime | 到期日 |
| early_maturity_date | datetime | 实际到期日 (提前到期时非空) |
| maturity_years | float | 债券期限 (年) |
| actual_issue_size | float | 实际发行规模 (百万元) |
| par_value | float | 初始债券面值 (元) |
| issue_volume | int | 发行张数 |
| coupon_rate | float | 初始票面年利率 (%) |
| latest_coupon_rate | float | 最新票面利率 (%) |
| initial_conv_price | float | 发行披露初始转股价 |
| latest_conv_price | float | 最新转股价 |
| conv_term_start_date | datetime | 转换期起始日 |
| conv_term_end_date | datetime | 转换期截止日 |
| last_conv_date | datetime | 最后转股日 |
| stop_conv_date | datetime | 停止转股日 |
| listed_date | datetime | 上市起始日 |
| trade_end_date | datetime | 摘牌日 |
| last_trading_date | datetime | 最后交易日 |
| delist_date | datetime | 停止交易日 |
| maturity_mode | int | 到期退出方式 (1=转股/2=赎回/3=到期/4=回售) |
| credit_rating | string | 初始信用级别 (如 AAA) |
| call_price_end | float | 赎回价 (到期赎回) |
| call_protection_years | float | 赎回保护期 (年) |
| insert_time | datetime | 记录插入时间 |
| update_time | datetime | 记录更新时间 |

## [[raw/gild/cn_bond_quote_1d/README|cn_bond_quote_1d]]— 交易所债券日度行情

来源: Bond_ExchangeQuote (tid=781) + Bond_Code (tid=802)
主键: `(bond_code, trading_day)`

| 列名 | 聚源字段 | 类型 | 说明 |
|------|---------|------|------|
| bond_code | Bond_Code.SecuCode | string | 债券交易代码 |
| bond_abbr | Bond_Code.SecuAbbr | string | 债券简称 |
| exchange | Bond_Code.SecuMarket | string | SH/SZ |
| trading_day | Bond_ExchangeQuote.TradingDay | datetime | 交易日 |
| accrued_interest | AccruedInterest | float | 应计利息 (元/百元面值) |
| close_net_price | CloseNetPrice | float | 净价收盘价 |
| prev_close_net_price | PrevCloseNetPrice | float | 净价昨收盘 |
| open_net_price | OpenNetPrice | float | 净价开盘价 |
| high_net_price | HighNetPrice | float | 净价最高价 |
| low_net_price | LowNetPrice | float | 净价最低价 |
| avg_net_price | AvgNetPrice | float | 净价均价 |
| change_pct | ChangePCT | float | 净价涨跌幅 (%) |
| close_dirty_price | CloseDirtyPrice | float | 全价收盘价 |
| prev_close_dirty_price | PrevCloseDirtyPrice | float | 全价昨收盘 |
| open_dirty_price | OpenDirtyPrice | float | 全价开盘价 |
| high_dirty_price | HighDirtyPrice | float | 全价最高价 |
| low_dirty_price | LowDirtyPrice | float | 全价最低价 |
| turnover_rate | TurnoverRate | float | 换手率 (%) |
| turnover_volume | TurnoverVolume | float | 成交量 (百元面值) |
| turnover_value | TurnoverValue | float | 成交金额 (元) |
| turnover_deals | TurnoverDeals | float | 成交笔数 |
| ytm_cl | YTM_CL | float | 收盘价到期收益率 (%) |

## [[raw/gild/cn_bond_convert_quote_1d/README|cn_bond_convert_quote_1d]]— 可转债日度行情

来源: Bond_ConBDExchangeQuote (tid=762) + Bond_Code (tid=802)
主键: `(bond_code, trading_day)`

| 列名 | 聚源字段 | 类型 | 说明 |
|------|---------|------|------|
| bond_code | Bond_Code.SecuCode | string | 转债代码 |
| bond_abbr | Bond_Code.SecuAbbr | string | 转债简称 |
| exchange | Bond_Code.SecuMarket | string | SH/SZ |
| trading_day | TradingDay | datetime | 交易日 |
| bond_nature | BondNature | int | 1=常规/2=分离交易/4=可交换 |
| prev_close_price | PrevClosePrice | float | 昨收盘价 (全价) |
| open_price | OpenPrice | float | 开盘价 |
| high_price | HighPrice | float | 最高价 |
| low_price | LowPrice | float | 最低价 |
| close_price | ClosePrice | float | 收盘价 (全价) |
| change_pct | ChangePCT | float | 涨跌幅 (%) |
| turnover_rate | TurnoverRate | float | 换手率 (%) |
| turnover_volume | TurnoverVolume | float | 成交量 (张) |
| turnover_value | TurnoverValue | float | 成交金额 (元) |
| turnover_deals | TurnoverDeals | int | 成交笔数 |
| new_conv_price | NewConvetPrice | float | 最新转股价 (元) |
| stock_price | StockPrice | float | 正股当日收盘价 (元) |
| cb_convert_value | CBConvertValue | float | 转换价值 |
| convert_premium_rate | ConvertPremiumRate | float | 转股溢价率 (%) |
| accrued_interest | AccruedInterest | float | 应计利息 (元) |
| yr_mat | YrMat | float | 剩余期限 (年) |

## [[raw/gild/cn_bond_ib_deriv_1d/README|cn_bond_ib_deriv_1d]]— 银行间债券日度衍生行情

来源: Bond_Deriv (tid=2436) + Bond_Code (tid=802, SecuMarket=89)
主键: `(bond_code, trading_day)`

| 列名 | 聚源字段 | 类型 | 说明 |
|------|---------|------|------|
| bond_code | Bond_Code.SecuCode | string | 银行间交易代码 |
| bond_abbr | Bond_Code.SecuAbbr | string | 债券简称 |
| trading_day | TradingDay | datetime | 交易日 |
| accrued_interest | AccruedInterest | float | 每百元应计利息 (元) |
| years_to_maturity | YearsToMaturity | float | 待偿期 (年) |
| close_dirty_price | CloseDirtyPrice | float | 全价收盘价 (元) |
| ytm_cl | YTM_CL | float | 收盘价到期收益率 (%) |
| duration_cl | Duration_CL | float | 收盘价麦氏久期 |
| modified_duration_cl | ModifiedDuration_CL | float | 收盘价修正久期 |
| convexity_cl | Convexity_CL | float | 收盘价凸性 |
| ir_duration_cl | IRDuration_CL | float | 收盘价利率久期 |
| spread_duration_cl | SpreadDuration_CL | float | 收盘价利差久期 |
| basis_point_value_cl | BasisPointValue_CL | float | 收盘价基点价值 (DV01) |
| weighted_dirty_price | WeightedDirtyPrice | float | 全价加权价 (元) |
| ytm_wap | YTM_WAP | float | 加权价到期收益率 (%) |
| modified_duration_wap | ModifiedDuration_WAP | float | 加权价修正久期 |
