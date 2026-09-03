# factor.py r1 Audit Report (2026-05-26)

> 上下文: r1 cloud 训练完成后, D1 IC=3.95% (vs 原报告 12.69%, -8.7pp) + D2 best_val_ic=None + 业务嗅探 4/4 SUSPECT.
> 用户批评 "多子因子 × 多并行 seed 架构清晰, 你居然命名成同名互相覆盖". audit 全文 1086 行找隐藏 bug.

## 🔴 Critical (D2 不收敛根因串联 C6→C7→C8)

### C1. `_eval_val` line 745 — label_cache 写 y2 索引错位
```python
label_cache[i] = (y1, _label_y2(close_adj, i, symbols, horizon=PRED_HORIZON_RISK))
```
D2 路径下 y1 已用 di (日频) 算, 但 y2 仍用 i (月频). 污染 cache, 不是 D2 NaN 根因但仍 indexing bug.

### C2. `_LABEL_CACHE[key] = label_cache` 跨 (dataset_id, bar_year) 缓存潜在炸弹
key 只是 int(idx), 不同 bar_year 的 idx 含义不同, 当前没复用但是潜在问题。

### C3. multi-seed nanmean 在 model list 为空时 ValueError 而非返回 NaN
calc 上层已挡空, 但部分 seed 失败 silent partial.

### C4. `_RiskHeadASTGNN` softmax 退化为均匀图 (训练初始数值不稳)
adj_raw 全 ≤ 0 时 ReLU 全 0, softmax → 均匀, M3 信号被严重稀释. D2 不收敛潜在元凶之一.

### C5. `_fit_scaler` 全 NaN 列时 med/mean 未做 finite 兜底, fillna(0) 后特征全 0

### **★ C6. `_train_window_indices` D2 路径 PRED_HORIZON_RISK=21 当成月数 (D2 NaN val_ic 主因)**
```python
max_idx = len(dates) - PRED_HORIZON_RISK - 1
```
D2 dates 是月频, 减 21 个月 ≈ 1.75 年. val_idxs ~12 个月可能被砍光, _eval_val 始终 NaN.

### **★ C7. `best_state` 在 NaN val_ic 全程下退化为随机初始化**
val_ic 全程 NaN → best_state 始终是 epoch 0 random weights → load 后推理 = noise.

### **★ C8. NaN val_ic 也增加 patience → 20 epoch silent early stop**
区分不出 "NaN val_ic (val 集失效)" 和 "val_ic 不达标". 看似"完成 200 epoch" 实际 ≤20 epoch break, best_state = random.

### C9. `pd.Series.__setitem__` 单值赋值 (deprecation, 非 bug)

## 🟠 Major

### M1. risk_cache 设计预期"一进程一 seed", 但 ACTIVE_SEEDS 默认 (0,1,2), 实际跑时一进程跑全 3 seed → 两层平均

### M2. `_label_y1` 是 10 日收益率 (`close[idx+11]/close[idx+1]-1`) 而非"T+1~T+11" 11-day return → SPEC off-by-one 风险

### M3. D2 SEQ_LEN=30 表示 30 个月 (~2.5 年), GRU 远端梯度衰减严重. abcm 经验 SEQ_LEN_M=8.

### **★ M4. `_joint_loss` Rsquare 用 uncentered SST `(y²).sum()` 而非 `((y-mean)²).sum()`**
原始收益率 mean 非 0, 当 y_v 接近 0 时 sst 小, L_rsq 爆炸主导 loss.

### **★ M5. Rsquare(F, y_2) 用全因子 F (含 alpha) 而非 F_K. (仅 risk)**
SPEC 设计 alpha 学 y_1, risk 学 y_2; 但 F 含 alpha 一起做 Rsquare → alpha 被牵去拟合 y_2 → 双任务冲突.

### M6. `Factor` (COMBINED) calc 只 zscore + 等权, 与 SPEC §4.7 真实加权方案不符 (已在 align report 记录)

### M7. `ABCMRiskFactor` 把 20 维 risk 折叠成 norm 标量, 丢弃 risk factor 信息 (placeholder)

### M8. `_RiskHeadASTGNN` 与 `_AlphaHead` 共享 GRU encoder, risk 梯度量级大主导 encoder

### **★ M9. `_train_one_seed` 内 `last_risk_for_to` shape mismatch 几乎从未触发 → λ_TO 形同虚设**

### M10. SMOKE 模式 D1 走真训, D2 走 fallback — 路径不对称

## 🟡 Minor

### Mi1. nn.GRU dropout 仅层间 dropout, 不 dropout 最后层输出
### **★ Mi2. `_ABCMNet` 缺 SPEC §4.2.A "Batch-Norm" 实现** (D2 不收敛潜在原因)
### Mi3. `_log` 直接 print, 未走 quant_core logger
### Mi4. `_risk_cache_path` 用 /tmp 跨容器不共享
### Mi5. `_load_risk_from_disk` symbols 不同时静默 skip
### Mi6. `_MODEL_READY_FROM` 设了但分支没生效 (leakage 防护实际未启)
### Mi7. epoch_idxs 重复 choice + shuffle
### Mi8. D2 calc 异常吞掉真实错误
### Mi9. INDUSTRY dep 完全未消费, 浪费数据加载
### Mi10. `_make_panel` reindex 后全 NaN → scaler 压成 0 → 该 symbol 特征全 0
### Mi11. TTM 字段 resample("ME").last() 月内无更新得 NaN, 应先 ffill
### Mi12. C1 修后需保证 di 一定在 monthly_to_daily 内
### Mi13. _build_d1_panel_for_bar 用 list comp 而非 .loc[:bar_date] (性能 Minor)
### Mi14. SMOKE D1/D2 行为差异巨大, 不适合对照实验
### Mi15. `_ABCMNet` H = x + softmax @ m3 没 normalize, 数值范围依赖

## ✅ 已确认 OK

- `_apply_scaler` nan_to_num 兜底
- GRAD_CLIP element-wise clip 防 weight explode
- model.train()/eval() 切换正确
- random/np/torch 三 seed 设置
- _GRUEncoder h0=zeros 满足硬约束 6
- _RiskHeadASTGNN mask=1-eye+ReLU 符合 SPEC §4.2.D
- _eval_rank_ic 处理 nanstd≈0 边界
- _safe_ratio inf→NaN
- _save_risk_to_disk 用 npz + symbols 元数据

## 修复优先级

1. **C6+C7+C8 一起修** → 解 D2 不收敛
2. **C1** → 修 indexing
3. **C5** → 修 scaler NaN 兜底
4. **M4+M5** → 修联合损失数值稳定 + Rsquare 用 F_K. (核心)
5. **M9** → 修 TO loss 真触发
6. **Mi2** → 加 BatchNorm
7. **架构**: seed-aware checkpoint + train/infer 分阶段 (核心)
8. **smoke 不再 cheat**

修完 1-4 + 架构改造后, D2 应能 finite val_ic, D1 应有真 ensemble (无覆盖).
