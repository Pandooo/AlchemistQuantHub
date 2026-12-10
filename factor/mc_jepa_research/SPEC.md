# SPEC — mc_jepa_research

> **用途**: 人与助理在动代码之前对齐逻辑的合约文件。
>
> **BaseFactor 注册字段 (必填)**:
> - **factor_code**: `MC_JEPA_RET20D`
> - **factor_name**: `MC-JEPA 市场条件联合嵌入 20 日收益打分`
> - **author**: `panyue`
> - **version**: `0.1.1`
> - **category**: `other`
> - **market**: `CN_STOCK`
> - **frequency**: `D`
> - **description**: `基于 1 分钟 OHLCV 的市场条件联合嵌入自监督编码器与冻结岭回归探针，预测沪深300 成分股未来 20 日收益排序`
>
> **SPEC 独有字段**:
> - **来源类型**: `research_replication`
> - **来源报告**: `MC-JEPA (Wang et al., HKU 2026)`
> - **文献ID**: `2611.13572`
> - **因子族**: `deep_self_supervised_factor`
> - **风格预分类**: `深度学习高频量价 / 自监督表征 / 截面排序`
> - **架构路径**: `single_stage`
> - **架构依据**: `全市场 1 分钟 OHLCV (960 根 × 5 通道) → 离线自监督预训练单股 Patch Transformer 编码器 (训练期引入同截面他股留一法未来目标均值与单因子载荷头作为特权监督) → 冻结编码器提取每日 15:00 的 [CLS] 表征 → 离线拟合岭回归探针 → 每日截面打分; 中间嵌入仅服务本模型不构成独立 matrix_derived 资产, 故单阶段`

## 1 来源

- **报告标题**: Market-Conditioned JEPA: Learning from Unpredictable Market Shocks
- **中文名**: MC-JEPA (市场条件联合嵌入预测架构)
- **文献ID**: 2611.13572 (arXiv, 已入文献研究池 `.data/literature/docs/arxiv/2611.13572.{pdf,md}`)
- **作者/机构**: Yuqi Wang, Fengyuan Liu, Mukai Li, Haochen Luo, Lei Li, Qi Liu (The University of Hong Kong / Grace Investment Machine), 2026-11-10
- **地址**: https://arxiv.org/abs/2611.13572 ; 官方代码 https://github.com/OpenFinMind/MC-JEPA (Apache-2.0 许可; 本项目只在线核查源码逻辑, 零外部仓库运行依赖)
- **复现起止时间**: 2015-01-01 ~ 2025-12-31 (原文区间: 预训练 2015-01 ~ 2022-06, 探针拟合 2019-01 ~ 2022-06, 验证选参 2022-07 ~ 2022-12, 样本外测试 2023-01 ~ 2025-12 📖 p6 §4.1)
- **依赖报告**:
  | doc_id | 标题 | 依赖内容 | 影响章节 | 已读状态 |
  |---|---|---|---|---|
  | — (方法出处) | Sharpe (1964) Capital Asset Prices: A Theory of Market Equilibrium under Conditions of Risk | 单指数潜因子结构 $u_{i,h}=\alpha_i+B_i f_h+\varepsilon_{i,h}$ 的理论形式 | SPEC.2 / SPEC.4 | 经典理论, 无独立参数影响 |
  | — (方法出处) | Assran et al. (2023) Self-Supervised Learning from Images with a Joint-Embedding Predictive Architecture (I-JEPA, arXiv:2301.08243) | EMA 目标编码器 + 潜空间预测范式 | SPEC.3 / SPEC.4 | 以官方代码 `modeling_qtsmfjepa.py` 为准, 无独立参数影响 |
  | — (方法出处) | Nie et al. (2023) A Time Series is Worth 64 Words (PatchTST) | 非重叠 Patch 线性嵌入 + 双向 Transformer 骨干 | SPEC.3 / SPEC.4 | 以官方代码 `QTSMFJepaStockEncoder` 为准, 无独立参数影响 |
  | — (方法出处) | Duan et al. (2022) FactorVAE (AAAI 2022) | 训练期利用未来截面信息作为特权信息 (privileged information) 的设计思想 | SPEC.2 | 概念对照, 无直接参数影响 |
  | — (基线出处) | Yang et al. (2020) Qlib Alpha158 | 对照基线 Alpha158 及年化 238 交易日回测指标口径 | SPEC.7 / SPEC.8 | 已有项目内定义, 仅作基线参考 |
- **关键章节摘录**:
  - 第4页 (§3.1–3.3): 上下文窗口 $L=960$ 根 1 分钟 OHLCV（4 个交易日），划分为 96 个长度 $p=10$ 的非重叠 patch；逐股逐特征按上下文窗口均值/标准差标准化，未来目标块沿用上下文统计量；12 层双向 Transformer ($D=256$, 8 头, MLP 1024, 9.52M 参数) 读出 `[CLS]` 状态 $z_i$；目标编码器以 EMA 更新 ($\tau: 0.996 \to 1.0$)；目标块为 $H=\{1,60,240\}$ 根起始的 $\Delta=30$ 根未来 bar；留一法市场条件 $c_{-i,h}=\frac{1}{|M_t|-1}\sum_{j\in M_t\setminus\{i\}} u_{j,h}$；单因子结构化预测器 $\hat{u}^0_{i,h}=a_\phi(z_i,h)$ 与 $\hat{u}^c_{i,h}=a_\phi(z_i,h)+B_\psi(z_i,h)g(\tilde{c}_{-i,h})$ ($K=1$)；总损失 $(1-\lambda)\ell_h(\hat{u}^0,u)+\lambda\ell_h(\hat{u}^c,u)$，$\lambda=0.75$。
  - 第6页 (§4.1–4.2, Table 1 & Table 2): 全 A 1 分钟线 2015–2025；2023–2025 测试期 3 种子均值 RankIC: `Ret 120m=0.0694±0.0009`, `Ret 1d=0.0746±0.0003`, `Ret 5d=0.1074±0.0004`, `Ret 20d=0.1389±0.0015`, `Beta 20d=0.374±0.003`, `Vol 120m=0.517±0.007`, `Volume 120m=0.594±0.006`, `Volume 1d=0.454±0.005`, `Open vol share=0.397±0.001`；单股 JEPA 对应为 `0.0677 / 0.0712 / 0.1038 / 0.1337 / 0.359 / 0.444 / 0.573 / 0.440 / 0.391`。Table 2 沪深300 回测（每日新买预测 20 日收益最高 7–8 只股、持有 20 日、20 层滚动重叠、买 5bp/卖 15bp）: `AER=13.5%±1.1%`, `Sharpe=1.19±0.08`, `IR=1.32±0.09`, `MDD=11.7%±0.1%`。
  - 第8页 (§4.3, Table 3): 消融证明 Panel JEPA ($\lambda=0$) 与错位日期安慰剂均弱于对齐市场条件；非因子化预测器 (Unfactored) 9 项全输；$K=1$ 在收益预测上最优，增大 $K$ 利于 Beta/波动但损害日频收益。
  - 第9页 (§4.4–4.5, Figure 2): 载荷投影乘以窗口收盘价变异系数 $\hat{\beta}_i \times \text{CV}_i$ 无需任何标签即可对未来 20 日 Beta 达到 RankIC `0.368`（仅 $\text{CV}_i$ 为 `0.287`，有监督岭回归为 `0.374`）；合成单因子面板中，暴露 $B_i$ 恢复 $R^2$ 从 `0.51–0.68` 升至 `0.69–0.80`，个股特质项 $a_i$ 从 `0.62–0.78` 升至 `0.79–0.85`。
  - 第14页 (Appendix B/C/D, Table 4 & Table 5): 合成面板规格（1024 资产 × 4000 步、2 层 MLP、32 日 × 64 股/步）；真实训练超参（2×H800, 128 决策时点/步, $|M_t|=32$, $|S_t|=8$, AdamW $lr=3\times 10^{-4}$, $\beta=(0.9,0.95)$, $wd=0.05$, warmup 1000 步, cosine 衰减至 0, 总计 20,000 步, `bfloat16`）；全部 9+ 个下游目标精确公式与回测指标定义。
  - 第18页 (Appendix E/F, Table 12–14): 实际市场条件在验证集潜空间仅去除约 `4.5±0.9%` 的无条件误差；相对单股 JEPA 的 Newey–West 配对检验在 `Ret 1d` ($t=2.3$)、`Ret 20d` ($t=2.2$)、`Beta 20d` ($t=6.9$) 及全部风险/流动性目标 ($t=10.7\sim 49.4$) 显著，分钟收益无显著增益。
- **暂停推进**: 是
- **暂停原因**: 用户 2026-12-07 审阅论文实证底牌与本地 r0 验证后裁定暂停：原文 20 日（月度）收益 RankIC (0.1389) 未超过零训练 Kronos 基线 (0.1409–0.1418)，市场条件在真实潜空间仅消除 4.5% 无条件误差、对收益端增益微弱，且 4 日 1 分钟局部自归一化窗口与月度选股周期错配、扩展算力开销巨大，云端全量预训练 ROI 倒挂；保留代码与 r0 验证作为日内流动性/拆单执行方向储备。
- **是否废弃**: 否
- **废弃原因**: —

## 2 经济逻辑

- **市场低效来源**: 股票短中期价格波动的很大一部分来自市场层面的不可预测公共冲击（系统性因子 $f_h$），传统单股自监督模型（如时间序列基础模型或单股 JEPA）在仅见个股自身历史时，被迫把 $B_i(f_h - \mathbb{E}[f_h])$ 当作不可约噪声。这造成双重低效：① 编码器只需拟合条件均值 $\alpha_i + B_i m$，缺乏识别个股对市场冲击敏感度（暴露 $B_i$）的梯度监督；② 个股特质信号 $\alpha_i$ 淹没在剧烈市场噪声中难以分离。MC-JEPA 在训练期利用同截面其他股票的未来嵌入构造留一法市场条件，经单因子暴露结构 $a_\phi(z_i,h)+B_\psi(z_i,h)g(\tilde{c}_{-i,h})$ 注入预测器，将“不可预测的市场噪声”转化为“学习市场暴露与提纯个股特质信号”的强监督。
- **为何持续**: ① 日内 1 分钟量价路径蕴含微观流动性冲击、资金承接、开盘/尾盘节律与个股共动结构，非手工线性因子所能完整刻画；② 自监督表征同时编码收益、暴露、波动与流动性，且推理期完全单股独立（不依赖实时截面同步），泛化稳定性显著优于在低信噪比单日标签上直接端到端过拟合的有监督深网；③ A 股散户占比高、涨跌停与 T+1 制度放大了短期共动与微观反应偏差，高频量价去噪后的特质动量/反转信号持续有效。
- **失效条件**: ① **风格剧烈切换与静态编码器老化** — 原文预训练截止 2022-06 且推理期权重完全冻结，若市场微观结构发生永久性迁移（如量化高频占比剧变、涨跌停制度变化），冻结表征可能失效；② **单因子假设局限** — $K=1$ 仅显式剥离全市场等权单因子，行业/大小盘等二级公共冲击仍隐含在残差中；③ **换手成本侵蚀** — 4 日分钟窗口对短期微结构敏感，若在 A 股单边千 1.5 费率下高频调仓会被手续费吞噬；④ **实证去噪幅度有限** — 论文附录 E 证实 $K=1$ 在真实潜空间仅去除 4.5% 无条件误差，收益端相对单股 JEPA 的提升幅度温和（约 +0.3~0.5 个百分点 RankIC），需通过多周期/多种子实证严检其相对 PRISM-VQ 现有基线的真实增量与低相关性。

## 3 参数词汇表

| 参数 | 含义 | 单位 | 当前值 | 约束 | 来源 |
|---|---|---:|---:|---|---|
| `universe_pretrain` | 自监督预训练股票池 | — | 全 A 当时可交易股票 | 窗内满足 `span_ratio` | 📖 p6 §4.1 + 代码 `panel_dataset.py` |
| `universe_backtest` | 组合回测股票池 | — | 每日当期沪深300 成分 | PIT 当期成分 | 📖 p7 Table 2 |
| `bar_freq` | 输入 K 线频率 | 分钟 | `1` (240 根/日) | 1 分钟 OHLCV | 📖 p6 §4.1 |
| `in_features` | 每根 bar 特征通道数 $F$ | 个 | `5` (`open, high, low, close, volume`) | 不复权原始 1m OHLCV | 📖 代码 `feature_constants.py` |
| `lookback` | 上下文回看长度 $L$ | 根 (1m) | `960` (4 个交易日) | 需为 `patch_len` 整数倍 | 📖 p6 §4.1 + 代码 `qtsmfjepa-panel-ohlcv-10m.yaml` |
| `patch_len` | Patch 长度 $p$ | 根 (1m) | `10` | `max_patches = 96` | 📖 p15 Table 4 |
| `input_clip` | 标准化后输入截断阈值 | $\sigma$ | `10.0` | `[-10, 10]` | 📖 代码 `configuration_qtsmfjepa.py:146` |
| `times_of_day` | 预训练每日决策时点集合 | HHMMSS | 每 10 分钟共 24 个 (`09:40..11:30, 13:10..15:00`) | 验证期 8 个整半点 | 📖 代码 `qtsmfjepa-panel-ohlcv-10m.yaml:13-16,38` |
| `span_ratio` | 窗口内允许的时间跨度倍率 | 倍 | `1.0` (窗口内无缺失 bar) | $\ge 1.0$ | 📖 代码 `qtsmfjepa-panel-ohlcv-10m.yaml:21` |
| `hidden_size` | 编码器隐藏维 $D$ | — | `256` | — | 📖 p15 Table 4 |
| `num_hidden_layers` | Transformer 编码层数 | 层 | `12` | Pre-LN 双向, 9.52M 参数 | 📖 p15 Table 4 |
| `num_attention_heads` | 注意力头数 | 头 | `8` | `D % heads == 0` | 📖 p15 Table 4 |
| `intermediate_size` | 前馈层宽度 | — | `1024` | `4 × D`, GELU | 📖 p15 Table 4 + 代码 |
| `dropout` | 编码器/注意力丢弃率 | — | `0.0` | 无 dropout | 📖 代码 `qtsmfjepa-panel-ohlcv-10m.yaml:70-71` |
| `layer_norm_eps` | LayerNorm 数值稳定项 | — | `1e-6` | — | 📖 代码 `qtsmfjepa-panel-ohlcv-10m.yaml:72` |
| `readout` | 表征读出方式 | — | `cls` | `[CLS]` token 末层归一化 | 📖 p4 §3.1 + 代码 |
| `horizons` | 目标块起始偏移 $H$ | 根 (1m) | `[1, 60, 240]` | 覆盖半小时至次日 | 📖 p15 Table 4 |
| `target_block_len` | 目标块长度 $\Delta$ | 根 (1m) | `30` (3 个 patch) | 需为 `patch_len` 整数倍 | 📖 p15 Table 4 |
| `predictor_layers` | 预测器残差 MLP 块数 ($a_\phi, B_\psi$) | 层 | `2` | — | 📖 p15 Table 4 |
| `target_mode` | 目标模式 | — | `single` | 单头预测 $u_{i,h}$ | 📖 代码 `modeling_qtsmfjepa.py:12` |
| `market_condition` | 市场条件构造方式 | — | `loo_mean` | 留一法他股目标均值 | 📖 p5 式(5) + 代码 |
| `condition_predictor` | 市场条件注入结构 | — | `factor` | $a_\phi(z_i,h)+B_\psi(z_i,h)g(\tilde{c}_{-i,h})$ | 📖 p5 式(6) + 代码 `modeling_qtsmfjepa.py:17` |
| `condition_dim` | 市场隐因子个数 $K$ | 个 | `1` | 单指数模型 | 📖 p6 §3.3 + p15 Table 4 |
| `condition_weight` | 条件预测损失权重 $\lambda$ | — | `0.75` | $\lambda \in [0, 1]$ | 📖 p15 Table 5 |
| `decision_times_per_step` | 每优化步采样决策时点数 $B$ | 个 | `128` | — | 📖 p15 Table 5 |
| `condition_pool_size` | 每决策时点条件池股数 $\|M_t\|$ | 只 | `32` | 全池入目标编码 | 📖 p15 Table 5 |
| `scored_assets_per_panel` | 每决策时点计分股数 $\|S_t\|$ | 只 | `8` (`context_symbols=8`) | 每步 1,024 计分窗口 | 📖 p15 Table 5 |
| `learning_rate` | AdamW 峰值学习率 | — | `3e-4` | $\beta=(0.9,0.95)$, $wd=0.05$ | 📖 p15 Table 5 |
| `warmup_steps` / `total_steps` | 线性预热步数 / 总训练步数 | 步 | `1000` / `20000` | cosine 衰减至 0 | 📖 p15 Table 5 |
| `grad_clip` | 梯度范数裁剪上限 | — | `1.0` | — | 📖 p15 Table 5 |
| `ema_momentum` | 目标编码器 EMA 动量 $\tau$ | — | `0.996 → 1.0` (线性退火) | 仅作用于目标编码器 | 📖 p15 Table 5 |
| `loss_stats_momentum` | 目标统计量滑动平均动量 | — | `0.99` | 计算 $\mu_h, s_h$ | 📖 代码 `qtsmfjepa-panel-ohlcv-10m.yaml:83` |
| `pretrain_period` | 自监督预训练区间 | 日期 | `2015-01-01 ~ 2022-06-30` | 严格早于验证/测试 | 📖 p6 §4.1 |
| `probe_train_period` | 岭回归探针拟合区间 | 日期 | `2019-01-01 ~ 2022-06-30` | 仅拟合线性权重 | 📖 p6 §4.1 + 代码 `eval_jepa_probe.py:50` |
| `probe_val_period` | 岭回归选参/模型验证区间 | 日期 | `2022-07-01 ~ 2022-12-31` | 选 $\alpha$ 与超参 | 📖 p6 §4.1 |
| `test_period` | 样本外测试区间 | 日期 | `2023-01-01 ~ 2025-12-31` | 严格留出 | 📖 p6 §4.1 |
| `ridge_alphas` | 岭回归正则系数网格 (乘 $n$) | — | `10^[-6, -5, ..., 4]` (11 档) | 验证期按日均 RankIC 选优 | 📖 代码 `eval_jepa_probe.py:778` |
| `seeds` | 随机种子集合 | — | 原文 `3` 种子; 平台正式训练固定 `0,1,2,3,4` (5 种子) | 严守平台 0–4 五种子铁律 | 📖 p6 §4.1 (3 种子); 平台规则 [假设] |

## 4 因子定义

### 4.1 数学公式

**(一) 上下文窗口预处理（无前视泄漏）**

对决策时刻 $t$ 与合格股票 $i \in U_t$，取截至 $t$（含 $t$）的最近 $L=960$ 根 1 分钟 OHLCV 作为上下文 $x_i \in \mathbb{R}^{960 \times 5}$，取 $t$ 之后连续 $L_{\text{ahead}} = \max(H) + \Delta - 1 = 269$ 根作为未来段 $y_i \in \mathbb{R}^{269 \times 5}$。对每股每特征通道 $f \in \{1,\dots,5\}$ 仅用上下文窗口计算统计量：

$$\mu_{i,f} = \frac{1}{L}\sum_{\tau=1}^{L} x_{i,\tau,f}, \quad \sigma_{i,f} = \sqrt{\frac{1}{L}\sum_{\tau=1}^{L}(x_{i,\tau,f}-\mu_{i,f})^2} + 10^{-5}$$

$$\tilde{x}_{i,\tau,f} = \operatorname{clip}\!\left(\frac{x_{i,\tau,f}-\mu_{i,f}}{\sigma_{i,f}}, -10, 10\right), \quad \tilde{y}_{i,\tau,f} = \operatorname{clip}\!\left(\frac{y_{i,\tau,f}-\mu_{i,f}}{\sigma_{i,f}}, -10, 10\right)$$

**(二) 单股 Patch Transformer 编码器与 EMA 目标编码器**

将 $\tilde{x}_i$ 按非重叠长度 $p=10$ 切分为 $96$ 个 patch，展平为 $96 \times 50$，经线性层投射至 $D=256$ 维，前缀拼接可学习 `[CLS]` token 并加可学习位置编码，经 12 层 Pre-LN 双向 Transformer（8 头注意力 + 1024 维 GELU 前馈残差块）和末层 LayerNorm，取 `[CLS]` 位置得个股表征：

$$z_i = f_\theta(\tilde{x}_i) \in \mathbb{R}^{D}$$

目标编码器 $f_{\bar\theta}$ 结构完全相同、参数不反传，每步优化后按 $\bar\theta \leftarrow \tau \bar\theta + (1-\tau)\theta$ 更新（$\tau$ 从 $0.996$ 线性增至 $1.0$）。对每个预测起点 $h \in \{1, 60, 240\}$，取目标块 $\tilde{y}_{i,h} = \tilde{y}_i[h-1 : h-1+\Delta] \in \mathbb{R}^{30 \times 5}$（3 个 patch），经目标编码器得：

$$u_{i,h} = \operatorname{sg}\!\left(f_{\bar\theta}(\tilde{y}_{i,h})\right) \in \mathbb{R}^{D}$$

**(三) 留一法市场条件与单因子结构化预测器**

对每个计分股 $i \in S_t \subseteq M_t$，由同截面条件池中其余股票的未来目标嵌入均值构造留一法市场条件，并用全池均值的滑动一/二阶矩（动量 $0.99$）按总方差尺度标准化：

$$c_{-i,h} = \frac{1}{|M_t|-1}\sum_{j \in M_t \setminus \{i\}} u_{j,h}, \quad \tilde{c}_{-i,h} = \frac{c_{-i,h} - \mu^c_h}{s^c_h}, \quad (s^c_h)^2 = \frac{1}{D}\operatorname{tr}(\Sigma^c_h)$$

构造无条件预测与市场条件预测（$K=1$ 单因子形式）：

$$\hat{u}^0_{i,h} = a_\phi(z_i, e_h), \quad \hat{u}^c_{i,h} = a_\phi(z_i, e_h) + B_\psi(z_i, e_h)\, g(\tilde{c}_{-i,h})$$

其中 $e_h \in \mathbb{R}^D$ 为周期嵌入；$a_\phi$ 为 2 层残差 MLP 预测器；$g(\tilde{c}_{-i,h}) = W_g \tilde{c}_{-i,h} \in \mathbb{R}^K$ 为无偏置线性映射；$B_\psi(z_i, e_h) \in \mathbb{R}^{D \times K}$ 为 2 层残差 MLP 后接线性层输出的个股因子载荷。

**(四) 归一化均方误差预训练目标**

对目标嵌入 $u_{i,h}$ 用滑动均值 $\mu_h$ 和总尺度 $s_h = \sqrt{\operatorname{tr}(\Sigma_h)/D}$ 标准化，计算无条件与条件损失的凸组合：

$$\ell_h(\hat{u}, u) = \frac{1}{D}\left\|\hat{u} - \frac{u - \mu_h}{s_h}\right\|_2^2, \quad \mathcal{L} = \frac{1}{|H|}\sum_{h \in H}\mathbb{E}_{t, i \in S_t}\!\left[(1-\lambda)\,\ell_h(\hat{u}^0_{i,h}, u_{i,h}) + \lambda\,\ell_h(\hat{u}^c_{i,h}, u_{i,h})\right]$$

**(五) 冻结编码器推理、岭回归探针与无标签 Beta 读出**

预训练完成后丢弃目标编码器与预测器，仅保留单股编码器 $f_\theta$（推理期无需其他股票、无需市场指数、无需未来数据）。在每个交易日 $t$ 的 15:00 收盘后提取 $z_{i,t} = f_\theta(\tilde{x}_{i,t}) \in \mathbb{R}^{256}$：
- **收益打分因子（20 日主因子与 5 日次因子）**：在 `2019-01 ~ 2022-06` 上对 $z_{i,t}$ 按训练集均值/标准差标准化并截断至 `[-10, 10]`；标签由 `ricequant_cn_eq_stock_quote_1d_close_adj` 计算 $r_{i,t}^{(H)} = P^{\text{adj}}_{i,t+1+H}/P^{\text{adj}}_{i,t+1} - 1$ 按每日截面 z-score 标准化并截断至 `[-5, 5]`；沿 $\alpha \in 10^{[-6..4]}$ 求解闭式中心化岭回归，按 `2022-07 ~ 2022-12` 日均 RankIC 选最优 $\alpha^\star$，在 `2023-01 ~ 2025-12` 输出线性打分 $\hat{y}_{i,t} = w^{\star\top} \tilde{z}_{i,t} + b^\star$。
- **无标签市场暴露验证读出（辅助诊断，不作主交易因子）**：取 $h=240$ 的载荷向量 $b_{i,t} = b_\psi(z_{i,t}, e_{240}) \in \mathbb{R}^{256}$，投影到当日截面平均载荷 $\bar{b}_t$ 得 $\hat{\beta}_{i,t} = \langle b_{i,t}, \bar{b}_t\rangle / \|\bar{b}_t\|^2$，再乘回被标准化抹去的上下文收盘价变异系数 $\text{CV}_{i,t} = \operatorname{std}(\text{close}_{i,t-959:t}) / \operatorname{mean}(\text{close}_{i,t-959:t})$，得到 $\hat{\beta}^{\text{rescaled}}_{i,t} = \hat{\beta}_{i,t} \cdot \text{CV}_{i,t}$。

### 4.2 伪代码与执行链路

```text
# 阶段 0: 数据构建 (离线一次性构建按时间主序/按股主序 1m 内存映射包, 不进入逐 bar calc)
#   输入: 2015-2025 全 A 1 分钟 OHLCV + 日频后复权收盘价(算标签) + 沪深300 成分表

# 阶段 1: 自监督预训练 (云端 GPU 运行; 本机做合成面板验证 + 真实 1m 小步冒烟)
for step in 1..20000:
    sample B=128 decision times t (before 2022-07-01, 24 intraday slots/day)
    for each t: sample |M_t|=32 eligible stocks (span_ratio=1.0), subset |S_t|=8 scored stocks
    normalize context (L=960) & future (269) using context mean/std only, clip [-10, 10]
    z_scored = online_encoder(context[S_t])                      # [S, 256]
    with no_grad:
        u_all = target_encoder(future_blocks[M_t])               # [B, 32, 3, 256]
        c_loo = standardize_loo_mean(u_all, S_t)                 # [S, 3, 256]
    u_hat_0 = base_predictor(z_scored, h)
    u_hat_c = u_hat_0 + loading_head(z_scored, h) @ (W_g @ c_loo)
    loss = (1 - 0.75) * norm_mse(u_hat_0, u_scored) + 0.75 * norm_mse(u_hat_c, u_scored)
    step AdamW(lr_cosine, wd=0.05, grad_clip=1.0)
    update target_encoder via EMA(tau: 0.996 -> 1.0)
    atomic_save checkpoint & diagnostics (erank, std, cond_explained)

# 阶段 2: 冻结表征提取与岭回归探针 (离线)
freeze online_encoder (eval mode)
extract daily 15:00 CLS embedding z[date, stock, 256] for 2019-01..2025-12
fit centered ridge path on 2019-01..2022-06 (embargo tail H days)
pick best alpha on 2022-07..2022-12 by mean daily RankIC
export oos scores (date × symbol) to rounds/r{N}/preds/

# 阶段 3: BaseFactor.calc (AQH 标准消费入口, 禁止逐 bar 隐式训练)
read frozen oos prediction parquet for requested date range, align to universe
```

### 4.3 时间对齐声明

- **T 日 15:00 信号生成**：仅使用截至 T 日 15:00 收盘（含）的最近 960 根 1 分钟 OHLCV（约 T-3 ~ T 日），严禁使用 T 日 15:00 之后任何 bar。
- **日频收益标签对齐**：T 日信号对应 `Ret 20d` $= P^{\text{adj}}_{T+21}/P^{\text{adj}}_{T+1}-1$、`Ret 5d` $= P^{\text{adj}}_{T+6}/P^{\text{adj}}_{T+1}-1$，即 **T0 收盘出信号、T+1 收盘成交、T+1+H 收盘平仓**，与平台 P13 铁律完全一致。
- **预训练/验证隔离带 (Embargo)**：预训练截止日与验证起始日之间保留至少 `269` 根 1 分钟 bar（≥ 2 个交易日）的隔离带（官方代码 `train < 20220701`, `val >= 20220711`）；探针训练段 `2019-01 ~ 2022-06` 末尾剔除最后 $H+1$ 个交易日，防止标签跨入验证期。

### 4.4 口径歧义消融（源码 > 图 > 文）

| 歧义项 | 备选方案 | 选定方案 | 影响评估 | 来源 |
|---|---|---|---|---|
| 官方默认 YAML vs 论文正式配置 | A 默认 YAML `qtsmfjepa-panel-ohlcv-10m.yaml` (`target_mode=factorized, market_condition=none, train_batch_size=8`); B 论文正式 MC-JEPA (`target_mode=single, use_peer_context=false, market_condition=loo_mean, condition_predictor=factor, condition_dim=1, condition_weight=0.75, max_symbols=32, context_symbols=8, train_batch_size=128`) | **B**（代码 docstring `modeling_qtsmfjepa.py:12-20` 与论文 Table 4/5 一致；YAML 仅是旧版残差探索配置） | 决定模型核心结构，不可错用 YAML 默认值 | 📖 代码 `modeling_qtsmfjepa.py:12-20` + p15 Table 4/5 |
| `factor_stop_base` 与 `factor_loadings` | A `factor_stop_base=false, factor_loadings="mlp"` (代码默认); B `factor_stop_base=true` 或 `"linear"` | **A**（源码默认，与论文式(6)及 Table 4 "Predictor MLP blocks $(a_\phi, m_\psi)=2$" 一致） | 影响底座 $a_\phi$ 是否受条件损失梯度更新 | 📖 代码 `configuration_qtsmfjepa.py:81-87` + p15 Table 4 |
| 1 分钟 OHLCV 复权口径 | A 不复权原始 1m OHLCV（窗口内自身标准化，除权跳空在 4 日窗内极稀少）; B 逐 bar 乘复权因子 | **A**（与官方源码 `eval_jepa_probe.py:11` "unadjusted prices" 与 `cn_cs_quote_1m` 原始口径一致；日频收益标签用后复权收盘价） | 对齐原文输入分布；若窗口跨除权日需在审计时检查异常 | 📖 代码 `eval_jepa_probe.py:11,151` + p16 D.3 |
| 收益标签停牌处理 | A 原文：跨停牌跳过市场交易日的样本标签置 NaN (`_ahead`)；B 停牌前向填充 | **A**（严格按源码 `eval_jepa_probe.py:205-210`） | 避免停牌股虚构 0 收益污染截面排序 | 📖 代码 `eval_jepa_probe.py:205-210` |
| 训练随机种子数 | A 原文 3 种子; B 平台铁律固定 `0,1,2,3,4` 五种子 | **正式云端训练用 B (0–4 五种子)**；本机冒烟用固定种子 `0` | 遵守平台 `dl-training-and-stage2-rules` 铁律 | 📖 p6 §4.1 vs 平台铁律 `[假设]` |
| 组合回测口径 | A 原文 20 层重叠滚动持仓、每日买前 7–8 股、买 5bp/卖 15bp；B 平台 P13 标准月度/周度十分组、单边千 1.5 | **B 为平台正式结论口径，A 仅作原文对账口径** | 两者换手与费率不同，不可混比 | 📖 p16 D.3 vs P13 |
| 本地 1 分钟数据存储形态 | A 把 76GB 1m 全量写进单表宽 matrix（内存不可行）；B 建合规 1m 内存映射预处理包（由 `cn_cs_quote_1m` 按年流式生成，校验逆变换哈希） | **B**（与现有 `matrix/derived/rnn_multifreq_ms_1d.py` 流式消费策略一致，仅作为离线预训练数据层，不违规在 factor.py 读 raw） | 兼顾 24GB 本机与云端大内存 IO 效率 | `[假设]` + 历史经验 `pt_cache_hash_equivalence_audit` |

### 4.5 代码方向声明

| 场景 | SPEC 方向 | pandas/numpy 默认 | 代码声明 |
|---|---|---|---|
| 打分方向（20 日主因子 / 5 日次因子） | 分数高 = 预期未来收益高，做多高分组 | — | `direction="high"` |
| 截面 RankIC | 预测值越大秩越高，与实际收益秩正相关 | 升序 (`rank`) | `scipy.stats.spearmanr` / `rank(pct=True)` |
| 日频收益标签时序 | T 日 15:00 打分 → T+1 收盘买入 → T+1+H 收盘卖出 | 当期 | `close_adj.shift(-(H + 1)) / close_adj.shift(-1) - 1` |
| 特征时间顺序 | 窗口内从旧到新排列，最后一根为 T 日 15:00 | — | `context[:, -1, :]` 为决策时刻 $t$ 的 bar |
| 无标签 Beta 暴露 | 载荷在截面均值载荷方向投影 × 窗口价格变异系数，值大 = Beta 高 | — | `(b @ b_bar) / (b_bar @ b_bar) * cv_close` |

## 5 数据合约

### 5.1 Dependency 声明

> 本因子为离线预训练深度表征模型。日频标签、复权、成分、基准与回测过滤全部经 `MatrixAdapter` 读取下表 matrix；1 分钟 OHLCV 原始数据体量达 76 GB（`.data/raw/ricequant/cn_cs_quote_1m/` 覆盖 2005–2026），在 `.data/matrix/` 中尚无逐分钟原始 bar matrix，标注为 `[缺]`（离线预训练阶段通过专用流式内存映射构建脚本转换落 cache/pack，研究轮次 `factor.py` 仅读取本轮离线推理打分文件，绝不在 `BaseFactor.calc` 中直读 raw）。

| field | matrix_name | window | 频率 | PIT 口径 | 缺失处理 | 特殊选项 | 来源 |
|---|---|---:|---|---|---|---|---|
| `min1_ohlcv` | `[缺]` (上游 `.data/raw/ricequant/cn_cs_quote_1m`, 2005–2026, 76GB) | 960 根 (4 日) | 1min | 截至 T 日 15:00 | 窗口缺 bar 剔除 (`span_ratio=1.0`) | 不复权 open/high/low/close/volume | 📖 p6 §4.1 |
| `close_adj` | `ricequant_cn_eq_stock_quote_1d_close_adj` | 25 | D | ann_date<=T | 停牌置空 | 用于计算 1d/5d/20d 收益与 Beta 20d 标签 | 📖 p16 D.1 |
| `close` | `ricequant_cn_eq_stock_quote_1d_close` | 1 | D | ann_date<=T | 停牌置空 | 日期/标的对齐与回测 | [默认] backtest |
| `adj_factor` | `ricequant_cn_eq_stock_quote_1d_adj_factor` | 1 | D | ann_date<=T | — | 回测复权 | [默认] backtest |
| `volume` | `ricequant_cn_eq_stock_quote_1d_volume` | 6 | D | ann_date<=T | 零量置空 | 用于 Volume 1d / 5d 辅助探针目标 | 📖 p16 D.1 |
| `suspended` | `ricequant_cn_eq_stock_quote_1d_suspended` | 1 | D | ann_date<=T | 无记录=未停牌 | 停牌过滤 | [默认] backtest |
| `st` | `ricequant_cn_cs_st` | 1 | D | ann_date<=T | 无记录=非 ST | ST 过滤 | [默认] backtest |
| `limit_up` / `limit_down` | `ricequant_cn_eq_stock_quote_1d_limit_up` / `ricequant_cn_eq_stock_quote_1d_limit_down` | 1 | D | ann_date<=T | — | 涨跌停约束 | [默认] backtest |
| `tradeable` | `ricequant_cn_eq_stock_universe_1d_all_market_member` | 1 | D | ann_date<=T | — | 全市场可交易池 | [默认] backtest |
| `hs300_member` | `ricequant_cn_eq_stock_universe_1d_index_000300_xshg_member` | 1 | D | ann_date<=T | 0=非成分 | 沪深300 成分 (2000-01-04~2026-12-02，避免聚源成分 2026-08-17 截止) | [历史经验 `回测成分源静默截止`] |
| `benchmark_close` | `ricequant_cn_eq_index_quote_1d_close` | 1 | D | ann_date<=T | — | 基准 000300.XSHG | [默认] backtest |

**数据缺口表**:

| 缺口项 | 现状 | 处置方案 | 阻塞等级 |
|---|---|---|---|
| 全 A 1 分钟 OHLCV 矩阵/内存映射包 (`min1_ohlcv`) | raw 层 `.data/raw/ricequant/cn_cs_quote_1m/{2005..2026}.parquet` 已完整在位 (76 GB)，但尚无面向时间主序面板采样的二进制内存映射缓存 | 由 `exploration/build_mmap_pack.py` 从 2015–2025 年分片流式构建紧凑 float32 内存映射包供云端预训练；本地先做小切片冒烟 | 非数据采集阻塞，属预处理打包步骤 |

### 5.2 Mask 声明

| mask 名 | 用途 | matrix 字段 | rule | value | applies_to | 备注 |
|---|---|---|---|---|---|---|
| `hs300` | 沪深300 回测与打分过滤 | `ricequant_cn_eq_stock_universe_1d_index_000300_xshg_member` | `eq` | `1` | 沪深300 回测与打分输出 | 与回测目标池对齐 |
| `not_suspended` | 剔除停牌日 | `ricequant_cn_eq_stock_quote_1d_suspended` | `ne` | `1` | 回测阶段 | 预训练窗内由 `span_ratio=1.0` 自动过滤 |

### 5.3 数据源切换对照

| 原研报数据 | 原字段 | 实际数据源 | 实际字段 | 语义差异 | 影响评估 |
|---|---|---|---|---|---|
| 中国 A 股 1 分钟 OHLCV (2015–2025) | `open/high/low/close/volume` (不复权) | 米筐 1m 混源库 `cn_cs_quote_1m` | `open/high/low/close/volume` (不复权) | 2010–2025 为历史 1m 转译+米筐补缺，240 bar/日对齐，存在分钱级 bar 边界残差 | 极小（窗口内逐股标准化） |
| BaoStock 日频后复权收盘价 | `close` (back-adjusted) | 米筐日频后复权收盘价 | `ricequant_cn_eq_stock_quote_1d_close_adj` | 复权基点不同，收益率比值完全等价 | 可忽略 |
| 沪深300 PIT 成分 | CSI300 members | 米筐指数成分 matrix | `ricequant_cn_eq_stock_universe_1d_index_000300_xshg_member` | 米筐成分表可能存在少量调仓生效日与月末快照对齐差异；但覆盖至 2026-12-02，无静默截断 | 小；2023–2025 区间另可与聚源成分交叉复核 |

### 5.4 字段语义验证记录

| matrix | sample | raw 对照 | 判定 | 备注 |
|---|---|---|---|---|
| `ricequant_cn_eq_stock_quote_1d_close_adj` | shape `(6522, 5567)`, `2000-01-04 ~ 2026-12-02` | `.md` 派生公式 `close × adj_factor` | ✅ | 2026-12-07 实测核对 |
| `ricequant_cn_eq_stock_quote_1d_adj_factor` | `2000-01-04 ~ 2026-12-02` | `.md` 对应 `cn_cs_adj_factor.ex_cum_factor` | ✅ | 2026-12-07 实测核对 |
| `ricequant_cn_eq_stock_universe_1d_index_000300_xshg_member` | shape `(6522, 948)`, `2000-01-04 ~ 2026-12-02` | `.md` 对应 `cn_indx_component` 000300.XSHG | ✅ | 2026-12-07 实测核对；聚源版仅到 2026-08-17 |
| `.data/raw/ricequant/cn_cs_quote_1m` | 22 年文件 `2005.parquet..2026.parquet`, 76 GB | `README.md` 声明 240 bar/日, 主键 `(secu_code, datetime)` | ✅ | 2026-12-07 实测核对 |

## 6 因子集声明

| 类名 | factor_code | factor_name | category | frequency | origin | 上游依赖 | 下游消费方 | 备注 |
|---|---|---|---|---|---|---|---|---|
| `Factor` | `MC_JEPA_RET20D` | `MC-JEPA 20 日收益岭回归打分` | `other` | `D` | `research_replication` | — | — | 主因子，对齐论文 Table 2 沪深300 回测 |
| `FactorRet5d` | `MC_JEPA_RET5D` | `MC-JEPA 5 日收益岭回归打分` | `other` | `D` | `research_replication` | — | — | 次因子，对齐论文 Table 1 `Ret 5d` 与 PRISM-VQ 5 日打分对照 |

## 7 Backtest参数表

### 7.1 score 计算参数 (FactorRunner.run_many)

| 参数 | 当前值 | 是否非默认/必填 | 来源 | 影响 | 备注 |
|---|---:|---|---|---|---|
| `start` | `2023-01-03` | 必填 | 📖 p6 §4.1 测试段 | score 计算起点 | 2022-07 ~ 2022-12 验证段仅作选参诊断 |
| `end` | `2025-12-31` | 必填 | 📖 p6 §4.1 测试段 | score 计算终点 | 对齐原文 2023–2025 测试窗 |
| `universe` | `hs300` | 非默认, 必填 | 📖 p7 Table 2 | 回测池过滤 | 全 A RankIC 在探针脚本单报 |
| `close_field` | `ricequant_cn_eq_stock_quote_1d_close` | 建议显式 | [默认] | 日期/标的对齐 | — |
| `adj_factor_field` | `ricequant_cn_eq_stock_quote_1d_adj_factor` | 建议显式 | [默认] | 复权口径 | — |

### 7.2 标准 Backtest 参数 (FactorScoreBacktestParams)

| 参数 | 当前值 | 默认值 | 是否非默认/必填 | 来源 | 影响 | 备注 |
|---|---:|---:|---|---|---|---|
| `rebalance_mode` | `month_end` | `month_end` | 必填 | P13 月度 + 20 日目标 | 月末出信号，次月首个交易日收盘调仓 | `FactorRet5d` 用 `week_end` / `rebalance_period=5` |
| `rebalance_period` | `20` | `5` | 必填 | 📖 p6 §4.1 Ret 20d | 收益评价窗口 | — |
| `entry_lag` | `1` | `1` | 建议显式 | P13 + 📖 p16 D.1 | T+1 收盘建仓 | — |
| `n_groups` | `10` | `10` | 建议显式 | [平台口径] | 十分组 | 另报 20 组（六件套） |
| `direction` | `high` | `high` | 建议显式 | SPEC.4.5 | 高分做多 | — |
| `universe` | `hs300` | `None` | 必填 | 📖 p7 Table 2 | 沪深300 成分池 | 显式传入 target_universe 防止静默截断 |
| `benchmark` | `000300.XSHG` | — | 必填 | 📖 p7 Table 2 | 超额基准 | — |
| `benchmark_field` | `ricequant_cn_eq_index_quote_1d_close` | `None` | 必填 | [默认] | 基准收盘 | — |
| `start` | `2023-01-03` | `None` | 必填 | 📖 p6 §4.1 | 测试段起点 | — |
| `end` | `2025-12-31` | `None` | 必填 | 📖 p6 §4.1 | 测试段终点 | — |
| `winsorize_sigma` | `None` | `3.0` | 必填 | SPEC.7.2.1 | 显式不做 | 岭回归预测值仅用于排序 |
| `standardize` | `rank_pct` | `rank_pct` | 必填 | [默认] | 截面秩 | — |
| `neutralize_industry` | `false` | `false` | 建议显式 | 📖 原文不做行业中性 | — | 事后可单做行业中性对照 |
| `exclude_st` | `true` | — | 必填 | [平台口径] | — | — |
| `exclude_suspended` | `true` | — | 必填 | [平台口径] | — | — |
| `exclude_untradeable` | `true` | `true` | 建议显式 | [平台口径] | — | — |
| `min_listing_days` | `None` | `365` | 必填 | 📖 原文不设上市天数门槛 | — | 沪深300 本身为成熟股 |
| `engine` | `lightbacktest` | `rqalpha` | 必填 | [假设] 研究轮次快速评估 | — | — |
| `use_flat_rate_cost` | `true` | `true` | 建议显式 | P13 | 单边千 1.5 | 平台正式结论口径 |
| `barra_fields` | `mkt_cn_eq_stock_barra_cne5_1d_beta, mkt_cn_eq_stock_barra_cne5_1d_momentum, mkt_cn_eq_stock_barra_cne5_1d_size, mkt_cn_eq_stock_barra_cne5_1d_earnings_yield, mkt_cn_eq_stock_barra_cne5_1d_residual_volatility, mkt_cn_eq_stock_barra_cne5_1d_growth, mkt_cn_eq_stock_barra_cne5_1d_book_to_price, mkt_cn_eq_stock_barra_cne5_1d_leverage, mkt_cn_eq_stock_barra_cne5_1d_liquidity, mkt_cn_eq_stock_barra_cne5_1d_non_linear_size` | `None` | 必填 | [历史经验 `backtest-barra-fields-silent-empty`] | 风格归因 | — |
| `close_field` | `ricequant_cn_eq_stock_quote_1d_close` | 同左 | 建议显式 | [默认] | — | — |
| `adj_factor_field` | `ricequant_cn_eq_stock_quote_1d_adj_factor` | 同左 | 建议显式 | [默认] | — | — |

### 7.2.1 截面处理阶段声明 (防重复处理)

| 操作 | factor post_process 阶段 | backtest preprocess 阶段 | 处理域/样本池 | 是否重复 | 结论 |
|---|---|---|---|---|---|
| winsorize | 否 | `winsorize_sigma=None` | 沪深300 | 否 | 显式不做 |
| standardize | 否 (多因子种子可按截面秩均值集成) | `standardize=rank_pct` | 沪深300 | 幂等 | 仅评价排序 |
| neutralize | 否 | `neutralize_industry=false` | 沪深300 | 否 | 显式不做 |

### 7.2.2 原文口径对账 (仅作对账，不替代 P13 平台结论)

| 项 | 原文口径 (Appendix D.3, p16) | 对账说明 |
|---|---|---|
| 调仓机制 | 每日新开 1/20 仓位买预测 `Ret 20d` 最高 7–8 只沪深300 成分股，T+1 收盘买入、T+21 收盘卖出；20 层滚动重叠总计约 150 股 | 每日重置仓位，仅对净权重变化计费 |
| 交易成本 | 买 5 bp / 卖 15 bp | 低于平台单边 15 bp (千 1.5)，故原文组合收益仅作对账 |
| 年化口径 | 算术年化 `238` 交易日；`AER` 与 `IR` 相对沪深300 指数超额，`Sharpe` 与 `MDD` 按组合净收益算 | 严格按式 (12)–(15) 对账 |

### 7.3 legacy 参数换算记录

| 原报告写法 | 换算为 Backtest 参数 | 依据 | 备注 |
|---|---|---|---|
| `Ret 20d` ($P_{t+21}/P_{t+1}-1$) | `entry_lag=1`, `rebalance_period=20`, `rebalance_mode=month_end` | P13 月度 | 原文为 20 层每日重叠持仓 |
| `Ret 5d` ($P_{t+6}/P_{t+1}-1$) | `entry_lag=1`, `rebalance_period=5`, `rebalance_mode=week_end` | P13 周度 | 对应 `FactorRet5d` |

### 7.4 runtime / artifact inputs (模型类因子必填)

| 参数 | 当前值 | 是否必填 | 来源 | 影响 | 备注 |
|---|---:|---|---|---|---|
| `training_mode` | `train_and_infer` | 必填 | 📖 自监督预训练 + 冻结岭回归 | 离线训练后推理 | 训练禁止放入 `BaseFactor.calc` |
| `runtime_env` | `local` (合成面板验证 + 真实 1m 小步冒烟) / `aliyuncs` 或 `featurize` (20,000 步全量预训练) | 必填 | 用户 2026-12-07 裁定 (方案 C) | 执行环境 | 本机 24 GB MPS 仅做机制验证与冒烟，正式全量上云 GPU |
| `artifact_inputs` | `rounds/r1/checkpoints/mc_jepa_s{0..4}.pt`, `rounds/r1/preds/mc_jepa_ret20d_oos.parquet`, `rounds/r1/preds/mc_jepa_ret5d_oos.parquet`, `rounds/r1/checkpoints/manifest.json` | 必填 | [历史经验 `ml_checkpoint_manifest_audit`] | 推理与审计溯源 | 含 `code_sha256`、数据哈希与步数校验，大文件不入 git |
| `required_env` | `MC_JEPA_ROUND` (可选，默认 `r1`) | — | [实现] | 切换轮次产物路径 | 不在环境变量中藏绝对路径 |
| `notes` | 训练器遵循 P14：原子写检查点、支持断点续训、监控 `erank/stock_state` 防表征崩塌、记录 train/val 损失与 `cond/explained` | 必填 | P14 | 工程稳定性 | — |

## 8 Backtest预期

### 8.1 终态预期

| 指标 | 预期范围 | 来源 | 备注 |
|---|---:|---|---|
| 全 A 样本外 `Ret 20d` RankIC (2023–2025) | `0.090 ~ 0.160` | 📖 p7 Table 1 `0.1389` ± 数据源/复权差异 `[假设]` | 主收益锚 |
| 全 A 样本外 `Ret 5d` RankIC (2023–2025) | `0.070 ~ 0.125` | 📖 p7 Table 1 `0.1074` `[假设]` | — |
| 全 A 样本外 `Ret 1d` RankIC (2023–2025) | `0.045 ~ 0.085` | 📖 p7 Table 1 `0.0746` `[假设]` | — |
| 沪深300 平台月度十分组多空年化 (单边千 1.5) | `5% ~ 25%` | `[假设]` | 费率严于原文，不可直接比原文 AER |
| 沪深300 原文口径年化超额 AER / Sharpe / MDD | `8% ~ 18%` / `0.8 ~ 1.5` / `8% ~ 18%` | 📖 p7 Table 2 `13.5% / 1.19 / 11.7%` `[假设]` | 原文对账项 |
| **过优异常线** | 全 A `Ret 20d` RankIC > `0.22` 或 `Ret 5d` RankIC > `0.18` 或月度多空年化 > `60%` | [历史经验 `pt_severity_rankic_leakage_check_pending`] | 命中即停，强制前视泄漏审计 |

### 8.2 中间验证锚点

| 锚点 | 原文值 | 来源 | 对应产物/metric | 备注 |
|---|---:|---|---|---|
| A1 合成面板暴露恢复 $R^2$ ($B_i$) | Per-asset `0.51–0.68` → MC-JEPA `0.69–0.80` | 📖 p9 §4.5 Figure 2 | 本地 `verify_synthetic.py` 报告 | **本机必过第一锚**（机制验真） |
| A2 合成面板特质项恢复 $R^2$ ($a_i$) | Per-asset `0.62–0.78` → MC-JEPA `0.79–0.85` | 📖 p9 §4.5 Figure 2 | 本地 `verify_synthetic.py` 报告 | **本机必过第一锚**（去噪验真） |
| A3 合成面板去噪比例 ($R^2=0 \to 0.9$) | `30±4%` → `5±4%` | 📖 p18 Appendix E | 本地 `verify_synthetic.py` 报告 | 理论上限约 56% → 11% 的一半 |
| A4 全 A `Ret 1d / 5d / 20d` RankIC | `0.0746 / 0.1074 / 0.1389` | 📖 p7 Table 1 | 云端全量探针 `metrics.json` | 全面优于单股 JEPA (`0.0712 / 0.1038 / 0.1337`) |
| A5 全 A `Beta 20d / Volume 1d` RankIC | `0.374 / 0.454` | 📖 p7 Table 1 | 云端全量探针 `metrics.json` | 显著优于单股 JEPA (`0.359 / 0.440`, $t=6.9/25.2$) |
| A6 无标签 Beta 暴露 RankIC ($\hat{\beta}_i \times \text{CV}_i$) | `0.368±0.010` (裸 $\hat{\beta}_i$: `-0.060`, 仅 $\text{CV}_i$: `0.287`) | 📖 p23 Table 14 | 探针诊断脚本 | 检验载荷语义是否正确学出 |
| A7 真实潜空间误差消除比例 ($K=1$) | `4.5±0.9%` | 📖 p18 Appendix E | 验证期日志 `cond/explained` | 判断条件头是否退化或泄漏 |
| A8 沪深300 原文口径回测 (AER / Sharpe / IR / MDD) | `13.5% / 1.19 / 1.32 / 11.7%` | 📖 p7 Table 2 | 原文口径对账脚本 | 显著优于单股 JEPA (`11.7% / 1.11 / 1.20 / 13.2%`) |
| A9 Alpha158 岭回归对照 (Ret 20d / AER) | `0.1011` / `10.3%` | 📖 p7 Table 1 & 2 | 基线对照 | 用于衡量高频表征相对经典日频因子的超额 |

### 8.3 r0 本地验证实证记录 (2026-12-07, 详见 `rounds/r0_local_verify/`)

1. **合成单因子面板定量验证 (锚点 A1 / A2 / A3, 5 种子 `0..4`, 原规格 1,024 资产 × 4,000 步, 耗时 294.2s)**:
   - 在 $R^2(f_{t+1})=0.00$（市场因子完全不可预测）下，市场暴露 $B_i$ 恢复 $R^2$：单股 JEPA `0.513±0.039`、错位安慰剂 `0.532±0.041` → **MC-JEPA `0.781±0.015`**（+0.268，命中锚点 A1 `0.69–0.80`）；
   - 个股特质项 $a_i$ 恢复 $R^2$：单股 JEPA `0.708±0.016`、错位安慰剂 `0.711±0.011` → **MC-JEPA `0.820±0.017`**（+0.112，命中锚点 A2 `0.79–0.85`）；
   - 市场条件消除无条件误差比例随 $R^2(f_{t+1})$ 从 `0.00` 增至 `0.90` 由 **`44.0±6.0%`** 单调降至 **`3.7±5.4%`**（对齐锚点 A3 趋势）。
2. **真实 A 股 1 分钟全规格端到端冒烟 (Apple Silicon MPS, 耗时 6.03s)**:
   - 纯 PyTorch 编码器实测参数 **`9,515,776`**（精确对齐原文 Table 4 `9.52M`），全模型 `21,597,952`；
   - 流式加载 `.data/raw/ricequant/cn_cs_quote_1m/2024.parquet` 64 股 × 1,920 根 1m bar (`2024-01-02 ~ 2024-01-11`)，跑通 10 步前向/反向/EMA/冻结单股 `[CLS]` 抽取/中心化岭回归探针/无标签 Beta 载荷投影与原子 checkpoint + `manifest.json` 落盘回读，全部输出 100% 有限无 NaN。

## 9 前视偏差清单

- [ ] **公告日 PIT**: 所有日频行情、复权、成分与状态 matrix 均为 `ann_date == biz_date`（无公告延迟），经 `MatrixAdapter(T)` 严格截断至 T 日可见数据。
- [ ] **横截面时序**: 每日横截面标签 z-score 与 RankIC 均严格在当日截面内计算，不跨日借用未来分布；训练集与验证集之间设置隔离带。
- [ ] **窗口标准化零泄漏**: 逐股逐特征的均值/标准差只用上下文窗口 $L=960$ 根计算，未来目标块复用上下文统计量，严禁把未来 bar 混入统计量。
- [ ] **留一法市场条件零自复制与推理隔离**: 训练期 $c_{-i,h}$ 严格剔除股票 $i$ 自身目标嵌入且 `stop_gradient`；推理期完全丢弃目标编码器与市场条件，单股独立前向。
- [ ] **时间切分隔离带 (Embargo)**: 预训练截止 `2022-06-30`，验证起始 `2022-07-11`（中间 ≥ 269 根 1m bar 隔离）；探针训练 `2019-01 ~ 2022-06` 末尾剔除最后 $H+1$ 个交易日，防止标签跨入 `2022-07`。
- [ ] **岭回归标准化与选参**: 嵌入特征均值/标准差仅在探针训练集 (`2019-01 ~ 2022-06`) 拟合；正则系数 $\alpha$ 仅在验证集 (`2022-07 ~ 2022-12`) 选取；测试集 (`2023-01 ~ 2025-12`) 零参与。
- [ ] **收益标签与交易时点**: T 日 15:00 打分，收益从 T+1 收盘起算 (`entry_lag=1`)，严禁使用 T 日收盘成交。
- [ ] **成分源截止日核查**: 明确选用覆盖至 `2026-12-02` 的米筐沪深300 成分表并传入 `target_universe`，防止静默提前截断。
- [ ] **checkpoint manifest 机器审计**: 所有 checkpoint 伴随 `manifest.json`（含 `code_sha256`、数据区间、种子、步数与诊断指标），杜绝错读旧权重的静默错配。

## 历史经验

| 标签 | 类别 | 注入位置 | 建议 |
|---|---|---|---|
| 自研/复现因子 SPEC 必须含过优异常线 (`pt_severity_rankic_leakage_check_pending`) | 失败经验 | SPEC.8.1 | 已写入 RankIC 与多空年化过优异常线，命中即停查泄漏 |
| 回测成分源静默截止 (`backtest_universe_source_silent_cutoff`) | 失败经验 | SPEC.5.1 / SPEC.7.2 | 已实测聚源成分仅至 2026-08-17，改用覆盖至 2026-12-02 的米筐沪深300 成分并显式传 `target_universe` |
| ML checkpoint manifest 机器审计 (`ml_checkpoint_manifest_audit`) | 工程规范 | SPEC.7.4 / SPEC.9 | 训练与推理脚本强制读写 `manifest.json` 校验代码指纹与数据区间 |
| 长构建特征缓存逆变换哈希等价审计 (`pt_cache_hash_equivalence_audit`) | 工程规范 | SPEC.4.4 / 数据构建脚本 | 1m 内存映射包构建落盘时记录源 parquet 清单与抽样数值校验哈希 |
| 多阶段执行日历截断原则 (`pt_multistage_execution_calendar_truncation`) | 工程规范 | SPEC.4.3 / SPEC.9 | 探针拟合与回测严格按标签跨度 $H+1$ 截断训练/验证末端日历 |
| 单 seed 是抽签不是结论 (`single-seed-lottery-risk`) | 失败经验 | SPEC.3 / SPEC.7.4 | 正式云端训练固定 0–4 五种子，报告均值与标准差 |
| 风格归因默认静默为空 (`backtest-barra-fields-silent-empty`) | 失败经验 | SPEC.7.2 | 已显式声明十维 CNE5 风格暴露 matrix |

## 版本记录

| 版本 | 日期 | 变更 |
|---|---|---|
| 0.1.1 | 2026-12-07 | 用户裁定标记暂停推进（月度 20 日预测力未超零成本 Kronos 基线，4 日 1 分钟局部窗口与月度调仓周期错配，不再上云全量预训练，保留 r0 验证归档备查） |
| 0.1.0 | 2026-12-07 | 初版全规格 SPEC 定稿并通过 `validate_spec.py` 校验，完成 `r0_local_verify` 合成面板 5 种子定量验证（命中锚点 A1/A2/A3）与真实 1 分钟 9.52M 编码器 MPS 端到端冒烟 |
