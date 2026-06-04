---
matrix_schema:
  ann_date_col: con_date
  biz_date_col: con_year
  biz_date_is_year: true
  symbol_col: organ_id
  form: OTV
  field_roles:
    ann_date: con_date
    biz_date: con_year
    symbol: organ_id
---

# organ_forecast (核心机构指数/行业预期表)

> 导航: [[raw/gogoal/README|← 朝阳永续]] · [[raw/gogoal/FIELD_INDEX|字段索引]]

源表: `der_organ_forecast` | 类型: by_year | 主键: ()

## 字段说明

| 字段 | 中文名 | 类型 | 说明 |
|------|--------|------|------|
| group_code | 组合代码 | varchar |  |
| group_name  | 组合简称 | varchar |  |
| group_type | 组合类型 | int |  |
| organ_id | 机构ID | int | 对应机构信息表（rpt_organ_information）中的organ_id |
| organ_name | 机构简称 | varchar |  |
| con_date | 一致预期日期 | date |  |
| con_year | 一致预期年度 | int |  |
| pei | 组合预期变动指数 | float |  |
| con_np | 一致预期净利润 | float | 归属母公司净利润 |
| con_pe | 一致预期市盈率 | float |  |

## 枚举值定义与算法说明

### group_type (组合类型)

```
数值 说明
2 指数
4 行业
值>=5为指数分行业 
5 上证A股分行业
6 上证180分行业
7 红利指数分行业
8 上证50分行业
9 超大盘分行业
10 上证新兴分行业
11 沪深300分行业
12 中证100分行业
13 中证500分行业
14 中证800分行业
15 中证700分行业
16 深证100R分行业，该指数2015年10月13日前简称为深证100
17 中小板指分行业，该指数2011年12月6日简称为中小板100
18 中小板综分行业，该指数2011年12月6日前简称为中小板指
19 创业板指分行业，该指数2015年10月13日前简称为创业板指数
20 国证50分行业，该指数2015年10月13日前简称为巨潮40
21 巨潮100分行业
22 国证300分行业，该指数2015年10月13日前简称为巨潮300
23 中标300分行业
24 中标50分行业
25 朝阳88分行业
说明：指数分行业成分股为指数和行业成分股的交集
```

### pei (组合预期变动指数)

```
指标注释 1.t为统计日，t-1日为t日上一个交易日； 
 
 2.t日卖方预测净利润取相关机构相关样本股t日前4个月内最新的报告净利润，如报告净利润为NULL，则最新的报告EPS*统计日前最新的总股本； 
 
 3.t-1日卖方预测净利润取相关机构相关样本股t-1日前4个月内最新的报告净利润，如报告净利润为NULL，则最新的报告EPS*统计日前最新的总股本； 
 
 4.如样本股卖方预测净利润为NULL,则取该样本股一致预期净利润； 
 
 5.PEIt-1为null时，默认初始值为100;
算法说明 PEIt = PEIt-1 ×（ t日组合样本股在t日的卖方预测利润之和 / t日组合样本股在t-1日的卖方预测净利润之和 ）
```

### con_np (一致预期净利润)

```
指标注释 1.样本股卖方预测净利润取相关机构相关样本股统计日前4个月内最新的报告净利润
 
 2.如报告净利润为NULL，则最新的报告EPS*统计日前最新的总股本
 
 3.如样本股卖方预测净利润为NULL,则取该样本股一致预期净利润
算法说明 sum(样本股卖方预测净利润 * 权益比例)
```

### con_pe (一致预期市盈率)

```
指标注释 1.sum(样本股卖方预测净利润)为0时；结果为NULL;
 
 2.样本股卖方报告预测净利润和报告EPS为NULL时，取统计日总股本；
算法说明 sum(样本股统计日收盘价 * 样本股报告预测净利润 / 样本股报告预测EPS * 权益比例) /  sum(样本股卖方预测净利润 * 比例)
```

## 使用示例

```python
import pandas as pd
df = pd.read_parquet('.data/raw/gogoal/organ_forecast/2024.parquet')
```

## 已知限制

- [matrix-build 注意 2026-05-29] raw 已是行业/指数/同业聚合结果。转 matrix 时必须保留 index_code/industry_code/industry_level 或排名口径，不能再按股票 universe 补成分状态。
