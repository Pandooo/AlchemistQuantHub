---
matrix_schema:
  ann_date_col: con_date
  biz_date_col: con_date
  symbol_col: index_code
  form: OTV
  field_roles:
    ann_date: con_date
    biz_date: con_date
    symbol: index_code
---

# sentiment_organ_focus_idx (指数分机构关注度)

> 导航: [[raw/gogoal/README|← 朝阳永续]] · [[raw/gogoal/FIELD_INDEX|字段索引]]

源表: `der_organ_focus_idx` | 类型: by_year | 主键: ()

## 字段说明

| 字段 | 中文名 | 类型 | 说明 |
|------|--------|------|------|
| index_code | 指数代码 | varchar |  |
| index_name | 指数简称 | varchar |  |
| organ_id | 机构ID | int |  |
| organ_name | 机构简称 | varchar |  |
| con_date | 预测日期 | date |  |
| relative_report_num_10d | 指数10日相对报告量 | numeric |  |
| relative_report_num_25d | 指数25日相对报告量 | numeric |  |
| relative_report_num_75d | 指数75日相对报告量 | numeric |  |

## 枚举值定义与算法说明

### index_code (指数代码)

```
指数代码 指数简称
000002 上证A股
000010 上证180
000015 红利指数
000016 上证50
000043 超大盘
000067 上证新兴
000300 沪深300
000903 中证100
000905 中证500
000906 中证800
000907 中证700
399004 深证100R，2015年10月13日前简称为深证100
399005 中小板指，2011年12月6日简称为中小板100
399101 中小板综，2011年12月6日前简称为中小板指
399006 创业板指，2015年10月13日前简称为创业板指数
399310 国证50，2015年10月13日前简称为巨潮40
399312 国证300，2015年10月13日前简称为巨潮300
399313 巨潮100
816000 中标300
816050 中标50
930715 CS朝阳88
```

## 使用示例

```python
import pandas as pd
df = pd.read_parquet('.data/raw/gogoal/sentiment_organ_focus_idx/2024.parquet')
```

## 已知限制

- [matrix-build 注意 2026-05-29] raw 已是行业/指数维度聚合指标，字段中的成分股/样本股含义来自 GoGoal 计算口径。转 matrix 时必须保留 index_code/industry_code/industry_level，不得把它当股票级明细重新展开。
