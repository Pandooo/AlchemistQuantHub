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

# cn_eq_index_quote — 指数日行情

> 导航: [[raw/gild/README|← 聚源]] · [[raw/gild/FIELD_INDEX|字段索引]]

通用指数每日 OHLCV 行情, 覆盖股票/债券/基金/期货等大类指数 (SecuCategory=4)。

## 1. 数据来源

| 项 | 值 |
|---|---|
| 数据库 | 聚源 JYDB |
| 主表 | QT_IndexQuote (table_id=8) |
| 导出脚本 | gild_export.py (key=index_quote) |

## 2. 覆盖范围

| 维度 | 范围 |
|---|---|
| 市场 | 全类指数 (SH/SZ/OT, 含股票/债券/基金/期货等) |
| 时间 | 1990 ~ 至今 |
| 频率 | 日频 |

## 3. 数据组织形式

OTV (指数 x 交易日 x OHLCV 多变量) — 每行一个 (指数, 交易日) 的多列行情值。

## 4. 主键与唯一性

业务主键: `(secu_code, trading_day)` — 已验证无重复。

## 5. 注意事项

1. 历史 OHL 缺失 — open/high/low 覆盖率仅 ~38% (早期指数仅发布收盘价), close/prev_close/change_pct ~99.8%
2. turnover_volume 单位异质 — 按 IndexType 不同: 债券=元, 基金=份, 期货=手, 其余=股
3. exchange='OT' 含义混合 — 涵盖北交所/港交所/银行间债券等, 不可直接当作"非交易所指数"
4. incr.parquet 与年度分区可能重叠, 消费优先用年度文件

## 6. 数据量速览

| 指标 | 值 |
|---|---|
| 行数 | ~1,462,736 (2024 年, 6,026 个指数) |
| 列数 | 12 |

## 字段定义

字段表展示 **本地实际导出列** (12 列), 与官方源表对齐. `QT_IndexQuote` 官方共 15 列, 未导出列 (`ID` / `TurnoverDeals` / `NegotiableMV` / `XGRQ` / `JSID`) 在末节"未导出字段"列出.

### 本地导出列

| 列名(官方) | 列名(本地) | 类型 | 可空 | 中文名 | 备注 | 是否导出 |
|---|---|---|---|---|---|---|
| `SecuMain.SecuCode` | `secu_code` | varchar2(30) → object | 否 (业务主键) | 证券代码 | 取自 SecuMain, 限定 `SecuCategory = 4` (大盘指数) | 是 |
| `SecuMain.SecuAbbr` | `secu_abbr` | varchar2(100) → object | 是 | 证券简称 | 取自 SecuMain | 是 |
| `SecuMain.SecuMarket` (派生) | `exchange` | object | 是 | 交易所标签 | SQL 派生: `CASE SecuMarket WHEN 83 THEN 'SH' WHEN 90 THEN 'SZ' ELSE 'OT' END`. [注2] SecuMarket 关联 `CT_SystemConst` (LB=201), 83=上海证券交易所, 90=深圳证券交易所, 其余取值 (含 18-北交所、72-香港联交所、89-银行间债券市场 等) 在本地统一标记为 `OT`. | 是 |
| `QT_IndexQuote.TradingDay` | `trading_day` | date → datetime64[us] | 否 (业务主键) | 交易日 |  | 是 |
| `QT_IndexQuote.PrevClosePrice` | `prev_close` | number(19,4) → float64 | 是 | 昨收盘(元/点) | 官方覆盖率 99.79% | 是 |
| `QT_IndexQuote.OpenPrice` | `open_price` | number(19,4) → float64 | 是 | 今开盘(元/点) | 官方覆盖率 38.36% (历史早期开盘价缺失) | 是 |
| `QT_IndexQuote.HighPrice` | `high_price` | number(19,4) → float64 | 是 | 最高价(元/点) | 官方覆盖率 38.20% | 是 |
| `QT_IndexQuote.LowPrice` | `low_price` | number(19,4) → float64 | 是 | 最低价(元/点) | 官方覆盖率 38.20% | 是 |
| `QT_IndexQuote.ClosePrice` | `close_price` | number(19,4) → float64 | 是 | 收盘价(元/点) | 官方覆盖率 99.82% | 是 |
| `QT_IndexQuote.TurnoverVolume` | `turnover_volume` | number(19,2) → float64 | 是 | 成交量 | [注2 - 源表] 单位与指数类别相关: 关联 `LC_IndexBasicInfo.IndexCode` 查 IndexType — 46-债券类指数=元, 45-基金类指数=份, 50-期货类指数=手, 其余=股. 官方覆盖率 70.16%. | 是 |
| `QT_IndexQuote.TurnoverValue` | `turnover_value` | number(19,4) → float64 | 是 | 成交金额(元) | 官方覆盖率 61.93% | 是 |
| `QT_IndexQuote.ChangePCT` | `change_pct` | number(19,8) → float64 | 是 | 涨跌幅(%) | 单位为百分点 (例 1.5 表示 1.5%). 官方覆盖率 99.78% | 是 |

### 关联键 (SQL 内部使用, 不导出)

| 字段 | 中文名 | 备注 |
|---|---|---|
| `QT_IndexQuote.InnerCode` ↔ `SecuMain.InnerCode` | 证券内部编码 | [注1 - QT_IndexQuote] 与 SecuMain.InnerCode 关联以获取指数代码、简称等. number(10), 不可空. |
| `SecuMain.SecuCategory = 4` | 证券类别 | [注3 - SecuMain] SecuCategory 关联 `CT_SystemConst` (LB=1177); 取值 4 = 大盘 (即指数). 本数据集只取此一类. |

### 未导出字段 (QT_IndexQuote 官方有但本地未落)

| 列名(官方) | 类型 | 中文名 | 不导出原因 |
|---|---|---|---|
| `ID` | number(19) | ID | 物理主键, 业务用 (secu_code, trading_day) 替代 |
| `TurnoverDeals` | number(10) | 成交笔数 | 官方覆盖率仅 5.94%, 大部分指数缺失 |
| `NegotiableMV` | number(19,4) | 指数市值(元) | [注3 - QT_IndexQuote] 中证/上证指数为总市值; 申万指数 2010-12-31 前为流通市值、2011-1-4 后为自由流通市值. 估值字段已独立落 `cn_eq_index_valuation` (来自 LC_IndexDerivative), 不在行情表落. 官方覆盖率 16.62%. |
| `XGRQ` | date | 更新时间 | 源表元数据 |
| `JSID` | number(19) | JSID | 源表元数据 |

## 备注汇总

来源: 官方字典 `remark_no = 注N` 字段, 完整文本.

### QT_IndexQuote

- **[注1]** `InnerCode` 证券内部编码: 与"证券主表(SecuMain)"中的"证券内部编码(InnerCode)"关联, 得到指数的代码、简称等.
- **[注2]** `TurnoverVolume` 成交量单位: 与"指数基本情况(LC_IndexBasicInfo)"中的"指数内部代码(IndexCode)"关联, 当 IndexType 为 46-债券类指数时单位为元; 45-基金类指数为份; 50-期货类指数为手; 其余 IndexType 为股.
- **[注3]** `NegotiableMV` 指数市值(元): 中证/上证指数为指数总市值; 申万指数 2010-12-31 前为流通市值, 2011-1-4 后为自由流通市值. (本地未导出.)

### SecuMain

- **[注1]** `CompanyCode` 公司代码: 当本表 `SecuCategory IN (8,13)` 即基金相关时, 对应的基金管理人代码可通过 `InnerCode` 关联 `MF_FundArchives.InnerCode`, 取 `MF_FundArchives.InvestAdvisorCode`. (本数据集 `SecuCategory = 4`, 此注不触发.)
- **[注2]** `SecuMarket` 证券市场: 与 `CT_SystemConst` 表 DM 字段关联 (LB=201). 主要取值 (本数据集相关): 18-北京证券交易所, 72-香港联交所, 83-上海证券交易所, 89-银行间债券市场, 90-深圳证券交易所. 本地导出时 83→`SH`, 90→`SZ`, 其余→`OT`. (完整 100+ 取值见官方字典.)
- **[注3]** `SecuCategory` 证券类别: 与 `CT_SystemConst` 表 DM 字段关联 (LB=1177). 取值 4 = 大盘 (指数). 本数据集只取此一类. 其他取值如 1-A股、2-B股、6-国债现货、8-开放式基金、9-可转换债券、13-投资基金 等参见官方字典.
