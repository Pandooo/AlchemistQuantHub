# 米筐 RQData 数据拉取计划

## 总体策略

按资产类型分阶段拉取米筐全品类金融数据，优先级遵循平台策略研究的使用频率排序。

### 核心原则

1. **先 instrument 后数据** — 每个资产类型先拉取合约基础信息，再拉取时序数据
2. **按年正序拉取** — 每个数据集从最早可用年份开始，逐年往后拉取
3. **一取一落** — 每批数据取到即写盘，不在内存中累积
4. **98% 配额硬停** — 每日配额消耗达停止阈值时自动暂停，记录断点位置
5. **先建目录后拉数据** — 每个数据集拉取前先创建文件夹和 README
6. **断点续传** — 进度记录到 `.quota/fetch_progress.json`，次日自动从断点继续

### 配额管理

- 每日配额: acct0 主账号 20 GiB/天，备用账号默认 1 GiB/天
- 停止阈值: 98%（主账号约 19.6 GiB）
- 预警阈值: 70%（主账号约 14 GiB）
- 进度日志: `.cache/ricequant/.quota/fetch_progress.json`

---

## Phase 0: Instrument 基础信息

按米筐 `all_instruments(type=...)` 的 type 类型分类落地，每种类型一个独立目录。

| type | 目录名 | 说明 | API |
|------|--------|------|-----|
| CS | `cn_cs_instrument/` | 普通股票 (A股) | `all_instruments(type='CS')` |
| ETF | `cn_etf_instrument/` | 交易所交易基金 | `all_instruments(type='ETF')` |
| LOF | `cn_lof_instrument/` | 上市型开放式基金 | `all_instruments(type='LOF')` |
| INDX | `cn_indx_instrument/` | 指数 | `all_instruments(type='INDX')` |
| Future | `cn_fut_instrument/` | 期货 (股指/国债/商品) | `all_instruments(type='Future')` |
| Spot | `cn_spot_instrument/` | 现货 (上金所) | `all_instruments(type='Spot')` |
| Option | `cn_opt_instrument/` | 期权 | `all_instruments(type='Option')` |
| Convertible | `cn_cb_instrument/` | 可转债 | `all_instruments(type='Convertible')` |
| Repo | `cn_repo_instrument/` | 回购 | `all_instruments(type='Repo')` |
| REITs | `cn_reits_instrument/` | 不动产投资信托 | `all_instruments(type='REITs')` |
| FUND | `cn_fund_instrument/` | 场外基金 | `all_instruments(type='FUND')` |
| Calendar | [[raw/ricequant/trading_calendar/README|trading_calendar/]] | 全市场交易日历 (`market=cn/hk`) | `get_trading_dates()` |

### 已有数据迁移

| 原位置 | 新位置 | 操作 |
|--------|--------|------|
| `cn_eq_stock_instrument/snapshot.parquet` | `cn_cs_instrument/snapshot.parquet` | 移动 |
| `cn_eq_stock_instrument/etf_snapshot.parquet` | `cn_etf_instrument/snapshot.parquet` | 移动 |
| `cn_eq_stock_instrument/index_snapshot.parquet` | `cn_indx_instrument/snapshot.parquet` | 移动 |

---

## Phase 1: A股 (官方文档: stock-mod)

按官方文档侧边栏子菜单顺序拉取：

| 序号 | 子菜单 | 数据集名称 | API | 频率 | 已有 |
|------|--------|-----------|-----|------|------|
| 1.1 | 股票行情数据 | `cn_cs_quote_1d` | `get_price(type='CS', freq='1d')` | 日 | 2024-2026 (待扩展) |
| 1.2 | 复权因子 | `cn_cs_adj_factor` | `get_ex_factor()` | 日 | 无 |
| 1.3 | 财务数据-季度财务 | `cn_cs_fin_pit` | `get_pit_financials_ex()` | 季 | 无 |
| 1.4 | 财务数据-财务快报 | `cn_cs_performance` | `current_performance()` | 事件 | 无 |
| 1.5 | 财务数据-业绩预告 | `cn_cs_forecast` | `performance_forecast()` | 事件 | 无 |
| 1.6 | 因子数据-估值 | `cn_cs_factor_valuation_1d` | `get_factor()` | 日 | 2024-2026 (待扩展) |
| 1.7 | 因子数据-经营 | `cn_cs_factor_profitability_1d` | `get_factor()` | 日 | 无 |
| 1.8 | 因子数据-技术 | `cn_cs_factor_technical_1d` | `get_factor()` | 日 | 无 |
| 1.9 | 股本数据 | `cn_cs_shares_1d` | `get_shares()` | 日 | 无 |
| 1.10 | 分红数据 | `cn_cs_dividend` | `get_dividend()` | 事件 | 无 |
| 1.11 | 停牌状态 | `cn_cs_suspended_1d` | `is_suspended()` | 日 | 无 |
| 1.12 | ST 状态 | `cn_cs_st` | `is_st_stock()` | 快照 | 无 |
| 1.13 | 换手率 | `cn_cs_turnover_1d` | `get_turnover_rate()` | 日 | 无 |
| 1.15 | 指数成分 | `cn_indx_component` | `index_components()` | 日 | 无 |
| 1.16 | 指数权重 | `cn_indx_weight` | `index_weights()` | 月 | 2024-2026 3指数 |
| 1.17 | 融资融券 | `cn_cs_margin_1d` | `get_securities_margin()` | 日 | 无 |
| 1.18 | 陆股通 | `cn_cs_connect_1d` | `get_stock_connect()` | 日 | 无 |

## Phase 2: 指数 (官方文档: 指数、场内基金)

| 序号 | 子菜单 | 数据集名称 | API | 频率 |
|------|--------|-----------|-----|------|
| 2.1 | 指数行情 | `cn_indx_quote_1d` | `get_price(type='INDX', freq='1d')` | 日 |
| 2.2 | 指数成分权重 | `cn_indx_weight` | `index_weights()` | 月 |

## Phase 3: 基金 (官方文档: fund-mod)

| 序号 | 子菜单 | 数据集名称 | API | 频率 |
|------|--------|-----------|-----|------|
| 3.1 | 基金净值 | `cn_fund_nav` | `fund.get_nav()` | 日 |
| 3.2 | 基金持仓 | `cn_fund_holdings` | `fund.get_holdings()` | 季 |
| 3.3 | ETF 申赎清单 | `cn_etf_components` | `fund.get_etf_components()` | 日 |
| 3.4 | 资产配置 | `cn_fund_asset_allocation` | `fund.get_asset_allocation()` | 季 |
| 3.5 | 行业配置 | `cn_fund_industry_allocation` | `fund.get_industry_allocation()` | 季 |
| 3.6 | 分红 | `cn_fund_dividend` | `fund.get_dividend()` | 事件 |
| 3.7 | 拆分 | `cn_fund_split` | `fund.get_split()` | 事件 |
| 3.8 | 经理信息 | `cn_fund_manager` | `fund.get_manager()` | 快照 |
| 3.9 | 评级 | `cn_fund_ratings` | `fund.get_ratings()` | 快照 |
| 3.10 | 持有人结构 | `cn_fund_holder_structure` | `fund.get_holder_structure()` | 季 |
| 3.11 | 费率 | `cn_fund_fee` | `fund.get_fee()` | 快照 |

## Phase 4: 可转债 (官方文档: convertible-mod)

| 序号 | 子菜单 | 数据集名称 | API | 频率 |
|------|--------|-----------|-----|------|
| 4.1 | 可转债行情 | `cn_cb_quote_1d` | `get_price(type='Convertible')` | 日 |
| 4.2 | 衍生指标 | `cn_cb_indicators_1d` | `convertible.get_indicators()` | 日 |
| 4.3 | 转股价历史 | `cn_cb_conversion_price` | `convertible.get_conversion_price()` | 事件 |
| 4.4 | 转股进度 | `cn_cb_conversion_info` | `convertible.get_conversion_info()` | 季 |
| 4.5 | 强赎事件 | `cn_cb_call_info` | `convertible.get_call_info()` | 事件 |
| 4.6 | 回售事件 | `cn_cb_put_info` | `convertible.get_put_info()` | 事件 |
| 4.7 | 信用评级 | `cn_cb_credit_rating` | `convertible.get_credit_rating()` | 事件 |
| 4.8 | 净价全价 | `cn_cb_close_price_1d` | `convertible.get_close_price()` | 日 |

## Phase 5: 商品/期货 (官方文档: futures-mod)

| 序号 | 子菜单 | 数据集名称 | API | 频率 |
|------|--------|-----------|-----|------|
| 5.1 | 主力合约映射 | `cn_fut_dominant` | `futures.get_dominant()` | 日 |
| 5.2 | 主力连续行情 | `cn_fut_dominant_quote_1d` | `futures.get_dominant_price()` | 日 |
| 5.3 | 交易所日行情 | `cn_fut_exchange_daily` | `futures.get_exchange_daily()` | 日 |
| 5.4 | 复权因子 | `cn_fut_ex_factor` | `futures.get_ex_factor()` | 日 |
| 5.5 | 基差 | `cn_fut_basis_1d` | `futures.get_basis()` | 日 |
| 5.6 | 展期收益率 | `cn_fut_roll_yield_1d` | `futures.get_roll_yield()` | 日 |
| 5.7 | 仓单/库存 | `cn_fut_warehouse` | `futures.get_warehouse_stocks()` | 日 |
| 5.8 | 会员排名 | `cn_fut_member_rank` | `futures.get_member_rank()` | 日 |
| 5.9 | 交易参数 | `cn_fut_trading_params` | `futures.get_trading_parameters()` | 日 |
| 5.10 | 合约乘数 | `cn_fut_multiplier` | `futures.get_contract_multiplier()` | 事件 |

## Phase 6: 期权 (官方文档: options-mod)

| 序号 | 子菜单 | 数据集名称 | API | 频率 |
|------|--------|-----------|-----|------|
| 6.1 | 期权行情 | `cn_opt_quote_1d` | `get_price(type='Option')` | 日 |
| 6.2 | Greeks | `cn_opt_greeks_1d` | `options.get_greeks()` | 日 |
| 6.3 | 合约属性 | `cn_opt_property` | `options.get_contract_property()` | 日 |
| 6.4 | 主力月份 | `cn_opt_dominant_month` | `options.get_dominant_month()` | 日 |
| 6.5 | 衍生指标 | `cn_opt_indicators_1d` | `options.get_indicators()` | 日 |

## Phase 7: 现货

| 序号 | 子菜单 | 数据集名称 | API | 频率 |
|------|--------|-----------|-----|------|
| 7.1 | 现货行情 | `cn_spot_quote_1d` | `get_price(type='Spot')` | 日 |

## Phase 8: 风险因子 (官方文档: risk-factors-mod)

| 序号 | 子菜单 | 数据集名称 | API | 频率 |
|------|--------|-----------|-----|------|
| 8.1 | 因子暴露 | `cn_risk_factor_exposure_1d` | `get_factor_exposure()` | 日 |
| 8.2 | 因子收益 | `cn_risk_factor_return_1d` | `get_factor_return()` | 日 |
| 8.3 | 特异性收益 | `cn_risk_specific_return_1d` | `get_specific_return()` | 日 |
| 8.4 | 协方差矩阵 | `cn_risk_factor_covariance` | `get_factor_covariance()` | 日 |
| 8.5 | 特异性风险 | `cn_risk_specific_risk_1d` | `get_specific_risk()` | 日 |
| 8.6 | 个股 Beta | `cn_risk_stock_beta_1d` | `get_stock_beta()` | 日 |

## Phase 9: 货币市场

| 序号 | 子菜单 | 数据集名称 | API | 频率 | 已有 |
|------|--------|-----------|-----|------|------|
| 9.1 | 国债收益率曲线 | `cn_macro_yield_curve` | `get_yield_curve()` | 日 | 2002-2026 ✅ |
| 9.2 | Shibor 利率 | `cn_macro_shibor` | `get_interbank_offered_rate()` | 日 | 2006-2026 ✅ |

## Phase 10: 宏观经济 (官方文档: macro-economy)

| 序号 | 子菜单 | 数据集名称 | API | 频率 |
|------|--------|-----------|-----|------|
| 10.1 | 存款准备金率 | `cn_macro_reserve_ratio` | `econ.get_reserve_ratio()` | 事件 |
| 10.2 | 货币供应量 | `cn_macro_money_supply` | `econ.get_money_supply()` | 月 |
| 10.3 | 宏观因子 | `cn_macro_factors` | `econ.get_factors()` | 月 |

## Phase 11: 港股

> 试用账号不可用，跳过。待正式账号后启用。

---

## 已有数据集迁移映射

| 原目录/文件 | 新目录 | 动作 |
|------------|--------|------|
| `cn_eq_stock_instrument/` | 拆分到 `cn_cs_/cn_etf_/cn_indx_instrument/` | 迁移 |
| `cn_eq_stock_quote_1d/` | `cn_cs_quote_1d/` | 重命名 |
| `cn_eq_stock_factor_valuation_1d/` | `cn_cs_factor_valuation_1d/` | 重命名 |
| `cn_eq_index_weight/` | `cn_indx_weight/` | 重命名 |
| `cn_macro_yield_curve/` | 保持不变 | — |
| `cn_macro_shibor/` | 保持不变 | — |
| [[raw/ricequant/cn_trading_calendar/README|cn_trading_calendar/]] | [[raw/ricequant/trading_calendar/README|trading_calendar/]] | 重建为全市场日历 (market + trading_date), 配额恢复后落盘替换 |

---

## 配额消耗预估

基于 2026-04-29 实际消耗数据的经验公式:

| 数据类型 | 每标的每年预估 | 全市场(5000只)一年 |
|----------|---------------|-------------------|
| 日线行情 (get_price) | ~16 KB | ~80 MB |
| 估值因子 (get_factor, 6因子) | ~19 KB | ~95 MB |
| 财务数据 (get_pit_financials_ex) | ~8 KB | ~40 MB |
| 指数行情 (get_price, INDX) | ~2 KB/指数 | ~15 MB (7800指数) |

按主账号 20 GiB/天配额:
- A股日线行情扩展 10 年: ~800 MB (< 1 天)
- A股估值因子扩展 10 年: ~950 MB (< 1 天)
- 指数行情 10 年: ~150 MB (< 1 天)
- 期货/期权/可转债: 标的少，单日可完成多年

---

## 拉取执行规范

### 每日拉取流程

1. 检查 `fetch_progress.json` 确认断点位置
2. 运行 `rq_quota.py status` 确认配额重置
3. 从断点继续当前 Phase 的下一个数据集
4. 每个数据集完成后更新 `fetch_progress.json`
5. 配额达停止阈值时自动暂停，记录断点

### 单数据集拉取流程

1. 创建目录 `.cache/ricequant/{dataset}/`
2. 编写 `README.md` (基于官方文档)
3. 按年正序拉取: 2005 → 2006 → ... → 2026
4. 每年拉取完成后记录 token 消耗
5. 更新 `FIELD_INDEX.md`
