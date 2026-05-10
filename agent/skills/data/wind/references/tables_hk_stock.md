# Wind 港股数据表

> Wind 港股数据覆盖：基本信息 + 三大财务报表 (GSD)，共 4 张表。
> **注意**：Wind 港股没有独立的财务指标 / 财务衍生指标表（对比 A 股的 AShareFinancialIndicator / AShareFinancialderivative）。
> 港股衍生指标（如 ROE/EPS/PE 等）如需使用，建议走聚源 (gild) 的 `hk_eq_stock_fininfo/fin_index` 或 `hk_eq_stock_valuation_1d`。

## 编码关键点

| 表 | 业务主键 | 含 WindCode | 备注 |
|----|---------|------------|------|
| HKShareDescription | S_INFO_WINDCODE | ✅ | 基本信息，OV 结构 |
| HKGSDBalanceSheet | S_INFO_COMPCODE + REPORT_PERIOD + REPORT_TYPE + STATEMENT_TYPE | ❌ | 需 JOIN HKShareDescription 拿 wind_code |
| HKGSDIncome | S_INFO_COMPCODE + BEGIN_DT + END_DT + REPORT_TYPE + STATEMENT_TYPE | ❌ | 需 JOIN HKShareDescription 拿 wind_code |
| HKGSDCashFlow | S_INFO_COMPCODE + BEGIN_DT + END_DT + REPORT_TYPE + STATEMENT_TYPE | ❌ | 需 JOIN HKShareDescription 拿 wind_code |

> **与 A 股的差异**: A 股 wind 表除 AShareFinancialderivative 外均直接含 S_INFO_WINDCODE。港股 HKGSD 三表均仅有 S_INFO_COMPCODE（与 A 股 fin_derivative 一致），导出时不 JOIN，下游自行关联 hk_eq_stock_basicinfo。

## HKShareDescription — 港股基本信息 (OV)

- **数据库**: 中国香港股票数据库
- **模块**: 香港股票-基础信息
- **历史长度**: 15+ 年
- **披露频率**: 日
- **业务主键**: S_INFO_WINDCODE
- **字段数**: 27

### 核心字段

| Wind 字段 | 中文名 | 类型 | 说明 |
|-----------|--------|------|------|
| S_INFO_WINDCODE | Wind 代码 | VARCHAR2(40) | 如 `00700.HK`, `H02347.HK` |
| S_INFO_CODE | 交易代码 | VARCHAR2(40) | 纯数字代码 |
| S_INFO_ISINCODE | ISIN 代码 | VARCHAR2(40) | 国际证券识别码 (59% 有值) |
| S_INFO_NAME | 证券中文简称 | VARCHAR2(100) | |
| S_INFO_NAME_ENG | 证券英文简称 | VARCHAR2(200) | 64% 有值 |
| S_INFO_FULLNAME | 证券中文全称 | VARCHAR2(500) | |
| S_INFO_FULLNAME_ENG | 证券英文全称 | VARCHAR2(200) | 64% 有值 |
| SECURITYCLASS | 品种大类代码 | NUMBER(9,0) | |
| SECURITYSUBCLASS | 品种细类代码 | NUMBER(9,0) | |
| SECURITYTYPE | 品种类型 (兼容) | VARCHAR2(20) | 如 `ORD` (普通股) |
| S_INFO_COUNTRYCODE | 国家及地区代码 | VARCHAR2(10) | `HK` |
| S_INFO_EXCHANGE_ENG | 交易所英文简称 | VARCHAR2(40) | `HKEX` |
| S_INFO_EXCHANGE | 交易所名称 | VARCHAR2(100) | `香港联交所` |
| S_INFO_LISTBOARD | 上市板 | VARCHAR2(10) | `主板` / `创业板` |
| S_INFO_COMPCODE | 公司 id | VARCHAR2(10) | ⭐ JOIN 财务表的主键 |
| S_INFO_STATUS | 存续状态 | NUMBER(9,0) | 101003000 = 上市 |
| CRNCY_CODE | 交易币种 | VARCHAR2(10) | `HKD` |
| S_INFO_PAR | 面值 | NUMBER(26,10) | 1% 有值 |
| MIN_PRC_CHG_UNIT | 最小价格变动单位 | NUMBER(24,8) | |
| S_INFO_UNITPERLOT | 每手数量 | NUMBER(20,4) | |
| S_INFO_LISTDATE | 开始交易日期 | VARCHAR2(8) | YYYYMMDD |
| S_INFO_DELISTDATE | 终止上市日期 | VARCHAR2(8) | YYYYMMDD |
| S_INFO_LISTPRICE | 挂牌价 | NUMBER(24,8) | |
| IS_HKSC | 是否在港股通范围内 | NUMBER(5,0) | 0/1 |
| ISTEMPORARYSYMBOL | 是否并行代码 | NUMBER(5,0) | 0/1 |
| IS_H | 是否是 H 股 | NUMBER(1,0) | 0/1 |
| S_INFO_PINYIN | 简称拼音 | VARCHAR2(40) | |

## HKGSDBalanceSheet — 港股资产负债表 (GSD)

- **数据库**: 中国香港股票数据库
- **模块**: 香港股票-财务报表 GSD
- **历史长度**: 15+ 年
- **披露频率**: 季（实际主要为半年/年报，少量季报）
- **年更新**: 约 1.09 万行/年
- **业务主键**: S_INFO_COMPCODE + REPORT_PERIOD + REPORT_TYPE + STATEMENT_TYPE
- **字段数**: 74

### 关键字段分组

**主键 + 元信息**
- S_INFO_COMPCODE (公司 id)
- ANN_DT (首次公告日期)
- REPORT_PERIOD (截至日期)
- REPORT_TYPE (报告类型代码)
- STATEMENT_TYPE (报表类型代码)
- CRNCY_CODE (货币代码)

**资产**
- TOT_ASSETS (总资产), TOT_CUR_ASSETS (流动资产合计), NON_CUR_ASSETS (非流动资产合计)
- CASH_CASH_EQU (现金及现金等价物), TRADABLE_FIN_ASSETS (短期投资), OTH_SHORT_INV
- AR_TOTAL (应收款项合计), STM_BS (应收账款及票据), OTH_RCV, INVENTORIES
- OTH_CUR_ASSETS, NET_OTH_FIX_ASSETS (固定资产净值), EQUITY_INV, HELD_TO_MTY_INVEST
- AVAIL_FOR_SALE_INV, OTH_LONG_INV, GOODWILL_INTANG_ASSETS, GOODWILL
- RIGHT_LAND_USAGE (租赁土地), OTH_NONCURRENT_ASSETS

**负债**
- TOTAL_LIABILITIES (总负债), CUR_LIAB, NON_CUR_LIAB
- AP_NOTE (应付账款及票据), TAXES_SURCHARGES_PAYABLE, TRADABLE_FIN_LIAB
- STLOANS_LTLOANS_CURDUE (短期借贷及长期借贷当期到期部分), OTH_CUR_LIAB
- LT_BORROW (长期借贷), OTH_NON_CUR_LIAB

**股东权益**
- TOT_SHRHLDR_EQY, TOT_COM_EQUITY, PARSH_INT, MINORITY_INT
- PRFSHARE (优先股), COMSHARE (普通股股本), RESERVE, PREMIUM_STOCK, RETAINED_EARN
- OTH_RESERVE, TREASURYSHARE, OTH_COM_INCOME
- TOT_LIAB_EQY (总负债及总权益)

**金融机构专属**
- CASH_INTER_BAL (现金及同业结存), DUE_BANK, NET_LOANS, DEPOSIT_BANK, FUNDS_LENT
- MORT_SEC, SALE_LOAN, TOT_DEPOSITS, LOANS_OTH_BANKS, SECURED_FIN

**保险公司专属**
- REINSUR_PAY, REINSUR_RECE, INSUR_PRE_REC, DEFER_COST, INSUR_LIAB, INVEST_LIAB

**其他**
- OTH_INV, OTH_ASSETS, OTH_LIAB, S_INFO_COMPTYPE (公司类型代码), S_MEMO (备注)
- PARSH_INT_SUSTAINABLE_BOND, MINORITY_INT_SUSTAINABLE_BOND, SUSTAINABLE_BOND

## HKGSDIncome — 港股损益表 (GSD)

- **业务主键**: S_INFO_COMPCODE + BEGIN_DT + END_DT + REPORT_TYPE + STATEMENT_TYPE
- **年更新**: 约 1.26 万行/年
- **字段数**: 68

### 关键字段分组

**主键 + 元信息**
- S_INFO_COMPCODE, ANN_DT, BEGIN_DT, END_DT, REPORT_TYPE, STATEMENT_TYPE, IS_CALC, CRNCY_CODE

**收入**
- TOT_OPER_REV (总营业收入), BUS_INC (主营收入), OTH_BUS_INC
- REV_COMM_INC (扣除贷款损失准备前收入), PROV_LOAN_LOSS, PREMIUMS_EARNED
- TRADE_INC_NET, INT_INVERST_INC (利息及股息收入), REV_RENT, TENANT_REIM_EXP
- GAIN_SALE_REAL_ESTATE, MTG_INC, NET_INT_INC, BROKER_COMM_INC
- UW_IB_INC (承销与投行费收入), AUM_INC (资产管理费收入), TRADE_INC (自营业务)
- NET_FEE_INC, FEE_INC, FEE_EXP
- PREMIUMS_INC, RESERVE_CHG, PREMIUM_CEDED

**支出**
- TOT_OPER_COST (总营业支出), BUS_COST, OPER_EXP, POLICY_INT
- SGA_EXP (销售、行政及一般费用), DIST_EXP, ADMIN_EXP, RD_EXP, OTH_BUS_EXP

**利润指标**
- OPPROFIT (营业利润), GROSSMARGIN (毛利), INT_INC (利息收入), INT_EXP (财务费用净额)
- INVEST_GAIN (权益性投资损益), OTH_NONPO_INC (其他非经营性损益)
- NONRECURITEM_BEF_PROFITS (非经常项目前利润), UNUSUAL_ITEMS
- INC_PRETAX (除税前利润), TAX (所得税), MINORITY_INT_INC (少数股东损益)
- NONCONTINUOUS_NET_OP (持续经营净利润), DISC_OPER (非持续经营净利润), OTH_SPEC_ITEM
- NET_PROFIT_CS (净利润), DVD_PFD_ADJ (优先股利及其他调整项)
- NP_BELONGTO_COMMONSH (归属普通股东净利润), CI_BELONGTO_COMMONSH
- TOT_CI (综合收益总值), INC_AFTTAX (除税后利润), FAIRVALUE_CHG

**其他**
- S_INFO_COMPTYPE, S_MEMO, FISCAL_YEAR (会计年度)
- EBITDA, EMPLOYEE_REMUNERATION (员工薪酬), DEPRECIATION_AMORTIZATION (折旧及摊销)

## HKGSDCashFlow — 港股现金流量表 (GSD)

- **业务主键**: S_INFO_COMPCODE + BEGIN_DT + END_DT + REPORT_TYPE + STATEMENT_TYPE
- **年更新**: 约 0.80 万行/年
- **字段数**: 35

### 关键字段分组

**主键 + 元信息**
- S_INFO_COMPCODE, ANN_DT, BEGIN_DT, END_DT, REPORT_TYPE, STATEMENT_TYPE, IS_CALC, CRNCY_CODE

**经营活动**
- NET_CASH_FLOWS_OPER_ACT (经营活动净现金流)
- NET_PROFIT_CS (净利润), PLUS_NET_DA (折旧与摊销)
- OP_CAP_CHANGE (营运资本变动), OTH_NONCASH_CHANGE (其他非现金调整)

**投资活动**
- NET_CASH_FLOWS_INV_ACT (投资活动净现金流)
- CASH_RECP_FIXASSET_SELL (出售固定资产收到的现金)
- LESS_CAP_EXPENSE (资本性支出), LESS_INV_INCR (投资增加), INV_DECR (投资减少)
- NET_OTH_ICF (其他投资活动净现金流)

**筹资活动**
- NET_CASH_FLOWS_FUND_ACT (筹资活动净现金流)
- DEBT_INCR, LESS_DEBT_DECR (债务增/减), CAP_INCR, PLUS_NET_CAP_DECR (股本增/减)
- TOT_DIV_PAID (支付的股利合计), NET_OTH_FCF (其他筹资活动净现金流)

**汇总**
- E_CHANGE_EFFECT (汇率变动影响), OTH_CF_ADJUST (其他现金流量调整)
- NET_INCR_CASH_CASH_EQU (现金及现金等价物净增加额)
- CASH_CASH_EQU_BEG_PERIOD / CASH_CASH_EQU_END_PERIOD (期初/期末)

**其他**
- S_MENO (备注，注意 PDF 里拼写为 S_MENO 非 S_MEMO), S_INFO_COMPTYPE, PROFITNOTICE_DATE

## 导出 SQL 模板

### 港股基本信息 (snapshot)

```sql
SELECT * FROM HKShareDescription
ORDER BY S_INFO_WINDCODE
```

### 港股三大报表 (by_year, SELECT *)

**BS - 按 REPORT_PERIOD 年份切分**
```sql
SELECT * FROM HKGSDBalanceSheet
WHERE SUBSTR(REPORT_PERIOD, 1, 4) = :year
ORDER BY S_INFO_COMPCODE, REPORT_PERIOD, REPORT_TYPE, STATEMENT_TYPE
```

**IS - 按 END_DT 年份切分**
```sql
SELECT * FROM HKGSDIncome
WHERE SUBSTR(END_DT, 1, 4) = :year
ORDER BY S_INFO_COMPCODE, END_DT, REPORT_TYPE, STATEMENT_TYPE
```

**CF - 按 END_DT 年份切分**
```sql
SELECT * FROM HKGSDCashFlow
WHERE SUBSTR(END_DT, 1, 4) = :year
ORDER BY S_INFO_COMPCODE, END_DT, REPORT_TYPE, STATEMENT_TYPE
```

## 下游 JOIN 关联

港股财务三表导出时保留 `s_info_compcode`，下游按需 JOIN 基本信息拿 `wind_code`：

```python
import pandas as pd
basic = pd.read_parquet('.data/raw/wind/hk_eq_stock_basicinfo/all.parquet')
bs = pd.read_parquet('.data/raw/wind/hk_eq_stock_fininfo/bs/MRQ/2024.parquet')
bs = bs.merge(basic[['wind_code', 's_info_compcode']], on='s_info_compcode', how='left')
```

## 多版本去重 (重要)

HKGSD 三表在同一业务键 `(s_info_compcode, report_period, report_type, statement_type)` 下
可能存在多版本记录（原始报告 vs 修正/重述，或数据库录入层的精度差异版本）。
重复率 0.005%~0.44% 不等，集中在 2019~2024 年。

**导出约定升级后（2026-04-21 起）**: `hk_bs` / `hk_is` / `hk_cf` 三表 DATASETS 注册表添加
`preserve_cols: ["OBJECT_ID"]`，物理主键 `object_id` 被保留，下游有两种处理方式：

```python
# 方式 1: 保留所有版本, 按 (业务键 + object_id) 全展开
bs_all = pd.read_parquet('.data/raw/wind/hk_eq_stock_fininfo/bs/MRQ/2024.parquet')
# 主键: (s_info_compcode, report_period, report_type, statement_type, object_id)

# 方式 2: 按 ann_dt 取最新 + 主键去重 (推荐用于策略)
bs = (bs_all.sort_values('ann_dt')
      .drop_duplicates(
          subset=['s_info_compcode', 'report_period', 'report_type', 'statement_type'],
          keep='last'))
```

> **历史遗留**: 2026-04-21 之前搬运的港股财务 parquet 文件不含 `object_id`, 需走方式 2 的"主键+ann_dt 去重"方案。重新搬运后文件会新增 `object_id` 列, 用方式 1 更完整保留原始数据。

## 缺失覆盖声明

Wind 港股数据字典（71 PDF）中**仅含**以上 4 张表。
下列 A 股常用衍生指标/高频数据在 Wind 港股端**不存在**：

| 缺失数据 | 建议替代 |
|---------|---------|
| 港股日行情 (类似 AShareEODPrices) | gild `hk_eq_stock_quote_1d` |
| 港股估值指标 (类似 AShareEODDerivativeIndicator) | gild `hk_eq_stock_valuation_1d` |
| 港股财务指标 (类似 AShareFinancialIndicator) | gild `hk_eq_stock_fininfo/fin_index` |
| 港股财务衍生 (类似 AShareFinancialderivative, FCFF/EBITDA等) | 从 wind 港股 IS 的 EBITDA 字段 + 自算 |
| 港股复权因子 (类似 AShareEXRightDividendRecord) | gild `hk_eq_stock_adj_factor` |
| 港股分红/送股 | gild (未独立落地, 需看 AH 对照) |
| 港股一致预测 (类似 AShareConsensusData) | 可能需查 Wind 全球一致预测表 (Global) |
| 港股行业分类 | gild basicinfo 含 |
| 港股股本/自由流通 | gild (未独立落地) |
