# Wind 金融终端字段索引

> 导航: [[raw/wind/README|← Wind]]

> 由 `/auto-data:wind` skill 在数据搬运后维护。
> Wind 为 Oracle 11.x 落地库，数据由人工搬运并转存为 parquet。

## [[raw/wind/cn_eq_index_basicinfo/README|cn_eq_index_basicinfo]] — 指数基本信息 (AIndexDescription)

缓存: `.data/raw/wind/cn_eq_index_basicinfo/all.parquet`
来源: AIndexDescription
主键: `(wind_code)`
状态: 已到位 (70,237 行, 20 列)

关键列: wind_code, s_info_code, s_info_name, s_info_compname, s_info_exchmarket, s_info_index_baseper, s_info_index_basept, s_info_listdate, s_info_index_weightsrule, s_info_publisher, s_info_indexstyle, index_intro, weight_type_name, s_info_indextype

---

## [[raw/wind/cn_eq_index_mktinfo_1d/README|cn_eq_index_mktinfo_1d]] — 普通指数日行情 (AIndexEODPrices)

缓存: `.data/raw/wind/cn_eq_index_mktinfo_1d/{year}.parquet`
来源: AIndexEODPrices
主键: `(wind_code, trade_dt)`
状态: 已到位 (1990~2026, 37 文件, 23,997,126 行)
覆盖: 交易日 1990-12-19 ~ 2026-06-02; 6,824 个 wind_code

| 列名 | Wind 字段 | 类型 | 说明 |
|------|----------|------|------|
| wind_code | S_INFO_WINDCODE | string | 指数 Wind 代码 |
| trade_dt | TRADE_DT | string | 交易日期 (YYYYMMDD) |
| crncy_code | CRNCY_CODE | string | 货币代码 |
| s_dq_preclose | S_DQ_PRECLOSE | float64 | 前收盘价 |
| s_dq_open | S_DQ_OPEN | float64 | 开盘价 |
| s_dq_high | S_DQ_HIGH | float64 | 最高价 |
| s_dq_low | S_DQ_LOW | float64 | 最低价 |
| s_dq_close | S_DQ_CLOSE | float64 | 收盘价 |
| s_dq_change | S_DQ_CHANGE | float64 | 涨跌额 |
| s_dq_pctchange | S_DQ_PCTCHANGE | float64 | 涨跌幅 (%) |
| s_dq_volume | S_DQ_VOLUME | float64 | 成交量 |
| s_dq_amount | S_DQ_AMOUNT | float64 | 成交额 |

---

## [[raw/wind/cn_eq_index_valinfo/README|cn_eq_index_valinfo]] — 指数估值 (AIndexValuation)

缓存: `.data/raw/wind/cn_eq_index_valinfo/{year}.parquet`
来源: AIndexValuation
主键: `(wind_code, trade_dt)`
状态: 已到位 (1990~2026, 37 文件, 29,722,942 行)
覆盖: 交易日 1990-01-01 ~ 2026-06-02; 6,547 个 wind_code

关键列: wind_code, trade_dt, con_num, pe_lyr, pe_ttm, pb_lf, pcf_lyr, pcf_ttm, ps_lyr, ps_ttm, mv_total, mv_float, dividend_yield, peg_his, tot_shr, tot_shr_float, tot_shr_free, turnover, turnover_free, est_net_profit_y1, est_net_profit_y2, est_bus_inc_y1, est_bus_inc_y2, est_eps_y1, est_eps_y2, est_pe_y1, est_pe_y2

说明:
- `mv_total` / `mv_float` 为指数市值字段；覆盖以 Wind 原表为准。
- 估值字段对不同指数族覆盖度不同，消费前需按目标指数检查空值率。

---

## [[raw/wind/cn_eq_index_members/README|cn_eq_index_members]] — 普通指数成分历史 (AIndexMembers)

缓存: `.data/raw/wind/cn_eq_index_members/all.parquet`
来源: AIndexMembers
主键: `(wind_code, s_con_windcode, s_con_indate)`
状态: 已到位 (962,602 行, 5 列)

| 列名 | Wind 字段 | 类型 | 说明 |
|------|----------|------|------|
| wind_code | S_INFO_WINDCODE | string | 指数 Wind 代码 |
| s_con_windcode | S_CON_WINDCODE | string | 成分股 Wind 代码 |
| s_con_indate | S_CON_INDATE | string | 纳入日期 (YYYYMMDD) |
| s_con_outdate | S_CON_OUTDATE | string | 剔除日期 (YYYYMMDD) |
| cur_sign | CUR_SIGN | int64 | 最新标志, 1=当前成分 |

---

## [[raw/wind/cn_eq_index_wind_industries_mktinfo_1d/README|cn_eq_index_wind_industries_mktinfo_1d]] — Wind 行业/自编指数日行情 (AIndexWindIndustriesEOD)

缓存: `.data/raw/wind/cn_eq_index_wind_industries_mktinfo_1d/{year}.parquet`
来源: AIndexWindIndustriesEOD LEFT JOIN AIndexValuation
主键: `(wind_code, trade_dt)`
状态: 已到位 (1990~2026, 37 文件, 21,343,502 行)
覆盖: 交易日 1990-01-04 ~ 2026-06-02; 5,662 个 wind_code

关键列: wind_code, trade_dt, s_dq_preclose, s_dq_open, s_dq_high, s_dq_low, s_dq_close, s_dq_change, s_dq_pctchange, s_dq_volume, s_dq_amount, mv_total

说明:
- `mv_total` 来自 AIndexValuation LEFT JOIN，仅作为补充字段；对 Wind 行业/自编指数覆盖稀疏，不能作为必备非空字段。
- 旧 `cn_eq_index_wanda` 是本表中过滤 `881001.WI` 的 legacy 专用包。

---

## [[raw/wind/cn_eq_index_wind_members/README|cn_eq_index_wind_members]] — Wind 自编指数成分历史 (AIndexMembersWIND)

缓存: `.data/raw/wind/cn_eq_index_wind_members/all.parquet`
来源: AIndexMembersWIND
主键: `(wind_code, s_con_windcode, s_con_indate)`
状态: 已到位 (2,980,491 行, 5 列)

| 列名 | Wind 字段 | 类型 | 说明 |
|------|----------|------|------|
| wind_code | F_INFO_WINDCODE | string | Wind 自编指数代码 |
| s_con_windcode | S_CON_WINDCODE | string | 成分股 Wind 代码 |
| s_con_indate | S_CON_INDATE | string | 纳入日期 (YYYYMMDD) |
| s_con_outdate | S_CON_OUTDATE | string | 剔除日期 (YYYYMMDD) |
| cur_sign | CUR_SIGN | int64 | 最新标志, 1=当前成分 |

---

## [[raw/wind/cn_eq_stock_fininfo/README|cn_eq_stock_fininfo]]— A股原始财务报表

### 资产负债表 (BS)

缓存: `.cache/wind/cn_eq_stock_fininfo/bs/MRQ/{year}.parquet`
来源: AShareBalanceSheet
主键: `(wind_code, report_period, statement_type)`
状态: 已到位 (1990~2026, 37文件, 840,266行, 188列)

关键列: wind_code, ann_dt, report_period, statement_type, crncy_code, monetary_cap, tradable_fin_assets, notes_rcv, acct_rcv, inventories, tot_cur_assets, tot_non_cur_assets, tot_assets, tot_cur_liab, tot_non_cur_liab, tot_liab, tot_shrhldr_eqy_incl_min_int, tot_shrhldr_eqy_excl_min_int

### 利润表 (IS)

缓存: `.cache/wind/cn_eq_stock_fininfo/is/MRQ/{year}.parquet`
来源: AShareIncome
主键: `(wind_code, report_period, statement_type)`
状态: 已到位 (1990~2026, 37文件, 2,294,033行, 110列)

关键列: wind_code, ann_dt, report_period, statement_type, crncy_code, tot_oper_rev, oper_rev, tot_oper_cost, oper_cost, oper_profit, tot_profit, income_tax, net_profit_incl_min_int_inc, net_profit_excl_min_int_inc, s_fa_eps_basic, s_fa_eps_diluted

### 现金流量表 (CF)

缓存: `.cache/wind/cn_eq_stock_fininfo/cf/MRQ/{year}.parquet`
来源: AShareCashFlow
主键: `(wind_code, report_period, statement_type)`
状态: 已到位 (1996~2026, 31文件, 2,158,773行, 120列)

关键列: wind_code, ann_dt, report_period, statement_type, crncy_code, cash_recp_sg_and_rs, net_cash_flows_oper_act, cash_paid_invest, net_cash_flows_inv_act, net_cash_flows_fnc_act, net_incr_cash_cash_equ

---

## [[raw/wind/cn_eq_stock_finderiv/README|cn_eq_stock_finderiv]]— A股财务衍生指标

缓存: `.cache/wind/cn_eq_stock_finderiv/{year}.parquet`
来源: AShareFinancialderivative
主键: `(s_info_compcode, begindate, enddate, statement_type, report_type)` (物理主键 OBJECT_ID)
状态: 已到位 (1990~2026, 37文件, 292,769行, 125列)

关键列: s_info_compcode, begindate, enddate, interval_length, fiscalyear, report_type, statement_type, **fcff** (企业自由现金流量), **fcfe** (股权自由现金流量), fcffps, fcfeps, ebit, ebitda, workingcapital, networkingcapital, investcapital, interestdebt, netdebt, tangibleasset, operateincome, s_stm_is, netprofitmargin, grossprofitmargin, roe, roa, roic, debttoassets, yoy_tr, yoy_or, yoyop, yoynetprofit

说明:
- `interval_length` 区分 3/6/9/12 月 (季/中/三季/年)
- `statement_type` 为中文值: '合并报表' / '母公司报表'
- 无 wind_code，需 JOIN AShareDescription 获取 compcode→wind_code 映射
- PIT 限制: Wind 将修正财报合并历史，做严格 PIT 应用 gild `cn_eq_stock_fininfo/fin_derived/`

---

## [[raw/wind/cn_eq_stock_consensus/README|cn_eq_stock_consensus]]— A股卖方一致预测汇总

缓存: `.cache/wind/cn_eq_stock_consensus/{year}.parquet`
来源: AShareConsensusData
主键: `(wind_code, est_dt, est_report_dt, consen_data_cycle_typ)`
状态: 已到位

### 元数据字段

| 列名 | Wind 字段 | 类型 | 说明 |
|------|----------|------|------|
| wind_code | S_INFO_WINDCODE / WIND_CODE | string | Wind 代码 (600519.SH) |
| est_dt | EST_DT | datetime | 一致预测日期 |
| est_report_dt | EST_REPORT_DT | datetime | 预测目标报告期 |
| consen_data_cycle_typ | CONSEN_DATA_CYCLE_TYP | string | 滚动周期类型 |
| num_est_inst | NUM_EST_INST | float64 | 预测机构数 |
| s_est_baseshare | S_EST_BASESHARE | float64 | 基准股本 |
| s_est_yeartype | S_EST_YEARTYPE | string | 年度类型 (FY1/FY2/FY3) |

### 预测指标 (88 列)

共 13 组指标，每组含 avg/median/std(dev)/max/min 五个统计量，以及 instnum (预测机构数)。部分组含 upgrade/downgrade/maintain (上调/下调/维持计数)。

| 指标组 | avg | median | std/dev | max | min | instnum | upgrade/down/maintain |
|--------|-----|--------|---------|-----|-----|---------|----------------------|
| EPS | eps_avg | eps_median | eps_dev | eps_max | eps_min | s_est_epsinstnum | — |
| 营业收入 | main_bus_inc_avg | main_bus_inc_median | main_bus_inc_dev | main_bus_inc_max | main_bus_inc_min | s_est_mainbusincinstnum | ✓ |
| 净利润 | net_profit_avg | net_profit_median | net_profit_dev | net_profit_max | net_profit_min | s_est_netprofitinstnum | ✓ |
| EBIT | ebit_avg | ebit_median | ebit_dev | ebit_max | ebit_min | s_est_ebitinstnum | — |
| EBITDA | ebitda_avg | ebitda_median | ebitda_dev | ebitda_max | ebitda_min | s_est_ebitdainstnum | — |
| 每股现金流 | s_est_avgcps | s_est_mediancps | s_est_stdcps | s_est_maxcps | s_est_mincps | s_est_cpsinstnum | — |
| 每股股利 | s_est_avgdps | s_est_mediandps | s_est_stddps | s_est_maxdps | s_est_mindps | s_est_dpsinstnum | — |
| 每股净资产 | s_est_avgbps | s_est_medianbps | s_est_stdbps | s_est_maxbps | s_est_minbps | s_est_bpsinstnum | — |
| 利润总额 | s_est_avgebt | s_est_medianebt | s_est_stdebt | s_est_maxebt | s_est_minebt | s_est_ebtinstnum | — |
| ROA | s_est_avgroa | s_est_medianroa | s_est_stdroa | s_est_maxroa | s_est_minroa | s_est_roainstnum | — |
| ROE | s_est_avgroe | s_est_medianroe | s_est_stdroe | s_est_maxroe | s_est_minroe | s_est_roeinstnum | — |
| 营业利润 | s_est_avgoperatingprofit | s_est_medianoperatingprofit | s_est_stdoperatingprofit | s_est_maxoperatingprofit | s_est_minoperatingprofit | s_est_oprofitinstnum | — |
| 营业成本 | s_est_avgoc | s_est_mediaoc | s_est_stoc | s_est_maxoc | s_est_minoc | s_est_ocinstnum | — |

---

## [[raw/wind/cn_eq_stock_consensus_rolling/README|cn_eq_stock_consensus_rolling]]— A股滚动一致预测全表

缓存: `.data/raw/wind/cn_eq_stock_consensus_rolling/{year}.parquet`
来源: AShareConsensusRollingData
主键: `(wind_code, est_dt, rolling_type)`
状态: 已导入 (1990~2027, 38文件, 38,441,284行, 20列)

| 列名 | Wind 字段 | 类型 | 说明 |
|------|----------|------|------|
| wind_code | S_INFO_WINDCODE | string | Wind 代码 |
| est_dt | EST_DT | string/datetime | 一致预测日期 |
| rolling_type | ROLLING_TYPE | string | 滚动类型 (FY0/FY1/FY2/FY3/FTTM/CAGR/YOY/YOY2) |
| net_profit | NET_PROFIT | float64 | 滚动一致预测净利润 |
| est_oper_revenue | EST_OPER_REVENUE | float64 | 滚动一致预测营业收入 |
| est_eps | EST_EPS | float64 | EPS |
| est_pe | EST_PE | float64 | PE |
| est_peg | EST_PEG | float64 | PEG |
| est_pb | EST_PB | float64 | PB |
| est_roe | EST_ROE | float64 | ROE |
| est_cfps | EST_CFPS | float64 | 每股现金流 |
| est_dps | EST_DPS | float64 | 每股股利 |
| est_bps | EST_BPS | float64 | 每股净资产 |
| est_ebit | EST_EBIT | float64 | EBIT |
| est_ebitda | EST_EBITDA | float64 | EBITDA |
| est_total_profit | EST_TOTAL_PROFIT | float64 | 利润总额 |
| est_oper_profit | EST_OPER_PROFIT | float64 | 营业利润 |
| est_oper_cost | EST_OPER_COST | float64 | 营业成本 |
| benchmark_yr | BENCHMARK_YR | float64 | 基准年度 |
| est_baseshare | EST_BASESHARE | float64 | 基准股本 |

---

## [[raw/wind/cn_eq_index_wanda/README|cn_eq_index_wanda]]— 万得全A日行情+总市值

缓存: `.cache/wind/cn_eq_index_wanda/{year}.parquet`
来源: AIndexWindIndustriesEOD LEFT JOIN AIndexValuation (881001.WI)
主键: `(wind_code, trade_dt)`
状态: 已到位 (1990~2026, 37文件, 8,619行)

| 列名 | Wind 字段 | 类型 | 说明 |
|------|----------|------|------|
| wind_code | S_INFO_WINDCODE | string | Wind 代码 (881001.WI) |
| trade_dt | TRADE_DT | string | 交易日 (YYYYMMDD) |
| s_dq_preclose | S_DQ_PRECLOSE | float64 | 前收盘 |
| s_dq_open | S_DQ_OPEN | float64 | 开盘价 |
| s_dq_high | S_DQ_HIGH | float64 | 最高价 |
| s_dq_low | S_DQ_LOW | float64 | 最低价 |
| s_dq_close | S_DQ_CLOSE | float64 | 收盘价 |
| s_dq_change | S_DQ_CHANGE | float64 | 涨跌额 |
| s_dq_pctchange | S_DQ_PCTCHANGE | float64 | 涨跌幅 (%) |
| s_dq_volume | S_DQ_VOLUME | float64 | 成交量 |
| s_dq_amount | S_DQ_AMOUNT | float64 | 成交额 |
| mv_total | MV_TOTAL | float64 | 总市值 (来自 AIndexValuation) |

---

## [[raw/wind/cn_eq_stock_valinfo/README|cn_eq_stock_valinfo]] — A股估值衍生指标

缓存: `.data/raw/wind/cn_eq_stock_valinfo/{year}.parquet`
来源: AShareEODDerivativeIndicator
主键: `(wind_code, trade_dt)`
状态: 已导入 (1990~2026 有效, 38 文件, 27,499,917 行, 38 列)
覆盖: 交易日 1990-12-01 ~ 2026-06-03; 5,855 个 wind_code

| 列名 | Wind 字段 | 类型 | 说明 |
|------|----------|------|------|
| wind_code | S_INFO_WINDCODE | object | 股票 Wind 代码 |
| trade_dt | TRADE_DT | object | 交易日期 |
| crncy_code | CRNCY_CODE | object | 货币代码 |
| s_val_mv | S_VAL_MV | float64 | Wind 估值市值字段 |
| s_dq_mv | S_DQ_MV | float64 | Wind 日行情总市值字段 |
| s_val_pe | S_VAL_PE | object | PE |
| s_val_pb_new | S_VAL_PB_NEW | object | PB |
| s_val_pe_ttm | S_VAL_PE_TTM | object | PE TTM |
| s_val_ps | S_VAL_PS | object | PS |
| s_val_ps_ttm | S_VAL_PS_TTM | object | PS TTM |
| s_dq_turn | S_DQ_TURN | float64 | 换手率 |
| s_dq_freeturnover | S_DQ_FREETURNOVER | float64 | 自由流通换手率 |
| tot_shr_today | TOT_SHR_TODAY | float64 | 当日总股本 |
| float_a_shr_today | FLOAT_A_SHR_TODAY | float64 | 当日流通 A 股股本 |
| free_shares_today | FREE_SHARES_TODAY | float64 | 当日自由流通股本 |
| s_dq_close_today | S_DQ_CLOSE_TODAY | float64 | 当日收盘价 |

---

## [[raw/wind/cn_fund_basicinfo/README|cn_fund_basicinfo]] — 公募基金基本信息

缓存: `.data/raw/wind/cn_fund_basicinfo/all.parquet`
来源: ChinaMutualFundDescription
主键: `(wind_code)`
状态: 已导入 (31,740 行, 79 列)

| 列名 | Wind 字段 | 类型 | 说明 |
|------|----------|------|------|
| wind_code | F_INFO_WINDCODE | object | 基金 Wind 代码 |
| f_info_fullname | F_INFO_FULLNAME | object | 基金全称 |
| f_info_name | F_INFO_NAME | object | 基金简称 |
| f_info_corp_fundmanagementcomp | F_INFO_CORP_FUNDMANAGEMENTCOMP | object | 基金管理人 |
| f_info_firstinvesttype | F_INFO_FIRSTINVESTTYPE | object | 一级投资类型 |
| f_info_firstinveststyle | F_INFO_FIRSTINVESTSTYLE | object | 一级投资风格 |
| f_info_type | F_INFO_TYPE | object | 基金类型 |
| f_info_isinitial | F_INFO_ISINITIAL | int64 | Wind 初始份额标记 |
| is_indexfund | IS_INDEXFUND | int64 | 是否指数基金 |
| f_info_status | F_INFO_STATUS | int64 | 基金状态编码 |
| f_info_setupdate | F_INFO_SETUPDATE | object | 设立日期 |
| f_info_maturitydate | F_INFO_MATURITYDATE | object | 到期日期 |
| f_info_delistdate | F_INFO_DELISTDATE | object | 退市日期 |
| f_info_anndate | F_INFO_ANNDATE | object | 信息公告日期 |

---

## [[raw/wind/cn_fund_stock_portfolio/README|cn_fund_stock_portfolio]] — 公募基金股票持仓

缓存: `.data/raw/wind/cn_fund_stock_portfolio/{year}.parquet`
来源: ChinaMutualFundStockPortfolio
主键: `(wind_code, f_prt_enddate, s_info_stockwindcode)`
状态: 已导入 (1998~2026, 29 文件, 18,018,071 行, 18 列)
覆盖: 报告期 1998-06-30 ~ 2026-06-01; 公告日 1998-07-07 ~ 2026-06-03; 19,745 个基金代码; 6,691 个股票代码

| 列名 | Wind 字段 | 类型 | 说明 |
|------|----------|------|------|
| wind_code | S_INFO_WINDCODE | object | 基金 Wind 代码 |
| f_prt_enddate | F_PRT_ENDDATE | object | 持仓报告期/业务日期 |
| ann_date | ANN_DATE | object | 公告日/可见日 |
| crncy_code | CRNCY_CODE | object | 货币代码 |
| s_info_stockwindcode | S_INFO_STOCKWINDCODE | object | 持仓股票 Wind 代码 |
| f_prt_stkvalue | F_PRT_STKVALUE | float64 | 股票持仓市值 |
| f_prt_stkquantity | F_PRT_STKQUANTITY | float64 | 股票持仓数量 |
| f_prt_stkvaluetonav | F_PRT_STKVALUETONAV | float64 | 股票持仓市值占基金净值比例 |
| f_prt_posstkvalue | F_PRT_POSSTKVALUE | object | 积极投资股票持仓市值 |
| f_prt_posstktonav | F_PRT_POSSTKTONAV | object | 积极投资股票持仓占净值比例 |
| f_prt_passtkevalue | F_PRT_PASSTKEVALUE | object | 被动投资股票持仓市值 |
| f_prt_passtktonav | F_PRT_PASSTKTONAV | object | 被动投资股票持仓占净值比例 |
| stock_per | STOCK_PER | float64 | 持仓股票占比字段 |
| float_shr_per | FLOAT_SHR_PER | float64 | 占流通股比例 |
| numb_np_os | NUMB_NP_OS | object | 持股数量/股本辅助字段 |
| avrg_clsprice_npos | AVRG_CLSPRICE_NPOS | object | 平均收盘价/估值辅助字段 |

---

## [[raw/wind/hk_eq_stock_basicinfo/README|hk_eq_stock_basicinfo]]— 港股基本信息

缓存: `.cache/wind/hk_eq_stock_basicinfo/all.parquet`
来源: HKShareDescription
主键: `wind_code`
状态: 已到位 (511,953 行, 27 列, 含全部历史/并行/临时代码)

### 核心列

| 列名 | Wind 字段 | 类型 | 说明 |
|------|----------|------|------|
| wind_code | S_INFO_WINDCODE | string | Wind 代码 (如 `0001.HK`, `H02347.HK`) |
| s_info_code | S_INFO_CODE | string | 交易代码 (纯数字, 首字 `H`=H 股并行代码) |
| s_info_isincode | S_INFO_ISINCODE | string | ISIN 代码 (59% 有值) |
| s_info_name / s_info_name_eng | S_INFO_NAME / _ENG | string | 中文/英文简称 |
| s_info_fullname / s_info_fullname_eng | S_INFO_FULLNAME / _ENG | string | 中文/英文全称 |
| securityclass / securitysubclass / securitytype | | num/str | 品种大类/细类/类型 (`ORD` 普通股) |
| s_info_countrycode | | string | `HK` |
| s_info_exchange_eng / s_info_exchange | | string | `HKEX` / `香港联交所` |
| s_info_listboard | | string | `主板` / `创业板` |
| **s_info_compcode** | S_INFO_COMPCODE | string | **⭐ 公司 id, JOIN 财务三表的主键** |
| s_info_status | | num | 存续状态 (101003000=上市) |
| crncy_code | | string | 交易币种 (多数 `HKD`, 金融类可能为 `USD`/`CNY` 等) |
| s_info_par / min_prc_chg_unit / s_info_unitperlot | | num | 面值 / 最小变动价位 / 每手数量 |
| s_info_listdate / s_info_delistdate | | date | 上市日 / 终止上市日 (VARCHAR(8)→date) |
| s_info_listprice | | num | 挂牌价 |
| **is_hksc** | IS_HKSC | num | **是否港股通范围内** (0/1) |
| istemporarysymbol | | num | 是否并行代码 |
| **is_h** | IS_H | num | **是否 H 股** (A+H 两地上市, 942 只) |
| s_info_pinyin | | string | 简称拼音 |

### 典型用法

```python
# 港股通标的筛选
basic = pd.read_parquet('.cache/wind/hk_eq_stock_basicinfo/all.parquet')
hksc_pool = basic[(basic['is_hksc'] == 1) & (basic['s_info_status'] == 101003000)]

# JOIN 财务表取 wind_code
bs = pd.read_parquet('.cache/wind/hk_eq_stock_fininfo/bs/MRQ/2024.parquet')
bs = bs.merge(basic[['wind_code', 's_info_compcode']], on='s_info_compcode', how='left')
```

---

## [[raw/wind/hk_eq_stock_fininfo/README|hk_eq_stock_fininfo]]— 港股三大报表 (GSD)

缓存: `.cache/wind/hk_eq_stock_fininfo/{bs,is,cf}/MRQ/{year}.parquet`
来源: HKGSDBalanceSheet / HKGSDIncome / HKGSDCashFlow

> ⚠️ **主键无 wind_code**: 所有三表主键均为 `s_info_compcode`。使用前需 JOIN `hk_eq_stock_basicinfo` 做 compcode→wind_code 映射（与 A 股 `cn_eq_stock_finderiv` 一致）。

> **2026-04-21 起版本升级**: BS/IS/CF 三表新增物理主键 `object_id` (首列, VARCHAR2 GUID)，业务键下的源端多版本得以通过 `object_id` 彻底区分。下游策略取数时按 `ann_dt` DESC 做 `drop_duplicates(subset=业务键, keep='last')` 即可。

### BS (资产负债表)

物理主键: `object_id` (首列) / 业务键: `(s_info_compcode, report_period, report_type, statement_type)`
状态: 已到位 (1993~2026, 34 文件, 1,242,585 行, **74 列**含 object_id; 业务键下 2019~2024 有 0.005%~0.44% 多版本, 见 README)

关键列: **object_id**, s_info_compcode, ann_dt, report_period, report_type, statement_type, crncy_code, tot_assets, tot_cur_assets, non_cur_assets, cash_cash_equ, tradable_fin_assets, ar_total, inventories, total_liabilities, cur_liab, non_cur_liab, lt_borrow, tot_shrhldr_eqy, tot_com_equity, retained_earn, minority_int, s_info_comptype

金融机构专属列: cash_inter_bal, due_bank, net_loans, deposit_bank, funds_lent, tot_deposits, loans_oth_banks (银行); reinsur_pay, reinsur_rece, insur_liab, invest_liab (保险)

### IS (损益表)

物理主键: `object_id` (首列) / 业务键: `(s_info_compcode, begin_dt, end_dt, report_type, statement_type)`
状态: 已到位 (1992~2026, 35 文件, 2,788,462 行, **68 列**含 object_id)

关键列: **object_id**, s_info_compcode, ann_dt, begin_dt, end_dt, report_type, statement_type, is_calc, crncy_code, tot_oper_rev, bus_inc, tot_oper_cost, opprofit, grossmargin, net_profit_cs, np_belongto_commonsh, inc_pretax, tax, minority_int_inc, fiscal_year, ebitda, employee_remuneration, depreciation_amortization

金融机构专属列: premiums_earned, int_inverst_inc, net_int_inc, broker_comm_inc, uw_ib_inc, aum_inc, trade_inc, net_fee_inc, fee_inc, fee_exp (银行/券商); premiums_inc, reserve_chg, premium_ceded, policy_int (保险)

### CF (现金流量表)

物理主键: `object_id` (首列) / 业务键: `(s_info_compcode, begin_dt, end_dt, report_type, statement_type)`
状态: 已到位 (1995~2026, 32 文件, 292,238 行, **33 列**含 object_id)

关键列: s_info_compcode, ann_dt, begin_dt, end_dt, report_type, statement_type, is_calc, crncy_code, net_cash_flows_oper_act, net_cash_flows_inv_act, net_cash_flows_fund_act, plus_net_da (折旧摊销), op_cap_change, less_cap_expense, debt_incr, tot_div_paid, net_incr_cash_cash_equ, cash_cash_equ_beg_period, cash_cash_equ_end_period

### report_type / statement_type 枚举示例 (BS 2024)

report_type: 419001000, 419007000~419011000, 419017000 (半年报/季报/业绩公告/年报等)
statement_type: 408001000 (合并主口径), 408005000/408006000/408012000 (合并调整/更正), 408020000, 408041000~408044000 (分板块), 408091000 (母公司)

> 具体枚举含义需查 Wind 《中国香港股票数据字典》的 TypeCode 字段表。策略建议默认取 `statement_type=408001000` (合并报表主口径)。

---

## [[raw/wind/cn_eq_strange_trade_1d/README|cn_eq_strange_trade_1d]]— A股异动股票上榜

缓存: `.cache/wind/cn_eq_strange_trade_1d/{year}.parquet`
来源: ASHARESTRANGETRADE
主键: `(wind_code, s_strange_enddate, s_strange_tradername, s_variant_type)`
状态: **待搬运** (管线代码就绪, 需用户在 Wind Oracle 环境执行 wind_export.py)
交叉校验用途: gild `cn_eq_lc_7percentchange` (LC_7PercentChange)

关键列: wind_code, s_strange_bgdate (date), s_strange_enddate (date, 分区键), s_strange_range (涨跌幅%), s_strange_volume **(万股)**, s_strange_amount, s_strange_tradername, s_strange_traderamount, s_strange_buyamount, s_strange_sellamount, s_variant_type

注意: s_strange_volume 单位为万股 (非手); BGDATE+ENDDATE 是区间型事件; S_VARIANT_TYPE 枚举搬运后待整理 (见 FIELD_INDEX.md §待整理)

---

## cn_eq_stock_moneyflow_1d — A股资金流向

缓存: `.cache/wind/cn_eq_stock_moneyflow_1d/{year}.parquet`
来源: AShareMoneyFlow
主键: `(wind_code, trade_dt)`
状态: **待搬运** (管线代码就绪, 需用户在 Wind Oracle 环境执行 wind_export.py --only stock_moneyflow_1d --year-start 2005)
用途: multidim_timing r7 dim2 inst_full_ratio 因子口径 C 对比实验

**口径 C 核心字段 (主动买卖金额, 万元, 有值率 ~95%):**
- buy_value_exlarge_order_act, sell_value_exlarge_order_act (机构=超大单, >100万/笔)
- buy_value_large_order_act, sell_value_large_order_act (大户=大单, 20-100万/笔)
- buy_value_med_order_act, sell_value_med_order_act (中户, 4-20万/笔)
- buy_value_small_order_act, sell_value_small_order_act (散户, <4万/笔)

**口径 C 主动成交量 (万股, 注意单位与基础不同):**
- buy/sell_volume_{exlarge,large,med,small}_order_act (万股, 非手)

基础字段 (含主动+被动): buy/sell_value_{exlarge,large,med,small}_order (万元), 对应量字段单位为**手**

量差衍生: value_diff_{institute,large,med,small}_trader_act (金额差, 仅主动), volume_diff_*_act (量差, 仅主动)

净流入汇总: s_mfd_inflow (净流入金额), s_mfd_inflow_large_order (大单净流入), moneyflow_pct_value (占比)

覆盖年份: 建议 2005~2026; ~120万行/年; 早期 *_ACT 字段可能全空
单位陷阱: *_ACT 量字段单位**万股**, 基础量字段单位**手** (1万股 = 100手)

---

## [[raw/wind/cn_eq_opt_iv_1d/README|cn_eq_opt_iv_1d]]— 中国期权隐含波动率

缓存: `.cache/wind/cn_eq_opt_iv_1d/{year}.parquet`
来源: WIND.COPTIONIMPLIEDVOLATILITY
主键: `(trade_date, contract_id, vol_type, term)`
状态: **管线就绪, 待内网 export** (2026-04-24 管线代码创建; 需用户在 Wind Oracle 环境执行 `wind_export.py --only opt_iv_1d`)
覆盖: 2015-02-09+ (50ETF 期权上市首日); 品种: ETF 期权 (50/300/500/1000) + 股指期权 (IO)
用途: multidim_timing r7 dim4 期权 IV 曲面因子 (22 个期权指标, VIX_diff_abs / xzz 行权价偏斜 / skew_surface 等)

| 列名 | Wind 源字段 | 类型 | 说明 |
|------|------------|------|------|
| `trade_date` | TRADE_DT | `datetime64[ns]` | 交易日 |
| `contract_id` | CONTRACT_ID | `string` | 合约内部ID |
| `scode` | S_INFO_SCCODE | `string` | 标准合约代码 (JOIN gild opt_quote 的 trading_code) |
| `vol_type` | VOLATILITY_TYPE | `Int64` | 波动率类型 (枚举待内网确认) |
| `term` | TERM | `string` | 期限字符串 (如 '30D', 枚举待内网确认) |
| `iv` | W_ANAL_UNDERLYINGIMPLIEDVOL | `float64` | 隐含波动率 (单位待确认: 小数 or 百分比) |
| `apply_model` | APPLY_MODEL | `string` | 定价模型 (枚举待内网确认) |
| `source1` | SOURCE1 | `string` | 数据来源 (枚举待内网确认) |

说明:
- 同一合约同日有多 vol_type × term 组合行，下游需明确筛选条件
- iv 单位: 若 mean > 1.0 则为百分比形式 (25.34 = 25.34%), 需 ÷100; 若 mean < 1.0 则已是小数形式
- JOIN gild opt_quote: `wind.scode == gild.trading_code` (格式可能有差异需比对)
- 四个枚举字段 (vol_type/term/apply_model/source1) ingest 后用 recognizer CLI 输出确认并补填 `skills/wind/references/tables_option.md`

---

## cn_eq_opt_valuation_1d — 中国期权每日估值 (IV + 5 Greeks + 合约静态宽表)

缓存: `.cache/wind/cn_eq_opt_valuation_1d/{year}.parquet`
来源: WIND.WINDCHINAOPTIONVALUATION JOIN WIND.CHINAOPTIONDESCRIPTION ON S_INFO_WINDCODE
主键: `(trade_date, wind_code)`
状态: **管线就绪, 待内网 export** (2026-04-24 管线代码创建; 需用户在 Wind Oracle 环境执行 `wind_export.py --only opt_valuation_1d`)
覆盖: 2015-02-09+ (50ETF 期权上市首日); 品种: ETF 期权 (SSE+SZSE 50/300/500/创业板) + 股指期权 (CFFEX IO/HO/MO)
用途: **multidim_timing r7 dim4 主 IV 源 + 精准 Delta 源** — 取代 BSM 反算路径, dim4 F1-F24 全部 22 个期权因子的底层数据

| 列名 | Wind 源字段 | 类型 | 说明 |
|------|------------|------|------|
| `trade_date` | TRADE_DT | `datetime64[ns]` | 交易日 |
| `wind_code` | S_INFO_WINDCODE | `string` | 月合约 Wind 代码 (如 510050C2508M02950.SH) |
| `sccode` | S_INFO_SCCODE | `string` | 期权系列 Wind 代码 (标的系列, 510050.SH → 50ETF 期权) |
| `name` | S_INFO_NAME | `string` | 月合约全称 |
| `callput` | S_INFO_CALLPUT | `Int64` | 1=认购 Call / 2=认沽 Put (待内网首次确认枚举) |
| `strike_price` | S_INFO_STRIKEPRICE | `float64` | 行权价 |
| `maturity_date` | S_INFO_MATURITYDATE | `datetime64[ns]` | 到期日 |
| `maturity_month` | S_INFO_MONTH | `string` | 交割月份 YYYYMM |
| `first_trade_date` | S_INFO_FTDATE | `datetime64[ns]` | 开始交易日 |
| `last_trading_date` | S_INFO_LASTTRADINGDATE | `datetime64[ns]` | 最后交易日 |
| `exercising_end` | S_INFO_EXERCISINGEND | `datetime64[ns]` | 最后行权日 |
| `excode` | S_INFO_EXCODE | `string` | 交易所代码 |
| `exname` | S_INFO_EXNAME | `string` | 交易所简称 |
| `contract_unit` | S_INFO_COUNIT | `float64` | 合约单位 (张对应的标的数量) |
| `adj_sign` | ADJ_SIGN | `string` | 合约调整标志 (A=已调整, 空=未调整) |
| `iv` | W_ANAL_UNDERLYINGIMPLIEDVOL | `float64` | **隐含波动率** (dim4 核心) |
| `theore_price` | THEORE_PRICE | `float64` | 理论价格 |
| `delta` | W_ANAL_DELTA | `float64` | Delta |
| `gamma` | W_ANAL_GAMMA | `float64` | Gamma |
| `vega` | W_ANAL_VEGA | `float64` | Vega |
| `theta` | W_ANAL_THETA | `float64` | Theta |
| `rho` | W_ANAL_RHO | `float64` | Rho |

说明:
- **与 gild_cn_eq_opt_quote_1d 的关联**: `wind.wind_code ↔ gild.trading_code` (首次 recognize 后确认后缀映射)
- **为何选 Wind 而不是聚源**: 聚源 `Opt_DailyQuote.ImpliedVolatility` 对 ETF/股指期权全 NULL, 只对商品填充; Wind 此表完整填充 IV
- **iv 单位**: 待 recognize 后确认 (小数 or 百分比), structurer 不自动转换
- **callput 枚举**: 假设 1=Call / 2=Put, 待 recognize 后补注
- **存储估算**: ETF+股指期权 ~500-1000 合约/日 × 2606 交易日 × 22 列 ≈ 500 MB 总量 (zstd 压缩)
