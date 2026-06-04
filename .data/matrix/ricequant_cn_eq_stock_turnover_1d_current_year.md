# ricequant_cn_eq_stock_turnover_1d_current_year

> 上游: [[raw/ricequant/cn_cs_turnover_1d/README|cn_cs_turnover_1d]]

## 1. 来源信息
- matrix 来源: ricequant.cn_cs_turnover_1d - current_year
- 数据变形描述: OTV rebuild after ricequant raw schema refresh on 2026-05-26
- 初始化时间: 2026-05-26
- 更新时间: 2026-06-02
- 初始化用户: codex
- 当前版本: v6 (更新原因: data-pipeline-update incremental overlap 10d)

## 2. raw 使用描述
- 来源 raw: [[raw/ricequant/cn_cs_turnover_1d/README|cn_cs_turnover_1d]]
- raw 字段: secu_code, tradedate, current_year
- 提取片段: raw[['secu_code', 'tradedate', 'current_year']].dropna(subset=['current_year']) -> pivot ann=biz=tradedate

## 3. 使用限制 + 数据局限
- 适用范围: A stock full market
- 时间范围: 2000-01-04 - 2026-06-01
- 复权方式: 不复权
- 频率: 1d
- 已知局限: RQData get_turnover_rate returns tradedate as the native trading-date column; ann_date == biz_date.

## 4. 数据替代方向
### 4.1 同类型 (不同源)
- (待 agent 补充)

### 4.2 同源其他可替代
- /Users/panyue/Projects/AlchemistQuantHub/.data/matrix/ricequant_cn_eq_stock_turnover_1d_month.parquet: 同 (源/大类/子类/类型) 不同 indicator: ricequant_cn_eq_stock_turnover_1d_month
- /Users/panyue/Projects/AlchemistQuantHub/.data/matrix/ricequant_cn_eq_stock_turnover_1d_week.parquet: 同 (源/大类/子类/类型) 不同 indicator: ricequant_cn_eq_stock_turnover_1d_week
- /Users/panyue/Projects/AlchemistQuantHub/.data/matrix/ricequant_cn_eq_stock_turnover_1d_year.parquet: 同 (源/大类/子类/类型) 不同 indicator: ricequant_cn_eq_stock_turnover_1d_year
- /Users/panyue/Projects/AlchemistQuantHub/.data/matrix/ricequant_cn_eq_stock_turnover_1d_today.parquet: 同 (源/大类/子类/类型) 不同 indicator: ricequant_cn_eq_stock_turnover_1d_today
