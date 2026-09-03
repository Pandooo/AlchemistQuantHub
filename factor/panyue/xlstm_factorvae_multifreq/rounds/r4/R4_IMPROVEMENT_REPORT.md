# R4 改进报告 — xLSTM-FactorVAE 多频率因子

> **触发**: ABCM 原作者真实生产代码 (`tmp/abcm/ABCM_{DAY,WEEK,Minute,BASIC,Level2}`) 与"基于华源/东方研报的复现" (`factor/panyue/abcm_alpha_beta_comining`) 对比, 发现 **xLSTM 当初借鉴的"ABCM 研报口径"与原作者真实代码在架构/参数/特征/损失/训练五个层面系统性偏离**。本项目 xLSTM 的"整体架构 + 公共参数"正是从该研报口径继承而来, 因此需要 r4 把这部分重新对齐到原作者真实代码。
>
> **本报告性质 (硬边界)**: **只新建 `rounds/r4/` 文件夹 + 报告, 不修改任何代码 / config_override / SPEC**。所有触碰用户锁定裁决的架构级改动一律降级为 **Decision Checkpoint (需你裁决)**, 报告只给推荐, 不自行落地。
>
> **核实力度**: 本报告事实来自 ① agent 亲读 `tmp/abcm/ABCM_DAY|WEEK|Minute` 原作者代码 (逐行号) + `abcm_alpha_beta_comining/exploration/factor.py` 复现损失; ② 5-agent workflow 交叉核验 + 对 r4 设计骨架的对抗性审查。下文每条原作者结论都可追到 `文件:行号`。

---

## 0. 我对此前口径的更正 (诚实优先)

写本报告前我做了第一手核实, 更正三处 (其中一处是更正我自己中途的判断):

| # | 此前说法 | 核实结论 | 证据 |
|---|---|---|---|
| 1 | (我中途) "原作者早停是 RankIC, 对比报告写错了" | **我错了**。原作者早停 loss = `-R²`(验证分支); `eval_loss_type=RANK_CORR` 仅用于 IC 跟踪绘图, 不是早停判据。对比报告"盯 R²"**正确** | `ABCM_DAY/train_abcm_daily.py:904-912` `total_loss = -r_square` |
| 2 | (骨架) 公共参数对齐 "MAD 7→7.5" | **捏造, 撤销**。原作者 MAD 系数代码不可见(走预算 pickle `normalization_stats_*.pkl`); 不采用 7.5 | `func_985.py` 加载 pickle, 无显式 K |
| 2b | (我中途) "训练窗是月度滚动 20/3/1 月, 非 9 年" | **我又错了, 再更正**。月度 20/3/1 是**未被调用**的 `prepare_time_periods()` 默认值; 真实滚动在 `train_single_period:1986` = `start_date + 9 年` → **9 年训 + 1 年验(去尾12天)+ 1 年测, 滚动1年 + 上期热启**。对比报告的"9 年"是对的 | `train_abcm_daily.py:1986-1995, 2052` |
| 3 | (对比报告) 原作者标签 "rank_cdf 超额 zscore" | **部分修正**。原作者标签是**原始收益率**, 在 loss 内做 **batch 内截面 zscore**, 无 rank_cdf、无超额(中性化) | `train_data_prepare.py` raw returns; `train_abcm_daily.py:795-801` batch zscore |

---

## 1. 已核实: 原作者 ABCM 真相 × xLSTM 当前 × 研报复现 (三方对照)

> 说明: 原作者 5 变体中, **只有 DAY / WEEK / Minute 是纯量价**, 本地可复现, 是 r4 的对标对象 (BASIC 需华源专属基本面、Level2 需 L2 数据, 本地无法复现, 不进 r4)。

| 维度 | 原作者真实代码 (DAY/WEEK/Minute, 已核实行号) | xLSTM 当前 (r3f) | 研报复现 ABCM (A 侧) | r4 取向 |
|---|---|---|---|---|
| **打分头** | **16 alpha** (`num_alpha_factors=16`), 最终 `alpha_factors.mean(dim=1)` | **1 个标量 score** + 1 variance | K=1 alpha | **CP-1** 拟改 16 alpha |
| **风险头** | **16 risk** (`num_risk_factors=16`), 无图结构 | variance head (1 维, 喂 Stage-2) | ASTGNN 非对称图 (M=12/8) | **CP-1** 拟改 16 risk |
| **重构** | `[alpha_mean, 16 risk]` 经最小二乘重构 20 日收益 (R² 项) | 无 | `[alpha, risk]` 重构 | **CP-2** 取决于标签裁决 |
| **主干** | ResNet1D + **双向 GRU** (hidden 64, 2 层) | **xLSTM** (mLSTM×3+sLSTM×1) | 单向 GRU + ASTGNN | **沿用 xLSTM (约束3)** |
| **learning_rate** | **1e-4** | 1e-3 | 1e-3 | **对齐 → 1e-4 ✓** |
| **梯度裁剪** | `clip_grad_norm_(max_norm=15)` | `clip_grad_norm_(3)` | `clip_grad_value_(3)` | **对齐 → norm 15 ✓** |
| **正交项** | `0.5 × mean(corr²)`, 全 32 因子, **含对角** | Stage-1 关(=0), Stage-2 K潜因子正交=1.0 | λ=1.0, off-diag | **CP-3** Stage-1 是否解锁 |
| **R² 项** | `Σ\|y−ŷ\| / Σ\|y\|` (L1 比, uncentered) | 无 | centered 平方比 | **CP-2** |
| **换手项** | `lambda_to = 0` (关闭) | 无 | λ=0.01 (开) | r4 关闭(随原作者) |
| **早停** | **−R²** (验证) | **val_rankic** (锁定) | val alpha RankIC | **保留 RankIC (锁定)** |
| **滚动** | 增量热启动 (`..._Incre`) | 年度热启动 (已是增量精神) | 年度冷启动 | **沿用 (已对齐)** |
| **训练窗** | 月度滚动 (20/3/1 月, 未定论) | 10 年训 + 1 年验 | 10 年冷启 | **保持 10y (不捏造)** |
| **归一化** | MAD 截尾(K 不可见) + zscore, 统计量 2005–2016 | MAD±7 + zscore, 统计量 ≤2016-12-31 | MAD±7, ≤2016 | **保持 MAD7 + 锚定确认** |
| **seed** | 5 | 5 (已对齐) | 3 | 5 (已对齐) |
| **batch** | 1 (逐日截面) | 1 (锁定) | 1 | 1 (锁定) |
| **epochs/patience** | 200 / 20 | 200 / 20 (已对齐) | 200 / 20 | 不变 |
| **标签** | 原始收益(`_Real_`) + loss 内 batch zscore, horizon 短10/长20 | **binary `1[fwd_ret20>0]`** (锁定) + 无中性化无zscore | 原始收益(无中性化) | **CP-2** 范式裁决 |
| **daily 特征** | **6 维** (5 复权价÷末日close + 换手) | 18 维 (含自造衍生) | D1=13 维 | **CP-4 / 版本B** |
| **weekly 特征** | **6 维**, lookback 150 → 30 块×5 日 | 18 维, 同 30×5 | — | **版本B (本地可建)** |
| **intraday 特征** | **6 维 × 240 步** (30天×8根半小时K) | 22 维聚合日频标量 | — | **CP-5 数据依赖** |

---

## 2. r4 设计总览

### 2.1 一句话定义

> **r4 = 把原作者真实 ABCM 的"宏观架构 (16 alpha+16 risk 分解 + joint-loss 结构) + 公共参数 (lr/clip)"移植到 xLSTM, 但 ① 编码器骨架仍用 xLSTM (约束3); ② 用户锁定项 (RankIC / batch=1 / binary 标签 / Stage-2 K 潜因子正交) 全部保留; ③ 特征工程出两版本 (当前 18/18/22 备选 + 原作者 6 维纯量价主用)。**

### 2.2 架构示意 (r4 推荐形态)

```
                       ┌──────────────── Stage-1 (每个数据集独立, ×3 ×5seed) ─────────────────┐
 原作者特征工程(版本B)    │                                                                     │
 daily 6维 ┐            │   X_m(i,T) ──► [沿用当前 xLSTM 编码器]                                 │
 weekly 6维├──► scaler ─┼─►  input_proj ─► mLSTM×3 + sLSTM×1 (d_model64,heads4,RMSNorm) ─► e_m   │
 intraday  ┘            │                              │                                        │
 (CP-5:22维 or 30minK)  │              ┌───────────────┼───────────────┐                        │
                        │       ┌──────▼─────┐   ┌──────▼─────┐                                  │
                        │       │ alpha_head │   │ risk_head  │   ← CP-1: 1→16 / 1→16            │
                        │       │  → 16 alpha│   │  → 16 risk │                                  │
                        │       └──────┬─────┘   └──────┬─────┘                                  │
                        │      alpha_mean=mean(16)   16 risk                                     │
                        │              │                │                                        │
                        │   损失(混合): w_bce·BCE(binary,锁) + w_rank·soft_RankIC(锁)            │
                        │            [+ R²重构(原作者) + 32因子正交(CP-3) + 换手0]  ← CP-2/CP-3   │
                        └──────────────┬──────────────────────────────────────────────────────┘
                                       │ 单模型 score = alpha_mean (截面 rank_pct)
                                       ▼
                       ┌──────────── Stage-2 FactorVAE (沿用, 锁定项不动) ──────────┐
                       │  消费 3×5 score/variance ─► K=4 潜因子 ─► 终端因子          │
                       │  delta_decorr=1.0 (K潜因子C_k截面正交, 新口径, 锁) 保留      │
                       │  stage2_loss_rankic_weight=1.0 (锁) 保留                    │
                       └────────────────────────────────────────────────────────────┘
                                       │
                                       ▼   F_i(T) = XLSTM_FVAE_COMBINED (终端 raw score)
```

### 2.3 四条用户约束 → r4 落点

| 约束 | r4 落点 | 状态 |
|---|---|---|
| **(1) 整体架构参考原作者** | 16 alpha + 16 risk 分解 (替代 K=1 score) + ABCM joint-loss 结构 (R²重构 + 正交) + 增量热启动 | 含 **CP-1/2/3** (架构级, 需裁决) |
| **(2) 公共参数对齐** | `lr 1e-3→1e-4` ✓ + `grad_clip norm 3→15` ✓ (无争议, 既定); MAD/训练窗 = 不捏造, 保持现状待口径 | **2 项既定 + 2 项待口径** |
| **(3) xLSTM 专属框架沿用** | 编码器 mLSTM×3+sLSTM×1 / d_model64 / n_heads4 / RMSNorm / block_pattern 全不变; 只换 head | **既定, 无争议** |
| **(4) 特征工程两版本** | 版本A=当前 18/18/22 不改(备选); 版本B=原作者 6 维纯量价 (daily/weekly 本地可建, intraday = **CP-5**) | **版本B 为 r4 主用** |

---

## 3. 整体架构 (参考原作者) — 含 Decision Checkpoints

### 3.1 [CP-1] 打分头 1 → 16 alpha, 新增 16 risk

**原作者 (已核实)**: `Stage1` 输出 `(all_factors, alpha_factors[N,16], risk_factors[N,16], risk_factors_prev)`; 最终 alpha = `alpha_factors.mean(dim=1)` (`train_abcm_daily.py:786`)。

**业务语义 (为什么这是 #1 改进点)**: 当前 xLSTM 让**单个标量**直接承担"预测未来收益"的全部表达力; 原作者用 **16 个 alpha 子因子取均值** —— 等价于"模型内部自带一个 16 路小集成", 表征容量与稳定性高一个量级。对比报告把 `K=1 vs 16 alpha` 列为最可能解释"IC 5.48% vs 研报 13.54%"的结构性元凶。

**对 xLSTM 的连锁影响 (必须同时决策)**:
- Stage-1 单模型输出仍是 1 个 score (= 16 alpha 的均值), 所以 **Stage-2 FactorVAE 的输入契约 (3×5 score + variance) 不变** —— 这点对 r4 友好。
- 但 **16 risk 子因子的训练信号来自哪里?** 原作者的 16 risk **只通过 R² 重构 + 正交惩罚获得梯度** (见 3.2)。若 r4 不引入 R² 重构 (CP-2 选保守), 则 16 risk 没有目标函数, 退化为死参数 —— **CP-1 与 CP-2 强耦合, 不能单独采纳 16+16 而不动损失**。
- variance head 的去留: 当前 variance 喂 Stage-2 逆方差加权。r4 可保留 variance head 与 16 risk 并存, 或令 variance = 16 alpha 的截面离散度。建议保留独立 variance head (Stage-2 锁定项依赖它)。
- **弱因子 cache schema 变更**: 当前 `3×5×64=960` 弱因子来自编码器最后一层 `e_m`。改 16 alpha 后, 弱因子定义不变 (仍取 `e_m` 64 维), 但 SPEC §4.1.1 的导出逻辑需确认 head 改动不影响 `e_m` 维度 (不影响, `e_m` 是 encoder 输出, head 在其后)。

**裁决项**: (a) 采纳 16 alpha + 16 risk [推荐, 对齐原作者 + #1 改进候选]; (b) 保持当前 K=1 score; (c) 折中 (如 8+8)。**推荐 (a)**, 但须连同 CP-2 一起拍板。

### 3.2 [CP-2] 损失家族: ABCM joint loss vs 保留 binary BCE (标签范式)

这是 r4 **最高优先级、也最棘手**的决策, 因为它直接撞用户 2026-06-20 的 binary 标签强制裁决。

**原作者真实 joint loss (已核实, `train_abcm_daily.py:786-875`)**:
```
L = L_mse + L_r2 + L_orth + L_to
  L_mse  = MSE(alpha_mean, 短horizon收益_batchZscore)          # 连续回归
  L_r2   = Σ|y−ŷ| / Σ|y|,  ŷ = [1,alpha_mean,16risk]·β        # L1比, uncentered, 连续回归
  L_orth = 0.5 · mean(corr²)  over 32因子, 含对角
  L_to   = 0 (关闭)
  早停   = −R²(验证)
```

**xLSTM 锁定地基 (不可静默推翻)**:
- `loss_rankic_weight = 1.0` —— **soft-RankIC 必须进梯度** (2026-06-20 强制裁决, r1 因 rankic=0 整轮废弃; memory `decorr/RankIC是对齐v3的硬约束`)。
- `loss_bce_weight = 1.0` + `loss_mse_weight = 0.0` —— 标签是 **binary `1[fwd_ret20>0]`**, 分类不用 MSE (2026-06-20)。
- 早停 = `val_rankic` (与上同源)。

**冲突本质**: 原作者整套 joint loss 建立在**连续收益回归**上 (MSE + R²); xLSTM 锁定在**二分类**上 (BCE) 且强制 RankIC。**忠实"参考原作者"会要求切回归标签 + 砍 RankIC, 而这两条恰是 xLSTM 最强的锁。** 不能 agent 自决。

**三个可选范式**:

| 选项 | 损失构成 | 标签 | 锁定影响 | 评价 |
|---|---|---|---|---|
| **(a) 混合保守** ⭐推荐 | `1.0·BCE(binary) + 1.0·soft_RankIC` (主, 锁定) **+ 辅助 R²重构(用连续 fwd_ret20 当重构靶, 不是预测靶) + 32因子正交** | 主预测仍 binary; R² 的 fwd_ret20 仅作 risk 头重构辅助 | RankIC/BCE/binary 全保留; R² 是"辅助重构项"非"重新打标签" | 保留所有锁 + 借到原作者的 risk 分解结构; 16 risk 通过 R² 辅助获得训练信号 |
| **(b) 全盘原作者** | `MSE + R² + 0.5·正交 + 0·换手` (无 BCE 无 RankIC) | 切回原作者连续收益回归 | **需用户显式解锁 binary 裁决 + RankIC 裁决** | 最忠实原作者, 但推翻两条最强锁, 风险高 |
| **(c) 双轨实验** | r4-a 跑 (a), r4-b 跑 (b), 同口径对比 | 两套 | 需用户批准 (b) 解锁 | 最严谨但最贵 |

**推荐 (a)**: 它能同时满足"整体架构参考原作者"(拿到 16+16 分解 + R² 重构 + 正交结构) 和"不破锁"(binary BCE + RankIC 原样保留)。其中 R² 重构使用的 `fwd_ret20` 是项目本就为回测计算的连续收益, 作为 risk 头的**重构辅助靶**而非"模型预测的标签", 与 binary 预测标签正交 —— 但这一点仍**贴着 binary 锁的边界, 需你确认认可**。若你倾向最大化对齐原作者 / 优先冲 IC, 则选 (b) 并显式解锁。

> ✅ **最终落地 (2026-06-22 用户裁决) — 实为 (b)+RankIC, 非推荐的 (a)**: `factor_r4.joint_loss_r4` = `L_mse(alpha_mean→短10 zscore) + L_r2([1,alpha_mean,16risk]→长20) + L_orth(32因子 0.5·mean corr²) + L_rankic(alpha_mean→长20)`。即用户**解锁 binary→连续标签 + 解锁 Stage-1 正交 (见 CP-3) + 保留 RankIC**, 去掉 BCE。本报告原推荐 (a) 未被采纳, 此处更正存档。
>
> 📖 **文献溯源补注 (2026-06-23, 回原文核验 horizon 依据)** — 完整论证见经验 `.data/experience/auto-factor-replicate/panyue/entries/abcm_alpha_beta_horizon_provenance.md`:
> - **alpha/beta 分解依据扎实** (ABCM P7 三分解 + 双损失 + 网络结构不对称 + 实证 R²>Barra/risk 干净), 有业务意义。
> - **但"短10/长20 双 horizon"原文依据极弱**: ABCM 仅一句 "y1/y2 不同频率标签" (P7), 无天数、无长短指派、无经济论证、无消融。本报告上文 §1 表(行"标签")写的"horizon 短10/长20"实为 ABCM **评测口径** (RankIC T+1~T+11 / R² T+1~T+21) 被读作训练 horizon —— 严格说原作者**训练标签 y1/y2 的具体天数不可见**。ABCM 的"中短期/长周期"指**两个数据集 (日频/月频), 都生成 risk**, 与 alpha 无关。
> - **结论**: r4 的双 horizon 是**平台口径对齐工程选择** (对齐 20 日交付 + v3 RankIC gate + "alpha 快衰减→短 / risk 高持续→长"的事后合理化), 非原文 horizon 设计。要论证增量需自做"单 vs 双 horizon"消融 (原文缺此实证)。

### 3.3 [CP-3] Stage-1 正交惩罚: 是否解锁 `decorr_weight`

**现状 (锁定)**: `loss_decorr_weight = 0.0` + `decorr_mode = disabled_no_stage1_latent_factors` —— 2026-06-21 用户纠偏, **理由是"Stage-1 只有标量 score/variance, 没有 K 潜因子, 不承载正交"**。

**r4 带来的前提变更**: 若采纳 CP-1 (16 alpha + 16 risk), 则 Stage-1 **现在确实有 32 个因子了**, 2026-06-21 裁决的前提 ("只有标量") 不再成立, 原作者的 `0.5×mean(corr²)` 正交惩罚变得可适用且有意义 (让 16 alpha + 16 risk 彼此低相关, 提升因子多样性)。

**但**: "前提变了所以我重开正交" 这个判断**本身就是用户裁决标的**, agent 不能代替用户推翻自己的纠偏。

**裁决项**: (a) 维持 Stage-1 `decorr=0`, 正交只在 Stage-2 K 潜因子做 [守 2026-06-21 字面]; (b) 因 Stage-1 变为 32 因子, 用户重新裁决开启 Stage-1 `0.5×mean(corr²)` 正交 [需你确认这是有意、有依据地更新前提]。**推荐 (b) 但必须你显式拍板** —— 因为不开正交, CP-1 的 16 risk 就缺一个关键约束。

### 3.4 增量热启动 (已对齐, 不变)

原作者版本串 `..._Incre` = 增量热启动 (每滚动期 `load_state_dict` 上期权重)。xLSTM 当前 `train_schedule = annual_warm_start` 已是同精神 (本年从"同数据同 seed 上一年 checkpoint"续训, `train_xlstm_factorvae.py:954-970`)。**r4 不变。** (注: 原作者是**月度**滚动, xLSTM 是**年度**滚动, 粒度不同但精神一致; 是否细化到月度滚动不在本轮范围, 记为后续观察。)

### 3.5 Stage-2 FactorVAE: 沿用 + 锁定项显式保留

r4 **保留** xLSTM 的两阶段身份 (原作者无合成层, 但 xLSTM 项目核心就是多频率合成)。Stage-2 全部锁定项原样不动:
- `delta_decorr = 1.0` —— **K 潜因子贡献项 `C_k = beta_k·z_k` 的截面 off-diagonal 正交** (2026-06-21 新口径, 不是 score 对输入去相关)。
- `stage2_loss_rankic_weight = 1.0`、`precision_weighting = true`、`K_syn = 4`、`beta_kl = 0.01`。
- 因 CP-1 不改变 Stage-1 单模型对外仍输出 1 个 score + 1 variance, **Stage-2 输入契约 (3×5) 不变**, 无需改 Stage-2 代码。

---

## 4. 公共参数对齐 (约束 2)

| 参数 | xLSTM 当前 | 原作者真实值 (已核实) | r4 | 性质 |
|---|---|---|---|---|
| `learning_rate` | 1e-3 | **1e-4** (`:156`) | **1e-4** | ✅ 既定 (无争议, 对齐) |
| 梯度裁剪 | `clip_grad_norm_(3)` | `clip_grad_norm_(max_norm=15)` (`:210`) | **norm 15** | ✅ 既定 (方式已同为 norm, 仅改值) |
| `n_seeds` | 5 | 5 | 5 | ✅ 已对齐 |
| `batch_size_dates` | 1 (锁) | 1 | 1 | ✅ 锁定 |
| `max_epochs` / `patience` | 200 / 20 | 200 / 20 | 200 / 20 | ✅ 已对齐 |
| MAD 系数 | 7 | **代码不可见** (走预算 pickle) | **保持 7** (不捏造 7.5) | ⚠️ 待口径 |
| 训练窗 | 10 年 | **月度滚动 20/3/1 月 (未定论)** | **保持 10 年** (不捏造 9 年) | ⚠️ 待口径/待核实 |
| 归一化锚定 | ≤ 2016-12-31 | 2005–2016 全局固定 | **保持 ≤2016, 确认起点是否含 2005 前** | ⚠️ 待数据核实 (见 §6 风险) |
| 早停指标 | val_rankic (锁) | −R² | **保持 val_rankic** | 🔒 锁定 (不随原作者) |

> **纪律说明**: MAD 7.5 / 训练窗 9 年是我此前骨架的捏造值, 已撤销。这两项若你要动, 请给口径 (CP 见 §8)。早停指标虽与原作者不同, 但 RankIC 早停是 xLSTM 锁定项, **不切回 R²**。

---

## 5. xLSTM 专属框架 (约束 3, 沿用当前, 无争议)

完全不动 (`exploration/factor.py:296-347`):

| 组件 | 值 | r4 |
|---|---|---|
| 编码器 | `XLSTMEncoder`: input_proj → mLSTM×3 + sLSTM×1 → 取最后一步 + RMSNorm | **不变** |
| `d_model` / `n_heads` | 64 / 4 | **不变** |
| `block_pattern` | `m,m,m,s` | **不变** (r3d 候选 `m,s,m,s` 仍可作 quick gate 调参旋钮) |
| `dropout` / `proj_factor` | 0.1 / 2 | **不变** |

**唯一改动**: 编码器输出 `e_m` 之后的 **head** 由 `(score_head: 64→1, var_head: 64→1)` 改为 `(alpha_head: 64→16, risk_head: 64→16, var_head: 64→1)`。head 替换属于"整体架构 (约束1)"范畴, **不触碰编码器单元本身**, 与"沿用 xLSTM 框架"边界清晰、不冲突。

---

## 6. 特征工程两版本 (约束 4, r4 核心可交付物)

### 6.1 版本 A — 当前方案 (备选, 一字不改)

保留 `exploration/factor.py` + `feature_schema.json` 现有的 **daily 18 / weekly 18 / intraday 22** (含自造衍生因子 ret5/10/20、vol20、trend EMA、amihud、csz、range_20 等)。作为 r4 的对照基线, 用于消融"特征工程"这一单一变量。

### 6.2 版本 B — 原作者纯量价方案 (r4 主用)

**核心理念 (原作者已核实)**: 不喂任何人工衍生因子, 只给**最干净的 6 维原始量价序列**, 让网络 (risk head) 自己学风险结构。

| 数据集 | 原作者方案 (已核实行号) | r4 版本 B 实现 (本地可建性) |
|---|---|---|
| **daily** | 6 维 = `[open,high,low,close,avgprice] ÷ 末日close` + `换手率`; seq=30 (`func_985.py:23,45`) | `[adj_open, adj_high, adj_low, adj_close, adj_vwap] ÷ 窗口末日 adj_close` + `turnover`; seq=30。**全部字段当前 matrix 已有, 零数据依赖** ✅ |
| **weekly** | 6 维同上; lookback `T=150` → 30 块×5 日 (`func985.py:27`, 架构 `weekly_steps=5`) | 同 6 维, 复用 xLSTM 现有 weekly 30 块×5 日机制, 仅把 18 维换成 6 维; lookback 150。**本地可建** ✅ |
| **intraday** | 6 维 × **240 步** (30 天 × 8 根半小时 K) (`train_data_prepare.py:20,85-89`) | **CP-5** —— 当前 xLSTM intraday 是 22 维**日频聚合标量**(非时序), 与原作者"半小时 K 序列"根本不同, 需新建 matrix |

**版本 B 关键差异 (对中间产物/因子的影响, 便于审计)**:
- **量纲处理改变**: 当前是"前复权 + MAD/zscore"; 版本 B 多一步"`÷ 窗口末日 adj_close`" (原作者口径), 把每个样本的价格序列变成"相对末日的比例", 再叠 MAD/zscore。审计含义: 版本 B 的因子值对"个股绝对价位"更不敏感, 截面可比性更强。
- **特征维度从 18→6**: 去掉所有人工衍生 (动量/波动/流动性/规模 csz)。审计含义: 若版本 B 的 IC 不降反升, 说明此前 18 维里的自造衍生因子是**噪声而非信号** —— 这正是对比报告的核心怀疑 ("A 的 13/18 维含 6 个自造衍生因子是研报没写、我方拍的")。
- **`csz`(规模) 去除的合规收益**: 版本 B 不含 `csz/market_cap`, 自动满足"daily/weekly 不含规模外推"的更严口径 (当前 A6 锚点允许规模特征, 版本 B 更干净)。

### 6.3 [CP-5] intraday: 守锁 22 维 vs 重建 30 分钟序列

| 选项 | 内容 | 数据依赖 | 锁定影响 |
|---|---|---|---|
| **(a) 守锁** ⭐推荐(r4-v1) | intraday 沿用现有 22 维 `mamba_fvae_intraday_*` | 无 (现成) | 守 2026-06-19"intraday 用临时 matrix"裁决 |
| **(b) 原作者方案** | 新建 `1min bar → 30 分钟 K → (240 步 × 6 维)` 时序 matrix | **重数据工程**: 原作者生成脚本缺失 (仅有使用端), 需从 `ricequant cn_cs_quote_1m` 重新聚合半小时 K 序列, 走 `/auto-data:matrix` | 改 intraday 数据源 = 需用户批准 |

**推荐**: r4-v1 先用 (a) 守锁, 把 daily/weekly 切到版本 B (零数据风险) 先验证主效应; intraday 版本 B (选项 b) 作为 r4-v2, 待你批准后走 auto-data 重建。

---

## 7. r4 必须保留的锁定约束 (清单, 任何落地都不得违反)

| # | 锁定项 | 来源 | r4 处置 |
|---|---|---|---|
| L1 | `loss_rankic_weight = 1.0` (soft-RankIC 进梯度) | 2026-06-20 强制裁决; r1 因此废弃 | **保留** (混合损失里照留) |
| L2 | `stage2_loss_rankic_weight = 1.0` | 2026-06-20 强制裁决 | **保留** |
| L3 | `delta_decorr = 1.0` (Stage-2 K 潜因子 C_k 截面正交, 新口径) | 2026-06-20 + 2026-06-21 纠偏 | **保留** |
| L4 | `batch_size_dates = 1` (逐日截面) | 2026-06-19 + 2026-06-21 (r3b 因 batch=2 停) | **保留** |
| L5 | 标签 binary `1[fwd_ret20>0]`, 无中性化无 zscore | 2026-06-20 | **保留**(除非 CP-2 选 (b) 显式解锁) |
| L6 | 早停 = `val_rankic` | 同 L1 | **保留** (不切 R²) |
| L7 | 回测 P13: T+1 close, 单边 0.0015 (往返 0.003) | 平台铁律 | **保留** |
| L8 | **r3f 远端完整训练继续推进不改变** | 2026-06-22 | r4 是**新参数组**, **不中断 r3f** (见 §9) |
| L9 | intraday `mamba_fvae_intraday_*` 临时 matrix | 2026-06-19 | 守 (CP-5 选 a); 改源需批准 |

---

## 8. Decision Checkpoints 汇总 (需你裁决, 不能 agent 自决)

| CP | 决策 | 选项 (⭐=推荐) | 不裁决的后果 |
|---|---|---|---|
| **CP-1** | Stage-1 打分头 1 → 16 alpha + 16 risk | ⭐(a) 采纳 / (b) 保持 K=1 / (c) 折中 | 影响 #1 IC 改进候选 + 弱因子/Stage-2 契约 |
| **CP-2** | 损失/标签范式 | ⭐(a) 混合保守 (binary BCE+RankIC 锁 + R²重构辅助) / (b) 全盘原作者回归 (需解锁 L5+L1) / (c) 双轨 | 决定 16 risk 是否有训练信号 + 是否破最强锁 |
| **CP-3** | Stage-1 是否解锁正交 `decorr` | (a) 守 decorr=0 / ⭐(b) 因 32 因子重开 `0.5×mean(corr²)` (需你确认更新 2026-06-21 前提) | 不开则 16 risk 缺关键约束 |
| **CP-4/B** | daily/weekly 切版本 B (6 维) | ⭐切版本 B (本地可建) + 版本 A 留作消融 | 这是约束 4 的主交付, 默认推进 |
| **CP-5** | intraday 数据源 | ⭐(a) 守 22 维 (r4-v1) / (b) 重建 30 分钟序列 (r4-v2, 需 auto-data) | 选 b 触发重数据工程 |
| **CP-6** | MAD 系数 / 训练窗 是否改 | 默认保持 (MAD 7, 10 年); 若改请给口径 | 不捏造 7.5 / 9 年 |

> **建议裁决顺序**: 先定 **CP-2 (标签范式)** —— 它决定 CP-1/CP-3 的可行性 (16 risk 必须靠 R² 重构活着, 正交才有对象)。CP-2 选 (a) 则 CP-1/CP-3 顺理成章; CP-2 选 (b) 则是一次大范式切换, 需同时解锁 L1/L5。

---

## 9. 数据依赖与风险

| 风险 | 说明 | 处置 |
|---|---|---|
| **intraday 重建 (CP-5b)** | 原作者 30 分钟 K 生成脚本缺失, 数据源标"中证全指", 与本地 `cn_cs_quote_1m` 接入点未显式关联; 需从 1min 重新聚合 (240步×6维) 时序 matrix | 仅在 CP-5 选 (b) 时触发, 走 `/auto-data:matrix` 全新管线 |
| **2005 数据覆盖** | 若归一化锚定改"2005–2016 全局", 需 daily matrix 回溯到 2005。**历史教训: abcm r1 曾因 vwap matrix 起点 2010 越界** | 改锚定前先核实 matrix 起点 (见 memory `数据问题不得绕道改策略参数`) |
| **weekly 150 lookback** | 版本 B weekly lookback 150 日, 需上游 matrix 覆盖足够回溯 (与当前一致, 低风险) | dry-load 核实 |
| **Stage-2 契约** | CP-1 采纳后单模型对外仍输出 1 score, Stage-2 (3×5) 契约不变 | 低风险, 但落地时需 smoke 确认 |
| **弱因子 cache** | `e_m` 64 维弱因子定义不受 head 改动影响 (`e_m` 在 head 之前) | 低风险 |

---

## 10. r4 与 r3f 并存 (L8)

- r3f 远端完整训练 (2026-06-22 锁定"继续推进不改变") **不受 r4 影响**。
- r4 是**独立新参数组** (新 `config_override`, 新 checkpoint 路径 `rounds/r4/`), 不复用 r3f 的远端进程、不杀 r3f 任务。
- r4 落地训练须等 r3f 完成或在空闲资源上另起 (遵守 memory `不要churn让实验跑完` + `并行计算要监控负载`)。

---

## 11. 拟定 r4 配置 (草案, 未激活 — 仅供裁决参考, 本轮不写 config_override.json)

### 11.1 r4-safe (只落无争议项, 不需任何裁决即可成立)

```jsonc
// 仅 §4 既定项, 不碰任何锁
{ "common_hyperparams": { "learning_rate": 1e-4 },
  "xlstm_hyperparams": { "grad_clip_norm": 15 } }   // 注: 当前 clip 值在 SPEC=3, 实现走 clip_grad_norm_
```

### 11.2 r4-full (CP-1/2(a)/3(b)/4B 全部批准后的目标形态)

```jsonc
{
  "schema_version": "xlstm_config_override.v1",
  "round": "r4",
  "purpose": "align to original-author real ABCM: 16 alpha+16 risk + joint-loss structure, xLSTM encoder kept, original-author 6-dim features",
  "review_status": "REPORT_ONLY_PENDING_USER_DECISION",     // ← 未激活
  "common_hyperparams": { "learning_rate": 1e-4 },           // §4 既定
  "xlstm_hyperparams": {                                     // 约束3: 编码器不变
    "block_pattern": ["m","m","m","s"], "d_model": 64, "n_heads": 4
  },
  "stage1_head": { "num_alpha_factors": 16, "num_risk_factors": 16 },  // CP-1
  "stage1_loss": {                                           // CP-2(a) 混合保守
    "loss_bce_weight": 1.0,            // L5 锁: binary 主目标
    "loss_rankic_weight": 1.0,         // L1 锁: 不可动
    "loss_mse_weight": 0.0,            // L5 锁
    "aux_r2_recon_weight": 1.0,        // CP-2: 原作者 R² 重构(辅助, 用连续 fwd_ret20)
    "loss_decorr_weight": 0.5,         // CP-3(b): 32因子 0.5*mean(corr^2) 含对角, 需你解锁
    "decorr_mode": "all_factors_32_offdiag_or_full",  // 待定义口径
    "turnover_weight": 0.0,            // 随原作者关闭
    "grad_clip_norm": 15,              // §4 既定
    "early_stop_metric": "val_rankic"  // L6 锁: 不切 R²
  },
  "stage2_factorvae": {                                      // §3.5 锁定项全留
    "delta_decorr": 1.0, "stage2_loss_rankic_weight": 1.0,
    "precision_weighting": true, "K_syn": 4
  },
  "feature_engineering": {                                   // 约束4: 版本B
    "version": "B_original_author_pure_pricevolume",
    "daily":  { "d_in": 6, "features": ["adj_open","adj_high","adj_low","adj_close","adj_vwap","turnover"], "price_norm": "div_last_adj_close", "seq_len": 30 },
    "weekly": { "d_in": 6, "lookback_days": 150, "block_days": 5, "price_norm": "div_last_adj_close" },
    "intraday": { "cp5_choice": "a_keep_22dim_or_b_rebuild_30min_240steps" }   // CP-5
  },
  "fallback_feature_engineering": { "version": "A_current_18_18_22", "note": "当前代码不改, 作消融基线" }
}
```

> 上述 `r4-full` **仅为裁决靶**, 不落 `config_override.json`、不进 SPEC。CP 全部确认后, 我才会: ① bump SPEC version + 在 §3 参数表标注每项改动来源; ② 写真正的 `config_override.json`; ③ 接线 `train_xlstm_factorvae.py` 的 head/loss/特征。

---

## 12. 落地顺序 (待裁决后, 本轮不执行)

```
你裁决 CP-2 → CP-1 → CP-3 → CP-4B/CP-5 → CP-6
   │
   ├─ 若 CP-2=(a) 混合保守 (推荐路径):
   │     1. 先改 SPEC: 新增 16+16 head / R²辅助 / 版本B特征, 标注来源, bump version
   │     2. construct: factor.py 加 16+16 head + 版本B特征构造, 静态校验 + dry-load + 5bar smoke
   │     3. r4-v1 (intraday 守锁 22 维) 先跑 daily/weekly 版本B, 与 r3f / 版本A 同口径对比
   │     4. quick gate 诊断 + 年度 v3 gate (与 remote_hy_scores_v3 对齐)
   │     5. 通过后再议 r4-v2 (intraday 版本B 重建)
   │
   └─ 若 CP-2=(b) 全盘原作者: 须先显式解锁 L1(RankIC)+L5(binary), 风险更高, 建议双轨 (c)
```

---

## 13. r4 定案 (2026-06-22 用户裁决) + 实现状态

### 13.1 用户裁决落定 (推翻部分旧锁, 已授权)

| CP | 决策 | 落定 |
|---|---|---|
| **大逻辑** | 高 alpha 来源 = ①多集×多seed×(α/risk)框架生成海量候选 + ②训练加低秩相关使候选互不相关各有收益; 特征仅极简载体 | r4 主线 = **对齐框架 + 低秩相关**, 特征非主战场 |
| **CP-1** | 打分头 → **16 alpha + 16 risk** (无 variance head) | ✅ 采纳 |
| **CP-2** | 损失 = **L_mse + L_r2 + L_orth + L_rankic** (ABCM joint loss 去换手 + 增 xLSTM RankIC); 标签切**连续 fwd_ret20** (binary BCE 退役) | ✅ 4 项; 标签**单 20 日** |
| **CP-3** | **解锁** Stage-1 正交 (全 32 因子 `0.5·mean(corr²)`, 对齐原作者 `compute_loss:844-848`) | ✅ 解锁 |
| **Stage-2** | 由其他 agent 改**树模型**消解; r4 不实现, 后续接入不影响 | r4 只做 Stage-1 |
| **CP-4B** | daily/weekly/intraday 均用**原作者 6 维纯量价**, 量纲对齐源码 | ✅ 版本B; 版本A 留备选 |
| **CP-5** | intraday 选 **(b) 重建 30 分钟 240 步序列** | ✅ 数据依赖 (见 13.4) |
| **CP-6** | MAD 保持 **7**; 训练窗精读源码 = **9 年** (`train_single_period:1986`) | ✅ 9 年 |
| **早停** | **val_rankic** (源码实测 -R², 但 r4 既加 L_rankic 则盯排序; 与 v3 gate 同口径) | ✅ val_rankic |
| **公共参数** | lr `1e-3→1e-4`, grad_clip `norm 3→15` | ✅ 对齐 |

### 13.2 SPEC Delta (相对 v0.1.1-draft, 本轮记录, 主 SPEC 版本 → `0.2.0-r4-draft`)

| SPEC 位置 | 旧 (binary 范式) | 新 (r4 ABCM 框架) | 来源 |
|---|---|---|---|
| §4.1 Stage-1 输出 | `score(标量)+variance` | `16 alpha + 16 risk`, `score=mean(16α)`, 无 variance | 原作者 :216-217,786 |
| §4.1 损失 | `bce+nll+rankic+mse` | `L_mse + L_r2 + L_orth + L_rankic` | 原作者 :790-875 + 用户 |
| §4.3 标签 | `1[fwd_ret20>0]` binary | 连续 `fwd_ret20 = adj_close[T+21]/adj_close[T+1]−1`, batch 内 zscore (MSE/R²) | 用户 2026-06-22 |
| §3 `loss_bce_weight` | 1.0 | **退役** (无 BCE) | 用户 |
| §3 `loss_decorr_weight` | 0.0 (锁) | **0.5**, 全 32 因子 `mean(corr²)` (解锁) | 用户 CP-3 |
| §3 `loss_rankic_weight` | 1.0 (锁) | 1.0 (保留, 进 4 项) | 锁定不变 |
| §3 `learning_rate` | 1e-3 | **1e-4** | 原作者 :156 |
| §3 grad clip | norm 3 | **norm 15** | 原作者 :210 |
| §3 `train_window_years` | 10 | **9** | 原作者 :1986 |
| §3 `early_stop_metric` | val_rankic | val_rankic (不变, 不切 -R²) | 用户 |
| §3 daily/weekly/intraday `d_in` | 18/18/22 | **6/6/6** (纯量价) | 原作者 6 维 |
| §3 seq_len | 30/30/30 | daily **30** / weekly **150** / intraday **240** | 原作者 T |
| §5.1 特征 | 自造衍生 18/22 | 5 复权价÷末日close + 换手(amount/市值) | 原作者 func_985:45-50 |
| §6 Stage-2 | FactorVAE 聚合 | 待树模型 (其他 agent); r4 calc 暂 Stage-1 等权 rank 集成 | 用户 |
| 保留锁 | — | batch=1 / P13(T+1 close,单边0.0015) / r3f 不中断 / universe 剔ST停牌IPO | 不变 |

### 13.3 已施工产物 (2026-06-22, 本轮)

| 文件 | 内容 | 自检 |
|---|---|---|
| [`exploration/factor_r4.py`](../../exploration/factor_r4.py) | xLSTM 编码器(沿用) + `Stage1ModelR4`(16α+16risk) + `joint_loss_r4`(**双 horizon**: MSE←fwd_ret10 / R²+RankIC←fwd_ret20) + `val_rankic` + 6维版本B特征(daily30/weekly150) + intraday 48-matrix schema(占位) + calc(Stage-1等权rank集成) | ✅ 编译; forward 16/16/32; 4 项损失均接入梯度(grad_norm 6.77); 12.3 万参 |
| [`exploration/train_r4.py`](../../exploration/train_r4.py) | r4 Stage-1 训练器(daily/weekly): MatrixAdapter 取数 → 6维÷末日close特征 → 双horizon连续标签 → `joint_loss_r4` → **val_rankic 早停** / 9年窗 / lr1e-4 / clip15 / 上期热启; checkpoint 兼容 factor_r4 推理 | ✅ **真实 matrix 端到端冒烟**: daily(val_rankic≈0.105) + weekly(seq150, val_rankic≈0.114); scaler median 符合÷close口径; **训练↔推理 checkpoint 闭环回读 PASS** |
| [`exploration/build_intraday_30m_matrix.py`](../../exploration/build_intraday_30m_matrix.py) | intraday 30 分钟 K 构建器(CP-5b): 1m raw → 8 slot×6字段 = 48 matrix(OTVHandler+MatrixMd) | ✅ 聚合逻辑 `--selftest` PASS (8 slot / OHLC/amount/vwap 正确) |

**horizon 定案 (2026-06-22)**: 双 horizon 锚定 20 日 — `L_mse` 用 **fwd_ret10**(短, alpha 纯度/预测力), `L_r2`+`L_rankic`+早停用 **fwd_ret20**(长, 联合解释力 + 交付物 + v3 gate)。短=10 取原作者 short:long=5:10=1:2 镜像。

> **未动**: `train_xlstm_factorvae.py`(旧 binary 编排, r4 改用独立 `train_r4.py`); 主 `SPEC.md` 仅 bump 版本; r3f 远端训练不碰。

### 13.4 状态 + 待办

| 项 | 状态 |
|---|---|
| daily/weekly 训练 (先跑 D/W) | ✅ **可用** — `train_r4.py` 已冒烟验证, 可上 Featurize 正式跑 (`AQH_XLSTM_ALLOW_TRAINING=1`) |
| intraday 数据线 (CP-5b) | 🟡 **构建器就绪+逻辑验证**; 全量 build 重型 (1m 年文件 2-4GB, 本地仅 ~3GB 空闲 → **放 Featurize 跑**, 避免本地 OOM); 48 matrix 就绪后 `factor_r4._intraday_tensor_r4` 接 240 步组装(价格÷前日raw close + turnover=amount/市值)并实测 |
| 主 SPEC.md 全量改版 | ⏳ §3/§4/§5 按 §13.2 delta 逐条改写 (本轮先 bump 头 + 指向 delta) |
| r4 候选因子导出 | ⏳ 16α+16risk × 3集 × 5seed = 480 候选 (+ e_m 弱因子), 供树模型 Stage-2 |
| 年度 v3 gate | ⏳ 与 `remote_hy_scores_v3` 对齐 (训练后) |

**intraday 全量 build 命令** (Featurize/高内存环境):
```
.venv/bin/python factor/panyue/xlstm_factorvae_multifreq/exploration/build_intraday_30m_matrix.py --years 2005-2026
```

---

## 12. 待消融清单 (Stage-1 结构 + Stage-2 树, 2026-06-23 起累积)

> Stage-2 LightGBM 树 (华源对齐, `exploration/{infer,tree,backtest}_r4.py`) 落地后, 用户陆续提出的待验证消融项。每条都需"控制单变量 + 同口径回测 G20/分组" 才算定论。

| # | 消融项 | 现状 | 待验证假设 | 改动层级 |
|---|---|---|---|---|
| AB-1 | **单 vs 双 horizon** | 双 (短10/长20) | 双 horizon 是否真比单 horizon 有 IC 增量 (原文无此实证, 见 §3.2) | Stage-1 损失 |
| AB-2 | **回看窗 : horizon 比例** | daily 回看30日 / horizon 20日 = 1.5:1 | 华源是 30:10=3:1 (1.5月特征→2周); horizon 翻倍(10→20)但回看没动, "1.5月特征→1个月" 信息密度被稀释。daily 回看应 ~60日才对等。weekly(150日)/intraday(30日×8) 同样待审 (用户 2026-06-23 提出) | **Stage-1 SEQ_LEN (需重训全部 stage1)** |
| AB-3 | **树标签中性化** | raw cs_zscore(fwd_ret20) | 华源用 industry+mktcap 中性化 `ret_neutral`; r4 走 raw (对齐 stage1 raw 原则)。中性化是否提升树因子 G20 | Stage-2 标签 |
| AB-4 | **树特征预处理** | ✅ 已加截面 rank_pct + robust-zscore (2026-06-23, 对齐华源) | 已从 raw 直喂改为标准化; 待回测验证增量 | Stage-2 特征 (已落地) |
| AB-5 | **月度 vs 年度滚动** | 年度 (oos=单验证年) | 华源是月度滚动; 累计历史 / 月度粒度是否提升 | Stage-1 + Stage-2 |
| AB-6 | **树参数** | num_leaves=200 等华源原值 | 2 年小样本下 num_leaves 降 / 加正则是否减过拟合 | Stage-2 树 |
| AB-7 | **RankIC 权重 (锐化多头)** | rankic_weight=1.0 (锁定) | 用户 2026-06-24: 多头 G20 不够锐利,疑 RankIC(全截面单调排序)使模型偏稳定/广覆盖、不锐化顶组。**实验分支 `weekly_r0`**: rankic_weight=0 (loss=mse+r2+decorr), 早停换 val_metric=r2 (避免仍按 RankIC 选模型抵消实验)。与现有 weekly30(rw=1.0)对比"去RankIC是否锐化G20"。⚠️ 权衡: 去 RankIC 后长horizon排序只剩 R²(解释方差非排序), 可能锐化量级却掉 IC。已参数化 `joint_loss_r4(rankic_weight=)`+`--rankic-weight/--val-metric`, 主线不受影响。**结论(30vs60前置)**: AB-2 在 2018-2021 全程上 weekly 60步≈30步(+4pp收益/-0.004 IC), 早期2018-2019的大差距收敛 → 拉长回看边际收益小, 转而攻目标函数(本AB-7)。 | Stage-1 损失 + 早停 |

### AB-7 初步观察 (⚠️ 预览/未证实, 2026-06-24)

> **不构成结论**, 仅记录早期信号备查。两个硬性不可比: ① weekly_r0 用 **ep20-21 未收敛预览**(从 ep 续训 best_state dump 推理)vs 基线全收敛; ② **单一 2018 熊市年**, "锐化多头"本该在涨市验证(熊市更锐=跌更多, 方向反)。

2018 G20 多头 + IC 四方对比 (weekly_r0 预览 / weekly30 rw=1 / weekly60 rw=1 / v3):

| 因子 | 2018 G20累计 | IC | ICIR |
|---|---|---|---|
| weekly_r0 (rw=0, 预览) | **−15.7%** | **0.160** | 7.96 |
| weekly30 (rw=1) | −12.0% | 0.190 | 9.54 |
| weekly60 (rw=1) | −10.6% | 0.178 | 8.48 |
| v3 | −14.1% | 0.239 | 10.38 |

- **反作用(IC↓)已现**: weekly_r0 IC 0.160 为四者最低, 与"去 RankIC → 横截面排序力下降"的预期一致。
- **正作用(锐多头)未现**: 2018 weekly_r0 G20 反而最差, 未见比 rw=1 更锐。
- 预览已接近收敛 (best 0.0955@ep20 → 0.0964@ep23 平台), 收敛后大概率不翻盘。
- **待补**: weekly_r0 训完 (2018-2025) 与 weekly30 多年公平对比, 尤其涨市年, 才能定论 → 经验池届时按真实方向沉淀 (现仅 AB-7 备查, 不入经验池)。

## 附: 核实来源

- 原作者: `tmp/abcm/ABCM_DAY/{train_abcm_daily.py, func_985.py, train_data_prepare.py}`、`tmp/abcm/ABCM_WEEK/*`、`tmp/abcm/ABCM_Minute/*` (逐行号核验, 5-agent workflow 交叉)。
- 复现 A 侧: `factor/panyue/abcm_alpha_beta_comining/exploration/factor.py` (`_joint_loss` 等)。
- xLSTM 当前: `factor/panyue/xlstm_factorvae_multifreq/{SPEC.md, exploration/factor.py, exploration/train_xlstm_factorvae.py, exploration/training_config.json, exploration/feature_schema.json}`。
- 盲区 (需向原作者补要): `_models.py` / `utils.py` (ResnetABCMModel 逐层 forward 不可见, 主干结论为反推); 11 列标签生成脚本; 30 分钟 K 聚合脚本; MAD 系数 K 具体值。
