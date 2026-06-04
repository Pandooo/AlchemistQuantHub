---
matrix_schema:
  ann_date_col: con_date
  biz_date_col: con_year
  symbol_col: index_code
  form: OTV
  biz_date_is_year: true
  field_roles:
    ann_date: con_date
    biz_date: con_year
    symbol: index_code
---

# sentiment_con_dev_citic (中信行业一致预期标准差和偏离度)

> 导航: [[raw/gogoal/README|← 朝阳永续]] · [[raw/gogoal/FIELD_INDEX|字段索引]]

源表: `der_con_dev_citic` | 类型: by_year | 主键: ()

## 字段说明

| 字段 | 中文名 | 类型 | 说明 |
|------|--------|------|------|
| industry_code | 行业代码 | varchar |  |
| industry_name | 行业名称 | varchar |  |
| industry_level | 行业级别 | int |  |
| index_code | 指数代码 | varchar | 包含指数成分行业相应数据 |
| con_date | 预测日期 | date |  |
| con_year | 预测年度 | int | 例：2007，2008 |
| pei_std_5d | 行业5日PEI标准差 | numeric | PEI为“组合预期变动指数”代表组合一致预期净利润变化的指数 |
| pei_std_25d | 行业25日PEI标准差 | numeric |  |
| pei_std_75d | 行业75日PEI标准差 | numeric |  |
| pb_std_5d | 行业5日一致预期市净率标准差 | numeric |  |
| pb_std_25d | 行业25日一致预期市净率标准差 | numeric |  |
| pb_std_75d | 行业75日一致预期市净率标准差 | numeric |  |
| pe_std_5d | 行业5日一致预期市盈率标准差 | numeric |  |
| pe_std_25d | 行业25日一致预期市盈率标准差 | numeric |  |
| pe_std_75d | 行业75日一致预期市盈率标准差 | numeric |  |
| pei_dev_5d | 行业5日PEI偏离度 | numeric | 暂停用 |
| pei_dev_25d | 行业25日PEI偏离度 | numeric | 暂停用 |
| pei_dev_75d | 行业75日PEI偏离度 | numeric | 暂停用 |
| pb_dev_5d | 行业5日一致预期市净率偏离度 | numeric |  |
| pb_dev_25d | 行业25日一致预期市净率偏离度 | numeric |  |
| pb_dev_75d | 行业75日一致预期市净率偏离度 | numeric |  |
| pe_dev_5d | 行业5日一致预期市盈率偏离度 | numeric |  |
| pe_dev_25d | 行业25日一致预期市盈率偏离度 | numeric |  |
| pe_dev_75d | 行业75日一致预期市盈率偏离度 | numeric |  |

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

### con_year (预测年度)

```
‘con_year'（预期年度）基准年每年5月1日进行调整，5月1日之前基准年为前年，5月1日后基准年为去年。例如：2016年4月30日，由于上市公司年报还未全部发布，则基准年为2014年；2016年5月1日起，基准年变为2015年。
```

### pei_std_5d (行业5日PEI标准差)

```
N日PEI标准差=SQRT(∑(Yi - M)^2 /K) 
其中：Yi为统计区内PEI，M为统计区内PEI均值；K为统计样本数。
```

### pb_std_5d (行业5日一致预期市净率标准差)

```
N日一致预期市净率标准差=SQRT(∑(Yi - M)^2 /K) 
其中：Yi为统计区内一致预期市净率，M为统计区内一致预期市净率均值；K为统计样本数。
```

### pe_std_5d (行业5日一致预期市盈率标准差)

```
N日一致预期市盈率标准差=SQRT(∑(Yi - M)^2 /K) 
其中：Yi为统计区内一致预期市盈率，M为统计区内一致预期市盈率均值；K为统计样本数。
```

### pei_dev_5d (行业5日PEI偏离度)

```
组合PEI指标是为了度量行业或者指数有成分股变动时，行业或者指数净利润的连续性。PEIt　=　PEIt-1　×（　t日组合样本股在t日的一致预期净利润之和　/　t日组合样本股在t-1日的一致预期净利润之和　）；

备注：1.由于组合净利润存在负值的情况，因此 PEI的基值与起始点组合净利润的符号保持一致，组合净利润>=0,PEI=100;组合净利润<0,PEI=-100;2.如果T日组合样本股在T-1日的净利润为零，则T日的PEI值沿用T-1的PEI的值。3.如果T日组合样本股在T-1日净利润之和与T-1日的PEI值符号相反，则T日的PEI值乘以-1.
  
组合N日PEI偏离度=ABS（当前值-N日均值）/ N日标准差
```

### pb_dev_5d (行业5日一致预期市净率偏离度)

```
组合N日一致预期市净率偏离度=ABS（一致预期市净率当前值-一致预期市净率N日均值）/ 一致预期市净率N日标准差
```

### pe_dev_5d (行业5日一致预期市盈率偏离度)

```
组合N日一致预期市盈率偏离度=ABS（一致预期市盈率当前值-一致预期市盈率N日均值）/ 一致预期市盈率N日标准差
```

## 使用示例

```python
import pandas as pd
df = pd.read_parquet('.data/raw/gogoal/sentiment_con_dev_citic/2024.parquet')
```

## 已知限制

- [matrix-build 注意 2026-05-29] raw 已是行业/指数维度聚合指标，字段中的成分股/样本股含义来自 GoGoal 计算口径。转 matrix 时必须保留 index_code/industry_code/industry_level，不得把它当股票级明细重新展开。
