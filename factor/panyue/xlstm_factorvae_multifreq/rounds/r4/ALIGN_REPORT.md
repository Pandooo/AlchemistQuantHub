# ALIGN_REPORT - xlstm_factorvae_multifreq r4 vs tmp/ABCM 训练和推理逻辑审计

> 生成日期: 2026-06-28  
> 模式: full-code, source-logic align  
> Round: r4  
> SPEC 版本: 0.3.0-r4-gru  
> 原始来源: `tmp/ABCM/{ABCM_DAY,ABCM_WEEK,ABCM_Minute}`  
> 审计范围: r4 训练代码、推理代码、BaseFactor `calc()` 路径与 ABCM 源码逻辑对齐。未做本轮回测锚点重算。

## §0 概览

本次结论: r4 的 Featurize 训练主链已经大体转向 ABCM 源码口径，核心训练逻辑与 `tmp/ABCM/ABCM_WEEK/train_abcm_week.py` 在模型头数、主干近似、损失、训练窗、学习率、梯度裁剪和 warm-start 上基本对齐。`infer_r4.py` 的 checkpoint 重建、scaler 复用和 oos/serving 年份切分也符合 PIT 安全。

但当前还不能进入 standard。阻断项主要有四类:

| 优先级 | 项数 | 结论 |
|---|---:|---|
| P1 | 4 | 配置文件仍是旧 xLSTM/binary 口径；BaseFactor `calc()` 未接入 intraday；daily `calc()` 有训练/推理 NaN 处理差异；checkpoint manifest 的上市资格口径写错 |
| P2 | 4 | scaler 公式与 ABCM `stats.py` 不完全等价；weekly 30 根 5 日 K 是语义近似而非源码逐字等价；Stage2/tree 是 AQH 分支；backtest 参数未显式写 P13 费率/入场滞后 |
| P3 | 2 | `Factor.description`、`handle_artifacts`、`_metadata.json` 有旧注释和历史状态残留 |

## §3 结果差距审查

本次不是回测结果 align，因此不做终态指标锚点对账。审计锚点改为训练/推理逻辑中间产物。

### §3.1 训练和推理逻辑锚点对账

| 锚点 | ABCM 源码 | r4 实现 | 判定 |
|---|---|---|---|
| daily 窗口 | `tmp/ABCM/ABCM_DAY/func_985.py:18` T=30；`:23-24` 5 价 + turnover；`:41-49` 末日 close 归一化并 flatten | `factor_r4.py:41,49` daily 30 步 6 维；`train_r4.py:260-286` 构建 5 价 + turnover；`train_r4.py:389-406` 末日 close 归一化 | PASS |
| weekly 窗口 | `tmp/ABCM/ABCM_WEEK/func985.py:27` T=150；`:31-32` 5 价 + turnover；`:49-57` 末日 close 归一化并 flatten | `factor_r4.py:42-44` 150 日转 30 个 5 日块；`train_r4.py:365-386` 5 日 K 聚合 | WARN: 语义对齐，非逐字等价 |
| intraday 窗口 | `tmp/ABCM/ABCM_Minute/func985_minute.py:24-27` 5 价 + turnover；`:63-85` 第 2-31 日共 30 天 x 8 根 30m，价格除前日 close | `train_r4.py:304-349` 30 天 x 8 slot，价格除前日 close，amount 除 market_cap | PASS for training, FAIL for BaseFactor calc |
| public params | `train_abcm_week.py:160-166` epoch=200、lr=1e-4、patience=20；`:1137-1143` clip norm=`max_norm`；config 里 `max_norm=15` | `train_r4.py:43-48` lr=1e-4、clip=15、epoch=200、patience=20 | PASS |
| 训练窗 | `train_abcm_week.py:1993-2002` 9 年训练 + 1 年验证；`:2129-2164` 年度 rolling + prev_model warm-start | `train_r4.py:513-527` 9 年训练 + 1 年验证且 `label_end <= train_asof`；`train_r4.py:764-770` warm-start | PASS |
| 模型头 | `train_abcm_week.py:793-795` alpha_mean + risk；`:851-855` all_factors 正交 | `factor_r4.py:555-626` 16 alpha + 16 risk；`factor_r4.py:628-631` alpha_mean 输出 | PASS |
| 主干 | `train_abcm_week.py:115,217-230` ResnetABCMModel，ResNet + RNN 配置；但 `_models.py` 缺失 | `factor_r4.py:260-286` ResNet1D + 双向 GRU；`factor_r4.py:378-396` ASTGNN 风险层 | WARN: 已按可见配置近似 |
| 损失 | `train_abcm_week.py:793-880` MSE + R2 残差比 + orth + turnover(lambda 0)；`:884-912` eval 用 R2 | `factor_r4.py:673-754` MSE + R2 + orth + RankIC；`train_r4.py:154-163` r1 变体绑定 RankIC=0、val=r2、short=20 | PASS with AQH divergence |
| 推理 | ABCM 训练后保存模型并回测，源码未提供独立 serving 脚本 | `infer_r4.py:30-47` 按 checkpoint config 重建模型；`:64-76` 窗口复用训练 `_window_norm`；`:115-155` 导出 oos/serving | PASS |

### §3.2 数据合约复审

| 检查项 | ABCM | r4 | 判定 |
|---|---|---|---|
| 6 维纯量价 | daily/weekly/minute 均为 5 价 + turnover | daily/weekly/intraday 训练均落 6 维；部分 feat9 是实验变体 | PASS |
| 归一化 anchor | ABCM stats 输入覆盖 2005-2016，见 `stats.py` 主程序 | r4 `_fit_scaler` 使用 `PREPROCESS_ANCHOR=2016-12-31`，见 `factor_r4.py:71-72`、`train_r4.py:409-438` | PASS |
| MAD 系数 | `ABCM_DAY/stats.py:48-50`、`ABCM_WEEK/stats.py:48-50`、`ABCM_Minute/stats.py:62-64` 均 K=7.5 | `factor_r4.py:71` MAD_K=7.5 | PASS |
| scaler 公式 | DAY/WEEK 用 mean absolute deviation around mean；Minute 用 median 加 median abs(data - mean) | r4 用 per-position median + median abs(v - median) + 1.4826 scale | WARN |
| 上市资格 | ABCM 源码未发现同等 v3 票池规则 | r4 训练和 calc 使用 v3 票池上市年限，见 `train_r4.py:247-257`、`factor_r4.py:972-985` | AQH divergence |

## §4 SPEC 和实现审计

### §4.1 代码主链与 SPEC 当前状态

SPEC 顶部已经把项目定型为 ResNet1D + 双向 GRU + ASTGNN，并说明 xLSTM 是历史命名残留。当前 r4 代码与这个方向一致。

仍有文档和配置漂移:

| 位置 | 漂移 | 风险 |
|---|---|---|
| `exploration/training_config.json:2-4` | schema 和 factor code 仍是 `xlstm_training_config.v2` / `XLSTM_FVAE_COMBINED` / `featurize_only` 旧结构 | 外部 launcher 若读取 JSON 会回到旧语义 |
| `exploration/training_config.json:19-31` | lr=1e-3、clip=3、train_window=10、MAD=7、fillna=0、history_window 等旧口径 | 与当前 `train_r4.py:43-48` 和 `factor_r4.py:71` 冲突 |
| `exploration/training_config.json:34-57` | 仍声明 xLSTM blocks、BCE/NLL、variance head、val_rankic | 与当前 GRU/continuous loss/r1 val_r2 冲突 |
| `exploration/training_config.json:73-81` | target 仍是二分类方向标签 | 与 `train_r4.py:288-292` 连续双 horizon 标签冲突 |
| `exploration/feature_schema.json:24-104` | weekly/daily 18 维、intraday 22 维 mamba 临时特征 | 与 r4 6 维纯量价和 30m 240 步冲突 |
| `rounds/r4/_metadata.json:37-49` | 用户裁决仍写 MAD 7、early_stop=val_rankic | 与源码 K=7.5、r1 变体 val_r2 冲突 |
| `rounds/r4/_metadata.json:70-79` | preserved locks 仍保留 binary label、rankic=1、mamba intraday | 与当前连续收益、r1 RankIC=0、30m intraday 冲突 |
| `factor_r4.py:999-1003` | description 仍写“沿用 xLSTM 编码器” | 与定型 GRU 主线冲突 |
| `factor_r4.py:1023-1030` | handle_artifacts 仍指向 `train_xlstm_factorvae.py`，且写早停 val_rankic | 与实际 `train_r4.py` 和 r1 val_r2 冲突 |

### §4.2 因子参数与公式对齐

| 参数/公式 | ABCM 源码 | r4 代码 | 状态 |
|---|---|---|---|
| `learning_rate` | `train_abcm_week.py:163` 1e-4 | `train_r4.py:43` 1e-4 | PASS |
| `max_epochs` | `train_abcm_week.py:162` 200 | `train_r4.py:46` 200 | PASS |
| `patience` | `train_abcm_week.py:166` 20 | `train_r4.py:47` 20 | PASS |
| `grad_clip` | `train_abcm_week.py:1137-1143` 使用 `config.max_norm`，ABCM 配置为 15 | `train_r4.py:44` 和 `train_r4.py:847-849` 为 15 | PASS |
| 训练窗 | `train_abcm_week.py:1993-2002` 9+1 | `train_r4.py:513-527` 9+1 | PASS |
| 5 seeds | `train_abcm_week.py:2129-2131` 5 个 seed | `factor_r4.py:60` seeds=(0..4) | PASS |
| 16 alpha + 16 risk | ABCM config 可见 16/16 | `factor_r4.py:49-51`，`factor_r4.py:555-626` | PASS |
| MSE | `train_abcm_week.py:793-813` alpha_mean 拟合短标签 zscore | `factor_r4.py:711-721` | PASS |
| R2 | `train_abcm_week.py:815-833` OLS 重构长标签，L1 residual ratio | `factor_r4.py:723-734` | PASS |
| Orth | `train_abcm_week.py:851-855` all_factors corr² mean * 0.5 | `factor_r4.py:736-741` | PASS |
| RankIC | ABCM train loss 无 RankIC，eval 代码名含 RANK_CORR 但早停 loss 是 R2 | r4 default 有 RankIC；r1 变体通过 `_losscfg_for` 绑定 `rankic_weight=0`、`val_metric=r2` | PASS for r1, WARN for unbound variants |

### §4.3 推理参数和产物路径审计

| 检查项 | r4 实现 | 判定 |
|---|---|---|
| checkpoint config 重建 | `infer_r4.py:30-47` 读取 `d_in`、`n_alpha`、`n_risk`、`risk_head_type`、`encoder_type` 等 | PASS |
| scaler 复用 | `infer_r4.py:80-86` 调 `FM._apply_scaler` | PASS |
| PIT 窗口 | `infer_r4.py:50-76` 每日只切到当前 idx，窗口完整后推理 | PASS |
| oos/serving 年份 | `infer_r4.py:129-131` oos=Y-1、serving=Y | PASS |
| BaseFactor calc checkpoint 集成 | `factor_r4.py:910-930` 加载 config，`:933-969` 5 seed rank 集成 | PASS |
| BaseFactor calc intraday | `factor_r4.py:876-887` 当前始终空返回；`:1006-1020` dependencies 未追加 intraday fields | FAIL |

### §4.4 数据合约与实现细节

#### Finding P1-1: 配置和 metadata 仍保留旧 r4 之前口径

`training_config.json`、`feature_schema.json` 与 `_metadata.json` 都有旧口径残留。当前 `train_r4.py` 对关键训练口径采用代码绑定，因此已经训练出的 `weekly_r1_rgru_astgnn` 不会直接受 JSON 影响。但这些文件仍是高风险漂移点: 云端启动脚本、后续 agent 或 Web 若读取它们，会误以为 r4 是 xLSTM + BCE/NLL + 18/18/22 特征 + lr 1e-3 + clip 3。

建议: 修订或弃用这两个 JSON。最保守做法是在 JSON 顶部加 `deprecated_by: exploration/train_r4.py` 并新建 r4 当前口径 config；更彻底做法是把 r4 training config 从 checkpoint provenance 反投影生成，避免人工维护。

#### Finding P1-2: BaseFactor `calc()` 的 intraday 分支未实现

训练端 `train_r4.py:304-349` 已经实现 30 天 x 8 根 30m 的 intraday raw pack，对齐 ABCM Minute 的 `func985_minute.py:63-85`。但标准因子入口 `factor_r4.py:876-887` 仍返回空，且 `Factor.dependencies` 在 `factor_r4.py:1006-1020` 未追加 `INTRADAY_R4_FIELDS`。

影响: `infer_r4.py` 可以导出 intraday checkpoint 因子，但 `FactorRunner`/standard `calc()` 路径只能 daily+weekly 降级。这会让“多频率合成”在不同消费路径上不一致。

建议: 在 construct 修复中把 48 个 30m matrix fields 接入 `dependencies`，实现 `_intraday_tensor_r4` 与 `train_r4._build_intraday_raw_and_labels` 同口径的 240 步 tensor。

#### Finding P1-3: daily BaseFactor `calc()` 仍有 scaler 前 `nan_to_num`

weekly calc 已在 `factor_r4.py:870-873` 明确移除 scaler 前 `nan_to_num`，和训练端 `_window_norm` + `_apply_scaler` 对齐。但 daily calc 的 `_price_volume_6d` 仍在 `factor_r4.py:825-827` 做 `np.nan_to_num`，训练端 `train_r4.py:389-406` 则保留 NaN/inf 直到 `FM._apply_scaler`。

影响: 对停牌、新股早期缺口或 market_cap 缺失的 daily 样本，BaseFactor `calc()` 会把真实缺失提前变成 0，再进入 per-position scaler，和训练/`infer_r4.py` 口径不一致。已有测试覆盖 weekly parity，但未覆盖 daily `calc()` parity。

建议: daily calc 与 weekly 一样移除 scaler 前 `nan_to_num`，新增根目录 `tests/` 下 daily train/serve parity 测试。

#### Finding P1-4: checkpoint manifest 的上市资格策略写错

训练和 calc 实际使用 v3 票池上市资格: 非科创 365 天，科创 2025 年前 730 天、之后 365 天，见 `train_r4.py:247-257`、`train_r4.py:294-300` 和 `factor_r4.py:972-985`。但 checkpoint manifest 在 `train_r4.py:750-756` 仍写 `"listed>=60d"`。

影响: 这不是数值训练 bug，但会污染 checkpoint provenance 和后续审计，尤其 standard 入库时状态库只看 manifest 会错判训练 universe。

建议: manifest 改写为 `v3_universe&~st&~suspended&seasoning(non_kc>=365,kc_pre2025>=730,kc_post2025>=365)&close_notna`。

#### Finding P2-1: scaler 只对齐 K=7.5 和 per-position，不完全对齐 ABCM 公式

ABCM DAY/WEEK stats 使用 raw mean 和 mean absolute deviation，再对 clipped 数据算 mean/std，见 `ABCM_DAY/stats.py:21-31`、`ABCM_WEEK/stats.py:21-31`。ABCM Minute stats 使用 median 和 `median(abs(data - mean))`，见 `ABCM_Minute/stats.py:35-45`。r4 使用 per-position median 和 `median(abs(v - med))`，并用 1.4826 缩放，见 `train_r4.py:409-438`。

影响: 这是一项鲁棒化近似，不是源码等价。若目标是“尽量追 ABCM 生产代码”，应明确用户裁决: 保留 r4 稳健 scaler，还是切到 ABCM stats 逐字公式。

建议: 先在 SPEC 和报告中标注为 AQH 偏离。若后续要严格源码复现，需单独开 r5 或 r4 修订版对比 scaler 公式。

#### Finding P2-2: weekly 30 根 5 日 K 是语义近似，源码 `func985.py` 本身是 150 日 flatten

ABCM weekly feature extractor 在 `tmp/ABCM/ABCM_WEEK/func985.py:49-57` 对 150 日窗口归一化后 flatten；当前 r4 在 `train_r4.py:365-386` 和 `factor_r4.py:834-873` 聚合成 30 根 5 日 K。该选择有 `train_abcm_week.py` 的 `weekly_steps=5` 线索和 SPEC/用户裁决支撑，但因为 ABCM `_models.py` 缺失，无法证明源码内部 reshape/卷积路径逐字等价。

影响: 这是可解释近似，不应标为 bug。但 standard 说明里必须写清楚“weekly 5 日 K 是根据可见配置和用户裁决的结构化重建”，不能声称完全等价于 `func985.py`。

#### Finding P2-3: Stage2 tree/formal ensemble 是 AQH 分支，不是 ABCM 源码审计范围

`infer_r4.py` 导出 32 因子给 `tree_r4.py`，`tree_r4.py` 再用 LightGBM 或 formal alpha_mean 汇总。这不是 ABCM 源码中可直接验证的逻辑，属于 AQH 后处理分支。

影响: Stage1 源码对齐不代表 Stage2 对齐。若后续审计“完整因子产物”，需要另开 Stage2 align，不能把本报告的 Stage1 对齐结论外推到树模型。

#### Finding P2-4: backtest 参数未显式写 P13 入场和费率

`backtest_r4.py:81-85` 只设置 `n_groups`、`start/end`、`rebalance_mode="month_end"`、`direction`、`standardize`，没有显式写 `entry_lag=1` 和单边 0.0015。若 `FactorScoreBacktestParams` 默认值满足 P13，则数值可能没错；但 r4 审计产物应把 P13 参数显式落到 params，避免标准化时靠隐式默认。

## §5 引擎合规

静态检查结果:

| 检查项 | 结果 | 证据 |
|---|---|---|
| 训练是否由 deterministic runner/code 执行 | PASS | r4 训练集中在 `train_r4.py`，LLM 未直接计算训练结果 |
| 推理是否使用 checkpoint config | PASS | `infer_r4.py:30-47`、`factor_r4.py:910-930` |
| PIT 标签边界 | PASS | `train_r4.py:288-292` T+1 到 T+h+1；`train_r4.py:521-523` label_end <= train_asof |
| raw 直接消费 | 未发现新增直接 raw 消费 | 本次只审已有代码 |
| standard `calc()` 路径一致性 | FAIL | intraday 未接入，daily NaN 路径不一致 |

已执行验证:

```bash
.venv/bin/python3 -m py_compile \
  factor/panyue/xlstm_factorvae_multifreq/exploration/factor_r4.py \
  factor/panyue/xlstm_factorvae_multifreq/exploration/train_r4.py \
  factor/panyue/xlstm_factorvae_multifreq/exploration/infer_r4.py \
  factor/panyue/xlstm_factorvae_multifreq/exploration/tree_r4.py \
  factor/panyue/xlstm_factorvae_multifreq/exploration/backtest_r4.py

.venv/bin/pytest \
  tests/test_xlstm_r4_agg_parity.py \
  tests/test_xlstm_r4_weekly_turnover_scaler.py
```

结果: py_compile 通过；pytest `12 passed, 30 warnings`。warnings 来自周频 all-NaN 块的 nanmax/nanmean 路径，和测试覆盖的 NaN 保留语义一致。

## §6 经验启示

本次命中的可复用经验:

| 经验 | 本次体现 | 建议 |
|---|---|---|
| 代码修完后，配置/metadata 常成为第二事实源污染 | `training_config.json`、`feature_schema.json`、`_metadata.json` 均残留旧口径 | construct 修复时同步清理配置，并让 checkpoint provenance 成为训练口径事实源 |
| train/infer parity 不能只测主胜出路径 | weekly parity 已测，daily `calc()` 和 intraday `calc()` 仍漏 | 新增 daily 和 intraday BaseFactor parity 测试 |
| 源码缺文件时必须区分“语义近似”和“逐字等价” | `_models.py` 缺失，weekly 5 日 K 与 ResNet block 只能近似 | SPEC/standard 说明中禁止写成完全复现 |

## §7 综合结论

训练主链: 可判为“ABCM 源码逻辑基本对齐，含明确 AQH 裁决偏离”。对齐最强的部分是 6 维纯量价、16 alpha + 16 risk、MSE/R2/orth 损失、9+1 rolling、lr=1e-4、clip=15 和 warm-start。

推理脚本: `infer_r4.py` 可判为 PIT 安全，并正确读取 checkpoint config/scaler。其与训练口径一致性好于 BaseFactor `calc()`。

BaseFactor `calc()`/standard 路径: 当前不可入 standard。intraday 缺实现、daily NaN 处理不一致、manifest universe 写错会导致同一 r4 在训练、离线推理、标准因子运行之间出现口径漂移。

## §8 下一步路由

| 路由 | 触发条件 | 本次建议 |
|---|---|---|
| `/auto-factor-replicate:construct` | P1 代码和配置漂移 | 先修 daily `calc()` parity、intraday tensor/dependencies、checkpoint manifest、旧 JSON/metadata |
| `/auto-factor-replicate:backtest` | 修复后需重算完整产物 | 修完 standard `calc()` 路径后重跑 score/backtest |
| `/auto-factor-replicate:align` | 修复后复审 | 复审 train/infer/BaseFactor 三路径是否一致 |
| `/auto-factor-replicate:experience` | 本次漂移经验可复用 | 修复完成后沉淀“配置漂移”和“train/infer parity”经验 |
| `/auto-factor-replicate:standard` | 无 P1/P2 阻断且回测锚点达标 | 当前不建议进入 |
