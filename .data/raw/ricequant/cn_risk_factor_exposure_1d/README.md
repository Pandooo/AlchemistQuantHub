---
matrix_schema:
  ann_date_col: date
  biz_date_col: date
  symbol_col: secu_code
  form: OTV
  field_roles:
    ann_date: date
    biz_date: date
    symbol: secu_code
---

# cn_risk_factor_exposure_1d — BARRA风险因子暴露

> 导航: [[raw/ricequant/README|← 米筐]] · [[raw/ricequant/FIELD_INDEX|字段索引]]

## 数据说明
- **来源**: 米筐 RQData `get_factor_exposure()`
- **内容**: A股个股BARRA多因子模型风险因子日频暴露值
- **频率**: 日频

## 数据概况
- **文件数**: 10 个 parquet 文件
- **总行数**: 4,357,223
- **总大小**: 357.7 MB

## 字段定义
| 字段 | 类型 | 说明 |
|------|------|------|
| date | datetime64 | 日期 |
| secu_code | string | 证券代码 |
| size | float64 | 市值因子 |
| non_linear_size | float64 | 非线性市值 |
| momentum | float64 | 动量因子 |
| liquidity | float64 | 流动性因子 |
| book_to_price | float64 | 账面市值比 |
| leverage | float64 | 杠杆因子 |
| growth | float64 | 成长因子 |
| earnings_yield | float64 | 盈利收益率 |
| beta | float64 | Beta 因子暴露 |
| residual_volatility | float64 | 残差波动率 |
| comovement | int64 |  |
| 银行 | int64 |  |
| 计算机 | int64 |  |
| 环保 | int64 |  |
| 商贸零售 | int64 |  |
| 电力设备 | int64 |  |
| 建筑装饰 | int64 |  |
| 建筑材料 | int64 |  |
| 农林牧渔 | int64 |  |
| 电子 | int64 |  |
| 交通运输 | int64 |  |
| 汽车 | int64 |  |
| 纺织服饰 | int64 |  |
| 医药生物 | int64 |  |
| 房地产 | int64 |  |
| 通信 | int64 |  |
| 公用事业 | int64 |  |
| 综合 | int64 |  |
| ... | ... | ... 共 44 个字段 |

## 主键
`(secu_code, date)`

## 使用示例
```python
import pandas as pd
df = pd.read_parquet(".cache/ricequant/cn_risk_factor_exposure_1d/")
```
