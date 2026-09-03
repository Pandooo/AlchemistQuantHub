# Stage-2 多头损害消解诊断

生成时间: 2026-06-22

## 1. 报告学习结论

### 1.1 DFQ-FactorVAE-pro 可迁移点

《DFQ-FactorVAE-pro》对本项目 Stage-2 的直接启发有三点:

1. **特征选择模块**: 使用 Feature Mask + Feature Reconstructor。训练时通过重构损失约束 mask 不要丢失关键信息；预测时只使用 mask，不使用 reconstructor。
2. **环境变量协同训练**: 环境变量不应直接作为预测输入。报告中有效的是训练期 `VAE + EnvVAE` 协同，预测期丢弃 EnvVAE；日期虚拟变量优于市场状态指标。
3. **损失连接方式**: VAE 与 EnvVAE 之间使用先验因子 KL 约束；只共享 decoder 的结构优于全共享或完全不共享；三个模块 loss 直接合并优于三阶段训练。

对当前 r3f 的判断:

- 现有 Stage-2 的低相关算法已经按用户纠偏改成 `C_k = beta_k * z_k` 的潜因子贡献项正交惩罚，方向是对的。
- 但当前 Stage-2 只有 BCE / soft-RankIC / 潜因子正交，缺少多头端保护；这解释了 IC 不差但 G20 被压坏。
- FactorVAE-pro 适合作为神经版 Stage-2 的第二轮结构升级，但改动大，需要新增 mask/recon/env 分支和一组待审超参。

### 1.2 DFQ-XGB 可迁移点

《DFQ-XGB》对本项目 Stage-2 更直接:

1. 树模型适合做二阶段截面预测器，和神经网络相关性较低。
2. X 使用截面 robust zscore、clip 到 `[-5, 5]`、缺失填 0。
3. Y 使用未来收益的截面 zscore 并 clip 到 `[-5, 5]`；不使用原始收益直接回归。
4. 加入滚动统计特征有明显增量。报告的两阶段 XGB 把第一阶段 score 及其 5/10/20 日均值、标准差加入第二阶段。
5. 推荐 XGBoost，早停看验证集 IC/RankIC；Optuna 搜索的关键参数包括 learning_rate、max_depth、min_child_weight、subsample、colsample_bytree、alpha、lambda。

对当前 r3f 的判断:

- XGB 更适合先替换 Stage-2 聚合器，因为它直接消费 Stage-1 score，不需要重训三路 xLSTM。
- 当前本地缺少 `stage1_oos`，所以严格年度 Stage-2 OOS 训练还不能在本地完整复刻；本轮先用 serving 做 walk-forward 诊断。

## 2. 本地 XGB 诊断设置

脚本:

`factor/panyue/xlstm_factorvae_multifreq/rounds/r3f/results/stage2_debug_2018_2020/run_stage2_xgb_diagnostic.py`

输出:

`factor/panyue/xlstm_factorvae_multifreq/rounds/r3f/results/stage2_xgb_diagnostic_2018_2020/`

特征:

- 15 个 `dataset * seed` rank score
- 3 个 dataset seed 标准差
- 3 个 dataset mean rank
- `equal_rank3`
- daily / weekly / intraday / equal_rank3 的 5/10/20 日滚动均值与标准差
- 共 46 个特征

预处理:

- X: 每日截面 robust zscore，clip `[-5, 5]`，缺失填 0
- Y: `fwd_ret20` 每日截面 zscore，clip `[-5, 5]`

本轮临时 XGB 参数:

| 参数 | 值 | 备注 |
|---|---:|---|
| `num_boost_round` | 300 | 诊断版，小于报告正式 2000 |
| `early_stopping_rounds` | 40 | 对齐报告 |
| `learning_rate` | 0.1 | 报告表中默认/推荐值 |
| `max_depth` | 6 | 诊断版，报告最优表为 9 |
| `min_child_weight` | 50 | 诊断版，报告最优表为 93 |
| `subsample` | 0.8 | 报告表中推荐值 |
| `colsample_bytree` | 0.7 | 报告表中推荐值 |
| `reg_alpha` | 0 | 报告表中推荐值 |
| `reg_lambda` | 200 | 报告表中推荐值 |
| `seed` | 48 | 报告选用 seed |
| `max_train_samples` | 300000 | 诊断提速 |
| `max_valid_samples` | 100000 | 诊断提速 |

## 3. 18-20 对比结果

核心对比文件:

- `compare_charts/combined_summary.csv`
- `compare_charts/long_absolute_nav_compare.png`
- `compare_charts/long_relative_nav_compare.png`
- `compare_charts/group_cumulative_return_compare.png`
- `compare_charts/g19_g20_compare.png`

| candidate | IC | ICIR | long cumret | G19 | G20 | G20-G19 |
|---|---:|---:|---:|---:|---:|---:|
| current Stage-2 | 0.1498 | 5.8960 | 0.0188 | 0.3148 | 0.0188 | -0.2961 |
| v3 BM | 0.1889 | 7.3143 | 0.6043 | 0.5740 | 0.6043 | 0.0303 |
| intraday mean | 0.1530 | 5.7174 | 0.3962 | 0.3021 | 0.3962 | 0.0941 |
| rolling RankIC weight | 0.1647 | 5.4400 | 0.2938 | 0.2266 | 0.2938 | 0.0673 |
| XGB walk-forward | 0.1633 | 5.8776 | 0.2549 | 0.3181 | 0.2549 | -0.0631 |
| XGB insample upper | 0.1780 | 6.7920 | 0.4936 | 0.3523 | 0.4936 | 0.1413 |

解释:

- `XGB walk-forward` 修复了 current Stage-2 的极端多头损害，long cumret 从 0.0188 提升到 0.2549，IC 从 0.1498 提升到 0.1633。
- 但 walk-forward 的 G20 仍低于 G19，且 long 不如 `intraday_mean` 和 v3，尚不能作为正式替换。
- `XGB insample upper` 显著改善 G20 和 long，说明树模型容量足够，问题主要在正式 OOS 训练数据、特征/目标、超参和年度训练口径。

## 4. 下一步建议

优先路线: **先 XGB 替换 Stage-2，不继续扩大当前 FactorVAE Stage-2**。

原因:

- current FactorVAE Stage-2 的损害已被 18-20 标准回测确认。
- XGB 上界说明树模型可以恢复多头端。
- XGB 不抢 GPU，可在 40903/CPU 或本地并行调参，不影响三路 xLSTM 继续训练。

需要先补齐的工程项:

1. 远端每年完成 15 seed 后，保留并拉回 `stage1_oos/{model_year}`，不能只拉 serving。
2. 新增正式 `train-stage2-xgb`，训练口径与现有 Stage-2 一致: 用 `stage1_oos/{model_year}` 训练 `model_year` 的聚合器，再对 serving year 推理。
3. Stage-2 XGB checkpoint 存为 `checkpoints/stage2_xgb/{year}/model.json` + manifest。
4. full eval 增加 `--stage2-kind factorvae|xgb|baseline`，同一 v3 BM 对比。
5. 所有生产超参先写入 SPEC 参数表并让用户审阅。

FactorVAE-pro 路线作为第二优先级:

- 只在 XGB 正式 OOS 仍不能超过 intraday baseline 时推进。
- 必须新增 Feature Mask、Reconstructor、日期环境 EnvVAE、KL 约束，并重写 Stage-2 checkpoint schema。

## 5. 待用户审阅的生产超参草案

XGB Stage-2 推荐起点:

| 参数 | 推荐值 | 来源/理由 |
|---|---:|---|
| `stage2_kind` | `xgb` | 替换当前 FactorVAE 聚合器 |
| `xgb_objective` | `reg:squarederror` | DFQ-XGB |
| `xgb_target` | `cs_zscore_clip_fwd_ret20` | DFQ-XGB，不做行业/市值中性化 |
| `xgb_x_preprocess` | `cs_robust_zscore_clip_fill0` | DFQ-XGB |
| `num_boost_round` | 2000 | DFQ-XGB 正式值 |
| `early_stopping_rounds` | 40 | DFQ-XGB |
| `learning_rate` | 0.1 | DFQ-XGB 表中推荐/最优 |
| `max_depth` | 9 | DFQ-XGB 表中推荐/最优 |
| `min_child_weight` | 93 | DFQ-XGB 表中推荐/最优 |
| `subsample` | 0.8 | DFQ-XGB 表中推荐/最优 |
| `colsample_bytree` | 0.7 | DFQ-XGB 表中推荐/最优 |
| `reg_alpha` | 0 | DFQ-XGB 表中推荐/最优 |
| `reg_lambda` | 200 | DFQ-XGB 表中推荐/最优 |
| `n_jobs` | 10 | DFQ-XGB |
| `seed` | 48 | DFQ-XGB |
| `feature_windows` | `5,10,20` | DFQ-XGB 二阶段 score 滚动统计 |
| `feature_set` | `seed15 + dataset_mean/std + rolling_score_stats` | 本项目 Stage-1 产物适配 |
| `optuna_trials` | 0 首跑；通过后 80/300 | 先跑固定参数，避免过早调参 |

