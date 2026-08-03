# 米筐 RQData API 目录

> 完整 API 约 130+ 函数。本文档按资产类别和功能分类索引。
> 在线文档: https://www.ricequant.com/doc/rqdata/python/
>
> **覆盖审计 (2026-08-01)**: 125 API 已接入管道, 7 真缺失 (基金高级6 + 期权Greeks), 17 不需要 (工具/实时/便捷函数)

## 管道覆盖状态标记

| 标记 | 含义 |
|------|------|
| ✅ | 已在 `data/pipeline/sources/ricequant/config.yaml` 中配置 |
| ⏭ | 不需要 (工具函数/实时行情/可计算) |
| ❌ | 真缺失, 待升级正式账号后添加 |
| 📦 | 需扩展包 (rqdatac_news / rqdatac_esg) |

---

## 通用 API (generic-api)

### 合约信息

| 函数 | 返回 | 说明 | 覆盖 |
|------|------|------|------|
| `all_instruments(type, date, market)` | DataFrame | 全市场合约。type: CS/ETF/LOF/INDX/Future/Spot/Option/Convertible/Repo/REITs/FUND | ✅ 12 类型 |
| `instruments(order_book_ids, market)` | Instrument | 合约详情。含 `.days_from_listed()`, `.tick_size()` 方法 | ⏭ 工具函数 |
| `id_convert(order_book_ids, to)` | str/list | 代码转换。to='normal' 转交易所格式 | ⏭ 工具函数 |

### 行情数据

| 函数 | 返回 | 说明 | 覆盖 |
|------|------|------|------|
| `get_price(ids, start, end, frequency, fields, adjust_type, skip_suspended, expect_df, time_slice, market)` | DataFrame | **核心函数**。frequency: 1m/5m/15m/60m/1d/1w/tick。adjust_type: none/pre/post/pre_volume/post_volume | ✅ CS/INDX/CB/Opt/Spot |
| `get_vwap(ids, start, end, frequency)` | Series | VWAP | ✅ cn_cs_vwap_1d |
| `get_price_change_rate(ids, start, end, expect_df, market)` | DataFrame | 日涨跌幅(后复权) | ⏭ 可从 get_price 计算 |
| `current_snapshot(ids, market)` | Tick | Level1 实时快照，含 5 档买卖 | ⏭ 实时行情 |
| `current_minute(ids, skip_suspended, fields, market)` | DataFrame | 最新 1 分钟 K 线 | ⏭ 实时行情 |
| `get_open_auction_info(ids, start, end, fields, market)` | DataFrame | 盘前集合竞价 | ✅ cn_cs_open_auction |
| `get_auction_info(ids, start, end, frequency, fields, market)` | DataFrame | 盘后固定价格交易 | ✅ cn_cs_auction_1d |

#### get_price 字段

**Bar (日/周/分钟)**:
`open, close, high, low, limit_up, limit_down, total_turnover, volume, num_trades, prev_close, settlement, prev_settlement, open_interest, trading_date, dominant_id, strike_price, contract_multiplier, iopv, day_session_open`

**Tick**:
`datetime, open, high, low, last, prev_close, total_turnover, volume, num_trades, limit_up, limit_down, open_interest, a1-a5, a1_v-a5_v, b1-b5, b1_v-b5_v, change_rate, trading_date, prev_settlement, iopv`

### 交易日历

| 函数 | 返回 | 说明 | 覆盖 |
|------|------|------|------|
| `get_trading_dates(start, end, market)` | list[date] | 交易日列表。当前 SDK 支持 `market='cn'/'hk'` | ✅ trading_calendar |
| `get_previous_trading_date(date, n, market)` | date | 前第 n 个交易日 | ⏭ 便捷函数 |
| `get_next_trading_date(date, n, market)` | date | 后第 n 个交易日 | ⏭ 便捷函数 |
| `get_latest_trading_date(market)` | date | 最近交易日 | ⏭ 便捷函数 |
| `get_future_latest_trading_date(market)` | date | 期货最近交易日(夜盘) | ⏭ 便捷函数 |
| `get_trading_periods(ids, start, end, frequency, market)` | DataFrame | 连续竞价时段 | ⏭ 便捷函数 |

### 利率数据

| 函数 | 返回 | 说明 | 覆盖 |
|------|------|------|------|
| `get_yield_curve(start, end, tenor, market)` | DataFrame | 国债收益率曲线(2002起)。tenor: 0S/1M/1Y 等 | ✅ cn_macro_yield_curve |
| `get_interbank_offered_rate(start, end, fields, source)` | DataFrame | Shibor 利率。期限: ON/1W/2W/1M/3M/6M/9M/1Y | ✅ cn_macro_shibor |

---

## A股模块 (stock-mod)

### 财务数据 (Point-in-Time)

| 函数 | 返回 | 说明 | 覆盖 |
|------|------|------|------|
| `get_pit_financials_ex(ids, fields, start_quarter, end_quarter, date, statements, market)` | DataFrame | PIT 三表。quarter: '2015q2' 格式。statements: latest/all | ✅ fin_pit + fin/{bs,is,cf}/MRQ |
| `current_performance(ids, info_date, quarter, interval, fields, market)` | DataFrame | 业绩快报 | ✅ cn_cs_performance |
| `performance_forecast(ids, info_date, end_date, fields, market)` | DataFrame | 业绩预告 | ✅ cn_cs_forecast |

**财务字段后缀**: `_mrq`(单季) / `_lyr`(年报) / `_ttm`(滚动12月) / `_lf`(最新)；`_0/_1/_2` 回溯期数

### 因子数据

| 函数 | 返回 | 说明 | 覆盖 |
|------|------|------|------|
| `get_factor(ids, factor, start, end, universe, expect_df, market)` | DataFrame | 因子值。支持 cn/hk | ✅ valuation/profitability/technical/financial |
| `get_all_factor_names()` | list | 全部可用因子名 | ⏭ 工具函数 |

**因子分类**:
- **估值**: pe_ratio_lyr/ttm, pb_ratio_lyr/ttm, ps_ratio_lyr/ttm, pcf_ratio_lyr/ttm, dividend_yield_ttm, peg_ratio_lyr, market_cap, a_share_market_val
- **经营**: diluted_earnings_per_share, return_on_equity, return_on_asset, net_profit_margin, gross_profit_margin, ebit, ebitda
- **现金流**: operating_cash_flow_per_share, fcff, fcfe, ocf_to_debt
- **偿债**: debt_to_asset_ratio, current_ratio, quick_ratio, debt_to_equity_ratio
- **成长**: inc_revenue, operating_profit_growth_ratio, net_profit_growth_ratio, net_asset_growth_ratio
- **技术**: MA(3-250), EMA, MACD_DIFF/DEA/HIST, KDJ_K/D/J, RSI6/10, BOLL/UP/DOWN, CCI, ROC, ATR
- **换手**: VOL3-VOL250, DAVOL5/10/20

### 股本/分红/停牌

| 函数 | 返回 | 说明 | 覆盖 |
|------|------|------|------|
| `get_shares(ids, start, end, fields, market, expect_df)` | DataFrame | 股本(总/流通/自由流通) | ✅ cn_cs_shares_1d |
| `get_dividend(ids, start, end, expect_df, market)` | DataFrame | 分红 | ✅ cn_cs_dividend |
| `get_split(id, start)` | DataFrame | 送转 | ✅ cn_cs_split |
| `get_ex_factor(ids, start, end, market)` | DataFrame | 复权因子: ex_date, ex_factor, ex_cum_factor | ✅ cn_cs_adj_factor |
| `is_suspended(ids, start, end, market)` | DataFrame | 停牌状态(bool) | ✅ cn_cs_suspended_1d |
| `is_st_stock(id, count)` | bool/list | ST/*ST 状态 | ✅ cn_cs_st |
| `get_turnover_rate(ids, start, end, fields, expect_df, market)` | DataFrame | 换手率: today/week/month/year | ✅ cn_cs_turnover_1d |

### 行业分类

| 函数 | 返回 | 说明 | 覆盖 |
|------|------|------|------|
| `get_instrument_industry(ids, source, level, date, market)` | DataFrame | 行业归属。source: citics/citics_2019/sws_2021/gildata。level: 0(全)/1/2/3 | ⛔ 当前快照不入库 |
| `get_industry(industry, source, date, market)` | list | 行业成分股 | ⏭ 反向查询 |

### 指数成分

| 函数 | 返回 | 说明 | 覆盖 |
|------|------|------|------|
| `index_components(id, date, start, end, market, return_create_tm)` | list/dict | 成分股列表；`cn_indx_component` 使用 `start_date/end_date + return_create_tm=True` 后本地压缩为事件快照，并写区间末日 watermark | ✅ cn_indx_component |
| `index_weights(id, date, start, end)` | Series | 成分权重 | 未接入（已从管线删除） |

### 融资融券/陆股通

| 函数 | 返回 | 说明 | 覆盖 |
|------|------|------|------|
| `get_securities_margin(ids, start, end, fields, expect_df)` | DataFrame | 融资融券 | ✅ cn_cs_margin_1d |
| `get_stock_connect(ids, start, end, fields, expect_df)` | DataFrame | 沪深港通持股 | ✅ cn_cs_connect_1d |

---

## 期货模块 (futures-mod)

| 函数 | 返回 | 说明 | 覆盖 |
|------|------|------|------|
| `futures.get_dominant(underlying, start, end, rule, rank, market)` | Series | 主力合约。rule: 0-3; rank: 1(主力)/2(次主力) | ✅ cn_fut_dominant |
| `futures.get_contracts(underlying, date, market)` | list | 可交易合约 | ❓ 待评估 |
| `futures.get_dominant_price(underlyings, start, end, frequency, fields, adjust_type, adjust_method, rule, rank)` | DataFrame | 主力连续行情 | ✅ cn_fut_dominant_quote_1d |
| `futures.get_ex_factor(underlyings, start, end, adjust_method, rule, rank, market)` | DataFrame | 主力切换复权因子 | ✅ cn_fut_ex_factor |
| `futures.get_contract_multiplier(underlyings, start, end, market)` | DataFrame | 合约乘数 | ✅ cn_fut_multiplier |
| `futures.get_exchange_daily(ids, start, end, fields, market)` | DataFrame | 交易所日行情(含结算价) | ✅ cn_fut_exchange_daily |
| `futures.get_continuous_contracts(underlying, start, end, type, market)` | Series | 连续合约 | ✅ cn_fut_continuous |
| `futures.get_member_rank(obj, trading_date, rank_by)` | DataFrame | 会员排名(成交/多头/空头) | ✅ cn_fut_member_rank |
| `futures.get_warehouse_stocks(underlyings, start, end, market)` | DataFrame | 仓单/库存 | ✅ cn_fut_warehouse |
| `futures.get_basis(ids, start, end, fields, frequency, dividend_adjusted, market)` | DataFrame | 基差 | ✅ cn_fut_basis_1d |
| `futures.get_current_basis(ids, market)` | DataFrame | 实时基差 | ⏭ 实时 |
| `futures.get_trading_parameters(ids, start, end, fields, market)` | DataFrame | 保证金率/手续费/涨跌停 | ✅ cn_fut_trading_params |
| `futures.get_roll_yield(underlying, start, end, type, rule, market)` | DataFrame | 展期收益率 | ✅ cn_fut_roll_yield_1d |

---

## 期权模块 (options-mod)

| 函数 | 返回 | 说明 | 覆盖 |
|------|------|------|------|
| `options.get_contracts(underlying, option_type, maturity, strike, trading_date)` | list | 合约筛选 | ❓ 待评估 |
| `options.get_greeks(ids, start, end, fields, model, price_type, frequency, market)` | DataFrame | iv/delta/gamma/vega/theta/rho | ❌ 试用限制 |
| `options.get_contract_property(ids, start, end, fields, market)` | DataFrame | 乘数/行权价 | ✅ cn_opt_property |
| `options.get_dominant_month(underlying, start, end, rule, rank, market)` | Series | 主力月份 | ✅ cn_opt_dominant_month |
| `options.get_indicators(underlyings, maturity, start, end, fields, market)` | DataFrame | PCR/skew | ❌ 试用限制 |

---

## 基金模块 (fund-mod)

> 需额外安装: `pip install rqdatac_fund`
> 基金代码不带交易所后缀: "000001.OF"

| 函数 | 返回 | 说明 | 覆盖 |
|------|------|------|------|
| `fund.all_instruments(date, market)` | DataFrame | 全量基金 | ✅ via all_instruments(type=FUND) |
| `fund.instruments(ids, market)` | Instrument | 基金详情 | ⏭ 工具函数 |
| `fund.get_nav(ids, start, end, fields, expect_df, market)` | DataFrame | 净值 | ✅ cn_fund_nav |
| `fund.get_holdings(ids, date, market)` | DataFrame | 重仓持仓 | ✅ cn_fund_holdings |
| `fund.get_etf_components(ids, trading_date, market)` | DataFrame | ETF 申赎清单 | ✅ cn_etf_components |
| `fund.get_etf_cash_components(ids, start, end, market)` | DataFrame | ETF 现金差额 | ❌ 真缺失 |
| `fund.get_asset_allocation(ids, date, market)` | DataFrame | 资产配置 | ✅ cn_fund_asset_allocation |
| `fund.get_industry_allocation(ids, date, market)` | DataFrame | 行业配置 | ✅ cn_fund_industry_allocation |
| `fund.get_dividend(ids, market)` | DataFrame | 分红 | ✅ cn_fund_dividend |
| `fund.get_split(ids, market)` | DataFrame | 拆分 | ✅ cn_fund_split |
| `fund.get_manager(ids, expect_df, market)` | DataFrame | 经理 | ✅ cn_fund_manager |
| `fund.get_manager_info(manager_id, fields, market)` | DataFrame | 经理背景 | ❌ 真缺失 |
| `fund.get_indicators(ids, start, end, fields, rule, indicator_type, market)` | DataFrame | alpha/beta/sharpe | ❌ 真缺失 |
| `fund.get_snapshot(ids, fields, rule, indicator_type, market)` | DataFrame | 最新指标/排名 | ❌ 真缺失 |
| `fund.get_ratings(ids, date, market)` | DataFrame | 评级 | ✅ cn_fund_ratings |
| `fund.get_fee(ids, fee_type, charge_type, date, market_type, market)` | DataFrame | 费率 | ✅ cn_fund_fee |
| `fund.get_holder_structure(ids, start, end, market)` | DataFrame | 持有人结构 | ✅ cn_fund_holder_structure |
| `fund.get_financials(ids, start, end, fields, market)` | DataFrame | 基金财报 | ❌ 真缺失 |
| `fund.get_instrument_category(ids, date, category_type, source, market)` | DataFrame | 分类 | ❌ 真缺失 |
| `fund.get_bond_structure(ids, date, market)` | DataFrame | 债券持仓结构 | ❌ 真缺失 |

---

## 可转债模块 (convertible-mod)

| 函数 | 返回 | 说明 | 覆盖 |
|------|------|------|------|
| `convertible.all_instruments(date, market)` | DataFrame | 全量可转债 | ✅ via all_instruments(type=Convertible) |
| `convertible.instruments(ids, market)` | Instrument | 详情 | ⏭ 工具函数 |
| `convertible.get_indicators(ids, start, end, fields)` | DataFrame | **40+ 衍生指标** | ✅ cn_cb_indicators_1d |
| `convertible.get_conversion_price(ids, start, end, market)` | DataFrame | 转股价历史 | ✅ cn_cb_conversion_price |
| `convertible.get_conversion_info(ids, start, end, market)` | DataFrame | 转股进度 | ✅ cn_cb_conversion_info |
| `convertible.get_call_info(ids, start, end, market)` | DataFrame | 强赎事件 | ✅ cn_cb_call_info |
| `convertible.get_put_info(ids, start, end, market)` | DataFrame | 回售事件 | ✅ cn_cb_put_info |
| `convertible.get_call_announcement(ids, start, end, market)` | DataFrame | 赎回公告 | ✅ cn_cb_call_announcement |
| `convertible.get_cash_flow(ids, start, end, market)` | DataFrame | 现金流 | ✅ cn_cb_cash_flow |
| `convertible.get_close_price(ids, start, end, fields, market)` | DataFrame | 净价/全价 | ✅ cn_cb_close_price_1d |
| `convertible.get_accrued_interest_eod(ids, start, end)` | DataFrame | 应计利息 | ✅ cn_cb_accrued_interest |
| `convertible.is_suspended(ids, start, end)` | DataFrame | 停牌 | ✅ cn_cb_suspended |
| `convertible.get_credit_rating(ids, start, end, institutions, market)` | DataFrame | 信用评级 | ✅ cn_cb_credit_rating |
| `convertible.get_std_discount(ids, start, end, market)` | DataFrame | 标准券折算率 | ✅ cn_cb_std_discount |

---

## 风险因子模块 (risk-factors-mod)

> 模型版本: v1(CNE5, 11因子), v2(CNLT, 15因子), v2trd(CNTR, 19因子), HKv1(港股)

| 函数 | 返回 | 说明 | 覆盖 |
|------|------|------|------|
| `get_factor_exposure(ids, start, end, factors, industry_mapping, model, market)` | DataFrame | 因子暴露 | ✅ cn_risk_factor_exposure_1d (试用0行) |
| `get_descriptor_exposure(ids, start, end, descriptors, model, industry_mapping, market)` | DataFrame | 描述子暴露 | ✅ cn_risk_descriptor_1d (试用0行) |
| `get_stock_beta(ids, start, end, benchmark, model, industry_mapping, market)` | DataFrame | 个股 Beta | ✅ cn_risk_stock_beta_1d (试用0行) |
| `get_factor_return(start, end, factors, universe, method, industry_mapping, model, market)` | DataFrame | 因子收益 | ✅ cn_risk_factor_return_1d (试用0行) |
| `get_specific_return(ids, start, end, model, industry_mapping)` | DataFrame | 特异性收益 | ✅ cn_risk_specific_return_1d (试用0行) |
| `get_factor_covariance(date, horizon, model, industry_mapping)` | DataFrame | 协方差矩阵 | ✅ cn_risk_factor_covariance (试用0行) |
| `get_specific_risk(ids, start, end, horizon, model, industry_mapping)` | DataFrame | 特异性风险 | ✅ cn_risk_specific_risk_1d (试用0行) |

**v1 因子**: Liquidity, Leverage, Earnings_Yield, Growth, Momentum, Size, Beta, Residual_Volatility
**v2 新增**: Earning_Variability, Earnings_Quality, Profitability, Investment_Quality, Long_Term_Reversal, Dividend_Yield
**v2trd 新增**: Sentiment, Short_term_Reversal, Seasonality, Industry_Momentum

---

## 一致预期模块 (alternative-data)

| 函数 | 返回 | 说明 | 覆盖 |
|------|------|------|------|
| `consensus.get_comp_indicators(ids, start, end, fields, report_range, market)` | DataFrame | 综合预期(50+字段) | ✅ cn_cs_consensus_comp |
| `consensus.get_indicator(ids, fiscal_year, fields, start, end, date_rule, market)` | DataFrame | 盈利预测(67列) | ✅ cn_cs_consensus_indicator |
| `consensus.get_price(ids, start, end, fields, adjust_type, market)` | DataFrame | 目标价 | ✅ cn_cs_consensus_price |
| `consensus.get_industry_rating(industries, start, end, market)` | DataFrame | 行业评级 | ✅ custom handler (试用0行) |
| `consensus.get_security_change(ids, start, end, stat_periods)` | DataFrame | 评级调整 | ✅ cn_cs_consensus_change |
| `consensus.get_expect_appr_exceed(ids, start, end, ...)` | DataFrame | 超预期评估 | ✅ cn_cs_consensus_exceed (试用0行) |
| `consensus.get_expect_prob(ids, expect_prob, start, end)` | DataFrame | 超/不及预期概率 | ✅ cn_cs_consensus_prob (试用0行) |
| `consensus.get_factor(ids, factors, start, end)` | DataFrame | 一致预期因子 | ✅ cn_cs_consensus_factor (试用0行) |
| `consensus.get_analyst_momentum(ids, fiscal_year, ...)` | DataFrame | 分析师动量(53列) | ✅ custom handler (试用0行) |

---

## 宏观经济模块 (macro-economy)

| 函数 | 返回 | 说明 | 覆盖 |
|------|------|------|------|
| `econ.get_reserve_ratio(reserve_type, start, end, date_type, market)` | DataFrame | 准备金率 | ✅ cn_macro_reserve_ratio |
| `econ.get_money_supply(start, end, market)` | DataFrame | M0/M1/M2 | ✅ cn_macro_money_supply |
| `econ.get_factors(factors, start, end, market)` | DataFrame | 宏观因子(CPI/PPI等) | ✅ cn_macro_factors (试用0行) |

---

## 新闻/ESG (需扩展包)

新闻扩展按米筐官方方式安装：`pip install "rqdatac[news]"`，并在
`rqdatac.init()` 前先 `import rqdatac_news`。官方口径为 2017 年起至今，
正式数据日内每半小时更新；起止日期都不传时默认返回最近 1 个月。

| 函数 | 返回 | 说明 | 覆盖 |
|------|------|------|------|
| `news.get_stock_news(ids, start, end, fields)` | DataFrame | 个股新闻、新闻级/公司级情绪与三分类权重 | ✅ cn_cs_news_sentiment（月分区；需 rqdatac_news） |
| `esg.get_rating(ids, start, end, level, type)` | DataFrame | ESG 评级(AAA~C)。需 rqdatac_esg | 📦 需扩展包 |

### `news.get_stock_news` 返回字段

| 字段 | 官方类型 | 完整语义 |
|------|----------|----------|
| `datetime` | pandas.Timestamp | 新闻时间戳；AQH 用作 `ann_date` / 可见时点 |
| `order_book_id` | str | 股票代码；raw 标准化为 `secu_code`（SH/SZ 后缀） |
| `news_id` | int(11) | 新闻 Id |
| `title` | varchar(2000) | 新闻标题 |
| `original_time` | pandas.Timestamp | 新闻发布时间；AQH 用作 `biz_date` |
| `url` | varchar(2000) | 新闻 Url |
| `source` | varchar(200) | 新闻源 |
| `news_emotion_indicator` | tinyint(2) | 新闻舆情指标，其中 -1 代表负向、0 代表中性、1 代表正向 |
| `news_neutral_weight` | double | 新闻舆情中性指标权重 |
| `news_positive_weight` | double | 新闻舆情正向指标权重 |
| `news_negative_weight` | double | 新闻舆情负向指标权重 |
| `company_relevance` | float | 公司标签的相关度 |
| `company_emotion_indicator` | Integer | 公司舆情指标，其中 -1 代表负向、0 代表中性、1 代表正向 |
| `company_neutral_weight` | float | 公司舆情中性指标权重 |
| `company_positive_weight` | float | 公司舆情正向指标权重 |
| `company_negative_weight` | float | 公司舆情负向指标权重 |

AQH 额外落 `capture_ts/source_api/query_start/query_end/pit_valid` 五个审计字段。
`pit_valid=False` 表示 `datetime < original_time`，raw 保留原始记录，但任何检索
索引和 MCP 消费层必须隔离。`cn_cs_news_sentiment` 从 2024-07-01 接续
Smartag 实际覆盖至 2024-06-30 的历史段；按 `{year}-{month}.parquet` 原子替换完整月，
历史封闭月默认跳过，当前开放月每次从月初重拉。

---

## 通用参数速查

| 参数 | 常见值 | 说明 |
|------|--------|------|
| `market` | 'cn' / 'hk' | 中国大陆 / 港股 |
| `frequency` | '1m'/'5m'/'15m'/'60m'/'1d'/'1w'/'tick' | 数据频率 |
| `adjust_type` | 'none'/'pre'/'post'/'pre_volume'/'post_volume' | 复权方式 |
| `expect_df` | True / False | 返回 DataFrame |
| `source` (行业) | 'citics'/'citics_2019'/'sws_2021'/'gildata' | 行业分类标准 |
| `model` (风险) | 'v1'/'v2'/'v2trd'/'HKv1' | BARRA 模型版本 |

## 日期格式

所有日期参数接受: `int`(20150101), `str`("2015-01-01"), `datetime.date`, `datetime.datetime`, `pandas.Timestamp`

## 账号与配额

```python
rqdatac.init()                    # 初始化连接
rqdatac.info()                    # 版本和账号信息
rqdatac.user.get_quota()          # 配额: bytes_limit, bytes_used, remaining_days, license_type
```
