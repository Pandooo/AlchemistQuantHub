# GoGoal 命名约定

## 数据集命名规则

缓存路径: `.data/raw/gogoal/{key}/{year}.parquet`

目录名 = DATASETS dict 的 key，与 DB 表名解耦。

## 已注册数据集

| key | 缓存路径 | DB表 |
|-----|---------|------|
| consensus | `consensus/` | con_forecast_stk |
| consensus_roll | `consensus_roll/` | con_forecast_roll_stk |
| consensus_rating | `consensus_rating/` | con_rating_stk |
| consensus_target_price | `consensus_target_price/` | con_target_price_stk |
| consensus_idx | `consensus_idx/` | con_forecast_idx |
| consensus_roll_idx | `consensus_roll_idx/` | con_forecast_roll_idx |
| report | `report/` | rpt_forecast_stk |
| rating_adjust | `rating_adjust/` | rpt_rating_adjust |
| earnings_adjust | `earnings_adjust/` | rpt_earnings_adjust |
| stk_info | `stk_info/` | bas_stk_information |
| organ_info | `organ_info/` | rpt_organ_information |
| author_info | `author_info/` | rpt_author_information |
| trade_date | `trade_date/` | qt_trade_date |
| sentiment_conf | `sentiment_conf/` | der_conf_stk |
| sentiment_focus | `sentiment_focus/` | der_focus_stk |
| sentiment_diver | `sentiment_diver/` | der_diver_stk |
| factor_profit | `factor_profit/` | t_factor_profit_stk |
| factor_growth | `factor_growth/` | t_factor_growth_stk |
| factor_value | `factor_value/` | t_factor_value_stk |
| factor_emotion | `factor_emotion/` | t_factor_emotion_stk |
| factor_scale | `factor_scale/` | t_factor_scale_stk |
| factor_score | `factor_score/` | T_Api_Stock_Score |
| excess | `excess/` | der_excess_stock |

## 列名约定

- GoGoal 表列名已经是 snake_case，无需转换
- 系统列 (`id`, `entrytime`, `updatetime`, `tmstamp`) 导出时丢弃
- `stock_code` 格式: 6位代码 + `.SZ` / `.SH` (如 `000001.SZ`)

## 存储类型

| 类型 | 文件格式 | 说明 |
|------|---------|------|
| by_year | `{year}.parquet` | 按日期列年份分片 |
| snapshot | `all.parquet` | 全量快照 (如基础信息表) |
| incremental | `incr.parquet` | 增量数据 (合并后删除) |
