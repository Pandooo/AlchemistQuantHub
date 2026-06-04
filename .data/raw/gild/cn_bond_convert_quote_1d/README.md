---
matrix_schema:
  ann_date_col: trading_day
  biz_date_col: trading_day
  symbol_col: bond_code
  form: OTV
  field_roles:
    ann_date: trading_day
    biz_date: trading_day
    symbol: bond_code
---

# cn_bond_convert_quote_1d — 沪深可转债日度行情

> 导航: [[raw/gild/README|← 聚源]] · [[raw/gild/FIELD_INDEX|字段索引]]

沪深交易所全部可转债 (含可交债) 日度行情: OHLC + 成交 + 转股价/正股价/转股溢价率/转换价值/应计利息/剩余期限。

## 1. 数据来源

| 项 | 值 |
|---|---|
| 数据库 | 聚源 JYDB |
| 主表 | `Bond_ConBDExchangeQuote` (table_id=762) + `Bond_Code` (table_id=802) |
| 导出脚本 | gild_export.py (key=bond_convert_quote_1d) |

## 2. 覆盖范围

| 维度 | 范围 |
|---|---|
| 市场 | 沪深交易所 (常规可转债 + 分离交易可转债 + 可交换公司债) |
| 时间 | 1993-02-10 ~ 至今, 按年分区 |
| 频率 | 日频 (交易日) |

## 3. 数据组织形式

**OTV** — 可转债 (bond_code) × 交易日 × 21 列指标。每行 = 一只可转债在一个交易日的完整行情快照。

## 4. 主键与唯一性

业务主键: `(bond_code, trading_day)` — 沪深转债代码互不重复, 无需含 exchange。

## 5. 注意事项

1. 常规可转债为全价交易; 分离交易可转债/可交债在特定日期后改净价 — 详见官方口径切换规则
2. `turnover_deals` 沪市历史普遍 NULL (2024 SH 全部 NaN, SZ 有值)
3. 可交债 (`bond_nature=4`) 的 `stock_price` 是标的股 (非发行人股), 与可转债语义不同
4. 久期/凸度系列已废弃未导出, 如需自行计算或参考 `cn_bond_ib_deriv_1d`
5. `incr.parquet` 与年度分片可能重叠, 跨年度全量读取只读 `{year}.parquet`

## 6. 数据量速览

| 指标 | 值 |
|---|---|
| 全量行数 | 819,792 (年度合计) |
| 列数 | 21 |
| 全量大小 | ~57 MB |

## 字段定义

### A. 本地导出字段映射 (21 列)

| 列名 (本地) | 列名 (官方) | 类型 | 可空 | 中文名 | 备注 | 是否导出 |
|---|---|---|---|---|---|---|
| `bond_code` | `Bond_Code.SecuCode` | varchar2(10) | True | 转债代码 | 沪深交易代码 (6 位数字, 如 `113050`、`128097`); 来自 `Bond_Code` JOIN | ✓ |
| `bond_abbr` | `Bond_Code.SecuAbbr` | varchar2(100) | True | 转债简称 | 例: `南航转债`、`宝安转券` | ✓ |
| `exchange` | `Bond_Code.SecuMarket` | number(10) | True | 交易所标识 | SQL CASE 转码: 83→`SH` (上交所), 90→`SZ` (深交所); 本地分布 ≈ SH 43% / SZ 57% | ✓ (派生) |
| `trading_day` | `Bond_ConBDExchangeQuote.TradingDay` | date | False | 交易日期 | 本地 dtype = `datetime64[us]` | ✓ |
| `bond_nature` | `Bond_ConBDExchangeQuote.BondNature` | number(10) | True | 债券类型 | 1-常规可转债 / 2-分离交易可转债 / 3-本息分离交易债 / 4-可交换公司债; 详见枚举注释 | ✓ |
| `prev_close_price` | `Bond_ConBDExchangeQuote.PrevClosePrice` | number(19,4) | True | 昨收盘(元) | 面值 100 | ✓ |
| `open_price` | `Bond_ConBDExchangeQuote.OpenPrice` | number(19,4) | True | 开盘价(元) | — | ✓ |
| `high_price` | `Bond_ConBDExchangeQuote.HighPrice` | number(19,4) | True | 最高价(元) | — | ✓ |
| `low_price` | `Bond_ConBDExchangeQuote.LowPrice` | number(19,4) | True | 最低价(元) | — | ✓ |
| `close_price` | `Bond_ConBDExchangeQuote.ClosePrice` | number(19,4) | True | 收盘价(元) | 常规可转债为全价; 分离交易可转债 / 可交债在指定日期前为全价, 之后为净价 (详见数据说明 §3) | ✓ |
| `change_pct` | `Bond_ConBDExchangeQuote.ChangePCT` | number(18,6) | True | 涨跌幅(%) | 基于 `close_price` 与 `prev_close_price` | ✓ |
| `turnover_rate` | `Bond_ConBDExchangeQuote.TurnoverRate` | number(11,6) | True | 换手率(%) | — | ✓ |
| `turnover_volume` | `Bond_ConBDExchangeQuote.TurnoverVolume` | number(19,4) | True | 成交量(张) | [注3] 单位为"手", 1 手 = 10 张; 本字段已折算为"张" | ✓ |
| `turnover_value` | `Bond_ConBDExchangeQuote.TurnoverValue` | number(19,4) | True | 成交金额(元) | — | ✓ |
| `turnover_deals` | `Bond_ConBDExchangeQuote.TurnoverDeals` | number(10) | True | 成交笔数(笔) | 官方 value_rate ≈ 56.68% (覆盖率偏低); 本地 2024 SH 全部 NaN, SZ 有值 — 沪市该字段历史普遍未披露 | ✓ |
| `new_conv_price` | `Bond_ConBDExchangeQuote.NewConvetPrice` | number(19,4) | True | 最新转股价(元) | 官方 value_rate ≈ 96.33%; 转股价随下修/回售/分红除权变化 | ✓ |
| `stock_price` | `Bond_ConBDExchangeQuote.StockPrice` | number(19,4) | True | 最新股票价格(元) | 转债对应正股当日收盘价 | ✓ |
| `cb_convert_value` | `Bond_ConBDExchangeQuote.CBConvertValue` | float | True | 转债转换价值 | [注4] = 正股价 × (100 / 最新转股价) | ✓ |
| `convert_premium_rate` | `Bond_ConBDExchangeQuote.ConvertPremiumRate` | float | True | 转股溢价率(%) | [注5] = (转债价格 − 转换价值) / 转换价值 × 100 | ✓ |
| `accrued_interest` | `Bond_ConBDExchangeQuote.AccruedInterest` | number(19,4) | True | 应计利息(元) | 净价 = 全价 − 应计利息 (用于按净价交易品种的反推) | ✓ |
| `yr_mat` | `Bond_ConBDExchangeQuote.YrMat` | number(9,6) | True | 剩余期限(年) | 至摘牌日的剩余年数 | ✓ |

### B. 官方 `Bond_ConBDExchangeQuote` 完整字段 (tid=762, 52 列, 按官方分组)

> 下表用于核对当前 SQL 仅导出 21 列 (含 21 数据列 + JOIN 出的 `bond_code`/`bond_abbr`/`exchange` 派生列, 排除 `ID`/`InnerCode`/`Maturity`/`ConvertParPrice`/`UpdateTime`/`JSID` 与 5 套已废弃的"开高低收均"久期/凸度系列 24 列)。如需扩展, 修改 `_sql_bond_convert_quote_1d` 即可; 官方"已废弃"系列实际仍有 30%+ value_rate, 但被官方明确标记弃用 (建议改用 `cn_bond_ib_deriv_1d` 或自行计算)。

#### B.1 基础字段 (order 1-5)

| 列名 (官方) | 类型 | 可空 | 中文名 | 备注 | 是否导出 |
|---|---|---|---|---|---|
| `ID` | number(19) | False | ID | 行号主键 | ✗ |
| `InnerCode` | number(10) | False | 内部代码 | [注1] 与 `Bond_Code.InnerCode` 关联得交易代码/简称 | ✗ (JOIN 后落 `bond_code`/`bond_abbr`/`exchange`) |
| `TradingDay` | date | False | 交易日期 | — | ✓ → `trading_day` |
| `BondNature` | number(10) | True | 债券类型 | [注2] 与 `CT_SystemConst` 关联 `LB=1413`: 1-常规可转债, 2-分离交易可转债, 3-本息分离交易债券, 4-可交换公司债; 本地全量分布: {1: 765,118, 2: 27,654, 4: 27,020, 3: 0} | ✓ → `bond_nature` |
| `Maturity` | number(9,6) | True | 债券期限 | 发行总期限(年), 静态属性; 当前 SQL 未取 (动态字段优先, 静态属性可走 master 维表) | ✗ |

#### B.2 行情字段 (order 7-13, group "行情")

| 列名 (官方) | 类型 | 可空 | 中文名 | 备注 | 是否导出 |
|---|---|---|---|---|---|
| `PrevClosePrice` | number(19,4) | True | 昨收盘(元) | — | ✓ → `prev_close_price` |
| `OpenPrice` | number(19,4) | True | 开盘价(元) | — | ✓ → `open_price` |
| `HighPrice` | number(19,4) | True | 最高价(元) | — | ✓ → `high_price` |
| `LowPrice` | number(19,4) | True | 最低价(元) | — | ✓ → `low_price` |
| `ClosePrice` | number(19,4) | True | 收盘价(元) | — | ✓ → `close_price` |
| `ChangePCT` | number(18,6) | True | 涨跌幅(%) | — | ✓ → `change_pct` |
| `TurnoverRate` | number(11,6) | True | 换手率(%) | — | ✓ → `turnover_rate` |

#### B.3 成交情况字段 (order 15-17, group "成交情况")

| 列名 (官方) | 类型 | 可空 | 中文名 | 备注 | 是否导出 |
|---|---|---|---|---|---|
| `TurnoverVolume` | number(19,4) | True | 成交量(张) | [注3] 1 手 = 10 张 | ✓ → `turnover_volume` |
| `TurnoverValue` | number(19,4) | True | 成交金额(元) | — | ✓ → `turnover_value` |
| `TurnoverDeals` | number(10) | True | 成交笔数(笔) | value_rate ≈ 56.68% | ✓ → `turnover_deals` |

#### B.4 相关指标字段 (order 19-26, group "相关指标")

| 列名 (官方) | 类型 | 可空 | 中文名 | 备注 | 是否导出 |
|---|---|---|---|---|---|
| `NewConvetPrice` | number(19,4) | True | 最新转股价(元) | value_rate ≈ 96.33% | ✓ → `new_conv_price` |
| `StockPrice` | number(19,4) | True | 最新股票价格(元) | value_rate ≈ 99.74% | ✓ → `stock_price` |
| `CBConvertValue` | float | True | 转债转换价值 | [注4] = 正股价 × (100 / 转股价) | ✓ → `cb_convert_value` |
| `ConvertPremiumRate` | float | True | 转股溢价率(%) | [注5] = (转债价 − 转换价值)/转换价值 × 100 | ✓ → `convert_premium_rate` |
| `ConvertParPrice` | float | True | 转换平价 | [注6] = 转债价 / (100 / 转股价); 与 `CBConvertValue` 互为倒推, 当前未导出 (可由 `close_price`/`new_conv_price` 自行计算) | ✗ |
| `YrMat` | number(9,6) | True | 剩余期限 | — | ✓ → `yr_mat` |
| `UpdateTime` | date | False | 更新时间 | — | ✗ |
| `JSID` | number(19) | False | JSID | — | ✗ |

#### B.5 开盘价指标 (order 28-31, 官方标注 "#开盘价指标(以下字段已废弃)", 全部未导出)

| 列名 (官方) | 类型 | 中文名 | value_rate | 是否导出 |
|---|---|---|---|---|
| `YTM_OP` | float | 开盘价到期收益率(%) | 33.06 | ✗ |
| `Duration_OP` | float | 开盘价麦氏久期 | 31.14 | ✗ |
| `ModifiedDuration_OP` | float | 开盘价修正久期 | 31.12 | ✗ |
| `Convexity_OP` | float | 开盘价凸度 | 32.71 | ✗ |

#### B.6 最高价指标 (order 33-36, 官方标注已废弃, 全部未导出)

| 列名 (官方) | 类型 | 中文名 | value_rate | 是否导出 |
|---|---|---|---|---|
| `YTM_HI` | float | 最高价到期收益率(%) | 33.06 | ✗ |
| `Duration_HI` | float | 最高价麦氏久期 | 31.13 | ✗ |
| `ModifiedDuration_HI` | float | 最高价修正久期 | 31.11 | ✗ |
| `Convexity_HI` | float | 最高价凸度 | 32.71 | ✗ |

#### B.7 最低价指标 (order 38-41, 官方标注已废弃, 全部未导出)

| 列名 (官方) | 类型 | 中文名 | value_rate | 是否导出 |
|---|---|---|---|---|
| `YTM_LO` | float | 最低价到期收益率(%) | 33.06 | ✗ |
| `Duration_LO` | float | 最低价麦氏久期 | 31.14 | ✗ |
| `ModifiedDuration_LO` | float | 最低价修正久期 | 31.12 | ✗ |
| `Convexity_LO` | float | 最低价凸度 | 32.72 | ✗ |

#### B.8 收盘价指标 (order 43-46, 官方标注已废弃, 全部未导出)

| 列名 (官方) | 类型 | 中文名 | value_rate | 是否导出 |
|---|---|---|---|---|
| `YTM_CL` | float | 收盘价到期收益率(%) | 33.31 | ✗ |
| `Duration_CL` | float | 收盘价麦氏久期 | 31.18 | ✗ |
| `ModifiedDuration_CL` | float | 收盘价修正久期 | 31.16 | ✗ |
| `Convexity_CL` | float | 收盘价凸度 | 32.97 | ✗ |

#### B.9 均价指标 (order 48-51, 官方标注已废弃, 全部未导出)

| 列名 (官方) | 类型 | 中文名 | value_rate | 是否导出 |
|---|---|---|---|---|
| `YTM_AVG` | float | 均价到期收益率(%) | 10.42 | ✗ |
| `Duration_AVG` | float | 均价麦氏久期 | 8.43 | ✗ |
| `ModifiedDuration_AVG` | float | 均价修正久期 | 8.43 | ✗ |
| `Convexity_AVG` | float | 均价凸度 | 10.21 | ✗ |

#### B.10 末尾字段 (order 52)

| 列名 (官方) | 类型 | 可空 | 中文名 | 备注 | 是否导出 |
|---|---|---|---|---|---|
| `AccruedInterest` | number(19,4) | True | 应计利息(元) | value_rate ≈ 99.95%; 注意此字段位于表末 (order_id=52) 而非"相关指标"段 | ✓ → `accrued_interest` |

### C. 维表 `Bond_Code` 完整字段 (tid=802, 37 列)

> 本单元仅 JOIN 取出 `SecuCode` (→ `bond_code`)、`SecuAbbr` (→ `bond_abbr`)、`SecuMarket` (→ `exchange` 派生), 其余 34 列均未导出。建模需要发行人、债券分类、上市/退市日、到期日等属性时, 应另建静态字典单元 (例如 `cn_bond_master` / `cn_bond_convert`) 或在 SQL 中扩展 JOIN。

参见同源单元 `cn_bond_ib_deriv_1d/README.md` §C 节有 `Bond_Code` 全部 37 字段表 + 注释; 本单元结构相同, 仅 `SecuMarket WHERE` 过滤值不同 (本单元 `IN (83, 90)` vs 银行间 `= 89`)。重点用到的:

| 列名 | 类型 | 可空 | 中文名 | 是否导出 |
|---|---|---|---|---|
| `MainCode` | number(10) | False | 统一内部编码 (跨市场不变) | ✗ |
| `InnerCode` | number(10) | False | 债券内部编码 (JOIN key) | ✗ (JOIN key) |
| `SecuCode` | varchar2(10) | True | 债券代码 | ✓ → `bond_code` |
| `SecuAbbr` | varchar2(100) | True | 债券简称 | ✓ → `bond_abbr` |
| `SecuMarket` | number(10) | True | 证券市场 (本单元 WHERE IN (83,90); 派生为 `exchange` 字段 SH/SZ) | ✓ (派生) |
| `ListedDate` | date | True | 上市日期 | ✗ |
| `DelistDate` | date | True | 摘牌日 | ✗ |
| `InterestEndDate` | date | True | 到期日 | ✗ |
| `BondNature` | number(10) | True | 债券类别 (LB=1243, 与本表 `BondNature` 同名但编码体系不同; 本表使用 LB=1413) | ✗ |
| ... | | | (其余 28 列 略, 详见 cn_bond_ib_deriv_1d/README.md §C) | ✗ |

## 备注汇总

### `Bond_ConBDExchangeQuote` 注 (6 条)

- **[注1] InnerCode → Bond_Code**: 与 `Bond_Code.InnerCode` 关联, 取得可转债的交易代码、债券简称等。本单元已通过 SQL JOIN 完成此关联, 落地为 `bond_code`/`bond_abbr` 字段。
- **[注2] BondNature 枚举**: 与 `CT_SystemConst` 关联 `LB=1413`, `DM` 取值: `1`-常规债券, `2`-分离交易可转债, `3`-本息分离交易债券, `4`-可交换公司债。
- **[注3] TurnoverVolume 单位**: 字段名标注"张", 但需注意可转债成交以"手"为单位 (1 手 = 10 张); 本字段已折算为"张"。
- **[注4] CBConvertValue 公式**: 转债转换价值 = 转债对应基础股票股价 × (100 / 转债最新转股价)。
- **[注5] ConvertPremiumRate 公式**: 转股溢价率 = (转债价格 − 转换价值) / 转换价值 × 100。
- **[注6] ConvertParPrice 公式**: 转换平价 = 转债价格 / (100 / 转债最新转股价); 与 `CBConvertValue` 互为倒数关系: `ConvertParPrice × CBConvertValue / 100 = 转债价格`。

### 价格交易方式说明 (官方原文 §3 派生)

| 品种 | 上交所竞价平台 | 深交所竞价+固收平台 |
|---|---|---|
| 常规可转债 (`BondNature=1`) | 全价 | 全价 |
| 分离交易可转债 (`BondNature=2`) | 2008-10-13 之前全价 / 之后净价 | 2009-03-30 之前全价 / 之后净价 |
| 可交换公司债 (`BondNature=4`) | 全价 (官方未列上交所节点, 默认全价) | 2022-05-16 之前全价 / 之后净价 |
| 本息分离交易债 (`BondNature=3`) | (本地无样本) | (本地无样本) |

> ★ 计算因子时若需统一比较价, 对 `BondNature IN (2,4)` 且日期在切换之后的样本, 应反推全价: `dirty_price = close_price + accrued_interest`。
