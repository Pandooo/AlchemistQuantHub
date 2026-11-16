# 数据管线目录

> Agent 在处理数据需求时必读此文件，快速判断数据是否已接入。
> 此文件由 `/auto_data:*` skill 在成功创建/扩展管线后维护，也可手动编辑。

## 数据源总览

| 数据源 | 数据来源 | 存储后端 | 管线代码 | 状态 |
|--------|---------|---------|---------|------|
| `ifind_cn_eq_stock` | iFinD | `.data/raw/ifind/` | `sources/ifind/cn_eq_stock/` | active |
| `ifind_cn_eq_index` | iFinD | `.data/raw/ifind/` | `sources/ifind/cn_eq_index/` | pending |
| `ifind_cn_eq_stock_fininfo` | iFinD | `.data/raw/ifind/` | `sources/ifind/cn_eq_stock_fininfo/` | partial |
| `ifind_cn_fund` | iFinD | `.data/raw/ifind/` | `sources/ifind/cn_fund/` | active |
| `ifind_edb` | iFinD | `.data/raw/ifind/edb_data/` | `sources/ifind/edb/` | active |
| `ifind_edb_tree` | iFinD (BFF) | `.data/raw/ifind/edb_tree/` | `sources/ifind/edb_tree/` | active |
| `gild_cn_eq_stock_fininfo_x` | 内部衍生 (聚源) | `.data/raw/gild/` | `sources/gild/cn_eq_stock_fininfo_x/` | active |
| `gild_cn_eq_stock_fininfo_wind` | 内部衍生 (聚源→wind schema) | `.data/raw/gild/cn_eq_stock_fininfo_wind/` | `sources/gild/cn_eq_stock_fininfo_wind/` | active |
| `cn_eq_barra_cne6` | 内部计算 (gild_wind, 日频) | `.data/raw/internal/` | `sources/internal/cn_eq_barra_cne6/` | active |
| `cn_eq_stock_ms_1d` | 内部计算 (RiceQuant 1min → 日频微观结构) | `.data/matrix/` | `sources/internal/cn_eq_stock_ms_1d/` | active |
| `mac_cn_doc_article_pit_text` | 内部 MAC Oracle | `.data/raw/mac/` → `.data/matrix/mac_cn_doc_article_pit_text/` | `agent/skills/data/mkt/scripts/mac_export.py` + `matrix/mac/article_text_pit.py` | active |
| `cn_eq_brokerreport` | gangtise | `literature/catalog/gangtise/` | `sources/gangtise/cn_eq_brokerreport/` | active |
| `mysteel (17 子目录)` | Mysteel Client API | `.data/raw/mysteel/cn_{spot|fut}_{variety}/{indicator}/` | skill 管理 (按需) | active |
| `fmp_us_acs_info` | FMP | `.data/raw/fmp/us_acs_info/` | `sources/fmp/` | active |
| `fmp_us_acs_eod` | FMP | `.data/raw/fmp/us_acs_eod/` | `sources/fmp/` | active |
| `fmp_us_acs_eod_non_split_adjusted` | FMP `historical-price-eod/non-split-adjusted` | `.data/raw/fmp/us_acs_eod_non_split_adjusted/` | `sources/fmp/` + FMP skill 断点脚本 | active |
| `fmp_us_acs_dividend_event` | FMP `dividends-calendar` | `.data/raw/fmp/us_acs_dividend_event/` | `sources/fmp/` | active |
| `fmp_us_acs_mkt_cap` | FMP | `.data/raw/fmp/us_acs_mkt_cap/` | `sources/fmp/` | active |
| `fmp_us_acs_float` | FMP `shares-float` | `.data/raw/fmp/us_acs_float/` | FMP skill | active snapshot |
| `fmp_us_security_master_snapshot` | FMP `profile-bulk` parts 0..3 + delisted | `.data/raw/fmp/us_security_master_snapshot/` | `sources/fmp/` | active snapshot |
| `fmp_us_security_profile_snapshot` | FMP `profile-bulk` parts 0..3 | `.data/raw/fmp/us_security_profile_snapshot/` | `sources/fmp/` | active snapshot |
| `fmp_global_split_event` | FMP | `.data/raw/fmp/global_split_event/` | `sources/fmp/` | active |
| `fmp_us_exchange_calendar` | FMP | `.data/raw/fmp/us_exchange_calendar/` | `sources/fmp/` | active |
| `fmp_us_acs_lifecycle_event` | FMP 候选/filing 索引 + SEC accession 原文 | `.data/raw/fmp/us_acs_lifecycle_event/` | `sources/fmp/` | active |
| `fmp_global_index_info` | FMP | `.data/raw/fmp/global_index_info/` | `sources/fmp/` | active |
| `fmp_global_benchmark_eod` | FMP | `.data/raw/fmp/global_benchmark_eod/` | `sources/fmp/` | active |
| `fmp_global_multiasset_eod` | FMP | `.data/raw/fmp/global_multiasset_eod/` | `sources/fmp/` | active (本机; NAS 未部署) |

### fmp — 美股/全球市场

| 模块 | 来源 | 输出/用途 | 备注 |
|------|------|-----------|------|
| `us_acs_info` / `us_acs_eod` / `us_acs_mkt_cap` | FMP | 美股候选、日线与历史市值 raw | provider 静态 `delistedDate`/active flag 及未来最后有限行情日不得铺成历史生命周期状态 |
| `us_acs_eod_non_split_adjusted` | FMP | 2005+ 未复权 OHLCV；本地拆股因子独立对账、penny stock 原始价格输入 | 原生字段名为 `adjOpen/adjHigh/adjLow/adjClose`，但端点语义是未拆股回溯调整；按 symbol 断点与覆盖区间日更 |
| `us_acs_float` | FMP | 当前 outstanding/float/free-float 快照 | NON_PIT，不得回填历史；历史 shares 优先用 market cap / close 推算矩阵 |
| `us_security_master_snapshot` / `us_security_profile_snapshot` | FMP | 当前全证券分类、ADR 与 CIK/CUSIP/ISIN 对照 | 主表以 Profile Bulk 四分片加退市目录构建，避开 screener 10,000 行截断；Profile raw 本地复用主表；NON_PIT，历史身份仍需 PIT 官方源 |
| `global_split_event` | FMP `splits-calendar` | 2005+ 全市场股本比例事件；派生价格与量股复权因子 | 首次 30 日窗全量；日更从 raw 水位回看 5 日；ticker 非永久 ID |
| `us_acs_dividend_event` | FMP `dividends-calendar` | 2005+ 美股现金分红；派生 RQAlpha 现金账务与现金全收益 | 单日连续窗口；按当前美股目录过滤；日更回看 45 日吸收修订；ticker 非永久 ID |
| `us_acs_lifecycle_event` | FMP candidate + `sec-filings-search/symbol`；同 accession SEC 原文字节 | PIT 生命周期事件 raw；下游 `exit_signal`、`non_primary`、`non_common` 三 matrix | `acceptedDate` 可空且仅审计，`ann_date=filingDate`；append-only `review_ledger.jsonl` 保留 parser 原值与逐条/整账本 SHA；未裁定、孤儿/重复 key、证据 SHA 或 required coverage 异常一律 fail-closed |
| `us_exchange_calendar` | FMP NASDAQ/NYSE/AMEX calendar | 严格 T+1 official-session 轴 | 早收市仍是 session，三所取并集 |
| `global_index_info` / `global_benchmark_eod` | FMP | 全球指数目录与 benchmark EOD | `SOXX` 仅为 PHLX Semiconductor/SOX ETF proxy |
| `global_multiasset_eod` | FMP | 显式跨资产清单日线 (金银油铜/外汇/加密/韩港/美股 ADR) | 期货为 provider 连续合约未后复权; 亚洲时段抓取最新一根为盘中快照 |

`us_acs_lifecycle_event` 的退出信号只有在 `next_session(filingDate) < effective_suspend_date` 时生成；`HGEN` 因下一 session 已是 2023-07-26 生效日而无提前退出，`non_primary` 自该日生效；`GMBLZ` 依据 SEC 官方 title 标为 `non_common`。人工审核账本必须绑定 symbol、accession、event type 与 SEC 原文字节 SHA，缺失或不匹配不得发布。

### ricequant (140 个配置数据集, 14 个 Phase 项，含 1b/1c)

| Phase | 名称 | 数据集 | 文件数 | 行数 | 代表性数据集 |
|-------|------|--------|--------|------|-------------|
| 0 | Instrument 基础信息 | 12/12 | 12 | 245K | instrument (CS/ETF/INDX/Future/Option/CB/LOF/FUND/Spot/Repo/REITs) + trading_calendar (cn/hk) |
| 1 | A股核心 | 23/25 | 474 | 112M | quote_1d, adj_factor, fin (bs/is/cf MRQ+ALL), factor (valuation/profitability/financial/technical), shares, dividend, st, turnover, industry, indx_component/weight, margin, connect |
| 1b | A股公司行为/一致预期 | 33/36 | 465 | 50M | incentive_plan, allotment, buy_back, block_trade, capital_flow, vwap, consensus (price/comp/indicator/change/momentum/exceed), special_treatment, concept, industry (sws/zx) |
| 1c | A股缺失API补全 | 11/14 | 97 | 13M | split, auction, abnormal_detail, margin_stocks, share_transformation, connect_quota (4 通道) |
| 2 | 指数 | 8/10 | 143 | 35M | indx_quote_1d, indx_indicator, indx_factor_exposure, weight_ex (000300/000905/000852/000016/000688) |
| 3 | 基金 | 1/11 | 1 | 4.0M | fund_nav (待扩展: holdings/etf_components/asset_allocation/industry_allocation 等) |
| 4 | 可转债 | 14/15 | 38 | 1.1M | cb_quote_1d, cb_indicators_1d, conversion (price/info), call/put_info, credit_rating, std_discount, coupon_rate, cash_flow, industry |
| 5 | 期货 | 9/13 | 62 | 580K | fut_dominant, dominant_quote_1d, exchange_daily, ex_factor, roll_yield, warehouse, multiplier, dividend_point, commission_margin |
| 6 | 期权 | 2/4 | 13 | 22M | opt_quote_1d, opt_property |
| 7 | 现货 | 1/1 | 17 | 51K | spot_quote_1d |
| 8 | 风险因子 | 1/8 | 10 | 4.4M | risk_factor_exposure_1d (BARRA 10 风格因子 + 行业 dummy, 待扩展: specific_return/risk, stock_beta, factor_return/covariance, descriptor, style) |
| 9 | 货币市场 | 2/2 | 46 | 11K | macro_yield_curve, macro_shibor |
| 10 | 宏观经济 | 0/4 | 0 | 0 | 待拉取: reserve_ratio, money_supply, factors, exchange_rate |
| 11 | 另类数据-个股新闻舆情 | 1/1 | 6 | 1.38M | [[raw/ricequant/cn_cs_news_sentiment/README|cn_cs_news_sentiment]]；2024-07~2024-12 已落地，2025+ 受供应商授权上限约束；只供无 Topic 被动检索 |

管线代码: `data/pipeline/sources/ricequant/`，配置: `config.yaml`，CLI: `cli.py`。

脚本搬运数据集 (聚源 JYDB / Wind / MKT) 见下方分节.

---

## 管线模块紧凑索引

### ifind (6 个模块)

| 模块 | Datasets | 文件数 | 备注 |
|------|----------|--------|------|
| ifind_cn_eq_stock | basicinfo | 2 | 沪深 ~5,194 只 |
| ifind_cn_eq_index | basicinfo | 2 | **pending** (月额度满) |
| ifind_cn_eq_stock_fininfo | bs, is, cf, notes | 6 | **partial** (周额度限) |
| ifind_cn_fund | basicinfo | 2 | 全量 24,631 只 |
| ifind_edb | 按需指标组 (170 指标, 4 根分类) | 4 | M/L/G/S 前缀分类; config.yaml tags 追踪策略 |
| ifind_edb_tree | 指标树 (JSON) | 4 | china_macro/interest_rate/industry_economy/global_macro 有数据 |

### gild / internal / gangtise

| 模块 | 来源 | Datasets | 文件数 | 备注 |
|------|------|----------|--------|------|
| gild_cn_eq_stock_fininfo_wind | 聚源→wind schema 视图 | bs/is/cf × MRQ/Q/TTM/MRQ_YOY/Q_YOY/TTM_YOY | 14 数据集 | gild 数据 + wind 字段名, 99.7%+ 一致率 |
| gild_cn_eq_stock_fininfo_x | 聚源衍生 | is/cf: q, ttm, h, q_yoy, mrq_yoy, ttm_yoy, h_yoy; bs: mrq_yoy | 15 | 依赖 gild MRQ, 字段按 field_types.yaml 分流 |
| cn_eq_barra_cne6 | 内部计算 (gild_wind) | 6 数据集 (20 风格因子暴露[日频]+收益+残差+R²+协方差+特质风险) | 22 | BARRA CNE6 风险模型, 算法对齐 barra_cne6_guojun v3 归档 |
| cn_eq_stock_ms_1d | 内部计算 (RiceQuant `cn_cs_quote_1m`) | 22 个 `manual_cn_eq_stock_ms_1d_*` 日频 matrix | 3 | RNN 多频率因子上游 microstructure 特征, legacy 前缀兼容 |
| cn_eq_brokerreport | gangtise | metadata, docs | 6 | parquet + MD |

---

## 基础设施

| 目录 | 说明 | 文件 |
|------|------|------|
| `base/` | 管线基类 | fetcher, pipeline, recognizer, storage, structurer, logger |
| `clients/` | 数据源客户端 | gangtise_client, ths_client |
| `storage/` | 存储后端 | db_storage, local_storage |

---

## 脚本搬运数据集 (无 pipeline, 通过外部脚本搬到 `.data/raw/`)

### 聚源 JYDB (67 数据集)

**A 股行情/估值/基础**: basicinfo / quote_1d / valuation_1d / price_limit / adj_factor / dividinfo / st / suspension / industry / sharestru / freefloat / top10holders / holdnum (含 InfoPublDate PIT + 户均持股比例) / stock_holding_stat (LC_StockHoldingSt 主表-only, 146 列, 含 QFII/基金/社保/保险等机构持股统计) / suppcust (LC_SuppCustDetail, 17 列, 70 万行)

**A 股一致预期/盈利预测**: analyst_rating (C_EX_Stock, 90d) / analyst_target_price (C_EX_TargetPrice, 90d) / consensus (C_EX_DataStock, 117 列) / profit_forecast (C_RR_ProfitForecast 明细, 48 列)

**A 股财务**: fininfo (bs/is/cf/notes/fin_derived) / fininfo_wind (bs/is/cf × 6 口径) / fininfo_x (衍生 15 个 Q/TTM/H/YOY 数据集, 见 cn_eq_stock_fininfo_x/) / express / forecast / **main_oper_income (LC_MainOperIncome, 按行业/产品/地区主营业务构成, 1998至今, 不含科创板无 STIB, global_pricing_power_v2 待搬运)**

**A 股管理层**: exec_holdings / reward_stat / leader_position

**A 股市场微观**: capflow_1d / blocktrade_1d / toplist_1d / margin_stat_1d

**A 股股指衍生品**: fut_quote_1d (IF/IH/IC/IM, 27 列, 含 basis) / fut_member_rank (席位持仓排名) / opt_quote_1d (ETF + 股指期权, 33 列, 含 strike/IV/生命周期) / opt_greeks_1d (交易所发布的 Delta/Gamma/Vega/Theta/Rho, dim4 原生 Delta)

**指数**: basicinfo / members / weight / quote / index_capflow_1d / **index_valuation (LC_IndexDerivative, PE/PB/股息率/风险溢价/PEG, 2000至今, 日频, 2026-04-28 首导)**

**基金**: basicinfo / nav / share / manager / asset_allocation / portfolio (前 10) / **portfolio_detail (全持仓, 半年报/年报, 25 年分区, 2026-04-24 补登记)**

**商品期货**: fut_variety / fut_contract / fut_quote_1d / opt_iv / (fut_wr_stat 仓单)

**固收**: fi_index_basicinfo / fi_index_quote / fi_ccdc_index / fi_rate / **bond_exchange_quote_1d (Bond_ExchangeQuote, 国债/金融债/企业债/地方债等, 1996至今, 待搬运)** / **bond_convert_quote_1d (Bond_ConBDExchangeQuote, 全市场可转债+可交债, 1993至今, 待搬运)**

**港股**: basicinfo / adj_factor / quote_1d / valuation_1d / fininfo (bs/is/cf/fin_index 等 4 子表) / index_members (HK_IndexComponent, 161K 行, 2026-04-22 首导)

**美股** (2026-09-03 全量重导, 全证券类别口径; 12 个数据集详见 `agent/skills/data/gild/references/tables_us_stock.md`): basicinfo (11.6 万, 全 15 类) / quote_1d (**3435 万行, 1990-2026 连续**, 未复权) / **adj_quote_1d (US_AdjustedDailyQuote 复权 OHLC × 前/后复权, 字典未收录; 7024 万行 / 1980-07-28 起, 比未复权行情早 10 年, 2026-09-04 落地)** / dividend / marking / secu_changes / cap_events / code_rel; ipo (3,774, 09-04 从 0 行回灌); **concept + industry (行业板块 555, 含标普500/纳指100/道指/罗素1000 历史成分, 09-04 接入待导出)**; 另 3 个本聚源实例无数据 (company_info / company_changes / adr_ratio), 代码与注册保留待回灌

**宏观**: indicators (meta + tree) / data / gdp / price / key_series

#### ⚠️ 科创板数据分表补拉 (2026-04-22)

聚源 A 股主表 (LC_BalanceSheetAll / QT_DailyQuote / LC_DIndicesForValuation 等) 明确"**不含科创板**" (688xxx / 689xxx), 科创板数据需走独立表 `LC_STIB*` 或跨市场表的放宽过滤。

**STIB 架构 (2026-04-28 升级)**:
- 科创板 SQL 已内嵌至 `scripts/gild_export.py` DATASETS 的 `stib_sql_fn` 字段，无需独立脚本
- `gild_starboard_backfill.py` / `gild_starboard_merge.py` 已**废弃**，功能由 `gild_export.py` 统一承担
- adj_factor 回填: `skills/gild/scripts/merge_adj_factor.py`

**当前合并状态** (2026-04-22 首轮):
- ✅ 已合并 16 个数据集 / ~4.0M 科创板行: bs/is/cf/fin_derived/notes/quote_1d/valuation_1d/price_limit/top10holders/holdnum/exec_holdings/express/forecast/industry/sharestru/suspension/dividinfo/adj_factor/basicinfo/reward_stat
- 🔄 第二轮进行中 (7 个): leader_position / leader_introduce / analyst_rating / analyst_target_price / consensus / profit_forecast / free_float / st_history
- ❌ 永久缺失: suppcust (LC_STIBSuppCustDetail 聚源未落表, 已联系数据提供商)

**使用策略硬约束**: 回测 2019-07-22 之后区间时, 必须在数据加载层验证科创板覆盖 (`df.secu_code.str.startswith(('688','689')).any()`), 否则策略结果在科创板维度系统性为空。详见 `.data/raw/gild/README.md` "P0 — 科创板数据分表" 章节。

> 完整清单见 `.data/raw/gild/README.md` 与 `.data/raw/gild/FIELD_INDEX.md`.

### Wind (15 数据集, 含全量指数脚本就绪)

| 数据集 | 缓存路径 | 说明 |
|--------|---------|------|
| `wind_cn_eq_stock_consensus` | `.data/raw/wind/cn_eq_stock_consensus/` | A 股卖方一致预测 91 列 (含 upgrade/downgrade/maintain 分歧度) |
| `wind_cn_eq_stock_consensus_rolling` | `.data/raw/wind/cn_eq_stock_consensus_rolling/` | A 股滚动一致预测全表 (AShareConsensusRollingData, legacy YOY/YOY2) |
| `wind_cn_eq_stock_finderiv` | `.data/raw/wind/cn_eq_stock_finderiv/` | A 股财务衍生 125 列 (FCFF/FCFE/EBIT/EBITDA) |
| `wind_cn_eq_stock_fininfo` | `.data/raw/wind/cn_eq_stock_fininfo/` | A 股原始财务 BS/IS/CF (⚠️ 仅限映射对齐验证, 禁入策略) |
| `wind_cn_eq_index_basicinfo` | `.data/raw/wind/cn_eq_index_basicinfo/all.parquet` | 指数基本信息 (AIndexDescription), 70,237 行 |
| `wind_cn_eq_index_mktinfo_1d` | `.data/raw/wind/cn_eq_index_mktinfo_1d/{year}.parquet` | 普通指数全量日行情 (AIndexEODPrices), 1990~2026, 23,997,126 行 |
| `wind_cn_eq_index_valinfo` | `.data/raw/wind/cn_eq_index_valinfo/{year}.parquet` | 指数全量估值 (AIndexValuation), 1990~2026, 29,722,942 行 |
| `wind_cn_eq_index_members` | `.data/raw/wind/cn_eq_index_members/all.parquet` | 普通指数全量成分历史 (AIndexMembers), 962,602 行 |
| `wind_cn_eq_index_wind_industries_mktinfo_1d` | `.data/raw/wind/cn_eq_index_wind_industries_mktinfo_1d/{year}.parquet` | Wind 行业/自编指数全量日行情 + `mv_total` 补充字段 (AIndexWindIndustriesEOD ⟕ AIndexValuation), 1990~2026, 21,343,502 行; `mv_total` 对部分指数为空 |
| `wind_cn_eq_index_wind_members` | `.data/raw/wind/cn_eq_index_wind_members/all.parquet` | Wind 自编指数全量成分历史 (AIndexMembersWIND), 2,980,491 行 |
| `wind_cn_eq_index_wanda` | `.data/raw/wind/cn_eq_index_wanda/` | LEGACY: 万得全 A 881001.WI 专用行情+总市值; 新维护入口使用 `index_all` |
| `wind_hk_eq_stock_basicinfo` | `.data/raw/wind/hk_eq_stock_basicinfo/` | 港股基本信息 (HKShareDescription, 28 列, 含 compcode JOIN 键) |
| `wind_hk_eq_stock_fininfo` | `.data/raw/wind/hk_eq_stock_fininfo/{bs,is,cf}/MRQ/{year}.parquet` | 港股三大报表 GSD (HKGSDBalanceSheet/Income/CashFlow); 主键 s_info_compcode, 需 JOIN hk_eq_stock_basicinfo 取 wind_code |
| `wind_cn_eq_strange_trade_1d` | `.data/raw/wind/cn_eq_strange_trade_1d/` | A 股异动股票上榜 (ASHARESTRANGETRADE, 2M 行, 区间型事件, 10 列) — 作为 gild LC_7PercentChange 独立交叉校验源; raw 已导入, 待 structurer 年度分区归档 |
| `wind_cn_eq_opt_iv_1d` | `.data/raw/wind/cn_eq_opt_iv_1d/` | 中国期权隐含波动率 (COPTIONIMPLIEDVOLATILITY, 8 列, ETF 期权+股指期权, 2015-02-09+) — ATM IV 曲线备用源 |
| `wind_cn_eq_opt_valuation_1d` | `.data/raw/wind/cn_eq_opt_valuation_1d/` | 中国期权每日估值宽表 (WINDCHINAOPTIONVALUATION JOIN CHINAOPTIONDESCRIPTION, 22 列: IV+5 Greeks+理论价+合约静态, ETF+股指期权, 2015-02-09+) — **dim4 主 IV 源 + 精准 Delta 源**, 管线就绪待内网 export |

### MKT / MAC (深南内部 Oracle 落地库, 走 `/auto-data:mkt`) / mysteel (外部 API)

> MKT 数据搬运: 远端执行 `scripts/mkt_*_export.py` (落地脚本, 拷到内网) → 邮件回传 → 本地 `skills/shennan-mkt/scripts/mkt_import.py` 导入

| 数据集 | 缓存路径 | 说明 |
|--------|---------|------|
| `mkt_cn_eq_barra_cne5` | `.data/raw/mkt/cn_eq_barra_cne5/rsk/` | Barra CNE5 官方因子: 暴露+风险项 (rsk, 2000~2027). `scripts/mkt_export.py --only rsk` 搬运 (P1 -i N 增量已上线). ⚠️ dret 源端仅 2000~2001 无法用, 已删 |
| `mac_cn_doc_article_pit_text` | `.data/raw/mac/{article,article_body,component,text,topic,topic_item}/` → `.data/matrix/mac_cn_doc_article_pit_text/` | MAC 正式 Article 原生文本事件长表；`MultiIndex(ann_date,biz_date,document_id)`，前两层均取根 Article `V_PUBLISH_TIME`；只含 v1/v2/v3 文本关系图与源生 HTML 纯文本，不含图片/OCR/视觉转录；消费必须 `keep_ann=True` |
| `mysteel_cn_spot_i_price` | `.data/raw/mysteel/cn_spot_i/price/` | 铁矿石现货 (2 个指标) |
| `mysteel_cn_spot_i_margin` | `.data/raw/mysteel/cn_spot_i/margin/` | 铁矿石进口利润 PB粉/超特粉/巴混 (3 个指标) |
| `mysteel_cn_spot_i_shipping_out` | `.data/raw/mysteel/cn_spot_i/shipping_out/` | 铁矿石日均疏港量 41港/45港 (2 个指标) |
| `mysteel_cn_spot_i_steel_mill` | `.data/raw/mysteel/cn_spot_i/steel_mill/` | 247 家钢厂铁水/开工/产能/盈利 (4 个指标) |
| `mysteel_cn_spot_i_arrival` | `.data/raw/mysteel/cn_spot_i/arrival/` | 铁矿石到港量 北方/26港 (2 个指标) |
| `mysteel_cn_spot_i_shipment` | `.data/raw/mysteel/cn_spot_i/shipment/` | 澳洲/FMG/巴西发货量 (3 个指标) |
| `mysteel_cn_spot_i_basis` | `.data/raw/mysteel/cn_spot_i/basis/` | DCE 铁矿石基差 (1 个指标) |
| `mysteel_cn_spot_rb_price` | `.data/raw/mysteel/cn_spot_rb/price/` | 螺纹钢出口 FOB (2 个指标) |
| `mysteel_cn_spot_ma_price` | `.data/raw/mysteel/cn_spot_ma/price/` | 甲醇现货价 (3 个指标) |
| `mysteel_cn_spot_ma_freight` | `.data/raw/mysteel/cn_spot_ma/freight/` | 甲醇运费+贸易毛利 (3 个指标) |
| `mysteel_cn_spot_l_price` | `.data/raw/mysteel/cn_spot_l/price/` | 聚乙烯临沂价 (LDPE+LLDPE, 2 个指标) |
| `mysteel_cn_spot_pg_price` | `.data/raw/mysteel/cn_spot_pg/price/` | LPG 华东现货 (1 个指标) |
| `mysteel_cn_spot_sa_price` | `.data/raw/mysteel/cn_spot_sa/price/` | 纯碱现货 (1 个指标) |
| `mysteel_cn_spot_sa_basis` | `.data/raw/mysteel/cn_spot_sa/basis/` | 纯碱 CZCE 预计算基差 (1 个指标) |
| `mysteel_cn_spot_sa_inventory` | `.data/raw/mysteel/cn_spot_sa/inventory/` | 纯碱厂内库存 (1 个指标) |
| `mysteel_cn_spot_ta_margin` | `.data/raw/mysteel/cn_spot_ta/margin/` | PTA 生产毛利 (日+周, 2 个指标) |
| `mysteel_cn_spot_ta_inventory` | `.data/raw/mysteel/cn_spot_ta/inventory/` | PTA 行业+期末库存 (周+月, 2 个指标) |

### GoGoal (朝阳永续独立 Oracle, 走 `/auto_data:gogoal`)

> GoGoal 数据搬运: 远端执行 `scripts/gogoal_export.py` → 邮件回传 → 本地 `skills/gogoal/scripts/gogoal_import.py` 导入

| 数据集 | 缓存路径 | 说明 |
|--------|---------|------|
| `gogoal_consensus` | `.data/raw/gogoal/consensus/` | 个股一致预期数据 (con_forecast_stk, 2005~2026, 31字段含type/变化率) |
| `gogoal_consensus_rating` | `.data/raw/gogoal/consensus_rating/` | 个股一致预期评级 (con_rating_stk) |
| `gogoal_consensus_target_price` | `.data/raw/gogoal/consensus_target_price/` | 个股一致预期目标价 (con_target_price_stk) |
| `gogoal_stk_info` | `.data/raw/gogoal/stk_info/` | 股票基础信息 (bas_stk_information, snapshot) |
| `gogoal_stk_daily` | `.data/raw/gogoal/stk_daily/` | 股票历史行情日频 (qt_stk_daily, 含复权因子) |
| `gogoal_perf_forecast` | `.data/raw/gogoal/perf_forecast/` | 业绩预告 (fin_performance_forecast) |
| `gogoal_perf_express` | `.data/raw/gogoal/perf_express/` | 业绩快报 (fin_performance_express) |
| `gogoal_fin_main` | `.data/raw/gogoal/fin_main/` | 主要财务数据 (fin_main_indicators) |
| `gogoal_idx_constituents` | `.data/raw/gogoal/idx_constituents/` | 指数成分股 (qt_idx_constituents) |
| `gogoal_indus_categories` | `.data/raw/gogoal/indus_categories/` | 行业分类标准 (qt_indus_categories, snapshot) |
| `gogoal_indus_constituents` | `.data/raw/gogoal/indus_constituents/` | 行业成分股 (qt_indus_constituents) |
| `gogoal_cap_structure` | `.data/raw/gogoal/cap_structure/` | 公司股本结构 (bas_comp_capstructure) |
| `gogoal_distribution` | `.data/raw/gogoal/distribution/` | 股票分配历史 (bas_stk_hisdistribution) |
| `gogoal_trade_date` | `.data/raw/gogoal/trade_date/` | 交易日期表 (qt_trade_date, snapshot) |
| `gogoal_risk_*` | `.data/raw/gogoal/risk_*/` | 风险标签 5 表 (perf/mgmt/ann/dflt/delisting) |

---

## 质量检测

使用 `/data dq` 对数据源执行质量检查, 详见 `agent/skills/data/dq/SKILL.md`.

```bash
.venv/bin/python3 agent/skills/data/dq/scripts/dq_check.py full              # 全量检查
.venv/bin/python3 agent/skills/data/dq/scripts/dq_check.py incremental       # 增量检查
.venv/bin/python3 agent/skills/data/dq/scripts/dq_check.py full --stale      # 含静默不变检测
```

质检报告持久化到 `logs/dq_reports/<type>/` (`logs/` 为 gitignore 非持久化目录, 不落 `.data/` 污染数据源): `dq/` 全量/增量, `provenance/` 派生溯源.

---

## 变更规则

- 新增/扩展数据源后, 必须更新本文件对应章节
- 由 `/auto_data:*` skill 在 Step 7 完成后自动维护
- 手动创建的管线也应补充到本文件
- 新数据源接入后, 必须 `registry-import raw <声明yaml>` 入统一状态库 `raw_registry` 表 (registry.yaml 已退役) 以接入质检
