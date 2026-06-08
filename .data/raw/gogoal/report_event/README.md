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
| id | GoGoal 系统流水号 | int | 2026-06-08 PIT patch 补入；2020 年 2 个重复 `report_id` 的 4 行因补丁缺 `stock_code` 未安全补齐 |
| entrytime | GoGoal 入库时间 | datetime | 2026-06-08 PIT patch 补入；PIT 可见性优先使用 |
| updatetime | GoGoal 最后更新时间 | datetime | 2026-06-08 PIT patch 补入 |
| tmstamp | GoGoal 增量标识 | int | 2026-06-08 PIT patch 补入 |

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

## PIT 使用建议

本表 `create_date` 是报告撰写日, `entrytime` 是 GoGoal 入库可见时间。用于报告活动度或事件窗口时, 推荐同时约束 `create_date <= T` 与 `entrytime <= next_session(T) 09:00`。

2026-06-08 PIT patch 已按 `report_id` left merge 补入系统列, 未增加旧 raw 行数。例外: 2020 年 `report_id in {1262009, 1291119}` 各对应两只股票, 但补丁样例未包含 `stock_code`, 无法安全判定系统列归属；这 4 行保留系统列为空, 审计文件见 `logs/gogoal_pit_patch_audit/report_event_ambiguous_rows.csv`。后续若要补齐这 4 行, 需要重新导出 `report_event` 时包含 `stock_code` 或全字段。

## 使用示例

```python
import pandas as pd
df = pd.read_parquet('.data/raw/gogoal/report_event/2024.parquet')
```
