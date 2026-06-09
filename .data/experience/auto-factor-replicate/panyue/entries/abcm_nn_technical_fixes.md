---
type: 失败经验
phase: align
factor: abcm_alpha_beta_comining
tags: [NN, 中性化, NaN, 损失函数, 标准化, 特征工程, 跨进程]
created: 2026-05-24
---

# ABCM 构建过程中的 7 个技术问题 (C1-C7)

> 导航: [[../SUMMARY|← 经验摘要]] · [[abcm_nn_basefactor_architecture|← 架构总览]] · [[abcm_nn_rolling_window|← 滚动窗口]] · [[abcm_nn_multi_seed_parallel|← 多种子并行]]

## 概述

ABCM 从 r1 (基础实现) 到 r3 (10-seed ensemble), 经历了 align 审计驱动的 7 轮增量修复. 每个修复 (C1-C7) 都对应一个具体的技术陷阱, 总结为可复用的经验.

## C1: 标签中性化 — OLS 回归替代截面去均值

### 问题
r1 的标签处理仅做截面去均值 (`ret - ret.mean()`), 但原文 📖 p7 明确要求 "y_1 = 行业市值中性化后的原始收益率". 去均值只去了市场效应, 没去行业和市值偏差.

### 修复
截面 OLS 回归: `ret ~ industry_dummies + log(market_cap)`, 取残差作为 y_neu.

```python
def _neutralize_returns(ret, industry_codes, log_mkcap):
    # Design matrix: (n_ind-1) 行业哑变量 + log_mkcap + intercept
    X = np.zeros((n_valid, n_cols))
    X[:, -1] = 1.0                   # intercept
    X[:, -2] = log_mkcap[valid]      # size
    for j, idx in enumerate(valid_idx):
        k = ind_to_k[industry_codes[idx]]
        if k > 0: X[j, k-1] = 1.0   # industry (drop-first)
    beta, _, _, _ = np.linalg.lstsq(X, y, rcond=None)
    return y - X @ beta
```

### C1-fix: NaN 处理的隐蔽 bug

C1 初始实现有一个隐蔽 bug: 传入 `ret_clean` (NaN 已替换为 0.0) 给 OLS. 这导致:
- 停牌/缺失的股票被当作"收益率为 0" 参与回归 → 污染 beta 估计
- valid_mask 失效 → 损失函数对 NaN 股票计算了虚假损失

修复: 传原始 `ret` (含 NaN) 给 OLS, 内部用 `valid = ~np.isnan(ret)` 过滤; 同时生成 `valid_mask` tensor, 损失函数只对有效股票计算.

```python
# ❌ Bad: ret_clean (NaN→0.0 已污染)
y_neu = _neutralize_returns(ret_clean, ind, lm)

# ✅ Good: 传原始 ret (含 NaN), 内部过滤
y_neu = _neutralize_returns(ret, ind, lm)  # 内部 valid = ~np.isnan(ret)
valid_mask = torch.tensor(~np.isnan(ret), device=DEVICE)
loss = mse_loss(pred[valid_mask], y_neu[valid_mask])  # 只算有效股票
```

**泛化教训**: 任何涉及 NaN 的中间处理步骤, 都要追踪 NaN 到下游 — "先填 0 再算" 是金融因子的经典 bug.

## C2: 特征扩充 — DFQ-Risk 风格因子

### 问题
r1 D1 特征仅 6 个量价指标 (ret, oc, hl, vr, log_mkcap, log_vol), 但原文 📖 p8 提到 "日频K线+vwap+换手率+一些风险因子等".

### 修复
增加 7 个 DFQ-Risk 风格特征, 从 6 → 13:

```
新增: ret5 (5日动量), ret10 (10日动量), vol20 (20日波动率),
      turn (换手率), trend (MACD趋势), amt_ratio (流动性代理),
      csz (cubic size)
```

**泛化教训**: "等" 字在研报中往往隐含关键信息, align 审计时要展开.

## C3: D2 标签频率 — 月频 → 日频 T+1~T+11

### 问题
r1 D2 的标签用月频 `close_m[s+1] / close_m[s] - 1` (1 月回报). 但原文 📖 p8 指出 D2 的预测目标也是日频 T+1~T+11 回报, 不是月度回报.

### 修复
引入 `month_to_daily` 映射: 将月频特征索引映射到日频 close 的行号, 用日频 close 计算 T+1~T+11 前向回报.

```python
# 月频索引 mi → 日频索引 di 的映射
month_to_daily: dict[int, int] = {}
for mi, m_str in enumerate(m_dates):
    m_ts = pd.Timestamp(m_str)
    for di, d_ts in enumerate(daily_ts):
        if d_ts >= m_ts:
            month_to_daily[mi] = di
            break

# 用日频 close 计算前向回报
def _compute_returns(close_vals, s, pred_horizon, ..., daily_close, month_to_daily):
    if daily_close is not None and month_to_daily is not None:
        daily_s = month_to_daily[s]
        p0 = daily_close[daily_s]
        p1 = daily_close[min(daily_s + pred_horizon, len(daily_close) - 1)]
        return p1 / p0 - 1
```

**泛化教训**: 多频率因子中, 特征频率 ≠ 标签频率时, 必须显式声明映射关系.

## C4: 换手惩罚 — TO 损失项

### 问题
原文 📖 p7 损失函数含 TO 换手惩罚项 `λ_TO · TO(F_{K.})`, r1 缺失.

### 修复
用上一 epoch 的 risk head 输出作为 "前期风险因子值", 惩罚当期 risk 与前期的差距:

```python
prev_risk_cache: dict = {}  # date_idx → risk_tensor (上一 epoch 的输出)

# 训练循环中:
if prev_risk_cache is not None and s_prev in prev_risk_cache:
    loss += LAMBDA_TO * ((risk_curr - prev_risk_cache[s_prev]) ** 2).mean()

# epoch 结束时更新:
prev_risk_cache.update(current_risk)
```

**设计选择**: 用 "上一 epoch 的 risk" 而非 "上一 bar 的 risk", 因为 epoch 内 batch 是 shuffle 的, 无法保证时序顺序. `LAMBDA_TO = 0.01` 为假设值 (原文未给具体数值).

## C5: D2 特征标准化 — 时间序列 expanding z-score

### 问题
r1 所有特征统一用截面 z-score (每个日期独立标准化). 但 D2 的基本面指标 (ROE, leverage 等) 在截面标准化后丢失了"某公司 ROE 在时间维度是否改善" 的信号.

### 修复
D2 改用 expanding z-score: 每只股票用其历史 (expanding window) 的均值和标准差标准化:

```python
if normalize_mode == "ts_zscore":
    cumsum = np.cumsum(sub, axis=0)                    # 累计和
    cumcount = np.arange(1, T+1).reshape(-1, 1)        # 累计计数
    cum_mean = cumsum / cumcount                       # expanding 均值
    cum_var = np.cumsum(sub**2, axis=0)/cumcount - cum_mean**2
    cum_std = np.sqrt(np.maximum(cum_var, 0))
    sub = (sub - cum_mean) / cum_std
```

**泛化教训**: 标准化方式要匹配特征语义 — 量价特征适合截面 z-score (关注当前相对排名), 基本面适合时序 z-score (关注趋势变化).

## C6: Risk 磁盘持久化 — 跨进程共享

### 问题
FactorRunner `--filter ABCM_ALPHA_D1` 和 `--filter ABCM_RISK` 在不同进程执行时, `_cache` dict 不共享 → `ABCMRiskFactor.calc()` 读不到 risk 矩阵.

### 修复
Alpha Factor 将 risk 输出写磁盘 (`tempfile.gettempdir() / "abcm_risk_cache/"`), Risk Factor 从磁盘读, 失败时回退内存 `_cache`:

```python
# Alpha Factor 写:
_save_risk_to_disk(bar_date, "d1", avg_risk, symbols)

# Risk Factor 读 (优先磁盘, 回退内存):
risk_d1, sym_d1 = _load_risk_from_disk(bar_date, "d1")
if risk_d1 is None:
    risk_d1 = _cache.get((bar_date, "d1"), {}).get("risk")
```

**泛化教训**: BaseFactor 的多 Factor 类在 `--filter` 模式下是进程隔离的, 不能假设全局变量共享. 需要跨 Factor 传递中间结果时, 用磁盘或外部存储.

## C7: Multi-seed Ensemble

### 问题
单 seed 训练结果方差大, 不同初始化可能导致 IC 差 0.01-0.02. 研报 📖 p9 表1 暗示用多种子.

### 修复
详见 [[abcm_nn_multi_seed_parallel|多种子并行经验]].

核心: 10 个 seed, 进程级并行, 标签共享, per-seed 保存, 推理时 nanmean 聚合.

## 修复依赖关系

```
C1 (中性化) ── C1-fix (NaN处理) ──→ 标签质量提升
C2 (特征扩充) ──→ D1 预测能力提升
C3 (D2日频标签) ──→ D2 预测频率对齐
C4 (换手惩罚) ──→ 风险因子稳定性提升
C5 (时序z-score) ──→ D2 特征信号保留
C6 (磁盘持久化) ──→ 多进程可用性
C7 (multi-seed) ── 依赖 C1-C6 全部 ──→ ensemble 稳定性
```

C7 是集大成者, 在 C1-C6 全部修复的基础上做 ensemble, 确保每个 seed 的基础逻辑已正确.

## 复现质量轨迹

| 轮次 | 修复项 | IC (21d) | 改善 |
|------|--------|----------|------|
| r1 | 基础实现 | ~0.03 | — |
| r2 | C1-C5 | ~0.04 | +0.01 |
| r3 | C6-C7 (10-seed) | +0.055 | +0.015 |

最终 IC=0.055 / ICIR=1.47, 与研报预期基本一致.
