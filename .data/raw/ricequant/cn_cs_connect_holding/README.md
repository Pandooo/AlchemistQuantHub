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

# cn_cs_connect_holding — A股陆股通持仓明细

> 导航: [[raw/ricequant/README|← 米筐]] · [[raw/ricequant/FIELD_INDEX|字段索引]]

## 数据来源

- **提供商**: 米筐 RQData
- **拉取 API**: `rqdatac.get_stock_connect_holding_details(codes, start_date, end_date)`
- **覆盖范围**: 沪深港通标的（北向资金持仓标的）
- **时间跨度**: 2020 年全年 + 2021 年部分（2 个分区文件，拉取中断）

## 用途

提供陆股通（北向资金）参与者级别持仓明细（CCASS 颗粒度），常用于：

- 外资机构持仓追踪：识别主要境外机构（贝莱德、富达等）的持仓变动
- 外资聪明资金因子：大型机构净增持作为选股信号
- 外资持仓集中度：单只个股被外资机构持有的广度和深度
- 北向资金行为研究：与 `cn_cs_connect_1d`（日频聚合）配合使用获取更细颗粒度

## 数据概况

按年分区，每年一个 parquet 文件:

```
cn_cs_connect_holding/
├── 2020.parquet
├── 2021.parquet
├── 2022.parquet
├── 2023.parquet
└── 2024.parquet
```

共 5 个文件，总计约 14 MB（拉取中断，2021 年后数据缺失）。

## 字段定义

| 字段名 | 类型 | 说明 |
|--------|------|------|
| secu_code | object | 证券代码 |
| date | datetime64 | 持仓日期 |
| participant_number | object | CCASS 参与者编号（唯一标识机构） |
| ccass_name | object | CCASS 参与者名称（机构名称） |
| shares_holding | uint64 | 持股数量（股） |
| holding_ratio | float64 | 持股比例（占总股本，小数形式） |

## 主键

`(secu_code, date, participant_number)`

## 已知限制

- **数据量极大**：单年约 866 万行 / 1.9 GB，全量加载内存压力高，建议按标的或时间分批处理
- **覆盖期不完整**：当前仅有 2020 全年 + 2021 部分数据，拉取任务因数据量过大而中断，2021 年后数据缺失
- `holding_ratio` 为对应日期的持仓比例快照，不代表当日变动
- `participant_number` 为 CCASS 系统内部编号，机构名称与实际基金管理人名称可能存在多层托管关系，不可直接等同
- 港股通（南向资金）不在此数据集覆盖范围内

## 使用示例

```python
import rqdatac
rqdatac.init()

# 建议分批拉取，避免内存溢出
df = rqdatac.get_stock_connect_holding_details(
    codes=["000001.XSHE"],
    start_date="2020-01-01",
    end_date="2020-03-31",
)
# 按参与者汇总单只标的持仓变动
df_sorted = df.sort_values(["participant_number", "date"])
df_sorted["delta_shares"] = df_sorted.groupby("participant_number")["shares_holding"].diff()
```
