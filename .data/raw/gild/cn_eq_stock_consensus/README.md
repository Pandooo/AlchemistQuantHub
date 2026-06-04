---
matrix_schema:
  ann_date_col: caldate
  biz_date_col: forecastyear
  symbol_col: secucode
  form: OTV
  biz_date_is_year: true
  field_roles:
    ann_date: caldate
    biz_date: forecastyear
    symbol: secucode
---

# cn_eq_stock_consensus — A 股个股盈利预测一致预期

> 导航: [[raw/gild/README|← 聚源]] · [[raw/gild/FIELD_INDEX|字段索引]]

聚源 C_EX_DataStock (table_id=1088), 各研究机构对个股盈利预测的一致性统计 (窗口内所有有效研报的 Min/Max/Avg/Med/SD)。

## 1. 数据来源

| 项 | 值 |
|---|---|
| 数据库 | 聚源 JYDB |
| 主表 | C_EX_DataStock (table_id=1088) |
| 导出脚本 | gild_export.py (key=consensus) |

## 2. 覆盖范围

| 维度 | 范围 |
|---|---|
| 市场 | A 股 (SH/SZ, 含科创板 688/689, 不含北交所) |
| 时间 | 2005 起 (本地: 2017-2025 仅科创板补拉; 2026 起全市场) |
| 频率 | 日频 (自然日), 4 种统计窗口 (30/60/90/180 日) |

## 3. 数据组织形式

OTTV `(secucode, enddate, statisperiod, forecastyear)` — 截面式 4 维结构。按 enddate 年份分区 `{YYYY}.parquet`。
22 大量纲 x 5 统计量 = 110 列预测指标 (EPS/BPS/营收/利润/ROE/PE/PB 等)。

## 4. 主键与唯一性

业务主键: `(secucode, enddate, statisperiod, forecastyear)`
注: 未硬过滤 statisperiod, 同 (secucode, enddate, forecastyear) 有 4 行, 消费侧需先选窗口。

## 5. 注意事项

1. **历史主板缺口**: 2017-2025 仅含科创板, 主板 2025 及以前需重跑 gild_export.py 补全。
2. 覆盖率高度异质: EBIT (25%) / DPS (16% SD) 缺失多; PE/EPS/归母净利润最完整。
3. `forecastyear` 极端值可达 FY10+, 因子拼 FY1/FY2/FY3 建议显式过滤。
4. 消费典型切片: `statisperiod=90, forecastyear=当年` 还原 (secucode x enddate) 截面。

## 6. 数据量速览

| 指标 | 值 |
|---|---|
| 列数 | 117 (官方 116 + 派生 exchange) |
| 总行数 | ~14,757,586 |

## 字段定义

官方共 116 列, 本地导出 116 列 (全字段保留), 额外新增派生列 `exchange` (本地实际 117 列).

下表 110 列预测指标按 22 大量纲折叠 (每量纲 5 个统计量 Min/Max/Avg/Med/SD 同构, 仅"中文名/value_rate"差异), 其余 7 列 (主键+元数据) 全展开.

| 列名(官方) | 列名(本地) | 类型 | 可空 | 中文名 | 备注 | 是否导出 |
|---|---|---|---|---|---|---|
| `ID` | `id` | number(19) | N | ID | 内部主键 (官方序列, 不参与业务主键) | ✓ |
| `EndDate` | `enddate` | date | N | 截止日期 | [注 1] | ✓ |
| `InnerCode` | `innercode` | number(10) | N | 证券内码 | [注 2] 本地同时落 `innercode` + JOIN 后的 `secucode/secuabbr` | ✓ |
| `StatisPeriod` | `statisperiod` | number(10) | N | 统计周期时间间隔 | 30 / 60 / 90 / 180 (日); 本地 4 档全留 | ✓ |
| `StatisType` | `statistype` | varchar2(2) | N | 统计周期单位 | [注 3] 本地全表恒为 `'d'` | ✓ |
| `CalDate` | `caldate` | date | N | 计算日期 | 本行的计算日, 经验上恒为 `enddate + 1 day` | ✓ |
| `ForecastYear` | `forecastyear` | number(10) | N | 预测年度 | [注 4] FY1/FY2/FY3 为主, 极少数到 FY10+ | ✓ |
| `SecuCode` | `secucode` | varchar2(10) | Y | 股票代码 | 本地带 `.SH/.SZ` 后缀 (拼接 exchange) | ✓ |
| `SecuAbbr` | `secuabbr` | varchar2(20) | Y | 股票简称 | 中文简称 | ✓ |
| `EPSMin/Max/Avg/Med/SD` | `epsmin/max/avg/med/sd` | number(18,4) | Y | 每股收益最小/最大/平均/中值/标准差 (元/股) | 每股收益 EPS 一致预期 (value_rate ≈ 96.7% / SD 73.0%) | ✓ |
| `BPSMin/Max/Avg/Med/SD` | `bpsmin/max/avg/med/sd` | number(18,4) | Y | 每股净资产最小/最大/平均/中值/标准差 (元/股) | 每股净资产 BPS 一致预期 (value_rate ≈ 53.2% / SD 33.9%) | ✓ |
| `OCFPSMin/Max/Avg/Med/SD` | `ocfpsmin/max/avg/med/sd` | number(18,4) | Y | 每股现金流最小/最大/平均/中值/标准差 (元/股) | 每股经营现金流 OCFPS 一致预期 (value_rate ≈ 47.0% / SD 28.5%) | ✓ |
| `DPSMin/Max/Avg/Med/SD` | `dpsmin/max/avg/med/sd` | number(18,4) | Y | 每股股利最小/最大/平均/中值/标准差 (元/股) | 每股股利 DPS 一致预期 (value_rate ≈ 33.7% / SD 16.3%) | ✓ |
| `OpIncomeMin/Max/Avg/Med/SD` | `opincomemin/max/avg/med/sd` | number(18,4) | Y | 营业收入最小/最大/平均/中值/标准差 (万元) | 营收一致预期 (value_rate ≈ 77.8% / SD 50.9%) | ✓ |
| `OpCostMin/Max/Avg/Med/SD` | `opcostmin/max/avg/med/sd` | number(18,4) | Y | 营业成本最小/最大/平均/中值/标准差 (万元) | 营成一致预期 (value_rate ≈ 56.8% / SD 37.1%) | ✓ |
| `OpProfitMin/Max/Avg/Med/SD` | `opprofitmin/max/avg/med/sd` | number(18,4) | Y | 营业利润最小/最大/平均/中值/标准差 (万元) | 营业利润一致预期 (value_rate ≈ 56.8% / SD 37.1%) | ✓ |
| `TotalProfitMin/Max/Avg/Med/SD` | `totalprofitmin/max/avg/med/sd` | number(18,4) | Y | 利润总额最小/最大/平均/中值/标准差 (万元) | 利润总额一致预期 (value_rate ≈ 56.4% / SD 36.9%) | ✓ |
| `NetProfitMin/Max/Avg/Med/SD` | `netprofitmin/max/avg/med/sd` | number(18,4) | Y | 净利润最小/最大/平均/中值/标准差 (万元) | 全口径净利润一致预期 (value_rate ≈ 70.4% / SD 44.9%) | ✓ |
| `PNetProfitMin/Max/Avg/Med/SD` | `pnetprofitmin/max/avg/med/sd` | number(18,4) | Y | 归属于母公司净利润最小/最大/平均/中值/标准差 (万元) | 归母净利润一致预期 (value_rate ≈ 81.6% / SD 55.9%) — 最完整指标 | ✓ |
| `EBITMin/Max/Avg/Med/SD` | `ebitmin/max/avg/med/sd` | number(18,4) | Y | 息税前利润最小/最大/平均/中值/标准差 (万元) | EBIT 一致预期 (value_rate ≈ 25.1% / SD 8.4%) — 覆盖率最低 | ✓ |
| `EBITDAMin/Max/Avg/Med/SD` | `ebitdamin/max/avg/med/sd` | number(18,4) | Y | 息税及折旧摊销前利润最小/最大/平均/中值/标准差 (万元) | EBITDA 一致预期 (value_rate ≈ 40.3% / SD 22.1%) | ✓ |
| `ROEMin/Max/Avg/Med/SD` | `roemin/max/avg/med/sd` | number(18,4) | Y | 净资产收益率最小/最大/平均/中值/标准差 (%) | ROE 一致预期 (value_rate ≈ 71.6% / SD 45.8%) | ✓ |
| `ROAMin/Max/Avg/Med/SD` | `roamin/max/avg/med/sd` | number(18,4) | Y | 总资产收益率最小/最大/平均/中值/标准差 (%) | ROA 一致预期 (value_rate ≈ 37.7% / SD 18.9%) | ✓ |
| `ROICMin/Max/Avg/Med/SD` | `roicmin/max/avg/med/sd` | number(18,4) | Y | 投资回报率最小/最大/平均/中值/标准差 (%) | ROIC 一致预期 (value_rate ≈ 47.2% / SD 28.1%) | ✓ |
| `GrossProfitRateMin/Max/Avg/Med/SD` | `grossprofitratemin/max/avg/med/sd` | number(18,4) | Y | 毛利率最小/最大/平均/中值/标准差 (%) | 毛利率一致预期 (value_rate ≈ 58.8% / SD 37.9%) | ✓ |
| `PEMin/Max/Avg/Med/SD` | `pemin/max/avg/med/sd` | number(18,4) | Y | 市盈率最小/最大/平均/中值/标准差 | PE 一致预期 (value_rate ≈ 94.4% / SD 71.2%) — 估值类最完整 | ✓ |
| `PBMin/Max/Avg/Med/SD` | `pbmin/max/avg/med/sd` | number(18,4) | Y | 市净率最小/最大/平均/中值/标准差 | PB 一致预期 (value_rate ≈ 70.7% / SD 45.3%) | ✓ |
| `PSMin/Max/Avg/Med/SD` | `psmin/max/avg/med/sd` | number(18,4) | Y | 市售率最小/最大/平均/中值/标准差 | PS 一致预期 (value_rate ≈ 32.1% / SD 14.4%) | ✓ |
| `EVMin/Max/Avg/Med/SD` | `evmin/max/avg/med/sd` | number(18,4) | Y | 企业价值倍数最小/最大/平均/中值/标准差 | EV/EBITDA 一致预期 (value_rate ≈ 49.9% / SD 30.7%) | ✓ |
| `DividenRatioMin/Max/Avg/Med/SD` | `dividenratiomin/max/avg/med/sd` | number(18,4) | Y | 股息率最小/最大/平均/中值/标准差 | 股息率一致预期 (value_rate ≈ 37.5% / SD 16.0%) | ✓ |
| `UpdateTime` | `updatetime` | date | Y | 更新时间 | 源端行更新时间, 本地 dtype `datetime64[us]` | ✓ |
| `JSID` | `jsid` | number(19) | Y | JSID | 聚源内部序列 | ✓ |
| — | `exchange` | str (派生) | N | 交易所 | 由 `SecuMain.SecuMarket` 派生: `83→SH / 90→SZ` (SQL `CASE WHEN` 落地) | ✓ |

> 字段顺序: 本地 parquet 列顺序与官方 `order_id` 基本一致, 但 `pnetprofit_*` / `grossprofitrate_*` / `dividenratio_*` 这 3 大量纲在本地落到 `updatetime / jsid` 之后 (因为 `SELECT ds.*` 顺序受 Oracle 字段添加历史影响). 消费侧请按列名取数, 不要按位置.

## 备注汇总

| 编号 | 字段 | 内容 |
|---|---|---|
| 注 1 | `EndDate` | 截止日期 (EndDate): 小于当前日期的任意自然日; 如果没有限定, 则默认为当前日期. |
| 注 2 | `InnerCode` | 证券内码 (InnerCode): 与"证券主表 (SecuMain)"中的"证券内部编码 (InnerCode)"关联, 得到证券的交易代码、简称等. |
| 注 3 | `StatisType` | 统计周期 (StatisType): `d-日`, `m-月`, `y-年`; 暂仅支持统计周期为 `d`, 且间隔为 `30 / 60 / 90 / 180` 的查询维度. |
| 注 4 | `ForecastYear` | 预测年度 (ForecastYear): 财务预测指标所对应的年份, 格式为 `yyyy`. |
