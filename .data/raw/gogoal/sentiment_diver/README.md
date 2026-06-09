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

# sentiment_diver (个股市场分歧度)

> 导航: [[raw/gogoal/README|← 朝阳永续]] · [[raw/gogoal/FIELD_INDEX|字段索引]]

源表: `der_diver_stk` | 类型: by_year | 主键: ()

## 字段说明

| 字段 | 中文名 | 类型 | 说明 |
|------|--------|------|------|
| stock_code | 股票代码 | varchar |  |
| stock_name | 股票简称 | varchar |  |
| con_date | 预测日期 | date |  |
| con_year | 预测年度 | int | 例：2007，2008 |
| eps_std | 每股收益标准差 | float |  |
| np_std | 净利润标准差 | float |  |
| eps_diver | 每股收益分歧度 | float |  |
| np_diver | 净利润分歧度 | float |  |

## 枚举值定义与算法说明

### con_year (预测年度)

```
‘con_year'（预期年度）基准年每年5月1日进行调整，5月1日之前基准年为前年，5月1日后基准年为去年。例如：2017年4月30日，由于上市公司年报还未全部发布，则基准年为2015年；2017年5月1日起，基准年变为2016年。
```

### eps_std (每股收益标准差)

```
指标注释 1.股本统一到统计日
 
 2.按机构和时间双重加权确定报告权重
算法说明 SQRT(∑(Yi - M)^2 * Ki) 其中：每个预测EPS为Yi ，其对应的权重为Ki,M为一致预期EPS
```

### np_std (净利润标准差)

```
指标注释 按机构和时间双重加权确定报告权重
 
算法说明 SQRT(∑(Yi - M)^2 * Ki) 其中：每个预测净利润为Yi ，其对应的权重为Ki,M为一致预期净利润
```

### eps_diver (每股收益分歧度)

```
指标注释 1.股本统一到统计日 
 
 2.按机构和时间双重加权确定报告权重
 
 3.个股一致预期EPS为零时,结果为NULL
算法说明 SQRT(∑(Yi - M)^2 * Ki) /  个股一致预期EPS
 
 其中:yi 为卖方报告EPS; m为一致预期EPS;ki为报告权重;
```

### np_diver (净利润分歧度)

```
指标注释 1.按机构和时间双重加权确定报告权重
 2.个股一致预期净利润为零时,结果为NULL
算法说明 SQRT(∑(Yi - M)^2 * Ki) /  个股一致预期净利润
 
 其中:yi 为卖方报告净利润; m为一致预期净利润;ki为报告权重;
```

## 使用示例

```python
import pandas as pd
df = pd.read_parquet('.data/raw/gogoal/sentiment_diver/2024.parquet')
```
