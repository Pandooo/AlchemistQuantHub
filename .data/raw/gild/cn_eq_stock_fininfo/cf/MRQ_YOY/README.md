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

# CF/MRQ_YOY — MRQ 口径同比增长率

## 计算公式

```
MRQ_YOY = (MRQ[enddate,Y] - MRQ[enddate,Y-1]) / |MRQ[enddate,Y-1]|
```

- 分母取绝对值
- 分母为零时输出 NaN

## 包含字段

共 86 列

#### flow_ytd (57 列)

| 字段名 | 说明 |
|--------|------|
| `goodssaleservicerendercash` | 销售商品、提供劳务收到的现金 |
| `taxlevyrefund` | 收到的税费返还 |
| `othercashinrelatedoperate` | 收到其他与经营活动有关的现金 |
| `subtotaloperatecashinflow` | 经营活动现金流入小计 |
| `goodsservicescashpaid` | 购买商品、接受劳务支付的现金 |
| `staffbehalfpaid` | 支付给职工以及为职工支付的现金 |
| `alltaxespaid` | 支付的各项税费 |
| `otheroperatecashpaid` | 支付其他与经营活动有关的现金 |
| `subtotaloperatecashoutflow` | 经营活动现金流出小计 |
| `netoperatecashflow` | 经营活动产生的现金流量净额 |
| `investwithdrawalcash` | 收回投资收到的现金 |
| `investproceeds` | 取得投资收益收到的现金 |
| `fixintanotherassetdispocash` | 处置固定资产等收到的现金净额 |
| `othercashfrominvestact` | 收到其他与投资活动有关的现金 |
| `subtotalinvestcashinflow` | 投资活动现金流入小计 |
| `fixintanotherassetacquicash` | 购建固定资产等支付的现金 |
| `investcashpaid` | 投资支付的现金 |
| `othercashtoinvestact` | 支付其他与投资活动有关的现金 |
| `subtotalinvestcashoutflow` | 投资活动现金流出小计 |
| `netinvestcashflow` | 投资活动产生的现金流量净额 |
| `cashfromborrowing` | 取得借款收到的现金 |
| `cashfrombondsissue` | 发行债券收到的现金 |
| `cashfrominvest` | 吸收投资收到的现金 |
| `cashfromminosinvestsub` | 子公司吸收少数股东投资 |
| `otherfinanceactcash` | 收到其他与筹资活动有关的现金 |
| `subtotalfinancecashinflow` | 筹资活动现金流入小计 |
| `borrowingrepayment` | 偿还债务支付的现金 |
| `dividendinterestpayment` | 分配股利、利润或偿付利息支付的现金 |
| `otherfinanceactpayment` | 支付其他与筹资活动有关的现金 |
| `subtotalfinancecashoutflow` | 筹资活动现金流出小计 |
| `netfinancecashflow` | 筹资活动产生的现金流量净额 |
| `exchanratechangeeffect` | 汇率变动对现金的影响 |
| `cashequivalentincrease` | 现金及现金等价物净增加额(主表) |
| `netborrowingfromcentralbank` | 向中央银行借款净增加额 |
| `netborrowingfromfinanceco` | 向其他金融机构拆入资金净增加额 |
| `netdepositincrease` | 客户存款和同业存放款项净增加额 |
| `netdepositincbandib` | 存放中央银行和同业款项净增加额 |
| `netloanandadvanceincrease` | 发放贷款及垫款净增加额 |
| `netlendcapital` | 拆出资金净增加额 |
| `interestandcommissioncashin` | 收取利息手续费及佣金的现金 |
| `impawnedloannetincrease` | 质押贷款净增加额 |
| `netoriginalinsurancecash` | 收到原保险合同保费取得的现金 |
| `netreinsurancecash` | 收到再保业务现金净额 |
| `originalcompensationpaid` | 支付原保险合同赔付款项的现金 |
| `commissioncashpaid` | 支付手续费及佣金的现金 |
| `policydividendcashpaid` | 支付保单红利的现金 |
| `netinsurerdepositinvestment` | 保户储金及投资款净增加额 |
| `netincborfunds` | 拆入资金净增加额 |
| `netincfinasstrapurp` | 以交易为目的金融资产净增加额 |
| `netbuyback` | 回购业务资金净增加额 |
| `netcashfromsubcompany` | 处置子公司收到的现金净额 |
| `netcashdealsubcompany` | 取得子公司支付的现金净额 |
| `netcashrecinvts` | 投资性房地产收到的现金 |
| `proceedsfromsubtominos` | 子公司支付少数股东的股利 |
| `specialitemsfcof` | 筹资活动现金流出特殊项目 |
| `specialitemsnocf1` | 不涉及现金的投融资活动特殊项目 |
| `adjustmentitemsnocf1` | 不涉及现金的投融资活动调整项目 |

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

#### balance (2 列)

| 字段名 | 说明 |
|--------|------|
| `beginperiodcash` | 期初现金余额 (主表) |
| `endperiodcashequivalent` | 期末现金及现金等价物余额 (主表) |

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
df = pd.read_parquet('.cache/gild/cn_eq_stock_fininfo/cf/MRQ_YOY/2024.parquet')
df_at_D = (
    df[df['infopubldate'] <= D]
    .sort_values('infopubldate')
    .drop_duplicates(subset=['secucode', 'enddate'], keep='last')
)
```

## 存储

路径: `.cache/gild/cn_eq_stock_fininfo/cf/MRQ_YOY/{year}.parquet`
格式: Apache Parquet (snappy 压缩)
分区: 按年份（YYYY.parquet）
