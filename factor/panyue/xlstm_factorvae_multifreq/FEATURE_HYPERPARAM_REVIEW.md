# 特征与超参审阅表

> 审阅状态: construct 前已按用户 2026-06-19 “ok，继续推进” 放行。Featurize 推送和正式训练仍必须等待用户再次确认。

## 1. 特征集总览

| 特征集 | 推荐维度 | 序列长度 | 数据来源 | 设计依据 | 审阅状态 |
|---|---:|---:|---|---|---|
| Weekly | 18 | 30 | 日线 matrix 滚动 5 日聚合 | 东方 2023-08/2024-02: 每五个交易日日 K 线形成矩阵；用户强调 `Weekly(d_in=18)` 是 5 日滚动窗口，不是真实周 K。 | 待审 |
| Daily | 18 | 30 | RiceQuant 日线/换手/VWAP/成交额/市值 matrix | ABCM D1 的 13 维扩展为 18 维；用户要求日度/周度不含基本面数据，但 `market_cap/total_mv/csz` 属于市场规模特征，允许进入。 | 待审 |
| Intraday | 22 | 30 | RiceQuant `cn_cs_quote_1m` raw 经 `mamba_fvae_intraday_*` 临时 matrix 聚合 | 东方 2023-06 的 ms=22 + 2023-08/2024-02 的半小时 K 线矩阵思想；用户 2026-06-19 确认先凑合使用该批已存在 matrix。 | 待审 |

### 1.1 Weekly 特征集, `d_in=18`

语义: 每个交易日 T 构造过去 5 个交易日日线形成的滚动“周频”窗口，不按自然周切分，不用真实周 K。xLSTM 的 30 个时间步对应过去 30 个 5 日滚动块，覆盖约 150 个交易日。本特征集可使用量价、成交和市值规模类市场特征，不使用财报、盈利预测、分析师预期、行业基本面或 PE/PB/ROE 等基本面/估值字段。

| # | 特征名 | 公式/口径 | 上游 matrix 需求 | 审阅状态 |
|---:|---|---|---|---|
| 1 | `w_open_rel` | `adj_open[T-4] / adj_close[T] - 1` | adj open/close | 待审 |
| 2 | `w_high_rel` | `max(adj_high[T-4:T]) / adj_close[T] - 1` | adj high/close | 待审 |
| 3 | `w_low_rel` | `min(adj_low[T-4:T]) / adj_close[T] - 1` | adj low/close | 待审 |
| 4 | `w_close_ret` | `log(adj_close[T] / adj_close[T-5])` | adj close | 待审 |
| 5 | `w_vwap_rel` | `sum(amount_5d) / sum(volume_5d) / adj_close[T] - 1` | amount/volume/close | 待审 |
| 6 | `w_log_volume` | `log1p(sum(volume_5d))` | volume | 待审 |
| 7 | `w_turnover` | `sum(turnover_5d)` | turnover | 待审 |
| 8 | `w_ret_5` | 过去 5 个滚动周块收益, 约 25 日动量 | adj close | 待审 |
| 9 | `w_ret_10` | 过去 10 个滚动周块收益, 约 50 日动量 | adj close | 待审 |
| 10 | `w_ret_20` | 过去 20 个滚动周块收益, 约 100 日动量 | adj close | 待审 |
| 11 | `w_vol_20` | 滚动周收益 20 期波动率 | adj close | 待审 |
| 12 | `w_trend` | 周块级 EMA12-EMA26 相对 close | adj close | 待审 |
| 13 | `w_amt_ratio` | `sum(amount_5d) / total_mv[T]` | amount, total_mv | 待审 |
| 14 | `w_csz` | `log(total_mv)^3` 截面标准化 | total_mv | 待审 |
| 15 | `w_illiq` | `sum(abs(ret_1d)) / (sum(amount_5d)+eps)` | adj close, amount | 待审 |
| 16 | `w_range_20` | 周块振幅 `(high-low)/close` 的 20 期均值 | high/low/close | 待审 |
| 17 | `w_gap` | 周块首日 open 相对前一日 close | open/close | 待审 |
| 18 | `w_close_position` | `(close-low_5d)/(high_5d-low_5d+eps)` | high/low/close | 待审 |

### 1.2 Daily 特征集, `d_in=18`

语义: ABCM D1 13 维为主，补充 5 个稳健的日度微结构/风险派生项。若用户希望完全控制变量，可把 Daily 降回 ABCM D1 13 维作为 r0 基线。本特征集可使用量价、成交和市值规模类市场特征，不使用财报、盈利预测、分析师预期、行业基本面或 PE/PB/ROE 等基本面/估值字段。

| # | 特征名 | 公式/口径 | 上游 matrix 需求 | 审阅状态 |
|---:|---|---|---|---|
| 1 | `open_rel` | `adj_open / adj_close - 1` | adj open/close | 待审 |
| 2 | `high_rel` | `adj_high / adj_close - 1` | adj high/close | 待审 |
| 3 | `low_rel` | `adj_low / adj_close - 1` | adj low/close | 待审 |
| 4 | `ret_1` | `log(adj_close / adj_close.shift(1))` | adj close | 待审 |
| 5 | `vwap_rel` | `adj_vwap / adj_close - 1` | vwap/close | 待审 |
| 6 | `log_volume` | `log1p(volume)` | volume | 待审 |
| 7 | `turnover` | 日换手率 | turnover | 待审 |
| 8 | `ret_5` | 5 日收益 | adj close | 待审 |
| 9 | `ret_10` | 10 日收益 | adj close | 待审 |
| 10 | `ret_20` | 20 日收益 | adj close | 待审 |
| 11 | `vol_20` | 20 日收益波动率 | adj close | 待审 |
| 12 | `trend` | EMA12-EMA26 相对 close | adj close | 待审 |
| 13 | `amt_ratio` | `amount / total_mv` | amount, total_mv | 待审 |
| 14 | `csz` | `log(total_mv)^3` 截面标准化 | total_mv | 待审 |
| 15 | `illiq_amihud` | `abs(ret_1)/(amount+eps)` | adj close, amount | 待审 |
| 16 | `range_20` | `(high-low)/close` 的 20 日均值 | high/low/close | 待审 |
| 17 | `overnight_gap` | `adj_open / adj_close.shift(1) - 1` | open/close | 待审 |
| 18 | `close_position` | `(close-low)/(high-low+eps)` | high/low/close | 待审 |

### 1.3 Intraday 特征集, `d_in=22`

语义: 从 RiceQuant `cn_cs_quote_1m` raw 聚合为日频 matrix。当前先使用已存在的 `mamba_fvae_intraday_*` 22 维临时 matrix；该批数据同名 `.md` 记录来源为 RiceQuant 1m，但构建脚本仍在 `factor/panyue/mamba_factorvae/exploration`，standard 前必须迁移到 data pipeline。默认不使用 `num_trades`，因为该字段仅 2021-06-25 后较完整，作为 r2 可选。

| # | 特征名 | 公式/口径 | 来源 | 审阅状态 |
|---:|---|---|---|---|
| 1 | `ret_mean` | 当日 1m return 均值 | 1m OHLC | 待审 |
| 2 | `ret_std` | 当日 1m return 标准差 | 1m OHLC | 待审 |
| 3 | `ret_skew` | 当日 1m return 偏度 | 1m OHLC | 待审 |
| 4 | `ret_kurt` | 当日 1m return 峰度 | 1m OHLC | 待审 |
| 5 | `rvol` | `sqrt(sum(ret_1m^2))` | 1m OHLC | 待审 |
| 6 | `rskew` | `sum(ret_1m^3) / rvol^1.5` | 1m OHLC | 待审 |
| 7 | `vol_mean` | 1m volume 均值 | 1m volume | 待审 |
| 8 | `vol_std` | 1m volume 标准差 | 1m volume | 待审 |
| 9 | `vol_morning_pct` | 上午成交量占比 | 1m volume | 待审 |
| 10 | `vol_close_pct` | 尾盘成交量占比 | 1m volume | 待审 |
| 11 | `sdvhhi` | 8 个日内分桶成交量 HHI/集中度 | 1m volume | 待审 |
| 12 | `sdvvol` | 8 个日内分桶成交额 HHI/集中度 | 1m amount | 待审 |
| 13 | `up_vol_ratio` | 上涨分钟成交量占比 | 1m OHLCV | 待审 |
| 14 | `intraday_ret` | 15:00 close / 09:31 open - 1 | 1m OHLC | 待审 |
| 15 | `overnight_ret` | 当日 open / 前日 close - 1 | daily open/close | 待审 |
| 16 | `high_low_range` | 当日 high/low 振幅 | 1m OHLC | 待审 |
| 17 | `body_pct` | 实体比例 | 1m OHLC | 待审 |
| 18 | `upper_shadow` | 上影线比例 | 1m OHLC | 待审 |
| 19 | `lower_shadow` | 下影线比例 | 1m OHLC | 待审 |
| 20 | `extreme_ret_sum` | 极端 return 分钟累计 | 1m OHLC | 待审 |
| 21 | `jump_count` | 跳变分钟数量 | 1m OHLC | 待审 |
| 22 | `vwap_close_ratio` | 日内 VWAP / close | 1m amount/volume | 待审 |

## 2. 公共超参, 推荐沿用 ABCM

| 参数 | 推荐值 | 来源/原因 | 审阅状态 |
|---|---:|---|---|
| `seq_len` | 30 | 东方 2022-03: 60 降至 30 表现几乎不变；ABCM/RNN 已采用。 | 待审 |
| `learning_rate` | 1e-3 | ABCM/RNN 公共训练参数。 | 待审 |
| `optimizer` | Adam | ABCM/RNN 公共训练参数。 | 待审 |
| `dropout` | 0.1 | ABCM/RNN 公共训练参数。 | 待审 |
| `clip_value` | 3 | ABCM/RNN: Adam + clip=3。 | 待审 |
| `early_stop_patience` | 20 | ABCM/RNN: val RankIC 20 epoch 不提升停止。 | 待审 |
| `max_epochs` | 200 | 工程上限，不作研究结论。 | 待审 |
| `train_window_years` | 10 | ABCM/RNN 公共滚动训练窗口。 | 待审 |
| `val_window_years` | 1 | ABCM/RNN 公共验证窗口。 | 待审 |
| `train_schedule` | 年度热启动 | 用户 2026-06-20 指定；同 dataset/seed 每年从上一年 checkpoint 初始化，首年无上一年 checkpoint 时冷启动。 | 待审 |
| `batch_size_dates` | 1 | 用户指定 `batch=1`；解释为每个 batch 只含 1 个交易日的全股票截面，以保留横截面 RankIC loss。 | 待审 |
| `preprocess_winsor` | median +/- 7*MAD | RNN/ABCM 预处理。 | 待审 |
| `preprocess_anchor` | 2016 年前估计统计量 | 防 2017+ 回测期前视。 | 待审 |
| `fillna_value` | 0 | RNN/ABCM 预处理。 | 待审 |
| `history_window_bars` | 3000 | ABCM 已知参数；不得因数据缺口擅自下调。 | 待审 |
| `n_seeds` | 5 | 用户指定 3 数据集 x 5 seed = 15 任务；也与 2022-03 5 次独立训练一致。 | 待审 |

## 3. xLSTM 专有超参

| 参数 | 推荐值 | 搜索范围/备选 | 原因 | 审阅状态 |
|---|---:|---|---|---|
| `d_model` | 64 | 32, 64, 128 | 与 ABCM hidden_dim=64 对齐，控制变量。 | 待审 |
| `n_xlstm_blocks` | 4 | 2-6 | 比 GRU 略深，但控制显存和训练时长。 | 待审 |
| `block_pattern` | `m,m,m,s` | `m,s,m,s`; 全 mLSTM; `m,m,s` | mLSTM 主力保证并行吞吐，少量 sLSTM 补状态追踪；若 quick gate 低于阈值，优先尝试 `m,s,m,s` 强化金融时序状态记忆且不增加显存。 | 待审 |
| `s_lstm_ratio` | 0.25 | 0-0.5 | 与用户要求的 GPU 利用率一致，避免过多循环态。 | 待审 |
| `n_heads` | 4 | 2, 4, 8 | 64 维下 4 头较稳。 | 待审 |
| `proj_factor` | 2 | 1-2 | 增加表达力，若 OOM 降到 1。 | 待审 |
| `norm` | RMSNorm | LayerNorm | 长序列训练数值稳定。 | 待审 |
| `dropout_xlstm` | 0.1 | 0-0.2 | 沿用公共 dropout。 | 待审 |
| `amp` | true | false | Featurize GPU 上启用混合精度，降低显存和提高吞吐；需 smoke 验证 loss 稳定。 | 待审 |
| `matmul_precision` | high | highest | PyTorch GPU 优化，不改变研究口径。 | 待审 |

## 4. Stage-1 损失与输出

| 参数 | 推荐值 | 原因 | 审阅状态 |
|---|---:|---|---|
| `loss_bce_weight` | 1.0 | 用户 2026-06-20 要求预测未来 20 日涨跌，分类首版保留 BCE 主损失。 | 已审: 用户强制保留目标项 |
| `loss_rankic_weight` | 1.0 | 用户 2026-06-20 裁决 RankIC 必须进入目标函数；参考华源/RNN `lambda_orth=1` 的同量级权重口径。 | 已审: 不可修改 |
| `loss_mse_weight` | 0.0 | 分类标签不使用收益幅度 MSE。 | 待审 |
| `loss_nll_weight` | 0.1 | 保留 variance head 的不确定性训练，供 Stage-2 方差感知聚合使用。 | 待审 |
| `loss_decorr_weight` | 0.0 | 2026-06-21 纠偏: Stage-1 只有 scalar score/variance，不应把 score 对输入暴露去相关误称为低相关；K 潜因子正交由 Stage-2 `delta_decorr` 承担。 | 已审: r3f 起禁用旧口径 |
| `soft_rank_tau` | 0.1 | soft-RankIC 的可微排序温度；用于让 RankIC 真实参与梯度而不是只做 Pearson 监控。 | 待审 |
| `variance_head` | true | 为 Stage-2 FactorVAE 方差感知聚合提供不确定性。 | 待审 |
| `variance_floor` | 1e-4 | 防止逆方差权重爆炸。 | 待审 |
| `early_stop_metric` | val_rankic | 与报告训练表一致。 | 待审 |

## 5. Stage-2 FactorVAE 聚合超参

| 参数 | 推荐值 | 搜索范围/备选 | 原因 | 审阅状态 |
|---|---:|---|---|---|
| `M` | 3 | 固定 | Daily, Weekly, Intraday 三个 Stage-1 聚合输入。 | 待审 |
| `K_syn` | 4 | 2, 4, 8 | 3 个观测因子下避免潜变量过多。 | 待审 |
| `latent_load_dim` | 8 | 4, 8, 16 | 与 Mamba-FactorVAE 近邻项目对齐。 | 待审 |
| `beta_kl` | 0.01 | 0.001-0.1 | 防 posterior collapse，首版轻 KL。 | 待审 |
| `kl_anneal_epochs` | 10 | 5-20 | 稳定 VAE 训练。 | 待审 |
| `free_bits` | 0.05 | 0-0.1 | 防潜变量塌缩。 | 待审 |
| `loss_rankic_weight` | 1.0 | 固定 | 用户裁决 RankIC 必须进入 Stage-2 聚合目标。 | 已审: 不可修改 |
| `delta_decorr` | 1.0 | 固定 | 2026-06-21 纠偏: decorrelation 指 K 个潜因子贡献项 `C_k=beta_k*z_k` 之间的截面正交惩罚，参考华源系列 91 / ABCM `corr(F,F)` 非对角惩罚；不再惩罚合成 score 对三路 Stage-1 score 的相关。 | 已审: 不可修改 |
| `precision_weighting` | true | false | 用 Stage-1 预测方差做逆方差加权先验。 | 待审 |

## 6. 抗噪和异常信号, 首版建议

| 组件 | 首版推荐 | r2 备选 | 审阅状态 |
|---|---|---|---|
| IFGSM 对抗训练 | 关闭 | `adv_weight=0.2`, `adv_eps=0.01`, `adv_steps=3` | 待审 |
| 异常信号 `abn_tr20`/`abn_to20` | 不进首版输入 | 作为 Daily/Weekly 辅助特征或 Stage-2 输入 | 待审 |
| KD/Label Smoothing/小波标签 | 关闭 | 另建 r2 消融 | 待审 |

理由: 抗噪报告显示有增量，但它会引入新的正则项和异常检测 pipeline。首版先跑通三特征集 xLSTM + FactorVAE 的主效应，再做抗噪消融。

## 7. 目标集和回测

| 参数 | 推荐值 | 来源/原因 | 审阅状态 |
|---|---|---|---|
| `label_up20` | `1[adj_close[T+21] / adj_close[T+1] - 1 > 0]` | 用户 2026-06-20 要求日频、预测未来 20 日涨跌；继承 ABCM 原始收益、不做中性化原则。 | 待审 |
| `label_neutralize` | false | 防止重复走 RNN 系列的中性化标签口径。 | 待审 |
| `score_frequency` | D | 用户 2026-06-20 要求模型为日频。 | 待审 |
| `entry_lag` | 1 | 平台 P13: T0 出信号, T+1 close 调仓。 | 待审 |
| `rebalance_period` | 20 | T+1 至 T+21, 20 个交易日持有期。 | 待审 |
| `backtest_start` | 2018-01-01 | 用户指定 18 至 26 年。 | 待审 |
| `backtest_end` | 2026-06-19 或最新可用交易日 | 当前日期为 2026-06-19，需以 matrix 覆盖为准。 | 待审 |
| `cost` | 单边 0.0015 | 平台 P13。 | 待审 |

## 8. Featurize 训练与并发组

| 项 | 推荐值 | 要求 | 审阅状态 |
|---|---|---|---|
| 本地训练 | 禁止正式训练 | 本地只跑 smoke，正式训练推 Featurize。 | 待审 |
| 并发任务 | 15 | 3 数据集 x 5 seed。 | 待审 |
| 默认并发 | 2 进程 | 用户 2026-06-20 指定默认启动 2 进程；OOM/I/O 饱和时只能降并发，不能改研究参数。 | 待审 |
| 空闲 GPU 并发 | 3 进程 | 用户 2026-06-20 指定 `nvidia-smi` 显示 NVIDIA 空闲时升到 3 进程。 | 待审 |
| Featurize 远端 | `nvda40902` | 用户 2026-06-20 指定使用该机器；`sync.py --remote nvda40902`。 | 待审 |
| 调度粒度 | `(year, dataset, seed)` gate 内并发 | 每个年度内启动 3 数据集 x 5 seed 待并发任务；年度检查改为异步子进程，下一年度训练不等待 smoke/v3 gate 完成。 | 待审 |
| 样本内 quick gate | 开启, 5/15 随机抽样 | 每个参数组/年度先从 15 个基础计划中按固定种子抽 5 个训练，`mean(best_val_rankic) >= max(0.20, target_oos/(0.66*(1+0.20)))` 才继续剩余 10 个任务；失败则停止该参数组并切换 `lb` 或 xLSTM 内部参数。 | 待审 |
| 年度远端 smoke gate | 开启, 异步 | 每完成一个完整年度 ensemble 后，远端立即跑 smoke 推理与未来 20 日预测能力检查；检查与下一年度训练并行，若检查失败则终止当前参数组。 | 待审 |
| 年度华源 v3 gate | 开启, 异步 | benchmark=`remote_hy_scores_v3`; 2018-2019 年度 fair RankIC ratio >=70%，2020+ 累计 fair RankIC ratio >=90%；同时输出 top20 多头净值对比。 | 待审 |
| 训练前 cache 预热 | 开启 | 正式 r2 开始前先远端顺序执行 `prepare-cache --datasets daily,weekly,intraday`，避免 3 并发训练进程同时做 CPU 特征构建。 | 待审 |
| 云端根目录 | `<factor_name>/*` | 工作根目录下就是 `xlstm_factorvae_multifreq/*`，与本地目录一致。 | 待审 |
| 上传前确认 | 必须 | 推送前确认 Featurize 支持并发训练和目标目录结构。 | 待审 |

## 9. 训练 loss 输出

每个 `(dataset, model_year, seed, epoch)` 至少写入:

- `train_loss_mean`
- `rankic_loss_mean`
- `mse_loss_mean`
- `nll_mean`
- `kl_mean`
- `decorr_mean`
- `train_batches`
- `optimizer_steps`
- `batch_size_dates`
- `train_obs`
- `val_rankic`
- `best_val_rankic`
- `patience_left`
- `lr`
- `grad_norm`
- `gpu_mem_allocated`
- `gpu_util_sample` 若云端可采集

输出位置:

- 普通日志: `rounds/r{N}/logs/train_{dataset}_seed{seed}.log`
- 结构化日志: `rounds/r{N}/logs/train_metrics.jsonl`
- 状态快照: `rounds/r{N}/logs/train_status.json`
- 图表: `rounds/r{N}/results/training_loss_{dataset}_seed{seed}.png`

## 10. GPU/IO 优化约束

- 训练前把年度 panel 和标签构造成连续 tensor 或 memory-mapped shard，避免 epoch 内反复扫 parquet。
- 当前实现已把 feature pack 在任务启动时一次性 winsor/scale，epoch 内不再重复 CPU 侧缩放。
- 当前实现已增加 `rounds/r{N}/cache/feature_pack/{dataset}` 缓存，同一 round/dataset 的 5 个 seed 复用同一份预缩放 panel，减少远端重复 CPU 构建导致的 GPU 等待。
- `batch_size_dates` 固定为 1；每个日期单独计算横截面 RankIC/Decorr，不把多日期股票混进一个截面。
- DataLoader 使用 pinned memory；能一次搬到 GPU 的年度张量使用 non_blocking transfer。
- 训练循环内不调用 `MatrixAdapter`、不读 parquet、不做 pandas groupby。
- Stage-1 标签和 tradeable mask 在年度训练开始前一次性生成。
- Stage-2 只读取 Stage-1 的 out-of-sample score/variance 结果，不回扫原始特征。
- 混合精度、TF32、cudnn benchmark、matmul precision 只作为工程优化，任何数值不稳定必须回退，不改研究口径。

## 11. r2 2022 smoke 诊断与待审优化组

记录日期: 2026-06-20。当前仅作为下一轮实验候选，未修改 `training_config.json`，未启动优化训练。

### 11.1 已完成结果

| 项 | xLSTM-FVAE r2 2022 | 华源 v3 BM | 备注 |
|---|---:|---:|---|
| Stage-2 best val RankIC | 0.1458 | - | 训练验证指标较强，热启动自 2021 checkpoint。 |
| 5 日期 smoke mean RankIC | -0.0242 | - | 远端年度 smoke，状态 `suspect`。 |
| fair universe mean RankIC | -0.0174 | 0.1874 | 与 `remote_hy_scores_v3` 同日期、同股票交集。 |
| fair universe mean top-bottom | -0.8315% | 5.0885% | 模型排序在 9/30、12/30 明显反向。 |
| top20 多头净值终值, 扣 round-trip 0.003 | 1.0223 | 1.1588 | 多头为正主要来自市场段收益，不代表排序质量充分。 |

结论: 当前主要问题不是 RankIC/Decorr 未进 loss；二者已在 Stage-1/Stage-2 目标函数中生效。问题是训练验证 RankIC 与真实年度 smoke/fair-universe 表现背离，优先排查验证切分、目标函数与 top 组合收益对齐，而不是直接扩大模型容量。

### 11.2 待用户审阅的优化候选

| 组 | 参数 | 当前值 | 候选值 | 目的 | 审阅状态 |
|---|---|---:|---|---|---|
| O1 验证 gate | `annual_smoke_gate_metric` | 仅训练后检查 | `fair_rankic_mean`, `fair_top_bottom_mean`, `long_nav_net_end` | 将年度样本外 smoke/BM 作为继续训练和选参的硬诊断，不替代训练 early-stop。 | 待审 |
| O1 验证 gate | `gate_dates` | 5 个等距日期 | `5 smoke dates`, `12 monthly dates`, `all 20d rebalance dates` | 检查 2022 反向是否由抽样日期造成。 | 待审 |
| O2 目标对齐 | `loss_bce_weight` | 1.0 | 0.2, 0.5, 1.0 | BCE 可能压过排序目标；RankIC/Decorr 保持 1.0 不动。 | 待审 |
| O2 目标对齐 | `batch_size_dates` | 1 | 固定 1 | 用户 2026-06-21 最新裁决 batch 写死为 1，不再作为调参项。 | 已审: 固定 |
| O2 目标对齐 | `top_spread_loss_weight` | 0.0 | 0.1, 0.2, 0.5 | 显式优化 top20-bottom20 或 listwise spread，修复 IC 与多头收益背离；当前尚未实现，需用户审阅后再施工。 | 待审 |
| O2 目标对齐 | `loss_rankic_weight` | 1.0 | 固定 1.0 | 用户裁决不可删除，作为 hard constraint。 | 已审: 不可修改 |
| O2 目标对齐 | `stage2_factorvae.delta_decorr` | 1.0 | 固定 1.0 | 低相关项定义为 K 个潜因子贡献项的截面正交惩罚；Stage-1 旧暴露去相关禁用。 | 已审: 不可修改 |
| O3 排序温度 | `soft_rank_tau` | 0.1 | 0.05, 0.2 | 调整可微排序梯度平滑度，观察 smoke IC 和 top-bottom。 | 待审 |
| O4 Stage-2 | `K_syn` | 4 | 2, 8 | 检查 FactorVAE 潜因子容量是否过强或不足。 | 待审 |
| O4 Stage-2 | `beta_kl` | 0.01 | 0.001, 0.003, 0.03 | 控制 latent 正则强度，避免验证集拟合但年度 smoke 失效。 | 待审 |
| O4 Stage-2 | `precision_weighting` | true | false | 检查逆方差加权是否放大错误低方差子模型。 | 待审 |
| O5 正则 | `dropout_xlstm` | 0.1 | 0.15, 0.2 | 多数 Stage-1 子模型出现早峰后回落，优先小幅加正则。 | 待审 |
| O5 正则 | `d_model` | 64 | 暂不扩大 | 2022 证据指向目标/验证失配，不建议先加容量。 | 待审 |

推荐第一轮只跑小矩阵，优先不改模型结构: `r3a: loss_bce_weight=0.5, batch_size_dates=1`；`r3b: loss_bce_weight=0.5, batch_size_dates=2` 原为 batch 消融，但用户 2026-06-21 最新裁决 batch 固定为 1，r3b 已停止并废弃；`r3c: loss_bce_weight=0.2, batch_size_dates=1`。所有后续参数组均保持年度热启动、RankIC/Decorr 权重固定 1.0、`soft_rank_tau=0.1`、`precision_weighting=true`，并与华源 v3 做同口径 IC 和 top20 多头净值对比。2026-06-21 追加 quick gate 后，`r3a` 在 2018 年抽样/已完成单模型样本内 IC 均值约 0.158/0.162，低于 0.20 下限，已停止该参数组。后续先跑 5/15 quick gate，通过后才补齐年度合成与 v3 gate。若 `r3c` 的 `lb=0.2` 仍失败，下一组为 `r3d: lb=0.5, batch_size_dates=1, block_pattern=m,s,m,s`；该组需要已补齐代码接线，确保 `block_pattern` 真正进入 Stage-1 模型。若仍失败，再进入 O3/O4 或实现 `top_spread_loss_weight` / 更大 `d_model` 结构调整。
