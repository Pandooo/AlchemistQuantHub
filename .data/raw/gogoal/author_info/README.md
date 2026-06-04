---
matrix_schema:
  symbol_col: author_id
  form: OV
  field_roles:
    symbol: author_id
---

# author_info (研究员信息表)

> 导航: [[raw/gogoal/README|← 朝阳永续]] · [[raw/gogoal/FIELD_INDEX|字段索引]]

源表: `rpt_author_information` | 类型: snapshot | 主键: ()

## 字段说明

| 字段 | 中文名 | 类型 | 说明 |
|------|--------|------|------|
| author_id | 研究员ID | int |  |
| author_name | 研究员姓名 | varchar |  |
| organ_id | 机构ID | int | 对应机构信息表（rpt_organ_information）中的id |
| organ_name | 机构简称 | varchar |  |
| is_incumbent | 是否在职 | int |  |
| y1 | 入职年份 | int |  |
| m1 | 入职月份 | int |  |
| y2 | 离职年份 | int |  |
| m2 | 离职月份 | int |  |

## 枚举值定义与算法说明

### organ_id (机构ID)

```
若人员所在机构为非报告撰写机构，则无法在机构信息表（rpt_organ_information）中找到对应条目。
```

### is_incumbent (是否在职)

```
代码 中文名
0 否
1 是
```

## 使用示例

```python
import pandas as pd
df = pd.read_parquet('.data/raw/gogoal/author_info/all.parquet')
```
