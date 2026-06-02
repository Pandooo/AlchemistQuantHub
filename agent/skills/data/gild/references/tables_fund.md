# 基金相关表映射

## 1. 基本信息

### MF_FundArchives — 公募基金概况
- **字段数**: 79
- **关联字段**: InnerCode → SecuMain.InnerCode
- **数据范围**: 1998年3月至今
- **更新频率**: 日更新

**核心字段**:

| 字段 | 中文名 | 类型 | 说明 |
|------|--------|------|------|
| InnerCode | 证券内部编码 | number(10) | 关联 SecuMain |
| SecurityCode | 证券代码 | varchar2(10) | 基金代码（纯数字） |
| Type | 基金类型 | number(10) | 常量 |
| FundNature | 基金性质 | number(10) | 常量 |
| InvestmentType | 投资类型 | number(10) | 常量 |
| InvestStyle | 投资风格 | number(10) | 常量 |
| FundTypeCode | 基金类型代码 | number(10) | 常量 |
| PerformanceBenchMark | 业绩比较基准 | varchar2(500) | |
| FloatType | 运作方式 | number(10) | 常量，开放/封闭 |
| FoundedSize | 成立规模 | number(18,2) | 亿份 |
| FoundedDate | 成立日期 | date | |
| ExpireDate | 到期日期 | date | 封闭式基金 |
| ManagementCompany | 基金管理人 | number(10) | 关联机构表 |
| Custodian | 基金托管人 | number(10) | 关联机构表 |
| IfInitiatingFund | 是否发起式基金 | number(10) | 1=否, 2=是 |
| IfPensionTarget | 是否养老目标基金 | number(10) | 1=是, 2=否 |
| IfFOF | 是否FOF | number(10) | 1=是, 2=否 |
| Manager | 基金经理 | varchar2(50) | |
| FundType | 基金类别 | varchar2(100) | 文本描述 |
| EstablishmentDate | 设立日期 | date | |

### 关联依赖

| 字段 | 关联表 | 说明 |
|------|--------|------|
| InnerCode | **SecuMain** | **必须** — 获取基金 SecuCode / SecuAbbr |
| InvestAdvisorCode | **MF_InvestAdvisorOutline** | 基金管理人名称 |
| TrusteeCode | **MF_TrusteeOutline** | 基金托管人名称 |
| Type | CT_SystemConst (LB=1210) | 1=封闭, 2=开放, 3=LOF, 4=ETF |
| FundTypeCode | CT_SystemConst (LB=1249) | 1101=股票型, 1103=混合型 |
| InvestmentType | CT_SystemConst (LB=1094) | 7=指数型, 16=非指数型 |
| InvestStyle | CT_SystemConst (LB=1093) | 投资风格 |
| FundNature | CT_SystemConst (LB=1485) | 1=常规, 2=QDII, 3=互认 |

### 搬运 SQL — 基金基本信息

```sql
SELECT
    sm.SecuCode            AS secu_code,
    sm.SecuAbbr            AS secu_abbr,
    sm.ListedDate          AS listed_date,
    fa.SecurityCode        AS fund_code,
    fa.Type                AS type,             -- LB=1210: 1=封闭,2=开放,3=LOF,4=ETF,6=创新封闭,7=带封闭期,8=ETF联接
    fa.FundTypeCode        AS fund_type_code,   -- LB=1249: 1101=股票型,1103=混合型
    fa.FundType            AS fund_type,        -- 基金类别 (文本)
    fa.FundNature          AS fund_nature,      -- LB=1485: 1=常规,2=QDII,3=互认
    fa.InvestmentType      AS invest_type,      -- LB=1094: 7=指数型,16=非指数型
    fa.InvestStyle         AS invest_style,     -- LB=1093
    fa.PerformanceBenchMark AS perf_benchmark,
    fa.FloatType           AS float_type,       -- LB=1652: 1=场内,2=场外,3=场内和场外
    fa.FoundedSize         AS founded_size,
    fa.EstablishmentDate   AS establishment_date,
    fa.ExpireDate          AS expire_date,
    fa.LastOperationDate   AS last_operation_date,
    fa.Manager             AS manager,          -- 基金经理姓名
    fa.InvestAdvisorCode   AS invest_advisor_code,  -- 管理人编码 (关联 MF_InvestAdvisorOutline)
    fa.TrusteeCode         AS trustee_code,         -- 托管人编码 (关联 MF_TrusteeOutline)
    fa.IfInitiatingFund    AS if_initiating,    -- 1=否, 2=是
    fa.IfPensionTarget     AS if_pension_target,-- 1=是, 2=否
    fa.IfFOF               AS if_fof            -- 1=是, 2=否
FROM MF_FundArchives fa
JOIN SecuMain sm ON fa.InnerCode = sm.InnerCode
WHERE sm.SecuCategory = 8  -- 基金
ORDER BY sm.SecuCode
```

> **注**: LOF/ETF/QDII 判断通过 `Type` 和 `FundNature` 字段，不存在 `IfLOF`/`IfETF`/`IfQDII` 列。
> 管理人/托管人导出原始编码，如需名称可后续 LEFT JOIN MF_InvestAdvisorOutline / MF_TrusteeOutline。

**存储**: `.data/raw/gild/cn_fund_basicinfo/all.parquet`

---

## 2. 重仓股持仓

### MF_KeyStockPortfolio — 公募基金重仓股票组合
- **字段数**: 16
- **数据范围**: 1998年6月至今
- **更新频率**: 季更新
- **结构类型**: OOTV（基金×股票×报告期）

**核心字段**:

| 字段 | 中文名 | 类型 | 说明 |
|------|--------|------|------|
| InnerCode | 基金内部编码 | number(10) | 关联 SecuMain（基金） |
| InfoPublDate | 信息发布日期 | date | 季报披露日期（PIT 锚点，可空） |
| ReportDate | 报告期 | date | 季末日期 |
| SerialNumber | 序号 | number(10) | 持仓排名（1-10） |
| StockInnerCode | 股票内部编码 | number(10) | 关联 SecuMain（股票） |
| SharesHolding | 持有股数 | number(18,4) | 股 |
| ChangeOfSharesHolding | 较上期持仓量变动 | number(18,0) | 股 |
| MarketValue | 持有市值 | number(19,4) | 元 |
| RatioInNV | 占净值比例 | number(18,6) | |
| InvestType | 投资类型 | number(10) | 1=综合, 2=积极, 3=指数 |

### MF_StockPortfolioDetail — 公募基金股票组合明细
- **字段数**: 15
- **与重仓表区别**: 包含全部持仓（不仅前 10），但仅半年报/年报披露
- **数据范围**: 1998年12月起-至今
- **更新频率**: 半年更新
- **✅ InfoPublDate 字段存在**，可严格 PIT 对齐

**核心字段**:

| 字段 | 中文名 | 类型 | 说明 |
|------|--------|------|------|
| InnerCode | 基金内部编码 | number(10) | 关联 SecuMain（基金） |
| InfoPublDate | 信息发布日期 | date | **披露日**（PIT 锚点） |
| ReportDate | 报告期 | date | 半年报 6-30 或年报 12-31 |
| InvestType | 投资类型 | number(10) | 1=综合, 2=积极, 3=指数, 4=境内, 5=港股通 |
| SerialNumber | 序号 | number(10) | 持仓排名（1~全量） |
| StockInnerCode | 股票内部代码 | number(10) | 关联 SecuMain（股票） |
| SharesHolding | 持股数量 | number(18,0) | 股 |
| ChangeOfSharesHolding | 较上期持仓量变动 | number(18,0) | 股 |
| MarketValue | 估值/市值 | number(19,4) | 元 |
| RatioInNV | 占资产净值比例 | number(18,6) | |

### 搬运 SQL — 基金全持仓明细

见 `scripts/gild_export.py::_sql_fund_portfolio_detail`，DATASETS 注册名 `fund_portfolio_detail`。

```sql
SELECT
    fm.SecuCode AS FundCode, fm.SecuAbbr AS FundAbbr,
    spd.InfoPublDate, spd.ReportDate, spd.SerialNumber, spd.InvestType,
    stk.SecuCode AS StockCode, stk.SecuAbbr AS StockAbbr,
    CASE stk.SecuMarket WHEN 83 THEN 'SH' WHEN 90 THEN 'SZ' ELSE 'OTHER' END AS StockExchange,
    spd.SharesHolding, spd.ChangeOfSharesHolding, spd.MarketValue, spd.RatioInNV
FROM MF_StockPortfolioDetail spd
JOIN SecuMain fm ON spd.InnerCode = fm.InnerCode
JOIN SecuMain stk ON spd.StockInnerCode = stk.InnerCode
WHERE fm.SecuCategory = 8 AND spd.StockInnerCode < 1000000
  AND EXTRACT(YEAR FROM spd.ReportDate) = :year
ORDER BY fm.SecuCode, spd.ReportDate, spd.SerialNumber
```

**存储**: `.data/raw/gild/cn_fund_portfolio_detail/{year}.parquet`（按报告期年份分区）

**主键**: (fund_code, report_date, serial_number) — 每基金每期按 SerialNumber 升序，前 N 大即取前 N 行

**下游消费注意**:
- 基金类型过滤: JOIN `cn_fund_basicinfo.fundtypecode`（1101=股票型, 1103=混合型 等）做主动基金筛选
- PIT: 使用 `info_publ_date ≤ T` 过滤已披露报告；同基金多期时按 InfoPublDate DESC 取最新
- 每基金取前 N 行: `df.groupby('fund_code').head(N)` 按 SerialNumber 升序<br/>
- 结合季报前 10 (cn_fund_portfolio): 若需月频更新邻接矩阵，半年报/年报披露月采用全持仓，其他月沿用上期全持仓（持仓变动在半年内有限）

### 关联依赖

| 字段 | 关联表 | 说明 |
|------|--------|------|
| InnerCode | **SecuMain (fm)** | **必须** — 基金代码/简称 |
| StockInnerCode | **SecuMain (stk)** | **必须** — 股票代码/简称（**双 JOIN SecuMain**） |
| InvestType | CT_SystemConst (LB=1090) | 1=综合, 2=积极, 3=指数 |

> StockInnerCode 特殊处理: 当 StockInnerCode < 1000000 时关联 SecuMain；
> 当 1000000 < StockInnerCode < 2000000 时关联 HK_SecuMain（港股通持仓）。

### 搬运 SQL — 基金重仓股

```sql
SELECT
    fm.SecuCode          AS fund_code,
    fm.SecuAbbr          AS fund_abbr,
    ksp.InfoPublDate     AS info_publ_date,
    ksp.ReportDate       AS report_date,
    ksp.SerialNumber     AS rank,
    ksp.InvestType       AS invest_type,
    stk.SecuCode         AS stock_code,
    stk.SecuAbbr         AS stock_abbr,
    CASE stk.SecuMarket WHEN 83 THEN 'SH' WHEN 90 THEN 'SZ' END AS stock_exchange,
    ksp.SharesHolding    AS shares,
    ksp.ChangeOfSharesHolding AS change_of_shares_holding,
    ksp.MarketValue      AS market_value,
    ksp.RatioInNV        AS ratio_in_nv
FROM MF_KeyStockPortfolio ksp
JOIN SecuMain fm ON ksp.InnerCode = fm.InnerCode          -- 基金代码 (双 JOIN)
JOIN SecuMain stk ON ksp.StockInnerCode = stk.InnerCode   -- 股票代码 (双 JOIN)
WHERE fm.SecuCategory = 8
  AND ksp.StockInnerCode < 1000000  -- 仅 A 股（排除港股通等）
ORDER BY ksp.ReportDate, fm.SecuCode, ksp.SerialNumber
```

**存储**: `.data/raw/gild/cn_fund_portfolio/{year}.parquet`（按报告期年份分区）

---

## 3. 基金净值

### MF_NetValue — 公募基金净值
- **字段数**: 16
- **关联字段**: InnerCode → SecuMain.InnerCode
- **数据范围**: 1998年4月至今
- **更新频率**: 日更新
- **结构类型**: OTV（InnerCode + EndDate）

**核心字段**:

| 字段 | 中文名 | 类型 | 说明 |
|------|--------|------|------|
| InnerCode | 基金内部编码 | number(10) | 关联 SecuMain |
| EndDate | 截止日期 | date | 净值日期 |
| UnitNV | 单位净值 | number(20,8) | 人民币或美元 |
| AccumulatedUnitNV | 单位累计净值 | number(20,8) | |
| NV | 净资产值 | number(18,4) | 基金总净资产 |
| DailyProfit | 万份基金单位当日收益 | number(20,8) | 货币基金 |
| LatestWeeklyYield | 最近7日折算年收益率 | number(18,8) | 货币基金 |
| NVDailyGrowthRate | 单位净值日增长率 | number(18,10) | |
| NVWeeklyGrowthRate | 单位净值周增长率 | number(18,10) | |
| DiscountRatio | 基金升贴水率 | number(18,10) | |

### MF_AdjustingFactor — 公募基金净值比例复权因子
- **字段数**: 10
- **数据范围**: 1999年4月至今
- **更新频率**: 不定时（分红/拆分时更新）

**核心字段**:

| 字段 | 中文名 | 类型 | 说明 |
|------|--------|------|------|
| InnerCode | 基金内部编码 | number(10) | 关联 SecuMain |
| ExDiviDate | 除权除息日 | date | |
| GrowthRateFactor | 增长率比例复权因子 | float | (净值+分红)/净值×拆分比例 |
| ReinvestRateFactor | 红利再投资比例复权因子 | float | 再投资日复权因子 |

### 搬运 SQL — 基金净值+复权因子

```sql
SELECT
    sm.SecuCode AS FundCode, sm.SecuAbbr AS FundAbbr,
    nv.EndDate,
    nv.UnitNV, nv.AccumulatedUnitNV, nv.NV,
    nv.DailyProfit, nv.LatestWeeklyYield,
    nv.NVDailyGrowthRate, nv.NVWeeklyGrowthRate, nv.DiscountRatio,
    adj.GrowthRateFactor, adj.ReinvestRateFactor
FROM MF_NetValue nv
JOIN SecuMain sm ON nv.InnerCode = sm.InnerCode
LEFT JOIN MF_AdjustingFactor adj
    ON nv.InnerCode = adj.InnerCode AND nv.EndDate = adj.ExDiviDate
WHERE sm.SecuCategory = 8
  AND EXTRACT(YEAR FROM nv.EndDate) = :year
ORDER BY sm.SecuCode, nv.EndDate
```

**存储**: `.data/raw/gild/cn_fund_nav/{year}.parquet`（按年分区，日频大表）

---

## 4. 基金份额变动

### MF_SharesChange — 公募基金份额变动
- **字段数**: 23
- **关联字段**: InnerCode → SecuMain.InnerCode
- **数据范围**: 1998年3月至今
- **更新频率**: ETF/LOF 日更新，其他基金季更新
- **结构类型**: OTV（InnerCode + EndDate）

**核心字段**:

| 字段 | 中文名 | 类型 | 说明 |
|------|--------|------|------|
| InnerCode | 基金内部编码 | number(10) | 关联 SecuMain |
| StatPeriod | 统计区间 | varchar2(20) | LB=1087: 3=季度, 6=半年, 12=年度, 996=日 |
| StartDate | 起始日期 | date | |
| EndDate | 截止日期 | date | |
| StartShares | 期初份额(份) | number(18,4) | |
| EndShares | 期末份额(份) | number(18,4) | |
| ApplyingShares | 本期申购(份) | number(18,4) | |
| RedeemShares | 本期赎回(份) | number(18,4) | |
| SharesChange | 份额变化(净额) | number(18,4) | 期末-期初 |
| RateOfSharesChange | 份额变化率(%) | number(18,6) | |
| FloatShares | 流通份额(份) | number(18,4) | 交易所每日场内份额 |

### 搬运 SQL — 基金份额变动

```sql
SELECT
    sm.SecuCode AS FundCode, sm.SecuAbbr AS FundAbbr,
    sc.StatPeriod, sc.StartDate, sc.EndDate,
    sc.StartShares, sc.ApplyingShares, sc.RedeemShares,
    sc.SplitShares, sc.EndShares,
    sc.SharesChange, sc.RateOfSharesChange,
    sc.FloatShares, sc.DividendReinvestment,
    sc.ShgiftIn, sc.ShiftOut, sc.IfCombine
FROM MF_SharesChange sc
JOIN SecuMain sm ON sc.InnerCode = sm.InnerCode
WHERE sm.SecuCategory = 8
ORDER BY sm.SecuCode, sc.EndDate
```

**存储**: `.data/raw/gild/cn_fund_share/all.parquet`（快照型）

---

## 5. 基金经理变更

### MF_FundManagerNew — 公募基金经理(新)
- **字段数**: 16
- **关联字段**: InnerCode → SecuMain.InnerCode, PersonalCode → MF_PersonalInfo.PersonalCode
- **数据范围**: 1998年3月至今
- **更新频率**: 日更新

**核心字段**:

| 字段 | 中文名 | 类型 | 说明 |
|------|--------|------|------|
| InnerCode | 基金内部编码 | number(10) | 关联 SecuMain |
| PersonalCode | 人员代码 | number(19) | 关联 MF_PersonalInfo |
| Name | 姓名 | varchar2(30) | |
| PostName | 职位名称 | number(10) | LB=1209: 1=基金经理, 2=基金经理助理 |
| Incumbent | 在任与否 | number(3) | 1=在任, 0=离任 |
| AccessionDate | 到任日期 | date | |
| DimissionDate | 离职日期 | date | 在任则为空 |
| ManagementTime | 任职天数 | number(10) | |
| Performance | 任职期间净值增长率 | number(18,6) | 复权净值计算 |

### 搬运 SQL — 基金经理变更

```sql
SELECT
    sm.SecuCode AS FundCode, sm.SecuAbbr AS FundAbbr,
    fm.PersonalCode, fm.Name,
    fm.PostName, fm.Incumbent,
    fm.AccessionDate, fm.DimissionDate,
    fm.SerialNumber, fm.ManagementTime, fm.Performance,
    fm.Notes
FROM MF_FundManagerNew fm
JOIN SecuMain sm ON fm.InnerCode = sm.InnerCode
WHERE sm.SecuCategory = 8
ORDER BY sm.SecuCode, fm.AccessionDate, fm.PersonalCode
```

**存储**: `.data/raw/gild/cn_fund_manager/all.parquet`（快照型）

---

## 6. 资产配置

### MF_AssetAllocation — 公募基金资产配置
- **字段数**: 14
- **用途**: 基金各类资产（股票、债券、现金等）占比

| 字段 | 中文名 | 说明 |
|------|--------|------|
| InnerCode | 基金内部编码 | |
| ReportDate | 报告期 | |
| AssetTypeCode | 资产类型代码 | 常量 |
| AssetType | 资产类型 | 股票/债券/现金等 |
| MarketValue | 市值 | |
| RatioInTotalAsset | 占总资产比 | |
| RatioInNV | 占净值比 | |

---

## 7. 基金分红

### MF_Dividend — 公募基金分红 (group=190, table_id=450)
- **字段数**: 40
- **关联字段**: InnerCode → SecuMain.InnerCode
- **数据范围**: 1998年12月起至今
- **更新频率**: 不定时（分红事件驱动）
- **结构类型**: OTV（每基金每次分红一行）
- **信息来源**: 基金公司官网临时公告

**核心字段**:

| 字段 | 中文名 | 类型 | 说明 |
|------|--------|------|------|
| InnerCode | 基金内部编码 | number(10) | 关联 SecuMain |
| InfoPublDate | 信息发布日期 | date | 公告日 |
| DividendImplementDate | 分红实施公告日 | date | |
| ProfitDistDate | 收益分配基准日 | date | 可分配利润截止日 |
| ReDate | 权益登记日 | date | 场外 |
| ExRightDate | 除息日 | date | 场外（多数 ETF 用此字段） |
| ExRightDateEX | 场内除息日 | date | 场内 ETF |
| ExRightDateCurbEX | 场外除息日 | date | 明确标注场外版 |
| ExecuteDate | 发放日 | date | 场外 |
| ExecuteDateEX | 场内发放日 | date | 场内 |
| UnitProfit | 单位基金收益(元) | number(19,4) | |
| DividendRatioBeforeTax | 派现比例(含税，10派X元) | number(18,6) | **主字段：每10份派X元 → 每份=÷10** |
| ActualRatioAfterTax | 实派比例(税后，10派X元) | number(18,6) | 税后口径 |
| Dividendsum | 派现金额合计(元) | number(18,2) | 整体规模 |
| IfDistributed | 是否分红 | number(3) | **1=是（实际分红）; 0=否（公告但未分）** |
| EventProcedureCode | 事件进程代码 | number(10) | LB=1059: 1001=预案, 1004=决案, 3131=方案实施 |
| EventProcedure | 事件进程 | varchar2(20) | 文字描述 |

**关键计算**:
- 每份现金分红(元) = `DividendRatioBeforeTax / 10` (税前) 或 `ActualRatioAfterTax / 10` (税后)
- ETF 场内除息日：优先用 `ExRightDateEX`，若为空则用 `ExRightDate`

### 搬运 SQL — 基金分红 (仅实际分红行)

```sql
SELECT
    sm.SecuCode            AS FundCode,
    sm.SecuAbbr            AS FundAbbr,
    div.InfoPublDate,
    div.DividendImplementDate,
    div.ProfitDistDate,
    div.ReDate             AS ExRegisterDate,
    div.ExRightDate        AS ExDivDate,
    div.ExRightDateEX      AS ExDivDateOnMarket,
    div.ExRightDateCurbEX  AS ExDivDateOffMarket,
    div.ExecuteDate        AS PayDate,
    div.ExecuteDateEX      AS PayDateOnMarket,
    div.ExecuteDateCurbEX  AS PayDateOffMarket,
    div.UnitProfit,
    div.UnitRetainedProfit,
    div.DividendRatioBeforeTax,
    div.ActualRatioAfterTax,
    div.Dividendsum,
    div.IfDistributed,
    div.EventProcedureCode,
    div.EventProcedure,
    div.SchemeModification,
    div.UnitProfitYTD,
    div.DividendSumYTD,
    div.DividendTimesYTD,
    div.DiviSumSinceInception,
    div.DiviTimesSinceIncepion
FROM MF_Dividend div
JOIN SecuMain sm ON div.InnerCode = sm.InnerCode
WHERE sm.SecuCategory = 8
  AND div.IfDistributed = 1
ORDER BY sm.SecuCode, div.ExRightDate
```

**存储**: `.data/raw/gild/cn_fund_dividend/all.parquet`

**字段标准化 (下游)**:
- `fundcode` = SecuCode (如 "510050")
- `ex_div_date` = ExRightDateEX (场内) 或 ExRightDate (场外回退)
- `cash_div_per_share` = DividendRatioBeforeTax / 10 (税前每份)

**下游注意**:
- 510050.SH (华夏上证50ETF) InnerCode = **2997**
- 场内 ETF 应以 `ExRightDateEX` 为除息日（非 ExRightDate）
- `EventProcedureCode=3131` (方案实施) 是最终确认状态，最可靠
- 如需税后口径：`ActualRatioAfterTax / 10`（ETF 因持有人多为机构，实际派发通常以税前为准）

---

## 8. 债券持仓明细

### MF_BondPortifolioDetail — 公募基金债券组合明细 (table_id=480)
- **注意**: 聚源表名拼写为 **BondPortifolo** (非 Portfolio)，写 SQL 时注意
- **数据范围**: 2000年12月起至今
- **更新频率**: 半年报/年报 (季度更新)
- **结构类型**: OOTV（基金×债券×报告期）

**核心字段**:

| 字段 | 中文名 | 类型 | 说明 |
|------|--------|------|------|
| InnerCode | 基金内部编码 | number(10) | JOIN SecuMain (fm) 获取基金代码 |
| InfoPublDate | 信息发布日期 | date | PIT 锚点（可空） |
| ReportDate | 报告期 | date | 半年报 6-30 或年报 12-31 |
| SerialNumber | 序号 | number(10) | 持仓排名 |
| BondCode | 债券内部代码 | number(10) | JOIN SecuMain (bnd) 获取债券代码 |
| HoldVolume | 持有数量(张) | number(18,4) | |
| MarketValue | 市值(元) | number(19,4) | |
| RatioInNV | 占资产净值比例 | number(18,6) | |
| IfInConvertibleTerm | 是否转股期 | number(3) | 0=重仓债券, 1=转股期可转债, 2=ABS |

**搬运 SQL 注册**: `scripts/gild_export.py::fund_bond_portfolio_detail`

**存储**: `.data/raw/gild/cn_fund_bond_portfolio_detail/{year}.parquet`

**主键**: (fund_code, report_date, serial_number)

**下游注意**:
- bond_exchange: 83=SH, 90=SZ, 87=IB (银行间市场)
- IfInConvertibleTerm=0 是原始重仓披露排名中的债券 (最常用)；若需含转股期可转债则不过滤

---

## 9. 期货持仓明细

### MF_FundFuturesDetail — 公募基金期货投资明细 (table_id=1939)
- **数据范围**: 2012-06-30 至今
- **更新频率**: 季报 (每季末披露)
- **结构类型**: OOTV（基金×期货合约×报告期）

**核心字段**:

| 字段 | 中文名 | 类型 | 说明 |
|------|--------|------|------|
| InnerCode | 基金内部编码 | number(10) | JOIN SecuMain (fm) |
| InfoPublDate | 信息发布日期 | date | PIT 锚点 (NOT NULL) |
| ReportDate | 报告期 | date | 季末 |
| SerialNumber | 序号 | number(10) | |
| ContractInnerCode | 期货合约内部编码 | number(10) | JOIN Fut_ContractMain |
| FutExchangeCode | 期货合约交易代码 | varchar2(10) | 如 "IF2506" |
| ContractName | 期货合约全称 | varchar2(100) | |
| ContractType | 期货合约类型 | number(10) | 22=股指期货, 76=国债期货 |
| SharesNature | 持仓性质 | number(10) | **1=多, 2=空** |
| SharesHolding | 持仓量(买/卖) | number(19,4) | 手 |
| MarketValue | 合约市值(元) | number(19,4) | |
| FutFairValueChange | 公允价值变动(元) | number(19,4) | |

**搬运 SQL 注册**: `scripts/gild_export.py::fund_futures_detail`

**存储**: `.data/raw/gild/cn_fund_future_portfolio_detail/{year}.parquet`

**主键**: (fund_code, report_date, serial_number, direction)

**下游注意**:
- direction: 1=多头, 2=空头 (原始 SharesNature 值)
- ContractType=22 (股指期货): IF/IH/IC/IM; ContractType=76 (国债期货): T/TF/TS
- Fut_ContractMain.ContractCode 提供简短合约代码 (如 "IF2506"), FutExchangeCode 是交易代码
- 期货合约也存在于 Fut_ContractMain 表, 通过 ContractInnerCode 关联
