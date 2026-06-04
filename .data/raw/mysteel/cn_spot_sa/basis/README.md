---
matrix_schema:
  ann_date_col: date
  biz_date_col: date
  symbol_col: index_code
  form: OTV
  field_roles:
    ann_date: date
    biz_date: date
    symbol: index_code
---

# 纯碱 CZCE 基差 (cn_spot_sa/basis)

> 导航: [[raw/mysteel/README|← 钢联]] · [[raw/mysteel/FIELD_INDEX|字段索引]]

> 数据源: 钢联 Mysteel L3 listValue API
> 品种: 纯碱 (期货代码 SA, CZCE)
> 指标类型: 期现基差 (预计算, 现货 - 期货主力)
> 钢联节点: 金融 | 期货 | 郑州商品交易所 | 纯碱 | 基差

## 文件

- `data.parquet` — 长表, 1 个指标 (1,573 行)

## 字段

| 列 | 类型 | 说明 |
|----|------|------|
| index_code | str | 钢联指标代码 |
| date | datetime64 | 观测日期 |
| value | float | 基差值 (已为现货-期货差值, 可直接使用) |
| publish_time | datetime64 | 钢联发布时间 |

## 指标清单

| code | 名称 | 单位 | 频度 | 起始 | 说明 |
|------|------|------|------|------|------|
| FU00024313 | CZCE：纯碱：基差（日） | 元/吨 | 日 | 2019-12-12 | 对应研报"商品基差-主流现货基差-纯碱-sa" (系列二十二 p9 图 15) |

## 主键

`(index_code, date)`

## 相关数据

- 现货价: 见同级 [[raw/mysteel/cn_spot_sa/price/README|../price/]]
- 库存: 见同级 [[raw/mysteel/cn_spot_sa/inventory/README|../inventory/]]

## 已知限制

- 该指标是钢联**预计算**的基差序列 (即 `现货 - 期货主力`), 不是原始现货价, 直接用即可, 无需自行做基差计算.
- 起始 2019-12-12, 早于其则无数据.
- 注: 重构前该数据同时存在于旧 `cn_cm_soda_ash_basis_1d/` 和 `cn_cm_pta_sa_fundamental/`, 两份完全一致; 重构后统一落本目录, 已消除重复.

## 使用示例

```python
import pandas as pd
df = pd.read_parquet('.cache/mysteel/cn_spot_sa/basis/data.parquet')
basis = df.set_index('date')['value']  # 直接得基差时间序列
```
