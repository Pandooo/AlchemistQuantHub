---
temp_matrix:
  owner_code: legacy_single_factors_daily
  rebuild_hint: .venv/bin/python3 factor/research/panyue/legacy_single_factors_daily/exploration/build_temp_matrices.py
    --factors FUND_MKTCAP_CHG
  upstream_matrices:
  - gild_cn_fund_portfolio_ootv_long
  - ricequant_cn_eq_stock_quote_1d_close_adj
  stale: false
---
# temp_legacy_single_factors_daily_fund_mktcap_chg_1d

> 上游: [[raw/gild/cn_fund_portfolio/README|cn_fund_portfolio]]

## 1. 来源信息
- matrix 来源: Gild fund_portfolio OOTV-long + Gild fund_basicinfo + RQ adjusted close
- matrix 类型: temp_matrix
- 数据变形描述: temp_matrix for legacy FUND_MKTCAP_CHG: filter active-equity main funds, keep serialnumber<=10 and investtype in (1,2), aggregate shares by stock/reportdate, merge previous-quarter shares by old last_n_q quarter mapping, multiply by quarterly average adjusted close, then expose ann_date=reportdate+MonthEnd(1), biz_date=reportdate
- 初始化时间: 
- 更新时间: 
- 初始化用户: agent
- 当前版本: v1 (更新原因: 初始化)

## 2. raw 使用描述
- 来源 raw: [[raw/gild/cn_fund_portfolio/README|cn_fund_portfolio]]
- raw 字段: fund_portfolio.fundcode, fund_portfolio.reportdate, fund_portfolio.infopubldate, fund_portfolio.serialnumber, fund_portfolio.investtype, fund_portfolio.stockcode, fund_portfolio.sharesholding, fund_basicinfo.secucode/maincode/fundtypecode/investmenttype/invest_style_name, ricequant close_adj quarterly mean
- 提取片段: build_temp_matrices.py::build_fund_mktcap_chg

## 3. 使用限制 + 数据局限
- 适用范围: A 股全市场公募主动权益基金季度前十大重仓变化金额 legacy visibility
- 时间范围: 2001-12-31 - 2026-03-31
- 复权方式: 不复权
- 频率: quarterly_event
- 已知局限: 仅供 legacy_single_factors_daily.FUND_MKTCAP_CHG 复现使用; 旧脚本使用 report_period+MonthEnd(1) 作为可见日；本 temp matrix 保留 ann_date=legacy visibility, biz_date=reportdate; 主动权益三类使用 Gild 当前基金档案近似：股票型、灵活配置型、偏股混合型; 基础持仓长表不筛基金类型；筛选和聚合均由本 owner temp pipeline 维护

## 4. 数据替代方向
### 4.1 同类型 (不同源)
- (待 agent 补充)

### 4.2 同源其他可替代
- /Users/panyue/Projects/AlchemistQuantHub/.data/temp_matrix/temp_legacy_single_factors_daily_np_adjust_1d.parquet: 同 (源/大类/子类/类型) 不同 indicator: temp_legacy_single_factors_daily_np_adjust_1d
- /Users/panyue/Projects/AlchemistQuantHub/.data/temp_matrix/temp_legacy_single_factors_daily_ueperc_1d.parquet: 同 (源/大类/子类/类型) 不同 indicator: temp_legacy_single_factors_daily_ueperc_1d
- /Users/panyue/Projects/AlchemistQuantHub/.data/temp_matrix/temp_legacy_single_factors_daily_sw1_static_1d.parquet: 同 (源/大类/子类/类型) 不同 indicator: temp_legacy_single_factors_daily_sw1_static_1d
