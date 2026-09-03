# SPEC — mamba_factorvae

> **用途**：人与助理在动代码之前对齐逻辑的"合约文件"。
>
> **★ BaseFactor 注册字段 (必填, 与 factor.py Factor 类一一对应, 这里描述主因子 MAMBA_FVAE_COMBINED)**:
> - **factor_code**: `MAMBA_FVAE_COMBINED`
> - **factor_name**: `Mamba-FactorVAE合成因子`
> - **author**: `panyue`
> - **version**: `0.2.0`
> - **category**: `other`
> - **market**: `CN_STOCK`
> - **frequency**: `1D`
> - **description**: `Mamba编码+纯FactorVAE双阶段, 日度/周度/分时三频率独立训练后方差感知VAE合成, 日频出值+月度标签`
>
> **★ SPEC 独有字段**:
> - **来源类型**: `self_built`
> - **来源报告**: 自研 (架构综合东方证券杨怡玲团队 AI 量价因子系列多篇报告的方法论)
> - **文献ID**: —
> - **因子族**: `dongfang_yang_nn_alpha` (与 [[rnn_multifreq_factor]] / [[abcm_alpha_beta_comining]] 同族, 共享 GRU/Mamba 编码器 + 训练流程; 本因子用 Mamba 替代 GRU, 用 FactorVAE 替代 FC/ASTGNN 头, 用方差感知 VAE 替代 zscore 等权合成)
> - **风格预分类**: `机器学习 / 深度学习 / 变分因子模型 / 多频率合成`
> - **架构路径**: `multi_stage`
> - **架构依据**: `两阶段计算拓扑 — Stage-1: 3 个独立 Mamba+FactorVAE 模型 (Daily/Weekly/Intraday), 各输出因子值+方差; Stage-2: 方差感知 VAE 合成器将 3 个模型的 (因子, 方差) 合成为最终因子. Stage-1 的 3 个子因子各自独立可评估 (IC/分组), 且方差输出被 Stage-2 显式消费, 满足 multi_stage 判定.`

---

## 1 来源

- **报告标题**: 自研架构 (非单一报告复现)
- **中文名**: Mamba-FactorVAE 合成因子
- **文献ID**: —
- **作者/机构**: panyue / 自研
- **地址**: `tmp/mamba_factorvae_架构方案.md` (架构设计文档, gitignore 非交付物)
- **研究起止时间**: 2026-06-19 ~
- **参考文献** (设计灵感来源, 非直接复现):
  | # | 标题 | 系列 | 日期 | 参考内容 | 影响章节 |
  |---|------|------|------|---------|---------|
  | 1 | 神经网络日频 alpha 模型初步实践 | 74 | 2021-03 | rawbar 6 维 + mschars 28 维奠基 | SPEC.3 / SPEC.5 |
  | 2 | 周频量价指增模型 | 81 | 2022-03 | seq_len 60→30 无损; Label T+1~T+11 | SPEC.3 |
  | 3 | 多模型学习量价时序特征 | 83 | 2022-06 | ZSCORE 层面整合优于因子层面整合 | SPEC.4 Stage-2 |
  | 4 | 基于循环神经网络的多频率因子挖掘 | 91 | 2023-06 | 训练超参基准全套; ms 22 维定版 | SPEC.3 / SPEC.4 |
  | 5 | 基于残差网络的端到端因子挖掘模型 | 96 | 2023-08 | week 数据集 (5 日日 K 堆叠); msnew 端到端 | SPEC.5 Weekly |
  | 6 | 基于抗噪的 AI 量价模型改进方案 | 98 | 2023-12 | IFGSM 对抗训练 (r2+ 消融候选) | — |
  | 7 | 自适应时空图网络周频 alpha 模型 | 101 | 2024-02 | 4 数据集; 决策树非线性加权 | SPEC.4 Stage-2 |
  | 8 | 融合基本面信息的 ASTGNN 因子挖掘模型 | 104 | 2024-05 | lfq 基本面; 月度采样优于日度 | — |
  | 9 | ABCM: alpha 与 beta 协同挖掘模型 | — | 2024-12 | 公共训练超参; D1 13 维特征集; 标签构造 | SPEC.3 / SPEC.4 / SPEC.5 |
- **同族因子**: [[rnn_multifreq_factor]] (GRU 编码 + FC 头, 单数据集); [[abcm_alpha_beta_comining]] (GRU 编码 + alpha/risk 双头, D1+D2 两数据集)
- **暂停推进**: 是 — **2026-06-22 归档** (详见 §13)
- **是否废弃**: 归档 (非废弃) — 架构未达 v3 水准, GPU 资源回收; 探索过程与教训完整保留供后续研究复用

### 1.1 版本记录

| 版本 | 日期 | 变更 | 触发 |
|------|------|------|------|
| 0.1.0 | 2026-06-19 | 初始自研架构 (Mamba 编码 + 纯 FactorVAE 双阶段 + 方差感知合成); 原始损失 NLL+β_kl·KL | 架构方案 |
| 0.2.0 | 2026-06-21 | **训练目标对齐 IC** (§3.3/§4.2.C): 打开 soft-RankIC (`GAMMA_IC`) + 暴露去相关 (`DELTA_DECORR`) 进梯度, NLL 降权 (`W_NLL`), 新增月度 stride 采样 (`TRAIN_STRIDE`); 全部 env 门控、默认行为不变。新增 §10 迭代历史 / §11 评估方法论 / §12 关键发现。依据: 华源研报挖掘诊断 + 同族 [[xlstm_factorvae_multifreq]] 用户 2026-06-20 强制裁决 "RankIC/decorr 必须进梯度" | 多轮实验 (v1→v5) + 华源研报挖掘 |
| 0.2.1 | 2026-06-21 | `DELTA_DECORR` 语义纠正为 **K 个潜因子正交** (华源系列91, 非 score-暴露去相关) 并锁定; 新增梯度检查点 (`CKPT_CHUNK`) + bf16 AMP (`USE_AMP_BF16`) 支持 all-stock×D128; 修 selective_scan bf16 dtype 冲突 (§4.2.C/§12) | 用户裁决 + 架构改造 |
| **0.3.0** | **2026-06-22** | **项目归档** (§13): v1→v11 充分迭代后, Mamba 逐股编码 + 截面 FactorVAE 合成架构未能达到 v3 去相关纯 alpha (~23%) 的截面打分水准; GPU 资源回收。SPEC 完整保留探索过程/方法论/教训供后续研究 | 用户决策归档 |

> **★ 当前研究状态 (0.2.0)**: 仍在 **research 探索期** (factor/panyue/mamba_factorvae)。daily 单数据集探针证明损失对齐显著提升训练期 val_ic, 但**集成部署 IC 对比 v1 基线 (11.04%) 尚未定论**, 全量 3 频合成 + 多年验证未完成。详见 §10/§12。

---

## 2 经济逻辑

**变分因子建模基础**: 股票截面收益率由少量潜在市场因子 `z` 通过个股载荷 `β` 线性组合 + 噪声 `ε` 生成: `r_i = β_i · z + ε_i`. FactorVAE 用变分推断从截面数据中提取潜因子分布 `p(z|X)`, 同时输出因子均值 (预测收益) 和方差 (不确定性).

**市场低效来源**:
1. **Mamba 编码器的选择性记忆**: 选择性状态空间模型 (SSM) 按输入动态决定记忆/遗忘, 适合非平稳量价序列. 相比 GRU 的固定门控, Mamba 能更精确地捕获市场 regime 切换信号.
2. **变分因子的不确定性量化**: 传统点估计因子模型 (FC/ASTGNN 头) 只输出因子值, 无法区分"确定的弱信号"与"不确定的强信号". FactorVAE 同时输出方差, 让下游合成器自适应降权高不确定性预测.
3. **多频率信息互补**: 日度 (趋势/动量), 周度 (中期结构), 分时 (微观结构/流动性) 三个频率捕获不同时间尺度的定价信号, 独立训练后 Stage-2 方差感知合成提取增量信息.

**为何持续**:
1. Mamba + FactorVAE 的组合在因子挖掘领域尚未被广泛使用, 拥挤度低.
2. 方差感知合成机制天然具备自适应能力 — 当某频率数据质量下降或市场结构变化时, 该频率模型方差增大, 合成器自动降权.
3. 热启动训练 + 多 seed 聚合降低单模型过拟合风险.

**何时失效**:
1. 极端市场环境 (单边暴跌 / 流动性枯竭), 训练窗口内无类似样本.
2. 大量同质化深度学习量价因子竞争, alpha 衰减.
3. 市场结构突变 (T+0 / 注册制等) 导致历史量价模式断裂.
4. 分时数据质量恶化或交易制度变更导致微观结构特征失效.

[历史经验] 同族 [[rnn_multifreq_factor]] 在 2017-01~2023-04 RankIC 11.46%, 2023 IC 6.55% 最低 — GRU 框架有衰减趋势. Mamba 的选择性记忆 + FactorVAE 的方差感知合成旨在对抗此衰减.

---

## 3 参数词汇表

> **参数来源类型说明**: [ABCM] = 沿用 ABCM 因子已验证值 (同族因子共享参数); [架构] = 架构方案文档推荐值; [设计] = 工程约束 / 用户指定.

### 3.1 公共训练超参 (沿用 ABCM / 系列 91 基准)

| 参数 | 含义 | 单位 | 当前值 | 约束 | 来源 |
|------|------|------|--------|------|------|
| `seq_len` | 输入序列回看长度 | bar | 30 | >0 | [ABCM] 系列 81 p6: 60→30 无损 |
| `learning_rate` | Adam 学习率 | — | 1e-3 | >0 | [ABCM] 系列 91 p10 |
| `dropout` | 隐层 dropout | — | 0.1 | [0,1) | [ABCM] 系列 91 p11 |
| `clip` | 梯度裁剪 | — | 3 | >0 | [ABCM] 系列 91 表 1 |
| `early_stop_patience` | 早停轮数 | epoch | 20 | >0 | [ABCM] 系列 91 p9 |
| `max_epochs` | 最大训练轮数 | epoch | 200 | >0 | [ABCM] 工程上限 |
| `n_seeds` | 平行训练 seed 数 | — | 5 | ≥1 | [ABCM] 系列 91 p9; 增至 5 以提升集成稳定性 |
| `train_stride` (`MFVAE_TRAIN_STRIDE`) | 训练锚点采样步长 | bar | 1 | ≥1 | [r2 系列104] 1=每日; 21=月度去重叠标签采样 (降标签自相关过拟合); v1~v5 用 1, 待消融 |
| `train_window_years` | 训练窗口 | 年 | 10 | >0 | [ABCM] 系列 91 p8 |
| `val_window_years` | 验证窗口 | 年 | 1 | >0 | [ABCM] 系列 91 p8 |
| `winsorize_threshold` | 去极值倍数 | MAD | 7 | >0 | [ABCM] 系列 91 p8 |
| `preprocess_anchor_year` | 预处理统计量估计截止年 | 年 | 2016 | — | [ABCM] 系列 91 p8 |
| `fillna_value` | 缺失值填充 | — | 0 | — | [ABCM] 系列 91 p8 |

### 3.2 Mamba 编码器超参 (专有)

| 参数 | 含义 | 单位 | 当前值 | 约束 | 来源 |
|------|------|------|--------|------|------|
| `d_model` | 编码隐藏宽度 | — | 64 | >0 | [架构] 与 ABCM hidden_dim 对齐, 便于控制变量对比 |
| `N_enc` | Mamba 层数 | — | 2 | ≥1 | [架构] 与 GRU 2 层对齐; 搜索范围 [2,6] |
| `d_state` | SSM 状态维度 | — | 16 | >0 | [架构] 中等记忆容量; 搜索范围 [8,64] |
| `d_conv` | 局部卷积宽度 | — | 4 | ≥2 | [架构] Mamba 默认值 |
| `expand` | 扩张因子 | — | 2 | ≥1 | [架构] Mamba 默认值 |

### 3.3 FactorVAE 头超参 (Stage-1, 专有)

| 参数 | 含义 | 单位 | 当前值 | 约束 | 来源 |
|------|------|------|--------|------|------|
| `K` (`MFVAE_K_LATENT`) | 潜因子数 | — | 8 | [4,32] | [架构] 过大易塌缩/冗余; 系列91 倒U顶点 16~64, rank7 待扩容 |
| `d_load` | 个股载荷隐层维度 | — | =K | >0 | [架构] 与 K 一致 (0.2.0 起耦合 `D_LOAD=K_LATENT`) |
| `beta_kl` (`MFVAE_BETA_KL`) | KL 散度权重 | — | 0.005 | [1e-3,1] | [架构] annealing 0→0.005; 配 free-bits 防 collapse。★ 0.2.0: warmup 实测有害 (v2 回退), 仍保留但 NLL/KL 整体降权 |
| `gamma_ic` (`MFVAE_GAMMA_IC`) | soft-RankIC 软损失权重 | — | **1.0** (实验) | [0,1+] | ★ **0.2.0 打开** [系列96/91 + 同族 xLSTM 强制裁决] 默认 env 0.0, 实验置 1.0; 主判别信号, 直接对齐 RankIC 评价口径 |
| `delta_decorr` (`MFVAE_DELTA_DECORR`) | **K 个潜因子正交惩罚**权重 | — | **1.0 🔒锁定** | =1.0 | 🔒 **用户 2026-06-21 强制裁决: 不允许消解/关闭** — 指 **K 个潜因子之间的正交性** (华源系列91 因子正交惩罚 λ·‖corr(F,F)‖), **非** score 对输入暴露去相关。内部权重集低相关性是华源 v3 核心成功因素, 必须强借鉴。实现: `_factor_orthogonality_penalty(beta)` 对载荷矩阵 β 的 K 列做截面相关矩阵, 罚 off-diagonal 平方均值 |
| `w_nll` (`MFVAE_W_NLL`) | NLL 主损失权重 | — | **1.0** (纠正后) | (0,1] | ★ 正交惩罚尺度不变、不约束 score 幅度, 故需强 NLL (=1.0) 作幅度稳定器防 NaN (§12.7); 不可同时弱 NLL + 仅正交 |
| `soft_rank_tau` (`MFVAE_SOFT_RANK_TAU`) | soft-rank 温度 | — | 0.1 | >0 | [xLSTM] sigmoid 软排序温度 |
| `nll_xs_standardize` (`MFVAE_NLL_XS_STD`) | NLL 内对 mu/y 截面 zscore | bool | 0 (关) | {0,1} | [rank1a] 可选; 默认靠 soft-RankIC 对齐, 不在 NLL 内标准化 |

### 3.4 热启动训练超参 (专有)

| 参数 | 含义 | 单位 | 当前值 | 约束 | 来源 |
|------|------|------|--------|------|------|
| `rho` | 热启动继承比例 | — | 0.8 | [0.5,1.0] | [架构] 1=全热启动; 0.8=20%随机注入 |
| `eta_warm` | 热启动 re-warmup 学习率 | — | 3e-4 | < learning_rate | [架构] 防破坏已学权重 |
| `R_cold` | 强制冷启动周期 | 期 | 3 | ≥1 | [架构] 每 3 年强制冷启动 1 次, 抗陈旧偏差 |

### 3.5 Stage-2 合成器超参 (专有)

| 参数 | 含义 | 单位 | 当前值 | 约束 | 来源 |
|------|------|------|--------|------|------|
| `M` | 参与合成的模型数 | — | 3 | ≥2 | [设计] = 3 个特征集 |
| `K_syn` | 合成潜维度 | — | 4 | [2,16] | [架构] 输入仅 3 维, 宜小 |
| `beta_syn` | 合成 KL 权重 | — | 0.01 | [1e-3,1] | [架构] 同 Stage-1 基准 |
| `delta_syn` | 合成去相关权重 (可选) | — | 0 (关闭) | [0,1] | [设计] r1 关闭 |

### 3.6 标签 / 回测口径参数

| 参数 | 含义 | 单位 | 当前值 | 约束 | 来源 |
|------|------|------|--------|------|------|
| `pred_horizon` | 标签预测窗口 | 交易日 | T+1~T+21 (20 日) | — | [用户指定] 1 个月 |
| `frequency` | 因子刷新频率 | — | 1D (日频) | 每日出因子值, 标签为月频收益 | [用户指定] |
| `backtest_start` | 回测起始 | 日期 | 2018-01-01 | — | [设计] 用户指定 |
| `backtest_end` | 回测终止 | 日期 | 2026-06-01 | — | [设计] 用户指定 |
| `train_start` | 训练样本起始 | 日期 | 2007-01-01 | — | [设计] 1m raw 起点 2005, 留 2 年缓冲 |
| `history_window_bars` | 单次 calc 可见历史窗口 | 交易日 | 3000 | 10Y训练+1Y验证+冷启动 ≈ 12Y | [ABCM] |

---

## 4 因子定义

### 4.1 总体架构 (两阶段)

```
                          ┌─ Daily (13维)    ─→ [Mamba → FactorVAE] ─→ f⁽¹⁾, v⁽¹⁾
统一样本域 (全A·剔除·07+) ┼─ Weekly (13维)   ─→ [Mamba → FactorVAE] ─→ f⁽²⁾, v⁽²⁾
                          └─ Intraday (22维) ─→ [Mamba → FactorVAE] ─→ f⁽³⁾, v⁽³⁾
                                                 │(每模型多 seed + 热启动)
                                                 ▼
                          Stage-2 方差感知 VAE 合成器 ─→ 最终合成因子 F
```

### 4.2 Stage-1: 单特征集 Mamba+FactorVAE 模型

#### 4.2.A Mamba 编码器

```python
# 输入: x_seq shape = (N_stocks, seq_len=30, d_in)
#   d_in = 13 (Daily/Weekly) 或 22 (Intraday)
# 输出: e_i ∈ R^{d_model=64}, 每股 embedding

# 输入投影
x = Linear(d_in, d_model)(x_seq)          # (N, 30, 64)

# Mamba Block × N_enc=2
for _ in range(N_enc):
    # RMSNorm → 选择性 SSM 分支 ⊗ 门控分支 → 输出投影 → 残差
    x_norm = RMSNorm(x)
    # SSM 分支: Conv1d(d_conv=4) → SiLU → 选择性扫描(d_state=16)
    ssm_out = selective_scan(SiLU(Conv1d(x_norm, d_conv=4)), d_state=16)
    # 门控分支: Linear → SiLU
    gate = SiLU(Linear(x_norm))
    x = x + Linear(ssm_out * gate)         # 残差连接

e = x[:, -1, :]                            # 取末时刻 → (N, 64)
```

每个特征集各配一个独立编码器 (不共享权重).

#### 4.2.B FactorVAE 头 (prior–posterior–decoder)

```python
# 全截面 {e_i} 映射到 K=8 个潜因子 z, 再重构收益

# ① 后验 (仅训练): q(z | {e_i}, y)
#   组合构造层: 对截面加权聚合 + 未来收益 y
#   → μ_post, σ_post; 采样 z_post (K=8 维)

# ② 先验 (推理用): p(z | {e_i})
#   仅用 {e_i} → μ_prior, σ_prior (不看未来)

# ③ 解码器: ŷ_i = β_i · z + noise
#   β_i = g(e_i) ∈ R^K  (个股载荷)
#   μ_y_i = β_i · z      (预测收益均值)
#   v_i = softplus(h(e_i))  (预测方差)
```

#### 4.2.C 损失 (Stage-1)

**0.1.0 原始损失** (纯生成式):
```python
L = NLL(y | μ_y, v) + beta_kl * KL(q(z|·,y) ‖ p(z|·))
```

**0.2.0 训练目标对齐 IC + K 潜因子正交** (★ 当前):
```python
L = W_NLL * NLL(y | μ_y, v)               # 生成项 (W_NLL=1.0): 拟合收益 + 作 score 幅度稳定器
  + beta_kl * KL(q(z|·,y) ‖ p(z|·))       # KL annealing 0→0.005 + free-bits
  - GAMMA_IC * soft_RankIC(μ_y, y)        # 主判别信号: 可微 soft-rank (tau=0.1) 截面排序相关, <20 样本返 0
  + DELTA_DECORR * factor_ortho(β)        # 🔒 K 个潜因子正交: 载荷 β(N,K) 的 K 列截面 corr 矩阵 off-diag 平方均值
  # 可选: NLL_XS_STD=1 时对 μ_y/y 先做截面 zscore 再算 NLL
```

> **★ 架构纠正 (2026-06-21)**: `DELTA_DECORR` 的语义从"score 对当日输入暴露去相关"**纠正为"K 个潜因子之间的正交性"** (华源系列91 因子正交惩罚)。这是用户明确要求的"内部权重集低相关性" = K 个潜因子互不相关, **非** score-暴露去相关。实现 `_factor_orthogonality_penalty(β)`: 对 FactorVAE 头载荷 β(N,K) 的 K 列做截面相关矩阵, 罚 off-diagonal 平方均值 → 推动 K 潜因子捕获正交模式。`_FactorVAEHead.forward` 训练分支增返 β。单元测试: 正交 β 惩罚 0.004 vs 强相关 β 0.995, 梯度回传已验证。
>
> **稳定性**: 正交惩罚尺度不变、不约束 score 幅度, 故 `W_NLL` 由 0.1 改回 **1.0** (强 NLL 作幅度稳定器), 否则弱 NLL + 仅正交 → NaN 爆炸 (§12.7)。
>
> **未触红线**: 损失内标准化 / 正交惩罚均 ≠ 标签中性化, 不违背 §4.5。标签语义不变 (T+1~T+21 原始收益)。`soft_RankIC` 移植自 [[xlstm_factorvae_multifreq]]; `factor_ortho` 为本因子实现 (华源系列91 口径)。

#### 4.2.D Stage-1 输出

推理期用**先验** `μ_prior` 经解码: `f⁽ᵐ⁾_i = β_i · μ_prior` (因子值) + `v⁽ᵐ⁾_i = softplus(h(e_i))` (方差). **绝不使用后验** (后验含未来收益).

### 4.3 多 seed + 热启动训练

#### 4.3.A 滚动 walk-forward + 热启动

```python
# 期 t 的训练:
if t == 首期:
    θ_t_init = random_init()
else:
    θ_t_init = rho * θ_{t-1}_converged + (1-rho) * random_init()  # rho=0.8
    # 每隔 R_cold=3 期强制冷启动: θ_t_init = random_init()

# 在训练窗口 W=10Y 上微调, 验证窗口 V=1Y 早停 → θ_t_converged
# 热启动期用 eta_warm=3e-4 做 re-warmup
```

#### 4.3.B 多 seed 聚合

```python
# S=3 个 seed 各维护自己的热启动链 (seed 间不交叉)
# 推理: 各 seed 截面 zscore 后取均值 → f⁽ᵐ⁾
# 方差: seed 内方差 + seed 间分歧方差之和
v⁽ᵐ⁾ = mean(v_seed) + var(f_seed)  # 认知 + 模型不确定性
```

### 4.4 Stage-2: 方差感知 VAE 合成器

```python
# 输入: M=3 个 Stage-1 模型的 (f⁽ᵐ⁾, v⁽ᵐ⁾)

# ① 精度加权先验均值 (可解释起点)
f0_i = sum(f⁽ᵐ⁾_i / v⁽ᵐ⁾_i) / sum(1 / v⁽ᵐ⁾_i)  # 逆方差加权

# ② 变分细化 (VAE)
# 先验: p(z_syn | {f⁽ᵐ⁾, v⁽ᵐ⁾})            (仅用模型输出)
# 后验: q(z_syn | {f⁽ᵐ⁾, v⁽ᵐ⁾}, y)           (训练期加未来收益)
# 解码: F_i = decoder(z_syn, {f⁽ᵐ⁾_i})

# ③ 损失
L_syn = NLL(y | F, V_syn)
      + beta_syn * KL(q ‖ p)
      # + delta_syn * L_decorr(F, 已知因子集)  # r1 关闭
```

推理期用先验 `z_syn` 解码 → 最终合成因子 `F`.

### 4.5 标签构造 (★ 原始收益率, 不中性化)

```python
# 月频标签: T+1~T+21 原始 close return, 不做中性化
adj_close = close * adj_factor                # 前复权
y = adj_close.shift(-21) / adj_close.shift(-1) - 1   # T+21 / T+1 - 1 (20 交易日)
# ★ y 是原始收益率, 不做行业市值中性化
```

[用户指定] 月频预测: 1 个月 (20 交易日) 前瞻收益. 参考 ABCM 原始 T+1~T+11 双周频口径, 等比例拉长至月度.

### 4.6 输入特征预处理

```python
# 三个特征集统一预处理流程 (沿用 ABCM / 系列 91)
# 步骤 1: 去极值 — MAD 7x (参数锚定 2016 年前)
# 步骤 2: z-score 标准化 (参数锚定 2016 年前)
# 步骤 3: 缺失填充 0

# Daily/Weekly rawbar: Alpha360 预处理 (价格÷当日 close, 成交量÷当日 volume)
# Weekly rawbar: 价格÷第 5 天收盘价, 换手率不处理 (系列 96 week 方法)
# Intraday: 直接 z-score, 无 Alpha360
```

### 4.7 防泄露 (硬约束)

- 后验分支仅训练期存在; 推理图里物理上不接 y
- 滚动训练"可用日期"护栏: 某期模型只服务其训练窗口结束日之后的 bar
- 预处理统计量用 2016 年前数据估计, 不滚动泄露未来
- 逐 bar 推理, PIT 双 index 切片保证输入 ≤ T
- Stage-2 训练同样只用对应时期 Stage-1 推理输出, 不跨期

### 4.8 代码方向声明

| 场景 | SPEC 方向 | pandas/numpy 默认 | 代码声明 |
|------|----------|------------------|---------|
| 因子方向 | 因子值越大 → 预期收益越高 | — | direction = "high" |
| 分组 | G19 LONG = 因子最大组 | pd.qcut 升序 (G0=最小) | `N_GROUPS - 1 - pd.qcut(...)` |
| 排名 | 排名 1 = 因子最大 | rank 升序 | `rank(ascending=False)` |

---

## 5 数据合约

### 5.1 特征集定义

#### 5.1.A Daily 特征集 (d_in=13, seq_len=30)

沿用 ABCM D1, rawbar 6 + 换手率 + 6 衍生风险因子.

| # | field | 语义 | matrix_name | 类型 | 备注 |
|---|-------|------|------------|------|------|
| 1 | `open` | 前复权开盘价 | `ricequant_cn_eq_stock_quote_1d_open` | rawbar | Alpha360: ÷close |
| 2 | `high` | 前复权最高价 | `ricequant_cn_eq_stock_quote_1d_high` | rawbar | Alpha360: ÷close |
| 3 | `low` | 前复权最低价 | `ricequant_cn_eq_stock_quote_1d_low` | rawbar | Alpha360: ÷close |
| 4 | `close` | 前复权收盘价 | `ricequant_cn_eq_stock_quote_1d_close` | rawbar | 基准价 |
| 5 | `vwap` | 前复权 VWAP | `ricequant_cn_eq_stock_vwap_1d_vwap` | rawbar | Alpha360: ÷close |
| 6 | `volume` | 日成交量 | `ricequant_cn_eq_stock_quote_1d_volume` | rawbar | Alpha360: ÷volume |
| 7 | `turnover_rate` | 日换手率 | `ricequant_cn_eq_stock_turnover_1d_today` | rawbar | 不做 Alpha360 |
| 8 | `ret5` | 5 日动量 | 衍生 (close) | 风险 | close.pct_change(5) |
| 9 | `ret10` | 10 日动量 | 衍生 (close) | 风险 | close.pct_change(10) |
| 10 | `vol20` | 20 日波动率 | 衍生 (close) | 风险 | close.pct_change().rolling(20).std() |
| 11 | `trend` | MACD 趋势 | 衍生 (close) | 风险 | EMA(12)/EMA(26) - 1 |
| 12 | `amt_ratio` | 流动性 | 衍生 (amount/mv) | 风险 | amount / total_mv |
| 13 | `csz` | 非线性规模 | 衍生 (mv) | 风险 | log(mkcap)³ 截面标准化 |

#### 5.1.B Weekly 特征集 (d_in=13, seq_len=30)

与 Daily **同 schema**, 底层 K 线从日频换成 5 日滚动聚合. 每日滚动计算.

| # | field | 语义 | 日频 → 周频聚合方式 | 备注 |
|---|-------|------|-------------------|------|
| 1 | `open_w` | 周开盘 | 5 日前 open | Alpha360: ÷close_w |
| 2 | `high_w` | 周最高 | max(high, 5d) | Alpha360: ÷close_w |
| 3 | `low_w` | 周最低 | min(low, 5d) | Alpha360: ÷close_w |
| 4 | `close_w` | 周收盘 | 当日 close | 基准价 |
| 5 | `vwap_w` | 周 VWAP | sum(amount, 5d) / sum(volume, 5d) | Alpha360: ÷close_w |
| 6 | `volume_w` | 周成交量 | sum(volume, 5d) | Alpha360: ÷volume_w |
| 7 | `turnover_w` | 周换手率 | sum(turnover, 5d) | 不做 Alpha360 |
| 8 | `ret5_w` | 5 周动量 | close.pct_change(25) | 5 周 = 25 交易日 |
| 9 | `ret10_w` | 10 周动量 | close.pct_change(50) | 10 周 = 50 交易日 |
| 10 | `vol20_w` | 20 周波动率 | close_w.pct_change(5).rolling(20).std() | 周频收益率波动 |
| 11 | `trend_w` | 周频 MACD | EMA(12w)/EMA(26w) - 1 | 周频窗口 |
| 12 | `amt_ratio_w` | 周流动性 | sum(amount, 5d) / total_mv | 周度平均 |
| 13 | `csz_w` | 非线性规模 | log(mkcap)³ | 同日频 (不随频率变) |

底层 matrix 依赖与 Daily 完全相同 (同源不同聚合窗口).

#### 5.1.C Intraday 特征集 (d_in=22, seq_len=30)

从 ricequant 1m raw (`cn_cs_quote_1m`) 聚合为日度统计量. 参考系列 91 mschars 22 维.

| # | field | 语义 | 计算方式 | 类别 |
|---|-------|------|---------|------|
| 1 | `ret_mean` | 分钟收益率均值 | mean(close_1m.pct_change()) | 收益矩 |
| 2 | `ret_std` | 分钟收益率标准差 | std(close_1m.pct_change()) | 收益矩 |
| 3 | `ret_skew` | 分钟收益率偏度 | skew(close_1m.pct_change()) | 收益矩 |
| 4 | `ret_kurt` | 分钟收益率峰度 | kurt(close_1m.pct_change()) | 收益矩 |
| 5 | `rvol` | 已实现波动率 | sqrt(sum(ret_1m²)) | 波动 |
| 6 | `rskew` | 已实现偏度 | sum(ret_1m³) / rvol^1.5 | 波动 |
| 7 | `vol_mean` | 分钟成交量均值 | mean(volume_1m) | 成交分布 |
| 8 | `vol_std` | 分钟成交量标准差 | std(volume_1m) | 成交分布 |
| 9 | `vol_morning_pct` | 早盘成交量占比 | sum(vol 9:30-11:30) / sum(vol) | 成交分布 |
| 10 | `vol_close_pct` | 尾盘 30min 成交量占比 | sum(vol 14:30-15:00) / sum(vol) | 成交分布 |
| 11 | `sdvhhi` | 成交量日内 HHI | HHI(vol_30min_buckets) | 微观结构 |
| 12 | `sdvvol` | 成交额日内 HHI | HHI(amt_30min_buckets) | 微观结构 |
| 13 | `up_vol_ratio` | 上涨分钟成交量占比 | sum(vol where ret>0) / sum(vol) | 微观结构 |
| 14 | `intraday_ret` | 日内收益率 | close_15:00 / open_9:30 - 1 | 价格结构 |
| 15 | `overnight_ret` | 隔夜收益率 | open_today / close_yesterday - 1 | 价格结构 |
| 16 | `high_low_range` | 日内振幅 | (high_max - low_min) / close | 价格结构 |
| 17 | `body_pct` | K 线实体占比 | abs(open - close) / (high - low) | 形态 |
| 18 | `upper_shadow` | 上影线占比 | (high - max(open,close)) / (high - low) | 形态 |
| 19 | `lower_shadow` | 下影线占比 | (min(open,close) - low) / (high - low) | 形态 |
| 20 | `extreme_ret_sum` | 极端收益聚合 | sum(abs(ret_1m) where abs(ret_1m) > 3σ) | 尾部 |
| 21 | `jump_count` | 跳跃次数 | count(abs(ret_1m) > 3σ) | 尾部 |
| 22 | `vwap_close_ratio` | VWAP/收盘比 | sum(amount) / sum(vol) / close | 量价关系 |

Intraday 特征需要从 1m raw 聚合为 matrix. **数据路径**: ricequant 1m raw (`cn_cs_quote_1m`) → 聚合脚本 → 22 个日频 matrix (或 1 个多列 matrix). 具体 matrix 构建在 construct 阶段由 `exploration/build_intraday_matrix.py` 实现, 标 `provisional_matrix_builder`; standard 前迁移到 data pipeline.

### 5.2 Dependency 声明

| field | matrix_name | window | 频率 | PIT 口径 | 缺失处理 | 特殊选项 | 来源 |
|-------|------------|--------|------|---------|---------|---------|------|
| `close` | `ricequant_cn_eq_stock_quote_1d_close` | 3000 | D | ann_date<=T | fillna(0) | — | [ABCM] |
| `open` | `ricequant_cn_eq_stock_quote_1d_open` | 3000 | D | ann_date<=T | fillna(0) | — | [ABCM] |
| `high` | `ricequant_cn_eq_stock_quote_1d_high` | 3000 | D | ann_date<=T | fillna(0) | — | [ABCM] |
| `low` | `ricequant_cn_eq_stock_quote_1d_low` | 3000 | D | ann_date<=T | fillna(0) | — | [ABCM] |
| `volume` | `ricequant_cn_eq_stock_quote_1d_volume` | 3000 | D | ann_date<=T | fillna(0) | — | [ABCM] |
| `vwap` | `ricequant_cn_eq_stock_vwap_1d_vwap` | 3000 | D | ann_date<=T | fillna(0) | — | [ABCM] |
| `turnover_rate` | `ricequant_cn_eq_stock_turnover_1d_today` | 3000 | D | ann_date<=T | fillna(0) | — | [ABCM] |
| `adj_factor` | `ricequant_cn_eq_stock_quote_1d_adj_factor` | 3000 | D | ann_date<=T | ffill | — | [ABCM] |
| `total_mv` | `ricequant_cn_eq_stock_valuation_1d_market_cap` | 3000 | D | ann_date<=T | ffill | — | [ABCM] |
| `amount` | `ricequant_cn_eq_stock_quote_1d_total_turnover` | 3000 | D | ann_date<=T | fillna(0) | — | [ABCM] |
| `ms_*` (22 个) | `[待构建] mamba_fvae_intraday_*` | 30 | D | ann_date<=T | fillna(0) | provisional_matrix_builder | [设计] |
| `st_flag` | `ricequant_cn_cs_st` | 0 | D | ann_date<=T | fillna(0) | backtest 过滤 | [默认] |
| `suspended` | `ricequant_cn_eq_stock_quote_1d_suspended` | 0 | D | ann_date<=T | fillna(0) | backtest 过滤 | [默认] |
| `listed_date` | `ricequant_cn_cs_basicinfo_listed_date` | 0 | D | ann_date<=T | — | backtest 过滤 | [默认] |

### 5.3 Mask 声明

| mask 名 | 用途 | matrix 字段 | rule | value | applies_to | 备注 |
|---------|------|------------|------|-------|-----------|------|
| `tradeable` | 不可交易剔除 | `ricequant_cn_eq_stock_universe_1d_all_market_member` | eq | 1 | score+backtest | 默认 |

### 5.4 数据源切换对照

不适用 (自研因子, 非研报复现).

### 5.5 数据缺口表

| matrix | 状态 | 补齐方案 | 影响 |
|--------|------|---------|------|
| `mamba_fvae_intraday_*` (22 个) | [缺] | construct 阶段从 ricequant 1m raw 聚合, 落 `exploration/build_intraday_matrix.py` | Intraday 特征集 |

---

## 6 因子集声明

### 6.1 多因子声明 (multi_stage)

| 类名 (factor.py) | factor_code | factor_name | category | frequency | description | origin |
|------------------|-------------|-------------|----------|-----------|-------------|--------|
| `Factor` (主) | `MAMBA_FVAE_COMBINED` | Mamba-FactorVAE合成因子 | other | 1D | Stage-2 方差感知 VAE 合成 | self_built |
| `DailyFactor` | `MAMBA_FVAE_DAILY` | Mamba-FactorVAE日度因子 | other | 1D | Stage-1 Daily 特征集模型 | self_built |
| `WeeklyFactor` | `MAMBA_FVAE_WEEKLY` | Mamba-FactorVAE周度因子 | other | 1D | Stage-1 Weekly 特征集模型 | self_built |
| `IntradayFactor` | `MAMBA_FVAE_INTRADAY` | Mamba-FactorVAE分时因子 | other | 1D | Stage-1 Intraday 特征集模型 | self_built |

### 6.2 依赖拓扑 (multi_stage)

```
MAMBA_FVAE_DAILY ──┐
MAMBA_FVAE_WEEKLY ─┼──→ MAMBA_FVAE_COMBINED (Stage-2)
MAMBA_FVAE_INTRADAY┘
```

| factor_code | 上游依赖 | 下游消费方 | 备注 |
|-------------|---------|-----------|------|
| `MAMBA_FVAE_DAILY` | — (matrix 直接输入) | `MAMBA_FVAE_COMBINED` | Stage-1, 输出 f+v |
| `MAMBA_FVAE_WEEKLY` | — (matrix 直接输入) | `MAMBA_FVAE_COMBINED` | Stage-1, 输出 f+v |
| `MAMBA_FVAE_INTRADAY` | — (matrix 直接输入) | `MAMBA_FVAE_COMBINED` | Stage-1, 输出 f+v |
| `MAMBA_FVAE_COMBINED` | 上述 3 个 Stage-1 因子 | — (终端产物) | Stage-2 合成 |

---

## 7 Backtest参数表

### 7.1 score 计算参数 (FactorRunner.run_many)

| 参数 | 当前值 | 是否非默认/必填 | 来源 | 影响 | 备注 |
|------|--------|----------------|------|------|------|
| `start` | `2018-01-01` | 必填 | [设计] | score 计算起点 | 用户指定 |
| `end` | `2026-06-01` | 必填 | [设计] | score 计算终点 | 用户指定 |
| `universe` | `all_market` | 默认 | [设计] | 全 A 股 | 剔除退市/停牌/上市不满 1 年 |
| `close_field` | `ricequant_cn_eq_stock_quote_1d_close` | 显式 | [默认] | 日期对齐 | — |
| `adj_factor_field` | `ricequant_cn_eq_stock_quote_1d_adj_factor` | 显式 | [默认] | 前复权 | — |

### 7.2 标准 Backtest 参数 (FactorScoreBacktestParams)

| 参数 | 当前值 | 默认值 | 是否非默认/必填 | 来源 | 影响 | 备注 |
|------|--------|--------|----------------|------|------|------|
| `rebalance_period` | `20` | 无 | 必填 | [用户指定] | 日频出值, 月频调仓 | T+1~T+21 = 20 日持有期 |
| `entry_lag` | `1` | `1` | 显式 | [P13] | T+1 close 建仓 | 平台铁律 |
| `n_groups` | `20` | `10` | 非默认 | [ABCM] | 中证全指二十分组 | — |
| `direction` | `high` | `high` | 显式 | [设计] | 高分做多 | — |
| `winsorize_sigma` | `3.0` | `3.0` | 显式 | [默认] | 评价层极值处理 | — |
| `standardize` | `rank_pct` | `rank_pct` | 显式 | [默认] | 评价层标准化 | — |
| `exclude_untradeable` | `true` | `true` | 显式 | [默认] | 不可交易剔除 | — |
| `exclude_st` | `true` | `true` | 显式 | [默认] | 剔除 ST | st_field=`ricequant_cn_cs_st` |
| `exclude_suspended` | `true` | `true` | 显式 | [默认] | 剔除停牌 | suspended_field=`ricequant_cn_eq_stock_quote_1d_suspended` |
| `min_listing_days` | `252` | `252` | 显式 | [默认] | 上市满 1 年 | listed_date_field=`ricequant_cn_cs_basicinfo_listed_date` |
| `close_field` | `ricequant_cn_eq_stock_quote_1d_close` | 同左 | 显式 | [默认] | 收益计算价格 | — |
| `adj_factor_field` | `ricequant_cn_eq_stock_quote_1d_adj_factor` | 同左 | 显式 | [默认] | 复权 | — |

### 7.2.1 截面处理阶段声明

| 操作 | factor post_process | backtest preprocess | 处理域 | 是否重复 | 结论 |
|------|-------------------|---------------------|--------|---------|------|
| winsorize | 否 (因子值已是模型输出) | `winsorize_sigma=3.0` | backtest universe | 否 | 仅评价排序 |
| standardize | 否 | `standardize=rank_pct` | backtest universe | 否 | 仅评价排序 |
| neutralize | 否 | `neutralize_industry=false` | — | — | 不做 |

### 7.3 legacy 参数换算记录

| 原报告写法 | 换算为 Backtest 参数 | 依据 | 备注 |
|-----------|---------------------|------|------|
| T+1~T+21 (月频) | `entry_lag=1, rebalance_period=20` | [用户指定] 1 个月 | 原 ABCM 为 T+1~T+11 双周频 |

### 7.4 runtime / artifact inputs (模型类因子)

| 参数 | 当前值 | 是否必填 | 来源 | 影响 | 备注 |
|------|--------|---------|------|------|------|
| `training_mode` | `train_and_infer` | 必填 | [设计] | r1 本地训练+推理 | — |
| `runtime_env` | `local` | 非默认时必填 | [设计] | 本地 CPU/GPU | r2+ 考虑 featurize 上云 |
| `artifact_inputs` | — | — | — | r1 无预训练权重 | — |

---

## 8 Backtest预期

### 8.1 终态预期

| 指标 | 预期范围 | 来源 | 备注 |
|------|---------|------|------|
| 合成因子 RankIC | 8% ~ 15% | [设计] 参考 ABCM 合成 13.54% + Mamba 优势 | r1 保守下限 8% |
| 合成因子 ICIR | 0.6 ~ 1.2 | [设计] 参考 ABCM 1.03 | — |
| Top 超额 (中证全指二十分组) | 15% ~ 40% | [设计] 参考 ABCM 36.55% | — |
| Top 换手率 | 35% ~ 55% | [设计] 参考 ABCM 45.16%, 热启动应降换手 | — |
| 日度单因子 RankIC | 5% ~ 12% | [设计] 参考 ABCM D1 alpha 12.69% | — |
| 周度单因子 RankIC | 4% ~ 10% | [设计] 新数据集, 保守估计 | — |
| 分时单因子 RankIC | 5% ~ 12% | [设计] 参考系列 91 ms 模型 13.52% | — |

### 8.2 中间验证锚点

| 锚点 | 预期 | 来源 | 对应产物/metric | 备注 |
|------|------|------|----------------|------|
| A1: Stage-1 Daily 因子有截面 IC | IC > 3% | [设计] 最低门槛 | `factors/MAMBA_FVAE_DAILY/ic_series.parquet` | 第一个 de-risk 点 |
| A2: Stage-1 三个因子单调性 | G0~G19 近似单调 | [设计] | `factors/*/group_nav.parquet` | — |
| A3: Stage-2 合成 > 最优单因子 | IC 提升 ≥ 1pp | [设计] | 对比 COMBINED vs max(D/W/I) | 验证合成有增量 |
| A4: 热启动 vs 冷启动换手 | 换手下降 ≥ 3pp | [设计] | 需 ablation 对比 | r2+ 消融 |

---

## 9 前视偏差清单

- [x] **后验分支隔离**: FactorVAE 后验 q(z|X,y) 仅训练使用, 推理图物理隔离 y
- [x] **滚动训练护栏**: 某期模型只服务训练窗口结束日之后的 bar (`_MODEL_READY_FROM`)
- [x] **预处理参数冻结**: MAD/zscore 参数用 2016 年前数据估计, 不滚动更新
- [x] **PIT 切片**: Dependency 使用 MatrixAdapter.get_matrix(T=截面日期) 自动 PIT
- [x] **标签不进 calc**: y 仅在训练损失计算中使用, 不进入 `BaseFactor.calc()` 推理路径
- [x] **Stage-2 时序对齐**: Stage-2 训练只用对应时期 Stage-1 的推理输出, 不跨期
- [x] **seed 聚合不泄露**: 各 seed 维护独立热启动链, seed 间不交叉信息
- [x] **分时数据时间对齐**: 1m 数据聚合为日度时, 只用 T 日 9:30-15:00 的分钟数据
- [x] **公告日 PIT**: 所有 Dependency 声明 ann_date<=T, MatrixAdapter.get_matrix(T=截面日期) 自动 PIT 切片; 行情类 ann_date==biz_date 天然安全
- [x] **未来收益对齐**: 标签 y = adj_close.shift(-21)/adj_close.shift(-1)-1 (20 交易日月频), 仅在训练损失中使用; calc() 推理路径不构造标签, 不接触未来收益

---

## 10 迭代历史与实验记录 (research 探索期)

> 本节记录 daily 单数据集 **架构/损失探针** 的多轮实验。目的是先用最便宜的 daily 单频快速搜索能提升信号的架构与损失口径, 锁定后再上全量 3 频 + 多年。所有实验 SEQ_LEN=250 (除 SEQ60 对照), bar_year=2018, 标签 T+1~T+21。

### 10.1 实验矩阵

| 实验 tag | D_MODEL/N_ENC | 损失 | 其他 | seeds | 训练期 best val_ic (单seed) | 部署 2018 IC | 结论 |
|---------|---------------|------|------|-------|------------------------|-------------|------|
| `seq250` (v1) | 64/2 | 原始 NLL+βKL | — | 6 | 0.09~0.16 (旧口径, 不可复现) | **11.04% (6seed集成)** / 9.30% (单seed top) | 基线; ratio 47.7% of v3 |
| `seq60` (v1) | 64/2 | 原始 | SEQ_LEN=60 | 5 | — | 2.80% | ★ 长序列显著优于短序列 (SEQ250>>SEQ60) |
| `seq250v2` | 64/2 | 原始 + β_kl warmup | MIN_EPOCHS=50 | 8(计划) | 0.0451 (seed0) / 0.0395 (seed1) | — | ★ β_kl warmup **有害**, val_ic 回退, 废弃 |
| `seq250v3a` | **96/3** | 原始 | 容量探针 | 8(计划) | 0.0602 (seed0) | — | 容量有边际帮助 (破 v2 的 0.045); 后抢占改 v5 |
| `seq250v4a` | 64/2 | **损失对齐** (GAMMA_IC=1/DELTA_DECORR=1/W_NLL=0.1) | TRAIN_STRIDE=1 | 3 done | 0.060 (3seed均值) | ★ **-0.69% (3seed集成) / -0.83% (单seed)** | ★ **损失对齐损害部署!** val_ic↑ 但部署 11%→0 |
| `seq250v5` | **96/3** | **损失对齐** (同 v4a) | — | 1 (killed) | 0.1494 (seed0) | 未评估 (推定同损害) | val_ic 最高但同损失族, 已 kill |
| `seq250v7a` | 64/2 | **仅 soft-RankIC** (GAMMA=1/DECORR=0/W_NLL=1) | 隔离 | 进行中 | — | 待评估 | 隔离: soft-RankIC 单独是否安全 |
| `seq250v7b` | 64/2 | **仅 decorr** (GAMMA=0/DECORR=1/W_NLL=1) | 隔离 | 进行中 | — | 待评估 | 隔离: decorr 是否元凶 (理论疑剥离暴露信号) |

### 10.2 关键演进逻辑

1. **v1→SEQ60**: 确认长序列 (250) 对 Mamba 部署 IC 显著有利 (11.04% vs 2.80%), 与系列96 "更长时序预测能力更强" 同构。
2. **v1→v2 (β_kl warmup)**: 试图用 KL annealing 防 posterior collapse, 实测 val_ic 回退 → **warmup 有害**, 废弃。(教训: 曾误把 v2 的 0.045 当 plateau 基线, 实为回退)
3. **v2→v3a (D64→D96)**: 容量探针, val_ic 0.045→0.060, 容量有边际帮助但非主瓶颈。
4. **v3a→v4a (损失对齐)**: 华源研报挖掘诊断损失口径错配为主因 → 打开 soft-RankIC+decorr+轻NLL → val_ic 提升 (同 D64 下 0.045→0.0675)。
5. **v4a→v5 (D96+损失对齐)**: 组合容量与损失对齐, val_ic 0.1226 (最高)。
6. **待定**: v4a/v5 **集成部署 IC** vs v1 基线 11.04% — 这是判断损失对齐是否真正改善**部署**(而非仅训练指标)的决定性对比; 全量 3 频合成 + 多年验证未做。

### 10.3 远端执行 (双 4090 48G)

| 机器 | 端口 | 运行路径 | mamba-ssm 环境 |
|------|------|---------|---------------|
| nvda4090481 | 17040 | `/environment/aqh` | 系统 conda (torch 2.5.1+cu121) |
| nvda4090482 | 54760 | `~/work/aqh/code` (NFS 共享盘) | 从 481 复制 mamba_ssm/causal_conv1d `.so` + einops/scipy/pyarrow + torch 2.5.1 升级 |

> 双机分别承载不同实验 (一机损失对齐探针 / 一机容量×损失组合), 不停机持续迭代。GPU 并行评估会与训练争用显存, 单 D96 ~26GB (48GB 装不下 2 个 D96); EVAL_CHUNK 调小 + `PYTORCH_CUDA_ALLOC_CONF=expandable_segments:True` 防碎片化 OOM。

---

## 11 评估方法论

### 11.0 全量 3 频合成评估 (`exploration/eval_combined_ic.py`) ★ goal 核心

goal 要求"每年完整因子合成 + 对比 v3"。合成 = daily/weekly/intraday 三子因子各自 N-seed 集成 → 截面 zscore → **逆方差加权** (SPEC §4.4 ①, 与 `Factor.calc` 确定性合成口径一致, **无需单独训练 Stage-2**)。脚本要点:
- `--daily-tag/--weekly-tag/--intraday-tag` 指定三频 checkpoint; 缺频自动降级 (用可用频合成 + 警告)。
- 加载三频 matrix (daily/weekly 共用 OHLCV; intraday 用 22 个 `mamba_fvae_intraday_*`) → 各建 panel + scaler → 各频集成推理 (alpha+var) → 逐日逆方差加权合成 → RankIC vs 21日前瞻 → 年度 IC + v3 gate (20前70%/20后90%)。
- `--eval-years` 多年剖面 + `--calib-out` 落盘 + `--top-k` 选 seed。只读 checkpoint 不训练。
- 用法: `python eval_combined_ic.py --year 2018 --daily-tag seq250v9 --weekly-tag <w> --intraday-tag <i> --seq-len 250 --eval-years 2016,2017,2018`

### 11.1 单频年度 IC 评估 (`exploration/eval_annual_ic.py`)

加载某 `bar_year` 的全 seed checkpoint → 逐交易日多 seed 推理 (raw μ_y 平均, 见注) → 与 21 日前瞻收益算 daily RankIC → 年度均值 + ICIR; 同口径计算 v3 (`remote_hy_scores_v3`) 年度 IC + gate (20 前 70% / 20 后 90%)。

**0.2.0 扩展**:
- `--eval-years 2014,2016,2017,2018`: 分离 **ckpt 年** (加载哪个模型) 与 **评估年** (在哪些日期打分), 产出 IS(训练年)/val(验证年)/OOS(部署年) IC 剖面。
- `--calib-out <json>`: 把 (eval_year, role, our_ic, v3_ic, ratio, gate, pass) 三元组追加落盘, 供 IS→OOS 映射校准。
- `--top-k N`: 按 val_ic 取前 N seed (诊断单 seed vs 集成)。
- **scaler 一致性**: 优先用 checkpoint 训练时存储的 scaler (而非重拟合), 避免训练/推理口径漂移 (实测 v1 ckpt-vs-refit max|Δ|=0, scaler 非 bug 来源)。

> **注 (集成口径偏差)**: 当前 `_infer` 对各 seed 的 **raw μ_y 直接平均** (非 SPEC §4.3.B 声明的"各 seed 截面 zscore 后平均"), 集成被输出幅度最大的 seed 主导, 非真等权 rank 集成。待修 (§12 待办)。

### 11.2 IS→OOS 阈值模型 (用户 2026-06-21 框架)

- 经验比例: 样本外 OOS IC ≈ 样本内 IS IC × (0.5 ~ 0.66); 合成 IC 比单 seed 高 15~20%。
- 反推: 目标 OOS 16% → 样本内合成需 ~24-32% → **单模型样本内 IC 需 ~20-25%** 才投射达标。
- 用途: 用样本内 (随机 5 seed 均值) 快速决策 continue / stop, **减少样本内训练次数**。
- ★ **实测校准 (§12)**: 本模型 regime 下该比例**不直接成立** — 单 seed 训练集 IC 仅 ~4% (欠拟合), 验证/训练年 IC≈0, 但部署 2018 有 9-11%。"样本内"参照应取**集成训练 IC**, 且需多年样本定标; 公式参数待积累 (val_ic, 部署IC) 配对后重估。

### 11.3 可复现 15 计划 + 随机 5 评价协议 (用户 2026-06-21)

- 基础计划: 3 数据集 × 5 seed = **15 个可复现训练计划** (seed 值固定)。
- 评价: 每次试验从 15 中**随机抽 5** 算 mean(IC), 随机项避免参数优化过拟合到特定 seed; 基础计划可复现, 仅评价过程加随机。
- 状态: 协议已确立, 待 daily 探针锁定 config 后在全量 3 频上执行。

---

## 12 关键发现与经验 (research 探索沉淀)

### 12.1 模型本质: 欠拟合 + regime 依赖 (最重要)

v1 (任意 seed 或集成) 完整 IS/OOS 剖面 (统一 eval 口径):

| 评估年 | 角色 | v1 单seed(top) | v1 6seed集成 |
|--------|------|---------------|-------------|
| 2016 | 训练 IS | -1.22% | -2.57% |
| 2017 | 验证 | 0.41% | -0.52% |
| 2018 | 部署 OOS | 9.30% | **11.04%** |

- 模型在**自己的训练数据上 IC ≈ 0 甚至为负** → **欠拟合** (非过拟合), 连训练集都拟合不好。
- 只在 2018 (趋势性熊市, 高可预测 regime) 有信号; 2016/2017 震荡市抓不到。
- v3 稳定 23% → 是**强得多的模型**。要超越 v3 需根本更强模型 (容量/特征/训练) + 全量合成, **非仅损失调整**。

### 12.2 集成是信号驱动, 单 seed 评估无意义

- 单 seed 部署 IC 噪声/负 (v4a seed0 = -0.83%, v1 单 seed top = 9.30%), 6 seed 集成才稳出 11%。
- 增益远超用户经验的 15-20% (从单 seed ~0% 到集成 11%)。
- **决策口径**: 必须看**集成**部署 IC, 不能用单 seed 判断 config 优劣。

### 12.3 ★ 损失对齐提升训练 val_ic 却损害部署 (重大反转, 2026-06-21)

- **诊断 (华源研报挖掘)**: 0.1.0 NLL 拟合**原始收益 level** 与 RankIC 排序口径错配 → 处方 soft-RankIC + decorr + 轻 NLL (借鉴同族 [[xlstm_factorvae_multifreq]] 确定性聚合器 + 用户 2026-06-20 裁决)。
- **实测反转**: v4a (损失对齐 D64) 训练 val_ic 0.045→0.0675↑, 但 **2018 部署集成 IC 从 v1 的 +11.04% 崩到 -0.69%** (单 seed v1 +9.30% vs v4a -0.83%, 非 seed 数差异)。
- **机理**: `decorr` 显式移除 score 对市值/流动性/动量等**暴露**的相关性。v1 的 2018 部署 11% 很可能正是这些**暴露驱动的"脏" IC** (2018 趋势熊市奖励特定暴露, 见 §12.1 regime 依赖, 且 v1 在 2016/2017 ≈0 = 单年 fluke)。v4a (decorr) 移除暴露后部署近零, 说明**去相关模型本身还太弱**, 而非 decorr 错误。
- **★ 用户裁决修正 (2026-06-21)**: **`DECORR=1` 是锁定硬约束, 不允许消解** (§3.3) — 内部权重低相关性是华源 v3 的核心成功因素, v3 的 23% 是**去相关纯 alpha** (鲁棒跨年), 而非 v1 式暴露驱动单年高 IC。**目标不是超越 v1 的 11%, 而是匹配 v3 的去相关 23%**。因此: (a) 放弃"移除 decorr"方向; (b) v1 的 11% 不作正向标杆 (是脏 IC); (c) 增强去相关模型靠**容量/特征/多频合成/多年**, 而非关 decorr。
- **核心教训**: **val_ic 是极差的部署代理**, 判断 config 必须看**集成 + 多年**部署 IC (单年 2018 误导)。**不可用部署 IC 高低反推该不该 decorr** — decorr 是结构性正确选择 (对齐 v3), 即使短期单年 IC 下降。

### 12.4 val_ic 可靠性

- v1 历史 checkpoint 存储的 best_val_ic (0.09-0.16) **无法用当前 eval 复现** (单 seed 2017 实测仅 0.41%) → 旧训练代码/数据漂移残留, 跨版本不可比。
- 当前 v4a/v5 用**同一套代码 + 同一份数据**训练与评估, val_ic 与 eval 自洽 (差异 = 早停在 75 采样日上的选择偏差, 合理)。
- scaler 已排除为 bug 来源 (ckpt vs refit Δ=0)。
- **教训**: 跨会话/跨版本的 val_ic 数值不可直接比较; 判断进步以**统一 eval 口径**为准。

### 12.5 单年评估误导, 需多年验证

- 模型 regime 依赖, 单年 (2018) IC 不能代表稳定能力。
- 用户 "逐年训练 + 逐年合成对比 v3" 正是为多年稳健性; 需逐年 walk-forward checkpoint, 每年模型评估其部署年。

### 12.6 华源研报挖掘 backlog (按 IC 增益/成本排序)

| rank | 改动 | 状态 | GPU | 出处 |
|------|------|------|-----|------|
| 1 | soft-RankIC + (可选 NLL 截面标准化) | ✅ 已落地 (GAMMA_IC) | 重训 | 系列96/91 + xLSTM |
| 2 | decorr 暴露去相关 | ✅ 已落地 (DELTA_DECORR) | 重训 | 系列91/96 + xLSTM |
| 3 | 月度 stride 去重叠标签采样 | ◻ 已加 env (TRAIN_STRIDE), 待消融 | 重训 | 系列104 (daily→monthly 超额 10→27%) |
| 5 | NLL/KL 降权到 0.1 | ✅ 已落地 (W_NLL) | 重训 | xLSTM 配比 |
| 4 | 确定性 FactorVAE 消融 (去 KL/采样) | ◻ 待做 | 重训 | xLSTM 确定性聚合器 |
| 6 | Stage-2 LightGBM 非线性合成 | ◻ 待做 | **无 GPU** | 系列101/104 (单频14%→综合16%) |
| 7 | K_LATENT 8→{16,24,32} 扩容 | ◻ 已加 env (K_LATENT), 待扫 | 重训 | 系列91 倒U顶点 16~64 |
| 8 | 部分 seed 用 IFGSM 对抗训练 | ◻ 待做 | 重训 | 系列98 (RankIC 12.13→13.18%) |
| 9 | Weekly 非重叠 5 日块堆叠 (覆盖 150 日) | ◻ 改 SPEC §5.1.B, **需 ASK** | 重训 | 系列96 |
| 10 | 新增 lfq 基本面第四路 + 月度采样 | ◻ 改 SPEC §5, **需 ASK** | 重训 | 系列104 |
| 11 | 消融周期性冷启动 R_COLD / rho 热启动 | ◻ 待做 | 重训 | xLSTM 硬加载对照 |
| 12 | 分组单调性纳入 walk-forward 验证指标 | ◻ 待做 | **无 GPU** | 系列101 + 可观测性 |

### 12.7 损失数值稳定性规律 (2026-06-21)

隔离实验意外发现: 训练稳定性依赖损失需有"幅度约束器" — **强 NLL (`W_NLL=1`) 或 decorr 二者至少其一**, 否则 score 幅度无界 → NLL 爆炸 → ep2 起权重 NaN (loss/val_ic 全 0/nan, 空转)。

| 配置 (GAMMA/DECORR/W_NLL) | 稳定 | 说明 |
|---|---|---|
| 0 / 0 / 1.0 (v1 原始) | ✅ | 强 NLL 约束 |
| 1 / 1 / 0.1 (v4a/v5) | ✅ | decorr 约束 |
| 1 / 0 / 1.0 (v7a) | ✅ | 强 NLL 约束 |
| 0 / 1 / 1.0 (v7b) | ❌ NaN | decorr+强NLL 组合不稳 |
| 1 / 0 / 0.1 (v7c) | ❌ NaN | 弱NLL+无decorr → 无约束 |

> **工程待办**: 训练循环加 NaN 恢复保护 (检测 NaN 权重 → 回滚到上个 best_state 或重 init), v7b/v7c 各空转 ~50 epoch。`GRAD_CLIP=3` 的 `clip_grad_value` 对 NaN 梯度无效 (NaN clip 仍 NaN)。
> **教训**: 调损失配比时, 不可同时移除强 NLL 和 decorr; soft-RankIC 不提供幅度约束。

---

## 13 研究结论与归档 (2026-06-22)

> **结论: 归档**。v1→v11 充分迭代后, Mamba 逐股时序编码 + 截面 FactorVAE 合成的架构**未能交出达到 v3 水准 (去相关纯 alpha 年度 IC ~23%) 的截面打分模型**。GPU 资源回收, 项目归档。探索过程/方法论/教训完整保留 (§10-§12) 供后续研究复用。

### 13.1 最终战绩

| 配置 | 单 seed val_ic | 集成部署 IC (2018) | vs v3 (23.12%) |
|------|---------------|-------------------|---------------|
| v1 (D64, 原始 NLL) | ~0.10 | 11.04% (6seed, **暴露驱动脏IC**) | 47.7% |
| v9 (D64, K正交+轻NLL) | ~0.03 | 3.80% (5seed, 去相关) | 16.4% |
| v11 (D128, K正交+强NLL) | ~0.03 | 未完成 (归档时 daily 2/3 seed) | — |

- 去相关后的"干净" alpha 仅 ~4% (远低于 70% 门槛 16.19%); 不去相关的 11% 是暴露驱动单年 fluke, 非目标。
- 全量 3 频 Stage-2 合成 (~2.5x) 即便理想叠加也仅 ~10%, 难破门槛。

### 13.2 未达标的结构性根因

1. **单模型欠拟合** (§12.1): 单 seed 连训练集 IC 都 ~4%, 模型抽取截面信号的能力弱; 集成是主要信号来源但天花板有限。
2. **逐股编码缺截面关系建模** (核心短板): Mamba 编码器**逐股独立**, 不建模股票间截面关系; 而 v3 (东方/华源体系) 的强项正是 **ASTGNN/时空图** 类**截面关系建模** + 去相关纯 alpha。本架构结构上缺这一层。
3. **损失旋钮的两难** (§12.3, W_NLL): 强 NLL 稳定但压死 IC; 轻 NLL 抬 val_ic 但 (无 K正交时) 部署崩。即便 K正交锁定, 单模型上限仍不足。
4. **val_ic 不可靠** (§12.4): 训练指标与部署严重脱节, 增加了迭代判断成本。

### 13.3 若后续重启的建议方向

- **补截面关系层** (最高优先): 编码后加**截面注意力 / 图网络 (ASTGNN)** 建模股票间关系 —— 这是逼近 v3 的结构性突破, 配合本项目已实现的**梯度检查点** (`CKPT_CHUNK`, 解锁 all-stock × 大模型显存) 才跑得起。
- **复用本项目资产**: bf16 AMP + 梯度检查点 (factor.py 已实现, env 门控) + K正交损失 + 多年 IS/OOS 校准脚本 (`eval_annual_ic.py --eval-years/--calib-out`) + 随机5-of-N 评价协议 —— 这些工具可直接迁移到新架构。
- **W_NLL 甜区**: 若复用本损失, W_NLL≈0.1-0.3 (xLSTM 口径), 非 1.0。
- **算力现实**: D128 全股 seq250 单 4090 算力饱和 ~235s/epoch (bf16 已是不损质量的唯一提速), 3频×多seed 需多机并行, 单卡不现实。

---

## 历史经验

经验前视检索 (2026-06-19): 扫描 `.data/experience/` 共 0 条因子级经验匹配. 原因: 经验池尚未积累 Mamba/FactorVAE/变分因子模型相关经验.

同族因子经验 (间接):
- [[rnn_multifreq_factor]]: GRU 框架 2023 后 IC 衰减 (17.05% → 6.55%), Mamba 选择性记忆可能缓解
- [[abcm_alpha_beta_comining]]: 标签中性化是致命错误 (r3 IC=5.48%), 本因子继承"原始收益率, 不中性化"原则; agent 擅改 HISTORY_WINDOW 是违规事件, 本因子遵守"数据问题不得绕道改策略参数"铁律
- [[xlstm_factorvae_multifreq]]: 同族最同构 (xLSTM+FactorVAE 多频)。其达到 IC 量级的版本实为**确定性聚合器** + RankIC/decorr 判别损失 (NLL 权重仅 0.1), 非真生成式 VAE。用户 2026-06-20 强制裁决 "RankIC/decorr 必须进梯度", 本因子 0.2.0 据此对齐 (§4.2.C)。

本因子自身经验 (2026-06-21, 详见 §10/§11/§12):
- **欠拟合 + regime 依赖** (§12.1): 模型在训练年 IC≈0, 只在 2018 高可预测 regime 有 11%; 超越 v3 (稳定 23%) 需根本更强模型 + 全量合成, 非仅损失调整。
- **集成是信号驱动** (§12.2): 单 seed 部署噪声/负, 必须看集成。
- **损失口径错配** (§12.3): NLL 拟合收益 level vs RankIC 排序错配是单模型主因; soft-RankIC 对齐后训练 val_ic 提升。
- **val_ic 跨版本不可比** (§12.4): 旧 checkpoint 存储值无法复现; 判断进步以统一 eval 口径为准。
- **β_kl warmup 有害** (§10.2): v2 实测回退。**长序列有利** (SEQ250>>SEQ60)。
