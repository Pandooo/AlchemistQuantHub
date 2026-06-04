---
matrix_schema:
  form: INDEX
  raw_structure: calendar_no_asset_axis
  matrix_conversion: not_direct_dataset
  conversion_note: 交易日历是全市场日历轴, 不是资产面板; 作为 calendar dependency 使用, 不直接转常规 matrix。
---
# cn_trading_calendar — A股交易日历 (legacy)

> 导航: [[raw/ricequant/README|← 米筐]] · [[raw/ricequant/FIELD_INDEX|字段索引]]
> 替代: [[raw/ricequant/trading_calendar/README|trading_calendar 全市场交易日历]]

> 状态: legacy。该目录仅保留历史 A 股单市场 parquet, 新管线与全局 registry 已切换到 [[raw/ricequant/trading_calendar/README|trading_calendar/]] (`market + trading_date`)。

## Matrix 转换状态

- raw 结构标签: `calendar_no_asset_axis`
- 转换状态: `not_direct_dataset`
- 说明: 交易日历是全市场日历轴, 不是资产面板; 作为 calendar dependency 使用, 不直接转常规 matrix。

## 数据来源

- **提供商**: 米筐 RiceQuant (RQData)
- **API**: `rqdatac.get_trading_dates(start_date, end_date, market='cn')`
- **官方文档**: https://www.ricequant.com/doc/rqdata/python/generic-api

## 用途

- 回测日期对齐 — 将自然日序列映射到交易日序列
- 节假日判断 — 判断某日是否为 A股/沪深交易所交易日
- 交易日序列生成 — 构建连续交易日索引, 用于因子计算和信号对齐

## 数据概况

| 项目 | 值 |
|------|-----|
| 文件数 | 1 (`calendar.parquet`) |
| 行数 | 6,543 |
| 覆盖范围 | 2000-01 ~ 2026-12 |
| 市场 | A股 / 沪深交易所 (`market='cn'`) |

## 目录结构

```
cn_trading_calendar/
├── README.md
└── calendar.parquet
```

## 字段定义

| 本地字段 | 米筐原始名 | 类型 | 说明 |
|----------|-----------|------|------|
| trading_date | — (list[datetime.date] 元素) | object (日期字符串) | 交易日期 |

> 米筐 `get_trading_dates()` 返回 `list[datetime.date]`, 落盘时转为字符串存储。

## 主键

`trading_date`

## 已知限制

- 已被 [[raw/ricequant/trading_calendar/README|trading_calendar/]] 替代；配额恢复并完成重建验证后, 下游应只引用新数据集。
- 仅包含 A股/沪深交易所交易日, 不含港股交易日 (港股需另行调用 `market='hk'`)
- 不含期货、期权等衍生品交易日历
- 未来日期 (如 2026 下半年) 为预估值, 基于已公布的节假日安排, 实际可能调整
- 辅助 API (`get_previous_trading_date()`, `get_next_trading_date()`, `get_latest_trading_date()`) 的结果未落盘, 需实时调用

## 使用示例

```python
import pandas as pd

cal = pd.read_parquet('.cache/ricequant/cn_trading_calendar/calendar.parquet')

# 取 2025 年交易日数量
cal_2025 = cal[cal['trading_date'].str.startswith('2025')]
print(f'2025 年交易日: {len(cal_2025)} 天')

# 判断某日是否为交易日
is_trading_day = '2025-05-01' in cal['trading_date'].values
print(f'2025-05-01 是交易日: {is_trading_day}')

# 取某区间内的交易日序列
mask = (cal['trading_date'] >= '2025-01-01') & (cal['trading_date'] <= '2025-06-30')
trading_days_h1 = cal.loc[mask, 'trading_date'].tolist()
```
