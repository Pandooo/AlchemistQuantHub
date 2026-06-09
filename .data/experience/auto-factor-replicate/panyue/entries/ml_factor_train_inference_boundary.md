---
type: 失败经验
phase: backtest
factor: rnn_multifreq_factor
tags: [机器学习因子, 前视偏差, 训练推理分离, 懒训练, walk-forward]
keywords: [机器学习因子, checkpoint, train_asof, label_cutoff, serving_start, 前视偏差]
created: 2026-05-26
---

# 机器学习因子禁止在逐 bar calc 中隐式训练

> 导航: [[../SUMMARY|← 经验摘要]] · [[../factors/rnn_multifreq_factor_r1|rnn_multifreq_factor r1]] · [[ml_checkpoint_serving_lifecycle|checkpoint 生命周期]]

## 问题

机器学习类因子如果在 `calc()` 中发现 checkpoint 缺失就现场训练, 回测会同时混合“推理”和“训练调度”两个语义。RNN r1 的旧实现把训练触发日期写成 `ready_from`, 导致年度第一个调仓日无法使用当年模型; 更严重的是, 如果训练/验证标签跨入服务年, 模型会在服务年初使用已经看过该年收益标签的权重。

## 根因

- 模型冷启动频率是年度, 因子推理频率是调仓频率, 二者不能共用同一个 bar 时钟。
- 训练标签是 `T+1 -> T+11`, 训练样本日期小于服务年不代表标签终点也小于服务年。
- `ready_from=current_bar` 记录的是训练触发时点, 不是模型服务起点。

## 规避规则

1. 普通回测/standard update 的 `calc()` 只能加载 checkpoint 推理。
2. checkpoint 缺失时返回 NaN 并报警, 不允许自动训练或 heuristic fallback。
3. 训练必须通过显式任务触发, 并写明 `model_year`、`train_asof`、`label_cutoff`、`serving_start`、`serving_end`。
4. 训练/验证样本必须满足 `label_end <= train_asof`; 对 10 日预测标签, 年末最后若干交易日通常不能进验证标签。

## 适用范围

适用于所有需要年度/季度/月度冷启动训练、但因子分数按日/周/双周推理的机器学习因子或策略模型。
