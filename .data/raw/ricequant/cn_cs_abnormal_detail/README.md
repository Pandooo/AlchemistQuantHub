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

# cn_cs_abnormal_detail — A股龙虎榜席位明细

> 导航: [[raw/ricequant/README|← 米筐]] · [[raw/ricequant/FIELD_INDEX|字段索引]]

## 数据说明

- **提供商**: 米筐 RQData
- **API**: `rqdatac.get_abnormal_stocks_detail()`
- **官方文档**: https://www.ricequant.com/doc/rqdata/python/stock-mod
- **用途**: 龙虎榜席位级别明细，精确到每个上榜营业部的买入/卖出金额及排名，可用于追踪游资席位、分析主力资金流向，是龙虎榜策略的核心数据。
- **接入方式**: `skills/ricequant/` skill 自动取数 → 按年落盘 parquet

## 数据概况

- **覆盖范围**: 2015-01 ~ 2026-04
- **总行数**: 150,970
- **总大小**: 约 20 MB
- **分区**: 按年 ({year}.parquet)，共 12 个文件

## 目录结构

按年分区，每年一个 parquet 文件：

```
cn_cs_abnormal_detail/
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
| secu_code | object | 证券代码 (000001.SZ 格式) |
| date | datetime64[ns] | 上榜日期 |
| side | object | 买卖方向，"buy" 为买入席位，"sell" 为卖出席位 |
| rank | int64 | 席位排名 (1~5，按买入/卖出金额从大到小) |
| agency | object | 营业部或机构全称（如"东方财富证券股份有限公司拉萨团结路第二证券营业部"） |
| buy_value | float64 | 当日该席位买入金额 (元) |
| sell_value | float64 | 当日该席位卖出金额 (元) |
| type | object | 异常类型代码，与 cn_cs_abnormal 中 type 字段含义一致 |
| reason | object | 上榜原因中文描述 |

## 主键

`(secu_code, date, type, side, rank)` — 每只股票每天每种异常类型的买卖两侧各最多 5 个席位。

## 已知限制

- [matrix-build 注意 2026-05-29] raw 是龙虎榜席位 TopN 明细。转 matrix 时必须保留 type/side/rank/agency 维度或先聚合；席位缺失不代表该席位当日为 0。
- **时间范围**: 从 2015 年开始，无早期数据（早于 2015 年的席位信息未纳入）
- **机构席位合并**: 部分机构（如公募基金）以"机构专用"代替具体营业部名称，无法区分具体机构
- **席位数量不固定**: 部分日期/股票的上榜席位少于 5 个，不足 5 席时实际行数相应减少
- **配额限制**: 米筐 RQData 每日流量配额 1 GB

## 使用示例

```python
import pandas as pd

# 读取龙虎榜席位明细
df = pd.read_parquet('.cache/ricequant/cn_cs_abnormal_detail/2025.parquet')

# 查看某只股票的买入席位
stock_detail = df[(df['secu_code'] == '000001.SZ') & (df['side'] == 'buy')]
print(stock_detail[['date', 'rank', 'agency', 'buy_value']].sort_values('date'))

# 统计历史上买入次数最多的游资席位（龙虎榜常客）
all_years = pd.concat([
    pd.read_parquet(f'.cache/ricequant/cn_cs_abnormal_detail/{y}.parquet')
    for y in range(2020, 2026)
])
hot_agencies = (
    all_years[all_years['side'] == 'buy']
    .groupby('agency')['buy_value']
    .agg(['count', 'sum'])
    .sort_values('sum', ascending=False)
    .head(20)
)
print(hot_agencies)
```
