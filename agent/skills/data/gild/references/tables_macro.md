# 宏观经济 / 利率相关表映射

## 1. CPI — 居民消费价格指数

### ED_ConsumerPriceIndex
- **字段数**: 25
- **更新频率**: 月更新
- **结构类型**: OTV（地区×时间）

**核心字段**:

| 字段 | 中文名 | 类型 | 说明 |
|------|--------|------|------|
| EndDate | 统计截止日 | date | |
| InfoPublDate | 发布日期 | date | |
| ReportPeriod | 报告期类型 | number(10) | 常量: 月度/季度/年度 |
| ReportArea | 报告地区 | number(10) | 常量: 全国/城市/农村 |
| Province | 省份 | number(10) | 常量 |
| CPI | 居民消费价格指数 | number(18,6) | 同比 |
| CPIFood | 食品 | number(18,6) | |
| CPIGrain | 粮食 | number(18,6) | |
| CPIMeatPoultry | 肉禽 | number(18,6) | |
| CPIEgg | 鲜蛋 | number(18,6) | |
| CPIVegetable | 鲜菜 | number(18,6) | |
| CPIFruits | 鲜果 | number(18,6) | |
| CPITobacco | 烟酒及用品 | number(18,6) | |
| CPICloth | 衣着 | number(18,6) | |
| CPIHousing | 居住 | number(18,6) | |
| CPIMedicare | 医疗保健 | number(18,6) | |
| CPITrafficCommunication | 交通和通信 | number(18,6) | |
| CPIEntertainmentService | 教育文化娱乐 | number(18,6) | |
| CPIFamilyEquipmentService | 家庭设备用品及服务 | number(18,6) | |
| CPIEatOut | 在外用餐 | number(18,6) | |

### 关联依赖

| 字段 | 关联表 | LB | 说明 |
|------|--------|-----|------|
| ReportPeriod | CT_SystemConst | LB=1074 | 11=上年同月, 12=累计同比, 21=环比 |
| ReportArea | CT_SystemConst | LB=1076 | 1=全国, 2=城市, 3=农村 |

> 无 SecuMain JOIN — 宏观数据无证券编码，直接查询即可。

### 搬运 SQL — CPI

```sql
SELECT
    EndDate              AS end_date,
    InfoPublDate         AS pub_date,
    ReportPeriod         AS report_period,  -- LB=1074: 11=同比,12=累计同比,21=环比
    ReportArea           AS report_area,    -- LB=1076: 1=全国
    Province             AS province,       -- LB=1145: 省市编码
    CPI, CPIFood, CPIGrain, CPIMeatPoultry, CPIEgg,
    CPIVegetable, CPIFruits, CPITobacco, CPICloth,
    CPIHousing, CPIMedicare, CPITrafficCommunication,
    CPIEntertainmentService, CPIFamilyEquipmentService, CPIEatOut
FROM ED_ConsumerPriceIndex
WHERE ReportArea = 1          -- 全国 (LB=1076)
  AND ReportPeriod = 11       -- 上年同月=同比 (LB=1074)
ORDER BY EndDate
```

**存储**: `.data/raw/gild/cn_macro_price/cpi.parquet`

---

## 2. PPI — 工业品出厂价格指数

### ED_ProducerPIForMP
- **字段数**: 14
- **结构**: 行式存储（每行一个指标类别）

**核心字段**:

| 字段 | 中文名 | 类型 | 说明 |
|------|--------|------|------|
| EndDate | 统计截止日 | date | |
| ReportPeriod | 报告期类型 | number(10) | 常量 |
| ReportArea | 报告地区 | number(10) | 常量 |
| Province | 省份 | number(10) | |
| IndexType | 指数类型 | number(10) | 常量 |
| IndexName | 指标名称 | varchar2(100) | |
| IndexCode | 指标代码 | number(10) | |
| IndexValue | 指数值 | number(19,8) | |

### 关联依赖

| 字段 | 关联表 | LB | 说明 |
|------|--------|-----|------|
| ReportPeriod | CT_SystemConst | LB=1074 | 11=上年同月, 12=累计同比 |
| ReportArea | CT_SystemConst | LB=1076 | 1=全国, 5=省市 |
| IndexType | CT_SystemConst | LB=1271 | 1001=工业结构分类, 1005=国民经济行业 |
| IndexCode | CT_Product | ProductCategory IN (323,325) | 行业指数代码 |

### 搬运 SQL — PPI

```sql
SELECT
    EndDate              AS end_date,
    ReportPeriod         AS report_period,  -- LB=1074: 11=同比,12=累计同比
    IndexType            AS index_type,     -- LB=1271: 1001=工业结构,1005=国民经济行业
    IndexName            AS index_name,
    IndexCode            AS index_code,     -- 关联 CT_Product
    IndexValue           AS index_value
FROM ED_ProducerPIForMP
WHERE ReportArea = 1          -- 全国 (LB=1076)
  AND ReportPeriod = 11       -- 上年同月=同比 (LB=1074)
ORDER BY EndDate, IndexCode
```

**存储**: `.data/raw/gild/cn_macro_price/ppi.parquet`

---

## 3. 债券收益率曲线

### ⚠️ 2026-04-22 实测纠错 (multi_asset_allocator 探索)

**Bond_SAPYieldCurve 实际只含美国/日本国债曲线** (CurveCode=188 美 / 189 日, CT_SystemConst LB=1448 备注明确), 不含中国国债。早期文档 SQL `WHERE CurveName IN ('中国国债收益率曲线'...)` 查这个表会返回 0 行。

**中国国债 + 国开债 + 政金债等中债登发布的曲线在 `Bond_CBYieldCurve` 表** (CB = ChinaBond)。

### Bond_CBYieldCurve — 中债登债券收益率曲线 (主表)
- **字段数**: 14
- **数据范围**: 2002-01-04 至今
- **更新频率**: 日更新
- **总行数**: 122,478,062 (2026-04-22 sample); distinct CurveCode = 381

**核心字段**:

| 字段 | 类型 | 说明 |
|------|------|------|
| EndDate | date | 交易日 |
| CurveCode | number(10) | 曲线代码 (字典见 CT_SystemConst LB=1448) |
| CurveType | varchar2(200) | 曲线中文名 (如"银行间固定利率国债收益率曲线") |
| YieldType | varchar2(50) | 到期/即期/远期的到期/远期的即期/远期 |
| YieldTypeCode | number(10) | 1=到期, 2=即期, 3=远期的到期, 4=远期的即期, 5=远期 |
| YearsToMaturity | number(18,4) | 待偿期 (年, float) |
| **Yield** ⚠️ | number(18,10) | **收益率 (小数, 0.025 = 2.5%; YIELD 是 Oracle 保留字, SQL 必须 `yc."YIELD"` 大写双引号引用)** |
| N / K | number(18,4) | 远期参数 (yieldtypecode∈{3,4,5} 用) |

### Bond_CBYieldCurveAll — 同上 + 多步长展开
- 比 Bond_CBYieldCurve 多 `StepType / StepTypeCode` 字段, 每个步长 (0.1 年/标准待偿期等) 都展开
- 总行数 1,380,330,463 (~13.8 亿, 是 CBYieldCurve 的 11×)
- **不推荐用**, 数据冗余, 仅当需要中间步长时使用

### Bond_CBYCurveInfo — 收益率曲线编码元数据
- 5053 条 distinct CurveCode + CurveChiName + IfEffected + 起止
- 仅元数据, 无收益率值

### 关键 CurveCode (LB=1448 字典中"国债 / 政金"相关)

| DM | MS (CurveCode 中文名) | 用途 |
|----|----------------------|------|
| 1 | 交易所固定利率国债收益率曲线 | 仅交易所国债 |
| **10** | **银行间固定利率国债收益率曲线** | **首选 — risk_free_rate 来源 (CGB10Y/CGB1Y)** |
| **12** | **银行间固定利率政策性金融债收益率曲线** | **备选 — 含 1/3/5/7/10Y 关键期限** |
| 16 | 中国固定利率国债收益率曲线 | 中债登综合曲线, 与 10 略不同 |
| 3 | 中债央行票据收益率曲线 | 货币市场短端 |

### 搬运 SQL — 中国国债 + 政金债 (已落地)

```sql
SELECT
    yc.EndDate         AS end_date,
    yc.CurveCode       AS curve_code,        -- 10=国债, 12=政金
    yc.CurveType       AS curve_type,
    yc.YieldType       AS yield_type,
    yc.YieldTypeCode   AS yield_type_code,
    yc.YearsToMaturity AS years_to_maturity,
    yc."YIELD"         AS yield_rate          -- 大写双引号必须 (YIELD 是 Oracle 保留字)
FROM Bond_CBYieldCurve yc
WHERE yc.CurveCode IN (10, 12)
  AND yc.YieldTypeCode IN (1, 2)              -- 到期 + 即期, 排除远期
  AND EXTRACT(YEAR FROM yc.EndDate) = :year
ORDER BY yc.EndDate, yc.CurveCode, yc.YieldTypeCode, yc.YearsToMaturity
```

**存储**: `.data/raw/gild/cn_fi_rate/{year}.parquet` (按年分区, chunksize=200K)

**消费示例** (策略中用 10Y 国债到期收益率作 risk_free):
```python
df = pd.concat([pd.read_parquet(f) for f in glob('.data/raw/gild/cn_fi_rate/*.parquet')])
cgb_10y = df[(df.curve_code==10) & (df.yield_type_code==1) & (df.years_to_maturity==10)]
        .set_index('end_date')['yield_rate']  # daily series, 单位 = 小数
```

---

## 4. GDP — 国内生产总值

### ED_GrossDomesticProduct
- **字段数**: 56
- **更新频率**: 季/年更新
- **结构类型**: OTV（地区×时间）

**核心字段（策略常用）**:

| 字段 | 中文名 | 类型 | 说明 |
|------|--------|------|------|
| EndDate | 截止日期 | date | |
| InfoPublDate | 信息发布日期 | date | 用于避免前视偏差 |
| ReportPeriod | 数据统计期间 | number(10) | 见常量表 |
| ReportArea | 统计区域类别 | number(10) | 1=全国 |
| GDP | 国内生产总值(百万元) | number(19,4) | 现价 |
| GDPGrowthYOY | 国内生产总值同比 | number(18,6) | 不变价同比增速(%) |
| PrimaryIndustryGDP | 第一产业(百万元) | number(19,4) | |
| SecondIndustryGDP | 第二产业(百万元) | number(19,4) | |
| IndustryGDP | 工业(百万元) | number(19,4) | |
| ThirdIndustryGDP | 第三产业(百万元) | number(19,4) | |

> **bond_multifactor_timing 用法**: GDPGrowthYOY 即 GDP:不变价:当季同比

**存储**: `.data/raw/gild/cn_macro_gdp/all.parquet`

---

## 5. 工业生产

### ED_IndustryProduction
- **字段数**: 70
- **更新频率**: 月/年更新
- **结构类型**: OTV

**核心字段（策略常用）**:

| 字段 | 中文名 | 类型 | 说明 |
|------|--------|------|------|
| EndDate | 截止日期 | date | |
| InfoPublDate | 信息发布日期 | date | 用于避免前视偏差 |
| ReportPeriod | 数据统计区间 | number(10) | LB=1074: 1=月份, 3=期末累计, 9=年度 |
| ReportArea | 统计区域类别 | number(10) | LB=1076: 1=全国 |
| StatStandard | 统计口径 | number(10) | LB=1269: 110=国有及规模以上, 190=全部 |
| IndustrialValueAdded | 工业增加值(百万元) | number(19,4) | |
| GrowthIValueAdded | 工业增加值增长速度 | number(18,6) | 同比增速(%) |
| ProductionSalesRatio | 产品产销率 | number(18,6) | |

> **bond_multifactor_timing 用法**: GrowthIValueAdded (ReportPeriod=1, ReportArea=1) = 工业增加值:当月同比

**存储**: `.data/raw/gild/cn_macro_industry/all.parquet`

---

## 6. 债券指数

### Bond_IndexBasicInfo — 债券指数概况
- **字段数**: 24
- **数据范围**: 1984-12-31至今

**核心字段**: IndexCode (关联 SecuMain.InnerCode), SecuCode, SecuAbbr, ChiName, PubOrgName, BaseDate, BasePoint

**存储**: `.data/raw/gild/cn_fi_index_basicinfo/all.parquet`

### Bond_BondIndexQuote — 债券指数行情
- **字段数**: 14
- **数据范围**: 1960-01-04至今
- **更新频率**: 日更新

**核心字段**: InnerCode, TradingDay, ClosePrice, ChangePCT

> **bond_multifactor_timing 用法**: 需按 ChiName 过滤以下指数:
> - 中债国债总净价指数 (SPEC 基准)
> - 中债国债(10年以上)总财富指数 (久期轮动-长端)
> - 中债国债(1-3年)总财富指数 (久期轮动-短端)
> - 中债国债总财富指数 (风险平价用)

**存储**: `.data/raw/gild/cn_fi_index_quote/{year}.parquet`（按年分区）

---

## 7. 通用指数行情

### QT_IndexQuote — 指数行情
- **字段数**: 15
- **数据范围**: 1990-12-19至今
- **更新频率**: 日更新

**核心字段**: InnerCode (JOIN SecuMain), TradingDay, ClosePrice, TurnoverVolume, TurnoverValue

> **bond_multifactor_timing 用法**: 万得全A(881001.WI) 的日频收盘价，用于计算权益市场动量因子

**存储**: `.data/raw/gild/cn_eq_index_quote/{year}.parquet`（按年分区）

---

## 常量值参考（已确认）

### CPI / PPI 通用

| 字段 | LB | 常用值 |
|------|-----|--------|
| ReportPeriod | **1074** | 11=上年同月(同比), 12=上年同期(累计同比), 21=上月=100(环比) |
| ReportArea | **1076** | 1=全国, 2=城市, 3=农村, 5=省市 |
| Province | **1145** | 省市编码 |

### PPI 专用

| 字段 | LB | 常用值 |
|------|-----|--------|
| IndexType | **1271** | 1001=工业结构分类指数, 1005=国民经济行业指数 |
| IndexCode | CT_Product (ProductCategory IN 323,325) | 行业指数代码 |

### 收益率曲线

| 字段 | LB | 常用值 |
|------|-----|--------|
| CurveCode | **1448** | 曲线标识（188=美国国债, 189=日本国债…中国曲线需查 DISTINCT） |
| YieldTypeCode | **1449** | 1=到期 |
| StepTypeCode | **1550** | 99=标准待偿期 |

> CPI/PPI/收益率曲线/GDP/工业增加值无需 JOIN SecuMain（宏观数据无证券编码）。
> 首次搬运时建议先导出 `SELECT DISTINCT CurveCode, CurveName FROM Bond_SAPYieldCurve` 确认曲线编码。

### GDP / 工业增加值 通用

| 字段 | LB | 常用值 |
|------|-----|--------|
| AdjustMark | **1188** | 1=调整后, 2=未调整 |

### 工业增加值 专用

| 字段 | LB | 常用值 |
|------|-----|--------|
| ReportPeriod | **1074** | 1=月份, 3=期末累计, 9=年度 |
| StatStandard | **1269** | 110=国有及规模以上工业企业, 190=全部工业企业 |
