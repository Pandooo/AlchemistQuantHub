---
matrix_schema:
  symbol_col: secu_code
  form: OV
  field_roles:
    symbol: secu_code
---

# cn_cb_industry — 可转债行业分类

> 导航: [[raw/ricequant/README|← 米筐]] · [[raw/ricequant/FIELD_INDEX|字段索引]]

## 数据说明
- **来源**: 米筐 RQData `convertible.get_instrument_industry()`
- **内容**: 可转债对应正股的行业分类信息
- **频率**: 快照型

## 数据概况
- **文件数**: 1 个 parquet 文件
- **总行数**: 1,088
- **总大小**: 0.0 MB

## 字段定义
| 字段 | 类型 | 说明 |
|------|------|------|
| secu_code | string | 证券代码 |
| first_industry_code | string |  |
| first_industry_name | string |  |

## 主键
`(secu_code, date)`

## 使用示例
```python
import pandas as pd
df = pd.read_parquet(".cache/ricequant/cn_cb_industry/")
```

## 已知限制

- [matrix-build 注意 2026-05-29] 本数据集为静态/当前快照或冻结快照。可转 OV/字典 matrix，但不得作为历史回测中的历史状态、历史归属或历史资格直接回填；需要历史状态时应寻找事件/区间源或重新按历史日期拉取。
