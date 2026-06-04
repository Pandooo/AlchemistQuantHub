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

# cn_eq_opt_quote_1d — ETF / 股指期权日行情

> 导航: [[raw/gild/README|← 聚源]] · [[raw/gild/FIELD_INDEX|字段索引]]

上交所/深交所 ETF 期权与中金所股指期权的每日行情, 附合约静态信息 (行权价/到期日/标的等)。

## 1. 数据来源

| 项 | 值 |
|---|---|
| 数据库 | 聚源 JYDB |
| 主表 | Opt_DailyQuote (table_id=891) + Opt_OptionContract (table_id=887) |
| 导出脚本 | gild_export.py (key=eq_opt_quote_1d) |

## 2. 覆盖范围

| 维度 | 范围 |
|---|---|
| 市场 | ETF 期权 (50ETF/300ETF/500ETF/创业板/科创50) + 股指期权 (IO/HO/MO) |
| 时间 | 2015-02-09 ~ 至今 (50ETF 期权首日) |
| 频率 | 日频 |

## 3. 数据组织形式

宽表 — 每行 (contract_code, trade_date) 对应 11 个行情指标 + 17 个合约静态字段 + 枚举中文名。合约静态字段每日重复附着, 单年文件可独立消费。

## 5. 主键与唯一性

业务主键: `(contract_code, trade_date)` — 已验证 0 重复。

## 6. 注意事项

1. ula_code 在股指期权 (ULAType=4) 下为 NULL — 识别指数标的用 ula_name 或 trading_code 前缀 (HO/IO/MO)
2. contract_state 历史年份全为 12 (摘牌) — 历史活跃合约用 listing_date <= T <= delist_date 过滤
3. implied_volatility 来自交易所/聚源, 与自算 BSM IV 可能有口径差异
4. incr.parquet 与当年文件可能重叠, 应以 incr 为优先
5. 过滤条件: ULAType IN (2,4) + IfReal=1, 不含股票期权和商品期权

## 7. 数据量速览

| 指标 | 值 |
|---|---|
| 行数 | ~458,000 (2024 年) |
| 列数 | ~34 |

## 字段定义

### 表 1: 来自 `Opt_DailyQuote` (源 22 列, 本地导出 14 列, 缺 8 列)

| 列名(官方) | 列名(本地) | 类型 | 可空 | 中文名 | 备注 | 是否导出 |
|---|---|---|---|---|---|---|
| ID | — | number(19) | NOT NULL | ID | 行主键 (聚源内部) | ❌ |
| InnerCode | — (作为 JOIN 键消费) | number(10) | NOT NULL | 合约内部编码 | **[注 1]** 与 `Opt_OptionContract.InnerCode` 关联, 得到该期权合约基本信息. 本地导出端用作 JOIN 键, 未单独保留 (与合约表 `ULAInnerCode` 区分) | ❌ |
| TradingDate | trade_date | date | NOT NULL | 交易日期 | — | ✅ |
| ContractCode | contract_code | number(10) | NOT NULL | 合约编码 | 业务主键之一 | ✅ |
| PrevSettlePrice | prev_settle | number(19,4) | NULL | 前结算价 | — | ✅ |
| OpenPrice | open | number(19,4) | NULL | 开盘价 | 当日无成交时为 NaN | ✅ |
| HighPrice | high | number(19,4) | NULL | 最高价 | — | ✅ |
| LowPrice | low | number(19,4) | NULL | 最低价 | — | ✅ |
| ClosePrice | close | number(19,4) | NULL | 收盘价 | — | ✅ |
| SettlePrice | settle | number(19,4) | NULL | 结算价 | — | ✅ |
| Volume | volume | number(10) | NULL | 成交量(手) | **[注 2]** 大商所自 2020-01-01 起由双边改单边统计; 2019-12-31 之前为双边口径. ETF/股指期权 (本数据集) 不涉及大商所 | ✅ |
| Turnover | turnover | number(19,4) | NULL | 成交额(元) | **[注 3]** 同 [注 2] 的双边/单边统计口径切换 | ✅ |
| OpenInterest | open_interest | number(10) | NULL | 持仓量 | **[注 4]** 同 [注 2] 口径切换 | ✅ |
| OpenInterestChange | oi_change | number(19,4) | NULL | 持仓量变化(张/手) | **[注 5]** 同 [注 2] 口径切换 | ✅ |
| ExerciseQuantity | exercise_quantity | number(19,4) | NULL | 行权量 | value_rate=83.39%, 多数日为 NaN (非行权日) | ✅ |
| ChangeOF1 | — | number(19,4) | NULL | 涨跌1 | **[注 6]** 涨跌1 = 今收盘 − 昨结算. 可下游计算 | ❌ |
| ChangeOF2 | — | number(19,4) | NULL | 涨跌2 | **[注 7]** 涨跌2 = 今结算 − 昨结算. 可下游计算 | ❌ |
| ChangePCT1 | — | number(18,4) | NULL | 涨跌幅1(%) | **[注 8]** 涨跌幅1 = (今收盘 − 昨结算)/昨结算 × 100. 可下游计算 | ❌ |
| ChangePCT2 | — | number(18,4) | NULL | 涨跌幅2(%) | **[注 9]** 涨跌幅2 = (今结算 − 昨结算)/昨结算 × 100. 可下游计算 | ❌ |
| ImpliedVolatility | implied_volatility | number(18,8) | NULL | 隐含波动率 | **[注 10]** 郑商所按实际合约披露 (不同合约 IV 不同); 大商所按品种披露 (同品种 IV 相同). ETF/股指期权由各交易所自行披露, 与项目 `cn_cm_opt_iv/` 自算 IV 可能略有口径差 | ✅ |
| UpdateTime | — | date | NOT NULL | 更新时间 | 聚源 ETL 时间戳, 业务无关 | ❌ |
| JSID | — | number(19) | NOT NULL | JSID | 聚源内部增量水位标识 | ❌ |

### 表 2: 来自 `Opt_OptionContract` (源 33 列, 本地导出 15 列 + 1 衍生列 ula_code, 缺 17 列)

| 列名(官方) | 列名(本地) | 类型 | 可空 | 中文名 | 备注 | 是否导出 |
|---|---|---|---|---|---|---|
| ID | — | number(19) | NOT NULL | ID | 行主键 | ❌ |
| InnerCode | — (作 JOIN 键) | number(10) | NOT NULL | 合约内部编码 | 与 `Opt_DailyQuote.InnerCode` 关联 | ❌ |
| ContractCode | contract_code | number(10) | NOT NULL | 合约编码 | 同表 1 主键 | ✅ |
| TradingCode | trading_code | varchar2(50) | NULL | 合约交易代码 | 交易所撮合代码, 如 `510050C2412M02800` / `HO2401-C-2000` | ✅ |
| ContractAbbr | contract_abbr | varchar2(100) | NULL | 合约简称 | 中文, 如 `50ETF 购 12 月 2800` | ✅ |
| ULAInnerCode | ula_inner_code | number(10) | NULL | 标的内部编码 | **[注 1]** ULAType=1,2,4 → 关联 `SecuMain.InnerCode`; ULAType=3 (商品期货期权) → 关联 `Fut_ContractMain.ContractInnerCode`; ULAType=4 (股指期权) 还可关联 `LC_IndexBasicInfo.IndexCode` / `QT_IndexQuote.InnerCode`. 本地导出做了 `LEFT JOIN SecuMain ON sm.InnerCode = c.ULAInnerCode AND c.ULAType IN (1,2,4)` | ✅ |
| ULAName | ula_name | varchar2(100) | NULL | 标的名称 | 如 `50ETF` / `上证 50 指数` | ✅ |
| VarietyULAInnerCode | — | number(10) | NULL | 品种标的内部编码 | **[注 2]** 与 `Opt_ULAContract.ULAInnerCode` 关联得到品种描述 | ❌ |
| Exchange | exchange_code | number(10) | NULL | 交易所 | **[注 3]** 与 `CT_SystemConst.DM` 关联 (LB=201): 10-上期所, 11-上期能源, 13-大商所, 15-郑商所, 17-广期所, 51-中金所, 69-新交所, 83-上交所, 90-深交所. 本数据集仅出现 51 / 83 / 90 | ✅ |
| (派生: exchange_name) | exchange_name | varchar2 | NULL | 交易所名称 | SQL 端通过 LB=201 LEFT JOIN 回填中文名 | ✅ (派生) |
| ULAType | ula_type | number(10) | NULL | 合约品种类别 | **[注 4]** LB=1809: 1-股票期权, 2-ETF 期权, 3-商品期货期权, 4-股指期权. 本数据集仅 2 / 4 | ✅ |
| (派生: ula_type_name) | ula_type_name | varchar2 | NULL | 品种类别名称 | 同 [注 4] 回填 | ✅ (派生) |
| ContractType | contract_type | number(10) | NULL | 合约种类 | **[注 5]** LB=1808: 2-认购 (Call), 3-认沽 (Put) | ✅ |
| (派生: contract_type_name) | contract_type_name | varchar2 | NULL | 合约种类名称 | 同 [注 5] 回填 | ✅ (派生) |
| ContractSize | — | number(10) | NULL | 合约单位 | ETF 期权一般 10000 份, 股指期权由乘数定义. 未导出, 下游若需可在合约表查 | ❌ |
| ContractSizeDimension | — | number(10) | NULL | 合约单位量纲 | **[注 6]** LB=102: 8-千克, 12-吨, 26-份, 33-桶, 35-克. ETF/股指期权均为 26-份 | ❌ |
| ExerciseStyle | exercise_style | number(10) | NULL | 执行方式 | **[注 7]** LB=1320: 10-欧式, 20-美式, 30-百慕大式. 本数据集全为 10-欧式 (中国境内期权惯例) | ✅ |
| (派生: exercise_style_name) | exercise_style_name | varchar2 | NULL | 执行方式名称 | 同 [注 7] 回填 | ✅ (派生) |
| StrikePrice | strike_price | number(19,4) | NULL | 行权价格 | — | ✅ |
| ContractState | contract_state | number(10) | NULL | 合约状态 | **[注 8]** LB=1176: 10-交易, 11-停牌, 12-摘牌. 历史年份文件中, 因合约多已到期, 抽样 `2024` 全为 12 (摘牌); 仅当年 `2026.parquet` 与 `incr.parquet` 含 10 (交易中) | ✅ |
| ExpirationYear | — | varchar2(50) | NULL | 到期年 | 字符串, 可从 `expiration_date` 派生 | ❌ |
| ExpirationMonth | — | varchar2(50) | NULL | 到期月 | 同上 | ❌ |
| ExpirationDate | expiration_date | date | NULL | 到期日 | — | ✅ |
| LastTradingDate | last_trading_date | date | NULL | 最后交易日 | 通常等于 `expiration_date` (T 日) | ✅ |
| ExerciseDate | — | date | NULL | 行权日 | value_rate=17.17%, 多为空, 与 `last_trading_date` 通常重合 | ❌ |
| SettlementDate | — | date | NULL | 交收日期 | value_rate=9.84%, 多空 | ❌ |
| ListingDate | listing_date | date | NULL | 合约挂牌日期 | — | ✅ |
| ListingReason | — | number(10) | NULL | 挂牌原因 | **[注 9]** LB=1810: 1-价格波动, 2-合约到期, 3-合约调整, 4-合约无持仓, 5-合约终止上市, 6-除权, 7-除息, 8-新增标的, 9-合约新挂, 10-除息结束 | ❌ |
| ListingPrice | — | number(19,4) | NULL | 开盘参考价 | — | ❌ |
| ListingDayPC | — | number(19,4) | NULL | 挂牌日涨停价 | — | ❌ |
| ListingDayPF | — | number(19,4) | NULL | 挂牌日跌停价 | — | ❌ |
| IfAdjusted | — | number(10) | NULL | 是否调整 | **[注 10]** LB=999: 1-是, 2-否. 标的除权除息时合约会调整 (合约单位 / 行权价同步变更) | ❌ |
| DelistingDate | delist_date | date | NULL | 合约摘牌日期 | — | ✅ |
| DelistingReason | — | number(10) | NULL | 摘牌原因 | **[注 11]** LB=1810: 1-价格波动, 2-合约到期, 3-合约调整, 4-合约无持仓, 5-合约终止上市, 6-除权, 7-除息, 8-新增标的, 9-合约新挂, 10-除息结束 | ❌ |
| IfReal | — (作过滤条件) | number(10) | NULL | 是否真实 | **[注 12]** LB=999: 1-是, 3-测试合约. SQL 端固化 `IfReal=1`, 测试合约不入本地 | ❌ |
| UpdateTime | — | date | NOT NULL | 更新时间 | 聚源 ETL 时间戳 | ❌ |
| JSID | — | number(19) | NOT NULL | JSID | 增量水位 | ❌ |

### 表 3: 衍生列 (本地 SQL CASE 派生, 非聚源原字段)

| 列名(本地) | 类型 | 可空 | 中文名 | 派生逻辑 |
|---|---|---|---|---|
| ula_code | varchar2 | NULL | 标的证券代码 | `CASE WHEN ULAType IN (1,2) THEN sm.SecuCode \|\| (SecuMarket=83 ? '.SH' : SecuMarket=90 ? '.SZ' : '') ELSE NULL END` — 仅 ETF/股票期权填值 (如 `510050.SH`), **股指期权 (ULAType=4) 为 NULL** (因 `SecuMain` 不收录指数, 需 JOIN `LC_IndexBasicInfo`, 本地未做; 下游识别指数标的时用 `ula_name` 或 `trading_code` 前缀) |

## 备注汇总

> 所有 `[注 N]` 均来自聚源官方字典 (table_id=891 / 887), 此处为整理性汇总, 实际枚举值参见上述字段表。

**Opt_DailyQuote ([注 1] ~ [注 10])**

- **[注 1]** `InnerCode` → `Opt_OptionContract.InnerCode` (取得合约信息)
- **[注 2] ~ [注 5]** Volume / Turnover / OpenInterest / OpenInterestChange 的大商所双边/单边统计口径切换 (2020-01-01 起单边). 本数据集仅 SSE/SZSE/CFFEX, **不受影响**, 但保留官方原文以备核对.
- **[注 6] ~ [注 9]** ChangeOF1 / ChangeOF2 / ChangePCT1 / ChangePCT2 公式定义.
- **[注 10]** 隐含波动率披露口径 (郑商所按合约 / 大商所按品种).

**Opt_OptionContract ([注 1] ~ [注 12])**

- **[注 1]** `ULAInnerCode` 关联规则 (按 ULAType 路由到不同维表).
- **[注 2]** `VarietyULAInnerCode` → `Opt_ULAContract.ULAInnerCode`.
- **[注 3] ~ [注 11]** 共 9 个枚举字段的 `CT_SystemConst` 路由 (LB 编码 + DM 枚举值表). 本地导出 SQL 已 LEFT JOIN 回填 `MS` 中文名到 `*_name` 列, 下游无需再查.
- **[注 12]** `IfReal` 测试合约过滤 (本地 SQL 端固化为 1).
