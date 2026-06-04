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

# cn_cb_call_info — 可转债赎回信息

> 导航: [[raw/ricequant/README|← 米筐]] · [[raw/ricequant/FIELD_INDEX|字段索引]]

## 数据来源

- **API**: `rqdatac.convertible.get_call_info(order_book_id)`
- **官方文档**: https://www.ricequant.com/doc/rqdata/python/convertible.html#get_call_info

## 用途

记录可转债的强制赎回（赎回条款触发）及到期赎回事件，包含赎回价格、含息标志、赎回金额等关键信息。可用于：

- 构建可转债赎回风险因子
- 识别已触发强赎条件的存续可转债
- 赎回金额统计与规模分析

## 字段定义

| 字段名 | 类型 | 说明 |
|--------|------|------|
| `secu_code` | object | 转债代码（项目标准格式，如 `113050.SH`） |
| `info_date` | datetime64 | 信息公告日期 |
| `exercise_date` | datetime64 | 赎回执行日期 |
| `exercise_price` | float64 | 赎回价格（元） |
| `interest_included` | int64 | 是否含息（1 = 含息，0 = 不含息） |
| `interest_amount` | float64 | 含息金额（元） |
| `call_amount` | float64 | 赎回金额（亿元） |
| `record_date` | datetime64 | 股东登记日 |

## 主键

`(secu_code, info_date)`

## 已知限制

- [matrix-build 注意 2026-05-29] raw 是事件/区间型数据。转日频 matrix 时必须按业务生效日做 merge-asof 或区间展开，并保留显式退出/失效状态；禁止用普通 reindex().ffill() 改变事件语义。
- 快照型数据，一次性拉取全量，不按日期分片
- `call_amount` 单位为亿元，与 `exercise_price`（元）量纲不同，使用时注意区分
- 试用账号下历史覆盖范围以米筐实际授权为准

## 使用示例

```python
import pandas as pd

df = pd.read_parquet(".cache/ricequant/cn_cb_call_info/data.parquet")

# 查看近期触发强赎的可转债
recent_calls = df[df["exercise_date"] >= "2025-01-01"].sort_values("exercise_date")
print(recent_calls[["secu_code", "info_date", "exercise_date", "exercise_price", "call_amount"]])
```
