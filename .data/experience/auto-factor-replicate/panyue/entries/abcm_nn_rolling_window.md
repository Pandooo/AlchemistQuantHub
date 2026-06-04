---
type: 方法经验
phase: construct
factor: abcm_alpha_beta_comining
tags: [NN, 滚动窗口, 样本集, 验证集, 冷启动, 标签预计算, 早停]
created: 2026-05-24
---

# NN 因子的多层滚动窗口设计

> 导航: [[../SUMMARY|← 经验摘要]] · [[abcm_nn_basefactor_architecture|← 架构总览]] · [[abcm_nn_multi_seed_parallel|多种子并行 →]] · [[abcm_nn_technical_fixes|C1-C7 技术修复]]

## 问题

端到端 NN 因子在 BaseFactor 逐 bar 框架下, 面临**四个不同语义的时间窗口**同时作用:

| 窗口 | 语义 | 控制方 | ABCM 实际值 |
|------|------|--------|------------|
| **总 lookback** | `data` 字典能看到多少历史 | `Dependency(window=N)` | 3000 天 (~12 年) |
| **训练样本 + 验证集** | 模型用多少历史训练 | `calc()` 内部逻辑 | 全量 (去掉冷启动和前视窗口) |
| **序列长度 (冷启动)** | GRU 输入需要多少连续天 | `SEQ_LEN_D / SEQ_LEN_M` | D1: 20 天, D2: 8 月 |
| **前视窗口** | 标签计算需要未来多少天 | `PRED_HORIZON` | 11 天 (T+1 ~ T+11) |

四个窗口相互制约: 训练样本的有效范围 = `[seq_len, n_dates - pred_horizon)`, 太短会导致训练不足, 太长会引入过时信息.

## 窗口交互示意

```
data 字典 (由 Dependency.window=3000 控制):
|←─────────────── 约 12 年历史 ──────────────────→|
|  冷启动  |         可训练区间            | 前视 |当前bar
|  seq_len |  fit_dates  |  val_dates    | pred |  ↓
|← 20天 →|←── ~90% ──→|←─ ~9% ──→|← 11d →|
                                                   ↑ 推理: data[-seq_len:]
```

## 解决方案: 三步切分

### Step 1: 确定可训练日期范围

```python
all_train_dates = list(range(seq_len, n_dates - max(pred_horizon, 1)))
```

- 左边界 `seq_len`: GRU 输入需要 `seq_len` 天历史, 前 `seq_len` 天无法构成完整输入序列
- 右边界 `n_dates - pred_horizon`: 标签计算需要 `pred_horizon` 天未来数据, 最后几天无法计算标签
- **自动适应**: 当 `window` 变化时, `n_dates` 变, 可训练范围自动伸缩

### Step 2: 按比例切分训练集 / 验证集

```python
n_val = max(1, len(all_train_dates) // 11)   # ~9% 作验证集
val_dates = all_train_dates[-n_val:]           # 时间最靠后的部分
fit_dates = all_train_dates[:-n_val]           # 时间靠前的部分
```

关键设计决策:

| 决策 | 选择 | 理由 |
|------|------|------|
| 验证集位置 | 尾部 (最近的时间段) | 时间序列不可 shuffle, 验证集代表"模型对近期的泛化能力" |
| 验证集比例 | 1/11 ≈ 9% | ABCM 用约 12 年训练, ~1 年做验证, 足够稳定 |
| 最小验证集 | `max(1, ...)` | 防止数据太少时 n_val=0 导致无法早停 |

### Step 3: 推理时取最近窗口

```python
# 推理只需最后 seq_len 天, 不需要完整训练历史
infer_seq = feature_array[max(0, n_dates - seq_len):n_dates]
```

推理数据量远小于训练数据量, 这是 NN 因子的效率优势 — 训练一次, 推理 ~50 次/年.

## 标签预计算与缓存

标签计算是训练中的隐性计算瓶颈. 对每个训练日期 `s`:

1. 用 `close_vals[s]` 和 `close_vals[s + pred_horizon]` 计算前向回报
2. 做行业 + 市值截面回归中性化 (C1)
3. 生成 `(y_neu, y_raw, valid_mask)` 三元组

**预计算模式**: 在训练循环之前, 一次性计算所有 `fit_dates` 的标签, 缓存为 `ret_tensors` dict:

```python
ret_tensors: dict[int, tuple] = {}  # date_idx → (y_neu_tensor, y_raw_tensor, valid_mask)
for s in fit_dates:
    ret = _compute_returns(close_vals, s, pred_horizon, ...)
    y_neu = _neutralize_returns(ret, industry, log_mkcap)
    ret_tensors[s] = (y_neu_tensor, y_raw_tensor, valid_tensor)
```

这个预计算结果在所有 seed 之间共享 (`_label_cache`), 避免 N 个种子重复计算标签.

## 早停策略

```python
best_ic = -999.0
patience_cnt = 0
for epoch in range(MAX_EPOCHS):            # MAX_EPOCHS=200
    _train_epoch(model, ...)
    val_ic = _eval_val_ic(model, ..., val_dates, ...)
    if val_ic > best_ic:
        best_ic = val_ic
        best_state = {k: v.clone() for k, v in model.state_dict().items()}
        patience_cnt = 0
    else:
        patience_cnt += 1
        if patience_cnt >= EARLY_STOP_PATIENCE:    # PATIENCE=20
            break
```

| 参数 | 值 | 设计考量 |
|------|-----|---------|
| 早停指标 | 验证集 RankIC | 与最终评价指标一致 (IC), 非损失函数 |
| 耐心值 | 20 epoch | 太小会欠拟合, 太大浪费时间; 200 epoch 上限约束总耗时 |
| 最优保存 | `state_dict().clone()` | 深拷贝模型参数, 恢复到验证 IC 最高的 epoch |

## D1 vs D2 的窗口差异

| 维度 | D1 (日频) | D2 (月频) |
|------|-----------|-----------|
| seq_len | 20 天 | 8 月 |
| n_risk | 12 | 8 |
| 特征标准化 | 截面 z-score | 时间序列 expanding z-score (C5) |
| 标签计算 | 直接用 daily close | 月 → 日映射后算日频 T+1~T+11 (C3) |
| 训练周期 | ~30s/year (GPU) | ~8s/year (GPU) |

D2 的 `month_to_daily` 映射是关键难点: 月频特征的训练日期索引对应到日频 close 的行号, 才能计算日频前向回报.

## 经验教训

1. **`window` 要比"需要"大很多**: NN 用 12 年训练 (`window=3000`), 但序列长度只有 20 天. `window` 控制的是训练集大小, 不是模型输入大小
2. **验证集必须在时间尾部**: 金融时序有漂移, 随机 split 会高估泛化能力
3. **标签预计算共享**: 10 个 seed 共享同一组标签 tensor, 避免 10× 重复计算
4. **`max(1, ...)` 防护**: 数据量小时 `n_val` 可能为 0, 导致早停失效, 一个 `max` 挡住
