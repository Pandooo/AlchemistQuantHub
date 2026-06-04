---
type: 方法经验
phase: backtest
factor: rnn_multifreq_factor
tags: [机器学习因子, 训练可观测性, loss曲线, 远端训练, charts]
keywords: [train_loss_mean, mse_mean, orth_mean, val_ic, rnn_train_metrics, training_loss, GPU训练]
created: 2026-05-26
---

# 机器学习因子训练过程必须可观测

> 导航: [[../SUMMARY|← 经验摘要]] · [[../factors/rnn_multifreq_factor_r1|rnn_multifreq_factor r1]] · [[ml_factor_train_inference_boundary|训练推理边界]] · [[ml_checkpoint_serving_lifecycle|checkpoint 生命周期]]

## 结论

机器学习类因子在远端训练时, 每个 `(dataset, mode, model_year, seed, epoch)` 必须记录训练 loss 下降状态, 并把结构化 metrics 落成可被 charts 消费的文件。只写自然语言 run log 不够, 因为后续无法稳定聚合 seed、年度和模型类型。

## 为什么有效

- `train_loss_mean / mse_mean / orth_mean` 可以判断优化是否真的收敛, 也能区分预测损失与正交约束损失。
- `val_ic / best_ic / patience` 可以解释 early stop 的触发路径, 避免只看到最终 checkpoint 而不知道训练质量。
- `train_batches / train_obs / lr` 可以快速发现训练样本为空、batch 数异常或学习率配置错误。
- `training_loss.png` 进入标准 charts 物料后, align/standard 阶段可以一眼审查训练轨迹, 不再依赖远端实时日志。

## 落地规则

1. 训练脚本每个 epoch 同时写普通日志、status JSON 和 `logs/rnn_train_metrics.jsonl`。
2. metrics 只做可观测性, 不参与 early stop 判定, 不改变研报参数。
3. charts 渲染按 factor_code 过滤 dataset/mode, 对 seed 取均值后画 `train_loss_mean` 和 `val_ic`。
4. 若 round 顶层存在训练 metrics, 产物回检必须要求对应因子生成 `charts/training_loss.png`。

## 适用范围

适用于所有需要 GPU 或远端资源训练的 RNN、Transformer、图网络、树模型集成等复杂因子。
