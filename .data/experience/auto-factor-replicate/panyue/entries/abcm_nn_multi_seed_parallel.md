---
type: 方法经验
phase: construct
factor: abcm_alpha_beta_comining
tags: [NN, 多种子, ensemble, 进程并行, GPU, 环境变量, 标签共享, 磁盘持久化]
created: 2026-05-24
---

# Multi-seed Ensemble 与进程级 GPU 并行

> 导航: [[../SUMMARY|← 经验摘要]] · [[abcm_nn_basefactor_architecture|← 架构总览]] · [[abcm_nn_rolling_window|← 滚动窗口]] · [[abcm_nn_technical_fixes|C1-C7 技术修复]]

## 问题

ABCM 研报 (📖 p9 表1) 要求训练多个不同随机种子的模型, ensemble 推理取平均以降低单次训练的随机性. 在 BaseFactor 框架下, 这带来两个挑战:

1. **串行训练太慢**: 10 个 seed × 8 年 × ~30s/seed/year = ~40 分钟 (单进程), 实际更长
2. **进程隔离**: FactorRunner `--filter` 模式会拆分多进程执行不同 Factor 类, 但同一 Factor 类的多 seed 训练无法自动并行

## 解决方案: 三层并行架构

### Layer 1: 环境变量控制 seed 范围

```python
N_PARALLEL_MODELS = 10   # 总 seed 数
_SEED_START = int(os.environ.get("ABCM_SEED_START", "0"))
_SEED_END = int(os.environ.get("ABCM_SEED_END", str(N_PARALLEL_MODELS)))
_PROC_ID = os.environ.get("ABCM_PROC_ID", "0")
```

每个进程只训练 `[_SEED_START, _SEED_END)` 范围的 seed:

```bash
# 进程 1: seed 0-3
ABCM_SEED_START=0 ABCM_SEED_END=4 ABCM_PROC_ID=1 python run_pipeline.py --filter ABCM_ALPHA_D1

# 进程 2: seed 4-6
ABCM_SEED_START=4 ABCM_SEED_END=7 ABCM_PROC_ID=2 python run_pipeline.py --filter ABCM_ALPHA_D1

# 进程 3: seed 7-9
ABCM_SEED_START=7 ABCM_SEED_END=10 ABCM_PROC_ID=3 python run_pipeline.py --filter ABCM_ALPHA_D1
```

**设计决策**: 不用 Python multiprocessing (torch + CUDA fork 有坑), 直接用 OS 进程 + 环境变量, 简单可靠.

### Layer 2: 标签缓存跨 seed 共享

同一年份的标签 (中性化后的回报) 对所有 seed 完全相同. `_label_cache` 在同一进程的多 seed 间共享:

```python
_label_cache: dict = {}  # (dataset_id, bar_year) → (train_features, ret_tensors, fit_dates, val_dates)

def _run_abcm(..., seed_idx):
    label_key = (dataset_id, bar_year)
    if label_key not in _label_cache:
        # 只有第一个 seed 执行预计算
        # ... 预计算所有 fit_dates 的中性化标签 ...
        _label_cache[label_key] = (train_features, ret_tensors, fit_dates, val_dates)
    
    cached = _label_cache[label_key]
    # 所有后续 seed 直接复用
```

效果: 进程内 N 个 seed 共享同一份标签, 标签预计算只做 1 次 (约 3-5 秒/年).

### Layer 3: 每 seed 独立模型权重缓存

`_model_cache` 的 key 含 `seed_idx`, 确保不同 seed 的模型互不干扰:

```python
_model_cache: dict = {}  # (dataset_id, n_feats, n_risk, bar_year, seed_idx) → state_dict

year_key = (dataset_id, n_feats, n_risk, bar_year, seed_idx)
if year_key in _model_cache:
    model.load_state_dict(_model_cache[year_key])  # 同年复用
else:
    torch.manual_seed(42 + seed_idx)               # ★ 不同 seed 的关键: 初始化权重不同
    model = _ABCMNet(...)
    # ... 训练 ...
    _model_cache[year_key] = model.state_dict()
```

**训练差异仅来自两处**: (1) `torch.manual_seed(42 + si)` → 不同的初始权重; (2) `np.random.seed(model_seed)` → 不同的 epoch 内 batch 洗牌顺序. 数据完全相同.

## Multi-seed 推理与聚合

```python
def _run_abcm_multi(..., n_seeds):
    all_alphas, all_risks = [], []
    for si in range(_SEED_START, _SEED_END):
        alpha, risk = _run_abcm(..., model_seed=42+si, seed_idx=si)
        all_alphas.append(alpha)
        all_risks.append(risk)
    
    avg_alpha = np.nanmean(np.stack(all_alphas), axis=0)
    avg_risk = np.nanmean(np.stack(all_risks), axis=0)
    return avg_alpha, avg_risk, all_alphas   # per_seed_alphas 供 post-hoc 分析
```

`nanmean` 聚合保证: 即使某个 seed 对某些股票产出 NaN (ASTGNN 子采样), 只要有效 seed 足够, 最终值非空.

## Per-seed Prediction 保存 (Post-hoc 分析)

每个 bar 的每个 seed 预测保存为独立 `.npz`:

```python
_SEED_PREDS_DIR = Path(tempfile.gettempdir()) / "abcm_seed_preds"

for local_i, alpha in enumerate(per_seed_alphas):
    global_si = _SEED_START + local_i
    path = _SEED_PREDS_DIR / f"d1_{bar_date}_seed{global_si}.npz"
    np.savez(path, alpha=alpha, symbols=sym_arr)
```

**文件命名**: `d1_{YYYY-MM-DD}_seed{N}.npz` — 不同进程写不同 seed, 无文件冲突.

这使得回测后可以分析: ensemble n=3 vs n=5 vs n=7 vs n=10 的边际效益 (实测结论: n≥7 后边际递减).

## 跨进程 Risk 共享 (C6 磁盘持久化)

ABCM 有 4 个 Factor 类, 其中 `ABCMRiskFactor` 需要读取 `ABCMAlphaD1Factor` 和 `ABCMAlphaD2Factor` 产出的 risk 矩阵. 当 FactorRunner 用 `--filter` 在不同进程执行不同 Factor 时, 内存中的 `_cache` 不共享.

解决方案: Alpha Factor 将 risk 输出写磁盘, Risk Factor 从磁盘读:

```python
_RISK_CACHE_DIR = Path(tempfile.gettempdir()) / "abcm_risk_cache"

# Alpha Factor 写:
def _save_risk_to_disk(bar_date, dataset_id, risk_out, symbols):
    np.savez(_RISK_CACHE_DIR / f"{dataset_id}_{bar_date}.npz",
             risk=risk_out, symbols=np.array(symbols))

# Risk Factor 读:
def _load_risk_from_disk(bar_date, dataset_id):
    path = _RISK_CACHE_DIR / f"{dataset_id}_{bar_date}.npz"
    data = np.load(path, allow_pickle=True)
    return data["risk"], list(data["symbols"])
```

**回退机制**: 磁盘读失败时, 回退到进程内 `_cache` (同进程执行场景).

## GPU 部署的 3 进程分配

实际 Featurize RTX 4090 (24GB) 部署经验:

| 进程 | Seeds | GPU 显存占用 | 训练时间/年 |
|------|-------|------------|------------|
| P1 | 0-3 (4 seeds) | ~6 GB | ~2 分钟 |
| P2 | 4-6 (3 seeds) | ~4.5 GB | ~1.5 分钟 |
| P3 | 7-9 (3 seeds) | ~4.5 GB | ~1.5 分钟 |

三进程峰值合计 ~15 GB, RTX 4090 24 GB 余量充足. 三进程并行使 8 年 10-seed 训练从 ~40 分钟压缩到 ~15 分钟.

## 固定随机性的两个层面

| 层面 | 固定什么 | 方法 | 目的 |
|------|---------|------|------|
| 数据采样 | 训练股票子集选择 | `rng = np.random.RandomState(42)` (所有 seed 共享) | 不同 seed 用同一批股票, 差异仅来自模型本身 |
| 模型初始化 | 网络初始权重 | `torch.manual_seed(42 + seed_idx)` (每个 seed 不同) | 不同 seed 的真正差异来源 |

这个设计保证 ensemble 的多样性**仅来自模型初始化随机性**, 排除了数据采样偏差.

## 经验教训

1. **环境变量比 multiprocessing 更可靠**: CUDA + fork 在 Linux 上有间歇性 hang, OS 进程完全隔离
2. **标签缓存节省 (N-1)/N 计算**: 10 seed 共享标签, 预计算只做 1 次, 相当于省了 90% 的标签计算时间
3. **文件命名含 seed_idx**: 多进程写同一目录, 靠文件名区分, 无需锁
4. **先 per-seed 保存, 后分析**: 不在训练时决定 ensemble 数量, post-hoc 灵活选择 n
5. **磁盘 I/O 是跨进程共享的最简方案**: 比 shared memory / Redis / socket 都简单, NPZ 格式足够快 (~10ms)
