# 聚源债券数据表 (JYDB Bond)

一级分类 [106] 债券数据库，其中可转债信息在 [167] 可转债信息分组。

---

## 可转债基本信息

### Bond_ConBDBasicInfo (table_id=757) — 可转债基本信息

**所在分组**: [167] 可转债信息  
**数据范围**: 1991-08-11 至今，不定时更新  
**数据集**: `cn_bond_convert` → `.data/raw/gild/cn_bond_convert/all.parquet`  
**导出 key**: `bond_convert_basic`

**主键关联**:
- `Bond_ConBDBasicInfo.InnerCode` → `Bond_Code.InnerCode` (获取可转债交易代码/简称)
- `Bond_ConBDBasicInfo.StockInnerCode` → `SecuMain.InnerCode` (获取正股代码/简称)
- `Bond_ConBDBasicInfo.CompanyCode` → `LC_InstiArchive.CompanyCode` (获取发行人信息)

**注意**: 表中 `SecuCode` / `SecuAbbr` 字段是**对应基础股票**的代码，不是可转债本身的代码。债券代码需通过 `Bond_Code` 表获取。

**关键字段**:

| 字段 | 类型 | 含义 |
|------|------|------|
| InnerCode | number | 可转债内部代码 (关联 Bond_Code) |
| StockInnerCode | number | 正股内部代码 (关联 SecuMain) |
| SecuCode | varchar | **正股**证券代码 (非可转债代码) |
| SecuAbbr | varchar | **正股**证券简称 |
| LatestStatus | number | 1=发行中 / 2=存续中 / 3=已到期 / 4=发行失败 |
| StartDate | date | 起息日 |
| EndDate | date | 到期日 (债券期限截止日) |
| EarlyMaturityDate | date | 实际到期日 (提前到期时有值，优先于 EndDate) |
| ConvTermStartDate | date | **转换期起始日** |
| ConvTermEndDate | date | **转换期截止日** |
| LastConvDate | date | 最后转股日 |
| StopConvDate | date | 停止转股日 (提前到期) |
| LatestConvPrice | number | **最新转股价** |
| InitialConvPrice | number | 初始转股价 |
| MaturityMode | number | 到期退出方式 (1=转股/2=赎回/3=到期/4=回售) |
| LatestCouponRate | number | 最新票面利率 (%) |
| CreditRating | varchar | 初始债券信用级别 (如 AAA) |
| CallPriceEnd | number | 赎回价 (到期赎回) |

---

### Bond_Code (table_id=802) — 债券代码对照表

**所在分组**: [163] 债券基本资料  
**数据范围**: 1990-12-19 至今  

**用途**: 同一债券在不同市场有不同 InnerCode，Bond_Code 提供统一映射。
- `MainCode`: 统一内部编码 (不随交易市场变化)
- `InnerCode`: 债券内部编码 (一债一市场一 InnerCode)
- `SecuCode`: 债券交易代码 (如 "113050")
- `SecuAbbr`: 债券简称 (如 "南航转债")
- `SecuMarket`: 证券市场 (83=上交所, 90=深交所, 89=银行间等)

**过滤可转债交易所上市**: `SecuMarket IN (83, 90)` 且 JOIN Bond_ConBDBasicInfo

---

### Bond_ConBDConvertPrice (table_id=755) — 可转债转股价格变动

历次转股价变动记录 (含下修条款触发历史)。数据范围 1992-11-01 至今。  
未对接，如需 PIT 转股价历史可补充。

---

### Bond_ConBDCallInfo (table_id=764) — 可转债赎回信息

含赎回价及触发条件。数据范围 1992-11-19 至今。  
未对接，如需强赎触发判断可补充。

---

---

## 债券日度行情

### Bond_ExchangeQuote (table_id=781) — 交易所债券日度行情

**所在分组**: [169] 债券估值及交易行情  
**数据范围**: 1996年至今，日更新  
**数据集**: `bond_exchange_quote_1d` → `.data/raw/gild/cn_bond_quote_1d/{year}.parquet`  
**导出 key**: `bond_exchange_quote_1d`

**覆盖范围**: 所有在上交所/深交所上市的债券 — **国债/金融债/企业债/公司债/地方政府债/政金债等**。  
**不含**: 可转债（独立表 Bond_ConBDExchangeQuote）和回购。

**主键关联**:
- `Bond_ExchangeQuote.InnerCode` → `Bond_Code.InnerCode` (获取债券交易代码/简称)
- `Bond_Code.SecuMarket`: 83=上交所, 90=深交所

**关键字段** (落地后 snake_case):

| 字段 | 原始字段 | 说明 |
|------|---------|------|
| bond_code | Bond_Code.SecuCode | 债券交易代码 (如 019790) |
| bond_abbr | Bond_Code.SecuAbbr | 债券简称 (如 22国债10) |
| exchange | Bond_Code.SecuMarket | SH/SZ |
| trading_day | TradingDay | 交易日 |
| close_net_price | CloseNetPrice | 净价收盘价 (元, 面值100) |
| close_dirty_price | CloseDirtyPrice | 全价收盘价 (元) |
| accrued_interest | AccruedInterest | 应计利息 (元) |
| ytm_cl | YTM_CL | 收盘价到期收益率 (%) |
| turnover_volume | TurnoverVolume | 成交量 (百元面值) |
| turnover_value | TurnoverValue | 成交金额 (元) |

**报价规则注意**:
- 2002-03-25 之前: 国债全价报价; 2002-03-25 之后: 国债净价报价
- 2008-10-13 之后: 企业债/可分离债 净价报价
- 全价和净价关系: 全价 = 净价 + 应计利息

**数据量估算**: 约 800-1500 万行 / 1-2 GB zstd（全历史1996至今，存续品种日均约1K-2K只）

---

### Bond_ConBDExchangeQuote (table_id=762) — 可转债日度行情

**所在分组**: [167] 可转债信息  
**数据范围**: 1993-02-10 至今，日更新  
**数据集**: `bond_convert_quote_1d` → `.data/raw/gild/cn_bond_convert_quote_1d/{year}.parquet`  
**导出 key**: `bond_convert_quote_1d`

**覆盖范围**: 沪深交易所全部可转债 (含可交债、分离交易可转债、三板退债)。

**主键关联**:
- `Bond_ConBDExchangeQuote.InnerCode` → `Bond_Code.InnerCode` (获取转债交易代码/简称)
- `Bond_Code.SecuMarket`: 83=上交所, 90=深交所

**关键字段** (落地后 snake_case):

| 字段 | 原始字段 | 说明 |
|------|---------|------|
| bond_code | Bond_Code.SecuCode | 转债代码 (如 113050) |
| bond_abbr | Bond_Code.SecuAbbr | 转债简称 (如 南航转债) |
| exchange | Bond_Code.SecuMarket | SH/SZ |
| trading_day | TradingDay | 交易日 |
| close_price | ClosePrice | 收盘价 (全价, 元) |
| change_pct | ChangePCT | 涨跌幅 (%) |
| turnover_volume | TurnoverVolume | 成交量 (张; 1手=10张) |
| turnover_value | TurnoverValue | 成交金额 (元) |
| new_conv_price | NewConvetPrice | 最新转股价 (元) |
| stock_price | StockPrice | 正股当日收盘价 (元) |
| cb_convert_value | CBConvertValue | 转换价值 = 正股价×(100/转股价) |
| convert_premium_rate | ConvertPremiumRate | 转股溢价率 (%) |
| accrued_interest | AccruedInterest | 应计利息 (元) |

**BondNature 枚举**: 1=常规债券, 2=分离交易可转债, 3=本息分离交易债券, 4=可交换公司债券

**数据量估算**: 约 200-400 万行 / 200-400 MB zstd（历史发行约6K只，存续期2-5年）

---

## 其他债券基本资料

### Bond_BasicInfoN (table_id=1183) — 债券要素新表

覆盖所有债券 (除可转债)，含国债/金融债/企业债/短融/ABS 等。  
已对接: `cn_fi_index_basicinfo` 等 (通过 Bond_CBIndexQuote / Bond_IndexBasicInfo)。
