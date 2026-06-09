---
matrix_schema:
  ann_date_col: info_date
  biz_date_col: end_date
  symbol_col: secu_code
  form: OTV
  field_roles:
    ann_date: info_date
    biz_date: end_date
    symbol: secu_code
---

# cn_cs_holder_number — A股股东户数

> 导航: [[raw/ricequant/README|← 米筐]] · [[raw/ricequant/FIELD_INDEX|字段索引]]

## 数据来源（API）

```python
rqdatac.get_holder_number(codes, start_date, end_date)
```

参数说明：
- `codes`：股票代码列表，如 `["000001.XSHE", "600000.XSHG"]`
- `start_date`：公告日起始，如 `"2020-01-01"`
- `end_date`：公告日截止，如 `"2024-12-31"`

## 用途

- 跟踪上市公司股东户数变动，研究筹码集中度
- 构建股东集中度因子（户均持股数越大 → 筹码越集中）
- 判断主力建仓/派发节奏，与股价走势联合分析
- 衔接 A 股散户情绪指标研究

## 数据概况

按年分区，每年一个 parquet 文件:

```
cn_cs_holder_number/
├── 2005.parquet
├── 2006.parquet
├── ...
└── 2026.parquet
```

共 22 个文件，总计约 13 MB。

## 字段定义

| 字段名 | 类型 | 说明 |
|--------|------|------|
| secu_code | object | 证券代码（米筐格式，如 000001.XSHE） |
| info_date | datetime64 | 公告日期 |
| end_date | datetime64 | 截止日期（报告期末） |
| share_holders | float64 | 总股东户数（全口径） |
| a_share_holders | float64 | A 股股东户数 |
| avg_circulation_share_holders | float64 | 户均流通股数（股） |
| avg_share_holders | float64 | 户均持股数（股，全口径） |
| avg_a_share_holders | float64 | 户均 A 股持股数（股） |

## 主键

`(secu_code, info_date)`

## 已知限制

- 股东户数披露频率不固定，通常每月或每季度一次，部分公司更新滞后
- `end_date`（报告期末）早于 `date`（公告日），使用时注意避免未来数据
- 22 个 parquet 文件按年份分片存储
- A 股之外的 B 股、H 股户数不在本数据集覆盖范围

## 使用示例

```python
import rqdatac
rqdatac.init()

df = rqdatac.get_holder_number(
    codes=["000001.XSHE", "600000.XSHG"],
    start_date="2020-01-01",
    end_date="2024-12-31"
)
print(df[["secu_code", "date", "end_date", "a_share_holders", "avg_a_share_holders"]])
```
