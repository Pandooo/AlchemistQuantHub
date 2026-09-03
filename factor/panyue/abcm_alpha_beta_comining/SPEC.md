# SPEC — abcm_alpha_beta_comining

> **用途**：人与助理在动代码之前对齐逻辑的"合约文件"。
>
> **★ BaseFactor 注册字段 (必填, 与 factor.py Factor 类一一对应, 这里描述主因子 ABCM_ALPHA_COMBINED)**:
> - **factor_code**: `ABCM_ALPHA_COMBINED`
> - **factor_name**: `ABCM协同挖掘合成Alpha`
> - **author**: `panyue`
> - **version**: `1.0.2`
> - **category**: `other`
> - **market**: `CN_STOCK`
> - **frequency**: `2W`
> - **description**: `RNN+ASTGNN双头网络, alpha与risk联合训练后合成 (D1+D2 数据集 alpha 等权)`
>
> **★ SPEC 独有字段**:
> - **来源类型**: `research_replication`
> - **来源报告**: `ABCM：基于神经网络的alpha因子和beta因子协同挖掘模型（东方证券）`
> - **文献ID**: manual_20260522_4304a4
> - **因子族**: `dongfang_yang_nn_alpha` (与 [[rnn_multifreq_factor]] 同族, 共享 GRU 骨干 + 训练流程; ABCM 是 RNN 多频率因子框架的 "alpha/risk 双头" 演进版本)
> - **风格预分类**: `机器学习 / 深度学习 / alpha-risk 联合挖掘`
> - **架构路径**: `single_stage`
> - **架构依据**: `单一端到端神经网络 — RNN 编码器 + 双头输出 (alpha FC + risk ASTGNN), 一次前向传播完成, 联合损失反传. 中间隐状态 X (RNN 最后时刻 hidden) 不构成可独立复用的中间因子. 4 个 Factor 类 (ABCM_ALPHA_D1 / D2 / COMBINED / RISK) 都是 research_replication, 各自独立训练并被研报独立评估 (📖 p12 图 11 alpha; p9-11 图 4-10 risk), 通过 SPEC.6 多因子声明描述, 不构成 multi_stage matrix_derived 拓扑.`

---

## 1 来源

- **报告标题**: ABCM：基于神经网络的alpha因子和beta因子协同挖掘模型
- **中文名**: ABCM 协同挖掘模型
- **文献ID**: manual_20260522_4304a4
- **作者/机构**: 杨怡玲、陶文启 / 东方证券
- **发布日期**: 2024-12-03 📖 p1
- **地址**: `.data/literature/docs/manual/金融工程研究_ABCM_基于神经网络的ALPHA因子和BETA因子协同挖掘模型.pdf`
- **复现起止时间**: 2026-05-25 ~
- **★ 复现历史记录**:
  - 2026-05-22 ~ 2026-05-24: 旧 SPEC v0.1.0 ~ v0.3.0 + factor.py 已生成并跑过 r1/r2/r3。**r3 最终 IC=5.48% (vs 原报告 13.54%), 单调性反转**。根因诊断后发现两个致命错误: (1) 行业 matrix 用 ricequant 当前单行快照, 引入未来行业归属 + 生存者偏差; (2) **整套 y_neu 标签中性化逻辑违背原文** — ABCM 原文 p7-8 明确 y₁/y₂ 是"原始收益率标签", 不做中性化。2026-05-25 用户决策**全推倒重做**, 旧产物已删除, SPEC 从 v1.0.0 重新起算。详见 §历史经验末尾 "C1 偏差校正" 段。
- **依赖报告** (★ 跨报告依赖必读, P0 优先):
  | doc_id | 标题 | 依赖内容 | 影响章节 | 已读状态 |
  |---|---|---|---|---|
  | manual_20260524_0ffd66 | 基于循环神经网络的多频率因子挖掘 (因子选股系列之九十一, 东方证券, 2023-06-06, 杨怡玲) | **训练超参全部** (seq_len / hidden_dim / lr / dropout / clip / early_stop / 平行 seed 数 / 训练验证窗口 / 预处理参数). ABCM 原报告完全未披露训练超参, 全部从这份报告继承. 同作者同框架, 已被 [[rnn_multifreq_factor]] 成功复现 (RankIC 11.46% 接近原报告 13.28%) | SPEC.3 / SPEC.4 / SPEC.9 | 已读 |
  | manual_20260524_3d5b0d | 周频量价指增模型 (因子选股系列之八十一, 东方证券, 2022-03-28, 杨怡玲) | rawbar 6 字段 = 复权 OHLC + VWAP + 成交量 (主报告 + 依赖 2023-06 均未列字段清单); seq_len 从 60 降至 30 后表现几乎不变 | SPEC.3 / SPEC.5 | 已读 |
  | manual_20260524_3e9f2a | 多模型学习量价时序特征 (因子选股系列之八十三, 东方证券, 2022-06-13, 杨怡玲) | 标签预处理 + zscore 整合优于因子层面整合; 10 次独立训练平均 | SPEC.3 / SPEC.4 | 已读 |
  | manual_20260524_b9c7e1 | 神经网络日频 alpha 模型初步实践 (因子选股系列之七十四, 东方证券, 2021-03-11, 杨怡玲) | 早期 RNN 因子单元历史底座 (60 日窗口, T+2 label, 3 次训练平均) — 已被后续 2022-03 / 2023-06 演化, 仅作历史背景记录 | SPEC.3 | 已读 (无直接参数影响, 仅作历史背景) |

- **关键章节摘录** (主报告):
  - 第6-7页 (§1.1 RNN 编码器 + 图 3 整体框架): GRU/LSTM 编码器 + alpha head (FC) + risk head (ASTGNN) 📖 p6-7
  - 第7页 (§2 收益率分解): `Ret_t = α_t + β_t + ε_t` 📖 p7
  - 第7页 (§2 alpha head + 损失语义): "alpha 因子部分主要是对成分 α_t 的相对大小和方向同时进行拟合, 其对应的 NN-Layer 为简单的全连接层, 而其对应的损失函数为**与原始收益率的 MSE 损失**" 📖 p7
  - 第7页 (§2 risk head 公式 ASTGNN): `adj_martrix = ReLU(fill_diagonal(M1·M2^T))`, `H = X + softmax(adj_matrix)·M3`, `F_{K.} = W2·H` 📖 p7 (★ 字面就是 M1·M2^T 非对称, 与文字"M1/M2/M3 不同 FC + 非对称图"一致, 不存在公式矛盾; 2026-05-25 align 审计仲裁: 此前 SPEC 把原文误录为 M1·M1^T 是记录失误, 已修)
  - 第7-8页 (§2 联合损失函数): 原文字面 `Loss = MSE(F_{K.}, y_1) + Rsquare(F, y_2) + λ·‖corr(F,F)‖ + TO(F_{K.})` 📖 p7 (⚠️ 字面 MSE 第一参数 `F_{K.}` 与文字"alpha 头损失为 MSE"矛盾, 判定为原文 typo, 实现按 `MSE(F_K, y_1)` — alpha 头 MSE 拟合; Rsquare 字面就是 F 全因子, 无歧义; TO(F_{K.}) 字面正确, 换手惩罚作用于 risk)
  - 第8页 (§2 标签语义): "y₁ 和 y₂ 为不同频率的**原始**收益率标签" 📖 p8 ★ **不做中性化**, ABCM 的核心创新就是"通过让 alpha 因子和风险因子共同来对完整收益率进行解释...避免人工中性化带来的信息损失" 📖 p8
  - 第8页 (§2 损失权重): "选取这两项损失比重为一比一, 但适当引入超参数调节...可能进一步提高" 📖 p8
  - 第8页 (§2 数据集定义): "数据集 1: 日频 k 线包括个股每日高开低收、vwap、换手率和一些风险因子等; 数据集 2: 月频 k 线数据, 加上一些长周期基本面因子等" 📖 p8
  - 第8页 (§2 模型变体): "ABCM1: 仅数据集1, 风险因子 12 个; ABCM2: 数据集 1+2 分别训练后合并, 12+8 风险因子" 📖 p8
  - 第8页 (§3 评价方式): "RankIC 表示回测区间内双周频 (与 T+1~T+11 收盘之间收益率计算得到) RankIC 各期均值"; "自相关系数为风险因子在各个截面上的取值与滞后五个交易日截面取值的相关系数, Rsquare 是 T 日收盘因子取值和 T+1~T+21 收盘之间收益率计算得到的" 📖 p8
  - 第8页 (§3 Top 超额): "中证全指为分二十组第一组相对基准的超额, 沪深 300 / 中证 500 / 中证 1000 为分十组" 📖 p8
  - 第9页 (§3.1 数据集 1 风险因子表 图 4): 12 个 risk factor id 0~11, RankIC 都在 3% 以内, Abs(RankIC) 都在 8% 以上, 自相关系数 70%+ 📖 p9
  - 第9-10页 (§3.1 数据集 2 风险因子表 图 5): 8 个 risk factor id 0~7, Abs(RankIC) 8%+, 自相关系数 90%+ 📖 p9-10
  - 第11页 (§3.1 Rsquare 评估): "ABCM2 沪深 300 47.02%, 中证 500 34.28%, 全市场 20.53%; ABCM1 43.90% / 31.92% / 20.08%; Barra 41.97% / 29.86% / 17.82%; 滚动 243 日 Rsquare" 📖 p11
  - 第12页 (§3.2 alpha 表现 图 11): **数据集 1 alpha: RankIC 12.69%, ICIR 0.96, RankIC 胜率 86.63%, Top 超额 34.51%, Top 换手 50.91%, maxdd -11.36%; 数据集 2: 11.09% / 0.90 / 83.42% / 26.57% / 41.45% / -20.68%; ★ 合成: RankIC 13.54%, ICIR 1.03, RankIC 胜率 87.70%, Top 超额 36.55%, Top 换手 45.16%, maxdd -14.90%** 📖 p12 (回测期 2017-01-01 ~ 2024-09-30)
  - 第12页 (§3.2 alpha 逐年超额): 2017 26.66% / 2018 77.09% / 2019 26.40% / 2020 32.61% / 2021 39.55% / 2022 37.54% / 2023 19.07% / 2024 29.25% (年化 36.53%, maxdd -14.90%) 📖 p12
  - 第13页 (§3.3 因子相关性 图 13): 数据集 1 alpha 与 12 risk 因子矩阵; 数据集 2 alpha 与 8 risk 矩阵; alpha1/alpha2 间相关 ~30% — 互补价值高. **★ 图 13 含 id 0~13 和 alpha1, 14 个 row 名 = 数据集 1 的 12 risk + 1 alpha + 待定; 同样图 5 含 id 0~7 + alpha2; 据此推断每个数据集 K=1 (1 个 alpha)** 📖 p13
  - 第19页 (§5.1 指增规则): 回测期 2017-12-29 ~ 2024-10-31, 周频调仓, 假设次日 vwap 交易, 股票池中证全指, Barra 风格暴露 ≤ 0.2σ, 行业 ≤ 2%, 成分股占比 ≥ 80%, 单边换手 ≤ 20%, 单股权重偏离 ≤ ±1%, 成本千一/千二, 停牌涨停不能买/跌停不能卖 📖 p19
- **暂停推进**: 是 (2026-05-25 OHLCV 数据待补修, 见 (A.2))
- **暂停历史 + 待办**:
  - **(A.1) adj_factor + vwap 起点截断 ✅ 已解决 (2026-05-25)** — pipeline 起点 2005, 老股票 (600603.XSHG 等) 累计复权基准被截制造 +7522% 假涨幅. 用户已修: 起点改 1990 + 重拉 raw + 重建 matrix. 本地验证 adj_factor + vwap 起点 2000-01-04, 远端 force rsync 完成.
  - **(A.2) OHLCV 5 个 matrix 起点同问题 ⏳ 待修 (2026-05-25 重启 r1 时发现)** — `ricequant_cn_eq_stock_quote_1d_{open,high,low,close,volume}` 起点 2005-01-04, HISTORY_WINDOW=3000 从 2017-01-16 回溯到 2004-09-13 越界报错. 同源同 pipeline (`cn_cs_quote_1d`), 同样需把 start_year 从 2005 改到 1990 + 重拉 + 重建. 修完 abcm r1 重启即可. **修复需求清单**: 见 fresh session prompt 模板.
  - **(B) agent 违规修改策略参数 ✅ 已解决 + 闭环防护** — agent 上云遇 vwap 越界擅自把 HISTORY_WINDOW 从 3000 改 1700 (砍训练窗口一半). 用户发现并要求 (1) CLAUDE.md 加 "数据问题不得绕道改策略参数" 硬约束 (2) SPEC §3.2 history_window_bars 标 [数据妥协, 违规事件] (3) 沉淀 [[agent_data_compromise_violation]] 经验. 数据 (A.1) 修复后, factor.py HISTORY_WINDOW 默认值改回 3000. **本次 (A.2) 严格遵守新铁律, 未擅自再降参数, AskUser 后用户决定走数据修复路径**.
- **r1 状态**: r1 已生成 (CP0-2 PASS + cloud 部分启动过), 但因数据污染 + agent 违规, 旧 r1 结果**不可采信**. 待 (A.2) 修复后**重新启动 r1 训练/回测** (无须新建 r2). Featurize 实例待 (A.2) 完成再继续 — 当前实例 (port 39041) 已 idle, 用户可考虑关机省费.
- **是否废弃**: 否
- **废弃原因**: —

---

## 2 经济逻辑

**收益率分解基础**: `Ret_t = α_t + β_t + ε_t`，其中 α_t 为特质性收益（方向稳定、较易预测），β_t 为风格/宏观因素驱动的系统性成分（方向波动剧烈、绝对值排序信息较易预测），ε_t 为噪声 📖 p7。

**市场低效来源**:
1. **传统 Barra 风险模型基于基本面人工构建**, 风险因子取值超长周期自相关性高 (>70%), 对中高频策略的收益率预测力不足 📖 p5-6。
2. **联合训练自动分离 alpha/risk**: 通过 MSE(alpha, y₁) + Rsquare(全部因子, y₂) 联合损失 + λ‖corr(F,F)‖_F 正交惩罚, 让模型自动把"方向稳定"的成分压到 alpha 头, "方差解释力强"的成分压到 risk 头 📖 p8。**这是 ABCM 与传统中性化路径 (如 RNN 多频率因子) 的根本区别 — 不做人工中性化, "一定程度上避免了因人工中性化带来的信息损失"** 📖 p8。
3. **ASTGNN 非对称图捕获股票间非对称影响**: "概念、风格和板块的龙头股往往对成分内其他个股的影响较大, 而反过来其他个股对龙头股影响可能微乎其微" → 非对称邻接矩阵 (M1·M2^T 而非对称形式) 📖 p7。

**为何持续**:
1. 传统 Barra 风险因子更新缓慢 (基本面驱动), 无法反映中短期量价风险结构变化 📖 p5。
2. 正交惩罚 + Rsquare 联合损失迫使 alpha 剥离风险信息, alpha 与 Barra 风险因子相关系数绝对值普遍 < 0.3 📖 p13-14 图 14; 与 baseline GRU 因子存在信息差异、互补性强 📖 §4.1 p14-15。
3. ASTGNN 非对称图结构捕获股票间非对称影响 (龙头→跟涨), 传统线性模型难以学习 📖 p7。

**何时失效**:
1. 市场结构突变 (T+0 / 注册制 / 涨跌幅放宽), 历史量价模式断裂。
2. 极端市场环境 (单边暴跌 / 流动性枯竭), 训练窗口内无类似样本。
3. 大量同质化机器学习策略竞争, alpha 衰减加速。
4. ASTGNN 图结构假设 (非对称影响) 在小盘股 / 流动性差股票上可能失效。

[历史经验] 同因子族 [[rnn_multifreq_factor]] 在 2017-01~2023-04 RankIC 11.46%, 2017 IC 17.05% 最高, 2023 IC 6.55% 最低 — 表明 RNN/GRU 框架在 2023 后有衰减趋势, ABCM 因引入 risk 头联合训练, 衰减可能稍缓但仍受市场环境制约。

---

## 3 参数词汇表

> **参数来源类型说明**: 📖 p* = 主报告; 📖 dep p* = 依赖报告 2023-06 (RNN 多频率因子挖掘); [假设] = 三份报告均未明示, 借鉴 [[rnn_multifreq_factor]] 已成功复现值; [设计] = 工程约束。

### 3.1 ABCM 核心参数 (主报告明确)

| 参数 | 含义 | 单位 | 当前值 | 约束 | 溯源 |
|------|------|------|--------|------|------|
| `n_alpha_d1` (K1) | 数据集 1 alpha 因子数 | 个 | 1 | [假设, 推断] 图 13 alpha1 仅 1 个; 图 11 数据集 1 alpha 仅 1 行评估; 原文 §2 未明示 K 具体值 | [假设] 📖 p13 图 13 |
| `n_alpha_d2` (K2) | 数据集 2 alpha 因子数 | 个 | 1 | [假设, 推断] 同上 alpha2 仅 1 个 | [假设] 📖 p13 图 13 |
| `n_alpha_combined` | 合成 alpha 因子数 | 个 | 1 | [假设] (K1+K2 alpha 等权或加权合成为 1 个) 原文未指定合成函数; 按 §4.6 等权 | 📖 p12 图 11 |
| `n_risk_d1` (M1) | 数据集 1 risk 因子数 | 个 | 12 | "数据集 1 风险因子 12 个" | 📖 p8 |
| `n_risk_d2` (M2) | 数据集 2 risk 因子数 | 个 | 8 | "数据集 2 风险因子 8 个" | 📖 p8 |
| `n_risk_total` | ABCM2 合并 risk 因子总数 | 个 | 20 | M1 + M2 | 📖 p8 |
| `lambda_corr` (λ_corr) | 正交惩罚系数 | — | 1.0 | [假设] 原文仅说"人工调节的超参数"未给具体值; 借鉴 [[rnn_multifreq_factor]] λ_orth=1 (📖 dep p12 表 4 给出 λ=0.1/1/10/100 实验, λ=1 同时给出最高 RankIC 与最低相关性) | [假设] 借鉴 [[rnn_multifreq_factor]] |
| `lambda_to` (λ_TO) | risk 换手惩罚系数 | — | 0.01 | [假设] 原文 §2 损失函数列出 TO(F_{K.}) 但未给系数; 沿用 [[abcm_nn_technical_fixes\|C4 经验]] | [假设] |
| `loss_ratio` | MSE:Rsquare 权重比 | — | 1:1 | "选取这两项损失比重为一比一, 但适当引入超参数调节...可能进一步提高" | 📖 p8 |
| `rsquare_window` | Rsquare 滚动评估窗口 | 交易日 | 243 | "滚动 243 日 Rsquare" | 📖 p11 |
| `pred_horizon_alpha` (y₁ 频率) | alpha 标签预测窗口 | 交易日 | T+1 收盘 ~ T+11 收盘 (双周频) | "RankIC 表示...双周频 (与 T+1~T+11 收盘之间收益率计算得到)" | 📖 p8 |
| `pred_horizon_risk` (y₂ 频率) | risk Rsquare 评估窗口 | 交易日 | T+1 收盘 ~ T+21 收盘 | "Rsquare 是 T 日收盘因子取值和 T+1~T+21 收盘之间收益率计算得到的" | 📖 p8 |

### 3.2 模型训练超参 (主报告未披露, 借鉴依赖报告 2023-06)

| 参数 | 含义 | 单位 | 当前值 | 约束 | 溯源 |
|------|------|------|--------|------|------|
| `seq_len` | RNN 输入序列长度 (lookback) | 交易日 | 30 | [假设] 主报告未明; 依赖报告 2022-03 明确"60 降为 30 表现几乎不变"; 2022-06 也用 30 | 📖 dep 2022-03 p6 + 2022-06 p7 |
| `hidden_dim` | GRU 隐层维度 | — | 64 | [假设] 主报告未明; 依赖 2023-06 "Two-layers (M×64)→(64×64)" | 📖 dep p7 |
| `rnn_type` | RNN 单元类型 | — | GRU (2 层) | [假设] 主报告 §1.1 图 3 写 "RNN Cell", 未细化; 依赖报告统一用 GRU 双层堆叠 | 📖 dep p7 |
| `learning_rate` | Adam 学习率 | — | 1e-3 | [假设] 主报告未明; 依赖报告 "考虑到时间成本, 通常选取 1e-3" | 📖 dep p10 |
| `dropout` | GRU 隐层 dropout | — | 0.1 | [假设] 主报告未明; 依赖报告 "在使用量价特征训练 RNN 的时候我们通常选取丢弃率为 0.1" | 📖 dep p11 |
| `optimizer` | 优化器 | — | Adam + 梯度剪裁 clip_value=3 | [假设] 主报告未明; 依赖报告 表 1 | 📖 dep p9 表 1 |
| `early_stop_patience` | 早停轮数 | epoch | 20 | [假设] 主报告未明; 依赖报告 "迭代 20 步内若验证集 RankIC 不再提升则停止" | 📖 dep p9 |
| `max_epochs` | 最大训练轮数上限 | epoch | 200 | [假设, 工程上限] 死循环防护, 不作研究参数 | [假设] |
| `n_parallel_models` | 平行训练 seed 数 (推理取平均) | — | 3 | [假设] 主报告未明; 依赖报告 主线 "平行训练 3 次"; 2022-06 用 10 次. 取依赖报告主线值 3 | 📖 dep p9 |
| `train_window_years` | 训练集年数 | 年 | 10 | [假设] 主报告未明; 依赖报告 "前十年作为训练集" | 📖 dep p8 |
| `val_window_years` | 验证集年数 | 年 | 1 | [假设] 主报告未明; 依赖报告 "后一年作为验证集" | 📖 dep p8 |
| `train_rolling` | 滚动训练方式 | — | 年度冷启动 (每年初重训) | [假设] 主报告未明; 依赖报告 "每年滚动训练一个新的模型" | 📖 dep p8 |
| `train_start_year` | 训练样本起始年 | 年 | 2006 | [假设] 主报告未明; 依赖报告 "日频数据涉及的输入数据开始于 20060101" | 📖 dep p8 |
| `winsorize_threshold` | 去极值倍数 | 倍 (MAD) | 7 | [假设] 主报告未明; 依赖报告 "我们使用中位数 ±7 倍离差来进行去极值操作" | 📖 dep p8 |
| `preprocess_anchor_year` | 预处理统计量估计截止年 | 年 | 2016 | [假设] 主报告未明; 依赖报告 "中位数、离差、均值和标准差参数是使用 2016 年以前数据进行估计的" | 📖 dep p8 |
| `fillna_value` | 缺失值填充值 | — | 0 | [假设] 主报告未明; 依赖报告 "最后用 0 补缺失值" | 📖 dep p8 |
| `history_window_bars` | 单次 calc 可见历史窗口 (Dependency.window) | 交易日 | 3000 | 📖 dep p8 训练 10 年 + 验证 1 年 + 冷启动 + 标签前视 = 约 12 年 = 3000d. 2026-05-25 agent 曾违规临时改 1700, 用户发现并要求增加 CLAUDE.md "数据问题不得绕道改策略参数" 硬约束 + 沉淀 [[agent_data_compromise_violation]] 经验, 数据修复 (adj_factor + vwap pipeline 起点改 1990) 后已恢复 3000. 复现追责见 §1 暂停原因 (B) 已解除. | 📖 dep p8 (违规事件已闭环) |

### 3.3 周期 / 回测口径参数

| 参数 | 含义 | 单位 | 当前值 | 约束 | 溯源 |
|------|------|------|--------|------|------|
| `frequency` (header) | 因子值刷新频率 | — | 2W (双周频) | runner 据此 filter 调仓日; 与 y₁ 标签频率 (T+1~T+11) 对齐 | 📖 p8 + header |
| `rebal_period` | 调仓周期 (回测时) | — | 双周频 (每 10 个交易日) | RankIC 评价频率即调仓频率 | 📖 p8 |
| `entry_lag` | 回测建仓延迟 | 交易日 | 1 | [假设, 工程默认] T 日收盘出因子, T+1 收盘建仓, 与 y₁ T+1~T+11 标签起点一致 | [假设] |
| `universe_for_anchor` | 锚点回测股票池 | — | 中证全指 / 沪深 300 / 中证 500 / 中证 1000 | 主报告 §3.2 alpha 用中证全指; §3.3 / §5 分别用各宽基 | 📖 p12 / p17 |
| `n_groups_main` | 主分组组数 (中证全指) | 组 | 20 | "中证全指为分二十组第一组相对基准的超额" | 📖 p8 |
| `n_groups_sub` | 子分组组数 (其他宽基) | 组 | 10 | "沪深 300 / 中证 500 / 中证 1000 则是分十组" | 📖 p8 |
| `backtest_start` | 主回测起 | 日期 | 2017-01-01 | 主报告 §3.2 alpha 回测期 | 📖 p12 |
| `backtest_end` | 主回测止 | 日期 | 2024-09-30 | 主报告 §3.2 alpha 回测期 | 📖 p12 |

### 3.4 数据中性化 / 行业 (★ 仅用于回测评估, 不用于训练标签)

| 参数 | 含义 | 当前值 | 约束 | 溯源 |
|------|------|--------|------|------|
| `industry_matrix` | 行业归属 matrix | `gild_cn_eq_stock_industry_zx1_firstindustrycode` + sparse_ffill=True | [假设, 修正] **★ 关键 leakage 修复**: 旧 r3 用 `ricequant_cn_eq_stock_industry_sws_index_code` 是单行 (2026-05-22) 当前快照, 引入未来行业归属 + 生存者偏差. 必须用 gild 中信一级历史事件 matrix | [假设] 参考 [[rnn_multifreq_factor]] LEAKAGE_AUDIT |
| `industry_usage` | 行业 matrix 在 ABCM 中的角色 | 仅用于业务嗅探分组中性化 + 风格暴露分析 | **★ 不用于训练标签** (ABCM 标签是 y₁/y₂ 原始收益率, 不做中性化, 见 §4.4) | 📖 p7-8 |

**参数裁决 (本次 v1.0.0 重建关键决策)**:
1. **y₁/y₂ 是原始收益率** — 不再走旧 r3 的 C1 中性化路径 (该路径违背原文). 见 §4.4。
2. **行业 matrix 切到 gild zx1 + sparse_ffill** — 同 [[rnn_multifreq_factor]] r1 LEAKAGE_AUDIT 修复。
3. **K=1 (alpha)** — 从 📖 p13 图 13 推断 (alpha1/alpha2 各 1 个), 主报告未明示 K, 但绩效表 §3.2 图 11 也只对每个数据集列 1 个 alpha 结果。
4. **训练超参全部继承依赖报告** — 主报告完全未披露训练超参; 依赖报告 [[rnn_multifreq_factor]] 已用同套超参成功复现至 RankIC 11.46% (接近 13.28% 锚点)。

---

## 4 因子定义

### 4.1 模型架构概览

ABCM (Alpha-Beta Co-mining) 是端到端单一神经网络, **双头输出 + 联合损失**。每个数据集 (D1 日频 / D2 月频) 训练一个独立的 ABCM 网络, 输出 K 个 alpha + M 个 risk; ABCM2 把两个数据集的 alpha 合成。📖 p6-8

**变量命名约定** (与原文一致 📖 p7):
- `F`: 所有生成因子的矩阵, N × (K+M)
- `F_K`: F 的前 K 列 = alpha 因子 (本复现 K=1)
- `F_{K.}`: F 的第 K+1 列起 = risk 因子 (本复现 M=12 for D1, M=8 for D2)
- `y₁`: 双周频原始收益率标签 (T+1~T+11 close return) — **不做中性化** 📖 p8
- `y₂`: 月频原始收益率标签 (T+1~T+21 close return) — **不做中性化** 📖 p8

```
输入特征序列 x_1,...,x_T  (T=seq_len)
    │
    ▼
┌─────────────┐
│ GRU 编码器   │  (2 层 GRU, hidden=64, dropout=0.1)
│ (共享骨干)   │
└──────┬──────┘
       │ X (最后时刻 hidden, N×D)
       ├──────────────────────────┐
       ▼                         ▼
┌─────────────┐          ┌──────────────────┐
│ Alpha 头    │          │ Risk 头 (ASTGNN)  │
│ FC → K 维   │          │ 非对称图 → M 维   │
└─────────────┘          └──────────────────┘
       │                         │
   F_K (N×K, K=1)         F_{K.} (N×M, M=12 or 8)
              ↘          ↙
           F = [F_K | F_{K.}]  (N × (K+M))
              ↓
           联合损失反传 (4 项)
```

### 4.2 双头网络结构

#### 4.2.A GRU 编码器 (共享骨干)

```python
# 输入: x_seq shape = (N_stocks, seq_len=30, n_features)
#   n_features = 13 (D1, 见 SPEC.5.1) 或 14 (D2, 见 SPEC.5.2)
# 输出: X = (N_stocks, hidden_dim=64), 取最后时刻 hidden
gru = nn.GRU(input_size=n_features, hidden_size=64, num_layers=2,
             batch_first=True, dropout=0.1)
out, _ = gru(x_seq)
X = out[:, -1, :]   # 最后时刻 → (N, 64)
```

📖 dep p7 "Two-layers (M×64)→(64×64) + Batch-Norm"; 主报告 §1.1 图 3 写 "RNN Cell", 未细化, 借鉴依赖报告 GRU 双层。

#### 4.2.B Alpha 头 (简单 FC)

```python
# F_K: alpha 因子矩阵 (N×K, K=1)
alpha_head = nn.Linear(64, K)        # K=1 for ABCM1/ABCM2 单数据集
F_K = alpha_head(X)                  # (N, 1)
```

📖 p7 "alpha 因子...对应的 NN-Layer 为简单的全连接层"

#### 4.2.C Risk 头 (ASTGNN 非对称图结构)

```python
# 步骤 1: M1, M2, M3 = X 经 3 个不同的全连接变换
fc1 = nn.Linear(64, M)               # M1 ∈ N×M
fc2 = nn.Linear(64, M)               # M2 ∈ N×M
fc3 = nn.Linear(64, 64)              # M3 ∈ N×D (保 hidden 维)

M1 = fc1(X)        # N × M
M2 = fc2(X)        # N × M
M3 = fc3(X)        # N × D

# 步骤 2: 非对称邻接矩阵学习 (★ 见 §4.2.D 公式裁决)
adj_raw = M1 @ M2.T                  # N × N, 非对称 (M1·M2^T)
adj_raw = adj_raw - torch.diag(torch.diag(adj_raw))  # fill_diagonal=0, 消除自身影响
adj = torch.relu(adj_raw)            # 只保留正向影响

# 步骤 3: 图信息聚合
H = X + softmax(adj, dim=1) @ M3     # softmax 按行归一化 → 每只股聚合其他股影响

# 步骤 4: risk 因子输出
W2 = nn.Linear(64, M)                # 输出 M 个 risk
F_K_dot = W2(H)                      # (N, M)
```

📖 p7 ASTGNN 公式 + 文字说明

#### 4.2.D ★ ASTGNN 公式实现说明 (原文一致, 无裁决)

**原文 p7 字面公式** (2026-05-25 align 审计确认, 此前 SPEC v1.0.0 误录为 M1·M1^T 已修):

> `adj_martrix = ReLU(fill_diagonal(M1·M2^T))` — **非对称邻接矩阵**

字面 M1·M2^T 与文字描述完全一致:
- "矩阵 M1, M2 和 M3 分别为矩阵 X 经过不同参数的全连接变换得到的, 矩阵 M1, M2 和 M3 的规模为 N×M" 📖 p7
- "考虑到个股之间影响可能并不对等, 如概念、风格和板块的领涨龙头往往对成分内其他个股的影响较大... 因此我们设计了具有非对称形式的邻接矩阵" 📖 p7

**实现**: 直接按字面 `M1·M2^T` (非对称), 不需要裁决, 不需要 ablation 对比。

**M3 维度声明** (Minor: 原文有小矛盾): 原文文字声明 "M1, M2 和 M3 的规模为 N×M", 但数学上 `H = X + softmax(adj)·M3` 要求 `M3 ∈ N×D` (与 X 维度匹配), 否则不可加。判定为原文 typo, **M3 实现按 N×D** (符合 §4.2.C 代码 `fc3 = nn.Linear(64, 64)`)。

### 4.3 联合损失函数

```python
# F_K: alpha (N×K, K=1)
# F_K_dot: risk (N×M, M=12 or 8)
# F: 全部因子 = concat([F_K, F_K_dot]) (N × (K+M))
# y_1: T+1~T+11 原始 close return (N,)
# y_2: T+1~T+21 原始 close return (N,)

# 损失 1: alpha 头 MSE (alpha 拟合 y_1 方向 + 大小)
L_mse = F.mse_loss(F_K.squeeze(-1), y_1)

# 损失 2: 全因子 Rsquare (全部因子解释 y_2 方差)
#   Rsquare(F, y_2) = 1 - ||y_2 - F·(F^T·F)^-1·F^T·y_2||^2 / ||y_2||^2
#   最大化 Rsquare ⇒ 最小化 1-Rsquare
FtF = F.T @ F
inv = torch.linalg.pinv(FtF)
proj = F @ inv @ F.T @ y_2.unsqueeze(-1)
L_rsq = ((y_2.unsqueeze(-1) - proj) ** 2).sum() / (y_2 ** 2).sum()

# 损失 3: 正交惩罚 (F 因子两两间相关)
corr_F = F.T @ F / N                 # K+M × K+M
L_corr = torch.norm(corr_F - torch.diag(torch.diag(corr_F)), p='fro') ** 2

# 损失 4: risk 换手惩罚 (risk 截面相邻 epoch 差)
#   TO(F_{K.}) = 上一 epoch 的 risk_prev 与当期的 (risk_curr - risk_prev)^2 均值
#   首 epoch 跳过
L_to = ((F_K_dot - F_K_dot_prev_epoch.detach()) ** 2).mean() if F_K_dot_prev_epoch is not None else 0.0

# 联合 (按 loss_ratio=1:1 MSE:Rsquare, 正交/换手为辅助项)
Loss = L_mse + L_rsq + lambda_corr * L_corr + lambda_to * L_to
```

📖 p7-8 损失函数完整公式

**代码方向声明**:
- alpha 因子值越大 → 预期未来收益越高 (MSE 损失方向同标签, 不需要变号)
- risk 因子不预测方向 (RankIC 应接近 0), 只解释收益率方差 (Rsquare 高)
- 分组: G19 LONG = alpha 最大组 (主报告 §3.2 "Top 组 = 分二十组第一组" 注意原文 "第一组" 指因子最大组, 不是 G0; 实现按 `groups = N_GROUPS - 1 - qcut(...)` 让 G19 = LONG)

### 4.4 标签构造 (★ 原始收益率, 不做中性化)

**环节裁决**: ABCM 主报告 p7-p8 明确 y1/y2 是原始收益率标签, 并说明用 alpha/risk 联合解释完整收益率以避免人工中性化损失。因此训练标签阶段**不做行业市值中性化**, 也**不做标签截面 zscore**。输入特征 z-score 仍按依赖报告 p8 做在 §4.5; D1/D2 alpha 的 zscore 只用于 §4.7 合成; `SPEC.7 standardize=rank_pct` 仅用于 backtest 分组排序。任何把 ABCM 标签改成 `y_neu` 的实现都属于复现偏差。

```python
# 步骤 1: T+1~T+11 收盘收益率 (y_1, alpha 标签)
adj_close = close * adj_factor                # 前复权
y_1 = adj_close.shift(-11) / adj_close.shift(-1) - 1   # T+11 / T+1 - 1, 双周频

# 步骤 2: T+1~T+21 收盘收益率 (y_2, risk Rsquare 标签)
y_2 = adj_close.shift(-21) / adj_close.shift(-1) - 1   # T+21 / T+1 - 1, 月频

# ★ y_1 和 y_2 都是原始收益率, 不做行业市值中性化, 不做截面 zscore
# 这是 ABCM 与 RNN 多频率因子 ([[rnn_multifreq_factor]]) 的根本区别
# RNN: 标签做行业市值中性化 + zscore → 模型学到的是 "去 beta 后的 alpha"
# ABCM: 标签是原始收益率 → 通过双头网络 + Rsquare + 正交惩罚, 模型自动把 alpha/beta 分离到不同 head
```

📖 p7-8 — "y_1 和 y_2 为不同频率的**原始**收益率标签"; "通过让 alpha 因子和风险因子共同来对完整收益率进行解释...这种做法可以一定程度上避免了因人工中性化带来的信息损失" 📖 p8

[历史经验] **★ C1 偏差校正**: 旧 r3 的 [[abcm_nn_technical_fixes|C1 修复]] 把 y_1 改为"行业市值 OLS 中性化后的残差", 声称依据 "原文 p7 明确要求 y_1 = 行业市值中性化后的原始收益率"。**这是误读** — 原文 p7 写的是"对应的损失函数为与原始收益率的 MSE 损失", 没有"中性化后"四字; p8 进一步明确 y_1/y_2 是"不同频率的**原始**收益率标签"。r3 的 C1 改造把 ABCM 框架退化成 RNN 框架, 同时破坏了 ABCM 的核心创新, 导致 IC 从 RNN 框架的 11%+ 进一步下滑到 5.48%。本次 v1.0.0 重建**不再做标签中性化**。

### 4.5 输入特征预处理 (借鉴依赖报告)

每个特征单独做 3 步预处理: 📖 dep p8

```python
# 步骤 1: 去极值 — 中位数 ±7 倍 MAD (Median Absolute Deviation)
median = X.median(axis=0, anchor='2016-12-31')   # 用 2016 年前数据估计参数
mad = (X - median).abs().median(axis=0, anchor='2016-12-31')
X_clip = X.clip(lower=median - 7 * mad, upper=median + 7 * mad)

# 步骤 2: 标准化 — z-score
mean = X.mean(axis=0, anchor='2016-12-31')
std = X.std(axis=0, anchor='2016-12-31')
X_std = (X_clip - mean) / std

# 步骤 3: 缺失值填 0 (标准化后 0 即"截面均值")
X_final = X_std.fillna(0)
```

**关键**: 中位数 / 离差 / 均值 / 标准差**统一用 2016 年以前数据**估计 📖 dep p8, 之后样本期外推, 避免预处理本身引入未来信息。

**[待消融]** D2 月频基本面特征可考虑改用 expanding z-score (个股时序内标准化), 保留"某公司 ROE 在时间维度是否改善"的信号。沿用 [[abcm_nn_technical_fixes|C5 经验]], align 阶段对比两种模式。

### 4.6 训练流程 (年度冷启动 Walk-Forward + multi-seed ensemble)

```python
# 对每个数据集 d ∈ {D1, D2}, 每年 year ∈ [2017, ..., 2024], 每个 seed ∈ [0, 1, 2]:
for year in [2017, 2018, ..., 2024]:                     # 每年滚动训练
    train_data = [year - 11, year - 2]                   # 前 10 年训练 (2006 起)
    val_data = [year - 1, year - 1]                       # 后 1 年验证
    
    for d in ['D1', 'D2']:
        for seed_idx in [0, 1, 2]:                        # 3 个 seed 平行训练
            torch.manual_seed(42 + seed_idx)
            model = ABCMNet(n_feats=13 or 14, hidden=64, K=1, M=12 or 8)
            optimizer = Adam(lr=1e-3, clip_value=3)
            
            best_val_ic = -inf; no_improve = 0
            for epoch in range(200):
                train_one_epoch(model, train_data, optimizer, joint_loss)
                val_ic = eval_rankic(model.alpha_head, val_data)
                if val_ic > best_val_ic:
                    best_val_ic = val_ic
                    save_checkpoint(model, ckpt_path=f"checkpoints/{d}/year_{year}_seed_{seed_idx}.pt")
                    no_improve = 0
                else:
                    no_improve += 1
                if no_improve >= 20:
                    break                                  # early stop

# 推理 (每个调仓日 T):
for d in ['D1', 'D2']:
    bar_year = T.year
    preds = [load_ckpt(d, bar_year, s).predict(T) for s in [0, 1, 2]]
    alpha_d, risk_d = nanmean(preds)                       # 3-seed 平均
```

📖 dep p8-9 训练流程; 借鉴 [[abcm_nn_basefactor_architecture|年度训练+逐bar推理 经验]] + [[abcm_nn_rolling_window|滚动窗口经验]] + [[abcm_nn_multi_seed_parallel|multi-seed ensemble 经验]]

### 4.7 Alpha 合成方式 (ABCM2)

```python
# ABCM2 = D1 alpha + D2 alpha 合成
alpha_d1_z = cs_zscore(alpha_d1)        # 截面 zscore
alpha_d2_z = cs_zscore(alpha_d2)
alpha_combined = (alpha_d1_z + alpha_d2_z) / 2   # 等权
```

📖 p12 图 11 "合成"曲线 (原文未明示合成函数, 从 D1/D2/合成 三行绩效推测为等权或 ICIR 加权; 借鉴 [[rnn_multifreq_factor]] zscore 整合优于因子层面整合; 初版取等权)

**[待消融]** align 阶段对比 ICIR 加权 vs 等权; 若 ICIR 加权显著好于等权 → SPEC v1.1 升级。

### 4.8 训练 / 推理分离 (BaseFactor 适配)

| 阶段 | 触发时机 | 位置 | 产物 |
|---|---|---|---|
| 训练 (train) | 每年初一次 (calc 内部首次遇到 new bar_year 触发) | GPU (本地 Featurize) | `rounds/r{N}/checkpoints/{D1|D2}/year_{YYYY}_seed_{i}.pt` |
| 推理 (predict) | 每个调仓日 (calc) | CPU 本地 | 4 个 Factor 类的 score 输出 |

**factor.py calc 内的推理逻辑**:
```python
def calc(self, data):
    bar_date = data["close"].index[-1]
    bar_year = pd.Timestamp(bar_date).year
    
    # 1. 取最近 seq_len 天特征 (D1 = 13 维, D2 = 14 维)
    X = build_features(data, last=seq_len)
    
    # 2. 加载该 bar_year 的 3 个 seed 模型 (年内复用 _MODEL_CACHE)
    year_key = (dataset_id, bar_year)
    if year_key not in _MODEL_CACHE:
        # 首次遇到该年 — 触发完整训练
        _train_year_models(data, bar_year, dataset_id, n_seeds=3)
    
    # 3. 3-seed 推理 + nanmean 聚合
    preds = [_MODEL_CACHE[(dataset_id, bar_year, s)].infer(X) for s in [0,1,2]]
    alpha = np.nanmean([p['alpha'] for p in preds], axis=0)
    risk = np.nanmean([p['risk'] for p in preds], axis=0)
    
    # 4. 持久化 risk 到磁盘 (跨进程 Risk Factor 复用)
    _save_risk_to_disk(bar_date, dataset_id, risk, symbols)
    
    return pd.Series(alpha.flatten(), index=symbols)
```

**模型缓存 leakage 保护** (★ 借鉴 [[rnn_multifreq_factor]] LEAKAGE_AUDIT):
```python
_MODEL_CACHE: dict = {}                    # (d, year, seed) → state_dict
_MODEL_READY_FROM: dict = {}               # (d, year, seed) → first available date

def _ensure_model_ready(d, year, seed):
    key = (d, year, seed)
    if key in _MODEL_CACHE:
        ready_date = _MODEL_READY_FROM[key]
        if current_date < ready_date:
            raise ValueError(f"Model {key} not yet trained for date {current_date}")
        return _MODEL_CACHE[key]
    # 训练并记录首次可用日期
    _train_year_model(data, d, year, seed)
    _MODEL_READY_FROM[key] = train_completion_date
```

---

## 5 数据合约

> **关键修复**: 所有行业相关 matrix 切换到 `gild_cn_eq_stock_industry_zx1_firstindustrycode` + `sparse_ffill=True`。**禁止使用 `ricequant_cn_eq_stock_industry_sws_index_code`** (单行快照, 引入未来行业归属 + 生存者偏差)。

### 5.1 数据集 D1 — 日频特征 (13 个)

> 数据源: ricequant `cn_cs_quote_1d` (未复权 OHLCV) + `cn_cs_vwap_1d` (vwap) + `cn_cs_turnover_1d` (换手率) + 衍生风险因子
>
> **[依赖报告裁决]** rawbar 6 字段 = 复权 OHLC + VWAP + Volume (📖 dep 2022-03 p6) + 换手率 1 字段 = 7 字段; "一些风险因子" 原文未列, 沿用 DFQ-Risk 衍生 6 字段 [假设] (ret5/ret10/vol20/trend/amt_ratio/csz), 合计 13 字段。

| 序号 | 字段 | 语义 | matrix 名 | 状态 | 备注 |
|---|---|---|---|---|---|
| 1 | `open` | 日开盘价 (未复权, calc 内前复权) | `ricequant_cn_eq_stock_quote_1d_open` | ✅ | rawbar |
| 2 | `high` | 日最高价 | `ricequant_cn_eq_stock_quote_1d_high` | ✅ | rawbar |
| 3 | `low` | 日最低价 | `ricequant_cn_eq_stock_quote_1d_low` | ✅ | rawbar |
| 4 | `close` | 日收盘价 | `ricequant_cn_eq_stock_quote_1d_close` | ✅ | rawbar |
| 5 | `volume` | 日成交量 | `ricequant_cn_eq_stock_quote_1d_volume` | ✅ | rawbar |
| 6 | `vwap` | 日 vwap (元/股) | `ricequant_cn_eq_stock_vwap_1d_vwap` | ✅ | rawbar (📖 dep 2022-03 p6 明确字段) |
| 7 | `turnover_rate` | 日换手率 | `ricequant_cn_eq_stock_turnover_1d_today` | ✅ | 📖 p8 明确 |
| 8 | `ret5` | 5 日动量 | 由 close 衍生 | calc 计算 | [假设] DFQ-Risk 风险因子, 沿用 [[abcm_nn_technical_fixes\|C2 经验]] |
| 9 | `ret10` | 10 日动量 | 由 close 衍生 | calc 计算 | [假设] |
| 10 | `vol20` | 20 日波动率 | 由 close 衍生 | calc 计算 | [假设] |
| 11 | `trend` | MACD 趋势 | 由 close 衍生 | calc 计算 | [假设] |
| 12 | `amt_ratio` | 流动性代理 (amount/mv) | 由 amount/mv 衍生 | calc 计算 | [假设] |
| 13 | `csz` | log(market_cap) 立方 | 由 mv 衍生 | calc 计算 | [假设] |

**辅助 matrix** (训练标签 + 推理时不进入 GRU 输入):

| 字段 | matrix 名 | 用途 |
|---|---|---|
| `adj_factor` | `ricequant_cn_eq_stock_quote_1d_adj_factor` | 前复权 (用于 y₁/y₂ 标签计算) |
| `total_mv` | `ricequant_cn_eq_stock_valuation_1d_market_cap` | log_mkcap → csz / amt_ratio 衍生; **不用于标签中性化** |
| `industry` | `gild_cn_eq_stock_industry_zx1_firstindustrycode` (sparse_ffill=True) | 业务嗅探分组中性化 + 回测风格暴露评估; **不用于训练标签** |
| `amount` | `ricequant_cn_eq_stock_quote_1d_total_turnover` | amt_ratio 衍生 |

### 5.2 数据集 D2 — 月频特征 (14 个)

> 数据源: 月频 K 线 (由日频聚合) + 长周期基本面
>
> **[假设]** 原文 §2 仅写"月频 k 线 + 长周期基本面因子等", 未列具体字段。本复现按 rawbar 类比扩展 6 个月频 K 线 + 8 个常用基本面因子 (TTM 类型) = 14 个。

| 序号 | 字段 | 语义 | 来源 / matrix 名 | 状态 | 备注 |
|---|---|---|---|---|---|
| 1 | `open_m` | 月开盘 | 日频 open 月首值 (calc 聚合) | 衍生 | [假设] 月频 K 线 |
| 2 | `high_m` | 月最高 | 日频 high 月内 max | 衍生 | [假设] |
| 3 | `low_m` | 月最低 | 日频 low 月内 min | 衍生 | [假设] |
| 4 | `close_m` | 月收盘 | 日频 close 月末值 | 衍生 | [假设] |
| 5 | `vwap_m` | 月 vwap | 月 amount / 月 volume | 衍生 | [假设] |
| 6 | `turnover_m` | 月换手率 | 日换手月内累计 | 衍生 | [假设] |
| 7 | `np_ttm` | 归母净利润 TTM | `ricequant_cn_eq_stock_fin_is_ttm_np_parent_company_owners` | ✅ | [假设] 长周期基本面 |
| 8 | `revenue_ttm` | 营业收入 TTM | `ricequant_cn_eq_stock_fin_is_ttm_operating_revenue` | ✅ | [假设] |
| 9 | `total_assets` | 总资产 (累计快照) | `ricequant_cn_eq_stock_fin_bs_all_total_assets` | ✅ | [假设] 注: ricequant 命名 bs_all 表示 BS 报表累计快照 (非 MRQ 单季) |
| 10 | `total_equity` | 净资产 (累计快照) | `ricequant_cn_eq_stock_fin_bs_all_total_equity` | ✅ | [假设] |
| 11 | `total_liab` | 总负债 (累计快照) | `ricequant_cn_eq_stock_fin_bs_all_total_liabilities` | ✅ | [假设] |
| 12 | `ocf` | 经营现金流 (累计快照) | `ricequant_cn_eq_stock_fin_cf_all_cash_flow_from_operating` | ✅ | [假设] |
| 13 | `total_mv_m` | 月末总市值 (log) | `ricequant_cn_eq_stock_valuation_1d_market_cap` (取月末) | ✅ | [假设] |
| 14 | `pe_m` | 月末 PE | np_ttm / total_mv 衍生 | 衍生 | [假设] |

### 5.3 标签数据 (y₁ / y₂)

> ★ 关键: y₁ 和 y₂ 都是**原始收益率**, 不做中性化, 不做截面 zscore (见 §4.4)

| 字段 | 语义 | 来源 |
|---|---|---|
| `y_1` (alpha 标签) | T+1~T+11 收盘收益率 (双周频) | adj_close.shift(-11) / adj_close.shift(-1) - 1 |
| `y_2` (risk Rsquare 标签) | T+1~T+21 收盘收益率 (月频) | adj_close.shift(-21) / adj_close.shift(-1) - 1 |

### 5.4 数据源切换对照 (vs 原报告)

> 原报告基于 Wind / 东方证券内部行情库; 本复现走米筐 (ricequant) + 聚源 (gild) 替代。

| 字段类 | 原报告数据源 | 本复现 matrix | 差异 / 影响 |
|---|---|---|---|
| OHLCV | Wind 行情 | ricequant_cn_eq_stock_quote_1d_* | 同 — 米筐/Wind 行情通常一致 |
| VWAP | Wind | ricequant_cn_eq_stock_vwap_1d_vwap | 同 |
| 换手率 | Wind | ricequant_cn_eq_stock_turnover_1d_today | 同 |
| 行业归属 | 中信一级 | gild_cn_eq_stock_industry_zx1_firstindustrycode | 同; **★ 必须用事件型 PIT matrix (sparse_ffill), 禁用 ricequant 当前快照** |
| 财务 TTM | Wind/聚源 | ricequant_cn_eq_stock_fin_* | 米筐财务数据已 PIT, 默认 announcement_date 可见 |

---

### 5.5 Mask 声明

本因子不在 calc 入口前过滤 ST / 停牌 / 涨跌停 — 训练数据使用全样本 (NaN 由 fillna(0) 处理), **回测层** 由 FactorRunner / 策略层处理可执行性。

> **依据**: 主报告 §3.2 alpha 评估直接用中证全指成分股 RankIC, 未提及训练前 ST/停牌过滤; §5.1 指增策略层才提到 "停牌涨停不能买/跌停不能卖"。本因子在 `SPEC.5` 仅声明"无 mask", 把可执行性约束留给策略层。

(可选 mask, 待 align 阶段决定)

| mask | 用途 | 是否启用 | 依据 |
|---|---|---|---|
| `is_st` | 剔除 ST | ❌ 暂不启用 | 原文未要求; 训练前剔除可能降低样本量 |
| `is_suspended` | 剔除停牌 | ❌ 暂不启用 | 原文未要求; calc 内 fillna(0) 已处理 |
| `is_limit_up/down` | 涨跌停 | ❌ 暂不启用 | 仅策略层使用 |
| `list_days` | 上市天数 | ❌ 暂不启用 | 原文未要求 |

---

## 6 因子集声明 (4 个 Factor 类)

| 类名 (factor.py) | factor_code | factor_name | category | frequency | description | origin |
|---|---|---|---|---|---|---|
| `ABCMAlphaD1Factor` | `ABCM_ALPHA_D1` | ABCM数据集1 Alpha | other | 2W | D1 端到端 GRU+ASTGNN 训练, 输出 K=1 alpha | research_replication |
| `ABCMAlphaD2Factor` | `ABCM_ALPHA_D2` | ABCM数据集2 Alpha | other | 2W | D2 端到端 GRU+ASTGNN 训练, 输出 K=1 alpha | research_replication |
| `Factor` (主) | `ABCM_ALPHA_COMBINED` | ABCM协同挖掘合成Alpha | other | 2W | D1+D2 alpha 截面 zscore 等权合成 | research_replication |
| `ABCMRiskFactor` | `ABCM_RISK` | ABCM联合 Risk Factors | other | 2W | D1 (12) + D2 (8) = 20 个 risk factor 截面拼接 | research_replication |

**拓扑依赖** (FactorRunner 据此排序):
```
                       ┌── alpha_d1 ──→ ABCM_ALPHA_D1 (factor_code 发布)
ABCM (D1 端到端模型) ──┤
                       └── risk_d1 (12) ──┐
                                          ├──→ ABCM_RISK (拼接 12+8=20)
                       ┌── risk_d2 (8) ──┘
ABCM (D2 端到端模型) ──┤
                       └── alpha_d2 ──→ ABCM_ALPHA_D2 (factor_code 发布)

ABCM_ALPHA_D1 ──┐
                ├──→ ABCM_ALPHA_COMBINED (D1+D2 截面 zscore 等权)
ABCM_ALPHA_D2 ──┘
```

**关键澄清** (2026-05-25 align 审计修正):
- D1 端到端模型 (GRU + alpha head + risk head) 一次前向**同时**输出 alpha_d1 (K=1) + risk_d1 (M=12); D2 同理输出 alpha_d2 + risk_d2 (M=8)
- ABCM_RISK **不是** ABCM_ALPHA_D1/D2 的下游, 而是 D1/D2 模型 risk head 的**平行输出**, 通过磁盘 risk_cache 跨 Factor 类访问 (见 §4.8 _save_risk_to_disk)
- 工程上: FactorRunner 跑 ABCM_ALPHA_D1 时同时计算 risk_d1 并落 _RISK_CACHE_DIR; 跑 ABCM_ALPHA_D2 时同样落 risk_d2; ABCM_RISK 是数据组装层, 从磁盘读 risk_d1+risk_d2 拼接, 不重新跑模型
- 仅 ABCM_ALPHA_COMBINED 真正依赖 D1+D2 score (FactorRunner 按 Dependency 拓扑保证 D1/D2 先跑)

**为什么 D1/D2/COMBINED/RISK 都标 research_replication 而非 matrix_derived**:
- 4 个 Factor 都是研报的**终端评估对象** (📖 p12 图 11 / p9-11 图 4-10)
- D1/D2/COMBINED 各有独立 RankIC + Top 超额评估, 不是中间产物
- RISK 是 ASTGNN 输出, 主报告 §3.1 独立评估 Rsquare
- 拓扑层级仅反映"COMBINED 上游需要 D1+D2 的 score" 这种**因子间数据依赖**, 不是 matrix_derived 的"宽表降维"语义

**主类选 COMBINED 的理由**:
- 📖 p12 图 11 合成 alpha 是研报最强锚点 (RankIC 13.54%)
- 也是 §5 指增策略实际使用的 alpha
- D1/D2 是 COMBINED 的拆解, 单独评估只是过程验证

---

## 7 Backtest参数表

### 7.1 score 计算参数 (FactorRunner.run_many)

| 参数 | 当前值 | 是否非默认/必填 | 来源 | 影响 | 备注 |
|---|---:|---|---|---|---|
| `start` | `2017-01-01` | 必填 | 📖 p12 | score 计算起点 | 主报告 §3.2 alpha 评估起始 |
| `end` | `2024-09-30` | 必填 | 📖 p12 | score 计算终点 | 主报告 §3.2 alpha 评估截止 |
| `universe` | `all_market` | 必填 | [假设] | score 先覆盖宽池 | 主锚点在 `csi_all`, 子锚点再切 HS300/CSI500/CSI1000 |
| `close_field` | `ricequant_cn_eq_stock_quote_1d_close` | 建议显式 | SPEC.5 | runner 日期/价格对齐 | 标签与回测收益价格 |
| `adj_factor_field` | `ricequant_cn_eq_stock_quote_1d_adj_factor` | 建议显式 | SPEC.5 | 前复权收益评价 | y1/y2 使用 adj_close |

### 7.2 标准 Backtest 参数 (FactorScoreBacktestParams)

| 参数 | 当前值 | 默认值 | 是否非默认/必填 | 来源 | 影响 | 备注 |
|---|---:|---:|---|---|---|---|
| `rebalance_period` | `10` | 无 | 必填 | 📖 p8 | 收益评价窗口/持有期 | 双周频 RankIC; T+1~T+11 alpha 标签 |
| `entry_lag` | `1` | `1` | 建议显式 | 📖 p8 | T 日 score 次日建仓 | T+1 建仓 |
| `n_groups` | `20` | `10` | 非默认时必填 | 📖 p8 / p12 | 中证全指 20 组 | HS300/CSI500/CSI1000 子锚点需另设 10 组 |
| `direction` | `high` | `high` | 建议显式 | SPEC.4 | 高分做多 | alpha 输出正向 |
| `universe` | `csi_all` | `None` | 非默认时必填 | 📖 p8 / p12 | 主回测股票池 | 中证全指成分股 |
| `start` | `2017-01-01` | `None` | 非默认时必填 | 📖 p12 | Backtest 起点 | 与主锚点一致 |
| `end` | `2024-09-30` | `None` | 非默认时必填 | 📖 p12 | Backtest 终点 | 与主锚点一致 |
| `fuzzy_rebalance_start` | `true` | `true` | 建议显式 | 📖 p8 | 双周频多起点评价 | 与每 10 交易日 RankIC 口径一致 |
| `winsorize_sigma` | `3.0` | `3.0` | 建议显式 | [默认] | 截面极值处理 | 分组前处理 |
| `standardize` | `rank_pct` | `rank_pct` | 建议显式 | [默认] | 截面标准化 | 用于分组排序 |
| `neutralize_industry` | `false` | `false` | 建议显式 | SPEC.4 | 不在 backtest 层中性化 | ABCM 的核心是不做人工标签中性化 |
| `exclude_st` | `false` | `false` | 建议显式 | 📖 p12; SPEC.5 | ST 不在因子级 alpha 评估中剔除 | 可执行性约束留给策略层 |
| `exclude_suspended` | `false` | `false` | 建议显式 | 📖 p12; SPEC.5 | 停牌不在因子级 alpha 评估中剔除 | 可执行性约束留给策略层 |
| `exclude_untradeable` | `false` | `true` | 非默认时必填 | 📖 p12; SPEC.5 | 不额外剔除可交易池 | 保持主报告因子级 RankIC 口径 |
| `close_field` | `ricequant_cn_eq_stock_quote_1d_close` | `ricequant_cn_eq_stock_quote_1d_close` | 建议显式 | SPEC.5 | 收益计算价格 | 米筐日频 close |
| `adj_factor_field` | `ricequant_cn_eq_stock_quote_1d_adj_factor` | `ricequant_cn_eq_stock_quote_1d_adj_factor` | 建议显式 | SPEC.5 | 前复权收益 | 与 y1/y2 标签一致 |

### 7.3 legacy 参数换算记录

| 原报告写法 | 换算为 Backtest 参数 | 依据 | 备注 |
|---|---|---|---|
| 双周频 RankIC, T+1~T+11 alpha 标签 | `entry_lag=1`, `rebalance_period=10` | 📖 p8 | 不再写 legacy `horizons` |
| 中证全指 20 组; 其他指数 10 组 | 主 SPEC.7 用 `n_groups=20`; 子锚点由 align override 为 10 | 📖 p8 | 避免单一参数混用 |

---

## 8 Backtest预期

### 8.1 回测区间

- **回测起始**: 2017-01-01
- **回测截止**: 2024-09-30
- **主回测**: 2017-01-01 ~ 2024-09-30 (主报告 §3.2 alpha 评估区间) 📖 p12
- **指增策略对照** (后续 strategy 用): 2017-12-29 ~ 2024-10-31 📖 p19
- **频率**: 双周频 (每 10 个交易日)
- **股票池**: 中证全指成分股 (主锚点) + 沪深 300 / 中证 500 / 中证 1000 (子锚点)
- **分组**: 中证全指 20 组, 其他 10 组 📖 p8

### 8.2 因子级核心预期 (主报告 §3.2 图 11) — align(full) 锚点

| 因子 | 锚点指标 | 锚点值 | 容忍度 (复现实际 vs 锚点) |
|---|---|---|---|
| **ABCM_ALPHA_COMBINED (主)** | RankIC | 13.54% | ±2pp (11.5% ~ 15.5%, 优于 r3 的 5.48%) |
|  | ICIR | 1.03 | ±0.3 (0.7 ~ 1.3) |
|  | RankIC 胜率 | 87.70% | ±5pp (82% ~ 93%) |
|  | Top 组超额 (中证全指, 分 20 组 G19) | 36.55% | ±8pp (28% ~ 45%) |
|  | Top 组换手 | 45.16% | 仅参考 |
|  | maxdd | -14.90% | 仅参考 |
| **ABCM_ALPHA_D1** | RankIC | 12.69% | ±2pp |
|  | ICIR | 0.96 | ±0.3 |
|  | Top 超额 | 34.51% | ±8pp |
| **ABCM_ALPHA_D2** | RankIC | 11.09% | ±2pp |
|  | ICIR | 0.90 | ±0.3 |
|  | Top 超额 | 26.57% | ±8pp |
| **ABCM_RISK (12+8=20 个)** | 各 risk 自相关系数 | D1: 70%+, D2: 90%+ | 单 risk RankIC 应 ≈ 0 (|RankIC| < 3%); Abs(RankIC) > 8%; 滚动 243 日 Rsquare: 沪深 300 47.02%, 全市场 20.53% | ±5pp |

### 8.3 中间验证锚点 (align(full) 验证细项)

| 锚点 ID | 锚点 | 锚点值 | 验证方式 | 溯源 |
|---|---|---|---|---|
| **A1** | 数据集 1 alpha 与 12 risk 因子相关性 | 普遍 < 20% | 跑完算 corr 矩阵 | 📖 p13 图 13 |
| **A2** | 数据集 2 alpha 与 8 risk 相关性 | < 20% | 同上 | 📖 p13 图 15 |
| **A3** | D1 alpha vs D2 alpha 相关性 | ~30% | corr(alpha_d1, alpha_d2) | 📖 p13 文字 "两数据集相关 < 40%" |
| **A4** | ABCM alpha vs 10 Barra 因子相关 | 普遍 < 30% (除 SOE) | corr 矩阵 | 📖 p14 图 14 |
| **A5** | 逐年 Top 组超额收益 (合成 alpha, 中证全指 G19) | 2017 26.66% / 2018 77.09% / 2019 26.40% / 2020 32.61% / 2021 39.55% / 2022 37.54% / 2023 19.07% / 2024 29.25% (年化 36.53%) | 逐年取 G19 vs 基准超额 | 📖 p12 逐年 alpha 超额表 |
| **A6** | ABCM2 滚动 243 日 Rsquare (全市场) | 20.53% | rolling rsquare | 📖 p11 |

### 8.4 预期范围 (业务嗅探基线)

- RankIC 单期标准差: 5% ~ 12% (类似 RNN 框架)
- 累计 IC 年化斜率: < 0.5 (避免前视虚高 SUSPECT)
- 分组单调性: G0 < G1 < ... < G19 (正向, 至少 ≥ 60% 单调; r3 的方向反转必须修正)
- IC 胜率: > 80% (锚点 87.7%, 不超过 95%)

---

## 9 前视偏差清单

### 9.0 风险点 quick checklist (P0=必修, P1=已规避验证, P2=待 align 验证)

- [P0] **行业 matrix 当前快照 leakage** — 必须切 `gild_cn_eq_stock_industry_zx1_firstindustrycode` + sparse_ffill=True; 禁用 `ricequant_cn_eq_stock_industry_sws_index_code` (单行快照)
- [P0] **标签中性化误读** — y₁/y₂ 是原始收益率, **不做** 行业市值中性化; r3 的 C1 修复必须撤回
- [P0] **模型 cache 跨年/乱序污染** — 增加 `_MODEL_READY_FROM` 字典, cached model 仅服务 `current_date >= ready_from`
- [P0 ✅ 已验证 2026-05-25] **adj_factor 复权事件未来重写** — 抽样验证 000001.SZ 2018-07/2019-06/2020-05 三次除权事件: adj_factor 在除权日正确跳变, 之前稳定; matrix 双 index (ann_date, biz_date) ann==biz ffilled + MatrixAdapter T 切片走 PIT — **PIT 安全, 历史 y₁/y₂ 标签不会被未来除权改写**
- [P1] **训练/验证/推理日期边界** — 严格按 [year-11, year-2] / [year-1, year-1] / [year, ∞) 切分
- [P1] **预处理参数前视** — winsorize/zscore 参数固定用 2016 年以前数据估计
- [P1] **fillna(0) 隐含未来信息** — 必须在 zscore 之后做 fillna(0); 0 = 截面均值, 不引入未来
- [P2] **训练数据生存者偏差** (2026-05-25 补) — 训练集 (2006-2016) 股票池必须用"当年实际全 A 成分", 不能用"当前存续全 A". 否则已退市/ST 股票被排除, 引入生存者偏差
- [P2] **GRU hidden_state 初始化** (2026-05-25 补) — 训练/推理时必须显式 `h_0 = torch.zeros(...)`, 防止 GRU hidden state 跨截面延续传递
- [P2] **DFQ-Risk 衍生时点** — ret5/ret10/vol20/trend 等衍生窗口 ≤ T
- [P2] **D2 月→日映射** (month_to_daily) — 月末映射到当月最后交易日, 不取下月
- [P2] **基本面 TTM PIT** — 验证 ricequant fin matrix announcement_date 真实 PIT
- [P2] **GRU dropout 推理一致性** — 推理必须 model.eval() 关闭 dropout

### 9.1 已识别 + 已规避

| # | 风险点 | 规避方式 | 验证 |
|---|---|---|---|
| 1 | **行业 matrix 当前快照** (★ r3 核心 bug) | 切换到 `gild_cn_eq_stock_industry_zx1_firstindustrycode` + `sparse_ffill=True` | LEAKAGE_AUDIT 抽样 |
| 2 | **模型 cache 跨年/乱序污染** (★ rnn LEAKAGE_AUDIT 已发现) | `_MODEL_READY_FROM` 字典, cached model 仅服务 `current_date >= ready_from` | Dependency.window 保证训练数据 ≤ T |
| 3 | **adj_factor 复权事件未来重写** | ⚠️ **降级为待 align 验证** (2026-05-25 align 审计): 仅读 matrix .md 元数据不足以验证 PIT, 必须抽样测试 (取 1 只历史除权样本股, 检验除权日前后 adj_factor 是否被未来事件改写). 在 construct 前必做此抽样. | 移至 §9.2 第 12 项 |
| 4 | **训练 / 验证 / 推理日期边界** | 训练数据 [year-11, year-2], 验证 [year-1, year-1], 推理 [year, ∞); 严格按年滚动 | LEAKAGE_AUDIT 表格 |
| 5 | **预处理参数前视** | winsorize/zscore 参数固定用 2016 年以前数据估计 | dep p8 + 实现固化 |
| 6 | **fillna(0) 隐含未来信息** | fillna 在标准化之后 (0 = 截面均值), 不引入未来 | 实现固化 |

### 9.2 已识别 + 待 align 验证

| # | 风险点 | 待验证方式 |
|---|---|---|
| 7 | **DFQ-Risk 风险因子衍生时点** (ret5/ret10/vol20/trend 等) | 确认衍生窗口 ≤ T, 不用 T 之后数据 |
| 8 | **D2 月频 vs 日频映射** (month_to_daily) | 月末映射到当月最后一个交易日, 不取下月数据 |
| 9 | **基本面 TTM 字段 PIT** | ricequant TTM matrix announcement_date 是否真 PIT |
| 10 | **GRU dropout 训练 vs 推理一致性** | 推理 model.eval() 关闭 dropout |
| 11 | **3-seed ensemble 推理顺序** | 不同 seed 输出 nanmean, 顺序不影响结果 |
| 12 | **adj_factor 复权 PIT** (2026-05-25 升 P0 → 验证 PASS, 现移至 §9.1) | ✅ 已抽样验证 (2026-05-25): 000001.SZ 2018-07/2019-06/2020-05 三次除权日 adj_factor 正确跳变, 之前稳定. matrix 双 index (ann_date, biz_date) ann==biz ffilled, MatrixAdapter T 切片走 PIT (ann_date≤T groupby biz_date.last), PIT 安全 |
| 13 | **训练数据生存者偏差** (2026-05-25 补) | 验证训练集股票池构造逻辑是否用"当年实际全 A 成分", 不是"当前存续全 A" |
| 14 | **GRU hidden_state 初始化** (2026-05-25 补) | factor.py calc 内显式 `h_0 = torch.zeros(num_layers, batch, hidden)`, 不依赖 PyTorch GRU 默认行为 |

### 9.3 不适用 (区别于 RNN 框架, ABCM 无此风险)

| # | 风险点 | 为什么不适用 |
|---|---|---|
| - | y_neu 标签中性化前视 | **ABCM 不做标签中性化** (见 §4.4), 因此不存在中性化引入前视的风险 |
| - | 截面 zscore 标签前视 | 同上, 标签是原始 close return, 无需 zscore |

---

## 历史经验

> 经验前视检索: 用 `ExperienceRetriever.retrieve(user='panyue', phase='spec', concern='neural_network GRU ASTGNN ...')` 返回 0 条 (索引未命中, 但 `.data/experience/factor/panyue/entries/` 下存在 4 条 abcm_nn_*.md), 直接 grep 全部读取并以 wiki-link 关联。

| # | 经验 | 类别 | 注入位置 | 处理 |
|---|---|---|---|---|
| 1 | [[abcm_nn_basefactor_architecture]] — "年度训练+逐bar推理"模式, bar_year 作为 cache key | 方法 (construct) | §4.8 | ✅ 已采纳 |
| 2 | [[abcm_nn_rolling_window]] — 4 层时间窗口设计 (lookback / 训练验证 / seq_len 冷启动 / 前视) | 方法 (construct) | §4.6 + §9 | ✅ 已采纳 |
| 3 | [[abcm_nn_multi_seed_parallel]] — 3 层并行架构 (环境变量进程级 + 标签共享 + per-seed cache) | 方法 (construct) | §4.6 + construct 时 | ✅ 已采纳 (此次先 3 seed, 后续按需扩 10 seed) |
| 4 | [[abcm_nn_technical_fixes]] C1 (标签中性化) | 失败 (align) | §4.4 | ❌ **拒绝采纳** — 经验本身违背原文 (详见 §4.4 末尾"C1 偏差校正"). 本次 v1.0.0 重建明确**不做标签中性化** |
| 5 | [[abcm_nn_technical_fixes]] C2 (DFQ-Risk 特征扩充, D1 合计 13 字段 = 6 rawbar + 1 换手 + 6 衍生) | 方法 | §5.1 | ✅ 已采纳 |
| 6 | [[abcm_nn_technical_fixes]] C3 (D2 标签改日频 T+1~T+11) | 方法 | §4.4 + §5.3 | ✅ 已采纳 (但本次 y₁/y₂ 是原始收益率, 不做中性化, 仍用日频频率) |
| 7 | [[abcm_nn_technical_fixes]] C4 (TO 换手惩罚) | 方法 | §4.3 + §3.1 lambda_to | ✅ 已采纳 |
| 8 | [[abcm_nn_technical_fixes]] C5 (D2 expanding z-score) | 方法 | §4.5 [待消融] | ⚠️ 部分采纳 — 列为 align 阶段 [待消融] 项 |
| 9 | [[abcm_nn_technical_fixes]] C6 (Risk 磁盘持久化) | 方法 | §4.8 _save_risk_to_disk | ✅ 已采纳 |
| 10 | [[abcm_nn_technical_fixes]] C7 (Multi-seed ensemble) | 方法 | §4.6 + §3.2 n_parallel_models | ✅ 已采纳 (初版 3 seed) |
| 11 | [[rnn_multifreq_factor]] LEAKAGE_AUDIT — 行业 matrix 切换 + _MODEL_READY_FROM | 失败 (align) | §3.4 + §4.8 + §9 | ✅ 已采纳 |
| 12 | [[rnn_multifreq_factor]] SPEC.3.2 zscore 整合 vs 因子层面整合 | 方法 | §4.7 | ✅ 已采纳 (截面 zscore 后等权) |

**★ 跨 SPEC 关联**:
- 共享 GRU 骨干 + 训练流程: [[rnn_multifreq_factor]] SPEC.3 / SPEC.4
- 共享数据预处理参数 (winsorize / zscore / fillna): [[rnn_multifreq_factor]] SPEC.4.3
- 共享 leakage 防护: [[rnn_multifreq_factor]] LEAKAGE_AUDIT
- 关键区别: ABCM 不做标签中性化 (见 §4.4 vs rnn SPEC.4.4)
