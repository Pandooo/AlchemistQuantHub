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

# cn_cb_credit_rating — 可转债信用评级

> 导航: [[raw/ricequant/README|← 米筐]] · [[raw/ricequant/FIELD_INDEX|字段索引]]

## 数据来源

- **API**: `rqdatac.convertible.get_credit_rating(order_book_id)`
- **官方文档**: https://www.ricequant.com/doc/rqdata/python/convertible.html#get_credit_rating

## 用途

记录可转债（及对应发行人）的历史信用评级变更，包含评级机构、评级日期及评级结果。可用于：

- 构建信用评级因子（评级水平、评级变动方向）
- 筛选特定信用级别的可转债池（如 AA 及以上）
- 研究评级下调对转债价格的冲击

## 字段定义

| 字段名 | 类型 | 说明 |
|--------|------|------|
| `secu_code` | object | 转债代码（项目标准格式，如 `113050.SH`） |
| `credit_date` | datetime64 | 实际评级日期 |
| `info_date` | datetime64 | 信息录入/公告日期 |
| `info_source` | object | 信息来源（如"年度跟踪评级报告"） |
| `institution` | object | 评级机构名称（如"中诚信国际"、"联合资信"） |
| `credit` | object | 评级结果（如 `AAA`、`AA+`、`AA`、`AA-` 等） |
| `rice_create_tm` | datetime64 | 米筐数据入库时间 |

## 主键

`(secu_code, credit_date, institution)`

## 已知限制

- 快照型数据，全量一次性拉取
- 同一只转债可能被多家机构评级，合并使用时需指定机构或取最高/最低值
- `credit` 为字符串，排序比较需手动建立等级映射表（AAA > AA+ > AA > AA- > A+ …）
- `rice_create_tm` 为系统内部时间，非业务时间，一般不用于分析

## 使用示例

```python
import pandas as pd

df = pd.read_parquet(".cache/ricequant/cn_cb_credit_rating/data.parquet")

# 建立评级等级映射
RATING_ORDER = {
    "AAA": 7, "AA+": 6, "AA": 5, "AA-": 4,
    "A+": 3, "A": 2, "A-": 1, "BBB+": 0
}
df["credit_score"] = df["credit"].map(RATING_ORDER)

# 获取每只转债最新评级（取最近一次）
latest = (
    df.sort_values("credit_date")
    .groupby("secu_code")
    .last()
    .reset_index()[["secu_code", "credit_date", "institution", "credit", "credit_score"]]
)

# 筛选 AA 及以上
high_grade = latest[latest["credit_score"] >= 5]
print(f"AA及以上转债数量: {len(high_grade)}")
```
