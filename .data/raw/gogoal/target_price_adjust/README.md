---
matrix_schema:
  symbol_col: stock_code
  form: OV
  field_roles:
    symbol: stock_code
---

# target_price_adjust (报告目标价调整表)

> 导航: [[raw/gogoal/README|← 朝阳永续]] · [[raw/gogoal/FIELD_INDEX|字段索引]]

源表: `rpt_target_price_adjust` | 类型: by_year | 主键: ()

## 字段说明

| 字段 | 中文名 | 类型 | 说明 |
|------|--------|------|------|
| report_id | 报告ID  | int | 对应卖方预测数据表（rpt_forecast_stk）中的report_id。
 <br/>仅针对个股报告和可信度大于4 |
| stock_code | 股票代码 | varchar |  |
| stock_name | 股票简称 | varchar |  |
| title | 标题 | varchar |  |
| report_type | 研报类型 | int |  |
| organ_id | 机构ID | int | 对应机构信息表（rpt_organ_infomation）中的organ_id |
| organ_name | 机构简称 | varchar |  |
| author | 研究员姓名 | varchar |  |
| current_create_date | 本次预测日期 | date |  |
| previous_create_date | 上次预测日期 | date |  |
| current_target_price | 本次目标价 | float | 对应卖方预测数据表（rpt_forecast_stk)中的target_price |
| previous_target_price | 上次目标价 | float | 同上 |
| current_price | 当前价格 | float | A股单位人民币、深B单位港币、沪B单位美元、H股单位港币 |
| price_adjust_mark  | 目标价调整标记 | int |  |

## 枚举值定义与算法说明

### report_type (研报类型)

```
代码 中文名
21 非个股报告
22 一般个股报告
23 深度报告
24 调研报告
25 点评报告
26 新股研究
27 简评文章
28 港股研究
98 会议纪要
```

### price_adjust_mark  (目标价调整标记)

```
代码 中文名
1 未调
2 上调
3 下调
NULL 未知
```

## 使用示例

```python
import pandas as pd
df = pd.read_parquet('.data/raw/gogoal/target_price_adjust/2024.parquet')
```
