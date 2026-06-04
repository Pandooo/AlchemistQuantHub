---
matrix_schema:
  ann_date_col: trading_date
  biz_date_col: trading_date
  symbol_col: market
  form: OTV
  field_roles:
    ann_date: trading_date
    biz_date: trading_date
    symbol: market
---

# trading_calendar — 米筐全市场交易日历

> 导航: [[raw/ricequant/README|← 米筐]] · [[raw/ricequant/FIELD_INDEX|字段索引]]
> 下游: [[matrix/CATALOG|matrix 目录]]

## 数据来源

- **提供商**: 米筐 RiceQuant (RQData)
- **API**: `rqdatac.get_trading_dates(start_date, end_date, market=...)`
- **市场范围**: `cn`, `hk` (以本地 `rqdatac` 3.5.1.1 SDK 文档为准)
- **管线配置**: `data/pipeline/sources/ricequant/config.yaml` → `trading_calendar`

## 用途

- 回测日期对齐: 将自然日序列映射到交易日序列
- 跨市场节假日判断: 按 `market` 区分中国内地与香港市场日历
- 数据质检: `agent/skills/data/dq/scripts/dq_check.py` 优先读取本数据集做日历交叉检验

## 数据概况

| 项目 | 值 |
|------|-----|
| 文件 | `calendar.parquet` |
| 主键 | `(market, trading_date)` |
| 覆盖范围 | 1990-01-01 至 2026-12-31 (配置范围) |
| 数据状态 | 已于 2026-05-29 由 pipeline 落盘, 17,929 行, verify 正常 |

## 目录结构

```
trading_calendar/
├── README.md
└── calendar.parquet
```

## 字段定义

| 本地字段 | 米筐原始名 | 类型 | 说明 |
|----------|-----------|------|------|
| market | market 参数 | string | 交易市场, 当前为 `cn` / `hk` |
| trading_date | list 元素 | string | 交易日期, `YYYY-MM-DD` |

## 已知限制

- RQData 当前 SDK 文档只列出 `cn` 与 `hk` 两个 market；若后续 SDK 增加新市场, 需同步扩展 `config.yaml#datasets.trading_calendar.markets`。
- 本数据集仅记录开市日期, 不包含日内交易时段；连续竞价时段应按需调用 `get_trading_periods()`。
- 未来日期基于交易所已公布安排, 实际可能调整, 应定期重建。
- 旧 [[raw/ricequant/cn_trading_calendar/README|cn_trading_calendar/]] 为 A 股单市场遗留目录, 已由本数据集替代；当前仍保留, 待确认后再清理旧目录。

## 使用示例

```python
import pandas as pd

cal = pd.read_parquet(".data/raw/ricequant/trading_calendar/calendar.parquet")
cn_days = cal.loc[cal["market"] == "cn", "trading_date"]
hk_days = cal.loc[cal["market"] == "hk", "trading_date"]
```
