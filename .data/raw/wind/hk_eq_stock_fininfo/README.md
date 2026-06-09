---
matrix_schema:
  form: INDEX
  raw_structure: parent_dataset_index
  matrix_conversion: not_direct_dataset
  conversion_note: 港股财务父级目录索引, 具体 bs/cf/is 子表需要单独 schema/契约。
---
# wind/hk_eq_stock_fininfo — 港股三大报表 (Wind GSD)

> 导航: [[raw/wind/README|← Wind]] · [[raw/wind/FIELD_INDEX|字段索引]]

## Matrix 转换状态

- raw 结构标签: `parent_dataset_index`
- 转换状态: `not_direct_dataset`
- 说明: 港股财务父级目录索引, 具体 bs/cf/is 子表需要单独 schema/契约。

## 数据来源

Wind 金融终端 Oracle 落地库，源表 3 张:

| 表 | 本目录子路径 | 行数级 | 字段数 |
|----|-------------|--------|--------|
| `HKGSDBalanceSheet` | `bs/MRQ/` | ~40万 | 74 列 |
| `HKGSDIncome` | `is/MRQ/` | ~40万 | 68 列 |
| `HKGSDCashFlow` | `cf/MRQ/` | ~40万 | 33 列 |

**接入方式**: 半自动搬运
- 远端 `scripts/wind_export.py --only hk_fininfo` 导出
- 邮件分片搬运 (≤48MB)
- 本地 `skills/wind/scripts/wind_import.py` 入库
- `data_pipeline/sources/wind/` 下无独立管线目录 (直导入, structurer 以 `report_period` 年度分区)

## 目录结构

```
hk_eq_stock_fininfo/
├── README.md            ← 本文件 (覆盖 bs/is/cf 三子表)
├── bs/
│   └── MRQ/{year}.parquet    # 按 report_period 年份 (1990~今)
├── is/
│   └── MRQ/{year}.parquet
└── cf/
    └── MRQ/{year}.parquet
```

## 主键 (关键)

**主键同时包含业务键与物理主键:**

| 子表 | 完整主键 | 业务键 |
|------|---------|--------|
| bs | `(s_info_compcode, report_period, report_type, statement_type, object_id)` | `(s_info_compcode, report_period, report_type, statement_type)` |
| is | `(s_info_compcode, begin_dt, end_dt, report_type, statement_type, object_id)` | `(s_info_compcode, begin_dt, end_dt, report_type, statement_type)` |
| cf | 同 is | 同 is |

**为什么要 `object_id`?** 源端业务键下可能有 **0.005%~0.44% 多版本**记录 (原始/重述/精度修正)，物理主键 `object_id` 用于去重区分; 完整主键下 0 重复。

**下游去重推荐** (按 `ann_dt` DESC, keep=last 保留最新):

```python
import pandas as pd

bs = (pd.read_parquet('.cache/wind/hk_eq_stock_fininfo/bs/MRQ/2024.parquet')
      .sort_values('ann_dt')
      .drop_duplicates(
          subset=['s_info_compcode', 'report_period', 'report_type', 'statement_type'],
          keep='last'))
```

## ⚠️ 关键使用约束

### 1. 无 wind_code, 需 JOIN basicinfo

`HKGSD*` 主键是 `s_info_compcode` (10 字符加密 ID)，**无 WindCode**。使用时先 JOIN:

```python
basic = pd.read_parquet('.cache/wind/hk_eq_stock_basicinfo/all.parquet')[['s_info_compcode', 'wind_code']]
bs = bs.merge(basic, on='s_info_compcode', how='left')
```

### 2. 无衍生指标, 不设默认财务入口

Wind 端**无港股财务指标/衍生指标表** (不对应 A 股 `AShareFinancialIndicator` / `AShareFinancialderivative`)。
港股衍生指标 (ROE/EPS/PE) 当前未纳入 RiceQuant 主线替换范围；如需用于策略 / 因子研究，应先走数据可用性盘点与 matrix 接入。

### 3. 币种对齐

- `crncy_code` 字段标注报表币种 (HKD/CNY/USD)
- 跨公司比较时需统一折算到 HKD 或 CNY (见 `.cache/wind/cn_fx_rate/` 待接入)

## 字段定义

### `bs/MRQ/` (资产负债表, 74 列)

核心字段 (Wind 命名):

| 字段 | 说明 | 字段 | 说明 |
|------|------|------|------|
| `tot_assets` | 资产总计 | `tot_liab_eqy` | 负债及权益总计 |
| `tot_cur_assets` | 流动资产合计 | `cur_liab` | 流动负债合计 |
| `cash_cash_equ` | 现金及等价物 | `non_cur_liab` | 非流动负债合计 |
| `non_cur_assets` | 非流动资产合计 | `total_liabilities` | 负债总计 |
| `goodwill` | 商誉 | `tot_shrhldr_eqy` | 股东权益合计 |
| `inventories` | 存货 | `retained_earn` | 留存收益 |
| `ar_total` | 应收款项总计 | `minority_int` | 少数股东权益 |
| `tradable_fin_assets` | 交易性金融资产 | `prfshare` / `comshare` | 优先股 / 普通股 |

金融业专属字段: `cash_inter_bal` / `due_bank` / `net_loans` / `deposit_bank` 等 (银行证券保险)
保险业专属: `insur_liab` / `reinsur_pay` / `reinsur_rece` 等
元数据: `object_id` / `s_info_compcode` / `ann_dt` / `report_period` / `report_type` / `statement_type` / `crncy_code`

### `is/MRQ/` (利润表, 68 列)

| 字段 | 说明 | 字段 | 说明 |
|------|------|------|------|
| `tot_oper_rev` | 营业总收入 | `opprofit` | 营业利润 |
| `bus_inc` | 营业收入 | `inc_pretax` | 税前利润 |
| `tot_oper_cost` | 营业总成本 | `tax` | 所得税 |
| `bus_cost` | 营业成本 | `net_profit_cs` | 归母净利润 |
| `oper_exp` | 营业费用 | `ebitda` | EBITDA |
| `sga_exp` | 销售管理费用 | `grossmargin` | 毛利率 |
| `rd_exp` | 研发费用 | `tot_ci` | 综合收益总额 |

金融业: `net_int_inc` / `net_fee_inc` / `broker_comm_inc` / `uw_ib_inc` / `aum_inc` / `trade_inc` / `prov_loan_loss`
保险业: `premiums_earned` / `reserve_chg` / `premium_ceded` / `policy_int`
元数据: `object_id` / `s_info_compcode` / `ann_dt` / `begin_dt` / `end_dt` / `report_type` / `statement_type` / `crncy_code` / `fiscal_year`

### `cf/MRQ/` (现金流量表, 33 列)

| 字段 | 说明 |
|------|------|
| `net_cash_flows_oper_act` | 经营活动现金流净额 |
| `net_cash_flows_inv_act` | 投资活动现金流净额 |
| `net_cash_flows_fund_act` | 筹资活动现金流净额 |
| `net_incr_cash_cash_equ` | 现金及等价物净增加额 |
| `cash_recp_fixasset_sell` | 处置固定资产收到的现金 |
| `less_cap_expense` | 购建固定资产支付 (资本支出) |
| `debt_incr` / `less_debt_decr` | 债务增加 / 减少 |
| `cap_incr` / `plus_net_cap_decr` | 吸收投资 / 减资 |
| `tot_div_paid` | 支付股利 |
| `cash_cash_equ_beg_period` / `cash_cash_equ_end_period` | 期初 / 期末现金 |

元数据同 IS.

## 已知限制

- **修正不留痕**: 同 A 股 `wind_cn_eq_stock_fininfo/`, wind 清洗将修正财报合入历史版本, **无 `infopubldate` 多版本 PIT**; `ann_dt` + `object_id` 只能近似 PIT 对齐，不适合作为默认回测财务源
- **报表类型**: `report_type` (原始/重述/合计) + `statement_type` (合并/母公司) 两个维度，下游需显式过滤
- **币种异构**: 港股在港上市, 但部分红筹股可能以 CNY 记账, 注意 `crncy_code`
- **深度**: bs/is ~34-35 个年份文件, cf 32 个 (现金流量表强制披露晚几年)
