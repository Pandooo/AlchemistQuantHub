---
matrix_schema:
  symbol_col: stock_code
  form: OV
  field_roles:
    symbol: stock_code
---

# fin_main (主要财务数据表)

> 导航: [[raw/gogoal/README|← 朝阳永续]] · [[raw/gogoal/FIELD_INDEX|字段索引]]

源表: `fin_main_indicators` | 类型: by_year | 主键: (stock_code, declare_date)

缓存路径: `.cache/gogoal/fin_main/cn_eq_fin_main/`

## 字段说明

| 字段 | 中文名 | 类型 | 说明 |
|------|--------|------|------|
| company_code | 公司代码  | varchar |  |
| stock_code | 股票代码  | varchar |  |
| stock_name | 股票简称  | varchar |  |
| report_type | 报表类型 | int |  |
| report_year | 报表年度  | int |  |
| report_quarter | 报表期类型 | int |  |
| declare_date | 报表发布日期  | date |  |
| tor | 营业总收入  | numeric |  |
| or | 营业收入  | numeric |  |
| toc | 营业总成本  | numeric |  |
| oc | 营业成本  | numeric |  |
| tp | 利润总额  | numeric |  |
| np | 净利润  | numeric |  |
| np_shareholder | 归属于母公司所有者的净利润 | numeric | net profit attributable to shareholders of the Company |
| np_exeal | 扣除非经常性损益的净利润 | numeric |  |
| bas_eps | 基本每股收益 | numeric | 单位：元 |
| dil_eps | 稀释每股收益 | numeric | 单位：元 |
| ta | 总资产 | numeric |  |
| tl | 总负债 | numeric |  |
| tse_parent | 归属于母公司所有者权益（或股东权益）合计 | numeric |  |
| tse | 所有者权益（或股东权益）合计 | numeric |  |
| tlse | 负债和所有者（或股东权益）合计 | numeric |  |
| ncfoa | 经营活动产生的现金流量净额  | numeric |  |
| ncfia | 投资活动产生的现金流量净额  | numeric |  |
| ncffa | 筹资活动产生的现金流量净额  | numeric |  |

## 枚举值定义与算法说明

### report_type (报表类型)

```
代码	中文名
1001	合并期末
1002	母公司期末
1003	合并期末_调整
1004	母公司期末_调整
```

### report_quarter (报表期类型)

```
代码	中文名
1001	一季度
1002	中报
1003	三季度
1004	年报
```

## 使用示例

```python
import pandas as pd
df = pd.read_parquet('.cache/gogoal/fin_main/cn_eq_fin_main/2024.parquet')
```
