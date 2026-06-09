---
matrix_schema:
  ann_date_col: info_date
  biz_date_col: end_date
  symbol_col: secu_code
  form: OTV
  field_roles:
    ann_date: info_date
    biz_date: end_date
    symbol: secu_code
---

# cn_cb_conversion_info — 可转债转股信息

> 导航: [[raw/ricequant/README|← 米筐]] · [[raw/ricequant/FIELD_INDEX|字段索引]]

## 数据来源

- **API**: `rqdatac.convertible.get_conversion_info(order_book_id)`
- **官方文档**: https://www.ricequant.com/doc/rqdata/python/convertible.html#get_conversion_info

## 用途

记录可转债每期转股的执行情况，包括累计转股量、本次转股量、剩余余额等，是追踪转债稀释进度的核心数据。可用于：

- 监控转债存量余额变化（剩余规模缩量分析）
- 计算历史转股压力（摊薄效应）
- 判断可转债是否接近实质性退出（余额极低）

## 字段定义

| 字段名 | 类型 | 说明 |
|--------|------|------|
| `secu_code` | object | 转债代码（项目标准格式，如 `113050.SH`） |
| `info_date` | datetime64 | 信息公告日期 |
| `total_amount_converted` | float64 | 累计转股金额（元） |
| `total_shares_converted` | float64 | 累计转股数量（股） |
| `remaining_amount` | float64 | 剩余未转股金额（元） |
| `amount_converted` | float64 | 本次转股金额（元） |
| `shares_converted` | float64 | 本次转股数量（股） |
| `end_date` | datetime64 | 本次转股截止日 |
| `conversion_price` | float64 | 本次适用转股价格（元/股） |

## 主键

`(secu_code, info_date)`

## 已知限制

- [matrix-build 注意 2026-05-29] raw 是事件/区间型数据。转日频 matrix 时必须按业务生效日做 merge-asof 或区间展开，并保留显式退出/失效状态；禁止用普通 reindex().ffill() 改变事件语义。
- 快照型数据，全量一次性拉取
- `total_amount_converted`、`remaining_amount` 单位为元，数量级较大，使用时建议转换为亿元
- `conversion_price` 为本次实际执行价格，可能因下修而与发行时不同，需与 `cn_cb_conversion_price` 对照

## 使用示例

```python
import pandas as pd

df = pd.read_parquet(".cache/ricequant/cn_cb_conversion_info/data.parquet")

# 计算转股进度（已转占发行总额比例）
df["converted_ratio"] = df["total_amount_converted"] / (
    df["total_amount_converted"] + df["remaining_amount"]
)

# 查看转股进度最高的转债
top = df.sort_values("converted_ratio", ascending=False).drop_duplicates("secu_code")
print(top[["secu_code", "converted_ratio", "remaining_amount"]].head(10))
```
