---
matrix_schema:
  ann_date_col: con_date
  biz_date_col: con_date
  symbol_col: index_code
  form: OTV
  field_roles:
    ann_date: con_date
    biz_date: con_date
    symbol: index_code
---

# sentiment_con_dev_roll_citic (中信行业一致预期标准差和偏离度（滚动）)

> 导航: [[raw/gogoal/README|← 朝阳永续]] · [[raw/gogoal/FIELD_INDEX|字段索引]]

源表: `der_con_dev_roll_citic` | 类型: by_year | 主键: ()

## 字段说明

| 字段 | 中文名 | 类型 | 说明 |
|------|--------|------|------|
| industry_code | 行业代码 | varchar |  |
| industry_name | 行业名称 | varchar |  |
| industry_level | 行业级别 | int |  |
| index_code | 指数代码 | varchar | 包含指数成分行业相应数据 |
| con_date | 预测日期 | date |  |
| eps_std_roll_5d | 行业5日一致预期滚动每股收益标准差 | int |  |
| eps_std_roll_25d | 行业25日一致预期滚动每股收益标准差 | numeric |  |
| eps_std_roll_75d | 行业75日一致预期滚动每股收益标准差 | numeric |  |
| np_std_roll_5d | 行业5日一致预期滚动净利润标准差 | numeric |  |
| np_std_roll_25d | 行业25日一致预期滚动净利润标准差 | numeric |  |
| np_std_roll_75d | 行业75日一致预期滚动净利润标准差 | numeric |  |
| pb_std_roll_5d | 行业5日一致预期滚动市净率标准差 | numeric |  |
| pb_std_roll_25d | 行业25日一致预期滚动市净率标准差 | numeric |  |
| pb_std_roll_75d | 行业75日一致预期滚动市净率标准差 | numeric |  |
| pe_std_roll_5d | 行业5日一致预期滚动市盈率标准差 | numeric |  |
| pe_std_roll_25d | 行业25日一致预期滚动市盈率标准差 | numeric |  |
| pe_std_roll_75d | 行业75日一致预期滚动市盈率标准差 | numeric |  |
| eps_dev_roll_5d | 行业5日一致预期滚动每股收益偏离度 | numeric |  |
| eps_dev_roll_25d | 行业25日一致预期滚动每股收益偏离度 | numeric |  |
| eps_dev_roll_75d | 行业75日一致预期滚动每股收益偏离度 | numeric |  |
| np_dev_roll_5d | 行业5日一致预期滚动净利润偏离度 | numeric |  |
| np_dev_roll_25d | 行业25日一致预期滚动净利润偏离度 | numeric |  |
| np_dev_roll_75d | 行业75日一致预期滚动净利润偏离度 | numeric |  |
| pb_dev_roll_5d | 行业5日一致预期滚动市净率偏离度 | numeric |  |
| pb_dev_roll_25d | 行业25日一致预期滚动市净率偏离度 | numeric |  |
| pb_dev_roll_75d | 行业75日一致预期滚动市净率偏离度 | numeric |  |
| pe_dev_roll_5d | 行业5日一致预期滚动市盈率偏离度 | numeric |  |
| pe_dev_roll_25d | 行业25日一致预期滚动市盈率偏离度 | numeric |  |
| pe_dev_roll_75d | 行业75日一致预期滚动市盈率偏离度 | numeric |  |

## 枚举值定义与算法说明

### industry_level (行业级别)

```
代码 层级
1 一级
2 二级
3 三级
```

### index_code (指数代码)

```
指数代码为0，样本股为中信行业分类下所有成分股	
指数代码不为0，样本股为指数成分股和中信行业成分股的交集	
	
指数代码	指数简称
0	申万行业指数
000002	上证A股
000010	上证180
000015	红利指数
000016	上证50
000043	超大盘
000067	上证新兴
000300	沪深300
000903	中证100
000905	中证500
000906	中证800
000907	中证700
399004	深证100R，2015年10月13日前简称为深证100
399005	中小板指，2011年12月6日简称为中小板100
399101	中小板综，2011年12月6日前简称为中小板指
399006	创业板指，2015年10月13日前简称为创业板指数
399310	国证50，2015年10月13日前简称为巨潮40
399312	国证300，2015年10月13日前简称为巨潮300
399313	巨潮100
816000	中标300
816050	中标50
930715	CS朝阳88
```

### eps_std_roll_5d (行业5日一致预期滚动每股收益标准差)

```
N日一致预期滚动每股收益标准差=SQRT(∑(Yi - M)^2 /K) 
其中：Yi为统计区内一致预期每股收益，M为统计区内一致预期每股收益均值；K为统计样本数。
```

### np_std_roll_5d (行业5日一致预期滚动净利润标准差)

```
N日一致预期滚动净利润标准差=SQRT(∑(Yi - M)^2 /K) 
其中：Yi为统计区内一致预期净利润，M为统计区内一致预期净利润均值；K为统计样本数。
```

### pb_std_roll_5d (行业5日一致预期滚动市净率标准差)

```
N日一致预期滚动市净率标准差=SQRT(∑(Yi - M)^2 /K) 
其中：Yi为统计区内一致预期市净率，M为统计区内一致预期市净率均值；K为统计样本数。
```

### pe_std_roll_5d (行业5日一致预期滚动市盈率标准差)

```
N日一致预期滚动市盈率标准差=SQRT(∑(Yi - M)^2 /K) 
其中：Yi为统计区内一致预期市盈率，M为统计区内一致预期市盈率均值；K为统计样本数。
```

### eps_dev_roll_5d (行业5日一致预期滚动每股收益偏离度)

```
N日一致预期滚动每股收益偏离度=ABS（当前一致预期每股收益-N日一致预期每股收益均值）/ N日一致预期每股收益标准差
```

### np_dev_roll_5d (行业5日一致预期滚动净利润偏离度)

```
N日一致预期滚动净利润偏离度=ABS（当前一致预期净利润-N日一致预期净利润均值）/ N日一致预期净利润标准差
```

### pb_dev_roll_5d (行业5日一致预期滚动市净率偏离度)

```
N日一致预期滚动市净率偏离度=ABS（一致预期PB当前值-N日一致预期市净率均值）/N日一致预期市净率标准差
```

### pe_dev_roll_5d (行业5日一致预期滚动市盈率偏离度)

```
N日一致预期滚动市盈率偏离度=ABS（一致预期市盈率当前值-N日一致预期PE均值）/N日一致预期市盈率标准差
```

## 使用示例

```python
import pandas as pd
df = pd.read_parquet('.data/raw/gogoal/sentiment_con_dev_roll_citic/2024.parquet')
```

## 已知限制

- [matrix-build 注意 2026-05-29] raw 已是行业/指数维度聚合指标，字段中的成分股/样本股含义来自 GoGoal 计算口径。转 matrix 时必须保留 index_code/industry_code/industry_level，不得把它当股票级明细重新展开。
