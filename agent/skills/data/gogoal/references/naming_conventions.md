# GoGoal 命名约定

## 数据集命名规则

缓存路径: `.data/raw/gogoal/{dataset_name}/{year}.parquet`

命名格式: `{地区}_{资产类}_{数据类型}`

| 组件 | 可选值 | 说明 |
|------|--------|------|
| 地区 | `cn` | 中国 (A股) |
| 资产类 | `eq` (股票), `idx` (指数) | |
| 数据类型 | `consensus`, `report`, `factor_*`, `sentiment_*` | |

## 已注册数据集

| key | 缓存路径 | DB表 |
|-----|---------|------|
| consensus | `cn_eq_consensus/` | con_forecast_stk |
| consensus_roll | `cn_eq_consensus_roll/` | con_forecast_roll_stk |
| consensus_rating | `cn_eq_consensus_rating/` | con_rating_stk |
| consensus_target_price | `cn_eq_consensus_target_price/` | con_target_price_stk |
| consensus_idx | `cn_idx_consensus/` | con_forecast_idx |
| consensus_roll_idx | `cn_idx_consensus_roll/` | con_forecast_roll_idx |
| report | `cn_eq_report/` | rpt_forecast_stk |
| rating_adjust | `cn_eq_rating_adjust/` | rpt_rating_adjust |
| earnings_adjust | `cn_eq_earnings_adjust/` | rpt_earnings_adjust |
| stk_info | `cn_eq_stk_info/` | bas_stk_information |
| organ_info | `cn_eq_organ_info/` | rpt_organ_information |
| author_info | `cn_eq_author_info/` | rpt_author_information |
| trade_date | `cn_eq_trade_date/` | qt_trade_date |
| sentiment_conf | `cn_eq_sentiment_conf/` | der_conf_stk |
| sentiment_focus | `cn_eq_sentiment_focus/` | der_focus_stk |
| sentiment_diver | `cn_eq_sentiment_diver/` | der_diver_stk |
| factor_profit | `cn_eq_factor_profit/` | t_factor_profit_stk |
| factor_growth | `cn_eq_factor_growth/` | t_factor_growth_stk |
| factor_value | `cn_eq_factor_value/` | t_factor_value_stk |
| factor_emotion | `cn_eq_factor_emotion/` | t_factor_emotion_stk |
| factor_scale | `cn_eq_factor_scale/` | t_factor_scale_stk |
| factor_score | `cn_eq_factor_score/` | T_Api_Stock_Score |
| excess | `cn_eq_excess/` | der_excess_stock |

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
