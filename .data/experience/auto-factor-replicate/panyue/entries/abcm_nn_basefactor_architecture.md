---
type: 方法经验
phase: construct
factor: abcm_alpha_beta_comining
tags: [NN, BaseFactor, 逐bar, 冷启动, 滚动窗口, GRU, ensemble, GPU, 进程并行]
created: 2026-05-24
---

# 端到端 NN 模型适配 BaseFactor 逐 bar 架构

> 导航: [[../SUMMARY|← 经验摘要]] · [[abcm_nn_rolling_window|滚动窗口设计]] · [[abcm_nn_multi_seed_parallel|多种子并行]] · [[abcm_nn_technical_fixes|C1-C7 技术修复]]

## 核心矛盾

BaseFactor 的执行模型是 **逐 bar 调用 `calc(data)`** — 每个调仓日独立调一次, `data` 字典已切片到 bar 之前. 而端到端 NN 模型 (如 ABCM 的 GRU+ASTGNN) 需要:
- **跨期训练**: 用历史多期数据 (样本集+验证集) 完整训练模型
- **前向推理**: 用最新 bar 数据推理出当期因子值
- **模型缓存**: 同一训练周期内多 bar 复用同一模型, 不每 bar 重训
- **冷启动**: 新训练周期开始时, 没有上期模型参数

这个矛盾的本质是: **`calc()` 是无状态的截面函数, 但 NN 训练是有状态的跨时序过程**.

## 解决方案: "年度训练 + 逐 bar 推理" 模式

### 设计原则

将 `calc()` 内部分为两个阶段:

```
calc(data) 被调用时:
  1. 判定: 当前 bar 属于哪个训练年份?
  2. 查缓存: 该年份模型已训练? → 直接推理
  3. 首次遇到: 触发完整训练 → 推理 → 缓存模型
```

### 实现骨架

```python
_model_cache: dict = {}  # (dataset_id, n_feats, n_risk, bar_year, seed_idx) -> state_dict

def calc(self, data):
    bar_date = data["close"].index[-1]
    bar_year = pd.Timestamp(bar_date).year
    
    # ★ 核心: 用 bar_year 作为模型缓存键
    year_key = (dataset_id, n_feats, n_risk, bar_year, seed_idx)
    
    if year_key in _model_cache:
        # 同年内复用已训练模型, 只做推理
        model.load_state_dict(_model_cache[year_key])
    else:
        # 首次进入新年份: 用 data 字典内的全部历史数据训练
        _train(model, data, ...)
        _model_cache[year_key] = model.state_dict()
    
    # 推理: 用最近 seq_len 天数据
    return _infer(model, data[-seq_len:])
```

### 关键设计决策

| 决策 | 选择 | 理由 |
|------|------|------|
| 训练触发时机 | 每年首次遇到新 bar_year | 避免每 bar 重训 (200 epoch × 396 bar = 不可接受) |
| 模型缓存粒度 | `(dataset_id, bar_year, seed_idx)` | 同年同种子同数据集复用; 跨年自动重训 |
| 训练数据范围 | `data` 字典全量 (由 `Dependency.window` 控制) | BaseFactor 的 PIT 切片保证无前视 |
| 推理数据范围 | `data[-seq_len:]` 最近窗口 | 模型输入固定形状 |

### 为什么 bar_year 而非 rolling window?

ABCM 原文用年度滚动训练 (每年初重训). 在 BaseFactor 框架下:
- `Dependency(field, window=3000)` 提供约 12 年历史数据
- `calc()` 每次被调时, 用 `bar_year` 判定是否需要重训
- 同一年的 ~50 个 bar (周频) 全部复用同一模型
- 跨年时自动重训 — 下一年首个 bar 触发训练

这比滑窗更简单, 且与研报原文一致.

## 与 BaseFactor P0 铁律的兼容性

| P0 铁律 | NN 适配方式 | 合规性 |
|---------|-----------|--------|
| 只读 `data` 字典 | 所有训练/推理数据从 `data` 获取 | ✅ |
| 不引外部 frame | 模型参数缓存在 `_model_cache` dict (非数据) | ✅ |
| 不读未来日 | `data` 已被 `execute_factor` 切片到 bar 之前 | ✅ |
| calc 返回当期截面 | 推理输出 pd.Series(alpha, index=symbols) | ✅ |

**关键洞察**: `_model_cache` 缓存的是**模型权重** (torch state_dict), 不是数据. BaseFactor 禁止缓存数据 (可能含未来信息), 但缓存纯计算产物 (模型参数) 不违反 PIT 约束 — 因为模型只用 bar 之前的数据训练.

## 注意事项

1. **`window` 必须足够大**: NN 需要长历史, `_D1_WINDOW = 3000` (约 12 年), 否则训练数据不足
2. **`frequency = "W"`**: 周频调仓而非日频, 减少 bar 数量 (约 50 bar/年 vs 250)
3. **`_cache` 存计算结果不存数据**: 全局 dict 只存 alpha/risk 输出, 不存原始行情
4. **日志必不可少**: `_log()` flush 打印, 否则 nohup 远端完全不可见训练进度
