# SPEC — commodity_gru_intraday15m

> **factor_code**: `COMMODITY_GRU_INTRADAY15M`
> **factor_name**: `商品期货15m动态日内GRU截面因子`
> **author**: `panyue`
> **version**: `0.3.2-monthly-alpha5`
> **status**: research / r2 baseline done + r3 ablation running + monthly alpha5 queued
> **pipeline_method**: `auto-factor-replicate / commodity_gru_intraday15m`

## 1. 研究目标与边界

本项目把 `factor/panyue/xlstm_factorvae_multifreq` 已收敛的股票截面深度学习框架迁移到全品种商品期货截面：用连续主力合约 15 分钟日内序列训练 GRU 类模型，输出每日商品截面 alpha score。

关键边界：

- 资产域：全品种商品期货，排除股指/国债等金融期货；动态 universe，不固定列数。
- 数据频率：底层使用 RiceQuant 合约 1m 原始行情，聚合为 15m bar；采样步长是交易日。
- 输入窗口：`lookback_days=30` 个交易日；每个交易日保留该品种实际出现的 15m bar 数量，用 `bar_mask` 区分真实 bar 与 padding。
- r2 数据口径：构建换月复权因子，训练、推理和回测统一使用复权后的主力连续价格；主力合约在 OI 排名变化后延迟 2 个交易日切换。
- r2+ 标签/调仓：未来收益标签决定回测调仓频率；5D 对应周末调仓，10D 对应双周调仓，20D 对应月底调仓，仍保持 T 日信号、T+1 close 建仓。r2 使用 10D 标签，因此 r2 baseline 也按双周调仓评价。
- 服务区间：`2020-01-01` 至 `2025-12-31`。
- 年度模型：checkpoint 按信息集截止年 `asof_year` 命名；训练 `asof_year=2019-2024`，推理 `infer_year=2020-2025`。2025 只推理，加载 `asof_year=2024` checkpoint；不训练 `asof_year=2025`，因为它对应 2026 推理。
- `calc()` 不隐式训练；训练/推理通过 artifact 命令或 `exploration/train.py` 显式调度。

年度切分：

| infer_year | checkpoint_asof_year | train_start | train_end / train_asof | valid 切分 | infer_start | infer_end | 说明 |
|---|---:|---:|---:|---|---:|---:|---|
| 2020 | 2019 | 2010-01-01 | 2019-12-31 | 训练窗口末 10% 日期 | 2020-01-01 | 2020-12-31 | OOS 推理 |
| 2021 | 2020 | 2011-01-01 | 2020-12-31 | 训练窗口末 10% 日期 | 2021-01-01 | 2021-12-31 | OOS 推理 |
| 2022 | 2021 | 2012-01-01 | 2021-12-31 | 训练窗口末 10% 日期 | 2022-01-01 | 2022-12-31 | OOS 推理 |
| 2023 | 2022 | 2013-01-01 | 2022-12-31 | 训练窗口末 10% 日期 | 2023-01-01 | 2023-12-31 | OOS 推理 |
| 2024 | 2023 | 2014-01-01 | 2023-12-31 | 训练窗口末 10% 日期 | 2024-01-01 | 2024-12-31 | OOS 推理 |
| 2025 | 2024 | 2015-01-01 | 2024-12-31 | 训练窗口末 10% 日期 | 2025-01-01 | 2025-12-31 | 2025 只推理；不训练 asof_year=2025 |

评价注意：r2 标签 horizon 为 10 个交易日，则 `2025-12-31` 前最后约 10 个交易日可输出 score，但不能在无 2026 数据时计算完整 forward return 评价。

## 2. 数据合同

### 2.1 上游数据

首版 research builder 使用已落地 raw 数据：

| 数据集 | 路径 | 用途 | 当前约束 |
|---|---|---|---|
| `cn_fut_contract_quote_1m` | `.data/raw/ricequant/cn_fut_contract_quote_1m/<underlying>/<year>.parquet` | 合约级 OHLCV/OI/avg，构建 15m 主力连续、换月复权因子、同刻近远月价差 | research 临时 builder 可读；standard 前需迁入 data pipeline / matrix |
| `cn_fut_index_quote_1m` | `.data/raw/ricequant/cn_fut_index_quote_1m/<underlying>/<year>.parquet` | 主力合约映射校验源；可用时优先校验 main contract | 部分品种年份缺失，不能作为唯一来源 |
| `cn_fut_dominant` / `cn_fut_dominant_quote_1d` | `.data/raw/ricequant/...` | 目标主力映射/连续日线源 | 当前本地日线主力覆盖不足 2020-2025；r1 不依赖其覆盖 |

数据原则：训练脚本可以在 research 阶段构建临时 pack，但 `factor.py` 不直接消费 raw；standard 入库前，15m pack / score 产物必须迁移为 standard artifact 或 matrix，并补齐 `.data/matrix/*.md` 元数据。

### 2.2 universe

基础候选品种来自 `cn_fut_contract_quote_1m` 目录，保留商品交易所：

- DCE / SHFE / CZCE / INE / GFEX
- 排除 CFFEX 股指/国债期货
- 每个服务日的可交易截面由当日有效主力 15m bar、有效价格、有效标签共同决定

新上市、退市、阶段性缺数据品种通过动态 mask 处理，不因品种历史不足而降低 `lookback_days`。

### 2.3 主力连续、换月与复权

主力合约选择与切换：

1. 从 `cn_fut_contract_quote_1m` 按 `trading_date × contract_code` 聚合日级 `open_interest`，以 `open_interest` 最大为候选主力，成交量作为 tie-breaker，maturity 早者作为最终 tie-breaker。
2. 若候选主力在 T 日出现变化，实际主力在 T+2 个交易日切换；前两个交易日无法完整延迟时使用当日候选主力。
3. 主力合约在日级切换，日内不切换；同一 `trading_date` 的 15m bar 都取同一个实际主力合约。
4. `cn_fut_index_quote_1m` / `cn_fut_dominant` 当前仅作为后续校验源；r2 的主力事实源仍是合约级 1m 行情重建的 OI 排名。

换月复权因子：

- r2 构建 `adj_factor`，训练、推理、标签和回测收益均使用 `adjusted_price = raw_price × adj_factor`。
- 初始 `adj_factor=1`；当实际主力在 E 日从旧合约切到新合约时，若 E 日旧/新合约收盘价均可得，则：

```
adj_factor_new = adj_factor_old × raw_close_old(E) / raw_close_new(E)
```

- 这使切换日新合约的 adjusted close 与旧合约同日 close 对齐，避免把合约价差跳变当成策略收益；若旧合约 E 日价格缺失，则沿用上一复权因子并记录在 pack meta 的 adjustment fallback 统计。
- pack 同时保留 `raw_close` 与 `adj_factor` 供审计，但模型/回测默认消费 `close=adjusted_close`。

### 2.4 15m bar 构造

对每个 `underlying × trading_date`：

- 先按主力合约过滤 1m bar；
- 使用 `dt` 排序，按 15 分钟 bucket 聚合；
- `open` = bucket 第一笔 open；
- `high` = bucket 最高 high；
- `low` = bucket 最低 low；
- `close` = bucket 最后一笔 close；
- `avg` = raw `avg` 的成交量加权均值；若不可用则用 bucket close；
- `volume` = bucket volume 求和；
- `open_interest` = bucket 最后一笔 open_interest。

不同品种、不同交易所、是否有夜盘、夜盘长度差异全部保留在 `bar_mask`：

```
X:        [sample, asset, lookback_days, max_bars_per_day, features]
bar_mask: [sample, asset, lookback_days, max_bars_per_day]
```

模型只在 `bar_mask=True` 的位置做 masked pooling / masked attention；padding 值在 scaler 后可为 0，但不能被当成真实 0 特征。

### 2.5 同一 15m 时刻近远月价差

本项目 r2 使用两条同一 15m 时刻价差序列，价差本身使用原始合约价格比值，不乘复权因子：

```
roll_spread_next_maturity_15m = log(price_main_contract(t) / price_next_maturity_contract(t))
roll_spread_oi2_15m = log(price_main_contract(t) / price_oi_rank2_contract(t))
```

定义：

- `main_contract(t)`：该品种该 `trading_date` 的实际主力合约，即 OI 候选主力延迟 2 个交易日后的合约。
- `next_maturity_contract(t)`：同品种中到期晚于实际主力、且同一 15m bucket 有有效 bar 的最近一个合约。
- `oi_rank2_contract(t)`：同品种当日 OI/volume 排序中，剔除实际主力后的最高 OI 合约；若延迟切换导致实际主力不是当日 OI 第一，则该字段可等于当日 OI 第一合约。
- `price_*`：优先使用 15m `avg`，缺失时使用 15m `close`。
- 若同刻对手合约缺失，相应 spread 记 NaN，valid flag 记 0；scaler 后填 0 仅作为缺失占位，模型同时看到 valid flag。

## 3. 特征与标签

### 3.1 输入特征

每个真实 15m bar 的特征：

| 字段 | 构造 | 处理 |
|---|---|---|
| `open` | 主力 15m adjusted open | `log(open / ref_close)` |
| `high` | 主力 15m adjusted high | `log(high / ref_close)` |
| `low` | 主力 15m adjusted low | `log(low / ref_close)` |
| `close` | 主力 15m adjusted close | `log(close / ref_close)` |
| `avg` | 主力 15m adjusted VWAP/avg | `log(avg / ref_close)` |
| `volume` | 主力 15m volume | `log1p(volume)` |
| `open_interest` | 主力 15m OI | `log1p(open_interest)` |
| `roll_spread_next_maturity_15m` | 主力 vs 次月合约同刻价差 | 原值，缺失配 valid flag |
| `roll_spread_next_maturity_valid` | 次月价差是否有效 | 0/1 |
| `roll_spread_oi2_15m` | 主力 vs OI rank2 合约同刻价差 | 原值，缺失配 valid flag |
| `roll_spread_oi2_valid` | OI rank2 价差是否有效 | 0/1 |
| `main_changed` | 当日主力相对上一交易日是否切换 | 0/1，当天所有 bar 重复 |

`ref_close` 为该样本窗口末交易日主力最后有效 adjusted close；这对齐股票模型“价格除以窗口末收盘价”的量纲消除思想。全部连续特征使用训练窗口内 median ± `7 × MAD` winsorize，再按 MAD scale 标准化；mask 位置在标准化后填 0。

### 3.2 标签

默认标签为复权主力连续相对收益：

```
y_10d(T) = adjusted_close_main(T + 10) / adjusted_close_main(T + 1) - 1
```

其中 T 是信号日，信号在 T 日开盘前生成，入场按 AQH 默认回测铁律使用 T+1 close，评价 horizon=10 个交易日。若后续用户确认商品策略应改为 T 日开盘或 T 日夜盘执行，必须先更新 SPEC，再改代码。

训练目标使用截面连续回归，不做分类标签。r1.1 起对齐股票截面打分模型的 alpha/risk 双头口径：

- 主损失：`alpha_mean` 对有效截面的 `y_10d` zscore 做 MSE。
- 辅助训练项：`[1, alpha_mean, risk_factors]` 对同一截面 zscore 标签做 OLS 重构损失；全部 alpha/risk 因子做正交惩罚；`alpha_mean` 加 soft RankIC 损失。
- 辅助监控：daily rankIC / Pearson IC / R2，其中 R2 使用 zscore 标签口径。
- 早停指标：`val_rankic`，对齐最终交付的截面排序 score。

## 4. 模型结构

采用两级 masked GRU + alpha/risk 双头：

1. **DayBarEncoder**：对每个 `asset × day` 的变长 15m bar 序列编码，输入 `[N, B, F] + bar_mask`，输出 day embedding。
2. **SeqEncoder**：对 `lookback_days=30` 的 day embedding 使用 ResNet1D + 双向 GRU 编码，输出 asset embedding。
3. **AlphaRiskHead**：共享 `LayerNorm -> Linear -> GELU -> Dropout` 后分为 `alpha_head=3` 与 `risk_head=3`。
4. **Score 输出**：对外 score 固定为 `alpha_factors.mean(dim=1)`；risk 因子只参与训练中的重构与正交约束，不直接进入交付 score。

默认超参：

| 参数 | 值 |
|---|---:|
| `lookback_days` | 30 |
| `bar_size_minutes` | 15 |
| `d_in` | 12 |
| `day_hidden_dim` | 48 |
| `seq_hidden_dim` | 64 |
| `seq_gru_layers` | 2 |
| `bidirectional` | true |
| `dropout` | 0.1 |
| `alpha_heads` | 3 |
| `risk_heads` | 3 |
| `risk_r2_loss_weight` | 1.0 |
| `orth_loss_weight` | 0.5 |
| `rankic_loss_weight` | 1.0 |
| `soft_rank_tau` | 0.1 |
| `seeds` | 0,1,2,3,4 |
| `max_epochs` | 80 |
| `early_stop_patience` | 8 |
| `mad_k` | 7 |

商品截面资产数远小于 A 股，r1.1 不照搬股票模型的 16 alpha + 16 risk 规模，改为 3 alpha + 3 risk。risk 路径暂不引入 ASTGNN / cross-stock attention，只保留线性 risk head；后续若商品截面扩大或 risk 约束有效，再另开 round 做 risk mix 消解。

兼容性：r2 的 `d_in=12`、`horizon_days=10`、`checkpoint_version=3` 与 r1/r1.1 checkpoint 均不兼容，必须写入 `rounds/r2/checkpoints/stage1` 并重新训练年度 checkpoint。

## 5. 训练、推理与产物

目录约定：

```
rounds/r2/
├── packs/
│   ├── commodity_intraday15m_pack.npz
│   └── commodity_intraday15m_pack_meta.json
├── checkpoints/
│   └── stage1/{asof_year}/seed_{seed}.pt
├── logs/
│   └── train_metrics.jsonl
└── results/
    └── score_{infer_year}.parquet
```

artifact 命令：

- `plan:2020-2025`：列出 `infer_year=2020-2025` 对应的 `asof_year=2019-2024` 训练任务，不执行。
- `build-pack:2010-2025`：从 raw 构建 r2 research pack，包含 T+2 主力、换月复权因子、两条价差序列。
- `train-asof:2019-2024`：训练信息集截止年 2019-2024 的年度 checkpoint；不训练 asof_year=2025；每个 `asof_year` 内 5 个 seed 并行训练，年度之间仍按时间顺序推进；r2 使用 10D 标签。
- `infer:2020-2025`：加载 checkpoint 推理服务年 score；使用 seed 0-4 ensemble。

`infer:2020-2025` 的含义是推理 2020、2021、2022、2023、2024、2025 六个 score 文件；其中 2025 score 加载 `asof_year=2024` checkpoint。不会训练 `asof_year=2025`，因为该 checkpoint 将服务 2026。

## 6. 构建检查点

r1 construct 最低检查：

- SPEC 与 manifest 存在，并记录 pipeline_method。
- `exploration/data_pack.py` 可解析 raw schema 并构建小样本 pack。
- `exploration/model.py` 对动态 bar mask 的前向输出形状正确。
- `exploration/train.py smoke` 能用合成或极小真实样本完成 1 epoch 前向/反向。
- `exploration/factor.py` 的 `handle_artifacts()` 能返回训练/推理 plan，`calc()` 在无 score artifact 时返回 NaN，不隐式训练。

## 7 Backtest参数表

### 7.1 score 计算参数 (FactorRunner.run_many)

| 参数 | 当前值 | 是否非默认/必填 | 来源 | 影响 | 备注 |
|---|---:|---|---|---|---|
| `start` | `2020-01-01` | 必填 | 用户指令 / SPEC.1 | score 计算起点 | 使用年度 OOS 推理 score 起点 |
| `end` | `2025-12-31` | 必填 | 用户指令 / SPEC.1 | score 计算终点 | 2025 只推理，不训练 asof_year=2025 |
| `universe` | `cn_commodity_futures_all` | 必填 | SPEC.2 | 商品动态 universe | 全品种商品期货，排除金融期货 |
| `ids` | — | 非默认时必填 | 不适用 | 指定标的列表 | 使用动态 universe，不指定固定 ids |
| `skip_post` | — | 非默认时必填 | 不适用 | 跳过后处理 | 不跳过 |
| `close_field` | `pack.close` | 必填 | SPEC.5 | score 日期/标的对齐价格 | research 阶段直接使用 `rounds/r2/packs/commodity_intraday15m_pack.npz` 内复权主力连续 close |
| `adj_factor_field` | `pack.adj_factor` | 非默认时必填 | SPEC.2.3 | 复权口径 | r2 已在 pack 构建阶段把复权因子应用到 OHLC/avg/close，回测不再重复乘复权 |

### 7.2 标准 Backtest 参数 (FactorScoreBacktestParams)

| 参数 | 当前值 | 默认值 | 是否非默认/必填 | 来源 | 影响 | 备注 |
|---|---:|---:|---|---|---|---|
| `rebalance_mode` | `biweekly` | `month_end` | 非默认必填 | 用户指令 / SPEC.3.2 | 双周最后一个有效 score 日出信号 | r2 10D 标签对应双周调仓 |
| `rebalance_period` | `10` | 无 | 必填 | 用户指令 / SPEC.3.2 | 标准校验/报告字段 | 5D=`week_end`; 10D=`biweekly`; 20D=`month_end` |
| `entry_lag` | `1` | `1` | 必填 | AQH P13 / SPEC.3.2 | T 日 score 到建仓日延迟 | T 日信号，T+1 close 建仓 |
| `n_groups` | `5` | `10` | 非默认必填 | 用户指令 | 分组数量 | 五分组 |
| `direction` | `high` | `high` | 建议显式 | 模型 score 定义 | 高分做多方向 | top 组为高 score |
| `benchmark` | `eligible_equal_weight` | `偏股混合基金指数` | 非默认必填 | 商品期货域 | 基准 | 每次月末调仓时对有效商品等权 |
| `benchmark_field` | — | `None` | 非默认时必填 | 不适用 | 基准收盘价 matrix | 使用回测脚本现场构造等权基准 |
| `universe` | `cn_commodity_futures_all` | `None` | 非默认必填 | SPEC.2 | 回测池 | 与 score universe 一致 |
| `start` | `2020-01-01` | `None` | 非默认必填 | 用户指令 / SPEC.1 | 回测起点 | 与 OOS score 起点一致 |
| `end` | `2025-12-31` | `None` | 非默认必填 | 用户指令 / SPEC.1 | 回测终点 | 最后 horizon 不完整处仅做可交易日收益，不做完整 10D label 评价 |
| `fuzzy_rebalance_start` | `false` | `true` | 非默认必填 | 用户指令 | 多起点 staggered | 双周回测只保留从首个有效 score 日开始的主路径 |
| `winsorize_sigma` | `None` | `3.0` | 必填 | 模型 score 排序评价 | 截面极值处理 | 分组/TopN 只依赖排序，显式 no-op |
| `standardize` | `rank_pct` | `rank_pct` | 必填 | factor.py post_processing / 模型 score 排序评价 | 截面标准化 | 直接消费年度 raw score artifact 时在回测脚本内做日截面 rank_pct |
| `neutralize_industry` | `false` | `false` | 建议显式 | 商品期货域 | 行业中性化 | 不做 |
| `industry_scheme` | — | `None` | 非默认时必填 | 不适用 | 行业体系 | 不做 |
| `industry_field` | — | `None` | 非默认时必填 | 不适用 | 行业 matrix | 不做 |
| `min_listing_days` | `None` | `60` | 非默认必填 | 商品动态 universe | 新上市过滤 | 由 pack 有效 close/score 自然过滤，不套股票 IPO 规则 |
| `exclude_st` | `false` | `true` | 非默认必填 | 商品期货域 | ST 剔除 | 不适用 |
| `exclude_suspended` | `false` | `true` | 非默认必填 | 商品期货域 | 停牌剔除 | 不适用，使用有效 close/score mask |
| `exclude_untradeable` | `true` | `true` | 建议显式 | 商品期货域 | 不可交易剔除 | 以 entry_date 有效 close 判定 |
| `close_field` | `pack.close` | 股票 close | 非默认必填 | SPEC.5 | 收益计算价格 | `rounds/r2/packs/commodity_intraday15m_pack.npz` 内复权主力连续 close |
| `adj_factor_field` | `pack.adj_factor` | 股票复权因子 | 非默认必填 | SPEC.2.3 | 复权口径 | pack 已应用复权；保留 `adj_factor` 供审计 |
| `tradeable_field` | `pack.close.notna` | 股票全市场成员 | 非默认必填 | 商品期货域 | 可交易 mask | entry_date close 有效即视为可交易 |
| `st_field` | — | 股票 ST | 非默认时必填 | 不适用 | ST mask | 不适用 |
| `suspended_field` | — | 股票停牌 | 非默认时必填 | 不适用 | 停牌 mask | 不适用 |
| `listed_date_field` | — | 股票上市日 | 非默认时必填 | 不适用 | 上市天数 | 不适用 |
| `autocorr_lags` | `(1, 5, 20)` | `(1, 5, 20)` | 建议显式 | AQH 默认 | 自相关诊断 | 单位为 score 行频 |
| `top_bottom_strategy` | `top5_long_bottom5_short; top3_long_bottom3_short_variant` | — | 非默认必填 | 用户指令 | 额外策略回测 | 按标签 horizon 对应频率调仓；top5/top3 等权做多、bottom5/bottom3 等权做空；输出多头单腿、空头单腿与合并多空，单边费率 0.0015 |
| `require_universe_preprocess` | `true` | `true` | 建议显式 | AQH 默认 | universe 预处理门控 | 本表已显式声明 winsorize/standardize |

### 7.2.1 截面处理阶段声明 (防重复处理)

| 操作 | factor post_process 阶段 | backtest preprocess 阶段 | 处理域/样本池 | 是否重复 | 结论 |
|---|---|---|---|---|---|
| winsorize | `是: MAD_WINSORIZE_3SIGMA` | `winsorize_sigma=None` | factor.py runner 域 / 年度 raw score artifact | 否 | 直接消费年度 raw score 时不再做 winsorize |
| standardize | `是: STANDARDIZE_RANK` | `standardize=rank_pct` | factor.py runner 域 / 年度 raw score artifact | 域不同 | 回测直接读取 `score_{year}.parquet`，需在 artifact 域显式 rank_pct 后评价 |
| neutralize | `否` | `neutralize_industry=false` | 商品全品种动态池 | 否 | 不做行业中性化 |

### 7.3 legacy 参数换算记录

| 原写法 | 换算为 Backtest 参数 | 依据 | 备注 |
|---|---|---|---|
| 周末调仓 | `rebalance_mode=week_end`, `rebalance_period=5` | 用户指令 / horizon=5D | 每周最后一个有效 score 日出信号，T+1 close 建仓 |
| 双周调仓 | `rebalance_mode=biweekly`, `rebalance_period=10` | 用户指令 / horizon=10D | 每两周取一个周末信号，T+1 close 建仓 |
| 月底调仓 | `rebalance_mode=month_end`, `rebalance_period=20` | 用户指令 / horizon=20D | 每月最后一个有效 score 日出信号，T+1 close 建仓 |
| T+1 close 建仓 | `entry_lag=1` | AQH P13 / SPEC.3.2 | 信号日后下一交易日收盘建仓 |
| 5 组 | `n_groups=5` | 用户指令 | 商品截面五分组 |
| top5 / bottom5 多空 | `top_bottom_strategy=top5_long_bottom5_short` | 用户指令 | 额外输出独立策略结果 |
| top3 / bottom3 多空 | `top_bottom_strategy=top3_long_bottom3_short_variant` | 用户追加指令 | 输出 `COMMODITY_GRU_INTRADAY15M_TOP3` 变体，包含多头单腿、空头单腿与合并多空 |

### 7.4 runtime / artifact inputs (模型类因子必填)

| 参数 | 当前值 | 是否必填 | 来源 | 影响 | 备注 |
|---|---:|---|---|---|---|
| `training_mode` | `train_and_infer` | 必填 | 用户指令 / SPEC.5 | r2 需先重新训练再推理 | 10D label + 12 维特征与 r1 checkpoint 不兼容 |
| `runtime_env` | `win26` | 非默认必填 | 运行记录 | 运行环境 | `pete@192.168.1.26`, `D:\aqh\code\factor\panyue\commodity_gru_intraday15m` |
| `artifact_inputs` | `rounds/r2/packs/commodity_intraday15m_pack.npz, rounds/r2/checkpoints/stage1/2019-2024/seed_0-4.pt, rounds/r2/results/score_2020.parquet ... score_2025.parquet` | 必填 | win26 训练/推理产物 | 回测输入 | 2025 score 加载 asof_year=2024 checkpoint |
| `required_env` | `PYTHONPATH=D:\aqh\code` | 非默认必填 | win26_run.ps1 | Python import | 远端脚本执行环境 |
| `notes` | `score=alpha_factors.mean(dim=1); checkpoint_version=3; alpha_heads=3; risk_heads=3; horizon_days=10; d_in=12` | 可选 | SPEC.4/5 | 模型口径 | r2 与 r1 checkpoint 不兼容，必须重训 |

## 8. 风险与待办

- 当前本地 `cn_fut_dominant_quote_1d` 覆盖不足 2020-2025，r2 用 1m 合约 OI 重建主力映射，并按 T+2 延迟切换，不降低训练窗口。
- `cn_fut_index_quote_1m` 可作为主力映射校验，但部分品种年份缺失或异常，不作为唯一来源。
- standard 前必须把 raw→15m pack 构建迁入 data pipeline 或把年度 checkpoint/score 按 standard artifact 规则入库。
- 商品夜盘导致不同品种 bar 数量差异大，必须保留 `bar_mask`；禁止把无夜盘 padding 当真实 0。

## 9. r3+ 消融计划与验收目标

r2 当前训练/推理/回测链路完成后，进入独立 round 消融；不得覆盖 `rounds/r2` 的 pack、checkpoint、score 与回测结果。

主目标：

- 主评价组合：`top3_bottom3_long_short`，即 top3 等权做多、bottom3 等权做空的合并多空组合；达标判定从 r2 baseline 起只看该多空净值，不用单腿替代。
- 频率约束：最高频不超过周频。未来窗口长度决定调仓频率：5D=`week_end` 周末调仓，10D=`biweekly` 双周调仓，20D=`month_end` 月底调仓。
- 若周频/双周频组合持续不达标或回撤过大，优先收敛到月频 20D，并重点验证 `alpha_heads=5` 的月频组合。
- 目标阈值：主评价组合 `max_drawdown < 0.10`，`annualized_return > 0.30`。
- 若多组满足阈值，优先顺序为：低回撤、更稳定年度收益、较低换手、较少参数。
- 结果分析：每轮必须同时检查 `summary.parquet`、`summary_by_year.parquet`、`charts/long_short_nav.png`、`charts/long_nav.png`、`charts/short_nav.png`；训练过程中持续跟踪 `train_loss`、`train_alpha_mse`、`train_risk_r2_loss`、`train_orth_loss`、`train_loss_rankic`、`val_r2`、`val_rankic` 与 `patience_left`，判断欠拟合/过拟合。

首批消融维度：

| 维度 | 候选 | 说明 |
|---|---|---|
| alpha head 数量 | `1, 3, 5, 8` | r2 baseline 为 3；商品截面较小，优先观察头数过多是否过拟合 |
| risk head 数量 | `0, 3` | 0 表示只保留 alpha head，不做 risk 重构与 alpha/risk 正交约束 |
| 未来窗口长度 | `5, 10, 20` | 同步约束 5D 周末、10D 双周、20D 月底调仓 |
| 特征集合 | `full`, `no_spread`, `price_volume_oi`, `spread_next_only`, `spread_oi2_only`, `full_plus_micro` | `full` 对齐 r2 12 维；`full_plus_micro` 在不重建 raw pack 的前提下从 OHLCV/OI 派生日内微结构特征 |

执行顺序：

1. 等 r2 baseline 产出 `COMMODITY_GRU_INTRADAY15M_R2_TOP3` 后，读取 `summary.parquet` 和 `summary_by_year.parquet` 作为 baseline。
2. 若 baseline 已满足阈值，仍做小规模稳健性消融：`alpha_heads=1/5`、`horizon_days=5/20`、`feature_set=full_plus_micro`。
3. 若 baseline 不满足阈值，先跑低成本单轴消融，再按 top3 结果组合候选；禁止在同一 GPU 上与当前 r2 baseline 并行抢显存。
4. 每个 ablation round 必须记录 env/config、checkpoint manifest、top3 回测参数和达标判定。

当前 win26 队列新增关键组合：

| round | horizon_days | rebalance_mode | alpha_heads | risk_heads | feature_set | 目的 |
|---|---:|---|---:|---:|---|---|
| `r3_h20_a5_full` | 20 | `month_end` | 5 | 3 | `full` | 验证“锁定月频 + 增加 alpha 头到 5”的主方向，排在 `r3_h20_a3_full` 后运行 |
