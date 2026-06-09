---
matrix_schema:
  symbol_col: stock_code
  form: OV
  field_roles:
    symbol: stock_code
---

# perf_express (业绩快报表)

> 导航: [[raw/gogoal/README|← 朝阳永续]] · [[raw/gogoal/FIELD_INDEX|字段索引]]

源表: `fin_performance_express` | 类型: by_year | 主键: (stock_code, declare_date)

缓存路径: `.cache/gogoal/perf_express/cn_eq_perf_express/`

## 字段说明

| 字段 | 中文名 | 类型 | 说明 |
|------|--------|------|------|
| company_code | 公司代码  | varchar |  |
| stock_code | 股票代码  | varchar |  |
| stock_name | 股票简称  | varchar |  |
| report_period | 快报类型 | int |  |
| report_year | 年度  | int |  |
| declare_date | 公告日期  | datetime |  |
| content | 快报描述  | varchar |  |
| tor | 营业收入 | float | 单位：万元 |
| tor_grate_yoy | 营业收入同比  | float |  |
| op | 营业利润 | float | 单位：万元 |
| op_grate_yoy | 营业利润同比  | float |  |
| tp | 利润总额 | float | 单位：万元 |
| tp_grate_yoy | 利润总额同比  | float |  |
| np | 净利润 | float | 单位：万元 |
| np_grate_yoy | 净利润同比  | float |  |
| eps | 每股收益 | float | 单位：元 |
| eps_grate_yoy | 每股收益同比  | float |  |
| roe | 加权平均净资产收益率  | float |  |
| roe_grate_yoy | 加权平均净资产收益率同比  | float |  |
| ta | 总资产 | float | 单位：万元 |
| ta_grate_yoy | 总资产同比  | float |  |
| na | 净资产 | float | 单位：万元 |
| na_grate_yoy | 净资产同比  | float |  |
| na_ps | 每股净资产 | float | 单位：元 |
| na_ps_grate_yoy | 每股净资产同比  | float |  |
| tc | 总股本 | float | 单位：万元 |
| tc_grate_yoy | 总股本同比  | float |  |
| chg_reason | 业绩变动原因  | varchar |  |
| sequence | 序列 | varchar | 用于生成唯一索引，无实际意义 |
| is_valid | 是否是有效数据  | int |  |
| kfnp | 扣除非经常性损益后的净利润 | float |  |

## 枚举值定义与算法说明

### report_period (快报类型)

```
代码 中文名
1 一季度报告
2 半年度报告
3 三季度报告
4 年度报告
```

## 使用示例

```python
import pandas as pd
df = pd.read_parquet('.cache/gogoal/perf_express/cn_eq_perf_express/2024.parquet')
```
