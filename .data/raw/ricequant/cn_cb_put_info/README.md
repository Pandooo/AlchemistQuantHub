---
matrix_schema:
  ann_date_col: info_date
  biz_date_col: info_date
  symbol_col: secu_code
  form: OTV
  field_roles:
    ann_date: info_date
    biz_date: info_date
    symbol: secu_code
---

# cn_cb_put_info — 可转债回售信息

> 导航: [[raw/ricequant/README|← 米筐]] · [[raw/ricequant/FIELD_INDEX|字段索引]]

## 数据来源

- **API**: `rqdatac.convertible.get_put_info(order_book_id)`
- **官方文档**: https://www.ricequant.com/doc/rqdata/python/convertible.html#get_put_info

## 用途

记录可转债的回售条款触发与执行情况，包含登记期、回售价格、含息标志及回售金额等。可用于：

- 识别已触发回售条件的可转债（持有人保护分析）
- 计算回售对发行人的资金压力
- 结合回售条款判断下修动机（发行人通过下修规避回售）

## 字段定义

| 字段名 | 类型 | 说明 |
|--------|------|------|
| `secu_code` | object | 转债代码（项目标准格式，如 `113050.SH`） |
| `info_date` | datetime64 | 信息公告日期 |
| `enrollment_start_date` | datetime64 | 回售登记起始日 |
| `enrollment_end_date` | datetime64 | 回售登记截止日 |
| `exercise_price` | float64 | 回售价格（元） |
| `interest_included` | float64 | 是否含息（1.0 = 含息，0.0 = 不含息） |
| `interest_amount` | float64 | 含息金额（元） |
| `payment_date` | datetime64 | 回售资金到账日 |
| `put_amount` | float64 | 回售金额（亿元） |
| `put_code` | object | 回售代码（场内申报使用） |

## 主键

`(secu_code, info_date)`

## 已知限制

- [matrix-build 注意 2026-05-29] raw 是事件/区间型数据。转日频 matrix 时必须按业务生效日做 merge-asof 或区间展开，并保留显式退出/失效状态；禁止用普通 reindex().ffill() 改变事件语义。
- 快照型数据，全量一次性拉取
- `interest_included` 类型为 float64（而非 int64），0.0/1.0 表示布尔值，使用时注意类型转换
- `put_amount` 单位为亿元，与 `exercise_price`（元）量纲不同，使用时注意区分
- `put_code` 为回售申报代码，仅在登记期内有效，无业务分析价值

## 使用示例

```python
import pandas as pd

df = pd.read_parquet(".cache/ricequant/cn_cb_put_info/data.parquet")

# 查看近两年触发回售的可转债
recent_puts = df[df["enrollment_start_date"] >= "2024-01-01"].sort_values(
    "enrollment_start_date"
)
print(
    recent_puts[[
        "secu_code", "info_date", "enrollment_start_date",
        "enrollment_end_date", "exercise_price", "put_amount"
    ]]
)

# 统计各年回售总规模
df["year"] = pd.to_datetime(df["enrollment_start_date"]).dt.year
annual_put = df.groupby("year")["put_amount"].sum()
print(annual_put)
```
