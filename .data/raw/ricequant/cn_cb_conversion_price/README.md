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

# cn_cb_conversion_price — 可转债转股价格变更

> 导航: [[raw/ricequant/README|← 米筐]] · [[raw/ricequant/FIELD_INDEX|字段索引]]

## 数据来源

- **API**: `rqdatac.convertible.get_conversion_price(order_book_id)`
- **官方文档**: https://www.ricequant.com/doc/rqdata/python/convertible.html#get_conversion_price

## 用途

记录可转债转股价格的历次变更记录，包括初始设定价格、下修调整及特殊事件调整等。可用于：

- 构建转股溢价率时间序列（需配合 `cn_cb_close_price_1d`）
- 识别已发生转股价下修的标的（信号因子）
- 分析发行人下修行为与正股走势的关联

## 字段定义

| 字段名 | 类型 | 说明 |
|--------|------|------|
| `secu_code` | object | 转债代码（项目标准格式，如 `113050.SH`） |
| `info_date` | datetime64 | 变更公告日期 |
| `effective_date` | datetime64 | 新转股价生效日期 |
| `conversion_price` | float64 | 变更后的转股价格（元/股） |
| `change_reason` | object | 变更原因（如"向下修正"、"除权除息"等） |

## 主键

`(secu_code, effective_date)`

## 已知限制

- [matrix-build 注意 2026-05-29] raw 是事件/区间型数据。转日频 matrix 时必须按业务生效日做 merge-asof 或区间展开，并保留显式退出/失效状态；禁止用普通 reindex().ffill() 改变事件语义。
- 快照型数据，全量一次性拉取
- 同一只转债可能存在多条记录（多次下修），需按 `effective_date` 排序取最新生效值
- `change_reason` 为文本字段，表述不统一，需做归类处理后使用
- 部分早期转债数据可能不完整

## 使用示例

```python
import pandas as pd

df = pd.read_parquet(".cache/ricequant/cn_cb_conversion_price/data.parquet")

# 获取每只转债当前（最新）转股价
latest_price = (
    df.sort_values("effective_date")
    .groupby("secu_code")
    .last()
    .reset_index()[["secu_code", "effective_date", "conversion_price"]]
)

# 统计下修次数
downward_adj = df[df["change_reason"].str.contains("修正|下修", na=False)]
adj_count = downward_adj.groupby("secu_code").size().rename("downward_adj_count")
print(adj_count.sort_values(ascending=False).head(10))
```
