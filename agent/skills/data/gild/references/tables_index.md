# 指数相关表映射

> ⚠️ **美股指数成分不在本文档覆盖的表里** (2026-09-04 查证) —— `LC_IndexComponent` /
> `LC_IndexComponentsWeight` 实测只含 A 股 (stockexchange 仅 SZ/SH; 权重表里的 `OTHER` 是北交所
> 920xxx 不是美股)。标普500 / 纳斯达克100 / 道琼斯 / 罗素1000 的历史成分在美股库的**概念板块表**
> `US_ConceptComponent` (ConceptCode 101-104, 带 InDate/OutDate 进出历史), 见
> [[tables_us_stock|美股表映射]] 的硬约束第 4 条与行业板块章节。

## 1. 基本信息

### LC_IndexBasicInfo — 指数基本情况
- **字段数**: 30
- **关联字段**: IndexCode（指数专用内部编码，非 InnerCode）
- **数据范围**: 1884-06-03 至今
- **更新频率**: 不定时

**核心字段**:

| 字段 | 中文名 | 类型 | 说明 |
|------|--------|------|------|
| IndexCode | 指数内部编码 | number(10) | PK，关联 SecuMain.InnerCode |
| PubOrgName | 发布机构 | varchar2(200) | |
| PubDate | 发布日期 | date | |
| BaseDate | 基期 | date | |
| BasePoint | 基点 | number(16,4) | |
| WAMethod | 加权方式 | number(10) | 常量 |
| IndexType | 指数类别 | number(10) | 常量 |
| ComponentType | 成份证券类别 | number(10) | 常量 |
| SecuMarket | 证券市场 | number(10) | 常量 |
| ComponentSum | 成份数量 | number(10) | |
| CurrencyCode | 货币代码 | number(10) | |
| IndexAbstract | 指数简介 | varchar2(1000) | |
| EndDate | 终止日期 | date | NULL=仍存续 |

### 关联依赖

| 字段 | 关联表 | 说明 |
|------|--------|------|
| IndexCode | **SecuMain** (InnerCode) | **必须** — 获取指数 SecuCode |
| PubOrgCode | LC_InstiArchive (CompanyCode) | 发布机构名称（可选，PubOrgName 已有中文名） |
| IndexType | CT_SystemConst (LB=1266) | 10=综合, 30=规模 |
| WAMethod | CT_SystemConst (LB=1265) | 加权方式 |
| ComponentType | CT_SystemConst (LB=1008) | 成份证券类别 |

### 搬运 SQL — 指数基本信息

```sql
SELECT
    sm.SecuCode          AS index_code,
    sm.SecuAbbr          AS index_abbr,
    CASE sm.SecuMarket WHEN 83 THEN 'SH' WHEN 90 THEN 'SZ' END AS exchange,
    ib.PubOrgName        AS pub_org,
    ib.PubDate           AS pub_date,
    ib.BaseDate          AS base_date,
    ib.BasePoint         AS base_point,
    ib.WAMethod          AS wa_method,       -- LB=1265
    ib.IndexType         AS index_type,      -- LB=1266: 10=综合,30=规模
    ib.ComponentSum      AS component_sum,
    ib.IndexAbstract     AS abstract,
    ib.EndDate           AS end_date
FROM LC_IndexBasicInfo ib
JOIN SecuMain sm ON ib.IndexCode = sm.InnerCode
WHERE sm.SecuCategory = 4  -- 指数
ORDER BY sm.SecuCode
```

**存储**: `.data/raw/gild/cn_eq_index_basicinfo/all.parquet`

---

## 2. 指数成份（进出记录）

### LC_IndexComponent — 指数成份
- **字段数**: 9
- **结构类型**: OOTV（指数×成份股×时间）
- **数据范围**: 1951-06-11 至今
- **设计**: 进出记录格式，可推算任意时间的截面成份

**字段**:

| 字段 | 中文名 | 类型 | 说明 |
|------|--------|------|------|
| IndexInnerCode | 指数内部编码 | number(10) | 关联 SecuMain（指数） |
| SecuInnerCode | 成份证券内部编码 | number(10) | 关联 SecuMain（股票） |
| SecuMarket | 证券市场 | number(10) | 常量 |
| InDate | 纳入日期 | date | 入选成份股日期 |
| OutDate | 剔除日期 | date | NULL=当前成份 |
| Flag | 成份标志 | number(10) | 1=当前成份, 2=历史成份 |

**核心价值**: 这是**进出记录**而非截面快照，可自由推算任意历史时间点的指数成分构成。

### 关联依赖

| 字段 | 关联表 | 说明 |
|------|--------|------|
| IndexInnerCode | **SecuMain (idx)** | **必须** — 指数代码（**双 JOIN SecuMain**） |
| SecuInnerCode | **SecuMain (stk)** | **必须** — 成分股代码（**双 JOIN SecuMain**） |
| SecuMarket | CT_SystemConst (LB=201) | 83=上交所, 90=深交所（已通过 stk.SecuMarket 获取） |

### 搬运 SQL — 指数成分进出

```sql
SELECT
    idx.SecuCode          AS index_code,
    idx.SecuAbbr          AS index_abbr,
    stk.SecuCode          AS stock_code,
    stk.SecuAbbr          AS stock_abbr,
    CASE stk.SecuMarket WHEN 83 THEN 'SH' WHEN 90 THEN 'SZ' END AS stock_exchange,
    ic.InDate             AS in_date,
    ic.OutDate            AS out_date,
    ic.Flag               AS flag
FROM LC_IndexComponent ic
JOIN SecuMain idx ON ic.IndexInnerCode = idx.InnerCode  -- 指数 (双 JOIN)
JOIN SecuMain stk ON ic.SecuInnerCode = stk.InnerCode   -- 成份股 (双 JOIN)
ORDER BY idx.SecuCode, ic.InDate, stk.SecuCode
```

**存储**: `.data/raw/gild/cn_eq_index_members/all.parquet`

> 注意: 数据量不大（约几十万行），全量导出一个文件即可。

---

## 3. 指数成份股权重

### LC_IndexComponentsWeight — 指数成份股权重
- **字段数**: 8
- **结构类型**: OOTV
- **更新频率**: 不定时（随指数调整）

**字段**:

| 字段 | 中文名 | 类型 | 说明 |
|------|--------|------|------|
| IndexCode | 指数内部编码 | number(10) | 关联 SecuMain（指数） |
| InnerCode | 成份证券内部编码 | number(10) | 关联 SecuMain（股票） |
| EndDate | 截止日期 | date | 权重生效日期 |
| Weight | 权重 | number(18,6) | 百分比 |

### 搬运 SQL — 指数权重

```sql
SELECT
    idx.SecuCode          AS index_code,
    stk.SecuCode          AS stock_code,
    CASE stk.SecuMarket WHEN 83 THEN 'SH' WHEN 90 THEN 'SZ' END AS stock_exchange,
    cw.EndDate            AS end_date,
    cw.Weight             AS weight
FROM LC_IndexComponentsWeight cw
JOIN SecuMain idx ON cw.IndexCode = idx.InnerCode
JOIN SecuMain stk ON cw.InnerCode = stk.InnerCode
ORDER BY cw.EndDate, idx.SecuCode, stk.SecuCode
```

**存储**: `.data/raw/gild/cn_eq_index_weight/{year}.parquet`

---

## 4. 指数估值指标（含股息率）

### LC_IndexDerivative — 指数估值指标
- **table_id**: 2487
- **字段数**: 36
- **关联字段**: IndexCode（指数内部编码，关联 SecuMain.InnerCode）
- **数据范围**: 2000-01-01 至今
- **更新频率**: 日更新

**核心字段**:

| 字段 | 中文名 | 类型 | 说明 |
|------|--------|------|------|
| IndexCode | 指数内部编码 | number(10) | 关联 SecuMain.InnerCode |
| TradingDay | 交易日 | date | |
| TotalMV | 指数总市值(元) | number(19,4) | ∑成份股总股本×收盘价 |
| NegotiableMV | 流通市值(元) | number(19,4) | |
| FreeFloatMV | 自由流通市值(元) | number(19,4) | |
| PE_TTM | 滚动市盈率 | number(19,4) | TotalMV/∑归母净利润TTM |
| PE_LYR | 静态市盈率(LYR) | number(19,4) | TotalMV/∑最新年报归母净利润 |
| PB_LF | 市净率(LF) | number(19,4) | TotalMV/∑最新归母权益 |
| PB_MRQ | 市净率(MRQ) | number(19,4) | |
| PCF_LYR | 静态市现率(LYR) | number(19,4) | |
| PCF_TTM | 滚动市现率 | number(19,4) | |
| PS_LYR | 静态市销率(LYR) | number(19,4) | |
| PS_TTM | 滚动市销率 | number(19,4) | |
| DividendRatio | 滚动股息率(%) | number(19,4) | ∑近12个月现金分红/∑市值×100 |
| DividendRatioLYR | 静态股息率(%) | number(19,4) | |
| DividendRatioLYR2 | 静态股息率(报告期)(%) | number(19,4) | |
| DividendRatio2 | 滚动股息率(报告期)(%) | number(19,4) | |
| PE_TTM_ExNeg | 滚动PE剔除负值 | number(19,4) | |
| PE_LYR_ExNeg | 静态PE剔除负值 | number(19,4) | |
| PB_LF_ExNeg | PB(LF)剔除负值 | number(19,4) | |
| PB_MRQ_ExNeg | PB(MRQ)剔除负值 | number(19,4) | |
| PCF_LYR_ExNeg | 静态PCF剔除负值 | number(19,4) | |
| PCF_TTM_ExNeg | 滚动PCF剔除负值 | number(19,4) | |
| RiskPremium | 风险溢价(%) | number(19,4) | (1/PE_TTM - 十年期国债收益率)×100 |
| RiskPremium_DivLYR | 风险溢价(静态股息率)(%) | number(19,4) | |
| RiskPremium_Div | 风险溢价(滚动股息率)(%) | number(19,4) | |
| RiskPremium1 | 风险溢价(比值) | number(19,4) | (1/PE_TTM)/十年期国债收益率 |
| RiskPremium_DivLYR1 | 风险溢价(静态股息率)(比值) | number(19,4) | |
| RiskPremium_Div1 | 风险溢价(滚动股息率)(比值) | number(19,4) | |
| PEG | 历史PEG | number(19,4) | PE_TTM/(近三年EPS复合增长率×100) |
| LossNC | 亏损成份股数量 | number(10) | |
| IndexNC | 成份股数量 | number(10) | |

### 关联依赖

| 字段 | 关联表 | 说明 |
|------|--------|------|
| IndexCode | **SecuMain** (InnerCode) | **必须** — <7位关联 SecuMain (A股), ≥7位关联 HK_SecuMain (港股) |

### 搬运 SQL — 指数估值指标

```sql
SELECT
    sm.SecuCode          AS secu_code,
    sm.SecuAbbr          AS secu_abbr,
    CASE sm.SecuMarket WHEN 83 THEN 'SH' WHEN 90 THEN 'SZ' ELSE 'OT' END AS exchange,
    d.TradingDay         AS trading_day,
    d.TotalMV, d.NegotiableMV, d.FreeFloatMV,
    d.PE_TTM, d.PE_LYR, d.PB_LF, d.PB_MRQ,
    d.PCF_LYR, d.PCF_TTM, d.PS_LYR, d.PS_TTM,
    d.DividendRatio, d.DividendRatioLYR, d.DividendRatioLYR2, d.DividendRatio2,
    d.PE_TTM_ExNeg, d.PE_LYR_ExNeg, d.PB_LF_ExNeg, d.PB_MRQ_ExNeg,
    d.PCF_LYR_ExNeg, d.PCF_TTM_ExNeg,
    d.RiskPremium, d.RiskPremium_DivLYR, d.RiskPremium_Div,
    d.RiskPremium1, d.RiskPremium_DivLYR1, d.RiskPremium_Div1,
    d.PEG, d.LossNC, d.IndexNC
FROM LC_IndexDerivative d
JOIN SecuMain sm ON d.IndexCode = sm.InnerCode
WHERE sm.SecuCategory = 4
  AND EXTRACT(YEAR FROM d.TradingDay) = :year
ORDER BY d.TradingDay, sm.SecuCode
```

**存储**: `.data/raw/gild/cn_eq_index_valuation/{year}.parquet`

---

## 推算任意时间截面成分的方法

基于 `LC_IndexComponent` 进出记录，推算某一日 T 的指数成分：

```python
import pandas as pd

def get_index_members_at(df, index_code, date):
    """推算某一日的指数成分。
    
    df: LC_IndexComponent 全量数据
    index_code: 指数代码（如 '000300'）
    date: 目标日期
    """
    mask = (
        (df['index_code'] == index_code) &
        (df['in_date'] <= date) &
        ((df['out_date'].isna()) | (df['out_date'] > date))
    )
    return df.loc[mask, 'stock_code'].tolist()
```
