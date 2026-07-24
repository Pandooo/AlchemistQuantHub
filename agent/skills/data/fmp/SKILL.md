---
name: fmp
description: "Financial Modeling Prep (FMP) 数据访问 skill。用于通过 FMP stable REST API 或官方远程 MCP 获取全球行情、历史价格、公司财务、财务指标、分析师预期、新闻、宏观、ETF/基金、13F、SEC filing 等数据；支持验证 FMP API key、检索 symbol、预览 endpoint、落 raw 分区，以及为 MCP 客户端生成连接方式。触发词：/auto-data:fmp、FMP、Financial Modeling Prep、financialmodelingprep、美股财报、全球行情、FMP MCP。插件：auto-data。"
---

# auto-data:fmp

## 定位

FMP 是外部 SaaS 数据源。优先用于全球资产即席查询、标的符号确认、FMP endpoint 探测、轻量 raw 落地；若结果要进入因子/策略/Web 正式消费，必须继续走 AQH 的 raw → matrix 流程，不能直接从 FMP response 或 `.data/raw/fmp/` 消费。

## Dataset 命名

- source: `fmp`
- FMP 全集 raw dataset: `fmp`，用于承载 FMP 跨资产全集数据，后续可包含海外股票、ETF、指数、外汇、加密、商品等
- 美股日度行情 dataset: `us_acs_eod`
- 美股股票基本信息 dataset: `us_acs_info`
- 美股日度历史市值 dataset: `us_acs_mkt_cap`
- 美股三所交易日历事实 dataset: `us_exchange_calendar`
- 美股现金分红事件 dataset: `us_acs_dividend_event`（`dividends` 全历史事件，用于 RQAlpha 现金入账）
- 美股 PIT 生命周期事件 dataset: `us_acs_lifecycle_event`（FMP 候选/filing 索引 + 同 accession SEC 原文证据）
- FMP 当前全球指数目录 snapshot: `global_index_info` (`index-list`)
- 全球 benchmark 日线 dataset: `global_benchmark_eod`（`global_index_info` 全 symbol ∪ 显式代理；当前显式代理为 `SOXX`）
- 分红复权 benchmark 日线 dataset: `global_benchmark_dividend_adjusted_eod`（仅 `^IXIC` + `SOXX`）

行情数据集命名与米筐等源保持 region/asset/category 语义对齐。正式落 raw 时使用 `.data/raw/fmp/<dataset>/...`，例如 `.data/raw/fmp/us_acs_eod/`。

官方当前口径:

- REST base URL: `https://financialmodelingprep.com/stable/`
- 认证: 每个请求追加 `apikey`
- 远程 MCP: `https://financialmodelingprep.com/mcp?apikey=YOUR_FMP_API_KEY`
- 详细 endpoint 速查见 `references/api_endpoints.md`; 参数不确定时再查官方 API viewer。

## 凭证

凭证加载由 `data/pipeline/clients/fmp_client.py` 统一处理，禁止在外层拼接或打印带 key 的 URL。

优先级:

1. `config/settings.yaml` 的 `data_sources.fmp.api_key`
2. `data_sources.fmp.api_key_env` 指定的环境变量，默认 `FMP_API_KEY`

只在本地 ignored 配置或环境变量中放真实 key；提交到仓库的文档和示例只能写占位符。

## 常用命令

先验证 key 与套餐权限:

```bash
.venv/bin/python3 agent/skills/data/fmp/scripts/fmp_probe.py
.venv/bin/python3 agent/skills/data/fmp/scripts/fmp_probe.py --full
```

先确认 symbol，再取数:

```bash
.venv/bin/python3 agent/skills/data/fmp/scripts/fmp_search.py "apple" --limit 10
.venv/bin/python3 agent/skills/data/fmp/scripts/fmp_search.py 600519 --mode symbol
.venv/bin/python3 agent/skills/data/fmp/scripts/fmp_search.py "腾讯" --exchange HKSE
```

预览任意 stable endpoint:

```bash
.venv/bin/python3 agent/skills/data/fmp/scripts/fmp_fetch.py \
  --endpoint historical-price-eod/full \
  --params symbol=AAPL from=2024-01-01 to=2024-12-31
```

多标的合并输出到临时文件:

```bash
.venv/bin/python3 agent/skills/data/fmp/scripts/fmp_fetch.py \
  --endpoint ratios --params period=annual limit=10 \
  --symbols AAPL,MSFT,NVDA \
  --output /tmp/fmp_ratios.parquet
```

分页类 endpoint:

```bash
.venv/bin/python3 agent/skills/data/fmp/scripts/fmp_fetch.py \
  --endpoint news/stock --params symbols=AAPL limit=100 \
  --paginate --max-pages 5 --output /tmp/fmp_aapl_news.parquet
```

Bulk CSV endpoint:

```bash
.venv/bin/python3 agent/skills/data/fmp/scripts/fmp_fetch.py \
  --endpoint ratios-ttm-bulk --params part=0 \
  --raw-csv /tmp/fmp_ratios_ttm_part0.csv
```

验证/拉取美股基础信息与日度行情。默认 universe 为 NASDAQ/NYSE/AMEX 的 US common stocks，不含 ETF/Fund，并用名称/后缀启发式排除明显的单位、权证、权利、优先证券、债券/票据、基金等非普通股候选；包含 inactive，并补 `delisted-companies` 以降低幸存者偏差:

```bash
.venv/bin/python3 agent/skills/data/fmp/scripts/fmp_us_eod.py \
  --from 2005-01-01 --to 2026-07-09 \
  --mode auto --symbol-workers 4
```

只落基本信息:

```bash
.venv/bin/python3 agent/skills/data/fmp/scripts/fmp_us_eod.py \
  --from 2005-01-01 --to 2026-07-09 \
  --info-only --refresh-info
```

刷新 NASDAQ/NYSE/AMEX 官方休市/早收市事实与基础信息 provider 字段:

```bash
.venv/bin/python3 -m data.pipeline.sources.fmp.cli update us_exchange_calendar
.venv/bin/python3 -m data.pipeline.sources.fmp.cli update us_acs_info
```

首次落地 FMP 当前全部指数及显式 benchmark proxy 的 2010 至动态当前水位 EOD 全字段：

```bash
.venv/bin/python3 -m data.pipeline.sources.fmp.cli run global_index_info --force
.venv/bin/python3 -m data.pipeline.sources.fmp.cli run global_benchmark_eod
```

`global_benchmark_eod` 必须使用同一命令恢复中断，禁止加 `--replace`：它逐 symbol 合并年度分区，replace 会让后提交 symbol 覆盖同年其他 symbol。日常增量统一执行 `update`；管线按 `depends_on` 先刷新目录，再按逐 symbol 水位更新 EOD，新进入目录的 symbol 从 2010-01-01 全量回填。

`global_index_info` 是当前 FMP `index-list` 的严格 snapshot，每次原子 replace；已从目录消失的 symbol 不再保留在 snapshot，但已经提交的 EOD raw 历史绝不删除。目录不等价于“2010 年以来全部已退役指数”，该幸存者边界必须写入文档。

`global_benchmark_eod/fetch_manifest.json` 是正式完成门：绑定 endpoint、冻结 queryTo、universe SHA、逐 symbol queryFrom、八个必需行情字段（`open/high/low/close/volume/change/changePercent/vwap`）与中继 run contract；记录 completed/empty/error、raw 行数、日期范围以及有限 `close` 的行数和起止日期。任一非空响应缺必需字段时该 symbol 必须报错，provider 额外字段仍原样保留。非 required symbol 的确认空响应可记为 `PASS_WITH_EMPTY` 质量状态；required `^IXIC` 与 `SOXX` 必须以有限 `close` 从 2010 起点附近覆盖到当前水位附近，否则整体 FAILED。`SOXX` 始终标注为 PHLX Semiconductor/SOX 的 ETF proxy，不得称为精确 SOX。

首次落地美股现金分红与两个正式 benchmark 的分红复权行情：

```bash
# us_acs_info snapshot 必须已存在，它是分红拉取的 symbol universe
.venv/bin/python3 -m data.pipeline.sources.fmp.cli run us_acs_dividend_event
.venv/bin/python3 -m data.pipeline.sources.fmp.cli run global_benchmark_dividend_adjusted_eod

# raw 门通过后才构建 matrix
.venv/bin/python3 -m quant_core.matrix build fmp_us_acs_dividend_event
.venv/bin/python3 -m quant_core.matrix build fmp_global_benchmark_dividend_adjusted_eod_1d_close
```

未完成的 symbol run 用原 `run` 命令中继，日常刷新分别执行 `update us_acs_dividend_event` 与 `update global_benchmark_dividend_adjusted_eod`；禁止为了“干净重跑”使用 `--replace` 覆盖旧分区或中继证据。

`us_exchange_calendar` 每次必须完整刷新，不能用“最新 holiday 减 overlap”做增量：它是稀疏例外表，供应商撤销旧记录时 merge 无法传播删除语义。年度 parquet 主键为 `(queryExchange, date)`；`market_hours.json` 与 `fetch_manifest.json` 是原子 sidecar，不参与 parquet schema 检查。

Calendar session 语义固定为：单所 `工作日 - {isClosed=True}`，NASDAQ/NYSE/AMEX 全市场取三所并集。`isClosed=<NA>, isFullyClosed=False` 表示早收市，必须保留为 session；严禁把 nullable boolean 的缺失值填成 `False` 后冒充 provider 事实。

`us_acs_info` 必须通过 `merge_us_acs_info_sources` 字段级合并：重叠 symbol 的身份/分类字段取 `company-screener`，`ipoDate/delistedDate` 优先取 `delisted-companies`，并记录字段 source。日期只表示 FMP provider-reported 状态，不是交易所或 SEC 官方停牌/退市日。

## 现金分红与分红复权 benchmark

### `us_acs_dividend_event`

- 用途：为 split-adjusted、未含现金分红的美股 OHLCV 回测补入真实现金分红；不是 alpha 信号。
- 入口：`run/update us_acs_dividend_event`，universe 固定读 `us_acs_info/snapshot.parquet`，正式运行逐 symbol 记录 completed/empty/error 与 universe SHA。
- 请求形状：FMP `dividends` 只发 `symbol`，**每个 symbol 一次请求全历史，再在本地按 `queryFrom..queryTo` 过滤**。manifest 中的查询窗口是本地保留范围，不得误称为 provider 已按 `from/to` 裁剪，也不得对同一 symbol 再做分年远端请求。
- raw 关键字段：`symbol/date(ex-date)/recordDate/paymentDate/declarationDate/adjDividend/dividend/yield/frequency`；主事件 `date` 严格解析，可选日期中的 provider 未知哨兵 `0001-01-01`/`0000-00-00` 规范化为空，`adjDividend` 必须为有限非负数。去重键绑定 symbol、四个日期及两个 dividend 金额。
- raw 门：`fetch_manifest.json` 必须绑定 endpoint/query window/universe SHA/必需字段，且 resolved=completed+empty、error=0；required `AAPL/MSFT` 必须有有限 `adjDividend` 且最新事件距动态水位不超过配置容差。
- matrix 输出：`fmp_us_acs_dividend_event` 是 RQAlpha `DividendConfig` 直接消费的 RangeIndex 事件长表。它以 ex-date 前一个官方 US session 作 `book_closure_date`，将 provider `paymentDate` 向后对齐到首个官方 session，现金使用 split-adjusted `adjDividend`，`round_lot=1`。
- PIT/消费限制：provider 返回的是当前所见历史事件快照，无版本化 ann_date；只可在 ex-date 用于已实现的公司行为记账，禁止用 `declarationDate`、未来分红或 provider 修订做 PIT 信号。输出是 gross before-tax cash，不模拟预扣税；同 symbol 未支付应收不得重叠，同 ex-date 的 payable 必须唯一，否则 matrix fail-closed。
- 双计禁止：该现金事件只能与 split-adjusted、非 dividend-adjusted 股票价格配对，且不再传 split event。禁止与 `historical-price-eod/dividend-adjusted`、total-return/adjusted-close 或其他已内含现金分红的价格同时消费。

### `global_benchmark_dividend_adjusted_eod`

- 用途：给正式 benchmark 收益对比提供分红复权 close，不用于真实成交或个股现金入账。
- 远端与范围：仅 `^IXIC` 与 `SOXX`，从 2010-01-01 到动态当前水位；走 `historical-price-eod/dividend-adjusted?symbol&from&to`，按 12 年窗口分段，不是 `dividends` 的“一次全历史后本地过滤”形状。
- raw 关键字段：`symbol/date/adjOpen/adjHigh/adjLow/adjClose/volume`；`fetch_manifest.json` 必须对两个 required symbol 完整对账，有限 `adjClose` 必须覆盖 2010 起点和当前水位附近。
- matrix 输出：`fmp_global_benchmark_dividend_adjusted_eod_1d_close`，只保留 `adjClose`，`ann_date==biz_date==provider date`，不填充。
- 消费限制：复权绝对价格不是当时可成交价，只可用于区间收益。`SOXX` 始终是 PHLX Semiconductor/SOX ETF proxy；`^IXIC` 本身是价格指数，即使走该 endpoint 也不会获得成分股现金分红的 total return。若用该 matrix 作 benchmark，不得另加 benchmark 现金分红。

## 美股生命周期事件（方案 A）

FMP 仍是候选发现、SEC filing 索引和 EOD 交叉验证入口，但不能单独充当历史退市状态事实源：`delistedDate`、`isActivelyTrading` 是当前 provider 快照且没有可证明的 `ann_date`，最后一个有限 EOD 也无法区分停牌、转板、退市、证券类型错误或 provider 缺数。把这些字段直接铺成历史状态会引入未来信息。

正式生命周期链路固定为：

1. 用 FMP `us_acs_info`、provider 名称/五字符 symbol 与 EOD 异常发现宽松候选；候选规则只决定“查谁”，不直接生成历史状态。
2. 用 FMP `sec-filings-search/symbol` 定位 filing，并下载同一 `source_accession` 指向的 SEC 原文字节；事件含义、官方证券名称和明确生效日必须由原文确认。
3. `acceptedDate` 仅保留为可空审计字段，不回填或前移可见日；PIT `ann_date` 必须逐行等于公开 `filingDate`。
4. `review_required` 只能由 raw 数据集内 append-only `review_ledger.jsonl` 人工审核账本裁定。账本记录必须绑定 `(symbol, source_accession, event_type, source_sha256)`，并保留原解析状态、审核人、审核时间、理由与账本/单条记录 SHA；`decision` 仅允许 `no_exit/exit_candidate/non_common`，且按事件类型限制。缺记录、重复 key、孤儿记录、SHA 不符或裁定字段不完整一律 fail-closed，raw manifest 和 matrix 均不得 PASS。
5. `exit_signal` 仅在 `next_official_us_session(ann_date) < effective_suspend_date` 时于该 next session 置 `1`；若 next session 已是生效日，则不伪造成交。`non_primary` 从明确停牌/摘牌生效日起置 `1`；`non_common` 从 SEC 公开 filingDate 起置 `1`。未知状态保持 `NaN`，不得填 `0`。

SEC.gov Fair Access 要求请求带可联系的描述性 User-Agent；这不是登录凭证，也不用于 FMP 请求。只在运行环境设置，不把真实联系方式写进代码、日志或仓库：

```bash
export SEC_USER_AGENT="AQH research ops@example.com"
.venv/bin/python3 -m data.pipeline.sources.fmp.cli run us_acs_lifecycle_event
```

同一命令用于断点恢复，禁止用 FMP 静态 `delistedDate`、当前 active flag 或未来最后有限行情日替代失败/未裁定证据。正式门禁要求 candidate/source universe SHA 可审计、resolved/completed/empty/error 对账、`review_required=0`、SEC 原文字节逐文件 SHA-256 一致、required `HGEN/GMBLZ` 覆盖以及 manifest `PASS`。manifest 还必须分别记录 acceptedDate present/missing（并声明 audit-only）、parser review/resolved/unresolved、ledger filename/SHA/entry SHA、实际应用 entry SHA 与重写年度；这些审计字段缺失或不一致不得降级为 warning。

两个固定回归锚点：

- `HGEN`：accepted 仅作审计；公开 filingDate 为 2023-07-25，primary-listing suspension 于 2023-07-26 生效。严格 T+1 已落在生效日，因此不生成提前退出信号；`non_primary` 从 2023-07-26 生效。
- `GMBLZ`：SEC 官方 security title 确认为 warrant，生成 `non_common`，不得因其曾混入普通股候选而继续当普通股消费。

raw 门通过后，仅通过 `/auto-data:matrix` 的 class-base 入口构建 `fmp_us_acs_lifecycle_1d_exit_signal`；该类一次生成三张 matrix：

- `fmp_us_acs_lifecycle_1d_exit_signal`
- `fmp_us_acs_lifecycle_1d_non_primary`
- `fmp_us_acs_security_1d_non_common`

三张 matrix 均只能取值 `1/NaN`。消费前必须分别阅读同名 `.md`，不得从 lifecycle raw 直接回测。

正式刷新使用既有 snapshot 的精确 symbol freeze，禁止静默扩张或收缩候选池。对冻结集合中的每个 symbol，选行优先级固定为：

1. `current_filtered`：当前 endpoint 合并行仍通过普通股过滤；
2. `current_unfiltered_preserved`：当前 endpoint 仍返回该 symbol，但本次分类器把它排除；保留当前行及其最新 provider 字段，不因分类漂移丢失冻结标的；
3. `existing_snapshot_carry_forward`：当前 endpoint 完全缺失该 symbol；原样沿用既有 snapshot 行。

三类来源的完整 symbol 清单、计数与规范化 symbol 集 SHA-256 必须写入 `snapshot_meta.json#universeFreeze`，并与冻结集合及已提交 refilter manifest 的 `allowed_symbols_sha256` 精确对账，不能只校验行数。旧 snapshot 早于日期 provenance 字段时，carry 行的非空日期不得猜成某个 endpoint；对应空 source 必须逐 symbol+field 记录到 `legacy_provenance_gaps(reason=pre_provenance_snapshot)`，且只能出现在 `existing_snapshot_carry_forward` 集合。legacy ISO 日期字符串与当前 datetime 合并时只允许做等值、日级 datetime normalization；数值日期、非法字符串或任何会引入邻日/时区偏移的值必须 fail-closed。`profile`、`quote`、`actively-trading-list`、`symbol-change` 等 endpoint 仅用于停牌、退市、换码或 provider 异常的交叉验证；不得把 profile/quote 字段合并进 `us_acs_info` raw，也不得据此改动冻结 symbol 集合。

## 日线拉取粒度

FMP 有两条不同路线:

- 全市场 / 全资产 bulk: `eod-bulk?date=YYYY-MM-DD`，官方口径是“specific date”，只能按单个交易日取全量横截面；没有稳定文档支持 `from/to` 的月度或年度 bulk。
- 单标的历史: `historical-price-eod/full?symbol=...&from=YYYY-MM-DD&to=YYYY-MM-DD`，支持按 symbol 拉月度/年度区间。

对 `us_acs_eod` 这类全市场数据，按区间长度路由:

- 若交易日数 `> 250 * 15`，使用 symbol 路由: 逐标的调用 `historical-price-eod/full?symbol=...&from=...&to=...`，标的内部按 `--symbol-window-years` 日期窗口分段，先落 `_symbol_cache`，再 stitch 成 `{year}.parquet`。默认窗口为 12 年，用于规避 FMP 单次响应 5000 行上限；长跑可用 `--symbol-workers 4` 受控并发，state 仍由主线程统一写入。
- 若交易日数 `<= 250 * 15`，使用 date 路由: 逐交易日调用 `eod-bulk?date=...`，按 `us_acs_info` universe 过滤，再 stitch 成 `{year}.parquet`。

理由: 15 年约 `250*15≈3750` 个交易日，与 4000+ 美股数量相当；长历史按标的循环更有性价比，短历史按交易日 bulk 更有性价比。

长跑运维时若需要先完成 cache、再人工检查 universe 或 stitch 口径，使用 `--no-stitch` 断点续跑；确认后再运行 `--stitch-only`。`--stitch-only` 会按当前 `us_acs_info` 的 symbol 集过滤 `_symbol_cache`，所以旧 cache 中的非 universe 标的不会写入年度 parquet。

`global_benchmark_eod` 固定走单标的历史路线，保留 `historical-price-eod/full` 返回的 `open/high/low/close/volume/change/changePercent/vwap` 等全部原始字段。全球混合市场 raw/matrix 使用 provider date，不套用美国交易日历，不跨市场填充；matrix 保留全 symbol 列，消费端才筛选具体 benchmark。

`us_acs_dividend_event` 不走 EOD 日期窗口：远端 `dividends` 对每个 symbol 只请求一次全历史，然后本地按查询窗口过滤并落年度分区。`global_benchmark_dividend_adjusted_eod` 仍属于单标的 EOD 路线，使用服务端 `from/to` 与 12 年分段。

## 工作流

1. 判断用户需求属于检索、预览、raw 落地还是 MCP 接入。
2. 对公司名、中文名、ISIN、CIK、市场后缀不确定的需求，先跑 `fmp_search.py`；不要猜 symbol。
3. endpoint 或字段不确定时，先读 `references/api_endpoints.md`，再用小范围日期和 `limit` 预览。
4. 只做即席查询时，把结果落 `/tmp` 或直接预览；不要污染 `.data/`。
5. 需要落 `.data/raw/fmp/` 时，先向用户确认 dataset 名、覆盖资产/字段/日期范围、是否后续建 matrix。
6. raw 落地使用 `fmp_fetch.py --output-dir .data/raw/fmp/<dataset> --date-col <col> --dedup-keys <keys>` 按年分区。
   已注册的 `global_index_info/global_benchmark_eod/global_benchmark_dividend_adjusted_eod/us_acs_dividend_event/us_acs_lifecycle_event/us_exchange_calendar/us_acs_info/us_acs_eod/us_acs_mkt_cap` 优先使用 `data.pipeline.sources.fmp.cli`，不要另写拉取脚本。
7. raw 写入后必须补齐 `.data/raw/fmp/README.md`、`.data/raw/fmp/FIELD_INDEX.md` 与对应 dataset README，并遵循 `.data` Obsidian wiki-link 规范。
8. 要正式消费时，路由 `/auto-data:matrix` 写 `matrix/fmp/*.py` 的 `BaseMatrix` 类并构建 matrix；禁止从 FMP raw 或临时输出直接供因子/策略使用。
9. 完成 forward 后，至少执行一次 align/dq 或明确记录未执行原因；数据问题导致的区间/字段/窗口妥协必须停下来问用户。

## MCP 接入

FMP 官方已提供远程 MCP。若用户要求把 FMP 接到 MCP-compatible client，使用下列 URL 模板，并从 `data/pipeline/clients/fmp_client.py` 的凭证来源取 key:

```text
https://financialmodelingprep.com/mcp?apikey=YOUR_FMP_API_KEY
```

不要把完整 URL 写进日志、文档或最终回复。当前 AQH 内部默认通过本 skill 的 REST 脚本取数；只有用户明确要求 MCP client 配置时才走 MCP 路径。

## 输出

- 预览: stdout 的 shape、columns、head
- 单文件: `.json` / `.csv` / `.parquet`
- raw 分区: `.data/raw/fmp/<dataset>/<year>.parquet`
- calendar sidecar: `.data/raw/fmp/us_exchange_calendar/{market_hours,fetch_manifest}.json`
- global index snapshot sidecar: `.data/raw/fmp/global_index_info/snapshot_meta.json`
- global benchmark gate: `.data/raw/fmp/global_benchmark_eod/fetch_manifest.json`
- dividend-adjusted benchmark gate: `.data/raw/fmp/global_benchmark_dividend_adjusted_eod/fetch_manifest.json`
- US cash-dividend gate: `.data/raw/fmp/us_acs_dividend_event/fetch_manifest.json`
- lifecycle gate: `.data/raw/fmp/us_acs_lifecycle_event/fetch_manifest.json`
- lifecycle SEC evidence: `.data/raw/fmp/us_acs_lifecycle_event/source_bytes/<source_sha256>.txt`
- MCP: 只给连接方法或 masked URL，不回显真实 key
