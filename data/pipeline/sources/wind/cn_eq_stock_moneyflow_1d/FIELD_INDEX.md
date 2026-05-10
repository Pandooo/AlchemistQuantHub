# cn_eq_stock_moneyflow_1d — 字段索引

来源: Wind AShareMoneyFlow
缓存: `.cache/wind/cn_eq_stock_moneyflow_1d/{year}.parquet`
分区键: `trade_dt` 年度
主键: `(wind_code, trade_dt)`
状态: 待搬运 (管线代码就绪, 需用户在 Wind Oracle 环境执行 wind_export.py --only stock_moneyflow_1d)
字段总数: 约 90 列 (全字段去掉 OBJECT_ID/OPDATE/OPMODE/SEC_ID/TOT_VOLUME_BID/TOT_VOLUME_ASK)
数据量: ~120万行/年

## 主键字段

| 列名 | 类型 | 说明 |
|------|------|------|
| wind_code | string | Wind 代码 (600519.SH) |
| trade_dt | datetime64 | 交易日 |

## 口径 C 核心字段 (主动买卖金额, 万元)

| 列名 | Wind 字段 | 有值率 | 说明 |
|------|----------|--------|------|
| buy_value_exlarge_order_act | BUY_VALUE_EXLARGE_ORDER_ACT | ~95% | 机构买入金额 (仅主动) |
| sell_value_exlarge_order_act | SELL_VALUE_EXLARGE_ORDER_ACT | ~95% | 机构卖出金额 (仅主动) |
| buy_value_large_order_act | BUY_VALUE_LARGE_ORDER_ACT | ~95% | 大户买入金额 (仅主动) |
| sell_value_large_order_act | SELL_VALUE_LARGE_ORDER_ACT | ~95% | 大户卖出金额 (仅主动) |
| buy_value_med_order_act | BUY_VALUE_MED_ORDER_ACT | ~95% | 中户买入金额 (仅主动) |
| sell_value_med_order_act | SELL_VALUE_MED_ORDER_ACT | ~95% | 中户卖出金额 (仅主动) |
| buy_value_small_order_act | BUY_VALUE_SMALL_ORDER_ACT | ~95% | 散户买入金额 (仅主动) |
| sell_value_small_order_act | SELL_VALUE_SMALL_ORDER_ACT | ~95% | 散户卖出金额 (仅主动) |

## 口径 C 核心字段 (主动买卖成交量, 万股)

| 列名 | Wind 字段 | 单位 | 说明 |
|------|----------|------|------|
| buy_volume_exlarge_order_act | BUY_VOLUME_EXLARGE_ORDER_ACT | 万股 | 机构买入 (仅主动) |
| sell_volume_exlarge_order_act | SELL_VOLUME_EXLARGE_ORDER_ACT | 万股 | 机构卖出 (仅主动) |
| buy_volume_large_order_act | BUY_VOLUME_LARGE_ORDER_ACT | 万股 | 大户买入 (仅主动) |
| sell_volume_large_order_act | SELL_VOLUME_LARGE_ORDER_ACT | 万股 | 大户卖出 (仅主动) |
| buy_volume_med_order_act | BUY_VOLUME_MED_ORDER_ACT | 万股 | 中户买入 (仅主动) |
| sell_volume_med_order_act | SELL_VOLUME_MED_ORDER_ACT | 万股 | 中户卖出 (仅主动) |
| buy_volume_small_order_act | BUY_VOLUME_SMALL_ORDER_ACT | 万股 | 散户买入 (仅主动) |
| sell_volume_small_order_act | SELL_VOLUME_SMALL_ORDER_ACT | 万股 | 散户卖出 (仅主动) |

## 基础买卖金额 (万元, 含主动+被动)

| 列名 | 说明 |
|------|------|
| buy_value_exlarge_order | 超大单买入 (>100万/笔) |
| sell_value_exlarge_order | 超大单卖出 |
| buy_value_large_order | 大单买入 (20-100万/笔) |
| sell_value_large_order | 大单卖出 |
| buy_value_med_order | 中单买入 (4-20万/笔) |
| sell_value_med_order | 中单卖出 |
| buy_value_small_order | 小单买入 (<4万/笔) |
| sell_value_small_order | 小单卖出 |

## 基础成交量 (手)

| 列名 | 说明 |
|------|------|
| buy_volume_exlarge_order | 超大单买入 (手) |
| sell_volume_exlarge_order | 超大单卖出 (手) |
| buy_volume_large_order | 大单买入 (手) |
| sell_volume_large_order | 大单卖出 (手) |
| buy_volume_med_order | 中单买入 (手) |
| sell_volume_med_order | 中单卖出 (手) |
| buy_volume_small_order | 小单买入 (手) |
| sell_volume_small_order | 小单卖出 (手) |

## 量差与金额差

| 列名 | 说明 |
|------|------|
| volume_diff_small_trader | 散户量差 (含主动被动, 手) |
| volume_diff_small_trader_act | 散户量差 (仅主动) |
| volume_diff_med_trader | 中户量差 (含主动被动) |
| volume_diff_med_trader_act | 中户量差 (仅主动) |
| volume_diff_large_trader | 大户量差 (含主动被动) |
| volume_diff_large_trader_act | 大户量差 (仅主动) |
| volume_diff_institute | 机构量差 (含主动被动) |
| volume_diff_institute_act | 机构量差 (仅主动) |
| value_diff_small_trader | 散户金额差 (含主动被动, 万元) |
| value_diff_small_trader_act | 散户金额差 (仅主动) |
| value_diff_med_trader | 中户金额差 (含主动被动) |
| value_diff_med_trader_act | 中户金额差 (仅主动) |
| value_diff_large_trader | 大户金额差 (含主动被动) |
| value_diff_large_trader_act | 大户金额差 (仅主动) |
| value_diff_institute | 机构金额差 (含主动被动) |
| value_diff_institute_act | 机构金额差 (仅主动) |

## 净流入汇总 (仅主动)

| 列名 | 说明 |
|------|------|
| s_mfd_inflowvolume | 净流入量 (手) |
| s_mfd_inflow | 净流入金额 (万元) |
| s_mfd_inflowvolume_large_order | 大单净流入量 (主力=超大+大) |
| s_mfd_inflow_large_order | 大单净流入金额 |
| s_mfd_inflow_open | 开盘净流入金额 (10点前) |
| s_mfd_inflow_close | 尾盘净流入金额 (14:30后) |
| net_inflow_rate_volume | 净流入率 (量, %) |
| net_inflow_rate_value | 净流入率 (金额) |
| moneyflow_pct_volume | 资金流向占比 (量, %) |
| moneyflow_pct_value | 资金流向占比 (金额) |

## 单笔数量

| 列名 | 说明 |
|------|------|
| trades_count | 成交笔数 |
| buy_trades_exlarge_order | 买入超大单单数 |
| sell_trades_exlarge_order | 卖出超大单单数 |
| buy_trades_large_order | 买入大单单数 |
| sell_trades_large_order | 卖出大单单数 |
| buy_trades_med_order | 买入中单单数 |
| sell_trades_med_order | 卖出中单单数 |
| buy_trades_small_order | 买入小单单数 |
| sell_trades_small_order | 卖出小单单数 |

## 已知限制

- `tot_volume_bid` / `tot_volume_ask` 有值率 0%, 导出时已排除
- 早期年份 (2005-2008) *_ACT 字段可能全空 (Level-2 数据覆盖限制)
- *_ACT 量字段单位万股, 基础量字段单位手, 混用须换算 (1万股 = 100手)
