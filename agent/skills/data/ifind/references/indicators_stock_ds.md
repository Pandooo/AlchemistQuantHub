# 股票日期序列指标映射 (THS_DS)

> 来源: 超级命令终端 → 数据函数 → 日期序列
> 发现日期: 2026-04-01

## API 端点

- POST `/date_sequence`
- 请求格式: 同 `basic_data_service` 的 `indipara` 数组格式

## 与 basic_data_service 的关键差异

| 差异点 | basic_data_service | date_sequence |
|--------|-------------------|---------------|
| 数据类型 | 单时点快照 | 时间序列 |
| 日期参数 | 在 `indiparams` 内指定 | 全局 `startdate`/`enddate` |
| indiparams 日期位 | `["2024-12-31", "100"]` | `["", "100"]`（**留空**） |
| 返回结构 | 每标的一行 | 每标的 × 每日期一行 |

## 指标共享

指标树与基础函数**完全相同**（共享同一套 `ths_*_stock` 指标代码）。
所有 `indicators_stock_basicdata.md` 中记录的指标均可用于 date_sequence。

## 额度

与基础函数共享额度池。预估: 标的数 × 交易日数 × 指标数。
