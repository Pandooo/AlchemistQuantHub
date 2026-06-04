---
matrix_schema:
  symbol_col: secu_code
  form: OV
  field_roles:
    symbol: secu_code
---

# cn_cs_concept — A股概念板块归属

> 导航: [[raw/ricequant/README|← 米筐]] · [[raw/ricequant/FIELD_INDEX|字段索引]]

## 数据说明

- **提供商**: 米筐 RQData
- **API**: `rqdatac.get_stock_concept()`
- **官方文档**: https://www.ricequant.com/doc/rqdata/python/stock-mod
- **用途**: 记录 A 股每只股票归属的概念板块（如"深港通"、"新能源"、"华为概念"等）及纳入日期，适用于概念板块轮动分析、主题投资筛选、事件驱动策略构建。
- **接入方式**: `skills/ricequant/` skill 自动取数 → 全量快照存为单文件 parquet

## 数据概况

- **覆盖范围**: 全市场快照（含纳入日期历史记录）
- **总行数**: 68,725（股票-概念对）
- **覆盖股票数**: 5,148 只
- **总大小**: 约 4 MB
- **分区**: 不分区，单文件快照

## 目录结构

全量快照，不按年分区：

```
cn_cs_concept/
├── snapshot.parquet
└── README.md
```

## 字段定义

| 字段 | 类型 | 说明 |
|------|------|------|
| secu_code | object | 证券代码 (000001.SZ 格式) |
| inclusion_date | datetime64[ns] | 该股票被纳入该概念板块的日期 |
| concept | object | 概念板块中文名称（如"深港通"、"广东自贸区"、"新能源车"等） |

## 主键

`(secu_code, concept)` — 每只股票与每个概念板块的组合唯一一行。

## 已知限制

- [matrix-build 注意 2026-05-29] 本数据集为静态/当前快照或冻结快照。可转 OV/字典 matrix，但不得作为历史回测中的历史状态、历史归属或历史资格直接回填；需要历史状态时应寻找事件/区间源或重新按历史日期拉取。
- **静态快照**: 当前文件为某时刻的全量快照，不含概念板块的剔除记录（无退出日期字段）
- **概念定义不统一**: 概念板块由交易所或米筐自行维护，颗粒度和命名风格不统一
- **数量不对等**: 同一只股票可归属多个概念，同一个概念通常包含数十到数百只股票
- **不含行业分类**: 概念板块不等同于行业分类；历史行业数据请优先使用已重建的聚源历史行业 matrix

## 使用示例

```python
import pandas as pd

# 读取概念板块数据
concept = pd.read_parquet('.cache/ricequant/cn_cs_concept/snapshot.parquet')

# 查询某只股票归属的所有概念
stock_concepts = concept[concept['secu_code'] == '000001.SZ']
print(stock_concepts[['concept', 'inclusion_date']].sort_values('inclusion_date'))

# 查询某概念板块包含的所有股票
theme = concept[concept['concept'] == '深港通']['secu_code'].tolist()
print(f"深港通成分股数量: {len(theme)}")

# 统计每个概念的成分股数量
concept_size = (
    concept.groupby('concept')['secu_code']
    .count()
    .sort_values(ascending=False)
)
print(concept_size.head(20))
```
