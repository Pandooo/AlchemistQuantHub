# SPEC — xlstm_factorvae_multifreq (GRU base)

> ⚠️ 目录/项目名 "xlstm" 为历史遗留; 模型已定型为 **ResNet1D + 双向 GRU + ASTGNN**, xLSTM 弃用 (见 §1 研究轮次表)。标准化入库时再统一改名。

> **用途**: 人与助理在动代码之前对齐逻辑的合约文件。
>
> **★ BaseFactor 注册字段 (必填, 与 factor.py Factor 类一一对应)**:
> - **factor_code**: `XLSTM_FVAE_COMBINED` (⚠️ 历史标识符, 早于 GRU 定型; 标准化入库时改名)
> - **factor_name**: `GRU-FactorVAE多频率合成因子`
> - **author**: `panyue`
> - **version**: `0.3.0-r4-gru` (编码器定型 = ResNet1D+双向GRU+ASTGNN, xLSTM 弃用; 16α+16risk 框架 / joint loss = L_mse(fwd20)+L_r2(fwd20)+L_orth(32因子) (定型口径 rankic_weight=0→L_rankic关; short=long=20) / 连续 fwd_ret / lr1e-4+clip15+训练窗9年 / 早停val_r2 / bf16(GRU局部fp32) / 6维纯量价特征; 研究轮次见 §1, 详见 `rounds/r4/R4_IMPROVEMENT_REPORT.md`)
> - **category**: `other`
> - **market**: `CN_STOCK`
> - **frequency**: `D`
> - **description**: `周度、日度、分时三特征集由 ResNet1D+双向GRU+ASTGNN (GRU base) 打分后经 FactorVAE 方差感知聚合的日频深度学习 alpha 因子`
>
> **★ SPEC 独有字段 (BaseFactor 无)**:
> - **来源类型**: `self_built`
> - **来源报告**: `自研, 参考东方证券 AI 量价系列、ABCM、华泰多频率/全频段报告`
> - **文献ID**: `self_built_xlstm_factorvae_multifreq`
> - **因子族**: `nn_multifreq_alpha`
> - **风格预分类**: `multi_frequency_deep_alpha`
> - **架构路径**: `multi_stage`
> - **架构依据**: `Stage-1 训练 Daily/Weekly/Intraday 三个 ResNet1D+双向GRU+ASTGNN (GRU base) 模型输出 OOS score/variance; 当前主线 Stage-2 FactorVAE 只消费 Stage-1 OOS 产物并聚合为终端因子; 后续研究追加 weak-factor XGB Stage-2 与 FactorVAE-pro Stage-2 分支`
> - **start_date_repro**: `2018-01-01`
> - **end_date_repro**: `2026-06-19`

## 1 来源

**报告标题**: 自研 ResNet1D+双向GRU+ASTGNN (GRU base) 多特征集打分 + FactorVAE 聚合单因子。

**报告作者/机构**: panyue / AQH self-built。

**文献ID**: `self_built_xlstm_factorvae_multifreq`。

**复现起始**: `2018-01-01`。

**复现截止**: `2026-06-19` 或最新可用交易日。当前 RiceQuant 1m raw 与 `mamba_fvae_intraday_*` matrix 水位为 `2026-06-12`；若 score/backtest 到 `2026-06-19` 被数据水位卡住，必须停下让用户在修数据、改区间、改参数中选择。

**研究轮次与结论 (r1→r4, 2026-06-26 编码器定型)**:

经 r1-r4 多轮消解, **Stage-1 编码器骨架定型 = ResNet1D(out16) + 双向 GRU(hidden 64, 2 层) + ASTGNN risk 头**(= 华源/东方 ABCM 原作者真实生产骨架, 源 `tmp/ABCM`); **xLSTM 已弃用**。判定全程 rankic=0 / weekly / 同口径, 按全样本 G20 + v3 fair-universe(同日同股交集)对照:

| 消解 | 测了哪些变种 | 结论 |
|---|---|---|
| 截面 risk 头 | hgraph / isab / astgnn / xattn / fagcn / gatv2 / master | 全 ≈linear 基线 (G20 无 edge); hgraph/isab 低秩瓶颈压扁顶组已退役 → **截面结构非瓶颈** |
| base 编码器旋钮 | (xLSTM 上)pos 位置编码 / h2 减头 / d2 减深 / do2 dropout | 2018-2022 全 ≈linear (累积 G20 ~0.9 / IC ~0.12), 够不到 v3 (G20 2.21 / IC 0.20) → **xLSTM 旋钮非瓶颈, 瓶颈在编码器架构本身** |
| **编码器 A/B 决定性** | ResNet1D+xLSTM vs ResNet1D+双向GRU (其余 held constant) | **双向 GRU 在 G20 稳胜 xLSTM (2018-2019 +5.8pp), closes ~1/3 的 v3 gap → GRU 是本策略最适配的循环核心** |

> v3 fair-universe 复核: v3 碾压非覆盖度伪因 (universe 仅解释 ~3% 优势), 是真因子质量; v3 票池规则 = 非科创满 1 年 + 科创满 2 年 (时变), 对比统一 mask 到 v3 每日实际覆盖。

**当前定型基线** (`weekly_r1_rgru_astgnn`): ResNet1D + 双向GRU + ASTGNN, 16 alpha + 16 risk, joint loss = L_mse(fwd20) + L_r2(fwd20) + L_orth(32因子) — **定型口径 `rankic_weight=0` / `val_metric=r2` / `short_horizon=20`(短=长=20, RankIC 项关; 2026-06-26 用户裁决, 推翻早前 "RankIC locked" 约束)**, lr 1e-4 / clip 15 / 训练窗 9 年 / 早停 val_r2 / bf16(GRU 局部 fp32)。v3 仍领先 (gap 余 ~2/3, 在 alpha 侧 logic-layer = 特征/标签/损失, 为后续方向)。

**仍生效的固定口径**: batch=1 (每日全截面); intraday 用已批准 `mamba_fvae_intraday_*` 临时 matrix; RankIC 参与训练目标(主线); Stage-2 低相关 = K 潜因子贡献项 `beta_k*z_k` 截面正交; 不人为中性化标签 (ABCM 原则); Featurize 默认 2 进程, 空闲升 3。

**特征集实验 (r4, 2026-06-27, 进行中)**: 模型侧五旋钮 (编码器/截面头/seed数 5·8·15/seed聚合/因子数 5·10·16·24) 经 r4 消解**全部饱和** (全 IC≈0.11-0.12, 远低 v3 0.162), gap 确认 100% 在 **alpha 侧 = 特征/标签/损失**。首个 alpha 侧实验 = **特征集扩展 6→9 维** (变体 `weekly_r1_rgru_astgnn_feat9`, GRU+ASTGNN 架构 held constant, 仅加 3 特征, d_in 6→9):

> - **7 流通换手率** = `amount / (circulation_a × close)` (= amount/流通市值; 与现 turnover=amount/总市值 同处理 → 周K块内 **block-sum**);
> - **8 盘前委比** = `(Σb1-5_v − Σa1-5_v)/(Σb1-5_v + Σa1-5_v)` (集合竞价五档挂单委比 ∈[-1,1]; 周K块内 **block-mean = 5 日周均值**, 用户 2026-06-27 口径; 不÷末日close);
> - **9 开盘后半小时换手** = `vol30 / circulation_a` (vol30 = 09:31-10:00 首 30 分钟 sum(volume); 用户裁定聚合量=成交量; 周K块内 **block-sum**)。
> - **数据**: 3 个新 base matrix (`ricequant_cn_eq_stock_shares_1d_circulation_a` / `..._openauction_1d_weibi` / `..._quote_1m_vol30min`, 已建+audit, 见 §5.1)。
> - **⚠️ 数据口径 (P13, 委比 2015 起)**: open_auction raw 仅 2015 起, model_year 2018-2023 的 9 年训练窗含 pre-2015 → 委比那段 **填中性 0** (用户 2026-06-27 裁决 (a): 新特征晚启的标准处理, 不缩窗/不动训练超参; serving 各年用近期数据均有委比, 不受影响)。circulation_a/vol30 覆盖 2009-2026, 无此问题。
> - **判定**: feat9 vs 6 维定型基线, 同 5seed / 2018-2026 / v3 fair-universe, 看新特征补多少 v3 gap; 胜则升格定型并补 §3/§4 全量 SPEC。
> - **★ 结果 (2026-06-28, 失败, 不升格)**: 全样本 feat9 IC **0.115 ≈ 6维基线 0.114** (+0.001, 截面SE~0.003-0.005 内不显著); 多空 0.045≈0.045; 累计RankIC 232 vs 231 全程贴合; 新增 2025/2026 两年 feat9 反略输基线 (0.128<0.131 / 0.057<0.069)。v3 仍 0.162 (累计328) 远超。**这 3 个微结构/规模特征不是 v3 gap 来源, feat9 变体不升格定型** (定型仍 6 维 `weekly_r1_rgru_astgnn`)。3 个新 matrix 留用 (后续特征实验可复用)。下一 alpha 侧候选: 多频率融合 (daily+intraday, 最高价值未试) / 逆向诊断 v3 暴露 / 标签-损失经济化。

**多频率实验 (r4, 2026-06-28, 进行中, 用户裁决)**: 失败 2 次盲试 (模型侧×5、feat9特征×3) 后, 转**多频率融合**结构杠杆 (项目本命: daily+weekly+intraday 三频, 现仅 weekly = ~1/4 信息)。第一步 = 训练 **daily 单频模型** `daily_r1_rgru_astgnn_a5` (daily 频率 30 步 + 定型 GRU+astgnn + 5α/5risk[沿用 weekly a5 最优头数] + 6维特征), 5seed×2018-2026 on 4090a。判定: daily-a5 vs weekly-a5(`formal_a5_5s`) vs 6维weekly基线 vs v3; 之后 daily+weekly FactorVAE 方差感知融合看双频是否补 v3 gap。变体已加 train_r4 DATASET_VARIANTS/RISK_HEAD/ENCODER_CFG/NHEAD 四处, smoke 通过 (raw 6维/model_seq30/5头)。

**★★ 代码审计 + 8 bug 修复 + 决定性重训 (r4, 2026-06-28, 用户质疑"无数轮实验都≈0.11")**: 多 agent 审计 (vs ABCM 源码 tmp/ABCM, 审计 task w30ead9et) 发现训练管线多个 bug **污染了几乎所有历史实验** —— "模型侧五旋钮饱和"与"feat9特征无效"两个结论**大概率作废**。已修 8 项 (本地 smoke+parity+单测全验, `tests/test_xlstm_r4_agg_parity.py`):
> 1. **口径三旋钮未绑变体名 + cmd_fleet 丢 --rankic-weight/--val-metric/--short-horizon flag** (真实远端入口=fleet per cloud_deploy) → 历史消融全部回退**错误默认口径** (rankic_weight=1.0/val=rankic/short=10), 即"架构无关0.11"的结构性主因。修: `_losscfg_for` 把口径绑定变体名 (所有 *_r1* = rw0/val_r2/short20), cmd_train_stage1/smoke 应用, checkpoint 存 runtime 口径 (provenance)。
> 2. **feat9 GPU 聚合 `_aggregate_weekly_kline_t` 只写 6/9 通道** (torch.empty) → feat9 三新特征训练吃垃圾 (feat9 实验作废)。修: 补 6/7/8 通道 + torch.full(nan)。
> 3. **train/serve NaN skew**: 全NaN块 torch(±inf→clamp极值) vs numpy(NaN→0) 反号。修: torch 全NaN→NaN 镜像 numpy (parity 测逐元素一致)。
> 4. **早停 noisy soft-RankIC 冻结@epoch1** (91 ckpt epochs_ran≈21)。修: val_metric=r2 绑定 + EARLY_STOP_MIN_EPOCHS=10 warmup。
> 5. **biGRU 池化 `out[:,-1,:]`** backward 方向只见最后1步 (半数维度退化)。修: 取 `h_n` 末层 forward+backward 拼接。
> 6. **scaler per-feature(6) → per-position(seq,n_feat)** 对齐 ABCM stats.py 逐位置归一化 + K=7→7.5。
> 7. **#5 训练 universe = 全市场** vs v3票池。修: 逆向 v3 规则 = **非科创满1年 + 科创(2025前满2年/2025起满1年) + 剔ST/停牌** (验证 v3 97-100%⊂规则 2018-2025), `_seasoning_ok_mask` 替原 listed>=60d (000985 直取因 ricequant license 全过期不可行, 逆向规则覆盖全训练窗 2009-2026)。
> 8. **calc 路径 `_load_stage1_r4` 漏传 encoder_type/risk_head_type** (gru/astgnn checkpoint load 错配)。修: 补传。
> bottleneck agent **实测洗清特征/scaler/聚合非信号损失源** (scaler后spearman0.9999); 损失逐项=ABCM (排除)。
> **决定性重训 (2026-06-28 完成, 天花板确认为真)**: 干净代码 weekly_r1_rgru_astgnn 全样本重训 (5seed×2018-2026, 全fix, 口径[变体绑定]) vs 旧 bug 代码: **新定型 IC 0.115 ≈ 旧 0.114 (+0.0007, SE 0.0036, 完全不显著); 都远低 v3 0.162**。难年互有胜负 (2022 新+0.018 / 2024 新-0.021 净抵消)。→ **8 个 bug 是真的但不是天花板成因; "模型侧饱和、gap 真在 alpha 侧"确认 (审计的"口径bug→0.11伪象"假设被全样本否证)**。bug 仍值得修 (正确性 + a6/feat9 复测才有效)。后续: PHASE B a6(六头)/feat9(九特征) 干净代码复测; 真杠杆在 alpha 侧 (逆向 v3 / 多频率融合 / 标签损失)。

**★★ PHASE B 干净代码复测 + 可信边界核验 + v3 锚定位 (r4, 2026-06-29)**: 8 bug 修复后的干净代码 PHASE B 复测在远端 `nvda4090a` (重启换端口, 现 **40545**, 由 `config/auto_compute.yaml` 动态读) 推进中 —— DAG 串行 a6 (`weekly_r1_rgru_astgnn_a6`, 6α+6risk) → feat9 (`weekly_r1_rgru_astgnn_feat9`, 9 维特征), 5seed×2018-2026, 定型口径 `--rankic-weight 0 --val-metric r2 --short-horizon 20` (变体绑定)。当前 **a6 15/45** (2018-2020 done, 2021 训练中), **feat9 0/45** (排 a6 之后; 旧轮 bug 污染 checkpoint 已清, 从头重训)。

> **可信边界核验 (多 agent workflow + 实测远端盘点, 2026-06-29)**: 审计 bug 修复落地切点 = **`factor_r4.py` mtime 06-28 06:37** (数值修复, 含 `MAD_K=7.5` 等 8 bug); `train_r4.py` mtime 06-28 14:20 仅新增 a6/feat9 dataset 编排 (非数值, 不回溯影响基线)。
> - **可信 (06:37 后训练)**: 定型基线 `weekly_r1_rgru_astgnn` (**5 seed** 非 15, 45/45, 07:19+ 全程在修复后 → 干净) / a6 (进行中, 跑完即可信) / 新 feat9 (待重训)。
> - **作废 (06:37 前训练)**: `weekly_r1_rgru_astgnn_a5`/`_a10`/`_a24` (06-26/27)、旧 feat9 (06-27)、下游定型产物 `rounds/r4/results/stage2_tree_subset/formal_{a5,a24,merged}_factor.parquet` (06-27, 基于旧 a5/a24) — 用户 2026-06-29 裁定 **先留存不删**。
> - 远端已清 39 个孤儿 `.lock`/`.resume.pt` (xl_gru/weekly_r0/weekly_r1/daily_r1_a5, 均非当前 DAG)。
> - **v3 对比锚定位**: 华源远端 v3 = standard factor **`REMOTE_HY_SCORES_V3`** (third_party_score), code `.data/factor/code/other/remote_hy_scores_v3/v1`, score `.data/factor/result/other/remote_hy_scores_v3/score.parquet` (2017-12-29→2026-06-24, 2055日×5366股; cache 末日略滞后, 需要时 `factor-standard update REMOTE_HY_SCORES_V3`)。下游三方对比 = 基线 `weekly_r1_rgru_astgnn` (远端待回收) + `REMOTE_HY_SCORES_V3` (本地 ready) + a6/feat9 (新候选)。
> - 监控 cron `logs/runs/xlstm_r4_monitor` 已修 (动态读 config 端口 + a6/feat9 真实进度 + metrics 时效护栏)。
> - ⚠️ §3 `featurize_remote` 仍写 `nvda40902`, 实际已迁 `nvda4090a@40545` (重启换端口由 config 动态托管); 该 param 行待单独更新。

**是否废弃**: 否。

**关键摘录/证据**

- p5 (§数据说明): 东方 2022-03-28 明确使用 rawbar、mschars、l2chars 三个日度时序数据集，时序长度为 30；rawbar 包含复权高开低收、VWAP、成交量；预处理参数由 2016 年前数据估计。
- p8 (§模型训练设置): 东方 2023-06-06 明确 batchsize 为每个交易日所有个股；本项目固定 `batch=1`，即每批 1 个交易日截面。`batch_size_dates` 不再调参；编码器/损失已按 r4 定型 (ResNet1D+双向GRU+ASTGNN + joint loss, 见 §1/§4)。Adam+clip=15，early stop=20；原系列目标为 T+1 收盘至 T+11 收盘收益率，本项目按用户 2026-06-20 指令改为日频、预测未来 20 个交易日涨跌。
- p6 (§数据图片): 东方 2023-08-24 明确 week 是过去 150 个交易日按每 5 日一张 6x5 数据图片，msnew 是过去 30 日、每日 8 根半小时 K 线形成 5x8 数据图片。
- p5 (§抗噪引言): 东方 2023-12-12 明确 AI 量价框架包含 week/day/ms/l2；周度和分钟线分别由每五个交易日日 K 线和每日半小时 K 线形成矩阵数据，再经 ResNets 提取频率特征。
- p4 (§自适应图网络): 东方 2024-02-28 明确周度/日度/分钟线/Level-2 数据集定义，并将评价口径设为 T+1 至 T+11、每十个交易日计算 RankIC；本项目保留多频率特征工程，目标窗口按用户新要求改为 20 个交易日。
- p7 (§ABCM): 东方 2024-11-05 把收益分解为 alpha/beta/noise，并用原始收益标签解释 alpha/risk；本项目继承 ABCM 的原始收益标签原则，不做人为中性化，但标签类型改为未来 20 日涨跌分类。
- p6-p10 (§DFQ-XGB): 东方 2024-08-15 明确树模型需要人工构造时间依赖特征，采用 5/10/20 日均值与标准差，并给出两阶段 XGB: 第一阶段生成 score，第二阶段叠加 score 及其 5/10/20 日均值/标准差再训练。
- p11-p18 (§DFQ-FactorVAE-pro): 东方 2025-02-19 明确 FactorVAE-pro 的改进重点是 Feature Mask + Feature Reconstructor、VAE/EnvVAE 协同训练；样本外预测只使用无环境变量 VAE，不使用 EnvVAE 与重构器。

> 📖 **文献溯源补注 (2026-06-23, 回原文核验 alpha/beta + horizon 依据)** — 完整论证见经验 `.data/experience/auto-factor-replicate/panyue/entries/abcm_alpha_beta_horizon_provenance.md`:
> - **alpha/beta 分解本身依据扎实**: ABCM (2024-11) P7 三分解 `Ret=α+β+ε` + 双损失 (alpha→MSE 管方向 / risk→R² 只管解释力) + 网络结构不对称 (alpha 全连接 / risk 图网络) + 实证 (R²>Barra、risk 因子 RankIC<3% 干净)。有业务意义,本质 = 学一个比 Barra 更贴中高频的风险模型 + 正交剥离洗 alpha。
> - **但"alpha/risk 用不同 horizon、且 10/20 天"原文依据极弱**: ABCM 全文仅一句 "y1/y2 为不同频率的原始收益率标签" (P7),无具体天数、无长短指派、无经济论证、无消融。10/20 是 ABCM **评测口径** (RankIC T+1~T+11 / R² T+1~T+21),非训练标签;ABCM 的"中短期 vs 长周期"指**两个数据集 (日频/月频),都生成 risk 因子**,与 alpha 无关 (易被误植)。另两篇 (多频率 2023 / 日频 alpha 2021) 均**单一 horizon** (10 日 / T+2 单日)。
> - **结论**: r4 定型损失 short=long=20 (单 horizon, 对齐 20 日交付), RankIC 项关 (`rankic_weight=0`, 2026-06-26 用户裁决 B); horizon 为平台口径对齐的工程选择, 非原文设计。
> - **Stage-1 已同步 r4 口径 (2026-06-26)**: §4.1 Stage-1 编码器 + 损失已改为 r4 定型 — **ResNet1D+双向GRU+ASTGNN** + 连续回归 joint loss (`L_mse(fwd20)+L_r2(fwd20)+L_orth(32因子)`, 定型 `rankic_weight=0`/`val_r2`/`short20`, 无 BCE, 替换 r3 binary/BCE 范式)。⚠️ **遗留 (独立任务, 未在本轮 GRU 改写范围)**: §3 部分损失权重行 (`loss_bce_weight` 等) 与 §9 仍含 r3 表述; Stage-2 FactorVAE 聚合损失 (§4.2, `L_stage2` 仍含 BCE) 的范式同步待单独处理。

**依赖报告**

| doc_id | 标题 | 依赖内容 | 影响章节 | 已读状态 |
|---|---|---|---|---|
| manual_20260331_2b4851 | 基于循环神经网络的多频率因子挖掘 | day/ms 维度、训练窗口、优化器、early stop、标签 | 3/4/5/7/9 | 已读 |
| manual_20260331_fc35c5 | 基于残差网络的端到端因子挖掘模型 | week 5 日矩阵、msnew 半小时矩阵、ResNet+RNN 两阶段 | 3/4/5 | 已读 |
| manual_20260331_085dd6 | 基于抗噪的 AI 量价模型改进方案 | IFGSM、异常信号、week/day/ms/l2 框架确认 | 3/4/8 | 已读 |
| manual_20260331_72f449 | 自适应时空图网络周频 alpha 模型 | ASTGNN 图结构、评价口径、周度定义 | 4/7/8 | 已读 |
| manual_20260331_c6a1c3 | ABCM | 公共超参和原始收益目标集 | 3/5/7 | 已读 |
| manual_20260331_3d5b0d | 周频量价指增模型 | 30 日窗口、rawbar、5 seed、预处理统计量 | 3/5/7 | 已读 |
| local_pdf_20240815_dfq_xgb | DFQ-XGB，基于树模型的 alpha 预测方案 | 5/10/20 滚动统计、两阶段 XGB、Optuna/XGBoost 推荐参数、低相关集成 | 3/4/7/8/9 | 已读 |
| local_pdf_20250219_dfq_factorvae_pro | DFQ-FactorVAE-pro，加入特征选择与环境变量模块的 FactorVAE 模型 | Feature Mask/Reconstructor、VAE/EnvVAE 协同训练、decoder 共享、样本外预测禁用 EnvVAE | 3/4/7/8/9 | 已读 |

**华源说明**: 本地“华源”主要是“华源金工报告合集”来源标记，核心特征工程证据来自东方证券 AI 量价系列。华源证券本身命中的指数择时/行业轮动/PPT 不作为 1m/1d/1w 特征工程来源；本轮 RankIC/Decorr 权重参考已有 RNN 多频率参数裁决中的 `lambda_orth=1` 口径，并按用户 2026-06-20 指令设为不可修改项。训练迭代评价锚点使用远端华源因子 `remote_hy_scores_v3`，每年合成因子必须与 v3 做同日期、同股票交集的 fair universe 对齐对比。

> **实验参数化 (代码事实, 消解过程已收敛为 §1 研究轮次表)**: 截面 risk 头只进 risk 路径, alpha 头始终吃原始 emb 保持特质; batch 是当日全截面 `[N股,seq,feat]` (N=股票=leading 维), 截面 attention/分组直接在 N 维做 (无位置编码→置换等变)。`Stage1ModelR4(encoder_type=, risk_head_type=)` + `--risk-head` 已参数化: 历史默认 `xlstm`+`linear` 已弃用, **定型基线 = `encoder_type=gru`(ResNet1D+双向GRU) + `risk_head_type=astgnn`**。`joint_loss_r4(rankic_weight=)` + `--rankic-weight`/`--val-metric` 参数化。护栏: 全样本(含 2022/2024 弱市)验证 + 增量 IC + v3 fair-universe 对照, 不被局部胜利误导。

## 2 经济逻辑

多频率量价信号描述的是同一股票收益形成过程在不同时间尺度上的投影。日度特征捕捉短周期动量、反转、波动、成交活跃度和流动性；周度滚动块把日线数据压缩为更长周期状态，有助于降低换手并捕捉 150 日量价结构；分时特征从 1m 数据中聚合日内波动、成交集中度、尾盘/早盘交易和跳变信息，补充日线无法表达的微观结构。

编码器选用 ResNet1D + 双向 GRU 的经济含义不是引入新市场假设，而是用循环结构稳健编码量价序列状态：ResNet1D 前端做多尺度局部特征提取，双向 GRU 双向汇聚窗口内序列上下文(窗口内全为 ≤T 的历史，无未来信息)。经 r1-r4 消解，GRU 循环核心比 xLSTM 更适配本低信噪比截面任务(见 §1 研究轮次表)。FactorVAE 聚合把三个模型因子看作同一潜在 alpha 的带噪观测，使用方差感知先验对高不确定输出降权，目标是降低单模型噪声与过拟合。

失效条件:

- 交易制度或流动性结构变化导致历史分时微结构不再稳定。
- 1m 数据转译段与真米筐段的 bar 边界差异对日内特征产生系统偏差。
- 多模型输出高度同质化，FactorVAE 无法获得有效增量。
- 正式训练资源不足导致并发过高、I/O 堵塞或 loss 发散。

## 3 参数词汇表

| 参数 | 当前值 | 单位 | 约束 | 来源 | 影响 |
|---|---:|---|---|---|---|
| `seq_len` | `30` | 时间步 | >0 | 📖 2022-03 p5 | 三个特征集输入长度 |
| `weekly_block_days` | `5` | 交易日 | =5 | 📖 2023-08 p6 / 2024-02 p4 | Weekly 每步为 5 日滚动块 |
| `weekly_lookback_days` | `150` | 交易日 | = `seq_len * weekly_block_days` | 📖 2023-08 p6 | Weekly 覆盖约 150 日 |
| `daily_d_in` | `18` | 维 | >0 | [假设] ABCM D1 13 维扩展 + 用户禁止基本面字段但允许市场规模特征 | Daily 输入维度 |
| `weekly_d_in` | `18` | 维 | >0 | [假设] 用户明确 Weekly(d_in=18) + 用户禁止基本面字段但允许市场规模特征 | Weekly 输入维度 |
| `intraday_d_in` | `22` | 维 | >0 | 📖 2023-06 p5 | Intraday 输入维度 |
| `daily_weekly_no_fundamental` | `true` | 布尔 | 必须为 true | 📖 用户指令 2026-06-19 | Daily/Weekly 不得包含财报、盈利预测、分析师预期、行业基本面或 PE/PB/ROE 等基本面/估值字段；`market_cap/total_mv/csz` 按市场规模特征允许 |
| `intraday_matrix_prefix` | `mamba_fvae_intraday_*` | matrix 前缀 | [数据妥协] standard 前迁移到 data pipeline | 📖 用户指令 2026-06-19 | 现有 matrix 来源为 RiceQuant `cn_cs_quote_1m`，但构建脚本仍在 `mamba_factorvae/exploration`，对 pipeline 发现不可见 |
| `learning_rate` | `1e-3` | - | >0 | 📖 2023-06 p9 | Adam 学习率 |
| `optimizer` | `Adam` | - | - | 📖 2023-06 p8 | 优化器 |
| `batch_size_dates` | `1` | 交易日/批 | =1, 固定 | 📖 用户指令 2026-06-19 + 2026-06-21 最新裁决 | 每个 RankIC/Decorr 子损失只含 1 个交易日截面；不再使用多日期梯度累积作为调参项 |
| `dropout` | `0.1` | - | [0,1) | 📖 ABCM SPEC | 正则化 |
| `clip_value` | `3` | - | >0 | 📖 2023-06 p8 | 梯度裁剪 |
| `early_stop_patience` | `20` | epoch | >0 | 📖 2023-06 p8 | 早停 |
| `max_epochs` | `200` | epoch | >0 | [假设] 工程上限 | 防死循环 |
| `train_window_years` | `10` | 年 | >0 | 📖 2023-06 p8 | 年度训练窗口 |
| `val_window_years` | `1` | 年 | >0 | 📖 2023-06 p8 | 年度验证窗口 |
| `train_schedule` | `annual_warm_start` | - | 同 dataset/seed 前一年 checkpoint 必须优先加载 | 📖 用户指令 2026-06-20 | 年度模型热启动；首年无上一年 checkpoint 时冷启动 |
| `preprocess_winsor` | `median +/- 7*MAD` | - | - | 📖 2023-06 p8 | 去极值 |
| `preprocess_anchor` | `2016 年前` | - | 不含回测期 | 📖 2022-03 p5 / 2023-06 p8 | 预处理统计量 |
| `fillna_value` | `0` | - | - | 📖 2023-06 p8 | 缺失填充 |
| `history_window_bars` | `3000` | bar | 不得因数据缺口下调 | [假设] ABCM 已知参数 | 数据窗口 |
| `n_seeds` | `5` | 个 | >=1 | 📖 2022-03 p5 + 用户指定 | 训练任务数 |
| `rnn_hidden_dim` | `64` | 维 | >0 | 📖 ABCM ResnetABCMModel (对齐 hidden) | 双向 GRU 隐层宽度 (输出 128=64×2, proj 回 64) |
| `rnn_layers` | `2` | 层 | >0 | 📖 ABCM ResnetABCMModel | GRU 层数 |
| `bidirectional` | `true` | 布尔 | - | 📖 ABCM ResnetABCMModel | 双向 GRU (窗口内 ≤T, 无未来泄漏) |
| `resnet_out_channels` | `16` | 通道 | >0 | 📖 ABCM ResnetABCMModel (`tmp/ABCM`) | ResNet1D 前端输出通道 (内部 block 标准 1D-ResNet 近似, `_models.py` 未拷入) |
| `gru_dropout` | `0.1` | - | [0,1) | 📖 ABCM ResnetABCMModel | GRU 层间 dropout |
| `risk_head` | `astgnn` | - | linear/astgnn/... | 📖 ABCM 原版单头非对称图 | risk 头 (截面消解定型为 astgnn, 见 §1) |
| `loss_bce_weight` | `1.0` | - | >0；调参主轴, 记作 `lb` | 📖 用户 2026-06-20 指令 | 未来 20 日涨跌分类损失权重；RankIC/Decorr 固定不动时优先调低该项 |
| `loss_rankic_weight` | `1.0` | - | =1.0 | 📖 用户 2026-06-20 强制裁决 + 华源/RNN 正交口径参考 | Stage-1 soft-RankIC 必须参与梯度 |
| `loss_mse_weight` | `0.0` | - | >=0 | [假设] 分类标签不使用收益幅度 MSE | Stage-1 loss |
| `loss_nll_weight` | `0.1` | - | >=0 | [假设] 训练 variance head | Stage-1 uncertainty loss |
| `loss_decorr_weight` | `0.0` | - | Stage-1 不承载 K 潜因子正交 | 📖 用户 2026-06-21 纠偏 | Stage-1 只有 scalar score/variance，不再把 score 对输入暴露去相关误称为低相关惩罚 |
| `variance_floor` | `1e-4` | - | >0 | [假设] 防逆方差爆炸 | variance head |
| `K_syn` | `4` | 个 | >=2 | [假设] FactorVAE 首版推荐 | Stage-2 潜因子 |
| `beta_kl` | `0.01` | - | >=0 | [假设] 防 collapse | VAE KL |
| `kl_anneal_epochs` | `10` | epoch | >=0 | [假设] 稳定训练 | VAE KL anneal |
| `free_bits` | `0.05` | - | >=0 | [假设] 防塌缩 | VAE |
| `stage2_loss_rankic_weight` | `1.0` | - | =1.0 | 📖 用户 2026-06-20 强制裁决 | Stage-2 聚合输出 soft-RankIC 必须参与梯度 |
| `delta_decorr` | `1.0` | - | =1.0 | 📖 用户 2026-06-20 强制裁决 + 2026-06-21 纠偏 + `lambda_orth=1` 口径 | Stage-2 K 个潜因子贡献项 `C_k=beta_k*z_k` 的截面 off-diagonal correlation 正交惩罚 |
| `concurrency_default` | `2` | 进程 | >=1 | 📖 用户指令 2026-06-20 | Featurize 默认并发 |
| `concurrency_max_if_gpu_idle` | `3` | 进程 | >= default | 📖 用户指令 2026-06-20 | `nvidia-smi` 显示显存和利用率空闲时升到 3 |
| `featurize_remote` | `nvda40902` | 远端别名 | 必须存在于 `config/auto_compute.yaml#featurize.remotes` | 📖 用户指令 2026-06-20 | 指定训练机器 |
| `annual_v3_gate_pre2020_ratio` | `0.70` | 倍 | >0 | 📖 用户 2026-06-20 迭代指令 | 2018-2019 年度 fair RankIC / v3 fair RankIC 门槛 |
| `annual_v3_gate_post2020_cum_ratio` | `0.90` | 倍 | >0 | 📖 用户 2026-06-20 迭代指令 | 2020 年以后累计 fair RankIC / v3 fair RankIC 门槛 |
| `sample_in_quick_gate_enabled` | `false` for r3 full | 布尔 | r3 完整训练关闭硬停 | 📖 用户 2026-06-21 迭代指令 + 最新完整训练裁决 | quick gate 作为诊断参考；完整训练版本不因 0.20 样本内阈值阻断 |
| `sample_in_quick_gate_sample_size` | `5` | 个 | 1-15 | 📖 用户 2026-06-21 迭代指令 | 从 15 个基础计划中可复现随机抽样 |
| `sample_in_quick_gate_selection_seed` | `20260621` | 字符串 | 固定记录 | 📖 用户 2026-06-21 迭代指令 | 与 round/year 组合生成随机抽样，保证试验可回放 |
| `sample_in_quick_gate_min_mean_best_val_rankic` | `0.20` diagnostic; r3 non-blocking | RankIC | >=0 | 📖 用户 2026-06-21 迭代指令 + 最新完整训练裁决 | 5 个抽样单模型样本内 `best_val_rankic` 阈值保留为诊断参考；r3 完整训练不因该阈值停止 |
| `sample_in_quick_gate_target_oos_rankic` | `0.16` | RankIC | >0 | 📖 用户 2026-06-21 迭代指令 | 目标样本外 IC，用于推导样本内阈值区间 |
| `train_asof` | checkpoint metadata | 日期 | 必填 | [假设] ML checkpoint 审计经验 | 训练可见截止日 |
| `label_cutoff` | checkpoint metadata | 日期 | 必填 | [假设] ML checkpoint 审计经验 | 标签截止日 |
| `serving_start` | checkpoint metadata | 日期 | 必填 | [假设] ML checkpoint 审计经验 | 服务开始日 |
| `serving_end` | checkpoint metadata | 日期 | 必填 | [假设] ML checkpoint 审计经验 | 服务结束日 |
| `symbol_universe_asof` | checkpoint metadata | 日期 | 必填 | [假设] ML checkpoint 审计经验 | 股票池截点 |
| `eligibility_policy` | checkpoint metadata | 文本 | 必填 | [假设] ML checkpoint 审计经验 | 可交易样本规则 |
| `scaler_path` | checkpoint metadata | 路径 | 必填 | [假设] ML checkpoint 审计经验 | 预处理参数文件 |
| `label_end` | derived metadata | 日期 | 必填 | [假设] ML 前视审计经验 | 训练标签结束日 |
| `stage1_weak_factor_export` | `encoder_embedding` | - | [后续研究][待审] 从 checkpoint 推理导出，不改变当前训练 | 📖 用户 2026-06-22 + DFQ-XGB 特征构造逻辑 | 将 Stage-1 最后一层 `e_m` 作为弱因子集 |
| `stage1_weak_factor_dim` | `64` | 维 | [后续研究][待审] = `d_model` | 📖 用户 2026-06-22 | 每个 dataset/seed 输出 64 维弱因子 |
| `stage2_xgb_input_scores` | `15` | 列 | [后续研究][待审] `3 dataset * 5 seed` | 📖 用户 2026-06-22 | 一阶段正式因子输入 |
| `stage2_xgb_input_variances` | `15` | 列 | [本地验证][已审] `3 dataset * 5 seed`; variance 取 `log1p(max(variance,0))` 后按日截面 robust zscore | 📖 用户 2026-06-22 本地执行裁决 | 当前本地 r3 完整可见不确定性输入 |
| `stage2_xgb_input_weak_factors` | `960` | 列 | [后续研究][待审] `3 dataset * 5 seed * 64` | 📖 用户 2026-06-22 | 一阶段弱因子输入 |
| `stage2_xgb_local_r3_input_dim` | `990 + 7` | 列 | [本地验证][已审] 990=15 score + 15 variance + 960 weak; 7=XGB-1 score 与 5/10/20 rolling mean/std | 📖 用户 2026-06-22 本地执行裁决 | 18-20 弱因子补齐后的本地 XGB-only 完整验证输入 |
| `stage2_xgb_score_weak_input_dim` | `975 + 7` | 列 | [诊断验证][执行中] 975=15 score + 960 weak; 7=XGB-1 score 与 5/10/20 rolling mean/std | 📖 用户 2026-06-23 最新裁决 | 去掉 Stage-1 variance，隔离 variance 对聚合后收益的边际影响 |
| `stage2_formal_xgb_primary_feature_mode` | `score_only` | - | [后续研究][待审] | 📖 用户 2026-06-23 最新结论 | 下一轮主线只使用 15 个正式 Stage-1 score；weak/variance 不进入主搜索 |
| `stage2_formal_xgb_primary_model` | `xgboost_two_stage_report` | - | [后续研究][待审] | 📖 2024-08 DFQ-XGB + 用户 2026-06-23 最新结论 | 报告 XGBoost 两阶段模型优先，源码 LightGBM seedwise 只做诊断 |
| `stage2_formal_xgb_search_plan` | `rounds/r3/STAGE2_FORMAL_XGB_SEARCH_PLAN.md` | 路径 | [后续研究][待审] | 📖 用户 2026-06-23 最新结论 | 所有待审搜索空间、目标函数和 gate 的事实源 |
| `stage2_xgb_feature_windows` | `5,10,20` | 交易日 | [后续研究][待审] 只用 T 及 T 前已知 score | 📖 2024-08 DFQ-XGB p6 | 二阶段 XGB-1-score 滚动均值/标准差 |
| `stage2_xgb_target` | `cs_zscore_clip_fwd_ret20` | - | [后续研究][待审] 截面 zscore 后 clip [-5,5] | 📖 2024-08 DFQ-XGB p8 + 用户原始收益原则 | XGB 训练标签；不做行业/市值中性化 |
| `stage2_xgb_full_target_horizon` | `10` | 交易日 | [后续研究][待审] 18-26 全区间触发时使用 | 📖 `tmp/树模型/train3_stylenet.py` 使用 `ret_10day(s)_neutral` | 消解本地 fwd20 与华源树模型 10 日标签差异；中性化标签尚待进一步对齐 |
| `stage2_xgb_full_train_history_years` | `99` | 年 | [后续研究][待审] 表示使用可用全部 OOS 历史 | 📖 `tmp/树模型/train3_stylenet.py` LONG 版本长历史训练 | 对目标年 Y 使用所有 `stage1_oos/{model_year<=Y}`，避免单年度 OOS 训练样本过短 |
| `stage2_xgb_objective` | `reg:squarederror` | - | [本地验证][已审] | 📖 2024-08 DFQ-XGB 树回归口径 | XGB 回归目标 |
| `stage2_xgb_eval_metric` | `rmse` | - | [本地验证][已审] | 📖 XGBoost 回归常用验证指标 | early stopping 验证指标 |
| `stage2_xgb_tree_method` | `hist` | - | [本地验证][已审] 本地 CPU 训练 | [假设] 本地全市场样本效率 | XGBoost histogram builder |
| `stage2_xgb_num_boost_round` | `2000` | round | [后续研究][待审] | 📖 2024-08 DFQ-XGB 图 13 | XGB 树数量上限 |
| `stage2_xgb_early_stopping_rounds` | `40` | round | [后续研究][待审] | 📖 2024-08 DFQ-XGB 图 13 | 验证集 IC 早停 |
| `stage2_xgb_n_jobs` | `10` | 线程 | [后续研究][待审] 远端按 CPU/GPU 负载调整 | 📖 2024-08 DFQ-XGB 图 13 | XGB 并发 |
| `stage2_xgb_local_n_jobs` | `3` | 线程 | [本地执行][已审] 本地不过载优先 | 📖 用户 2026-06-22 本地负载控制 | 本地 18-20 与 18-26 自动触发 XGB 训练线程数 |
| `stage2_xgb_local_backtest_workers` | `3` | 进程 | [本地执行][已审] 本地不过载优先 | 📖 用户 2026-06-22 本地负载控制 | rqalpha 分组回测 worker 上限，避免默认开满 |
| `stage2_xgb_random_state` | `48` | seed | [后续研究][待审] | 📖 2024-08 DFQ-XGB p11 | XGB 随机种子 |
| `stage2_xgb_learning_rate` | `0.1` | - | [后续研究][待审] | 📖 2024-08 DFQ-XGB 图 13 | XGB 学习率 |
| `stage2_xgb_max_depth` | `9` | - | [后续研究][待审] | 📖 2024-08 DFQ-XGB 图 13 | XGB 树深度 |
| `stage2_xgb_min_child_weight` | `93` | - | [后续研究][待审] | 📖 2024-08 DFQ-XGB 图 13 | XGB 叶子最小权重 |
| `stage2_xgb_subsample` | `0.8` | - | [后续研究][待审] | 📖 2024-08 DFQ-XGB 图 13 | XGB 样本采样 |
| `stage2_xgb_colsample_bytree` | `0.7` | - | [后续研究][待审] | 📖 2024-08 DFQ-XGB 图 13 | XGB 特征采样 |
| `stage2_xgb_alpha` | `0` | - | [后续研究][待审] | 📖 2024-08 DFQ-XGB 图 13 | XGB L1 正则 |
| `stage2_xgb_lambda` | `200` | - | [后续研究][待审] | 📖 2024-08 DFQ-XGB 图 13 | XGB L2 正则 |
| `stage2_xgb_valid_tail_dates` | `60` | 交易日 | [本地验证][已审] 每个 model_year 的 OOS 尾部验证 | [假设] 与既有诊断脚本一致 | XGB early stopping 切分 |
| `stage2_xgb_xgb1_oof_folds` | `3` | 折 | [本地验证][已审] 按日期顺序分折；服务年用全 OOS 训练后的 XGB-1 | [假设] 降低 XGB-2 同标签 in-sample score 泄露 | 二阶段自反馈训练 |
| `stage2_xgb_max_train_samples` | `0` | 样本 | [本地验证][已审] 0 表示全量有效样本，不抽样 | 📖 用户 2026-06-22 “完整 XGB” | 本地完整训练样本 |
| `stage2_xgb_predict_batch_dates` | `20` | 交易日 | [本地验证][已审] | [假设] 控制内存峰值 | 推理批大小 |
| `stage2_fvae_pro_feature_mask` | `binary_mask` | - | [后续研究][待审] | 📖 2025-02 DFQ-FactorVAE-pro §2.2 | Stage-2 VAE 输入特征选择 |
| `stage2_fvae_pro_reconstruct_loss` | `enabled_weight_tbd` | - | [后续研究][待审] 权重实施前需审阅 | 📖 2025-02 DFQ-FactorVAE-pro §2.2.3 | Feature Reconstructor 辅助约束 |
| `stage2_fvae_pro_env_mode` | `date_env_cotraining_only` | - | [后续研究][待审] 样本外禁用 EnvVAE | 📖 2025-02 DFQ-FactorVAE-pro §3.2.3 | 环境变量协同训练 |
| `stage2_fvae_pro_env_size` | `17` | 维 | [后续研究][待审] 若沿用报告日期变量口径 | 📖 2025-02 DFQ-FactorVAE-pro 图 18 | 日期环境变量维度 |
| `stage2_fvae_pro_num_factor` | `48` | 个 | [后续研究][待审] | 📖 2025-02 DFQ-FactorVAE-pro 图 18 | VAE/EnvVAE 先验和后验因子数 |
| `stage2_fvae_pro_decoder_share` | `decoder_only` | - | [后续研究][待审] | 📖 2025-02 DFQ-FactorVAE-pro §3.3 Q1 | 两模块只共享 decoder |
| `stage2_fvae_pro_link_loss` | `prior_kl_only` | - | [后续研究][待审] | 📖 2025-02 DFQ-FactorVAE-pro §3.3 Q2 | VAE/EnvVAE 通过先验 KL 连接 |
| `stage2_fvae_pro_train_mode` | `single_path_joint_loss` | - | [后续研究][待审] | 📖 2025-02 DFQ-FactorVAE-pro §3.3 Q3 | 直接合并损失，不做三阶段训练 |

## 4 因子定义

### 4.1 Stage-1 单特征集模型 (ResNet1D + 双向GRU + ASTGNN)

对每个特征集 `m in {daily, weekly, intraday}`，构造 T 日可见的输入:

```text
X_m(i, T) in R[seq_len, d_in_m]
```

其中 `X_m(i, T)` 只包含 T 日收盘后已知的数据。模型:

矩阵输入来自 `ricequant_cn_eq_stock_quote_1d_close`, `ricequant_cn_eq_stock_quote_1d_open`, `ricequant_cn_eq_stock_quote_1d_high`, `ricequant_cn_eq_stock_quote_1d_low`, `ricequant_cn_eq_stock_quote_1d_volume`, `ricequant_cn_eq_stock_vwap_1d_vwap`, `ricequant_cn_eq_stock_turnover_1d_today`, `ricequant_cn_eq_stock_quote_1d_total_turnover`, `ricequant_cn_eq_stock_valuation_1d_market_cap`, `ricequant_cn_eq_stock_quote_1d_adj_factor`, `ricequant_cn_eq_stock_universe_1d_all_market_member`, `ricequant_cn_cs_st`, `ricequant_cn_eq_stock_quote_1d_suspended`, `ricequant_cn_cs_basicinfo_listed_date`，Intraday 临时使用 `mamba_fvae_intraday_*` 系列 matrix。

Daily/Weekly 输入字段允许量价、成交和市值规模类市场特征。`market_cap/total_mv/csz` 属于市场特征，允许进入；显式禁止财报、盈利预测、分析师预期、行业基本面、PE/PB/ROE 等基本面或估值字段。

```text
X_m -> ResNet1D(out 16) -> 双向GRU(hidden 64, 2层) -> proj(128->64) -> e_m
alpha_m = alpha_head(e_m)            # [N,16] 特质 (不经截面层)
risk_m  = risk_head(ASTGNN(e_m))     # [N,16] 系统性 (经截面 ASTGNN 交互)
score_m = alpha_m.mean(dim=1)        # 对外发布的单因子 score
```

> **编码器骨架 (定型, 2026-06-26)**: ResNet1D + 双向 GRU 是经 r1-r4 消解定型的编码器 (= ABCM 原作者真实骨架), xLSTM 已弃用; 完整结构 + 参数见 §4.1.2, 研究判定见 §1 研究轮次表。

Stage-1 联合损失 (r4 定型, 单日截面; 替换 r3 binary BCE 范式):

```text
L_stage1 = L_mse(alpha_mean, fwd20 zscore)            # alpha 学 20 日预测力 (short=long=20)
         + L_r2([1,alpha_mean,16risk] OLS 重构 fwd20)   # alpha+risk 学解释力 (神经版 Barra)
         + L_orth(32 因子 0.5·mean(corr²))              # 因子间正交
         + rankic_weight · L_rankic(alpha_mean 对 fwd20) # 定型口径 rankic_weight=0 → 此项关
```

**定型口径 (2026-06-26 用户裁决 B)**: `rankic_weight=0`(L_rankic 关) / `val_metric=r2`(早停 val_r2) / `short_horizon=20`(短=长=20) —— RankIC 项**不进定型损失** (推翻早前 "RankIC locked" 约束)。`joint_loss_r4(rankic_weight=)` / `--rankic-weight` / `--val-metric` 仍参数化, RankIC 开为可选实验分支。alpha 头吃原始 e_m 保持特质; risk 经 ASTGNN 截面交互后做 OLS 重构, alpha 对 risk 正交剥离提纯。

#### 4.1.1 后续研究: Stage-1 弱因子集导出

当前 r3 训练与已回迁 checkpoint 不改变。训练完成后，基于已完成 checkpoint 在 `model.eval()` 下对 val/test/OOS 服务区间重新推理，除 `score_m` / `variance_m` 外，同时导出最后一层表示:

```text
weak_m,s(i,T) = e_m,s(i,T) in R[64]
```

其中 `m in {daily, weekly, intraday}`，`s in {0,1,2,3,4}`。完整弱因子集规模为:

```text
3 datasets * 5 seeds * 64 dims = 960 weak factors
```

弱因子 cache 必须与正式 Stage-1 score 使用同一 checkpoint、同一 scaler、同一 PIT 输入和同一可交易样本池。建议路径:

```text
rounds/r{N}/results/stage1_oos_weak/{dataset}/{model_year}/seed_{seed}_weak.parquet
rounds/r{N}/results/stage1_serving_weak/{dataset}/{serving_year}/seed_{seed}_weak.parquet
```

弱因子 parquet 需包含 `date`, `order_book_id`, `weak_000` ... `weak_063`, `checkpoint_path`, `train_asof`, `serving_start`, `serving_end`。该产物是后续 Stage-2 训练特征，不作为独立 standard factor 发布。

#### 4.1.2 编码器骨架 (定型: ResNet1D + 双向GRU + ASTGNN, 2026-06-26)

> 本节记录定型编码器的**源码对齐**: 对齐对象是 ABCM 原作者**生产源码** `tmp/ABCM` (非研报口径)。源码 = 结构事实, 研报 = 推理依据, 两者并存。

**作者真实骨架 (已核实源码 `ResnetABCMModel`)**: **ResNet1D (resnet_out_channels=16) + 双向 GRU (hidden 64, 2 层, bidirectional=True)** → 16 alpha + 16 risk 头; dropout 0.1, weekly_steps 5, 纯量价 6 维。
- 源: `tmp/ABCM/ABCM_WEEK/train_abcm_week.py:221-285` (models_config + get_model); 类定义在 `_models.py` (`from _models import *`, **未拷入 tmp/ABCM**, 故 ResNet1D 内部 block 排布不可见)。
- 📖 研报对应 (保留, 供回顾作者思考逻辑): 东方 2023-08-24 p6 + 2023-12-12 p5 (week 150 日按每 5 日一张 6×5 矩阵, 经 **ResNets** 提取频率特征); manual_20260331_fc35c5 (残差网络端到端因子挖掘, **ResNet+RNN 两阶段**)。

**定型编码器** (`ResnetBiGRUEncoder`, 代码 `exploration/factor_r4.py`, 变体 `weekly_r1_rgru_astgnn`):

- **ResNet1D 前端**: stem `Conv1d(6→16)` + 2 个残差块 (Conv-BN-ReLU×2 + 残差);
- **双向 GRU**: hidden 64, 2 层, bidirectional, 层间 dropout 0.1 → 输出 128;
- **proj**: `Linear(128→64)` 回 d_model, 接 16 alpha + 16 risk 头, risk 经 **ASTGNN** (单头非对称图) 截面交互;
- 输入 6 维纯量价 (复权 OHLC + VWAP + turnover); `_models.py` 未拷入 → ResNet1D 内部按标准 1D-ResNet 近似 (用户 2026-06-26 批准)。

> **判定 (见 §1 研究轮次表)**: 截面头消解全 ≈linear (结构非瓶颈) → base 旋钮消解 (xLSTM 的 pos/h2/d2/do2) 全 ≈linear (瓶颈在编码器本身) → 编码器 A/B 决定性测试 **双向 GRU 在 G20 稳胜 xLSTM** → GRU 定型, **xLSTM 弃用**。**技术注**: GRU cuDNN fused cell 无 bf16 实现, 训练时 GRU 局部 fp32 (其余 bf16)。

### 4.2 Stage-2 FactorVAE 聚合

Stage-2 只消费 Stage-1 的 OOS score/variance:

```text
S_i(T) = [(score_daily, var_daily),
          (score_weekly, var_weekly),
          (score_intraday, var_intraday)]

f0_i(T) = sum_m score_m / var_m / sum_m 1 / var_m
```

训练期使用 `q(z | S, y)`，推理期只允许使用 `p(z | S)`。最终输出:

```text
F_i(T) = decoder(S_i(T), z_prior)
```

Stage-2 损失:

```text
L_stage2 = loss_bce_weight * L_bce
         + stage2_loss_rankic_weight * L_soft_rankic
         + delta_decorr * L_orth(C)
```

其中 `C_i,k = beta_i,k * z_i,k` 为第 `k` 个潜因子对股票 `i` 的贡献项；`L_orth(C)` 先在当日截面对每个 `C_k` 去均值/标准化，再计算 `corr(C)^T` 的非对角项平方均值，等价于惩罚 K 个潜因子之间的截面相关性。该项对应华源/ABCM 正交惩罚口径，不再使用 `corr(F, [score_daily, score_weekly, score_intraday])`。

#### 4.2.1 后续研究: Stage-2 XGB 弱因子集分支

该分支用于消解当前 FactorVAE Stage-2 对多头收益的损害，不改变当前 r3 Stage-1 训练产物。XGB 分支只在 Stage-1 checkpoint 和弱因子 cache 完整后启动。

XGB-1 输入:

```text
X_xgb1(i,T) = [
  score_{m,s}(i,T) for 3 datasets * 5 seeds,
  weak_{m,s,0:63}(i,T) for 3 datasets * 5 seeds
]
dim = 15 + 960 = 975
```

2026-06-22 本地 r3 验证分支更新: `stage1_oos`、`stage1_serving`、`stage1_oos_weak`、`stage1_serving_weak` 已完整覆盖 2018-2020 的 3 数据集 * 5 seed。18-20 XGB-only 本地验证使用完整弱因子输入:

```text
X_xgb1_r3_2018_2020(i,T) = [
  rank(score_{m,s}(i,T)) for 3 datasets * 5 seeds,
  robust_zscore(log1p(max(variance_{m,s}(i,T),0))) for 3 datasets * 5 seeds,
  weak_{m,s,0:63}(i,T) for 3 datasets * 5 seeds
]
dim = 15 + 15 + 960 = 990
```

该分支只用于本地验证“树模型 Stage-2 是否能缓解 FactorVAE 对多头的损害”。18-20 验证结果不继续跑 VAE 与原 Stage-2 对照，只与 `remote_hy_scores_v3` 做主要比较。

2026-06-22 18-20 正式因子 XGB 与弱因子 XGB 对比结论: 正式因子 baseline 的 G20 多头累计收益 `0.3832`、top30 累计收益 `0.5655`，弱因子版分别为 `0.3370`、`0.4562`；弱因子版 ICIR `5.48`、相对收益 `0.5503` 和回撤略优于正式因子 baseline 的 ICIR `5.34`、相对收益 `0.4663`，但多头绝对收益被削弱。两者均弱于 `remote_hy_scores_v3` 的 IC `0.1885` 与 G20 多头累计收益 `0.6569`。弱因子版特征重要性显示 `weak` 类特征贡献约 `86%~92%` 的 gain，正式 score 只占 `6%~12%`，说明弱因子并非没有信息，但在当前 XGB 结构下会压制正式 score 的强多头信号。后续全区间必须同时跑 `feature_mode=score_only` 与 `feature_mode=score_variance_weak`，不得只保留弱因子版本。

18-20 本地验证的 XGB-1 标签按 DFQ-XGB 树模型口径使用未来 20 日原始收益的截面 zscore 并截断:

```text
y_xgb(T) = clip(cs_zscore(fwd_ret20(T)), -5, 5)
```

该 zscore 仅用于树模型训练目标，不能解释为行业/市值中性化；回测评价仍使用 raw score 排序。

学习 `tmp/树模型/train3_stylenet.py` 后，后续 18-26 全区间 XGB 触发时改用长历史训练窗口和 10 日标签:

```text
train_years(Y) = all model_year <= Y within available stage1_oos cache
y_xgb_full(T) = clip(cs_zscore(fwd_ret10(T)), -5, 5)
```

华源源码标签为 `ret_10day(s)_neutral`，本项目当前仅先对齐 10 日预测周期；是否进一步构建行业/市值中性化 10 日标签需单独审阅。

XGB-2 输入在 XGB-1 原始输入上追加自反馈特征:

```text
score_xgb1(i,T)
mean(score_xgb1(i,T-w+1:T)), std(score_xgb1(i,T-w+1:T)), w in {5,10,20}
```

因此 XGB-2 额外增加 7 列。滚动统计必须只用 `T` 及 `T` 以前已经生成的 XGB-1 score；若在训练折内生成 out-of-fold XGB-1 score，必须记录 fold 边界，禁止用同一折标签训练出的 in-sample score 作为二阶段训练特征。

本地 r3 验证使用每个 `model_year` 的 `stage1_oos/{dataset}/{year}` 作为 XGB 训练/验证输入，并用 `stage1_serving/{dataset}/{year}` 推理该服务年全年的 score。XGB-2 训练阶段的 `XGB-1-score` 采用按日期顺序的 3 折 OOF 生成，服务年推理阶段的 `XGB-1-score` 由全 OOS 训练后的 XGB-1 生成。

正式产物:

```text
rounds/r{N}/checkpoints/stage2_xgb/{year}/xgb_stage1.json
rounds/r{N}/checkpoints/stage2_xgb/{year}/xgb_stage2.json
rounds/r{N}/results/stage2_xgb/{year}/score.parquet
rounds/r{N}/results/stage2_xgb/{year}/feature_importance_gain.parquet
rounds/r{N}/results/stage2_xgb/{year}/manifest.json
```

XGB 分支必须单独输出 IC、多头绝对净值、多头相对 v3 净值、20 组分组收益、20 组累计收益，并与当前 Stage-2 FactorVAE、Stage-1 ensemble、`remote_hy_scores_v3` 同日期同股票交集对比。

2026-06-23 全区间审计更新:

- `stage2_xgb_formal_full_2018_2026` 是有效的正式因子 XGB baseline: 年度 manifest 均为 `target_horizon=10`、`train_years=[2018..Y]`、`feature_count_xgb1=15`。回测结果为 IC `0.1369`、ICIR `4.2922`、G20 多头累计 `1.8669`、相对累计 `0.9448`、G20-G19 `0.1932`；同期 v3 为 IC `0.1629`、ICIR `5.2036`、G20 多头累计 `8.0043`、相对累计 `2.8590`、G20-G19 `1.7920`。
- `stage2_xgb_weak_full_2018_2026` 当前只能作为 mixed 参考结果，不得作为正式 weak 全区间结论: 2018-2023 manifest 符合 `target_horizon=10` 与累计历史训练，但 2024-2026 是本地内存规避补跑时误用默认 `target_horizon=20`、`train_history_years=1` 得到。该 mixed 回测结果为 IC `0.1181`、ICIR `3.5922`、G20 多头累计 `1.4368`、相对累计 `0.6629`、G20-G19 `-0.4683`，弱于 formal XGB 且顶部排序受损。
- `run_full_xgb_weak_oos_serving.py` 的 resume 逻辑已补充 manifest 一致性检查，必须匹配 `feature_mode`、`target_horizon`、`train_years` 与 `feature_count_xgb1` 才允许复用年度产物；`monitor_xgb_weak_full.py` 也必须先校验 done marker 对应的年度 manifest，避免 stale 年度结果被误判为完成。
- 正确的 weak 全区间结论仍需重算 2024-2026: `--feature-mode score_variance_weak --target-horizon 10 --train-history-years 99 --years 2018-2026`，并在重算后重新生成 `xgb2_weak_full_backtest_summary.csv` 与三张 v3 对比图。由于 2024 以后 990 维弱因子累计历史训练在本地 24GiB 内存下曾被系统杀掉，需等待 Featurize 远端空闲或改造为更省内存的分块/外存训练。
- 2026-06-23 用户追加诊断: weak 全量分支需补跑 `feature_mode=score_weak`，只使用 `15 score + 960 weak`，不使用 15 个 Stage-1 variance，以验证 variance 是否削弱因子聚合后的收益。

2026-06-23 正式因子 + 报告模型搜索更新:

- 用户确认“正式因子更有意义”，“报告中的树模型比源码树模型更优”。因此下一轮 XGB 搜索主线固定为 `feature_mode=score_only`，只使用 `daily/weekly/intraday * 5 seeds = 15` 个正式 Stage-1 score。
- 本地 `tmp/树模型` 源码中的 LightGBM seedwise average 保留为方法理解和诊断对照，不作为主训练分支；18-20 本地诊断显示其 IC 接近 formal XGB，但 G20 多头与 Top30 组合显著弱于 formal XGB。
- 报告模型主线采用 DFQ-XGB 的两阶段 XGBoost: XGB-1 由正式 score 训练，XGB-2 在 XGB-1 score 及其 5/10/20 日均值和标准差基础上重训；Double Ensemble 暂不纳入第一轮搜索。
- 选择目标从“只看 IC”改为“提高目标收益”: 以 Top30、G20 多头、相对 v3 净值、IC ratio 与年度稳健性构造待审选择指标；具体参数组、搜索空间和 gate 见 `rounds/r3/STAGE2_FORMAL_XGB_SEARCH_PLAN.md`。

#### 4.2.2 后续研究: FactorVAE-pro Stage-2 正确使用方式

当前 Stage-2 FactorVAE 只消费 3 路均值化 score/variance，输入信息量过低，不等价于 DFQ-FactorVAE-pro。若继续优化 VAE 打分模型，必须按以下方式泛化到 Stage-2:

- 输入层应消费 `15` 个正式 Stage-1 score 与 `960` 个 Stage-1 weak factors；不能只用 3 个聚合 score。
- 使用 Feature Mask 对 Stage-2 特征做二值/概率掩码选择，并用 Feature Reconstructor 重构原始特征，重构损失只作为训练辅助项。
- 训练期同时训练无环境变量 VAE 与带日期环境变量 EnvVAE；样本外预测只使用 Feature Mask + 无环境变量 VAE，禁止使用 EnvVAE、标签或重构器。
- VAE/EnvVAE 的 feature extractor、factor encoder、factor predictor 独立；只共享 factor decoder。
- VAE 与 EnvVAE 之间用先验因子分布 KL 约束连接，不使用后验收益重构 MSE 作为两模块连接主项。
- 三个模块采用统一 loss 同步训练，不采用三阶段轮流训练。
- 样本外收益预测使用先验预测均值，不做随机采样；采样仅允许出现在训练过程。

FactorVAE-pro 分支必须与 XGB 分支共享同一批弱因子 cache，避免因为输入差异导致 Stage-2 对比失真。

### 4.3 目标集

采用 ABCM 的原始收益、不做中性化原则；按用户 2026-06-20 指令改为未来 20 个交易日涨跌分类:

```python
fwd_ret20 = adj_close.shift(-21) / adj_close.shift(-1) - 1
y_up20 = 1[fwd_ret20 > 0]
```

含义: T 日收盘出信号，T+1 收盘建仓，持有至 T+21 收盘，共 20 个交易日；训练目标为该区间原始前复权收益是否为正。不做行业/市值中性化，不做标签截面 zscore。

### 4.4 训练/推理边界

- `calc()` 只能加载 checkpoint 推理，不能隐式训练。
- checkpoint 缺失时返回 NaN 并写 warning，不得现场训练。
- 每个 checkpoint manifest 必须记录 `train_asof`, `label_cutoff`, `serving_start`, `serving_end`, `symbol_universe_asof`, `eligibility_policy`, `scaler_path`。
- 年度训练标签必须满足 `label_end <= train_asof`。

## 5 数据合约

### 5.1 特征集依赖

| 字段组 | matrix/来源 | window | 频率 | PIT 口径 | 缺失处理 | 状态 |
|---|---|---:|---|---|---|---|
| Daily OHLCV/VWAP/turnover | `ricequant_cn_eq_stock_quote_1d_close`, `ricequant_cn_eq_stock_quote_1d_open`, `ricequant_cn_eq_stock_quote_1d_high`, `ricequant_cn_eq_stock_quote_1d_low`, `ricequant_cn_eq_stock_quote_1d_volume`, `ricequant_cn_eq_stock_vwap_1d_vwap`, `ricequant_cn_eq_stock_turnover_1d_today` | 3000 | D | ann_date<=T | 预处理后填 0 | 待逐项读 md |
| Daily size/amount | `ricequant_cn_eq_stock_quote_1d_total_turnover`, `ricequant_cn_eq_stock_valuation_1d_market_cap` | 3000 | D | ann_date<=T | 预处理后填 0 | 待逐项确认 |
| Weekly 18 | 从 Daily OHLCV/VWAP/turnover/amount/market_cap 上游矩阵按 5 日滚动块派生，不含财报/预测/分析师/行业基本面字段 | 3000 | D -> D score | ann_date<=T | 预处理后填 0 | 待构建 |
| Intraday 22 | RiceQuant `cn_cs_quote_1m` raw 经 `mamba_factorvae/exploration/build_intraday_matrix.py` 临时聚合为 `mamba_fvae_intraday_*` matrix | 3000 | 1m -> D | T 日完整 1m bar 收盘后可见 | 预处理后填 0 | [数据妥协] 已存在；standard 前迁入 data pipeline |
| close/adj factor | `ricequant_cn_eq_stock_quote_1d_close`, `ricequant_cn_eq_stock_quote_1d_adj_factor` | 12 | D | ann_date<=T | 缺失不入样本 | 待逐项确认 |
| tradeable mask | `ricequant_cn_eq_stock_universe_1d_all_market_member` | 1 | D | ann_date<=T | False 不入样本 | 已有 matrix, 待读 md |
| ST mask | `ricequant_cn_cs_st` | 1 | D | ann_date<=T | True 不入样本 | 已有 matrix, 待读 md |
| suspended mask | `ricequant_cn_eq_stock_quote_1d_suspended` | 1 | D | ann_date<=T | True 不入样本 | 已有 matrix, 待读 md |
| listed date | `ricequant_cn_cs_basicinfo_listed_date` | 1 | D | ann_date<=T | 上市不足 60 日不入样本 | 已有 matrix, 待读 md |
| **feat9 流通A股** | `ricequant_cn_eq_stock_shares_1d_circulation_a` (raw_direct, cn_cs_shares_1d) | 3000 | D | ann==biz=date | 预处理后填 0 | 已建 (2009-2026, audit OK) |
| **feat9 盘前委比** | `ricequant_cn_eq_stock_openauction_1d_weibi` (source_normalized, cn_cs_open_auction 五档) | 3000 | D | ann==biz=date | **pre-2015 填中性 0** (P13 (a)) | 已建 (2015-2026, audit OK) |
| **feat9 开盘后半小时量** | `ricequant_cn_eq_stock_quote_1m_vol30min` (source_normalized, cn_cs_quote_1m 09:31-10:00 sum volume) | 3000 | D | ann==biz=date | 预处理后填 0 | 已建 (2009-2026, audit OK) |

> **feat9 特征集实验依赖** (变体 `weekly_r1_rgru_astgnn_feat9`, 见 §1 特征集实验): 上 3 个新 matrix 仅 feat9 变体消费; 6 维定型基线不依赖。流通换手率/开盘后半小时换手均需 circulation_a + close 组合派生 (在 factor_r4/train_r4 特征管线算, 非 matrix 层)。

### 5.2 禁用与迁移

- 禁用 `manual_cn_eq_stock_ms_1d_*` 作为本项目依赖。
- 临时允许 `mamba_fvae_intraday_*` 作为本项目 intraday 依赖；这是用户确认的数据妥协，因为该批 matrix 来源为 RiceQuant `cn_cs_quote_1m` 但构建脚本尚在 `factor/panyue/mamba_factorvae/exploration`，未进入 `data/pipeline/sources`。
- 禁止在 `factor.py` 或训练脚本中直接读取 `.data/raw/ricequant/cn_cs_quote_1m/*.parquet`。
- Intraday 22 个特征必须先落 matrix，并写同名 `.md`；standard 前必须把 provisional builder 迁移到 `data/pipeline/sources/internal/` 后重新对齐。
- 删除历史 manual matrix 是数据治理动作，可能影响旧 `rnn_multifreq_factor` 回放；本项目不在 SPEC 阶段执行删除，需用户单独确认后走 `/auto-data:matrix`、DQ、align。

### 5.3 字段语义验证记录

当前状态: Intraday 22 个 `mamba_fvae_intraday_*` matrix 已存在，覆盖 2005-01-04 至 2026-06-12；该临时命名/构建位置已按用户确认先使用。Daily/Weekly 引用的 `vwap`、`market_cap` 最新截面覆盖仍需数据层复核。若任一 matrix 起点或字段语义不满足 `history_window_bars=3000`，必须停下让用户在修数据、改区间、改参数中选择。

## 6 因子集声明

本项目是 multi-stage 研究，但终端发布只发布一个主因子:

| 类名 | factor_code | factor_name | category | frequency | origin | 角色 | 下游 |
|---|---|---|---|---|---|---|---|
| `Factor` | `XLSTM_FVAE_COMBINED` (历史标识) | `GRU-FactorVAE多频率合成因子` | other | D | self_built | 终端合成因子 | standard raw score |

Stage-1 的 Daily/Weekly/Intraday score/variance 是训练产物，不作为独立 standard factor 发布；如后续用户要求发布单数据集因子，必须先扩展 SPEC.6 并重新审阅 factor_code。

## 7 Backtest参数表

### 7.1 score 计算参数 (FactorRunner.run_many)

| 参数 | 当前值 | 是否非默认/必填 | 来源 | 影响 | 备注 |
|---|---:|---|---|---|---|
| `start` | `2018-01-01` | 必填 | [假设] 用户要求 18 至 26 年 | score 计算起点 | 训练服务年由 checkpoint manifest 控制 |
| `end` | `2026-06-19` | 必填 | [假设] 当前日期 | score 计算终点 | 实际以 matrix 最新可用日为准 |
| `universe` | `all_market` | 必填 | [假设] 全 A 可交易池 | 股票池裁剪 | 训练/回测统一可交易池 |
| `ids` | `None` | 非默认时必填 | [假设] | 指定股票列表 | 与 universe 二选一 |
| `skip_post` | `None` | 非默认时必填 | [假设] | 跳过后处理 | 首版不跳 |
| `close_field` | `ricequant_cn_eq_stock_quote_1d_close` | 建议显式 | [假设] 米筐日线 close | score 日期/标的对齐价格 | 待读 md |
| `adj_factor_field` | `ricequant_cn_eq_stock_quote_1d_adj_factor` | 建议显式 | [假设] 米筐复权因子 | 前复权收益 | 待读 md |

### 7.2 标准 Backtest 参数 (FactorScoreBacktestParams)

| 参数 | 当前值 | 默认值 | 是否非默认/必填 | 来源 | 影响 | 备注 |
|---|---:|---:|---|---|---|---|
| `rebalance_period` | `20` | 无 | 必填 | 📖 用户 2026-06-20 指令 | 收益评价窗口/持有期 | T+1 至 T+21, 20 个交易日 |
| `entry_lag` | `1` | `1` | 建议显式 | [假设] P13 | T 日 score 到建仓日延迟 | T+1 close 调仓 |
| `n_groups` | `20` | `10` | 非默认 | 📖 2024-02 p7 | 分组数量 | 中证全指 20 组 |
| `direction` | `high` | `high` | 建议显式 | [假设] 高分做多 | 排序方向 | 高分预测高收益 |
| `benchmark` | `中证全指` | `偏股混合基金指数` | 非默认 | [假设] | 基准名称 | 若无基准则退化 |
| `benchmark_field` | `None` | `None` | 显式 no-op | [假设] | 基准价格 matrix | 首版不绑定 |
| `universe` | `all_market` | `None` | 非默认 | [假设] | 回测股票池 | 与 score 一致 |
| `start` | `2018-01-01` | `None` | 非默认 | [假设] | 回测起点 | 用户指定 |
| `end` | `2026-06-19` | `None` | 非默认 | [假设] | 回测终点 | 最新可用日前截断 |
| `fuzzy_rebalance_start` | `true` | `true` | 默认显式 | [假设] | 多起点 staggered 组合 | 对齐 RNN 系列双周 |
| `winsorize_sigma` | `None` | `3.0` | 必填 | [假设] | 评价层极值处理 | 模型输出评价端显式不做 |
| `standardize` | `rank_pct` | `rank_pct` | 必填 | [假设] | 评价层截面标准化 | 仅用于分组排序 |
| `neutralize_industry` | `false` | `false` | 默认显式 | [假设] | 行业中性化 | 训练标签也不中性化 |
| `industry_scheme` | `None` | `None` | 显式 no-op | [假设] | 行业体系 | 不使用 |
| `industry_field` | `None` | `None` | 显式 no-op | [假设] | 行业 matrix | 不使用 |
| `min_listing_days` | `60` | `None` | 非默认 | [假设] RNN 经验 | IPO 剔除 | 需上市日期 matrix |
| `exclude_st` | `true` | `false` | 非默认 | [假设] 可交易池 | ST 剔除 | 需 ST matrix |
| `exclude_suspended` | `true` | `false` | 非默认 | [假设] 可交易池 | 停牌剔除 | 可由 volume/tradeable 推断 |
| `exclude_untradeable` | `true` | `true` | 默认显式 | [假设] | 不可交易剔除 | P13 |
| `close_field` | `ricequant_cn_eq_stock_quote_1d_close` | 同左 | 建议显式 | [假设] | 收益计算价格 | 待读 md |
| `adj_factor_field` | `ricequant_cn_eq_stock_quote_1d_adj_factor` | 同左 | 建议显式 | [假设] | 回测收益复权口径 | 前复权 |
| `autocorr_lags` | `(1,5,20)` | `(1,5,20)` | 默认显式 | [假设] | 自相关诊断 | score 行频 |
| `require_universe_preprocess` | `true` | `true` | 默认显式 | [假设] | universe 回测预处理门控 | 必须显式 |

### 7.2.1 截面处理阶段声明

| 操作 | factor post_process 阶段 | backtest preprocess 阶段 | 处理域/样本池 | 是否重复 | 结论 |
|---|---|---|---|---|---|
| winsorize | 否 | `winsorize_sigma=None` | backtest universe | 否 | 模型输出不在评价端 winsorize |
| standardize | 训练/聚合中会做截面标准化 | `standardize=rank_pct` | backtest universe | 域不同 | 仅评价排序 |
| neutralize | 否 | `neutralize_industry=false` | - | 否 | 不做中性化 |

### 7.3 legacy 参数换算记录

| 原报告写法 | 换算为 Backtest 参数 | 依据 | 备注 |
|---|---|---|---|
| `T+1` 建仓, `T+1 -> T+21` 涨跌 | `entry_lag=1`, `rebalance_period=20` | 📖 用户 2026-06-20 指令 + P13 | 不使用 legacy `horizons` |

### 7.4 runtime / artifact inputs

| 参数 | 当前值 | 是否必填 | 来源 | 影响 | 备注 |
|---|---:|---|---|---|---|
| `training_mode` | `inference_only` | 必填 | [假设] AQH 模型因子边界 | calc 只推理 | 正式训练由 Featurize train_only 任务完成 |
| `runtime_env` | `featurize` | 非默认 | [假设] 用户要求 | 运行环境 | 本地只 smoke |
| `artifact_inputs` | `rounds/r{N}/checkpoints,rounds/r{N}/results/stage1_oos,rounds/r{N}/results/stage1_serving,rounds/r{N}/logs/train_metrics.jsonl` | 必填 | [假设] | checkpoint/Stage-1 缓存/训练日志 | Featurize 回迁 |
| `stage1_serving_cache` | `rounds/r{N}/results/stage1_serving/{dataset}/{year}/seed_{seed}_{score,variance}.parquet` | 路径 | 年度 checkpoint 完成后生成 | 📖 用户 2026-06-22 full eval 提速指令 | serving year 全年 Stage-1 score/variance 缓存；full-year eval 必须优先读取该缓存，不重复逐日跑编码器 |
| `stage1_oos_weak_cache` | `rounds/r{N}/results/stage1_oos_weak/{dataset}/{model_year}/seed_{seed}_weak.parquet` | 路径 | [后续研究][待审] 年度 checkpoint 完成后生成 | 📖 用户 2026-06-22 | model_year 验证/OOS 弱因子缓存；供 XGB/FVAE-pro Stage-2 训练 |
| `stage1_serving_weak_cache` | `rounds/r{N}/results/stage1_serving_weak/{dataset}/{year}/seed_{seed}_weak.parquet` | 路径 | [后续研究][待审] 年度 checkpoint 完成后生成 | 📖 用户 2026-06-22 | serving year 全年弱因子缓存；供 XGB/FVAE-pro full eval |
| `stage2_xgb_artifacts` | `rounds/r{N}/checkpoints/stage2_xgb/{year},rounds/r{N}/results/stage2_xgb/{year}` | 路径 | [后续研究][待审] 正式弱因子分支；本地 r3 score+variance 验证落 `rounds/r3/results/stage2_xgb_full_oos_serving_2018_2020` | 📖 用户 2026-06-22 + 2024-08 DFQ-XGB | 两阶段 XGB 分支产物 |
| `stage2_fvae_pro_artifacts` | `rounds/r{N}/checkpoints/stage2_fvae_pro/{year},rounds/r{N}/results/stage2_fvae_pro/{year}` | 路径 | [后续研究][待审] | 📖 用户 2026-06-22 + 2025-02 DFQ-FactorVAE-pro | Feature Mask + EnvVAE 协同训练分支产物 |
| `full_eval_mode` | `cached_stage1_serving_then_stage2_prior` | - | 不得用 `stage1_oos/{year}` 代替 serving year | 📖 用户 2026-06-22 full eval 提速指令 | 2019 样本外评价必须由 2019 checkpoint 对 2019 每个交易日推理得到；`stage1_oos/2019` 仅用于 2019 模型的上一年验证选模 |
| `required_env` | `AQH_XLSTM_PHASE,AQH_XLSTM_DATASET,AQH_XLSTM_SEED_START,AQH_XLSTM_SEED_END` | 非默认 | [假设] | 云端调度 | 不隐藏研究超参 |
| `notes` | `15 tasks, remote=nvda40902, default_concurrency=2, idle_concurrency=3, cloud root xlstm_factorvae_multifreq/*` | 可选 | 📖 用户指令 2026-06-20 | 并发训练 | NVIDIA 空闲才升到 3 |
| `stage1_train_resume_policy` | `checkpoint_lock_and_skip_existing` | 必填 | [工程运维] | 远端多终端/补进程调度 | `train-stage1` 若目标 `checkpoints/stage1/{dataset}/{year}/seed_{seed}.pt` 已存在则直接返回成功；否则对同一路径创建 `.lock`，后来者等待锁持有者产出 checkpoint 后再返回，避免补进程与 fleet 后续队列重复训练并覆盖 checkpoint；需要重训时先显式删除对应 checkpoint 和锁 |

## 8 Backtest预期

首版预期只作为 smoke/align 锚点，不作为调参目标。

| 指标 | 预期范围 | 来源 | 说明 |
|---|---:|---|---|
| IC 均值 | 8% ~ 14% | [假设] 参考 RNN/ResNet/ASTGNN 单模型 | 多模型新架构不直接承诺 |
| ICIR | 0.8 ~ 1.4 | [假设] 参考同族报告 | 超出过高需查前视 |
| Top 组超额 | 20% ~ 38% | [假设] 参考同族报告 | 费用后另算 |
| 周均单边换手 | 45% ~ 75% | [假设] 参考 week/day/ms 差异 | Weekly 应降低换手 |
| 最大回撤 | -5% ~ -18% | [假设] 参考同族报告 | 极低回撤需查实现 |

**中间锚点**

| 锚点 | 原文/SPEC 区间 | 实际产物 | 判定口径 |
|---|---|---|---|
| A1 | Weekly 由 150 日、30 个 5 日块构成, 📖 2023-08 p6 | `feature_shape.weekly == (N,30,18)` | shape 对齐 |
| A2 | Intraday 不使用 manual matrix, 从 RiceQuant 1m raw 聚合, 📖 2023-12 p5 | [数据妥协] `mamba_fvae_intraday_*`; standard 前迁到 data pipeline | 数据 lineage 对齐 |
| A3 | 标签 T+1 至 T+21, 20 个交易日涨跌, 📖 用户 2026-06-20 指令 | `label_end = T+21` 且 `label_start = T+1`, `target = 1[fwd_ret20 > 0]` | 前视安全 |
| A4 | 固定 `batch=1`, 每个 RankIC/Decorr 子损失只含 1 个交易日全股票截面, 📖 用户指令 2026-06-19/21 | `rankic_batch.date_unique == 1`; `batch_size_dates == 1` | 训练批次 |
| A5 | 每个 dataset 5 seed, 📖 2022-03 p5 + 用户要求 | `daily/weekly/intraday * 5 = 15 tasks` | 并发组 |
| A6 | Daily/Weekly 不含基本面字段，且 `market_cap/total_mv/csz` 按市场特征允许, 📖 用户指令 2026-06-19 | 特征清单不含财报、盈利预测、分析师预期、行业基本面、PE/PB/ROE 等字段 | 输入域审计 |
| A7 | 年度 v3 gate, 2018-2019 当年 IC >= v3 70%, 2020+ 累计 IC >= v3 90%, 📖 用户指令 2026-06-20 | `gate_year_{year}_v3.json.status == pass`; 检查异步运行，下一年度训练不等待，失败才终止当前参数组 | 迭代门控 |
| A8 | 样本内 quick gate, 每次试验从 15 个基础计划随机抽 5 个, 📖 用户指令 2026-06-21 | `sample_in_quick_gate_{year}.json.status == pass`; `mean(best_val_rankic) >= max(0.20, target_oos/(0.66*(1+0.20)))` | 快速淘汰低样本内 IC 参数组 |
| A9 | 后续研究弱因子导出, `3 * 5 * 64 = 960`, 📖 用户 2026-06-22 | `stage1_oos_weak` 与 `stage1_serving_weak` 完整；每个 dataset/year/seed 有 64 列弱因子；checkpoint/scaler/manifest 可追溯 | 弱因子 cache |
| A10 | 后续研究 XGB 两阶段, 📖 2024-08 DFQ-XGB + 用户 2026-06-22 | XGB-1 使用 15 score + 960 weak factors；XGB-2 追加 `xgb1_score` 与 5/10/20 mean/std；二阶段训练使用 OOF 或历史已知 score | XGB Stage-2 前视安全 |
| A11 | 后续研究 FactorVAE-pro, 📖 2025-02 DFQ-FactorVAE-pro | Feature Mask + Reconstructor + VAE/EnvVAE 协同训练；样本外只用无环境变量 VAE；只共享 decoder；prior KL 连接 | VAE Stage-2 架构对齐 |

## 9 前视偏差清单

- [ ] **未来收益对齐**: `y_up20` 只能用于训练/验证，推理和 `calc()` 禁止访问 `T+1` 至 `T+21` 收益。
- [ ] **训练标签截止**: 年度模型训练样本必须满足 `label_end <= train_asof`，年末最后若干天标签跨年则不能进入服务下一年的训练集。
- [ ] **公告日 PIT**: 所有 matrix 消费必须用 `ann_date <= T` 的 PIT 切片，Daily/Weekly 派生不得用 T 之后修正后的字段。
- [ ] **横截面时序**: RankIC/Decorr 子损失只能在单日训练 batch 内计算；`batch_size_dates` 固定为 1，不能把多日股票混合成一个截面；推理必须 `model.eval()`，不能用服务日截面即时统计泄露同截面未来标签信息。
- [ ] **分时完整性**: Intraday T 日特征只在 T 日完整 1m bar 收盘后可见，不能在盘中 bar 不完整时生成 T 日特征。
- [ ] **Stage-2 posterior**: `q(z|S,y)` 只用于训练，推理必须使用 `p(z|S)`，Stage-2 禁止读取标签。
- [ ] **OOS 聚合**: Stage-2 训练只能消费 Stage-1 OOS score/variance，禁止用同年 in-sample score 聚合。
- [ ] **弱因子导出**: `weak_m,s=e_m,s` 只能由已训练 checkpoint 在 `model.eval()` 下推理生成；导出过程不能访问服务年标签，不能用服务日之后的 scaler 或 universe。
- [ ] **XGB-1 训练**: `stage2_xgb_target` 只能在训练/验证日期使用；训练折的 `label_end` 必须 `<= train_asof`；服务年只能读取 checkpoint 推理出的 score/weak factors。
- [ ] **XGB-2 自反馈**: `XGB-1-score` 作为二阶段特征时，训练阶段必须使用 out-of-fold score 或严格历史已知 score；5/10/20 日均值/标准差不得包含 T 之后的 score。
- [ ] **FactorVAE-pro 环境变量**: 日期环境变量只用于训练期 EnvVAE 协同约束；样本外预测必须丢弃 EnvVAE、环境变量、Feature Reconstructor 和全部标签。
- [ ] **FactorVAE-pro 采样**: 样本外预测使用先验预测均值，禁止随机采样导致同一 checkpoint 重复推理不一致。
- [ ] **数据妥协**: 若 matrix 起点或缺口导致 `history_window_bars=3000` 越界，必须停下询问，不得降低窗口、缩短训练年限或改回测起点。
