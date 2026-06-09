---
matrix_schema:
  ann_date_col: con_date
  biz_date_col: con_date
  symbol_col: stock_code
  form: OTV
  field_roles:
    ann_date: con_date
    biz_date: con_date
    symbol: stock_code
---

# stat_rating_strength_rank (个股一致预期评级强度同业位序  )

> 导航: [[raw/gogoal/README|← 朝阳永续]] · [[raw/gogoal/FIELD_INDEX|字段索引]]

源表: `der_rating_strength_rank` | 类型: by_year | 主键: ()

## 字段说明

| 字段 | 中文名 | 类型 | 说明 |
|------|--------|------|------|
| stock_code | 股票代码 | varchar |  |
| stock_name | 股票简称 | varchar |  |
| con_date | 一致预期日期 | date |  |
| con_rating_strength_rank | 个股一致评级强度同业位序 | numeric |  |
| tcap_rank | 个股总市值同业位序 | numeric |  |

## 枚举值定义与算法说明

### con_rating_strength_rank (个股一致评级强度同业位序)

```
个股一致评级强度同业位序 
指标注释 1.所在行业取申万二级行业
算法说明 （该股位序-1）/（成份股总数-1）* 100%
```

### tcap_rank (个股总市值同业位序)

```
个股总市值同业位序 
指标注释 1.所在行业取申万二级行业
算法说明 （该股位序-1）/（成份股总数-1）* 100%
```

## 使用示例

```python
import pandas as pd
df = pd.read_parquet('.data/raw/gogoal/stat_rating_strength_rank/2024.parquet')
```

## 已知限制

- [matrix-build 注意 2026-05-29] raw 已是行业/指数/同业聚合结果。转 matrix 时必须保留 index_code/industry_code/industry_level 或排名口径，不能再按股票 universe 补成分状态。
