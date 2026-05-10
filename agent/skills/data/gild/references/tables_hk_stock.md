# 港股数据表映射

> 聚源 JYDB 港股数据库 (分类 ID=104)。所有表通过 `HK_SecuMain` 关联。
>
> **指数命名空间**: 港股指数走 `hk_eq_index_*` 命名族（与 A 股 `cn_eq_index_*` 平行），底层取 LC_IndexBasicInfo / QT_IndexQuote / HK_IndexComponent 但用 `SecuMarket=3` 过滤。

## 港股指数命名族 (新增 2026-04-27)

> **关键认知 (实测 2026-04-27)**:
> - `LC_IndexBasicInfo` 仅覆盖 A 股 sh/sz 指数 (SecuMarket=83/90), **不含港股 (SecuMarket=3 行 0)**
> - 港股指数行情走 `QT_OSIndexQuote` (境外指数行情, 含香港), **不在 QT_IndexQuote**
> - 港股指数 InnerCode 分布于两个主表: ≤7 位数在 SecuMain (如国证港股通 931722*), >7 位数在 HK_SecuMain (恒生系列)

| 数据集 (key) | 路径 | 底层 SQL 主表 | 过滤口径 | 说明 |
|------|------|---------|------|------|
| hk_index_basic | hk_eq_index_basicinfo/all | SecuMain + HK_SecuMain UNION ALL, LEFT JOIN LC_IndexBasicInfo | SecuCategory=4 AND (SecuMain.SecuMarket=3 OR 来自 HK_SecuMain) | 港股市场全量指数元数据 (恒生系列/国证港股通系列); LC_IndexBasicInfo 字段为可空 LEFT JOIN |
| hk_index_quote_1d | hk_eq_index_quote_1d/{year} | QT_OSIndexQuote LEFT JOIN SecuMain + HK_SecuMain | SecuCategory=4 (任一主表), 按 IndexCode 数值大小判断主表 | 港股+境外指数日行情, 1896至今, 日更; 含恒生/国证港股通/标普/MSCI 等 |
| hk_index_members | hk_eq_index_members/all | HK_IndexComponent | LEFT JOIN HK_SecuMain + SecuMain (跨市场) | 指数成分进出, 1964-07-31至今 |

## 港股指数 SQL 关联陷阱

- **不要**用 `LC_IndexBasicInfo + SecuMain WHERE SecuMarket=3` 取港股指数 → 0 行
- **不要**用 `QT_IndexQuote + SecuMain WHERE SecuMarket=3` 取港股指数行情 → 0 行 (`QT_IndexQuote` 仅 A 股+利率+商品+债券指数)
- **正确**做法: 港股指数 InnerCode 路径分叉, ≤7位 → SecuMain (国证港股通通道), >7位 → HK_SecuMain (港交所发布的恒生系列), JOIN 时用 LEFT + COALESCE 合并

## 证券主表

| 表名 | 中文名 | 关联字段 | 说明 |
|------|--------|---------|------|
| **HK_SecuMain** | 港股证券主表 | InnerCode / CompanyCode | 所有港股表的关联枢纽 |

## 基本信息 (分类 149)

| 表名 | 中文名 | 关联字段 | 导出 key | 说明 |
|------|--------|---------|---------|------|
| HK_StockArchives | 港股公司概况 | CompanyCode | hk_stock_basic | 名称/成立日期/注册地/业务/审计机构 |
| **HK_Dividend** | **港股分红方案明细** | InnerCode | **hk_stock_dividend** | **CashDividendPSHKD 普通+SpecialDividendPSHKD 特别分别字段; 用于识别一次性伪高股息陷阱; 1999至今** |
| HK_ExgIndustry | 港股行业划分 | CompanyCode | hk_industry | Standard=100 恒生 / 8 聚源 / 12 中证 / 22 证监 / 24 申万 / 17,37,38 全球或新申万；含 ExcuteDate/CancelDate 时点字段 |
| **HK_IndustryCategory** | **港股行业分类码表** | (Standard, IndustryNum) | hk_industry (JOIN) | 解码 IndustryNum → IndustryName + Classification (1=一级 / 2=二级 / ...) + FatherIndustryCode；Standard ∈ {8,12,22,24,100} 时关联此表，Standard ∈ {17,37,38} 时改用 CT_IndustryType |
| HK_CodeRelationship | 港股代码关联 | InnerCode | — | A股/ADR/转板代码对应 |
| HK_ListStatus | 上市状态变动 | InnerCode | — | 上市/退市/主要上市/第二上市 |

## 行情数据 (分类 155)

| 表名 | 中文名 | 关联字段 | 导出 key | 说明 |
|------|--------|---------|---------|------|
| QT_HKDailyQuote | 港股行情库表 | InnerCode | hk_stock_quote_1d | OHLCV, 1980至今, 日更新 |
| HK_AdjustingFactor | 港股复权因子表 | InnerCode | hk_adj_factor | 比例复权因子, 1999至今 |
| QT_HKDailyQuoteIndex | 港股行情指标表 | InnerCode | hk_valuation_1d | PE/PB/PS/PCF/市值/换手率, 2000至今 |
| QT_HKAfRehDQuote | 港股后复权行情 | InnerCode | — | 累积收益率, 1980至今 |
| QT_HKBefRehDQuote | 港股前复权行情 | InnerCode | — | 比例复权, 1980至今 |
| HK_ShortST | 港股卖空数据 | InnerCode | — | 卖空量/金额, 2016至今 |

## 财务数据 (分类 154)

### 竖表 (raw, 每行一个会计科目)

| 表名 | 中文名 | 关联字段 | 导出 key | 说明 |
|------|--------|---------|---------|------|
| HK_BalanceSheet | 港股资产负债表 | CompanyCode | hk_bs | 1998至今, 22列 |
| HK_IncomeStatement | 港股利润分配表 | CompanyCode | hk_is | 1998至今 |
| HK_CashFlowStatement | 港股现金流量表 | CompanyCode | hk_cf | 1998至今 |

### 横表-简表 (跨会计准则统一, 币种转换)

| 表名 | 中文名 | 关联字段 | 导出 key | 说明 |
|------|--------|---------|---------|------|
| HK_BalanceSheetGEST | 港股资产负债表简表_一般公司 | CompanyCode | hk_bs_gest | 85列, 1997至今 |
| HK_IncomeStatementGEST | 港股利润分配表简表_一般公司 | CompanyCode | hk_is_gest | 1997至今 |
| HK_CashFlowStatementST | 港股现金流量表简表 | CompanyCode | hk_cf_st | 1996至今 |

### 横表-中国会计准则

| 表名 | 中文名 | 关联字段 | 导出 key | 说明 |
|------|--------|---------|---------|------|
| HK_BalanceSheetCN | 港股BS(中国准则) | CompanyCode | — | 科目与A股基本相同 |
| HK_IncomeStatementCN | 港股IS(中国准则) | CompanyCode | — | 2002至今 |
| HK_CashFlowStatementCN | 港股CF(中国准则) | CompanyCode | — | 2003至今 |

### 横表-香港会计准则 (按企业类型)

| 表名 | 中文名 | 关联字段 | 导出 key | 说明 |
|------|--------|---------|---------|------|
| HK_BalanceSheetGEHK | 港股BS_一般企业(香港准则) | CompanyCode | — | 1998至今 |
| HK_BalanceSheetBHK | 港股BS_银行(香港准则) | CompanyCode | — | 1998至今 |
| HK_BalanceSheetICHK | 港股BS_保险(香港准则) | CompanyCode | — | 2000至今 |
| HK_IncomeStatementGEHK | 港股IS_一般企业(香港准则) | CompanyCode | — | |
| HK_IncomeStatementBHK | 港股IS_银行(香港准则) | CompanyCode | — | |
| HK_IncomeStatementIHK | 港股IS_保险(香港准则) | CompanyCode | — | |
| HK_CashFlowStatementHK | 港股CF(香港准则) | CompanyCode | — | 不分企业类型 |

### 财务指标/衍生

| 表名 | 中文名 | 关联字段 | 导出 key | 说明 |
|------|--------|---------|---------|------|
| HK_FinancialIndex | 港股财务指标 | CompanyCode | hk_fin_index | 51字段, BS/IS/CF核心指标汇总 |
| HK_MainIndex | 港股主要财务分析指标 | CompanyCode | — | 衍生比率(盈利/偿债/成长/现金流) |

## 港股指数成分 (分类 152)

港股指数成分/权重, 字段结构与 A 股 `LC_IndexComponent` / `LC_IndexComponentsWeight` 对齐。
**关键差异**: IndexInnerCode/SecuInnerCode 按值域关联不同主表 (A股 vs 港股), 需 LEFT JOIN + COALESCE 合并。

| 表名 | 中文名 | 关联字段 | 导出 key | 说明 |
|------|--------|---------|---------|------|
| HK_IndexComponent | 港股指数成份 | IndexInnerCode / SecuInnerCode | hk_index_members | 进出记录格式, 1964-07-31至今 |
| HK_IndexCPsWeight | 港股指数成份股权重 | IndexCode / InnerCode | — (未对接) | 权重快照, 2015-02至今, 日更新 |

### HK_IndexComponent — 港股指数成份

**字段** (8): IndexInnerCode / SecuInnerCode / InDate / OutDate / Flag / UpdateTime / ID / JSID

| 字段 | 含义 | 说明 |
|------|------|------|
| IndexInnerCode | 指数内部编码 | 关联 SecuMain **或** HK_SecuMain |
| SecuInnerCode | 成份证券内部编码 | 按值域关联不同主表 (见下) |
| InDate | 入选日期 | 纳入成份股日期 |
| OutDate | 剔除日期 | NULL=当前成份 |
| Flag | 成份标志 | 1=是, 0=否 |

**SecuInnerCode 值域关联规则** (注2):

| 值域 | 关联主表 |
|------|---------|
| `0 < code ≤ 1000000` | SecuMain (A股/通用) |
| `1000000 < code ≤ 2000000` | HK_SecuMain (港股) |
| `7000000 < code` | 其他主表 (暂未覆盖) |

### 关联依赖

| 字段 | 关联表 | 说明 |
|------|--------|------|
| IndexInnerCode | SecuMain / HK_SecuMain | **LEFT JOIN 两表 + COALESCE** — 港股指数 InnerCode 可能落在任一表 |
| SecuInnerCode | SecuMain / HK_SecuMain | **LEFT JOIN 两表 + COALESCE** — 绝大多数为港股, 部分跨市场成分落 SecuMain |

### 搬运 SQL — 港股指数成分进出

```sql
SELECT
    COALESCE(idx_hk.SecuCode, idx_cn.SecuCode) AS IndexCode,
    COALESCE(idx_hk.SecuAbbr, idx_cn.SecuAbbr) AS IndexAbbr,
    COALESCE(stk_hk.SecuCode, stk_cn.SecuCode) AS StockCode,
    COALESCE(stk_hk.SecuAbbr, stk_cn.SecuAbbr) AS StockAbbr,
    CASE
        WHEN stk_hk.InnerCode IS NOT NULL THEN 'HK'
        WHEN stk_cn.SecuMarket = 83 THEN 'SH'
        WHEN stk_cn.SecuMarket = 90 THEN 'SZ'
        ELSE 'OTHER'
    END AS StockExchange,
    ic.InDate, ic.OutDate, ic.Flag
FROM HK_IndexComponent ic
LEFT JOIN HK_SecuMain idx_hk ON ic.IndexInnerCode = idx_hk.InnerCode
LEFT JOIN SecuMain    idx_cn ON ic.IndexInnerCode = idx_cn.InnerCode
LEFT JOIN HK_SecuMain stk_hk ON ic.SecuInnerCode = stk_hk.InnerCode
LEFT JOIN SecuMain    stk_cn ON ic.SecuInnerCode = stk_cn.InnerCode
WHERE COALESCE(idx_hk.InnerCode, idx_cn.InnerCode) IS NOT NULL
  AND COALESCE(stk_hk.InnerCode, stk_cn.InnerCode) IS NOT NULL
ORDER BY IndexCode, ic.InDate, StockCode
```

**存储**: `.data/raw/gild/hk_eq_index_members/all.parquet`

> 备注: 数据量预估几十万行, 全量单文件导出. 与 `cn_eq_index_members` 结构对齐, 下游可复用"进出记录 → 任意截面"推算逻辑.

### 搬运 SQL — 港股指数成分权重 (HK_IndexCPsWeight, 未对接备用)

```sql
SELECT
    COALESCE(idx_hk.SecuCode, idx_cn.SecuCode) AS IndexCode,
    COALESCE(stk_hk.SecuCode, stk_cn.SecuCode) AS StockCode,
    CASE
        WHEN stk_hk.InnerCode IS NOT NULL THEN 'HK'
        WHEN stk_cn.SecuMarket = 83 THEN 'SH'
        WHEN stk_cn.SecuMarket = 90 THEN 'SZ'
        ELSE 'OTHER'
    END AS StockExchange,
    cw.EndDate, cw.Weight, cw.InfoSource
FROM HK_IndexCPsWeight cw
LEFT JOIN HK_SecuMain idx_hk ON cw.IndexCode = idx_hk.InnerCode
LEFT JOIN SecuMain    idx_cn ON cw.IndexCode = idx_cn.InnerCode
LEFT JOIN HK_SecuMain stk_hk ON cw.InnerCode = stk_hk.InnerCode
LEFT JOIN SecuMain    stk_cn ON cw.InnerCode = stk_cn.InnerCode
WHERE EXTRACT(YEAR FROM cw.EndDate) = :year
ORDER BY cw.EndDate, IndexCode, StockCode
```

## 常量编码

| 字段 | LB | 常见值 |
|------|-----|--------|
| AccountingStandards | 1357 | 7=国际, 110=香港, 520=中国(2007), 502=美国, 503=新加坡 |
| PeriodMark | 1314 | 3=3个月, 6=半年, 12=年度, 90=季度 |
| IfMerged | 1189 | 1=合并, 2=母公司 |
| IfAdjusted | 1188 | 1=是(历史), 2=否(当前), 3=更正前 |
| CurrencyUnit | 1068 | 1000=美元, 1100=港元, 1310=人民币 |
| CompanyNature | 1356 | 1=普通, 2=金融, 3=保险, 6=证券, 7=信托 |
