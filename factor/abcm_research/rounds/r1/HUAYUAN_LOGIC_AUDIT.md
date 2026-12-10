# 华源/东方原码 vs 我方 r5 实现 — 逻辑差异审计最终报告

> 范围: 只报流程/结构/机制差异, 参数差异一律不报; ALIGN_REPORT / 8-bug 清单 / 参数级已知项已过滤。所有断言带源码 file:line 或研报页/节证据; 材料内读不到的一律标"未见"。

---

## ① 一句话总览

**最大的结构性差异只有一个: 华源的终端因子是"LightGBM 树对跨数据集弱因子的短周期非线性再加权"(且分长/短双树), 我方终端因子是 alpha_mean 等权 —— 我方此前的"树实验判负"用的是与华源机制完全不同的树 (单数据集/单年窗/无 embargo/标签口径不同), 该判负结论不能外推。** 其余差异集中在: 树训练集 embargo、训练/早停双标签分离、多结构模型族集成、BASIC/Level2 异质信息管线、serving 更新粒度 (月/日 vs 年)。

---

## ②【专题】长树模型 vs 短树模型

### 定义 (代码证据, 非猜测)

**"长树/短树" = 在同一批 StyleNetNeo2 弱因子上训练的两套 LightGBM 树, 差异是树的训练窗类型 + 重训频率 + 配套的弱因子推理窗。** 与标签 horizon 无关、与 NN 权重无关 —— 两套树共用同一批 NN checkpoint (serial 与 serial3 的 MODEL_ROOT 逐行相同, :164/:179/:194)、同一标签列 `ret_10day(s)_neutral` (train_stylenet.py:19 / train3_stylenet.py:17, 按日截面 z-score)、同一 LGBM 超参 (仅 nthread 不同)。

| | 短树 `train_stylenet.py` | 长树 `train3_stylenet.py` |
|---|---|---|
| 重训频率 | **逐月** (:102) | **逐年**, 单模型预测全年 (:123) |
| 训练窗 | 前 **12 个月滚动窗** (:104-105) | ≤前一年末的**全部已加载历史** (:114-115) — 因输入文件覆盖仅回溯 11/9/4 年 (:57-82), 实为**封顶 11 年 (BASIC 9 / Level2 4) 的滑动长窗**, 非严格 expanding |
| embargo | 切掉训练集最后 12 个交易日 (:109-111) | 同 (:118-120) |
| 输出 | `StyleNet_Tree_Factor_Output` (:20, 无后缀), 按日落 csv (:132-133) | 同名目录加 `(LONG)` 后缀 (:18) |
| 弱因子输入 | 2 年短窗推理文件 (:40-56) | serial3 系生成的 `(LONG)` 长窗重推文件 (:75-79) |
| 标签文件 | `..._ALL_Since2016.parquet` (:69) | `..._ALL.parquet` (:85, 覆盖更早历史, 与长窗配套) |

**关键机制 — 长树为何需要单独的 infer 脚本**: 长树要求"当期年度 NN checkpoint 把过去 11/9/4 年历史**全部重新推理一遍**" (infer_weak_factor_stylenet_serial3.py:274 `infer_start_year = end_year - 11`; serial3v2.py:263-266 Level2=-4 / BASIC=-9), 保证树的长历史训练集特征与当期模型权重分布一致, 而不是拼接不同年份 checkpoint 的推理片段。短树只需 ~2 年窗 (serial.py:274 `end_year - 1`)。

### 7 脚本角色地图

管线顺序: (NN 训练在 ABCM 各目录) → serial 系 4 脚本 (弱因子推理导出) → train 系 2 脚本 (树训练) → multiseeds (seed 聚合)。

1. `infer_weak_factor_stylenet_serial.py` — 短窗 × 量价 3 频 (DAILY/WEEK/MINUTE, ASTGNN input_dim=6, 窗 T30/T150/T240), 导出 `all_factors` = 16 截面归一化 alpha + 16 截面归一化 beta = 32 弱因子/数据集/seed (:120-131, :232)
2. `..._serialv2.py` — 短窗 × Level2(input_dim=15) + BASIC(input_dim=19), ABCMASTGNN (:161-192)
3. `..._serial3.py` — 长窗 × 量价 3 频: 与 serial 唯一实质差异 = 推理起点 end_year-11 + 输出 `(LONG)` (:274, :249)
4. `..._serial3v2.py` — 长窗 × Level2/BASIC (:263-266)
   → 4 变体 = {短窗 vs 长窗} × {量价 3 频 vs BASIC/Level2} 的 2×2 矩阵; StyleNetNeo2 模型类代码四份逐字相同, "长短"完全编码在推理起点与目录后缀
5. `train_stylenet.py` — **短树**: 5 seed × 逐月 12 月滚窗 LGBM, 特征 = 5 数据集短窗弱因子 outer merge 160 列 fillna(0) (:37, :79, :84, :96); 保留每日 16:48 schedule 注释脚手架 (:145-148) — 曾有日更生产节奏意图
6. `train3_stylenet.py` — **长树 (LONG)**: 逐年长历史窗。SPEC §3 "train3=LONG 长历史训练"线索**验证成立并精确化**: "长" ≠ 标签更长, 长 = 树训练窗长 (封顶 11 年滑动) + 弱因子长窗重推理
7. `multiseeds_stylenet.py` — 仅对 **(LONG)** 树输出做逐日 5-seed 等权平均 (:9-10, :28-29) → `StyleNet_Long/data` 最终日度因子

**长树 × 短树的二次组合脚本: 材料内未见** (全 tmp/ grep `StyleNet_Tree_Factor_Output*` 仅上述 3 个脚本命中; multiseeds 只做 (LONG) 内 5-seed 平均)。短树的多 seed 聚合脚本也未见。**组合口径需向华源确认, 不得自行假设。**

### 在华源产线中的角色

树是**必经聚合环节** (研报 101 p4: 树 = 产线第三段"因子加权", "利用决策树对弱因子进行短周期非线性加权形成模型最终的个股得分"; 研报 81:351-352: 弱因子 OOS 满 1 年才入树): NN checkpoint → serial 导出弱因子矩阵 (注意: 导出的是 `all_factors` 弱因子而非 alpha_pred 合成分, serial.py:131,232) → 5 数据集 160 列进树回归中性化 10 日收益 → 逐日分数 csv → 5-seed 等权 → `StyleNet_Long` 日度因子 (即 `remote_hy_scores_v3` 类成品形态)。

### 我方缺口 (机制层)

1. **产线无树 stage-2**: 终端 = alpha_mean 等权 (tree_r4.py:208-253 cmd_formal)
2. **实验树也非长非短**: tree_r4.py:128-136, 172-173 恒为"oos=Y-1 单年窗 + 年度重训", 既非逐月 12 月滚窗也非长历史窗, 双轨概念完全缺失
3. **无 embargo**: 华源两树均裁训练集尾部 ~12 交易日 (见 ③-3), 我方 grep 零命中 — 机制缺陷
4. **无长窗重推理产物**: infer_r5.py 每年仅产 oos(Y-1)/serving(Y) 两段 (:4-5, :129-131), 长树的特征一致性前提不存在, 无法直接补建
5. **树特征形态**: 华源喂全部 16α+16β 截面归一化弱因子 (含风格 β 头); 我方 tree_r4 喂 16 alpha+16 risk 后 `_cs_normalize`, 大体对应, 但为单数据集独立树 + 树后等权 (:197-203), 华源是 5 数据集拼接进一棵树

### 最小实现方案

- (a) `infer_r5` 加 `--full-history` 模式: 每年 checkpoint 对 2017..year 全窗重推, 落 per-seed 弱因子 parquet (对齐 serial3 机制)
- (b) 树脚本加两种 mode: `short` = 逐月重训 + 滚动 12 月窗; `long` = 长历史窗至 `{year-1}1231`; 两者统一加"裁掉训练集最后 N=标签horizon+2 个交易日" embargo
- (c) 标签切换为 10 日中性化收益按日截面 z-score (SPEC §3 已有 [待审] 挂钩项)
- (d) 每 seed 独立训树 → 逐日 5-seed 等权 (对齐 multiseeds)
- (e) 长短两套**各自独立**评测 vs `remote_hy_scores_v3`; 长短组合方式源码未见, 组合口径 AskUserQuestion / 向华源确认

---

## ③ 逻辑差异清单 (核验后为准)

| # | 差异 | 类别 | 严重度 | 核验 | 证据 (华源 / 我方) | 影响 |
|---|---|---|---|---|---|---|
| 1 | **终端合成机制**: 华源以树 stage-2 (LGBM 非线性加权跨数据集弱因子) 为必经环节, 我方为 alpha_mean 等权 | 华源有我方无 | high | PARTIAL→修正后成立 | 华源: train_stylenet.py:37,79,84,96 (5 数据集 outer merge、fillna(0)、factor_* 160 列喂树) + :102-111 (按月滚 12 月窗重训+12 日截尾 — **修正**: "按月用过去一年 OOS 重估"的正确码证在此, 原引 81.txt:378-379 系 §2.3 maxic 打分口径, 张冠李戴); serial.py:131,232 (树吃 16α+16β 全部弱因子); multiseeds_stylenet.py:9-29 (5-seed 等权 → StyleNet_Long; **修正**: 其直接上游是 (LONG) 长树输出即 train3 产物); 研报 101 p4; 81:351-352。我方: tree_r4.py:208-253 (formal=alpha_mean, 无树) | 对多头 alpha 影响最大的单项结构差。华源终端分数 = 短周期重训树对弱因子时变有效性+非线性交互的再加权, 特征含 β/risk 头与 5 数据集拼接; 我方等权丢弃 risk 头信息与非线性组合能力。我方"树判负"的对照物机制不同 (单年窗/无 embargo/单数据集/标签不同), **不能外推为"华源式树聚合无效"** |
| 2 | **长/短双树机制**: 短树=逐月重训+12月滚窗, 长树=逐年重训+长历史窗+配套当期 checkpoint 长窗重推理; 我方仅单一"Y-1 单年窗年度重训"树 | 华源有我方无 | high | PARTIAL→修正后成立 | 见 ② 专题 (**修正**: 长树非严格 expanding 全历史, 实为封顶 11/9/4 年滑动长窗; 我方 infer 证据锚点为 infer_r5.py:129-131) | "长短"确指树训练窗双轨 (短抓近期时变, 长抓长期稳定)。我方双轨概念缺失, 且缺长窗重推产物使长树无法直接补建; 长短组合口径材料未见, 需向华源确认 |
| 3 | **树训练集尾部 embargo**: 华源两树均裁掉训练集尾部 ~12 交易日 (严格为保留倒数第 12 日, 裁 11 日, 覆盖 10 日标签前视窗); 我方树支路无任何裁尾, 存在训练→serving 泄漏 | 华源有我方无 | high | CONFIRMED | 华源: train_stylenet.py:109-111 / train3_stylenet.py:117-120 (`train[trade_date <= valid_dates[-12]]`, 自注释"切掉最后12天")。我方: tree_r4.py:130,173 (oos(Y-1 全年) join fwd_ret20, Y-1 末约 20 交易日标签窗延伸入 Y; grep embargo/裁尾零命中)。NN 侧已有等价防护 (train_r5.py:544-549, label_end≤上年末), 缺口仅在树支路 | 泄漏方向**有利于树** (高估样本内 + 抬高 serving 初段), 故修复后"树判负"方向上更稳、不被翻转; 但树实验指标数值被高估不可直接引用, 重启树线必须补 ≥20 交易日裁尾 |
| 4 | **双标签训练/评估分离**: 华源训练拟合 rank_cdf/专用训练列 (L1 形 R² loss), 早停换用 original 列 + 平方形 -R²; 我方训练与早停同标签同 L1 形态 | 机制不同 | medium | CONFIRMED | 华源: ABCM_DAY/train_abcm_daily.py:195-198 (train 列 5/10, eval 列 2/7), :818-826 (训练 L1 形) vs :878,897-905 (早停平方形, ss_tot=Σy²); ABCM_BASIC/train_abcmastgnn_gru985_incremental.py:212-215,224 (训练=rank_cdf 列, 验证/测试=original 列)。我方: train_r5.py:181-182,474 (单标签单口径); factor_r5.py:746-748,778-802 (L_r2 与 val_r2 同 L1 残差比、同一 fwd_ret) | "训练目标≠选型目标"构成隐式正则, 降低早停对训练目标过拟合的敏感度; 我方同口径早停倾向选中拟合训练目标最深的 epoch |
| 5 | **多结构模型族集成 + ZSCORE 层面整合**: 华源同数据集挂 ResnetABCM/GRUABCM/ASTGNN 多结构训练; 研报 83 结论 "每模型单独树加权成 zscore 后等权 **总体优于** 弱因子大拼盘进一棵树" (带"与加权模型强弱有关"限定) | 华源有我方无 | medium | CONFIRMED | 华源: ABCM_BASIC train:13 ("V1 ABCM V2 ASTGNN 共享数据标签对应"), :240-271 (三结构 models_config); 研报 83.txt:530-578 (§4.1-4.2 v0/v1 对比), 83:186-190 (p4 长短分工)。我方: train_r5.py:56-150,167 (变体全部=a6 架构, 仅消解实验) | 集成宽度: 华源 = seed×结构×数据集三维; 我方 = seed×特征集变体 (a6+a6f9), **缺结构维**。重启树线时整合层级选择有研报正面结论可依 |
| 6 | **BASIC/Level2 异质信息管线机制**: 市场级 FF3 序列 (SMB/HML/985_ret) 按 trade_date broadcast 为个股逐日特征通道; 基本面缺失按 (日期,行业) 组内中位数填充; Level2=15 纯 l2 因子无价格通道; 短史数据集不弃用而改专用 walk-forward (~3 年窗+独立 seed 组) | 华源有我方无 | medium | CONFIRMED | merge_industry.py:37-50,95-109 (10 基本面因子+行业+LOG市值); merge_volume.py:22-23 (市场序列仅按 trade_date merge = broadcast; 列名见 func_985_basic.py:45); data_preprocessing.py:96-102→:857→:449→:389-402 ((日期,行业) 中位数填充活跃路径); func_985_level2.py:23,45-49,15; train_abcm_gru985_l2_incremental.py:2032,2169-2181 (L2 专属 3 年窗+seed 组 [2022-2026], 对照 WEEK/DAY 9 年 BASIC 7 年)。我方: train_r5.py:145-152,206-208 (feat6=6 维纯量价, feat9 仅+3 日频列); exploration/ grep SMB/HML/l2c/行业中位数零命中 | 多频率缺口本身为已知现状; 本条报的是**可独立移植的内部机制**: 市场级序列作特征通道 / 行业内中位数填充 / 短史数据集改结构而非弃用。基本面+L2 占华源树特征 160 列中 2/5 数据集, 是与 v3 成品信息源差距的主体 |
| 7 | **serving/增量更新调度**: 华源训练管线内置推理日样本直通 (无标签特征行保留进 dataset.pt) + Incre 热启续训链 + 短树月度重训 (日更 schedule 脚手架); 我方年度硬切 + 离线批推理, 无**年内** (月/日粒度) 重训入口 | 机制不同 | medium | CONFIRMED | merge_ret.py:32-43 (cutoff 后 left join); train_data_prepare.py:80-84 (推理日样本跳标签剔除); train_abcm_daily.py:1296-1301 (test 对 date>last_label_date 先落因子再跳指标), :115,1947,2050-2055,2140-2156 (_Incre 热启链); train_stylenet.py:102-111 + :145-148 (日更 schedule 为注释脚手架); 研报 81:377-378 (加权模型每月重估)。我方: train_r5.py:775-776 (serving 年窗 1/1 硬切); infer_r5.py:115-159 (离线批推理); 月/日重训入口未见。**措辞收紧**: 年度 warm-start 我方也有 (train_r5.py:787-793), 华源独有的是年内增量运维模式 | alpha 权重对"近期有效性"的响应粒度: 华源 = 月 (乃至日), 我方 = 年; 年度切换日因子分布跳变且全年冻结 |

### 未核验 low 项简表 (证据已录, 未做二次回读核验)

| 差异 | 类别 | 证据 | 影响 |
|---|---|---|---|
| 训练样本留存取向相反: 华源极宽留存 (窗口内≥2 天即入样、缺日 NaN→0、不剔 ST/次新/长停牌) vs 我方多重过滤票池 | 机制不同 | ABCM_DAY/train_data_prepare.py:14,41-84; ABCM_Minute/train_data_prepare.py:44-50 / train_r5.py:317-323 | 华源模型见过极端样本的 NaN→0 编码形态, 我方对其 OOD; 主流票池影响有限 |
| seed 集成层级与量纲: 华源在最终产物层等权且 per-seed 因子已截面 zscore; 我方 formal 用未标准化 alpha_mean 直接均值, 且 calc()/formal 两条 serving 路径机制不一致 (rank_pct+5/5 硬要求 vs raw 均值+容忍缺 seed) | 机制不同 | multiseeds_stylenet.py:19-29; train_abcm_daily.py:1276-1369 / tree_r4.py:229-238 vs factor_r5.py:947-962 | 量纲不齐时单 seed 可主导; 产线口径不唯一, 审计需显式定 formal 为准 |
| 抗噪机制 (IFGSM 对抗训练正则 + KNN/LOF/iForest 异常信号特征): 研报披露有效, 华源交付码内未见, 我方无 | 华源有我方无 | 抗噪.txt:291-331,356-408,424-475,587-609; 交付码内对应实现未见 | 可选增强; 实施前先确认是否仍在华源生产口径 |

### 研报侧补充观察 (仅研报证据, 码级未核验)

- **标签可交易性**: label 起点必须 T+1, 隔夜收益不可得会把模型引向错误方向 (81.txt:537-560)
- **面板级全局 scaler**: 预处理参数由 2016 年前数据一次估计、全历史共用 (81:314-318; 91:382-385), 区别于滚动/逐位置 scaler
- **ABCM 双头+非对称图**: alpha 头 (无图) 与 risk 头 (非对称邻接 M1·M2ᵀ、对角置 0) 分开, 风险因子加换手惩罚 TO 项 (ABCM.txt:352-414); ABCM 用原始收益+模型内正交剥离风险, 放弃人工中性化标签 (ABCM.txt:310-312,401-405)
- **月频+基本面第二数据集** (ABCM2): 月频 K 线+长周期基本面单独训 8 风险因子并入日频, 大盘股增益显著 (ABCM.txt:423-431,663-666)
- **树阶段 double-ensemble 抗噪**: 仅提及方向, 未见实施细节 (抗噪.txt:236-237)

---

## ④ 华源产线全景 vs 我方产线全景 (文字版流程对齐)

```
华源:
  [数据] 5 数据集: DAILY/WEEK/MINUTE (量价6维×3频) + BASIC (10基本面+行业+LOG市值
         + 市场级 SMB/HML/985_ret broadcast 成个股通道) + Level2 (15个纯l2因子, 无价格)
         │ 宽留存: ≥2天入样, 缺日 NaN→0, 不剔 ST/次新; 基本面缺失=(日期,行业)中位数填充
  [标签] 训练列 (rank_cdf/专用) ≠ 早停列 (original) ≠ 树标签 (ret_10day(s)_neutral 日截面zscore)
  [训练] 每数据集 × 多结构 (Resnet/GRU/ASTGNN) × 5 seed; 年度 Incre 热启续训;
         L2 短史专用 3 年窗 walk-forward; 训练 L1 形 R² loss / 早停平方形 -R² (不同列)
  [推理] serial 系导出弱因子 all_factors (16α+16β 截面归一化) — 短窗2年 + 长窗(LONG)11/9/4年重推
  [聚合] ★ 树 stage-2 (必经): 5 数据集 outer merge 160 列 fillna(0) → LGBM 回归中性化10日收益
         短树 (逐月重训/12月滚窗) ∥ 长树 (逐年重训/长历史窗), 均 -12 交易日 embargo
         → 逐日分数 csv → 5-seed 等权 (multiseeds) → StyleNet_Long 最终日度因子
  [serving] 推理日样本直通训练管线 + Incre 续训 + 月度树重估 (日更脚手架)

我方 (r5):
  [数据] 单频 weekly 量价 6 维 (feat9 实验 +3 日频列); 多重过滤票池 (universe&~ST&~停牌&seasoning)
  [标签] fwd_ret20 单口径; 训练 = 早停同标签同 L1 形
  [训练] 单 a6 架构 (ResNet1D+biGRU+ASTGNN) × 5 seed (+a6f9 特征集变体); 年度 walk-forward
         warm-start; NN 侧有 label_end≤上年末防护 (树支路无)
  [推理] infer_r5 离线批推理, 每年仅 oos(Y-1)/serving(Y) 两段, 无长窗重推
  [聚合] alpha_mean 跨 seed 等权 + dataset zscore 等权 = 终端因子 (无树; 树实验判负但对照物机制不同)
  [serving] 年度硬切, 1/1 换 checkpoint, 全年冻结
```

对齐结论: 两边在 [训练] 段的 NN 主干 (多频量价 → GRU/ASTGNN 弱因子网 → 年度 walk-forward + 5 seed) 是同构的; 分叉发生在 **[聚合] 段 (树 vs 等权) 和 [serving] 段 (月/日 vs 年)**, 以及 [数据] 段的信息源宽度 (5 数据集 vs 1) 与留存取向。

---

## ⑤ 建议 Next Steps (按预期收益排序, 不下最终决定)

1. **复刻华源式短树 stage-2 并重评"树判负"结论** (预期收益最高): 按 ② 最小方案 (b)(c)(d) 实现短树 — 逐月 12 月滚窗 + embargo + 中性化 10 日标签日截面 zscore + 16α+16β 全弱因子入树 + per-seed 独立训树后等权 — 对照 alpha_mean 与 remote_hy_scores_v3 评测。理由: 这是对多头 alpha 影响最大的单项结构差, 且现有判负证据无效 (机制不同 + 存在有利于树的泄漏)。
2. **先行修复 tree_r4 泄漏** (低成本, 独立于是否重启树线): 树训练集补 ≥20 交易日裁尾, 修正历史实验数值口径, 防止旧结论继续被引用。
3. **补长窗重推理 + 长树**: infer_r5 加 `--full-history`, 再建 long mode 树; 长短组合口径**先 AskUserQuestion / 向华源确认** (源码未见, 不得自行假设)。
4. **BASIC/Level2 信息源机制移植评估**: 三个可独立移植的机制 — 市场级序列 broadcast 成特征通道、(日期,行业) 中位数填充、短史数据集专用 walk-forward — 作为向 5 数据集靠拢的第一步 (信息源差距的主体在此, 但工程量大, 建议先做 1-3 验证树聚合收益后再投入)。
5. **双标签训练/评估分离实验**: train_r5 早停改用与训练不同的标签列/损失形态 (对齐 #4 机制), 单变量消解验证隐式正则收益。
6. **serving 粒度升级**: 树 stage-2 落地后, 把树重训粒度设为月 (华源口径), NN 保持年度 — 树层的月度响应即可覆盖大部分时变性捕捉需求, 成本远低于 NN 月度重训。
7. **结构族集成 (ZSCORE 层面整合)**: 若 1/3 验证树聚合有效, 再加第二结构模型族并按研报 83 v1 方式整合 (每模型单独树加权成 zscore 后等权); 注意该结论带"与加权模型强弱有关"的限定。
8. **low 项与研报补充项确认**: 宽留存取向、seed 集成量纲统一 (calc/formal 双路径口径收敛)、IFGSM/异常信号是否仍在华源生产口径 — 与华源沟通时一并确认。

---
> 生成: 2026-07-01 深读 workflow (13 agents, 逐条对抗核验); 材料=tmp/ABCM 全5目录+tmp/树模型 7脚本+东方研报11篇 vs exploration/{factor,train,infer}_r5.py+tree_r4.py
