---
matrix_schema:
  symbol_col: stock_code
  form: OV
  field_roles:
    symbol: stock_code
---

# stk_info (股票基础信息表)

> 导航: [[raw/gogoal/README|← 朝阳永续]] · [[raw/gogoal/FIELD_INDEX|字段索引]]

源表: `bas_stk_information` | 类型: snapshot | 主键: (stock_code)

缓存路径: `.data/raw/gogoal/stk_info/all.parquet/`

## 字段说明

| 字段 | 中文名 | 类型 | 说明 |
|------|--------|------|------|
| stock_code | 股票代码   | varchar |  |
| company_code | 公司代码   | varchar |  |
| stock_fullname | 股票全称 | varchar |  |
| stock_name | 股票简称 | varchar | stock abbreviated name |
| spell_name | 股票拼音   | varchar |  |
| declare_date | 首次公告日期   | date |  |
| list_date | 上市日期   | date |  |
| delist_date | 退市日期   | date |  |
| list_status | 上市状态 | int |  |
| exchange | 上市市场 | varchar |  |
| issue_type | 发行方式 | varchar |  |
| issue_object | 发行对象   | varchar |  |
| online_offline | 机构投资者可否同时参与网上网下申购 | int | 针对机构投资者 |
| org_regulation | 机构投资者申购规则 | varchar | 针对机构投资者 |
| pattern  | 承销方式 | varchar |  |
| lead_underwriter | 主承销商   | varchar |  |
| deputy_underwriter | 副主承销商   | varchar |  |
| distributor | 分销商   | varchar |  |
| list_sponsor | 上市保荐机构 | varchar |  |
| sponsor | 保荐机构   | varchar |  |
| pbv | 每股面值 | numeric | book value per share 单位：元 |
| issue_price | 发行价格 | numeric | 当证券类型为CDR时，单位：元/份 其他股票，单位：元/股 |
| ex_tot_capital | 发行前股本 | numeric | total capital before isssue 单位：万股 |
| issue_capital  | 发行数量 | numeric | 当证券类型为CDR时，单位：万份 其他股票，单位：万股 |
| circ_capital | 首发上市流通股本 | numeric | circulation capital 当证券类型为CDR时，单位：万份 其他股票，单位：万股 |
| tot_placement | 首发募集资金总额 | numeric | total placement 单位：万元 |
| net_placement  | 首发募集资金净额 | numeric | net placement 单位：万元 |
| issue_cost | 发行费用 | numeric | 单位：万元 |
| issue_status | 发行状态 | varchar |  |
| befissu_eps | 发行前每股收益 | numeric | 稀释每股收益 diluted earning per share before issuing 单位：元/股 |
| afissu_eps | 发行后每股收益 | numeric | 稀释每股收益 diluted earning per share after issuing 单位：元/股 |
| issu_pb | 发行市净率 | numeric | price to book value ratio when issuing |
| befissu_naps | 发行前每股净资产 | numeric | net assets per share before issuing 单位：元/股 |
| afissu_naps | 发行后每股净资产 | numeric | net assets per share after issuing 单位：元/股 |
| issue_text | 发行文字   | varchar |  |
| is_valid | 是否有效 | int |  |
| secu_type | 证券类型 | varchar |  |
| stock_cdr_ratio | 股票与CDR的转换比例   | numeric | 代表每股股票可转换为stock_cdr_ratio份CDR |

## 枚举值定义与算法说明

### list_status (上市状态)

```
代码 中文名
1001 正常上市
1002 终止上市
1004 未上市
1005 等待上市
```

### exchange (上市市场)

```
代码    中文名
001001 上海证券交易所
001002 深圳证券交易所
001066 北京证券交易所
```

### issue_type (发行方式)

```
代码   中文名
010101 与储蓄存单挂钩
010201 网上竞价发行
010301 二级市场定价配售
010401 全额预缴款、摇号抽签、余款转存
010402 全额预缴款、摇号抽签、余款即退
010403 全额预缴款、比例配售、余款转存
010404 全额预缴款、比例配售、余款即退
010501 国际配售方式
010302 二级市场定价配售,网上定价发行
020101 战略配售
020102 战略配售、网下询价配售
020103 战略配售、网下询价配售、网上定价发行
020104 战略配售、网下询价配售、网上定价发行、吸收合并
020201 定向配售
020202 定向配售、网下询价配售
020203 定向配售,网下询价配售与二级市场定价配售相结合
020204 定向配售、网下询价配售、网上定价发行
020205 定向配售,网上定价发行
020206 定向配售、网下定价发行
020301 网下询价配售
020302 网下询价配售、网上定价发行
020303 网下询价发行和其他
020401 网上定价发行
020402 网上定价发行、网下定价发行
020501 网下定价发行
020601 网上优先配售
020602 网上优先配售、网下询价配售、网上定价发行
020603 网上优先配售、网上定价发行
020604 网上优先配售、网下优先配售、网下询价配售、网上定价发行
020605 网上优先配售、网下优先配售、网上定价发行
020701 吸收合并
020801 比例换购,网上定价发行
020901 网下优先配售
021001 公司分立
029999 其他
```

### online_offline (机构投资者可否同时参与网上网下申购)

```
代码 中文名
0    否
1    是
NULL 未知
```

### pattern  (承销方式)

```
代码 中文名
1001 代销
1002 全额包销
1003 余额包销
1004 自销
9999 其他
```

### issue_status (发行状态)

```
代码 中文名
1001 发行中
1002 暂缓发行
1003 恢复发行
1004 撤销发行
1005 中止发行
1006 暂缓上市
1007 发行成功待上市
1008 发行成功已上市
```

### is_valid (是否有效)

```
代码 中文名
0    否
1    是
```

### secu_type (证券类型)

```
代码	中文名
1001	A股
1008	CDR
```

## 使用示例

```python
import pandas as pd
df = pd.read_parquet('.data/raw/gogoal/stk_info/all.parquet')
```
