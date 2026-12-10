# 美股 NN beta/因子择时 文献矩阵 (2026-09-06 读正文后整理)

## A. 因子/beta 择时的学术基线 (非 NN)
1. Haddad, Kozak, Santosh (RFS 2020) Factor Timing — 50 个异象组合取前 5 个 PC (解释 60% 方差), 用各 PC 自身 BM 预测; PC1/PC4 OOS 月度 R² ≈4% (≈市场择时的 4 倍), 全体异象 OOS 月度 R² ≈1%; 纯择时组合 Sharpe 0.71; SDF 方差 1.66→2.96; 择时收益主要来自市场中性因子且由均值变化驱动 (非方差); size/value 载荷顺周期, momentum 逆周期. [正文已读 p.1980–1983]
2. Ehsani & Linnainmaa (JF 2022) / Gupta & Kelly (2019) 因子动量 — 因子上一年为负后月均 1bp, 为正后 53bp; TS 因子动量组合 Sharpe 0.84 (GK, 65 因子); 动量"不是独立因子, 而是在给其他因子择时". [摘要]
3. Moreira & Muir (JF 2017) 波动率管理 — 权重 ∝ 1/上月已实现方差, 市场/价值/动量/盈利/ROE/投资/carry 均获显著 alpha 与 Sharpe 提升; Cederburg 等 (JFE 2020): 103 个策略实时实施后 CE/Sharpe 普遍低于不管理版本, 原因是 spanning 回归结构不稳. [摘要]
4. Hodges 等 (JPM 2017, BlackRock) 多预测变量 (景气/估值/相对强弱/离散度) 组合优于单变量; Bender 等 (JPM 2018, SSGA) 预测变量与期限匹配, 因果关系时变; Asness (AQR 2016/17) "factor timing is hard / siren song". [摘要]

## B. NN / ML 因子择时 (美股)
5. Cotturo, Liu, Proner (J. Financial Econometrics 2026) Multifactor Timing with Deep Learning — 259 预测变量 (122 FRED-MD 宏观 + 137 异象组合收益); 目标 = 下月 SMB/HML/RMW/CMA/MOM 方向; DMT = 多任务共享层 + 宏观/金融各一 LSTM 提状态; OOS 1990–2021: 方向准确率 56.4% (B&H 53.5%, 普通 NN/LSTM 53.8%, RF/GBT 54.8–55.6%); 多因子策略 Sharpe 0.82 vs 0.60; α 1.40% (t 3.05); 扣 14bp 后 Sharpe 0.74, α 1.01% (t 2.21); 扩到 149 个 JKP 因子: Sharpe 0.88 vs 0.63; 关键预测变量: 失业率、货币量、杠杆、盈利. **经济约束 (低维共享状态) 是 NN 能用的前提**. [OUP 全文摘取]
6. Panda 等 (arXiv 2404.18017, 2024) — 只择时 CMA, 变量 = 期限利差/违约利差/自身滞后; NN3/RF OOS R² 更高但权重剧烈波动; 比例成本 ≥20bp 时全部输给固定权重. [正文全读] 反面案例.
7. Vanguard DiCiurcio 等 (JPM 2024) Equity Factor Timing: Two-Stage ML — 一阶段监督+无监督识别市场风险机制, 二阶段集成模型在机制内预测因子; "各机制下均稳健" (全文付费墙). [摘要]
8. Kelly, Malamud, Zhou (JF 2024) Virtue of Complexity — 随机傅里叶特征 ridgeless 回归做市场择时, 夏普随复杂度单调上升; 样本外在 15 次 NBER 衰退前 14 次减仓. [正文 p.459–461 + 摘要]
9. Babiak & Barunik (arXiv 2009.03394, 2026 版) — FFN/LSTM 用标准预测变量做两资产市场择时, CER/Sharpe 显著优于线性, 对交易成本/约束/再平衡频率稳健, 衰退期收益最大. [摘要]
10. Chen, Pelger, Zhu (Management Science 2024, arXiv 1904.00745) Deep Learning in Asset Pricing — 无套利 GMM 目标 + 对抗测试资产 + **LSTM 从 178 条宏观序列提 4 个隐状态**; CRSP 1967–2016 (测试 1992–2016) OOS SDF Sharpe 2.6 (线性 1.7 / 预测式 DL 1.5 / FF5 0.8), 解释 8% 个股方差、23% 期望收益; 宏观状态必须用完整动态 (只用最后一期差分反而更差); SDF 函数形式稳定, 暴露随特征/宏观时变. [正文 p.3–4 + 摘要] — "条件 beta = 择时"的正统路线. 同类: Gu-Kelly-Xiu (JoE 2021) 自编码器条件 beta, Kelly-Pruitt-Su (JFE 2019) IPCA.
11. Engel 等 (ICAIF 2025, arXiv 2511.17462) — CAE 扩到 K=50 潜在因子 + 按预测不确定性 (Chronos 零样本 / XGB 分位 / 自助) 选最可预测因子做切线组合; 美股最大 2000 只, OOS 2000–2024 月频; Sharpe/Sortino/Omega 显著提升, MDD<10%. [正文前半]

## C. 机制 (regime) 路线
12. Shu & Mulvey (arXiv 2410.14841, 2024) — 7 个美股长仓因子指数 (市场+价值/规模/动量/质量/低波/成长), 对每个因子的主动收益跑两状态稀疏跳跃模型 (特征: 8/21/63 日 EWMA 收益、RSI、%K、MACD、下行偏差、beta + 市场收益/VIX/2Y/10Y-2Y), 在线推断 + 1 日延迟; 单因子多空 Sharpe 0.16–0.39 (5bp); BL 长仓配置 vs 等权 IR 0.40–0.49 (TE 1–4%), 测试 2007–2024; **市场环境特征权重≈0**. [正文全读]
13. Shu, Yu, Mulvey (arXiv 2402.05272, 2024) — JM 0/1 指数择时, 美/德/日 1990–2023, 10bp + 1 日延迟: S&P Sharpe 0.68 vs B&H 0.48, 波动/MDD 显著下降. [摘要+结果表]
14. Boukardagha (arXiv 2603.04441, 2026) — Wasserstein HMM (预测式定阶 + 模板身份追踪) 日频 5 资产 MVO, Sharpe 2.18 vs 等权 1.59 vs SPX 1.18, MDD −5.4%; 机制身份稳定性决定换手. [正文全读] 跨资产小样本, 数字偏高.
15. Verma 等 (arXiv 2605.27848) — 3 态 HMM + 表格 RL, SPY/TLT/GLD, OOS Sharpe 0.83 vs 0.65, 零成本. [正文全读] 质量低.
16. Xiong (arXiv 2605.20636, 2026) — 成长(G) vs 防御(D) ETF 篮子连续平滑分数 (利率缓和、SPY 回撤、VIX 压力缓和、成长拥挤惩罚, softplus 交互 + tanh 权重 + EWMA), 2017–2026 10bp: Sharpe 1.01 vs 50/50 0.91 vs SPY 0.85, 不及 100% G 的 CAGR; WF 扩展窗 OOS Sharpe 0.96; 2022 后 CAGR 15.3% ≈ 100%G 15.45% 但 MDD −19.9% vs −33.9%. [正文全读] G−D 本身 FF5+MOM α t=0.81 → 是风格暴露不是 alpha.
17. Pan 等 (KDD 2026, arXiv 2606.00143) ReCAP — 机制检测切分 + 策略向量库 + regime-gate 连续学习 (RL), 5 个数据集优于基线. [摘要] 工程思路.
18. MDPI JRFM 2020 Regime-Switching Factor Investing with HMM — 未能获取全文 (403).

## D. 端到端策略型 NN (直接输出权重)
19. Pollok & Robik (arXiv 2607.00475, 2026) — 16 个最流动 CME 期货, transformer/LSTM 直接映射状态→权重, 可微 Sharpe 目标, 走前验证 OOS 2011–2024: 跨资产 transformer Sharpe 0.55 vs 1/N 0.52 (自助法击败 1/N 概率仅 0.59), 股指 LSTM 0.87 vs 0.78 但 α 主要是 beta 暴露; 2bp 成本下 LSTM 0.50→0.33, transformer 0.55→0.54; **只有 seed 平均可靠有效, MoE/更多特征/集成均无效**; "AI 只在简单规则弱的地方赢". [正文全读]
20. Lim, Zohren, Roberts (2019) Deep Momentum Networks — 88 期货 Sharpe 优化 LSTM, 毛收益 >2× 传统 TSMOM, 2–3bp 成本下仍优. [摘要]

## E. 中文研报 (本地文献池)
21. 华泰 2024-02 双因子定价模型的应用: 择时与配置 — 全球 83 个指标 PCA 得市场因子/风格因子, 42/100/200 月周期 + 动量预测方向, 双因子 sign(β1 r1+β2 r2) 择时; 美股指数 (道指/标普/纳指) 未来 1–12 月择时胜率 0.70–0.73、赔率 0.85–2.0; 周期对市场因子 12 月方向胜率 83%, 风格因子周期性弱 (43–47%). [正文 p.19–26 已读] 信号处理路线, 低换手.
22. 东方证券 2024-11 ABCM — 风险 (beta) 头: RankIC<3%, ICIR<0.2, 胜率<60%, 自相关>70%, 互相关<20%; 滚动 R² 高于 Barra (沪深300/中证500/中证全指 47%/34%/21%); 用作组合优化风险模型: 中证500 增强 IR 2.79→3.30, 中证1000 3.83→4.25. **未做 beta 择时**. [正文 p.1 已读]
23. 其他 A 股: 华泰 2019 人工智能25 (弱有效性检验→择时战场选择), 华泰 2022 DQN 择时, 西学东渐 PPP 外生变量因子择时 (ICIR 0.81→1.04), 因子择时三个标尺 (动量/离散度/拥挤度), 西南 2025 宏微同频成长价值轮动. [摘要]
