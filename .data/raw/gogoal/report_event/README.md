---
matrix_schema:
  symbol_col: stock_code
  form: OV
  field_roles:
    symbol: stock_code
---

# report_event (报告事件提示表)

> 导航: [[raw/gogoal/README|← 朝阳永续]] · [[raw/gogoal/FIELD_INDEX|字段索引]]

源表: `rpt_report_event` | 类型: by_year | 主键: ()

## 字段说明

| 字段 | 中文名 | 类型 | 说明 |
|------|--------|------|------|
| report_id | 报告ID | int |  |
| stock_code | 股票代码 | varchar |  |
| stock_name | 股票简称 | varchar |  |
| title | 标题 | varchar |  |
| organ_id | 机构ID | int | 对应机构信息表（rpt_organ_id）中的organ_id |
| organ_name | 机构简称 | varchar |  |
| author_name | 研究员姓名 | varchar |  |
| create_date | 撰写日期 | date |  |
| event_type | 事件类型 | int |  |
| event_name | 事件名称 | varchar |  |
| is_capital_change | 是否预测有股本变动 | int |  |

## 枚举值定义与算法说明

### event_type (事件类型)

```
代码 说明 
0 一般预测 
1 各种类型的增发、重组 
2 配股 
3 债转股 
4 股权激励 
5 股本回购 
6 股改 
7 送股 
8 "不考虑增发情况资产注入，公司股本不发生变动：
1、公司自有资金收购，不发生股本变动；
2、文字提到注入、收购、并购等，有具体项目；
3、不用考虑事件是否完成或并表，都做标记。" 
9 会计报表 
10 税率优惠 
11 其他 
12 新股
```

### is_capital_change (是否预测有股本变动)

```
代码 中文名
0 预期无股本变动，或研究员预期的股本变动已经完成，报告对应EPS已按报告日股本进行摊薄调整处理
1 预期有股本变动，表示未来可能面临增发、债转股等事件，因此最新股本与预测年股本可能存在差异，并造成EPS摊薄差异
NULL 未知
```

## 使用示例

```python
import pandas as pd
df = pd.read_parquet('.data/raw/gogoal/report_event/2024.parquet')
```
