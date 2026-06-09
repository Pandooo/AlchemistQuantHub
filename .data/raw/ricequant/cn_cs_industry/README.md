---
matrix_schema:
  form: PENDING
  raw_structure: no_local_parquet_snapshot_schema_documented
  matrix_conversion: blocked_until_raw_landed
  conversion_note: README 保留 API 与字段口径, 但当前本地无 snapshot.parquet; 待 raw 文件落地后按 OV 快照契约恢复 raw_to_matrix。
---

# cn_cs_industry — A股行业分类数据 (申万+中信三级, 快照型)

> 导航: [[raw/ricequant/README|← 米筐]] · [[raw/ricequant/FIELD_INDEX|字段索引]]

## Matrix 转换状态

- raw 结构标签: `no_local_parquet_snapshot_schema_documented`
- 转换状态: `blocked_until_raw_landed`
- 说明: README 保留 API 与字段口径, 但当前本地无 `snapshot.parquet`; 待 raw 文件落地后按 `OV` 快照契约恢复 raw_to_matrix。

## 数据来源

- **提供商**: 米筐 RiceQuant (RQData)
- **API**: `rqdatac.get_instrument_industry(order_book_ids, source, level, date)`
- **官方文档**: https://www.ricequant.com/doc/rqdata/python/stock-mod

## 用途

为量化策略提供股票的行业分类标签，典型场景包括:

- **行业中性化**: 因子截面回归或组合构建时按行业做中性化处理
- **行业轮动**: 基于一级/二级行业维度构建行业动量、景气度等信号
- **分组回测**: 按行业分组统计因子收益、持仓暴露等
- **风险模型**: 构建 Barra 类风险模型的行业因子暴露矩阵

## 数据概况

| 项目 | 值 |
|------|-----|
| 文件格式 | Parquet (单快照) |
| 记录数 | 10,414 行 |
| 覆盖股票 | 约 5,200 只 A股 |
| 分类体系 | 申万 (sws) + 中信 (citics_2019) 各一条记录/股票 |
| 快照时间 | 2026-04-28 |

### 行业体系层级统计

| 分类体系 | 一级 | 二级 | 三级 |
|----------|------|------|------|
| 申万 (sws) | 31 | 131 | 337 |
| 中信 (citics_2019) | — | — | — |

## 目录结构

```
cn_cs_industry/
├── README.md
└── snapshot.parquet
```

## 字段定义

字段名即米筐 `get_instrument_industry()` 返回的原始名，`secu_code` 由 `order_book_id` 转换派生。

| 字段 | 类型 | 米筐原始名 | 说明 |
|------|------|-----------|------|
| order_book_id | object | 同名 | 米筐原始代码 (000001.XSHE) |
| secu_code | object | (派生) | 标准代码 (000001.SZ) |
| first_industry_code | object | 同名 | 一级行业代码 |
| first_industry_name | object | 同名 | 一级行业名称 |
| second_industry_code | object | 同名 | 二级行业代码 |
| second_industry_name | object | 同名 | 二级行业名称 |
| third_industry_code | object | 同名 | 三级行业代码 |
| third_industry_name | object | 同名 | 三级行业名称 |
| source | object | 同名 | 分类体系标识 (sws / citics_2019) |

## 主键

`(secu_code, source)` — 每只股票在每个分类体系下有且仅有一条记录。

## 已知限制

- **仅单日快照**: 当前数据为 2026-04-28 时点的静态快照，无历史行业变更记录。股票历史上的行业调整（如申万定期调整）不可追溯
- **历史查询需重新调用 API**: 如需某个历史时点的行业分类，须调用 `rqdatac.get_instrument_industry()` 并指定 `date` 参数重新获取
- **退市股票标记**: 部分退市股票的行业字段可能标记为 Unknown
- **source 参数差异**: API 支持 `citics`(中信一级)、`citics_2019`(中信2019版三级)、`sws_2021`(申万2021版三级)、`gildata`(聚源) 等多种分类体系，当前数据集仅包含 sws 和 citics_2019 两种
- **level 参数**: API 支持 `level=0`(全部层级)、`1`(一级)、`2`(二级)、`3`(三级)，当前数据以 `level=0` 获取，包含完整三级分类

## 使用示例

```python
import pandas as pd

df = pd.read_parquet('.cache/ricequant/cn_cs_industry/snapshot.parquet')

# 申万一级行业分布
sws = df[df['source'] == 'sws']
print(sws['first_industry_name'].value_counts().head(10))

# 查询某只股票的行业分类
stock = df[df['secu_code'] == '000001.SZ']
print(stock[['secu_code', 'source', 'first_industry_name', 'second_industry_name', 'third_industry_name']])

# 构建行业哑变量矩阵 (申万一级)
sws_ind = sws.pivot_table(index='secu_code', columns='first_industry_name', aggfunc='size', fill_value=0)
```
