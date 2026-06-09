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

# stat_rating_adjust_num (个股一致预期评级调整报告数)

> 导航: [[raw/gogoal/README|← 朝阳永续]] · [[raw/gogoal/FIELD_INDEX|字段索引]]

源表: `der_rating_adjust_num` | 类型: by_year | 主键: ()

## 字段说明

| 字段 | 中文名 | 类型 | 说明 |
|------|--------|------|------|
| stock_code | 股票代码 | varchar |  |
| stock_name | 股票简称 | varchar |  |
| con_date | 一致预期日期 | date |  |
| up_num_w | 个股周评级上调报告数 | int |  |
| up_num_m | 个股月评级上调报告数 | int |  |
| up_num_q | 个股季评级上调报告数 | int |  |
| down_num_w | 个股周评级下调报告数 | int |  |
| down_num_m | 个股月评级下调报告数 | int |  |
| down_num_q | 个股季评级下调报告数 | int |  |

## 枚举值定义与算法说明

### up_num_w (个股周评级上调报告数)

```
个股周评级上调报告数 
指标注释 1.统计日为交易日；
 2.周期为自然日天数；现包括：7（周）,30（月）,90（季）
 3.包含预测表数据;
算法说明 个股7日内评级报告数(含预测表)
```

### up_num_m (个股月评级上调报告数)

```
个股月评级上调报告数 
指标注释 1.统计日为交易日；
 2.周期为自然日天数；现包括：7（周）,30（月）,90（季）
 3.包含预测表数据;
算法说明 个股30日内评级报告数(含预测表)
```

### up_num_q (个股季评级上调报告数)

```
个股季评级上调报告数 
指标注释 1.统计日为交易日；
 2.周期为自然日天数；现包括：7（周）,30（月）,90（季）
 3.包含预测表数据;
算法说明 个股90日内评级报告数(含预测表)
```

### down_num_w (个股周评级下调报告数)

```
个股周评级下调报告数 
指标注释 1.统计日为交易日；
 2.周期为自然日天数；现包括：7（周）,30（月）,90（季）
 3.包含预测表数据;
算法说明 个股7日内评级报告数(含预测表)
```

### down_num_m (个股月评级下调报告数)

```
个股月评级下调报告数 
指标注释 1.统计日为交易日；
 2.周期为自然日天数；现包括：7（周）,30（月）,90（季）
 3.包含预测表数据;
算法说明 个股30日内评级报告数(含预测表)
```

### down_num_q (个股季评级下调报告数)

```
个股季评级下调报告数 
指标注释 1.统计日为交易日；
 2.周期为自然日天数；现包括：7（周）,30（月）,90（季）
 3.包含预测表数据;
算法说明 个股90日内评级报告数(含预测表)
```

## 使用示例

```python
import pandas as pd
df = pd.read_parquet('.data/raw/gogoal/stat_rating_adjust_num/2024.parquet')
```
