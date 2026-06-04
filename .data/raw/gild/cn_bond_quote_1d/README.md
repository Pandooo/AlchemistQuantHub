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

# cn_bond_quote_1d — 交易所债券日度行情

> 导航: [[raw/gild/README|← 聚源]] · [[raw/gild/FIELD_INDEX|字段索引]]

沪深交易所债券日度净价/全价 OHLC + 成交量额/换手率行情。不含可转债 (走 `cn_bond_convert_quote_1d`)、不含回购、不含银行间债券 (走 `cn_bond_ib_deriv_1d`)。

## 1. 数据来源

| 项 | 值 |
|---|---|
| 数据库 | 聚源 JYDB |
| 主表 | `Bond_ExchangeQuote` (table_id=781) + `Bond_Code` (table_id=802) |
| 导出脚本 | gild_export.py (key=bond_exchange_quote_1d) |

## 2. 覆盖范围

| 维度 | 范围 |
|---|---|
| 市场 | 上交所 + 深交所 (利率债 + 信用债, 不含可转债/回购/银行间) |
| 时间 | 1996-07-12 ~ 至今, 按年分区 |
| 频率 | 日频 (交易日) |

## 3. 数据组织形式

**OTV** — 债券 (bond_code+exchange) × 交易日 × 净价/全价/成交多变量宽表。

## 4. 主键与唯一性

业务主键: `(bond_code, trading_day, exchange)` — 主键必须包含 `exchange` (存在跨市场代码重用)。

## 5. 注意事项

1. 报价口径切换: 国债 2002-03-25 前全价→后净价; 企业债 2008-10-13 前全价→后净价, 跨切换点回测需注意
2. `ytm_cl` 字段已废弃 (近年 100% 空), 新版 YTM 走 `Bond_Deriv` 表
3. `bond_code` 跨市场可重用, 业务主键必含 `exchange`; matrix 层需用复合 asset_id
4. 成交量单位为"百元面值" (非股), 跨资产因子需单位归一
5. `turnover_deals` 早期覆盖率仅 ~26%
6. `open/high/low` 无开盘成交日为空 (覆盖率 ~95.44%)

## 6. 数据量速览

| 指标 | 值 |
|---|---|
| 2024 年行数 | 93,783 |
| 列数 | 22 |
| 全量大小 | ~113.6 MB |

## 字段定义

### A. 本地导出字段映射 (22 列)

字段表展示本地实际导出列。`Bond_ExchangeQuote` 官方共约 70+ 列 (含开盘/最高/最低/收盘四套 YTM/久期/凸度衍生指标), 未导出列在 B 节按官方分组列出。

| 列名 (本地) | 列名 (官方) | 类型 | 可空 | 中文名 | 备注 | 是否导出 |
|---|---|---|---|---|---|---|
| `bond_code` | `Bond_Code.SecuCode` | varchar2(10) → object | True | 债券代码 | 交易代码 (6 位数字, 如 "019790"/"143129"/"113050"); 来自 `Bond_Code` JOIN. 同一代码可能在 SH/SZ 复用 (历史重发或不同发行人撞代码), 业务主键必含 `exchange` | ✓ |
| `bond_abbr` | `Bond_Code.SecuAbbr` | varchar2(100) → object | True | 债券简称 | 例: "22国债10" / "国开1401" / "17兵装04" | ✓ |
| `exchange` | `Bond_Code.SecuMarket` (派生) | object | True | 交易所标签 | SQL 派生: `CASE bc.SecuMarket WHEN 83 THEN 'SH' WHEN 90 THEN 'SZ' END`. 本数据集仅 SH/SZ 两值. 不含银行间 (89) / 三板 (81) / 北交所 (18) | ✓ |
| `trading_day` | `Bond_ExchangeQuote.TradingDay` | date → datetime64[us] | False (业务主键) | 交易日期 | 官方覆盖率 100% | ✓ |
| `accrued_interest` | `Bond_ExchangeQuote.AccruedInterest` | number(18,8) → float64 | True | 应计利息 (元) | 每百元面值应计利息; 净价 = 全价 − 应计利息 | ✓ |
| `close_net_price` | `Bond_ExchangeQuote.CloseNetPrice` | number(19,4) → float64 | True | 净价收盘价 (元) | 面值 100. 官方覆盖率 100%. 2002-03-25 前国债 / 2008-10-13 前企业债采用全价报价时, 净价由 "净价=全价−应计利息" 派生 | ✓ |
| `prev_close_net_price` | `Bond_ExchangeQuote.PrevCloseNetPrice` | number(19,4) → float64 | True | 净价昨收盘 (元) | 官方覆盖率 100% | ✓ |
| `open_net_price` | `Bond_ExchangeQuote.OpenNetPrice` | number(19,4) → float64 | True | 净价开盘价 (元) | 官方覆盖率 ≈ 95.45% (无开盘成交日为空) | ✓ |
| `high_net_price` | `Bond_ExchangeQuote.HighNetPrice` | number(19,4) → float64 | True | 净价最高价 (元) | 官方覆盖率 ≈ 95.44% | ✓ |
| `low_net_price` | `Bond_ExchangeQuote.LowNetPrice` | number(19,4) → float64 | True | 净价最低价 (元) | 官方覆盖率 ≈ 95.44% | ✓ |
| `avg_net_price` | `Bond_ExchangeQuote.AvgNetPrice` | number(19,4) → float64 | True | 净价均价 (元) | 官方覆盖率 100%. [注3] 报价为净价时 `净价均价=成交金额/成交量`; 报价为全价时 `净价均价=全价均价−应计利息` | ✓ |
| `change_pct` | `Bond_ExchangeQuote.ChangePCT` | number(18,6) → float64 | True | 净价涨跌幅 (%) | 官方覆盖率 100%. [注4] `涨跌幅 = (收盘价−昨收盘) / 昨收盘 × 100` | ✓ |
| `close_dirty_price` | `Bond_ExchangeQuote.CloseDirtyPrice` | number(19,4) → float64 | True | 全价收盘价 (元) | 官方覆盖率 100%. 报价为净价时由 "全价=净价+应计利息" 派生 | ✓ |
| `prev_close_dirty_price` | `Bond_ExchangeQuote.PrevCloseDirtyPrice` | number(19,4) → float64 | True | 全价昨收盘 (元) | 官方覆盖率 100% | ✓ |
| `open_dirty_price` | `Bond_ExchangeQuote.OpenDirtyPrice` | number(19,4) → float64 | True | 全价开盘价 (元) | 官方覆盖率 ≈ 95.45% | ✓ |
| `high_dirty_price` | `Bond_ExchangeQuote.HighDirtyPrice` | number(19,4) → float64 | True | 全价最高价 (元) | 官方覆盖率 ≈ 95.44% | ✓ |
| `low_dirty_price` | `Bond_ExchangeQuote.LowDirtyPrice` | number(19,4) → float64 | True | 全价最低价 (元) | 官方覆盖率 ≈ 95.44% | ✓ |
| `turnover_rate` | `Bond_ExchangeQuote.TurnoverRate` | number(18,6) → float64 | True | 换手率 (%) | 官方覆盖率 100%. [注10] `换手率 = 成交量(百元面值) / 债券存量规模(百元) × 100%` | ✓ |
| `turnover_volume` | `Bond_ExchangeQuote.TurnoverVolume` | number(19,4) → float64 | True | 成交量 (百元面值) | 官方覆盖率 100%. **单位为"百元面值"**, 与股票 "股" 不同, 跨资产因子要做单位归一 | ✓ |
| `turnover_value` | `Bond_ExchangeQuote.TurnoverValue` | number(19,4) → float64 | True | 成交金额 (元) | 官方覆盖率 100% | ✓ |
| `turnover_deals` | `Bond_ExchangeQuote.TurnoverDeals` | number(19,4) → float64 | True | 成交笔数 (笔) | 官方覆盖率 ≈ 62.65%; 本地实测 2001 ≈ 28.8% / 2010 ≈ 26.2% / 2024 ≈ 61.4% — 早期数据覆盖率显著更低 | ✓ |
| `ytm_cl` | `Bond_ExchangeQuote.YTM_CL` | float → float64 | True | 收盘价到期收益率 (%) | **2024 年实测 100% 空** — 该字段在官方注释中位于"#开盘价指标 (以下字段已废弃)"分组之后, 是聚源旧版废弃字段; 新版 YTM 已迁移到 `Bond_Deriv` 表 (银行间) / 衍生指标表. 保留导出仅为向后兼容, **不要在新研究中作为 YTM 主源使用** — 需要 YTM 应另接 `Bond_Deriv` (银行间) 或 `Bond_Conv_Deriv` (转债) 等衍生表 | ✓ (但建议视为不可用) |

### B. 官方 `Bond_ExchangeQuote` 完整字段 (tid=781) — 未导出汇总

> 下表用于核对当前 SQL 仅导出 22 列 的取舍。`Bond_ExchangeQuote` 官方还包含完整的开盘/最高/最低/收盘四套 YTM / 麦氏久期 / 修正久期 / 凸度 / 利息回报 / 价格回报 衍生指标 (按 `YTM_OP` / `YTM_HI` / `YTM_LO` / `YTM_CL` 命名模式, 共约 40+ 列), 全部未导出。新版的债券衍生指标已转入 `Bond_Deriv` (tid=2436), 因此本单元主打"基础行情" (净价/全价/成交/换手), 衍生指标走专门单元。

#### B.1 基础字段 (本单元相关)

| 列名 (官方) | 类型 | 中文名 | 备注 | 是否导出 |
|---|---|---|---|---|
| `ID` | number(19) | ID | 物理主键, 业务用 `(bond_code, trading_day, exchange)` 替代 | ✗ |
| `InnerCode` | number(10) | 证券内部编码 | [注1] JOIN `Bond_Code.InnerCode` 取 `bond_code`/`bond_abbr` | ✗ (JOIN key) |
| `TradingDay` | date | 交易日期 | — | ✓ → `trading_day` |
| `AccruedInterest` | number(18,8) | 每百元应计利息 (元) | — | ✓ → `accrued_interest` |

#### B.2 净价四件套 (开/高/低/收) + 涨跌/振幅

| 列名 (官方) | 类型 | 中文名 | 备注 | 是否导出 |
|---|---|---|---|---|
| `PrevCloseNetPrice` | number(19,4) | 净价昨收盘 (元) | — | ✓ → `prev_close_net_price` |
| `OpenNetPrice` | number(19,4) | 净价开盘价 (元) | — | ✓ → `open_net_price` |
| `HighNetPrice` | number(19,4) | 净价最高价 (元) | — | ✓ → `high_net_price` |
| `LowNetPrice` | number(19,4) | 净价最低价 (元) | — | ✓ → `low_net_price` |
| `CloseNetPrice` | number(19,4) | 净价收盘价 (元) | — | ✓ → `close_net_price` |
| `AvgNetPrice` | number(19,4) | 净价均价 (元) | [注3] | ✓ → `avg_net_price` |
| `ChangePCT` | number(18,6) | 净价涨跌幅 (%) | [注4] | ✓ → `change_pct` |
| `NPVibrationRange` | number(18,6) | 净价振幅 (%) | [注5] `振幅=(最高价-最低价)/昨收盘×100` | ✗ |

#### B.3 全价四件套 (开/高/低/收) + 涨跌/振幅

| 列名 (官方) | 类型 | 中文名 | 备注 | 是否导出 |
|---|---|---|---|---|
| `PrevCloseDirtyPrice` | number(19,4) | 全价昨收盘 (元) | — | ✓ → `prev_close_dirty_price` |
| `OpenDirtyPrice` | number(19,4) | 全价开盘价 (元) | — | ✓ → `open_dirty_price` |
| `HighDirtyPrice` | number(19,4) | 全价最高价 (元) | — | ✓ → `high_dirty_price` |
| `LowDirtyPrice` | number(19,4) | 全价最低价 (元) | — | ✓ → `low_dirty_price` |
| `CloseDirtyPrice` | number(19,4) | 全价收盘价 (元) | — | ✓ → `close_dirty_price` |
| `AvgDirtyPrice` | number(19,4) | 全价均价 (元) | [注7] | ✗ |
| `ChangePCTDt` | number(18,6) | 全价涨跌幅 (%) | [注8] `全价涨跌幅 = [(应计利息+当日净价)-(昨应计利息+昨收盘)]×100/(昨应计利息+昨收盘)` | ✗ |
| `DPVibrationRange` | number(18,6) | 全价振幅 (%) | [注9] | ✗ |

#### B.4 成交情况

| 列名 (官方) | 类型 | 中文名 | 备注 | 是否导出 |
|---|---|---|---|---|
| `TurnoverRate` | number(18,6) | 换手率 (%) | [注10] | ✓ → `turnover_rate` |
| `TurnoverVolume` | number(19,4) | 成交量 (百元面值) | — | ✓ → `turnover_volume` |
| `TurnoverValue` | number(19,4) | 成交金额 (元) | — | ✓ → `turnover_value` |
| `TurnoverDeals` | number(19,4) | 成交笔数 (笔) | 官方覆盖率 62.65% | ✓ → `turnover_deals` |

#### B.5 相关指标 / 元字段

| 列名 (官方) | 类型 | 中文名 | 备注 | 是否导出 |
|---|---|---|---|---|
| `YrMat` | varchar2(100) | 剩余期限 | 官方覆盖率 100% (字符串表示, 如 "5.23"); 需数值剩余期限走 `Bond_Deriv.YearsToMaturity` | ✗ |
| `UpdateTime` | date | 更新时间 | 源表元数据 | ✗ |
| `JSID` | number(19) | JSID | 源表元数据 | ✗ |

#### B.6 已废弃衍生指标 (开/高/低/收 四套 × YTM / 久期 / 凸度 / 利息回报 / 价格回报, 约 40+ 列)

> 官方在 `#开盘价指标 (以下字段已废弃)` / `#最高价指标 (以下字段已废弃)` / `#最低价指标 (以下字段已废弃)` / `#收盘价指标 (以下字段已废弃)` 四个分组下保留了 `YTM_OP`/`Duration_OP`/`ModifiedDuration_OP`/`Convexity_OP`/`InterestReturn_OP`/`PriceReturn_OP` 及其 HI/LO/CL 对应版本 — 标识为"已废弃"。本单元仅导出 `YTM_CL` 作为兼容回看, **其余全部未导出**。

| 字段族 | 中文名样例 | 状态 | 是否导出 |
|---|---|---|---|
| `YTM_OP` / `YTM_HI` / `YTM_LO` | 开/高/低 价到期收益率 (%) | 官方已废弃 | ✗ |
| `YTM_CL` | 收盘价到期收益率 (%) | 官方已废弃, 本地保留兼容 (实测近年 100% 空) | ✓ → `ytm_cl` (建议视为不可用) |
| `Duration_OP/HI/LO/CL` | 各价位麦氏久期 | 官方已废弃 | ✗ |
| `ModifiedDuration_OP/HI/LO/CL` | 各价位修正久期 | 官方已废弃 | ✗ |
| `Convexity_OP/HI/LO/CL` | 各价位凸度 | 官方已废弃 | ✗ |
| `InterestReturn_OP/HI/LO/CL` | 各价位利息回报 (%) | 官方已废弃 | ✗ |
| `PriceReturn_OP/HI/LO/CL` | 各价位价格回报 (%) | 官方已废弃 | ✗ |

> ★ **新版替代**: 交易所债券衍生指标 (YTM / 久期 / 凸度 / DV01) 应通过 `Bond_Deriv` 表 (tid=2436, 见 `cn_bond_ib_deriv_1d` README 中的 B.5/B.6 节, 但其 WHERE 条件为 `SecuMarket=89` 即银行间; 交易所债券衍生需另建单元改 WHERE `SecuMarket IN (83, 90)`)。

### C. 维表 `Bond_Code` 取用字段

本单元 JOIN `Bond_Code` 仅取 3 个字段 (`SecuCode` / `SecuAbbr` / `SecuMarket`), 其余 34 列均未导出。需要发行人 / 债券分类 / 到期日 / 上市退市日期等属性时, 参考 `cn_bond_ib_deriv_1d/README.md` 的 C 节 (列出了 `Bond_Code` 37 列完整说明), 或另建静态债券字典单元。

JOIN 关键字段:

| 列名 | 类型 | 中文名 | 用途 | 是否导出 |
|---|---|---|---|---|
| `InnerCode` | number(10) | 债券内部编码 | JOIN key (与 `Bond_ExchangeQuote.InnerCode` 关联) | ✗ |
| `SecuCode` | varchar2(10) | 债券交易代码 | — | ✓ → `bond_code` |
| `SecuAbbr` | varchar2(100) | 债券简称 | — | ✓ → `bond_abbr` |
| `SecuMarket` | number(10) | 证券市场 | WHERE 过滤 + CASE 派生 `exchange` | ✗ (派生为 `exchange`) |

## 备注汇总

来源: 官方字典 `remark_no = 注N` 字段, 完整文本。

### `Bond_ExchangeQuote` 注

- **[注1] InnerCode 关联**: 证券内部编码 (`InnerCode`) — 与 `Bond_Code.InnerCode` 关联, 得到债券的交易代码、债券简称等。本单元已通过 SQL JOIN 完成此关联, 落地为 `bond_code`/`bond_abbr` 字段。
- **[注2] 净价与全价**: ① 国债以外的其他债券交易, 以及 2002-03-25 以前的国债交易, 均采用全价报价, 其对应的净价由公式 `净价=全价−应计利息` 计算得到; ② 2002-03-25 当天及以后交易的国债, 2008-10-13 当天及以后交易的企业债和可分离债, 均采用净价报价, 对应的全价由 `全价=净价+应计利息` 计算得到。
- **[注3] 净价均价 / 注 7 全价均价**: ① 报价为全价时, 成交金额也是全价成交金额, `全价均价=成交金额/成交量`, `净价均价=全价均价−应计利息`; ② 报价为净价时, 成交金额也为净价成交金额, `净价均价=成交金额/成交量`, `全价均价=净价均价+应计利息`。
- **[注4] 净价涨跌幅**: `涨跌幅 = (收盘价−昨收盘) / 昨收盘 × 100`。
- **[注5] 净价振幅 / 注 9 全价振幅**: `振幅 = (最高价−最低价) / 昨收盘 × 100`。
- **[注6] 全价** (与注 2 同口径, 重复说明全价/净价切换规则)。
- **[注8] 全价涨跌幅**: `全价涨跌幅 = [(应计利息+当日净价)−(昨应计利息+昨收盘)] × 100 / (昨应计利息+昨收盘)`。
- **[注10] 换手率**: `换手率 = 成交量(百元面值) / 债券存量规模(百元) × 100%`。

### `Bond_Code` 注 (摘要)

完整 13 条注释见 `cn_bond_ib_deriv_1d/README.md` 备注汇总节; 与本单元相关:

- [注1] `MainCode` 与发行债券对应, 跨市场不变。
- [注2] `InnerCode` 跨市场会产生多个, 一个市场对应一个 (本单元用 InnerCode 做 JOIN, 一个 SH/SZ 上市券对应一行)。
- [注5] `SecuMarket` 代码集: LB=201, DM 含 83-上交所 / 90-深交所 / 89-银行间 / 18-北交所 等。本单元 WHERE = `(83, 90)`。
- [注10] `InterestEndDate` 取值顺序: 实际到期日 → 债券截止日。可转债 (本单元不含): 停止转股日 → 实际到期日 → 期限截止日。
