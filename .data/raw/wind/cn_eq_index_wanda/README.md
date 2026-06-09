---
matrix_schema:
  symbol_col: wind_code
  form: OV
  field_roles:
    symbol: wind_code
---

# cn_eq_index_wanda — 万得全 A 指数 (881001.WI)

> 导航: [[raw/wind/README|← Wind]] · [[raw/wind/FIELD_INDEX|字段索引]]

## 数据来源

Wind 金融终端 Oracle 落地库，源表两张 **JOIN**:

- `AIndexWindIndustriesEOD` (万得行业/概念指数日行情)
- `AIndexValuation` (指数估值)

**接入方式**: 半自动搬运
- 远端 `scripts/wind_export.py --only idx_wanda` 导出 (月度按需)
- 邮件搬运 → 本地 `skills/wind/scripts/wind_import.py` 入库
- 本地按 `trade_dt` 年份分区

**用途**: 万得全 A 市场整体行情 + 总市值, gild 不覆盖此指数, 为 Wind 独家数据。
用于 beta 计算/中性化基准/动量因子参考.

## 目录结构

```
cn_eq_index_wanda/
├── README.md
└── {year}.parquet    # 按 trade_dt 年份分区 (1990~2026, 8,619 行)
```

## 字段定义 (12 列)

| 字段 | 类型 | 说明 |
|------|------|------|
| `wind_code` | str | 指数代码 (固定 `881001.WI` 万得全 A) |
| `trade_dt` | date | 交易日 |
| `s_dq_preclose` | float | 前收盘 |
| `s_dq_open` | float | 开盘 |
| `s_dq_high` | float | 最高 |
| `s_dq_low` | float | 最低 |
| `s_dq_close` | float | 收盘 |
| `s_dq_change` | float | 涨跌额 (点数) |
| `s_dq_pctchange` | float | 涨跌幅 (%) |
| `s_dq_volume` | float | 成交量 (手) |
| `s_dq_amount` | float | 成交额 (元) |
| `mv_total` | float | 全 A 总市值 (万元, Wind 口径含所有 A 股) |

## 主键

`(wind_code, trade_dt)`

## 使用示例

```python
import pandas as pd

df = pd.read_parquet('.cache/wind/cn_eq_index_wanda/2024.parquet')

# 万得全 A 日收益率 (宽基市场基准)
mkt_ret = df.sort_values('trade_dt')['s_dq_pctchange'] / 100
```

## 已知限制

- 代码仅 `881001.WI` 一条 (万得全 A), 不是万得全指数族
- 总市值 `mv_total` 与 `cn_eq_index_quote` 的自由流通市值口径不同, 使用时注意区分
- **为什么用 Wind 而非 gild?** gild 不覆盖此指数。需要万得全 A 基准时优先 wind。
