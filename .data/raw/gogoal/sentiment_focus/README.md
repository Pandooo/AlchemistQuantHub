---
matrix_schema:
  ann_date_col: con_date
  biz_date_col: con_date
  symbol_col: stock_code
  form: OTV
  field_roles:
    ann_date: con_date
    biz_date: con_date
    symbol: stock_code
---

# sentiment_focus (个股市场关注度)

> 导航: [[raw/gogoal/README|← 朝阳永续]] · [[raw/gogoal/FIELD_INDEX|字段索引]]

源表: `der_focus_stk` | 类型: by_year | 主键: ()

## 字段说明

| 字段 | 中文名 | 类型 | 说明 |
|------|--------|------|------|
| stock_code | 股票代码 | varchar |  |
| stock_name | 股票简称 | varchar |  |
| con_date | 预测日期 | date |  |
| relative_report_num_10d | 个股10日相对报告数 | numeric |  |
| relative_report_num_25d | 个股25日相对报告数 | numeric |  |
| relative_report_num_75d | 个股75日相对报告数 | numeric |  |
| organ_num_10d | 个股10日机构覆盖数 | int |  |
| organ_num_25d | 个股25日机构覆盖数 | int |  |
| organ_num_75d | 个股75日机构覆盖数 | int |  |

## 枚举值定义与算法说明

### relative_report_num_10d (个股10日相对报告数)

```
指标注释 1.统计日为交易日 
 
 2.周期为交易日天数N：现包括：10、25、75 
 
 3.不含预测表数据 
 
 4.计算N日A股报告总量时,剔除了统计截止日前未上市公司个股报告数据
 
 5.计算N日A股报告总量时,并且剔除了统计开始日前已经退市的个股报告数据
算法说明 ln (1 + N日个股报告量/N日A股报告总量) * 1000
```

### organ_num_10d (个股10日机构覆盖数)

```
个股t日内至少有一篇报告记录的机构总量（含预测表）。
```

## 使用示例

```python
import pandas as pd
df = pd.read_parquet('.data/raw/gogoal/sentiment_focus/2024.parquet')
```
