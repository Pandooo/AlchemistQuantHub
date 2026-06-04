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

# cn_fi_index_quote — 债券指数日行情

> 导航: [[raw/gild/README|← 聚源]] · [[raw/gild/FIELD_INDEX|字段索引]]

债券指数每日 OHLCV 行情, 覆盖境内 (上证/深证/中证/国证) 与境外 (iBoxx/摩根大通/S&P/CBOE) 主要债券指数。中债 CCDC 全系列不在本表, 在 `cn_fi_ccdc_index`。

## 1. 数据来源

| 项 | 值 |
|---|---|
| 数据库 | 聚源 JYDB |
| 主表 | `Bond_BondIndexQuote` (table_id=822) + `Bond_IndexBasicInfo` (table_id=827) |
| 导出脚本 | gild_export.py (key=bond_index_quote) |

## 2. 覆盖范围

| 维度 | 范围 |
|---|---|
| 市场 | 上证/深证/中证/国证 + iBoxx/摩根大通/S&P/CBOE 等境外 |
| 时间 | 1990 至今 (源表 1960 起), 按年分区 |
| 频率 | 日频 (交易日) |

## 3. 数据组织形式

**OTV** — 债券指数 × 交易日 × OHLCV 多变量宽表。每行 = 一个 (指数, 交易日) 的多列观测。

## 4. 主键与唯一性

业务主键: `(secu_code, trading_day)` — 实测无重复。

## 5. 注意事项

1. `open_price`/`high_price`/`low_price` 覆盖率仅 ~2.46%, 大量债指只发布收盘价; `close_price`/`change_pct` 覆盖率 ~99.8%
2. 境内/境外指数混合, 仅做中国债指研究需 `secu_code.str.match(r'^\d{6}$')` 过滤
3. CBOE 美债收益率类指数 (TNX/FVX 等) 的 `close_price` 表达收益率×10, 非价格指数
4. CCDC 中债全系列 (~4400 个) 在专表 `cn_fi_ccdc_index`, 本表不覆盖
5. `incr.parquet` 与年度分区可能重叠, 消费优先年度文件
6. 未派生 `exchange` 列, 如需按交易所聚合须自行 JOIN

## 6. 数据量速览

| 指标 | 值 |
|---|---|
| 典型年行数 | ~800K (2024) |
| 列数 | 12 |
| 指数数 | ~3,300 (2024) |

## 字段定义

字段表展示 **本地实际导出列** (12 列), 与官方源表对齐. `Bond_BondIndexQuote` 官方共 14 列, 未导出列 (`ID` / `InnerCode` / `TurnoverDeals` / `UpdateTime` / `JSID`) 在末节"未导出字段"列出.

### 本地导出列

| 列名(官方) | 列名(本地) | 类型 | 可空 | 中文名 | 备注 | 是否导出 |
|---|---|---|---|---|---|---|
| `Bond_IndexBasicInfo.SecuCode` | `secu_code` | varchar2(30) → object | 否 (业务主键) | 指数代码 | 取自 Bond_IndexBasicInfo, 通过 `InnerCode = IndexCode` 关联得到 | 是 |
| `Bond_IndexBasicInfo.SecuAbbr` | `secu_abbr` | varchar2(100) → object | 是 | 指数简称 | 取自 Bond_IndexBasicInfo | 是 |
| `Bond_IndexBasicInfo.ChiName` | `chi_name` | varchar2(200) → object | 是 | 指数中文全称 | 取自 Bond_IndexBasicInfo | 是 |
| `Bond_BondIndexQuote.TradingDay` | `trading_day` | date → datetime64[us] | 否 (业务主键) | 交易日 |  | 是 |
| `Bond_BondIndexQuote.PrevClosePrice` | `prev_close` | number(19,4) → float64 | 是 | 昨收盘(点) | 官方覆盖率 99.84% | 是 |
| `Bond_BondIndexQuote.OpenPrice` | `open_price` | number(19,4) → float64 | 是 | 今开盘(点) | 官方覆盖率仅 2.46% (大量债指仅发布收盘) | 是 |
| `Bond_BondIndexQuote.HighPrice` | `high_price` | number(19,4) → float64 | 是 | 最高价(点) | 官方覆盖率 2.46% | 是 |
| `Bond_BondIndexQuote.LowPrice` | `low_price` | number(19,4) → float64 | 是 | 最低价(点) | 官方覆盖率 2.46% | 是 |
| `Bond_BondIndexQuote.ClosePrice` | `close_price` | number(19,4) → float64 | 是 | 收盘价(点) | 官方覆盖率 99.88%, 核心字段 | 是 |
| `Bond_BondIndexQuote.TurnoverVolume` | `turnover_volume` | number(19,2) → float64 | 是 | 成交量(元) | 官方字典单位标注为"元"; 与股票/基金类指数不同, 债券类指数 (IndexType=46) 成交量单位即为元. 官方覆盖率 76.36%. | 是 |
| `Bond_BondIndexQuote.TurnoverValue` | `turnover_value` | number(19,4) → float64 | 是 | 成交金额(元) | 官方覆盖率 41.26% | 是 |
| `Bond_BondIndexQuote.ChangePCT` | `change_pct` | number(19,8) → float64 | 是 | 涨跌幅(%) | 单位为百分点 (例 1.5 表示 1.5%). 官方覆盖率 99.84% | 是 |

### 关联键 (SQL 内部使用, 不导出)

| 字段 | 中文名 | 备注 |
|---|---|---|
| `Bond_BondIndexQuote.InnerCode` ↔ `Bond_IndexBasicInfo.IndexCode` | 指数内部代码 | [注1 - Bond_BondIndexQuote] 与"债券指数概况(Bond_IndexBasicInfo)"的 `IndexCode` 关联, 得到指数代码 / 简称 / 中文名. number(10), 不可空. |

### 未导出字段 (Bond_BondIndexQuote 官方有但本地未落)

| 列名(官方) | 类型 | 中文名 | 不导出原因 |
|---|---|---|---|
| `ID` | number(19) | ID | 物理主键, 业务用 (secu_code, trading_day) 替代 |
| `InnerCode` | number(10) | 指数内部代码 | 仅做关联键, 已通过 `Bond_IndexBasicInfo` 解出 (secu_code/abbr/chi_name) 不再落 |
| `TurnoverDeals` | number(10) | 成交笔数 | 官方覆盖率仅 0.43%, 几乎全部缺失 |
| `UpdateTime` | date | 更新时间 | 源表元数据 |
| `JSID` | number(19) | JSID | 源表元数据 |

## 备注汇总

来源: 官方字典 `remark_no = 注N` 字段, 完整文本.

### Bond_BondIndexQuote

- **[注1]** `InnerCode` 指数内部代码: 与"债券指数概况(Bond_IndexBasicInfo)"中的"指数内部代码(IndexCode)"关联, 得到指数的代码、简称等.

### Bond_IndexBasicInfo

- **[注1]** `IndexCode` 指数内部代码: 与"证券主表(SecuMain)"中的"证券内部编码(InnerCode)"关联, 得到指数的代码、简称等. (本地导出脚本直接用 Bond_IndexBasicInfo 的 SecuCode/SecuAbbr/ChiName, 未走 SecuMain.)
- **[注2]** `IndexType` 指数类别: 与 `CT_SystemConst` 表 DM 字段关联 (LB=1266), 取值 46 = 债券类指数. 本表全部为债券类.
- **[注3]** `SecuMarket` 证券市场: 与 `CT_SystemConst` 表 DM 字段关联 (LB=201). 主要取值: 71-柜台交易市场, 83-上海证券交易所, 84-其他市场, 89-银行间债券市场, 90-深圳证券交易所. (本地未直接落 `exchange` 列, 如需市场归类可后续补 SQL 派生.)
