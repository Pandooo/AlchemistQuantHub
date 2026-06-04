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

# cn_cm_opt_iv — 商品期权日行情 + 隐含波动率

> 导航: [[raw/gild/README|← 聚源]] · [[raw/gild/FIELD_INDEX|字段索引]]

国内五大商品期货交易所全部商品期权日级行情: 收盘价/结算价/成交量/持仓量 + 聚源预计算 IV (BSM 反推), 按年分区.

## 1. 数据来源

| 项 | 值 |
|---|---|
| 数据库 | 聚源 JYDB |
| 主表 | Opt_DailyQuote (table_id=891) INNER JOIN Opt_OptionContract (table_id=887) |
| 导出脚本 | gild_export.py (key=cm_opt_iv) |

## 2. 覆盖范围

| 维度 | 范围 |
|---|---|
| 市场 | SHFE/INE/DCE/CZCE/GFEX 商品期货期权 (ULAType=3), IV IS NOT NULL |
| 时间 | 2017 年至今 (豆粕期权 2017-03-31 首发) |
| 频率 | 日频 (按年分区) |

## 3. 数据组织形式

**OTTV (Object x Time x Type x Value)** — Object=contract_code (期权合约), Time=trade_date. contract_type 区分认购(2)/认沽(3). 同标的多档行权价并存.

## 4. 主键与唯一性

业务主键: `(trade_date, contract_code)` — 实测零重复. 未保留聚源 InnerCode 列.

## 5. 注意事项

1. contract_type 编码为 2=认购/3=认沽 (非 1/2), 聚源 LB=1808
2. IV 口径差异: 郑商所按合约披露 (不同合约不同 IV); 大商所按品种披露 (同品种同 IV)
3. ATM IV 需 Python 端二次提取 (配合底层期货价找行权价最近合约)
4. trading_code 两种格式并存: SHFE 紧凑 (AG2402P5000) vs DCE 连字符 (M2501-C-2700)
5. 大商所 2020-01-01 口径切换: volume/open_interest 由双边改单边
6. 仅导出 IV IS NOT NULL 的行, 无成交无 IV 的新上市合约被过滤

## 6. 数据量速览

| 指标 | 值 |
|---|---|
| 行数 | 数百万 (全年度合计) |
| 列数 | 11 |
| 2024 年行数 | ~357 万 |
| 分区文件数 | 10 (2017-2026) |

## 字段定义

总计 11 列, 来自 `Opt_DailyQuote` (主) + `Opt_OptionContract` (JOIN). 列名(本地)是落库后的字段名, 列名(官方)是聚源原表字段名.

### 维度 (5 列, 主键 + 合约元信息)

| 列名(官方) | 列名(本地) | 类型 | 可空 | 中文名 | 备注 | 是否导出 |
|-----------|-----------|------|-----|-------|------|---------|
| TradingDate (Opt_DailyQuote) | trade_date | datetime[us] | 否 | 交易日 | Opt_DailyQuote.TradingDate, 改名为 trade_date | 是 |
| ContractCode (Opt_DailyQuote) | contract_code | int | 否 | 合约编码 | number(10). 主键之一. **不是** Opt_OptionContract.InnerCode (聚源永久唯一编号), 而是合约编码 (与交易所合约一一对应) | 是 |
| TradingCode (Opt_OptionContract) | trading_code | str | 是 | 合约交易代码 | varchar2(50). JOIN 取自合约总表. 两种格式并存 (见 "已知限制") | 是 |
| ULAName (Opt_OptionContract) | underlying_name | str | 是 | 标的名称 | varchar2(100). 商品期权下为 "<交易所前缀><品种><合约月份>合约" 形式, 如 "连豆粕2501合约" / "沪铜2412合约" | 是 |
| StrikePrice (Opt_OptionContract) | strike_price | float | 是 | 行权价格 | number(19,4) | 是 |

### 类型 (1 列, 认购/认沽)

| 列名(官方) | 列名(本地) | 类型 | 可空 | 中文名 | 备注 | 是否导出 |
|-----------|-----------|------|-----|-------|------|---------|
| ContractType (Opt_OptionContract) | contract_type | int | 是 | 合约种类 | [注1] 与 CT_SystemConst.DM 关联 (LB=1808 AND DM IN (2,3)): **2=认购 (Call), 3=认沽 (Put)** | 是 |

### 价格 (2 列)

| 列名(官方) | 列名(本地) | 类型 | 可空 | 中文名 | 备注 | 是否导出 |
|-----------|-----------|------|-----|-------|------|---------|
| ClosePrice | close_price | float | 是 | 收盘价 | number(19,4) | 是 |
| SettlePrice | settle_price | float | 是 | 结算价 | number(19,4). 期权策略回测优先用结算价 | 是 |

### 隐含波动率 (1 列)

| 列名(官方) | 列名(本地) | 类型 | 可空 | 中文名 | 备注 | 是否导出 |
|-----------|-----------|------|-----|-------|------|---------|
| ImpliedVolatility | implied_volatility | float | 是 | 隐含波动率 | [注2] number(18,8). 0-1 十进制. 郑商所按合约披露 (合约级 IV), 大商所按品种披露 (同一品种同一 IV) | 是 |

### 成交 (2 列)

| 列名(官方) | 列名(本地) | 类型 | 可空 | 中文名 | 备注 | 是否导出 |
|-----------|-----------|------|-----|-------|------|---------|
| Volume | volume | int | 是 | 成交量 (手) | [注3] 大商所 2020-01-01 起单边统计, 之前双边统计 | 是 |
| OpenInterest | open_interest | int | 是 | 持仓量 | [注4] 大商所 2020-01-01 起单边统计, 之前双边统计 | 是 |

### 未导出字段 (Opt_DailyQuote 原表存在, 本地未保留)

| 列名(官方) | 类型 | 中文名 | 不导出原因 |
|-----------|------|-------|----------|
| ID | number(19) | 主键 ID | 仅 DB 行主键, 无业务含义 |
| InnerCode (Opt_DailyQuote) | number(10) | 合约内部编码 | 已通过 ContractCode JOIN 拿到合约元信息, 未单独保留 InnerCode 列 (待补强项, 见 "已知限制") |
| PrevSettlePrice | number(19,4) | 前结算价 | 可由 settle_price.shift(1) 推导 |
| OpenPrice / HighPrice / LowPrice | number(19,4) | 开 / 高 / 低 | 期权回测多用 close / settle, OHL 暂未导出 |
| Turnover | number(19,4) | 成交额 (元) | 可由 close_price * volume * ContractSize 近似 |
| OpenInterestChange | number(19,4) | 持仓量变化 | 可由 open_interest.diff() 推导 |
| ExerciseQuantity | number(19,4) | 行权量 | 当前因子使用频率低, 未导出 |
| ChangeOF1 / ChangeOF2 | number(19,4) | 涨跌 1 / 涨跌 2 | 可由 close / settle 推导 |
| ChangePCT1 / ChangePCT2 | number(18,4) | 涨跌幅 1 / 涨跌幅 2 (%) | 同上 |
| UpdateTime | date | 更新时间 | DB 运维字段 |
| JSID | number(19) | JSID | DB 运维字段 |

### 未导出字段 (Opt_OptionContract 原表存在, 本地未保留)

| 列名(官方) | 类型 | 中文名 | 不导出原因 |
|-----------|------|-------|----------|
| ID / InnerCode / ContractCode (合约总表的) | number | 主键 / 编码 | 已通过 JOIN 取信息, 不重复 |
| ContractAbbr | varchar2(100) | 合约简称 | TradingCode 已含等价信息 |
| ULAInnerCode | number(10) | 标的内部编码 | [注5] 关联底层期货合约 (Fut_ContractMain.ContractInnerCode); 当前以 ULAName 字符串保留, 未导出 InnerCode (待补强) |
| VarietyULAInnerCode | number(10) | 品种标的内部编码 | 关联品种维度 (Opt_ULAContract), 当前未导出 |
| Exchange | number(10) | 交易所 | [注6] 已用 ULAName 前缀字 (沪/连/郑/粤) 隐式表示, 未单独导出 exchange_code 列 (待补强) |
| ULAType | number(10) | 合约品种类别 | 固定 = 3 (商品期货期权), WHERE 已过滤 |
| ContractSize | number(10) | 合约单位 | 期权合约乘数, 因子层若需金额计算请查 cn_cm_fut_contract 上游品种 |
| ContractSizeDimension | number(10) | 合约单位量纲 | 商品期权多为吨/桶, 同上 |
| ExerciseStyle | number(10) | 执行方式 | 商品期权多为美式 (DM=20), 当前未导出 |
| ContractState | number(10) | 合约状态 | 10=交易/11=停牌/12=摘牌, 当前未导出 (历史合约状态信息缺失) |
| ExpirationYear / ExpirationMonth / ExpirationDate | varchar2/date | 到期年/月/日 | 重要但当前未导出 (因子如需到期日距离, 建议补强) |
| LastTradingDate / ExerciseDate / SettlementDate | date | 最后交易日 / 行权日 / 交收日 | 同上 |
| ListingDate / ListingReason / ListingPrice | date/number | 挂牌日 / 挂牌原因 / 开盘参考价 | 同上 |
| ListingDayPC / ListingDayPF | number(19,4) | 挂牌日涨/跌停价 | 风控相关, 当前未导出 |
| IfAdjusted | number(10) | 是否调整 | 1=是 / 2=否. 历史调整合约需用此字段识别, 当前未导出 (除权除息标的下行权价 / 合约单位会被调整) |
| DelistingDate / DelistingReason | date/number | 摘牌日 / 摘牌原因 | 当前未导出 |
| IfReal | number(10) | 是否真实 | 1=是 / 3=测试. WHERE 应过滤 IfReal=1, 本地导出已隐含 (实测无测试合约) |
| UpdateTime / JSID | date/number | 更新时间 / JSID | DB 运维字段 |

## 备注汇总 (官方 [注])

源自 `Opt_DailyQuote` + `Opt_OptionContract` 字典:

- **[注1] (Opt_OptionContract.ContractType)** 与 `CT_SystemConst.DM` 关联 (LB=1808 AND DM IN (2,3)): **2=认购, 3=认沽**. 注意: 这是合约总表的 ContractType, 不是合约编码 ContractCode
- **[注2] (Opt_DailyQuote.ImpliedVolatility)** 郑商所是按实际合约披露的, 不同合约对应不同的隐含波动率; 大商所是按品种披露的, 同一品种的隐含波动率相同
- **[注3] (Opt_DailyQuote.Volume)** 大商所 2020-01-01 起单边统计, 2019-12-31 及之前双边统计
- **[注4] (Opt_DailyQuote.OpenInterest)** 大商所 2020-01-01 起单边统计, 2019-12-31 及之前双边统计
- **[注5] (Opt_OptionContract.ULAInnerCode)** 当 `ULAType=3` (商品期货期权) 时, 与 `Fut_ContractMain.ContractInnerCode` 关联得到标的期货合约基本信息; 与 `Fut_DailyQuote.InnerCode` 关联得到标的期货合约的每日行情
- **[注6] (Opt_OptionContract.Exchange)** 与 `CT_SystemConst.DM` 关联 (LB=201, DM IN (10,11,13,15,17)): **10=SHFE, 11=INE, 13=DCE, 15=CZCE, 17=GFEX**
- **(Opt_DailyQuote)** Turnover / OpenInterestChange / Volume / OpenInterest 在大商所 2020-01-01 起单边统计 (本表已采纳, 涉及 volume / open_interest 字段)
