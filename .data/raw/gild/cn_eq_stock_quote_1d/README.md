---
matrix_schema:
  ann_date_col: trading_day
  biz_date_col: trading_day
  symbol_col: secu_code
  form: OTV
  field_roles:
    ann_date: trading_day
    biz_date: trading_day
    symbol: secu_code
---

# cn_eq_stock_quote_1d — A 股个股日行情

> 导航: [[raw/gild/README|← 聚源]] · [[raw/gild/FIELD_INDEX|字段索引]]
> 下游 matrix: [[matrix/gild_cn_eq_stock_quote_1d_adj_factor|adj_factor]] · [[matrix/gild_cn_eq_stock_quote_1d_close_price|close_price]] · [[matrix/gild_cn_eq_stock_quote_1d_high_price|high_price]] · [[matrix/gild_cn_eq_stock_quote_1d_low_price|low_price]] · [[matrix/gild_cn_eq_stock_quote_1d_open_price|open_price]] · [[matrix/gild_cn_eq_stock_quote_1d_prev_close|prev_close]] · [[matrix/gild_cn_eq_stock_quote_1d_turnover_value|turnover_value]] · [[matrix/gild_cn_eq_stock_quote_1d_turnover_volume|turnover_volume]]

A 股个股日度 OHLCV 行情 (沪深主板/科创板/中小板/创业板), 附带每交易日比例复权因子. 来源聚源 QT_DailyQuote (主板) + LC_STIBDailyQuote (科创板) + QT_StockAdjustFactor / LC_STIBAdjustingFactor (复权因子离线 merge), 1990-12-19 至今.

## 1. 数据来源

| 项 | 值 |
|---|---|
| 数据库 | 聚源 JYDB |
| 主表 | QT_DailyQuote (table_id=5) + LC_STIBDailyQuote (table_id=2443) |
| 复权因子 | QT_StockAdjustFactor (table_id=2627) + LC_STIBAdjustingFactor, 由 merge_adj_factor.py 离线合并 |
| 导出脚本 | gild_export.py (key=stock_quote_1d) |

## 2. 覆盖范围

| 维度 | 范围 |
|---|---|
| 市场 | 沪深 A 股 (SecuCategory=1, SecuMarket IN 83/90), 含科创板 688/689, 不含北交所/B股 |
| 时间 | 1990-12-19 至今, 科创板 2019-07-22 起 |
| 频率 | 日频 (交易日) |

## 3. 数据组织形式

OTV (Object x Time x Variable) — 个股 x 交易日 x OHLCV 多变量, 按年分区. 每行一个 (个股, 交易日) 的多列变量观测.

## 4. 目录结构

    cn_eq_stock_quote_1d/
    ├── 1990.parquet ~ 2026.parquet   # 按 trading_day 年份分区, 13 列 (含 adj_factor)
    ├── 2027.parquet                  # 空文件占位
    ├── incr.parquet                  # 最新增量 (12 列, 无 adj_factor)
    └── README.md

## 5. 主键与唯一性

业务主键: `(secu_code, trading_day)`

实测 2010/2024/2026 年度分区均无主键重复.

## 6. 注意事项

1. 不含北交所 (SecuMarket=18) 和 B 股 (SecuCategory=2)
2. adj_factor 由 merge_adj_factor.py 离线注入 (三步: left join 除权事件 -> ffill -> 上年末回填), 非 SQL 实时填充; incr.parquet 无 adj_factor 列
3. 当年文件在两次 merge 之间可能 < 100% adj_factor 非空率 (2026 当前 53.61%), 消费方应 fillna(1.0) 或重跑 merge
4. incr.parquet 与年度分区可能重叠, 消费时优先用年度文件
5. 2027.parquet 为空占位 (0 行 12 列), 不应在历史窗口中包含
6. 科创板涨跌幅 / 停牌状态不在本数据集体现, 需另接 cn_eq_stock_price_limit
7. 成交笔数早期可能为 0; 价格无单位归一 (全部人民币元)
8. 后复权价 = close_price x adj_factor
9. 科创板数值精度更高 (number(19,4) vs 主板 10,4), 落 parquet 后统一 float64/int64

## 7. 数据量速览

| 指标 | 值 |
|---|---|
| 行数 (2024) | 1,236,280 |
| 列数 | 13 (年度文件含 adj_factor) / 12 (incr) |
| 文件大小 (2024) | — |
| 个股数 (2024) | 5,173 (含科创板 138,450 行) |

## 字段定义

字段表展示 **本地实际导出列** (13 列: 12 列从 SQL 直接落 + `adj_factor` 由 `merge_adj_factor.py` 离线注入). `QT_DailyQuote` 官方共 13 列, 未导出列 (`ID` / `XGRQ` / `JSID`) 在末节"未导出字段"列出. `LC_STIBDailyQuote` 官方共 14 列, 字段与主板基本一致 (额外多 `InsertTime`), 字段语义差异见"科创板字段差异"小节.

### 本地导出列

| 列名(官方) | 列名(本地) | 类型 | 可空 | 中文名 | 备注 | 是否导出 |
|---|---|---|---|---|---|---|
| `SecuMain.SecuCode` | `secu_code` | varchar2(30) → object | 否 (业务主键) | 证券代码 | 取自 SecuMain. 主板 SQL 限 `SecuCategory = 1 AND SecuMarket IN (83, 90)`; 科创板 SQL 不限 SecuCategory/SecuMarket (LC_STIBDailyQuote 本身只含科创板个股). 前缀分布: 600/601/603/605=沪主板, 688=科创板, 689=科创存托凭证, 000/001/003=深主板, 002=中小板, 300/301/302=创业板. 不含北交所 (8xx/4xx). | 是 |
| `SecuMain.SecuAbbr` | `secu_abbr` | varchar2(100) → object | 是 | 证券简称 | 取自 SecuMain | 是 |
| `SecuMain.SecuMarket` (派生) | `exchange` | object | 是 | 交易所标签 | 主板 SQL 派生: `CASE SecuMarket WHEN 83 THEN 'SH' WHEN 90 THEN 'SZ' END`; 科创板 SQL 硬编码 `'SH'` (LC_STIBDailyQuote 全部为沪市). [注2 - SecuMain] SecuMarket 关联 `CT_SystemConst` (LB=201), 83=上海证券交易所, 90=深圳证券交易所. 本数据集仅 SH/SZ 两值. | 是 |
| `QT_DailyQuote.TradingDay` / `LC_STIBDailyQuote.TradingDay` | `trading_day` | date → datetime64[us] | 否 (业务主键) | 交易日 | 官方覆盖率 100% | 是 |
| `QT_DailyQuote.PrevClosePrice` / `LC_STIBDailyQuote.PrevClosePrice` | `prev_close` | number(10,4) / number(19,4) → float64 | 是 | 昨收盘(元) | 官方覆盖率 100%. STIB 精度更高 (19,4 vs 主板 10,4), 落 parquet 后统一为 float64. | 是 |
| `QT_DailyQuote.OpenPrice` / `LC_STIBDailyQuote.OpenPrice` | `open_price` | number(10,4) / number(19,4) → float64 | 是 | 今开盘(元) | 官方覆盖率 100% | 是 |
| `QT_DailyQuote.HighPrice` / `LC_STIBDailyQuote.HighPrice` | `high_price` | number(10,4) / number(19,4) → float64 | 是 | 最高价(元) | 官方覆盖率 100% | 是 |
| `QT_DailyQuote.LowPrice` / `LC_STIBDailyQuote.LowPrice` | `low_price` | number(10,4) / number(19,4) → float64 | 是 | 最低价(元) | 官方覆盖率 100% | 是 |
| `QT_DailyQuote.ClosePrice` / `LC_STIBDailyQuote.ClosePrice` | `close_price` | number(10,4) / number(19,4) → float64 | 是 | 收盘价(元) | 官方覆盖率 100% | 是 |
| `QT_DailyQuote.TurnoverVolume` / `LC_STIBDailyQuote.TurnoverVolume` | `turnover_volume` | number(20,0) / number(19,0) → int64 | 是 | 成交量(股) | [注2 - QT_DailyQuote] 当证券类别为指数时, 股票指数成交量单位是股, 基金指数为份, 债券指数为元. 本数据集只含 SecuCategory=1 普通股, 单位统一为"股". STIB 列名为"收盘成交量(股/份)", 科创板个股单位也是股. 官方覆盖率 100%. | 是 |
| `QT_DailyQuote.TurnoverValue` / `LC_STIBDailyQuote.TurnoverValue` | `turnover_value` | number(19,4) → float64 | 是 | 成交金额(元) | STIB 官方列名为"收盘成交金额(元)". 官方覆盖率 100%. | 是 |
| `QT_DailyQuote.TurnoverDeals` / `LC_STIBDailyQuote.TurnoverDeals` | `turnover_deals` | number(10) → int64 | 是 | 成交笔数(笔) | STIB 官方列名为"收盘成交笔数(笔)". 官方覆盖率 100%. | 是 |
| `QT_StockAdjustFactor.AdjustingFactor` / `LC_STIBAdjustingFactor.AdjustingFactor` (离线 merge) | `adj_factor` | number(19,6) → float64 | 是 (年度文件 100% 非空, incr.parquet 无此列) | 比例复权因子 | **非源表直接列, 由 `merge_adj_factor.py` 离线合并**: ① left join 当年除权事件; ② groupby(secu_code) ffill; ③ 用上一年末最后一次除权因子回填年初空洞; ④ 未除权股票置 1.0. 因 raw 按年分区, SQL 内无法跨年 fill-forward, 故走离线管线. 算法见 QT_StockAdjustFactor 表注: `Ext = X0 * X1 * ... * Xt-1 * Xt`, 其中 `X0 = 1`, `Xt = ClosePrice(t-1) / PrevClosePrice(t)`. 后复权价 = `close_price × adj_factor`. | 是 (离线注入) |

### 关联键 (SQL 内部使用, 不导出)

| 字段 | 中文名 | 备注 |
|---|---|---|
| `QT_DailyQuote.InnerCode` / `LC_STIBDailyQuote.InnerCode` ↔ `SecuMain.InnerCode` | 证券内部编码 | [注1 - QT_DailyQuote / LC_STIBDailyQuote] 与 SecuMain.InnerCode 关联以获取证券代码、简称等. number(10), 不可空, 官方覆盖率 100%. |
| `SecuMain.SecuCategory = 1` | 证券类别 | 主板限定 = 1 (A 股普通股). 科创板 SQL 不限此条件 (LC_STIBDailyQuote 全部为科创板个股). |
| `SecuMain.SecuMarket IN (83, 90)` | 证券市场 | 主板限定 = 83/90 (沪/深). 科创板硬编码 'SH'. 不含北交所 (18). |
| `QT_StockAdjustFactor.InnerCode` / `LC_STIBAdjustingFactor.InnerCode` ↔ `SecuMain.InnerCode` | 证券内部编码 | 复权因子表也通过 InnerCode 关联 SecuMain 取代码. |
| `QT_StockAdjustFactor.ExDiviDate` / `LC_STIBAdjustingFactor.ExDiviDate` | 除权除息日 | 离线 merge 时与 `trading_day` 对齐做 left join. |

### 未导出字段 (官方有但本地未落)

#### QT_DailyQuote (官方 13 列, 未导出 3 列)

| 列名(官方) | 类型 | 中文名 | 不导出原因 |
|---|---|---|---|
| `ID` | number(19) | ID | 物理主键, 业务用 (secu_code, trading_day) 替代 |
| `XGRQ` | date | 更新时间 | 源表元数据, 增量管线另有 since_col 机制 |
| `JSID` | number(19) | JSID | 源表元数据 |

#### LC_STIBDailyQuote (官方 14 列, 未导出 4 列)

| 列名(官方) | 类型 | 中文名 | 不导出原因 |
|---|---|---|---|
| `ID` | number(19) | ID | 物理主键, 业务用 (secu_code, trading_day) 替代 |
| `UpdateTime` | date | 更新时间 | 源表元数据 |
| `InsertTime` | date | 发布时间 | 源表元数据 (主板 QT_DailyQuote 无此列, 科创板独有) |
| `JSID` | number(19) | JSID | 源表元数据 |

#### QT_StockAdjustFactor (官方 7 列, 仅 `AdjustingFactor` 通过离线 merge 落入)

| 列名(官方) | 类型 | 中文名 | 不导出原因 |
|---|---|---|---|
| `ID` | number(19) | ID | 物理主键 |
| `UpdateTime` | date | 更新时间 | 源表元数据 |
| `InsertTime` | date | 发布时间 | 源表元数据 |
| `JSID` | number(19) | JSID | 源表元数据 |

> `InnerCode` / `ExDiviDate` 为合并关联用, 不直接落入本数据集 (本目录是日行情, 除权事件表独立存储在 `.data/raw/gild/cn_eq_stock_adj_factor/all.parquet`).

### 科创板字段差异 (LC_STIBDailyQuote vs QT_DailyQuote)

| 维度 | QT_DailyQuote (主板) | LC_STIBDailyQuote (科创板) | 影响 |
|---|---|---|---|
| 字段总数 | 13 | 14 | 科创板多 `InsertTime` |
| 数值精度 | number(10,4) (价格) / number(20,0) (volume) | number(19,4) (价格) / number(19,0) (volume) | 仅源端类型, 落 parquet 后统一 float64/int64, 无下游影响 |
| 列中文名细节 | "昨收盘(元)" / "成交量(股)" / "成交金额(元)" / "成交笔数(笔)" | "昨收盘(元)" / "收盘成交量(股/份)" / "收盘成交金额(元)" / "收盘成交笔数(笔)" | 仅文案差异, 字段语义一致 |
| 元数据列 | `XGRQ` | `UpdateTime` + `InsertTime` | 均未导出, 不影响业务 |
| 复权因子源表 | `QT_StockAdjustFactor` | `LC_STIBAdjustingFactor` | merge_adj_factor.py 输入侧已由 `_sql_stock_adj_factor` + `_sql_stib_stock_adj_factor` 在 `cn_eq_stock_adj_factor/all.parquet` 合并, 对本目录消费透明 |
| 数据范围 | 1990-12-19 至今 | 2019-07-22 至今 | 历史回测 2019-07 之前没有科创板 |

落 parquet 时主板 + 科创板按年纵向 concat, 字段名/dtype 统一, 消费方无需区分.

## 备注汇总

来源: 官方字典 `remark_no = 注N` 字段, 完整文本.

### QT_DailyQuote

- **[注1]** `InnerCode` 证券内部编码: 与"证券主表(SecuMain)"中的"证券内部编码(InnerCode)"关联, 得到证券的交易代码、简称等.
- **[注2]** `TurnoverVolume` 成交量(股): 当证券类别为指数时, 股票指数成交量单位是股, 基金指数成交量单位是份, 债券指数成交量单位是元. (本数据集只含 SecuCategory=1 普通股, 单位恒为"股", 此注主要约束指数场景.)

### LC_STIBDailyQuote

- **[注1]** `InnerCode` 证券内部编码: 与"证券主表(SecuMain)"中的"证券内部编码(InnerCode)"关联, 得到证券的交易代码、简称等.

### QT_StockAdjustFactor

- **[注1]** `InnerCode` 证券内部编码: 与"证券主表(SecuMain)"中的"证券内部编码(InnerCode)"关联, 得到证券的交易代码、简称等.
- (表级算法说明, 非"注"标号) 比例复权因子算法: `Ext = X0 * X1 * ... * Xt-1 * Xt`. 其中 `Ext` 为第 t 个交易日的比例复权因子, `X0 = 1`, `Xt = ClosePrice(t-1) / PrevClosePrice(t)` (前日收盘 / 当日昨收, 含送转/派现/配股等所有除权除息事件). 数据范围 1991-02-26 至今.

### SecuMain (相关)

- **[注2]** `SecuMarket` 证券市场: 与 `CT_SystemConst` 表 DM 字段关联 (LB=201). 主要取值 (本数据集相关): 18-北京证券交易所, 83-上海证券交易所, 90-深圳证券交易所. 本地导出时 83→`SH`, 90→`SZ`, 不含 18 (北交所). (完整 100+ 取值见官方字典.)
- **[注3]** `SecuCategory` 证券类别: 与 `CT_SystemConst` 表 DM 字段关联 (LB=1177). 取值 1 = A股. 主板 SQL 限定此值; 科创板 SQL 走 LC_STIBDailyQuote 不再筛 SecuCategory.
