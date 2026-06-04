---
matrix_schema:
  symbol_col: secu_code
  form: OV
  field_roles:
    symbol: secu_code
---

# cn_cs_quote_1m — A股分钟级行情 (未复权)

> 导航: [[raw/ricequant/README|← 米筐]] · [[raw/ricequant/FIELD_INDEX|字段索引]]

## 数据来源

- **提供商**: 米筐 RQData
- **API**: `rqdatac.get_price(frequency='1m', adjust_type='none')`
- **官方文档**: https://www.ricequant.com/doc/rqdata/python/stock-mod
- **接入方式**: `agent/skills/data/ricequant/scripts/bootstrap_cs_quote_1m.py` 按年滚动 bootstrap

## 用途

A 股全市场 1 分钟级 OHLCV 行情数据, 适用于分钟级 alpha 信号、日内择时、tick-to-bar 因子构建等场景。配合 `cn_cs_adj_factor` 做复权。

## 数据概况

- **覆盖范围**: 2005-01 ~ 最新交易日 (按年分区, 增量 bootstrap 中)
- **标的数量**: 全市场 A 股 (~1400 → 5500 股, 逐年扩展)
- **频率**: 1 分钟 (240 bar/日)
- **预估总量**: ~286 GB wire bytes / ~100-150 GB 落库 (snappy 压缩)
- **分区**: 按年 (`{year}.parquet`)
- **主键**: `(secu_code, datetime)`

## 字段定义

| 字段 | 类型 | 说明 |
|------|------|------|
| secu_code | string | 证券代码 (项目标准 .SH/.SZ) |
| datetime | timestamp[ns] | 分钟时间戳 (开盘后第 N 分钟) |
| open | float64 | 开盘价 |
| high | float64 | 最高价 |
| low | float64 | 最低价 |
| close | float64 | 收盘价 |
| volume | float64 | 成交量 (股) |
| total_turnover | float64 | 成交额 (元) |
| num_trades | float64 | 成交笔数 |

## 配额成本

试用账号 1GB/账号·天 × 5 账号 = 5 GB/天, 全量需约 57 天。bootstrap 脚本支持配额 STOP 自动暂停, 次日跑同命令续传。

## 限制

- 米筐试用账号无 tick 数据
- 集合竞价 (9:25, 14:57) 已并入开盘/收盘 bar
- 停牌日无 bar

## 上游/下游

- 上游: `agent/skills/data/ricequant/scripts/bootstrap_cs_quote_1m.py`
- 下游: matrix 转换走 `quant_core.data.adapter.raw_to_matrix` (OTV 形态, 多 indicator 拆 OTV)
