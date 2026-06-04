# ricequant_cn_eq_stock_profitability_1d_return_on_equity_ttm

> 上游: [[raw/ricequant/cn_cs_factor_profitability_1d/README|cn_cs_factor_profitability_1d]]

## 1. 来源信息
- matrix 来源: ricequant.cn_cs_factor_profitability_1d - return_on_equity_ttm
- 数据变形描述: OTV rebuild after ricequant DQ all-null latest row cleanup on 2026-05-26
- 初始化时间: 2026-05-26
- 更新时间: 2026-06-02
- 初始化用户: codex
- 当前版本: v7 (更新原因: data-pipeline-update incremental overlap 10d)

## 2. raw 使用描述
- 来源 raw: [[raw/ricequant/cn_cs_factor_profitability_1d/README|cn_cs_factor_profitability_1d]]
- raw 字段: secu_code, date, return_on_equity_ttm
- 提取片段: raw[['secu_code', 'date', 'return_on_equity_ttm']].dropna(subset=['return_on_equity_ttm']) -> pivot ann=biz=date

## 3. 使用限制 + 数据局限
- 适用范围: A stock full market
- 时间范围: 2005-01-04 - 2026-06-02
- 复权方式: 不复权
- 频率: 1d
- 已知局限: Rows where target field is fully unavailable are omitted from matrix waterline.

## 4. 数据替代方向
### 4.1 同类型 (不同源)
- (待 agent 补充)

### 4.2 同源其他可替代
- .data/matrix/ricequant_cn_eq_stock_profitability_1d_inc_net_profit_ttm.parquet: 同 (源/大类/子类/类型) 不同 indicator: ricequant_cn_eq_stock_profitability_1d_inc_net_profit_ttm
