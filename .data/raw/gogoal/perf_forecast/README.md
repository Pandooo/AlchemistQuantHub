---
matrix_schema:
  symbol_col: stock_code
  form: OV
  field_roles:
    symbol: stock_code
---

# perf_forecast (业绩预告表)

> 导航: [[raw/gogoal/README|← 朝阳永续]] · [[raw/gogoal/FIELD_INDEX|字段索引]]

源表: `fin_performance_forecast` | 类型: by_year | 主键: (stock_code, declare_date)

缓存路径: `.cache/gogoal/perf_forecast/cn_eq_perf_forecast/`

## 字段说明

| 字段 | 中文名 | 类型 | 说明 |
|------|--------|------|------|
| company_code | 公司代码  | varchar |  |
| stock_code | 股票代码  | varchar |  |
| stock_name | 股票简称  | varchar |  |
| announce_type | 公告类型 | int |  |
| report_year | 预测年度  | int |  |
| report_period | 预测周期 | int |  |
| declare_date | 公告日期  | datetime |  |
| tor_ceiling | 营业收入上限 | float | 单位：万元 |
| tor_floor | 营业收入下限 | float | 单位：万元 |
| tor_rate_ceiling | 营业收入增长幅度上限  | float |  |
| tor_rate_floor | 营业收入增长幅度下限  | float |  |
| tor_description | 营业收入简述  | varchar |  |
| op_ceiling | 主营业务利润上限 | float | 单位：万元 |
| op_floor | 主营业务利润下限 | float | 单位：万元 |
| op_rate_ceiling | 主营业务利润增长幅度上限  | float |  |
| op_rate_floor | 主营业务利润增长幅度下限  | float |  |
| op_description | 主营业务利润简述  | varchar |  |
| np_ceiling | 净利润上限 | float | 单位：万元 |
| np_floor | 净利润下限 | float | 单位：万元 |
| np_rate_ceiling | 净利润增长幅度上限  | float |  |
| np_rate_floor | 净利润增长幅度下限  | float |  |
| np_type | 净利润类型 | int |  |
| np_description | 净利润简述  | varchar |  |
| eps_ceiling | EPS上限 | float | 单位：元 |
| eps_floor | EPS下限 | float | 单位：元 |
| eps_rate_ceiling | EPS增长幅度上限  | float |  |
| eps_rate_floor | EPS增长幅度下限  | float |  |
| eps_type | EPS类型 | int |  |
| eps_description | EPS简述  | varchar |  |
| chg_reason | 业绩变动原因  | varchar |  |
| sequence | 序列 | varchar | 用于生成唯一索引，无实际意义 |
| is_valid | 是否有效 | int |  |
| kcnp_ceiling | 扣非净利润预测(上限) | numeric |  |
| kcnp_rate_ceiling | 扣非净利润预测增长预测(上限) | numeric |  |
| kcnp_mark_ceiling | 扣非净利润预测标记(上限) | varchar |  |
| kcnp_floor | 扣非净利润预测(下限) | numeric |  |
| kcnp_rate_floor | 扣非净利润预测增长比例(下限) | numeric |  |
| kcnp_mark_floor | 扣非净利润预测标记(下限) | varchar |  |

## 枚举值定义与算法说明

### announce_type (公告类型)

```
代码  中文名
1  一季度报告
2  半年度报告
3  三季度报告
4  年度报告
5  澄清风险业绩预告
6  其他重大事项
7  其他更正补充公告
```

### report_period (预测周期)

```
代码 中文名
1    1-3月
2    1-6月
3    1-9月
4    1-12月
```

### np_type (净利润类型)

```
代码 中文名
0 未知
1 同向上升
2 同向下降
3 亏损
4 扭亏为盈
5 基本持平
```

### eps_type (EPS类型)

```
代码 中文名
0 未知
1 同向上升
2 同向下降
3 亏损
4 扭亏为盈
5 基本持平
```

### is_valid (是否有效)

```
代码 中文名
0 否
1 是
```

### kcnp_mark_ceiling (扣非净利润预测标记(上限))

```
代码 中文名
0 未知
1 同向上升
2 同向下降
3 亏损
4 扭亏为盈
5 基本持平
NULL
```

### kcnp_mark_floor (扣非净利润预测标记(下限))

```
代码 中文名
0 未知
1 同向上升
2 同向下降
3 亏损
4 扭亏为盈
5 基本持平
NULL
```

## 使用示例

```python
import pandas as pd
df = pd.read_parquet('.cache/gogoal/perf_forecast/cn_eq_perf_forecast/2024.parquet')
```
