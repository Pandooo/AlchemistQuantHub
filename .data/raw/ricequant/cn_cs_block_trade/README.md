---
matrix_schema:
  ann_date_col: trade_date
  biz_date_col: trade_date
  symbol_col: secu_code
  form: OTV
  field_roles:
    ann_date: trade_date
    biz_date: trade_date
    symbol: secu_code
---

# cn_cs_block_trade — A股大宗交易

> 导航: [[raw/ricequant/README|← 米筐]] · [[raw/ricequant/FIELD_INDEX|字段索引]]

## 数据来源

- **提供商**: 米筐 RQData
- **拉取 API**: `rqdatac.get_block_trade(codes, start_date, end_date)`
- **覆盖范围**: A股全市场
- **时间跨度**: 22 个分区文件

## 用途

提供大宗交易明细，常用于：

- 大宗折价/溢价因子：`(price - 收盘价) / 收盘价` 衡量大宗成交的价格信号
- 机构行为追踪：通过买卖方营业部识别机构席位，分析聪明资金动向
- 减持预警：结合限售解禁数据，大宗卖出可作为大股东减持信号
- 事件驱动：大额大宗交易后的价格漂移研究

## 数据概况

按年分区，每年一个 parquet 文件:

```
cn_cs_block_trade/
├── 2005.parquet
├── 2006.parquet
├── ...
└── 2026.parquet
```

共 22 个文件，总计约 4 MB。

## 字段定义

| 字段名 | 类型 | 说明 |
|--------|------|------|
| secu_code | object | 证券代码 |
| date | datetime64 | 成交日期 |
| price | float64 | 成交价（元） |
| volume | int64 | 成交量（股） |
| total_turnover | float64 | 成交额（元） |
| buyer | object | 买方营业部名称 |
| seller | object | 卖方营业部名称 |

## 主键

`(secu_code, date, buyer, seller)`

> 注意：同一股票同一日期可能有多笔大宗交易，通过买卖双方营业部组合区分。极少数情况下同一买卖方当天多次成交，此时主键存在重复，使用前需核查。

## 已知限制

- 大宗交易为场外协议，成交价可能与二级市场价格大幅偏离，直接用于净值计算需谨慎
- `buyer` / `seller` 为原始字符串，同一营业部在不同时期可能存在名称变更，做机构识别需做名称归一化
- 不包含协议转让、ETF 实物申赎等场外特殊交易
- 成交量单位为股（非手），与普通行情数据的手数口径不同，使用时注意换算

## 使用示例

```python
import rqdatac
rqdatac.init()

df = rqdatac.get_block_trade(
    codes=["000001.XSHE", "600000.XSHG"],
    start_date="2023-01-01",
    end_date="2023-12-31",
)
# 计算大宗折价率（需先合并收盘价）
# df["discount"] = (df["price"] - close_price) / close_price
```
