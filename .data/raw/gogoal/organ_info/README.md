---
matrix_schema:
  symbol_col: organ_id
  form: OV
  field_roles:
    symbol: organ_id
---

# organ_info (机构信息表)

> 导航: [[raw/gogoal/README|← 朝阳永续]] · [[raw/gogoal/FIELD_INDEX|字段索引]]

源表: `rpt_organ_information` | 类型: snapshot | 主键: ()

## 字段说明

| 字段 | 中文名 | 类型 | 说明 |
|------|--------|------|------|
| organ_id | 机构ID | int |  |
| organ_name | 机构简称 | varchar |  |
| py_organ_name | 机构拼音 | varchar |  |
| organ_type | 机构分类 | int |  |
| is_con_forecast_organ | 是否一致预期选用机构 | int |  |
| is_over_50_reports | 是否一年内撰写报告50篇以上 | int | 针对全部报告，包括港股报告等 |
| is_hk_reports_organ | 是否港股报告撰写机构 | int |  |
| organ_full_name | 机构全称 | varchar |  |
| is_foreign_organ | 是否外资机构 | int |  |
| uscc | 统一社会信用代码 | varchar |  |

## 枚举值定义与算法说明

### organ_type (机构分类)

```
代码 中文名
1 其他投研机构
2 基金/信托/保险/期货
4 国际研究机构
5 券商研究所
```

### is_con_forecast_organ (是否一致预期选用机构)

```
代码 中文名
0 否
1 是
```

### is_over_50_reports (是否一年内撰写报告50篇以上)

```
代码 中文名
0 否，小于50篇
1 是，大于等于50篇
```

### is_hk_reports_organ (是否港股报告撰写机构)

```
代码 中文名
0 否
1 是
```

### is_foreign_organ (是否外资机构)

```
代码	中文名
0	否
1	是
```

## 使用示例

```python
import pandas as pd
df = pd.read_parquet('.data/raw/gogoal/organ_info/all.parquet')
```
