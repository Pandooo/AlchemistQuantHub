---
type: 失败经验
phase: construct
factor: rnn_multifreq_factor
tags: [机器学习因子, 特征语义, 标签口径, 中性化, 复现偏差]
keywords: [rawbar, feature_contract, label_contract, neutralize, industry_dummy, log_mv]
created: 2026-05-26
---

# 机器学习因子的特征和标签语义不可工程漂移

> 导航: [[../SUMMARY|← 经验摘要]] · [[../factors/rnn_multifreq_factor_r1|rnn_multifreq_factor r1]] · [[ml_factor_train_inference_boundary|训练推理边界]]

## 问题

机器学习因子里, 输入特征和训练标签就是模型参数的一部分。若报告写的是 day/rawbar 复权 OHLC、成交量、VWAP, 实现却替换为相对收盘价、日收益率、log(volume), 即使字段数量仍是 6, 也已经变成了另一个模型。同样, “行业 + 市值中性化”如果从联合回归残差写成顺序去均值/回归, 标签也会漂移。

## 根因

- 机器学习模型没有显式公式, 输入张量语义就是模型定义。
- 特征工程的微小替换会被网络非线性放大, 不能当作无害实现细节。
- 标签中性化是训练目标的一部分, 顺序残差和联合回归残差不是等价口径。

## 规避规则

1. SPEC 中每个输入通道必须有字段名、原始/变换语义、复权口径和顺序。
2. construct 后必须逐项检查 `factor.py` 的 tensor 构造, 字段数量相同不代表语义一致。
3. 标签中性化统一写成明确的 `neutralize(y, X=[industry_dummy, log_mv])` 口径; 若实现降级, 必须在 SPEC 标注偏差。
4. 任何为数值稳定加入的特征变换都应视为模型变更, 不能悄悄放入复现代码。

## 适用范围

适用于 RNN、Transformer、图网络、TabNet、树模型集成等依赖训练数据语义的复杂因子和机器学习策略。
