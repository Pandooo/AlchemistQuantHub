---
matrix_schema:
  symbol_col: contract_code
  form: OV
  field_roles:
    symbol: contract_code
---

# cn_fut_index_quote_1m — 期货主力连续指数1分钟行情

> 导航: [[raw/ricequant/README|← 米筐]] · [[raw/ricequant/FIELD_INDEX|字段索引]]

## 数据来源

- **来源**: 从 `cn_fut_contract_quote_1m` 合成
- **合成逻辑**: 每日收盘后，选取持仓量最大的合约作为主力合约；当其他合约持仓量超过当前主力的 1.1 倍时，次日切换主力 (米筐标准规则)
- **官方文档**: https://www.ricequant.com/doc/rqdata/python/futures-mod
- **迁移记录**: 2026-04-30 从 `.cache/tushare/cn_cm_index_mktinfo_1min/` 迁入，列名对齐米筐原始字段名

## 用途

期货品种的主力连续合约1分钟行情。换月时通过 `adj_factor` 平滑价格跳跃，适用于：
- CTA 策略回测 (连续价格序列)
- 跨品种动量/截面因子计算
- 高频聚合 (1min → 15min/30min/日线)

## 数据概况

- **覆盖范围**: 2005 ~ 2025
- **品种数量**: 84 个
- **总文件数**: 937 个 parquet
- **总大小**: 2.1 GB
- **每品种每年**: ~60,000 行 (约 245 交易日 × 240 根/日)

## 目录结构

```
cn_fut_index_quote_1m/
├── A.XDCE/
│   ├── 2005.parquet
│   └── ...2025.parquet
├── CU.XSGE/
└── ...
```

## 字段定义

字段名与米筐 `get_price` Bar 数据对齐。相比 contract 版额外包含 `adj_factor`。

**主键**: `(contract_code, dt)`

| 字段 | 类型 | 米筐原始名 | 说明 |
|------|------|-----------|------|
| dt | datetime64 | (index) | 分钟时间戳 |
| trading_date | string | trading_date | 交易日期 (夜盘为下一交易日) |
| contract_code | string | order_book_id | 当前主力合约代码 |
| trade_code | string | — | 品种代码 |
| adj_factor | float | — | 换月调整因子 (累积，用于连续复权) |
| open | float | open | 开盘价 |
| high | float | high | 最高价 |
| low | float | low | 最低价 |
| close | float | close | 收盘价 |
| volume | float | volume | 成交量 |
| total_turnover | float | total_turnover | 成交额 (元) |
| avg | float | — | 均价 VWAP |
| open_interest | float | open_interest | 累计持仓量 |
| prev_close | float | prev_close | 昨收盘价 |
| settlement | float | settlement | 结算价 |
| limit_up | float | limit_up | 涨停价 |
| limit_down | float | limit_down | 跌停价 |
| paused | float | — | 停牌标记 |
| factor | float | — | 复权因子 |

## 已知限制

- 主力切换规则: 当其他合约持仓量超过当前主力 1.1 倍时次日切换，日内不切换
- 换月跳价: 连续复权价 `close_adj = close * adj_factor`，裸 close 在换月日存在跳空
- 郑商所成交额异常: 负值已置零 (继承自合约数据的清洗)
- 郑商所合约代码已补齐 (CF701 → CF1701)
- 每个时间点只保留主力合约数据，非全部在市合约

## 使用示例

```python
import pandas as pd

cu = pd.read_parquet('.cache/ricequant/cn_fut_index_quote_1m/CU.XSGE/2024.parquet')
cu['close_adj'] = cu['close'] * cu['adj_factor']  # 连续复权
print(cu[['dt', 'contract_code', 'close', 'adj_factor', 'close_adj']].head())
```
