---
matrix_schema:
  symbol_col: stock_code
  form: OV
  field_roles:
    symbol: stock_code
---

# distribution (股票分配历史表)

> 导航: [[raw/gogoal/README|← 朝阳永续]] · [[raw/gogoal/FIELD_INDEX|字段索引]]

源表: `bas_stk_hisdistribution` | 类型: by_year | 主键: (stock_code, declare_date)

缓存路径: `.cache/gogoal/distribution/cn_eq_distribution/`

## 字段说明

| 字段 | 中文名 | 类型 | 说明 |
|------|--------|------|------|
| company_code | 公司代码 | varchar |  |
| stock_code | 股票代码 | varchar |  |
| stock_name | 股票简称 | varchar |  |
| declare_date | 公告日期 | date |  |
| distri_year | 年度 | int | distribution year |
| distridate_type | 权益日期类型 | varchar |  |
| distri_type | 权益类型 | varchar |  |
| object_type | 发放对象类型 | varchar |  |
| object_desc | 发放对象 | varchar |  |
| scheme_type | 方案类型 | varchar |  |
| spedistri_number | 分配编号 | int | special distribution number 仅针对权益类型为配股和权益日期类型为特别分配的情况，按时间先后编 |
| capbase_date | 股本基准日 | date | capital base date |
| cap_base | 股本基数 | numeric | capital base 单位：万股 |
| right_recorddate | 股权登记日 | date | right recorded date |
| xr_xd_date | 除权除息日 | date | exclude right and exclude dividend date |
| last_tradedate | 最后交易日 | date |  |
| beftax_maxcashdiv | 税前红利上限 | numeric | 当税前红利为具体金额归入税前红利上限每10股 单位：元 |
| beftax_mincashdiv | 税前红利下限 | numeric | 每10股 单位：元 |
| aftax_cashdiv | 税后红利 | numeric | 每10股 单位：元 |
| aftax_cashdiv_QFII | QFII税后红利 | numeric | 每10股 单位：元 |
| cashdiv_startdate | 现金红利发放起始日 | date |  |
| cashdiv_enddate | 现金红利发放截止日 | date |  |
| allot_ratio | 配股比例 | numeric | 每10股配股比例 allotment ratio |
| allot_price | 配股价 | numeric | allotment price |
| stockdiv_ratio | 送股比例 | numeric | 每10股送股比例 单位：股 |
| trans_ratio | 转增比例 | numeric | 每10股转增比例 单位：股 |
| suprsv_transratio | 盈余公积金转增比例 | numeric | 每10股转增比例 单位：股 |
| caprsv_transratio | 资本公积金转增比例 | numeric | 每10股转增比例 单位：股 |
| bonus_ratio | 赠股比例 | numeric | 每10股增股比例 单位：股 |
| stock_arrdate | 股份到帐日 | date | stock distribution arriving date |
| list_date | 上市日期 | date |  |
| change_ratio | 拆合缩比例 | numeric | 每股拆股、合股或缩股比例 单位：股 |
| buyback_startdate | 回购起始日 | date |  |
| buyback_enddate | 回购截止日 | date |  |
| ass_replacedate | 股改资产置换日 | date | assets replacing date |
| bdresol_declaredate | 股东大会决议公告日 | date |  |
| is_newest | 是否最新方案 | int |  |
| rd_desc | 权息说明 | varchar(max) | right and dividend descriptions |
| is_valid | 是否有效 | int |  |

## 枚举值定义与算法说明

### distridate_type (权益日期类型)

```
代码 中文名
1001 一季度
1002 中期 
1003 三季度 
1004 年度 
1005 特别分配
```

### distri_type (权益类型)

```
代码 中文名
1001 不分配
1002 分红
1003 缩股
1004 送股
1005 转增
1006 拆股
1007 股改送股对价
1008 股改现金对价
1009 股改认购权证对价
1010 股改认沽权证对价
1011 股改分红现金
1012 股改分红送股
1013 股改分红转增
1014 股改缩股
1015 职工股股改送股对价
1016 股改承诺
1017 股改重大资产置换
1018 回购
1019 职工股股改现金对价
1020 股改认沽权利对价
1021 股改追送股份
1022 股改追送现金
1023 股改追送转增
1024 股改认购权利对价
1025 赠股
1026 配股
```

### object_type (发放对象类型)

```
代码 中文名
1001 全体股东
1002 流通股东
1003 非流通股东
1009 其他
9999 不详
```

### scheme_type (方案类型)

```
代码 中文名
1001 正案
1002 预案1
1003 预案2
1004 预案3
1005 预案4
1006 预案5
1007 预案6
1008 预案7
```

### is_newest (是否最新方案)

```
代码 中文名
0    否
1    是
NULL 未知
```

### is_valid (是否有效)

```
代码 中文名
0    否
1    是
```

## 使用示例

```python
import pandas as pd
df = pd.read_parquet('.cache/gogoal/distribution/cn_eq_distribution/2024.parquet')
```
