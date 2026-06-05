---
matrix_schema:
  form: INDEX
  raw_structure: source_index
  matrix_conversion: not_direct_dataset
  conversion_note: 源级/总览 README 仅用于导航和字段索引；ann/biz 角色以 leaf raw dataset README 为准。
---

# 米筐 RQData 数据缓存

> 导航: [[MOC|← 数据总览]] · [[raw/ricequant/FIELD_INDEX|字段索引]]

数据源: [RQData Python API](https://www.ricequant.com/doc/rqdata/python/) (`rqdatac` 3.5.x)
认证: `config/settings.yaml` → `ricequant.license_key` (5 账号接力)
Skill: `/auto-data:ricequant`

## 账号状态

- 类型: 主账号已扩容 + 备用账号接力
- 每日流量: acct0 主账号 20 GiB/天，备用账号默认 1 GiB/天；本地配额管理按账号级限额追踪
- 到期: 以米筐后台当前授权为准，本地不再按旧试用到期日判断

## 数据集总览

**94 个数据集, 78 有数据, 总计 ~25.9 GB**

### Phase 0: Instrument 基础信息 (快照型) ✅

| 数据集 | 内容 | API |
|--------|------|-----|
| cn_cs_instrument | A股合约 (5,546) | `all_instruments(type='CS')` |
| cn_etf_instrument | ETF 合约 (1,682) | `all_instruments(type='ETF')` |
| cn_indx_instrument | 指数合约 (7,835) | `all_instruments(type='INDX')` |
| cn_fut_instrument | 期货合约 (10,963) | `all_instruments(type='Future')` |
| cn_opt_instrument | 期权合约 (208,366) | `all_instruments(type='Option')` |
| cn_cb_instrument | 可转债合约 (1,139) | `all_instruments(type='Convertible')` |
| cn_lof_instrument | LOF 合约 (533) | `all_instruments(type='LOF')` |
| cn_fund_instrument | 场内基金 (2,744) | `all_instruments(type='FUND')` |
| cn_spot_instrument | 现货合约 (19) | `all_instruments(type='Spot')` |
| cn_repo_instrument | 回购合约 (20) | `all_instruments(type='Repo')` |
| cn_reits_instrument | REITs (82) | `all_instruments(type='REITs')` |
| trading_calendar | 全市场交易日历 (`market=cn/hk`) | `get_trading_dates()` |

> 交易日历已从旧 [[raw/ricequant/cn_trading_calendar/README|cn_trading_calendar]] 切换为 [[raw/ricequant/trading_calendar/README|trading_calendar]], 新表以 `(market, trading_date)` 为主键；2026-05-29 已重建 `calendar.parquet` (17,929 行) 并通过 verify。

### Phase 1: A股核心 ✅

| 数据集 | 内容 | 频率 | 覆盖 | 大小 |
|--------|------|------|------|------|
| cn_cs_quote_1d | 日线 OHLCV (未复权) | 日 | 2005~2026 | 414 MB |
| cn_cs_adj_factor | 复权因子 | 事件 | 2005~2026 | 1.5 MB |
| cn_cs_performance | 财务快报 | 事件 | 2005~2026 | 1.3 MB |
| cn_cs_forecast | 业绩预告 | 事件 | 2005~2026 | 0.5 MB |
| [[raw/ricequant/cn_cs_factor_valuation_1d/README|cn_cs_factor_valuation_1d]] | 估值因子 (PE/PB/PS/MV) | 日 | 2000~2026 | 601 MB |
| [[raw/ricequant/cn_cs_factor_profitability_1d/README|cn_cs_factor_profitability_1d]] | 经营因子 (ROE/ROA/利润率/成长率) | 日 | 2000~2026 | 26 MB |
| [[raw/ricequant/cn_cs_factor_financial_1d/README|cn_cs_factor_financial_1d]] | 财务衍生因子 (EBIT/FCFF/偿债/成长/EPS候选) | 日 | 2005~2026 | 547 MB |
| cn_cs_factor_technical_1d | 技术因子 (REVS/VOL/DAVOL) | 日 | 2005~2026 | 926 MB |
| cn_cs_shares_1d | 股本 (总/流通/自由流通) | 日 | 2005~2026 | 7.7 MB |
| cn_cs_dividend | 分红记录 | 事件 | 1999~2026 | 1.0 MB |
| cn_cs_suspended_1d | 停牌状态 (仅True行) | 日 | 2005~2026 | 0.4 MB |
| cn_cs_st | ST状态 (仅True行) | 日 | 2005~2026 | 0.2 MB |
| cn_cs_turnover_1d | 换手率 (日/周/月/年) | 日 | 2005~2026 | 193 MB |
| [[raw/ricequant/cn_indx_component/README|cn_indx_component]] | 指数成分事件快照 | 事件 | 2005~2026 | 47 MB |
| cn_indx_weight | 指数权重 (7大指数) | 月 | 2005~2026 | 2.2 MB |
| cn_cs_margin_1d | 融资融券 | 日 | 2010~2026 | 222 MB |
| cn_cs_connect_1d | 陆股通持股汇总 | 日 | 2014~2026 | 36 MB |
| cn_cs_fin/bs/MRQ | 资产负债表 latest 快照 (198 字段) | 季 | 2005~2026 | 136 MB |
| cn_cs_fin/is/MRQ | 利润表 latest 快照 (132 字段, 含 TTM) | 季 | 2005~2026 | 114 MB |
| cn_cs_fin/cf/MRQ | 现金流量表 latest 快照 (79 字段, 含 FCFF/FCFE) | 季 | 2005~2026 | 65 MB |
| cn_cs_fin/bs/ALL | 资产负债表 PIT 全版本 (198 字段, 含修正前) | 季 | 2005~2026 | 191 MB |
| cn_cs_fin/is/ALL | 利润表 PIT 全版本 (132 字段) | 季 | 2005~2026 | 221 MB |
| cn_cs_fin/cf/ALL | 现金流量表 PIT 全版本 (79 字段) | 季 | 2005~2026 | 123 MB |

### Phase 1b: A股公司行为 & 一致预期 (25/28 完成) ✅

| 数据集 | 内容 | 覆盖 | 大小 | 状态 |
|--------|------|------|------|------|
| cn_cs_incentive_plan | 股权激励 | 2005~2026 | 0.8 MB | ✅ |
| cn_cs_allotment | 配股 | 2005~2026 | 0.1 MB | ✅ |
| cn_cs_buy_back | 股份回购 | 2005~2026 | 6.1 MB | ✅ |
| cn_cs_private_placement | 定向增发 | 2005~2026 | 0.3 MB | ✅ |
| cn_cs_restricted_shares | 限售股解禁 | 2005~2026 | 1.0 MB | ✅ |
| cn_cs_leader_shares | 高管持股变动 | 2005~2026 | 3.7 MB | ✅ |
| cn_cs_main_shareholder | 十大股东 | 2005~2026 | 8.1 MB | ✅ |
| cn_cs_holder_number | 股东户数 | 2005~2026 | 13 MB | ✅ |
| cn_cs_announcement | 公告 | 2005~2026 | 134 MB | ✅ |
| cn_cs_staff_count | 员工人数 | 2005~2026 | 0.8 MB | ✅ |
| cn_cs_block_trade | 大宗交易 | 2005~2026 | 4.0 MB | ✅ |
| cn_cs_dividend_info | 分红信息详情 | 2005~2026 | 1.1 MB | ✅ |
| cn_cs_investor_ra | 投资者关系活动 | 2012~2026 | 2.5 MB | ✅ |
| cn_cs_capital_flow_1d | 资金流向 | 2010~2026 | 324 MB | ✅ |
| cn_cs_vwap_1d | VWAP | 2010~2026 | 111 MB | ✅ |
| cn_cs_connect_holding | 陆股通持仓明细 | 2020~2021(部分) | 3.2 MB | ⏳ 断点 |
| cn_cs_abnormal | 龙虎榜 | — | — | ✅ |
| cn_cs_audit_opinion | 审计意见 | — | — | ✅ |
| cn_cs_basic_info | 基础信息 | — | — | ✅ |
| cn_cs_concept | 概念板块 | — | — | ✅ |
| cn_cs_consensus_comp | 一致预期综合 | — | 816 MB (14 pq) | ✅ |
| cn_cs_consensus_indicator | 一致预期指标 | — | 6.2 GB (17 pq) | ✅ |
| [[raw/ricequant/cn_cs_consensus_price/README|cn_cs_consensus_price]] | 一致预期价格 | — | 24 MB (17 pq) | ✅ |
| [[raw/ricequant/cn_cs_consensus_prob/README|cn_cs_consensus_prob]] | 一致预期超预期概率 | 2011~2026 | 16 MB (16 pq) | ✅ |
| cn_cs_dividend_amount | 分红金额 | — | 1.3 MB (22 pq) | ✅ |
| cn_cs_forecast_date | 预约披露日 | — | 1.5 MB (15 pq) | ✅ |
| cn_cs_special_treatment | 特殊处理信息 | — | 544 K (1 pq) | ✅ |
| cn_cs_symbol_change | 简称变更 | — | 276 K (1 pq) | ✅ |

### Phase 1c: A股补全 (11/13 完成) ✅

| 数据集 | 内容 | 覆盖 | 大小 | 状态 |
|--------|------|------|------|------|
| cn_cs_split | 拆合股 | 2005~2026 | 0.3 MB | ✅ |
| cn_cs_auction_1d | 集合竞价 | 2019~2026 | 7.4 MB | ✅ |
| cn_cs_open_auction | 开盘集合竞价 | — | 661 MB (12 pq) | ✅ |
| cn_cs_industry_change | 行业变更 | — | 104 K (1 pq) | ✅ |
| cn_cs_abnormal_detail | 异常交易 | — | 3.7 MB (12 pq) | ✅ |
| cn_cs_margin_stocks | 融券标的名单 | — | — | ✅ |
| cn_cs_margin_eligible | 保证金证券 | — | — | ✅ |
| cn_cs_connect_quota_sh_to_hk | 沪港通额度 | — | — | ✅ |
| cn_cs_connect_quota_hk_to_sh | 港沪通额度 | — | — | ✅ |
| cn_cs_connect_quota_sz_to_hk | 深港通额度 | — | — | ✅ |
| cn_cs_connect_quota_hk_to_sz | 港深通额度 | — | — | ✅ |
| cn_cs_close_auction | 收盘集合竞价 | — | — | ⏭️ 试用限制 |
| cn_cs_st_warning | ST 风险警示 | — | — | ⏭️ 试用限制 |

### Phase 2: 指数 ✅

| 数据集 | 内容 | 覆盖 | 大小 |
|--------|------|------|------|
| cn_indx_quote_1d | 指数日线行情 | 2005~2026 | 691 MB |

### Phase 3: 基金 (部分完成)

| 数据集 | 内容 | 覆盖 | 大小 | 状态 |
|--------|------|------|------|------|
| [[raw/ricequant/cn_fund_nav/README|cn_fund_nav]] | 公募基金净值 | 2001-12-18~2026-06-03 | 26 年度分区 | ✅ |
| cn_fund_holdings, cn_fund_asset_allocation, cn_fund_industry_allocation, cn_fund_dividend, cn_fund_split, cn_fund_ratings, cn_fund_holder_structure, cn_fund_fee, cn_fund_manager | 基金持仓/配置/费率/评级/经理 | — | — | 待扩展 |

### Phase 4: 可转债 ✅

| 数据集 | 内容 | 大小 |
|--------|------|------|
| cn_cb_quote_1d | 可转债日线行情 | 30 MB |
| cn_cb_indicators_1d | 日度指标 (转股溢价率/纯债价值/Greeks) | 3.2 MB |
| cn_cb_conversion_price | 转股价格变更 | 0.1 MB |
| cn_cb_conversion_info | 转股信息 | 3.7 MB |
| cn_cb_call_info | 赎回信息 | <0.1 MB |
| cn_cb_put_info | 回售信息 | <0.1 MB |
| cn_cb_credit_rating | 信用评级 | 0.2 MB |
| cn_cb_close_price_1d | 净价/全价 | 0.3 MB |
| [[raw/ricequant/cn_cb_suspended/README|cn_cb_suspended]] | 可转债停牌状态 (仅 True 行) | 0.06 MB |

### Phase 5: 商品/期货 (部分完成)

| 数据集 | 内容 | 大小 | 状态 |
|--------|------|------|------|
| cn_fut_contract_quote_1m | 合约 1 分钟行情 (84 品种) | 12.1 GB | ✅ |
| cn_fut_index_quote_1m | 连续指数 1 分钟行情 | 2.1 GB | ✅ |
| cn_fut_dominant | 主力合约映射 | 0.3 MB | ✅ |
| cn_fut_dominant_quote_1d | 主力合约日线 | 0.3 MB | ✅ |
| cn_fut_ex_factor | 复权因子 | 0.1 MB | ✅ |
| cn_fut_exchange_daily | 交易所日行情 | 1.6 MB | ✅ |
| cn_fut_multiplier | 合约乘数 | 0.2 MB | ✅ |
| cn_fut_roll_yield_1d | 展期收益率 | 0.1 MB | ✅ |
| cn_fut_warehouse | 仓单数据 | 0.1 MB | ✅ |
| cn_fut_basis_1d | 基差 | — | ⏭️ 试用限制 |
| cn_fut_member_rank | 会员持仓排名 | — | ⏭️ 试用限制 |
| cn_fut_trading_params | 交易参数 | — | ⏭️ 试用限制 |

### Phase 6: 期权 (部分完成)

| 数据集 | 内容 | 大小 | 状态 |
|--------|------|------|------|
| cn_opt_quote_1d | 期权日线行情 | 459 MB | ⏳ 2015~2026 (12年) |
| cn_opt_property | 合约属性 | 0.8 MB | ✅ |
| cn_opt_greeks_1d | 希腊字母 | — | ⏭️ 试用限制 |
| cn_opt_dominant_month | 主力月份 | — | ⏭️ 待拉取 |

### Phase 7~8: 现货/风险因子 — 待拉取

### Phase 9: 货币市场 ✅

| 数据集 | 内容 | 覆盖 | 大小 |
|--------|------|------|------|
| cn_macro_yield_curve | 国债收益率曲线 | 2002~2026 | 1.2 MB |
| cn_macro_shibor | SHIBOR/LPR 利率 | 2006~2026 | 0.4 MB |

### Phase 10: 宏观经济 — 待拉取

## 编码体系

米筐使用 `order_book_id` (如 `000001.XSHE`)，落库时统一转为项目标准 `secu_code` (如 `000001.SZ`)。

| 米筐后缀 | 项目后缀 | 交易所 |
|----------|----------|--------|
| `.XSHG` | `.SH` | 上海证券交易所 |
| `.XSHE` | `.SZ` | 深圳证券交易所 |

## 拉取进度

详见 `FETCH_PLAN.md` 和 `.quota/fetch_progress.json`。

当前断点: Phase 1b `cn_cs_connect_holding` 2021 年 batch 7/28 (2026-05-02 配额暂停); Phase 1b/1c 其余数据集均已完成

```
Phase 0:  Instrument 基础信息 ✅ (12 类型全部完成)
Phase 1:  A股核心 ✅ (17/17 数据集)
Phase 1b: A股公司行为 & 一致预期 ✅ (25/28 数据集, 断点 connect_holding)
Phase 1c: A股补全 ✅ (11/13 数据集, 2 个试用限制)
Phase 2:  指数 ✅
Phase 3:  基金 ⏳ (cn_fund_nav 已完成, 其余待扩展)
Phase 4:  可转债 ✅
Phase 5:  商品/期货 ✅ (9/12, 3 个试用限制)
Phase 6:  期权 ⏳ (2/4, 1 试用限制 + 1 待拉取)
Phase 7:  现货 ⏳
Phase 8:  风险因子 ⏳
Phase 9:  货币市场 ✅
Phase 10: 宏观经济 ⏳
```

## 财务数据使用指南

### 口径说明

| 数据集 | 口径 | 是否 PIT | 说明 |
|--------|------|---------|------|
| cn_cs_fin/bs/MRQ | MRQ 最终值 | ❌ Latest-snapshot | BS 全量 193 字段 (statements=latest), "当前最佳真值" |
| cn_cs_fin/is/MRQ | MRQ 最终值 | ❌ Latest-snapshot | IS 全量 127 字段 |
| cn_cs_fin/cf/MRQ | MRQ 最终值 | ❌ Latest-snapshot | CF 全量 74 字段 (含 FCFF/FCFE) |
| cn_cs_fin/bs/ALL | 含修正前 | ✅ 严格 PIT | BS 全版本 (statements=all), 同一报告期 2-6 行 |
| cn_cs_fin/is/ALL | 含修正前 | ✅ 严格 PIT | IS 全版本 |
| cn_cs_fin/cf/ALL | 含修正前 | ✅ 严格 PIT | CF 全版本 |
| [[raw/ricequant/cn_cs_factor_financial_1d/README|cn_cs_factor_financial_1d]] | 日频衍生 | — | EBIT/EBITDA/FCFF/EPS 候选等 30 字段 |

> ⚠️ **cn_cs_fin_pit 已于 2026-05-12 删除** — 36 字段全部被 ALL 三表 (394 字段) 覆盖。详见 `data/pipeline/sources/ricequant/FINANCIAL_DESIGN.md`。

### ⚠️ 使用限制与口径差异

**EBIT (息税前利润)**:
- RQ 公式: `EBIT = 利润总额 + 财务费用(净额)` — 加回的是净财务费用, 扣除了利息收入
- Wind 公式: `EBIT = 利润总额 + 利息支出(毛额)` — 加回全部利息支出, 不扣利息收入
- 差异影响: 高负债企业 (石油/银行) 差异 3-10%, 低负债企业 <1%
- 新研究以 RiceQuant `ebit` 口径为准；跨源旧口径对比不作为选源依据

**FCFF (企业自由现金流)**:
- RQ 公式: `FCFF = OCF - CapEx - 其他投资支出` — 不加回利息, 实质接近 FCFE
- Wind 公式: `FCFF = OCF - CapEx + 利息支出×(1-税率)` — 加回税后利息 (教科书标准)
- 差异影响: 中国石油差 136 亿 (12.5%), 主因是利息加回
- 如做 DCF 估值, 应使用 Wind 口径或自行计算

**PB (市净率)**:
- RQ `pb_ratio_lyr` 与部分旧源 PB 字段在金融股可能存在系统性差异
- 原因: 净资产是否含少数股东权益的口径不同
- 非金融股差异通常较小；新研究默认以 RiceQuant matrix 文档为准

**管理费用 (ga_expense)**:
- 银行/券商: RQ 返回 NaN (银行将管理费用合并到「业务及管理费」operating_expense)
- 一般企业: 正常有值

**字段名与 Wind 不同**: RQ 用全拼 (如 `total_assets`), Wind 用缩写 (如 `tot_assets`)。
完整映射见 `.cache/dq_reports/rq_to_wind_field_mapping.json`

### 场景选择建议

| 场景 | 推荐数据源 | 原因 |
|------|-----------|------|
| 截面快照 / 当前真值因子 | RQ cn_cs_fin/{bs,is,cf}/MRQ | 394 字段完整覆盖, 主键唯一好处理 |
| 严格 PIT 历史回测 | RQ cn_cs_fin/{bs,is,cf}/ALL | 含修正前全版本, 防前视偏差 |
| DCF 估值 (标准 FCFF) | Wind finderiv 或自行计算 | Wind FCFF 符合教科书定义 |
| 跨源验证/对齐基准 | Wind schema + RiceQuant 字段映射 | 只用于口径验证, 不改变 RiceQuant 主源定位 |

## 下游集成路径

```
.cache/ricequant/
    ↓ (读取)
research/{策略}/construct.py   ← pd.read_parquet(".cache/ricequant/cn_cs_quote_1d/2025.parquet")
    ↓ (或通过 qlib 加载器)
qlib/io/stock_panel.py         ← 未来接入 ricequant 数据路由
```
