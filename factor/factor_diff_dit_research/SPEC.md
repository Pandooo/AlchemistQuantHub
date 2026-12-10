# SPEC — factor_diff_dit_research

> **用途**: 人与助理在动代码之前对齐逻辑的合约文件。
>
> **BaseFactor 注册字段 (必填)**:
> - **factor_code**: `FACTOR_DIFF_DIT_MEAN`
> - **factor_name**: `因子条件扩散 Transformer 打分 (条件均值)`
> - **author**: `panyue`
> - **version**: `0.1.0`
> - **category**: `other`
> - **market**: `CN_STOCK`
> - **frequency**: `D`
> - **description**: `基于按股条件化扩散 Transformer (DiT) 学习 Alpha158 条件下的沪深300 截面收益联合分布，采样输出条件期望收益与风险调整打分`
>
> **SPEC 独有字段**:
> - **来源类型**: `research_replication`
> - **来源报告**: `Factor-Based Conditional Diffusion Model for Contextual Portfolio Optimization (Gao et al., 2026)`
> - **文献ID**: `2509.22088`
> - **因子族**: `deep_factor_model`
> - **风格预分类**: `深度学习量价 / 生成式因子模型 / 截面条件分布`
> - **架构路径**: `single_stage`
> - **架构依据**: `日线复权量价 → Alpha158 当日截面特征 (158 维) → 逐年滚动训练条件扩散 Transformer (DiT) → 反向采样估计条件收益分布并汇总为条件均值与风险调整打分; 中间采样结果只服务于本模型终端打分, 不构成独立可复用宽表, 故判定为 single_stage`

## 1 来源

- **报告标题**: Factor-Based Conditional Diffusion Model for Contextual Portfolio Optimization
- **中文名**: Factor Diffusion / Factordiff (因子条件扩散 Transformer 模型)
- **文献ID**: 2509.22088 (arXiv v3, 已入文献池 `.data/literature/docs/arxiv/2509.22088.pdf`)
- **作者/机构**: Xuefeng Gao, Mengying He, Xuedong He, Jiale Zha (香港中文大学系统工程与工程管理学系)
- **地址**: https://arxiv.org/abs/2509.22088 (无官方开源代码仓库)
- **复现起止时间**: 2009-01-01 (特征预热) / 2010-02-02 (训练起点) ~ 2026-08-17 (沪深300 成分数据末端; 样本外推理 2016-01-04 ~ 2026-08-17)
- **依赖报告**:
  | doc_id | 标题 | 依赖内容 | 影响章节 | 已读状态 |
  |---|---|---|---|---|
  | — (方法出处) | Peebles & Xie (2023), Scalable Diffusion Models with Transformers (DiT) | DiT 块结构与 AdaLN-Zero 六参数零初始化机制 | SPEC.3 / SPEC.4 | 经典公开架构, 原文 §3 已完整给出公式 (p8-10) |
  | — (方法出处) | Ho et al. (2020), Denoising Diffusion Probabilistic Models (DDPM) | 前向加噪、线性方差调度与噪声预测 MSE 训练目标 | SPEC.3 / SPEC.4 | 经典公开架构, 原文 §3 式(5)-(7) 已完整给出 |
  | — (数据文档) | Qlib Alpha158 特征定义 (`qlib.contrib.data.handler.Alpha158`) | 替代原文通联 208 维量价因子的 158 维日频量价输入 | SPEC.4.1 / SPEC.5.3 | 已核对, 直接沿用 `prism_vq_research` 同口径公式 |
  | 2603.10385 (外部对照) | Bagchi et al. (2026), Factor Dimensionality and the Bias-Variance Tradeoff in Diffusion Portfolio Models | 原文 p3 引用其在美股验证本方法; 摘要确认输入因子维数存在偏差-方差权衡 | SPEC.2 | 已读摘要, 无直接参数影响 |
- **关键章节摘录**:
  - 第6页 (§2 式1): 遵循套利定价理论 (APT) 与 Gu et al. (2020) 统计因子模型: $R_{t+1} = f(X_t) + u_{t+1}$, 其中 $X_t \in \mathbb{R}^{D \times K}$ 为 $t$ 时刻可观测个股因子矩阵, $u_{t+1}$ 为独立随机冲击, 目标是学习条件分布 $P_{R_{t+1}|X_t=x}$
  - 第8页 (§3 式5-7): 采用条件 DDPM, 前向加噪 $R_{t+1}^{(n)} = \sqrt{\bar{\zeta}_n} R_{t+1}^{(0)} + \sqrt{1-\bar{\zeta}_n}\bar{\epsilon}_n$, 举例 Ho et al. 线性方差调度 $\eta_1=10^{-4}$ 至 $\eta_N=0.02$ ($N=1000$); 训练损失为噪声预测均方误差 $L(\theta) = \frac{1}{N}\sum_{n=1}^N \mathbb{E}[\|\epsilon - \epsilon_\theta(R_{t+1}^{(n)}, n; X_t)\|^2]$
  - 第9–10页 (§3 Fig 1): 改造 DiT 三项关键设计: ① 去掉图像 VAE, 直接把每只股票的标量含噪收益映射为 1 个 $d_{\text{model}}$ 维 token (共 $D$ 个 token); ② 按股独立条件化 $c_i = \text{MLP}_{\text{factor}}(x_{i,t}) + e_n$; ③ 按股独立 AdaLN-Zero, 每个 DiT 块由共享 MLP 从 $c_i$ 生成 6 个零初始化参数 $(\gamma_{i,1},\beta_{i,1},\alpha_{i,1},\gamma_{i,2},\beta_{i,2},\alpha_{i,2})$, 跨资产由多头自注意力 (MHSA) 交互捕捉股间相关性
  - 第11页 (§4.1): 原文用 2017-01-04 ~ 2025-04-09 沪深300 成分中训练期无缺失的 118 只固定股票, 输入通联 (Datayes) 208 个日频量价因子; 每日截面标准化 + $\pm 3\sigma$ 截尾 + 缺失填截面均值; 收益率同样 $\pm 3\sigma$ 截尾; 8:2 切分训练 (2017-01 ~ 2023-12) 与测试 (2024-01 ~ 2025-04); Adam 优化, 单张 A30 GPU 训练约 20 分钟; **未披露 DiT 层数、隐藏维、头数、学习率、批大小与因子清单**
  - 第12–20页 (§4.2–4.3 表1–6): 采样 $M \in \{500, 1000, 2000\}$ 条次日收益做均值-方差 ($\gamma=100$) 与均值-CVaR ($\Gamma=1, \beta=0.95$) 日频优化; 不含交易成本入目标时 (表2/表5), 扣费后 Factordiff 均跑输简单历史样本均值 (Emp); 将买 7.5bp/卖 12.5bp 纳入优化目标后 (表3/表6), `Factordiff(2000)` 均值-方差日均收益 0.102%、日夏普 0.092 (年化约 1.46) 优于等权 EW (0.032) 与压缩估计 ShrEmp (0.079); **原文无任何 ML/DL 选股基线, 亦无 RankIC 报告**
  - 第23–25页 (§5 定理1–3): 推导组合次优度与条件分布 2-Wasserstein 距离的线性上界, 及条件扩散模型 $W_2$ 误差与噪声预测训练损失的收敛关系
- **暂停推进**: 否
- **暂停原因**: —
- **是否废弃**: 否
- **废弃原因**: —

## 2 经济逻辑

- **市场低效来源**: 股票次期截面收益由高维量价状态触发的非线性期望漂移与跨股联合冲击共同决定。传统点估计深度模型仅用均方误差或排序损失拟合条件均值，难以刻画非高斯厚尾、偏度及条件波动率/相关性随市场状态的动态变化。因子条件扩散 Transformer 通过按股条件化（捕捉个股因子非线性效应）叠加跨资产自注意力（捕捉截面协同波动与风格共振），直接建模完整条件联合分布 $P(R_{t+H} \mid X_t)$：一方面由生成式去噪目标形成强隐式正则，缓解低信噪比过拟合；另一方面通过采样同时产出条件期望 $\hat{\mu}_{i,t}$ 与条件波动 $\hat{\sigma}_{i,t}$，在选股端可区分“高预期低风险”与“高预期高噪音”标的。
- **为何持续**: 高维截面条件联合分布随风格切换与市场波动状态剧烈变化，需要同时刻画个股 158 维量价交互与全截面 300 只成分股的联合协方差结构，线性因子与单股独立预测模型难以稳定估计；叠加生成式采样估计的信噪比排序（条件均值/条件波动）与纯点估计回归存在机制差异，在 A 股散户占比高、横截面波动异质性强的环境下具备持续性。
- **失效条件**: ① 原模型只接收当日静态截面特征 $X_t$（不含序列编码器），若关键规律藏在多日特征演变轨迹而非 Alpha158 内嵌滚动窗口中，表达力弱于时序-截面双编码架构（如 PRISM-VQ）；② 低信噪比环境下扩散模型可能将大部分容量用于拟合截面共性波动（$\Sigma$）而非微弱的截面均值排序（$\mu$），导致条件均值 RankIC 弱于直接排序回归；③ 样本量有限（日频截面每年约 242 个训练样本）时，高容量 DiT 易过拟合训练期截面相关性结构；④ 推理采样步数与样本数 $M$ 过小时，蒙特卡洛噪声会污染截面排序稳定性。
- `[历史经验]` 结合 `prism_vq_research` 与 `maple_research` 的既有实证：大盘宽基（沪深300）截面离散度低、直接点预测高换手在单边千 1.5 口径下成本侵蚀严重，且纯看单一均值指标容易掩盖尾部波动风险；因此本方案同步评估条件均值与条件夏普（均值/标准差）双打分，并严格分离“模型层排序力（IC/IC胜率/单调性/多空）”与“组合层收益”。

## 3 参数词汇表

> 标注约定：`📖` 为原文明确给出；`[假设]` 为原文未披露超参或用户裁定的改造口径（其中核心架构超参须在验证年按知识库规则做 3 轮验证集调参确认，不碰测试年）。

| 参数 | 含义 | 单位 | 当前值 | 约束 | 来源 |
|---|---|---:|---:|---|---|
| `universe` | 训练与打分股票池：每日当期沪深300 动态成分 | — | 沪深300 (`gild_cn_eq_stock_universe_1d_hs300_member`) | 当日生效成分，动态 $D_t \approx 280\text{--}300$ | `[假设]` 用户 2026-12-09 裁定（替代 📖 p11 固定 118 股） |
| `num_features` | 输入截面因子维数 $K$（Alpha158） | 个 | `158` | =158 | `[假设]` 用户 2026-12-09 裁定（替代 📖 p11 通联 208 因子） |
| `feature_warmup_start` | 特征滚动计算预热起点 | 日期 | `2009-01-01` | 早于训练起点 $\ge 60$ 交易日 | `[假设]` 对齐 PRISM-VQ 预热口径 |
| `train_start` | 滚动训练统一左端点 | 日期 | `2010-02-02` | 与 PRISM-VQ r2/r3 同起点 | `[假设]` 用户 2026-12-09 裁定（对齐 PRISM-VQ） |
| `model_years` | 逐年滚动样本外模型年 $Y$ | 年 | `2016..2026` | 模型年 $Y$ 训练 `[train_start, Y-2 年末]`、验证 `Y-1`、推理 `Y` | `[假设]` 用户 2026-12-09 裁定 |
| `label_horizons` | 预测远期收益窗口 $H$（周度与月度两套独立模型） | 交易日 | `5`（主）/ `20`（双轨） | $y_{i,t}^{(H)} = C_{t+H}/C_{t+1}-1$，T+1 收盘起 | `[假设]` 用户 2026-12-09 裁定 + P13 |
| `purge_gap` | 训练/验证末尾防泄漏隔离带 | 交易日 | `H`（5 或 20） | 剔除标签跨入下一段的样本 | `[假设]` 对齐 `prism_vq_research` SPEC.4.6 |
| `cs_winsorize_sigma` | 特征与训练标签截面去极值阈值 | $\sigma$ | `3.0` | $\pm 3\sigma$ 截尾 | 📖 p11 §4.1 |
| `return_scale_mode` | 扩散目标收益缩放方式 | — | `train_std`（按训练期收益率标准差缩放至单位方差，采样后逆缩放） | 仅用训练期统计量 | `[假设]` 匹配 DDPM 标准高斯加噪量级 |
| `diffusion_steps` | 扩散总步数 $N$ | 步 | `1000` | $>0$ | 📖 p8 §3（引用 Ho et al. 2020） |
| `noise_schedule` | 前向方差调度 $\{\eta_n\}_{n=1}^N$ | — | `linear` (`1e-4` → `0.02`) | $0<\eta_1<\eta_N<1$ | 📖 p8 §3 |
| `sampler` | 反向采样方式 | — | `ddim_50`（主）/ `ddpm_1000`（单年对账校验） | 推理采样 $\eta_{\text{ddim}}=1.0$ 或 `0.0` 随机化校验见 SPEC.4.4 | `[假设]` 平衡 11 年 × 5 种子推理开销 |
| `n_samples` | 单模型单日生成截面样本数 $M$ | 条 | `500` | $\in \{500, 1000, 2000\}$，5 种子合计等效 2500 条 | 📖 p12 §4.2（原文验证 500/1000/2000） |
| `d_model` | DiT token 嵌入维数 | — | `128` | 验证年 3 轮调参候选 `{64, 128, 256}` | `[假设]` 原文未披露 |
| `n_layers` | DiT 块层数 $L$ | 层 | `4` | 验证年 3 轮调参候选 `{2, 4, 6}` | `[假设]` 原文未披露 |
| `n_heads` | 跨资产自注意力头数 | 个 | `4` | 整除 `d_model` | `[假设]` 原文未披露 |
| `ffn_mult` | DiT 块前馈网络扩展倍数 | 倍 | `4` | 隐层 $= 4 \cdot d_{\text{model}}$ | `[假设]` DiT 标准配置 |
| `dropout` | 注意力与前馈丢弃率 | — | `0.1` | $\in [0, 0.3]$ | `[假设]` 原文未披露 |
| `learning_rate` | AdamW 学习率 | — | `3e-4` | 验证年调参候选 `{1e-4, 3e-4, 1e-3}` | `[假设]` 原文用 Adam，未披露数值 |
| `weight_decay` | AdamW 权重衰减 | — | `1e-4` | $\ge 0$ | `[假设]` 原文未披露 |
| `batch_days` | 每步批大小（交易日数） | 天 | `16` | 每步随机采 16 个交易日，当日内 $D_t$ 股用 padding mask 对齐 | `[假设]` 原文未披露 |
| `max_epochs` | 单模型年最大训练轮数 | 轮 | `200` | 早停耐心 25 轮（看验证集去噪损失） | `[假设]` 原文称单次约 20 分钟 |
| `warm_start` | 逐年热启动策略 | — | `true`（2016 冷启动，$Y \ge 2017$ 承接同种子 $Y-1$ 最优权重，优化器清零） | 仅用 $\le Y-2$ 训练、$Y-1$ 验证的权重 | `[假设]` 用户 2026-12-09 裁定 + 知识库 DL 铁律 |
| `seeds` | 固定随机种子集合 | — | `0, 1, 2, 3, 4` | 严禁擅自增删 | `[假设]` 用户 2026-12-09 裁定 + 知识库 DL 铁律 |
| `ema_decay` | DiT 模型参数指数滑动平均衰减 | — | `0.999` | DiT 采样稳定性标配 | `[假设]` Peebles & Xie (2023) 标配 |

## 4 因子定义

### 4.1 数学公式

**(一) 输入截面特征 $X_t \in \mathbb{R}^{D_t \times 158}$** — Qlib Alpha158（与 PRISM-VQ 复现项目 SPEC.4.1 完全同公式，使用复权价 $O/H/L/C = \text{原始价} \times \text{adj\_factor}$，$V = \text{volume} / \text{adj\_factor}$，$\text{VWAP} = \text{total\_turnover} / \text{volume} \times \text{adj\_factor}$，停牌日置空；输入来源于米筐日线行情及聚源沪深300 成分 `gild_cn_eq_stock_universe_1d_hs300_member`，回测端同步接入 `ricequant_cn_cs_st`、`ricequant_cn_eq_index_quote_1d_close` 与涨跌停/可交易矩阵）：
- K 线形态 9 个（`KMID, KLEN, KMID2, KUP, KUP2, KLOW, KLOW2, KSFT, KSFT2`）；
- 当日价格比 4 个（`OPEN0, HIGH0, LOW0, VWAP0`）；
- 29 种滚动算子 × 窗口 $\{5, 10, 20, 30, 60\} = 145$ 个（`ROC, MA, STD, BETA, RSQR, RESI, MAX, MIN, QTLU, QTLD, RANK, RSV, IMAX, IMIN, IMXD, CORR, CORD, CNTP, CNTN, CNTD, SUMP, SUMN, SUMD, VMA, VSTD, WVMA, VSUMP, VSUMN, VSUMD`）。
- **截面预处理**（📖 p11 §4.1）：在每个交易日 $t$ 的当期沪深300 成分股截面上，逐因子计算截面均值 $\mu_{k,t}$ 与标准差 $\sigma_{k,t}$，做标准化 $z_{i,k,t} = (x_{i,k,t} - \mu_{k,t}) / (\sigma_{k,t} + 10^{-12})$，在 $[-3, +3]$ 截尾，缺失值填充为截面均值 `0`。完全不含未来信息，且无跨期分布漂移。

**(二) 目标收益向量 $R_{t+1}^{(H)} \in \mathbb{R}^{D_t}$**（用户裁定 5 日与 20 日双轨）：
$$
r_{i,t}^{(H)} = \frac{C_{i,t+H}^{\text{adj}}}{C_{i,t+1}^{\text{adj}}} - 1, \quad H \in \{5, 20\}
$$
在训练与验证阶段，当日截面上缺失目标收益的成分股通过 padding mask 置为无效（不计入损失与注意力）；有效目标在当日截面上按 $\pm 3\sigma$ 截尾（📖 p11 §4.1），再除以**当前模型年训练期**所有有效目标收益的全局标准差 $s_{\text{train}}$ 得到缩放目标 $\tilde{r}_{i,t}^{(H)} = r_{i,t}^{(H)} / s_{\text{train}}$，使其量级与扩散终端标准高斯 $\mathcal{N}(0, 1)$ 对齐。

**(三) 前向扩散与噪声预测训练**（📖 p8 §3 式 5–7）：
对给定交易日 $t$ 及其有效股票掩码 $m_t \in \{0, 1\}^{D_{\max}}$（$D_{\max}=305$ 容纳沪深300 成分动态上限），采样扩散步 $n \sim \text{Uniform}\{1, \dots, N\}$ 与独立标准高斯噪声 $\epsilon \sim \mathcal{N}(0, I)$：
$$
\tilde{R}_t^{(n)} = \sqrt{\bar{\zeta}_n}\, \tilde{R}_t^{(0)} + \sqrt{1 - \bar{\zeta}_n}\, \epsilon, \quad \zeta_n = 1 - \eta_n, \quad \bar{\zeta}_n = \prod_{s=1}^n \zeta_s
$$
训练损失仅在有效成分股掩码 $m_{i,t}=1$ 上计算均方误差：
$$
\mathcal{L}(\theta) = \mathbb{E}_{t, n, \epsilon}\left[\frac{\sum_{i=1}^{D_{\max}} m_{i,t} \left(\epsilon_i - \epsilon_\theta(\tilde{R}_t^{(n)}, n; X_t, m_t)_i\right)^2}{\sum_{i=1}^{D_{\max}} m_{i,t}}\right]
$$

**(四) Token-wise 条件化 DiT 去噪网络 $\epsilon_\theta$**（📖 p9–10 §3 Fig 1）：
1. **收益 token 嵌入**：每只股票标量含噪收益 $\tilde{R}_{i,t}^{(n)}$ 经线性层映射至 $h_i^0 = w \cdot \tilde{R}_{i,t}^{(n)} + b \in \mathbb{R}^{d_{\text{model}}}$（全股共享参数，无位置编码，保持股票排列置换等变性）；
2. **按股条件向量**：扩散步 $n$ 经正弦时间嵌入 + 2 层 SiLU MLP 得 $e_n \in \mathbb{R}^{d_{\text{model}}}$；个股因子向量 $x_{i,t} \in \mathbb{R}^{158}$ 经 $\text{MLP}_{\text{factor}}$（`158 → d_model → SiLU → d_model`）得因子嵌入；相加形成个股专属条件 $c_i = \text{MLP}_{\text{factor}}(x_{i,t}) + e_n$；
3. **$L$ 层带掩码 DiT 块**：每块内由共享 $\text{MLP}_{\text{cond}}$（零初始化末层）从 $c_i$ 产出 6 个按股调制参数 $(\gamma_{i,1}, \beta_{i,1}, \alpha_{i,1}, \gamma_{i,2}, \beta_{i,2}, \alpha_{i,2})$：
   $$
   \hat{h}_i^\ell = h_i^\ell + \alpha_{i,1} \odot \text{MHSA}_{\text{masked}}\!\left(\gamma_{i,1} \odot \text{LN}(h^\ell) + \beta_{i,1},\; m_t\right)_i
   $$
   $$
   h_i^{\ell+1} = \hat{h}_i^\ell + \alpha_{i,2} \odot \text{FFN}\!\left(\gamma_{i,2} \odot \text{LN}(\hat{h}_i^\ell) + \beta_{i,2}\right)
   $$
   其中带掩码多头自注意力用 key padding mask 屏蔽非当日有效成分股，防止无效槽位污染注意力权重；
4. **输出头**：末端按股 AdaLN-Zero 调制后经线性层 `d_model → 1` 映射回预测噪声标量 $\hat{\epsilon}_i$。

**(五) 反向采样与双因子打分产出**：
在测试年 $Y$ 的每个交易日 $t$，对每个种子 $s \in \{0,1,2,3,4\}$，从 $\tilde{R}^{(N)} \sim \mathcal{N}(0, I)$ 出发独立运行 $M$ 次反向去噪（条件固定为 $X_t$），反缩放乘回 $s_{\text{train}}$ 得到 $M$ 条截面收益生成样本 $\{\hat{R}_{t,m}^{(s)}\}_{m=1}^M$，计算单种子个股条件均值与条件标准差：
$$
\hat{\mu}_{i,t}^{(s)} = \frac{1}{M}\sum_{m=1}^M \hat{R}_{i,t,m}^{(s)}, \qquad \hat{\sigma}_{i,t}^{(s)} = \sqrt{\frac{1}{M-1}\sum_{m=1}^M \left(\hat{R}_{i,t,m}^{(s)} - \hat{\mu}_{i,t}^{(s)}\right)^2 + 10^{-12}}
$$
进而定义两个截面打分（先单种子计算，再做 5 种子每日截面百分位秩等权集成，避免单种子尺度差异；对应因子代码详见 SPEC.6）：
- **主因子（条件均值）**：条件期望打分 $\text{score}_{i,t}^{\text{mean}} = \frac{1}{5}\sum_{s=0}^4 \text{CSRankPct}(\hat{\mu}_{i,t}^{(s)})$；
- **风险调整因子（条件夏普）**：条件信息比打分 $\text{score}_{i,t}^{\text{sharpe}} = \frac{1}{5}\sum_{s=0}^4 \text{CSRankPct}(\hat{\mu}_{i,t}^{(s)} / \hat{\sigma}_{i,t}^{(s)})$。

### 4.2 伪代码

```python
# 1. 离线构建训练包 (exploration/build_pack.py, 经 MatrixAdapter 读 matrix, 不读 raw)
pack = build_alpha158_hs300_pack(start="2009-01-01", end="2026-08-17")
# 产出: X[T, D_max, 158] (当日截面标准化±3σ), Y_h5[T, D_max], Y_h20[T, D_max], mask[T, D_max]

# 2. 逐年滚动热启动训练 (exploration/train_dit.py, 云端 GPU, 满足 P14 断点续训)
for horizon in (5, 20):
    for year in range(2016, 2027):
        train_slice, val_slice, test_slice = split_by_model_year(pack, year, purge_gap=horizon)
        scale = fit_return_std(train_slice.Y)  # 仅用训练段
        for seed in (0, 1, 2, 3, 4):
            model = TokenWiseDiT(num_features=158, d_model=128, n_layers=4, n_heads=4)
            if year > 2016:
                model.load_state_dict(load_best_ckpt(horizon, year - 1, seed))  # 热启动
            train_ddpm_with_early_stop(model, train_slice, val_slice, scale, seed=seed)
            mu_s, std_s = sample_conditional_returns(model_ema, test_slice.X, test_slice.mask, M=500) * scale
            save_seed_preds(horizon, year, seed, mu_s, std_s)
    assemble_5seed_rank_ensemble(horizon)  # 写 rounds/r1/scores/{h5,h20}_{mean,sharpe}.parquet

# 3. 研究轮次 factor.py (BaseFactor 契约): 读取离线推理分数输出 T 日截面
def calc(data, *, data_meta=None):
    return score_T  # pd.Series(index=symbol)
```

### 4.3 时间对齐

- **T 时刻可见数据**: Alpha158 特征仅使用 `ann_date <= T` 的日线复权量价与停牌状态（T 日收盘后全部可见）；沪深300 成分取 `T` 日生效的聚源成分（`indate <= T < outdate`）；特征截面标准化与 $\pm 3\sigma$ 截尾严格在 `T` 日单日截面内部计算。
- **标签与隔离带**: 标签 $y_{i,t}^{(H)} = C_{t+H}^{\text{adj}}/C_{t+1}^{\text{adj}} - 1$ 仅用于训练与评估；每个模型年 $Y$ 的训练段末尾（$Y-2$ 年末前 $H$ 日）与验证段末尾（$Y-1$ 年末前 $H$ 日）均剔除，防止标签未来收益跨越到验证年或预测年。
- **缩放与热启动无前视**: 收益标准差 $s_{\text{train}}$ 仅在模型年 $Y$ 训练段计算；热启动权重来自模型年 $Y-1$（仅接触至 $Y-2$ 年末数据）。
- **输出截面**: `pd.Series(index=symbol, value=score_T)`，仅含 `T` 日有效沪深300 成分股，`T` 日收盘后可得，对应 `T+1` 收盘建仓（P13）。

### 4.4 口径歧义消融

| 歧义点 | 备选方案 | 选定方案 | 影响 | 来源 |
|---|---|---|---|---|
| 股票池形态 | A 原文固定 118 只训练期无缺失沪深300 股；B 每日动态沪深300 成分（padding mask 变长序列） | B | 消除幸存者偏差，与 PRISM-VQ 完全同池可比 | 用户 2026-12-09 裁定（替代 📖 p11） |
| 输入特征集 | A 原文通联 208 维量价（无清单，本地库不对应）；B Qlib Alpha158（158 维量价） | B | 可复现且与 PRISM-VQ 变种一输入严格一致 | 用户 2026-12-09 裁定（替代 📖 p11） |
| 预测周期与下游形态 | A 原文次日 1 日收益 + 日频均值-方差/CVaR 优化；B 5日/20日远期收益 + 扩散均值/风险调整打分 | B | 适配平台周度/月度千 1.5 评价口径，分离模型预测力与组合优化 | 用户 2026-12-09 裁定 |
| 训练滚动方式 | A 原文 2017–2023 单次切分测 15 个月；B 2010–2026 逐年滚动热启动（0–4 五种子） | B | 扩展样本外至 11 年，避免单年风格偶然性 | 用户 2026-12-09 裁定 + 知识库 DL 铁律 |
| 扩散目标量级缩放 | A 原值收益直接加标准高斯噪声；B 除以训练期收益率标准差缩放到单位方差，采样后逆缩放 | B | 防止 $10^{-2}$ 小量级收益被 $\mathcal{N}(0,1)$ 噪声淹没；单调性与一二阶矩比严格保持 | `[假设]` 工程必需 |
| 反向采样器选择 | A 完整 1000 步 DDPM；B 50 步随机 DDIM ($\eta=1.0$，保留随机性以估计 $\hat{\sigma}$) | B（单年对照校验与 A 截面相关 $\ge 0.98$） | 推理提速 20 倍；若校验发现 $\hat{\sigma}$ 显著失真则退回 DDPM/增大步数 | `[假设]` 待 construct/r1 量化校验 |
| DiT 核心超参 (`d_model, L, lr`) | 原文未披露，仅称网格搜索 | 初版 `d_model=128, L=4, heads=4, lr=3e-4`，**并在验证年做 3 轮验证集调参确认** | 决定模型容量与抗过拟合边界 | `[假设]` + 知识库自设超参三轮调参铁律 |
| 置换等变性（位置编码） | A 按股票代码加固定位置编码；B **不加位置编码**（每只股票身份仅由其当日因子 $x_{i,t}$ 表达） | B | 动态成分股入出池无索引错位，符合截面金融对称性 | 📖 p9-10（原文 Fig 1 无股票位置编码） |

### 4.5 代码方向声明

| 场景 | SPEC 方向 | pandas/numpy 默认 | 代码声明 |
|---|---|---|---|
| 主因子打分（条件均值） | 分数高 = 条件期望收益高，做多高分 | — | `direction="high"` |
| 风险调整打分（条件夏普） | 分数高 = 条件均值/标准差高，做多高分 | — | `direction="high"` |
| 截面秩集成 | 秩高 = 预测值大 | 升序 | `rank(pct=True, ascending=True)` |
| 标签时序 | T 日信号 → T+1 收盘至 T+H 收盘收益 | 当期 | `close_adj.shift(-H) / close_adj.shift(-1) - 1` |
| 停牌/无效掩码 | 1 = 有效参与注意力与损失，0 = 屏蔽 | PyTorch `key_padding_mask` 中 `True` 表示屏蔽 | `key_padding_mask = ~valid_mask.bool()` |

## 5 数据合约

### 5.1 Dependency 声明

> 离线训练包由 `exploration/build_pack.py` 经 `MatrixAdapter` 读取下列 matrix 生成（绝不直读 raw）。研究轮次 `factor.py` 读取对应轮次打分文件。

| field | matrix_name | window | 频率 | PIT 口径 | 缺失处理 | 特殊选项 | 来源 |
|---|---|---:|---|---|---|---|---|
| `open` / `high` / `low` / `close` | `ricequant_cn_eq_stock_quote_1d_{open,high,low,close}` | 80 | D | ann_date<=T | 停牌置空 | 原始价（覆盖 2000-01-04 ~ 2026-12-02） | 📖 Alpha158 |
| `adj_factor` | `ricequant_cn_eq_stock_quote_1d_adj_factor` | 80 | D | ann_date<=T | — | 后复权价 = 原始价 × 复权因子；也用于标签与回测 | 📖 Alpha158 / 回测 |
| `volume` | `ricequant_cn_eq_stock_quote_1d_volume` | 80 | D | ann_date<=T | 停牌/零量置空 | 复权量 = 原始量 ÷ 复权因子 | 📖 Alpha158 |
| `total_turnover` | `ricequant_cn_eq_stock_quote_1d_total_turnover` | 1 | D | ann_date<=T | 零量置空 | VWAP = 成交额/成交量 × 复权因子 | 📖 Alpha158 |
| `suspended` | `ricequant_cn_eq_stock_quote_1d_suspended` | 1 | D | ann_date<=T | NaN = 未停牌 | 停牌日行情置空（覆盖 2000-01-14 ~ 2026-12-02） | `[实现]` |
| `hs300_member` | `gild_cn_eq_stock_universe_1d_hs300_member` | 1 | D | 生效日 as-of | 0 = 非成分 | 每日沪深300 动态成分掩码（2000-01-04 ~ 2026-08-17） | 用户裁定 |
| `benchmark_close` | `ricequant_cn_eq_index_quote_1d_close` | — | D | ann_date<=T | — | `000300.XSHG` 收盘价（2005-01-03 ~ 2026-12-02） | `[默认]` backtest |
| `tradeable` | `ricequant_cn_eq_stock_universe_1d_all_market_member` | — | D | ann_date<=T | — | 可交易标的池 | `[默认]` backtest |
| `st` | `ricequant_cn_cs_st` | — | D | ann_date<=T | NaN = 非 ST | ST 剔除（2005-01-04 ~ 2026-12-03） | `[默认]` backtest |
| `limit_up` / `limit_down` | `ricequant_cn_eq_stock_quote_1d_limit_up` / `ricequant_cn_eq_stock_quote_1d_limit_down` | — | D | ann_date<=T | — | 涨跌停校验 | `[默认]` backtest |
| `barra_style` | `mkt_cn_eq_stock_barra_cne5_1d_{beta,momentum,size,earnings_yield,residual_volatility,growth,book_to_price,leverage,liquidity,non_linear_size}` | 1 | D | biz_date<=T-1（滞后 1 日） | 缺失不参与回归 | 风格归因与中性后 RankIC 诊断（覆盖至 2026-08-17） | `[历史经验]` |

### 5.2 Mask 声明

| mask 名 | 用途 | matrix 字段 | rule | value | applies_to | 备注 |
|---|---|---|---|---|---|---|
| `hs300` | 仅对当日有效沪深300 成分股训练与出分 | `gild_cn_eq_stock_universe_1d_hs300_member` | `eq` | `1` | 训练包掩码 + 打分输出 | 离线训练包与推理掩码实现，回测端经 `target_universe` 对齐 |

### 5.3 数据源切换对照

| 原研报数据 | 原字段 | 实际数据源 | 实际字段 | 语义差异 | 影响评估 |
|---|---|---|---|---|---|
| Wind 沪深300 日收益 | 固定 118 只成分股日收益 (2017–2025) | 米筐日线 + 聚源沪深300 动态成分 | `ricequant_cn_eq_stock_quote_1d_close` × `adj_factor` + `gild_cn_eq_stock_universe_1d_hs300_member` | 动态全成分覆盖 2010–2026，消除幸存者偏差 | 高（更贴近实盘且可直接对标 PRISM-VQ） |
| Datayes (通联) 因子库 | 208 个日频量价因子（原文未附清单） | 米筐日线重构 Qlib Alpha158 | 158 个日频量价因子（K 线+滚动价量） | 均属纯日频量价因子，维数 208→158，具体算子集合不同 | 中高（因此不直接对账原文绝对收益数字，改与同输入 PRISM-VQ 与岭回归基线横向对标） |

### 5.4 字段语义验证记录

| matrix | sample | raw 对照 | 判定 | 备注 |
|---|---|---|---|---|
| `gild_cn_eq_stock_universe_1d_hs300_member` | 已读 `.md`（2000-01-04 ~ 2026-08-17） | 聚源 `indate <= T < outdate` 半开区间 | ✅ | 与 `prism_vq_research` 复用同一 matrix |
| `ricequant_cn_eq_stock_quote_1d_{open,high,low,close,volume,total_turnover,adj_factor}` | 已读 `.md`（2000-01-04 ~ 2026-12-02） | 未复权原始价 + 复权因子 | ✅ | 与 `prism_vq_research` 同源同式 |
| `ricequant_cn_eq_stock_quote_1d_suspended` / `ricequant_cn_cs_st` | 已读 `.md` | 仅含事件行，缺失=正常 | ✅ | 消费端按 `.md` 说明处理 NaN |
| `mkt_cn_eq_stock_barra_cne5_1d_beta` | 已读 `.md`（2000-01-04 ~ 2026-08-17） | MSCI CNE5 暴露，日度须滞后 1 日 | ✅ | 仅用于回测风格归因，不进模型输入 |

## 6 因子集声明

| 类名 | factor_code | factor_name | category | frequency | origin | 上游依赖 | 下游消费方 | 备注 |
|---|---|---|---|---|---|---|---|---|
| `Factor` | `FACTOR_DIFF_DIT_MEAN` | `因子条件扩散 Transformer 打分 (条件均值, H=5)` | `other` | `D` | `research_replication` | — | — | 主因子（周度标签 5 日，5 种子条件均值秩集成） |
| `FactorSharpe` | `FACTOR_DIFF_DIT_SHARPE` | `因子条件扩散 Transformer 打分 (条件夏普, H=5)` | `other` | `D` | `research_replication` | — | — | 风险调整因子（同次采样 $\hat{\mu}/\hat{\sigma}$ 秩集成） |
| `FactorH20Mean` | `FACTOR_DIFF_DIT_H20_MEAN` | `因子条件扩散 Transformer 打分 (条件均值, H=20)` | `other` | `D` | `research_replication` | — | — | 月度标签 20 日变体（与 H=5 交叉验证月频持有效果） |
| `FactorH20Sharpe` | `FACTOR_DIFF_DIT_H20_SHARPE` | `因子条件扩散 Transformer 打分 (条件夏普, H=20)` | `other` | `D` | `research_replication` | — | — | 月度标签 20 日风险调整变体 |

## 7 Backtest参数表

### 7.1 score 计算参数 (FactorRunner.run_many)

| 参数 | 当前值 | 是否非默认/必填 | 来源 | 影响 | 备注 |
|---|---:|---|---|---|---|
| `start` | `2016-01-04` | 必填 | 用户 2026-12-09 裁定（对齐 PRISM-VQ r2） | 样本外打分起点 | 覆盖 2016–2026 共 11 个模型年 |
| `end` | `2026-08-17` | 必填 | 沪深300 成分与 Barra 数据末端 | 样本外打分终点 | 主对比窗另报 `2016-01-04 ~ 2025-12-31` 对齐 PRISM-VQ |
| `universe` | `hs300` | 非默认, 必填 | 用户 2026-12-09 裁定 | 仅输出当日沪深300 成分 | 聚源成分表 |
| `close_field` | `ricequant_cn_eq_stock_quote_1d_close` | 建议显式 | `[默认]` | 日期/标的对齐 | 见 SPEC.5.1 |
| `adj_factor_field` | `ricequant_cn_eq_stock_quote_1d_adj_factor` | 建议显式 | `[默认]` | 复权口径 | 见 SPEC.5.1 |

### 7.2 标准 Backtest 参数 (FactorScoreBacktestParams)

> 主回测口径采用 **周度调仓 (`week_end`, 5 日) + 沪深300 域内等权基准 (`equal_weight`)**；月度调仓 (`month_end`, 21 日) 与沪深300 价格指数基准 (`000300.XSHG`) 扩展对标见 SPEC.7.5。

| 参数 | 当前值 | 默认值 | 是否非默认/必填 | 来源 | 影响 | 备注 |
|---|---:|---:|---|---|---|---|
| `rebalance_mode` | `week_end` | `month_end` | 必填 | P13 周度 + 主标签 5 日 | 信号生成与调仓节奏 | 周末出信号，下周首个交易日收盘调仓；月度扩展见 SPEC.7.5 |
| `rebalance_period` | `5` | `5` | 必填 | 用户裁定 + P13 | 收益评价窗口 | 月度版 21 日见 SPEC.7.5 |
| `entry_lag` | `1` | `1` | 建议显式 | P13 | T+1 收盘建仓 | — |
| `n_groups` | `10` | `10` | 建议显式 | `[平台口径]` | 十分组 | 另报 20 组（标准因子六件套） |
| `direction` | `high` | `high` | 建议显式 | SPEC.4.5 | 高分做多 | — |
| `universe` | `hs300` | `None` | 必填 | 用户裁定 | 回测股票池 | 聚源成分表，须显式传 `target_universe` |
| `benchmark` | `equal_weight` | — | 必填 | 知识库回测铁律 | 超额基准 | 域内等权去基准分红差；`000300.XSHG` 价格指数对照见 SPEC.7.5 |
| `benchmark_field` | `ricequant_cn_eq_index_quote_1d_close` | `None` | 必填 | `[默认]` | 基准收盘 | 跑 `000300.XSHG` 对照时使用 |
| `start` | `2016-01-04` | `None` | 必填 | 用户裁定 | 回测起点 | 同时报 `2018-01-02 ~ 2025-12-31` 对齐 PRISM-VQ r5 |
| `end` | `2026-08-17` | `None` | 必填 | 数据末端 | 回测终点 | 本机执行回测（遵循云端 06-30 后过期避坑规则） |
| `winsorize_sigma` | `None` | `3.0` | 必填 | SPEC.7.2.1 | 显式不做 | 打分已是 5 种子截面百分位秩 |
| `standardize` | `rank_pct` | `rank_pct` | 必填 | `[默认]` | 评价层截面排序 | 对秩幂等 |
| `neutralize_industry` | `false` | `false` | 建议显式 | 📖 原文不中性化 | — | 另在归因报告单列 Barra 风格中性后 RankIC |
| `exclude_st` | `true` | `true` | 必填 | `[平台口径]` | — | — |
| `exclude_suspended` | `true` | `true` | 必填 | `[平台口径]` | — | — |
| `exclude_untradeable` | `true` | `true` | 建议显式 | `[平台口径]` | — | — |
| `min_listing_days` | `None` | `365` | 必填 | 对齐 PRISM-VQ | 沪深300 成分本身成熟 | — |
| `engine` | `lightbacktest` | `rqalpha` | 必填 | `[假设]` 研究轮次快速评估 | — | 确认有效后复核 `realistic` 约束 |
| `use_flat_rate_cost` | `true` | `true` | 建议显式 | P13 | 单边千 1.5（双边千 3） | 严于原文买 7.5bp/卖 12.5bp |
| `barra_fields` | `mkt_cn_eq_stock_barra_cne5_1d_{beta,momentum,size,earnings_yield,residual_volatility,growth,book_to_price,leverage,liquidity,non_linear_size}` | `None` | 必填 | `[历史经验]` | 十维风格归因 | — |
| `close_field` | `ricequant_cn_eq_stock_quote_1d_close` | 同左 | 建议显式 | `[默认]` | — | — |
| `adj_factor_field` | `ricequant_cn_eq_stock_quote_1d_adj_factor` | 同左 | 建议显式 | `[默认]` | — | — |

### 7.2.1 截面处理阶段声明 (防重复处理)

| 操作 | factor post_process 阶段 | backtest preprocess 阶段 | 处理域/样本池 | 是否重复 | 结论 |
|---|---|---|---|---|---|
| winsorize | 否（模型输入已在当日截面 $\pm 3\sigma$ 截尾） | `winsorize_sigma=None` | 沪深300 | 否 | 显式不做 |
| standardize | 否（5 种子集成时已做截面百分位秩） | `standardize=rank_pct` | 沪深300 | 幂等（秩的秩不变） | 仅评价排序 |
| neutralize | 否 | `neutralize_industry=false` | 沪深300 | 否 | 显式不做（风格中性 IC 放诊断表） |

### 7.3 legacy 参数换算记录

| 原报告写法 | 换算为 Backtest 参数 | 依据 | 备注 |
|---|---|---|---|
| 次日收益 $R_{t+1}$ 日频调仓（📖 p11） | `entry_lag=1`, `rebalance_period=5/21`, `rebalance_mode=week_end/month_end` | 用户 2026-12-09 裁定 + P13 | 改为周度与月度选股因子评价 |

### 7.4 runtime / artifact inputs (模型类因子必填)

| 参数 | 当前值 | 是否必填 | 来源 | 影响 | 备注 |
|---|---:|---|---|---|---|
| `training_mode` | `train_and_infer` | 必填 | `[实现]` | 离线训练后推理 | 训练与采样推理均在 GPU 离线完成 |
| `runtime_env` | `aliyuncs` (`aqh-gpu` 整卡队列，先过本机合成冒烟) | 必填 | `[平台规范]` | 执行环境 | 回测一律回本机执行 |
| `artifact_inputs` | `rounds/r1/checkpoints/h{5,20}/y{2016..2026}_s{0..4}.pt`, `rounds/r1/scores/h{5,20}_{mean,sharpe}.parquet` | 必填 | `[记录]` | 权重与打分落点 | 重型产物落 `/lakebase/panyue/aqh/`，不入 git |
| `required_env` | — | — | `[记录]` | 仅依赖 `torch/numpy/pandas/pyarrow` | — |
| `notes` | 严格满足 P14：全 GPU 训练、每 epoch 原子写 resume checkpoint（含 RNG 与 EMA 状态）、重启自动续训；支持多卡按 `(horizon, seed)` 独立热启动链并行 | 必填 | P14 + `[历史经验]` | — | — |

### 7.5 扩展双轨回测口径（月度与沪深300 价格指数对标）

> 其余参数同 SPEC.7.2（沪深300 动态池、单边千 1.5、T+1 收盘、lightbacktest、十风格归因），用于同时完成月频持有检验与 PRISM-VQ r2/r5 同口径横向对照：

| 对照项 | `rebalance_mode` | `rebalance_period` | `benchmark` | 对比窗 | 目的 |
|---|---|---:|---|---|---|
| 月度域内等权 | `month_end` | 21 | `equal_weight` | 2016-01-04 ~ 2026-08-17（及 2018 起 20 相位均值） | 对标 PRISM-VQ r5 月度公募口径，同时检验 H=5 与 H=20 标签谁在月频更强 |
| 周度/月度沪深300 价格指数 | `week_end` / `month_end` | 5 / 21 | `000300.XSHG` | 2016-01-04 ~ 2025-12-31 | 无缝对标 PRISM-VQ r2 历史报表 |

## 8 Backtest预期

### 8.1 终态预期

> 原文未报告 RankIC 与十分组收益，本节参照同输入同池的 `prism_vq_research` r2 实证（沪深300 周度 RankIC 0.078 / 扣费年化超额 +18.6~20.3%；月度年化超额 +10.7~14.8%）设定合理预期与对照门槛。

| 指标 | 预期范围 | 来源 | 备注 |
|---|---:|---|---|
| 日度 RankIC（5 日标签，2016–2025 沪深300） | `0.035 ~ 0.080` | `[假设]` 参照 PRISM-VQ r2 (`0.078`) 与 Alpha158 静态横截面下界 | 因 DiT 无 20 日序列编码器，合理区间下探至 0.035 |
| RankIC 胜率（日度） | `58% ~ 70%` | `[假设]` 模型层四判据之一 | — |
| 十分组单调性 $\rho$ | `>= 0.70` ($p < 0.05$) | `[假设]` 模型层四判据之一 | — |
| 周度十分组多空年化（扣单边千 1.5） | `10% ~ 35%` | `[假设]` | — |
| 月度第 10 组相对沪深300 等权年化超额（扣费） | `3% ~ 12%` | `[假设]` 参照 PRISM-VQ r2/r5 (`6% ~ 11.5%`) | 重点考察与 PRISM-VQ 打分相关性（期望 $< 0.75$）及合成增量 |
| **过优异常线** | 日度 RankIC > `0.10` 或 RankICIR > `0.80` 或周度十分组多空年化 > `60%` | `[历史经验]` `pt_severity_rankic_leakage_check_pending` | 命中即停，强制执行前视泄漏审计 |

### 8.2 中间验证锚点

| 锚点 | 原文值 | 来源 | 对应产物/metric | 备注 |
|---|---|---|---|---|
| A1 去噪训练损失收敛 | 收敛至低噪声误差，单次训练约 20 分钟 (A30) | 📖 p11 §4.1 | `train_loss / val_loss` 曲线 | 确认扩散模型正常学会条件分布而非退化到零均值 |
| A2 生成分布一二阶矩合理性 | 生成样本可估计真实均值与协方差结构 | 📖 p12 §4.2 | `sample_std / realized_std` 比率应落 `0.5 ~ 1.5` | 防扩散采样坍缩或发散 |
| A3 DDIM 50 步 vs DDPM 1000 步一致性 | — (`[假设]` 工程加速校验) | SPEC.4.4 | 单年（2024）两采样器产出条件均值截面秩相关 `>= 0.95` | 低于 0.95 则调高步数 |
| A4 同输入线性基线对照 | — (`[假设]` 知识库对照铁律) | 知识库 DL 铁律 | 同 158 特征截面岭回归 RankIC 参照 | 检验扩散 Transformer 相对线性回归的真实非线性增量 |
| A5 原文日频组合参考锚（不可直比） | 日夏普 `0.092` (均值-方差, 2024-01~2025-04, 118 股, 买7.5bp/卖12.5bp) | 📖 p15 表3 | `unmatched`（股票池/输入/频率均已按用户裁定改造） | 仅作量级背景留档 |

## 9 前视偏差清单

- [ ] **公告日 PIT 与特征可见性**: Alpha158 所有价格/成交量/成交额与复权因子严格满足公告日 PIT（`ann_date <= T`）；停牌日置空，不使用未来收盘填充。
- [ ] **截面标准化范围**: 每日特征标准化、$\pm 3\sigma$ 截尾、缺失填 0 严格在单日 `T` 当期沪深300 成分股截面内计算，不跨日期。
- [ ] **沪深300 成分 PIT**: 每日成分掩码取聚源 `gild_cn_eq_stock_universe_1d_hs300_member`（按生效日 `indate <= T < outdate`），杜绝用期末成分倒推全历史。
- [ ] **标签与隔离带**: 收益标签 $C_{t+H}^{\text{adj}}/C_{t+1}^{\text{adj}}-1$ 仅用于训练与评估；训练段与验证段末尾均剔除 $H$ 个交易日，防止未来收益跨段泄漏。
- [ ] **收益缩放统计量**: 扩散目标缩放标准差 $s_{\text{train}}$ 严格在各模型年训练段内拟合，验证年与预测年只沿用。
- [ ] **热启动因果性**: 模型年 $Y$ 热启动权重仅取自模型年 $Y-1$（其训练仅至 $Y-3$ 年末、早停验证仅至 $Y-2$ 年末），不接触 $Y-1$ 或 $Y$ 预测信息。
- [ ] **验证年调参边界**: DiT 架构自设超参（`d_model / n_layers / lr`）的三轮调参严格在验证年评估，严禁触碰测试年挑选超参。
- [ ] **Barra 归因滞后**: 风格归因中 Barra CNE5 暴露严格滞后 1 个交易日（`biz_date <= T-1`），且不进入模型输入。
- [ ] **过优异常线门控**: 任一轮次命中 `RankIC > 0.10` 或多空年化 `> 60%` 立即停下做泄漏核查。

## 历史经验

> 检索协议：`ExperienceRetriever.retrieve("panyue", phase="spec", concern="deep learning cross-sectional factor diffusion Alpha158 CSI300 warm start single_stage")`，共命中 5 条条目（其中 3 条适用于单阶段深度模型训练并已内联注入，2 条多阶段条目不适用）。

| 标签 / 文件 | 类别 | 注入位置 | 建议与落地方式 |
|---|---|---|---|
| `ml_epoch_resume_checkpoint.md` | 工程/训练 | SPEC.7.4 | 每 epoch 原子写中继 checkpoint（含模型、EMA、优化器、RNG 状态），中断从最近轮续训而非从头 |
| `ml_multi_device_dag_training.md` | 工程/并行 | SPEC.7.4 | 多卡并行采用共享文件系统原子锁协调，锁标识包含主机与进程唯一 ID，按 `(horizon, seed)` 独立热启动链调度 |
| `pt_severity_rankic_leakage_check_pending.md` | 审计/防泄漏 | SPEC.8.1 / SPEC.9 | 显式设置过优异常线（`RankIC > 0.10` 或多空年化 `> 60%`），命中即停做泄漏审计 |
| `pt_multistage_warmup_layer.md` | 架构 | —（不适用） | 本项目判定为 `single_stage`，未触发多阶段预热层 |
| `pt_multistage_execution_calendar_truncation.md` | 架构 | —（不适用） | 本项目判定为 `single_stage`，未触发多阶段日历截断 |
