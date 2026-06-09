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

# cn_cs_factor_technical_1d — A股技术因子

> 导航: [[raw/ricequant/README|← 米筐]] · [[raw/ricequant/FIELD_INDEX|字段索引]] · [[raw/ricequant/cn_cs_factor/FIELD_INDEX|因子库字段全集]]

## 数据来源

- **提供商**: 米筐 RQData
- **拉取 API**: `rqdatac.get_factor(codes, factors, start_date, end_date)`
- **覆盖范围**: A股全市场
- **时间跨度**: 22 个分区文件

## 用途

提供米筐预计算的日频技术类因子，覆盖动量、波动率、换手率三大类，常用于：

- 直接用作截面选股因子（动量反转、低波动溢价）
- 作为控制变量纳入多因子模型
- 快速验证技术因子有效性，无需自行计算原始行情

## 动态因子补齐流程

米筐 `get_factor` 因子库的 live 全量字段名见 [[raw/ricequant/cn_cs_factor/FIELD_INDEX|cn_cs_factor FIELD_INDEX]]。本 raw 只是当前已落地的 curated subset；如果业务需要任何尚未出现在本 raw 的字段对应全量 matrix，必须先通过 `auto-data:ricequant` 在 raw 配置中补齐并落地该字段，再通过 matrix-build 转为 matrix，最后才能在因子/策略中消费。字段进入 `data/pipeline/sources/ricequant/config.yaml` 并完成 raw 落地后，会自动跟随 RiceQuant 增量更新机制持续维护。

## 数据概况

按年分区，每年一个 parquet 文件:

```
cn_cs_factor_technical_1d/
├── 2005.parquet
├── 2006.parquet
├── ...
└── 2026.parquet
```

共 22 个文件，总计约 926 MB。

## 字段定义

| 字段名 | 类型 | 说明 |
|--------|------|------|
| secu_code | object | 证券代码 |
| date | datetime64 | 交易日期 |
| REVS5 | float64 | 5 日收益率 |
| REVS10 | float64 | 10 日收益率 |
| REVS20 | float64 | 20 日收益率 |
| REVS60 | float64 | 60 日收益率 |
| REVS120 | float64 | 120 日收益率 |
| REVS250 | float64 | 250 日收益率 |
| VOL5 | float64 | 5 日收益率波动率 |
| VOL10 | float64 | 10 日收益率波动率 |
| VOL20 | float64 | 20 日收益率波动率 |
| VOL60 | float64 | 60 日收益率波动率 |
| VOL120 | float64 | 120 日收益率波动率 |
| VOL240 | float64 | 240 日收益率波动率 |
| DAVOL5 | float64 | 5 日日均换手率 |
| DAVOL10 | float64 | 10 日日均换手率 |
| DAVOL20 | float64 | 20 日日均换手率 |

## 主键

`(secu_code, date)`

## 已知限制

- 收益率和波动率基于前复权价格计算，切换复权方式会产生差异
- 新股上市前 N 日（N 为对应窗口长度）因历史不足，值为 NaN
- 换手率（DAVOL）与自行用 shares 数据计算可能存在微小差异（流通股口径）
- 停牌期间无记录

## 使用示例

```python
import rqdatac
rqdatac.init()

factors = ["REVS20", "REVS60", "VOL20", "DAVOL20"]
df = rqdatac.get_factor(
    codes=["000001.XSHE", "600000.XSHG"],
    factors=factors,
    start_date="2023-01-01",
    end_date="2023-12-31",
)
# df: MultiIndex (secu_code, date) → 各因子列
```
