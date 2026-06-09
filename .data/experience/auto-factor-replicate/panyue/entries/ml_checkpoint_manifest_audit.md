---
type: 方法经验
phase: standard
factor: rnn_multifreq_factor
tags: [机器学习因子, checkpoint, manifest, PIT审计, model_update]
keywords: [checkpoint_registry, model_update_policy, symbol_universe_asof, label_cutoff, serving_start, PIT防线, 前视偏差]
created: 2026-05-28
---

# 机器学习 checkpoint manifest 必须进入机器审计链路

> 导航: [[../SUMMARY|← 经验摘要]] · [[../factors/rnn_multifreq_factor_r1|rnn_multifreq_factor r1]] · [[ml_factor_dynamic_universe|动态 universe]] · [[ml_checkpoint_serving_lifecycle|checkpoint 生命周期]]

## 结论

复杂模型因子的防前视不能停在人工 review。训练产物必须写出可审计 manifest, `checkpoint_registry` 生成清单时要检查 `train_asof / symbol_universe_asof / label_cutoff / serving_start / serving_end / universe_policy / eligibility_policy`, `model_update_policy` 做增量推理规划时也必须拒绝审计失败的 checkpoint。

## 为什么有效

- `symbol_universe_asof` 能证明模型没有提前知道未来上市/未来入池股票。
- `label_cutoff` 和 `train_asof` 能证明训练标签没有跨入服务年。
- `serving_start/serving_end` 能把模型冷启动频率和因子推理频率解耦, 防止年度首个推理 bar 缺模型或误用未来模型。
- `universe_policy` 要记录 PIT 成分来源或 interval view, 防止用当前快照或 dense 全历史成员矩阵替代历史样本池。
- registry 与 model update 双入口拦截后, 即使旧权重文件还在 cache 里, 也不能被静默用于标准因子更新。

## 标准检查清单

| 检查项 | 通过条件 |
|---|---|
| manifest 完整性 | 年度 checkpoint 必须有 year manifest, 且包含核心 PIT 元数据 |
| universe 时间 | `symbol_universe_asof < score_year-01-01` 且不晚于 `train_asof` |
| 标签时间 | `label_cutoff < score_year-01-01` 且不晚于 `train_asof` |
| 训练时间 | `train_asof < score_year-01-01` |
| 服务区间 | `serving_start` 位于 checkpoint 年度, `serving_end >= serving_start` |
| 样本池来源 | `universe_policy.source/code` 指向 PIT 成分源或 interval view; 不允许 dense 全历史 universe matrix |
| 增量推理 | `ModelUpdatePlanner` 忽略审计失败的 checkpoint, 并生成缺失训练任务 |

## 适用范围

适用于所有有模型权重或外部训练产物的复杂因子, 尤其是 RNN、Transformer、图网络、集成树、多 seed ensemble 和需要云 GPU 增量训练的标准因子。
