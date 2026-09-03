# 美股数据表映射

> 聚源 JYDB 美股数据库 (分类 ID=105)。所有证券维度表通过 `US_SecuMain` 关联 (InnerCode)，
> 公司维度表通过 `US_CompanyInfo` 关联 (CompanyCode)。
>
> **十大板块**: 基本资料(157) / 财务数据(158) / 行情交易(159) / 融资分红(160) / 公告资讯(161) /
> 人力资源(162) / 行业板块(555) / 股东股本(556) / 盈利预测(557) / 公司会议(558) / 公司行为(4065)。
>
> 当前已对接: **基本资料 + 行情交易 + 融资分红 + 公司行为** 共 11 张表 (2026-09-03)。

## ⚠️ 美股三条硬约束 (写 SQL / 用数据前必读)

### 1. secucode 不是主键 — 必须用 innercode

美股退市公司的 ticker 会被新发行人复用 (主表实测 1,848 行 secucode 重复)。
**所有美股表的 unique_key 一律以 `innercode` 打头**，跨表关联、拼接历史行情一律走 innercode。
`secucode` 只作可读展示与当期截面对齐用。

### 2. US_SecuMain 是"美国等境外市场"主表 — 不等于美股

主表含约 700 行非美交易所证券 (新加坡 176 / 台湾 146 / 澳洲 43 / 马来西亚 39 / 加拿大 35 …)。
导出 SQL **不在库侧裁剪市场**，保留 `secumarket` 列由消费端过滤:

| SecuMarket | 市场 | SecuMarket | 市场 |
|---|---|---|---|
| 76 | 美国证券交易所 (AMEX) | 91 | 美国 OTCBB |
| 77 | 纳斯达克 (NASDAQ) | 92 | 美国 Other OTC |
| 78 | 纽约证券交易所 (NYSE) | 360 | NYSE Arca |
| 79 | 美国其他交易市场 | 370 | BATS |
| 460 | 美国 OTC (OTCBB + OtherOTC 合口径) | 420/430/440 | NYSE Chicago / NYSE National / NASDAQ OMX BX |

> 严格三大主板口径: `secumarket IN (76, 77, 78)`；实测在市 (listedstate=1) 约 5,500 只。
> 全主表 69,930 行中 OTC 占 48,053 行 (69%)，做研究池务必先过滤。

### 3. 没有复权因子表 — 复权需自建

聚源美股库 **不提供** 类似港股 `HK_AdjustingFactor` / A股 `QT_StockAdjustFactor` 的现成复权因子。
`US_DailyQuote` 是未复权行情。自建复权链需要三张表合起来:

| 事件 | 表 | 关键字段 | 起始 |
|---|---|---|---|
| 现金分红 / 股票股利 | `US_Dividend` | ExRightDate, DividendPS, BonusType | 2015-03-26 |
| 拆股 / 并股 / 送红股 | `US_CapEvents` | ExDiviDate, SharechangeRatioX:Y, **AdjustmentFactor** | 2016-10-27 |
| ADR 比例变更 | `US_ADRRatioChange` | EffectiveDate, CurrentADRRatio / BeforeADRRatio | 2019-12-19 |

> **时间覆盖缺口**: 三表最早只到 2015/2016/2019，而行情从 1990 年起。
> **2015 年之前的美股复权无法用聚源自建** —— 长历史复权需外部源 (CRSP / FMP)。

## 基本资料 (分类 157, 7 表全对接)

| 表名 | table_id | 中文名 | 关联字段 | 导出 key | 数据范围 | 说明 |
|------|---------|--------|---------|---------|---------|------|
| **US_SecuMain** | 896 | 美股证券主表 | InnerCode / CompanyCode | `us_stock_basic` | 1899-12-31 至今 | 全表关联枢纽; 代码/名称/市场/上市板块/上市状态/ISIN |
| US_CompanyInfo | 895 | 美股公司概况 | CompanyCode | `us_company_info` | 日更新 | 公司名/地址/成立日/注册地/业务简介; 4 个 clob 字段 |
| US_SecuMarking | 2838 | 美股证券标识 | InnerCode | `us_stock_marking` | 全量 | 交易币种 / 最新 ADR 比例 / 是否首发 / 是否双重上市 / 最新年报年 |
| US_ADRRatioChange | 2846 | 美股ADR比例变更 | InnerCode | `us_stock_adr_ratio` | 2019-12-19 至今 | ADR 历次比例变动; 等同一次拆并股, 复权必并入 |
| US_SecuChanges | 2171 | 美股证券事项变更 | InnerCode | `us_stock_secu_changes` | 1921-01-01 至今 | 代码变更(1201) / 上市状态变更(1101) / ADR兑换比例变更(1202) |
| US_CompanyChanges | 2172 | 美股公司事项变更 | CompanyCode | `us_company_changes` | 中概股全历史 + 其余 2017 起 | 公司名称(1300) / 地址(1400) / 其他(9900) 变更 |
| US_CodeRelationship | 2174 | 美股代码关联 | InnerCode ↔ RelatedInnerCode | `us_stock_code_rel` | 2008-03-06 至今 | 交易所/板块迁移前后 innercode 对应; **拼接跨市场连续行情必读** |

### SecuCategory 全类别口径 (LB=1177)

导出**不过滤** SecuCategory。主表实际取值:

| DM | 类别 | DM | 类别 |
|---|---|---|---|
| 74 | 普通股 | 101 | 全球存托凭证 (GDR) |
| 75 | 美国存托凭证 (ADR) | 201-208 | 其他存托凭证 (DR) |
| 55 | 优先股 | 78 | 临时证券 (Temporary) |
| 62 | ETF 基金 | | |

### 常量表 (CT_SystemConst) LB 对照

| 字段 | LB | 字段 | LB |
|---|---|---|---|
| SecuCategory | 1177 | ListedState | 1176 |
| SecuMarket | 201 | ListedSector | 207 (101 NASDAQ-GS / 102 GM / 103 CM) |
| Currency / DividendUnit / IssuePriceCurrency | 1068 | CompanyType | 2261 |
| IfInitialIssue / IfDuallisting / IfEffected | 999 (1=是 2=否) | EstablishmentDatePreci | 102 |
| InfoSource | 1968 (IVALUE=1) | CodeDefine | 2137 |
| Event / EventType (证券+公司变更) | 2130 (**需 IVALUE 区分**, 故不 JOIN, 直接用表内 EventDes/EventTypeDes) | | |
| BonusType | 2309 | DisReportType | 2306 |
| SpecFiscalYearMark | 2307 | CapEvents.EventType | 2264 |
| IssueProcess | 1722 | IssueMethod | 2253 |
| RaisingMethod | 1021 | ComplEveIssBenchmark | 2308 |

## 行情交易 (分类 159, 1 表)

| 表名 | table_id | 中文名 | 关联字段 | 导出 key | 数据范围 |
|------|---------|--------|---------|---------|---------|
| US_DailyQuote | 903 | 美股日行情 | InnerCode | `us_stock_quote_1d` | 字典声明 1990-01-02 至今 (导出不预设起点, 见下) |

字段: `TradingDay / Open / High / Low / Close / PrevClosePrice / AvgPrice / Volume /
TurnoverValue(万) / ChangeOF / ChangePCT / EPSTTM / MarketCap / ShareOST`

> - **未复权**价格，复权自建见上文第 3 条
> - `AvgPrice` = 成交额 / 成交量 (聚源口径)
> - `TurnoverValue` 单位是**万**
> - 行情表本身不带 SecuCategory / SecuMarket，需 JOIN US_SecuMain 带出

## 📊 实测落地状态 (2026-09-03 首次导入)

字典有表 ≠ 本聚源实例有数据。11 个数据集实跑结果:

| 导出 key | 数据集 | 实测行数 | 状态 |
|---|---|---|---|
| us_stock_quote_1d | us_eq_stock_quote_1d | **34,351,438** (1990-2026, 37年, 1020MB) | ✅ 已落地 |
| us_stock_dividend | us_eq_stock_dividend | 194,184 (14,461 只) | ✅ 已落地 |
| us_stock_basic | us_eq_stock_basicinfo | 116,338 (全 15 类证券) | ✅ 已落地 |
| us_stock_marking | us_eq_stock_marking | 49,216 | ✅ 已落地 |
| us_stock_secu_changes | us_eq_stock_secu_changes | 16,828 | ✅ 已落地 |
| us_stock_cap_events | us_eq_stock_cap_events | 7,909 (5,516 只, 2016-10起) | ✅ 已落地 |
| us_stock_code_rel | us_eq_stock_code_rel | 649 | ✅ 已落地 |
| us_company_info | us_eq_company_info | **0** | ❌ 实例无数据 |
| us_company_changes | us_eq_company_changes | **0** | ❌ 实例无数据 |
| us_stock_adr_ratio | us_eq_stock_adr_ratio | **0** | ❌ 实例无数据 |
| us_stock_ipo | us_eq_stock_ipo | **0** | ❌ 实例无数据 |

> 4 个 0 行数据集的 SQL 与 DATASETS 条目**保留**（导出能力就绪），raw_registry 注册也保留但已打
> `无数据`/`待补` tag + description 标注。数据回灌后直接重跑 `--only <key>` 即可，无需改代码。
> `validate_import.py --all` 会对这 4 个报「文件不存在」，属预期。

### 实测校正的两处主键 (窄键会误判真实数据为重复)

| 数据集 | 原声明 | 实测校正后 | 原因 |
|---|---|---|---|
| us_eq_stock_dividend | `innercode+bonustype+exrightdate` (误报 1,040 重复) | + `dirdecipubldate`+`dividendps`+`dividendpayabledate` (0 重复) | 同一除息日可有**多笔派息** (常规+特别股息 / 分期派发)。例: JOYY 2020-12-10 有 0.310 与 0.200 两笔 |
| us_eq_stock_cap_events | `innercode+eventcode+exdividate` (误报 31 重复) | + `pubdate`+`eventtype` (0 重复) | 同一事件可有**多次公告修订** (除权日与调整因子相同, pubdate 不同)。消费时取最新 pubdate |

### 其他实测发现

1. **行情原缺失 2019-2025 共 7 年已补齐** —— 本次重导后 1990-2026 连续无缺口。
2. **1960-1989 逐年 0 行** —— 以 year_start=1960 扫描确认聚源库内美股行情实际始于 1990（空文件已清理）。
3. **分红派息币种非恒为美元** —— 美元 124,045 / 加拿大元 18,544 / 日元 13,015，跨币种统计前必须按 `dividendunit` 换算或过滤。
4. **cap_events 复杂事件字段全空** —— `complexevents*` / `compeveo*` / `compeves*` 共 12 列在本实例无数据；`adjustmentfactor` 覆盖 96%。
5. **basicinfo `listeddate` 仅 17.3% 覆盖** —— OTC 与历史证券大量缺上市日，`validate_import.py` 会报空值率 82.7% 告警，属已知数据特性非导入缺陷。
6. **secucode 重复 2,928 行**（全类别口径下比旧口径 1,848 行更多）—— 再次印证 innercode 主键的必要性。

## 全量口径 (无主观日期截断)

所有 11 个数据集导出的都是**库里有多少拉多少**，不做任何人为时间裁剪:

- **10 个 snapshot 表** — SQL 中**零 WHERE 子句**, 一次全表导出 (类别/市场/日期均不过滤)。
- **1 个 by_year 表** (`us_stock_quote_1d`) — 唯一日期条件是分年切片 `EXTRACT(YEAR FROM q.TradingDay) = :year`,
  年份区间 `[1960, 当前年+1]`, 空年份跳过不中断。

> ⚠️ **历史坑 (2026-09-03 修复)**: `gild_export.py` 有个 A 股导向的全局默认 `YEAR_START = 1990`,
> 且调用点写作 `ys = max(args.year_start, ds.year_start)` —— 这让 1990 成了**所有** by_year 数据集
> 无法突破的硬下界, 数据集自己声明的更早起点会被静默抬高。美股行情因此被截断在 1990。
>
> 修复: dataset 声明的 `year_start` 在用户未显式传 `--year-start` 时优先生效 (显式传参仍取 max,
> 保留主动收窄的意图)。`us_stock_quote_1d` 显式声明 `year_start = 1960`。
> 回归验证: 全库 66 个 by_year 数据集中仅此一个起点变化 (1990 → 1960), 其余 65 个不变。
>
> 1960 的依据是**实测**而非字典声明: 旧缓存 `us_eq_stock_quote_1d/` 下存有 1960-1989 逐年空 parquet,
> 证明当年以 `--year-start 1960` 探测过且普通股口径下无数据; 全类别口径下若 1990 前存在
> 优先股/ADR 行情, 从 1960 起扫才不会漏。

## 融资分红 (分类 160, 2 表全对接)

| 表名 | table_id | 中文名 | 关联字段 | 导出 key | 数据范围 |
|------|---------|--------|---------|---------|---------|
| US_Dividend | 2994 | 美股分红 | InnerCode | `us_stock_dividend` | 2015-03-26 至今 |
| US_IPOIssue | 2839 | 美股IPO发行与上市 | InnerCode | `us_stock_ipo` | 2006-07-11 至今 |

### US_Dividend 语义陷阱

`BonusType` (LB=2309): 80-特殊支付 / 490-股票股利(同一证券) / 680-正常现金股利 / 690-有选择权的股利。

> **`DividendPS` 的含义随 BonusType 切换**:
> - `BonusType = 490` → 每 **100 股** 证券的**送股股数**
> - 其余类型 → 每 **1 股** 的**现金股息**
>
> 直接对 DividendPS 求和计算股息率会把送股混进现金分红，必须先按 BonusType 分流。
> 派息币种 `DividendUnit` 非恒为美元 (1000=美元 / 1001=美分)，跨币种需换算。

## 公司行为 (分类 4065, 1 表)

| 表名 | table_id | 中文名 | 关联字段 | 导出 key | 数据范围 |
|------|---------|--------|---------|---------|---------|
| US_CapEvents | 2995 | 美股资本事件 | InnerCode | `us_stock_cap_events` | 2016-10-27 至今 |

`EventType` (LB=2264): 100-送红股 / 150-股票拆分或反向拆分。

关键字段: `ExDiviDate` (除权除息日) / `SharechangeRatioX` : `SharechangeRatioY` (股份变动比例 X:Y) /
**`AdjustmentFactor`** (聚源给出的调整因子) / `ExRightLastDayPrice` (除权前一日收盘价) / `ExRightsPrice` (除权价格)。

> **复杂事件**: 同一公司同日发生 ≥2 个资本事件时，`ComplexEventsComp` 记录组成数，
> 明细展开在 `ComplexEventsCategoryF/S` + `CompEveO*/CompEveS*` 系列列，
> 计算复权时不能只看 `SharechangeRatioX/Y` 主字段。
> **相关证券**: `RelatedAInnerCode / B / C` 指向分拆或换股涉及的其他证券。

## 未对接板块 (后续按需)

| 分类 ID | 板块 | 代表表 | 备注 |
|---|---|---|---|
| 158 | 美股财务数据 | US_BalanceSheet / US_IncomeStatement / US_CashFlow / 财务衍生 / 估值日指标 | 三大表 + TTM 衍生 + 主营构成 + 估值 (PE/PB/PS/PCF/股息率) |
| 555 | 美股行业板块 | 概念板块划分 / FactSet + SIC 行业分类 | 中概股与明星股概念归属 |
| 556 | 美股股东股本 | 股本结构变动 / 股东名单 | 总股本、自由流通股本、股东持股明细 |
| 557 | 美股盈利预测 | 盈利预测统计 / 目标价 / 评级 | 境外分析师一致预期 |
| 4065 | 美股并购重组 | US_MergerAcquisition / US_MergersAcquiProce / US_MergersAcquiAlt | 与 US_CapEvents 同组, 未对接 |
| 161 / 162 / 558 | 公告资讯 / 人力资源 / 公司会议 | US_NotTextAnnouncement / US_AnnClassifi 等 | 文本类, 体量大 |

## 导出与本地路径

| 导出 key | 本地缓存路径 | 类型 | 增量水位列 |
|---|---|---|---|
| us_stock_basic | `.data/raw/gild/us_eq_stock_basicinfo/all.parquet` | snapshot | sm.UpdateTime |
| us_company_info | `.data/raw/gild/us_eq_company_info/all.parquet` | snapshot | ci.UpdateTime |
| us_stock_marking | `.data/raw/gild/us_eq_stock_marking/all.parquet` | snapshot | mk.UpdateTime |
| us_stock_adr_ratio | `.data/raw/gild/us_eq_stock_adr_ratio/all.parquet` | snapshot | ar.UpdateTime |
| us_stock_secu_changes | `.data/raw/gild/us_eq_stock_secu_changes/all.parquet` | snapshot | sc.UpdateTime |
| us_company_changes | `.data/raw/gild/us_eq_company_changes/all.parquet` | snapshot | cc.UpdateTime |
| us_stock_code_rel | `.data/raw/gild/us_eq_stock_code_rel/all.parquet` | snapshot | cr.UpdateTime |
| us_stock_quote_1d | `.data/raw/gild/us_eq_stock_quote_1d/{year}.parquet` | by_year | q.TradingDay |
| us_stock_dividend | `.data/raw/gild/us_eq_stock_dividend/all.parquet` | snapshot | dv.UpdateTime |
| us_stock_ipo | `.data/raw/gild/us_eq_stock_ipo/all.parquet` | snapshot | ip.UpdateTime |
| us_stock_cap_events | `.data/raw/gild/us_eq_stock_cap_events/all.parquet` | snapshot | ce.UpdateTime |

全部 11 个数据集已注册进状态库 `raw_registry` (前缀 `gild_us_eq_*`)。

## 变更记录

| 日期 | 变更 |
|---|---|
| 2026-09-03 | 建档。基本资料 7 表 + 行情交易 1 表 + 融资分红 2 表 + 公司行为 1 表全量对接; `us_stock_basic` 去掉 SecuCategory 过滤改全类别并补 ChiSpelling/ListedSector 解码/时间戳; `us_stock_quote_1d` 去掉 SecuCategory=74 过滤改全类别并补 innercode/secucategory/avgprice/changeof/epsttm/shareost 六列 (**口径变更, 需全量重导**) |
| 2026-09-03 | 修复全局 `YEAR_START=1990` 对 by_year 起点的硬下界效应 (引擎语义: 用户未传 `--year-start` 时以 dataset 声明为准); `us_stock_quote_1d` 显式声明 `year_start=1960`, 行情不再被截断在 1990 |
| 2026-09-03 | 首次导入落地: 7/11 数据集有数据 (行情 3435 万行补齐 2019-2025 缺口), 4 个实例无数据; 校正 dividend / cap_events 两处窄主键; 补 5 个新数据集 raw README + FIELD_INDEX |
