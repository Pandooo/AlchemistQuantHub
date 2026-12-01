# SPEC — maple_research

> **用途**: 人与助理在动代码之前对齐逻辑的合约文件。
>
> **BaseFactor 注册字段 (必填)**:
> - **factor_code**: `MAPLE_HS300`
> - **factor_name**: `MAPLE 多 alpha 列表排序打分 (沪深300)`
> - **author**: `panyue`
> - **version**: `0.1.3`
> - **category**: `other`
> - **market**: `CN_STOCK`
> - **frequency**: `D`
> - **description**: `单模型一次训练生成 24 个低相关 alpha (极端排名加权列表排序 + 相关性惩罚), 合成后预测沪深300 成分未来 5 日收益排序`
>
> **SPEC 独有字段**:
> - **来源类型**: `research_replication`
> - **来源报告**: `MAPLE (Den, Chen, Vincent, Chang; 永丰金控 / 政治大学, arXiv 2026)`
> - **文献ID**: `2607.24131`
> - **因子族**: `—`
> - **风格预分类**: `深度学习量价 / 截面列表排序 / 多 alpha 集成`
> - **架构路径**: `single_stage`
> - **架构依据**: `日线开高低收量 → 8 个滚动特征 (20 日 × 8) → 时间编码器 (2 层因果 Transformer) → 统一预测头 (个股内部 MLP + 股票间注意力, 在预测空间相加) 一次输出 24 个 alpha → 离线训练、每日截面打分; 24 个 alpha 是同一模型的输出, 不单独评估, 不满足 matrix_derived 三条件, 故单阶段`

## 1 来源

- **报告标题**: MAPLE: Efficient and Diverse Multi-Alpha Generation for Portfolio Construction
- **中文名**: MAPLE (多 alpha 位置感知列表排序集成)
- **文献ID**: 2607.24131 (arXiv cs.LG, 2026-07-27; 已入文献池 `.data/literature/docs/arxiv/2607.24131.pdf`)
- **作者/机构**: Yu-Chen Den, Kuan-Yu Chen (永丰金控, 并列一作), Kendro Vincent (政治大学), Tien-Hao Chang (永丰金控)
- **地址**: https://arxiv.org/abs/2607.24131 ; **原文未给代码地址, 网上未找到官方实现** (2026-11-30 检索), 本研究按正文、附录与算法伪代码从零实现
- **复现起止时间**: 2007-10-01 (特征预热) / 2008-01-01 (训练起) ~ 2026-08-17 (沪深300 成分数据末端)
- **依赖报告**:
  | doc_id | 标题 | 依赖内容 | 影响章节 | 已读状态 |
  |---|---|---|---|---|
  | 2603.16985 | Integrating Inductive Biases in Transformers via Distillation for Financial Time Series Forecasting (TIPS, 同一作者, KDD 2026) | MAPLE 原文写明数据集构造沿用前作 [7]: 8 个特征 = 5 个按 20 日滚动标准化的开高低收量 + 3 个均线偏离; 回看窗口 20 日; 评估协议 (前 k 只 softmax 加权、W 个调仓相位、不计费) | SPEC.3 / SPEC.4.1 / SPEC.7.2.2 | 已读附录 A.1–A.4 与 Algorithm 1 |
  | — | MASTER / AlphaMix / RankLSTM 等 (原文 [13][33][42]) | 原文称数据集构造 "following prior works", 具体口径已由 TIPS 附录给全 | — | 无直接参数影响 |
- **关键章节摘录**:
  - 第2页 (§2.1): 组合构建 = 截面排序学习, 目标为 q 日未来收益; 每个交易日选模型打分前 k 只做多
  - 第2–3页 (§2.2, §3.1): 时间编码器逐股独立处理时间轴, 取末步隐状态 H ∈ R^{S×D}; 默认 2 层因果掩码 Transformer
  - 第3页 (§3.1, 式 1–5): H 先过 LayerNorm; 个股内部路径 = 两层 ReLU MLP 输出 Nα 个预测, 隐层 ⌊D·Nα/8⌋; 股票间路径 = 沿股票轴的多头注意力, 每个 alpha 一个头 (头数 = Nα), W_Q/W_K: D→⌊2·D·Nα/8⌋, W_V: D→Nα; 两条路径在预测空间相加 Ŷ = Ŷ_intra + Ŷ_inter
  - 第3–4页 (§3.2, 式 6–7, Algorithm 1): 全局 Spearman 列表损失 (可微秩替代 φ) + 极端排名加权 Spearman: 每个 alpha 有可学的锐度 ξ>0 与尺度 γ∈(0,1), 权重按真实收益的排名位置计算, 覆盖修正 C = 1 + 2δ/S
  - 第4页 (§3.3, 式 8–10): 多样性正则 = alpha 两两秩相关绝对值的均值; 总损失 L = L_spr + L_ext + λ·L_div, λ = 0.1; 推理时每个 alpha 各自组合, 组合收益等权平均
  - 第5页 (§4.1): 沪深300 (295 只)、中证500 (514 只)、日经225、标普500; 训练 2008–2019、验证 2020、测试 2021–2024
  - 第6页 (表1): 沪深300 夏普 1.851 / Calmar 2.062; 参数量 186,480; 每轮训练 3.60 秒
  - 第6页 (表2): 消融 (四市场平均) — 单 alpha 基线夏普 1.402; 全模型 (Nα=24) 夏普 1.690 / Calmar 2.175
  - 第11页 (附录 A.1): 特征与标签公式 (见 SPEC.4.1); q = 5
  - 第11页 (表5, 表6): Transformer 隐层 64、2 层、前馈 256、8 头、丢弃 0.1、ReLU; Nα = 24; ξ 初值 10、γ 初值 0.8; λ = 0.1; 注意力丢弃 0.1
  - 第11页 (附录 A.3): 100 轮; 每步 64 个交易日、累积 4 步 (有效批 256); AdamW 学习率 1e-3、权重衰减 1e-5、梯度裁剪 1.0; 种子 {0,1,2,3,4}; 每个种子按验证期年化收益选 checkpoint, 报告 5 个种子的平均
  - 第11–12页 (附录 A.4, Algorithm 2): 每个 alpha 选打分前 k=5 只, softmax(打分) 加权; 持有与调仓间隔 W = 5; 5 个调仓相位分别算指标再平均; 各 alpha 子组合收益等权平均; 年化 = 252 × 日均, 回撤按累加收益序列
  - 第12页 (附录 C.1, 表7): 沪深300 费率买 0.006% / 卖 0.056%; 计费后沪深300 夏普 1.786 / Calmar 1.990
- **暂停推进**: 是 (已归档)
- **暂停原因**: 用户 2026-12-01 裁定归档, 不跑原文同口径对照、不入 standard
- **是否废弃**: 是
- **废弃原因**: r1 效果不及现有 PRISM-VQ: 周度前 10% 相对沪深300 年化超额 +11.2% (PRISM-VQ +20.3%), 回撤 −52.5% (PRISM-VQ −27.2%), 2021–2024 熊市失效; 24 个 alpha 相关逐年塌缩到 0.95, 多 alpha 卖点在后半段不成立; 原文口径夏普 0.34 对不上 1.85。代码、报告与云上 checkpoint 留档

## 2 经济逻辑

- **市场低效来源**: 截面收益受短期量价模式驱动 (反转、动量、量价背离), 单一深度模型的打分集中在少数模式上, 风格切换时容易整体失效。MAPLE 借鉴传统 alpha 挖掘 "多个低相关信号合成" 的思路: 同一模型同时输出 24 个 alpha, 用相关性惩罚逼它们学到不同的排序依据, 再在组合层等权合成, 降低集中暴露。极端排名加权让每个 alpha 把学习集中在决定多头组合的头部排名上, 而不是去拟合整个截面。
- **为何持续**: 量价模式随市场状态漂移, 需要持续重估; 多 alpha 分散使任何单一模式失效时损失有限。A 股短期量价效应 (散户占比高、过度反应) 长期存在。
- **失效条件**: ① 沪深300 大盘股截面离散度低, 头部 5–10% 的区分难度高于中小盘; ② 多样性正则只能在同一标签、同一特征集上去相关, 当所有 alpha 共同依赖的量价模式整体失效时分散无效 (原文 §7 自述); ③ 逐年热启动可能让模型停留在上一年的解附近 (PRISM-VQ r3 已观察到热启动阶段一第 3–5 轮即到最优)。

## 3 参数词汇表

| 参数 | 含义 | 单位 | 当前值 | 约束 | 来源 |
|---|---|---:|---:|---|---|
| `universe` | 训练与打分股票池: 当日沪深300 成分 | — | 沪深300 (聚源成分, 按生效日) | 当日成分 | 📖 p5 §4.1 (用户 2026-11-30 选定只做沪深300) |
| `seq_len` | 输入回看窗口 | 交易日 | `20` | =20 | 📖 TIPS p11 附录 (20-day lookback) |
| `num_features` | 每日输入特征数 | 个 | `8` | =8 | 📖 p5 §4.1 / p11 A.1 |
| `zscore_window` | 开高低收量的滚动标准化窗口 | 交易日 | `20` (含当日) | =20 | 📖 p11 A.1 |
| `ma_windows` | 均线偏离特征的均线长度 | 交易日 | `5, 10, 20` | — | 📖 p11 A.1 |
| `label_horizon` | 标签: C_{t+5}/C_t − 1 (当日收盘起) | 交易日 | `5` | — | 📖 p11 A.1 (用户 2026-11-30 选定照原文) |
| `num_alphas` | 一次输出的 alpha 个数 Nα | 个 | `24` | — | 📖 p11 表6 |
| `hidden_size` | 时间编码器隐层 D | — | `64` | — | 📖 p11 表5 |
| `encoder_layers` / `encoder_heads` | Transformer 层数 / 头数 | — | `2` / `8` | — | 📖 p11 表5 |
| `encoder_ffn` | Transformer 前馈维 | — | `256` (ReLU) | — | 📖 p11 表5 |
| `encoder_dropout` | Transformer 丢弃率 | — | `0.1` | — | 📖 p11 表5 |
| `intra_hidden` | 个股内部 MLP 隐层 | — | `384` (原文公式 ⌊D·Nα/8⌋ = 192 与参数量矛盾, 按参数量取 384) | 见 SPEC.4.4 | 📖 p6 表1 参数量 186,480 反推; 用户 2026-11-30 裁定 |
| `qk_dim` | 股票间注意力 W_Q/W_K 输出维 d_emb | — | `384` (= ⌊2·D·Nα/8⌋, 每头 16 维) | — | 📖 p3 式2 + p11 表6 |
| `v_dim` | W_V 输出维 (= 每头一个标量打分) | — | `24` | =Nα | 📖 p3 式2 |
| `attn_heads` | 股票间注意力头数 | — | `24` | =Nα | 📖 p3 + p11 表6 |
| `attn_dropout` | 股票间注意力丢弃率 | — | `0.1` | — | 📖 p11 表6 |
| `xi_init` / `gamma_init` | 极端排名权重的锐度 / 尺度初值 (每个 alpha 一对, 可学) | — | `10` / `0.8` | ξ>0, 0<γ<1 | 📖 p11 表6 |
| `rank_surrogate` | 可微秩替代 φ(x) = sigmoid(1.83·(x−均值)/(2·标准差+ε)) | — | 见左 | — | 📖 p4 Algorithm 1 |
| `diversity_weight` | 多样性正则权重 λ | — | `0.1` | — | 📖 p4 §3.3 |
| `max_epochs` | 每个模型年训练轮数 (不早停) | 轮 | `100` | — | 📖 p11 A.3 |
| `batch_days` / `grad_accum` | 每步交易日数 / 梯度累积步数 | — | `64` / `4` (有效 256 个交易日) | — | 📖 p11 A.3 |
| `optimizer` | AdamW 学习率 / 权重衰减 / 梯度裁剪 | — | `1e-3` / `1e-5` / `1.0` | — | 📖 p11 A.3 |
| `seeds` | 随机种子 | — | `0,1,2,3,4` | — | 📖 p11 A.3 |
| `ckpt_select` | checkpoint 选择: 每个模型年在 100 轮中取验证年 "原文口径年化收益" 最高的一轮 | — | 见左 | — | 📖 p11 A.3 |
| `rolling` | 逐年滚动: 模型年 Y 用 2008-01-01 至 Y−2 年末训练、Y−1 全年验证、预测 Y 全年; 2016–2026 共 11 个模型年 | — | 见左 | — | 用户 2026-11-30 裁定 (原文 📖 p5 §4.1 为一次训练) |
| `warm_start` | 逐年热启动: 2016 年从零训练; 之后每个种子的 Y 年模型从同种子 Y−1 年选中的 checkpoint 出发 (含 ξ、γ), 训练窗口全扩展, 优化器状态每年清零, 学习率与轮数不变 | — | 见左 | — | 用户 2026-11-30 裁定 "只热启动" (原文 📖 p11 A.3 无此设定); 窗口与优化器重置沿用 PRISM-VQ r3 惯例 |
| `purge` | 训练段与验证段末尾各剔除 5 个交易日 (其标签跨进下一段) | 交易日 | `5` | =label_horizon | 前视规避 [假设] |
| `ensemble_score` | 平台回测用的综合打分: 24 个 alpha × 5 个种子, 各自当日截面百分位秩的平均 | — | 见左 | — | [假设] 原文只在组合层合成 (p4 式10) |

## 4 因子定义

### 4.1 数学公式

**(一) 输入特征 x_{s,τ} ∈ R^8, τ = t−19..t** (O/H/L/C 为后复权价 = 原始价 × 复权因子; V = 原始成交量 ÷ 复权因子):
- 滚动标准化 5 个: 对 u ∈ {O, H, L, C, V}, z^u_τ = (u_τ − mean(u_{τ−19..τ})) / (std(u_{τ−19..τ}) + 1e−8) 📖 p11 A.1 + TIPS A.1 ("20-day rolling z-score")
- 均线偏离 3 个: 对 k ∈ {5, 10, 20}, m^k_τ = mean(C_{τ−k+1..τ}) / C_τ − 1 📖 p11 A.1
- 单个样本需要该股 t−38..t 共 39 个交易日的行情 (20 步窗口 × 20 日滚动)

**(二) 标签** y_{s,t} = C_{t+5} / C_t − 1 (C 为后复权收盘) 📖 p11 A.1; 只进训练损失与评估。

**(三) 时间编码器** (逐股独立) 📖 p3 + p11 表5:
  e_τ = Linear(8→64)(x_τ) + PE_τ (正弦位置编码) → 2 层 Transformer 编码器 (8 头、前馈 256、ReLU、丢弃 0.1, 因果掩码: τ 只看 ≤ τ) → 编码器末层 LayerNorm → 取末步 h_s ∈ R^64; H = [h_1..h_S] ∈ R^{S×64}

**(四) 统一预测头** (每个交易日对当日全部样本股一次前向) 📖 p3 式1–5:
  H̃ = LayerNorm(H)
  Ŷ_intra = Linear(384→24)(ReLU(Linear(64→384)(H̃)))
  Q = H̃W_Q, K = H̃W_K (64→384, 拆 24 头 × 16 维), V = H̃W_V (64→24, 每头 1 维)
  A^{(i)} = softmax(Q^{(i)} K^{(i)ᵀ} / √16) V^{(i)} (沿股票轴, 注意力权重丢弃 0.1), Ŷ_inter = [A^{(1)}, …, A^{(24)}] ∈ R^{S×24}
  Ŷ = Ŷ_intra + Ŷ_inter ∈ R^{S×24}

**(五) 损失** (每个交易日截面内计算, 再对一个批的交易日求平均) 📖 p3–4 式6–9 + Algorithm 1:
  φ(x) = sigmoid(1.83·(x − mean x)/(2·std x + ε)); φ̃ = (φ − mean φ) / (‖φ − mean φ‖₂ + ε)
  L_spr = −(1/24) Σ_i Σ_s φ̃(ŷ_i)_s · φ̃(y)_s
  极端排名权重: r_s = y 的降序名次 (最高者为 0), c = (S−1)/2, d_s = max(c − r_s, 0); δ_i = γ_i·c; z_s = sigmoid(ξ_i·(d_s − δ_i)); v_s^{(i)} = z_s / (max z + ε); C_i = 1 + 2δ_i/S
  L_ext = −(1/24) Σ_i C_i Σ_s φ̃(ŷ_i)_s · φ̃(y)_s · v_s^{(i)}
  L_div = (1/(24·23)) Σ_{i≠j} |Σ_s φ̃(ŷ_i)_s · φ̃(ŷ_j)_s|
  L = L_spr + L_ext + 0.1·L_div

**(六) 打分** — 每个模型年每个种子对预测年每个交易日的当日样本股输出 24 个 alpha;
  平台口径综合打分 score_{s,t} = 对 (24 个 alpha × 5 个种子) 的当日截面百分位秩取平均 `[假设]`;
  原文口径对账直接用每个 alpha 的原始打分 (SPEC.7.2.2)。score_t 在 t 日收盘后可得。

### 4.2 伪代码

```python
# 离线训练 (exploration/train_maple.py), 不在逐 bar calc 中训练
pack = build_pack()                                  # 后复权 O/H/L/C/V [日期, 股票] + 沪深300 成分 + 停牌; 特征在 GPU 上按需展开
for seed in (0, 1, 2, 3, 4):                         # 5 条热启动链互相独立, 可并行
    prev = None
    for Y in range(2016, 2027):
        model = MapleModel(seed) if prev is None else load(prev)   # 2016 从零, 之后承接上一年选中的 checkpoint
        opt = AdamW(model.parameters(), lr=1e-3, weight_decay=1e-5)  # 优化器每年重置
        best = None
        for epoch in range(100):
            for days in shuffle(train_days(Y)).batches(64):          # 每 4 步更新一次
                loss = mean(maple_loss(model(X[d]), y[d]) for d in days)
            ar = paper_protocol_AR(model, valid_days(Y))             # 验证年 Y−1, 原文口径, 不计费
            best = keep_if_better(best, model, ar)
        preds[seed, Y] = infer(best, test_days(Y))                    # (日期, 股票, 24)
        prev = best
score = mean_over(seeds, alphas)(cs_rank_pct(preds))                  # 平台口径综合打分

# factor.py (研究轮次): 读取上述打分文件, 输出 T 日截面
def calc(data, *, data_meta=None):
    return score_T   # pd.Series(index=symbol)
```

### 4.3 时间对齐

- T 时刻可见数据: 特征只用 T 日及以前的行情 (T 日收盘后); 成分用 T 日生效的沪深300 成分 (聚源按生效日)
- 标签 C_{T+5}/C_T − 1 只进训练与评估。平台回测 T 日出信号、T+1 日收盘建仓 (P13), 标签中 T→T+1 这段收益实际吃不到 (用户 2026-11-30 知悉并选定照原文)
- 输出截面: `pd.Series(index=symbol, value=score_T)`, 只含 T 日沪深300 成分

### 4.4 口径歧义消融

> 原文未公开代码; 原文正文与附录、伪代码、前作 TIPS 附录为事实源。正文自相矛盾或未写的点列在下表。

| 歧义点 | 备选方案 | 选定方案 | 影响 | 来源 |
|---|---|---|---|---|
| **个股内部 MLP 隐层** | A 正文与表6 公式: ⌊D·Nα/8⌋ = 192; B 按表1 参数量 186,480 反推: 隐层 384 + 一处额外 LayerNorm (编码器末层归一化或头内第二个 LayerNorm), 且 ξ/γ 不计入模型参数 | B, 额外 LayerNorm 取编码器末层 (`[假设]` 两处参数量相同; 用户 2026-11-30 裁定) | 个股内部路径容量翻倍, 影响两条路径的相对强弱 (原文 §5.1 的核心机制) | 📖 p3 式1 + p11 表6 vs p6 表1; 本研究枚举 (见下方说明) |
| 特征标准化方式 | A 每个时间步各用自己过去 20 日的均值/标准差 (滚动); B 整个 20 步窗口用同一组统计量 | A | 每个样本需 39 日行情 | 📖 TIPS p11 A.1 "20-day rolling z-score" |
| 标准差 | A 样本标准差 (ddof=1); B 总体 | A `[假设]` | 20 个值中任一值的 |z| ≤ 19/√20 ≈ 4.25, 天然有界 | [假设] |
| 位置编码 | A 正弦 (不计参数); B 可学习 | A | 参数量反推只在 A 下对得上 | 本研究枚举 |
| Transformer 归一化位置 | A PyTorch 默认后置归一化; B 前置 | A `[假设]` | 结构细节 | [假设] |
| 注意力丢弃位置 | 表6 "Dropout 0.1" 列在股票间注意力下 → 作用于注意力权重 | 注意力权重 | 小 | 📖 p11 表6 + [假设] |
| ξ、γ 的约束实现 | ξ = softplus(θ) (初值 10), γ = sigmoid(θ) (初值 0.8) | 见左 `[假设]` | 原文只给约束 ξ>0、γ∈(0,1) | 📖 p4 §3.2 |
| 秩替代分母 | Algorithm 1 字面 `2 * x.std()` | 照字面 | — | 📖 p4 Algorithm 1 |
| 真实名次并列 | 稳定排序, 按股票代码先后 | 见左 `[假设]` | 并列很少 (连续收益) | [假设] |
| 批的构成 | 每步 64 个交易日, 每日一个完整截面, 损失对交易日取平均, 累积 4 步更新一次 | 见左 | — | 📖 p11 A.3 |
| checkpoint 选择 | 每个种子每个模型年 100 轮中取验证年原文口径年化收益 (前 5 只 softmax、5 个相位、不计费) 最高的一轮 | 见左 | — | 📖 p11 A.3 |
| 停牌 | 停牌日原始行情置空; 滚动统计跳过空值; 样本要求 t 日未停牌且 20 步特征全部有值 | 见左 `[假设]` | 刚复牌股票在窗口补满前不进截面 | [假设] |
| 平台综合打分 | 原文只在组合层合成 (每个 alpha 各选 5 只再平均收益); 平台十分组需要一个分数 → 24 个 alpha × 5 个种子的截面百分位秩平均 | 见左 `[假设]` | 平台口径结论 | 用户 2026-11-30 选 "平台为主, 原文只对账" |
| 评估口径 | A 原文: 每个 alpha 前 5 只 softmax 加权、当日收盘成交、5 个相位、AR=252×日均; B 平台: 周度 T+1 收盘、单边千 1.5、十分组 | B 为主, A 只对账 | 组合指标不可与原文直接比 | 用户 2026-11-30 裁定; P13 |
| 标签跨度 | A TIPS 附录公式字面: (C_{t+q−1} − C_t)/C_t, q=5 即 4 个交易日; B 正文 "q-day cumulative return": C_{t+5}/C_t − 1 | B | 差 1 天, 不影响结论 (r1 后补记) | 📖 TIPS p11 A.1 公式 vs 正文; 用户 2026-11-30 选 "照原文 5 日" |
| 训练切分 | 原文: 一次训练 (2008–2019 训、2020 验、2021–2024 测); 本研究: 逐年滚动 + 热启动 | 逐年滚动 | 2021–2024 对账时模型多用了逐年新数据 | 用户 2026-11-30 裁定 |

**参数量反推说明** (2026-11-30): 按 SPEC.4.1 结构 (输入线性层 576 + 2 层编码器 99,968 + 头部 LayerNorm 128 + W_Q/W_K 49,920 + W_V 1,560) 加个股内部 MLP: 隐层 192 时合计 169,264 (+ξ/γ 48), 比原文 186,480 少 17,216, 枚举位置编码 / 偏置 / 末层归一化 / 输出投影等常见组合均无法补齐; 隐层 384 时 (MLP 34,200) 再加一个 128 参数的 LayerNorm、ξ/γ 不计入, 恰为 186,480。

### 4.5 代码方向声明

| 场景 | SPEC 方向 | pandas/numpy 默认 | 代码声明 |
|---|---|---|---|
| 打分方向 | 分数高 = 预期收益高, 做多高分 | — | `direction="high"` |
| 真实名次 r | 收益最高者 r=0 | 升序 | `torch.argsort(y, descending=True, stable=True)` 的逆序 |
| 截面秩 (综合打分) | 秩高 = 值大 | 升序 | `rank(pct=True)` 升序 |
| 标签时序 | T 日样本 → C_{T+5}/C_T − 1 | 当期 | `close.shift(-5) / close - 1` |
| 因果掩码 | 时间步 τ 只看 ≤ τ | — | `torch.nn.Transformer.generate_square_subsequent_mask` |

## 5 数据合约

### 5.1 Dependency 声明

> 模型离线训练, 训练包由 `exploration/build_pack.py` 经 `MatrixAdapter` 读取下列 matrix 生成 (不读 raw)。研究轮次 factor.py 只读本轮打分文件。

| field | matrix_name | window | 频率 | PIT 口径 | 缺失处理 | 特殊选项 | 来源 |
|---|---|---:|---|---|---|---|---|
| `open` / `high` / `low` / `close` | `ricequant_cn_eq_stock_quote_1d_open` / `_high` / `_low` / `_close` | 39 | D | ann_date<=T | 停牌置空 | 原始价 × 复权因子 | 📖 p11 A.1 |
| `volume` | `ricequant_cn_eq_stock_quote_1d_volume` | 39 | D | ann_date<=T | 停牌 / 零量置空 | ÷ 复权因子 | 📖 p11 A.1 |
| `adj_factor` | `ricequant_cn_eq_stock_quote_1d_adj_factor` | 39 | D | ann_date<=T | — | 特征、标签与回测复权 | 📖 p11 A.1 / [默认] backtest |
| `suspended` | `ricequant_cn_eq_stock_quote_1d_suspended` | 1 | D | ann_date<=T | 无记录 = 未停牌 | 停牌日行情置空 | [实现] |
| `hs300_member` | `gild_cn_eq_stock_universe_1d_hs300_member` | 1 | D | 生效日 as-of | 0 = 非成分 | 每日样本掩码 | 📖 p5 §4.1 |
| `tradeable` | `ricequant_cn_eq_stock_universe_1d_all_market_member` | — | D | ann_date<=T | — | 可交易 | [默认] backtest |
| `st` | `ricequant_cn_cs_st` | — | D | ann_date<=T | — | ST 剔除 | [默认] backtest |

### 5.2 Mask 声明

| mask 名 | 用途 | matrix 字段 | rule | value | applies_to | 备注 |
|---|---|---|---|---|---|---|
| `hs300` | 训练 / 验证 / 打分样本 = 当日沪深300 成分 | `gild_cn_eq_stock_universe_1d_hs300_member` | `eq` | `1` | 训练包样本 + 打分输出 | 在训练包内实现, 不走 BaseFactor.masks |

### 5.3 数据源切换对照

| 原研报数据 | 原字段 | 实际数据源 | 实际字段 | 语义差异 | 影响评估 |
|---|---|---|---|---|---|
| 原文未写数据源 (沿用前作数据集, 沪深300 295 只) | OHLCV | 米筐日线 | `ricequant_cn_eq_stock_quote_1d_*` × 复权因子 | 复权基准可能不同; 滚动标准化与均线比值对复权基准不敏感 | 小 |
| 原文沪深300 成分 (295 只, 疑为固定成分) | — | 聚源成分表 | `gild_cn_eq_stock_universe_1d_hs300_member` | 本研究每日当期成分 (含进出), 原文 295 只可能是测试期存续股的固定集合 | 有幸存者偏差差异, 对账时说明 |

### 5.4 字段语义验证记录

| matrix | sample | raw 对照 | 判定 | 备注 |
|---|---|---|---|---|
| `ricequant_cn_eq_stock_quote_1d_close` | 不复权原始价 | .md 复权方式 = 不复权 | ✅ | 2000-01-04 ~ 2026-11-23 |
| `ricequant_cn_eq_stock_quote_1d_adj_factor` | 后复权价 = 原始价 × 复权因子 | .md 已知局限 (日历锚 close) | ✅ | 至 2026-11-17 |
| `ricequant_cn_eq_stock_quote_1d_suspended` | 只含停牌行 | .md 已知局限 (无记录 = 未停牌) | ✅ | — |
| `gild_cn_eq_stock_universe_1d_hs300_member` | indate ≤ T < outdate 为成分 | .md 已知局限 | ✅ | 至 2026-08-17 (决定本研究数据末端) |

## 6 因子集声明

未触发 (单因子 `Factor` → `MAPLE_HS300`, 非 matrix_derived)。

## 7 Backtest参数表

### 7.1 score 计算参数 (FactorRunner.run_many)

| 参数 | 当前值 | 是否非默认/必填 | 来源 | 影响 | 备注 |
|---|---:|---|---|---|---|
| `start` | `2016-01-04` | 必填 | 用户 2026-11-30 (逐年滚动 2016–2026) | score 计算起点 | 首个预测年 |
| `end` | `2026-08-17` | 必填 | [数据末端] | score 计算终点 | 沪深300 成分末端 |
| `universe` | `hs300` | 非默认, 必填 | 📖 p5 §4.1 | 只输出当日成分 | 聚源成分表 |
| `close_field` | `ricequant_cn_eq_stock_quote_1d_close` | 建议显式 | [默认] | 日期/标的对齐 | — |
| `adj_factor_field` | `ricequant_cn_eq_stock_quote_1d_adj_factor` | 建议显式 | [默认] | — | 打分已是模型输出 |

### 7.2 标准 Backtest 参数 (FactorScoreBacktestParams)

主口径 = 周度 (与 5 日标签对应)。另报月度作补充: 其余参数不变, 仅 `rebalance_mode=month_end`、`rebalance_period=21` (月末信号、次月首个交易日收盘调仓, P13 月度)。

| 参数 | 当前值 | 默认值 | 是否非默认/必填 | 来源 | 影响 | 备注 |
|---|---:|---:|---|---|---|---|
| `rebalance_mode` | `week_end` | `month_end` | 必填 | P13 周度 + 标签 5 日 | 周末出信号, 下周首个交易日收盘调仓 | — |
| `rebalance_period` | `5` | 无 | 必填 | 📖 p11 A.1 q=5 | 收益评价窗口 | — |
| `entry_lag` | `1` | `1` | 建议显式 | P13 | T+1 收盘建仓 | — |
| `n_groups` | `10` | `10` | 建议显式 | [平台口径] | 十分组 | 另报 20 组 (六件套) |
| `direction` | `high` | `high` | 建议显式 | SPEC.4.5 | 高分做多 | — |
| `universe` | `hs300` | `None` | 必填 | 📖 p5 | 回测池 | 聚源成分表, 经 `target_universe` 显式传入 |
| `benchmark` | `equal_weight` | — | 必填 | 用户 2026-11-30 (域回测 "只用域内等权平均") | 当日有分数、可交易、在域内的股票等权, 同频调仓并扣费 | — |
| `start` | `2016-01-04` | `None` | 必填 | 用户裁定 | 回测起点 | — |
| `end` | `2026-08-17` | `None` | 必填 | [数据末端] | 回测终点 | — |
| `winsorize_sigma` | `None` | `3.0` | 必填 | SPEC.7.2.1 | 显式不做 | 分组只看排序 |
| `standardize` | `rank_pct` | `rank_pct` | 必填 | [默认] | 截面秩 | — |
| `neutralize_industry` | `false` | `false` | 建议显式 | 📖 原文不中性化 | — | — |
| `exclude_st` | `true` | — | 必填 | [平台口径] | — | — |
| `exclude_suspended` | `true` | — | 必填 | [平台口径] | — | — |
| `exclude_untradeable` | `true` | `true` | 建议显式 | [平台口径] | — | — |
| `min_listing_days` | `None` | `365` | 必填 | 📖 原文不剔次新 | — | 沪深300 成分本身已是成熟股 |
| `constraints` | `optimistic` | `optimistic` | 建议显式 | [假设] 研究轮次 | 不加涨跌停/停牌成交约束 | — |
| `engine` | `lightbacktest` | `rqalpha` | 必填 | [假设] 研究轮次快速评估 | — | 经验 `lightbacktest-vs-rqalpha-caliber` |
| `use_flat_rate_cost` | `true` | `true` | 建议显式 | P13 | 单边千 1.5 | — |
| `barra_fields` | mkt_cn_eq_stock_barra_cne5_1d_beta, mkt_cn_eq_stock_barra_cne5_1d_momentum, mkt_cn_eq_stock_barra_cne5_1d_size, mkt_cn_eq_stock_barra_cne5_1d_earnings_yield, mkt_cn_eq_stock_barra_cne5_1d_residual_volatility, mkt_cn_eq_stock_barra_cne5_1d_growth, mkt_cn_eq_stock_barra_cne5_1d_book_to_price, mkt_cn_eq_stock_barra_cne5_1d_leverage, mkt_cn_eq_stock_barra_cne5_1d_liquidity, mkt_cn_eq_stock_barra_cne5_1d_non_linear_size | `None` | 必填 | [历史经验 `backtest-barra-fields-silent-empty`] | 风格归因 | — |
| `close_field` | `ricequant_cn_eq_stock_quote_1d_close` | 同左 | 建议显式 | [默认] | — | — |
| `adj_factor_field` | `ricequant_cn_eq_stock_quote_1d_adj_factor` | 同左 | 建议显式 | [默认] | — | — |

### 7.2.1 截面处理阶段声明 (防重复处理)

| 操作 | factor post_process 阶段 | backtest preprocess 阶段 | 处理域/样本池 | 是否重复 | 结论 |
|---|---|---|---|---|---|
| winsorize | 否 | `winsorize_sigma=None` | 沪深300 | 否 | 显式不做 |
| standardize | 否 (综合打分时已做截面秩) | `standardize=rank_pct` | 沪深300 | 是但幂等 (秩的秩不变) | 仅评价排序 |
| neutralize | 否 | `neutralize_industry=false` | 沪深300 | 否 | 显式不做 |

### 7.2.2 原文口径对账 (偏离 P13, 用户 2026-11-30 选定 "原文只对账", 不作结论)

| 项 | 原文 | 本对账 (`exploration/paper_caliber.py`) |
|---|---|---|
| 选股 | 每个 alpha 选打分前 k=5 只 📖 p11 式11 | 同 |
| 权重 | softmax(打分) 📖 p11 式12 | 同 (对原始打分做 softmax, 不做标准化) |
| 成交时点 | 形成日 d 之后的第一个日收益 R[d] (即 d 日收盘建仓) 📖 p11–12 A.4 | 同; 偏离 P13 (平台为 T+1 收盘) |
| 持有与相位 | 持有 W=5 日, 按 d mod 5 分 5 个相位, 各相位算指标再平均 📖 p12 Algorithm 2 | 同 |
| 多 alpha 合成 | 24 个 alpha 子组合日收益等权平均 📖 p12 式14 | 同 |
| 指标 | AR = 252 × 日均; SR = √252 × 日均 / 日标准差; MDD 按累加收益序列; CR = AR / MDD 📖 p12 | 同 |
| 交易成本 | 不计费为主表; 沪深300 买 0.006% / 卖 0.056% 另表 📖 p12 C.1 | 两者都报 |
| 区间与种子 | 测试 2021–2024; 5 个种子指标取平均 📖 p5 + p11 A.3 | 2021–2024 逐年滚动打分 (非一次训练), 5 个种子平均 + 集成另报 |

### 7.3 legacy 参数换算记录

| 原报告写法 | 换算为 Backtest 参数 | 依据 | 备注 |
|---|---|---|---|
| 5 日持有, 每日形成、5 个相位 | 平台 `rebalance_mode=week_end`, `rebalance_period=5`, `entry_lag=1` | P13 周度 | 原文口径另在 SPEC.7.2.2 对账 |

### 7.4 runtime / artifact inputs (模型类因子必填)

| 参数 | 当前值 | 是否必填 | 来源 | 影响 | 备注 |
|---|---:|---|---|---|---|
| `training_mode` | `train_and_infer` | 必填 | 📖 两阶段损失单次训练 | 先训练后推理 | 训练与打分离线完成 |
| `runtime_env` | `aliyuncs` (ACK GPU Pod, RTX PRO 5000); 本机只做合成数据自测与小样本冒烟 | 必填 | 用户历史偏好 (阿里云多进程并行) | 训练环境 | 5 条热启动链并行 |
| `artifact_inputs` | `rounds/r1/checkpoints/Y<年>/s<种子>.pt` | 必填 | [记录] | 打分来源 | 落 Lakebase, 不入 git |
| `required_env` | — | — | — | — | 训练脚本只依赖 torch/numpy/pandas/pyarrow, 不 import abcm / PRISM-VQ 或任何其他研究目录代码 |
| `notes` | 训练器满足 P14: 每轮末原子写断点、重启自动续训; 训练包常驻 GPU、批内特征在 GPU 上展开 | 必填 | P14 | — | — |

## 8 Backtest预期

### 8.1 终态预期

| 指标 | 预期范围 | 来源 | 备注 |
|---|---:|---|---|
| 日度 RankIC (5 日标签, 沪深300) | `0.03 ~ 0.08` | [假设] 参照 PRISM-VQ r2 沪深300 周度 0.078 | 原文未报 IC |
| 周度前 10% 相对沪深300 等权年化超额 (扣费) | `0% ~ +15%` | [假设] 参照 PRISM-VQ r2 | — |
| 原文口径夏普 (2021–2024, 不计费) | `0.8 ~ 2.0` | 📖 p6 表1 沪深300 1.851 | 逐年滚动与一次训练不同 |
| 24 个 alpha 两两平均相关 | `0.5 ~ 0.9` | 📖 p14 表10 (λ=0.1, Nα=24, 四市场平均 0.731) | — |
| **过优异常线** | 日度 RankIC > 0.10 或周度前 10% 年化超额 > 25% → 停下做泄漏审计 | [假设] 同 PRISM-VQ | 历史经验 |

### 8.2 中间验证锚点

| 锚点 | 原文值 | 来源 | 对应产物/metric | 备注 |
|---|---:|---|---|---|
| A1 模型参数量 | `186,480` | 📖 p6 表1 | 构建后模型参数合计 (不含损失中的 ξ/γ) | 按 SPEC.4.4 方案 B 应精确相等, 构建自测即验证 |
| A2 沪深300 夏普 / Calmar (不计费) | `1.851` / `2.062` | 📖 p6 表1 | 原文口径对账, 2021–2024, 5 种子平均 | 逐年滚动打分 |
| A3 沪深300 夏普 / Calmar (计费) | `1.786` / `1.990` | 📖 p12 表7 | 同上, 买 0.006% / 卖 0.056% | — |
| A4 单 alpha 基线 → 全模型夏普提升 | 四市场平均 1.402 → 1.690 | 📖 p6 表2 | — | 本研究不跑消融, 只记录 |
| A5 每轮训练耗时 | `3.60` 秒 (RTX 3090) | 📖 p6 表1 | 训练日志 | 量级参考 |

### 8.3 r1 结果 (2026-11-30, 详见 `rounds/r1/BACKTEST_REPORT.md`)

| 指标 | 预期 | r1 实测 | 判定 |
|---|---|---|---|
| 日度 RankIC (5 日标签, 综合打分) | 0.03 ~ 0.08 | 0.061 (ICIR 0.39); 2016–2020 0.07–0.14, 2021 0.025, 2023 −0.020 | 区间内 |
| 周度前 10% 相对等权年化超额 (扣费, 2016–2025) | 0% ~ +15% | +9.6% (相对沪深300 价格指数 +11.2%; PRISM-VQ r2 同口径 +20.3%) | 区间内 |
| 原文口径夏普 (2021–2024, 不计费, 5 种子平均) | 0.8 ~ 2.0 | 0.339 (计费 0.244) | **低于区间**: 模型 2021/2023 失效 + 原文固定股票池可能带正向漂移 (TIPS 表 3 买入持有夏普 +0.294 vs 动态成分 2021–2024 −0.104 / 2008–2024 +0.128) |
| 24 个 alpha 两两平均相关 | 0.5 ~ 0.9 | 0.88 (2016 冷启动 0.77–0.81 → 2023–2025 0.93–0.96) | 区间内, 但逐年塌缩 |
| 过优异常线 | RankIC > 0.10 或超额 > 25% | 未触发 (单年 2017 RankIC 0.137 为逐年值, 全段不触发) | — |
| A1 参数量 | 186,480 | 186,480 | 精确相等 |
| A5 每轮训练耗时 | 3.60 秒 (RTX 3090) | 2.7 秒 (2016, RTX PRO 5000) ~ 约 7 秒 (2026, 训练窗口 17 年) | 量级一致 |

## 9 前视偏差清单

- [ ] 公告日 PIT: 行情与成分均为 ann_date==biz_date (无公告延迟), 经 MatrixAdapter(T) 切片
- [ ] 特征: 只用 T 日及以前行情; 滚动标准化与均线都是向后看的窗口; 停牌置空不回填未来
- [ ] 标签: C_{T+5}/C_T − 1 只进训练损失与评估, 不进特征
- [ ] 截面处理: 秩替代、真实名次、多样性相关都只在当日截面内计算
- [ ] 成分: 聚源成分按生效日 as-of, 不用米筐月末滞后成分表 (经验 `ricequant-index-member-month-end-lag`)
- [ ] 逐年滚动: 模型年 Y 训练段 ≤ Y−2 年末、验证段 = Y−1 年, 两段末尾各剔除 5 个交易日; 预测年 Y 不参与任何训练与 checkpoint 选择
- [ ] 热启动: Y 年的起点是 Y−1 年模型 (训练 ≤ Y−3 年末、验证 Y−2 年选出), 不含 Y−1 与 Y 年信息
- [ ] checkpoint 选择只看验证年, 不看预测年; 验证年原文口径组合收益只用验证年内的日收益 (验证年最后一天的下一日收益落在预测年, 置 0)
- [ ] 原文口径对账在形成日收盘成交, 比 P13 少一天延迟, 只作对账

## 历史经验

| 标签 | 类别 | 注入位置 | 建议 |
|---|---|---|---|
| 长训练每轮存中继 checkpoint (经验 `ml_epoch_resume_checkpoint`) | 失败经验 | SPEC.7.4 | 训练器每轮末原子写断点, 中断从该轮续训 (P14) |
| 机器学习因子训练过程必须可观测 (经验 `ml_training_observability`) | 失败经验 | SPEC.7.4 | 每轮记录训练损失三项分量、验证年原文口径年化收益与 alpha 平均相关 |
| 神经网络训练持续监控训练/验证对照 (经验 `ml_train_val_overfit_monitor`) | 失败经验 | SPEC.7.4 | 同上, 发现背离及时停 |
| 多设备训练用共享文件锁协调 (经验 `ml_multi_device_dag_training`) | 成功经验 | SPEC.7.4 | 5 条热启动链各一个进程, 锁标识唯一 |
| 位置级标准化在退化窗口放大 (记忆 `scaler-degenerate-position-trap`) | 失败经验 | SPEC.4.1 | 滚动标准差接近 0 (停牌复牌、一字板) 时分母加 1e-8, 构建后检查特征极值 |
| 单 seed 是抽签不是结论 (记忆 `single-seed-lottery-risk`) | 失败经验 | SPEC.3 | 结论看 5 种子集成, 另报种子极差 |
| 单年评价无法区分变体 (记忆 `single-year-eval-rank-instability`) | 失败经验 | SPEC.8 | 看多年合并并报逐年 |
| 回测汇报主体必须是时序图 (记忆 `backtest-report-needs-timeseries`) | 用户要求 | 回测报告 | 十组相对净值、多头走势、累计 IC |
| 因子分析标准六件套 (记忆 `factor-analysis-standard-set`) | 用户要求 | 回测报告 | IC 均值/胜率、10 与 20 组多头绝对/相对年化与回撤、净值时序、分组柱状图 |
| 风格归因默认静默为空 (记忆 `backtest-barra-fields-silent-empty`) | 失败经验 | SPEC.7.2 | 显式声明十维 |
| 逐年滚动深度模型默认热启动 (记忆 `rolling-yearly-model-warm-start`) | 用户要求 | SPEC.3 | 已按用户裁定只做热启动 |
| IC 与前 N 只尾部脱钩 (记忆 `ic-vs-topn-tail-decoupling`) | 理论经验 | SPEC.8 | 极端排名损失专攻头部, 判断时同看 IC 与前 10% 超额 |

## 版本记录

| 版本 | 日期 | 变更 |
|---|---|---|
| 0.1.3 | 2026-12-01 | 用户裁定归档: §1 暂停推进/废弃置是并写明原因; 不跑原文同口径对照, 不入 standard |
| 0.1.2 | 2026-11-30 | r1 训练与回测完成, 新增 §8.3 结果; §4.4 补记标签跨度歧义 (TIPS 公式字面 4 日 vs 正文 5 日, 按 5 日) 并修正表格错列 |
| 0.1.1 | 2026-11-30 | 个股内部 MLP 隐层按参数量反推取 384 (用户裁定), 额外 LayerNorm 放编码器末层 |
| 0.1.0 | 2026-11-30 | 立项: MAPLE (arXiv 2607.24131) 复现, 原文无代码, 按正文 + 附录 + Algorithm 1 + 前作 TIPS 附录从零实现; 用户裁定逐年滚动 2016–2026 沪深300 域、只热启动、平台口径为主原文对账、标签照原文 C_{t+5}/C_t−1; 个股内部 MLP 隐层 (原文公式 192 vs 参数量反推 384) 待用户定 |
