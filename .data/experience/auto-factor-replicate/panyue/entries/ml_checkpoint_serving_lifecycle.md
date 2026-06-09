---
type: 方法经验
phase: standard
factor: rnn_multifreq_factor
tags: [机器学习因子, checkpoint, 模型生命周期, scaler, serving]
keywords: [checkpoint, serving_start, serving_end, scaler, train_asof, label_cutoff, 模型生命周期]
created: 2026-05-26
---

# 机器学习 checkpoint 需要显式服务区间

> 导航: [[../SUMMARY|← 经验摘要]] · [[../factors/rnn_multifreq_factor_r1|rnn_multifreq_factor r1]] · [[ml_factor_train_inference_boundary|训练推理边界]]

## 结论

机器学习类因子的 checkpoint 元信息不能只记录 `year` 和 `seed`; 至少要记录 `train_asof`、`label_cutoff`、`serving_start`、`serving_end`、`symbols` 和 `scaler`。其中 `ready_from` 如果保留, 只能作为旧字段兼容, 语义等同 `serving_start`。

## 为什么有效

- `train_asof` 说明训练任务在什么信息集下完成。
- `label_cutoff` 证明训练/验证标签没有跨入服务期。
- `serving_start/serving_end` 决定某个推理 bar 是否允许加载该模型。
- `scaler` 必须跟 checkpoint 一起持久化; 首次加载 checkpoint 时也必须使用 checkpoint scaler, 不能用当前推理窗口重新拟合。

## 标准检查清单

| 检查项 | 通过条件 |
|---|---|
| 服务区间 | `serving_start <= score_date <= serving_end` |
| 标签截止 | 所有训练/验证样本 `label_end <= train_asof` |
| 推理 scaler | 使用 checkpoint 内 scaler, 不重新 fit |
| 缺失权重 | 返回 NaN + log, 不自动训练 |
| 多 seed | seed 集合完整后才登记为可服务 |

## 适用范围

适用于 RNN、Transformer、图网络、树模型集成等所有需要长期保存模型权重并持续更新 score 的复杂因子。
