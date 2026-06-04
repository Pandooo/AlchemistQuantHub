---
matrix_schema:
  symbol_col: secu_code
  form: OV
  field_roles:
    symbol: secu_code
---

# cn_fut_instrument — 期货合约基础信息（快照型）

> 导航: [[raw/ricequant/README|← 米筐]] · [[raw/ricequant/FIELD_INDEX|字段索引]]

## 数据来源

- **提供商**: 米筐 RQData
- **API**: `rqdatac.all_instruments(type='Future')`
- **官方文档**: https://www.ricequant.com/doc/rqdata/python/futures-mod
- **快照时间**: 2026-04-30

## 用途

- 构建期货合约元数据索引，用于策略回测中的合约筛选、主力合约映射、品种聚合
- 获取合约乘数、保证金率、交易时段等参数，供仓位计算和风控模块使用
- 按交易所/品种/行业分类维度聚合分析期货市场结构
- 查询合约上市/退市/到期/交割日期，用于合约展期和滚动逻辑

## 数据概况

- **合约数量**: 10963 个
- **交易所分布**: 上期所 (SHFE) 3465, 大商所 (DCE) 3301, 郑商所 (CZCE) 2949, 中金所 (CFFEX) 708, 上能源 (INE) 395, 广期所 (GFEX) 145
- **品种覆盖**: 股指期货 (IF/IH/IC/IM)、国债期货 (T/TF/TS/TL)、全品种商品期货
- **上市日期范围**: 1999-01-04 ~ 2026-04-28
- **数据类型**: 快照型，代表当前全量合约列表（含已退市合约）

## 目录结构

```
cn_fut_instrument/
├── README.md            本文件
└── data.parquet         全量合约基础信息 (10963 行 × 20 列)
```

## 字段定义

字段名即米筐 `all_instruments(type='Future')` 返回的原始名，`secu_code` 由 `order_book_id` 转换派生。

| 字段 | 类型 | 米筐原始名 | 说明 |
|------|------|-----------|------|
| order_book_id | string | 同名 | 米筐合约代码 (如 IF2401) |
| secu_code | string | (派生) | 标准合约代码 |
| symbol | string | 同名 | 合约简称 |
| underlying_symbol | string | 同名 | 品种代码 (如 IF/IC/CU) |
| underlying_order_book_id | string | 同名 | 品种米筐代码 |
| exchange | string | 同名 | 交易所 (SHFE/DCE/CZCE/CFFEX/INE/GFEX) |
| type | string | 同名 | 类型，固定为 Future |
| product | string | 同名 | 产品类型 |
| listed_date | string | 同名 | 上市日期 |
| de_listed_date | string | 同名 | 退市日期 |
| maturity_date | string | 同名 | 到期日 |
| start_delivery_date | string | 同名 | 交割开始日 |
| end_delivery_date | string | 同名 | 交割结束日 |
| contract_multiplier | float | 同名 | 合约乘数（发行时初始值，后续可能已调整） |
| margin_rate | float | 同名 | 保证金率（发行时初始值，后续可能已调整） |
| round_lot | float | 同名 | 最小交易单位（手） |
| market_tplus | float | 同名 | T+N 交易制度 |
| trading_hours | string | 同名 | 交易时段 |
| trading_code | string | 同名 | 交易代码 |
| industry_name | string | 同名 | 行业分类 |

## 主键

`order_book_id`

## 已知限制

- [matrix-build 注意 2026-05-29] 本数据集为静态/当前快照或冻结快照。可转 OV/字典 matrix，但不得作为历史回测中的历史状态、历史归属或历史资格直接回填；需要历史状态时应寻找事件/区间源或重新按历史日期拉取。
1. **contract_multiplier / margin_rate 为发行初始值**: 这两个字段记录的是合约首次上市时的值，交易所后续调整不会反映在本数据集中。需要实时保证金率请使用行情接口。
2. **郑商所合约代码补齐**: 郑商所早期合约代码为三位数（如 CF701），米筐统一补齐为四位（CF1701）以区分不同年份的同月合约。使用时注意与原始交易所代码的映射关系。
3. **郑商所品种代码切换**: 部分品种因合约乘数变化，前后作为两种品种处理。例如：强麦 WS → WH（1305 合约为分界）、硬麦 WT → PM。跨品种回测时需注意连续性。
4. **主力合约切换规则**: 收盘后持仓量最大者为主力合约；当其他合约持仓量超过当前主力的 1.1 倍时，次日切换。日内不切换。本数据集不含主力标记，需配合行情数据自行判定。
5. **快照型无历史版本**: 本数据集为一次性全量快照，不保留历史变更记录。无法追溯某日合约是否已上市或已退市的历史状态。

## 使用示例

```python
import pandas as pd

df = pd.read_parquet('.cache/ricequant/cn_fut_instrument/data.parquet')

# 筛选中金所股指期货
cffex_index = df[
    (df['exchange'] == 'CFFEX') &
    (df['underlying_symbol'].isin(['IF', 'IH', 'IC', 'IM']))
]

# 查看某品种的合约乘数和保证金率
cu_info = df[df['underlying_symbol'] == 'CU'][['order_book_id', 'contract_multiplier', 'margin_rate']]

# 按交易所统计品种数量
df.groupby('exchange')['underlying_symbol'].nunique()
```
