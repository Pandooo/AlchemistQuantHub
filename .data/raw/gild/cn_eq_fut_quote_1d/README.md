---
matrix_schema:
  ann_date_col: trade_date
  biz_date_col: trade_date
  symbol_col: contract_code
  form: OTV
  field_roles:
    ann_date: trade_date
    biz_date: trade_date
    symbol: contract_code
---

# cn_eq_fut_quote_1d — 股指期货日行情

> 导航: [[raw/gild/README|← 聚源]] · [[raw/gild/FIELD_INDEX|字段索引]]

中金所 (CFFEX) 股指期货 IF/IH/IC/IM 全合约逐日行情, 含高开低收/结算/持仓量/成交量/基差/年化贴水率。

## 1. 数据来源

| 项 | 值 |
|---|---|
| 数据库 | 聚源 JYDB |
| 主表 | Fut_TradingQuote (table_id=957) + Fut_ContractMain (table_id=953) |
| 导出脚本 | gild_export.py (key=eq_fut_quote_1d) |

## 2. 覆盖范围

| 维度 | 范围 |
|---|---|
| 市场 | CFFEX 股指期货 (IF 2010-04+ / IH 2015-04+ / IC 2015-04+ / IM 2022-07+) |
| 时间 | 2010 ~ 至今 |
| 频率 | 日频 |

## 3. 数据组织形式

OTV (合约 x 交易日 x 行情值) — 一个 (contract_code, trade_date) 对应一行。多合约同日并排, 跨日纵向堆叠。

## 4. 主键与唯一性

业务主键: `(contract_code, trade_date)` — 已验证 0 重复。

## 5. 注意事项

1. 品种历史长度差异 — IF 自 2010, IH/IC 自 2015, IM 自 2022, 跨品种回测须掐起始日
2. basis/basis_annual_yield 为聚源计算字段, 自行推算可能有小差
3. main_contract_mark 仅 1 或 NULL (非主力日为 NULL, 不是 0)
4. 1997-2009 / 2027 为占位空表

## 6. 数据量速览

| 指标 | 值 |
|---|---|
| 行数 | ~7,744 (2024 年, 80 个合约) |
| 列数 | 27 |

## 字段定义

> 列名(官方) = 聚源源表/JOIN 列; 列名(本地) = parquet 列; **导出 Y/N** 标识是否落本地.

### A. Fut_TradingQuote (主表, 35 字段, 含 1 分组占位; 导出 21 列)

| 列名(官方) | 列名(本地) | 类型 | 可空 | 中文名 | 备注 | 是否导出 |
|---|---|---|---|---|---|---|
| ID | — | number(19) | N | ID | 内部主键 | N |
| ContractInnerCode | — | number(10) | N | 合约内部编码 | 注1, 与 Fut_ContractMain 关联取主表 | N (仅作 JOIN key, 不落) |
| TradingDay | trade_date | date | N | 交易日期 | 唯一性键 | Y |
| ContractCode | contract_code | varchar2(100) | Y | 合约代码 | 如 IF2410 | Y |
| ExchangeCode | exchange_code | number(10) | Y | 交易所代码 | 注2, =20 (CFFEX) | Y |
| OptionCode | underlying_inner_code | number(10) | Y | 合约标的 | 注3, ∈ {46,3145,4978,39144} | Y |
| SeriesFlag | series_flag | number(10) | Y | 合约序列标志 | 注4, 股指期货 1/2/3/4=当月/下月/隔季/下季 | Y |
| (分组) | — | — | — | 行情数据 | 分组占位行, 无实际字段 | N |
| PrevSettlePrice | prev_settle | number(19,4) | Y | 前结算 | — | Y |
| PrevClosePrice | prev_close | number(19,4) | Y | 前收盘 | — | Y |
| OpenPrice | open | number(19,4) | Y | 开盘价 | — | Y |
| HighPrice | high | number(19,4) | Y | 最高价 | — | Y |
| LowPrice | low | number(19,4) | Y | 最低价 | — | Y |
| ClosePrice | close | number(19,4) | Y | 收盘价 | — | Y |
| ChangeOfCTPS | change_from_prev_settle | number(19,4) | Y | 收盘较前结算涨跌 | — | Y |
| ChangePCTCTPS | change_pct_from_prev_settle | number(18,10) | Y | 收盘较前结算涨跌幅(%) | — | Y |
| ChangeOfClosePrice | — | number(19,4) | Y | 收盘价涨跌 | 可由 close − prev_close 推算 | N |
| ChangePCTClosePrice | — | number(18,10) | Y | 收盘价涨跌幅(%) | 同上 | N |
| SettlePrice | settle | number(19,4) | Y | 结算价 | — | Y |
| ChangeOfSettPrice | — | number(19,4) | Y | 结算价涨跌 | 可由 settle − prev_settle 推算 | N |
| ChangePCTSettPrice | — | number(18,10) | Y | 结算价涨跌幅(%) | 同上 | N |
| OpenInterest | open_interest | number(18,4) | Y | 持仓量(手) | — | Y |
| ChangeOfOpenInterest | oi_change | number(18,4) | Y | 持仓量变化(手) | — | Y |
| ChangePCTOpenInterest | — | number(18,10) | Y | 持仓量变化幅度(%) | 可由 oi_change / prev_oi 推算 | N |
| TurnoverVolume | volume | number(18,4) | Y | 成交量(手) | — | Y |
| ChangeOfTurnoverVolume | — | number(18,4) | Y | 成交量变化(手) | — | N |
| ChangePCTTurnoverVolume | — | number(18,10) | Y | 成交量变化幅度(%) | — | N |
| TurnoverValue | turnover | number(19,4) | Y | 成交金额(元) | — | Y |
| ChangeOfTurnoverValue | — | number(19,4) | Y | 成交金额变化(元) | — | N |
| ChangePCTTurnoverValue | — | number(18,10) | Y | 成交金额变化幅度(%) | — | N |
| MainContractMark | main_contract_mark | number(10) | Y | 主力标志 | 注5, 1=主力, NULL=非主力 | Y |
| BasisValue | basis | number(18,4) | Y | 基差 | 注6, 股指=期货 close − 现货 close | Y |
| BasisAnnualYield | basis_annual_yield | number(18,10) | Y | 年化贴水率(%) | 注7, =基差/现货 close 年化 | Y |
| UpdateTime | — | date | N | 更新时间 | 数据库写入时间, 非业务字段 | N |
| JSID | — | number(19) | N | JSID | 聚源内部 SCN | N |

### B. Fut_ContractMain (合约主表 JOIN, 仅取 3 列)

| 列名(官方) | 列名(本地) | 类型 | 可空 | 中文名 | 备注 | 是否导出 |
|---|---|---|---|---|---|---|
| ContractInnerCode | — | number(10) | N | 合约内部编码 | 仅作 JOIN key | N |
| EffectiveDate | listing_date | date | Y | 生效日期 (合约上市日) | — | Y |
| LastTradingDate | last_trading_date | date | Y | 最后交易日 | — | Y |
| DeliveryDate | delivery_date | date | Y | 交割日期 | — | Y |

> 合约主表 53 列其它字段 (ContractAbbr / ContractName / ContractType / ListedState / 保证金 / 涨跌停参数 / 交易单位 等) 当前未落本地; 需要时可加 JOIN.

### C. CT_SystemConst (LB=1324, 交易所字典 JOIN)

| 列名(官方) | 列名(本地) | 类型 | 可空 | 中文名 | 备注 | 是否导出 |
|---|---|---|---|---|---|---|
| MS | exchange_name | varchar2 | — | 描述文本 | 注2, 20 → "中国金融期货交易所" | Y |

### D. SecuMain (证券主表 JOIN, 标的指数)

| 列名(官方) | 列名(本地) | 类型 | 可空 | 中文名 | 备注 | 是否导出 |
|---|---|---|---|---|---|---|
| InnerCode | — | number | N | 证券内部编码 | JOIN key = q.OptionCode | N |
| SecuCode | underlying_code | varchar2 | — | 证券代码 | 如 000300 | Y |
| SecuAbbr | underlying_name | varchar2 | — | 证券简称 | 如 沪深300 | Y |

### 字段覆盖统计

- **官方主表 Fut_TradingQuote**: 35 行 (1 分组占位 + 34 真实列) → 本地导出 21 列
- **未导出主表字段 (13 列)**: ID, ContractInnerCode (仅 JOIN), ChangeOfClosePrice, ChangePCTClosePrice, ChangeOfSettPrice, ChangePCTSettPrice, ChangePCTOpenInterest, ChangeOfTurnoverVolume, ChangePCTTurnoverVolume, ChangeOfTurnoverValue, ChangePCTTurnoverValue, UpdateTime, JSID
- **JOIN 补字段**: 6 列 (listing_date / last_trading_date / delivery_date + exchange_name + underlying_code / underlying_name)
- **本地总列数**: 27 列 (21 主表导出 + 6 JOIN 补) — 与 2010/2022/2024 parquet 实测一致

## 备注汇总

| 注号 | 来源字段 | 内容 |
|------|---------|------|
| 注1 | Fut_TradingQuote.ContractInnerCode | 与 Fut_ContractMain.ContractInnerCode 关联得合约基础信息 (本地 SQL 已 JOIN 取 EffectiveDate/LastTradingDate/DeliveryDate) |
| 注2 | Fut_TradingQuote.ExchangeCode | 关联 CT_SystemConst (LB=1324) DM 字段, 20=中国金融期货交易所 |
| 注3 | Fut_TradingQuote.OptionCode | 股指期货品种当 OptionCode ∈ (46, 3145, 4978, 39144) 时与 SecuMain.InnerCode 关联: 46=上证50, 3145=沪深300, 4978=中证500, 39144=中证1000. 当 OptionCode ∈ (501, 502, 503, 504) 时关联 CT_Product, 对应国债期货 (本目录已过滤掉, 仅留股指 4 品种) |
| 注4 | Fut_TradingQuote.SeriesFlag | 股指期货: 1=当月 / 2=下月 / 3=隔季 / 4=下季 (国债期货: 1=当季 / 2=下季 / 3=隔季, 本目录无国债) |
| 注5 | Fut_TradingQuote.MainContractMark | 1=主力. 选取规则: 同交易日同交易所同品种, 先持仓量最大, 持仓量并列则成交量最大, 成交量并列则交割时间最近 |
| 注6 | Fut_TradingQuote.BasisValue | 股指期货基差 = 期货市场收盘价 − 现货市场收盘价 |
| 注7 | Fut_TradingQuote.BasisAnnualYield | 年化贴水率 = 基差 / 现货收盘价 年化 (聚源端计算) |
