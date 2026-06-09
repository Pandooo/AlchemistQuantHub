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

# cn_eq_opt_greeks_1d — ETF / 股指期权每日希腊字母

> 导航: [[raw/gild/README|← 聚源]] · [[raw/gild/FIELD_INDEX|字段索引]]

ETF 期权与股指期权的盘后每日 Greeks (Delta/Gamma/Vega/Theta/Rho), 配套 cn_eq_opt_quote_1d 使用。

## 1. 数据来源

| 项 | 值 |
|---|---|
| 数据库 | 聚源 JYDB |
| 主表 | Opt_DailyGreeks (table_id=893) + Opt_OptionContract (table_id=887) |
| 导出脚本 | gild_export.py (key=eq_opt_greeks_1d) |

## 2. 覆盖范围

| 维度 | 范围 |
|---|---|
| 市场 | ETF 期权 (50ETF/300ETF 等) + 股指期权 (IO/HO/MO) |
| 时间 | 2015-02-09 ~ 至今 |
| 频率 | 日频 |

## 3. 数据组织形式

宽表 — 每行 (contract_code, trade_date) 对应 5 个 Greeks + 12 个合约维度字段。与 cn_eq_opt_quote_1d 主键完全对齐, 可零成本左连接。

## 5. 主键与唯一性

业务主键: `(contract_code, trade_date)` — 已验证 0 重复。

## 6. 注意事项

1. 股指期权 (ula_type=4) 仅有 Delta — Gamma/Vega/Theta/Rho 全为 NaN (交易所/聚源披露口径限制)
2. ula_code 在股指期权下为 NULL — 用 ula_name 或 trading_code 前缀识别指数标的
3. 不含商品期权 (ula_type=3) — SQL 固化 ULAType IN (2,4)
4. 源表无 ImpliedVolatility — IV 在姐妹单元 cn_eq_opt_quote_1d 或自算
5. incr.parquet 与当年文件可能重叠, 以 incr 为优先

## 7. 数据量速览

| 指标 | 值 |
|---|---|
| 行数 | ~454,062 (2024 年) |
| 列数 | ~20 |

## 字段定义

### 表 1: 来自 `Opt_DailyGreeks` (源 14 列, 本地导出 7 列, 缺 7 列)

| 列名(官方) | 列名(本地) | 类型 | 可空 | 中文名 | 备注 | 是否导出 |
|---|---|---|---|---|---|---|
| ID | — | number(19) | NOT NULL | ID | 行主键 (聚源内部) | ❌ |
| InfoPubDate | info_pub_date | date | NULL | 信息发布日期 | 通常 = `trade_date + 1` (T+1 盘后披露); value_rate=99.36% | ✅ |
| InnerCode | — (作为 JOIN 键消费) | number(10) | NOT NULL | 合约内部编码 | **[注 1]** 与 `Opt_OptionContract.InnerCode` 关联取合约基本信息. 本地导出端用作 JOIN 键, 未单独保留 | ❌ |
| ContractCode | contract_code | number(10) | NOT NULL | 合约编码 | 业务主键之一 | ✅ |
| TradingDate | trade_date | date | NOT NULL | 交易日期 | 业务主键之一 | ✅ |
| TradingCode | trading_code | varchar2(50) | NULL | 合约交易代码 | 交易所撮合代码, 如 `510050C2403A02750` / `IO2406-C-3500` | ✅ |
| ContractAbbr | contract_abbr | varchar2(100) | NULL | 合约简称 | 中文, 如 `50ETF购3月2706A` / `沪深300股指期权2406购3500` | ✅ |
| Delta | delta | number(19,4) | NULL | Delta | **[注 2]** 标的价格变动对期权价格的一阶敏感度. 源表 value_rate=100%, 全品种均披露 | ✅ |
| Theta | theta | number(19,4) | NULL | Theta | **[注 3]** 时间衰减系数 (单位时间对期权价格的影响). 源表 value_rate=6.2%, **仅 ETF 期权 (ula_type=2) 披露, 股指期权 (ula_type=4) / 商品期权 (ula_type=3) 在源表为空** (本地确认 2024 数据: ula_type=4 时本列 100% NaN) | ✅ |
| Gamma | gamma | number(19,4) | NULL | Gamma | **[注 4]** Delta 对标的价格的二阶敏感度. 同 [注 3], 仅 ETF 期权披露 | ✅ |
| Vega | vega | number(19,4) | NULL | Vega | **[注 5]** 期权价格对隐含波动率的敏感度. 同 [注 3], 仅 ETF 期权披露 | ✅ |
| Rho | rho | number(19,4) | NULL | Rho | **[注 6]** 期权价格对无风险利率的敏感度. 同 [注 3], 仅 ETF 期权披露 | ✅ |
| UpdateTime | — | date | NOT NULL | 更新时间 | 聚源 ETL 时间戳, 业务无关 | ❌ |
| JSID | — | number(19) | NOT NULL | JSID | 聚源内部增量水位标识 | ❌ |

### 表 2: 来自 `Opt_OptionContract` (源 33 列, 本地导出 7 列 + 1 衍生列 ula_code, 缺 25 列)

> 本单元仅取**对 Greeks 解读必需**的合约维度 (品种类型 / 标的 / 行权价 / 到期日); 完整合约静态字段 (`contract_state` / `listing_date` / `delist_date` / `last_trading_date` 等) 见姐妹单元 `cn_eq_opt_quote_1d/`.

| 列名(官方) | 列名(本地) | 类型 | 可空 | 中文名 | 备注 | 是否导出 |
|---|---|---|---|---|---|---|
| ULAInnerCode | ula_inner_code | number(10) | NULL | 标的内部编码 | **[注 7]** ULAType=1,2,4 → 关联 `SecuMain.InnerCode`; ULAType=3 → 关联 `Fut_ContractMain.ContractInnerCode`. 本地导出做了 `LEFT JOIN SecuMain ON sm.InnerCode = c.ULAInnerCode AND c.ULAType IN (1,2,4)` | ✅ |
| ULAName | ula_name | varchar2(100) | NULL | 标的名称 | 如 `50ETF` / `上证50指数` / `中证1000指数` | ✅ |
| ULAType | ula_type | number(10) | NULL | 合约品种类别 | **[注 8]** LB=1809: 1-股票期权, 2-ETF 期权, 3-商品期货期权, 4-股指期权. 本数据集仅 2 / 4 | ✅ |
| (派生: ula_type_name) | ula_type_name | varchar2 | NULL | 品种类别名称 | SQL 端 LEFT JOIN `CT_SystemConst` (LB=1809) 回填 | ✅ (派生) |
| ContractType | contract_type | number(10) | NULL | 合约种类 | **[注 9]** LB=1808: 2-认购 (Call), 3-认沽 (Put) | ✅ |
| (派生: contract_type_name) | contract_type_name | varchar2 | NULL | 合约种类名称 | SQL 端 LEFT JOIN `CT_SystemConst` (LB=1808) 回填 | ✅ (派生) |
| StrikePrice | strike_price | number(19,4) | NULL | 行权价格 | — | ✅ |
| ExpirationDate | expiration_date | date | NULL | 到期日 | — | ✅ |
| ContractCode | (已在表 1 列出) | number(10) | NOT NULL | 合约编码 | JOIN 键, 一致性已校验 | ✅ |
| IfReal | — (作过滤条件) | number(10) | NULL | 是否真实 | SQL 端固化 `IfReal=1` (剔除测试合约) | ❌ |
| (其余 25 列见 cn_eq_opt_quote_1d) | — | — | — | — | 本单元不重复导出, 需要时按 `contract_code` 左连 | ❌ |

### 表 3: 衍生列 (本地 SQL CASE 派生, 非聚源原字段)

| 列名(本地) | 类型 | 可空 | 中文名 | 派生逻辑 |
|---|---|---|---|---|
| ula_code | varchar2 | NULL | 标的证券代码 | `CASE WHEN ULAType IN (1,2) THEN sm.SecuCode \|\| (SecuMarket=83 ? '.SH' : SecuMarket=90 ? '.SZ' : '') ELSE NULL END` — 仅 ETF/股票期权填值 (如 `510050.SH`), **股指期权 (ULAType=4) 为 NULL** (`SecuMain` 不收录指数, 下游识别指数标的时用 `ula_name` 或 `trading_code` 前缀 `IO` / `HO` / `MO`) |

## 备注汇总

> 所有 `[注 N]` 均来自聚源官方字典 (table_id=893 / 887), 此处为整理性汇总.

**Opt_DailyGreeks ([注 1] ~ [注 6])**

- **[注 1]** `InnerCode` → `Opt_OptionContract.InnerCode` (取合约信息)
- **[注 2]** `Delta` — 源表 value_rate=100%, 全品种 (ETF期权 / 股指期权 / 商品期权) 均披露
- **[注 3] ~ [注 6]** `Theta` / `Gamma` / `Vega` / `Rho` — 源表 value_rate=6.2%, **仅 SSE/SZSE ETF 期权 (ula_type=2) 披露**. 股指期权 (ula_type=4) 与商品期权 (ula_type=3) 在源表中这 4 列为空 (本地 2024 抽样: ula_type=4 时 Gamma/Vega/Theta/Rho 100% NaN). 这是聚源/交易所披露口径限制, 不是本地导出问题

**Opt_OptionContract ([注 7] ~ [注 9])**

- **[注 7]** `ULAInnerCode` 关联规则 (按 ULAType 路由到不同维表)
- **[注 8]** ULAType 枚举 (LB=1809): 1-股票期权, 2-ETF 期权, 3-商品期货期权, 4-股指期权
- **[注 9]** ContractType 枚举 (LB=1808): 2-认购 (Call), 3-认沽 (Put)
