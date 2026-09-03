# r1 Construct Report — xlstm_factorvae_multifreq

## 1. 状态

当前状态: `construct_partial_waiting_featurize_confirmation`。

已完成:

- `exploration/factor.py` 推理入口已创建，包含 `XLSTM_FVAE_COMBINED` 单一 BaseFactor 类。
- `calc()` 只做 checkpoint 推理；checkpoint 缺失时返回 NaN 并写 warning，不触发训练、不回退 heuristic score。
- `exploration/feature_schema.json` 已固化 Daily/Weekly/Intraday 特征清单。
- `exploration/training_config.json` 已固化超参、loss logging 字段和 Featurize 并发计划。
- `exploration/train_xlstm_factorvae.py plan --round r1` 已生成 15 个 `(dataset, seed)` stage-1 任务；用户指定 `nvda40902` 远端，默认并发 2，NVIDIA 空闲时升到 3。
- 用户 2026-06-19 确认 Intraday 先使用现有 `mamba_fvae_intraday_*` matrix；22 个 matrix dry-load 通过。

未完成:

- 未跑正式训练。
- 未推送 Featurize。
- 未回迁 checkpoint / loss logs。
- `mamba_fvae_intraday_*` 的构建脚本仍在 `factor/panyue/mamba_factorvae/exploration`，standard 前必须迁移到 data pipeline。

## 2. Checkpoint 结果

| Checkpoint | 结果 | 说明 |
|---|---|---|
| CP0: py_compile | PASS | `factor.py` 与训练入口脚本语法通过 |
| CP0: validate_factor | PASS | `XLSTM_FVAE_COMBINED` 8 字段、origin、calc 签名通过；intraday 依赖为 22 个 `mamba_fvae_intraday_*` |
| CP1: 数据 dry-load | PASS_WITH_WARN | 22 个 `mamba_fvae_intraday_*` 覆盖 2005-01-04 至 2026-06-12，最新截面覆盖率约 94.2%-94.3%；但该批 matrix 是用户确认的临时数据妥协 |
| CP2: 5-bar smoke | BLOCKED | checkpoint 尚未由 Featurize 训练回迁；按 SPEC 不允许伪造临时信号 |

## 3. 数据盘点

### 3.1 HIT

| 依赖 | 覆盖概况 | 备注 |
|---|---|---|
| Daily OHLCV | 2000-01-04 至 2026-06-18，约 5533 columns | 可用 |
| `ricequant_cn_eq_stock_turnover_1d_today` | 2000-01-04 至 2026-06-18 | 可用 |
| `ricequant_cn_eq_stock_quote_1d_total_turnover` | 2000-01-04 至 2026-06-18 | 可用 |
| `ricequant_cn_eq_stock_quote_1d_adj_factor` | 2000-01-04 至 2026-06-12 | 需确认最新复权水位 |
| `ricequant_cn_eq_stock_universe_1d_all_market_member` | 2000-01-04 至 2026-06-18 | 可用 |
| `ricequant_cn_cs_st` | 2005-01-04 至 2026-06-17 | 可用但覆盖列较少，需语义复核 |
| `ricequant_cn_eq_stock_quote_1d_suspended` | 2000-01-14 至 2026-06-18 | 最新行全 NaN，需确认 0/NaN 语义 |
| `ricequant_cn_cs_basicinfo_listed_date` | 单截面上市日期宽表 | 可用 |
| `mamba_fvae_intraday_*` | 2005-01-04 至 2026-06-12，5506 columns | 用户确认先使用；standard 前迁移到 data pipeline |

### 3.2 需数据层复核

| 依赖 | 发现 | 影响 |
|---|---|---|
| `ricequant_cn_eq_stock_vwap_1d_vwap` | 最新行非空覆盖为 0 | Daily/Weekly `vwap_rel` / `w_vwap_rel` 在 2026 最新截面不可用 |
| `ricequant_cn_eq_stock_valuation_1d_market_cap` | 最新行非空覆盖为 0，末端到 2026-06-17 | Daily/Weekly `amt_ratio/csz` 与 `w_amt_ratio/w_csz` 最新截面不可用 |
| `mamba_fvae_intraday_*` | 数据水位到 2026-06-12 | 若 score/backtest 终点坚持 2026-06-19，必须先更新数据或由用户另行确认截断 |

处理原则: 不降低 `history_window_bars`、不删特征、不擅自改回测终点。进入训练或回测前需要按数据流程修数据、确认截断日期，或由用户明确选择数据妥协。

### 3.3 Intraday 依赖

当前依赖为:

- `mamba_fvae_intraday_ret_mean`
- `mamba_fvae_intraday_ret_std`
- `mamba_fvae_intraday_ret_skew`
- `mamba_fvae_intraday_ret_kurt`
- `mamba_fvae_intraday_rvol`
- `mamba_fvae_intraday_rskew`
- `mamba_fvae_intraday_vol_mean`
- `mamba_fvae_intraday_vol_std`
- `mamba_fvae_intraday_vol_morning_pct`
- `mamba_fvae_intraday_vol_close_pct`
- `mamba_fvae_intraday_sdvhhi`
- `mamba_fvae_intraday_sdvvol`
- `mamba_fvae_intraday_up_vol_ratio`
- `mamba_fvae_intraday_intraday_ret`
- `mamba_fvae_intraday_overnight_ret`
- `mamba_fvae_intraday_high_low_range`
- `mamba_fvae_intraday_body_pct`
- `mamba_fvae_intraday_upper_shadow`
- `mamba_fvae_intraday_lower_shadow`
- `mamba_fvae_intraday_extreme_ret_sum`
- `mamba_fvae_intraday_jump_count`
- `mamba_fvae_intraday_vwap_close_ratio`

旧 `manual_cn_eq_stock_ms_1d_*` 不作为本项目依赖。

## 4. 产物

| 文件 | 说明 |
|---|---|
| `exploration/factor.py` | BaseFactor 推理入口 |
| `exploration/feature_schema.json` | 三特征集 schema |
| `exploration/training_config.json` | 超参、loss logging、Featurize 任务参数 |
| `exploration/train_xlstm_factorvae.py` | 显式训练/计划入口，本地禁止正式训练 |
| `rounds/r1/logs/featurize_task_plan.json` | 15 任务并发计划 |

## 5. 下一步

1. 使用 `sync.py --remote nvda40902` 部署到 Featurize；启动前先跑 `nvidia-smi`，默认并发 2，仅在显存和利用率空闲时升到 3。
2. 推送 Featurize 后执行 stage-1 15 任务，回收 checkpoint、loss logs 和 checkpoint registry。
3. 复核/修复 `vwap`、`market_cap`、`adj_factor` 与 `mamba_fvae_intraday_*` 最新水位；若不修数据，不得擅自把回测终点从 2026-06-19 改到 2026-06-12。
4. standard 前把 `mamba_factorvae/exploration/build_intraday_matrix.py` 迁移为正式 data pipeline source。
