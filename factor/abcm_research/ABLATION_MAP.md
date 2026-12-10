# ABLATION_MAP — 假设条件 × 历史报告实验痕迹 × 消融路径

> **用途**: [SPEC.md](SPEC.md) 中每个假设条件在华源/东方历史报告与生产源码中的证据溯源, 以及通往 v3 的消融路径排序。r2+ 任何变体立项前必读。
> **权威链 (2026-07-07 升级)**: **`tmp/abcm_server` (内部已验证严格复现, 原作者授权, 各分项≈原始策略; 其作者见过完整 `_models.py`=models.txt)** > ABCM 交付码 `tmp/ABCM` (缺 _models.py) > 报告图 > 报告文字 > 合理假设。
> **材料**: tmp/abcm_server (差异终审 = [rounds/r1/ABCM_SERVER_DIFF.md](rounds/r1/ABCM_SERVER_DIFF.md), 本文冲突处以其为准) + tmp/ABCM 全 5 目录 + tmp/树模型 7 脚本 + 东方研报 11 篇 + 华源周报; 早期逐行审计 = rounds/r1/{DONGFANG_STRUCTURE_AUDIT,HUAYUAN_LOGIC_AUDIT}.md。
> **历史实验全记录**: 旧线 rounds/r1→r6 (`xlstm_factorvae_multifreq/rounds/`), 本文只收录**结论**, 过程不再复述。

---

## §A 源码坐实、勿再动 (SPEC §3 中标 `源码:行号` 的条目)

以下组件已与华源生产源码逐行比对一致, **任何 r2+ 变体不得以"复现改进"名义改动** (改动=偏离, 须走 SPEC 偏差流程):

| # | 组件 | 源码证据 | 我方状态 |
|---|---|---|---|
| A1 | L_mse = F.mse_loss(alpha_mean, zscore(短target)) | train_abcm_week.py:793,802-813 | 一致 |
| A2 | L_r2 = **L1 相对残差** Σ\|resid\|/Σ\|y\|, 回归列 **[1, alpha_mean, risk]** (平方版被源码注释) | :794,819-833 | 逐行一致 |
| A3 | L_orth = 0.5·mean(corr²), 作用全因子**含对角**, λ=0.5 | :851-855 | 一致 |
| A4 | 换手 TO 项 λ_to=0 恒不生效 | :111,871 | 我方无 TO = 等效 |
| A5 | 早停 = −R² (eval 分支硬编码; RANK_CORR 是死配置) | :884-919 | ⚠️ **2026-07-07 精化 (ABCM_SERVER_DIFF §2.2-L2)**: 早停是 **L2 平方形 on raw fwd20 zscore**, 与训练标签/形式**双分离** + val 裁末 12 截面; 我方 L1 同标签口径 = 偏离 |
| A6 | 双向 GRU 2 层 hidden64 + resnet_out_channels=16 + dropout0.1 | :223-230 (bidirectional=True) | 一致; 但池化 = `out[:,-1]` (我方 h_n 拼接为偏离, DIFF §2.1-S3) |
| A7 | lr=1e-4 Adam 固定 / max_epochs=200 / patience=20 / clip 15 | :162-217 | 一致 |
| A8 | ~~训练窗 9 年~~ → **10 年** (abcm_server v2.15 考证 + 验证; 旧 9 年读数作废) + 年度 warm-start | abcm_server config data.train_window=10 | 🔴 我方 9 年 = 偏离 (DIFF §2.3-Dt5) |
| A9 | 5 seed 求均 (值 = [990203,3407,1729,1447,42]) | :2130; abcm_server train.seeds | 统计等价 (对拍须同值) |
| A10 | 价格 5 列 ÷ 窗口末日 last_close; batch = 1 截面日 | train_data_prepare.py:55,63; :519-560 | 一致; 但 vwap 通道 = **(O+H+L+C)/4** 且 turnover 分母 = **流通市值** (DIFF §2.3-Dt2/Dt3, 我方两处偏离) |
| A11 | 终端因子 = alpha.mean(dim=1) (alpha 已截面 zscore) | :793 | 我方 alpha 无截面 zscore (DIFF §2.1-S5) |
| A12 | 数据层不聚合: T=150 全日线保留; scaler 位置级 K=7.5 | func985.py T=150; stats.py | r6 修复后半对: 数据层 ✓; 但模型内按 **5 日块图像 (N,30,6,5) 消费** (DIFF §2.1-S1), 且 winsorize 统计量 = **均值中心 MeanAD** 非 median-MAD (DIFF §2.3-Dt1) |

> 反转教训 (为什么必须信源码不信报告文字): 初判"报告单向 GRU""缺 TO 项=偏离""早停应 RankCorr""L_r2 应用全 K 列 alpha" 4 条全部被源码推翻。报告文字多处与源码相反。

## §B 架构悬案 — **已全部裁决 (2026-07-07, 经 abcm_server; 详见 [rounds/r1/ABCM_SERVER_DIFF.md](rounds/r1/ABCM_SERVER_DIFF.md) §1)**

`tmp/abcm_server` 作者见过完整 `models.txt` (= `_models.py` 全文快照, 行号 4480-5139), 原 B0 "向华源索取"已无必要:

| # | 悬案 | 裁决 | 我方状态 |
|---|---|---|---|
| B1 | ASTGNN 自环 | **去自环确认** `softmax(ReLU(fill_diag(M1·M2ᵀ,0)))`; 99/101 报告图旁证是别的系列, 不适用 ABCM | ✅ 我方对; 但图传播应在 **risk 空间** (project_X 先投 16 维), 我方在隐空间 64 = 偏离 |
| B2 | ResNet 块内部 | **无 BN / ELU / bias=False / valid 卷积塌窗** + shortcut k5 + kaiming_normal(fan_out); 报告图 "ELU 无 BN" 是对的 | 🔴 我方 Conv-BN-ReLU same padding 默认 init = 三处偏离 |
| B3 | α 头 BN | **无 BN — 是手动截面 zscore** `(x−mean)/(std+1e-5)` (alpha 与 risk 头都做) | 🔴 我方裸 Linear 无 zscore = 缺整层 |
| B4 | weekly_steps 消费 | **数据组织 (N,30,6,5) 块图像**: 每 5 日块过 ResNet 塌成 16 维 → GRU **30 步** | 🔴 我方 seq150 整条直喂 GRU 150 步 = 结构性偏离 (数据层不聚合对了, 模型内接线不对) |
| B5 | 双 horizon 标签 | **短=10 长=20 坐实, 且均为 rank_cdf 截面均匀标签** (AI_Label_Mixed_ABCM.parquet schema 实测: col5/col10 训练, col7 raw20 zscore 早停) | 🔴 我方 raw fwd20 单标签 = 双重偏离; 2026-06-23 "原文依据极弱"的文献溯源结论就此**作废** (当时缺源码证据) |

## §C 已消融关闭的方向 (历史实验裁决, 附数字; 勿重复实验)

| # | 假设/方向 | 实验 (轮次) | 裁决 | 数字 |
|---|---|---|---|---|
| C1 | xLSTM 编码器可胜任 | 编码器 A/B: ResNet1D+xLSTM vs ResNet1D+双向GRU, 其余 held constant (r1-r4) | **判负, GRU 定型** | GRU 在 G20 稳胜 (2018-2019 +5.8pp), closes ~1/3 v3 gap |
| C2 | 截面 risk 头结构是瓶颈 | hgraph/isab/astgnn/xattn/fagcn/gatv2/master 7 种消解 (r1-r4) | **全 ≈linear, 结构非瓶颈**; astgnn 定型 (源码对齐) | G20 无 edge; hgraph/isab 低秩瓶颈压扁顶组已退役 |
| C3 | 因子头数越多越好 (源码 16/16) | 头数消解 a5/a6/a10/a24 vs 16/16 (r4, 干净代码复测) | **⚠️ 降级 (2026-07-07)**: a6 胜出是**我方骨架** (无截面 zscore 头/无忠实 init) 上的局部结论; 忠实骨架 (DIFF §3 r2) 下按 16/16 起步, 头数留消融入口 | a6 > 16 头基线 (2026-06-28, 我方骨架) |
| C4 | 数据层周K聚合无损 | seq150 (150 日原始日线) vs 聚合 30 周K, 严格控制变量 (r6) | **聚合丢信息坐实, seq150 定型** — 唯一源码坐实的结构偏离修复 | 月 ICIR +12% / 周 ICIR +19% / 周多头 +18% (2018-2025, 42/45 模型) |
| C5 | 源码式双 horizon (短10/长20) 更优 | sh10 变体 (r5) | **月度判负, 周度胜** — ⚠️ **边界收窄 (2026-07-07)**: sh10 用的是 **raw 标签**; 源码坐实完整口径 = **rank_cdf(10/20) 双标签 + raw20 平方形早停** (DIFF §1-B5), 该完整口径从未测过, 由 r2 忠实包覆盖 | 月 G20 290% < base 324%; 周 419% > 354% |
| C6 | alpha 加权 MSE 提升多头 (r5 方案1) | w05 (k=0.5 百分位线性倾斜) (r5) | **判负** (w075/w10/raw 未入终测, w05 代表性判负) | 月 G20 273% < base 324% |
| C7 | 缺树 stage-2 是 v3 gap 主因 | 华源式短树 hytree 忠实复刻 (LGBM 逐月重训+12月滚窗+embargo+中性化10日标签+per-seed→zscore→等权) 架在 a6 上 (r5, 2026-07-02, 4 维度对抗验证) | **全 horizon 判负, 不产线化** (单路 12 头场景); ⚠️ **边界收窄 (2026-07-07)**: 判负不覆盖 abcm_server 验证口径 = **五路 160 列弱因子 × 单 LightGBM expanding + KNN 同伴中性化标签** (DIFF §2.4-P3); 且旧 hytree 树标签用行业市值 OLS 中性化, 华源真实 neutral = **240 日相关 top30 同伴 zscore** (定义错配)。"stage-1 多样性是 gap 主因"归因仍成立 | 月 G20: base 324% vs hytree 112%; 周 354% vs 81% |
| C8 | 微结构 3 特征 (流通换手/盘前委比/开盘半小时换手) 补 gap | feat9 (6→9 维) (r4) | **判负但证据降级**: 判负实验跑在 8-bug 污染代码上, 干净复测 (PHASE B feat9) 未完成即被 r5/r6 优先级取代 | 污染版: IC 0.115 ≈ 基线 0.114; 3 个新 matrix 已建留用 |
| C9 | "模型侧还有旋钮可调" | 五旋钮消解 (编码器/截面头/seed 数 5·8·15/seed 聚合/因子数) + 8-bug 修复后全样本决定性重训 (r4) | **模型侧饱和为真** (bug 修复不改变天花板; "口径 bug 造成 0.11 伪象"假设被全样本否证) | 全 IC ≈0.11-0.12; 干净重训 0.115 ≈ 旧 0.114 (SE 0.0036 不显著); v3 0.162 |
| C10 | xLSTM 旋钮 (pos/h2/d2/do2) 有救 | base 编码器旋钮消解 (r2-r3) | 全 ≈linear, 瓶颈在编码器架构本身 | 2018-2022 G20 ~0.9 / IC ~0.12, 够不到 v3 (2.21/0.20) |
| C11 | 树可用"我方式"实现验证 (单数据集/单年窗/无 embargo) | tree_r4 树实验 (r3-r4) | **该实现的判负结论无效** (与华源机制不同 + 存在有利于树的泄漏); 已被 C7 忠实复刻取代 | — |

> **8-bug 修复清单** (2026-06-28, 影响历史实验可信边界): 口径三旋钮未绑变体名/fleet 丢 flag、feat9 GPU 聚合只写 6/9 通道、train-serve NaN skew、早停冻结@epoch1、biGRU 池化 out[:,-1,:]、scaler per-feature→per-position、训练 universe 全市场→逆向 v3 规则、calc 路径漏传 encoder/risk_head 类型。**06-28 06:37 前训练的产物一律不可信** (旧 a5/a10/a24/旧 feat9 作废, 用户裁定留存不删, 在旧项目 rounds/r4)。

## §D 开放消融路径 (通往 v3, 按预期收益排序)

**总纲 (2026-07-07 重排)**: C7 + r6 verdict 坐实 v3 领先主体 = **Stage-1 信息源宽度与模型族多样性**; abcm_server 差异终审 (DIFF §3) 又给出**已验证的忠实差异集**。新排序: **D0 忠实复刻先行** (每项差异的复现收益有验证先验), 五路扩展随后, 其余外围。

| # | 路径 | 假设 | 报告/源码实验痕迹 | 前置条件 | 成本 | 优先级建议 |
|---|---|---|---|---|---|---|
| **D0** | **忠实 week 路复刻包** (r2→r3 clean, DIFF §3): 块图像 (N,30,6,5) ResNet 无BN/ELU/valid + GRU30 out[:,-1] 无 proj + 16α16risk 截面 zscore 头 + risk 空间 ASTGNN + 忠实 init + rank_cdf(10/20) 双标签 + raw20 平方形早停 + val 裁 12 + MeanAD + (OHLC)/4 vwap + 流通市值 turnover + 10 年窗 + fp32；r3 补 server literal `finite(y_neu_KNN240) & feat_day_available`、KNN `pct_change` pad、feat_day ffill5，并从 2017 冷启动 | abcm_server 各分项已验证 ≈ 华源；2026-07-10 runtime 对齐证明 r2 模型/损失/图像逐位一致，但样本域和首年 warm-start 系统漂移，必须干净重训 | tmp/abcm_server 全套源码 + 本项目 rounds/r1/ABCM_SERVER_DIFF.md + r3 对齐报告 | 日频数据零缺口；r3 禁止读取 r2 checkpoint，同 seed 年份连续 warm-start | 1 变体×50 模型（2017-2026） | **执行中：weekly_r3_server_aligned** |
| D1 | **多频率 Stage-1** (daily 伪图像路 + intraday msnew 图像路, 复用 D0 骨架) | 三频信息互补, 单频 ≈ 华源 1/5 信息源 | abcm_server 五路定义: daily = week 机制复用 (30日→6块×5天伪图像) / ms = 30日×6字段×8 bar + Conv334 塌窗块 (DIFF §2.4-P1); 📖 2023-06/2023-08/2023-12 | 2026-07-10 两路 r2 训练逻辑已实现；daily 数据齐，intraday canonical 48 个 30m slot matrix 仍 MISS，禁止用单个 vol30 matrix替代 | 每路 +50 模型 | **逻辑完成；intraday 等 data skill 补矩阵后才能真数训练** |
| D2 | **多结构模型族** (ResnetABCM/GRUABCM/ASTGNN 三结构 × 同数据) + zscore 层面整合 | 结构多样性 = 集成宽度第三维 (华源: seed×结构×数据集; 我方仅 seed) | 源码: ABCM_BASIC train:13 "V1 ABCM V2 ASTGNN 共享数据标签", :240-271 三结构 models_config; 📖 83:530-578 **"每模型单独加权成 zscore 后等权 总体优于 弱因子大拼盘进一棵树"** (带"与加权模型强弱有关"限定) | 无新数据依赖 | 每结构 +45 模型 | **高** (与 D1 正交可叠加) |
| D3 | **BASIC/Level2 信息源** + 三个可独立移植机制 | 基本面+L2 占华源树特征 160 列中 2/5 数据集, 是信息源差距主体 | 源码: merge_industry.py:37-50 (10 基本面+行业+LOG市值), merge_volume.py:22-23 (市场级 SMB/HML/985_ret 按日 broadcast 成个股通道), data_preprocessing.py:389-402 ((日期,行业) 中位数填充), func_985_level2.py (15 纯 L2 因子无价格通道), L2 短史专用 3 年窗+独立 seed 组 (train_abcm_gru985_l2_incremental.py:2032,2169-2181) | 需基本面/L2 matrix 接入 (数据工程大) | 大 | 中 (先 D1/D2 验证宽度收益再投入) |
| D4 | **双标签训练/早停分离** | ~~单变量消解~~ → **并入 D0 忠实包** (2026-07-07 CONFIRMED+细节: 训练 rank_cdf(10/20) / 早停 raw20 zscore L2 平方形 / val 裁 12 截面, DIFF §2.2) | abcm_server trainers/abcm_trainer.py + panels.py:669 | — | — | 并入 D0 |
| D5 | **宽留存样本池** | ~~单变量消解~~ → **并入 D0 忠实包** (2026-07-07 精化: min_list_days=**2** / 窗口有效日≥2 / NaN→0 / 不剔 ST, abcm_server config) | abcm_server config.yaml data.min_list_days/week_min_window_days | — | — | 并入 D0 |
| D6 | **serving 粒度年→月** (若聚合层重启) | alpha 权重对近期有效性的响应粒度: 华源=月 (乃至日更脚手架), 我方=年度硬切全年冻结 | 源码: train_stylenet.py:102-111 逐月重训 + :145-148 日更 schedule 注释; _Incre 热启链 :2140-2156; 📖 81:377-378 | 依赖聚合层存在 (D2/D9 后) | 小 | 中 (D2 落地后顺手) |
| D7 | **99 异构图三关系边** (行业/分析师共同覆盖/基金共同重仓 外部真实稀疏边, 各过 GCNConv 相加, 残差替自环, 3 跳) | "外部真实边"是 a6 纯量价+学习邻接完全没有的信息维度 | 📖 系列 99 (边异构, 节点仍是股票; 弱因子→XGBoost Ranker 二阶段); ABCM 源码**无**此结构 (缺失不构成复现偏离) | 需 3 张关联 matrix (行业/基金重仓共现/分析师覆盖共现) | 大 | 低-中 (**范式决策, 立项前 AskUser**) |
| D8 | **抗噪** (IFGSM 对抗训练 + KNN/LOF/iForest 异常信号特征) | 研报披露有效 | 📖 抗噪.txt:291-331,356-408,424-475; **交付码内未见实现** (是否仍在华源生产口径存疑) | 无 | 中 | 低 (证据弱, 实施前向华源确认) |
| D9 | **FactorVAE / FactorVAE-pro Stage-2 聚合** (方差感知/Feature Mask+EnvVAE) | 多路 Stage-1 就绪后的聚合备选 (与树/等权对照) | 📖 DFQ-FactorVAE (2024-05) / DFQ-FactorVAE-pro (2025-02, Feature Mask+Reconstructor+EnvVAE 协同, 样本外只用无环境变量 VAE); 旧线 r2-r3 的 3 路均值化输入版**输入信息量过低不等价** (旧 SPEC §4.2.2 结论保留) | 依赖 D1/D2 产出多路 Stage-1 | 中 | 低-中 (聚合层竞标者之一, 排 D1/D2 后) |
| D10 | **TO 换手项** (λ_to>0) | 风险因子加换手惩罚 | 📖 ABCM.txt:352-414 提及; **源码 λ_to=0 恒不生效** (A4) — abcm_alpha_beta_comining 复现线唯一未验证残值 | 无 | 单变量消解 | 最低 (源码自己都没开) |
| D11 | **raw 标签短树补漏** (不中性化标签重跑一次 hytree) | 关掉 C7 中"中性化标签方向搞反"的残余嫌疑 | C7 裁决的唯一残留补漏项 (记忆 xlstm-hytree-verdict ④) | hytree 代码在旧项目可复用 | 小 (1 次树训练) | 低 (补漏性质, 不改变 C7 结论方向) |
| D12 | **feat9 干净复测** (可选) | C8 判负基于污染代码, 严格说未定论 | r4 PHASE B 未完成项 | pack/代码可复用 | 45 模型 | 最低 (即使翻案, 3 特征量级 ≈ +0.001 IC, 不值优先算力) |

**当前执行顺序 (2026-07-10 用户裁决)**: r2 weekly 运行时审计 → **r3 = weekly server-aligned 干净重训**；daily/intraday faithful 逻辑同时并入 r2 代码族，不再占用旧 r3/r4 编号。daily 可随后构建 pack；intraday 先补 48 个 canonical matrix 并走 data align/dq，再训练。多路产物齐备后才进入聚合层。D7 仍须独立立项询问。

## §E 历史研究处置 (2026-07-07 统一梳理结论)

| 项目 | 榨干判定 | 残值 | 处置建议 |
|---|---|---|---|
| `xlstm_factorvae_multifreq` | 研究结论全部收束入本项目 (SPEC + 本文 + r1 基线产物) | rounds/r1-r6 过程产物、r5 两份审计原文、作废产物 (用户裁定留存); 远端云盘 checkpoint | **冻结不再迭代**; 目录保留作历史档案 (本文引用其审计原文); 远端 2024/2025 checkpoint 迁移/清理需用户确认 |
| `abcm_alpha_beta_comining` | **已榨干** — 复现未跑出干净结果即中止 (r2 smoke suspect, r3 仅 D1 checkpoint 无回测); ABCM 实质贡献 (ASTGNN/α-β 联合/原始收益标签) 已经**生产源码线**被吸收, 双 horizon 读法已被文献溯源批判性推翻 | TO 项 (已收录为 D10)、D1 2017-2021 孤儿 checkpoint、旧 r3 "行业快照未来信息+中性化违背原文"负经验 (已沉淀) | **可停止维护**; 建议归档 |
| `rnn_multifreq_factor` | 研究结论已榨干 (GRU 骨干/λ_orth=1/min_listing 60/多频率/zscore 整合均被吸收); **但生产资产活着** | 5 个 standard 因子 (rnn_day_uni/day_multi/ms_uni/ms_multi/multifreq_avg) + score cache **正被 `strategy/panyue/enhancement/csi800_style_ai_committee` 消费**; ms 22 维特征管线 + manual matrix (删除影响回放) | **research 层可停止迭代**; standard 层维持 factor-standard 增量运维即可 (不需人力投入); manual matrix 删除需单独数据治理确认 |

---
> 生成: 2026-07-07, abcm_research r1 迁移轮。证据源: 旧线 rounds/r5 两份审计 (13 agents 对抗核验) + rounds/r4-r6 _metadata + 经验池 + 本次两历史项目盘点。
> 修订: 2026-07-07 晚, `tmp/abcm_server` 差异终审并入 — §B 悬案全关闭, §A A5/A8/A10-A12 精化, §C C3/C5/C7 边界修订, §D 新增 D0 忠实复刻包并重排。详见 [rounds/r1/ABCM_SERVER_DIFF.md](rounds/r1/ABCM_SERVER_DIFF.md)。
> 修订: 2026-07-10, weekly r2 literal runtime 审计发现训练 mask/缺失填充/2017 warm-start 语义漂移，改由 r3 clean 重训；daily/intraday r2 逻辑落地，intraday 48-slot matrix MISS 登记。
