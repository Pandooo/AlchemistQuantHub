---
matrix_schema:
  ann_date_col: con_date
  biz_date_col: con_year
  symbol_col: index_code
  form: OTV
  biz_date_is_year: true
  field_roles:
    ann_date: con_date
    biz_date: con_year
    symbol: index_code
---

# sentiment_adjust_speed_idx (指数调整速度和广度)

> 导航: [[raw/gogoal/README|← 朝阳永续]] · [[raw/gogoal/FIELD_INDEX|字段索引]]

源表: `der_adjust_speed_idx` | 类型: by_year | 主键: ()

## 字段说明

| 字段 | 中文名 | 类型 | 说明 |
|------|--------|------|------|
| index_code | 指数代码 | varchar |  |
| index_name | 指数简称 | varchar |  |
| con_date | 预测日期 | date |  |
| con_year | 预测年度 | int | 例：2007，2008 |
| adjust_speed_10d_1 | 指数10日综合调整速度(算法1) | numeric |  |
| adjust_speed_10d_2 | 指数10日综合调整速度(算法2) | numeric |  |
| adjust_speed_25d_1 | 指数25日综合调整速度(算法1) | numeric |  |
| adjust_speed_25d_2 | 指数25日综合调整速度(算法2) | numeric |  |
| up_speed_10d_1 | 指数10日上调速度(算法1) | numeric |  |
| up_speed_10d_2 | 指数10日上调速度(算法2) | numeric |  |
| up_speed_25d_1 | 指数25日上调速度(算法1) | numeric |  |
| up_speed_25d_2 | 指数25日上调速度(算法2) | numeric |  |
| down_speed_10d_1 | 指数10日下调速度(算法1) | numeric |  |
| down_speed_10d_2 | 指数10日下调速度(算法2) | numeric |  |
| down_speed_25d_1 | 指数25日下调速度(算法1) | numeric |  |
| down_speed_25d_2 | 指数25日下调速度(算法2) | numeric |  |
| speed_dev_10d_1 | 指数10日调整速度偏差(算法1) | numeric |  |
| speed_dev_10d_2 | 指数10日调整速度偏差(算法2) | numeric |  |
| speed_dev_25d_1 | 指数25日调整速度偏差(算法1) | numeric |  |
| speed_dev_25d_2 | 指数25日调整速度偏差(算法2) | numeric |  |
| adjust_width_10d | 指数10日综合调整广度 | numeric |  |
| adjust_width_25d | 指数25日综合调整广度 | numeric |  |
| up_width_10d | 指数10日上调广度 | numeric |  |
| up_width_25d | 指数25日上调广度 | numeric |  |
| down_width_10d | 指数10日下调广度 | numeric |  |
| down_width_25d | 指数25日下调广度 | numeric |  |
| width_dev_10d | 指数10日调整广度偏差 | numeric |  |
| width_dev_25d | 指数25日调整广度偏差 | numeric |  |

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

### con_year (预测年度)

```
‘con_year'（预期年度）基准年每年5月1日进行调整，5月1日之前基准年为前年，5月1日后基准年为去年。例如：2016年4月30日，由于上市公司年报还未全部发布，则基准年为2014年；2016年5月1日起，基准年变为2015年。
```

### adjust_speed_10d_1 (指数10日综合调整速度(算法1))

```
综合调整速度=∑区间内发生研究员业绩预期调整的股票的流通市值 / 区间内组合样本股报告数量；区间内组合样本股报告数量为零时,结果为NULL。
```

### adjust_speed_10d_2 (指数10日综合调整速度(算法2))

```
综合调整速度=∑区间内发生研究员业绩预期调整的股票的流通市值；
```

### up_speed_10d_1 (指数10日上调速度(算法1))

```
上调速度=∑区间内研究员业绩调高的股票的流通市值 / 区间内组合样本股报告数量；区间内组合样本股报告数量为零时,结果为NULL。
```

### up_speed_10d_2 (指数10日上调速度(算法2))

```
上调速度=∑区间内研究员业绩调高的股票的流通市值；
```

### down_speed_10d_1 (指数10日下调速度(算法1))

```
下调速度=∑区间内研究员业绩调低的股票的流通市值 / 区间内组合样本股报告数量；区间内组合样本股报告数量为零时,结果为NULL。
```

### down_speed_10d_2 (指数10日下调速度(算法2))

```
下调速度=∑区间内研究员业绩调低的股票的流通市值；
```

### speed_dev_10d_1 (指数10日调整速度偏差(算法1))

```
10日调整速度偏差=组合10日上调速度（算法1）-组合10日下调速度（算法1）
```

### speed_dev_10d_2 (指数10日调整速度偏差(算法2))

```
10日调整速度偏差=组合10日上调速度（算法2）-组合10日下调速度（算法2）
```

### adjust_width_10d (指数10日综合调整广度)

```
综合调整广度= 区间内上调广度 + 区间内下调广度
```

### up_width_10d (指数10日上调广度)

```
上调广度=100% * ∑区间内由于研究员调高预测导致一致预期调高的股票流通市值 / ∑ 组合样本股流通市值
```

### down_width_10d (指数10日下调广度)

```
下调广度=100% * ∑区间内由于研究员调低预测导致一致预期调低的股票流通市值/ ∑ 样本股流通市值
```

### width_dev_10d (指数10日调整广度偏差)

```
10日调整广度偏差=组合10日上调广度-组合10日下调广度
```

## 使用示例

```python
import pandas as pd
df = pd.read_parquet('.data/raw/gogoal/sentiment_adjust_speed_idx/2024.parquet')
```

## 已知限制

- [matrix-build 注意 2026-05-29] raw 已是行业/指数维度聚合指标，字段中的成分股/样本股含义来自 GoGoal 计算口径。转 matrix 时必须保留 index_code/industry_code/industry_level，不得把它当股票级明细重新展开。
