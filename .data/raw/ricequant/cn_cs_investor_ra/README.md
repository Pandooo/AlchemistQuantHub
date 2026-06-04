---
matrix_schema:
  ann_date_col: info_date
  biz_date_col: info_date
  symbol_col: secu_code
  form: OTV
  field_roles:
    ann_date: info_date
    biz_date: info_date
    symbol: secu_code
---

# cn_cs_investor_ra — A股投资者关系活动

> 导航: [[raw/ricequant/README|← 米筐]] · [[raw/ricequant/FIELD_INDEX|字段索引]]

## 数据来源（API）

```python
rqdatac.get_investor_ra(codes, start_date, end_date)
```

参数说明：
- `codes`：股票代码列表，如 `["000001.XSHE", "600000.XSHG"]`
- `start_date`：活动日期起始，如 `"2020-01-01"`
- `end_date`：活动日期截止，如 `"2024-12-31"`

## 用途

- 追踪机构调研频率，构建"被调研热度"因子
- 分析分析师/基金经理与上市公司的互动记录
- 结合持仓数据，研究调研活动对后续机构增减仓的预测能力
- 舆情/信息不对称研究：调研密集期是否伴随股价异动

## 数据概况

按年分区，每年一个 parquet 文件:

```
cn_cs_investor_ra/
├── 2012.parquet
├── 2013.parquet
├── ...
└── 2026.parquet
```

共 15 个文件，总计约 2.5 MB。

## 字段定义

| 字段名 | 类型 | 说明 |
|--------|------|------|
| secu_code | object | 证券代码（米筐格式） |
| date | datetime64 | 活动日期（调研发生日） |
| participant | object | 参与人（调研者姓名或机构代表） |
| institute | object | 参与机构名称 |
| detail | object | 活动详情（含主要问答摘要） |
| rice_create_tm | object | 米筐数据入库时间戳 |

## 主键

`(secu_code, date, institute)`

## 已知限制

- 数据覆盖 2012 年至今，共 15 个 parquet 文件（历史早期记录可能不完整）
- `detail` 字段为非结构化文本，直接使用需 NLP 预处理
- 同一天同一机构多位参与人时，主键可能存在重复，需去重或聚合
- 部分活动仅有机构名称，`participant` 字段可能为空
- 披露依赖上市公司主动公告，存在披露滞后或遗漏

## 使用示例

```python
import rqdatac
rqdatac.init()

df = rqdatac.get_investor_ra(
    codes=["000001.XSHE", "600000.XSHG"],
    start_date="2023-01-01",
    end_date="2024-12-31"
)
# 统计每只股票每月被调研次数
monthly_visits = (
    df.assign(ym=df["date"].dt.to_period("M"))
    .groupby(["secu_code", "ym"])
    .size()
    .rename("visit_count")
)
print(monthly_visits)
```
