---
matrix_schema:
  symbol_col: report_id
  form: OV
  field_roles:
    symbol: report_id
---

# report_reliability (非个股报告数据可信度)

> 导航: [[raw/gogoal/README|← 朝阳永续]] · [[raw/gogoal/FIELD_INDEX|字段索引]]

源表: `rpt_report_reliability` | 类型: snapshot | 主键: ()

## 字段说明

| 字段 | 中文名 | 类型 | 说明 |
|------|--------|------|------|
| report_id | 报告ID | int | 关联卖方预测数据表（rpt_forecast_stk）的报告ID(report_id) |
| reliability | 可信度级别 | int |  |

## 枚举值定义与算法说明

### reliability (可信度级别)

```
仅针对非个股报告中的预测数据中的预测数据，如预测表、策略报告、行业报告、晨会报告中的预测数据。我们将这些的预测数据按数据特征划分了可信度级别，数值越大，可信度越高。可信度级别为5-9的非个股报告预测数据，将加入到一致预期的计算当中。      
      
      
代码 中文名     
1 策略、专题报告，预测数据无研究员     
2 定期预测表，无调整标识(目前仅标识个别问题较多的机构预测表)     
3 行业报告中段或结尾的全行业预测估值数据（偶尔可能在首页）     
4 策略、专题报告，标明行业研究员预测数据     
5 晨会中的组合表的预测数据，投资组合、金股推荐报告，其他无法明确界定类型     
6 预测表中带颜色标示的本期调整数据，或预测表中注明本期调整数据     
7 行业报告首页的重点公司预测表数据     
8 行业报告文字评论的预测数据     
9 晨会中的文字评论的预测数据     
NULL 个股报告
```

## 使用示例

```python
import pandas as pd
df = pd.read_parquet('.data/raw/gogoal/report_reliability/all.parquet')
```
