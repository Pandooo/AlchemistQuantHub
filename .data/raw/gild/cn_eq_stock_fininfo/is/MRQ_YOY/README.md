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

# IS/MRQ_YOY — MRQ 口径同比增长率

## 计算公式

```
MRQ_YOY = (MRQ[enddate,Y] - MRQ[enddate,Y-1]) / |MRQ[enddate,Y-1]|
```

- 分母取绝对值
- 分母为零时输出 NaN

## 包含字段

共 95 列

#### flow_ytd (91 列)

| 字段名 | 说明 |
|--------|------|
| `totaloperatingrevenue` | 营业总收入 |
| `operatingrevenue` | 营业收入 |
| `totaloperatingcost` | 营业总成本 |
| `operatingcost` | 营业成本 |
| `operatingtaxsurcharges` | 税金及附加 |
| `administrationexpense` | 管理费用 |
| `financialexpense` | 财务费用 |
| `randd` | 研发费用 |
| `operatingexpense` | 销售费用 |
| `assetimpairmentloss` | 资产减值损失 |
| `assetimpairmentlossp` | 资产减值损失(含信用) |
| `creditimpairmentl` | 信用减值损失 |
| `creditimpairmentp` | 信用减值损失(含资产) |
| `fairvaluechangeincome` | 公允价值变动收益 |
| `investincome` | 投资收益 |
| `investincomeassociates` | 对联营企业和合营企业的投资收益 |
| `assetdealincome` | 资产处置收益 |
| `otherrevenue` | 其他收益 |
| `exchangeincome` | 汇兑收益 |
| `operatingprofit` | 营业利润 |
| `nonoperatingincome` | 营业外收入 |
| `nonoperatingexpense` | 营业外支出 |
| `totalprofit` | 利润总额 |
| `incometaxcost` | 所得税费用 |
| `netprofit` | 净利润 |
| `npparentcompanyowners` | 归属于母公司所有者的净利润 |
| `minorityprofit` | 少数股东损益 |
| `basiceps` | 基本每股收益 |
| `dilutedeps` | 稀释每股收益 |
| `othercompositeincome` | 其他综合收益 |
| `totalcompositeincome` | 综合收益总额 |
| `ciparentcompanyowners` | 归属于母公司所有者的综合收益 |
| `ciminorityowners` | 归属于少数股东的综合收益 |
| `ociparentcompanyowners` | 归母其他综合收益 |
| `ociminorityowners` | 少数股东其他综合收益 |
| `ociinincomestatement` | 以后将重分类进损益的其他综合收益 |
| `ocinotinincomestatement` | 以后不重分类进损益的其他综合收益 |
| `ociequityinis` | 权益法下可转损益的其他综合收益 |
| `ociequitynotinis` | 权益法下不可转损益的其他综合收益 |
| `ocicfloss` | 现金流量套期储备 |
| `ociforeigncurrencyfsa` | 外币财务报表折算差额 |
| `ociremearsure` | 设定受益计划重新计量 |
| `ociothers` | 其他综合收益-其他 |
| `othdebtinveschange` | 其他债权投资公允价值变动 |
| `othequfvchange` | 其他权益工具投资公允价值变动 |
| `otherdebtinvestcip` | 其他债权投资信用减值准备 |
| `finassetrotherci` | 金融资产重分类计入其他综合收益 |
| `totalocinimpairloss` | 以后重分类进损益-减值准备 |
| `totalocnoinimpairloss` | 以后不重分类-减值准备 |
| `netinterestincome` | 利息净收入 |
| `interestincome` | 利息收入 |
| `interestexpense` | 利息支出 |
| `interestincomefin` | 利息收入(金融) |
| `interestfinexp` | 利息支出(金融) |
| `netcommissionincome` | 手续费及佣金净收入 |
| `commissionincome` | 手续费及佣金收入 |
| `commissionexpense` | 手续费及佣金支出 |
| `totalinterestexpense` | 利息支出合计 |
| `totaladminexpense` | 业务及管理费合计 |
| `totalcommexpense` | 手续费及佣金支出合计 |
| `amortisedcostincome` | 以摊余成本计量的金融资产收入 |
| `netclaimincurred` | 已发生净赔款 |
| `netpremiumreserve` | 提取保险责任准备金净额 |
| `netopenhedgeincome` | 净敞口套期收益 |
| `operatingandadminexpense` | 营业和管理费用 |
| `operatingpayout` | 营业支出 |
| `othernetrevenue` | 其他业务收入净额 |
| `otheroperatingcost` | 其他业务成本 |
| `otheroperatingrevenue` | 其他业务收入 |
| `corporatecrchange` | 企业信用风险变动 |
| `policydividendpayout` | 保单红利支出 |
| `premiumsearned` | 已赚保费 |
| `refundedpremiums` | 退保金 |
| `reinsurancecost` | 分保费用 |
| `disconopernetp` | 终止经营净利润 |
| `opersustnetp` | 持续经营净利润 |
| `noncurrentassetssdealloss` | 非流动资产处置净损失 |
| `cicparentcompanyowners` | 归母综合收益(母) |
| `ciothereqinstruments` | 其他权益工具综合收益 |
| `ocitomaturityfa` | 到期金融资产重分类OCI |
| `assetmanageexpense` | 资产管理业务支出 |
| `assetmanageincome` | 资产管理业务收入 |
| `brokerageexpense` | 经纪业务支出 |
| `brokerageincome` | 经纪业务收入 |
| `fundmanageexpense` | 基金管理业务支出 |
| `fundmanageincome` | 基金管理业务收入 |
| `investbankexpense` | 投资银行业务支出 |
| `investbankincome` | 投资银行业务收入 |
| `investconsultexpense` | 投资咨询业务支出 |
| `investconsultincome` | 投资咨询业务收入 |
| `otheragencyexpense` | 其他代理业务支出 |

#### flow_semi (4 列)

| 字段名 | 说明 |
|--------|------|
| `salesrevenue` | 销售商品收入 (旧准则补充) |
| `otheroperatingincome` | 其他经营收入 (旧准则补充) |
| `salescost` | 销售商品成本 (旧准则补充) |
| `otheroperationalcost` | 其他经营成本 (旧准则补充) |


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
df = pd.read_parquet('.cache/gild/cn_eq_stock_fininfo/is/MRQ_YOY/2024.parquet')
df_at_D = (
    df[df['infopubldate'] <= D]
    .sort_values('infopubldate')
    .drop_duplicates(subset=['secucode', 'enddate'], keep='last')
)
```

## 存储

路径: `.cache/gild/cn_eq_stock_fininfo/is/MRQ_YOY/{year}.parquet`
格式: Apache Parquet (snappy 压缩)
分区: 按年份（YYYY.parquet）
