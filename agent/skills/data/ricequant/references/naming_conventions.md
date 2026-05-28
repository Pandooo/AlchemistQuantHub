# 米筐 RQData 命名约定

## 合约编码映射

### 米筐 → 项目标准

| 米筐格式 | 项目格式 | 说明 |
|----------|----------|------|
| `000001.XSHE` | `000001.SZ` | 深交所 |
| `600000.XSHG` | `600000.SH` | 上交所 |
| `IF2401` | `IF2401` | 期货不变 |
| `000001.OF` | `000001.OF` | 场外基金不变 |

### 交易所后缀

| 米筐 | 项目 | 说明 |
|------|------|------|
| `.XSHG` | `.SH` | Shanghai Stock Exchange |
| `.XSHE` | `.SZ` | Shenzhen Stock Exchange |
| `.OF` | `.OF` | Off-exchange Fund |

转换函数 (按场景选):

| 场景 | 入口 | 说明 |
|------|------|------|
| 项目核心 / 回测 / 策略 / quant_core | `quant_core.data.rqalpha_bridge.to_obid` / `to_std_code` / `to_obids` | **正式 API**, 优先调 `rqdatac.id_convert` (官方 SDK), 未 init 时降级本地规则; 覆盖股票 / 指数 / 北交所 / 期货 / 场外基金 |
| ricequant skill 内部 (取数管线 normalize secucode 列) | `rq_fetcher.normalize_code()` / `rq_fetcher.to_rq_code()` | skill 局部纯字符串实现, 仅覆盖 .SH/.SZ ↔ .XSHG/.XSHE; 落地 raw 数据时用 |

> RQAlphaPlusRunner 已在 `run()` 入口自动调 `to_obid` 标准化 `universe / benchmark / init_positions`, 策略代码无需手动转换。

---

## 数据集命名规则

遵循项目统一命名: `{region}_{category}_{asset}_{type}_{freq}`

### 区域 (region)

| 代码 | 说明 |
|------|------|
| `cn` | 中国大陆 |
| `hk` | 香港 |

### 类别 (category)

| 代码 | 说明 |
|------|------|
| `eq` | 权益 (Equity) |
| `fi` | 固收 (Fixed Income) |
| `fut` | 期货 (Futures) |
| `opt` | 期权 (Options) |
| `fund` | 基金 (Fund) |
| `cb` | 可转债 (Convertible Bond) |
| `macro` | 宏观 |

### 资产 (asset)

| 代码 | 说明  |
|------|-----|
| `stock` | 个股  |
| `index` | 指数  |
| `etf` | ETF |

### 数据类型 (type)

| 代码 | 说明 | 对应 API |
|------|------|----------|
| `quote` | 行情 OHLCV | `get_price` |
| `factor` | 因子值 | `get_factor` |
| `fin_pit` | PIT 财务 | `get_pit_financials_ex` |
| `weight` | 成分权重 | `index_weights` |
| `component` | 成分列表 | `index_components` |
| `shares` | 股本 | `get_shares` |
| `dividend` | 分红 | `get_dividend` |
| `adj_factor` | 复权因子 | `get_ex_factor` |
| `suspended` | 停牌 | `is_suspended` |
| `st` | ST 状态 | `is_st_stock` |
| `turnover` | 换手率 | `get_turnover_rate` |
| `industry` | 行业分类 | `get_instrument_industry` |
| `margin` | 融资融券 | `get_securities_margin` |
| `connect` | 陆股通 | `get_stock_connect` |
| `nav` | 基金净值 | `fund.get_nav` |
| `holdings` | 重仓持仓 | `fund.get_holdings` |
| `risk_exposure` | BARRA 暴露 | `get_factor_exposure` |
| `risk_return` | 因子收益 | `get_factor_return` |
| `risk_cov` | 协方差矩阵 | `get_factor_covariance` |
| `dominant` | 主力合约 | `futures.get_dominant` |
| `basis` | 基差 | `futures.get_basis` |
| `greeks` | 期权 Greeks | `options.get_greeks` |
| `consensus` | 一致预期 | `consensus.get_comp_indicators` |
| `indicators` | 衍生指标 | `convertible.get_indicators` |
| `calendar` | 交易日历 | `get_trading_dates` |

### 频率 (freq)

| 代码 | 说明 |
|------|------|
| `1d` | 日线 |
| `1w` | 周线 |
| `1m` | 分钟线 |
| `5m` | 5 分钟 |
| `tick` | Tick |
| _(空)_ | 非时序快照 |

### 完整示例

| 数据集名称 | 内容 | 源 API |
|-----------|------|--------|
| `cn_eq_stock_quote_1d` | A股日线行情 | `get_price(frequency='1d')` |
| `cn_eq_stock_quote_1m` | A股分钟线 | `get_price(frequency='1m')` |
| `cn_eq_stock_factor_1d` | A股因子(日) | `get_factor()` |
| `cn_eq_stock_fin_pit` | A股 PIT 财务 | `get_pit_financials_ex()` |
| `cn_eq_stock_shares_1d` | A股股本(日) | `get_shares()` |
| `cn_eq_stock_dividend` | A股分红 | `get_dividend()` |
| `cn_eq_stock_adj_factor` | A股复权因子 | `get_ex_factor()` |
| `cn_eq_stock_turnover_1d` | A股换手率(日) | `get_turnover_rate()` |
| `cn_eq_stock_industry` | A股行业分类 | `get_instrument_industry()` |
| `cn_eq_stock_margin_1d` | A股融资融券(日) | `get_securities_margin()` |
| `cn_eq_stock_connect_1d` | A股陆股通(日) | `get_stock_connect()` |
| `cn_eq_index_quote_1d` | 指数日线 | `get_price(type='INDX')` |
| `cn_eq_index_weight` | 指数成分权重 | `index_weights()` |
| `cn_eq_stock_risk_exposure_1d` | BARRA 因子暴露 | `get_factor_exposure()` |
| `cn_fund_nav` | 基金净值 | `fund.get_nav()` |
| `cn_fund_holdings` | 基金重仓 | `fund.get_holdings()` |
| `cn_fut_dominant_quote_1d` | 期货主力日线 | `futures.get_dominant_price()` |
| `cn_fut_basis_1d` | 期货基差(日) | `futures.get_basis()` |
| `cn_opt_greeks_1d` | 期权Greeks(日) | `options.get_greeks()` |
| `cn_cb_indicators_1d` | 可转债衍生指标 | `convertible.get_indicators()` |
| `cn_eq_stock_consensus` | 一致预期 | `consensus.get_comp_indicators()` |
| `cn_macro_yield_curve` | 国债收益率曲线 | `get_yield_curve()` |
| `cn_macro_shibor` | Shibor 利率 | `get_interbank_offered_rate()` |
| `trading_calendar` | 全市场交易日历 (`market=cn/hk`) | `get_trading_dates()` |

---

## 字段标准化

### 通用映射

| 米筐字段 | 项目标准字段 | 说明 |
|----------|-------------|------|
| `order_book_id` | `secu_code` | 合约代码 |
| `trading_date` | `trading_date` | 交易日 (保持) |
| `date` | `date` | 日期 (保持) |
| `total_turnover` | `amount` | 成交额 |
| `volume` | `volume` | 成交量 (保持) |
| `num_trades` | `num_trades` | 成交笔数 (保持) |

### 行情字段

| 米筐字段 | 保持原名 | 说明 |
|----------|----------|------|
| `open` | ✅ | 开盘价 |
| `close` | ✅ | 收盘价 |
| `high` | ✅ | 最高价 |
| `low` | ✅ | 最低价 |
| `prev_close` | ✅ | 前收盘价 |
| `limit_up` | ✅ | 涨停价 |
| `limit_down` | ✅ | 跌停价 |

---

## 与 gild 数据集的对应关系

| 米筐数据集 | gild 对应 | 备注 |
|-----------|-----------|------|
| `cn_eq_stock_quote_1d` | `cn_eq_stock_quote_1d` | 字段基本对齐 |
| `cn_eq_stock_fin_pit` | `cn_eq_stock_income` + `cn_eq_stock_balance` + `cn_eq_stock_cashflow` | 米筐合并为一个 PIT API |
| `cn_eq_index_weight` | `cn_eq_index_weight` | 相同 |
| `cn_eq_stock_industry` | `cn_eq_stock_industry_sws` | 行业标准需对齐 |
| `cn_fund_nav` | `cn_fund_nav` | 相同 |
| `cn_eq_stock_adj_factor` | `cn_eq_stock_adj_factor` | 相同 |
