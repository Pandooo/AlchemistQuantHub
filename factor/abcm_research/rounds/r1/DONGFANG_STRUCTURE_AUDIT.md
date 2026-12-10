# 东方报告图 × ABCM 源码 × 我方 a6 — 结构差异终审 (2026-07-03)

> 复现优先级 (用户裁定): **ABCM 源码 tmp/ABCM (最高) > 报告图 > 报告文字 > 合理假设**。
> 关键边界: 模型类 `ResnetABCMModel` 经 `from _models import *` 引入, **`_models.py` 未拷入 tmp** → 架构内部接线源码不可得, 退报告图; 数据管线/损失/超参源码在, 直接裁决。
> 本文所有 🔴/✅ 判定均经主 agent 亲读源码行号二次坐实 (workflow 初判中 2 条 P0 误报已剔除, 见 §4)。

## 1. ✅ 已确证对齐源码 (勿再动)

| 组件 | 源码证据 | 我方 |
|---|---|---|
| L_mse = F.mse_loss(alpha_mean, zscore(短target)) | train_abcm_week.py:793,802-813 | joint_loss_r4 L1 一致 |
| L_r2 = **L1 相对残差** Σ\|resid\|/Σ\|y\|, 回归列 **[1, alpha_mean, 16risk]** | :794,819-833 (`combined_factors=cat([alpha_mean,risk])`, 平方版被注释) | 逐行一致 (代码注释即引原作者行号) |
| L_orth = 0.5·mean(corr²), 作用 **all_factors 全32, 含对角** | :851-855, lambda_orthogonal=0.5 | 一致 |
| TO 换手项 **λ_to=0 恒不生效** | :111 `lambda_to=0`, :871 | 我方无 TO = 等效 |
| 早停 = **−R²** (eval 分支硬编码; eval_loss_type=RANK_CORR 是死配置) | :884-919 (`total_loss=-r_square`) | val_r2 一致 |
| 双向 GRU 2 层 hidden64, resnet_out_channels=16, dropout0.1 | :223-230 `bidirectional=True` | ResnetBiGRUEncoder 一致 |
| lr=1e-4 Adam 固定 / max_epochs=200 / patience=20 / 梯度裁剪 | :162-217 (max_norm=15) | factor_r5.py:43-47 一致 |
| 训练窗 9 年 + 逐窗增量续训 (prev ckpt warm-start) | :2133-2164 | TRAIN_WINDOW_YEARS=9 + `_warm_start` 一致 |
| 5 seed 求均 | :2130 SEEDS 5 个 | 5 seed 一致 |
| 价格 5 列 ÷ 窗口末日 last_close, batch=1 截面日 | train_data_prepare.py:55,63; :519-560 | 一致 |
| 终端因子 = alpha.mean(dim=1) | :793 | 一致 |

## 2. 🔴 唯一坐实的真 bug — 数据表示 (weekly 聚合)

**源码**: func985.py `T=150` + train_data_prepare.py:63-90 — 每股保留**全部 150 个交易日 × 6 特征**, reshape 成 **[N,150,6]** 直接喂模型 (`T_MAX_VALUES=[150]`, DailyStockDataset X=[N,150,6]); `weekly_steps=5` 只是传给模型的构造参数, **任何按周 reshape 都发生在 _models.py 内部, 数据层不聚合**。turnover 为**日频原值**。归一化第二段: stats.py 在 2005-2016 全样本上按 **900 维(150×6)位置级** MAD(K=7.5) 截尾 + zscore (每窗 clip→standardize)。

**我方**: 数据层把 150 日聚合成 30 根 5 日周K (每步 6 标量), turnover 取 5 日和, scaler 是 (30,6)=180 位置。**每步丢约 80% 原始信息, 周内日线形态被抹平** — 既不符源码也不符报告图 (20230824 图3 "6×5 数据图片" 同样保留逐日值)。

**修复方向**: 数据侧保留 150 日日线 (seq=150, 5价÷last_close + turnover 日频原值), scaler 升 (150,6) 位置级; 模型内如何消费 150 日 (reshape [30,5,6]? 池化?) 属 _models.py 不可得, 需实验或索取源文件。

## 3. 🟡 源码不可得 (_models.py 缺失) — 退报告图的悬案

| 悬案 | 报告图旁证 | 我方现状 |
|---|---|---|
| ResNet 块内部 (块数/激活/BN) | 20230824 图2: weight→**ELU**→weight+identity, 单块单 ELU, 图无 BN; 83 图3: 3块64通道 | 2块16通道 Conv-BN-ReLU (通道16与 config 对齐, 其余无裁决) |
| ASTGNN 邻接 对称性/自环 | 99 图3 GCN 示例**含自环 c22**; 101 图3 对称 MMᵀ **+图内自环(I+A)**; 99 异构图 p15 "不设自环靠 30-70% 残差" | 我方非对称 m1·m2ᵀ + **去自环**(×(1-I)) + 图外残差 — 自环处理是少数派, 存疑但无源码裁决 |
| α 头逐因子 BN | ResNet 图6 / 91 图4: FC→逐因子BN→等权→BN | 我方裸 Linear, 不可判 |
| weekly_steps=5 模型内消费方式 | 无图 | 不可得, 唯一正解=索取 _models.py |

## 4. 反转记录 (workflow/报告初判 → 源码终审)

| 初判 | 终审 | 原因 |
|---|---|---|
| "报告单向 GRU, 我方双向=偏离" | **作废, 我方对** | config bidirectional=True |
| "损失缺 TO 换手=偏离" | **作废, 等效** | λ_to=0 恒 0 |
| "早停应 RankCorr" | **作废, 我方对** | eval 分支硬编码 −R², RANK_CORR 死配置 |
| "L_r2 应用全 K 列 alpha" | **作废, 我方对** | 源码 combined=[alpha_mean,risk] |
| workflow P0-4 "我方 R² 是标准平方口径" | **误报** | 我方实为 L1 相对残差, 逐行同源码 (brief 描述错导致) |
| workflow P0-5 "我方正交只做跨头" | **误报** | 我方实为 all32 含对角 0.5·mean(corr²), 同源码 |
| "数据 6×5 图片 vs 我方聚合" | **坐实 bug** (§2) | 源码 150 日全保留 |

## 5. ⚪ 用户决策项 (非 bug, 已测/已批准的偏离)

- **n_alpha/n_risk**: 源码 16/16; a6=6/6 是我方头数消融的**获胜配置** (a6 > 16头基线, 2026-06-28)。
- **horizon**: 源码 train_short(col5)≠train_long(col10) 双 horizon (标签构造脚本未拷入, 具体天数不可得; 命名 `Bi_10DAYS_Real` 提示短=10日+原始收益); a6 short=long=20 为用户批准偏离; **sh10 变体已实测源码式双 horizon** (月 G20 290%<base 324%, 但 ICIR/胜率更高, 周度 419%>354%)。

## 6. 系列 99 异构图 — 增量方向 (非 ABCM 复现范畴)

99 的"异构" = **边异构** (节点仍是股票): 行业(中信一级等权) / 分析师共同覆盖(6个月, 权=共同数) / 基金共同重仓(权=共现归一) 三种**外部真实稀疏边 2×E**, 各过 GCNConv 后相加, 残差替自环(自身 30-70%), 3 跳, 弱因子→XGBoost Ranker(rank:pairwise) 二阶段。ABCM 源码**无**此结构, 我方缺失**不构成复现偏离**; 引入 = 范式决策, 需先建 3 张关联 matrix (行业/基金重仓共现/分析师覆盖共现)。其"外部真实边"信息维度是 a6 (纯量价+学习邻接) 完全没有的增量。

## 7. 行动清单

- **P0**: 起 `seq150` 数据表示实验变体 (150 日原始日线 + 900 维位置 scaler), 对照 a6 聚合版 — 唯一源码坐实的结构修复。
- **P1**: 索取 `tmp/ABCM/ABCM_WEEK/_models.py` + `AI_Label_Mixed_ABCM.parquet` 构造脚本 (裁决 ResNet 块/ASTGNN 邻接/α头 BN/weekly_steps 消费/标签天数的唯一正解)。
- **P1**: ASTGNN 自环 A/B (保留自环 I+A vs 现行去自环) — 99/101 双旁证倾向保留。
- **P2 (范式决策, AskUser)**: 99 异构图三关系边线是否立项。
