# ricequant_cn_eq_stock_turnover_1d_today

> 上游: [[raw/ricequant/cn_cs_turnover_1d/README|cn_cs_turnover_1d]]

## 1. 来源信息
- matrix 来源: ricequant.cn_cs_turnover_1d - today
- matrix 类型: raw_direct
- 数据变形描述: OTV direct turnover pivot (ann==biz=tradedate)
- 初始化时间: 2026-06-05
- 更新时间: 2026-06-05
- 初始化用户: agent
- 当前版本: v2 (更新原因: data-pipeline-update incremental overlap 10d)

## 2. raw 使用描述
- 来源 raw: [[raw/ricequant/cn_cs_turnover_1d/README|cn_cs_turnover_1d]]
- raw 字段: secu_code, tradedate, today
- 提取片段: raw[['secu_code','tradedate','today']].dropna(subset=['today']) -> pivot(ann=biz=tradedate)

## 3. 使用限制 + 数据局限
- 适用范围: A 股全市场
- 时间范围: 2000-01-04 - 2026-06-05
- 复权方式: 不复权
- 频率: 1d
- 已知局限: RQData get_turnover_rate 使用 tradedate 作为原生交易日期列。

## 4. 数据替代方向
### 4.1 同类型 (不同源)
- (待 agent 补充)

### 4.2 同源其他可替代
- [[matrix/ricequant_cn_eq_stock_turnover_1d_month|ricequant_cn_eq_stock_turnover_1d_month]]: 同 (源/大类/子类/类型) 不同 indicator: ricequant_cn_eq_stock_turnover_1d_month
- [[matrix/ricequant_cn_eq_stock_turnover_1d_week|ricequant_cn_eq_stock_turnover_1d_week]]: 同 (源/大类/子类/类型) 不同 indicator: ricequant_cn_eq_stock_turnover_1d_week
