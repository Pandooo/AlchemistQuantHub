---
name: fmp
description: "Financial Modeling Prep (FMP) 数据访问 skill。用于通过 FMP stable REST API 或官方远程 MCP 获取全球行情、历史价格、公司财务、财务指标、分析师预期、新闻、宏观、ETF/基金、13F、SEC filing 等数据；支持验证 FMP API key、检索 symbol、预览 endpoint、落 raw 分区，以及为 MCP 客户端生成连接方式。触发词：/auto-data:fmp、FMP、Financial Modeling Prep、financialmodelingprep、美股财报、全球行情、FMP MCP。插件：auto-data。"
---

# auto-data:fmp

## 委托绿联 NAS 日更 (2026-09-18 上线)

FMP 是美股源, 更新窗口在美东收盘后 (北京时间凌晨) —— 正是本机最可能关着的时候。
所以拉取委托给常开的绿联 NAS, 本机只负责取回。

```
FMP API ──[NAS systemd timer, Tue-Sat 06:30]──→ /volume2/market/fmp/
                                                     │
                                               [ugreen pull 增量]
                                                     ↓
                                   本地 .data/raw/fmp/ (真实目录) ──→ matrix
```

### 部署 / 运维

```bash
S=agent/skills/data/fmp/scripts/deploy_to_nas.py
.venv/bin/python3 $S check      # 探 NAS 环境 (只读)
.venv/bin/python3 $S deploy     # 建骨架 + 传代码 + 合并配置 + 写日更入口
.venv/bin/python3 $S smoke      # 冒烟: 依赖/配置/status (不打 API)
.venv/bin/python3 $S timer      # 装 systemd user timer
.venv/bin/python3 $S run-once   # 立刻手动跑一次 (真打 API)
```

### 本机取回

```bash
S=agent/skills/data/ugreen/scripts/ugreen_nas.py
.venv/bin/python3 $S pull fmp .data/raw/fmp                 # 增量取回 (走 rsync daemon)
.venv/bin/python3 $S verify .data/raw/fmp fmp --sample 30   # 一致性校验
```

### 三条必须知道的约束

**① NAS 是纯取数节点, 不写 raw_registry。** 入口脚本里 `export AQH_RAW_REGISTRY=off`。
raw_registry 记的是「本工作区有哪些数据集可消费」, 属于**消费侧**的账; NAS 上没有
`quant_core`, 真让它注册也只会写进一个没人读的本地 sqlite。本机跑时**不要**设这个开关 ——
那边 quant_core 缺失属于真故障, 必须硬报错。

**② 日更逐个数据集跑, 不用 `cli update` 的全量模式。** `update_all` 遇到第一个失败就
整轮中止; 实测 FMP 的 `mergers-acquisitions-latest` 会返回两条**逐字段完全相同**的记录
(CFG-PD, 2021-09-16), 管线对事件键重复 fail-closed —— 本机跑同一命令报一模一样的错,
是供应商数据问题, 但它会让其余 21 个数据集全都不更新。交互式仍用 `update_all` 的严格
语义, 无人值守的日更必须能带伤前进, 末尾汇总失败清单并以失败个数作退出码。

**③ 配置是合并式写入。** 工作区 `aqh_worker` 由 fmp / ricequant / tinysoft 共用,
`deploy` 只增改 `data_sources.fmp` 段, 整体覆盖会抹掉别人的凭据 (表现为对方日更静默失败)。

> 上游细节与踩坑清单见 [[../ricequant/references/nas_delegation|米筐委托 NAS 部署实录]] ——
> venv 的 ensurepip 缺失、pandas 版本漂移、普通用户无 crontab、unit 权限位等
> 都已在那份实录里记过, FMP 这次直接复用了同一个 venv, 没有重复踩。

## 定位

FMP 是外部 SaaS 数据源。优先用于全球资产即席查询、标的符号确认、FMP endpoint 探测、轻量 raw 落地；若结果要进入因子/策略/Web 正式消费，必须继续走 AQH 的 raw → matrix 流程，不能直接从 FMP response 或 `.data/raw/fmp/` 消费。

## Dataset 命名

- source: `fmp`
- FMP 全集 raw dataset: `fmp`，用于承载 FMP 跨资产全集数据，后续可包含海外股票、ETF、指数、外汇、加密、商品等
- 美股日度行情 dataset: `us_acs_eod`
- 美股未复权日度行情 dataset: `us_acs_eod_non_split_adjusted`
- 美股股票基本信息 dataset: `us_acs_info`
- 美股全证券当前快照 dataset: `us_security_master_snapshot`
- 美股 Profile Bulk 当前身份快照 dataset: `us_security_profile_snapshot`
- 美股日度历史市值 dataset: `us_acs_mkt_cap`
- 美股三所交易日历事实 dataset: `us_exchange_calendar`
- 美股现金分红事件 dataset: `us_acs_dividend_event`（`dividends-calendar` 全市场短窗事件，用于 RQAlpha 现金入账与现金全收益）
- 全市场股本比例事件 dataset: `global_split_event`（`splits-calendar`，用于本地价格与量股复权因子）
- 全市场 ticker 变更事件 dataset: `global_symbol_change_event`（`symbol-change`，用于识别 ticker 复用/换码候选，不充当永久证券 ID）
- 美股 PIT 生命周期事件 dataset: `us_acs_lifecycle_event`（FMP 候选/filing 索引 + 同 accession SEC 原文证据）
- FMP 当前全球指数目录 snapshot: `global_index_info` (`index-list`)
- 全球 benchmark 日线 dataset: `global_benchmark_eod`（`global_index_info` 全 symbol ∪ 显式代理；当前显式代理为 `SOXX`）
- 跨资产日线 dataset: `global_multiasset_eod`（config 显式 `symbols` 清单 24 个: XAUUSD/XAGUSD/GCUSD/SIUSD/CLUSD/BZUSD/HGUSD/USDCNH/USDJPY/BTCUSD/ETHUSD/000660.KS/005930.KS/0700.HK/1810.HK/9988.HK + 美股 ADR ASML/TSM/ARM/NBIS/NVO/BIDU/PDD/BABA；matrix `fmp_global_multiasset_eod_1d_{open,high,low,close,volume}`；加标的 = 改清单 → `run` 回填 → matrix `build --force`（秒级））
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

日常短区间价格增量优先走 FMP `eod-bulk` 按交易日批量获取，避免对全部 symbol 逐只请求；`--from` 固定取 raw 水位前 5 个自然日，和既有年度分区按 `(symbol,date)` 合并，新批次覆盖重叠日，历史行不得删除：

```bash
.venv/bin/python3 agent/skills/data/fmp/scripts/fmp_us_eod.py \
  --from <last_raw_date_minus_5d> --to <today> \
  --mode date --eod-only
```

`mode=date` 的 finalize 必须使用 `merge_existing=True` 并经临时文件原子替换当年分区；禁止把短区间 parts 直接覆盖全年 parquet。长历史初始化仍走 `mode=symbol` 全量 stitch。

未复权行情使用同一脚本的 `--price-basis nominal`，远端固定为
`historical-price-eod/non-split-adjusted`。FMP 原生列名虽为
`adjOpen/adjHigh/adjLow/adjClose`，该端点语义仍是原始成交价格；不得因字段名
再次做拆股逆变换。首次按 symbol 双窗口抓取，逐 symbol 缓存并记录请求覆盖区间；
日更只从缓存水位回看 `--incremental-overlap-days`，不会重拉二十年。

```bash
# 首次 2005+ 建库，可中断续传；完成后按 200-symbol batch 拼成年分区
.venv/bin/python3 agent/skills/data/fmp/scripts/fmp_us_eod.py \
  --price-basis nominal --mode symbol --from 2005-01-01 --to <today> \
  --eod-only --symbol-workers 16

# 新交易日日更：相同命令与新 --to；缓存自动把每只股票收敛为短 overlap 请求
.venv/bin/python3 agent/skills/data/fmp/scripts/fmp_us_eod.py \
  --price-basis nominal --mode symbol --from 2005-01-01 --to <today> \
  --eod-only --symbol-workers 16
```

全证券当前分类与 ADR/身份对照分两步严格 replace：先用 FMP 官方
`profile-bulk?part=0..3` 完整四分片作为当前底表，再合并 `delisted-companies`
构建 `us_security_master_snapshot`，保留 ETF/Fund/ADR/权证/单位/优先股/债券等
过滤理由；退市端点缺类型时保留未知。`company-screener` 在 NASDAQ 全证券口径会
命中 10,000 行上限，禁止作为该宽主表底表。随后从已落地主表本地派生
`us_security_profile_snapshot`，不重复下载四个大分片；其中 CIK/CUSIP/ISIN/ADR
都是 NON_PIT 当前映射。

```bash
.venv/bin/python3 -m data.pipeline.sources.fmp.cli run us_security_master_snapshot --force --replace
.venv/bin/python3 -m data.pipeline.sources.fmp.cli run us_security_profile_snapshot --force --replace
```

`global_symbol_change_event` 每次严格 replace 当前完整事件快照；endpoint 若达到
10,000 行上限即 fail-closed，禁止把截断响应当完整历史。它只提供 old/new ticker、
公司名和事件日，不能单独证明 CRSP 式永久证券身份。

```bash
.venv/bin/python3 -m data.pipeline.sources.fmp.cli run global_symbol_change_event --force --replace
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

# raw 完成门通过后，任取一个声明产出触发同一 class 的八字段构建
.venv/bin/python3 -m quant_core.matrix build fmp_global_benchmark_eod_1d_close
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

`us_acs_dividend_event` 首次 `run` 以单日连续窗口抓取全市场日历并按 `us_acs_info` 过滤；日常 `update` 使用数据集级 45 日修订回看。`global_benchmark_dividend_adjusted_eod` 的未完成 symbol run 仍用原命令中继。两者都禁止为了“干净重跑”用 `--replace` 覆盖既有年度分区。

`us_exchange_calendar` 每次必须完整刷新，不能用“最新 holiday 减 overlap”做增量：它是稀疏例外表，供应商撤销旧记录时 merge 无法传播删除语义。年度 parquet 主键为 `(queryExchange, date)`；`market_hours.json` 与 `fetch_manifest.json` 是原子 sidecar，不参与 parquet schema 检查。

Calendar session 语义固定为：单所 `工作日 - {isClosed=True}`，NASDAQ/NYSE/AMEX 全市场取三所并集。`isClosed=<NA>, isFullyClosed=False` 表示早收市，必须保留为 session；严禁把 nullable boolean 的缺失值填成 `False` 后冒充 provider 事实。

`us_acs_info` 必须通过 `merge_us_acs_info_sources` 字段级合并：重叠 symbol 的身份/分类字段取 `company-screener`，`ipoDate/delistedDate` 优先取 `delisted-companies`，并记录字段 source。日期只表示 FMP provider-reported 状态，不是交易所或 SEC 官方停牌/退市日。

## 股本比例事件与本地复权因子

`global_split_event` 通过 FMP `splits-calendar` 保存 2005 起的全市场拆股/反拆、股票股利、spin-off、rights、bonus issue 与 ADR change 比例。FMP 长区间查询会静默截断，首次建库必须用 canonical `calendar_event` 模式按 30 个自然日切成连续窗口；单窗达到安全行数上限时 fail-closed，禁止接受可能截断的响应。

```bash
# 首次建库；全历史按短窗抓取并 merge 年度分区
.venv/bin/python3 -m data.pipeline.sources.fmp.cli run global_split_event --force --replace

# 日常更新；自动读取 raw 水位并回看 5 个自然日，通常只有一个请求窗口
.venv/bin/python3 -m data.pipeline.sources.fmp.cli update global_split_event

# 日历事实每日完整刷新，并确定性展开官方 session 轴
.venv/bin/python3 -m data.pipeline.sources.fmp.cli update us_exchange_calendar
.venv/bin/python3 -m quant_core.matrix build fmp_us_all_market_trading_calendar_1d_is_open --force

# 事件与日历更新后，全历史重建两个累计因子
.venv/bin/python3 -m quant_core.matrix build fmp_us_acs_eod_1d_adj_factor --force
```

raw 事件键固定为 `(symbol,date,numerator,denominator,splitType)`，`numerator/denominator` 必须有限且为正；完整键、忽略类型的经济键和 `(symbol,date)` 都不得重复。价格因子沿 AQH 后复权乘数口径累乘 `numerator/denominator`，每个 symbol 首个有效 close 锚定 1；量股因子逐点为其倒数。日期轴固定消费 `fmp_us_all_market_trading_calendar_1d_is_open`：事件日是官方 session 时当日生效，否则落到其后首个官方 session。FMP EOD 只提供证券列与首次有效 close 锚点，其更新水位不再限制复权因子日更。

两个 class-first 输出为 `fmp_us_acs_eod_1d_adj_factor` 与 `fmp_us_acs_eod_1d_volume_adj_factor`。现有 `fmp_us_acs_eod_1d_{open,high,low,close,vwap,volume}` 属于 FMP full 产品：OHLC 与 volume 都已经 split-adjusted，禁止再次乘价格因子；其中 full volume 不是历史当日实际成交股数。实际成交量必须取 `fmp_us_acs_eod_nominal_1d_volume`（或其按 full 主轴无填充对齐的 `fmp_us_acs_eod_1d_volume_actual`）。本地 split 因子用于 nominal EOD、volume/shares 配对及 FMP adjusted/nominal 行情对与可选外部样本校验。现金分红不进入 split 价格尺度因子，仍由下节独立记账。

US ABCM 0.3.14 当前量价输入固定为 `[open,high,low,close,volume,ohlc4]`：四个 full OHLC 乘 cash-total-return adjfactor，V 取 actual/as-traded volume，OHLC4 由同日调整后四价直接求均值。FMP 日线没有真实 amount；amount、provider/local VWAP、turnover 与 marketCap 均不是当前模型输入或启动门。禁止消费 FMP provider VWAP：全市场已观察到其与 full OHLC 拆并股尺度不稳定。`historical-market-capitalization` 的 `marketCap` 是当日总市值经济量，拆并股由价格和股数反向变化自行抵消，不得再乘 split 或 cash 因子。

全市场对账同时保留第二条价格产品校准线：
`fmp_us_acs_eod_1d_adj_factor_price_implied` 直接取 FMP adjusted/nominal close 比值并
按首个可比 bar 归一，`fmp_us_acs_eod_1d_volume_adj_factor_price_implied` 为其倒数。
它保证同 ticker、同日期的两条 FMP 价格产品可解释，但不替代拆股事件事实；模型
直接消费 adjusted OHLC 时不得再次乘任一价格因子。

```bash
.venv/bin/python3 agent/skills/data/fmp/scripts/fmp_adj_factor_audit.py \
  --factor-source event --start-year 2005 --end-year <current_year>
.venv/bin/python3 agent/skills/data/fmp/scripts/fmp_adj_factor_audit.py \
  --factor-source price-implied --start-year 2005 --end-year <current_year>
```

价格对线的正式价格门与量股诊断必须分开报告。2026-08-26 全量结果中，价格
20,183,007 个可比观测有 99.6599% 的相对误差不超过 0.1%，通过 99% 门；
其倒数对 FMP adjusted volume 的同阈值覆盖为 98.9537%，属于近门诊断，不得
为了让 `--fail-on-gate` 通过而改写 raw 或偏离价格/股数倒数恒等式。事件线量股
对齐覆盖为 99.1615%，作为公司行为事实线的独立对照。

### EOD 内部一致性与十进制尺度异常扫描

`.venv/bin/python3 agent/skills/data/fmp/scripts/fmp_eod_integrity_audit.py`

该脚本只读扫描 `us_acs_eod` 顶层年度 parquet，报告原子写入 `logs/dq_reports/fmp/`，不读取或修改 `_symbol_cache`，也不修改 raw/matrix。检查按四层推进：

1. **结构门**：`(symbol,date)` 重复、非法日期/空 symbol、OHLC 非正、`high>=max(open,low,close)` 与 `low<=min(open,close)`。
2. **行内尺度候选**：只有当 `change/(close-open)` 与 `vwap/OHLC4` 同时接近同一个非零整数 `10^k`，且 `changePercent` 仍与 OHLC 涨跌幅一致时，才报 joint decimal-scale candidate。单一 provider VWAP 差异不能确认价格错。
3. **公司行为对账**：候选必须继续跑 full/nominal 比值、本地 split event factor 与 `fmp_adj_factor_audit.py`；现金事件另看 `adjDividend/close` 和累计 `Σlog1p(D/C)`。高 `D/C` 可能是真实特别分红，不能单独判错。
4. **外部锚点确认**：只有内部至少两个独立信号一致，并由 SEC/交易所/发行人文件等权威价格或公司行为锚点复核，才可升级为 confirmed。禁止按候选的 100/1000 倍数自动修 raw；任何研究剔除仍需用户裁定和 SPEC 记录。

严重度固定为：

- `FAIL`：分区不可读、必需字段缺失等扫描契约失败。
- `WARN`：结构异常或尺度候选；不自动修复、不自动排除。
- `confirmed`：仅指已另行完成公司行为与外部锚点复核的个案。当前只有 ATRI 被登记为 confirmed；US ABCM 0.3.14 只在 research pack/scaler/train/serving/formal 排除 ATRI，raw/matrix 原样保留。

2026-08-29 全量基线扫描 22 个分区、20,491,522 行：0 非法日期、0 空 symbol、0 重复键；发现 14 条非正 OHLC（9 个 symbol）和 1,196 条 OHLC 顺序异常（256 个 symbol）。联合尺度规则报 66,705 行、42 个候选 symbol，其中 38 个至少 5 行；ATRI 为已确认异常，其余包括 ASRT、STAR、ACOR、AUD、ATW 等均只记待公司行为对账的候选，不得批量加入排除清单。

FMP 事件以 ticker 而非永久证券 ID 标识。ticker 改名/复用及旧新代码共享历史必须保留为已知限制，后续 security master 负责隔离；skill 不得根据名称猜 permanent ID 或删除极端反向拆股。

### 历史市值修复与身份审计

FMP `historical-market-capitalization` 的 provider 原值矩阵必须保留。
`fmp_us_acs_mkt_cap_1d_market_cap_repaired` 只修复
`marketCap/full_close` implied shares 中被前后稳定锚点共同证明的 `10^k`
短区间错位；跨 10 日以上缺口、ADR 单位、share-class/issuer 重复与无双边证据
的异常不得猜倍数。无法证明的极端 implied-share segment 整段置 NaN，不
winsorize、不插值。

`us_acs_mkt_cap` 日更自 2026-11-16 起按**逐标的水位**增量（`config.yaml`
`per_symbol_incremental` + `per_symbol_heal_days: 180`，实现见
`pipeline.per_symbol_heal_starts`）。旧版取整个数据集的最新日期回看 5 天，一次中断的
部分运行（只拉到约 1,200 只）就把水位推到 08-27，致 3,064 只 2026-07-10..08-27 整段缺失；
缺口还让修复层失去右锚点，MBAV/RCEL/SLDP/SLND 的 `10^k` 错位因此半年没被修。现在：落后
数据集最新日 ≤180 天的标的从自己的最新日回看（漏掉的下一轮自动补齐）；更久未更新的（多为
已退市）仍按数据集水位回看，不重拉退市前历史；无数据的新增 symbol 从 2005 全量回填。
每日请求量与旧版持平（≈ universe + 2×无数据只数）。判逐标的数据集有无缺口：每日 symbol
数 ÷ 同源 `us_acs_eod` 每日 symbol 数，正常 ≈1.02，<0.85 即可疑。

```bash
.venv/bin/python3 -m quant_core.matrix build fmp_us_acs_mkt_cap_1d_market_cap_repaired --force
.venv/bin/python3 agent/skills/data/fmp/scripts/fmp_mkt_cap_integrity_audit.py
```

审计必须复算修复契约并与已落 matrix 逐点一致，同时重放旧/新证券分类器、
报告受影响的历史市值列和 symbol-change ticker 复用候选。2026-08-31 基线：
31,518 个 stock-day 有双边证据修复，17,143 个 unresolved stock-day 隔离；
旧分类器误收 573 个证券，其中 156 个进入历史市值矩阵。当前 master/CIK/CUSIP/
ISIN/listed/delisted 均是 NON_PIT 静态快照；可用当前 listed/delisted 端点做
保守诊断支持区间，但正式训练不得把它冒充历史永久身份。

## 现金分红与分红复权 benchmark

### `us_acs_dividend_event`

- 用途：给 split-adjusted、未含现金分红的美股价格补入税前现金分红；同时服务 RQAlpha 现金账务和现金全收益，不是 alpha 信号。
- 入口：首次 `run us_acs_dividend_event`，日常 `update us_acs_dividend_event`；universe 固定读 `us_acs_info/snapshot.parquet`。
- 请求形状：FMP `dividends-calendar?from&to` 按单日连续窗口抓取全球事件，单窗达到 4,000 行（provider 硬截断上限，2026-10-07 实测；日/加季末除息日单日即有 2,700~3,700 行全球事件）即 fail-closed；响应规范化 ticker 后只保留当前 `us_acs_info` universe。日常增量使用数据集参数 `update_overlap_days=45`，用于吸收迟到事件和金额修订，不再逐 symbol 慢拉。
- raw 关键字段：`symbol/date(ex-date)/recordDate/paymentDate/declarationDate/adjDividend/dividend/yield/frequency`。`date` 必填且严格解析；其余三个日期允许为空但非空值必须合法；三个数值字段必须有限，`adjDividend` 必须为正。
- 事件主键：`(symbol,date,recordDate,paymentDate,declarationDate,frequency)`；金额不属于主键，新批次以 keep-last 覆盖旧金额。这样 provider 修订不会被误计为第二次分红；普通/特别分红仍由 frequency 分开。
- raw 门：`fetch_manifest.json` 必须记录全球 provider 行数、universe 保留/排除行数、短窗统计、universe SHA 和查询水位；失败发生在年度 parquet 提交前，不得留下半写入。
- matrix 输出：`fmp_us_acs_dividend_event` 继续供 RQAlpha `DividendConfig` 使用；现金全收益链另输出 `fmp_us_acs_distribution_1d_adj_cash_dividend`、`fmp_us_acs_stock_return_1d_retx`、`fmp_us_acs_stock_return_1d_total_return`、`fmp_us_acs_stock_return_1d_total_return_price`。
- 日期矛盾隔离：raw 永不改写；`declarationDate>ex-date` 时 matrix 的 `announcement_date` 置空，`paymentDate<ex-date` 时支付基准回退 ex-date 后向后对齐首个官方 session。输出必须保留 provider 原始公告/支付日期、`date_anomaly_flags` 与两类异常计数；不得删事件或改 `adjDividend`。
- 现金公式：`RETX_t=C_t/C_(t-1)-1`，`RET_t=(C_t+D_t)/C_(t-1)-1`，`TRP_t=C_t×Π(1+D_e/C_e)`；`C` 为 FMP full split-adjusted close，`D` 为同尺度 `adjDividend`。事件日无有效 close 时累计全收益从该事件起 fail-closed，不借邻日价格猜再投资价。
- 歧义门：同一经济事件若出现多个不同 `adjDividend`，现金 matrix 的事件日置 NaN；相同 `adjDividend`、仅 raw dividend 不同的重复版本只计一次。禁止把多版本金额相加。
- PIT/消费限制：provider 是当前所见历史快照，不是逐日版本化 PIT；只能在 ex-date 记账，不得用未来 declaration/payment 或后续修订做历史信号。现金为 gross before-tax，不覆盖退市收益、终止对价或无法定价的非现金分配。
- 双计禁止：现金事件只能与 split-adjusted、未含现金分红的价格配对。禁止再与 dividend-adjusted/total-return close 或另一条现金账务同时消费。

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
4. `review_required` 只能由 raw 数据集内 append-only `review_ledger.jsonl` 人工审核账本裁定。账本记录必须绑定 `(symbol, source_accession, event_type, source_sha256)`，并保留原解析状态、审核人、审核时间、理由与账本/单条记录 SHA；`decision` 仅允许 `no_exit/exit_candidate/non_common`，且按事件类型限制。退市原因列表中的破产/重组日期不得误识别为停牌生效日；解析出的生效日早于公开 filingDate 时必须保留 parser 原日期并转入人工复核，禁止自动夹到公告日。缺记录、重复 key、孤儿记录、SHA 不符或裁定字段不完整一律 fail-closed，raw manifest 和 matrix 均不得 PASS。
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

`us_acs_dividend_event` 走全市场 `dividends-calendar` 单日窗口，首次全量、日更从 raw 水位回看 45 日并按当前美股目录过滤。`global_split_event` 同属 calendar 短窗路线，但首次使用 30 日窗、日更回看 5 日。`global_benchmark_dividend_adjusted_eod` 仍属于单标的 EOD 路线，使用服务端 `from/to` 与 12 年分段。

## 工作流

1. 判断用户需求属于检索、预览、raw 落地还是 MCP 接入。
2. 对公司名、中文名、ISIN、CIK、市场后缀不确定的需求，先跑 `fmp_search.py`；不要猜 symbol。
3. endpoint 或字段不确定时，先读 `references/api_endpoints.md`，再用小范围日期和 `limit` 预览。
4. 只做即席查询时，把结果落 `/tmp` 或直接预览；不要污染 `.data/`。
5. 需要落 `.data/raw/fmp/` 时，先向用户确认 dataset 名、覆盖资产/字段/日期范围、是否后续建 matrix。
6. raw 落地使用 `fmp_fetch.py --output-dir .data/raw/fmp/<dataset> --date-col <col> --dedup-keys <keys>` 按年分区。
   已注册的 `global_index_info/global_benchmark_eod/global_benchmark_dividend_adjusted_eod/global_split_event/global_symbol_change_event/us_acs_dividend_event/us_acs_lifecycle_event/us_exchange_calendar/us_acs_info/us_acs_eod/us_acs_eod_non_split_adjusted/us_acs_mkt_cap/us_security_master_snapshot/us_security_profile_snapshot` 优先使用 `data.pipeline.sources.fmp.cli` 或本 skill 已有断点脚本，不要另写拉取脚本。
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
- global split-event gate: `.data/raw/fmp/global_split_event/fetch_manifest.json`
- lifecycle gate: `.data/raw/fmp/us_acs_lifecycle_event/fetch_manifest.json`
- lifecycle SEC evidence: `.data/raw/fmp/us_acs_lifecycle_event/source_bytes/<source_sha256>.txt`
- MCP: 只给连接方法或 masked URL，不回显真实 key
