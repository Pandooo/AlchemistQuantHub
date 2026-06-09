---
matrix_schema:
  ann_date_col: infopubldate
  biz_date_col: enddate
  symbol_col: secucode
  form: OTV
  state_semantics: platform_financial_derived_pit
  missing_semantics: preserve_source_nan_no_fill
  vendor_computed: false
  field_roles:
    ann_date: infopubldate
    biz_date: enddate
    symbol: secucode
  raw_derivation: platform_derived_from_gild_mrq_financial_statement
---

# CF/H — 半年度

## 计算公式

```
H1 (enddate.month=6):   H = MRQ[0630]                (直接取值)
H2 (enddate.month=12):  H = MRQ[1231] - MRQ[0630]    (仅 flow_semi)
```

- 仅输出 06-30 和 12-31 两个报告期
- `flow_semi` 类字段: H1 直接取值，H2 差分
- `balance_semi` 类字段: 直接透传 MRQ 原值

## 包含字段

共 27 列

#### flow_semi (23 列)

| 字段名 | 说明 |
|--------|------|
| `netprofit` | 净利润 (补充资料起点) |
| `fixedassetdepreciation` | 固定资产折旧 |
| `intangibleassetamortization` | 无形资产摊销 |
| `deferredexpenseamort` | 长期待摊费用摊销 |
| `usufructassetsda` | 使用权资产折旧 |
| `investpropertyda` | 投资性房地产折旧 |
| `assetsdepreciationreserves` | 资产减值准备 |
| `fixedassetscraploss` | 固定资产报废损失 |
| `fixintanotherassetdispoloss` | 处置固定资产等损失 |
| `lossfromfairvaluechanges` | 公允价值变动损失 |
| `financialexpense` | 财务费用 (补充资料) |
| `investloss` | 投资损失 |
| `creditimpairmentl` | 信用减值损失 (补充资料) |
| `deferedtaxassetdecrease` | 递延所得税资产减少 |
| `deferedtaxliabilityincrease` | 递延所得税负债增加 |
| `inventorydecrease` | 存货的减少 |
| `operatereceivabledecrease` | 经营性应收项目的减少 |
| `operatepayableincrease` | 经营性应付项目的增加 |
| `others` | 其他 |
| `netoperatecashflownotes` | 经营活动产生的现金流量净额(补充) |
| `fixedassetsfinanceleases` | 融资租入固定资产 |
| `netincrincashandequivalents` | 现金及现金等价物净增加额(补充) |
| `accruedexpenseadded` | 预提费用增加 |

#### balance_semi (4 列)

| 字段名 | 说明 |
|--------|------|
| `cashatbeginningofyear` | 期初现金余额 (补充资料) |
| `cashatendofyear` | 期末现金余额 (补充资料) |
| `cashequivalentsatbeginning` | 期初现金等价物余额 (补充资料) |
| `cashequivalentsatendofyear` | 期末现金等价物余额 (补充资料) |


## 主键

`(secucode, enddate, infopubldate)`

> **前视偏差警告 (Look-Ahead Bias)**
>
> 本数据集**未去重**，保留了所有历史公告版本（正式报告 + 修正公告 + 预报/草案）。
> 每条记录的 `infopubldate` 表示该版本信息的**实际可用时点**。
>
> **构建因子/信号时必须按 `infopubldate <= signal_date` 过滤**，
> 否则会使用到当时尚未披露的修正值，引入前视偏差。

## PIT 使用规范

```python
import pandas as pd

# 获取 signal_date D 时可用的最新数据
df = pd.read_parquet('.cache/gild/cn_eq_stock_fininfo/cf/H/2024.parquet')
df_at_D = (
    df[df['infopubldate'] <= D]
    .sort_values('infopubldate')
    .drop_duplicates(subset=['secucode', 'enddate'], keep='last')
)
```

## 存储

路径: `.cache/gild/cn_eq_stock_fininfo/cf/H/{year}.parquet`
格式: Apache Parquet (snappy 压缩)
分区: 按年份（YYYY.parquet）
