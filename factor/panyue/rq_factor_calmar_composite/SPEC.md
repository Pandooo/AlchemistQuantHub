# SPEC — rq_factor_calmar_composite

> **用途**: 人与助理在动代码之前对齐逻辑的"合约文件"。
>
> **★ BaseFactor 注册字段 (必填, 与 factor.py Factor 类一一对应)**:
> - **factor_code**: `RQ_FACTOR_CALMAR_COMPOSITE`
> - **factor_name**: `标准因子卡玛低相关复合因子`
> - **author**: `panyue`
> - **version**: `0.1.5`
> - **category**: `other`
> - **market**: `CN_STOCK`
> - **frequency**: `M`
> - **description**: `基于当前本地 cache 因子与 legacy_single_factors_daily r109 最新完整历史 score，滚动选择高卡玛低相关因子并按卡玛加权；米筐因子落地后同构增量接入`
>
> **★ SPEC 独有字段 (BaseFactor 无)**:
> - **来源类型**: `self_built`
> - **来源报告**: ``
> - **文献ID**: ``
> - **因子族**: `standard_factor_pool_composite`
> - **风格预分类**: `复合因子 / 因子池择优 / Smart Beta`
> - **架构路径**: `multi_stage`
> - **架构依据**: `当前阶段直接消费 legacy_single_factors_daily r109 最新完整历史基础因子 score 文件，并合并当前本地已落地且未撤回的 standard factor score cache 做 PIT 筛选；米筐 cn_cs_factor 全量落地后，按同一候选接口增量并入本地 standard/cache 候选池。`

---

## 1 来源

- **来源类型**: 自研。
- **基础因子池**: legacy 基础因子已有 score 产物 + 本地已落地 standard factor cache。standard 候选必须同时满足:
  - StateIndex `factor_standard` 实体为 active；
  - `.data/factor/result/<style>/<name>/score.parquet` 已存在；
  - 未处于 `withdrawn / retracted / retired / deleted` 生命周期；
  - standard 因子 code 域目录 (`.data/factor/code/<style>/<name>/`) 无 `WITHDRAWN.md`，StateIndex `meta` 无 `withdrawn_at`。
- **legacy 基础因子候选**: 使用 `factor/panyue/legacy_single_factors_daily/rounds/r109/factors/<FACTOR>/` 下已经存在的 `score*.parquet`。若某一口径文件不存在，不触发 FactorRunner 补算；当前按已有产物枚举。
- **路径口径说明 (v0.1.5, 2026-06-11)**: 适配平台 06-09 路径迁移 — research 层去掉 `research/` 一级 (`factor/research/panyue/` → `factor/panyue/`)；standard 包迁至数据池 code 域 `.data/factor/code/`，score cache 迁至 result 域 `.data/factor/result/`。筛选算法与参数无任何变化。
- **r109 覆盖说明**: r109 是当前已落地轮次中最新的完整历史轮次；共有 109 个 `score.parquet`，其中 108 个可读，106 个覆盖 2005-01-04 至 2026-06-02，`CON_FORECAST_NP_3MCHG` 从 2006-01-04 开始，`UEPERC` 从 2007-04-12 开始；`ROIC_Q_QOQ` parquet footer 损坏，按“不要补、用已有的”口径剔除。月末筛选按 PIT asof 规则取不晚于月末的最后可见截面。
- **米筐因子增量计划**: 米筐 RQData `cn_cs_factor` 全量 raw/matrix/cache 落地后，作为同构 standard factor cache 候选并入；当前阶段不等待米筐 API 预筛选。
- **API 探索记录 (2026-06-02)**:
  - `rqdatac.get_all_factor_names()` 全量返回 13,482 个因子名。
  - 分类型数量: `eod_indicator=41`, `operational_indicator=96`, `cash_flow_indicator=26`, `financial_indicator=126`, `growth_indicator=33`, `alpha101=101`, `moving_average_indicator=82`, `obos_indicator=43`, `energy_indicator=36`，合计 585 个默认可交易核心候选。
  - SDK 暴露的 `get_factor_return()` / `get_factor_covariance()` / `get_factor_exposure()` 属于风险模型风格因子接口，不适用于任意 `cn_cs_factor` 基础因子的 IC、分组收益或截面相关统计。
  - 因此保留 `get_factor()` 拉取月末候选因子截面的探索脚本作为后续增量入口；当前正式框架优先消费本地 standard factor cache。
- **score_start**: 2018-01-01
- **score_end**: 2026-06-01
- **暂停推进**: 否。
- **暂停原因**: —。
- **是否废弃**: 否。
- **废弃原因**: —。

---

## 2 经济逻辑

该因子不是单一经济变量，而是一个因子池择优机制。核心假设是：单因子的有效性具有周期性，过去 12 个月在指定股票池内具备较高多头卡玛比且与已选因子低相关的因子，在下一期仍可能提供更稳健的多头收益贡献。

**市场低效来源**:
- 单因子拥挤度、风格轮动和行业结构变化会导致因子表现阶段性切换。
- 卡玛比同时约束收益与回撤，比单纯 IC 或年化收益更偏向稳定多头体验。
- 低相关筛选降低同质因子堆叠，提升复合因子的有效信息宽度。

**为何持续**:
- 月频滚动重估可适配风格环境变化。
- 多股票池分别选择，避免全市场结论直接套用到指数成分池。
- 因子方向使用 PIT 滚动 IC 判断，不使用 2018 年之后完整未来历史一次性定方向。

**何时失效**:
- 基础因子池中因子大面积同质化，低相关约束无法提供有效分散。
- 交易成本抬升或流动性冲击使月频多头换仓收益被侵蚀。
- 米筐基础因子定义或可用字段发生重大变更。

---

## 3 参数词汇表

| 参数名 | 含义 | 单位 | 当前值 | 约束 | 溯源 |
|---|---|---:|---:|---|---|
| direction_start | PIT IC 方向滚动起点 | 日期 | 2010-01-01 | 只使用当前调仓日前已实现的 IC 历史 | 用户指定 |
| backtest_start | 回测窗口起点 | 日期 | 2018-01-01 | 2018 年后才开始评价与输出正式选择结果 | 用户指定 |
| rebalance_frequency | 调仓频率 | 月 | M | 因子值 asof 到月末截面选因子，下一交易日 close 建仓 | 用户指定 |
| ic_forward_horizon | IC 对应未来收益窗口 | 月 | 1 | 月末 T 因子值 vs T+1 close 到下一月 T+1 close 收益 | 用户指定 + 与月频调仓一致 |
| selection_window_months | 卡玛和相关性滚动窗口 | 月 | 12 | 过去 12 个月月底截面与多头收益 | 用户指定 |
| n_groups | 单因子分组数 | 组 | 10 | 截面按方向调整后因子值分 10 组 | 用户指定 |
| long_group | 多头组 | — | group_1_cap100 | group_1 定义为方向调整后因子值最高的 `min(100, 10%)` | 用户指定 |
| max_pair_abs_corr | 剔除相关性阈值 | — | 0.6 | 对过去 12 个月月底截面两两相关取平均后做 abs | 用户指定 |
| n_selected | 每期选择因子数 | 个 | 10 | 贪心选择高卡玛低相关因子 | 用户指定 |
| cost_rate | 交易成本 + 滑点 + 印花税 | 单边换手比例 | 0.002 | 按月度多头组合权重变动的一边换手扣减 | 用户指定 + [假设] 千2 为单边总成本 |
| calmar_weight_rule | 复合权重规则 | — | positive_calmar_norm | `max(calmar, 0)` 归一；若全非正则等权 | [假设] 避免负卡玛反向加权 |
| initial_candidate_source | 初始候选来源 | — | cache_plus_legacy_r109_existing_scores | legacy r109 最新完整历史 score 文件 + 当前本地已落地且未撤回 standard factor cache | 用户最新指令 |
| future_incremental_source | 后续增量来源 | — | ricequant_cn_cs_factor_standard_cache | 米筐因子完成 raw/matrix/cache 后并入同一筛选接口 | 用户最新指令 |

### 股票池参数

| pool_key | 股票池 | membership matrix | 说明 |
|---|---|---|---|
| all | 全 A | `ricequant_cn_eq_stock_universe_1d_all_market_member` | 米筐 A 股全市场，不含北交所 |
| csi1000 | 中证1000 | `ricequant_cn_eq_stock_universe_1d_index_000852_xshg_member` | 000852.XSHG |
| csi500 | 中证500 | `ricequant_cn_eq_stock_universe_1d_index_000905_xshg_member` | 000905.XSHG |
| hs300 | 沪深300 | `ricequant_cn_eq_stock_universe_1d_index_000300_xshg_member` | 000300.XSHG |

---

## 4 因子定义

### 4.1 候选池发现阶段

1. 通过 `quant_core.state_index.query.list_entities("factor_standard", active_only=True)` 发现 standard 因子实体。
2. 按 `.data/factor/code/<style>/<name>/` 定位 code 域目录，剔除目录存在 `WITHDRAWN.md` 或 StateIndex `meta.withdrawn_at` 非空的因子。
3. 要求 `.data/factor/result/<style>/<name>/score.parquet` 已存在；隐藏 rollback 目录和无 score 因子不进入候选池。
4. 同时枚举 legacy r109 `legacy_single_factors_daily/rounds/r109/factors/<FACTOR>/score*.parquet` 中已经存在的基础因子口径文件。候选名使用 `LEGACY_<FACTOR>__<scope>`，避免与 standard factor code 冲突；不可读 parquet 直接剔除，不补算。
5. 对候选因子按月末交易日做 PIT asof 对齐：日频/月频/低频 score cache 均取不晚于该月末交易日的最后一个可见截面，研究产物落在 `rounds/r1/results/cache_plus_legacy_r109_factor_candidates.json` 与 `selected_factors_cache_plus_legacy_r109.parquet`。
6. 米筐 `cn_cs_factor` 后续完成 raw/matrix/cache 后，作为同构 local standard factor 候选并入本阶段；API panel 逻辑只保留为探索入口。

### 4.2 PIT IC 方向判断

对股票池 `P`、因子 `f`、调仓月末 `T`:

1. 取从 `direction_start=2010-01-01` 到 `T` 前已经实现未来收益的月度样本。
2. 每个月 `t` 计算截面 Spearman IC:

```
IC_{f,P,t} = corr_spearman(f_{s,t}, R_{s,t->t+1m}^{close}), s in P_t
```

3. 方向:

```
direction_{f,P,T} = sign(mean(IC_{f,P,t}))
```

若历史有效 IC 数不足 12 个，方向记为缺失，该因子在当期不参与选择。方向调整后因子:

```
oriented_f_{s,T} = direction_{f,P,T} * raw_f_{s,T}
```

### 4.3 单因子多头卡玛

对每个股票池 `P`、候选因子 `f`、调仓月末 `T`，取过去 12 个月窗口 `W_T`。

每个月 `t in W_T`:

1. 用 `oriented_f_{s,t}` 在 `P_t` 内降序排序。
2. 分 10 组，`group_1` 为最高 10%。
3. 多头组取方向调整后因子值最高的 `min(100, 10%)`，等权持有。
4. 下一交易日以 close 建仓，下月下一交易日以 close 调仓。
5. 基于日频 close 序列构建窗口期历史 NAV：月末信号后的下一交易日 close 作为入场点，持仓到下一次调仓日 close；调仓成本在调仓日 close 后扣减。
6. 日收益扣成本:

```
ret_net = sum(weight_t * close_return_t) - cost_rate * one_way_turnover_t
```

窗口内卡玛:

```
annual_return = NAV_end ** (252 / n_trading_days) - 1
max_drawdown = max(1 - NAV / cummax(NAV))
calmar = annual_return / max_drawdown
```

若最大回撤为 0 且年化收益 > 0，则设为 `+inf` 并在排序时按有限大值处理；若有效月份少于 6 个则记为缺失。

### 4.4 因子相关性

对任意两个方向调整后的候选因子 `i,j`:

```
corr_{i,j,P,T} = mean_{t in W_T, 12期}(corr_cross_section(oriented_i_{.,t}, oriented_j_{.,t}))
abs_corr = abs(corr_{i,j,P,T})
```

即先在过去 12 个调仓月分别计算月底截面相关性，再对 12 期相关性取均值，最后做 `abs(mean_corr)`。若 `abs_corr > 0.6`，后选因子被剔除。

### 4.5 贪心选择与复合

每个股票池、每个月单独执行:

1. 候选因子按 `calmar_{f,P,T}` 从大到小排序。
2. 选第一个卡玛最高的因子。
3. 对剩余因子，剔除与已选任一因子 `abs_corr > 0.6` 的因子。
4. 重复直到选满 10 个或候选耗尽。
5. 权重:

```
w_f = max(calmar_f, 0) / sum(max(calmar, 0))
```

若已选因子卡玛全非正，则等权。

复合因子值:

```
composite_{s,T,P} = sum_f w_{f,P,T} * rank_pct(oriented_f_{s,T,P})
```

`rank_pct` 在股票池内计算，方向为值越大越看多。
research 阶段按股票池输出 `rounds/r1/results/composite_score_<source>_<pool>.parquet`，形状为 `eval_date × symbol`；进入 standard 前再由 factor-standard 流程接管 cache 生成。

### 4.6 多股票池产物

本 research 项目最终产出 4 个池对应的复合因子候选:

| factor_code | pool |
|---|---|
| `RQ_FACTOR_CALMAR_COMPOSITE_ALL` | all |
| `RQ_FACTOR_CALMAR_COMPOSITE_CSI1000` | csi1000 |
| `RQ_FACTOR_CALMAR_COMPOSITE_CSI500` | csi500 |
| `RQ_FACTOR_CALMAR_COMPOSITE_HS300` | hs300 |

---

## 5 数据合约

### 本地 standard factor cache 输入

| 用途 | 来源 | 字段/参数 | 状态 |
|---|---|---|---|
| 候选因子实体 | StateIndex `factor_standard` | active only + 非撤回软标记 | ✅ 本地可查询 |
| 因子 score | `.data/factor/result/<style>/<name>/score.parquet` | date × symbol score 宽表 | ✅ 本地已落地候选优先 |
| 撤回标记 | `.data/factor/code/<style>/<name>/WITHDRAWN.md` + StateIndex `meta.withdrawn_at` | 任一命中即剔除 | ✅ 本地可检查 |

### legacy 基础因子 research score 输入

| 用途 | 来源 | 字段/参数 | 状态 |
|---|---|---|---|
| legacy 基础因子 score | `factor/panyue/legacy_single_factors_daily/rounds/r109/factors/<FACTOR>/score*.parquet` | 已存在的宽表；文件名映射为候选口径 scope；完整历史主体覆盖 2005-01-04~2026-06-02；不可读文件剔除 | ✅ 只读已有产物，不补算缺失口径 |
| 当前已有默认口径 | `score.parquet` | FactorRunner 默认最终 score | ✅ 本地可读 |

### 本地 matrix 输入

| 用途 | matrix 名 | 字段含义 | 频率 | 元数据状态 |
|---|---|---|---|---|
| close 建仓/调仓与日频 NAV | `ricequant_cn_eq_stock_quote_1d_close` | 日频 close，不复权 | D | ✅ 已读 `.md`，2000-01-04 至 2026-06-01 |
| 复权口径 | `no_adjust` | 显式不使用复权因子，成交价口径以 VWAP 原始价为准 | — | ✅ 用户指定 |
| 交易日历 | `ricequant_cn_all_market_trading_calendar_1d_is_open` | CN/HK 交易日历 | D | ✅ |
| 全 A | `ricequant_cn_eq_stock_universe_1d_all_market_member` | 上市状态 membership | D | ✅ 已读 `.md`，2000-01-04 至 2026-06-01 |
| 中证1000 | `ricequant_cn_eq_stock_universe_1d_index_000852_xshg_member` | 指数成分 membership | D | ✅ 已读 `.md`，2000-01-04 至 2026-05-28 |
| 中证500 | `ricequant_cn_eq_stock_universe_1d_index_000905_xshg_member` | 指数成分 membership | D | ✅ 已读 `.md`，2000-01-04 至 2026-05-28 |
| 沪深300 | `ricequant_cn_eq_stock_universe_1d_index_000300_xshg_member` | 指数成分 membership | D | ✅ 已读 `.md`，2000-01-04 至 2026-05-28 |

### 米筐因子后续增量落地

米筐 `cn_cs_factor` 不再阻塞当前框架；后续进入候选池前必须走:

1. `data/pipeline/sources/ricequant/config.yaml` 注册或扩展目标字段。
2. `.venv/bin/python3 data/pipeline/sources/ricequant/cli.py run <dataset>` 或 `backfill-fields` 落 `.data/raw/ricequant/...`。
3. `auto-data:matrix-build` / `raw_to_matrix.convert()` 构建对应 `.data/matrix/*.parquet + .md`。
4. standard factor 管线生成 `.data/factor/result/<style>/<name>/score.parquet`。
5. 当前筛选框架只消费 standard factor cache，不直接调用 RQData API。

---

## 6 因子集声明

本项目是多因子产物。4 个 pool 共享同一算法，但股票池、候选选择、权重和最终 score 分别计算。

| 子因子 | 类型 | 输入 | 输出 |
|---|---|---|---|
| local cache screening | research artifact | 本地 standard factor score cache + 本地 close/universe matrix | `rounds/r1/results/selected_factors_local.parquet` + `composite_score_local_<pool>.parquet` |
| cache plus legacy r109 screening | research artifact | legacy r109 最新完整历史基础因子 score 文件 + 当前本地 standard factor score cache + 本地 close/universe matrix | `rounds/r1/results/selected_factors_cache_plus_legacy_r109.parquet` + `composite_score_cache_plus_legacy_r109_<pool>.parquet` |
| ricequant incremental screening | research artifact | 米筐因子完成 standard/cache 后同构并入 | `rounds/r1/results/selected_factors_api.parquet` 或后续统一候选池 |
| RQ_FACTOR_CALMAR_COMPOSITE_ALL | terminal factor | 筛选通过的基础因子 cache + all membership | all pool 复合 score |
| RQ_FACTOR_CALMAR_COMPOSITE_CSI1000 | terminal factor | 筛选通过的基础因子 cache + csi1000 membership | csi1000 pool 复合 score |
| RQ_FACTOR_CALMAR_COMPOSITE_CSI500 | terminal factor | 筛选通过的基础因子 cache + csi500 membership | csi500 pool 复合 score |
| RQ_FACTOR_CALMAR_COMPOSITE_HS300 | terminal factor | 筛选通过的基础因子 cache + hs300 membership | hs300 pool 复合 score |

---

## 7 Backtest 参数表

### Score / FactorRunner

| 参数 | 当前值 | 来源 |
|---|---|---|
| start | 2018-01-01 | 用户指定回测窗口起点 |
| end | 2026-06-01 | 当前 VWAP matrix 最新可用日 |
| universe | all_market | 4 个股票池在筛选和回测脚本内分别处理；FactorRunner 默认只用于产出 score |
| close_field | ricequant_cn_eq_stock_vwap_1d_vwap | 用户指定 T+1 VWAP 成交 |
| adj_factor_field | no_adjust | 用户指定按 VWAP 建仓；不使用后复权收盘价 |
| skip_post | none | 因子值在算法内做 rank_pct 合成 |

### Backtest / FactorScoreBacktestParams

| 参数 | 当前值 | 来源 |
|---|---|---|
| start | 2018-01-01 | 用户指定 |
| end | 2026-06-01 | 当前 VWAP matrix 最新可用日 |
| rebalance_period | 21 | 月频近似；实际 screening 使用月末交易日 |
| n_groups | 10 | 用户指定 |
| entry_lag | 1 | 用户指定 T+1 |
| direction | high | 方向调整后值越大越看多 |
| benchmark | pool_specific | 全 A 等权 / 000852.XSHG / 000905.XSHG / 000300.XSHG |
| close_field | ricequant_cn_eq_stock_vwap_1d_vwap | 用户指定 T+1 VWAP 成交 |
| adj_factor_field | no_adjust | VWAP 原始成交价 |
| winsorize_sigma | none | 显式 no-op |
| standardize | rank_pct | 复合时用池内 rank_pct |
| neutralize_industry | false | 不做行业中性化 |
| industry_scheme | none | neutralize_industry=false |
| exclude_st | false | 本策略先不额外过滤 ST，股票池 membership 已定义样本边界 |
| exclude_suspended | false | VWAP 缺失自然无法进入当月可交易收益 |
| min_listing_days | 0 | 不额外设置上市天数过滤 |
| st_field | none | exclude_st=false |
| suspended_field | none | exclude_suspended=false |
| listed_date_field | none | min_listing_days=0 |
| cost_rate | 0.002 | 用户指定千2 |

### Runtime

| 参数 | 当前值 | 来源 |
|---|---|---|
| training_mode | none | 非模型因子 |
| runtime_env | local | 本地 standard factor cache 筛选 + matrix 消费 |
| artifact_inputs | none | 无 checkpoint |

---

## 8 Backtest 预期

自研因子无研报锚点，预期只作为业务门槛:

| 指标 | 预期 |
|---|---|
| 月度 rank IC | 正值，且 2018 年以来滚动方向不应频繁反转 |
| 多头年化 | 扣千2 成本后为正 |
| 多头最大回撤 | 低于同池随机 10 因子等权基准 |
| 多头卡玛 | 高于同池候选因子中位数 |
| 因子相关性 | 已选 10 因子两两平均绝对相关不超过 0.6 |

---

## 9 前视偏差清单

- [x] **IC 方向前视**: 禁止用 2018 年后完整 IC 一次性定方向；每个调仓月只用已实现历史 IC 滚动定方向。
- [x] **卡玛窗口前视**: 禁止用当前月未来收益参与当前卡玛；12 个月窗口只纳入调仓日前已实现的月收益。
- [x] **公告日 PIT / standard cache PIT**: 候选基础因子必须来自 standard factor cache；上游因子自身的公告日 PIT 安全由 standard 因子回测/入库流程负责，当前脚本不直接消费 raw。
- [x] **横截面排名时序**: `rank_pct`、分 10 组和相关性计算只在当前月末截面内做，不跨未来月份标准化。
- [x] **本地候选撤回过滤**: 撤回、退役、软撤回或隐藏 rollback 因子不得进入初始候选池。
- [x] **米筐增量数据源漂移**: API 探索结果不能作为最终数据事实源；后续米筐因子必须 raw 落地、matrix 构建、standard cache 生成后消费。
- [x] **成交时点前视**: 禁止月末信号当日成交；统一 T+1 VWAP 建仓。
- [x] **相关性方向错配**: 禁止用未方向调整因子计算相关性；相关性基于方向调整后的因子值。
- [x] **无约束全量消费**: 禁止把未落地、已撤回或无 cache 的因子直接纳入候选池；米筐全量因子落地后也必须经过同一候选过滤。
