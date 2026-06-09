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

# sentiment_con_dev (个股一致预期标准差和偏离度)

> 导航: [[raw/gogoal/README|← 朝阳永续]] · [[raw/gogoal/FIELD_INDEX|字段索引]]

源表: `der_con_dev_stk` | 类型: by_year | 主键: ()

## 字段说明

| 字段 | 中文名 | 类型 | 说明 |
|------|--------|------|------|
| stock_code | 股票代码 | varchar |  |
| stock_name | 股票简称 | varchar |  |
| con_date | 预测日期 | date |  |
| con_year | 预测年度 | int | 例：2007，2008 |
| eps_std_5d | 个股5日一致预期每股收益标准差 | numeric |  |
| eps_std_25d | 个股25日一致预期每股收益标准差 | numeric |  |
| eps_std_75d | 个股75日一致预期每股收益标准差 | numeric |  |
| np_std_5d | 个股5日一致预期净利润标准差 | numeric |  |
| np_std_25d | 个股25日一致预期净利润标准差 | numeric |  |
| np_std_75d | 个股75日一致预期净利润标准差 | numeric |  |
| pb_std_5d | 个股5日一致预期市净率标准差 | numeric |  |
| pb_std_25d | 个股25日一致预期市净率标准差 | numeric |  |
| pb_std_75d | 个股75日一致预期市净率标准差 | numeric |  |
| pe_std_5d | 个股5日一致预期市盈率标准差 | numeric |  |
| pe_std_25d | 个股25日一致预期市盈率标准差 | numeric |  |
| pe_std_75d | 个股75日一致预期市盈率标准差 | numeric |  |
| eps_dev_5d | 个股5日一致预期每股收益偏离度 | numeric |  |
| eps_dev_25d | 个股25日一致预期每股收益偏离度 | numeric |  |
| eps_dev_75d | 个股75日一致预期每股收益偏离度 | numeric |  |
| np_dev_5d | 个股5日一致预期净利润偏离度 | numeric |  |
| np_dev_25d | 个股25日一致预期净利润偏离度 | numeric |  |
| np_dev_75d | 个股75日一致预期净利润偏离度 | numeric |  |
| pb_dev_5d | 个股5日一致预期市净率偏离度 | numeric |  |
| pb_dev_25d | 个股25日一致预期市净率偏离度 | numeric |  |
| pb_dev_75d | 个股75日一致预期市净率偏离度 | numeric |  |
| pe_dev_5d | 个股5日一致预期市盈率偏离度 | numeric |  |
| pe_dev_25d | 个股25日一致预期市盈率偏离度 | numeric |  |
| pe_dev_75d | 个股75日一致预期市盈率偏离度 | numeric |  |

## 枚举值定义与算法说明

### con_year (预测年度)

```
‘con_year'（预期年度）基准年每年N月1日进行调整，N月1日之前基准年为前年，N月1日后基准年为去年。例如：2017年4月30日，由于上市公司年报还未全部发布，则基准年为201N年；2017年N月1日起，基准年变为2016年。
```

### eps_std_5d (个股5日一致预期每股收益标准差)

```
N日一致预期每股收益标准差=SQRT(∑(Yi - M)^2 /K) 
其中：Yi为统计区内一致预期每股收益，M为统计区内一致预期每股收益均值；K为统计样本数。
```

### np_std_5d (个股5日一致预期净利润标准差)

```
N日一致预期净利润标准差=SQRT(∑(Yi - M)^2 /K) 
其中：Yi为统计区内一致预期净利润，M为统计区内一致预期净利润均值；K为统计样本数。
```

### pb_std_5d (个股5日一致预期市净率标准差)

```
N日一致预期市净率标准差=SQRT(∑(Yi - M)^2 /K) 
其中：Yi为统计区内一致预期市净率，M为统计区内一致预期市净率均值；K为统计样本数。
```

### pe_std_5d (个股5日一致预期市盈率标准差)

```
N日一致预期市盈率标准差=SQRT(∑(Yi - M)^2 /K) 
其中：Yi为统计区内一致预期市盈率，M为统计区内一致预期市盈率均值；K为统计样本数。
```

### eps_dev_5d (个股5日一致预期每股收益偏离度)

```
N日一致预期每股收益偏离度=ABS（当前一致预期每股收益-N日一致预期每股收益均值）/ N日一致预期每股收益标准差
```

### np_dev_5d (个股5日一致预期净利润偏离度)

```
N日一致预期净利润偏离度=ABS（当前一致预期净利润-N日一致预期净利润均值）/ N日一致预期净利润标准差
```

### pb_dev_5d (个股5日一致预期市净率偏离度)

```
N日一致预期市净率偏离度=ABS（一致预期PB当前值-N日一致预期市净率均值）/N日一致预期市净率标准差
```

### pe_dev_5d (个股5日一致预期市盈率偏离度)

```
N日一致预期市盈率偏离度=ABS（一致预期市盈率当前值-N日一致预期PE均值）/N日一致预期市盈率标准差
```

## 使用示例

```python
import pandas as pd
df = pd.read_parquet('.data/raw/gogoal/sentiment_con_dev/2024.parquet')
```
