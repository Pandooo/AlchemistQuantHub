# SPEC — factorgcl_research

> **用途**: 人与助理在动代码之前对齐逻辑的合约文件。
>
> **BaseFactor 注册字段 (必填)**:
> - **factor_code**: `FACTORGCL_SW2`
> - **factor_name**: `FactorGCL 级联残差超图因子 (申万二级行业先验)`
> - **author**: `panyue`
> - **version**: `0.3.0`
> - **category**: `other`
> - **market**: `CN_STOCK`
> - **frequency**: `D`
> - **description**: `以申万二级行业 PIT 先验构建超图剥离行业共性，经级联残差超图与跨期残差对比学习挖掘隐因子与个股 Alpha，输出多周期预测截面打分`
>
> **SPEC 独有字段**:
> - **来源类型**: `research_replication`
> - **来源报告**: `FactorGCL (Duan, Wang & Li, AAAI 2025)`
> - **文献ID**: `2502.05218`
> - **因子族**: `deep_factor_model`
> - **风格预分类**: `深度学习量价 / 因子模型 / 超图对比学习`
> - **架构路径**: `single_stage`
> - **架构依据**: `日线 6 维原始量价 (60 日回看) + 申万二级行业 PIT 超图先验 → 离线 GPU 端到端训练 FactorGCL (5 种子) → 输出每日截面打分; 中间隐因子超边与残差嵌入仅服务本模型、不具备独立复用与单因子评估价值, 不满足 matrix_derived 三条件, 故为 single_stage`

## 1 来源

- **报告标题**: FactorGCL: A Hypergraph-Based Factor Model with Temporal Residual Contrastive Learning for Stock Returns Prediction
- **中文名**: FactorGCL（基于超图与时序残差对比学习的深度因子模型）
- **文献ID**: `2502.05218`（arXiv，已晋升至文献研究池，原文 `.data/literature/docs/arxiv/2502.05218.pdf`，官方补充材料 `.data/literature/docs/arxiv/2502.05218_supp.pdf`）
- **作者/机构**: Yitong Duan, Weiran Wang, Jian Li（清华大学，AAAI 2025）
- **地址**: https://arxiv.org/abs/2502.05218 ；官方补充材料 https://tinyurl.com/bdhffkch （Google Drive 公开 PDF，已归档至 `.data/literature/docs/arxiv/2502.05218_supp.pdf`）；注：无官方开源仓库，社区非官方参考 `https://github.com/M1ngX/FactorGCL`（仅作结构对照参考，不以非官方代码凌驾原文与官方补充材料）
- **复现起止时间**:
  - **阶段一（r1 原文锚点对齐）**: `2014-01-02` ~ `2023-06-30`（特征预热起 `2013-09-01`；样本外测试期 `2020-01-02` ~ `2023-06-30`，严格按 5:1:2 两折滚动对账原文 Table 1 全 A 未年化 Pearson IC / ICIR）
  - **阶段二（r2 平台逐年滚动延伸）**: 模型年 `2016` ~ `2026`（唯一数据起点锁定 `2010-01-04`，特征预热起 `2009-09-01`，**每年冷启动**，推理延伸至 `2026-12-02`，按平台统一 P13 口径在沪深300 / 中证500 / 全市场与 `PRISM_VQ_MIX` 同口径对照）
- **依赖报告**:
  | doc_id | 标题 | 依赖内容 | 影响章节 | 已读状态 |
  |---|---|---|---|---|
  | `2502.05218_supp` | FactorGCL Supplemental Materials（官方补充材料） | 完整特征预处理、标签公式、全部核心超参（`H=32, M=32, L_rnn=2, lr=1e-3, τ=0.1, γ=0.1, epochs=100, patience=20`）、评估公式、全 A MSE/F1 表（补材 p2 Table 1）及港股实验 | SPEC.3 / SPEC.4 / SPEC.7 / SPEC.8 | 已下载并全文精读（`.data/literature/docs/arxiv/2502.05218_supp.pdf`） |
  | —（架构来源 `[37]`） | Xu et al. (2021) HIST: A Graph-based Framework for Stock Trend Forecasting via Mining Concept-Oriented Shared Information | 先验概念/行业图剥离后再挖掘隐含共享信息与个股特质残差的级联双残差架构灵感（原文 p3–4 明确引用） | SPEC.2 / SPEC.4 | 原文已给出完整级联残差公式，无额外未写超参 |
  | —（方法出处 `[13]`） | Feng et al. (2019) Hypergraph Neural Networks (HGNN) | 超图卷积消息传递公式（原文 p3 式 1 与 p4 式 5–6） | SPEC.4 | 原文已给出完整矩阵公式，无额外未写超参 |
  | —（基线对照 `[3]`） | Bai et al. (2021) Hypergraph Convolution and Hypergraph Attention (HyperGCN) | 原文 Table 1 中独立对比基线模型（注意与式 1 引用的 HGNN `[13]` 区分） | SPEC.8 | 仅作基线区分，无参数影响 |
  | —（方法出处 `[27]`） | Oord et al. (2018) Representation Learning with Contrastive Predictive Coding (InfoNCE) | 跨期残差 InfoNCE 对比损失形式（原文 p5 式 11） | SPEC.4 | 原文已给出完整公式与温度 `τ=0.1`，无额外参数影响 |
  | —（同组先驱 `[11]`） | Duan et al. (2022) FactorVAE (AAAI 2022) | 同作者团队变分自编码器因子模型基线，验证长周期衰减对照 | SPEC.8 | 无直接参数影响 |
- **关键章节摘录**:
  - 第3页 (§Preliminaries, 式 1–4): 式 (1) 沿用 HGNN `[13]` 将股票作为超图节点、因子作为超边，给出超图卷积 $e^{(l+1)}=\sigma(D_n^{-1/2} H W D_e^{-1} H^\top D_n^{-1/2} e^{(l)} w)$；式 (2)–(4) 综述传统多因子与非线性因子模型的两项分解（共性因子载荷项 + 个股特质残差项），进而引出本文“先验因子 + 隐因子 + 个股 Alpha”三级分解框架。
  - 第4页 (§Methodology, 式 5–7): 采用带 BatchNorm 的 GRU 提取末步特征嵌入 $e_s \in \mathbb{R}^{N \times H}$；先验模块以行业暴露矩阵 $\beta$ 建超图 $G_p$ 经式 (5) 得 $e_p$；隐因子模块对一重残差 $e_r = e_s - e_p$ 与 $M$ 个可学习原型 $c^{(j)}$ 算 Sigmoid 相似度生成软超边 $\beta_h$，经式 (6) 得 $e_h$；个股 Alpha 模块经式 (7) 对二重残差 $e_s - e_p - e_h$ 过线性层 + LeakyReLU 得 $e_\alpha$。
  - 第5页 (§Methodology, 式 8–13): 预测头经式 (8) 对 $e_p, e_h, e_\alpha$ 做线性映射求和，联合预测 $L=4$ 个未来周期；仅在训练阶段经式 (9) 引入未来 $T'=20$ 日序列 $x'$，复用 $(\beta, \beta_h)$ 与共享参数的 $\phi_{\text{prior}}, \phi_{\text{hidden}}$ 经式 (10) 计算未来二重线性残差 $e'_\alpha = e'_s - \phi_{\text{prior}}(e'_s, \beta) - \phi_{\text{hidden}}(e'_r, \beta_h)$，经共享 2 层投影头 $p(\cdot)$ 与式 (11) 计算单向 InfoNCE 损失 $\mathcal{L}_{\text{CL}}$，式 (12)–(13) 给出总损失 $\mathcal{L}=\mathcal{L}_{\text{mse}}+\gamma \mathcal{L}_{\text{CL}}$。
  - 第6页 (§Experiments, Table 1 & Table 2): 中国 A 股 5,028 只（`2014-01-01 ~ 2023-06-30`），6 维日线量价，回看 $T=60$、未来 $T'=20$、联合预测 $L=4$ 个周期，83 个二级行业先验，5 年训练 : 1 年验证 : 2 年测试滚动，测试期 `2020-01-01 ~ 2023-06-30`；全 A 未年化日度 Pearson IC / ICIR 为 $\Delta t=1$: `0.0684 / 0.7487`、$\Delta t=5$: `0.0885 / 0.9787`、$\Delta t=10$: `0.0915 / 1.0327`、$\Delta t=20$: `0.0929 / 1.0350`。Table 2（$\Delta t=20$）消融表明 Full `0.0929` > `-wo CL` `0.0912` > `-wo Prior` `0.0906` > `-wo Alpha&CL` `0.0856` > `-wo Hidden` `0.0851`。
  - 第7页 (§Experiments, Figure 6): 隐因子数量 $M$ 敏感性分析显示，$M=32$ 在 20 日周期表现最优，$M$ 进一步增大后模型出现残差过拟合与性能退化。
  - 补充材料第1–2页 (§Data Preprocessing, §Implementation Details, Table S1): 补材 p1 给出 6 维量价无量纲化、复权 VWAP 截面标准化标签与全部超参（`Adam lr=1e-3`, `epochs=100`, `patience=20 steps`, `H=32`, `M=32`, `L_rnn=2`, `τ=0.1`, `γ=0.1`, `seed=0`）；补材 p2 Table 1 给出全 A 标准化 MSE / F1（$\Delta t=20$: `0.992 / 0.535`）。
- **暂停推进**: 否
- **暂停原因**: —
- **是否废弃**: 否
- **废弃原因**: —

## 2 经济逻辑

- **市场低效来源**: A 股截面收益由显式行业共性（先验因子）、跨行业主题/风格联动（隐因子，如特定宏观或产业事件驱动的跨行业共振）以及个股特质错误定价（Alpha）共同驱动。纯数据驱动深度模型在低信噪比下易被显式行业波动吸走容量并过拟合噪声；经典线性行业模型则无法捕捉高阶跨股联动与非线性交互。FactorGCL 借助级联残差超图先剥离行业先验，再在纯净残差上聚合同日多股高阶隐因子，最后经**跨期残差对比学习**同时实现两项互补的经济约束：
  1. **有效性（Effectiveness）**：将同一股票历史剥离后的残差 $e_\alpha^{(i)}$ 与未来剥离后的残差 $e'^{(i)}_\alpha$ 在投影空间拉近，强制学出的个股特质信号具备跨期延续性，过滤掉仅存于历史窗口的一过性噪声；
  2. **完备性（Comprehensiveness）**：将不同股票的残差作为负样本推开；若先验与隐因子模块未能剥净横截面共性波动，同行业或同主题的不同股票仍会在残差空间高度相似并遭受 InfoNCE 惩罚，从而反向倒逼先验/隐因子模块更彻底地吸收共性风险。
- **为何持续**: 隐含的跨行业产业链/主题联动与个股特质动量/反转随市场状态动态漂移，传统静态行业分类与线性因子回归反应滞后；对比学习约束在训练期利用了截面结构去噪，一般投资者难以手工维护数十个动态非线性隐主题。
- **失效条件**:
  1. 市场发生极端流动性踩踏或风格瞬间切换（如 2024 年初微盘股危机、2025 年风格剧烈轮动）时，历史学出的隐因子原型与过去-未来残差一致性假设可能短期失效；
  2. 原文仅用 6 个原始日线量价特征，当纯量价因子在全市场拥挤度上升或基本面主导行情时，选股增量有限；
  3. 隐因子数 $M$ 过大（原文 p7 Figure 6 提示 $M>32$ 后退化）会导致残差过拟合，反而把有效个股 Alpha 吸走。

## 3 参数词汇表

| 参数 | 含义 | 单位 | 当前值 | 约束 | 来源 |
|---|---|---:|---:|---|---|
| `seq_len` | 历史输入回看窗口 $T$ | 交易日 | `60` | `=60` | 📖 p6 §Experiment Settings + 补材 p1 |
| `future_seq_len` | 训练期对比学习未来序列窗口 $T'$（仅训练可见） | 交易日 | `20` | `=20` | 📖 p6 §Experiment Settings |
| `num_features` | 原始日线量价输入通道数（`high, open, low, close, vwap, volume`） | 个 | `6` | `=6` | 📖 p6 + 补材 p1 + 用户裁定 A3 |
| `prior_industry_scheme` | 先验超图行业分类标准 | — | `SW2_PIT`（申万二级 PIT 拼接） | 动态截面活跃行业集合 | [数据替代] 原文 📖 p6 为 83 个二级行业；用户裁定 A2 选聚源申万二级 PIT |
| `rnn_layers` | 特征提取器 GRU 层数 $L_{\text{rnn}}$ | 层 | `2` | `>0` | 📖 补材 p1 §Implementation Details |
| `hidden_size` | 特征嵌入维 $H$（GRU 隐层与超图通道维） | 维 | `32` | `>0` | 📖 补材 p1 §Implementation Details |
| `num_hidden_factors` | 隐因子超边原型数 $M$ | 个 | `32` | `>0` | 📖 补材 p1 + p7 Fig.6 |
| `label_horizons` | 多任务联合预测周期 $\Delta t$ | 交易日 | `[1, 5, 10, 20]` | 正整数递增 | 📖 p6 §Experiment Settings + 补材 p1 |
| `contrastive_tau` | InfoNCE 对比损失温度 $\tau$ | — | `0.1` | `>0` | 📖 补材 p1 §Implementation Details |
| `contrastive_gamma` | 对比损失权重 $\gamma$ | — | `0.1` | `>=0` | 📖 补材 p1 §Implementation Details |
| `learning_rate` | Adam 优化器学习率 | — | `1e-3` | `>0` | 📖 补材 p1 §Implementation Details |
| `max_epochs` | 最大训练轮数 | 轮 | `100` | `>0` | 📖 补材 p1 §Implementation Details |
| `early_stop_patience` | 早停耐心（基于验证集 4 周期 masked MSE） | 轮 | `20` | `>0` | 📖 补材 p1（原文写 `20 steps`，`[假设]` 解释为 20 epoch） |
| `early_stop_metric` | 早停监控指标与判定阈值 | — | `val_mse_4h`（`min_delta=0.0`，保存最低验证损失权重） | 验证期不用 $x'$ | [假设] 原文补材 p1 未指定监控指标与阈值 |
| `leaky_relu_slope` | 全网络 LeakyReLU 负斜率 | — | `0.01` | `>0` | [假设] PyTorch 默认斜率，原文未指定 |
| `proj_head_arch` | 对比学习投影头 $p(\cdot)$ 结构 | — | `Linear(32,32)->LeakyReLU(0.01)->Linear(32,32)`（末层无激活，历史/未来共享权重） | 2 层 MLP | 📖 p5（2 层 MLP + LeakyReLU）+ `[假设]` 维度与末层无激活 |
| `batch_unit` | 训练最小批量单位与打乱方式 | — | `1 trading day`（单日全截面为一个 batch，每 epoch 随机打乱训练日顺序） | 严格单日截面 | 📖 p4–5 超图单日截面定义 + `[假设]` epoch 内打乱 |
| `weight_decay` | Adam 权重衰减系数 | — | `0.0` | `>=0` | [假设] PyTorch Adam 默认值，原文未指定 |
| `adam_betas` | Adam 一二阶矩衰减系数 | — | `(0.9, 0.999)` | 标准范围 | [假设] PyTorch Adam 默认值，原文未指定 |
| `lr_scheduler` | 学习率调度策略 | — | `none`（全程恒定 `1e-3`） | — | [假设] 原文未指定调度器 |
| `rnn_dropout` | 2 层 GRU 层间 Dropout 比例 | — | `0.0` | `[0, 1)` | [假设] 原文未指定 Dropout |
| `hypergcn_config` | 超图卷积层数与偏置设置 | — | `layers=1, bias=False`（先验与隐因子各 1 层 HGNN 卷积） | 与式 (5)(6) 一致 | 📖 p4 式 (5)(6) + `[假设]` 无偏置 |
| `bn_config` | BatchNorm 配置与分支隔离 | — | 历史 $\phi_{\text{feat}}$ 与未来 $\phi'_{\text{feat}}$ 各持独立 `BatchNorm1d(6)`（沿通道维，严禁共享统计量） | 验证/测试强制 `eval()` | 📖 p4 + `[假设]` 物理隔离防未来信息泄露 |
| `prototype_init` | 隐因子原型 $c^{(j)}$ 与线性层初始化 | — | `xavier_uniform`（偏置初始化为 0） | 随 `seeds` 可复现 | [假设] 原文未指定初始化方式 |
| `train_dtype` | 训练与推理浮点精度 | — | `float32`（禁用混合精度降级） | FP32 | [假设] 防止超图归一化与 InfoNCE 数值精度漂移 |
| `seeds` | 随机种子集合（五种子集成） | — | `[0, 1, 2, 3, 4]` | 固定 5 种子 | [假设] 原文 📖 补材 p1 用单种子 `0`；按平台铁律与用户裁定 A3 固定 0–4 五种子 |
| `r1_rolling_split` | 阶段一对账滚动切分（训 : 验 : 测） | 年 | `5 : 1 : 2` 两折独立初始化（测试期 `2020-01-02 ~ 2023-06-30`，精确日期见 SPEC.4.3） | 严格时间递增 + 隔离带 | 📖 p6 §Experiment Settings + 用户裁定 A1 |
| `r2_rolling_mode` | 阶段二平台延伸滚动模式 | — | 逐年滚动、**每年冷启动**（模型年 `2016 ~ 2026`，唯一数据起点 `2010-01-04`，扩展窗 `[2010-01-04, Y-2]` 训、`Y-1` 验、`Y` 测至 `2026-12-02`） | 每年独立初始化 + 隔离带 | [假设] 用户裁定 A1 & Audit-A1（对齐 `PRISM_VQ_MAIN/MIX` 冻结冷启动口径） |
| `purge_gap_idx` | 训练/验证/测试切分最小交易日索引差 | 交易日索引差 | `>= 22`（严格空出 21 个完整交易日，保证 `prev_end_idx + 21 < next_start_idx`） | `>= max(label_horizons) + 2` | [假设] 覆盖 20 日标签终点 `t+21` 与未来窗 `[t+1, t+20]`，杜绝 off-by-one 泄漏 |
| `min_valid_ratio` | 60 日历史窗口内有效交易日最低占比（低于则不进入当日节点集 $V_t$） | 比例 | `0.8` | `(0, 1]` | [假设] 原文 补材 p1 写 "drop samples with too many missing values" 未给阈值 |
| `extreme_clip_val` | 特征相对值与标签的极值截断范围 | — | 价格相对值 `[0, 10]`、量比 `[0, 20]`；原始收益先按日频/多日物理边界与 MAD×5 温和截尾再 Z-score，最后兜底 `±5` | 有限实数 | [假设] 原文 补材 p1 写 "clip extreme values" 未给具体上下界 |
| `grad_clip_norm` | 梯度范数裁剪上限 | — | `1.0` | `>0` | [假设] 原文未指定，防超图梯度爆炸 |
| `min_list_days` | 训练/特征层个股上市满交易日数门槛 | 交易日 | `60`（约对应回测端 `90` 自然日） | `>= seq_len` | [假设] 与 60 日特征回看窗口一致 |

## 4 因子定义

### 4.1 数学公式

**（一）当日可投节点集 $V_t$ 与输入特征张量 $x_t \in \mathbb{R}^{N_t \times T \times 6}$（📖 补材 p1）**
交易日 $t$ 的超图节点集合 $V_t$（共 $N_t$ 只股票）**严格且仅由 $T$ 日收盘时可见信息决定**：要求股票当日属于 `ricequant_cn_eq_stock_universe_1d_all_market_member`（`= 1`）、非 ST（`ricequant_cn_cs_st` 不等于 `1`）、非停牌（`ricequant_cn_eq_stock_quote_1d_suspended` 稀疏表不为 `1`，缺失视作非停牌）、当日有成交（`ricequant_cn_eq_stock_quote_1d_total_turnover` `> 0`）、当日流通市值有效且为正（`ricequant_cn_eq_stock_valuation_1d_a_share_market_val_in_circulation` `> 0`）、上市满 60 个交易日（基于 `ricequant_cn_cs_basicinfo_listed_date`）、且过去 60 个交易日窗口内有效交易日占比不少于 `min_valid_ratio`（`0.8`）。**严禁因未来序列或未来标签缺失而反向删除图节点 $V_t$**（杜绝幸存者偏差与超图拓扑前视泄漏）。

对每个节点 $i \in V_t$，取过去 $T=60$ 个交易日 $[t-59, t]$ 的后复权价格（由 `ricequant_cn_eq_stock_quote_1d_open`、`ricequant_cn_eq_stock_quote_1d_high`、`ricequant_cn_eq_stock_quote_1d_low`、`ricequant_cn_eq_stock_quote_1d_close` 与 `ricequant_cn_eq_stock_vwap_1d_vwap` 乘以 `ricequant_cn_eq_stock_quote_1d_adj_factor`）与复权成交量（`ricequant_cn_eq_stock_quote_1d_volume` 除以复权因子，保持价量乘积不变）共 6 通道：$(\text{high}, \text{open}, \text{low}, \text{close}, \text{vwap}, \text{volume})$：
- 价格类 5 通道除以当日 $t$ 的后复权收盘价 $C_{i,t}$：
  $$\tilde{P}_{i,t-\tau}^{(c)} = \frac{P_{i,t-\tau}^{(c)}}{C_{i,t}}, \quad c \in \{\text{high, open, low, close, vwap}\}, \quad \tau \in \{0, \dots, 59\}$$
- 成交量通道除以该 60 日窗口内有效交易日的平均复权成交量：
  $$\tilde{V}_{i,t-\tau} = \frac{V_{i,t-\tau}}{\frac{1}{|S_{i,t}|}\sum_{s \in S_{i,t}} V_{i,s} + 10^{-12}}$$
- 窗口内偶发停牌缺失填 `0`，并按 `extreme_clip_val` 截断极值（价格相对值 `[0, 10]`、量比 `[0, 20]`）。
- **训练期未来序列 $x'_t \in \mathbb{R}^{N_t \times T' \times 6}$**（$T'=20$，覆盖 $[t+1, t+20]$，**严格仅在训练集前向可见，验证与测试绝不触碰**）：价格 5 通道除以未来窗口末日后复权收盘价 $C_{i,t+20}$；若 $C_{i,t+20}$ 因停牌或退市缺失，则回退除以 $[t+1, t+20]$ 内最后一个有效后复权收盘价；成交量除以 $[t+1, t+20]$ 内有效日均量，窗口内缺失填 `0` 并按同样极值边界截断。若某股票在 $[t+1, t+20]$ 全段无任何有效交易日，则不从 $V_t$ 删点，仅将其未来有效性掩码设为 `False`（退出当日对比损失）。

**（二）多周期训练标签 $y_t^{(l)} \in \mathbb{R}^{N_t}$ 与元素级掩码（📖 p6 + 补材 p1）**
使用完整交易日历对齐的复权 VWAP 矩阵（**停牌或缺失保持 `NaN`，严禁填 `0`**），对 4 个前瞻周期 $\Delta t_l \in \{1, 5, 10, 20\}$ 计算次日复权 VWAP 建仓至第 $\Delta t_l+1$ 日复权 VWAP 平仓的原始收益率：
$$\tilde{y}_{i,t}^{(l)} = \frac{\text{VWAP}^{\text{adj}}_{i, t+\Delta t_l+1} - \text{VWAP}^{\text{adj}}_{i, t+1}}{\text{VWAP}^{\text{adj}}_{i, t+1}}$$
当任一端复权 VWAP 缺失或 $\le 0$ 时，该位置标签掩码 $m_{i,t}^{(l)} = 0$（不参与该周期 MSE，但保留图节点）。对当日有效标签集合（$m_{i,t}^{(l)} = 1$）按**先去极端值再标准化**顺序处理：先按物理边界（单日 `[-0.5, 1.0]`，多日按 `[-0.8, 3.0]`）与当日截面 `median ± 5 × 1.4826 × MAD` 截尾（防止单只异常复牌股拉偏截面标准差），再做当日截面 Z-score 标准化，最后兜底截断至 `[-5, 5]`：
$$y_{i,t}^{(l)} = \text{clip}\!\left(\frac{\tilde{y}_{i,t}^{(l)\,\text{win}} - \mu_t^{(l)}}{\sigma_t^{(l)} + 10^{-12}}, \ -5, \ 5\right)$$
> `[历史经验]` 严格锁定特征通道语义与标签构造，不擅自将 6 维原始量价替换为收益率或 Alpha158（见文末历史经验：机器学习因子特征与标签契约）。

**（三）级联残差超图网络架构（📖 p3–5 式 1, 5–8）**
设当日节点数为 $N_t$，从 `gild_cn_eq_stock_industry_sw2_secondindustrycode` 按事件日行级 as-of 读取当日 PIT 申万二级行业独热关联矩阵 $\beta_t \in \{0, 1\}^{N_t \times K_t}$（无申万二级行业归属的股票统一设为**全 0 行**，不构造人工未知行业桶）。

1. **时序特征提取器 $\phi_{\text{feat}}$**：对输入 $x_t \in \mathbb{R}^{N_t \times T \times 6}$ 经独立 `BatchNorm1d(6)`（沿通道维跨当日截面与时间步归一化；验证与测试阶段严格 `model.eval()` + `torch.no_grad()`，严禁测试期更新统计量）后送入 $L_{\text{rnn}}=2$ 层 GRU（隐层维 $H=32$、`rnn_dropout=0.0`），取最后一步隐状态作为股票时序嵌入 $e_s \in \mathbb{R}^{N_t \times H}$。
2. **先验 Beta 模块 $\phi_{\text{prior}}$（式 5）**：以 $\beta_t$ 为超图关联矩阵（超边权 $W=I$），节点度 $(D_n)_{ii} = \sum_{k=1}^{K_t} \beta_{t,ik}$、超边度 $(D_e)_{kk} = \sum_{i=1}^{N_t} \beta_{t,ik}$，单层无偏置 HGNN 卷积为：
   $$e_p = \text{LeakyReLU}\!\left(D_n^{-1/2} \beta_t D_e^{-1} \beta_t^\top D_n^{-1/2} e_s w_p\right), \quad w_p \in \mathbb{R}^{H \times H}$$
   - **安全掩码逆（严禁 `(d + 1e-12)^-0.5`）**：对零度节点或空超边，使用安全掩码逆 $d^{-1/2} = \mathbb{I}(d>0)\cdot\max(d, 10^{-12})^{-1/2}$ 与 $d_e^{-1} = \mathbb{I}(d_e>0)\cdot\max(d_e, 10^{-12})^{-1}$，确保无行业归属股票的先验输出严格为 $0$ 而非爆出 $10^6$ 级异常值。
   - **结合律计算规范（强制）**：严禁显式构造 $N_t \times N_t$ 稠密矩阵；必须严格从右向左结合律计算 $D_n^{-1/2}(\beta_t(D_e^{-1}(\beta_t^\top(D_n^{-1/2}(e_s w_p)))))$，数学完全等价但复杂度由 $O(N_t^2 K_t)$ 降至 $O(N_t K_t H)$（提速 $>150\times$，显存降 $>100\times$）。
   - **动态行业兼容性**：可学习权重 $w_p \in \mathbb{R}^{H \times H}$ 维度完全独立于行业数 $K_t$，天然兼容申万二级 PIT 跨版本动态行业集合。
3. **隐因子 Beta 模块 $\phi_{\text{hidden}}$（式 6）**：先计算剥离先验后的一重残差 $e_r = e_s - e_p$；定义 $M=32$ 个可学习隐因子原型 $\{c^{(j)} \in \mathbb{R}^H\}_{j=1}^M$，生成软超边暴露矩阵 $\beta_h \in (0, 1)^{N_t \times M}$ 并定义软超边节点度与超边度：
   $$\beta_{h, ij} = \text{Sigmoid}\!\left(e_r^{(i)} \cdot (c^{(j)})^\top\right), \qquad (D_{n,h})_{ii} = \sum_{j=1}^{M} \beta_{h,ij}, \qquad (D_{e,h})_{jj} = \sum_{i=1}^{N_t} \beta_{h,ij}$$
   同样按从右向左结合律与安全掩码逆执行单层无偏置超图卷积：
   $$e_h = \text{LeakyReLU}\!\left(D_{n,h}^{-1/2} \beta_h D_{e,h}^{-1} \beta_h^\top D_{n,h}^{-1/2} e_r w_h\right), \quad w_h \in \mathbb{R}^{H \times H}$$
4. **个股 Alpha 模块 $\phi_\alpha$（式 7）**：对二重残差进行线性变换与激活：
   $$e_\alpha = \text{LeakyReLU}\!\left((e_s - e_p - e_h) w_\alpha + b_\alpha\right), \quad w_\alpha \in \mathbb{R}^{H \times H}, \ b_\alpha \in \mathbb{R}^H$$
5. **多周期联合预测头（式 8）**：对每个周期 $l \in \{1, 5, 10, 20\}$ 独立线性组合三项输出（$w_{o1}^{(l)}, w_{o2}^{(l)}, w_{o3}^{(l)} \in \mathbb{R}^{H \times 1}$，标量偏置 $b_o^{(l)} \in \mathbb{R}$）：
   $$\hat{y}^{(l)} = e_p w_{o1}^{(l)} + e_h w_{o2}^{(l)} + e_\alpha w_{o3}^{(l)} + b_o^{(l)} \in \mathbb{R}^{N_t}$$

**（四）时序残差对比学习与总损失（📖 p5 式 9–13 + 用户裁定 Audit-A2）**
仅在训练期前向：将未来 20 日序列 $x'_t$ 送入与 $\phi_{\text{feat}}$ 结构相同、但 **GRU 权重与 `BatchNorm1d(6)` 均完全物理独立** 的未来特征提取器 $\phi'_{\text{feat}}$ 得 $e'_s \in \mathbb{R}^{N_t \times H}$。未来分支复用历史分支的先验矩阵 $\beta_t$、隐因子软超边矩阵 $\beta_h$（**注意：$\beta_h$ 不做梯度截断 `detach()`**，让对比学习梯度穿透更新隐因子原型与软超边以保障完备性）及共享权重的 $\phi_{\text{prior}}, \phi_{\text{hidden}}$，**严格按原文式 (10)** 计算未来二重线性残差嵌入（不含 $w_\alpha, b_\alpha$ + LeakyReLU；用户裁定 Audit-A2）：
$$e'_p = \phi_{\text{prior}}(e'_s, \beta_t), \qquad e'_r = e'_s - e'_p, \qquad e'_h = \phi_{\text{hidden}}(e'_r, \beta_h), \qquad e'_\alpha = e'_s - e'_p - e'_h$$
对未来窗有效的节点子集 $V_t^{\text{fut}} \subseteq V_t$（若 $|V_t^{\text{fut}}| < 2$ 则当日跳过对比损失），将 $e_\alpha$ 与 $e'_\alpha$ 送入共享权重的 2 层 MLP 投影头 $p(\cdot)$（`Linear(32,32) -> LeakyReLU(0.01) -> Linear(32,32)`，末层无激活），经 $L_2$ 归一化（`eps=1e-8`）后计算**单向（历史 $\to$ 未来）全截面 InfoNCE 损失**（分母含自身正样本，实现上直接调用 `F.cross_entropy(logits, arange(|V_t^fut|))` 保障数值稳定）：
$$\mathcal{L}_{\text{CL}} = -\frac{1}{|V_t^{\text{fut}}|}\sum_{i \in V_t^{\text{fut}}}\log\frac{\exp\!\left(\text{sim}(p(e_\alpha^{(i)}), p(e'^{(i)}_\alpha))/\tau\right)}{\sum_{j \in V_t^{\text{fut}}}\exp\!\left(\text{sim}(p(e_\alpha^{(i)}), p(e'^{(j)}_\alpha))/\tau\right)}$$
总训练目标为元素级 masked MSE 与对比损失之和：
$$\mathcal{L}_{\text{mse}} = \frac{\sum_{i \in V_t}\sum_{l=1}^{4} m_{i,t}^{(l)}\left(\hat{y}_i^{(l)} - y_i^{(l)}\right)^2}{\sum_{i \in V_t}\sum_{l=1}^{4} m_{i,t}^{(l)} + 10^{-12}}, \qquad \mathcal{L} = \mathcal{L}_{\text{mse}} + \gamma \mathcal{L}_{\text{CL}}, \quad \tau=0.1, \ \gamma=0.1$$

**（五）推理输出、五种子集成与 GPU 显存工程规范（P14）**
- 推理阶段仅调用不含 $x'_t$ 入参的历史分支接口，在 `model.eval()` + `torch.no_grad()` 下同时输出 1 日、5 日、10 日、20 日四个预测头。
- 离线产物同时保存两套表：① **未秩化原始连续预测**（分单种子 `seed=0` 与 5 种子等权均值，专供 r1 对账原文 Table 1 未年化 Pearson IC / ICIR 与补材 Table S1 MSE / F1）；② **0–4 五种子截面百分位秩等权均值**（专供平台 P13 实盘回测与 `PRISM_VQ_MIX` 对照）。
- 默认落地主因子取 **20 日预测头**（对齐月度调仓；同时保留 5 日 / 10 日头供周度 / 双周对照）。分池评估严格使用米筐动态成分矩阵 `ricequant_cn_eq_stock_universe_1d_index_000300_xshg_member` 与 `ricequant_cn_eq_stock_universe_1d_index_000905_xshg_member`（严禁裸传默认落回聚源的短名），回测撮合配合 `ricequant_cn_eq_stock_quote_1d_limit_up` 与 `ricequant_cn_eq_stock_quote_1d_limit_down` 施加涨跌停约束；align 阶段另配合 `mkt_cn_eq_stock_barra_cne5_1d_beta`、`mkt_cn_eq_stock_barra_cne5_1d_book_to_price`、`mkt_cn_eq_stock_barra_cne5_1d_earnings_yield`、`mkt_cn_eq_stock_barra_cne5_1d_growth`、`mkt_cn_eq_stock_barra_cne5_1d_leverage`、`mkt_cn_eq_stock_barra_cne5_1d_liquidity`、`mkt_cn_eq_stock_barra_cne5_1d_momentum`、`mkt_cn_eq_stock_barra_cne5_1d_non_linear_size`、`mkt_cn_eq_stock_barra_cne5_1d_residual_volatility`、`mkt_cn_eq_stock_barra_cne5_1d_size` 做风格暴露诊断。
- **P14 GPU 显存规范**：严禁在 CPU 或 GPU 预展开 4D 窗口张量 `(days, N, 60, 6)`（约 26 GB）；必须仅在 GPU 常驻 2D 基础面板 `(total_days, N_max, 6)`（FP32 约 530 MB）+ 每日节点/行业/标签索引，在单日 batch 前向时于 GPU 内按时间轴实时切片并做窗口无量纲化。

### 4.2 伪代码

```python
# 1) 离线训练与推理 (exploration/train_factorgcl.py, GPU Pod 执行, 符合 P14)
# GPU 常驻 2D 基础面板 panel_2d: [total_days, N_max, 6] (~530 MB), 按日实时切片 60d/20d 窗口
for split in rolling_splits:
    # 强制断言隔离带: train_end_idx + 21 < val_start_idx 且 val_end_idx + 21 < test_start_idx
    assert split.val_start_idx - split.train_end_idx >= 22
    assert split.test_start_idx - split.val_end_idx >= 22
    for seed in [0, 1, 2, 3, 4]:
        set_seed(seed)
        model = FactorGCL(in_dim=6, hidden_dim=32, rnn_layers=2, num_hidden_factors=32)  # 每年/每折冷启动
        for epoch in range(start_epoch, 100):  # 支持 epoch 级原子断点续训
            model.train()
            for day_idx in shuffle(split.train_indices):
                x_hist, beta_sw2, x_fut, fut_valid, y_4h, y_mask = slice_day_on_gpu(day_idx)
                y_hat_4h, e_alpha, e_alpha_fut = model.forward_train(x_hist, beta_sw2, x_fut)
                loss = masked_mse(y_hat_4h, y_4h, y_mask) + 0.1 * masked_infonce(e_alpha, e_alpha_fut, fut_valid, tau=0.1)
                step_adam(loss, lr=1e-3, grad_clip=1.0)
            model.eval()
            with torch.no_grad():
                val_mse = eval_masked_mse_only(model, split.val_indices)  # 仅调用 forward_infer, 绝不传 x_fut
            save_atomic_epoch_state(split, seed, epoch, val_mse)
            if early_stop_triggered(val_mse, patience=20, min_delta=0.0):
                break
        model.load_state_dict(best_state)
        model.eval()
        with torch.no_grad():
            predict_and_save_raw_and_rank(model, split.test_indices)  # 保存原始预测与秩均值两套

# 2) BaseFactor 包装层 (exploration/factor.py, 符合 quant_core.factor 契约)
def calc(self, data, *, data_meta=None):
    # 默认读取 20 日预测头五种子截面秩均值打分表 (可经 head 参数切换 1d/5d/10d/20d)
    score = load_oos_ensemble_score(self.score_path, head=self.head)
    return score.reindex(index=data["close"].index, columns=data["close"].columns)
```

### 4.3 时间对齐与精确切分表

- **T 时刻可见数据**：交易日 $T$ 收盘后，仅可见 `ann_date <= T` 且 `biz_date <= T` 的行情/成交额/市值/ST/停牌数据（`[T-59, T]` 60 日复权 OHLCV + VWAP）及 `ann_date <= T` 的申万二级行业 PIT 状态快照（`2026-09-02` 之后沿用最近已知事件日 `2026-09-02` 快照）。
- **严格隔离带约束（`purge_gap_idx >= 22`）**：因 20 日标签用到 $T+21$ 日复权 VWAP、未来对比序列 $x'$ 用到 $[T+1, T+20]$，训练集末日与验证集首日之间、验证集末日与测试集首日之间必须满足 `idx(next_start) - idx(prev_end) >= 22`（严格空出 21 个完整交易日），并在训练与推理启动前做产物级代码断言 `val_end_idx + 21 < pred_date_idx`。
- **建仓时点（P13 铁律）**：T 日收盘出信号，T+1 日收盘成交调仓（`entry_lag = 1`）；禁止 T 日当日收盘成交。
- **输出截面**：`pd.DataFrame(index=biz_date, columns=symbol)`，每日每只可投股输出一个 `[0, 1]` 五种子截面百分位集成打分（另附未秩化原始连续预测供 r1 锚点对账）。

**阶段一（r1）两折精确交易日历切分表（5:1:2 滑动窗，每折独立初始化，严格 `gap = 22`）**：

| 折次 | 训练集（含首尾） | 训练天数 | 验证集（含首尾） | 验证天数 | 测试集（含首尾） | 测试天数 |
|---|---|---:|---|---:|---|---:|
| Fold 1 | `2014-01-02 ~ 2018-11-29` | 1,199 | `2019-01-02 ~ 2019-12-02` | 223 | `2020-01-02 ~ 2021-12-31` | 486 |
| Fold 2 | `2016-01-04 ~ 2020-12-02` | 1,197 | `2021-01-04 ~ 2021-12-02` | 222 | `2022-01-04 ~ 2023-06-30` | 360 |

**阶段二（r2）11 年逐年滚动精确切分表（唯一数据起点 `2010-01-04`，预热起 `2009-09-01`，每年冷启动，扩展窗，严格 `gap = 22`）**：

| 模型年 | 训练集（扩展窗） | 训练天数 | 验证集（Y-1） | 验证天数 | 测试集（Y） | 测试天数 |
|---|---|---:|---|---:|---|---:|
| 2016 | `2010-01-04 ~ 2014-12-02` | 1,191 | `2015-01-05 ~ 2015-12-02` | 223 | `2016-01-04 ~ 2016-12-30` | 244 |
| 2017 | `2010-01-04 ~ 2015-12-02` | 1,435 | `2016-01-04 ~ 2016-12-01` | 223 | `2017-01-03 ~ 2017-12-29` | 244 |
| 2018 | `2010-01-04 ~ 2016-12-01` | 1,679 | `2017-01-03 ~ 2017-11-30` | 223 | `2018-01-02 ~ 2018-12-28` | 243 |
| 2019 | `2010-01-04 ~ 2017-11-30` | 1,923 | `2018-01-02 ~ 2018-11-29` | 222 | `2019-01-02 ~ 2019-12-31` | 244 |
| 2020 | `2010-01-04 ~ 2018-11-29` | 2,166 | `2019-01-02 ~ 2019-12-02` | 223 | `2020-01-02 ~ 2020-12-31` | 243 |
| 2021 | `2010-01-04 ~ 2019-12-02` | 2,410 | `2020-01-02 ~ 2020-12-02` | 222 | `2021-01-04 ~ 2021-12-31` | 243 |
| 2022 | `2010-01-04 ~ 2020-12-02` | 2,653 | `2021-01-04 ~ 2021-12-02` | 222 | `2022-01-04 ~ 2022-12-30` | 242 |
| 2023 | `2010-01-04 ~ 2021-12-02` | 2,896 | `2022-01-04 ~ 2022-12-01` | 221 | `2023-01-03 ~ 2023-12-29` | 242 |
| 2024 | `2010-01-04 ~ 2022-12-01` | 3,138 | `2023-01-03 ~ 2023-11-30` | 221 | `2024-01-02 ~ 2024-12-31` | 242 |
| 2025 | `2010-01-04 ~ 2023-11-30` | 3,380 | `2024-01-02 ~ 2024-12-02` | 221 | `2025-01-02 ~ 2025-12-31` | 243 |
| 2026 | `2010-01-04 ~ 2024-12-02` | 3,622 | `2025-01-02 ~ 2025-12-02` | 222 | `2026-01-05 ~ 2026-12-02` | 221 |

### 4.4 口径歧义消融

> **铁律**：下表中所有标记为 `[待消融]` 的备选方案，**仅允许在验证集上对比选型**，严禁在测试集上反复试错挑模型。

| 歧义点 | 备选方案 | 选定方案 | 影响 | 来源 |
|---|---|---|---|---|
| 60 日历史窗口价格复权口径 | A: 后复权价除当日后复权收盘价；B: 原始不复权价直接除 | **A（后复权价）** | 消除窗口内除权除息造成的价格断崖跳变，且对无分红窗口与方案 B 逐位等价 | [假设] 金融数据规范 |
| 先验二级行业标准 | A: 聚源申万二级 PIT 拼接（2015–2026 约 147–156 个，全历史 133–181 个）；B: 聚源 `standard=3`（83 个）；C: 申万一级（31 个） | **A（申万二级 PIT）** | 与平台申万体系一致且无未来信息；先验 HyperGCN 权重 $w_p \in \mathbb{R}^{32 \times 32}$ 与行业数解耦，无缝适配动态 PIT 行业数 | 用户裁定 A2 |
| `e'_α` 未来分支公式 | A: 严格按原文 p5 式 (10) 取线性二重残差 $e'_s - e'_p - e'_h$；B: 对称过共享 $w_\alpha, b_\alpha$ + LeakyReLU | **A（严格原文式 10）** | 忠实复现原文公式；备选 B 仅留作未来验证集消融对照 `[待消融]` | 📖 p5 式 (10) + 用户裁定 Audit-A2 |
| 阶段二（r2）逐年滚动初始化 | A: 每年冷启动（对齐 `PRISM_VQ_MAIN/MIX` 冻结口径）；B: 跨年热启动 | **A（每年冷启动）** | 与同族深度基线完全同口径、消除跨年 BN 漂移并释放多卡并行 | 用户裁定 Audit-A1 |
| 特征提取器 BatchNorm 作用轴 | A: 历史/未来各自独立 `BatchNorm1d(6)` 作用于 6 通道输入；B: 作用于 GRU 末步输出 $e_s \in \mathbb{R}^{N_t \times 32}$ | **A（独立输入通道 BN）** | 原文 📖 p4 未写轴向，两方案均不跨未来日；首轮按 A，若验证集异常再仅在验证集消融 B `[待消融]` | 📖 p4 + `[待消融]` |
| 推理与评价预测头选择 | A: 20 日头用于月度、10 日头用于双周、5 日头用于周度；B: 四头等权平均 | **A（按调仓周期对齐预测头）** | 避免短周期头的高换手噪声污染月度组合，同时全保存四头便于对账 Table 1 四个周期 IC | 📖 p6 + 用户裁定 A4 |
| 随机种子与集成方式 | A: 原文单种子 `seed=0`；B: 平台 0–4 五种子截面百分位秩等权均值 | **B（0–4 五种子集成）** | 消除单种子抽签方差，与 `PRISM_VQ_MAIN/MIX` 集成口径一致；同时保留 `seed=0` 原始连续预测对账原文 Table 1 | [平台铁律] + 用户裁定 A3 |
| 极值截断顺序与阈值 | A: 特征相对值 `[0, 10]`、量比 `[0, 20]`；标签先物理边界 + MAD×5 截尾再 Z-score 再兜底 `±5`；B: 仅 Z-score 后截断 | **A（先去极值再标准化）** | 避免单只异常股拉偏当日截面标准差 $\sigma_t$，同时保留真实极端排序信息 | 📖 补材 p1 + `[假设]` |

### 4.5 代码方向声明

| 场景 | SPEC 方向 | pandas/numpy 默认 | 代码声明 |
|---|---|---|---|
| 模型预测与集成排名 | 预测未来收益越高越好（高分做多） | `rank()` 升序（大值排名靠后、百分位接近 1） | 逐日截面 `rank(axis=1, pct=True, ascending=True)`，再跨 5 种子取均值 |
| 十分组回测 | 组 9（最高分）为多头组，组 0 为空头组 | `pd.qcut(..., 10, labels=False)` 升序（最大为 9） | `direction="high"`（最大组做多） |
| 训练标签未来收益 | T 日信号预测 T+1 至 T+1+$\Delta t$ 收益 | `shift(k)` 正数向过去移、负数向未来移 | 完整日历复权 VWAP `shift(-(dt + 1)) / shift(-1) - 1`（缺失保持 NaN） |

## 5 数据合约

### 5.1 Dependency 声明

> 模型离线训练与推理由 `exploration/build_pack.py` 经 `MatrixAdapter` 读取下列 matrix 生成训练包（严禁直读 raw）；`exploration/factor.py` 仅读取已生成的样本外集成打分产物并按行情日历对齐。

| field | matrix_name | window | 频率 | PIT 口径 | 缺失处理 | 特殊选项 | 来源 |
|---|---|---:|---|---|---|---|---|
| `open` | `ricequant_cn_eq_stock_quote_1d_open` | 60 | D | ann_date<=T | 停牌置空，特征窗口内填 0 | 乘 `adj_factor` 得复权价 | 📖 p6 |
| `high` | `ricequant_cn_eq_stock_quote_1d_high` | 60 | D | ann_date<=T | 停牌置空，特征窗口内填 0 | 乘 `adj_factor` 得复权价 | 📖 p6 |
| `low` | `ricequant_cn_eq_stock_quote_1d_low` | 60 | D | ann_date<=T | 停牌置空，特征窗口内填 0 | 乘 `adj_factor` 得复权价 | 📖 p6 |
| `close` | `ricequant_cn_eq_stock_quote_1d_close` | 60 | D | ann_date<=T | 停牌置空，特征窗口内填 0 | 乘 `adj_factor` 得复权价；亦作回测收盘价与交易日历锚 | 📖 p6 |
| `vwap` | `ricequant_cn_eq_stock_vwap_1d_vwap` | 60 | D | ann_date<=T | 特征窗口内停牌填 0；**标签计算严格保留 NaN、严禁填 0** | 乘 `adj_factor` 得复权 VWAP；2026 空洞已于 2026-12-07 修复至零缺口 | 📖 p6 |
| `volume` | `ricequant_cn_eq_stock_quote_1d_volume` | 60 | D | ann_date<=T | 零量/停牌置空，特征窗口内填 0 | 除 `adj_factor` 得复权成交量 | 📖 p6 |
| `total_turnover` | `ricequant_cn_eq_stock_quote_1d_total_turnover` | 1 | D | ann_date<=T | 缺失/<=0 不可投 | T 日可投过滤 (`total_turnover > 0`) | [假设] 对齐同族可投池 |
| `adj_factor` | `ricequant_cn_eq_stock_quote_1d_adj_factor` | 60 | D | ann_date<=T | 交易日历 as-of 填充 | 米筐后复权因子（历史除权累积，无未来泄漏） | [默认] |
| `sw2_industry` | `gild_cn_eq_stock_industry_sw2_secondindustrycode` | 1 | event_state_snapshot | ann_date<=T | `load_state_panel` / `state_at` 行级 as-of 展开，无行业行设为全 0，禁止列级 ffill | 申万二级 PIT 拼接（`standard ∈ {9,24,38,41}`），2026-09-02 后沿用最新事件日快照 | 用户裁定 A2 |
| `st` | `ricequant_cn_cs_st` | 1 | D | ann_date<=T | 缺失视作非 ST (`0`) | 可投过滤 mask | [默认] |
| `suspended` | `ricequant_cn_eq_stock_quote_1d_suspended` | 1 | D | ann_date<=T | **稀疏 OTV：无记录 (`NaN`) = 非停牌 (`0`)，`1.0` = 停牌** | 可投过滤 mask（已核验 `.md` L24） | 📖 p6 |
| `limit_up` / `limit_down` | `ricequant_cn_eq_stock_quote_1d_limit_up` / `ricequant_cn_eq_stock_quote_1d_limit_down` | 1 | D | ann_date<=T | — | 仅用于回测 T+1 撮合层涨跌停约束（`constraints=realistic`），不流入 T 日信号 | [默认] |
| `listed_date` | `ricequant_cn_cs_basicinfo_listed_date` | 1 | static | biz_date<=T | — | 上市满 60 交易日过滤；已于 2026-12-07 刷新至 5,586 只（最新上市日 `2026-12-08`） | [假设] |
| `circ_mv` | `ricequant_cn_eq_stock_valuation_1d_a_share_market_val_in_circulation` | 1 | D | ann_date<=T | 缺失/<=0 不可投 | T 日可投过滤；2026-06 空洞已于 2026-12-07 修复至零缺口 | [假设] |
| `all_market_member` | `ricequant_cn_eq_stock_universe_1d_all_market_member` | 1 | D | ann_date<=T | 0/1 可投全 A 成员 | 兼作回测 `exclude_untradeable` 全市场基础池；已同步重建补齐 42 只新股至 `2026-12-02` | [默认] |
| `hs300_member` / `csi500_member` | `ricequant_cn_eq_stock_universe_1d_index_000300_xshg_member` / `ricequant_cn_eq_stock_universe_1d_index_000905_xshg_member` | 1 | D | ann_date<=T | 0/1 动态历史成分 | 分池评估专用（水位均至 `2026-12-02`）；**禁止**裸传默认落回聚源（止于 `2026-08-17`）的 `hs300`/`csi500` 别名 | 📖 p7 + `[历史经验]` |
| `barra_cne5`（诊断） | `mkt_cn_eq_stock_barra_cne5_1d_beta` / `mkt_cn_eq_stock_barra_cne5_1d_book_to_price` / `mkt_cn_eq_stock_barra_cne5_1d_earnings_yield` / `mkt_cn_eq_stock_barra_cne5_1d_growth` / `mkt_cn_eq_stock_barra_cne5_1d_leverage` / `mkt_cn_eq_stock_barra_cne5_1d_liquidity` / `mkt_cn_eq_stock_barra_cne5_1d_momentum` / `mkt_cn_eq_stock_barra_cne5_1d_non_linear_size` / `mkt_cn_eq_stock_barra_cne5_1d_residual_volatility` / `mkt_cn_eq_stock_barra_cne5_1d_size` | 1 | D | biz_date<=T | 缺失股跳过回归 | 仅用于回测/align 阶段十维 CNE5 风格暴露归因诊断，不进入模型训练 | [默认] 平台归因 |

### 5.2 Mask 声明

| mask 名 | 用途 | matrix 字段 | rule | value | applies_to | 备注 |
|---|---|---|---|---|---|---|
| `in_all_market` | 属于米筐在市全 A 基础池 | `ricequant_cn_eq_stock_universe_1d_all_market_member` | `eq` | `1` | 训练节点集 + 推理截面 | 不含北交所与已退市股 |
| `non_st` | 剔除 ST / *ST 风险警示股 | `ricequant_cn_cs_st` | `ne` | `1` | 训练节点集 + 推理截面 | 缺失视作非 ST |
| `not_suspended` | 剔除停牌股 | `ricequant_cn_eq_stock_quote_1d_suspended` | `ne` | `1` | 训练节点集 + 推理截面 | **稀疏 OTV：缺失 (`NaN`) = 非停牌** |
| `has_turnover` | 当日有效成交 | `ricequant_cn_eq_stock_quote_1d_total_turnover` | `gt` | `0` | 训练节点集 + 推理截面 | 对齐 `PRISM_VQ_MIX` 可投池 |
| `has_circ_mv` | 流通市值有效且为正 | `ricequant_cn_eq_stock_valuation_1d_a_share_market_val_in_circulation` | `gt` | `0` | 训练节点集 + 推理截面 | 对齐 `PRISM_VQ_MIX` 可投池 |
| `min_list_60d` | 剔除上市不足 60 个交易日次新股 | `ricequant_cn_cs_basicinfo_listed_date` | `ge` | `60` | 训练节点集 + 推理截面 | 保障 60 日特征窗口完整（回测端对应 `min_listing_days=90` 自然日） |

### 5.3 数据源切换对照

| 原研报数据 | 原字段 | 实际数据源 | 实际字段 | 语义差异 | 影响评估 |
|---|---|---|---|---|---|
| 论文未披露供应商的 A 股日线行情 | `high, open, low, close, vwap, volume` | 米筐 RQData | `ricequant_cn_eq_stock_quote_1d_*` + `ricequant_cn_eq_stock_vwap_1d_vwap` | 复权算法与异常停牌过滤口径可能存在细微差异；2026 年历史空洞已全部修复并对齐至 `2026-12-02` | 低：日线量价各主流供应商高度一致 |
| 论文 83 个二级行业分类（未明言哪套行业标准） | 83 维 0/1 二级行业矩阵 | 聚源 JYDB PIT 拼接 | `gild_cn_eq_stock_industry_sw2_secondindustrycode`（申万二级 PIT，2015–2026 约 147–156 个、全历史 133–181 个行业） | 分类粒度略细于 83 个，且跨 2014/2021 版本动态演进；聚源 raw 止于 `2026-09-02`，之后沿用最新行业归属 | 中低：先验 HyperGCN 权重维度与行业数无关，行业粒度更细有利于剥离二级行业共性 |

### 5.4 字段语义验证记录

| matrix | sample | raw 对照 | 判定 | 备注 |
|---|---|---|---|---|
| `gild_cn_eq_stock_industry_sw2_secondindustrycode` | `2015-06-01`：`000001.XSHE=480100`, `600519.XSHG=340300`, `300750.XSHE=NaN`（有效 2,784 只 / 147 行业） | 对照聚源 `LC_ExgIndustry` + `LC_STIBExgIndustry` + `LC_ExgIndChange`（`standard ∈ {9,24,38,41}`） | ✅ | 宁德时代上市前为 NaN，无前视泄漏 |
| `gild_cn_eq_stock_industry_sw2_secondindustrycode` | `2020-01-02`：`300750.XSHE=630700`；`2024-06-03`：`000001.XSHE=480300`, `600519.XSHG=340500`（5,501 只 / 150 行业）；`2026-09-02`（5,661 只 / 156 行业） | 申万 2021 变更表 `standard=41` 在新版发布后平滑接管 | ✅ | 跨版本 PIT 切换准确，无列级 ffill 污染 |
| `ricequant_cn_eq_stock_vwap_1d_vwap` | 2026 年 221/221 交易日零缺口（min 5,182 / median 5,205）；`08-18..21` 非空数分别为 `5,203 / 5,204 / 5,205 / 5,205`，`12-02` 为 `5,224` | 2026-12-07 修复 `rq_fetcher.py` 多级索引 bug 后经 NAS 重拉，本地回拉 SHA-256 `dcc0b5f7...` 完全一致 | ✅ | 与 `close` 2026 日历 100% 对齐 |
| `ricequant_cn_eq_stock_valuation_1d_a_share_market_val_in_circulation` | 2026 年 221/221 交易日零缺口（min 5,182 / median 5,205）；`06-11..18` 每日均为 `5,207` 只非空 | 2026-12-07 经 NAS 官方 `eod_indicator` 130 日回看重拉，本地回拉 SHA-256 `a0c1422d...` 完全一致 | ✅ | 彻底修复 06-12/16/17 三日空洞 |
| `ricequant_cn_cs_basicinfo_listed_date` & `ricequant_cn_eq_stock_universe_1d_all_market_member` | `listed_date` 共 5,586 只（有效 5,569 只，最新上市日 `2026-12-08`）；`all_market_member` 在 `2026-12-02` 含全部 42 只 05-01 后新股（合计 5,225 只） | 2026-12-07 经 NAS replace 模式重拉 `cn_cs_instrument`，SHA-256 `8196596f...` 一致并同步重建两份本地 matrix | ✅ | 无时间一致性警告 |
| `ricequant_cn_eq_stock_universe_1d_index_000300_xshg_member` & `ricequant_cn_eq_stock_universe_1d_index_000905_xshg_member` | 2026 年 221/221 交易日零缺口，每日精确 `300` / `500` 只，水位均至 `2026-12-02` | 2026-12-07 已对 `000905` 执行增量更新对齐 `000300` | ✅ | 杜绝聚源成分止于 `2026-08-17` 静默截断 |
| `ricequant_cn_eq_stock_quote_1d_suspended` | 2026 年 219 天有停牌记录（中位 9 只/日，另 2 日全市场零停牌） | 核验 `.data/matrix/ricequant_cn_eq_stock_quote_1d_suspended.md` L24 | ✅ | 稀疏 OTV：`NaN=非停牌, 1.0=停牌` |

## 6 因子集声明

| 类名 | factor_code | factor_name | category | frequency | origin | 上游依赖 | 下游消费方 | 备注 |
|---|---|---|---|---|---|---|---|---|
| `Factor` | `FACTORGCL_SW2` | `FactorGCL 级联残差超图因子 (申万二级行业先验)` | `other` | `D` | `research_replication` | — | — | 主因子；默认 `head="20d"` 输出 20 日预测头 5 种子截面秩均值（对齐月度调仓）；离线产物同时落盘 1/5/10/20 日四头（含未秩化原始预测与秩均值），周度（`5d`）/双周（`10d`）对照通过 `head` 参数或评估脚本切换对应周期头，禁止误用 `20d` 头跑周度换仓 |

## 7 Backtest参数表

### 7.1 score 计算参数 (FactorRunner.run_many)

| 参数 | 当前值 | 是否非默认/必填 | 来源 | 影响 | 备注 |
|---|---:|---|---|---|---|
| `start` | `2020-01-02` | 必填 | 📖 p6 + 用户裁定 A1 | score 计算起点 | r1 原文对账窗（`2020-01-02 ~ 2023-06-30`）；r2 平台延伸段切至 `2016-01-04` |
| `end` | `2023-06-30` | 必填 | 📖 p6 + 用户裁定 A1 | score 计算终点 | r1 原文对账窗；r2 平台延伸段至 `2026-12-02` |
| `universe` | `all_market` | 必填 | 📖 p6 + 用户裁定 A1 | 全 A 训练与全市场打分 | 分池评估时使用米筐 `000300`/`000905` 动态成分矩阵切片，严禁裸传聚源别名 |
| `close_field` | `ricequant_cn_eq_stock_quote_1d_close` | 建议显式 | [默认] | score 日期/标的对齐价格 | 数据合约见 SPEC.5 |
| `adj_factor_field` | `ricequant_cn_eq_stock_quote_1d_adj_factor` | 建议显式 | [默认] | score 与收益复权口径 | 统一米筐后复权因子 |

**双阶段执行窗口对照**：

| 阶段 | 用途 | score/回测区间 | 训练初始化 | 评估重点 |
|---|---|---|---|---|
| `r1` | 原文 Table 1 锚点对账 | `2020-01-02 ~ 2023-06-30` | 5:1:2 两折独立初始化 | 全 A 未年化日度 Pearson IC / ICIR（1/5/10/20 日）+ MSE/F1（已验收：`20d IC=0.1014, ICIR=1.0808`） |
| `r2`（日线 6 维） | 十年日线对标 | `2016-01-04 ~ 2026-12-02` | 模型年 2016–2026 **每年冷启动** | 全市场 / 沪深300 / 中证500 平台 P13 回测 |
| `r2_w5`（滑动周线 6 维） | 多频扩展 · 周度尺度（用户 2026-12-07 裁定） | `2016-01-04 ~ 2026-12-02` | 模型年 2016–2026 **每年冷启动** | 5 日滑动 K 线同相位 20 根历史（100 交易日）/ 4 根未来（20 交易日），与 `r2` 共享全 A 标签/行业 |
| `r2_m30`（30 分钟线 6 维） | 多频扩展 · 日内 30m 尺度（用户 2026-12-07 裁定） | `2016-01-04 ~ 2026-12-02` | 模型年 2016–2026 **每年冷启动** | 8×30m 固定时钟 60 根历史（7.5 交易日）/ 40 根未来（5 交易日），与 `r2` 共享全 A 标签/行业 |
| `r2_mix`（`FACTORGCL_MIX`） | 三频截面秩等权合成 | `2016-01-04 ~ 2026-12-02` | 日线 / 滑动周线 / 30 分钟线各 5 种子集成后再截面百分位等权 | 与 `PRISM_VQ_MIX` 同口径对标及两两相关性检验 |

### 7.2 标准 Backtest 参数 (FactorScoreBacktestParams)

> **用户裁定 A4 + P13 铁律**：只跑平台 P13 统一实盘口径（月末最后交易日出信号、次月首个交易日收盘成交，**单边综合费率千 1.5 = `0.0015`** 经 `SINGLE_SIDE_COST` / `use_flat_rate_cost=True` 注入、买卖对称、含印花税，动态历史成分），辅加周度（`week_end`, `5d` 头）/ 双周（`fixed_interval/10`, `10d` 头）分层对照；**仅用未年化 Pearson IC / ICIR 对账原文 Table 1**，不跑原文日滚 VWAP 模拟。沪深300 分池回测除同池等权基准外，另并列沪深300 全收益指数 `H00300` 基准。

| 参数 | 当前值 | 默认值 | 是否非默认/必填 | 来源 | 影响 | 备注 |
|---|---:|---:|---|---|---|---|
| `rebalance_mode` | `month_end` | `month_end` | 必填 | P13 铁律 + 用户裁定 A4 | 主调仓模式（月末最后交易日出信号）；周度对照 `week_end`、双周对照 `fixed_interval` | 严格按交易日历对齐 |
| `rebalance_period` | `21` | `None` | 必填 | 用户裁定 A4 | 月度收益评价窗口（交易日）；周度对照 `5`、双周对照 `10` | 对齐 `PRISM_VQ_MIX` 月度前 30 只评估 |
| `benchmark` | `equal_weight` | `偏股混合基金指数` | 必填 | 用户裁定 A4 + 同族口径 | 同池独立等权基准（扣费）；避免落入默认偏股混合基金指数 | 沪深300 分池另并列全收益 `H00300` 对照 |
| `engine` | `lightbacktest` | `rqalpha` | 必填 | 同族口径（对齐 `PRISM_VQ`） | 向量化统一多组/多空/基准引擎（同注入 P13 单边千 1.5）；定版核心组合可另用 `rqalpha` 交叉复核 | 评分/预处理/信号日程两引擎完全共用 |
| `constraints` | `realistic` | `None` | 必填 | P13 实盘可执行性 | T+1 撮合层涨跌停 + 零量停牌 + 单日 5% 成交量 + 2bps 滑点约束 | 与 T 日信号过滤物理隔离，防执行前视 |
| `entry_lag` | `1` | `1` | 建议显式 | P13 铁律 + 📖 p6 | T 日信号、T+1 收盘建仓 | 严禁当日收盘成交 |
| `n_groups` | `10` | `10` | 建议显式 | [默认] | 十分组单调性评估 | — |
| `direction` | `high` | `high` | 建议显式 | 📖 p4 | 高分做多 | 预测收益越高打分越大 |
| `long_methods` | `group_top,top30` | `group_top,top30,top50,top100` | 非默认 | 用户裁定 A4 | 聚焦十分组多头与对标 `PRISM_VQ_MIX` 的前 30 只等权 | — |
| `winsorize_sigma` | `None` | `5.0` | 必填 | [显式不做] | 评价层不做二次去极值 | 输出已是 `[0, 1]` 截面百分位均值 |
| `standardize` | `none` | `rank_pct` | 必填 | [显式不做] | 评价层不做二次标准化 | 五种子集成阶段已完成截面百分位秩化 |
| `neutralize_industry` | `false` | `false` | 建议显式 | 用户裁定 A4 | 主回测不做事后行业中性 | 与 `PRISM_VQ_MIX` 口径一致；align 另报风格/行业中性 IC 诊断 |
| `neutralize_size` | `false` | `false` | 建议显式 | [默认] | 主回测不做事后市值中性 | align 阶段另报 CNE5 风格归因 |
| `exclude_st` | `true` | `true` | 建议显式 | 📖 p6 + [默认] | 剔除 ST 股 | 数据合约见 SPEC.5 |
| `exclude_suspended` | `true` | `true` | 建议显式 | 📖 p6 + [默认] | 剔除停牌股 | 稀疏 OTV，缺失=非停牌 |
| `exclude_untradeable` | `true` | `true` | 建议显式 | [默认] | 按 `all_market_member` 过滤全市场可投基础池 | 注意：不检涨跌停，涨跌停由 `constraints=realistic` 在 T+1 撮合层执行 |
| `min_listing_days` | `90` | `365` | 必填（非默认） | [假设] | IPO 剔除阈值（**单位：自然日**；90 自然日 ≈ 60 交易日，与特征窗口一致） | 与 `PRISM_VQ`（120 交易日 ≈ 180 自然日）同池对照时另做 180 自然日敏感性核对 |
| `close_field` | `ricequant_cn_eq_stock_quote_1d_close` | 同左 | 建议显式 | P13 铁律 | 收益计算价格（次日收盘） | 单边综合费率 `0.0015`（买卖对称、含印花税） |
| `adj_factor_field` | `ricequant_cn_eq_stock_quote_1d_adj_factor` | 同左 | 建议显式 | [默认] | 回测收益后复权口径 | 统一米筐复权因子 |

### 7.2.1 截面处理阶段声明 (防重复处理)

| 操作 | factor post_process 阶段 | backtest preprocess 阶段 | 处理域/样本池 | 是否重复 | 结论 |
|---|---|---|---|---|---|
| winsorize | 否（仅特征输入与训练标签阶段截尾） | `winsorize_sigma=None` | `all_market` | 否 | 显式不做（输出为 `[0,1]` 秩均值） |
| standardize | 是（五种子输出各自截面百分位秩化后取均值） | `standardize=none` | `all_market` | 否 | 定义因子，评价层显式不做 |
| neutralize | 否（模型内部经先验超图结构化处理，输出完整预测 $\hat{y}$） | `neutralize_industry=false`, `neutralize_size=false` | `all_market` | 否 | 保留完整预测口径，对齐 `PRISM_VQ_MIX` |

### 7.3 legacy 参数换算记录

| 原报告写法 | 换算为 Backtest 参数 | 依据 | 备注 |
|---|---|---|---|
| `∆t = 1, 5, 10, 20`，标签 `price_{t+∆t+1}/price_{t+1} - 1` | `entry_lag=1`，主评估 `rebalance_mode=month_end` / `rebalance_period=21`（并跑周度 `week_end/5` 与双周 `fixed_interval/10` 对照） | 📖 p6 + 补材 p1 + 用户裁定 A4 | 预测力 IC/RankIC 对账完整覆盖 1/5/10/20 日四个周期 |

### 7.4 runtime / artifact inputs (模型类因子必填)

| 参数 | 当前值 | 是否必填 | 来源 | 影响 | 备注 |
|---|---:|---|---|---|---|
| `training_mode` | `inference_only` | 必填 | [假设] | 计算分离 | `factor.py` 仅读离线样本外集成打分；训练脚本在 GPU Pod 独立执行，与 `PRISM_VQ` / `ABCM` 深度模型一致 |
| `runtime_env` | `aliyun_gpu_pod` | 必填 | [平台运维铁律] | 算力调度 | GPU Pod 训练与推理；最终回测一律本机运行（云端行情不用于最终回测） |
| `artifact_inputs` | `factor/panyue/factorgcl_research/rounds/r1/preds/oos_ensemble.parquet` | 必填 | [假设] | 模型溯源与审计 | 配套 `checkpoints/manifest.json` 必须记录 `symbol_universe_asof`、超参、早停轮次、隔离带校验与输入包哈希 |
| `required_env` | `FACTORGCL_ROUND` | 必填 | [假设] | 轮次路由 | 可选，默认当前最新轮次目录，不藏匿权重绝对路径 |
| `notes` | 须遵循 P14 训练工程标准（GPU 常驻 2D 面板 + epoch 级原子断点续训 + 0–4 五种子） | 可选 | P14 | 工程合规 | 上云前需做单卡首跑、显存预算与 2D 切片速度核验 |

## 8 Backtest预期

### 8.1 终态预期

| 指标 | 预期范围 | 来源 | 备注 |
|---|---:|---|---|
| 预期 IC（全 A，20 日，未年化原始预测） | `0.065 ~ 0.105` | 📖 p6 表 1（原文 `0.0929`） | r1 对账核心指标 |
| 预期 IC_IR（全 A，20 日，未年化日度） | `0.70 ~ 1.30` | 📖 p6 表 1（原文 `1.0350`） | 低于 `0.50` 需排查模型或数据异常 |
| 预期 RankIC（沪深300 / 中证500，20 日） | `0.050 ~ 0.110` | [假设] 参照 `PRISM_VQ_MIX`（2020–2023.06 实测 20 日 RankIC：沪深300 `0.114` / 中证500 `0.108`） | 兼作与 `PRISM_VQ_MIX` 相关性检验输入 |
| 多空 年化（全市场十分组，月度扣费） | `10% ~ 30%` | [假设] | P13 单边千 1.5 扣费 |
| 相对超额年化（沪深300 前 30 只，月度扣费） | `5% ~ 18%` | [假设] 参照 `PRISM_VQ_MIX`（`MIX_SUMMARY.md` 2020–2026 沪深300 域内等权 `+16.4%`） | 同步报中证500 相对同池等权超额（预期 `3% ~ 12%`） |
| Sharpe（多空月度） | `0.8 ~ 2.2` | [假设] | — |
| 相对最大回撤（沪深300 / 中证500 前 30 只） | `-25% ~ -8%` | [假设] | 绝对值越小越好 |
| **过优异常线（按池分层，强制泄漏审计门）** | 全 A：20 日 RankIC `> 0.14` 或 20 日 Pearson IC `> 0.12`；沪深300：20 日 RankIC `> 0.12` 或月度相对年化超额 `> 25%` | `[历史经验]` + 用户裁定 A4 | 命中任一条立即暂停并排查前视/未来序列 $x'$ / 隔离带泄漏 |

### 8.2 中间验证锚点

> **r1 锚点计算口径声明（严禁与平台回测层混算）**：A1–A5 严格在**未做截面百分位秩化**的原始连续预测 $\hat{y}$ 上计算，使用**复权 VWAP 标签**与原文**未年化日度 Pearson IC / ICIR**（$\text{ICIR} = \text{mean}(\text{IC}_t) / \text{std}(\text{IC}_t)$，不乘 $\sqrt{252}$）；同步报告单种子 `seed=0`（严格对齐原文）与 5 种子原始预测均值。A5 中 F1 按补材定义 $TP = \mathbb{I}(y_i > 0 \wedge \hat{y}_i > 0)$ 在原始 $\hat{y}$ 上计算。

| 锚点 | 原文值 | 来源 | 对应产物/metric | 备注 |
|---|---:|---|---|---|
| A1: 全 A 1 日未年化 Pearson IC / ICIR | `0.0684` / `0.7487` | 📖 p6 表 1 | `r1/metrics/ic_summary.json#ic_1d,icir_1d` | 测试期 `2020-01-02 ~ 2023-06-30`，原始 $\hat{y}$ + VWAP 标签 |
| A2: 全 A 5 日未年化 Pearson IC / ICIR | `0.0885` / `0.9787` | 📖 p6 表 1 | `r1/metrics/ic_summary.json#ic_5d,icir_5d` | 同上 |
| A3: 全 A 10 日未年化 Pearson IC / ICIR | `0.0915` / `1.0327` | 📖 p6 表 1 | `r1/metrics/ic_summary.json#ic_10d,icir_10d` | 同上 |
| A4: 全 A 20 日未年化 Pearson IC / ICIR | `0.0929` / `1.0350` | 📖 p6 表 1 | `r1/metrics/ic_summary.json#ic_20d,icir_20d` | 同上；须满足长周期 IC 高于短周期的递增结构 |
| A5: 全 A 20 日标准化 MSE / F1 | `0.992` / `0.535` | 📖 补材 p2 表 1 | `r1/metrics/ic_summary.json#mse_20d,f1_20d` | 原始连续 $\hat{y}$ 核验（标准化标签零基准 MSE≈1.0） |
| A6: $\Delta t=20$ 消融相对方向（验证模块有效性） | Full (`0.0929`) > `-wo CL` (`0.0912`) > `-wo Prior` (`0.0906`) > `-wo Alpha&CL` (`0.0856`) > `-wo Hidden` (`0.0851`) | 📖 p6 表 2 | `r1/ablation`（可选验证） | 确认超图隐因子与对比学习均为有效增量而非退化死分支 |

## 9 前视偏差清单

- [ ] **公告日 / 可见日严格单向**：所有行情、成交额、市值、ST、停牌与申万二级行业均只使用 `ann_date <= T` 且 `biz_date <= T`；`gild_cn_eq_stock_industry_sw2_secondindustrycode` 使用事件日行级 as-of 展开，绝不做跨退市列的列级 ffill。
- [ ] **复权因子零前视约束**：特征与标签均采用米筐后复权因子 `ex_cum_factor`（仅依赖历史除权除息事件）；60 日窗口内价格比值与成交量比值对任意全局乘性常数不变，不引入未来分红前视。
- [ ] **图节点 $V_t$ 固定，严禁未来缺失反向删点**：当日节点集 $V_t$ 严格仅由 $T$ 日收盘可见 mask 决定；未来标签缺失改用元素级 masked MSE、未来序列 $x'$ 缺失改用未来有效子集 masked InfoNCE，杜绝幸存者偏差与超图拓扑前视泄漏。
- [ ] **未来对比序列 $x'$ 严防泄漏（高危！）**：未来 20 日行情 $x'$ 仅允许在训练集前向中参与 InfoNCE 对比损失计算；验证集早停损失、测试集推理路径严禁读取或传入 $x'$，且模型推理接口物理上不接受 `x_fut` 参数。
- [ ] **BatchNorm 物理隔离与评估态纪律**：历史分支 $\phi_{\text{feat}}$ 与未来分支 $\phi'_{\text{feat}}$ 持有完全独立的 `BatchNorm1d(6)`，严禁共享统计量；单日全截面为一个 batch，验证与测试严格执行 `model.eval()` + `torch.no_grad()`。
- [ ] **严格切分隔离带（索引差 $\ge 22$）**：训练集末日与验证集首日之间、验证集末日与测试集首日之间，强制满足 `idx(next_start) - idx(prev_end) >= 22`（空出 21 个完整交易日），并写产物级代码断言 `val_end_idx + 21 < pred_date_idx`，确保最后一个训练/验证样本的 20 日标签（$T+21$ VWAP）与未来序列 $x'$ 绝不触碰下一阶段。
- [ ] **未来收益不进入特征与推理**：标签 `vwap_adj.shift(-(dt+1))/vwap_adj.shift(-1)-1`（缺失保持 NaN、严禁填 0）仅用于训练损失与回测评价，严禁流入 `x_hist` 或 `calc()`。
- [ ] **横截面与时序无量纲化零未来信息**：60 日窗口价格仅除以窗口末日 $T$ 收盘价、成交量仅除以 $[T-59, T]$ 均值；截断阈值固定或仅在当日截面内计算，不在全样本（含测试期）上拟合统计量。
- [ ] **动态股票池与防静默截断**：`[历史经验]` 逐日重建当日可投全 A 截面，禁止用 2026 年末固定股票列表倒推历史；沪深300 / 中证500 分池回测必须使用米筐动态成分矩阵（已对齐 `2026-12-02`），严禁裸传默认落回聚源（止于 `2026-08-17`）的别名。
- [ ] **模型无股票 ID Embedding**：模型权重对所有股票共享（含先验 HyperGCN 权重 $w_p$ 独立于行业数 $K_t$），新上市满 60 日个股可零泄漏直接进入推理截面（`ml_factor_dynamic_universe`）。
- [ ] **信号过滤与撮合约束物理拆分（对齐 P13）**：T 日信号层仅使用 `ann_date <= T` 的可投过滤（非 ST / 非停牌 / 成交额 > 0 / 流通市值 > 0 / 上市满 60 交易日）；T+1 日撮合层由 `constraints=realistic` 按 T+1 日涨跌停、停牌与成交量限制执行成交，T 日信号严禁预知 T+1 日涨跌停。单边综合费率统一 `0.0015`。
- [ ] **严禁测试集消融窥视**：`SPEC.4.4` 中标注 `[待消融]` 的任何备选分支（如 BN 作用轴、对称式 10 变体）仅允许在验证集上评估决策，严禁依据测试集表现反推改模型或调参。

## 历史经验

> 检索范围：`.data/experience/auto-factor-replicate/panyue/`（`ExperienceRetriever.retrieve(user="panyue", phase="spec")` 命中 5 条 + 同系列深度模型动态样本池 1 条，共 6 条审阅，内联注入 5 条）。

| 经验文件 | 类别 | 注入位置 | 采纳建议 |
|---|---|---|---|
| `pt_severity_rankic_leakage_check_pending.md` | 失败经验 | SPEC.8.1 | 显式设置分层过优异常线（全 A 20 日 RankIC > 0.14 / Pearson IC > 0.12；沪深300 RankIC > 0.12 / 月度相对年化 > 25%），命中即强制泄漏审计 |
| `ml_factor_feature_label_contract.md` | 失败经验 | SPEC.4.1 | 锁定 6 维原始日线复权量价与多周期标准化 VWAP 收益标签语义，禁止工程漂移 |
| `ml_factor_dynamic_universe.md` | 失败经验 | SPEC.9 / SPEC.5.2 | 按模型更新周期动态重建 PIT 可投截面，不引入股票 ID Embedding，推理端强制逐日可交易性 mask |
| `backtest_universe_source_silent_cutoff.md` | 失败经验 | SPEC.5.1 / SPEC.9 | 切换至米筐 000300 / 000905 动态成分矩阵并核验水位对齐至 `2026-12-02`，严禁裸传聚源别名导致回测终点静默提前 |
| `ml_checkpoint_manifest_audit.md` | 成功经验 | SPEC.7.4 | 每个训练轮次与种子强制落盘 `manifest.json`（含 `symbol_universe_asof`、超参、最佳轮次、隔离带校验与输入包哈希）供机器审计 |
