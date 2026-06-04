---
type: 失败经验
phase: standard
factor: rnn_multifreq_factor
tags: [机器学习因子, 动态样本池, universe, 可交易性, checkpoint, interval_view]
keywords: [dynamic_universe, tradeable_mask, ST, suspended, listed_date, checkpoint_symbols, index_members_view, no_stock_embedding]
created: 2026-05-27
---

# 机器学习因子的训练 universe 必须随模型更新周期重建

> 导航: [[../SUMMARY|← 经验摘要]] · [[../factors/rnn_multifreq_factor_r1|rnn_multifreq_factor r1]] · [[ml_factor_feature_label_contract|特征标签契约]] · [[ml_checkpoint_serving_lifecycle|checkpoint 生命周期]]

## 问题

RNN 标准化回测发现因子覆盖率逐年递减。根因不是图表, 而是每年 checkpoint 中记录的 `symbols` 都固定为同一批股票, 没有在年度冷启动前按最新 PIT universe 重建训练/推理候选池。IPO 无法进入模型, 退市/停牌/ST 股票也可能污染训练标签或推理输出。

## 根因

- 复杂模型的 `symbols` 是模型 artifact 的一部分, 不能用全样本列集合或首年列集合长期复用。
- 模型更新频率和因子调仓频率是两套时钟: 年度冷启动要更新 universe, 双周推理只消费当期模型。
- 状态类矩阵常见语义是“命中=1, 缺失=0”, 若不按主交易日历补齐, ST/停牌样本筛选会在短窗口训练中失效。
- 指数成分是 `in_date/out_date` 区间成员关系, 数据量大且稀疏, 不适合落 date × stock 的 dense membership matrix; 应以 raw/form interval view 注入调度层。
- 若原始报告模型没有股票 ID embedding, 复现时不能为了工程方便新增股票代码可训练输入。此类模型的 GRU/Transformer 权重对股票共享, 股票池变化应由 view + feature/tradeable mask 处理。

## 规避规则

1. 每个模型训练任务必须记录 `symbol_universe_asof`、`universe_source/view_spec`、`eligibility_policy` 和训练 `symbols` 数量; 缺字段的 checkpoint 不允许进入推理。
2. 模型更新周期前按 `train_asof` 的 PIT 指数成分/已上市宽池重建 model universe; `非 ST / 非停牌 / 上市满 60 天` 是训练标签日和推理 bar 的逐日 eligibility, 不是年度 universe 永久剔除条件。
3. 指数成分表用 interval view 动态解析: `in_date <= T AND (out_date IS NULL OR out_date > T)`; 不落 dense members matrix, 也不使用当前快照替代历史成员。
4. 若模型没有股票 embedding/图节点参数, 年内新成分股只要具备特征窗口且当前 bar 可交易即可推理; 若模型加入股票 embedding/图节点/邻接矩阵, 新股票必须等下一次模型重训。
5. 推理输出必须按当前 bar 的可交易性再次 mask; 退市/ST/停牌当期退出输出。
6. 标准回测分组前也必须按因子日和 T+1 入场日可交易池过滤, 否则未来股票列会制造虚假的净值和覆盖率。

## 适用范围

适用于所有有模型 artifact 的复杂因子: RNN、Transformer、图网络、GBDT/集成树、增量学习模型和任何需要外部算力训练的标准因子。
