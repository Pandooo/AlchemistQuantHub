---
matrix_schema:
  ann_date_col: info_date
  biz_date_col: ex_dividend_date
  symbol_col: secu_code
  form: OTV
  field_roles:
    ann_date: info_date
    biz_date: ex_dividend_date
    symbol: secu_code
    value: dividend_cash_before_tax
  value_col: dividend_cash_before_tax
  state_semantics: dividend_event
---

# cn_cs_dividend_info — A股分红信息详情

> 导航: [[raw/ricequant/README|← 米筐]] · [[raw/ricequant/FIELD_INDEX|字段索引]]

## 数据来源

- **提供商**: 米筐 RQData
- **拉取 API**: `rqdatac.get_dividend_info(codes, start_date, end_date)`
- **覆盖范围**: A股全市场
- **时间跨度**: 22 个分区文件

## 用途

提供上市公司分红（现金股息 + 股票股息）的完整事件序列，常用于：

- 股息率因子计算：结合股本数据和价格，构建历史股息率时间序列
- 除权除息日处理：在自行计算复权因子时作为基础数据源
- 高送转预期因子：`dividend_bonus_share` / `dividend_transferred_share` 用于高送转题材量化
- 特别分红识别：通过 `special_dividend` 字段筛选非常规分红事件
- 现金流分析：公司股东回报能力研究

## 数据概况

按年分区，每年一个 parquet 文件:

```
cn_cs_dividend_info/
├── 2005.parquet
├── 2006.parquet
├── ...
└── 2026.parquet
```

共 22 个文件，总计约 1.1 MB。

## 字段定义

| 字段名 | 类型 | 说明 |
|--------|------|------|
| secu_code | object | 证券代码 |
| date | datetime64 | 预案公告日（董事会预案披露日） |
| info_date | datetime64 | 信息日期（数据记录的参考日） |
| ex_dividend_date | datetime64 | 除权除息日 |
| dividend_bonus_share | float64 | 每 10 股送股数（股） |
| dividend_transferred_share | float64 | 每 10 股转增股数（股） |
| dividend_cash_before_tax | float64 | 每 10 股税前派现（元） |
| dividend_type | object | 分红类型（如 "年度分红"、"中期分红"、"季度分红"） |
| sequence_num | int64 | 分红序号（同一公司当年第 N 次分红） |
| special_dividend | bool | 是否特别分红 |
| rice_create_tm | datetime64 | 米筐入库时间 |

## 主键

`(secu_code, date, sequence_num)`

> 注意：`date` 为预案公告日，同一股票同一年份可能有多次分红（对应不同 `sequence_num`），需按 `sequence_num` 区分。

## 已知限制

- 部分分红事件存在预案→股东大会→实施的多次状态更新，本数据集以最终实施记录为准，历史草案记录不保留
- `ex_dividend_date` 在预案阶段可能为空，需过滤 NaT 后再用于复权计算
- 税前派现不含个人所得税抵扣，实际到账金额因投资者身份不同而异，不建议直接作为税后收益使用
- 若与 `cn_cs_dividend`（聚合口径）对比，字段粒度不同，不可直接替换

## 使用示例

```python
import rqdatac
rqdatac.init()

df = rqdatac.get_dividend_info(
    codes=["000001.XSHE", "600000.XSHG"],
    start_date="2020-01-01",
    end_date="2023-12-31",
)
# 筛选现金分红（排除纯送转）
df_cash = df[df["dividend_cash_before_tax"] > 0]
# 换算每股税前股息（元/股）
df_cash["dps"] = df_cash["dividend_cash_before_tax"] / 10
```
