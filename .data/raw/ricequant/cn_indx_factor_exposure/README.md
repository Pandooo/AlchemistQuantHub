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

# cn_indx_factor_exposure — 指数风险因子暴露

> 导航: [[raw/ricequant/README|← 米筐]] · [[raw/ricequant/FIELD_INDEX|字段索引]]

## 数据说明
- **来源**: 米筐 RQData `get_index_factor_exposure()`
- **内容**: 中国主要指数的BARRA多因子风险暴露，日频
- **频率**: 日频

## 数据概况
- **文件数**: 17 个 parquet 文件
- **总行数**: 4,670,956
- **总大小**: 448.1 MB

## 字段定义
| 字段 | 类型 | 说明 |
|------|------|------|
| date | datetime64 | 日期 |
| secu_code | string | 证券代码 |
| 房地产 | float64 |  |
| 钢铁 | float64 |  |
| 通信 | float64 |  |
| 银行 | float64 |  |
| growth | float64 | 成长因子 |
| 基础化工 | float64 |  |
| 美容护理 | float64 |  |
| beta | float64 | Beta 因子暴露 |
| 汽车 | float64 |  |
| comovement | float64 |  |
| 环保 | float64 |  |
| 电力设备 | float64 |  |
| leverage | float64 | 杠杆因子 |
| 煤炭 | float64 |  |
| 食品饮料 | float64 |  |
| 电子 | float64 |  |
| 商贸零售 | float64 |  |
| 建筑材料 | float64 |  |
| size | float64 | 市值因子 |
| 非银金融 | float64 |  |
| 家用电器 | float64 |  |
| 交通运输 | float64 |  |
| residual_volatility | float64 | 残差波动率 |
| 公用事业 | float64 |  |
| 社会服务 | float64 |  |
| earnings_yield | float64 | 盈利收益率 |
| 计算机 | float64 |  |
| momentum | float64 | 动量因子 |
| ... | ... | ... 共 44 个字段 |

## 主键
`(secu_code, date)`

## 使用示例
```python
import pandas as pd
df = pd.read_parquet(".cache/ricequant/cn_indx_factor_exposure/")
```
