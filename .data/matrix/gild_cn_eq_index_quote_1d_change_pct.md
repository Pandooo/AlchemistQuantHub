# gild_cn_eq_index_quote_1d_change_pct

> 上游: [[raw/gild/cn_eq_index_quote/README|cn_eq_index_quote]]

## 1. 来源信息
- matrix 来源: gild.cn_eq_index_quote / QT_IndexQuote full index universe
- 数据变形描述: OTV: pivot trading_day x secu_code -> change_pct
- 初始化时间: 2026-06-02
- 更新时间: 2026-06-04
- 初始化用户: agent
- 当前版本: v3 (更新原因: data-pipeline-update incremental overlap 10d)

## 2. raw 使用描述
- 来源 raw: [[raw/gild/cn_eq_index_quote/README|cn_eq_index_quote]]
- raw 字段: secu_code, trading_day, change_pct
- 提取片段: load all yearly parquet; pivot(index=(trading_day,trading_day), columns=secu_code, values=change_pct)

## 3. 使用限制 + 数据局限
- 适用范围: Full GILD SecuCategory=4 index universe; includes CITIC CI005001-CI005030 industry indices
- 时间范围: 1990-12-19 - 2026-06-03
- 复权方式: Index point / raw source value; no adjustment
- 频率: 1d
- 已知局限: Index quote ann_date equals biz_date equals trading_day.; open_price/high_price/low_price have low historical coverage in source; close_price/change_pct are the preferred return inputs.; turnover_volume units vary by index type; do not compare volume across equity, bond, fund and futures indices without filtering index type.

## 4. 数据替代方向
### 4.1 同类型 (不同源)
- (待 agent 补充)

### 4.2 同源其他可替代
- [[matrix/gild_cn_eq_index_quote_1d_open_price|gild_cn_eq_index_quote_1d_open_price]]: 同 (源/大类/子类/类型) 不同 indicator: gild_cn_eq_index_quote_1d_open_price
- [[matrix/gild_cn_eq_index_quote_zz_all_close|gild_cn_eq_index_quote_zz_all_close]]: 同 (源/大类/子类/类型) 不同 indicator: gild_cn_eq_index_quote_zz_all_close
- [[matrix/gild_cn_eq_index_quote_1d_turnover_value|gild_cn_eq_index_quote_1d_turnover_value]]: 同 (源/大类/子类/类型) 不同 indicator: gild_cn_eq_index_quote_1d_turnover_value
- [[matrix/gild_cn_eq_index_quote_1d_turnover_volume|gild_cn_eq_index_quote_1d_turnover_volume]]: 同 (源/大类/子类/类型) 不同 indicator: gild_cn_eq_index_quote_1d_turnover_volume
- [[matrix/gild_cn_eq_index_quote_1d_close_price|gild_cn_eq_index_quote_1d_close_price]]: 同 (源/大类/子类/类型) 不同 indicator: gild_cn_eq_index_quote_1d_close_price
- [[matrix/gild_cn_eq_index_quote_1d_low_price|gild_cn_eq_index_quote_1d_low_price]]: 同 (源/大类/子类/类型) 不同 indicator: gild_cn_eq_index_quote_1d_low_price
- [[matrix/gild_cn_eq_index_quote_1d_prev_close|gild_cn_eq_index_quote_1d_prev_close]]: 同 (源/大类/子类/类型) 不同 indicator: gild_cn_eq_index_quote_1d_prev_close
- [[matrix/gild_cn_eq_index_quote_1d_high_price|gild_cn_eq_index_quote_1d_high_price]]: 同 (源/大类/子类/类型) 不同 indicator: gild_cn_eq_index_quote_1d_high_price
