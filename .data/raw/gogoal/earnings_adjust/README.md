---
matrix_schema:
  ann_date_col: current_create_date
  biz_date_col: report_year
  symbol_col: stock_code
  form: OTV
  biz_date_is_year: true
  field_roles:
    ann_date: current_create_date
    biz_date: report_year
    symbol: stock_code
---

# earnings_adjust (报告盈利预测调整表)

> 导航: [[raw/gogoal/README|← 朝阳永续]] · [[raw/gogoal/FIELD_INDEX|字段索引]]

源表: `rpt_earnings_adjust` | 类型: by_year | 主键: ()

## 字段说明

| 字段 | 中文名 | 类型 | 说明 |
|------|--------|------|------|
| report_id | 报告ID  | int | 对应卖方预测数据表（rpt_forecast_stk）中的report_id。
 <br/>仅针对个股报告和可信度大于4 |
| stock_code | 股票代码 | varchar |  |
| stock_name | 股票简称 | varchar |  |
| title | 标题 | varchar |  |
| report_type | 报告类型 | int |  |
| organ_id | 机构ID | int | 对应机构信息表（rpt_organ_infomation）中的organ_id |
| organ_name | 机构简称 | varchar |  |
| author | 研究员姓名 | varchar |  |
| report_year | 预测年度 | int |  |
| current_create_date | 本次预测日期 | date |  |
| previous_create_date | 上次预测日期 | date |  |
| current_forecast_np | 本次预测净利润 | float | 归属母公司净利润 |
| previous_forecast_np | 上次预测净利润 | float | 归属母公司净利润 |
| np_adjust_rate | 预期净利润调整比率 | float | 归属母公司净利润 |
| np_adjust_mark | 预期净利润调整调整标记 | int | 归属母公司净利润 |
| current_forecast_eps | 本次预测EPS | float |  |
| previous_forecast_eps | 上次预测EPS | float |  |
| eps_adjust_rate | EPS调整比率 | float | 按股本变动摊薄后 |
| is_capital_different | 本次和上次预测股本是否有差异 | int | 本次预测日期与上次预测日期之间是否发生股本变动 |
| eps_adjust_mark | EPS 调整标记 | int | 按股本变动摊薄后 |
| id | GoGoal 系统流水号 | int | 2026-06-08 PIT patch 补入 |
| entrytime | GoGoal 入库时间 | datetime | 2026-06-08 PIT patch 补入；PIT 可见性优先使用 |
| updatetime | GoGoal 最后更新时间 | datetime | 2026-06-08 PIT patch 补入 |
| tmstamp | GoGoal 增量标识 | int | 2026-06-08 PIT patch 补入 |

## 枚举值定义与算法说明

### report_type (报告类型)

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

### np_adjust_mark (预期净利润调整调整标记)

```
代码 中文名
1 未调
2 上调
3 下调
NULL 未知
```

### is_capital_different (本次和上次预测股本是否有差异)

```
代码 中文名
0 否
1 是
NULL 未知
```

### eps_adjust_mark (EPS 调整标记)

```
代码	中文名
1	未调
2	上调
3	下调
NULL	未知
```

## PIT 使用建议

本表 `current_create_date` 是本次预测日期, 适合做调整事件窗口；`entrytime` 是 GoGoal 入库可见时间, 更适合做 PIT 安全过滤。旧 WHF 的 `PEPS_ADJUST_RETURN_3M` / `PEPS_UP_RATIO_3M` 类逻辑使用最近 63 个 SHSZ 交易日窗口, 同时要求:

- `current_create_date in [start, T]`
- `entrytime <= next_session(T) 09:00`
- `current_forecast_eps` 与 `previous_forecast_eps` 非空
- 预测年度晚于截至 T 最新可见正式财报期

当前本地 parquet 已通过 2026-06-08 PIT patch 补入 `id`, `entrytime`, `updatetime`, `tmstamp`；补列按 `report_id, report_year, previous_create_date` left merge，未增加旧 raw 行数。后续构建 `PEPS_*` 明细口径时应补上 `entrytime <= next_session(T) 09:00` 过滤复核。

导出和合并时不要只按 `report_id` 去重；本表同一报告可包含多个预测年度和上次预测日期。推荐保留键至少为:

```text
report_id, report_year, previous_create_date
```

推荐过滤形态:

```python
visible = (
    df["current_create_date"].between(start, T)
    & (df["entrytime"] <= next_session_0900)
)
```

## 使用示例

```python
import pandas as pd
df = pd.read_parquet('.data/raw/gogoal/earnings_adjust/2024.parquet')
```
