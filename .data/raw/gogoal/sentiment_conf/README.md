---
matrix_schema:
  ann_date_col: con_date
  biz_date_col: con_year
  symbol_col: stock_code
  form: OTV
  biz_date_is_year: true
  field_roles:
    ann_date: con_date
    biz_date: con_year
    symbol: stock_code
---

# sentiment_conf (个股市场信心)

> 导航: [[raw/gogoal/README|← 朝阳永续]] · [[raw/gogoal/FIELD_INDEX|字段索引]]

源表: `der_conf_stk` | 类型: by_year | 主键: ()

## 字段说明

| 字段 | 中文名 | 类型 | 说明 |
|------|--------|------|------|
| stock_code | 股票代码 | varchar |  |
| stock_name | 股票简称 | varchar |  |
| con_date | 预测日期 | date |  |
| con_year | 预测年度 | int | 例：2007，2008 |
| market_conf_5d | 个股5日市场信心 | numeric |  |
| market_conf_10d | 个股10日市场信心 | numeric |  |
| market_conf_15d | 个股15日市场信心 | numeric |  |
| market_conf_25d | 个股25日市场信心 | numeric |  |
| market_conf_75d | 个股75日市场信心 | numeric |  |
| optimism_conf_5d | 个股5日乐观者信心 | numeric |  |
| optimism_conf_10d | 个股10日乐观者信心 | numeric |  |
| optimism_conf_15d | 个股15日乐观者信心 | numeric |  |
| optimism_conf_25d | 个股25日乐观者信心 | numeric |  |
| optimism_conf_75d | 个股75日乐观者信心 | numeric |  |
| pessimism_conf_5d | 个股5日悲观者信心 | numeric |  |
| pessimism_conf_10d | 个股10日悲观者信心 | numeric |  |
| pessimism_conf_15d | 个股15日悲观者信心 | numeric |  |
| pessimism_conf_25d | 个股25日悲观者信心 | numeric |  |
| pessimism_conf_75d | 个股75日悲观者信心 | numeric |  |

## 枚举值定义与算法说明

### con_year (预测年度)

```
‘con_year'（预期年度）基准年每年5月1日进行调整，5月1日之前基准年为前年，5月1日后基准年为去年。例如：2017年4月30日，由于上市公司年报还未全部发布，则基准年为2015年；2017年5月1日起，基准年变为2016年。
```

### market_conf_5d (个股5日市场信心)

```
指标注释 1.统计日为交易日 
 
 2.周期为交易日天数t；现包括：5、10、15、25、75
 
 3.一致预期EPS为NULL时,结果为NULL 
 
 4.统计日收盘价为NULL或为零时，结果为NULL
算法说明 （统计日一致预期EPS - 统计日t日前一致预期EPS）/ 统计日收盘价 * 100
```

### optimism_conf_5d (个股5日乐观者信心)

```
指标注释 1.统计日为交易日 
 
 2.周期为交易日天数t；现包括：5、10、15、25、75 
 
 3.两期数据都没有，结果为NULL
 
 4.本期存在数据，上期不存在，结果为NULL 
 
 5.本期不存在数据，上期存在，结果为0
 
 6.包含预测表数据 
 
 7.股本统一到统计日
 
 8.统计日收盘价为NULL或为零时，结果为NULL
算法说明 （统计日90天内最高报告EPS - 统计日t日前90天内最高报告EPS）/ 统计日收盘价 * 100
```

### pessimism_conf_5d (个股5日悲观者信心)

```
指标注释 1.统计日为交易日 
 
 2.周期为交易日天数t；现包括：5、10、15、25、75 
 
 3.两期数据都没有，结果为NULL 
 
 4.本期存在数据，上期不存在，结果为NULL
 
 5.本期不存在数据，上期存在，结果为0
 
 6.包含预测表数据
 
 7.股本统一到统计日
 
 8.统计日收盘价为NULL或为零时，结果为NULL
算法说明 （统计日90天内最低报告EPS - 统计日t日前90天内最低报告EPS）/ 统计日收盘价 * 100
```

## 使用示例

```python
import pandas as pd
df = pd.read_parquet('.data/raw/gogoal/sentiment_conf/2024.parquet')
```
