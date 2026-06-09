---
matrix_schema:
  ann_date_col: info_date
  biz_date_col: end_date
  symbol_col: secu_code
  form: OOTV
  field_roles:
    ann_date: info_date
    biz_date: end_date
    symbol: secu_code
    object1: secu_code
    object2: rank
    value: hold_percent_total
    snapshot_date: end_date
  object1_col: secu_code
  object2_col: rank
  snapshot_date_col: end_date
  value_col: hold_percent_total
  state_semantics: topn_holder_snapshot
  missing_semantics: outside_topn_unknown
---

# cn_cs_main_shareholder — A股十大股东

> 导航: [[raw/ricequant/README|← 米筐]] · [[raw/ricequant/FIELD_INDEX|字段索引]]

## 数据来源（API）

```python
rqdatac.get_main_shareholder(codes, start_date, end_date)
```

参数说明：
- `codes`：股票代码列表，如 `["000001.XSHE", "600000.XSHG"]`
- `start_date`：公告日起始，如 `"2020-01-01"`
- `end_date`：公告日截止，如 `"2024-12-31"`

## 用途

- 追踪机构/产业资本进出，构建主力资金动向因子
- 判断国资/外资持股占比变化，用于产权性质分析
- 结合质押/冻结字段，构建股权质押风险因子
- 计算股权集中度指标（HHI、CR5 等）

## 数据概况

按年分区，每年一个 parquet 文件:

```
cn_cs_main_shareholder/
├── 2005.parquet
├── 2006.parquet
├── ...
└── 2026.parquet
```

共 22 个文件，总计约 8.1 MB。

## 字段定义

| 字段名 | 类型 | 说明 |
|--------|------|------|
| secu_code | object | 证券代码（米筐格式） |
| date | datetime64 | 公告日期 |
| end_date | datetime64 | 报告期末日期 |
| rank | int64 | 持股排名（1 = 第一大股东，最多到 10） |
| shareholder_name | object | 股东名称 |
| shareholder_attr | object | 股东性质（国有法人、境外机构、自然人等） |
| shareholder_kind | object | 股东类别（A股、H股、B股等） |
| shareholder_type | object | 持股类型（流通股、限售股等） |
| hold_percent_total | float64 | 占总股本比例（%） |
| hold_percent_float | float64 | 占流通股比例（%） |
| share_pledge | float64 | 质押股数（股）；0 表示无质押 |
| share_freeze | float64 | 冻结股数（股）；0 表示无冻结 |

## 主键

`(secu_code, date, rank)`

## 已知限制

- [matrix-build 注意 2026-05-29] raw 是股票 x 股东排名 x 报告期的前十大披露，不是完整股东名册。转 matrix 时必须保留 rank/shareholder 维度或先定义聚合口径。
- 22 个 parquet 文件按年份分片存储
- 仅包含前十大股东，不含完整股东名册
- `end_date`（报告期末）早于 `date`（公告日），建议使用 `date` 对齐时间序列
- 季报/半年报/年报均会更新，更新频率约每季度一次
- `hold_percent_float` 在股东持有限售股时可能为 NaN（无流通股口径）
- `shareholder_attr` 分类标准存在历史变化，跨时段比较需注意口径一致性

## 使用示例

```python
import rqdatac
rqdatac.init()

df = rqdatac.get_main_shareholder(
    codes=["000001.XSHE", "600000.XSHG"],
    start_date="2023-01-01",
    end_date="2024-12-31"
)
# 计算前五大股东合计持股比例（CR5）
cr5 = (
    df[df["rank"] <= 5]
    .groupby(["secu_code", "date"])["hold_percent_total"]
    .sum()
    .rename("cr5")
)
print(cr5)
```
