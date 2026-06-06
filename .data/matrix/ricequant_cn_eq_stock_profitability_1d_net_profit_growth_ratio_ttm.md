# ricequant_cn_eq_stock_profitability_1d_net_profit_growth_ratio_ttm

> 上游: [[raw/ricequant/cn_cs_factor_profitability_1d/README|cn_cs_factor_profitability_1d]]

## 1. 来源信息
- matrix 来源: ricequant.cn_cs_factor_profitability_1d - net_profit_growth_ratio_ttm
- matrix 类型: raw_direct
- 数据变形描述: OTV direct profitability factor pivot (ann==biz=date)
- 初始化时间: 2026-06-05
- 更新时间: 2026-06-05
- 初始化用户: agent
- 当前版本: v2 (更新原因: data-pipeline-update incremental overlap 10d)

## 2. raw 使用描述
- 来源 raw: [[raw/ricequant/cn_cs_factor_profitability_1d/README|cn_cs_factor_profitability_1d]]
- raw 字段: secu_code, date, net_profit_growth_ratio_ttm
- 提取片段: raw[['secu_code','date','net_profit_growth_ratio_ttm']].dropna(subset=['net_profit_growth_ratio_ttm']) -> pivot(ann=biz=date)

## 3. 使用限制 + 数据局限
- 适用范围: A 股全市场
- 时间范围: 2002-08-09 - 2026-06-05
- 复权方式: 不复权
- 频率: 1d
- 已知局限: 米筐经营因子为 RQData 预计算 PIT 日频因子；上市不足 12 个月或部分行业可能为空。

## 4. 数据替代方向
### 4.1 同类型 (不同源)
- (待 agent 补充)

### 4.2 同源其他可替代
- [[matrix/ricequant_cn_eq_stock_profitability_1d_inc_revenue_ttm|ricequant_cn_eq_stock_profitability_1d_inc_revenue_ttm]]: 同 (源/大类/子类/类型) 不同 indicator: ricequant_cn_eq_stock_profitability_1d_inc_revenue_ttm
