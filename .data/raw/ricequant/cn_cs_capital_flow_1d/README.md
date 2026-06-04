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

# cn_cs_capital_flow_1d — A股资金流向

> 导航: [[raw/ricequant/README|← 米筐]] · [[raw/ricequant/FIELD_INDEX|字段索引]]

## 数据来源

- **提供商**: 米筐 RQData
- **拉取 API**: `rqdatac.get_capital_flow(codes, start_date, end_date)`
- **覆盖范围**: A股全市场
- **时间跨度**: 2010 ~ 2026（17 个分区文件）

## 用途

提供日频主动买卖资金流向数据，常用于：

- 主力净流入因子：`(buy_value - sell_value)` 或其标准化形式，衡量资金净流入强度
- 资金流向与价格关系：研究主力资金买入行为对短期价格的预测能力
- 市场情绪代理变量：全市场汇总净流入作为情绪指标
- 与换手率结合：量价资金综合因子

## 数据概况

按年分区，每年一个 parquet 文件:

```
cn_cs_capital_flow_1d/
├── 2010.parquet
├── 2011.parquet
├── ...
└── 2026.parquet
```

共 17 个文件，总计约 324 MB。

## 字段定义

| 字段名 | 类型 | 说明 |
|--------|------|------|
| secu_code | object | 证券代码 |
| date | datetime64 | 交易日期 |
| buy_volume | float64 | 主动买入量（股） |
| buy_value | float64 | 主动买入额（元） |
| sell_volume | float64 | 主动卖出量（股） |
| sell_value | float64 | 主动卖出额（元） |

## 主键

`(secu_code, date)`

## 已知限制

- "主动买卖"基于逐笔成交的价格方向判断（上涨成交为主买，下跌成交为主卖），不同数据商算法存在差异
- 停牌日无记录
- 资金流向数据由交易所公开逐笔数据重建，历史早期数据（2010 年前后）质量相对较低
- `buy_volume` / `sell_volume` 单位为股，与 `total_volume`（手）口径不同，合并行情数据时注意换算

## 使用示例

```python
import rqdatac
rqdatac.init()

df = rqdatac.get_capital_flow(
    codes=["000001.XSHE", "600000.XSHG"],
    start_date="2023-01-01",
    end_date="2023-12-31",
)
# 计算主力净流入
df["net_flow"] = df["buy_value"] - df["sell_value"]
```
