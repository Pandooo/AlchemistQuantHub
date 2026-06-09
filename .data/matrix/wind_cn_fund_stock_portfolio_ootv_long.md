# wind_cn_fund_stock_portfolio_ootv_long

> 上游: [[raw/wind/cn_fund_stock_portfolio/README|cn_fund_stock_portfolio]]

## 1. 来源信息
- matrix 来源: wind.cn_fund_stock_portfolio — ChinaMutualFundStockPortfolio
- matrix 类型: raw_state
- 数据变形描述: OOTV-long: all raw rows retained; index=MultiIndex(ann_date=ann_date, biz_date=f_prt_enddate, fund_code=wind_code, stock_code=s_info_stockwindcode); columns keep Wind raw value fields
- 初始化时间: 2026-06-09
- 更新时间: 2026-06-09
- 初始化用户: agent
- 当前版本: v1 (更新原因: TEAM strict Wind fund holding raw-state matrix)

## 2. raw 使用描述
- 来源 raw: [[raw/wind/cn_fund_stock_portfolio/README|cn_fund_stock_portfolio]]
- raw 字段: wind_code, f_prt_enddate, crncy_code, s_info_stockwindcode, f_prt_stkvalue, f_prt_stkquantity, f_prt_stkvaluetonav, f_prt_posstkvalue, f_prt_posstkquantity, f_prt_posstktonav, f_prt_passtkevalue, f_prt_passtkquantity, f_prt_passtktonav, ann_date, stock_per, float_shr_per, numb_np_os, avrg_clsprice_npos
- 提取片段: read all yearly partitions; normalize ann_date/f_prt_enddate; set MultiIndex(ann_date,biz_date,fund_code,stock_code); no fund-type, duplicate-share, topN, threshold, or industry filtering

## 3. 使用限制 + 数据局限
- 适用范围: Wind 公募基金 x A 股股票全量持仓披露
- 时间范围: 1998-06-30 - 2026-06-04
- 复权方式: 不复权
- 频率: quarterly/semiannual disclosure OOTV-long
- 已知局限: 长表型 matrix，不适合 MatrixAdapter.get_matrix 的普通宽表读取路径; ann_date 是 PIT 可见日, biz_date 是持仓报告期; 未披露股票不能在 matrix 层解释为 0；消费侧自行处理持仓缺失语义; 主动权益基金池、重复基金治理和显著调仓阈值均不在本基础 matrix 中实现

## 4. 数据替代方向
### 4.1 同类型 (不同源)
- [[matrix/gild_cn_fund_portfolio_detail_ootv_long|gild_cn_fund_portfolio_detail_ootv_long]]: Gild 基金持仓明细长表, 供应商口径和季度覆盖不同

### 4.2 同源其他可替代
- [[matrix/wind_cn_eq_stock_valinfo_1d_s_dq_mv|wind_cn_eq_stock_valinfo_1d_s_dq_mv]]: Wind 股票估值总市值字段, 可用于 TEAM stock hotness 市值占比
