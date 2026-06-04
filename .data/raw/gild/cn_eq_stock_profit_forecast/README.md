---
matrix_schema:
  ann_date_col: releasetime
  biz_date_col: forecastyear
  symbol_col: secucode
  form: OOTV
  biz_date_is_year: true
  object1_col: secucode
  object2_col: oid
  indicator_col: forecastyear
  value_col: eps
  state_semantics: research_report_forecast_event
  missing_semantics: absence_unknown_not_zero
  field_roles:
    ann_date: releasetime
    biz_date: forecastyear
    symbol: secucode
    object1: secucode
    object2: oid
    indicator: forecastyear
    value: eps
---

# cn_eq_stock_profit_forecast — A 股研报盈利预测 (源研报粒度)

> 导航: [[raw/gild/README|← 聚源]] · [[raw/gild/FIELD_INDEX|字段索引]]

聚源 C_RR_ProfitForecast (table_id=1083), 卖方研究机构对个股财务/估值指标的逐篇盈利预测原值。

## 1. 数据来源

| 项 | 值 |
|---|---|
| 数据库 | 聚源 JYDB |
| 主表 | C_RR_ProfitForecast (table_id=1083, 48 列) |
| 导出脚本 | gild_export.py (key=profit_forecast), SQL 过滤 IfForecast=1 (仅预测行) |

## 2. 覆盖范围

| 维度 | 范围 |
|---|---|
| 市场 | A 股 (SH/SZ/BJ/OC, 含科创板+北交所+B 股) |
| 时间 | 2004-2026 |
| 频率 | 事件型, 按 writingdate 自然日 |

## 3. 数据组织形式

OOTV 事件型 long table — 一行 = 一份研报 x 一只股票 x 一个预测年度。按 writingdate 年份分区 `{YYYY}.parquet`。
34 列预测指标: 每股 (EPS/BPS/OCFPS/DPS) + 利润表 + 回报率 + 估值 + 增长率。

## 4. 主键与唯一性

业务主键: `(oid, secucode, forecastyear)` — 一份研报对一只股票一个预测年度一行。
PIT 时间锚: `releasetime` (发布日, 比 writingdate 更可靠)。

## 5. 注意事项

1. 因子构造的 PIT 时间锚用 `releasetime`, 不用 `writingdate`, 防未来信息。
2. 覆盖率高度异质: EPS (92.7%) / PE (88.5%) 最完整; EBIT (5.8%) / EPSDiluted (0.03%) 极低。
3. `forecastyear` 极端值可达 FY10+, 因子构造 FY1/FY2/FY3 建议显式过滤。
4. 与一致预期 `cn_eq_stock_consensus` 互补: 本表是源研报粒度, 后者是聚合统计。
5. `incr.parquet` 与 2026 当年文件有大量 id 重叠, 合并需 `drop_duplicates(subset='id', keep='last')`。

## 6. 数据量速览

| 指标 | 值 |
|---|---|
| 列数 | 48 |
| 总行数 | ~7,167,927 |
| 覆盖股票 (2024) | ~3,614 |
| 撰写机构 (2024) | ~89 家 |

## 字段定义

官方共 48 列, 本地导出 48 列 (全字段保留, `SELECT pf.*`), 无派生列. 本地列名为官方列名的全小写 (DB 驱动默认行为, 无 alias).

| 列名(官方) | 列名(本地) | 类型 | 可空 | 中文名 | 备注 | 是否导出 |
|---|---|---|---|---|---|---|
| `ID` | `id` | number(19) | N | ID | 官方全局唯一主键 (number(19) 序列) | ✓ |
| `InnerCode` | `innercode` | number(10) | Y | 证券内部编码 | 与 `SecuMain.InnerCode` 关联, 本表自带, 无需 JOIN | ✓ |
| `SecuCode` | `secucode` | varchar2(10) | Y | 证券代码 | 源端含交易所后缀 (`.SH/.SZ/.BJ/.OC`); A 股主流后缀 SH/SZ, 北交所 BJ, OTC/老三板 OC | ✓ |
| `SecuAbbr` | `secuabbr` | varchar2(20) | Y | 证券简称 | 中文简称, 历史改名以发布时为准 | ✓ |
| `ForecastYear` | `forecastyear` | number(10) | Y | 预测年度 | [注 1] FY 整年值, 配合 `IfForecast` 判断预测/实际 | ✓ |
| `OID` | `oid` | number(19) | Y | 原文 ID | [注 2] 与 `C_RR_GoalPriceRate` (目标价与评级) 表 OID 关联 | ✓ |
| `Title` | `title` | varchar2(200) | Y | 标题 | 研报标题 | ✓ |
| `OrgCode` | `orgcode` | number(10) | Y | 撰写机构代码 | [注 3] 与 `LC_InstiArchive.CompanyCode` 关联 | ✓ |
| `OrgNameAbbr` | `orgnameabbr` | varchar2(100) | Y | 撰写机构简称 | 券商研究所简称 | ✓ |
| `OrgName` | `orgname` | varchar2(100) | Y | 撰写机构 | 券商研究所全名 | ✓ |
| `WritingDate` | `writingdate` | date | Y | 撰写日期 | 研报落笔日; 本地按此字段年份做物理分块 | ✓ |
| `IfForecast` | `ifforecast` | number(10) | Y | 是否为预测 | [注 4] `1`-是, `2`-否; 本地 SQL 已 `WHERE IfForecast=1`, 全表恒为 1 | ✓ |
| `CurrencyUnit` | `currencyunit` | number(10) | Y | 货币单位 | [注 5] 与 `CT_SystemConst (LB=1068)` 关联; 本地观察全部为 `1420`-人民币元 | ✓ |
| `EPS` | `eps` | number(20,5) | Y | 每股收益 (元/股) | value_rate 92.71% — 覆盖率最高的指标 | ✓ |
| `EPSEndOfTerm` | `epsendofterm` | number(19,4) | Y | 每股收益 (摊薄) | value_rate 6.88% | ✓ |
| `EPSBasic` | `epsbasic` | number(19,4) | Y | 每股收益 (基本) | value_rate 1.07% | ✓ |
| `EPSDiluted` | `epsdiluted` | number(19,4) | Y | 每股收益 (稀释) | value_rate 0.03% — 几乎不用 | ✓ |
| `BPS` | `bps` | number(20,5) | Y | 每股净资产 (元/股) | value_rate 27.59% | ✓ |
| `OCFPS` | `ocfps` | number(20,5) | Y | 每股现金流 (元/股) | value_rate 21.36% | ✓ |
| `DPS` | `dps` | number(20,5) | Y | 每股股利 (元/股) | value_rate 11.44% | ✓ |
| `OpIncome` | `opincome` | number(20,5) | Y | 营业收入 (万元) | value_rate 46.07% | ✓ |
| `OpCost` | `opcost` | number(20,5) | Y | 营业成本 (万元) | value_rate 33.21% | ✓ |
| `OpProfit` | `opprofit` | number(20,5) | Y | 营业利润 (万元) | value_rate 32.92% | ✓ |
| `TotalProfit` | `totalprofit` | number(20,5) | Y | 利润总额 (万元) | value_rate 32.45% | ✓ |
| `NetProfit` | `netprofit` | number(20,5) | Y | 净利润 (万元) | value_rate 34.91% | ✓ |
| `PNetProfit` | `pnetprofit` | number(20,5) | Y | 归属于母公司净利润 (万元) | value_rate 54.1% — 利润表最完整指标 | ✓ |
| `EBIT` | `ebit` | number(20,5) | Y | 息税前利润 (万元) | value_rate 5.77% — 覆盖率最低 | ✓ |
| `EBITDA` | `ebitda` | number(20,5) | Y | 息税及折旧摊销前利润 (万元) | value_rate 14.77% | ✓ |
| `ROE` | `roe` | number(18,4) | Y | 净资产收益率 (%) | value_rate 41.12% | ✓ |
| `ROA` | `roa` | number(18,4) | Y | 总资产收益率 (%) | value_rate 13.2% | ✓ |
| `ROIC` | `roic` | number(18,4) | Y | 投资回报率 (%) | value_rate 20.94% | ✓ |
| `PE` | `pe` | number(18,4) | Y | 市盈率 | value_rate 88.46% — 估值类最完整 | ✓ |
| `PB` | `pb` | number(18,4) | Y | 市净率 | value_rate 41.34% | ✓ |
| `PS` | `ps` | number(18,4) | Y | 市售率 | value_rate 8.28% | ✓ |
| `EV` | `ev` | number(18,4) | Y | 企业价值倍数 (倍) | value_rate 24.19% | ✓ |
| `YOYNP` | `yoynp` | number(18,4) | Y | 净利润增长率 (%) | value_rate 29.39% — 单点 YoY (本年 vs 上年同口径) | ✓ |
| `YOYOpIncome` | `yoyopincome` | number(18,4) | Y | 营业收入增长率 (%) | value_rate 35.2% | ✓ |
| `Remarks` | `remarks` | varchar2(1000) | Y | 备注说明 | value_rate 0.14% — 几乎全空; 本地 dtype 为 `float64` (因 0 非空被 parquet 类型推断错误化, 实际为 string 字段) | ✓ |
| `DividendRatio` | `dividendratio` | number(18,4) | Y | 股息率 | value_rate 10.98% | ✓ |
| `GrossIncomeRatio` | `grossincomeratio` | number(18,4) | Y | 毛利率 (%) | value_rate 32.47% | ✓ |
| `ForecastShares` | `forecastshares` | number(19,4) | Y | 预测股本 (万) | value_rate 10.79% | ✓ |
| `OperatingTaxSurcharges` | `operatingtaxsurcharges` | number(19,4) | Y | 税金及附加 (万元) | value_rate 14.08% | ✓ |
| `OpCostAndSurcharges` | `opcostandsurcharges` | number(19,4) | Y | 营业成本及附加 (万元) | value_rate 32.82% | ✓ |
| `MainOperaProfitRatio` | `mainoperaprofitratio` | number(18,4) | Y | 主营业务利润率 (%) | value_rate 32.58% | ✓ |
| `IfCompute` | `ifcompute` | number(10) | Y | 是否参与计算 | [注 6] 该字段固定常量 `1`-否; 本地全表恒为 `1` | ✓ |
| `UpdateTime` | `updatetime` | date | Y | 更新时间 | 源端行更新时间, 本地 dtype `datetime64[us]` | ✓ |
| `ReleaseTime` | `releasetime` | date | Y | 发布时间 | value_rate 100% — **因子构造的 PIT 时间锚**, 比 WritingDate 更可靠 | ✓ |
| `JSID` | `jsid` | number(19) | Y | JSID | 聚源内部序列 (非业务键) | ✓ |

> 字段顺序: 本地 parquet 列顺序基本与官方 `order_id` 对齐, 但 `epsendofterm / epsbasic / epsdiluted / forecastshares / operatingtaxsurcharges / opcostandsurcharges / mainoperaprofitratio` 等后期新增列被落到 `releasetime` 之后 (`SELECT pf.*` 顺序受 Oracle 字段添加历史影响). 消费侧请按列名取数.

## 备注汇总

| 编号 | 字段 | 内容 |
|---|---|---|
| 注 1 | `ForecastYear` | 预测年度 (ForecastYear): 为具体预测年度值, 如 2016 / 2017 / 2018; 需结合"是否为预测 (IfForecast)"字段判断对应数据为实际值还是预测值. |
| 注 2 | `OID` | 原文 ID (OID): 与研究报告_目标价与评级 (C_RR_GoalPriceRate) 表的 OID 关联, 得到对应的目标价预测和评级信息. |
| 注 3 | `OrgCode` | 与"机构基本资料 (LC_InstiArchive)"中的"企业编号 (CompanyCode)"关联, 得到企业编号的具体相关信息. |
| 注 4 | `IfForecast` | 是否为预测 (IfForecast): 该字段固定以下常量: `1`-是, `2`-否. 本地 SQL 已硬过滤为 `1`. |
| 注 5 | `CurrencyUnit` | 货币单位 (CurrencyUnit) 与 (CT_SystemConst) 表中的 DM 字段关联, 令 LB=1068, 得到货币单位的具体描述. 常用: `1420`-人民币元, `1100`-港元, `1000`-美元 (枚举值近 200 个, 本表全表恒为 1420). |
| 注 6 | `IfCompute` | 是否参与计算 (IfCompute): 该字段固定以下常量: `1`-否. 本地全表恒为 `1`. |
