# abcm_server (已验证严格复现) × abcm_research r1 — 差异终审与消解策略 (2026-07-07)

> **材料**: `tmp/abcm_server` — 内部严格复现华源策略的生产训练服务器 (原作者授权, **各分项结果已验证与原始策略几乎一致**, 仅树模型实现与华源在结果上有差别)。其作者见过完整 `models.txt` (= 我方缺失的 `_models.py` 全文快照, 行号 4480-5139), 故本文**裁决 ABLATION_MAP §B 全部悬案**。
> **权威升级**: abcm_server (已验证复现) > tmp/ABCM 交付码 (缺 _models.py) > 报告图 > 报告文字。旧审计 (rounds/r1/DONGFANG_STRUCTURE_AUDIT.md) 与本文冲突处, **以本文为准**。
> **我方对照对象**: r1 基线 `weekly_r6_seq150` (exploration/factor_r1.py + train_r1.py), 行号均为当前文件。

## 0 一句话总览

我方与可信源在**训练超参层高度一致** (lr/clip/patience/epochs/batch=1/λ_orth=0.5/λ_to=0/warm-start/5seed/shuffle/anchor≤2016), 但在**三个整层**存在系统性差异: ① 模型骨架接线 (块级 ResNet→GRU30 vs 整条序列→GRU150, 头部截面 zscore, 忠实 init); ② 标签体系 (rank_cdf 双 horizon 10/20 + 早停 raw20 平方形 R² 双分离 vs 我方 raw fwd20 单标签同口径早停); ③ 数据口径 (MeanAD/vwap=(OHLC)/4/turnover 分母流通市值/宽留存/10 年窗)。加上产线宽度 (五路 160 弱因子 + 单树 expanding vs 单路 alpha_mean 等权), 这些**全部是"已验证能到华源水平"的差异集**。

## 1 悬案裁决 (ABLATION_MAP §B 全部关闭)

| 悬案 | 裁决 (abcm_server 证据) | 我方现状 | 判定 |
|---|---|---|---|
| B1 ASTGNN 自环 | **去自环确认**: `adj = softmax(ReLU(fill_diag(M1·M2ᵀ, 0)))` (modules/graph.py, 对齐 `_models.py::AsymmetricGraphAttention`) | 去自环 ×(1-eye) → ReLU → softmax, 顺序同 | ✅ 我方对 (99/101 报告图旁证是别的系列); **但图传播空间不同**, 见 §2-S6 |
| B2 ResNet 块内部 | **无 BN / ELU / bias=False / valid 卷积塌窗**: conv1(in→8,k3,valid)→ELU→conv2(8→16,k3,valid,无末激活) + shortcut k5 valid; kaiming_normal(fan_out) (modules/resnet.py ResNet1DBlock, models.txt:4480) | stem Conv1d(6→16,k3,**same**,bias=True) + 2×[Conv-**BN**-**ReLU**×2+残差+ReLU], 默认 init | 🔴 我方三处全偏 (BN/激活/padding+init) |
| B3 α 头 BN | **无 BN, 是手动截面 zscore**: FC → `(x−x.mean(0))/(x.std(0)+1e-5)` (modules/heads.py AlphaHead); risk 头同样 zscore (ABCMStage._zscore) | 裸 Linear, alpha/risk 均**无截面 zscore** | 🔴 我方缺整层 (报告图的"逐因子BN"实为手动截面 zscore) |
| B4 weekly_steps 消费 | **数据组织为 (N,30,6,5) 块图像序列**: 每 5 日块 (6,5) 过 ResNet1D valid 塌窗 5→1 → 16 维 → **GRU 30 步** (models/abcm.py ABCMResNetFrontend._to_vector) | (N,150,6) 整条 → ResNet 全序列滤波 → **GRU 150 步** | 🔴 结构性不同; r6 seq150 修对了"数据层不聚合", 但模型内接线仍偏 |
| B5 标签天数 | **短=10 长=20 坐实, 且均为 rank_cdf**: L_mse ← `ret_10day_original_rank_cdf` (col5), L_r2 ← `ret_20day_original_rank_cdf` (col10); rank_cdf = 逐日截面 (rank+0.5)/n ∈(0,1) 均匀, 非 probit (data/panels.py:669-695, AI_Label_Mixed_ABCM.parquet schema 实测) | raw fwd20 单标签 (short=long=20, 用户批准) | 🔴 双重偏离: horizon + 标签变换。我方 sh10 变体只测了 raw 双 horizon, **rank_cdf 从未测过** |

## 2 差异清单

### 2.1 模型骨架 (S 组) — 打包消解对象

| # | 组件 | abcm_server (已验证) | 我方 r1 | 影响评估 |
|---|---|---|---|---|
| S1 | 序列组织 | (N,30,6,5): 30 个 5 日块图像 × 块级 ResNet → (N,30,16) → GRU **30 步** | (N,150,6) → ResNet 整条卷积 → GRU **150 步** | 高 — GRU 负载/梯度路径/形态提取语义全不同; 我方计算量 ≈5× |
| S2 | ResNet 块 | 见 §1-B2 | 见 §1-B2 | 高 (无 BN 时 init/激活幅度直接影响训练动态) |
| S3 | GRU 池化 | `out[:,-1]` 双向拼接 (backward 半仅见末步 — **源码即如此**) | `h_n` 末层 fwd+bwd (我方 8-bug 修复 #5) | 中 — 我方"修复"实为偏离; 忠实复刻时须回退 |
| S4 | proj 层 | **无**: 头直接吃 GRU 128 维 | Linear(128→64) 后头吃 64 | 中 |
| S5 | 头部截面 zscore | alpha/risk 头输出**均做手动截面 zscore**; alpha_pred = mean(zscored α) → 每因子量纲统一, 无单因子主导 | 裸 Linear, 无 zscore | 高 — 影响 L_orth/L_r2 的数值行为与 formal 聚合量纲 |
| S6 | ASTGNN 空间 | project_X(128→**16 risk 空间**) 先投影; M1/M2/M3 全在 16 维; 残差 `H = X_proj + adj·M3` (risk 空间); fc_out(16→16) | m1/m2=fc(emb)→6, **m3→64 隐空间**; 残差在 64 维 emb; 再 Linear(64→6) | 中 |
| S7 | 头数 | **16α + 16risk** (五路统一) | 6+6 (a6 消融胜, 但在我方骨架上测) | 中 — 忠实骨架下需按 16/16 起步 |
| S8 | init | GRU orthogonal+零偏 / 头 xavier+零偏 / Conv kaiming_normal(fan_out) (models.txt:4793-4807) | 全 PyTorch 默认 | 中高 (无 BN 骨架下 init 尺度直达激活幅度) |
| S9 | 精度 | **全程 fp32** (use_amp=false; 关键层强制) | bf16 autocast (GRU/损失局部 fp32) | 低中 (工程; 复刻对拍时须 fp32) |

### 2.2 标签与早停 (L 组)

| # | 组件 | abcm_server | 我方 r1 | 影响 |
|---|---|---|---|---|
| L1 | 训练标签 | L_mse ← rank_cdf(fwd10), L_r2 ← rank_cdf(fwd20); 损失内再逐日 zscore。zscore(均匀) vs zscore(raw) 分布形状不同 (±1.73 平顶 vs 长尾), 极端秩目标权重差 ~1.8× | L_mse=L_r2 ← raw fwd20 zscore | 高 |
| L2 | 早停/选模 | **L2 平方形** `r2 = 1 − Σ(y−ŷ)²/Σy²` (不去均值) on **raw fwd20 逐截面 zscore** (= ABCM col7) — 与训练**不同标签不同形式** (隐式正则); val 集裁末尾 12 截面 + fwd20 NaN 剔除 | **L1 相对残差** val_r2 on **同一 fwd20** — 与训练同标签同形式; val 裁尾 = 标签完整性剔除 (~21 天, 近似等效) | 高 (D4 机制坐实) |
| L3 | 树标签 (聚合层) | KNN 同伴中性化 fwd10: 240 日收益相关 top30 同伴, `neutral_i = zscore_vs_peers(r_i)` (= 华源 neutral 真实定义, **非行业市值 OLS**) | 无树; 旧 hytree 实验用行业市值 OLS 中性化 | 中 (重启聚合层时必须用对定义) |

### 2.3 数据口径 (D 组)

| # | 组件 | abcm_server | 我方 r1 | 影响 |
|---|---|---|---|---|
| Dt1 | winsorize 统计量 | **均值中心 + MeanAD** `mean(|x−mean|)` ±7.5 (= ABCM stats.py) | **median + MedianAD**×1.4826 ±7.5 | 中 (8-bug #6 修对了 per-position 与 K, 中心统计量仍偏) |
| Dt2 | vwap 通道 | **(O+H+L+C)/4 后复权** (刻意不用真 vwap: raw vwap÷后复权 close 复权因子不抵消 → 截面 corr 崩; 他们实测修复过) | ricequant 真 vwap × adj (**我方复权链自洽, 无此 bug**; 但通道语义 = 真 vwap ≠ K 线均价) | 中 (特征语义差异; 忠实复刻应换 (OHLC)/4) |
| Dt3 | turnover 分母 | 成交额 / **流通市值** (v2.20, 与可信源 turnover_rate Spearman 0.9999) | 成交额 / **总市值** | 中 (`circulation_a` matrix 已建, ×close 即流通市值, 零数据缺口) |
| Dt4 | 样本留存 | **宽留存**: min_list_days=**2**, 窗口有效日≥2 即入样, 缺失 NaN→0, 不剔 ST/停牌 | 逆向 v3 规则 (非科创 365 天/科创 730 天 + 剔 ST/停牌) | 中 (ABLATION_MAP D5 坐实并给出精确参数) |
| Dt5 | 训练窗 | **10 年** (v2.15 考证 = ABCM day-family; fund=8 / l2=3 短史专用) | 9 年 (旧审计读 train_single_period:1986) | 低中 (两处源码考证冲突, abcm_server 版本更新且经验证, 采信 10) |
| Dt6 | 种子 | 固定 [990203, 3407, 1729, 1447, 42] | 0-4 | 极低 (统计等价; 对拍时须用其值) |
| Dt7 | anchor/λ/lr/clip/patience/epochs/batch/warm-start/shuffle | ≤2016 整年 / 0.5 / 1e-4 / 15 / 20 / 200 / 1 截面日 / 同 seed 跨年 / 逐 epoch 重洗 | 同 | ✅ 全一致 |

### 2.4 产线宽度 (P 组)

| # | 组件 | abcm_server | 我方 r1 |
|---|---|---|---|
| P1 | 数据集路 | **五路**: day (30日→6块×5天伪图像, week 机制复用) / ms (msnew 5×8 图像, Conv334 塌窗块) / l2 (15 列向量) / week (6×5×30) / fund (19 维 = 10 真值因子+5价+turnover+SMB/HML/985_ret broadcast) | 单 week 路 |
| P2 | 弱因子库 | 每路 16α+16β 截面 zscore → F_total=**160**, 跨 5 seed 等权 | 单路 alpha 6 头 |
| P3 | 聚合 | **单 LightGBM expanding** (num_leaves=200, min_data_in_leaf=1000, subsample 0.5, colsample 0.8, n_estimators=200, seed 42; 训 = 全部 year<target OOS, 边界年裁末 12 天 embargo; 首折 = alpha 列等权), 树标签 = KNN 同伴中性化 fwd10 | alpha_mean 等权 (hytree 判负实验对象 = 逐月 12 月滚窗短树 × 单路 12 头, **与此不同构**, C7 结论不覆盖本口径) |

> ⚠️ 用户背景: abcm_server 的树实现与华源真实树 (tmp/树模型 长短双树) 在结果上有差别, 是其唯一未完全对齐项。故 P3 是"内部验证可用"而非"华源精确口径"; 但五路弱因子 + 树聚合的整体范式已验证到位。

## 3 消解策略 (建议, 待用户裁决后立项)

**总原则**: abcm_server 是**已验证整体**, 其差异集的"复现收益"有先验保证。故不做逐项单变量消融 (旧消融结论如 a6>16 头均在我方骨架上得出, 不可外推), 而是**打包复刻 + 分层对拍**:

| 轮次 | 内容 | 具体 | 判定 |
|---|---|---|---|
| **r2 = 忠实 week 路复刻** (推荐立即) | S1-S9 + L1-L2 + Dt1-Dt5 一次到位 | 新变体 `weekly_r2_faithful`: (N,30,6,5) 块图像 + ResNet1DBlock(无BN/ELU/valid/k5 shortcut/kaiming) + GRU30 双向 out[:,-1] 无 proj + 16α16risk 截面 zscore 头 + risk 空间 ASTGNN + 忠实 init + rank_cdf(10/20) 双标签 + raw20 平方形早停 + val 裁 12 + MeanAD + (OHLC)/4 vwap + 流通市值 turnover + 宽留存 + 10 年窗 + fp32 | vs r1 基线 vs v3 fair-universe; 同时对 abcm_server 的 week 路 per-path IC 做**语义级对拍** (数据源不同, 无法逐位) |
| r3 = day 路 (最便宜的第二路) | P1 部分 | day = week 机制复用 (30 日→6 块伪图像), 纯日线数据零缺口 | 双路弱因子池就绪 |
| r4 = ms 路 | P1 部分 | 48 个 30m matrix 已建; msnew 图像 (5×8) + Conv334 塌窗块 | 三路 (量价全) |
| r5 = 聚合层 | P2+P3 | 三路×16α16β=96 列弱因子 → 单 LightGBM expanding + KNN 同伴中性化 fwd10 标签 + 12 天 embargo; 与 alpha 等权对照 | 此时才检验"树聚合在多路宽特征上是否成立" (C7 不覆盖此口径) |
| r6+ = fund/l2 路 | P1 剩余 | 数据工程大 (10 真值因子/L2 列), 视 r5 增益决定 | — |
| 独立小项 | Dt6 seed 值 / L3 KNN 中性化实现 | 对拍时同 seed; KNN neutral 按 panels.py:698 定义实现 | — |

**风险与保留**:
- r2 打包变体若显著劣于 r1 基线, 再做二分回溯 (骨架包 vs 标签包 vs 数据包三分), 而非预先全排列。
- a6 (6 头) 与 h_n 池化等我方"胜出/修复"项在忠实骨架上**保留复测入口** (16/16 起步, 头数留 --set 消融)。
- P13 纪律: rank_cdf/双 horizon/宽留存等均为 SPEC 口径变更, r2 立项前须 bump SPEC 并记录本文为依据。

## 4 对旧结论的修订

| 旧结论 (ABLATION_MAP) | 修订 |
|---|---|
| §A A8 "训练窗 9 年" | → **10 年** (abcm_server v2.15 考证 + 验证通过; 旧审计 9 年读数存疑) |
| §A A5 "早停 = −R², val_r2 一致" | → 精化: 早停是 **L2 平方形 on raw20** 且与训练标签/形式**双分离**; 我方 L1 同标签口径为偏离 |
| §A A10 "价格÷末日 close ✓" | 保留; 但 vwap 通道应为 (O+H+L+C)/4, turnover 分母应为流通市值 |
| §B 全部悬案 | 已裁决, 见 §1 |
| §C C3 "a6 > 16 头" | 降级: 我方骨架上的局部结论, 忠实骨架 (16/16 + 截面 zscore 头) 下待复测 |
| §C C5 "sh10 月负周胜" | 补充: 源码坐实短10长20, 但源码标签是 **rank_cdf** — 我方 sh10 用 raw 标签, 未测完整口径 |
| §C C7 "树 stage-2 判负" | 边界收窄: 判负对象 = 单路 12 头 × 逐月短树; 五路宽弱因子 × 单树 expanding (abcm_server 验证口径) 不被覆盖 |
| §D D4 双标签分离 | 升级 CONFIRMED+细节 (rank_cdf 训练 / raw20 平方形早停 / val 裁 12) |
| §D D5 宽留存 | 精化: min_list_days=2 / 窗口有效日≥2 / NaN→0 / 不剔 ST |

---
> 证据源: tmp/abcm_server (config.yaml / modules/{backbone,heads,graph,resnet,losses}.py / models/abcm.py / trainers/{abcm_trainer,aggregation}.py / data/panels.py) × 我方 exploration/{factor_r1,train_r1}.py (fork 逐点提取)。生成 2026-07-07。
