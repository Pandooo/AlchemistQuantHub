---
matrix_schema:
  ann_date_col: tradingday
  biz_date_col: tradingday
  symbol_col: secucode
  form: OTV
  field_roles:
    ann_date: tradingday
    biz_date: tradingday
    symbol: secucode
---

# us_eq_stock_quote_1d — 美股个股日行情

> 导航: [[raw/gild/README|← 聚源]] · [[raw/gild/FIELD_INDEX|字段索引]]

美股普通股 (SecuCategory=74) 日度 OHLCV 行情, 跨 NYSE/NASDAQ/AMEX 等多交易所。来源 `US_DailyQuote` JOIN `US_SecuMain`。不含 ADR。

## 1. 数据来源

| 项 | 值 |
|---|---|
| 数据库 | 聚源 JYDB |
| 主表 | `US_DailyQuote` (table_id=903) + `US_SecuMain` (table_id=896) |
| 导出脚本 | gild_export.py (key=us_stock_quote_1d) |

## 2. 覆盖范围

| 维度 | 范围 |
|---|---|
| 市场 | NYSE (78) / NASDAQ (77) / AMEX (76) / NYSE Arca (360) / OTC (460) / Cboe BZX (500) |
| 时间 | 1990-2018 连续 + 2026 部分 (**2019-2025 共 7 年缺失**) |
| 频率 | 日频 (美股交易日) |

## 3. 数据组织形式

**OTV** — 个股 (secucode x secumarket) × 交易日 × OHLCV 多变量。业务主键必须含 secumarket (同代码跨交易所重码)。

## 4. 主键与唯一性

业务主键: `(secucode, secumarket, tradingday)` — 必须含 secumarket (同 secucode 跨交易所重码)。

## 5. 注意事项

1. **2019-2025 共 7 年完整缺失**, 物理文件不存在 (非空占位), 长窗口回测受限
2. `turnovervalue` 历史 (1990-2018) 100% NULL, 2026 已恢复 99.997%
3. 同代码跨交易所重码常见 (如 AMR), 任何 groupby/merge 必须含 secumarket
4. 仅普通股 (SecuCategory=74), 不含 ADR (75) — 中概互联 (BABA/JD 等) 不在本目录
5. 列名为连写小写 (`secucode`/`tradingday`), 与 A 股下划线风格不同
6. 无复权信息, OHLCV 为原始价 (美股拆股需另接 `US_AdjustingFactor`)

## 6. 数据量速览

| 指标 | 值 |
|---|---|
| 2018 年行数 | 1,129,139 |
| 列数 | 12 |
| 2018 年个股数 | 4,787 |

## 字段定义

字段表展示 **本地实际导出列** (12 列, 全部来自 SQL 直接落). `US_DailyQuote` 官方共 18 列, 未导出 6 列在末节"未导出字段"列出; `US_SecuMain` 仅取 2 列 (SecuCode / SecuMarket) 作为关联展开列, 其他 16 列未导出.

### 本地导出列

| 列名(官方) | 列名(本地) | 类型 | 可空 | 中文名 | 备注 | 是否导出 |
|---|---|---|---|---|---|---|
| `US_SecuMain.SecuCode` | `secucode` | varchar2(15) → object | 否 (业务主键) | 证券代码 | 取自 US_SecuMain. SQL 限 `SecuCategory = 74` (普通股). 与 secumarket 联合唯一. 同 SecuCode 跨交易所重码常见 (例: AMR 同存在 NASDAQ 与 NYSE). 官方覆盖率 100%. | 是 |
| `US_SecuMain.SecuMarket` | `secumarket` | number(10) → int64 | 否 (业务主键) | 证券市场 | [注2 - US_SecuMain] 关联 `CT_SystemConst` (LB=201). 实测本数据集取值: 76=美国证券交易所(AMEX), 77=纳斯达克(NASDAQ), 78=纽约证券交易所(NYSE), 360=NYSE Arca, 460=美国 OTC (OTCBB/OtherOTC), 480=IEX, 500=Cboe BZX. 官方完整枚举覆盖境外交易所 29+ 种. 官方覆盖率 100%. | 是 |
| `US_DailyQuote.TradingDay` | `tradingday` | date → datetime64[us] | 否 (业务主键) | 交易日期 | 美股交易日历, 与 A 股不同 (Memorial Day / Thanksgiving / 7-4 等美式假期休市). 官方覆盖率 100%. | 是 |
| `US_DailyQuote.Open` | `open` | number(14,4) → float64 | 是 | 开盘价 | 官方覆盖率 99.0%. | 是 |
| `US_DailyQuote.High` | `high` | number(14,4) → float64 | 是 | 最高价 | 官方覆盖率 100%. | 是 |
| `US_DailyQuote.Low` | `low` | number(14,4) → float64 | 是 | 最低价 | 官方覆盖率 100%. | 是 |
| `US_DailyQuote.Close` | `close` | number(14,4) → float64 | 是 | 收盘价 | 官方覆盖率 100%. | 是 |
| `US_DailyQuote.PrevClosePrice` | `prevcloseprice` | number(14,4) → float64 | 是 | 昨收盘 | 官方覆盖率 99.95%. 实测 2018 非空 99.97%, 2026 非空 99.96%. | 是 |
| `US_DailyQuote.Volume` | `volume` | number(19,2) → float64 | 是 | 成交量 | 官方覆盖率 99.87%. 美股 volume 单位为"股", 与 A 股一致. | 是 |
| `US_DailyQuote.TurnoverValue` | `turnovervalue` | number(19,4) → float64 | 是 | 成交额(万) | [中文名带"(万)"] 官方覆盖率 22.46%. **实测本地 1990-2018 年度文件 100% NULL** (与官方字典声称的 22.46% 严重背离); **2026 增量非空率 99.997%** — 即新增量正常回灌, 历史数据存在丢失. 单位按官方为"万" (美元), 消费方使用前需自行确认. | 是 |
| `US_DailyQuote.ChangePCT` | `changepct` | number(14,2) → float64 | 是 | 涨跌幅(%) | 官方覆盖率 99.95%. 单位为百分点 (例: 1.5 = +1.5%, 不是 0.015). 实测 2018 非空 99.97%, 2026 非空 99.96%. | 是 |
| `US_DailyQuote.MarketCap` | `marketcap` | number(18,4) → float64 | 是 | 总市值 | 官方覆盖率 59.63%. 实测 2018 非空 76.18% (集中在 AMEX/OTC 缺失更多), 2026 非空 99.96%. 单位按官方为美元, 与中文名"总市值"对齐. | 是 |

### 关联键 (SQL 内部使用, 不导出)

| 字段 | 中文名 | 备注 |
|---|---|---|
| `US_DailyQuote.InnerCode` ↔ `US_SecuMain.InnerCode` | 证券内部代码 | [注1 - US_DailyQuote] 与 US_SecuMain.InnerCode 关联以获取证券代码/简称/市场. number(10), 不可空, 官方覆盖率 100%. |
| `US_SecuMain.SecuCategory = 74` | 证券类别 | [注1 - US_SecuMain] 限定普通股. 完整枚举见备注汇总. |

### 未导出字段 (官方有但本地未落)

#### US_DailyQuote (官方 18 列, 未导出 6 列)

| 列名(官方) | 类型 | 中文名 | 不导出原因 |
|---|---|---|---|
| `ID` | number(19) | ID | 物理主键, 业务用 (secucode, secumarket, tradingday) 替代 |
| `InnerCode` | number(10) | 证券内部代码 | 关联键, 已展开为 secucode / secumarket |
| `AvgPrice` | number(14,4) | 均价 | [注2] 算法 `成交额/成交量`, 可由消费方实时算 (官方覆盖率仅 21.28%) |
| `ChangeOF` | number(14,2) | 日涨跌 | 绝对涨跌额 (官方覆盖率 99.89%), 可由 close - prev_close 实时算 |
| `EPSTTM` | number(11,4) | EPS(TTM) | 滚动 EPS, 官方覆盖率 52.63%, 属基本面/估值范畴, 应走独立基本面表 |
| `ShareOST` | number(19,2) | 总股本 | 官方覆盖率 59.63%, 属基本面 (与 marketcap 联动), 应走独立股本表 |
| `UpdateTime` | date | 更新时间 | 源表元数据, 增量管线另有 since_col 机制 |
| `JSID` | number(19) | JSID | 源表元数据 |

#### US_SecuMain (官方 18 列, 仅取 2 列做关联展开)

| 列名(官方) | 类型 | 中文名 | 不导出原因 |
|---|---|---|---|
| `ID` | number(19) | ID | 物理主键 |
| `InnerCode` | number(10) | 证券内部代码 | 关联键 |
| `CompanyCode` | number(10) | 公司代码 | 主表基础信息, 已在 `us_eq_stock_basicinfo` 落 |
| `ChiName` / `EngName` / `SecuAbbr` / `ChiSpelling` | varchar2 | 中/英文名 / 简称 / 拼音 | 主表基础信息, 已在 `us_eq_stock_basicinfo` 落 |
| `SecuCategory` | number(10) | 证券类别 | SQL 内做过滤 = 74, 不需要落 |
| `ListedSector` / `ListedDate` / `ListedState` / `DelistingDate` | number/date | 上市板块/上市日/状态/退市日 | 主表基础信息, 已在 `us_eq_stock_basicinfo` 落 |
| `ISIN` | varchar2(100) | ISIN 代码 | 主表基础信息, 已在 `us_eq_stock_basicinfo` 落 |
| `InsertTime` / `UpdateTime` / `JSID` | date / number | 元数据 | 源表元数据 |

> `US_SecuMain` 的完整基础信息见同级 `us_eq_stock_basicinfo/` 目录, 本目录只展开行情查询必需的 SecuCode + SecuMarket 两列.

## 备注汇总

来源: 官方字典 `remark_no = 注N` 字段, 完整文本.

### US_DailyQuote

- **[注1]** `InnerCode` 证券内部代码: 与"美股证券主表(US_SecuMain)"表的"证券内部代码(InnerCode)字段"关联, 得到相关的交易代码、简称等.
- **[注2]** `AvgPrice` 均价: 算法 `均价 = 成交额 / 成交量`. (本地未导出此列, 消费方按需现算; 注意 turnovervalue 单位为"万".)

### US_SecuMain

- **[注1]** `SecuCategory` 证券类别: 与 `CT_SystemConst` 表 DM 字段关联 (LB=1177). 完整枚举: 55-优先股, 62-ETF 基金, **74-普通股**, 75-美国存托凭证(ADR), 78-临时证券(Temporary), 101-全球存托凭证(GDR), 201-其他存托凭证(DR), 202-无投票权存托凭证(NVDR), 203-具有权益特征的证券(Preferred Equity), 204-权利(Right), 205-结构性产品, 206-单位证券(Unit), 207-权证(Warrant), 208-外国证券(Alien/Foreign). 本数据集 SQL 硬限 = 74.
- **[注2]** `SecuMarket` 证券市场: 与 `CT_SystemConst` 表 DM 字段关联 (LB=201). 本数据集相关取值: 49-澳大利亚, 55-巴西圣保罗, 57-马来西亚吉隆坡, 65-印度尼西亚, 66-泰国, 67-韩国首尔, 68-东京, 69-新加坡, 70-台湾, **76-美国证券交易所(AMEX), 77-美国纳斯达克(NASDAQ), 78-纽约证券交易所(NYSE)**, 80-加拿大多伦多, 86-法国巴黎, 87-德国法兰克福, 94-瑞士, 96-约翰内斯堡, 114-德国证券交易所, 190-韩国科斯达克, 210-印度国家证券交易所, 280-菲律宾, 290-印度孟买, 320-俄罗斯莫斯科, **360-NYSE Arca, 370-BATS, 460-美国 OTC (OTCBB/OtherOTC), 480-IEX, 500-Cboe BZX US Equities Exchange**, 620-胡志明. 本数据集实测出现: 76/77/78/360/460/500 (含 480 在更近期年份).
- **[注3]** `ListedSector` 上市板块: 与 `CT_SystemConst` 表 DM 字段关联 (LB=207). 取值: 101-纳斯达克全球精选市场(NASDAQ-GS), 102-纳斯达克全球市场(NASDAQ-GM), 103-纳斯达克资本市场(NASDAQ-CM). (本表未导出, 见 `us_eq_stock_basicinfo`.)
- **[注4]** `ListedState` 上市状态: 与 `CT_SystemConst` 表 DM 字段关联 (LB=1176). 取值: 1-上市, 2-预上市, 4-上市失败, 5-终止, 9-其他. (本表未导出, 见 `us_eq_stock_basicinfo`.)
