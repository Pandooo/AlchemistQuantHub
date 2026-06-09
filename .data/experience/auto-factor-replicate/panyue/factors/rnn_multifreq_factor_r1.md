# EXPERIENCE NOTE — rnn_multifreq_factor / r1

> 导航: [[../SUMMARY|← 经验摘要]]
> 关联条目: [[../entries/ml_factor_train_inference_boundary|训练推理边界]] · [[../entries/ml_checkpoint_serving_lifecycle|checkpoint 生命周期]] · [[../entries/ml_factor_feature_label_contract|特征标签契约]] · [[../entries/ml_training_observability|训练可观测性]] · [[../entries/ml_factor_dynamic_universe|动态 universe]] · [[../entries/ml_checkpoint_manifest_audit|checkpoint manifest 审计]]

> 本文件记录该因子版本在复现完成后的经验沉淀。
> 由 `/auto-factor-replicate:experience` 维护，摘要同步到 `SUMMARY.md` 和 `entries/`。

## 成功经验

- **把模型服务区间从调仓频率中拆出来**: RNN 年度模型的生命周期应由 `serving_start/serving_end` 表达, 与双周频 `rebal_date` 无关. 这样 2025 年第一个调仓日可以使用 2025 年模型, 同时通过 `train_asof` 和 `label_cutoff` 证明没有使用 2025 年收益标签。
- **把训练输入语义当成模型参数审计**: day/rawbar 六字段必须保持复权 OHLC、成交量、VWAP 的原始字段语义, 不能在实现中悄悄替换成相对收盘价、日收益率或 log(volume) 这类工程特征。
- **把训练过程也纳入标准产物**: 远端训练必须结构化记录 `train_loss_mean / mse_mean / orth_mean / val_ic / patience` 等 epoch metrics, 并在 charts 中输出 `training_loss.png`. 这样 backtest/align 阶段能审查训练是否真实下降, 不再只看最终 checkpoint。
- **把 checkpoint manifest 审计接入机器链路**: 未来股票列/动态 universe 风险不能只靠人工复盘. `checkpoint_registry` 必须审计 `train_asof / symbol_universe_asof / label_cutoff / serving_start` 等 PIT 元数据, `ModelUpdatePlanner` 必须拒绝审计失败的权重, 让脏 checkpoint 自动转成缺失训练任务。

## 失败经验

- **逐 bar 懒训练会让回测不可审计**: 旧实现让 `calc()` 在 checkpoint 缺失时训练模型, 并把 `ready_from` 写成当前 bar. 这会造成年度首个调仓日空值, 更严重的是训练/验证标签可能跨入服务年, 形成前视风险。
- **checkpoint 首次加载不能重 fit scaler**: 旧实现第一次加载 checkpoint 时先用当前窗口重新 fit scaler, 第二次才用 checkpoint scaler cache. 这会让同一权重在首次/后续推理中口径不一致, 属于机器学习因子的隐蔽复现风险。
- **标签中性化不能把联合回归写成顺序残差**: 报告口径是行业和市值中性化后的截面标准化标签, 实现应使用行业 dummy + log 市值联合回归残差. 先按行业去均值再对市值回归不是同一个数学对象。
- **模型 universe 不能跨年度静态复用**: 标准化回测发现旧 checkpoint 每年 `symbols` 固定为同一批 4871 只股票, 覆盖率随 IPO/退市逐年下降. 年度冷启动应按 `train_asof` 可交易池重建 universe, 训练标签和推理输出还要继续应用 ST/停牌/上市天数过滤。

## 理论经验

- **机器学习因子的核心审计对象是“模型可见信息集”**: 对复杂模型, 只检查因子值日期不够; 必须追踪 `train_asof`、`label_end`、scaler 拟合窗口、checkpoint 服务区间和推理时点, 才能判断逐 bar 输出是否前视安全。
