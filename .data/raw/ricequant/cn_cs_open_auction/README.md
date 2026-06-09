---
matrix_schema:
  ann_date_col: date
  biz_date_col: date
  symbol_col: secu_code
  form: OTV
  field_roles:
    ann_date: date
    biz_date: date
    symbol: secu_code
---

# cn_cs_open_auction — A 股盘前集合竞价行情

> 导航: [[raw/ricequant/README|← 米筐]] · [[raw/ricequant/FIELD_INDEX|字段索引]]

## 数据说明

- **提供商**: 米筐 RQData
- **API**: `rqdatac.get_open_auction_info()`
- **官方文档**: https://www.ricequant.com/doc/rqdata/python/stock-mod
- **用途**: 记录 A 股每个交易日盘前集合竞价阶段（09:15-09:25）的截面行情快照，包含开盘参考价、五档盘口报价及对应挂单量。适用于开盘价预测、盘前流动性分析、开盘缺口因子构建、以及以集合竞价价格作为入场信号的策略研究。
- **接入方式**: `skills/ricequant/` skill 自动取数 → 按年落盘 parquet

## 数据概况

- **覆盖范围**: 2015-01-05 ~ 2026-05-25
- **标的数量**: 5,448 只 A 股（逐年增加）
- **总行数**: 10,741,156
- **总大小**: 619.6 MB
- **分区**: 按年（{year}.parquet），共 12 个文件

## 目录结构

按年分区，每年一个 parquet 文件：

```
cn_cs_open_auction/
├── 2015.parquet
├── 2016.parquet
├── ...
├── 2025.parquet
├── 2026.parquet
└── README.md
```

## 字段定义

| 字段 | 类型 | 说明 |
|------|------|------|
| secu_code | object | 证券代码（000001.SZ 格式） |
| date | datetime64[ns] | 标准化集合竞价快照时间戳（通常为 09:25 左右） |
| datetime | datetime64[ns] | RQData 原始集合竞价快照时间戳；历史分区已与 date 补齐对齐 |
| open | float64 | 集合竞价形成的参考开盘价（元） |
| last | float64 | 最新成交价（元） |
| high | float64 | 竞价阶段最高成交价（元） |
| low | float64 | 竞价阶段最低成交价（元） |
| limit_up | float64 | 当日涨停价（元） |
| limit_down | float64 | 当日跌停价（元） |
| prev_close | float64 | 前收盘价（元） |
| volume | float64 | 竞价阶段成交量（股） |
| total_turnover | float64 | 竞价阶段成交额（元） |
| prev_settlement | float64 | 前结算价（衍生品字段，股票通常为 0） |
| open_interest | float64 | 持仓量（衍生品字段，股票通常为 0） |
| a1 | float64 | 卖一价（元） |
| a2 | float64 | 卖二价（元） |
| a3 | float64 | 卖三价（元） |
| a4 | float64 | 卖四价（元） |
| a5 | float64 | 卖五价（元） |
| b1 | float64 | 买一价（元） |
| b2 | float64 | 买二价（元） |
| b3 | float64 | 买三价（元） |
| b4 | float64 | 买四价（元） |
| b5 | float64 | 买五价（元） |
| a1_v | float64 | 卖一挂单量（股） |
| a2_v | float64 | 卖二挂单量（股） |
| a3_v | float64 | 卖三挂单量（股） |
| a4_v | float64 | 卖四挂单量（股） |
| a5_v | float64 | 卖五挂单量（股） |
| b1_v | float64 | 买一挂单量（股） |
| b2_v | float64 | 买二挂单量（股） |
| b3_v | float64 | 买三挂单量（股） |
| b4_v | float64 | 买四挂单量（股） |
| b5_v | float64 | 买五挂单量（股） |

## 主键

`(secu_code, date)` — 每只股票每个交易日唯一一条集合竞价快照记录。

## 已知限制

- **覆盖起始 2015**: 米筐 RQData 集合竞价数据从 2015 年起可用，2015 年之前无数据
- **快照非逐 tick**: 每个交易日仅一条记录（约 09:25 时刻快照），不是集合竞价全程逐笔数据
- **停牌日无记录**: 停牌股票无竞价行情，需配合 `cn_cs_suspended_1d` 数据集判断停牌状态
- **重复快照处理**: 2026-05-12 源端返回过完全重复快照，已按 `(secu_code, date)` 去重保留最后一条
- **衍生品字段冗余**: `prev_settlement`、`open_interest` 为衍生品通用字段，在股票数据中通常为 0，可忽略
- **配额限制**: 数据量约 615 MB，初始化拉取消耗较大米筐流量配额

## 使用示例

```python
import pandas as pd

# 读取单年集合竞价数据
df = pd.read_parquet('.cache/ricequant/cn_cs_open_auction/2025.parquet')

# 取某只股票的集合竞价序列
stock = df[df['secu_code'] == '000001.SZ'].sort_values('date')
print(stock[['date', 'open', 'volume', 'b1', 'b1_v', 'a1', 'a1_v']].head())

# 构建开盘缺口因子: 集合竞价开盘价 vs 前收盘价
stock['gap'] = stock['open'] / stock['prev_close'] - 1
print(stock[['date', 'open', 'prev_close', 'gap']].head())

# 计算盘前买卖盘不平衡度 (order imbalance)
df['bid_vol'] = df[['b1_v', 'b2_v', 'b3_v', 'b4_v', 'b5_v']].sum(axis=1)
df['ask_vol'] = df[['a1_v', 'a2_v', 'a3_v', 'a4_v', 'a5_v']].sum(axis=1)
df['oi'] = (df['bid_vol'] - df['ask_vol']) / (df['bid_vol'] + df['ask_vol'])
```
