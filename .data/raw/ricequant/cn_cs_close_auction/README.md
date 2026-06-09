---
matrix_schema:
  form: PENDING
  raw_structure: no_local_raw_or_schema_unconfirmed
  matrix_conversion: blocked_until_contract_ready
  conversion_note: RiceQuant API 占位或权限/配额未完成落地, 当前缺少可验收 parquet schema; 待 raw 实际拉取后补字段角色并选择
    OTV/OOTV/OTTV/OTIV handler。
---
# cn_cs_close_auction — A 股收盘集合竞价行情 (试用限制，暂无数据)

> 导航: [[raw/ricequant/README|← 米筐]] · [[raw/ricequant/FIELD_INDEX|字段索引]]

## Matrix 转换状态

- raw 结构标签: `no_local_raw_or_schema_unconfirmed`
- 转换状态: `blocked_until_contract_ready`
- 说明: RiceQuant API 占位或权限/配额未完成落地, 当前缺少可验收 parquet schema; 待 raw 实际拉取后补字段角色并选择 OTV/OOTV/OTTV/OTIV handler。

## 数据说明

- **提供商**: 米筐 RQData
- **API**: `rqdatac.get_close_auction_info()`
- **官方文档**: https://www.ricequant.com/doc/rqdata/python/stock-mod
- **用途**: 记录 A 股每个交易日收盘集合竞价阶段（14:57-15:00）的截面行情快照，包含收盘参考价、五档盘口报价及对应挂单量。适用于收盘价预测、盘后流动性分析、尾盘集合竞价策略研究、以及收盘价与竞价价格偏差的因子构建。
- **接入方式**: `skills/ricequant/` skill 自动取数 → 按年落盘 parquet（当前因试用限制暂无数据）

## 数据概况

> **此目录当前为空目录，无任何 parquet 文件。**
>
> 原因：米筐 RQData **试用账号**不提供 `get_close_auction_info()` 接口权限，调用时返回权限不足错误。升级为正式订阅账号后方可拉取。

预期分区方式（升级后）：

- 覆盖范围：约 2018-09 起（沪深交易所引入收盘集合竞价制度）
- 分区方式：按年（{year}.parquet）

## 目录结构

```
cn_cs_close_auction/
└── README.md        ← 当前仅有说明文件，无数据
```

升级账号后预期结构：

```
cn_cs_close_auction/
├── 2018.parquet     ← 2018-09-起（沪深引入收盘竞价）
├── 2019.parquet
├── ...
├── 2025.parquet
├── 2026.parquet
└── README.md
```

## 字段定义

根据米筐 API 文档，预期字段与 `cn_cs_open_auction` 同结构：

| 字段 | 类型 | 说明 |
|------|------|------|
| secu_code | object | 证券代码（000001.SZ 格式） |
| date | datetime64[ns] | 收盘集合竞价快照时间戳（通常为 15:00 前后） |
| open | float64 | 竞价阶段参考开盘价（元） |
| last | float64 | 最新成交价（元） |
| high | float64 | 竞价阶段最高价（元） |
| low | float64 | 竞价阶段最低价（元） |
| limit_up | float64 | 当日涨停价（元） |
| limit_down | float64 | 当日跌停价（元） |
| prev_close | float64 | 前收盘价（元） |
| volume | float64 | 竞价阶段成交量（股） |
| total_turnover | float64 | 竞价阶段成交额（元） |
| a1 ~ a5 | float64 | 卖一至卖五价格（元） |
| b1 ~ b5 | float64 | 买一至买五价格（元） |
| a1_v ~ a5_v | float64 | 卖一至卖五挂单量（股） |
| b1_v ~ b5_v | float64 | 买一至买五挂单量（股） |

*实际字段以升级后拉取的真实数据为准，上述为基于 API 文档和同类数据集（cn_cs_open_auction）的预期推断。*

## 主键

预期为 `(secu_code, date)` — 每只股票每个交易日唯一一条收盘竞价快照。

## 已知限制

- **试用账号权限不足**: 当前米筐 RQData 试用账号无法访问 `get_close_auction_info()` 接口，目录为空
- **制度起始 2018-09**: A 股收盘集合竞价制度于 2018 年 9 月引入，此前无此类数据
- **升级后补数计划**: 正式订阅后需执行历史全量拉取（预计 2018-09 至今）
- **与盘前竞价对比**: 收盘竞价（close_auction）数据量预期与 `cn_cs_open_auction` 相近，约 500 MB 量级

## 使用示例

数据到位后的预期使用方式（参考 `cn_cs_open_auction`）：

```python
import pandas as pd

# 升级账号并拉取数据后
df = pd.read_parquet('.cache/ricequant/cn_cs_close_auction/2025.parquet')

# 收盘竞价 vs 正式收盘价对比
quote = pd.read_parquet('.cache/ricequant/cn_cs_quote_1d/2025.parquet')
# 提取日期（去除时间戳）
df['trade_date'] = df['date'].dt.date
merged = df.merge(
    quote[['secu_code', 'date', 'close']].assign(trade_date=lambda x: x['date'].dt.date),
    on=['secu_code', 'trade_date'], how='inner'
)
# 竞价结束时的 last 与最终收盘价偏差
merged['close_diff'] = (merged['last'] - merged['close']).abs()
```
