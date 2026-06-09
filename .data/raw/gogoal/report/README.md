---
matrix_schema:
  ann_date_col: create_date
  biz_date_col: report_year
  symbol_col: stock_code
  form: OTV
  biz_date_is_year: true
  field_roles:
    ann_date: create_date
    biz_date: report_year
    symbol: stock_code
---

# report (卖方预测数据表)

> 导航: [[raw/gogoal/README|← 朝阳永续]] · [[raw/gogoal/FIELD_INDEX|字段索引]]

源表: `rpt_forecast_stk` | 类型: by_year | 主键: ()

## 字段说明

| 字段 | 中文名 | 类型 | 说明 |
|------|--------|------|------|
| report_id | 报告ID | int |  |
| stock_code | 股票代码 | varchar |  |
| stock_name | 股票简称 | varchar |  |
| title | 标题 | varchar |  |
| report_type | 报告类型 | int |  |
| reliability | 非个股报告可信度 | int | 针对报告类型（report_type）为非个股报告（21）的情况。数值越大，可信度越高 |
| organ_id | 机构ID | int | 对应机构信息表（rpt_organ_infomation）中的organ_id |
| organ_name | 机构简称 | varchar |  |
| author_name | 作者姓名 | varchar |  |
| create_date | 撰写日期 | date |  |
| report_year | 预测年度 | int |  |
| report_quarter | 预测报表期 | int |  |
| forecast_or | 预测营业收入 | float | 对应卖方预测利润表（rpt_forceast_is_stk）中的forecast_tor，单位为人民币万元 |
| forecast_op | 预测营业利润 | float | 对应卖方预测利润表（rpt_forceast_is_stk）中的forecast_np_mb， 单位为人民币万元 |
| forecast_tp | 预测利润总额 | float | 对应卖方预测利润表（rpt_forceast_is_stk）中的forecast_tp， 单位为人民币万元 |
| forecast_np | 预测净利润 | float | 对应卖方预测利润表（rpt_forceast_is_stk）中的forecast_np_shareholder，单位为人 |
| forecast_eps | 预测每股收益 | float | forecast erning per share，对应卖方预测利润表（rpt_forceast_is_stk）中的fo |
| forecast_dps | 预测每股股息 | float | forecast dividend per share |
| forecast_rd | 预测股息率 | float | forecast rate of dividend |
| forecast_pe | 预测市盈率 | float | forecast price earnings ratio |
| forecast_roe | 预测净资产收益率 | float | forecast return to earnings ratio |
| forecast_ev_ebitda | EV/EBITDA | float |  |
| organ_rating_code | 卖方评级代码 | varchar |  |
| organ_rating_content | 卖方评级内容 | varchar |  |
| gg_rating_code | Go-Goal评级代码 | varchar | 对应Go-Goal评级表（rpt_gogoal_rating）中的gg_rating_code |
| gg_rating_content | Go-Goal评级内容 | varchar |  |
| target_price_ceiling | 最高目标价 | float | 2017年8月15日启用 |
| target_price_floor | 最低目标价 | float |  |
| current_price | 当前价格 | float | A股单位人民币、深B单位港币、沪B单位美元 |
| refered_capital | 报告参考股本 | float | 对应rpt_report_capital表中的report_capital，不同年份有不同的参考股本 |
| is_capital_change | 是否预测有股本变动 | int |  |
| currency | 币种 | varchar |  |
| settlement_date | 港股结算日 | varchar | 已停用 |
| language | 研报用语 | int |  |
| attention | 机构关注度 | varchar |  |
| id | GoGoal 系统流水号 | int | 2026-06-08 PIT patch 补入 |
| entrytime | GoGoal 入库时间 | datetime | 2026-06-08 PIT patch 补入；PIT 可见性优先使用 |
| updatetime | GoGoal 最后更新时间 | datetime | 2026-06-08 PIT patch 补入 |
| tmstamp | GoGoal 增量标识 | int | 2026-06-08 PIT patch 补入 |

## 枚举值定义与算法说明

### report_type (报告类型)

```
代码 中文名
21 非个股报告
22 一般个股报告
23 深度报告
24 调研报告
25 点评报告
26 新股研究
27 简评文章
28 港股研究
98 会议纪要
```

### reliability (非个股报告可信度)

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
NULL 个股报告（无可信度）
```

### report_quarter (预测报表期)

```
代码 中文名
1 一季度
2 中报
3 三季度
4 年报
```

### refered_capital (报告参考股本)

```
1、参考报告中给出的详细股本录入；如考虑增发、重组等股本变动情况，先按研究员考虑变动后的股本录入，研究员给出来的考虑为区间性股本按大的股本来录入；研究员未给出变动股本数时，再依据事件公告推算变动后的股本录入。
2、新股按发行后股本摘录。

3、报告无任何参考时，直接调取报告当日股本录入。
```

### is_capital_change (是否预测有股本变动)

```
代码 中文名
0 预期无股本变动或股本变动已完成。
1 预期有股本变动，表示未来可能面临增发、债转股等事件，因此最新股本与预测年股本可能存在差异，并造成EPS摊薄差异
NULL 未知
```

### currency (币种)

```
代码 中文名
HKD 港币 
CNY 人民币
USD 美元
EUR 欧元
CAD 加拿大元
JPY 日元
NULL 未知
```

### language (研报用语)

```
代码 中文名
0 非英文报告
1 英文报告
```

### attention (机构关注度)

```
首次评级 该机构对该股票之前有个股报告，但Go-Goal评级为“无”

首次关注 该机构对该股票之前没有个股报告

首份报告 该机构对该股票近一年出具的第一篇个股报告

一般报告 不属于首次评级、首次关注和首份报告的个股报告及非个股报告
```

## PIT 使用建议

本表 `create_date` 是研报撰写日, 不等同于数据可见时间。用于日频因子或历史复现时:

1. 事件窗口、报告新旧排序可以使用 `create_date`。
2. PIT 可见性应优先使用 `entrytime`；旧 WHF `UEPERC` 预处理同时要求 `CREATE_DATE` 与 `ENTRYTIME` 落在分析师预测窗口内。
3. 同一 `report_id` 可能对应多个 `report_year` / `report_quarter` 预测行；导出和合并时不要只按 `report_id` 去重。
4. 当前本地 parquet 已通过 2026-06-08 PIT patch 补入 `id`, `entrytime`, `updatetime`, `tmstamp`；补列按 `report_id, report_year, report_quarter` left merge，未增加旧 raw 行数。

推荐过滤形态:

```python
visible = (
    (df["create_date"] <= T)
    & (df["entrytime"] <= next_session_0900)
)
```

需要保留机构维度明细时, 不应先聚合成 by-year forecast matrix；应在消费端按 `stock_code, report_year, organ_id, create_date, entrytime, report_id` 排序后取每机构最新预测。

## 使用示例

```python
import pandas as pd
df = pd.read_parquet('.data/raw/gogoal/report/2024.parquet')
```
