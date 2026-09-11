# SPEC — abcm_research (华源 V3 复现与超越)

> **SPEC 版本**: `1.8.2` (2026-09-11) — **R6 成长倾斜 + Stage-2 树探索完成** (§3.3B 口径 / §7.1D 四池结果)：承接 R5 的负面结论 (全剥十风格+行业后 IC 0.135→0.118、多头年化 14.58%→11.31%, 机制是剥离维与模型的量价输入同源), R6 改为**只剥质量 (PB-ROE) 与红利 (股息率) 两维**, 成长/市值/行业及其余量价派生风格全部保留, 让因子自然向成长倾斜; 并改用**秩空间回归** (先 rank_cdf 后取残差, 与 R5 顺序相反), 把剥离维的残余秩相关由 ±0.067 压到 ±0.008。单 seed 990203、weekly 单路、2018–2026、featurize 单张 4090，对照 R5 (同 seed 同代码路径) 与 R3 weekly。R5 口径 (§3.3A) 原样保留供对照。这是对 §3.1「原始收益、不中性化」的**用户裁决偏离**，只在 R5/R6 内生效；r1–r4 的原始收益口径一律不变。
>
> **上一版 (1.6.2/1.6.3) 摘要**: — R4 Weekly `8α+8risk` 已完成并通过与 R3 Weekly 的受控消融；本轮在不重训 Weekly 的前提下，把同一“仅头宽 16/16→8/8”变体扩展到 Daily 与 Intraday，并在三路齐备后分别构建华源源码语义的 SHORT 与 LONG 五 seed 树聚合。四卡分属两个独立执行面：资产 001 的 ECS 只负责进入 2×H20 GPU Pod，资产 002 直接进入 2×RTX PRO 5000 物理机；两端只通过同一根挂载 `/lakebase` 交换代码、状态与产物。Daily 前四个 seed 一卡一链实测两类硬件的 epoch 吞吐、显存和利用率，再按实测容量调度余下链；不得改变算法、batch、FP32、年度窗口或 seed 串行语义。Stage-2 必须由 R4 专用 GPU/ECS 编排进入，禁止复用会启动 server/core40 的 R3 wrapper；R3 label cache 只读，旧 manifest 所需的逐数组重算身份证明只能写入 R4 reference namespace，不得回写 R3。

> **用途**: 人与助理在动代码之前对齐逻辑的合约文件。
> **定位**: 本项目是 `xlstm_factorvae_multifreq` r1→r6 六轮消解的**统一收束续作** — 历史消解过程全部固化为 [ABLATION_MAP.md](ABLATION_MAP.md) (假设条件 × 报告实验痕迹 × 消融路径), 本 SPEC 只保留**当前定型基线的干净参数空间**。研究目标 = **复现并超越华源 v3** (`remote_hy_scores_v3`)。
>
> **★ BaseFactor 注册字段 (必填, 与 factor_r1.py Factor 类一一对应)**:
> - **factor_code**: `ABCM_RGRU_COMBINED`
> - **factor_name**: `ABCM式GRU深度学习合成因子`
> - **author**: `panyue`
> - **version**: `1.0.0-r1-seq150-baseline`
> - **category**: `other`
> - **market**: `CN_STOCK`
> - **frequency**: `D`
> - **description**: `weekly/daily/intraday 三路 faithful ABCM 各导出 16α+16risk 弱因子，并行评估 server 单树与华源 LONG 五树集成的日频深度学习合成因子`
>
> **★ SPEC 独有字段**:
> - **来源类型**: `self_built`
> - **来源报告**: `华源/东方 ABCM 生产源码 tmp/ABCM + 东方证券 AI 量价系列 + 华源深度学习因子周报`
> - **文献ID**: `self_built_abcm_research`
> - **因子族**: `nn_multifreq_alpha`
> - **风格预分类**: `multi_frequency_deep_alpha`
> - **架构路径**: `multi_stage` (r3 = 三路 Stage-1 + 两套并列 Stage-2 源码语义；standard 升格须等本轮统一回测与 align 裁决)
> - **start_date_repro**: `2018-01-01`
> - **end_date_repro**: `2026 pack 实际水位` (正式输出不得晚于 checkpoint serving_end、pack 水位或任一比较候选水位)

## 1 来源

**研究主体**: 华源证券金工团队 (原东方证券, 杨怡玲/陶文启) 的深度学习选股产线。方法论奠基于东方"因子选股系列/DFQ" (2023-2025), 产品化为华源 Score_v0~v4style 因子族 (2026)。完整时间线见 [华源金工深度学习研究时间线.md](华源金工深度学习研究时间线.md)。

**复现权威链 (用户 2026-07 裁定, 不可变更)**按阶段拆分：Stage-1 以已验证重构 `tmp/abcm_server` literal runtime 为当前权威；Stage-2 同时保留两条源码事实源——`tmp/abcm_server/trainers/aggregation.py` 的“seed-average weak → 固定 seed=42 单树”，以及 `tmp/树模型/train3_stylenet.py + multiseeds_stylenet.py` 的“每 seed 当期 checkpoint 长窗重推 → 每 seed 一树 → 五树均值”。两者存在非线性聚合顺序与历史特征分布的算法语义差异，必须用不同 variant 名并列报告。当前只有 weekly/daily/intraday 三路，因此两条 Stage-2 都是原五路产线的 **96 维三路投影**，不得宣称完整复现 V3。

**对比锚**: standard factor **`REMOTE_HY_SCORES_V3`** (third_party_score; code `.data/factor/code/other/remote_hy_scores_v3/v1`, score 2017-12-29→2026-06-24)。任何面向最终升格的变体判定必须与 v3 做**同日期、同股票交集 (fair universe)** 对比；§7.1A 的 R4/R3 头宽受控消融是局部结构实验，只以 R3 Weekly 为直接基准，待头宽裁决后再进入最终 v3 比较。

**r1 基线** (= 旧线 r6 定型变体 `weekly_r6_seq150`, 2026-07-03~07-05 训练, 2026-07-07 迁移):

| 口径 | 区间 | seq150 (r1 基线) | 聚合周K旧基线 | v3 (目标) |
|---|---|---|---|---|
| 月度 top5% 多头 (GROSS) | 2018-2025 | 6.127 | 6.606 | 14.792 |
| 月度 IC20 / ICIR / 胜率 | 2018-2025 | 0.1233 / 1.346 / 0.906 | 0.1185 / 1.202 / 0.865 | 0.1538 / 1.683 / — |
| 周度 top5% 多头 (GROSS) | 2018-2025 | 12.147 | 10.301 | 32.765 |
| 周度 IC5 / ICIR | 2018-2025 | 0.1059 / 1.019 | 0.0938 / 0.858 | 0.1321 / 1.164 |

**基线判定**: seq150 (150 日原始日线不聚合) IC/ICIR/胜率月周全面优于聚合周K表示, 坐实"数据层聚合丢信息" (唯一源码坐实的结构偏离, 已修复)。**v3 剩余领先归因 = Stage-1 多样性** (华源 5 数据集 × 多结构族 × 树聚合 160 列 vs 我方单数据集单结构 12 列), 该归因经华源式短树复刻判负实验对抗验证 (见 ABLATION_MAP §C7/§D)。

**依赖报告/材料** (实验痕迹逐条溯源见 ABLATION_MAP):

| 材料 | 类型 | 依赖内容 | 已读状态 |
|---|---|---|---|
| `tmp/ABCM` (ABCM_DAY/WEEK/Minute/BASIC + train/stats/func985/merge 系) | **生产源码 (权威)** | 编码器/损失/超参/数据管线/universe/标签的最终裁决 | 已逐行审计 (rounds/r5 两份审计, 已随迁移引用) |
| `tmp/树模型` (serial 系 4 + train 系 2 + multiseeds, 共 7 脚本) | **生产源码 (权威)** | 长/短双树 stage-2、弱因子导出、embargo、seed 聚合 | 已逐行审计 |
| manual_20260331_2b4851 基于循环神经网络的多频率因子挖掘 (2023-06) | 研报 | day/ms 维度、训练窗、优化器、early stop、标签 | 已读 |
| manual_20260331_fc35c5 基于残差网络的端到端因子挖掘模型 (2023-08) | 研报 | week 5 日矩阵、msnew 半小时矩阵、ResNet+RNN | 已读 |
| manual_20260331_085dd6 基于抗噪的 AI 量价模型改进方案 (2023-12) | 研报 | IFGSM、异常信号、week/day/ms/l2 框架 | 已读 |
| manual_20260331_72f449 自适应时空图网络周频 alpha 模型 (2024-02, 系列101) | 研报 | ASTGNN 图结构、评价口径、树=产线第三段 | 已读 |
| manual_20260331_c6a1c3 ABCM (2024-11) | 研报 | α/β 三分解、原始收益标签、双头非对称图 | 已读 |
| manual_20260331_3d5b0d 周频量价指增模型 (2022-03) | 研报 | 30 日窗、rawbar、5 seed、预处理统计量 | 已读 |
| local_pdf_20240815_dfq_xgb DFQ-XGB (2024-08) | 研报 | 两阶段 XGB、5/10/20 滚动统计 | 已读 |
| local_pdf_20250219_dfq_factorvae_pro DFQ-FactorVAE-pro (2025-02) | 研报 | Feature Mask/Reconstructor、VAE/EnvVAE 协同 | 已读 |
| 系列 83 多模型学习量价时序特征 (2022-06) / 系列 91 / 99 异构图 / 81 | 研报 | 多结构族 zscore 整合、异构图三关系边 | 审计引用页已读 |
| 华源《深度学习因子周报》(2026-05-11 起) | 周报 | Score_v 族跟踪口径 (中证全指/300/500/1000) | 已读 (时间线) |

**r2 立项 (2026-07-07 用户批准, ABLATION_MAP §D0 忠实复刻包)**: 变体 `weekly_r2_faithful`, 严格按 `tmp/abcm_server` (已验证复现) week 路口径构建, 计划上传 aliyuncs GPU 集群训练 (集群未开机, 先构建+打包)。r2 口径与 §3 基线表的全部差异以 [rounds/r1/ABCM_SERVER_DIFF.md](rounds/r1/ABCM_SERVER_DIFF.md) §2 为准, 要点: (N,30,6,5) 块图像 + 无 BN/ELU/valid ResNet + GRU30 out[:,-1] 无 proj + 16α16risk 截面 zscore 头 + risk 空间 ASTGNN + 忠实 init (GRU 正交/头 xavier/conv kaiming) + rank_cdf(10/20) 双标签 + raw fwd20 平方形 R² 早停 (val 裁尾) + 均值中心 MeanAD 7.5 位置级 scaler (≤2016) + vwap=(O+H+L+C)/4 + turnover=成交额/流通市值 + 宽留存 (上市≥2 日/窗口有效≥2 日/不剔 ST 停牌) + 训练窗 10 年 + 全程 fp32 + seeds [990203,3407,1729,1447,42] + 无早停 warmup。**唯一有意偏离**: val 早停目标 y_eval(fwd20) 中 `label_end` 越过 val 年末的样本置 NaN (可信源 valid[:-12] 残留 ~9 日探入 serving 年, 违反平台前视纪律 §9; 影响仅早停样本集少约 9 个截面)。

**2026-07-10 literal runtime 复审与 r3 立项 (用户本次指令授权)**:

1. r2 已训包的模型、损失、标签、scaler 与 week 图像张量均和 `tmp/abcm_server` 一致；模型映射权重后 forward 四个核心输出逐位相等，组合损失四项逐位相等。
2. 但 server 的 week/day 训练实际不消费 `WeekCrossSectionDataset` 的 `listed>=2/window>=2` mask，而是复用主路 `base.mask = finite(y_neu_knn240) & feat_day_available`；r2 已训包使用 `finite(rank_cdf10) & listed>=2 & week_window>=2`。这会把新股/缺史股准入从约 241 日降到第 2 日，属于系统性算法语义差异，现有权重不可后处理修复。
3. server 训练链从 serving year 2017 冷启动，再令 2018 承接 2017 最优权重；r2 从 2018 冷启动，整条年度 warm-start 轨迹不同。
4. 因此新建 `weekly_r3_server_aligned`：不得 warm-start r2；必须从 2017 冷启动、同 seed 年份升序串训；训练准入复制 server literal runtime。平台仍保留一个有意偏离：val 早停 raw20 的跨 serving 年 9 个截面置 NaN。
5. 用户同时批准在 r2 训练器中实现 `daily_r2_faithful` 与 `intraday30m_r2_faithful`；二者沿用同一 loss/年度调度/P14 工程契约，路径差异以 §3.0 为准。
6. server 的 KNN240 相关序列来自 pandas `close.pct_change()`（缺失收盘先前值填充），主路准入来自 6 维 `feat_day` 在逐字段 `ffill(limit=5)`、固定参考期标准化及 NaN→0 后的“末日任一维非 0”。r3 必须复制这两个停牌/缺失语义，不得以原始当日 close 是否有限近似。
7. 2026-07-11 用户明确 r3 阿里云训练范围为 `weekly` / `daily` / `intraday` × 5 seeds。三条路径均落 `rounds/r3/`，variant 分别为 `weekly_r3_server_aligned` / `daily_r3_faithful` / `intraday30m_r3_faithful`；daily/intraday 的 r3 命名表示本轮 clean-start、指纹与完整性门控升级，算法 recipe 不变。15 条 seed 年链必须在 2×H20 上显式绑卡。2026-07-12 用户进一步明确每张卡同时运行 2 条 seed 年链（共 4 个训练进程）；四个 worker 的 `(path, seed)` 所有权必须互斥，同一 seed 内 2017→2026 仍严格升序串训，禁止同一 checkpoint 被两个 worker 同时写入。

**2026-07-15 R4 立项（用户授权，2026-07-20 扩围）**：`rounds/r4/` 的 `weekly_r4_alpha8_risk8` 已完成。2026-07-20 用户进一步授权同轮新增 `daily_r4_alpha8_risk8` 与 `intraday30m_r4_alpha8_risk8`。每条 R4 path 与同 path R3 的唯一算法语义差异均是 `alpha_count=8` 且 `risk_count=8`，所以 `score=mean(alpha8)`，weak 从 `alpha16+risk16=32` 维改为 `alpha8+risk8=16` 维。输入 pack、literal availability、KNN240、标签、损失权重、GRU/ResNet、初始化、10 年 train + 1 年 val、val 裁 12、Adam、clip、200 ep、patience、batch=1、FP32、五个 seeds、2017 冷启动与年度 warm-start 全部逐项继承对应 R3 path，禁止借 R4 改动。三条 path 都是 clean chain：不得读取或形状匹配加载 R3/R2 checkpoint/resume；已完成 Weekly 只读保留，不因扩围重训。

三路齐备后构建两条**独立**华源树候选：`huayuan_short_ensemble` 为每 seed 逐月重训、过去 12 个月滚动训练窗的 SHORT 树；`huayuan_long_ensemble` 复用 R3 已实现的“当期 checkpoint 重推 `[Y-11,Y]`、逐年长窗训练”LONG 树；两者都消费三路 16 维 weak（合计 48 维）、每 seed 独立树、源码字面 embargo，最终五 seed 预测算术平均且不再 zscore。材料内没有 LONG×SHORT 二次组合源码，因此本轮只分别产出和评价两条候选，禁止擅自再做二者加权。

**是否废弃**: 否。

## 2 经济逻辑

量价时序包含收益形成过程在不同时间尺度上的投影。本基线用 150 个交易日的原始日线序列 (不做任何数据层周化聚合, 保留周内日线形态) 作为单一信息载体: ResNet1D 前端做多尺度局部形态提取, 双向 GRU 汇聚窗口内序列上下文 (窗口内全为 ≤T 历史, 无未来信息)。

ABCM 框架的核心经济假设 (源码/研报一致): 个股收益可分解为 `Ret = α + β + ε`; alpha 头直接吃个股自身序列表征 (特质信息), risk 头经 ASTGNN 截面交互吸收系统性/风格共动; 联合损失让 alpha 学方向 (MSE)、alpha+risk 共同学解释力 (R², 神经版 Barra)、因子间正交 (L_orth) 剥离冗余 — 用**原始收益标签 + 模型内正交剥离**替代人工中性化标签。r3 先保留每路 `alpha_mean` 五 seed 等权作为可解释的 Stage-1 路径因子，再让树学习三路 96 个弱因子的非线性交互；两套树的差异只发生在 seed 聚合顺序与历史重推方式，不改变 Stage-1 权重。

失效条件:

- 交易制度/流动性结构变化使历史量价形态失稳。
- 单数据集单结构的信息上限: 与 v3 的差距主体来自信息源宽度 (5 数据集 vs 1), 不扩展 Stage-1 多样性则 gap 不可关闭 (ABLATION_MAP §D)。
- 训练资源不足导致并发过高、口径漂移或 loss 发散。

## 3 参数词汇表

> 来源标记: `源码:行号` = tmp/ABCM 生产源码坐实 (权威, **勿再动**, 完整证据表见 ABLATION_MAP §A); `📖 报告` = 研报页; `[消融胜出 rN]` = 我方实验裁决; `[用户裁决]` = 用户批准口径/偏离; `[假设]` = 待证; `[工程]` = 不影响研究口径。
>
> ⚠️ **2026-07-07 差异终审**: 经已验证复现 `tmp/abcm_server` 对拍 ([rounds/r1/ABCM_SERVER_DIFF.md](rounds/r1/ABCM_SERVER_DIFF.md)), 本表多项已被裁定为**对可信源的偏离** (训练窗 9→应 10 年 / median-MAD→应均值 MeanAD / 真 vwap→应 (OHLC)/4 / turnover 分母总市值→应流通市值 / raw fwd20 单标签→应 rank_cdf 10/20 双标签 / 块图像消费 / 头部截面 zscore / 忠实 init 等)。**本表仍如实描述 r1 已训基线, 数值不改**; 修正统一由 r2 忠实复刻包承载 (ABLATION_MAP §D0, 立项前须用户批准 + bump SPEC)。

### 3.0 r2/r3/r4 faithful family 覆盖表 (优先于下方 r1 参数表)

| path / variant | 输入张量 | 相对归一与 scaler | ResNet | 训练准入 |
|---|---|---|---|---|
| `weekly_r2_faithful` / `weekly_r3_server_aligned` | 150 日分成 30 个 5 日块，`(N,30,6,5)`；通道 `[high,open,low,close,vwap4,turnover]` | 5 价格通道除 150 日窗末 close；`(150,6)` 均值中心 MeanAD±7.5、clip 后 zscore，anchor `<2017-01-01` | valid k3→k3 + shortcut k5，宽 5→1 | r3: `finite(y_neu_knn240) & feat_day_available` |
| `weekly_r4_alpha8_risk8` | 与 `weekly_r3_server_aligned` 逐位相同 | 与 R3 weekly 逐位相同 | 与 R3 weekly 逐位相同 | 与 R3 weekly 相同；alpha 与 ASTGNN risk 输出维度均改为 8 |
| `weekly_r5_barra_neutral` | 与 `weekly_r3_server_aligned` 逐位相同 | 与 R3 weekly 逐位相同 | 与 R3 weekly 逐位相同 | R3 weekly mask **再 AND** `finite(cne5_exposure)`；头宽保持 16α+16risk；**三个标签全部换成 CNE5 中性化残差** (§3.3A) |
| `daily_r2_faithful` / `daily_r3_faithful` / `daily_r4_alpha8_risk8` | 30 日分成 6 个 5 日块，`(N,6,6,5)`；字段同 weekly | 5 价格通道除 30 日窗末 close；独立 `(30,6)` 同款 MeanAD scaler | 与 weekly 同一块 | `finite(y_neu_knn240) & feat_day_available`；R4 仅头维改 8/8 |
| `intraday30m_r2_faithful` / `intraday30m_r3_faithful` / `intraday30m_r4_alpha8_risk8` | 30 日序列，每日 8 个 30m bar，`(N,30,6,8)`；通道 `[high,open,low,close,amount,vwap]` | OHLC/vwap 除前一交易日分钟末 close；amount 除日频流通市值；`(30,6,8)` 混合式 `median ± 7.5·median(|x-mean|)`，clip 后 zscore，anchor `<2017-01-01` | Conv334: valid k3→k3→k4 + shortcut k8，宽 8→1 | 主路 mask 再 AND 样本日 8 个 minute close 全 finite 且非 0；R4 仅头维改 8/8 |

faithful family 的共享语义：双向 GRU64×2、`out[:,-1]`、无 proj、alpha/risk 截面 zscore、risk 空间 ASTGNN、忠实 init、`rank_cdf(fwd10)` MSE + `rank_cdf(fwd20)` L1-R² + 0.5 orth、raw20 L2-R² 早停、10 年 train + 1 年 val、val 裁 12、Adam 1e-4、clip15、200 ep、patience20、fp32、5 seed。r2/r3 的头维度为 16α+16risk；R4 同时把 alpha 与 ASTGNN risk 头改为 8，因而 weak=16。

R5 (`weekly_r5_barra_neutral`) 继承 R3 weekly 的全部共享语义与 16α+16risk 头维度，**唯一算法差异是三个标签的取值口径**：`fwd10 / fwd20 / raw fwd20` 三者先各自做 CNE5 风险中性化取残差，再进入原有的 `rank_cdf` / 早停通路 (§3.3A)。损失函数形式、优化器、早停规则、warm-start 年链、精度与 pack 几何全部不变。R5 为单 seed 实验轮次，不做 5 seed 集成，也不进 Stage-2 树。

`y_neu_knn240` 的**数值**不进入 NN loss；server literal runtime 只借其非空性做训练样本 availability。严格定义为过去 240 日收益完整、相关最高 30 个同伴可形成非退化 fwd10 横截面、且本股 fwd10 有效。训练/验证/推理 mask 必须分离：训练用该 availability；验证额外 AND `finite(raw_fwd20)`；serving 只能用截至 T 的 feature eligibility，严禁读取任何 forward label。

缺失值的 literal 细则：KNN 相关用的日收益显式等价于 `close.ffill().pct_change(fill_method=None)`；`feat_day` 六字段 `[open,high,low,close,volume,turnover]` 各自 `ffill(limit=5)` 后按 `<2017-01-01` 的均值中心 MeanAD±7.5 做固定标准化，末日任一标准化维非 0 才满足主路特征准入。weekly/daily 图像本身仍保留原始 NaN，并只在路径 scaler 后填 0。

### 3.1 数据表示

| 参数 | 当前值 | 单位 | 约束 | 来源 | 影响 |
|---|---:|---|---|---|---|
| `seq_len` | `150` | 交易日 | 数据层**不聚合**周K | 源码 func985.py T=150 + [消融胜出 r6: seq150 全面>聚合周K] | 输入 [N,150,6] |
| `d_in` | `6` | 维 | 纯量价, 禁基本面 | 源码 train_data_prepare.py (rawbar 6 列) | p_open/p_high/p_low/p_close/p_avgprice/turnover |
| `price_norm` | `÷ 窗口末日 last_close` | - | 5 价格列统一 | 源码 train_data_prepare.py:55,63 | 相对价格形态 |
| `turnover_repr` | 日频原值 | - | 不做块内求和 | 源码 (weekly 数据层不聚合的推论) | 第 6 通道 |
| `scaler` | `(150,6)=900 维位置级 median±7.5·MAD 截尾 + zscore` | - | 逐位置, 非 per-feature | 源码 stats.py (900 维方案, K=7.5) | 预处理 |
| `preprocess_anchor` | `2005-2016 全样本` | - | 不含回测期 | 源码 stats.py + 📖 2022-03 p5 | scaler 拟合窗, 防前视 |
| `fillna_value` | `0` | - | scaler 后填 | 源码 + 📖 2023-06 p8 | 缺失处理 |
| `history_window_bars` | `3000` | bar | 不得因数据缺口下调 (P13) | [继承旧线口径] | matrix 拉取窗 |
| `universe` | 逆向 v3 规则: 非科创满 1 年 + 科创 (2025 前满 2 年/2025 起满 1 年) + 剔 ST/停牌 | - | 训练与评价一致 | [用户裁决, 验证 v3 97-100% ⊂ 规则] | 训练样本池; ⚠️ 华源实际宽留存 (≥2 天入样/不剔 ST), 为开放消融 ABLATION_MAP §D5 |
| `label` | 连续 `fwd_ret20 = adj_close.shift(-21)/adj_close.shift(-1) - 1` 截面 zscore (仅 L_mse 内) | - | **原始收益, 不中性化** (r1–r4 恒定; **r5 例外见 §3.3A**) | 源码 + 📖 ABCM p7 (原始收益标签原则) | 训练目标 |

### 3.2 编码器 (定型骨架, 源码对齐 + 悬案近似)

| 参数 | 当前值 | 约束 | 来源 | 影响 |
|---|---:|---|---|---|
| `encoder_type` | `gru` (ResNet1D+双向GRU) | xlstm 备选已判负 | 源码 ResnetABCMModel + [消融胜出 r1-r4: GRU 稳胜 xLSTM] | 循环核心 |
| `resnet_out_channels` | `16` | >0 | 源码 models_config | ResNet1D 前端输出通道 |
| `resnet_blocks` | `2` (stem Conv1d 6→16 + 2 残差块 Conv-BN-ReLU) | **悬案近似** | `_models.py` 未拷入; 📖 2023-08 图2 示 ELU 单块无 BN → ABLATION_MAP §B2 | ResNet 内部结构 |
| `rnn_hidden_dim` | `64` | >0 | 源码 (hidden 64) | GRU 隐层 (输出 128=64×2, proj 回 64) |
| `rnn_layers` | `2` | >0 | 源码 | GRU 层数 |
| `bidirectional` | `true` | 窗口内 ≤T 无泄漏 | 源码 config bidirectional=True | 双向 GRU; 池化取 h_n 末层双向拼接 (8-bug 修复 #5) |
| `gru_dropout` | `0.1` | [0,1) | 源码 | 层间 dropout |
| `n_alpha` / `n_risk` | `6` / `6` | 对称 | 源码 16/16; [消融胜出: a6 > 16头基线, 用户批准偏离] | 因子头数 |
| `risk_head` | `astgnn` (非对称 `m1·m2ᵀ`, **去自环** + 图外残差) | 自环处理为**悬案** | 源码 ABCM 单头非对称图; 📖 99/101 旁证倾向保留自环 → ABLATION_MAP §B1 | 截面交互, 只进 risk 路径; alpha 头吃原始 emb |
| `alpha_head_bn` | 裸 Linear (无逐因子 BN) | **悬案** | 📖 ResNet 图6/91 图4 示 FC→逐因子BN → ABLATION_MAP §B3 | alpha 头结构 |

### 3.3 损失与口径 (定型 recipe, 变体名绑定)

| 参数 | 当前值 | 约束 | 来源 | 影响 |
|---|---:|---|---|---|
| `L_mse` | `F.mse_loss(alpha_mean, zscore(fwd20))` | 标准 MSE (r5 加权方案判负) | 源码 train_abcm_week.py:793,802-813 | alpha 学方向 |
| `L_r2` | **L1 相对残差** `Σ\|resid\|/Σ\|y\|`, 回归列 `[1, alpha_mean, 6risk]` | 平方版被源码注释弃用 | 源码 :794,819-833 | alpha+risk 学解释力 |
| `L_orth` | `0.5·mean(corr²)`, 作用**全 12 因子含对角** | λ_orth=0.5 | 源码 :851-855 | 因子正交 |
| `rankic_weight` | `0` (L_rankic 关) | 参数化保留, 实验分支可开 | [用户裁决 2026-06-26 B] | 定型口径 |
| `turnover_penalty` | 无 | 源码 λ_to=0 恒不生效, 等效 | 源码 :111,871 | — |
| `short_horizon` / `long_horizon` | `20` / `20` (短=长) | 源码双 horizon 具体天数不可得 | [用户批准偏离; sh10 已测: 月负周胜 → ABLATION_MAP §C5] | 标签窗 |
| `val_metric` | `r2` (早停 −R²) | 与源码 eval 分支一致 | 源码 :884-919 (total_loss=−r_square) | 早停选型 |
| `train_eval_label_split` | 无 (训练=早停同标签同 L1 形) | ⚠️ 源码为**双标签分离** (训练列≠早停列, L1 形≠平方形) | 源码 ABCM_DAY :195-198,818-826,878-905 → 开放消融 ABLATION_MAP §D4 | 隐式正则 |
| `losscfg_binding` | 口径绑定变体名 (`_losscfg_for`: `*_r1/*_r5/*_r6` → rw0/val_r2/short20) | 杜绝 launcher 丢 flag 口径漂移 | [8-bug 修复 #1, 2026-06-28] | 训练入口权威 |

### 3.3A R5 CNE5 中性化标签 (仅 `weekly_r5_barra_neutral` 生效)

> **[用户裁决 2026-09-08]** 本节是对 §3.1 `label = 原始收益, 不中性化` 与源码 / 📖 ABCM p7
> 「原始收益标签原则」的**显式偏离**，只在 R5 变体内生效，不回写 r1–r4，也不改变 faithful
> family 的既有定义。立项动机：用监督方式先剥离人工定义好的风险，让网络的表征容量集中在
> 风格与行业之外的 alpha 上，而不是把解释力花在已知可被线性对冲掉的暴露上。
>
> ⚠️ 历史对照：r3 曾因 agent **擅自**把原始收益中性化而被判为复现偏差 bug。本轮的区别在于
> 它是用户主动立项的受控实验、独立 namespace、且不声称是华源复现——**不得**因为 R5 存在
> 就放宽 r1–r4 任何一轮的原始收益口径。

**风险因子集** (用户选定 MSCI 官方口径，非供应商近似):

| 成分 | 来源 | 维度 |
|---|---|---:|
| 截距 (等价 CNE5 country 因子，raw `country` 列恒为 1.0) | 回归常数列 | 1 |
| CNE5 十大风格暴露 | `mkt_cn_eq_stock_barra_cne5_1d_{beta,momentum,size,earnings_yield,residual_volatility,growth,book_to_price,leverage,liquidity,non_linear_size}` | 10 |
| CNE5S 官方行业哑变量 | `mkt_cn_eq_stock_barra_cne5_1d_industry` 的 32 类编号 one-hot | 32 |

截距与 32 个行业哑变量满秩共线 (行业哑变量按行求和恒为 1)。**不做任何 drop-one 或约束改写**，
直接用 `lstsq` 最小范数解 —— 拟合值与残差对该共线唯一，共线只影响系数不影响标签。

**中性化定义** (逐交易日截面，`t` 为信号日):

```text
X_t      = [1 | 10 风格暴露(t) | 32 行业 one-hot(t)]     # 全部取 t 日暴露
resid(y) = y_t − X_t · lstsq(X_t, y_t)                   # OLS 残差
```

暴露取 **t 日值**而非滞后值：标签本身是 `t+1 → t+21` 的未来收益，用 t 日收盘后即可得的暴露
不构成前视。matrix 四节 `.md` 中「日度传导须滞后一个交易日」的告诫针对的是把暴露当特征直接
喂进当日信号，与本处标签侧回归无关。

**三个标签的变换** (顺序 = 先回归取残差、再做原有秩变换，用户 2026-09-08 选定):

| 标签 | r3 口径 | R5 口径 | 消费位置 |
|---|---|---|---|
| `y_mse` | `rank_cdf(fwd10)` | `rank_cdf(resid(fwd10))` | `L_mse` |
| `y_rsq` | `rank_cdf(fwd20)` | `rank_cdf(resid(fwd20))` | `L_r2` (L1 相对残差) |
| `y_eval` | `raw fwd20` | `resid(fwd20)` (raw 残差，不做 rank_cdf) | 早停 L2-R² |

先残差后秩变换的理由：`rank_cdf` 的作用是把收益压成 (0,1) 均匀分布做分布稳健化，剥离风险应
作用在**经济量 (收益) 本身**上；若先秩变换再回归，剥离的是排名而非收益，残差也不再均匀分布，
与源码 `rank_cdf` 的设计意图脱钩。

**训练准入**：R3 weekly mask (`finite(y_neu_knn240) & feat_day_available`) 再 AND
`finite(10 风格) & finite(industry)`。验证态额外 AND `finite(resid(fwd20))`。

**★ 回归拟合样本域 = 训练准入域** (2026-09-08 修正, 本节最关键的实现约束):

逐日 OLS 必须**只在训练准入域内拟合**, 不得在更宽的样本 (如「全部有暴露且有标签的股票」)
上拟合。理由: OLS 残差只在**拟合样本内**与自变量正交; 拟合域一旦宽于训练域, 被排除的那批
样本会共同决定风险因子系数, 减掉该系数后, 网络真正看到的那批样本的残差反而获得一个大的
**反向**风险暴露 —— 与本节的立项意图恰好相反。

实测证据 (2017-02-15 截面): 回归域 3,109 只 vs 训练域 2,813 只, 被排除的 296 只 (9.5%)
是次新股与长期停牌股 —— 其 20 日前瞻收益均值 **+24.6%** (最大 +470%)、市值暴露均值 −1.79
(训练域 −1.28)。市值列系数在宽域拟合为 −0.0178, 在训练域拟合为 +0.0042 (**符号相反**)。
训练样本上标签与市值暴露的秩相关:

| 标签 | 与市值暴露秩相关 |
|---|---:|
| 原始 `fwd20` | −0.027 |
| 宽域拟合的中性化残差 (**错误实现**) | **+0.405** |
| 训练域拟合的残差 (**本 SPEC 口径**) | +0.002 |

修正后残差对 10 个风格的最大 |秩相关| 为 0.058。该缺陷影响面覆盖 21% 的交易日, 在
2015–2017 最重 (2016 全年中位 0.170, 等于没剥离), 而这段落在 r5 全部十个模型年的训练窗
`[Y−11, Y−2]` 内, 单 seed 无集成可稀释 —— 若不修, r5 跑赢也无法区分是学到残差 alpha
还是学到被注入的市值倾斜。

工程落点: `cmd_build_pack` 必须**先**算 `base_train_mask` (KNN240 + 日频特征门), 再以
`base_train_mask & cne5_available` 作为 `_cne5_neutralize` 的 `fit_mask`; 非拟合域样本的
残差保持 NaN。KNN240 准入门自身仍吃**原始** fwd10 (server literal 语义), 任何轮次都不得
改喂残差。验证态是拟合域的子集 (额外 AND `finite(resid(fwd20))`), 其正交性有轻微损失,
属于可接受残差, 不另做二次拟合。

**立项前数据实测** (2026-09-08，全 A 股 2007-01-01 ~ 2026-08-17):

| 检验项 | 实测 |
|---|---|
| 有 `fwd20` 的样本中暴露完整的占比 | **99.892%** (15,361,746 / 15,378,323) |
| 逐日覆盖率 | 中位 99.86%，最低 98.13%，低于 90% 的交易日 **0 / 4747** |
| 风险因子对 `fwd20` 截面方差的解释力 R² | 0.069 ~ 0.182 (2015/2018/2021/2024/2025 探针日) |
| `corr(resid, raw)` / `σ(resid)/σ(raw)` | 0.90 ~ 0.97 / 0.90 ~ 0.97 |

覆盖率损失可忽略，**不触发 P13 数据妥协门控**，无需调整任何 SPEC 数值参数。剥离幅度温和：
去掉的是 3%~10% 的截面标准差，方向性信息大部分保留。

### 3.3B R6 成长倾斜标签 (仅 `weekly_r6_growth_tilt` 生效)

> **[用户裁决 2026-09-09]** r5 的结论是**全剥十风格+行业伤模型** (IC 0.135→0.118, 多头年化
> 14.58%→11.31%)。机制不是"模型混乱"—— r5 的 IC 胜率仍有 89.6% —— 而是 CNE5 十风格里
> 动量/残差波动/流动性/beta/市值**本身就是量价派生**, 而 ABCM 的输入只有 6 个量价通道,
> 全剥等于掐断量价模型的主要传导路径。
>
> r6 改为**只剥不想要的两维、其余全保留**, 目标是让因子自然向成长倾斜:
>
> | 维度 | 处理 | 理由 |
> |---|---|---|
> | 质量 (PB-ROE) | **剥离** | 与成长对立的低估值/高盈利族 |
> | 红利 (股息率) | **剥离** | 同上; 高分红与高成长天然对立 |
> | **成长** | **保留** | 本轮要暴露的目标维度 |
> | 市值 | **保留** [用户裁决] | 剥它会重蹈 r5 削弱量价传导; 小盘 beta 风险留到回测后用暴露归因查, 不事先剥 |
> | 动量/波动/流动性/beta/杠杆/非线性市值 | **保留** | 均为量价派生, 剥了伤模型 |
> | 行业 | **保留 (不进设计阵)** | 成长股天然集中在少数行业, 剥行业会连带削掉要保留的成长暴露 |

**设计阵**: `[1 | 质量(PB-ROE) | 红利(股息率)]` —— 仅 3 列, 不含行业哑变量。

**★ 与 r5 相反: 秩空间回归 (先秩变换、后取残差)**

r5 是"先回归取残差、再 rank_cdf"; r6 反过来。依据是 2026-09-09 三个探针日实测 —— OLS 只保证
Pearson 正交, 不保证秩正交, 而因子评价 (IC/分层) 用的正是秩:

| 顺序 | 残差×质量 | 残差×红利 | 残差×成长 |
|---|---:|---:|---:|
| A 先残差后秩变换 (r5 口径) | +0.025 ~ +0.066 | +0.046 ~ +0.067 | 保留 |
| **B 先秩变换后回归 (r6 采用)** | **−0.003 ~ +0.006** | **−0.007 ~ +0.008** | 保留 (略强) |

A 方案在 2024-06-28 甚至把红利暴露从 −0.141 **过度校正到 +0.067**。根因是红利维为零膨胀右偏
分布 (28.6% 为 0 即不分红, 中位 0.49 而 99 分位 6.65), 线性回归剥不掉其秩效应; CNE5 十风格
本身是标准化暴露, 所以 r5 无此问题。两个暴露另在进设计阵前做逐日截面 `rank_cdf`。

因此 r6 三个标签均为**秩空间残差**, 不再二次秩变换; 早停同样用秩空间残差
(`eval_rsquare` 内部逐截面 zscore, 对分布形状不敏感)。

**数据**:

| 项 | 来源 | 说明 |
|---|---|---|
| 质量 | standard factor `RECON_PB_ROE` (`.data/factor/result/value/recon_pb_roe`) | 东方证券《基本面因子的重构》p43 口径 `rank(ROE重构) − rank(−BP重构)`; **月频**, 按月末值前向填充到日频, 上限 63 交易日 |
| 红利 | `mkt_cn_eq_stock_barra_cne5_1d_dividend_yield` | CNE5 rsk 表 `yld` 列, 与十风格同源; **非** CNE5 十风格之一、未参与其正交化 |

**★ PB-ROE 回溯 (2026-09-09 [用户裁决])**: 该 standard 分数原起点 2010-01-29, 而模型年 Y 的
训练窗为 `[Y−11, Y−2]` —— 2017 模型年会缺 2006–2009 共四年 (约 40% 训练样本), 逐年递减至 2021
归零。用户选择**先回溯数据再训练**: 已沿依赖链 `RECON_PB_ROE ← {RECON_BP, RECON_QUART_ROE}`
用 `factor_standard init --start 2006-01-01 --force` 重算三者, 均扩到 **243 个月末截面
(2006-01-25 → 2026-03-31)**。回溯后训练样本损失由 **30.3% 降到 0.53%**。

> 已知数据瑕疵 (不影响本轮): PB-ROE 后处理会给**未上市股票**也赋值 (2006-01-25 因子非空 5,497
> 而当时仅 1,345 只上市)。红利维天然只在实际上市股票上有值, 设计阵要求两维同时非缺, 故幽灵值
> 被自动挡住 —— 实测各年"有暴露"数 1,350/1,585/2,409/5,109 与当年真实上市数吻合。

**剥离维脏值**: 股息率全期 110 个点 (0.00063%) 超过 100 (最大 10000), 为供应商脏值;
matrix 层按纪律不改数值, 消费端 (`DIVIDEND_YIELD_MAX=100`) 置缺失后再进回归。

**其余一切继承 R3 weekly**: 输入几何、scaler、ResNet、BiGRU、ASTGNN、16α+16risk 头宽、损失
形式、优化器、早停规则、10 年 train + 1 年 val、warm-start 年链、fp32、单 seed 990203、
模型年 2017–2026 / 正式 2018–2026、拟合域 = 训练准入域 (§3.3A 的修正同样适用)。

### 3.4 训练

| 参数 | 当前值 | 约束 | 来源 | 影响 |
|---|---:|---|---|---|
| `learning_rate` | `1e-4` Adam 固定 | - | 源码 train_abcm_daily.py:156 | 优化器 |
| `grad_clip_norm` | `15` | - | 源码 :210 | 梯度裁剪 |
| `max_epochs` | `200` | 工程上限 | 源码 | 防死循环 |
| `early_stop_patience` | `20` | - | 源码 | 早停 |
| `early_stop_min_epochs` | `10` | warmup 后才允许早停 | [工程加固, 8-bug 修复 #4] | 防 best 锁死初始化 |
| `train_window_years` | `9` (r1) / `10` (faithful r2/r3/r4，§3.0 优先) | - | r1 旧源码 / `abcm_server data.train_window=10` | 滚动训练窗；不得把 r1 历史值外推到 r3/r4 |
| `val_window_years` | `1` | - | 源码 | 验证窗 |
| `train_schedule` | `annual_warm_start` (同 dataset/seed 前一年 checkpoint 优先加载) | 首年冷启动 | 源码 :2133-2164 (逐窗增量续训) | 年度热启 |
| `r3_checkpoint_years` | `2017–2026` | 必须连续 | server 从 2017 OOS 冷启，2018 承接 2017 最优权重 | 15 条 path/seed 链×10 年 = 150 checkpoint |
| `r3_formal_years` | `2018–2026` | 禁止拼入整段 2017 | `start_date_repro=2018-01-01` + 用户确认的官方边界 | 2017 serving 只作对拍/链路审计，不对外发布 |
| `r4_checkpoint_years` | `2017–2026` | 三路各自必须连续；Weekly 已完成只读保留 | R4 逐 path 继承 R3 年度链 | 15 条 seed 链×10 年 = 150 checkpoint；本轮新增 100 |
| `r4_formal_years` | `2018–2026` | 禁止拼入整段 2017 | 与 R3 发布边界相同 | 2017 serving 只作 warm-start pre-roll |
| `r5_checkpoint_years` | `2017–2026` | 必须连续；单 seed 年链严格串行 | 与 R3/R4 同构 | 10 checkpoint (1 seed × 10 年)；2017 为 warm-start pre-roll |
| `r5_formal_years` | `2018–2026` | 与 R3/R4 发布边界相同 | [用户指令 2026-09-08 "18 到 26 年"] | 9 个正式 serving 年 |
| `r5_seed` | `990203` | 单 seed；不做 5 seed 集成 | [用户指令 2026-09-08 "挑选一个 seed"]；取 R3/R4 seed 列表首位以便同 seed 对照 | 实验轮次不产出集成因子, 不进 Stage-2 树 |
| `r5_baseline` | R3 `weekly_r3_server_aligned` 的**同 seed (990203) 单 seed** 产物 | 只读复用, 不重训 | [用户裁决 2026-09-08 "基线在历史轮次中有结果"] | 单 seed 对单 seed；**不得**拿 R3 五 seed 集成冒充对照 |
| `n_seeds` | `5` | ≥1 | 源码 :2130 + 📖 2022-03 p5 | seed 集成宽度 |
| `batch_size_dates` | `1` (每批 1 个交易日全截面 `[N,seq,feat]`) | 固定 | 源码 :519-560 + [用户裁决] | 截面损失域 |
| `precision` | `fp32`（faithful r2/r3/r4 固定） | 禁止为吞吐改成 bf16/fp16/TF32 口径 | `tmp/abcm_server` + [用户裁决] | 数值语义与已训链一致 |
| `gpu_processes_per_card` | 运行时实测决定；Daily 前四 seed 先一张物理卡一条链 | H20 Pod GPU0/GPU1 分别启动 `990203/3407`；5000 Pro 物理机 GPU0/GPU1 分别启动 `1729/1447`；seed 内年份不可并行；完成硬件对照后才按显存峰值与 epoch 吞吐增加并发/安排 seed 42 与 Intraday | [用户裁决 2026-07-20] | 两个执行面分别使用本机逻辑 GPU0/GPU1，不存在跨主机 GPU2/GPU3；必须记录 GPU UUID/型号与执行面避免编号漂移 |
| `train_asof`/`label_cutoff`/`serving_start`/`serving_end`/`scaler_path` 等 | checkpoint manifest 必填 | `label_end <= train_asof` | [ML checkpoint 审计经验, 继承] | PIT 审计 |
| `stage1_train_resume_policy` | `disjoint_worker_ownership + skip_existing + epoch_resume` | 重训需显式删 ckpt；热重启从最近完成 epoch 续训 | [工程运维] | 多进程调度 |

### 3.5 终端合成与评价

| 参数 | 当前值 | 约束 | 来源 | 影响 |
|---|---:|---|---|---|
| `stage1_path_aggregation` | 每个 path 的 `alpha_mean` 先按 5 seed 算术平均 | weekly/daily/intraday 分别落 score；不是最终三路树 | [源码共享线性基线 + 用户要求各数据集净值] | 三个路径级 NAV |
| `formal_aggregation` | R3 保留 `server_single_tree` 与 `huayuan_long_ensemble`；R4 新产 `huayuan_short_ensemble` 与 `huayuan_long_ensemble` | R4 长短树分目录、分 manifest；禁止擅自合成 LONG×SHORT | [用户选择 C, 2026-07-13；R4 扩围 2026-07-20] | R4 两个正式树候选 |
| `server_single_tree` | 每个 OOS 年先平均 5 seed 的 weak；三路按 `[daily,intraday,weekly]` 拼 96 维；固定 seed=42 训练一棵 expanding LightGBM | 2018 用 2017 训练；仅紧邻目标年的训练尾部裁 12 个截面 | `tmp/abcm_server/trainers/aggregation.py` | server 对齐候选 |
| `huayuan_long_ensemble` | 对每个 `(目标年,seed)` 用该年 checkpoint 重推 `[Y-11,Y]`；按 `[daily,weekly,intraday]` 拼 96 维并训练 seed 专属 LONG 树；最后平均 5 个树预测 | `Tree(mean W)` 与 `mean(Tree_s(W_s))` 不可交换；不得用年度 OOS weak 拼接冒充 LONG | `tmp/树模型` 三脚本 | 华源源码三路投影候选 |
| `huayuan_short_ensemble` | 对每个 `(目标月,seed)` 用当期年度 checkpoint 重推覆盖目标月前 12 个月及目标月的短窗 weak；按 `[daily,weekly,intraday]` 拼接，过去 12 个月滚动训练、逐月一树、五 seed 预测均值 | 训练末端按源码 `date <= valid_dates[-12]`；每个月训练/预测身份独立；R4 三路合计 48 维 | `tmp/树模型/train_stylenet.py + serial.py` | 华源 SHORT 三路投影候选 |
| `per_path_tree_diagnostics` | server：32 维列切片单树；Huayuan：每 seed 单路 LONG 树后五树均值 | 仅 ablation/路径诊断，不称原版最终因子 | [用户要求各数据集加总] | 六个树级路径 NAV |
| `tree_label` | KNN240 peer-neutral fwd10；Huayuan 线在合并后三路特征与标签交集上再做每日 ddof=1 zscore | 数值标签只进入树训练；预测输出 mask 严禁依赖该标签 | 两条源码 | Stage-2 监督目标 |
| `comparison_baseline` | 明示的 factor candidate；R4 头宽消融固定为 R3 `stage1_weekly_ensemble` | 禁止创建额外市场/等权基准；相对量只由候选与明示基准的绝对多头 NAV 计算 | [用户裁决 2026-07-16 + P13] | 公平比较 |
| `eval_horizons` | 月度 (G20/top5%, month_end, T+1 close) + 严格周末信号/下周首日 T+1 close + IC20/IC5/ICIR/胜率 | 单边 0.0015、买卖对称、含印花税的 **NET** 口径；历史 5D single-origin 若保留须另名 | P13 | 对比表 |
| `serving_granularity` | 年度硬切 (1/1 换 checkpoint, 全年冻结) | ⚠️ 华源为月度树重估 (+日更脚手架) | 源码对比 → 开放消融 ABLATION_MAP §D6 | 时变响应 |

### 3.6 运维 (工程, 不影响研究口径)

| 参数 | 当前值 | 来源 | 备注 |
|---|---:|---|---|
| `compute` | 双执行面：资产 001 ECS → 精确 `kubectl exec` → 2×H20 Pod；资产 002 → 2×RTX PRO 5000 物理机 | [用户指令 2026-07-20] | 两端分别只看到本机 GPU0/GPU1；根挂载统一为 `/lakebase`，研究目录统一为 `/lakebase/panyue/aqh` |
| `gpu_mem_per_proc` | H20 历史实测 weekly/daily 约 5GB、intraday 约 10GB；新增卡必须重新实测 | [H20 真机实测 2026-07-12] | 记录每链 peak allocated/reserved、`nvidia-smi` 峰值、median epoch 秒数；余下并发只由实测安全余量与吞吐决定 |
| `gpu_benchmark` | Daily 2017 前四 seed 一卡一链，同数据几何/年份/超参 | [用户指令 2026-07-20] | 比较稳态 epoch 秒数、训练日吞吐、GPU 利用率、显存峰值和完整首年 wall time；seed 不同造成的轻微随机差异须在报告披露 |
| `local_policy` | 本地只 smoke (`--smoke`), 正式训练上远端 | [继承] | scaler 拟合 ~11GB 拼接, 本机 24GB RAM 不做 |
| `env_vars` | `AQH_XLSTM_ROUND_DIR` / `AQH_XLSTM_CHECKPOINT_DIR` 等 | [继承] | 命名沿用旧线, 功能性保留未改名 |

> **r3 阿里云覆盖**: 正式计算平台改为 aliyuncs GPU Pod 的 `2×H20`。调度单元是“单 path/seed 的 2017→2026 连续年链”，共 15 条；GPU0/GPU1 各运行 2 个显式绑卡 worker（总并发 4），worker 间 `(path,seed)` 分片互斥，链内年份不可并行（保证同 seed 年度 warm-start）。checkpoint 与内部 serving 覆盖 2017–2026，但正式 formal 只覆盖 2018–2026；2017 是 server 对拍与 2018 warm-start 的 pre-roll，不得因为共用一个年份变量而扩大发布边界。daily/intraday 的算法仍是 r2 已批准 faithful recipe，但 r3 checkpoint namespace 使用 `daily_r3_faithful` / `intraday30m_r3_faithful`，避免跨 round 口径混淆。

> **r5 featurize 覆盖**: R5 是**单卡单 seed 实验轮次**, 执行面与 r3/r4 的 aliyuncs 双执行面完全脱钩 —— 租用 featurize 平台单张 **RTX 4090**, 独立 clean namespace `weekly_r5_barra_neutral`。因训练器新增中性化标签逻辑, `code_sha256` 必然改变, R3/R4 的 pack 与 checkpoint 身份校验不再匹配, 故 R5 **必须自建 pack**, 不得复用远端已有 pack, 也不得读取 R3/R4 任何权重 (warm-start 只在 R5 自己的年链内部发生, 2017 冷启)。pack 构建同样在 4090 实例上执行 (本机 24GB RAM 不做 ~11GB scaler 拼接)。云盘为跨实例共享且总量有限, 写 pack 前必须先验剩余空间 ≥ pack 体积 × 2, 否则原子写会被静默截断。训练结束后按既定纪律立刻回拉产物 → 校验完整 → 退还实例。

> **r4 阿里云覆盖**: Weekly 50 checkpoint / 100 serving / 1 formal 已完成且不得重训。本轮在两个独立执行面新增 Daily 与 Intraday 各 5 条 seed 年链：执行面 A 由堡垒机资产 001 登录 ECS，再严格执行 `kubectl exec -it sample-test-deploy-test-7b4cd7d77c-sk92v -c demo -n nffund -- bash` 进入只含 2×H20 的 Pod；执行面 B 由堡垒机资产 002 直接进入只含 2×RTX PRO 5000 的物理机。两端共享根挂载 `/lakebase`，不得把 5000 Pro 误当成 Pod 内 GPU。首轮 Daily 在 H20 GPU0/GPU1 分别跑 seed `990203/3407`，在 5000 Pro GPU0/GPU1 分别跑 `1729/1447`，seed42 排队；两个执行面分别做设备 probe、写 UUID/型号/环境指纹与互斥 owner marker。完成可比首年样本后，根据每张卡实测稳态 epoch 吞吐与显存峰值分配后续并发；每个 `(path,seed)` 只归属一个 worker，同 seed 2017→2026 严格串行。Stage-1 最终门禁为 150 checkpoint、300 serving（150 score + 150 weak，R4 weak lastdim=16）和 3 个 2018–2026 formal。随后分别生成 `huayuan_short_ensemble` 与 `huayuan_long_ensemble`；不得重启 Weekly、读取 R3/R2 权重或擅自组合长短树。

> **r4 Stage-2 编排与只读继承**: Stage-1 `stage1_gate.json` 独立复核为 PASS 后，R4 专用 GPU wrapper 才能执行三路收口、R3 KNN240 label 的 exact-pack 只读引用，以及 15 个互斥 `(path,seed)` LONG 重推链；随后 R4 专用 ECS wrapper 按目标年分片依次完成 LONG 与 SHORT 树，并以 manifest 为唯一 commit marker。R3 label cache 的 `manifest.json`、数组和已有 sidecar 全部只读；若旧 R3 manifest 没有完整 pack identity，当前 R3 pack 的确定性逐数组重算证明随 R4 reference manifest 写入 `rounds/r4/cache/postprocess_r4/labels/`，不得在 `rounds/r3/` 新建升级 sidecar。最终 exact-set gate 只允许 `huayuan_short_ensemble` 与 `huayuan_long_ensemble` 两个 mode、各 `combined/daily/weekly/intraday` 四个候选，拒绝 `server_single_tree`、LONG×SHORT 混合及任何额外坐标。

> **aliyuncs 窄路径运行时例外**: 当前 H20 Pod 事实环境为 Python 3.10.12 + Alibaba `torch 2.3.0.3.post1+cu121`。为保留已验证的 H20/CUDA 优化栈，本研究只在个人 `.venv --system-site-packages` 复用该 torch，并固定 `numpy 1.26.4 / pandas 2.2.3 / pyarrow 18.1.0 / PyYAML 6.0.2 / pytest 8.3.5 / SQLAlchemy 2.0.49`。Python 3.10 唯一命中的 stdlib缺口 `datetime.UTC` 由个人 venv 启动时映射为官方等价对象 `timezone.utc`。5000 Pro 物理机必须独立冻结其 Python/torch/CUDA 环境，尤其先用真实 Conv/GRU/ASTGNN forward+backward+optimizer probe 验证 Blackwell `sm_120` 支持，不得直接套用 H20 环境结论。两个 launcher 必须各自验证 shim/包路径/版本、NumPy↔torch、本执行面恰好两张 CUDA、关键算子与项目测试，并把完整环境指纹写入对应 `rounds/r4/logs/environment_{h20,rtx5000}.txt`。任一门控失败不得 build pack/训练；正式训练期间改变 Python/NumPy/torch 后不得沿用旧 resume。

## 4 因子定义

### 4.1 Stage-1 (r1 唯一阶段)

对交易日 T, 每股构造 `X(i,T) ∈ R[150, 6]` (T 日收盘后已知的 150 个交易日原始日线; 5 价格列 ÷ 窗口末日 last_close, turnover 原值; 900 维位置级 scaler):

```text
X -> ResNet1D(6->16, stem+2残差块) -> 双向GRU(hidden64, 2层) -> h_n 末层双向拼接 -> proj(128->64) -> e
alpha = alpha_head(e)                 # [N,6] 特质 (不经截面层)
risk  = risk_head(ASTGNN(e))          # [N,6] 系统性 (经截面非对称图交互)
score = alpha.mean(dim=1)             # 对外发布的单因子 score
```

单日截面联合损失 (定型口径 rankic_weight=0):

```text
L = F.mse_loss(alpha_mean, zscore(fwd_ret20))          # alpha 学 20 日方向
  + L_r2_L1([1, alpha_mean, 6risk] OLS 重构 fwd_ret20)  # 解释力 (L1 相对残差)
  + 0.5 · mean(corr(all_12_factors)²)                   # 正交 (含对角)
```

### 4.1A faithful family Stage-1 (r2/r3/r4)

三条 path 只改变输入几何、相对归一与 scaler/ResNet 块；ResNet 后统一得到 16 维序列，再走相同 ABCM 头：

```text
weekly:   (N,30,6,5) --ResNet(k3,k3;k5)--> (N,30,16)
daily:    (N, 6,6,5) --ResNet(k3,k3;k5)--> (N, 6,16)
intraday: (N,30,6,8) --ResNet(k3,k3,k4;k8)-> (N,30,16)
          -> BiGRU64x2 out[:,-1] (128)
          -> alpha16(cs-zscore) + risk16(ASTGNN in risk space, cs-zscore)
          -> score = mean(alpha16)
```

R4 三条 path 的计算图都只将最后两行替换为 `alpha8(cs-zscore) + risk8(ASTGNN in risk space, cs-zscore)` 与 `score=mean(alpha8)`；各自 ResNet/GRU 表征及其余运算均不变。R4 weak 的稳定列序为 `[alpha_0..alpha_7, risk_0..risk_7]`，每路 16 维，三路树输入合计 48 维。

### 4.2 终端合成

共同 Stage-1 产物：R3 每个 path/seed 保留 `alpha16 + risk16`，R4 每个 path/seed 保留 `alpha8 + risk8`；两轮都另外输出该 path 的五 seed `alpha_mean` 算术平均，供“各数据集净值”比较。正式发布轴只拼 2018–2026；2017 weak/score 只作 warm-start、树首折训练与链路审计。

树监督标签的共享底座（`C` 为后复权 close）：

```text
r_i(t)       = C_i(t+11) / C_i(t+1) - 1
peer_i(t)    = 用 close.ffill().pct_change(fill_method=None) 的 [t-240,t-1]
               完整收益序列，取 Pearson 相关最高且排除自身的 30 股
y_neu_i(t)   = (r_i(t) - nanmean(r_peer(t))) / nanstd(r_peer(t), ddof=0)
```

`server_single_tree` 源码语义：

```text
W_path,Y = mean_seed(raw_unmasked_weak_path,Y,seed)    # 每路 32 维
W_Y      = concat[daily, intraday, weekly]             # 三路投影 96 维
Tree_Y   = LGBM(prior OOS years, label=y_neu,
                num_leaves=200, min_data_in_leaf=1000,
                n_estimators=200, subsample=.5, colsample=.8, seed=42)
score_Y  = Tree_Y(W_Y)
```

训练为 expanding prior-year OOS 库；只对紧邻目标年的训练片段执行源码 `shape[0]-12` 尾裁。无前序的 2017 仅对 alpha 列等权；正式候选从 2018 开始。server 原实现对共同股票轴保留所有模型输出，并另用首路 day/base mask 决定训练/评价样本；当前 `stage1_serving/*_weak.npz` 已把 path eligibility 外值写成 NaN，不能冒充源码 raw weak。独立 sidecar 必须重推 raw-unmasked weak，同时保存 `day_base_eligibility` 与 `path_eligibility`；server 线按 `[daily,intraday,weekly]` 列序消费 raw weak + day/base mask，不得把 NaN 填 0 的 masked serving 当等价输入。输出日/股集合由截至 T 的 day/base eligibility 决定，不得 inner-join 未来标签。

`huayuan_long_ensemble` 源码语义：

```text
for Y in 2018..2026, seed in five_seeds:
    weak_path = infer(checkpoint(path,Y,seed), dates=[Y-11-01-01, Y-12-31])
    W_Y,s     = outer_join[daily,weekly,intraday].fillna(0)  # 96 维，列序按源码
    y_train   = cs_zscore(y_neu, ddof=1)                    # 合并后逐日
    train     = dates <= Y-1-12-31 and dates <= valid_dates[-12]
    Tree_Y,s  = lgb.train(num_leaves=200, min_data_in_leaf=1000,
                          colsample=.8, subsample=.5, seed=seed,
                          num_boost_round=200, default_lr=.1)
    score_Y,s = Tree_Y,s(W_Y,s in year Y)
formal_Y = mean_seed(score_Y,s)                             # 不再 zscore
```

源码的 `<= valid_dates[-12]` 实际保留倒数第 12 日并丢弃最后 11 个交易日，平台按字面复刻且在 manifest 同时记录“源码注释称裁 12、实际裁 11”。每路 32 维 LONG 树复用同一过程作为 per-path ablation；它不是华源原版三/五路终端因子。

`huayuan_short_ensemble` 源码语义：

```text
for target_month M, seed in five_seeds:
    weak_path = infer(checkpoint(path,year(M),seed),
                      dates=[M-12个月起点, M月末])
    W_M,s     = outer_join[daily,weekly,intraday].fillna(0)
    y_train   = cs_zscore(y_neu, ddof=1)
    train     = 目标月前 12 个完整月 and dates <= valid_dates[-12]
    Tree_M,s  = lgb.train(与 LONG 相同树参数, seed=seed)
    score_M,s = Tree_M,s(W_M,s in month M)
formal_M = mean_seed(score_M,s)
```

R4 每路 weak 为 16 维，所以 SHORT/LONG combined 均为 48 维。SHORT 与 LONG 分别是近期时变和长期稳定两条候选；材料没有二次组合口径，本轮不输出其加权和。

### 4.3 训练/推理边界

- `calc()` 只能加载 checkpoint 推理, 不能隐式训练; checkpoint 缺失时返回 NaN 并写 warning。
- checkpoint manifest 必须记录 `train_asof / label_cutoff / serving_start / serving_end / symbol_universe_asof / eligibility_policy / scaler_path`; 年度训练标签必须满足 `label_end <= train_asof`。
- serving 年评价必须用该年 checkpoint 对该年每个交易日推理 (缓存 `stage1_serving`), 禁止用 OOS 段替代。
- `server_single_tree` 只能消费目标年 checkpoint 的年度 raw-unmasked OOS weak + day/base mask；`huayuan_long_ensemble` 必须由目标年 checkpoint 对 `[Y-11,Y]` 重推，并按各 path eligibility outer/fill0。二者 sidecar 缓存身份至少含 `tree_variant/path/model_year/seed/infer_start/infer_end/checkpoint_sha256/code_sha256/raw_unmasked/path_eligibility_sha256/day_base_eligibility_sha256`。
- Stage-2 数值标签只可在训练行 join；目标年预测按特征日期/股票轴输出，禁止复刻原脚本“先与未来标签 inner join 再预测”的 label-dependent mask。
- 训练 mask、验证 mask、serving mask 是三个不同对象；serving mask 不得复用含 `fwd10/fwd20/y_neu` 的训练 mask。
- r3 的第一内部模型/serving 年固定为 2017 冷启动，2018 起只允许承接 r3 内上一年同 seed 最优权重；严禁读取 r2 checkpoint。
- 模型年与发布年分离：r3 checkpoint/内部 serving 是 2017–2026，正式 formal/回测是 2018–2026（末日以 pack 实际水位为准）。最终 gate 必须拒绝任何 2018 年以前的 formal 行。
- R4 三路同样从 2017 clean cold-start，2018 起只承接 `rounds/r4/checkpoints/stage1/<对应R4 variant>` 内上一年同 seed；任何 R2/R3 checkpoint、resume 或 16α/16risk serving 都必须按身份/维度 fail-closed。R4 formal 只允许 2018–2026；已完成 Weekly 的旧训练代码 SHA 只能通过显式冻结白名单只读兼容，不能放宽到 Daily/Intraday。

## 5 数据合约

faithful r2/r3/r4 的 pack 实际日频依赖固定为 8 项 (R5 在此之上追加 11 个 CNE5 matrix, 仅供标签中性化, 不进入模型输入张量)：quote `open/high/low/close/adj_factor/total_turnover/volume` 与 shares `circulation_a`。`vwap4=(O+H+L+C)/4` 在 pack 内按可信源公式确定性计算；server literal 宽留存不消费上市日/ST/停牌/universe matrix，因此这些不能被误列为训练启动门槛。

| 字段组 | matrix | window | PIT 口径 | 缺失处理 | 状态 |
|---|---|---:|---|---|---|
| 日线 OHLC/均价/换手 | `ricequant_cn_eq_stock_quote_1d_{open,high,low,close}`, `ricequant_cn_eq_stock_vwap_1d_vwap`, `ricequant_cn_eq_stock_turnover_1d_today` | 3000 | ann_date<=T | scaler 后填 0 | 已建, 消费中 |
| 复权/市值/成交额 | `ricequant_cn_eq_stock_quote_1d_adj_factor`, `ricequant_cn_eq_stock_valuation_1d_market_cap`, `ricequant_cn_eq_stock_quote_1d_total_turnover` | 3000 | ann_date<=T | 缺失不入样本 | 已建 |
| universe/ST/停牌/上市日 | `ricequant_cn_eq_stock_universe_1d_all_market_member`, `ricequant_cn_cs_st`, `ricequant_cn_eq_stock_quote_1d_suspended`, `ricequant_cn_cs_basicinfo_listed_date` | 1 | ann_date<=T | 掩码剔除 | 已建 |
| **R5 标签中性化** (仅 `weekly_r5_barra_neutral`) | `mkt_cn_eq_stock_barra_cne5_1d_{beta,momentum,size,earnings_yield,residual_volatility,growth,book_to_price,leverage,liquidity,non_linear_size,industry}` 共 11 个 | 1 | ann_date<=T (取 t 日暴露, 标签为 t+1 起未来收益, 无前视) | 暴露缺失 → 该样本不入训练/验证 | **已建 2026-09-08** (`matrix/mkt/cn_eq_barra_cne5.py`, 覆盖 2000-01-04 ~ 2026-08-17, 与行情日期轴一致) |
| intraday 30m | `ricequant_cn_cs_quote_30m_{open,high,low,close,avgprice,amount}_slot{0-7}` 48 个（待按 canonical 命名落地） | 3000 | T 日收盘后 | scaler 后填 0 | **MISS**：2026-07-10 matrix catalog 仅有首半小时 volume 聚合，48 个 slot matrix 尚未存在；训练逻辑可施工，真数据 build-pack/训练须先走 data skill 补齐 |

- 消费一律走 `MatrixAdapter` (P0 铁律: factor 代码只从 `quant_core.factor` 导入依赖)。
- 禁止直接读 `.data/raw/ricequant/cn_cs_quote_1m/*.parquet`; 多频率分支若用 `mamba_fvae_intraday_*` 临时 matrix, 继承数据妥协标记, standard 前必须迁 data pipeline。
- 若任一 matrix 起点/缺口不满足窗口要求, **停下 AskUserQuestion** (修数据/改区间/改参数三选), 不得自行降参 (P13 同级硬约束)。
- r3 `data-preflight` 必须在 KNN/pack/GPU 训练前读取每个 matrix 的四节 `.md`，并经 `quant_core.matrix.store` 识别合法分区、读取 parquet footer、核验实际覆盖起点不晚于 `2006-01-04` 且水位已进入 2026；`build-pack` 自身也必须调用同一门控，禁止只依赖 launcher 顺序。
- 阿里云 launcher 必须确认项目 `.data -> /lakebase/panyue/aqh-data`，且 `.data/raw -> /lakebase/data/raw`；个人 overlay 承载 matrix/cache/研究产物，公共 raw 只读复用。不得把整个 `.data` 改指 `/lakebase/data`，也不得在个人区重新维护 raw 副本；任何公共数据写入仍须用户 checkpoint 与对应 data skill。
- 全新个人 overlay 的 StateIndex 必须先导入现有 `raw_registry.yaml` 与 `matrix_contracts/` 灾备，再运行远端 `registry-export`，以远端 `matrix/` class 事实源刷新投影；不得通过空 registry 文件或绕过 executor 来规避 P12。
- 线上构建完成后、任何 pack/GPU 训练前，必须对 8+48 实际依赖执行 full DQ：通用 `shape_empty / inf / duplicate_index / md 四节 / coverage` 为 error gate；48 槽还需验证每个字段 8 槽覆盖与日期轴一致、`high>=open/close`、`low<=open/close`、`amount>=0`、正成交量隐含的 `avgprice>0`。报告只写 `logs/dq_reports/dq/`，不得污染 `.data`。

## 6 因子集声明

| 类名 | factor_code | factor_name | category | frequency | origin | 角色 | 下游 |
|---|---|---|---|---|---|---|---|
| `Factor` | `ABCM_RGRU_COMBINED` | `ABCM式GRU深度学习合成因子` | other | D | self_built | r3 双树研究候选；align 后再裁决 standard 版本 | standard raw score |

各 seed、Stage-1 path ensemble、两套 Stage-2 combined 与 per-path tree 均先落 `rounds/r3/results/source_tree_compare_v3_r2/` 研究 score 产物。正式分组回测只消费 7 个核心候选：`stage1_weekly_ensemble`、`stage1_daily_ensemble`、`stage1_intraday_ensemble`、`server_single_tree_combined`、`huayuan_long_ensemble_combined`、`v3`、`r2_weekly`。单 seed 与两线 per-path diagnostic 保留 score SHA/覆盖轴/lineage，并可做 IC/ICIR 与 seed dispersion 诊断，但不得默认扩展为 20 组 RQAlpha 回测。只有 full align 后用户选定的候选才可标准化；不得把两个语义不同的树覆盖到同一 `factor_code/version`。

## 7 Backtest 参数表

### 7.1 score 计算 (FactorRunner.run_many)

| 参数 | 当前值 | 来源 | 备注 |
|---|---:|---|---|
| `start` / `end` | `2018-01-01` / `min(r3 pack 水位, V3/r2/候选实际水位)` | 用户目标 2018–2026 | 三方主表用动态共同交集；r3-v3 双方可另报更长交集 |
| `universe` | `all_market` | 与训练池一致 | 评价时另做 v3 fair-universe 交集 |
| `close_field` / `adj_factor_field` | `ricequant_cn_eq_stock_quote_1d_close` / `..._adj_factor` | 前复权收益 | — |
| `score_inventory` | 15 个 path×seed、3 个 Stage-1 path ensemble、2 个 combined tree、两线 per-path tree、V3、r2 weekly，共 28 个研究 score | 用户目标 + C | 全部保留 score SHA/覆盖轴/构造 lineage；单 seed/per-path tree 只作 score/IC 诊断 |
| `formal_backtest_candidates` | 3 个 Stage-1 path ensemble、2 个 combined tree、V3、r2 weekly，共 7 个核心候选 | 用户选择 core-40 (2026-07-14) | 只有这 7 个候选运行完整 20 组 RQAlpha；候选间直接比较，不再追加额外市场/等权任务 |
| `formal_backtest_matrix` | native: `7×2=14`；fair-all: `7×2=14`；fair-long: `6×2=12`（排除 r2）；合计 `40` | 用户选择 core-40 (2026-07-14) | 两种 mode 为 monthly/weekly；任何最终门禁必须精确等于 40，不接受旧 166 口径 |
| `fair_universe` | fair-all 为每日 7 个核心候选有限值交集；fair-long 为每日除 r2 外 6 个核心候选有限值交集；再 AND 上市≥365日、非 ST、非停牌、可交易 | 用户裁决 + 平台评价纪律 | 不得让单 seed/per-path diagnostic 的缺失值收窄正式股票池；每日少于 30 股则跳过并计数；native 与 fair 分开落盘 |

### 7.1A R4 vs R3 Weekly 头宽消融（优先于 R3 core-40 矩阵）

| 参数 | 当前值 | 来源 | 备注 |
|---|---:|---|---|
| `candidate` | `r4_weekly_8x8` = R4 `formal_weekly_r4_alpha8_risk8_factor.parquet` | 用户要求训练后与 R3 对比 | 五 seed `mean(alpha8)`；只允许 2018–2026 |
| `baseline` | `r3_weekly_16x16` = R3 `stage1_weekly_ensemble` 已完成 native monthly/weekly 结果；formal score 用于同轴与内容身份门禁 | 唯一算法差异的直接基线 | 五 seed `mean(alpha16)`；R3 目录严格只读，不得用 daily/intraday/树/V3/r2 替代 |
| `identity_gate` | 日期轴、股票轴及 finite mask 逐位相同 | R4 精确复用 R3 weekly pack/serving eligibility | 任一不一致说明差异已超出头宽，必须 fail-closed，禁止静默缩成交集掩盖漂移 |
| `comparison_view` | `fair_r4_r3` | 公平消融 | 两个 score 的共同 finite 位置再 AND 上市≥365日、非 ST、非停牌、可交易；每日少于 30 股整日清空 |
| `execution_matrix` | `fair_r4_r3 × {monthly,weekly} × {R4} = 2` | 用户要求只回测 R4 | 每项 20 组，共 40 个 RQAlpha 分组任务；禁止重跑 R3，禁止追加全市场/等权任务 |
| `reused_baseline_matrix` | R3 `native × {monthly,weekly} × stage1_weekly_ensemble = 2` | 直接复用已完成结果 | 必须验证 score 内容、起止日、P13 参数、market identity、20 组、公共 mask SHA 与源文件 SHA；任一漂移 fail-closed |
| `comparison_inputs` | 2 个新 R4 结果 + 2 个只读 R3 结果 = 4 | 受控头宽消融 | manifest 分列 `executed_task_count=2`、`reused_baseline_task_count=2`、`comparison_input_count=4`，不得伪造 R3 新 marker |
| `relative_pairs` | R4/R3 monthly、R4/R3 weekly，共 2 个 | 用户要求 R3 对比 | 报相对净值与 paired daily return CI；CI 仅作描述，不设胜负阈值 |
| `output_root` | `rounds/r4/results/weekly_r3_reuse_comparison/` | R4 独立 namespace | 不混入旧四项重跑目录；不覆盖 R3 core-40，也不写入 R3 目录 |

### 7.1B R4 Daily/Intraday 头宽消融 + Stage-2 树回测（2026-07-24 用户裁决）

| 参数 | 当前值 | 来源 | 备注 |
|---|---|---:|---|
| `scope` | stage1 daily/intraday 消融 + stage2 两树回测 + weekly 按 06-01 重切 | 用户裁决 2026-07-24 | 复刻 §7.1A 结构与全部硬门（同轴同 mask、R3 只读复用、P13 NET、无额外基准） |
| `horizon_end` | `2026-06-01` | 用户裁决「26年推理&回测截止到6月1日」 | 新执行一律 `--end 2026-06-01`；截断等价性由回测因果性保证（未来数据不改变 06-01 前 NAV） |
| `stage1_candidates` | `r4_daily_8x8` = `formal_daily_r4_alpha8_risk8_factor.parquet`；`r4_intraday_8x8` = `formal_intraday30m_r4_alpha8_risk8_factor.parquet` | 复刻 §7.1A | baseline 分别为 R3 `stage1_daily_ensemble` / `stage1_intraday_ensemble` native 只读复用 |
| `identity_gate` | 与 §7.1A 相同：日期轴/股票轴/finite mask 逐位相同 | 复刻 | 任一不一致 fail-closed 并停下问用户，禁止静默缩交集；执行前先在 ECS 验证轴一致性 |
| `stage2_candidates` | `huayuan_long_ensemble_combined`（vs R3 同名 native 复用）、`huayuan_short_ensemble_combined`（R4-only native，R3 无对应） | 用户裁决 2026-07-24 | short 树的基线对比留待头宽裁决后的 v3 终评（§1 对比锚） |
| `execution_matrix` | daily：2 新跑+2 复用=4 输入/2 相对对；intraday：同；long 树：同；short 树：2 新跑 native 无相对对；weekly 重切：2 新跑+2 复用，区间截至 06-01 | — | 每项 monthly/weekly 各 20 组；新跑合计 10 项、复用 8 项、比较输入 18 项、相对对 8 个 |
| `output_root` | `rounds/r4/results/{daily,intraday}_r3_reuse_comparison/`、`stage2_tree_comparison/`；weekly 重切目录实现时定（不覆盖已交付报告原文，报告随之更新注明区间） | R4 独立 namespace | 同 §7.1A 纪律 |

### 7.1C R5 CNE5 中性化因子评价 (2026-09-09)

| 参数 | 当前值 | 来源 | 备注 |
|---|---|---|---|
| `candidate` | `ABCM_R5_BARRA_NEUTRAL` = r5 单 seed 990203 的 `alpha_mean`, 9 年 serving 拼接 | 本轮唯一产物 | `rounds/r5/factors/ABCM_R5_BARRA_NEUTRAL/score.parquet`; 2,092 日 × 5,545 股 |
| `start` / `end` | `2018-01-02` / `2026-08-17` | r5_formal_years + pack 水位 | 与 serving 覆盖逐日对齐, 不外推 |
| `n_groups` | **`10` 与 `20` 两套** | [用户 2026-09-07 因子分析标准六件套] | 六件套明确要「10 组与 20 组多头绝对+相对年化与回撤」; §7.2 的 20 组仍是主口径, 10 组为并列附加 |
| `rebalance_mode` / `period` | `month_end`/`21` 与 `week_end`/`5` 两套 | §3.5 `eval_horizons` + P13 | 与 r3/r4 双频口径一致, 便于日后同口径对上 R3 |
| `entry_lag` / 费率 | `1` / 单边 `0.0015` 买卖对称含印花税 | P13 | T+1 收盘调仓, 全部 NAV/年化/回撤报 **NET** |
| `direction` / `standardize` / `winsorize_sigma` | `high` / `rank_pct` / `None` | 继承 §7.2 | 高分做多; 评价层排序; 不在 rank_pct 前造边界 ties |
| `backtest_universe` + mask | `all_market` ∩ 上市≥365 日 ∩ 非 ST ∩ 非停牌 | 继承 §7.1 `fair_universe` 的可交易约束 | 训练池即全市场, 评价不另收窄 |
| `benchmark` | **`equal_weight`** (同池等权, 独立 RQAlpha NET) | [本轮选择 2026-09-09] | ⚠️ 偏离 §7.2「不创建市场/等权基准」—— 那条是为 R4↔R3 受控消融写的, 前提是有明示 factor 基线。r5 的对照基线 (R3 weekly 同 seed) 尚在阿里云 lakebase 未取回, 而六件套要求「多头相对基准走势」, 故本轮先用同池等权承载「相对」口径 |
| `baseline_pending` | R3 `weekly_r3_server_aligned` **同 seed 990203 单 seed** serving | §3.4 `r5_baseline` | **尚未取回** (在 aliyuncs `/lakebase/.../rounds/r3`, 需过堡垒机 MFA)。取回后必须补一份 r5↔r3 同口径直接对比, 届时基准改回明示 factor candidate; 在此之前**不得**用等权基准的相对数字冒充 r5 vs r3 结论 |

> **单 seed 噪声下界未测**: r5 是单 seed, 与 R3 单 seed 的任何差值都混有实现噪声 (换卡换 torch 栈)。绝对指标可读, 差值归因须谨慎; 若日后要给因果结论, 需补「同标签口径换卡重训」的对照臂。

### 7.1D R6 成长倾斜因子评价 + 四池对照 (2026-09-10)

r6 与 r5/华源V3 **逐项使用同一组回测参数** (§7.1C 那张表), 只换两样: `--round-dir`
指向本轮, 以及股票池。口径一致靠参数相同保证, 不靠共用目录。

| 池 | 入参 | 成分来源 | 基准 |
|---|---|---|---|
| 全域 | `--backtest-universe all_market` | — | `equal_weight` (全市场等权) |
| 沪深300 / 中证500 | `--backtest-universe hs300` / `csi500` | `gild_cn_eq_stock_universe_1d_{hs300,csi500}_member` | 偏股混合基金指数 |
| **TMT 板块** | `--target-universe-file rounds/r6/universe/sw_tmt_member.parquet` | **`gild_cn_eq_stock_universe_1d_sw_tmt_member`** (新建, 申万一级 电子 270000 + 计算机 710000 + 传媒 720000 + 通信 730000) | `equal_weight` = **池内等权** (`_build_equal_weight_schedule` 内 `eligible &= target_mask`, 已核实) |

> TMT 走 `--target-universe-file` 而非 `--backtest-universe tmt`, 是因为
> `quant_core.data.universe` 的池名表只认指数代码, 而 TMT 是行业口径聚合、无指数代码;
> 给它加别名属 quant_core 改动 (要过 improve+align 两道门), 而回测本身已有这个通用入口。
> 成分定义落在 matrix 里 (可复用), 脚本只做一次「matrix → 回测入参」投影。

**★ 四池结果 (多头年化, 六条曲线同窗口 2018-01-02 → 2026-06-12 / 2,047 交易日重算;
截到 06-12 是因为华源V3 分数止于此日, 不截则 V3 会多出 45 天无信号持仓)**

| 候选 | TMT 板块 | 全域 | 沪深300 | 中证500 | TMT 增益 |
|---|---:|---:|---:|---:|---:|
| 华源 V3 (对标目标) | +40.21% | +28.87% | +19.25% | +16.77% | +11.35pp |
| **r6 只剥质量+红利** | **+26.04%** | +13.35% | +3.27% | +3.51% | **+12.68pp** |
| r5 全剥十风格+行业 | +17.01% | +10.68% | +0.54% | +2.59% | +6.33pp |
| r3 原始标签 (5 seed) | — | +14.58% | — | — | — |

**结论 (三条, 与 §3.3B 的立论对照)**:

1. **r6 优于 r5 成立, 且在成长板块上放大 3.4 倍** —— 全域领先 2.67pp, TMT 领先 9.03pp。
   剥掉质量+红利让模型更适配科技成长股; 全剥十风格连这份适配一起削掉。
2. **但「倾斜」不体现为 CNE5 成长暴露** —— 分数×成长暴露的截面秩相关时间均值 r6 仅
   **+0.0156**, 反低于 r5 的 +0.0475 (华源V3 更是 −0.0131)。CNE5 的 growth 量的是
   财务增速且已被正交化, 与「在 TMT 板块选对股」不是一回事。
   **教训: 不可用单一暴露维度给倾斜效果定性** (同 [[model-quality-vs-portfolio-construction]]
   那条「不可用单一构造否定模型改进」)。
3. **剥离维没剥掉** —— r6 分数与质量 (PB-ROE) 的秩相关仍有 **+0.1421**, 与从不做剥离的
   华源V3 (+0.1383) 几乎相同; 红利同理 (+0.0956 vs +0.0947)。标签上扣掉了, 模型用 6 个
   量价通道又重构了回来。机制: 质量因子与低流动性/低波动高度共线, 而这两维正是本模型族
   最强的暴露 (均约 −0.21)。**监督式剥离要改变因子暴露, 剥离维必须既非模型信息源、
   又不可被信息源重构** —— 质量与红利两个条件都不满足。

> **TMT 板块本身对量价模型友好是共性**: 三个候选换到 TMT 都涨 (+6.33~+12.68pp), 故 r6
> 的 26.04% 不可全部归因于本轮改动; 可归因的是「增益最大」这个相对事实。
>
> **单 seed 保留项不变**: r6 与 r5 同为单 seed 990203 可直接比; 与 r3 (5 seed 集成) 的
> 0.56pp 差距混有集成收益, 不构成 r6≈r3 的因果结论。

### 7.1E R6 Stage-2 树 (长/短/1:3 组合) 双域评价 (2026-09-11)

**做了什么**: 用 r6 的 3 seed weak (各 32 维, mean_seed 后仍 32 维) 按 SPEC §4.2
`server_single_tree` 与 `huayuan_short_ensemble` 两套口径训 LGBM, 再按
[用户裁决 2026-09-10] **长:短 = 1:3** 组合。标签为 §4.2 树监督底座 `y_neu`
(KNN240 peer 中性化的 10 日收益), 本地用 MPS 重算, 与 `train_r2._server_knn240_availability`
的有限格点集合**逐格对账一致** (940 万训练格点中 y_neu 非有限 0 个)。

**★ 三处已声明偏差 (不可当作完整复现)**:
1. **32 维单路而非 96 维三路** —— 华源 `W_Y = concat[daily, intraday, weekly]`,
   我们只训了 weekly。SPEC §4.2 已把这种情况定义为 per-path ablation。
2. **masked weak 而非 raw-unmasked** —— 按 `outer_join(...).fillna(0)` 语义填 0。
3. **短树的训练窗跨 checkpoint** —— 华源用 year(M) 的 checkpoint 对 [M−12月, M]
   重推 weak, 我们只能拼各年 serving weak, 故年初月份的 12 月窗里有 11 个月来自上一年模型。
4. 组合前两树各自**逐日截面 zscore** 再加权 —— SPEC 原文「材料没有二次组合口径」,
   标准化是让「1:3」有确定含义的前提 (长树训练集 800 万行、短树约 120 万行, 离散度不同)。

**★ 结果 (同窗口 2019-01-02 → 2026-08-17 / 1,849 交易日; 2018 无 prior 库故树从 2019 起)**

| 候选 | 全域 IC | 全域年化 | 全域相对 | TMT IC | TMT 年化 | TMT 相对 |
|---|---:|---:|---:|---:|---:|---:|
| r6 3seed 原始分数 | **0.1333** | **+19.72%** | **+9.26%** | **0.1353** | +23.88% | +9.65% |
| r6 单 seed | 0.1224 | +18.42% | +8.08% | 0.1240 | **+30.16%** | **+15.21%** |
| 长短组合 1:3 | 0.0845 | +14.91% | +5.07% | 0.1005 | +25.84% | +11.35% |
| 长树 (expanding prior-year) | 0.1029 | +13.52% | +3.80% | 0.1109 | +24.43% | +10.10% |
| 短树 (12 月窗) | 0.0704 | +13.42% | +3.71% | 0.0867 | +27.04% | +12.41% |

**结论 (三条)**:

1. **树的价值域依赖, 符号会翻转** —— 树相对 3seed 原始分数: 全域 **−4.81pp**、
   TMT **+1.96pp**。同一棵树同一配比, 换域结论相反; 单域判树是不充分的。
2. **1:3 在全域成立, 在 TMT 偏保守** —— 全域组合 (14.91%) 高于长树 (13.52%) 与
   短树 (13.42%) 两个部件, 互补成立; 但 TMT 上**短树单用 27.04% > 组合 25.84% >
   长树 24.43%**, 长树在拖后腿, 最优配比应更偏短树。近期时变信息在成长板块更值钱。
3. **两域冠军都不是树** —— 全域是 3seed 原始分数, TMT 是单 seed。IC 衰减链单调:
   0.1333 (原始) → 0.1029 (长树) → 0.0845 (组合) → 0.0704 (短树), 每加一层树就掉一截。
   机制指向 **32 维单路信息量喂不饱 200 叶子的树**, 而非配比问题。

> **短树的稳定性代价**: 全域相对回撤 −19.61%, 是长树 (−8.65%) 的两倍多; 组合的
> −15.78% 也主要由它贡献。用短树换收益要同时接受回撤显著变差。

### 7.2 标准 Backtest (FactorScoreBacktestParams, 见 exploration/backtest_r1*.py)

| 参数 | 月度 | 周度 | 来源 |
|---|---:|---:|---|
| `n_groups` | `20` | `20` | 📖 2024-02 p7 (中证全指 20 组) |
| `rebalance_mode` | `month_end` | 每周最后交易日信号；下一交易日执行 | P13；历史 `fixed_interval,period=5` 只能另标 `5D_single_origin` |
| `entry_lag` | `1` | `1` | P13 (T+1 close 调仓) |
| `direction` / `standardize` | `high` / `rank_pct` | 同左 | 高分做多, 评价层排序 |
| `winsorize_sigma` | `None` | 同左 | 两条源码均按原 score 排序/分裂，无评价前截尾；rank_pct 前不造边界 ties |
| `fuzzy_rebalance_start` | 默认 | `false` (单起点) | 周度单一调仓时点 |
| 费率 | 单边 `0.0015`、买卖对称、含印花税、纯比例 | 同左 | P13；一次完整换仓 round-trip=0.003，所有 NAV/年化/回撤报 NET |
| comparison baseline | 由具体实验显式指定 factor candidate | 同左 | 不创建市场/等权基准；R4 固定以 R3 Weekly 的绝对多头 NAV 为基准 |

## 8 Backtest 预期 (锚点)

| 锚点 | 判定口径 | 参考值 |
|---|---|---|
| A1 同口径比较 | 新执行项使用当前 `run_score_backtest` 与 P13；已有结果只有在 score/mask/参数/费率/日历/market identity/SHA 全门禁一致时才允许只读复用 | 不拿历史 GROSS 文件直接拼表，也不生成额外市场基准 |
| A2 native/fair 双视图 | 7 个核心候选同时报告 native 与逐日同日同股 fair-all；除 r2 外 6 个核心候选另报 fair-long | fair-all 只由 7 个核心候选求交；额外报告 r3-v3 较长交集；单 seed/diagnostic 不得进入正式 fair mask |
| A3 双树差异 | `server_single_tree` 与 `huayuan_long_ensemble` 分别报告 NAV、IC、换手、回撤、年度稳定性与 paired CI | 不预设“必须胜过 V3/r2”的数值门；以证据交付差异 |
| A4 输入域审计 | 特征清单 = 6 维纯量价 (多频率分支另行扩展), 禁基本面/估值字段 | — |
| A5 口径防漂移 | 训练入口必经 `_losscfg_for` 变体绑定; checkpoint 存 runtime 口径 | — |
| A6 R4 头宽消融 | R4 8/8 与 R3 16/16 formal 先过同轴同 finite-mask 门；公共 mask SHA 必须等于 R3 已完成 native mask SHA。只新跑 R4 monthly/weekly，R3 monthly/weekly 只读复用 | 精确 2 个新回测、2 个复用输入、4 个比较坐标、2 个相对比较；新输出只含绝对指标与 R4/R3 相对量，不得带等权/benchmark/excess 字段 |
| A7 R4 daily/intraday+Stage-2 消融 | 与 A6 同构硬门（同轴同 finite-mask、R3 只读复用门禁、P13 NET、无额外基准）；`huayuan_short_ensemble_combined` 无 R3 对应，只报 R4 native 绝对指标 | 全部区间截止 2026-06-01；weekly 比较按同口径重切 |

## 9 前视偏差清单

- [ ] **未来收益对齐**: `fwd_ret20` 只用于训练/验证; 推理与 `calc()` 禁止访问 T+1~T+21 收益。
- [ ] **mask 隔离**: CPU/GPU 的 train/eval/serving mask 逐位一致；serving mask 不依赖 `y_mse/y_rsq/y_eval/y_neu`。
- [ ] **训练标签截止**: `label_end <= train_asof`; 年末标签跨年样本不得进入服务下一年的训练集。
- [ ] **公告日 PIT**: 所有 matrix 消费用 `ann_date <= T` 切片。
- [ ] **scaler 前视**: scaler 只用 2005-2016 拟合, 全历史共用; 禁止用回测期数据重估。
- [ ] **横截面时序**: 损失只在单日 batch 内计算 (`batch_size_dates=1`); 推理必须 `model.eval()`。
- [ ] **双向 GRU 边界**: 双向仅作用于 [T-149, T] 窗口内, backward 方向不越过 T。
- [ ] **serving 一致性**: serving 年逐日推理, 特征/scaler/universe 与训练同源; 长窗重推 (若做树线) 必须用当期 checkpoint 全窗重推理。
- [ ] **树标签数值**: KNN 只用 `[t-240,t-1]` 历史收益找同伴；fwd10 只进入训练标签，不进入预测 eligibility。
- [ ] **树线 embargo**: server 仅裁紧邻目标年的最后 12 个截面；Huayuan LONG 严格复刻 `<= valid_dates[-12]`（实际丢 11 日）。两者均须验证训练最大 label_end 早于目标年预测边界。
- [ ] **LONG checkpoint 身份**: `(Y,seed)` 的 `[Y-11,Y]` 全窗只允许加载 `checkpoint(model_year=Y,seed)`，不得按历史年份换 checkpoint 或拼年度 serving。
- [ ] **预测 mask 无标签**: Stage-2 预测只依赖当期弱因子/feature eligibility；禁止先 inner-join `y_neu/fwd10` 再决定输出股票。
- [ ] **数据妥协**: matrix 越界必须停下询问, 不得降窗口/缩年限/改起点 (P13 同级)。

## 10 消融路径

**事实源**: [ABLATION_MAP.md](ABLATION_MAP.md) — SPEC 各假设条件在华源/东方历史报告与生产源码中的实验痕迹逐条溯源 (§A 源码坐实勿动 / §B 悬案 / §C 已消融关闭 / §D 开放路径排序)。r2+ 任何变体立项前必读, 且遵守 align skill 的 iteration_principles。

2026-07-10 用户裁决覆盖旧轮次排期：D1 的 daily 与 intraday 训练逻辑并入 r2 代码族实现；weekly 因 literal runtime mask 与 2017 warm-start 偏差单独进入 r3 干净重训。intraday 数据层 MISS 不得通过缩窗口、改字段或直读 raw 绕过。

2026-09-08 用户立项 **R5 监督式风险剥离**: 在 R3 weekly 骨架上把三个训练/早停标签全部换成 MSCI CNE5 (10 风格 + 32 行业 + 截距) 中性化残差 (§3.3A), 单 seed 990203、weekly 单路、2018–2026, 对照 R3 同 seed 单 seed 产物。这是 ABLATION_MAP §D 之外由用户直接开辟的新消融维度 (标签空间), 与 §D4 `train_eval_label_split` (标签**分离**) 正交 —— D4 问的是训练与早停该不该用不同标签, R5 问的是标签该不该先扣掉已知风险。R5 结论无论正负都**不回写** r1–r4 的原始收益口径。

## 11 版本记录

| 版本 | 日期 | 变更 |
|---|---|---|
| 1.8.2 | 2026-09-11 | **R6 Stage-2 树探索 (§7.1E)**: 3 seed weak → 长树/短树/1:3 组合, 标签 y_neu 本地 MPS 重算并与 KNN240 逐格对账一致。**结论: 树的价值域依赖且符号翻转** (相对 3seed 原始分数: 全域 −4.81pp / TMT +1.96pp); 1:3 配比在全域成立、在 TMT 应更偏短树 (短树单用 27.04% > 组合 25.84% > 长树 24.43%); 但两域冠军均非树方案。IC 衰减链单调 0.1333→0.1029→0.0845→0.0704, 机制指向 32 维单路信息量不足而非配比。同轮补训 seed 3407/1729, 3 seed 集成在全域优于单 seed (+1.30pp) 但在 TMT 劣于单 seed (−6.28pp)。 |
| 1.8.1 | 2026-09-10 | **R6 训练+四池回测完成** (§7.1D): 全域多头年化 +13.35% / TMT 板块 **+26.04%**, 对 r5 的领先幅度由全域 2.67pp 放大到 TMT 9.03pp; 新建 `gild_cn_eq_stock_universe_1d_sw_tmt_member` (申万一级 电子+计算机+传媒+通信) 承载 TMT 池。**两条负面事实同时记录**: ① 倾斜未体现为 CNE5 成长暴露 (r6 +0.0156 < r5 +0.0475) ② 剥离维被模型从量价重构回来 (质量 +0.1421, 与不做剥离的华源V3 +0.1383 几乎相同)。 |
| 1.8.0 | 2026-09-09 | 用户立项 **R6 成长倾斜**: 只剥质量(PB-ROE)+红利(股息率), 成长/市值/行业及其余量价派生风格全部保留 (§3.3B); 采用**秩空间回归**(与 r5 顺序相反, 实测剥离维秩相关由 ±0.067 压到 ±0.008); 新建股息率 matrix; 按用户裁决把 PB-ROE 沿依赖链回溯到 2006-01-25, 训练样本损失 30.3%→0.53%。 |
| 1.7.2 | 2026-09-09 | 新增 §7.1C **R5 因子评价参数**: 10/20 组 × 月度/周度四套, entry_lag=1 + 单边 0.0015 NET, all_market ∩ 上市≥365 ∩ 非 ST ∩ 非停牌; 基准本轮用同池等权 (明示偏离 §7.2, 因 R3 同 seed 基线尚在阿里云未取回), 并登记 baseline_pending 与单 seed 噪声下界未测的解读限制。 |
| 1.7.1 | 2026-09-08 | **修正 §3.3A 回归拟合样本域**: 明确规定逐日 OLS 只在训练准入域 (`base_train_mask & cne5_available`) 内拟合。原实现在「全部有暴露且有标签」的更宽样本上拟合, 使被排除的次新/停牌股主导市值系数, 反向给训练残差注入市值倾斜 (训练样本上与市值秩相关 −0.027 → **+0.405**, 修正后 +0.002); 该缺陷会让十条年链全部吃到污染并使 r5↔r3 对照不可归因。`cmd_build_pack` 相应重排为 mask 先于中性化。 |
| 1.7.0 | 2026-09-08 | 用户立项 **R5 监督式风险剥离实验**：新增 §3.3A CNE5 中性化标签口径 (10 风格 + 32 官方行业 + 截距, lstsq 最小范数解, 先残差后 rank_cdf)，三个标签 (`y_mse`/`y_rsq`/`y_eval`) 全部改用残差；变体 `weekly_r5_barra_neutral` 沿用 R3 weekly 全部骨架与 16α+16risk 头宽，单 seed 990203、2018–2026、featurize 单张 4090；新建 11 个 `mkt_cn_eq_stock_barra_cne5_1d_*` matrix (MSCI 官方源) 并完成 99.89% 覆盖率实测。**显式偏离** §3.1「原始收益不中性化」，仅 R5 生效，不回写 r1–r4。 |
| 1.6.3 | 2026-07-24 | 用户裁决 §7.1B：daily/intraday stage1 复刻 weekly 头宽消融（R3 native 基线只读复用，轴不一致 fail-closed）；stage2 `huayuan_long_ensemble_combined` vs R3 复用、`huayuan_short_ensemble_combined` R4-only native；全部回测截止 2026-06-01，weekly 按同口径重切。 |
| 1.6.2 | 2026-07-21 | 补齐 R4 专用 Stage-2 编排与 exact-set gate；R3 wrapper 禁止复用，R3 label cache 保持物理只读，旧 pack identity 的确定性重算证明只落 R4 reference namespace。 |
| 1.6.1 | 2026-07-20 | 固化双执行面事实拓扑：资产 001 的 ECS 仅通过精确 `kubectl exec` 进入 2×H20 Pod，资产 002 直达 2×RTX PRO 5000 物理机；两端分别只有 GPU0/GPU1，并通过统一根挂载 `/lakebase` 共享研究代码、状态与产物。 |
| 1.6.0 | 2026-07-20 | 用户扩展 R4：新增 Daily/Intraday 8/8 clean 训练，保留已完成 Weekly；四卡先做 Daily 前四 seed 一卡一链的 H20/5000 Pro 效率实测，再按显存/吞吐调度；三路完成后分别构建华源 SHORT 月滚动树与 LONG 长窗树，禁止无源码依据的长短二次组合。 |
| 1.5.2 | 2026-07-16 | 用户裁决 R4 对比只新跑 R4 monthly/weekly，R3 `stage1_weekly_ensemble` 结果只读复用；新增 score/mask/P13/market/SHA 复用硬门，比较产物移除额外等权基准，仅保留 R4/R3 绝对指标、相对净值与 paired CI。 |
| 1.5.1 | 2026-07-15 | 固化 R4-vs-R3 Weekly 受控头宽消融：两 formal 同轴同 finite-mask 硬门、公共 fair mask、monthly/weekly 共 4 项 P13 NET 回测与 2 个描述性相对比较。 |
| 1.5.0 | 2026-07-15 | 用户立项 R4：仅 Stage-1 Weekly；唯一算法差异为 alpha/risk 两头均 16→8、weak 32→16；独立 clean namespace、2017→2026 五 seed 年链、正式 2018→2026，不训练 daily/intraday/Stage-2。 |
| 1.4.1 | 2026-07-14 | 用户选择 core-40：28 个研究 score 继续保留，但正式 20 组 RQAlpha 只跑 7 个核心候选；monthly/weekly × native/fair-all/fair-long 精确展开 40 项，fair-long 排除 r2；单 seed/per-path diagnostic 改为 score/IC 诊断，不得收窄正式 fair mask。 |
| 1.4.0 | 2026-07-13 | 用户选择 C：并列固化 `server_single_tree` 与 `huayuan_long_ensemble` 双树语义；新增三路/树级 per-path 诊断、KNN240 数值标签与 LONG 重推身份、label-independent prediction mask、native/fair 双视图及 P13 单边 0.0015 NET 统一回测。 |
| 1.3.6 | 2026-07-13 | 拆分 r3 checkpoint/内部 serving `2017–2026` 与正式 formal `2018–2026`；最终 gate 增加发布边界校验；明确 r1 9 年窗与 faithful r2/r3 10 年窗。 |
| 1.3.5 | 2026-07-12 | 用户将 H20 并发调整为每卡 2 个进程；固化 4 个显式绑卡、互斥 `(path,seed)` worker 与 epoch resume 热重启，算法语义不变。 |
| 1.3.4 | 2026-07-11 | 新增 faithful 8+48 定向 full DQ 与 intraday 槽间结构门，报告落 gitignored logs。 |
| 1.3.3 | 2026-07-11 | 补齐个人 StateIndex registry bootstrap/class 刷新与 SQLAlchemy 依赖，禁止以空 registry 绕过 class-first executor。 |
| 1.3.2 | 2026-07-11 | 固化 aliyuncs H20 窄路径兼容环境、`datetime.UTC` 等价 shim、环境指纹与真机硬门；不扩展为平台级 Python 3.10 支持。 |
| 1.3.1 | 2026-07-11 | r3 数据启动门控收敛到 faithful pack 实际消费的 8+48 matrix；强制 store/footer/覆盖期、build-pack 内建 preflight 与 Lakebase 数据根身份检查。 |
| 1.3.0 | 2026-07-11 | 用户明确阿里云 r3 覆盖 weekly/daily/intraday × 5 seeds；新增 2×H20 显式绑卡与单卡单 seed 年链调度契约。 |
| 1.2.1 | 2026-07-10 | 补齐 server literal 缺失语义：KNN 日收益前值填充、`feat_day` 逐字段 `ffill(limit=5)` 后判主路可用；纳入 r3。 |
| 1.2.0 | 2026-07-10 | 用户批准 daily/intraday r2；确认 weekly r2 样本 mask 与 2017 warm-start 为重大语义差异；立项 weekly r3 干净重训；拆分 train/eval/serving mask；登记 intraday 48 matrix 实际 MISS。 |
| 1.1.0 | 2026-07-07 | 立项 weekly r2 faithful 打包复刻。 |
| 1.0.0 | 2026-07-07 | r1 seq150 基线迁入。 |
