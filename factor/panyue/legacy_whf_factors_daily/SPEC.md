# legacy_whf_factors_daily 因子池 SPEC

## SPEC.1 范围与状态

- 项目: `factor/research/panyue/legacy_whf_factors_daily`
- 来源: `tmp/to_whf`
- 冒烟锚点: `/Users/panyue/Downloads/trans`
- 目标: 将 WHF 旧版基础因子集迁移为 AQH `BaseFactor` / `Dependency` / `FactorRunner` 格式；筛选研究员自建因子优先施工；三方远程因子先注册空壳，等待后续 AQH 三方 API 接入。
- 当前状态: inventory ready。smoke 样本共 `687` 个目录，其中 F2 覆盖范围 `430` 个；`factor.py` 仅注册 F2 范围内因子，已迁移 `250` 个批次公式，其余 F2 因子仍为空壳或待追溯。

## SPEC.2 强制对齐原则

1. F2 的代码事实源是 `tmp/to_whf/WorkSpace/BKT/BKT/pipeline/factors` 与 `tmp/to_whf/WorkSpace/Dataman/Dataman/dumper/dumper_pipeline.py`；冒烟锚点只使用 `/Users/panyue/Downloads/trans`。
2. 研究员自建因子优先落地：`self_built_zipline` 与 `self_built_zipline_legacy_name` 后续按 zipline `CustomFactor.compute()` 迁移到 AQH `BaseFactor.calc()`。
3. 三方远程因子不做近似复刻：`third_party_public` 只注册空壳，`replication_status = "external_stub"`，等待后续三方 API 或标准数据源接入后再改为可计算。
4. 用户确认 smoke 样本是多项目混合；未命中 F2 pkl、远程三方、Barra 规则的 smoke-only 条目统一标记为 `smoke_only_non_f2` / `ignored_smoke_only`，不复现、不进入 F2 `factor.py`。
5. 数据依赖沿用用户裁决：RQ 市场和财务数据为主，gild 作为交叉验证，wind 用于公式/代码检查；Wind 财务 raw/matrix 不具备严格 PIT，不作为因子计算兜底输入，RQ 财务口径未达 smoke 门槛时因子继续保持 `needs_migration`。GoGoal/Wind 一致预期按原始来源对齐；Barra 使用 mkt。
6. 所有 raw 依赖必须先经 data skill / matrix skill 落 `.data/matrix`，不得在 F2 factor.py 中直接读 raw、旧 CSV 或远程路径。

## SPEC.3 输出口径

F2 smoke 每个因子通常提供五个目录: `n_raw`, `n_close_nn`, `n_close`, `pct_nn`, `pct`。当前 AQH 空壳按这些 F2 输出口径保留后处理占位：

| AQH public scope | 语义 |
|---|---|
| `n_raw` | 原始公式输出 |
| `n_close_nn` | 非中性截面处理 |
| `n_close` | 市值/行业中性化截面处理 |
| `pct_nn` | 非中性分位值 |
| `pct` | 中性分位值 |

## SPEC.4 F2 分类索引

| 分类 | 数量 | 当前处理 |
|---|---:|---|
| self_built_zipline | 269 | 本地 FactorDumper 输出，待公式迁移 |
| self_built_zipline_legacy_name | 5 | 本地输出未加 `_SLHTZB`，待命名确认 |
| self_built_zipline_unlisted | 2 | 带 `_SLHTZB` 但未命中 update pkl，需追溯 FactorList/ML 管线 |
| external_local_model | 1 | 通过旧本地 `/data1/Factor/<factor>/data` 分数导入包装器落地；无公式/权重源码，先注册空壳 |
| third_party_public | 143 | 三方远程因子空壳 |
| third_party_barra_mkt | 10 | F2 通过 Barra RSK 暴露文件读取，AQH 侧按 mkt/Barra 接入空壳 |
| smoke_only_non_f2 | 257 | smoke 样本混入的非 F2 覆盖范围，忽略 |

## SPEC.5 数据合约

当前阶段已补 GoGoal 一致预期 by-year matrix；后续按分类分批施工：

- `self_built_zipline`: 从旧 `CustomFactor.inputs` 和 `get_*_data()` 调用抽取字段，优先映射 RQ matrix；字段缺口走 `/auto-data:ricequant`、`/auto-data:matrix`，gild/wind 仅按用户给定替补顺序使用。
- FAST/业绩快报类因子遵循 RQ 优先：正式财报、快报与预告默认使用 RQ 股票级 PIT 事件 matrix；仅 `EP_FAST` 因 RQ `forecast_np_floor` 20 日 smoke 最低相关性 0.899127、未达普通 0.90 门槛，单独保留 Gild `forecastobject=10 eprofitfloor` fallback。用户已更新 smoke gate：`growth` / `profit` 不再走 0.70，必须按普通 0.90 门槛；仅 `fund` style 或 `FUND_` 前缀走 0.70。按新规则，`NP_G_YOY_FAST` / `ROE_Q_FAST` / `ROE_Q_DELTA_FAST` 的 RQ-only 20 日最低相关性分别为 0.915559 / 0.960012 / 0.992508，仍超过普通 0.90；`ROE_Q_G_YOY_FAST` 使用 Gild 预告 + RQ 快报 + RQ 正式财报、正式财报优先覆盖同报告期早期披露，正式 smoke_audit 20 日最低相关性 0.996262，结果文件 `exploration/smoke_audit_n_raw_20dates_roe_q_g_yoy_fast.csv` / `.json`，仍超过普通 0.90；`OP_TTM_G_ZSCORE_FAST` / `SALE_TTM_G_ZSCORE_FAST` 已按 RQ 快报/正式财报候选追加 20 日审计，最低相关性分别为 0.947025 / 0.935681，恢复为已迁移公式；`NP_Q_G_YOY_FAST` / `NP_TTM_G_ZSCORE_FAST` 已知最低相关性分别为 0.733252 / 0.709232，低于普通 0.90，退回 `needs_migration`；`OPP_FAST` 使用 RQ PIT `operating_profitTTM / (close*total_shares)` 正式 smoke_audit 20 日最低相关性 0.981006，超过普通 0.90；`SUE0_NP_MIN` 追加复核 RQ/PIT 源顺序、Gild fallback 与公告滞后，最佳正式财报+RQ快报候选 20 日最低/中位相关性 0.608638/0.775666，仍低于普通 0.90，继续保持 `needs_migration`。
- 当前已迁移公式依赖 PIT 预审计：250 个 `formula_migrated_pending_align` 因子涉及 98 个唯一 `Dependency.field`；未发现 Wind 财务或 Wind 股票估值计算依赖，Wind 计算依赖仅用于 000905 指数行情与 SPREAD_BIAS 中信三级行业指数行情。RQ/Gild/GoGoal 财务、公告事件和一致预期矩阵为 `ann_date/biz_date` PIT 结构或文档声明；`NP_TTM_ACCL` 改用 RQ PIT 供应商归母净利 TTM matrix `ricequant_cn_eq_stock_fin_is_all_np_parent_company_ownersTTM` 做四点加速度，正式 20 日 `n_raw` smoke 最低/中位相关性 0.931020/0.951563；`NP_EX_TTM_G_ZSCORE` 使用 RQ PIT `net_profit_parent_company - non_recurring_pnl` 组合口径重建旧归母扣非 TTM 增速 z-score，20 日最低/中位相关性 0.914815/0.958817；`GPM` 在 RQ/Wind 候选未过门槛后使用 Gild PIT is/ttm `operatingrevenue/operatingcost` formal fallback，20 日 `n_raw` smoke 最低/中位相关性 0.989161/0.999021；`ROA_EX_Q_DELTA` 在 RQ 候选未过门槛后使用 Gild PIT derived/pit 扣非净利 qdiff + bs/pit totalassets direct fallback，20 日最低/中位相关性 0.957634/0.997272；GoGoal 研报活动度与 EPS 调整 `temp_*` 为按 `event_date <= T` 或 `current_create_date <= T` 滚动得到的 `biz_date` 日频派生矩阵；7 个高频 `temp_manual_cn_eq_stock_hf_*` owner temp matrix 由 `exploration/build_hf_temp_matrices.py` 通过 `MatrixBuilder.build_temp_frame` 构建，2026-06-15 起 rebuild source 迁移为 RiceQuant `cn_cs_quote_1m`，矩阵名暂保留 `temp_manual_*` 前缀仅为兼容既有 `factor.py` 依赖；6 个 `temp_gild_wind_cn_eq_stock_spread_bias_*` owner temp matrix 由 `exploration/build_spread_bias_temp_matrices.py` 通过 `MatrixBuilder.build_temp_frame` 使用 Gild 中信2019三级行业历史、Wind 中信三级行业指数旧代码优先映射与 RQ 行情构建，`factor.py` 仅消费日频 temp matrix 当前截面，不直接消费 raw。`VWAP_CLOSE_EP_*` 因 RQ vwap 长窗口未达普通 0.90，按用户数据优先级使用 Gild 日频成交额/成交量重建旧 `S_DQ_AVGPRICE` 口径。后续新增迁移批次必须增量复审。
- r4 提速 state panel (2026-06-11): 28 个重型 PIT 因子 (EV/EBEV/EBITEV/REC_TO_PAY + 24 个一致预期 pick 类) 的 `preserve_pit_history` 依赖改为消费 54 张 `whf_cn_eq_stock_{bs,con}_1d_*` dense 日频 state panel (由 `exploration/build_state_panels.py` 经 `MatrixBuilder.build_factor_frame` 构建)。panel 语义: BS 为"最新报告期最新可见值" as-of 展开 (等价 `_nth_latest_by_column(·,0)`), consensus 为按 5/1 base year 切换的预测年偏移 pick (等价 `_consensus_pick`); 逐日仅由 `ann_date<=T` 观测构成, PIT 安全。`factor.py` pick 层按"panel 依赖是否在 data"分发, 公式与参数零改动; 等价性由 `exploration/smoke_state_panels.py` 三窗口 (含跨 5/1 切换) 新旧路径逐 cell 比对 + 报告季截止日 16 点抽查验证。JOR/JOR_NEUTRAL 为公告事件语义, 不转 panel。注意: 本批 panel 构建语义与 `build_factor_matrices.py` 已禁用的 TTM/Q/growth precomp (last-revision 口径缺陷) 无关。
- `third_party_public`: 暂无公式数据合约；未来三方 API 接入后，每个空壳因子应声明外部 API/cache/matrix 映射。
- `self_built_zipline_unlisted`: 暂不复现公式；先追溯 F2 `WorkSpace` / `NFQuant` / 缺失配置，再决定自建迁移或三方空壳。
- `smoke_only_non_f2`: 非 F2 覆盖范围，不建立数据合约。
- Barra: 映射到 mkt；GoGoal/Wind 一致预期按原始来源对齐。

## SPEC.6 因子集声明

本项目是多因子池项目。全量盘点见 `exploration/factor_inventory.csv`；F2 因子类注册见 `exploration/factor.py`，不包含 `ignored_smoke_only` 条目。

状态汇总:

| status | count |
|---|---:|
| formula_migrated_pending_align | 250 |
| external_stub | 154 |
| ignored_smoke_only | 257 |
| needs_migration | 26 |

## SPEC.7 Backtest 参数表

首轮 construct 已完成静态加载、已迁移公式短窗口 dry-run 与代表因子 `FactorRunner` 内存 score smoke；不跑完整回测。后续公式迁移批次先使用 F2 smoke 短区间做样本锚点，再扩大到标准 score backtest。

### 7.1 score 计算参数 (FactorRunner.run_many)

| 参数 | 当前值 | 是否非默认/必填 | 来源 | 影响 | 备注 |
|---|---|---|---|---|---|
| `start` | `2010-01-04` | 必填 | [假设] | score 计算起点 | 财务 PIT 数据始于 2005, 预留 5 年 lookback |
| `end` | `2025-12-31` | 必填 | [假设] | score 计算终点 | 行情覆盖至 2026-06-08 |
| `universe` | `all_market` | 默认 | [假设] | 全市场 | WHF 旧因子池默认全市场 |
| `close_field` | `ricequant_cn_eq_stock_quote_1d_close` | 默认 | [默认] | score 日期/标的对齐 | RQ 收盘价 |
| `adj_factor_field` | `ricequant_cn_eq_stock_quote_1d_adj_factor` | 默认 | [默认] | 复权口径 | 米筐复权因子 |

### 7.2 标准 Backtest 参数 (FactorScoreBacktestParams)

| 参数 | 当前值 | 默认值 | 是否非默认/必填 | 来源 | 影响 | 备注 |
|---|---|---|---|---|---|---|
| `rebalance_period` | `20` | 无 | 必填 | [假设] | 收益评价窗口 | 月度调仓 20 交易日 |
| `entry_lag` | `1` | `1` | 默认 | [假设] | T+1 建仓 | |
| `n_groups` | `10` | `10` | 默认 | [假设] | 十分组 | |
| `direction` | `high` | `high` | 默认 | [假设] | 高分做多 | 部分因子可能需 low |
| `benchmark` | `偏股混合基金指数` | `偏股混合基金指数` | 默认 | [默认] | 基准 | |
| `winsorize_sigma` | `3.0` | `3.0` | 显式 | [假设] | 评价层截面极值处理 | |
| `standardize` | `none` | `rank_pct` | 非默认 | [假设] | 因子值已在 post_process 做了 5 口径, backtest 端不重复做 | |
| `exclude_st` | `true` | `false` | 非默认 | [默认] | ST 剔除 | |
| `exclude_suspended` | `true` | `false` | 非默认 | [默认] | 停牌剔除 | |
| `min_listing_days` | `60` | `None` | 非默认 | [默认] | IPO 60 日 | |

### 7.2.1 截面处理阶段声明 (防重复处理)

| 操作 | factor post_process 阶段 | backtest preprocess 阶段 | 处理域/样本池 | 是否重复 | 结论 |
|---|---|---|---|---|---|
| winsorize | 是: `non_neutralized` | `winsorize_sigma=3.0` | 全市场 / 全市场 | 是但域相同 | backtest 端可与 post_process 重复, 评价排序层 |
| standardize | 是: `pct_nn/pct` | `standardize=none` | 全市场 / 全市场 | 否 | backtest 端显式不做, 因子值已有多口径 |
| neutralize | 是: `market_neutralized/market_industry_neutralized` | `neutralize_industry=false` | 全市场 / 全市场 | 否 | backtest 端显式不做, 因子值已有多口径 |

## SPEC.8 Backtest 预期

- `formula_migrated_pending_align` 可进行短区间 smoke 差异审计，但未完成全量对齐前不进入 standard。
- `external_stub` / `needs_migration` 当前预期均为全 NaN 或未计算，不作为有效 IC。
- 早前 `230` 个公式通过 `execute_factor` 级 `5`-bar dry-run：区间 `2015-06-26` 至 `2015-07-02`，30 只股票样本，运行失败 `0` 个；新增 `VWAP_CLOSE_EP_*` 与 7 个高频 owner temp matrix 因子已通过 20 日期 smoke。该验证只证明 BaseFactor 依赖加载与 calc 可执行，不替代全量 FactorRunner score/backtest。
- 代表公式族 `FactorRunner` 内存 score smoke 已覆盖 `10` 个因子、`30` 只股票样本与 `5` 个交易日窗口，运行失败 `0` 个；收集 public 后处理步骤 `raw, n_raw, n_close_nn, market_neutralized, n_close, pct_nn, pct, final` 均可产出。该验证不落 `rounds/` score 产物，不替代正式 backtest。
- 已新增可重复锚点审计脚本 `exploration/smoke_audit.py`；已完成 `2015-06-26` `n_raw` 全量 `235` 个已迁移公式审计，并基于既有 CSV 逐项相关性按用户更新后的 growth/profit 普通 0.90 门槛重算，结果为通过 `215`、未通过 `5`、缺少 legacy 锚点 `13`、有效样本不足 `2`。结果文件: `exploration/smoke_audit_n_raw_20150626_all.csv` / `exploration/smoke_audit_n_raw_20150626_all.json`。示例: `ADJ_TURNOVER_SLHTZB pass corr=0.956793; BP_SLHTZB pass corr=0.999992; CFOP_SLHTZB pass corr=0.999268; CFO_NP_DIFF_SLHTZB pass corr=0.999999; EP_Q_SLHTZB pass corr=0.999987; SP_Q_SLHTZB pass corr=0.999995; SP_SLHTZB pass corr=0.998498; OPP_SLHTZB pass corr=0.997108; ASSETTURNOVER_SLHTZB pass corr=0.974023; APB_MA_5_250_SLHTZB pass corr=0.992378; RVOL_180_SLHTZB pass corr=0.963708; VTA_120_SLHTZB pass corr=0.956712; DP_TTM_SLHTZB pass corr=0.946234; VWAP_CLOSE_EP_60_SLHTZB pass corr=0.971618`。
- `exploration/smoke_audit.py` 支持极值消融诊断：默认按 residual / legacy_abs / aqh_abs 三种排序剔除 1/5/10/20 个极值，输出剔除后相关性、最佳提升方案与 top residual outlier 清单，用于破格过筛前的必要证据链。
- 高频 owner temp matrix 批次已完成 `20` 个日期、`7` 个因子的 `n_raw` smoke，`140` 个截面全部通过普通 0.90 门槛；结果文件: `exploration/smoke_audit_n_raw_20dates_hf_temp_pass7.csv` / `exploration/smoke_audit_n_raw_20dates_hf_temp_pass7.json`；最低/中位相关性: HF_AMIHUD_MEAN_5 min/median 0.972737/0.987093; HF_AMIHUD_STD_5 0.918489/0.966718; HF_VOL_SPIKE_MOMENT_MEAN_5 0.972196/0.994417; HF_VOL_SPIKE_MOMENT_STD_5 0.930496/0.978126; HF_PRICE_SPIKE_MOMENT_MEAN_5 0.970506/0.996861; HF_TURNOVER_SPIKE_MOMENT_MEAN_5 0.970583/0.994215; HF_TURNOVER_SPIKE_MOMENT_STD_5 0.939706/0.977577。注意: 该 smoke 结果来自迁源前产物；2026-06-15 改用 `cn_cs_quote_1m` rebuild 后，进入 standard 前需重跑同一 20 日 `n_raw` align。
- 未过门槛的 `HF_PRICE_SPIKE_MOMENT_STD_5` 已完成候选极值消融诊断。追加极值消融诊断文件 `exploration/hf_price_spike_std_outlier_audit_n_raw_last_n.csv` / `exploration/hf_price_spike_std_outlier_audit_n_raw_last_n.json`：当前最佳 `93500:150000`、`shift(-5)`、`last5`、跨日 `std(ddof=1)` 候选 20 日审计通过 17 个截面、失败 3 个截面，最低/中位相关性 0.892656/0.985222；失败日为 20150630、20150701、20150702。三个失败截面按 residual 剔除 top1 后相关性分别升至 0.905425、0.901762、0.905061，剔除 top5 后均超过 0.915；top residual 稳定集中于 600576.SH、002454.SZ、002449.SZ 等少数股票。该结果支持继续追旧 HMD/manual 分钟数据极值差异，但尚未完成旧值或供应商差异归因，故不触发破格过筛。
- 未过门槛的 `HF_VOL_PERIOD_MEAN_5` / `HF_VOL_PERIOD_STD_5` 已完成候选极值消融诊断。追加极值消融诊断文件 `exploration/hf_vol_period_outlier_audit_n_raw_last_n-legacy_plus10-bday_closed_range.csv` / `exploration/hf_vol_period_outlier_audit_n_raw_last_n-legacy_plus10-bday_closed_range.json`：`last_n` 与旧 `get_avail_date_list` 等价的 `legacy_plus10` 结果一致，`bday_closed_range` 显著更差（120 个候选截面中失败 24 个、最低 0.722663），因此继续以 `last_n/legacy_plus10` 作为当前最佳候选。`HF_VOL_PERIOD_MEAN_5` 20 日失败 2 个截面，最差 20200702 corr=0.883934，按 residual 剔除 top1 后 corr=0.930247（20200629 为 0.914431），top residual 集中在 600022.SH、603590.SH 等少数股票；`HF_VOL_PERIOD_STD_5` 20 日失败 4 个截面，最差 20200701 corr=0.847584，按 residual 剔除 top1 后 corr=0.924950，其他失败日 top1 后均 >0.928，top residual 集中在 603590.SH、600022.SH、600307.SH 等少数股票。该结果支持继续深挖旧 HMD/manual 分钟数据极值差异，但尚未完成供应商/旧值归因，故不触发破格过筛，仍保持 `needs_migration`。
- SPREAD_BIAS owner temp matrix 批次已完成 `20` 个日期、`6` 个因子的 `n_raw` smoke，`120` 个截面全部通过普通 0.90 门槛；结果文件: `exploration/smoke_audit_n_raw_20dates_spread_bias_temp_pass6.csv` / `exploration/smoke_audit_n_raw_20dates_spread_bias_temp_pass6.json`；最低/中位相关性: SPREAD_BIAS_5 min/median 0.987037/0.998155; SPREAD_BIAS_20 0.989578/0.998622; SPREAD_BIAS_60 0.991825/0.998716; SPREAD_BIAS_120 0.973551/0.994690; SPREAD_BIAS_180 0.973595/0.993806; SPREAD_BIAS_250 0.972695/0.992309。关键修正为 Wind 中信三级行业指数同名新旧代码按旧/退市代码优先，贴近 WHF 旧 index_list/AIndexDescription。
- GPM Gild fallback 批次已完成 `20` 个日期、`GPM_SLHTZB` 的 `n_raw` smoke，`20` 个截面全部通过普通 0.90 门槛；结果文件: `exploration/smoke_audit_n_raw_20dates_gpm_gild_20260607.csv` / `exploration/smoke_audit_n_raw_20dates_gpm_gild_20260607.json`；最低/中位相关性: GPM min/median 0.989161/0.999021。该矩阵当前只覆盖 smoke 日期，standard 入库前需迁移稳定 pipeline 或拆为 base field matrix 依赖。
- ROA delta Gild fallback 批次已完成 `20` 个日期、`2` 个因子的 `n_raw` smoke 候选审计；候选枚举文件: `exploration/roa_delta_gild_candidate_audit_n_raw_20dates_20260607.csv` / `exploration/roa_delta_gild_candidate_audit_n_raw_20dates_20260607.json`；正式迁移 smoke 文件: `exploration/smoke_audit_n_raw_20dates_roa_ex_q_delta_gild_20260607.csv` / `exploration/smoke_audit_n_raw_20dates_roa_ex_q_delta_gild_20260607.json`；摘要: ROA_EX_Q_DELTA Gild derived扣非净利qdiff + BS totalassets direct 20/20 pass, min/median 0.957634/0.997272; avg denominator also 20/20 pass, min/median 0.945832/0.980723; ROA_Q_DELTA best Gild parent net profit candidate only 13/20 pass, min/median -0.191766/0.900216。其中 `ROA_EX_Q_DELTA` 迁移为 `temp_gild_cn_eq_stock_profit_1d_roa_ex_q_delta_derived_deduct_bs_direct`，`ROA_Q_DELTA` 继续保持 `needs_migration`。
- 每个迁移批次必须至少对 `/Users/panyue/Downloads/trans/<factor>/n_raw/<date>.csv` 做样本锚点差异审计。
- smoke 通过门槛按用户口径执行: 普通因子截面相关性 `> 0.90`；仅原始公式调用 `mkt.cn_eq_stock_val*` 远端数据的估值类因子截面相关性 `> 0.80`；fund 类截面相关性 `> 0.70`。
- 当前分类规则: 仅 `style == 'fund'` 或因子名 `FUND_` 前缀走 fund 门槛；`growth` / `profit` 明确按普通 0.90 门槛；仅显式标记为 `mkt.cn_eq_stock_val*` 远端估值来源的公式走估值类门槛；其余因子包括普通 RQ/财务/行情推导的 value 风格因子均走普通门槛。
- 破格过筛机制: 若迁移因子未达对应 smoke 门槛，但极值消融显示相关性主要由少数极值点拖低，且逐点对比 RQ/Wind/Gild 同标的、同报告期、同指标 PIT 证据后，可明确归因为原始旧因子异常或供应商间显著数据差异，则可标记为破格过筛迁移；破格记录必须写入 `reason` / `ALIGN_REPORT.md`，包含最差日期、剔除规则、剔除前后相关性、极值股票清单、供应商对比结论与是否允许进入后续 standard 审计。
- 未达到对应 smoke 门槛且不能满足破格证据链的公式不得进入 standard，继续保持 `needs_migration` 或 `formula_migrated_pending_align` 的未通过状态，并做数据口径或旧公式审计。

## SPEC.9 前视偏差清单

- 旧 zipline `compute(today, assets, out, ...)` 迁移时必须保持逐 bar 语义，只读 `data` 字典。
- 旧代码中的 `/data1`, `/data`, `/data3`, `/data/Public/Factor` 均不能进入 AQH factor.py。
- 高频分钟因子中的旧日内未来窗口只能作为收盘后日频截面中间产物复刻；`factor.py` 不得直接读取分钟 raw，也不得把 BaseFactor 改为 panel 级批量输出。若需要把日内未来窗口改成盘中可交易信号，必须单独停下做 SPEC 偏差审计，不自动改参数或方向。
