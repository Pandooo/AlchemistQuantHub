---
matrix_schema:
  ann_date_col: infopubldate
  biz_date_col: enddate
  symbol_col: secucode
  form: OTV
  field_roles:
    ann_date: infopubldate
    biz_date: enddate
    symbol: secucode
---

# cn_eq_stock_fininfo_wind — A 股财务三表 (Wind schema 视图)

> 导航: [[raw/gild/README|← 聚源]] · [[raw/gild/FIELD_INDEX|字段索引]]

在 `cn_eq_stock_fininfo/` (聚源原始 schema) 之上做字段命名映射 + 多口径派生, 输出 Wind 风格列名的 BS/IS/CF 三表。研究/策略侧通用命名与业内 Wind 接口直接对齐。

## 1. 数据来源

| 项 | 值 |
|---|---|
| 数据库 | 聚源 JYDB (经派生管线转换) |
| 上游 | cn_eq_stock_fininfo/ (聚源原始 schema) |
| 派生管线 | data/pipeline/sources/gild/cn_eq_stock_fininfo_wind/ |
| 字段映射 | mapping.yaml (v1.3-verified), 对齐验证: BS/IS/CF 一致率 99.89%/99.70%/99.87% |

## 2. 覆盖范围

| 维度 | 范围 |
|---|---|
| 市场 | A 股全市场 (仅合并报表 ifmerged=1, 含科创板) |
| 时间 | BS/IS: 1991-2026, CF: 1997-2026 |
| 频率 | 季报级, PIT 多版本; 6 种口径 (MRQ/Q/TTM/MRQ_YOY/Q_YOY/TTM_YOY) |

## 3. 数据组织形式

OTV `(secucode, enddate, infopubldate)` — 保留 PIT 全部披露版本。按 enddate 年份分区。
映射规则: 业务字段用 Wind snake_case (`tot_assets`), 元数据保留聚源原名 (`secucode/infopubldate`)。
5 类映射: rename (1:1) / derived (公式) / not_available (留 NaN) / wind_specific (不映射)。

## 4. 目录结构

```
cn_eq_stock_fininfo_wind/
├── bs/MRQ/{year}.parquet         (155 列)
│   └── MRQ_YOY/{year}.parquet   (154 列)
├── is/MRQ/ Q/ TTM/ MRQ_YOY/ Q_YOY/ TTM_YOY/  (79/76/76/79/76/76 列)
├── cf/MRQ/ Q/ TTM/ MRQ_YOY/ Q_YOY/ TTM_YOY/  (101/69/69/101/69/69 列)
└── README.md
```

> Wind 视图不提供 H/H_YOY 口径, 半年度数据需读上游 `cn_eq_stock_fininfo/`。

## 5. 主键与唯一性

业务主键: `(secucode, enddate, infopubldate)`
便利列: `wind_code` (600519.SH 格式), `report_period` (YYYYMMDD 字符串)。

## 6. 注意事项

1. Wind 独有衍生不可还原 (EBIT/EBITDA/FREE_CASH_FLOW 等留 NaN), 下游自算。
2. CF Q/TTM 仅保留 flow_ytd 字段 (69 列 < MRQ 101 列), balance 类剔除。
3. 科创板 `bulletintype`/`accountingstandards` 为 NaN, 下游按正式报告处理。
4. 必须按 `infopubldate <= signal_date` 过滤, 防前视偏差。
5. 上游更新后须重跑派生管线刷新本视图。

## 7. 数据量速览

| 指标 | 值 |
|---|---|
| 子目录数 | 14 (BS 2 + IS 6 + CF 6) |
| BS/MRQ 年文件数 | 36 (1991-2026) |
| IS/MRQ 年文件数 | 36 (1991-2026) |
| CF/MRQ 年文件数 | 30 (1997-2026) |

## 3. 字段命名映射规则

**核心约定**: 业务字段按 Wind 标准列名 (全小写 snake_case), 元数据列保留聚源原名 (PIT 锚点不可改)。

| 范围 | 命名风格 | 示例 |
|---|---|---|
| 业务字段 (会计科目) | **Wind snake_case** (Wind 大写常量小写化) | `tot_assets` ← `TOT_ASSETS` (Wind) ← `totalassets` (聚源) |
| 元数据 / PIT 锚点 | **gild 原名** (不动) | `secucode` / `enddate` / `infopubldate` / `bulletintype` / `ifmerged` / `accountingstandards` / `enterprisetype` / `secumarket` / `id` / `infosource` / `ifadjusted` |
| 便利列 (派生附加) | 标准量化命名 | `wind_code` (600519.SH 格式), `report_period` (YYYYMMDD 字符串) |

**5 类映射 (mapping.yaml)**:

| 类别 | 含义 | BS | IS | CF |
|---|---|---:|---:|---:|
| `rename` | 1:1 直接重命名 (聚源 1 字段 ↔ Wind 1 字段) | 141 | 62 | 85 |
| `derived` | 公式计算 (coalesce 多源 / 符号翻转) | 0 | 3 | 2 |
| `not_available` | 聚源不提供 / 不可还原 (本视图留 NaN) | 12 | 7 | 5 |
| `wind_specific` | Wind 独有 / 差额备忘字段 (不映射) | 25 | 13 | 21 |

**导出原则**: 仅 `rename + derived` 字段进入 parquet (BS=141, IS=65, CF=87); `not_available` 不建列, `wind_specific` 不引入。

**示例字段表 (节选, 完整见 mapping.yaml)**:

| Wind 列名 | 聚源原名 | 中文名 | 类别 | 备注 | 是否导出 |
|---|---|---|---|---|:-:|
| `monetary_cap` | `cashequivalents` | 货币资金 | bs.rename | 货币资金 / 现金及存放中央银行款项 | ✓ |
| `acct_rcv` | `accountreceivable` | 应收账款 | bs.rename | gild "其中:应收账款" 直接映射 (et=99 填充率 99%) | ✓ |
| `inventories` | `inventories` | 存货 | bs.rename | CN 精确匹配 | ✓ |
| `fix_assets` | `fixedassets` | 固定资产 | bs.rename | "其中:固定资产" 单项 | ✓ |
| `tot_assets` | `totalassets` | 资产总计 | bs.rename | CN 精确匹配 | ✓ |
| `tot_liab` | `totalliability` | 负债合计 | bs.rename | CN 精确匹配 | ✓ |
| `tot_shrhldr_eqy_incl_min_int` | `totalshareholderequity` | 股东权益合计 (含少数) | bs.rename | 所有者权益合计 | ✓ |
| `tot_oper_rev` | `totaloperatingrevenue` | 营业总收入 | is.rename | — | ✓ |
| `oper_rev` | `operatingrevenue` | 营业收入 | is.rename | CN 精确匹配 | ✓ |
| `less_oper_cost` | `operatingcost` | 减:营业成本 | is.rename | — | ✓ |
| `oper_profit` | `operatingprofit` | 营业利润 | is.rename | — | ✓ |
| `net_profit_excl_min_int_inc` | `npparentcompanyowners` | 归母净利润 | is.rename | 归属于母公司所有者的净利润 | ✓ |
| `net_profit_incl_min_int_inc` | `netprofit` | 净利润 (含少数) | is.rename | — | ✓ |
| `less_impair_loss_assets` | coalesce(`assetimpairmentlossp`, `assetimpairmentloss`) | 减:资产减值损失 | is.derived | 利润版优先回退成本版, 一致率 98.12% | ✓ |
| `fin_exp_int_inc` | -`interestincomefin` | 财务费用:利息收入 | is.derived | gild 负值 → wind 正值, 取负号 | ✓ |
| `cash_recp_sg_and_rs` | `goodssaleservicerendercash` | 销售商品劳务收到现金 | cf.rename | CN 精确匹配 | ✓ |
| `net_cash_flows_oper_act` | `netoperatecashflow` | 经营活动现金流净额 | cf.rename | 主表非附注 | ✓ |
| `net_cash_flows_inv_act` | `netinvestcashflow` | 投资活动现金流净额 | cf.rename | — | ✓ |
| `net_cash_flows_fnc_act` | `netfinancecashflow` | 筹资活动现金流净额 | cf.rename | — | ✓ |
| `EBIT` / `EBITDA` | — | 息税前/折旧摊销前利润 | is.not_available | wind 专有算法, 多公式验证 < 13%, 留 NaN | ✗ |
| `FREE_CASH_FLOW` | — | 自由现金流 (FCFF) | cf.not_available | wind 专有算法, 验证 1.29%, 留 NaN | ✗ |


## 4. 字段类型分类 (flow/balance, 决定派生路径)

| 类型 | 含义 | 参与衍生 | 示例 |
|---|---|---|---|
| `flow_ytd` | 年初至今累计 (IS/CF 默认) | Q (差分) / TTM (滚动) / YOY | `oper_rev`, `net_profit_incl_min_int_inc` |
| `balance` | 时点余额 (BS 默认) | 仅 MRQ + MRQ_YOY (不进 Q/TTM) | `tot_assets`, `monetary_cap`, `beginperiodcash` |
| `exclude` | 不参与计算 (元数据/调整项) | — | `id`, `secucode`, `bulletintype` |

完整分类: [`field_types.yaml`](../../../../data/pipeline/sources/gild/cn_eq_stock_fininfo_wind/field_types.yaml)。

> ⚠ CF 表内 `beginperiodcash` / `endperiodcashequivalent` 等少数 balance 字段在 Q/TTM 阶段直接透传 MRQ 值, 不做差分; 派生 Q/TTM 文件**只保留 flow_ytd 字段** (CF Q/TTM 实际约 69 列 < MRQ 101 列), 减少冗余。

## 5. 主键 + PIT 语义

**主键**: `(secucode, enddate, infopubldate)` — 证券代码 + 报告期末 + 信息披露日

| 列 | 类型 | 说明 |
|---|---|---|
| `secucode` | string | 6 位证券代码 |
| `enddate` | datetime | 报告期末日 (3/6/9/12 月末, 非标月份已剔除) |
| `infopubldate` | datetime | 信息披露日 = PIT 版本锚点 |
| `bulletintype` | int / NaN | 公告类型 (见下表) |
| `ifmerged` | int | 1=合并报表 (本视图固定), 2=母公司 |
| `enterprisetype` | int | 1=一般 / 2=银行 / 3=券商 / 4=保险 |
| `accountingstandards` | int / NaN | 准则版本 (科创板为 NaN) |
| `wind_code` | string | 600519.SH 格式 (派生附加) |
| `report_period` | string | YYYYMMDD 字符串 (派生附加) |

**bulletintype 事件分布 (BS 2015-2025 全样本)**:

| 值 | 含义 | 占比 | 处理 |
|:-:|---|---:|---|
| 20 | 正式报告 | 78.6% | 定期年报/季报首次公告 |
| 10 | 预报/草案 | 19.6% | 业绩预报/报告草案 |
| 70 | 修正公告 | 1.8% | 后续修正, 覆盖前版 |
| 30 | 比较式财务报表 | <0.1% | 招股说明书/重组等特殊场景 |
| NaN | 科创板 | — | 缺 `bulletintype` / `accountingstandards`, 下游按正式报告 (et=20) 处理 |

> 🚨 **前视偏差警告**: 本视图**未去重**, 全保留 10/20/30/70 + NaN 五类事件。任何因子/信号必须按 `infopubldate <= signal_date` 过滤, 否则会用到尚未披露的修正值。

## 6. 目录结构 (本单元)

```
cn_eq_stock_fininfo_wind/
├── README.md                ← 本文件
├── bs/                      资产负债表 (时点余额, balance)
│   ├── MRQ/{year}.parquet   原始 (155 列: 141 业务 + 14 元数据/便利)
│   └── MRQ_YOY/{year}.parquet  MRQ 同比 (154 列)
├── is/                      利润表 (年初累计, flow_ytd)
│   ├── MRQ/{year}.parquet      (79 列: 65 业务 + 14 元数据)
│   ├── Q/{year}.parquet        单季差分 (76 列, flow 子集)
│   ├── TTM/{year}.parquet      滚动 12 月 (76 列)
│   ├── MRQ_YOY/{year}.parquet  MRQ 同比 (79 列)
│   ├── Q_YOY/{year}.parquet    单季同比 (76 列)
│   └── TTM_YOY/{year}.parquet  TTM 同比 (76 列)
└── cf/                      现金流量表 (年初累计, flow_ytd)
    ├── MRQ/{year}.parquet      (101 列: 87 业务 + 14 元数据)
    ├── Q/                      单季差分 (69 列, flow 子集)
    ├── TTM/                    滚动 12 月 (69 列)
    ├── MRQ_YOY/                MRQ 同比 (101 列)
    ├── Q_YOY/                  单季同比 (69 列)
    └── TTM_YOY/                TTM 同比 (69 列)
```

**实际年份覆盖** (按 enddate 年分区, 截至 2026-05):

| 子目录 | 起始年 | 最新年 | 文件数 |
|---|---:|---:|---:|
| bs/MRQ | 1991 | 2026 | 36 |
| bs/MRQ_YOY | 1992 | 2026 | 35 |
| is/MRQ | 1991 | 2026 | 36 |
| is/Q | 1991 | 2026 | 36 |
| is/TTM | 1992 | 2026 | 35 |
| is/MRQ_YOY | 1992 | 2026 | 35 |
| is/Q_YOY | 1992 | 2026 | 35 |
| is/TTM_YOY | 1993 | 2026 | 34 |
| cf/MRQ | 1997 | 2026 | 30 |
| cf/Q | 1997 | 2026 | 30 |
| cf/TTM | 1998 | 2026 | 29 |
| cf/MRQ_YOY | 1999 | 2026 | 28 |
| cf/Q_YOY | 1999 | 2026 | 28 |
| cf/TTM_YOY | 1999 | 2026 | 28 |

CF 起始晚于 IS/BS 是 gild 上游本身 1997 才开始披露完整现金流量表; 衍生口径起始年随基数需求逐级推后 1 年。

## 7. PIT 使用规范

```python
import pandas as pd

df = pd.read_parquet('.data/raw/gild/cn_eq_stock_fininfo_wind/is/TTM/2024.parquet')

signal_date = pd.Timestamp('2024-06-30')
df_at_d = (df[df['infopubldate'] <= signal_date]
           .sort_values('infopubldate')
           .drop_duplicates(['secucode', 'enddate'], keep='last'))

# 直接读 Wind 风格字段名
roe_ttm_numerator = df_at_d['net_profit_excl_min_int_inc']  # 归母净利润 TTM
revenue_ttm = df_at_d['oper_rev']                            # 营业收入 TTM
```

**多口径联合 (常用于增长/盈利能力因子)**:

```python
mrq = pd.read_parquet('.data/raw/gild/cn_eq_stock_fininfo_wind/is/MRQ/2024.parquet')
q   = pd.read_parquet('.data/raw/gild/cn_eq_stock_fininfo_wind/is/Q/2024.parquet')
qyy = pd.read_parquet('.data/raw/gild/cn_eq_stock_fininfo_wind/is/Q_YOY/2024.parquet')
```
