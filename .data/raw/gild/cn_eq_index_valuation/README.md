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

# cn_eq_index_valuation — 指数估值衍生指标 (日频)

> 导航: [[raw/gild/README|← 聚源]] · [[raw/gild/FIELD_INDEX|字段索引]]

A 股及境内主要股票指数的日度估值衍生指标, 含 PE/PB/PS/PCF 多口径、股息率、风险溢价、PEG 等。

## 1. 数据来源

| 项 | 值 |
|---|---|
| 数据库 | 聚源 JYDB |
| 主表 | LC_IndexDerivative (table_id=2487) |
| 导出脚本 | gild_export.py (key=index_valuation) |

## 2. 覆盖范围

| 维度 | 范围 |
|---|---|
| 市场 | A 股/境内指数 (SH/SZ/OT, 港股指数未导出) |
| 时间 | 2000 ~ 至今 |
| 频率 | 日频 |

## 3. 数据组织形式

OTV (指数 x 交易日 x 多估值指标) — 单行 = (指数, 交易日) 对应 30 个估值指标列, 宽表形态。
、
## 5. 主键与唯一性

业务主键: `(secu_code, trading_day)` — 已验证无重复。

## 6. 注意事项

1. 港股指数缺失 — IndexCode >= 7 位 (HK_SecuMain) 当前未导出
2. exchange='OT' 涵盖港股/北交所/国际等, 仅 SH/SZ 明确区分
3. trading_day 含多日历并集 (含港股/全 A 等), 单年唯一日期数 > A 股标准交易日
4. _ExNeg 后缀字段为剔除负盈利成份股口径
5. PEG 空值规则: 归母净利润 TTM 为负且小于三年前时不计算

## 7. 数据量速览

| 指标 | 值 |
|---|---|
| 行数 | ~1,764,887 (2024 年, 7,433 个指数) |
| 列数 | 34 |

## 字段定义

**主键**: `(secu_code, trading_day)`

| 列名(官方) | 列名(本地) | 类型 | 可空 | 中文名 | 备注 | 是否导出 |
|---|---|---|---|---|---|---|
| ID | — | number(19) | NOT NULL | ID | 行主键, 业务无意义 | ❌ |
| IndexCode | (→ secu_code, secu_abbr, exchange) | number(10) | NOT NULL | 指数内部编码 | [注1] 当位数 < 7 位关联 `SecuMain.InnerCode` 取指数代码/简称; ≥ 7 位关联 `HK_SecuMain.InnerCode` (港股指数, **本地未导出**) | ✅ (JOIN 后丢弃) |
| TradingDay | trading_day | date | NOT NULL | 交易日 | — | ✅ |
| TotalMV | total_mv | number(19,4) | NULL | 指数总市值(元) | [注2] TotalMV=∑成份股最新总股本×收盘价 | ✅ |
| NegotiableMV | negotiable_mv | number(19,4) | NULL | 指数流通市值(元) | [注3] NegotiableMV=∑成份股最新流通股本×收盘价 | ✅ |
| FreeFloatMV | free_float_mv | number(19,4) | NULL | 指数自由流通市值(元) | — | ✅ |
| PE_TTM | pe_ttm | number(19,4) | NULL | 滚动市盈率 | [注4] PE_TTM=TotalMV/∑归母普通股东净利润TTM | ✅ |
| PE_LYR | pe_lyr | number(19,4) | NULL | 静态市盈率(LYR) | [注5] PE_LYR=TotalMV/∑最新年报归母普通股东净利润 | ✅ |
| PB_LF | pb_lf | number(19,4) | NULL | 市净率(LF) | [注6] PB_LF=TotalMV/∑最新归母普通股东权益 | ✅ |
| PB_MRQ | pb_mrq | number(19,4) | NULL | 市净率(MRQ) | [注7] PB_MRQ=TotalMV/∑最新报告期归母普通股东权益 | ✅ |
| PCF_LYR | pcf_lyr | number(19,4) | NULL | 静态市现率(LYR) | [注8] PCF_LYR=TotalMV/∑最新年报经营现金流量净额 | ✅ |
| PCF_TTM | pcf_ttm | number(19,4) | NULL | 滚动市现率 | [注9] PCF_TTM=TotalMV/∑经营现金流量净额TTM | ✅ |
| PS_LYR | ps_lyr | number(19,4) | NULL | 静态市销率(LYR) | [注10] PS_LYR=TotalMV/∑最新年报营业收入 | ✅ |
| PS_TTM | ps_ttm | number(19,4) | NULL | 滚动市销率 | [注11] PS_TTM=TotalMV/∑营业收入TTM | ✅ |
| DividendRatio | dividend_ratio | number(19,4) | NULL | 滚动股息率(%) | [注12] DividendRatio=∑近12个月成份股现金分红/∑成份股所在市场市值×100 | ✅ |
| DividendRatioLYR | dividend_ratio_lyr | number(19,4) | NULL | 静态股息率(%) | — | ✅ |
| DividendRatioLYR2 | dividend_ratio_lyr2 | number(19,4) | NULL | 静态股息率(报告期)(%) | — | ✅ |
| DividendRatio2 | dividend_ratio2 | number(19,4) | NULL | 滚动股息率(报告期)(%) | — | ✅ |
| PE_TTM_ExNeg | pe_ttm_ex_neg | number(19,4) | NULL | 滚动市盈率剔除负值 | — | ✅ |
| PE_LYR_ExNeg | pe_lyr_ex_neg | number(19,4) | NULL | 静态市盈率剔除负值 | — | ✅ |
| PB_LF_ExNeg | pb_lf_ex_neg | number(19,4) | NULL | 市净率(LF)剔除负值 | — | ✅ |
| PB_MRQ_ExNeg | pb_mrq_ex_neg | number(19,4) | NULL | 市净率(MRQ)剔除负值 | — | ✅ |
| PCF_LYR_ExNeg | pcf_lyr_ex_neg | number(19,4) | NULL | 静态市现率(LYR)剔除负值 | — | ✅ |
| PCF_TTM_ExNeg | pcf_ttm_ex_neg | number(19,4) | NULL | 滚动市现率剔除负值 | — | ✅ |
| RiskPremium | risk_premium | number(19,4) | NULL | 风险溢价(%) | [注13] RiskPremium=(1/PE_TTM − 十年期国债收益率)×100 | ✅ |
| RiskPremium_DivLYR | risk_premium_div_lyr | number(19,4) | NULL | 风险溢价(静态股息率)(%) | [注14] RiskPremium_DivLYR=DividendRatioLYR − 十年期国债收益率×100 | ✅ |
| RiskPremium_Div | risk_premium_div | number(19,4) | NULL | 风险溢价(滚动股息率)(%) | [注15] RiskPremium_Div=DividendRatio − 十年期国债收益率×100 | ✅ |
| RiskPremium1 | risk_premium_ratio | number(19,4) | NULL | 风险溢价(比值) | [注16] RiskPremium1=(1/PE_TTM)/十年期国债收益率 | ✅ |
| RiskPremium_DivLYR1 | risk_premium_div_lyr_ratio | number(19,4) | NULL | 风险溢价(静态股息率)(比值) | [注17] RiskPremium_DivLYR1=(DividendRatioLYR/100)/十年期国债收益率 | ✅ |
| RiskPremium_Div1 | risk_premium_div_ratio | number(19,4) | NULL | 风险溢价(滚动股息率)(比值) | [注18] RiskPremium_Div1=(DividendRatio/100)/十年期国债收益率 | ✅ |
| PEG | peg | number(19,4) | NULL | 历史PEG | [注19] PEG=PE_TTM/(近三年每股收益复合增长率×100); 当前年度指数成份归母净利润 TTM 为负, 且当前年度每股归母净利润 TTM 小于三年前的每股归母净利润 TTM 时, 该字段为空, 不进行计算 | ✅ |
| LossNC | loss_nc | number(10) | NULL | 指数亏损成份股数量 | [注20] LossNC=归母普通股东净利润 TTM 为负的成份证券数量 | ✅ |
| IndexNC | index_nc | number(10) | NULL | 指数成份股数量 | — | ✅ |
| InsertTime | — | date | NOT NULL | 发布时间 | 运维字段 (源表插入时间) | ❌ |
| UpdateTime | — | date | NOT NULL | 修改时间 | 运维字段 (源表修改时间) | ❌ |
| JSID | — | number(19) | NOT NULL | JSID | 聚源内部增量 ID | ❌ |

**SecuMain JOIN 派生字段** (经导出后实际落到 parquet):

| 列名(本地) | 类型 | 中文名 | 来源 |
|---|---|---|---|
| secu_code | str | 指数代码 | `SecuMain.SecuCode` (导出 SQL `WHERE SecuCategory = 4`) |
| secu_abbr | str | 指数简称 | `SecuMain.SecuAbbr` |
| exchange | str | 交易所标识 (SH/SZ/OT) | `CASE SecuMain.SecuMarket WHEN 83 THEN 'SH' WHEN 90 THEN 'SZ' ELSE 'OT' END` (见 [注2-SM]) |

## 备注汇总

LC_IndexDerivative 注释:
- **[注1]** 指数内部编码 (IndexCode): 当位数小于 7 位时, 与 `SecuMain.InnerCode` 关联得到指数代码、简称; 反之与 `HK_SecuMain.InnerCode` 关联得到港股指数代码、简称. **当前导出脚本仅 JOIN `SecuMain` (A 股 / 境内指数)**
- **[注2]** TotalMV=∑成份股最新总股本×收盘价
- **[注3]** NegotiableMV=∑成份股最新流通股本×收盘价
- **[注4-11]** PE/PB/PS/PCF 多口径公式 (见字段表)
- **[注12]** DividendRatio=∑近12个月成份股现金分红/∑成份股所在市场市值×100
- **[注13-18]** 风险溢价 6 种变体: 百分比 (差值, ×100) / 比值; 基于 PE_TTM 或股息率
- **[注19]** PEG 空值规则: 归母净利润 TTM 为负 ∧ 当前每股归母净利润 TTM < 三年前 → 不计算
- **[注20]** LossNC 仅统计归母普通股东 (优先股不计)

SecuMain 注释 (仅用到的字段):
- **[注2-SM]** SecuMarket 与 `CT_SystemConst.DM` 关联 (LB=201), 完整字典见 https://dd.gildata.com/#/tableShow/27/column 注2. 本表 SQL 仅显式映射 83=上交所 → 'SH', 90=深交所 → 'SZ', 其余统一归为 'OT' (含港交所 72 / 北交所 18 / 国际指数等)
- SecuCategory 字典完整定义在官方注释 [注3-SM] (LB=1177), 4 = 指数
