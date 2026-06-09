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

# hk_eq_stock_quote_1d — 港股个股日行情

> 导航: [[raw/gild/README|← 聚源]] · [[raw/gild/FIELD_INDEX|字段索引]]

港股主板 + 创业板个股日度 OHLCV + 涨跌幅行情, 来源 `QT_HKDailyQuote` JOIN `HK_SecuMain`。价格无复权, 后复权需 join `hk_eq_stock_adj_factor`。SQL 不限 SecuCategory, 含全类别证券。

## 1. 数据来源

| 项 | 值 |
|---|---|
| 数据库 | 聚源 JYDB |
| 主表 | `QT_HKDailyQuote` (table_id=714) + `HK_SecuMain` (table_id=718) |
| 导出脚本 | gild_export.py (key=hk_stock_quote_1d) |

## 2. 覆盖范围

| 维度 | 范围 |
|---|---|
| 市场 | 港交所全市场 (普通股/衍生权证/ETF/房托等, 不限 SecuCategory) |
| 时间 | 1990 至今, 按年分区 (源表声明 1980 起) |
| 频率 | 日频 (交易日) |

## 3. 数据组织形式

**OTV** — 港股个股 × 交易日 × OHLCV/涨跌多变量宽表。

## 4. 主键与唯一性

业务主键: `(secucode, tradingday)` — 实测无重复。

## 5. 注意事项

1. 不含复权因子, 后复权需独立 join `hk_eq_stock_adj_factor`
2. 混杂多种 SecuCategory (衍生品/ETF/牛熊证等), 普通股研究须先过滤
3. 币种 (`CurrencyUnitCode`) 未导出, 默认按 HKD 处理, 双柜台人民币股无法区分
4. 停牌标识 (`Mark`) 未导出, 无法直接判定停牌状态
5. 港交所无开/高/低时用 close 填充, 可能出现 `high < close` 反常
6. `turnovervolume` dtype 跨年不一致 (float64/int64), 合并时需统一

## 6. 数据量速览

| 指标 | 值 |
|---|---|
| 2024 年行数 | 3,340,801 |
| 列数 | 12 |
| 2024 年证券数 | 45,007 |

## 字段定义

字段表展示 **本地实际导出列** (12 列: 2 列从 `HK_SecuMain` 取 + 10 列从 `QT_HKDailyQuote` 取). `QT_HKDailyQuote` 官方共 **33 列**, 未导出列 (21 列, 含币种 / 标识 / 派生指标 / 元数据) 在末节"未导出字段"列出.

### 本地导出列

| 列名(官方) | 列名(本地) | 类型 | 可空 | 中文名 | 备注 | 是否导出 |
|---|---|---|---|---|---|---|
| `HK_SecuMain.SecuCode` | `secucode` | varchar2(10) → object | 否 (业务主键) | 证券代码 | 取自 HK_SecuMain, 通过 `q.InnerCode = sm.InnerCode` join. 港股代码 5 位数字字符串 (如 `00700` = 腾讯), 包含主板 / 创业板 / 衍生品 / ETF / 房托 / 优先股. SQL 不限 SecuCategory, 需要纯普通股请在消费侧用 `hk_eq_stock_basicinfo.secucategory=1` 过滤. | 是 |
| `HK_SecuMain.SecuAbbr` | `secuabbr` | varchar2(20) → object | 是 | 证券简称 | 取自 HK_SecuMain. 中文简称 (如 `腾讯控股`). | 是 |
| `QT_HKDailyQuote.TradingDay` | `tradingday` | date → datetime64[us] | 否 (业务主键) | 日期 | 交易日, 官方覆盖率 100%. | 是 |
| `QT_HKDailyQuote.PrevClosePrice` | `prevcloseprice` | number(19,4) → float64 | 是 | 昨收盘(港币元) | [注2] 港交所未提供昨收盘且非停牌时, 新股上市以发行价填充, 介绍上市以开盘价填充, 分红/送股/拆股由港交所提供除权后昨收, 实物分配/红利认股证/配股等少数场景由聚源查公告人工填充. 官方覆盖率 98.39%. | 是 |
| `QT_HKDailyQuote.OpenPrice` | `openprice` | number(19,4) → float64 | 是 | 开盘价(港币元) | [注3] 港交所未提供开盘价且非停牌 (正常无成交) 时, 用当天收盘价填充. 官方覆盖率 91.22%. | 是 |
| `QT_HKDailyQuote.HighPrice` | `highprice` | number(19,4) → float64 | 是 | 最高价(港币元) | [注4] 港交所未提供且非停牌 (无成交) 时, 用当天收盘价填充. 因价格生成规则, 可能存在 `highprice < closeprice` / `highprice < openprice`, OHLC 关系校验需放宽. 官方覆盖率 91.46%. | 是 |
| `QT_HKDailyQuote.LowPrice` | `lowprice` | number(19,4) → float64 | 是 | 最低价(港币元) | [注5] 港交所未提供且非停牌 (无成交) 时, 用当天收盘价填充. 因价格生成规则, 可能存在 `lowprice > closeprice` / `lowprice > openprice`, OHLC 关系校验需放宽. 官方覆盖率 91.46%. | 是 |
| `QT_HKDailyQuote.ClosePrice` | `closeprice` | number(19,4) → float64 | 是 | 收盘价(港币元) | 官方覆盖率 98.62%, 港股行情核心字段. | 是 |
| `QT_HKDailyQuote.TurnoverVolume` | `turnovervolume` | number(18,0) → float64 (历史年) / int64 (近年) | 是 | 成交量(股) | 单位为股 (港股本身的"股", 不同于"手"). 注意: 历史年份 (实测 2010) 落 float64, 近年 (2024) 落 int64, 跨年合并需统一 dtype. 官方覆盖率 93.56%. | 是 |
| `QT_HKDailyQuote.TurnoverValue` | `turnovervalue` | number(19,4) → float64 | 是 | 成交金额(港币元) | 官方覆盖率 92.65%. | 是 |
| `QT_HKDailyQuote.Change` | `change` | float → float64 | 是 | 涨跌(港币元) | 当日收盘相对昨收的绝对变化. 官方覆盖率 95.78%. | 是 |
| `QT_HKDailyQuote.ChangePCT` | `changepct` | float → float64 | 是 | 涨跌幅(%) | 当日收盘相对昨收的百分比变化 (单位 %). 无昨收时无法计算, 实测 2024 空值率约 15.3%. 官方覆盖率 90.55%. | 是 |

### 关联键 (SQL 内部使用, 不导出)

| 字段 | 中文名 | 备注 |
|---|---|---|
| `QT_HKDailyQuote.InnerCode` ↔ `HK_SecuMain.InnerCode` | 证券内部编码 | [注1 - QT_HKDailyQuote] 与 HK_SecuMain.InnerCode 关联以获取证券代码、简称等. number(10), 不可空, 官方覆盖率 100%. |

### 未导出字段 (官方有但本地未落)

`QT_HKDailyQuote` 官方共 33 列, 本地仅导出 10 列 (含 3 列业务主键 + 7 列数值指标). 其余 23 列未导出 (其中 InnerCode 用于关联):

| 列名(官方) | 类型 | 中文名 | 不导出原因 |
|---|---|---|---|
| `ID` | number(19) | ID | 物理主键, 业务用 (secucode, tradingday) 替代 |
| `InnerCode` | number(10) | 证券内部编码 | SQL 关联键, 不直接业务消费 |
| `Lot` | number(10) | 交易单位(股/手) | 港股每手股数 (varies by stock), 量化场景通常按金额下单不依赖此列; 需要时另接 `hk_eq_stock_basicinfo` |
| `Currency` | varchar2(20) | 货币 | 货币文本描述, 与 CurrencyUnitCode 冗余 |
| `CurrencyUnitCode` | number(10) | 货币单位代码 | [注6] 关联 CT_SystemConst LB=1068, 1000=美元/1100=港元/1420=人民币元. 未导出意味着本数据集**默认全部视为 HKD**, 双柜台人民币股等非 HKD 品种无法区分, 严格量化需补抽此列 |
| `Mark` | number(10) | 标识 | [注7] 1=正常交易/2=全天停牌/3=恢复交易/4=非全天停牌/6=港交所披露空值/7=临时代码行情/8=其他. 未导出意味着**无法直接判定停牌状态**, 需要时补抽或另接停复牌表 |
| `NExPrevClosePrice` | number(18,4) | 未除权昨收盘价(元) | 派生列, 官方覆盖率 90.56%, 当前未使用 |
| `XGRQ` | date | 更新时间 | 源表元数据, 增量管线另有 since_col 机制 |
| `JSID` | number(19) | JSID | 源表元数据 |
| `PERatio` | number(18,4) | 市盈率 | 派生估值指标, 官方覆盖率仅 5.37%, 估值口径走独立 `hk_eq_stock_valuation_1d` (QT_HKDailyQuoteIndex) |
| `DividendYield` | number(9,5) | 息率 | 派生股息指标, 覆盖率 7.08%, 估值口径走独立表 |
| `BidVolume` | number(19,4) | 买入成交 | 盘口派生, 覆盖率 24.8%, 项目内不复用盘口数据 |
| `AskVolume` | number(19,4) | 卖出成交 | 盘口派生, 覆盖率 25.73% |
| `BidPrice` | number(19,4) | 买入价 | 盘口派生, 覆盖率 27.54% |
| `AskPrice` | number(19,4) | 卖出价 | 盘口派生, 覆盖率 28.72% |
| `SMA10` | number(19,4) | SMA10 | 技术指标 10 日简单均价, 覆盖率 9.75%. 不复用 — 量化端通常自算 |
| `SMA20` | number(19,4) | SMA20 | 技术指标 20 日, 覆盖率 8.61% |
| `SMA50` | number(19,4) | SMA50 | 技术指标 50 日, 覆盖率 4.69% |
| `SMA250` | number(19,4) | SMA250 | 技术指标 250 日, 覆盖率 0.0% (官方实际几乎无值) |
| `AnnualHigh` | number(19,4) | 年最高价 | 派生年高, 覆盖率 5.9%, 量化端可自算 |
| `AnnualLow` | number(19,4) | 年最低价 | 派生年低, 覆盖率 5.89% |
| `MonthHigh` | number(19,4) | 月最高价 | 派生月高, 覆盖率 9.72% |
| `MonthLow` | number(19,4) | 月最低价 | 派生月低, 覆盖率 8.78% |

> 复权相关字段 (`HK_AdjustingFactor.RatioAdjustingFactor` 等) 在独立目录 `.data/raw/gild/hk_eq_stock_adj_factor/` 落地 (export key=`hk_adj_factor`), 不进入本数据集. 港股复权 merge 当前**尚未在本目录注入 `adj_factor` 列** (与 A 股 `cn_eq_stock_quote_1d` 不同), 后复权需要消费侧手动 join.

## 备注汇总

来源: 官方字典 `remark_no = 注N` 字段, 完整文本.

### QT_HKDailyQuote

- **[注1]** `InnerCode` 证券内部编码: 与"港股证券主表 (HK_SecuMain)"中的"证券内部编码 (InnerCode)"关联, 得到证券的交易代码、简称等.
- **[注2]** `PrevClosePrice` 昨收盘(元): 当交易所行情源在没有提供昨收盘价, 并且当天非停牌, 会分几种情况处理, 以补充昨收维持涨跌幅和涨跌的计算. 其中, 新股上市正常不会提供昨收盘价, 这时会以发行价做填充, 如果是介绍上市等没有明确发行价的情况, 为了最大限度接近真实价值, 以开盘价填充昨收盘价. 分红、送红股、拆股并股等情况港交所会提供除权后的昨收盘, 其余情况像涉及实物分配、红利认股证、配股的部分情况, 港交所数据源不提供昨收盘价, 这部分数据会通过查阅公告等方式, 确定一个较为合适的昨收盘价格.
- **[注3]** `OpenPrice` 开盘价(元): 当交易所行情源在没有提供开盘价, 并且当天非停牌, 正常是没有成交的情况下, 会用当天收盘价进行填充.
- **[注4]** `HighPrice` 最高价(元): 当交易所行情源在没有提供最高价, 并且当天非停牌, 正常是没有成交的情况下, 会用当天收盘价进行填充. 因交易所的价格生成规则, 会有存在最高价 < 收盘价的情况, 会有存在最高价 < 开盘价的情况.
- **[注5]** `LowPrice` 最低价(元): 当交易所行情源在没有提供最低价, 并且当天非停牌, 正常是没有成交的情况下, 会用当天收盘价进行填充. 因交易所的价格生成规则, 会有存在最低价 > 收盘价的情况, 会有存在最低价 > 开盘价的情况.
- **[注6]** `CurrencyUnitCode` 货币单位代码: 与 `CT_SystemConst` 表中的 DM 字段关联, 令 LB=1068, 得到货币单位代码的具体描述: 1000-美元, 1100-港元, 1420-人民币元.
- **[注7]** `Mark` 标识: 固定以下常量: 1-正常交易, 2-全天停牌, 3-恢复交易, 4-非全天停牌, 6-港交所披露空值, 7-临时代码行情, 8-其他.
