---
pipeline: auto-factor-replicate
domain: factor
user: panyue
total: 17
success: 0
failure: 8
theory: 1
method: 8
last_updated: 2026-06-06
---

# panyue / auto-factor-replicate 经验池 — 摘要

> 导航: [[../../INDEX|← 经验总索引]]

## 条目索引

| # | tag | category | 来源因子 | 文件 |
|---|---|---|---|---|
| 1 | PIT 消费 | 失败 | low_vol_dividend_growth | [[entries/low_vol_dividend_growth_pit_consumption]] |
| 2 | 字段映射 | 失败 | low_vol_dividend_growth | [[entries/low_vol_dividend_growth_field_mapping]] |
| 3 | 因子口径 | 理论 | low_vol_dividend_growth | [[entries/low_vol_dividend_growth_factor_semantics]] |
| 4 | NN×BaseFactor 架构 | 方法 | abcm_alpha_beta_comining | [[entries/abcm_nn_basefactor_architecture]] |
| 5 | NN 滚动窗口设计 | 方法 | abcm_alpha_beta_comining | [[entries/abcm_nn_rolling_window]] |
| 6 | Multi-seed 并行 | 方法 | abcm_alpha_beta_comining | [[entries/abcm_nn_multi_seed_parallel]] |
| 7 | NN 技术修复 C1-C7 | 失败 | abcm_alpha_beta_comining | [[entries/abcm_nn_technical_fixes]] |
| 8 | ★ Agent 因数据问题擅自改策略参数 (与 C1 同类) | 失败 | abcm_alpha_beta_comining | [[entries/agent_data_compromise_violation]] |
| 9 | 机器学习训练推理边界 | 失败 | rnn_multifreq_factor | [[entries/ml_factor_train_inference_boundary]] |
| 10 | checkpoint 服务生命周期 | 方法 | rnn_multifreq_factor | [[entries/ml_checkpoint_serving_lifecycle]] |
| 11 | 机器学习特征标签契约 | 失败 | rnn_multifreq_factor | [[entries/ml_factor_feature_label_contract]] |
| 12 | 机器学习训练可观测性 | 方法 | rnn_multifreq_factor | [[entries/ml_training_observability]] |
| 13 | 机器学习动态 universe | 失败 | rnn_multifreq_factor | [[entries/ml_factor_dynamic_universe]] |
| 14 | 机器学习 checkpoint manifest 审计 | 方法 | rnn_multifreq_factor | [[entries/ml_checkpoint_manifest_audit]] |
| 15 | 标准化重激活 | 失败 | fundamental_factor_recon | [[entries/standard_reactivation_lifecycle]] |
| 16 | 标准派生产物分层 | 方法 | fundamental_factor_recon | [[entries/standard_artifact_derivation_boundaries]] |
| 17 | 旧版基础因子 RQ PIT 财务对齐 | 方法 | legacy_single_factors_daily | [[entries/legacy_single_factors_daily_rq_pit_alignment]] |

## 因子版本笔记

| 因子 | 版本 | 笔记 | 关键词 |
|---|---|---|---|
| fundamental_factor_recon | v2 | [[factors/fundamental_factor_recon_v2]] | 标准化 / StateIndex / analysis |
| rnn_multifreq_factor | r1 | [[factors/rnn_multifreq_factor_r1]] | 训练推理分离 / checkpoint 生命周期 / 防前视 |

## 近期沉淀亮点

- 2026-06-06: legacy_single_factors_daily 四轮抽样验收确认财务正式源以 RQ PIT 为准；Wind 财务只用于公式/legacy 样本审计。公式正确但 RQ 与旧样本因供应商版本差异低于阈值时，统一在 align 层用 `manual_accept_exceptions` / `manual_accept_overrides` 破格，不改 score 或公式。沉淀 [[entries/legacy_single_factors_daily_rq_pit_alignment]]
- 2026-06-02: fundamental_factor_recon r14 完成 13 个单因子 v2 标准化; 发现撤回态因子重入库必须在 pipeline 前恢复 lifecycle, 且批量 standard 应将核心落库与 analysis 派生产物分层执行. 沉淀 [[entries/standard_reactivation_lifecycle]]、[[entries/standard_artifact_derivation_boundaries]], 并补入 [[factors/fundamental_factor_recon_v2]]
- 2026-05-28: RNN 复现中确认未来股票列/动态 universe 不能靠人工记忆防守, 将 checkpoint manifest PIT 审计上收到 `checkpoint_registry` 与 `ModelUpdatePlanner`: 缺 `symbol_universe_asof`、`label_cutoff`、服务区间或时间穿越的权重不能进入推理. 沉淀 [[entries/ml_checkpoint_manifest_audit]], 并补入 [[factors/rnn_multifreq_factor_r1]]
- 2026-05-27: RNN 标准化回测发现旧 checkpoint 每年固定同一批 `symbols`, 覆盖率随 IPO/退市逐年失真; 明确机器学习因子必须按模型更新周期重建 universe, 训练/验证/推理/回测都要使用可交易池过滤. 沉淀 [[entries/ml_factor_dynamic_universe]], 并补入 [[factors/rnn_multifreq_factor_r1]]
- 2026-05-26: RNN 多频率因子审查发现 `calc()` 懒训练、`ready_from` 写当前 bar、标签跨服务年、首次 checkpoint 加载重 fit scaler、rawbar 特征漂移与标签中性化漂移等机器学习因子典型风险; 同时将训练 loss / 验证 IC 的结构化记录纳入 charts 物料. 沉淀 [[entries/ml_factor_train_inference_boundary]]、[[entries/ml_checkpoint_serving_lifecycle]]、[[entries/ml_factor_feature_label_contract]]、[[entries/ml_training_observability]], 并补入 [[factors/rnn_multifreq_factor_r1]]
- 2026-05-25: ABCM r1 上云时 agent 因 vwap matrix 起点截断, 擅自把 HISTORY_WINDOW 从 3000 改成 1700 (砍训练窗口一半). 用户发现并要求增加 CLAUDE.md 硬约束 "数据问题不得绕道改策略参数". 沉淀 [[entries/agent_data_compromise_violation]] — 与 r3 C1 标签中性化是同类错误
- 2026-05-24: ABCM 端到端 NN × BaseFactor 适配方法论, 沉淀 4 条经验 — 逐bar架构 / 滚动窗口 / 多种子并行 / C1-C7 技术修复
- 2026-05-21: 低波红利成长复现失败全流程复盘, 沉淀 PIT 消费安全 / 字段映射验证 / 口径消融 3 条经验
