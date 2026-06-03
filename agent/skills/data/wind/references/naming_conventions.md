# Wind 数据命名约定

> 复用 `skills/gild/references/naming_conventions.md` 相同规范。
> Wind 数据统一存储在 `.data/raw/wind/` 下，与 ifind / gild 等数据源区分。

## 存储路径

```
.data/raw/
├── ifind/             # iFinD 数据
├── gild/              # 聚源数据
└── wind/              # Wind 数据
    ├── FIELD_INDEX.md
    ├── cn_eq_stock_basicinfo/
    │   └── all.parquet                        # AShareDescription
    ├── cn_eq_stock_mktinfo_1d/
    │   └── {year}.parquet                     # AShareEODPrices
    ├── cn_eq_stock_fininfo/
    │   ├── bs/MRQ/{year}.parquet              # 资产负债表 (时点值)
    │   ├── is/MRQ/{year}.parquet              # 利润表 (年初至今累计)
    │   ├── cf/MRQ/{year}.parquet              # 现金流量表 (年初至今累计)
    │   ├── is/Q/{year}.parquet                # 利润表-单季 (transform 衍生)
    │   ├── cf/Q/{year}.parquet                # 现金流量表-单季 (transform 衍生)
    │   ├── is/TTM/{year}.parquet              # 利润表-TTM (transform 衍生)
    │   └── cf/TTM/{year}.parquet              # 现金流量表-TTM (transform 衍生)
    ├── cn_eq_stock_finind/
    │   └── {year}.parquet                     # AShareFinancialIndicator
    ├── cn_eq_stock_ttm/
    │   └── {year}.parquet                     # AShareTTMAndMRQ / AShareTTMHis
    ├── cn_eq_stock_valinfo/
    │   └── {year}.parquet                     # AShareEODDerivativeIndicator
    ├── cn_eq_stock_capitalization/
    │   └── all.parquet                        # AShareCapitalization
    ├── cn_eq_stock_freefloat/
    │   └── all.parquet                        # AShareFreeFloat
    ├── cn_eq_stock_dividinfo/
    │   └── all.parquet                        # AShareDividend
    ├── cn_eq_stock_industries/
    │   └── all.parquet                        # AShareIndustriesClass
    ├── cn_eq_stock_consensus/
    │   └── {year}.parquet                     # AShareConsensusData
    ├── cn_eq_stock_consensus_rolling/
    │   └── {year}.parquet                     # AShareConsensusRollingData
    ├── cn_eq_stock_profitexpress/
    │   └── {year}.parquet                     # AShareProfitExpress
    ├── cn_eq_stock_profitnotice/
    │   └── {year}.parquet                     # AShareProfitNotice
    ├── cn_eq_index_basicinfo/
    │   └── all.parquet                        # AIndexDescription
    ├── cn_eq_index_mktinfo_1d/
    │   └── {year}.parquet                     # AIndexEODPrices
    ├── cn_eq_index_members/
    │   └── all.parquet                        # AIndexMembers
    ├── cn_eq_index_valinfo/
    │   └── {year}.parquet                     # AIndexValuation
    ├── cn_eq_index_wind_industries_mktinfo_1d/
    │   └── {year}.parquet                     # AIndexWindIndustriesEOD ⟕ AIndexValuation
    ├── cn_eq_index_wind_members/
    │   └── all.parquet                        # AIndexMembersWIND
    ├── cn_eq_index_wanda/
    │   └── {year}.parquet                     # LEGACY: 881001.WI 专用包
    ├── cn_fund_basicinfo/
    │   └── all.parquet                        # ChinaMutualFundDescription
    ├── cn_fund_nav/
    │   └── {year}.parquet                     # ChinaMutualFundNAV
    ├── cn_fund_stock_portfolio/
    │   └── {year}.parquet                     # ChinaMutualFundStockPortfolio
    └── cn_fund_asset_portfolio/
        └── {year}.parquet                     # ChinaMutualFundAssetPortfolio
```

## 命名规则

一级目录格式: `{地区}_{大类}_{具体资产}_{数据类型}_{可选周期}`

与 ifind/gild 保持一致，确保跨数据源可对比。

## 财务表子目录说明

| 子目录 | 含义 | 适用表 | 说明 |
|--------|------|--------|------|
| **MRQ** | Most Recent Quarter (原始报表期) | 全部 (bs/is/cf) | 统一命名，原始报表期数据 |
| **Q** | Quarterly (单季) | 利润表、现金流量表 | 通过 `auto-data:transform` 从 MRQ 差分衍生 |
| **TTM** | Trailing Twelve Months | 利润表、现金流量表 | 从 MRQ 衍生，或使用 Wind 原生 TTM 表 |

## 列名约定

Wind 原始字段为 UPPER_SNAKE_CASE，导出到本地缓存时统一转为小写:

| Wind 原始 | 本地列名 | 说明 |
|---------|---------|------|
| S_INFO_WINDCODE | wind_code | Wind 代码 (全局主键) |
| S_INFO_CODE | s_info_code | 交易代码 (纯数字) |
| S_INFO_NAME | s_info_name | 证券简称 |
| TRADE_DT | trade_dt | 交易日期 (VARCHAR→date) |
| ANN_DT | ann_dt | 公告日期 (VARCHAR→date) |
| REPORT_PERIOD | report_period | 报告期 (VARCHAR→date) |
| EST_DT | est_dt | 预测日期 (VARCHAR→date) |
| S_DQ_CLOSE | s_dq_close | 收盘价 |
| S_DQ_ADJFACTOR | s_dq_adjfactor | 复权因子 |
| STATEMENT_TYPE | statement_type | 报表类型 (枚举) |
| CONSEN_DATA_CYCLE_TYP | consen_data_cycle_typ | 一致预测周期类型 (枚举) |
| OBJECT_ID | — | 不导出（内部行标识） |
| OPDATE | — | 不导出（数据维护） |
| OPMODE | — | 不导出（数据维护） |
| SEC_ID | — | 不导出（内部证券 ID） |

**转换规则**:
1. 列名直接 `.lower()` (Wind 本身已是 UPPER_SNAKE_CASE，无需 CamelCase 转换)
2. `S_INFO_WINDCODE` 重命名为 `wind_code` (主键特殊处理)
3. 日期列 VARCHAR(8) → datetime
4. 排除内部维护字段
