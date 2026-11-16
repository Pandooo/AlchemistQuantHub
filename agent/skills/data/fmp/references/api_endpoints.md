# FMP stable API endpoint 目录

> 提取自官方文档 (2026-07-08, 共 230 个 endpoint)。Base URL: `https://financialmodelingprep.com/stable/`
> 认证: 每个请求追加 `?apikey=KEY`。完整参数以官方 API viewer 为准: https://site.financialmodelingprep.com/developer/docs
> 通用参数约定: `symbol` (单标的) / `symbols` (逗号分隔多标的) / `from`+`to` (YYYY-MM-DD) / `period=annual|quarter` / `limit` / `page` (0 起)

## 符号约定 (2026-07-08 实测)

| 市场 | 格式 | 例子 |
|------|------|------|
| 美股 | 裸 ticker | `AAPL` |
| A股 上海/深圳 | `.SS` / `.SZ` 后缀 | `600519.SS` / `000858.SZ` |
| 港股 | `.HK` | `0700.HK` |
| 日股 | `.T` | `7203.T` |
| 指数 | `^` 前缀 | `^GSPC` `^NDX` `^HSI` |
| 外汇 | 6 字母对 | `EURUSD` `USDCNY` |
| 加密 | `XXXUSD` | `BTCUSD` `ETHUSD` |
| 商品 | 代码+USD | `GCUSD` (金) `CLUSD` (油) |

## 检索与目录 (Search & Directory)

| endpoint | 关键参数 | 说明 |
|----------|---------|------|
| `search-symbol` | query, exchange, limit | 按代码片段检索 |
| `search-name` | query, exchange, limit | 按公司名检索 |
| `search-cik` / `search-cusip` / `search-isin` | query | 按标识符反查 |
| `search-exchange-variants` | symbol | 同一标的跨交易所变体 |
| `stock-list` | - | 全部股票清单 |
| `etf-list` / `index-list` / `forex-list` / `cryptocurrency-list` / `commodities-list` | - | 各资产类清单 |
| `financial-statement-symbol-list` | - | 有财报数据的标的 |
| `cik-list` / `symbol-change` / `delisted-companies` / `actively-trading-list` | - | CIK / 换码 / 退市 / 活跃 |
| `available-exchanges` / `available-sectors` / `available-industries` / `available-countries` | - | 维度字典 |
| `company-screener` | marketCapMoreThan, sector, industry, exchange, limit 等 | 条件选股 |
| `industry-classification-search` / `standard-industrial-classification-list` / `all-industry-classification` | - | SIC 行业分类 |

## 公司信息 (Company)

| endpoint | 关键参数 | 说明 |
|----------|---------|------|
| `profile` / `profile-cik` / `sec-profile` | symbol / cik | 公司档案 |
| `company-notes` / `key-executives` / `employee-count` / `historical-employee-count` | symbol | 债券票据 / 高管 / 员工数 |
| `executive-compensation-benchmark` / `governance-executive-compensation` | year / symbol | 高管薪酬 |
| `market-capitalization` / `historical-market-capitalization` / `market-capitalization-batch` | symbol(s), from, to | 市值 |
| `shares-float` / `shares-float-all` | symbol | 流通股 |
| `stock-peers` | symbol | 可比公司 |
| `mergers-acquisitions-latest` / `mergers-acquisitions-search` | page / name | 并购 |

## 行情 (Quote)

| endpoint | 关键参数 | 说明 |
|----------|---------|------|
| `quote` / `quote-short` | symbol | 实时报价 (short 只有价/量) |
| `batch-quote` / `batch-quote-short` | symbols | 批量报价 |
| `stock-price-change` | symbol | 1D/5D/1M/…/10Y 涨跌幅 |
| `aftermarket-quote` / `aftermarket-trade` / `batch-aftermarket-*` | symbol(s) | 盘后 |
| `batch-exchange-quote` | exchange | 整所快照 |
| `batch-{etf,commodity,crypto,forex,index,mutualfund}-quotes` | short | 资产类全量快照 |

## 历史价格 / K线 (Charts)

| endpoint | 关键参数 | 说明 |
|----------|---------|------|
| `historical-price-eod/full` | symbol, from, to | 日线全字段 (OHLCV+vwap+change; **split-adjusted**) |
| `historical-price-eod/light` | symbol, from, to | 日线轻量 (date, price, volume) |
| `historical-price-eod/dividend-adjusted` | symbol, from, to | split + 现金分红复权 OHLC (`adjOpen/adjHigh/adjLow/adjClose`)；只用于收益序列，不是真实成交价 |
| `historical-price-eod/non-split-adjusted` | symbol, from, to | 不复权原始价 |
| `historical-chart/{1min,5min,15min,30min,1hour,4hour}` | symbol, from, to | 分钟/小时线 |

> `dividend-adjusted` 价格禁止再叠加现金分红事件，否则双计。对 `^IXIC` 这类价格指数，该 endpoint 也不会凭空纳入成分股分红，不得称为指数 total return。

## 财务报表 (Financial Statements)

| endpoint | 关键参数 | 说明 |
|----------|---------|------|
| `income-statement` / `balance-sheet-statement` / `cash-flow-statement` | symbol, period, limit | 三大表 (标准化字段) |
| `*-statement-ttm` | symbol | 滚动 12 个月 |
| `*-statement-growth` | symbol, period, limit | 同比增速 |
| `*-statement-as-reported` / `financial-statement-full-as-reported` | symbol, period | 原始披露口径 |
| `latest-financial-statements` | page, limit | 全市场最新披露流 |
| `financial-reports-dates` / `financial-reports-json` / `financial-reports-xlsx` | symbol, year, period | 10-K/10-Q 原文 |
| `revenue-product-segmentation` / `revenue-geographic-segmentation` | symbol, period | 收入分部 |
| `financial-growth` | symbol, period, limit | 财务增长综合 |

> **PIT 提示**: 报表行含 `date` (报告期) / `filingDate` (披露日) / `acceptedDate` — 转 matrix 时 ann_date 用 filingDate, biz_date 用 date。

## 财务指标与估值

| endpoint | 关键参数 | 说明 |
|----------|---------|------|
| `key-metrics` / `key-metrics-ttm` | symbol, period, limit | 关键指标 (PE/ROE/…) |
| `ratios` / `ratios-ttm` | symbol, period, limit | 财务比率全集 |
| `financial-scores` | symbol | Piotroski / Altman-Z |
| `owner-earnings` | symbol | 巴菲特口径盈利 |
| `enterprise-values` | symbol, period, limit | EV |
| `discounted-cash-flow` / `levered-discounted-cash-flow` / `custom-*-discounted-cash-flow` | symbol (+自定义假设) | DCF 估值 |

## 分析师 (Analyst)

| endpoint | 关键参数 | 说明 |
|----------|---------|------|
| `analyst-estimates` | symbol, period, limit | 盈利/营收一致预期 |
| `ratings-snapshot` / `ratings-historical` | symbol, limit | 综合评级 |
| `price-target-summary` / `price-target-consensus` | symbol | 目标价 |
| `grades` / `grades-historical` / `grades-consensus` | symbol, limit | 投行评级变动 |

## 日历与事件 (Calendar)

| endpoint | 关键参数 | 说明 |
|----------|---------|------|
| `earnings` / `earnings-calendar` | symbol / from, to | 财报日与 EPS surprise |
| `dividends` | symbol | 单标的全历史分红事件；AQH 只发 `symbol`，本地按日期窗口过滤 |
| `dividends-calendar` | from, to | 按日期窗口查询的分红日历 |
| `splits` / `splits-calendar` | symbol / from, to | 拆股 |
| `ipos-calendar` / `ipos-disclosure` / `ipos-prospectus` | from, to | IPO; ★ `ipos-disclosure` 忽略 page/limit, 单次请求即窗内全量 (2026-10-07 实测) |
| `economic-calendar` | from, to | 宏观数据发布日历 |

> `dividends` 的关键返回字段为 `date` (ex-date)、`recordDate`、`paymentDate`、`declarationDate`、`adjDividend`、`dividend`、`yield`、`frequency`。`adjDividend` 是与 split-adjusted 股价/当前股数口径配对的每股现金额；provider 历史快照没有版本化 ann_date，不可直接当 PIT 信号。

## 电话会纪要 (Transcripts)

| endpoint | 关键参数 | 说明 |
|----------|---------|------|
| `earning-call-transcript` | symbol, year, quarter | 单场全文 |
| `earning-call-transcript-latest` / `-dates` / `earnings-transcript-list` | page / symbol | 索引 |

## 新闻 (News)

| endpoint | 关键参数 | 说明 |
|----------|---------|------|
| `news/stock` / `news/crypto` / `news/forex` | symbols, from, to, page, limit | 按标的新闻 |
| `news/{stock,crypto,forex,general,press-releases}-latest` | page, limit | 最新流 |
| `news/press-releases` | symbols, page | 公司公告 |
| `fmp-articles` | page, limit | FMP 自产文章 |

## 宏观经济 (Economics)

| endpoint | 关键参数 | 说明 |
|----------|---------|------|
| `economic-indicators` | name (GDP / CPI / unemploymentRate / federalFunds …), from, to | 美国宏观指标 |
| `treasury-rates` | from, to | 各期限美债利率 |
| `market-risk-premium` | - | 各国风险溢价 |

## 指数与成分 (Indexes)

| endpoint | 关键参数 | 说明 |
|----------|---------|------|
| `index-list` | - | 全球指数清单 |
| `sp500-constituent` / `nasdaq-constituent` / `dowjones-constituent` | - | 现任成分 |
| `historical-{sp500,nasdaq,dowjones}-constituent` | - | 成分变更历史 (PIT 成分股) |

## 板块/行业表现 (Market Performance)

| endpoint | 关键参数 | 说明 |
|----------|---------|------|
| `sector-performance-snapshot` / `industry-performance-snapshot` | date, exchange | 当日板块/行业涨跌 |
| `historical-sector-performance` / `historical-industry-performance` | sector/industry, from, to | 历史 |
| `sector-pe-snapshot` / `industry-pe-snapshot` / `historical-{sector,industry}-pe` | date / from, to | 板块估值 |
| `biggest-gainers` / `biggest-losers` / `most-actives` | - | 榜单 |

## 技术指标 (Technical Indicators)

`technical-indicators/{sma,ema,wma,dema,tema,rsi,standarddeviation,williams,adx}`
参数: `symbol`, `periodLength`, `timeframe` (1min…1day), `from`, `to`
> P1 提醒: 因子研究不消费 FMP 预算指标, 应取原始价量自算; 此类 endpoint 仅用于快速核对。

## ETF 与基金 (ETF & Funds)

| endpoint | 关键参数 | 说明 |
|----------|---------|------|
| `etf/info` / `etf/holdings` | symbol | ETF 档案 / 持仓 |
| `etf/asset-exposure` / `etf/sector-weightings` / `etf/country-weightings` | symbol | 暴露分解 |
| `funds/disclosure` / `funds/disclosure-dates` / `funds/disclosure-holders-*` | symbol / cik | 基金披露 |

## 机构持仓 13F (Institutional Ownership)

| endpoint | 关键参数 | 说明 |
|----------|---------|------|
| `institutional-ownership/latest` | page, limit | 最新 13F 流 |
| `institutional-ownership/extract` | cik, year, quarter | 单家机构持仓明细 |
| `institutional-ownership/dates` | cik | 披露期 |
| `institutional-ownership/extract-analytics/holder` / `holder-performance-summary` / `holder-industry-breakdown` / `industry-summary` / `symbol-positions-summary` | cik / symbol, year, quarter | 分析视图 |

## 内部人交易 (Insider Trading)

| endpoint | 关键参数 | 说明 |
|----------|---------|------|
| `insider-trading/search` | symbol, page, limit | 按标的检索 |
| `insider-trading/latest` / `insider-trading/reporting-name` / `insider-trading/statistics` | page / name / symbol | 最新流 / 按人 / 统计 |
| `insider-trading-transaction-type` | - | 交易类型字典 |
| `acquisition-of-beneficial-ownership` | symbol | 13D/13G 举牌 |

## 国会交易 (Senate / House)

`senate-latest` `senate-trades` `senate-trades-by-name` / `house-latest` `house-trades` `house-trades-by-name`
参数: symbol / name / page

## SEC 文件 (SEC Filings)

| endpoint | 关键参数 | 说明 |
|----------|---------|------|
| `sec-filings-search/{symbol,cik,form-type}` | symbol/cik/formType, from, to, page | 检索 filing |
| `sec-filings-8k` / `sec-filings-financials` | from, to, page | 8-K / 财务类 filing 流 |
| `sec-filings-company-search/{symbol,cik,name}` | 对应键 | 公司注册信息 |

## ESG / COT / 募资

| endpoint | 关键参数 | 说明 |
|----------|---------|------|
| `esg-disclosures` / `esg-ratings` / `esg-benchmark` | symbol / year | ESG |
| `commitment-of-traders-report` / `-analysis` / `-list` | symbol, from, to | CFTC 持仓报告 |
| `crowdfunding-offerings{,-latest,-search}` / `fundraising{,-latest,-search}` | cik / name / page | 众筹与私募 |

## 市场时间 (Market Hours)

`exchange-market-hours` (exchange) / `all-exchange-market-hours` / `holidays-by-exchange` (exchange, from, to)

## Bulk 批量 (返回 CSV, 用 fmp_fetch.py --raw-csv)

`profile-bulk` `rating-bulk` `dcf-bulk` `scores-bulk` `price-target-summary-bulk` `etf-holder-bulk` `upgrades-downgrades-consensus-bulk` `key-metrics-ttm-bulk` `ratios-ttm-bulk` `income-statement-bulk` `income-statement-growth-bulk` `balance-sheet-statement-bulk` `balance-sheet-statement-growth-bulk` `cash-flow-statement-bulk` `cash-flow-statement-growth-bulk` `eod-bulk` `earnings-surprises-bulk` `peers-bulk`
参数: 多为 `part=0..N` 或 `year`+`period` / `date`; 单响应可达数百 MB, 拉之前先 ASK 用户确认落盘去向。
