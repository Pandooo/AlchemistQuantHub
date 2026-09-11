# SPEC — us_rnn_research

> **SPEC 版本**: `0.3.0` (2026-09-07) — **★★★ 结项: 判为失败, 研究关闭** (用户 2026-09-07 裁定)。理由见 §1 废弃说明与 §11。上一版 `0.2.2` (2026-09-07) — **★★ 大盘域检验: 因子在 S&P 500 / NDX 100 域内方向反转** —— 宽域 IC +0.1066 → S&P **+0.0037** (胜率 49.7%, 与抛硬币无异) / NDX +0.0410; 空头端由 −31.85% 翻成 **+15.76% / +11.50%**; 多空 +65.35% → **−5.13% / −2.96%**; 单调 ρ +0.447 → **−0.091 / −0.100**。**因子信息完全来自小盘/低流动段, 大盘可交易域内无效且轻微反向**; 新建 matrix `fmp_us_eq_index_1d_{sp500,ndx100}_member`。上一版 `0.2.1` (2026-09-07) — **★ r1 回测与因子统计完成, 回填 A6/A7**: 多头 G20 年化 +17.64% 但**对全收益基准超额仅 +0.75%**、单调性 ρ 0.447 **未达 A7 预期**; 四相位检验**全正** (+3.74~+9.69%, 非相位假象); 多空纸面 +65.35% 但空头端股价中位 **$1.97**、市值 4,240 万, **不可做空** → **r1 不具备入 standard 条件**。上一版 `0.2.0` (2026-09-07) — **★ r1 baseline 训练完成并回填 §8 锚点**: 24/24 checkpoint, formal RankIC **+0.1066** / 胜率 **80.1%** / ICIR 13.44 (2020-2026, 1,655 日); A2/A3/A4/A5 全部 PASS; **证伪「早停偏早」假设** (best 之后 val IC 再涨 >0.005 的 0/24)。上一版 `0.1.4` (2026-09-07) — 补 §3.3「两项的量纲关系」: `L_mse = 2(1−ρ)` 而 `L_rankic = 1−ρ`, 故 **λ=1.0 的有效权重是 2×, 真正等权是 λ=0.5** (影响 A8 扫描的解读, 不改参数)。上一版 `0.1.3` (2026-09-07) — ★ **勘定位置级 scaler 的退化位置数值陷阱** (见 §9 R13; 同型问题存在于 [[us_abcm_research]] 的 GPU 训练路径, 已单独登记)。上一版 `0.1.2` (2026-09-07) — ★ **勘误: 市值覆盖率的分母错了**。0.1.0/0.1.1 引用的 55-60% 是「市值非空 / 价格非空」, 分母含大量池外标的; 在模型实际训练的 `identity_support` 域内, 2009-2018 训练期覆盖是 **80.9%-90.7%**, SPEC.9 R2 的风险量级相应下修 (裁定不变)。上一版 `0.1.1` (2026-09-07) — 补 §4.7 代码组织 (feature / train / factor 三文件划分, 用户裁定) + §5.2 更新市值清洗记录 (补瞬态 despike)。上一版 `0.1.0` (2026-09-07) — 立项。以 `us_abcm_research` r3 的 weekly 特征底座与宽域 universe 为共享基础, 换成 **单打分头 RNN** + **RankIC 主项 / raw-MSE 副项** 的截面打分器; 追加第 7 通道 **规模 (log 市值截面 zscore)**。
>
> **用途**: 人与助理在动代码之前对齐逻辑的合约文件。
>
> **定位**: 本项目与 [[us_abcm_research]] 构成**受控对照**。两者共享同一份 weekly pack 的日期轴 / 股票轴 / 标签 / 掩码 / KNN 门 / 前 6 维 scaler, 差异被刻意压到三处:
>
> | | us_abcm_research (r3 weekly) | us_rnn_research (r1 weekly) |
> |---|---|---|
> | 输出头 | 16 alpha + 16 risk 双头 + ASTGNN 截面交互, score = alpha.mean | **单标量打分头** (Linear 128→1) |
> | 目标函数 | `MSE(alpha_mean, z(rank_cdf(fwd_short))) + L_r2(...) + 0.5·orth` | **`(1 − RankIC) + λ·MSE(raw)`** |
> | 早停 | 训练损失与早停指标**不同口径** (联合损失 vs faithful R²) | **与训练损失同一口径** (用户 2026-09-07 裁定) |
> | 输入通道 | 6 (OHLCV + ohlc4) | **7** (+ log 市值截面 zscore) |
>
> 编码器 (ResNet1D + 双向 GRU 2×64 + out[:,-1])、特征几何 (150 日 / 30×5 块)、universe、标签窗 (10/20)、训练年链、seed、优化器与费率口径**全部保持一致**, 使差异可归因。
>
> **★ BaseFactor 注册字段 (必填, 与 factor.py Factor 类一一对应)**:
> - **factor_code**: `US_RNN_WEEKLY`
> - **factor_name**: `美股RNN截面打分因子(周度特征)`
> - **author**: `panyue`
> - **version**: `0.1.0`
> - **category**: `other`
> - **market**: `US_STOCK`
> - **frequency**: `D`
> - **description**: `150日七通道(量价+规模)日线经 ResNet1D+双向GRU 单打分头、以 RankIC 为主目标训练的美股截面打分因子`
>
> **★ SPEC 独有字段**:
> - **来源类型**: `self_built`
> - **来源报告**: 自研; 模型范式取自 arXiv 股票排序文献 (见 SPEC.1 依赖报告), 数据与训练工程底座取自 [[us_abcm_research]]
> - **文献ID**: `self_built_us_rnn_research`
> - **因子族**: `nn_multifreq_alpha` (与 [[us_abcm_research]] / [[xlstm_factorvae_multifreq]] / [[rnn_multifreq_factor]] 同族)
> - **风格预分类**: `deep_cross_sectional_ranker`
> - **架构路径**: `single_stage`
> - **架构依据**: `输入 7 通道 [150,7] 面板 → ResNet1D → 双向 GRU → 末步隐状态 128 维 → Linear(128→1) → 当日截面 score。单层计算图, 无中间产物需要独立追溯或复用, 故不含 matrix_derived 中间因子。`
> - **start_date_repro**: `2020-01-01` (formal serving 起点)
> - **end_date_repro**: `2026-09-02` (gild 美股行情当前水位)

---

## 1 来源

- **来源类型**: 自研 (`self_built`)
- **复现起止时间**: 2026-09-07 ~
- **依赖报告 / 依赖研究**:

| doc_id | 标题 | 依赖内容 | 影响章节 | 已读状态 |
|---|---|---|---|---|
| `arxiv_1809.09441` | Temporal Relational Ranking for Stock Prediction (Feng et al., TOIS 2019) | ① 把股票预测**显式表述为截面排序问题**而非回归/分类; ② 序列编码 → 末隐状态 → FC 打分头的骨架 (RSR 的 sequential embedding layer + prediction layer); ③ **pointwise 回归项 + 排序项的组合损失** `l = ‖r̂−r‖² + α·Σmax(0,−(r̂ᵢ−r̂ⱼ)(rᵢ−rⱼ))` 与其动机论证 (原文 Eq.8, p7-8) | SPEC.2 / SPEC.4 | 已读 |
| `arxiv_2510.14156` | On Evaluating Loss Functions for Stock Ranking (Kwiatkowski & Chudziak, 2025) | 在 S&P 500 上系统对比 pointwise / pairwise / listwise 损失的实证基准 | SPEC.4 口径消融 / SPEC.8 验收锚点 | 已读 |
| — | [[us_abcm_research]] SPEC 0.5.0 §3 / §5.0 | 特征几何、复权口径、位置级 scaler、宽域 universe、标签窗、训练年链、warm-start 规则、P13 费率、P14 工程标准 | SPEC.3 / SPEC.5 / SPEC.7 | 已读 |

- **关键摘录**:
  - RSR 组合损失的动机 📖 `1809.09441` p8: 回归项使预测**贴近收益率的绝对水平**, 排序项使预测**保持收益率的相对次序**; 二者兼顾才既能选出标的 (次序), 又能判断值不值得下手 (水平)。本项目的 `(1−RankIC) + λ·MSE(raw)` 是同一动机的另一种实现 —— **主副项互换**: RankIC 承担次序 (主), raw-MSE 承担水平 (副)。
  - 损失基准的关键实证 📖 `2510.14156` Table 2 + §5: 七种损失训出的模型, **截面 IC(Spearman) 几乎无差别 (0.0761~0.0767)**, 但年化收益从 ~13% 到 16.23%、P@5 全部落在 0.358~0.359。RankNet 的 IC 最高 (0.0767) 而组合收益只居中; Margin (MSE+pairwise) 与 ListNet 组合最好却不是 IC 最优。
  - 上一条的直接推论 (写入 SPEC.8): **不能用 IC 单指标验收一个以排序为目标的模型**。这与本地经验 [[ic-vs-topn-tail-decoupling]] 独立同向 —— 该经验记录了 Stage-2 树 IC 0.120 / 胜率 83% 但 Top20 超额 −15% 的实测。

- **暂停推进**: 是 (已结项)
- **是否废弃**: **是** — 2026-09-07 用户裁定标记为失败并关闭

**废弃理由**: r1 baseline 完整跑通 (24/24 checkpoint, formal score 2020-2026), 宽域 RankIC
**+0.1066** / 胜率 80.1% 看似成立, 但:

1. **alpha 长在拿不到的地方** —— 多空纸面 +65.35% 全部来自空头端的低价微盘
   (股价中位 **$1.97** / 市值中位 4,240 万, 美股 <$5 基本不可融券做空);
   可交易的多头对全收益基准仅 **+0.75%**, 10 组档 −2.01% (跑输)。
2. **大盘可交易域内方向反转** —— S&P 500 域 IC **+0.0037** / 胜率 **49.7%** (与抛硬币无异),
   空头端由 −31.85% 翻成 **+15.76%**, 多空 −5.13%, 单调 ρ −0.091。不是效果减弱。
3. **同一模型族在美股第三次出现同型现象** (abcm IC 随流动性单调下降 / abcm r4 流动性域判负 /
   abcm S&P 域择时判负) —— 判为 **ResNet1D + 循环编码器 + 纯量价特征在美股的结构性边界**。
   本项目相对 abcm 的三处差异 (单打分头 / RankIC 损失 / 规模通道) 都在**建模层**,
   而根因在**特征集与训练域**, 故改建模层救不回来。

**用户判断** (2026-09-07, 未经实证, 记录备查): "暴力拟合在美股中完全没有 alpha,
反而 abcm 模式还有点信息含量" —— 即结构化多头分解 (16α/16risk + ASTGNN + 联合损失)
可能比直接优化排序目标更能提取信息。**A10 并列验证在结项时未执行**, 该假设待后续研究检验。

---

## 2 经济逻辑

**市场低效来源**。日线量价窗口里同时并存三类短周期结构: ① 流动性冲击后的**反转**(做市商库存与非知情抛压的价格压力在数日内回补); ② 信息扩散造成的**动量**(分析师覆盖稀薄、注意力有限的标的对新信息反应不足); ③ 波动率与成交量的**状态切换**(高波动状态下横截面收益离散度扩大)。三者对同一根 K 线的方向含义相反, 线性因子必须先人为切分状态才能表达, 而循环网络能在 150 日窗内直接学到"什么形态下该反转、什么形态下该延续"的条件映射。

**为什么加规模通道**。上述三类结构的强度都随市值系统性变化 —— 小盘的反转与信息扩散效应显著强于大盘。把 log 市值的**截面相对位置**作为第 7 通道, 等于给模型一个显式的条件变量, 使它可以对同一形态在大小盘上给出不同结论, 而不必从价格水平里间接推断规模 (价格水平与规模在美股几乎无关: 高价股不等于大公司)。

**为什么用排序目标**。组合构造只消费**次序** (买排名前 N), 不消费预测值本身。以 MSE 为唯一目标时, 模型的大部分容量被用来拟合截面里少数极端收益的幅度, 而那部分恰恰是最难预测、对组合贡献又最小的。把 RankIC 作为主目标是让损失函数与最终用途对齐 📖 `1809.09441` p7-8。保留一个 raw-MSE 副项, 是因为纯次序目标会丢掉"这次机会有多大"的幅度信息 —— 当截面整体无机会时, 排序仍然存在但不值得下注。

**为何能持续**。这三类结构的根源是市场微结构约束 (库存成本、注意力稀缺、交易摩擦) 而非可被套利消除的定价错误; 且本因子在**宽域**上训练, 收益主要来自流动性较差的一段 (见 [[us-abcm-liquidity-alpha-concentration]] 实测: ADV 前 1000 名 IC 0.042 / 3000 名后 0.125), 该段的容量限制本身就是阻止套利的屏障。

**何时失效**。① 交易成本或冲击成本上升到吞掉低流动段的超额 (本 SPEC 已按 P13 计单边千 1.5, 但未计冲击); ② 做市商结构变化使库存回补速度加快, 反转窗口缩短到 T+1 之内; ③ 训练窗内的波动率状态分布与实盘年份显著错位 (2020 年疫情、2022 年加息这类结构断点); ④ 规模通道的覆盖率在早年只有 55%, 若模型把"市值缺失"学成了信号而非噪声, 该"信号"在覆盖率升到 100% 的近年会自动失效 —— 这是本轮**必须监控**的具体风险, 见 SPEC.9。

---
## 3 参数词汇表

> 来源标记: `[继承 abcm r3]` = 与 [[us_abcm_research]] r3 weekly 生效路径逐项一致 (受控对照的不变量); `[用户 2026-09-07]` = 本次立项用户裁决; `📖` = arXiv 依赖报告明确支撑; `[假设]` = 待证, 需在 r1 结果后回填。

### 3.1 数据表示

| 参数 | 当前值 | 单位 | 约束 | 来源 | 影响 |
|---|---:|---|---|---|---|
| `feature_path` | `weekly` | 路径 | 单路径; daily 本轮不启动 | [用户 2026-09-07] | 算力集中于单路径调试深度 |
| `geometry` | `lookback=150, group_size=5, sequence_steps=30` | gild 交易日 | 最近 150 日按 30×5 正序分块 | [继承 abcm r3] | 输入 `[N,30,7,5]` |
| `d_in` | `7` | 维 | 字段顺序不可漂移 | [用户 2026-09-07] | `[open,high,low,close,volume,ohlc4,logcap_z]` |
| `price_norm` | 五个价格型通道 ÷ 窗口末日复权 close | - | open/high/low/close/ohlc4 统一; volume 与 logcap_z 不做价格缩放 | [继承 abcm r3] | 相对价格形态 |
| `feature_adjustment` | OHLC = `gild 清洗名义 OHLC × 自建全收益因子`; V = 清洗成交量 (不复权); OHLC4 = `mean(O,H,L,C)` | - | 复权在消费层现算 (matrix 只出名义价与因子两个事实) | [继承 abcm r3] | 与 abcm r3 数值完全一致 |
| `cap_repr` | **`zscore_cs( log(market_cap) )`** —— 先取自然对数, 再按**信号日之前每个窗口内日期各自的截面**做 z-score | - | 截面 z-score 在 **`identity_support` 域内**计算 (与标签排名同域); 不做时序归一化, 不除窗口末日值 | [用户 2026-09-07] | 第 7 通道; 保留"大盘/小盘"的截面相对规模, 自动消掉通胀与市值重心的时间漂移 |
| `cap_missing` | `0` (fillna) | - | **与 abcm 的 `fillna_value=0` 同口径**; 缺失不另设指示通道 | [用户 2026-09-07] | 见 SPEC.9 R2: 0 同时编码"中位规模"与"数据缺失", 是本轮已知并接受的风险 |
| `cap_winsorize` | 截面 z-score 前按域内 `±5·MAD` 截尾 | - | 防单点极端市值把整个截面的 z-score 压平 | [假设] 未做敏感性测试, r1 后回填 | 规模通道的数值稳定性 |
| `scaler` | 位置级 `(150,7)` 均值中心 + MeanAD±7.5·MAD 截尾 + zscore | - | **前 6 维直接继承 abcm r3 weekly pack 的已拟合统计量** (逐元素相等), 第 7 维单独流式拟合 | [继承 abcm r3 + 用户 2026-09-07] | 保证 6 通道部分与对照组逐位相同 |
| `preprocess_anchor` | `< 2019` 全样本 | - | 与 abcm 同锚, 防前视 | [继承 abcm r3] | scaler 拟合窗 |
| `universe` | **abcm r3 宽域** = 可建模池 (`gild_us_eq_stock_static_is_modelable==1`) ∩ 逐日 `[ipo, delist]` 支持区间 | NON_PIT (身份层) | **不施加 0.5.0 流动性域** —— 与 r3 对齐, 且 abcm 侧实测流动性域重训判负 (见 [[us-abcm-r4-liquidity-domain]]) | [用户 2026-09-07] | 7,042 列 × 5,445 交易日 |
| `label` | `y_rank = rank_cdf(fwd_total_ret_long)`; `y_raw = fwd_total_ret_short` | long=20, short=10 | 与 abcm r3 **同一份 pack 标签**, 不重算 | [继承 abcm r3] | RankIC 项用 `y_rank`, MSE 项用 `y_raw` |
| `train_mask` | `finite(y_neu_knn240) & feat_day_available` | - | 直接继承 r3 pack 的 `base_train_mask`, 不重跑 KNN 门 | [继承 abcm r3] | 训练样本域与对照组逐格相同 |
| `serving_mask` | `feat_day_available` (含第 7 通道后重算) | - | serving 不读任何未来标签 | [继承 abcm r3] | 推理样本域 |
| `history_window_bars` | `3000` | gild 交易日 | 不得因数据缺口下调 (P13) | [继承 abcm r3] | matrix 拉取窗 |

### 3.2 编码器

| 参数 | 当前值 | 约束 | 来源 | 影响 |
|---|---:|---|---|---|
| `resnet_frontend` | ResNet1D, `out_channels=16`, 1 个 valid 块 (k3→ELU→k3 + shortcut k5, 无 BN/bias) | 与对照组逐参数同构 | [继承 abcm r3] | 前端 |
| `encoder_type` | 双向 GRU | - | [继承 abcm r3] 📖 `1809.09441` §3.1 (RSR 的 sequential embedding layer) | 循环核心 |
| `rnn_hidden_dim` / `rnn_layers` | `64` / `2` | 双向输出 128 维 | [继承 abcm r3] | 容量 |
| `gru_dropout` | `0.1` | [0,1) | [继承 abcm r3] | 层间正则 |
| `gru_pool` | `out[:, -1]` | 不用 `h_n` | [继承 abcm r3] 📖 `1809.09441` §3.1 ("take the last hidden state as the sequential embedding") | 序列汇聚 |
| `head` | **`Linear(128 → 1)`, 无 BN, bias=True** | 输出即当日截面 score | [用户 2026-09-07] 📖 `1809.09441` §3.1 prediction layer | ★ **与对照组唯一的结构差异**: 取代 16α/16risk 双头 + ASTGNN |
| `score_norm` | 损失内对 score 做逐截面 z-score; 落盘 score 为**未归一化的头输出** | 归一化只发生在损失与评价, 不改写落盘值 | [用户 2026-09-07] | 保留原始量级供 SPEC.8 幅度锚点检查 |
| `weight_init` | Conv=Kaiming normal(fan_out/relu); GRU weight=orthogonal, bias=0; head Linear=Xavier uniform, bias=0 | 与对照组逐参数同构 | [继承 abcm r3] | 初始化 |
| `astgnn` / `orth_penalty` | **无** | 单头无 32 因子可正交, 无截面图交互 | [用户 2026-09-07] | 相对对照组移除的两个模块 |

### 3.3 目标函数与早停 (★ 本项目核心)

| 参数 | 当前值 | 约束 | 来源 | 影响 |
|---|---:|---|---|---|
| `L_rankic` | `1 − corr( z(score), z(y_rank) )`, 逐单日截面 | `corr` = Pearson; 两侧都先做域内截面 z-score | [用户 2026-09-07] 📖 `1809.09441` Eq.8 排序项动机 | **主项**: 学次序 |
| `L_mse` | `MSE( z(score), z(winsor(y_raw)) )`, 逐单日截面 | `y_raw` 先按域内 `±5·MAD` 截尾再 z-score | [用户 2026-09-07] 📖 `1809.09441` Eq.8 回归项动机 | **副项**: 学幅度 |
| `lambda_mse` | `1.0` | ≥ 0; **本轮唯一待调权重** | [用户 2026-09-07] | 两项配比。★ **λ=1.0 不是有效等权**: 见下方「两项的量纲关系」 |
| `total_loss` | `L_rankic + lambda_mse · L_mse` | 无 orth 项、无 turnover 惩罚 | [用户 2026-09-07] | 联合目标 |
| `short_horizon` / `long_horizon` | `10` / `20` | 与对照组同标签窗 | [继承 abcm r3] | RankIC 用 long, MSE 用 short |
| `early_stop_metric` | **验证集上的 `total_loss` 本身 (取最小)** | ★ **对称口径** —— 不使用 abcm 的"训练联合损失 / 早停 faithful R²"非对称模式 | [用户 2026-09-07 明确裁定] | 早停与优化目标同一函数, 选点不再受第二口径干扰 |
| `val_metric_aggregation` | 验证年内逐交易日算 `total_loss` 后**等权平均** | 逐日有效截面数 < `min_cross_section` 的日整天跳过 | [继承 abcm r3 的等权口径] | 早停标量 |
| `val_tail_trim` | `LONG_HORIZON + 1` = `21` (派生式) | 标签需完全落在验证年内: `t + h + 1 <= L` | [继承 abcm r3] | 前视纪律 |
| `min_cross_section` | `30` | 逐日有效样本下限 | [继承 abcm r3] | 截面统计有效性 |
| 旁路观测量 | `IC(score, raw fwd_long)` / `RankIC(score, fwd_long)` / `RankIC(score, fwd_short)` / `L_rankic` 与 `L_mse` 分项 / `grad_norm` / `clip_rate` / `effective_days` | **只记录, 不参与反传, 不参与早停选点** | [继承经验 [[ml_training_observability]]] | 拆解学习过程 |

> **★ 两项的量纲关系 (r1 链路 smoke 实测后补记, 用于解读 SPEC.8 A8 的 λ 扫描)**
>
> 两项都作用在截面 z-score 后的向量上, 故各自的取值有解析基准:
>
> | 项 | 表达式 | 完全不相关时 | 完全相关时 | 与相关系数的关系 |
> |---|---|---:|---:|---|
> | `L_rankic` | `1 − corr(s, y_rank)` | `1.0` | `0` | `1 − ρ` |
> | `L_mse` | `mean((s − y_raw_z)²)` | `2.0` | `0` | **`2(1 − ρ)`** |
>
> `MSE(a,b) = Var(a) + Var(b) − 2Cov(a,b) = 2(1 − ρ)` 当两者都是单位方差。
> 所以**同样幅度的相关性改善, MSE 项的下降量是 RankIC 项的 2 倍** —— λ=1.0 时 MSE 项的
> 有效梯度权重实际是 RankIC 项的 **2×**, 真正的等权是 **λ=0.5**。
> r1 smoke 实测 total ≈ 2.8-3.2 (L_rankic ≈ 0.93 + L_mse ≈ 1.9-2.2) 与此吻合。
> A8 扫描 `λ ∈ {0, 0.5, 1.0, 2.0}` 对应的有效配比因而是 **纯 RankIC / 等权 / MSE 2× / MSE 4×**,
> 报告须按有效配比而非名义 λ 解读。

### 3.4 训练

| 参数 | 当前值 | 约束 | 来源 | 影响 |
|---|---:|---|---|---|
| `learning_rate` | `1e-4` Adam 固定 | - | [继承 abcm r3] | 优化器 |
| `grad_clip_norm` | `15` | - | [继承 abcm r3] | 梯度裁剪 |
| `max_epochs` | `200` | 工程上限 | [继承 abcm r3] | 防死循环 |
| `early_stop_patience` | `20` | - | [继承 abcm r3] | 早停 |
| `early_stop_min_epochs` | `10` | ep < 10 时 `no_improve` 不累积; 最佳 ep 的记录与 checkpoint 选择仍从 ep 1 正常进行 | [继承 abcm r3 0.4.0] | 防热启动年过早收敛 |
| `train_window_years` / `val_window_years` | `10` / `1` | serving 2020 → 训练 2009-2018 + val 2019 | [继承 abcm r3] | 滚动窗 |
| `train_schedule` | `2019 cold-start pre-roll; 2020–2026 同 seed 前一年 checkpoint 强制 warm-start` | 年链连续, 缺前一年即 fail; 2019 只作 2020 初始化来源, 不产 serving/formal | [继承 abcm r3] | 年度热启 |
| `formal_years` | `2020–2026` | - | [继承 abcm r3] | 正式发布边界 |
| `seeds` | `3: [990203, 3407, 1729]` | 顺序固定, 与对照组同 seed 集 | [继承 abcm r3 0.4.0] | 集成宽度; 同 seed 使 A/B 差异不含 seed 噪声 |
| `batch_size_dates` | `1` (每批 1 个交易日全截面) | 截面损失必须在完整截面上算 | [继承 abcm r3] | 损失域 |
| `epoch_shuffle` | 每模型年以 canonical seed 初始化 NumPy RNG; 每 epoch 对完整 `train_idx` 做 permutation | 禁止预先过滤日期 | [继承 abcm r3] | 样本顺序 |
| `optimizer_lifecycle` | 每模型年新建 Adam; 跨年只 warm-start model state; 同年 `.resume.pt` 才恢复 optimizer/早停/RNG | resume 优先于 warm-start | [继承 abcm r3 + P14] | 年度边界 |
| `precision` | fp32 | 全模型/损失 | [继承 abcm r3] | 数值口径 |
| `variant` | `us_rnn_weekly_r1_ohlcv_ohlc4_logcap` | pack/scaler/checkpoint/serving 身份; **禁止加载任何 abcm 权重** | [用户 2026-09-07] | fresh round |
| `artifact_schema` | `pack=1; checkpoint/resume=1; serving=1; epoch_metrics=v1` | 本项目独立编号, 与 abcm 的 schema 不共享命名空间 | [用户 2026-09-07] | 防漂移 |
| `p14_resume` | 每 epoch 末原子写 `.resume.pt` (model + optimizer + 早停状态 + RNG), 新 ep 覆盖旧文件; 正式 checkpoint 落盘后删除 resume | **无此保护不得上云** | P14 | ep 级中继保护 |
| `p14_gpu` | `_GpuPack`: fields/close/labels/scaler 一次性 `to(device)` 常驻; per-step 采样与前处理全 torch 算子; epoch 内 loss/metric 累积为 GPU tensor, epoch 末 `.cpu()` 同步一次 | CPU 路径仅作 selftest fallback | P14 | GPU 全调度 |

### 3.5 合成与评价

| 参数 | 当前值 | 约束 | 来源 | 影响 |
|---|---:|---|---|---|
| `formal_aggregation` | 3 个 seed 的 score 各自逐日**截面 z-score 后等权平均** | ★ 先归一再平均 —— 单头输出的量级不像 abcm 的 `alpha.mean` 那样被 `cs_zscore` 约束过, 跨 seed 尺度可能不同, 直接平均会让某个 seed 支配 | [用户 2026-09-07 结构推论] | 终端因子 |
| `serving_granularity` | 年度硬切 (1/1 换 checkpoint, 全年冻结) | - | [继承 abcm r3] | 时变响应 |
| `eval_horizons` | 20 日 (主) + 10 日 (辅) | 与标签窗对齐 | [继承 abcm r3] | 评价窗 |

### 3.6 符号表 (SPEC.4 公式中出现的记号)

| 记号 | 中文含义 | 定义 |
|---|---|---|
| `logcap_z` | **规模通道** | 第 7 通道的值 = `zscore_cs(log(market_cap))`, 见 `cap_repr` (SPEC.3.1) 与 SPEC.4.1 |
| `identity_support` | **身份支持掩码** (记作 `identity_support(t,i)`) | 标的 `i` 在日期 `t` 是否落在 universe 内 = `is_modelable==1` ∩ `t ∈ [ipo, delist]`, 见 `universe` (SPEC.3.1) |
| `rank_cdf` | **截面秩变换** (记作 `rank_cdf(·)`) | 域内截面上把收益映射到经验分布分位 (0,1); 与 abcm r3 pack 的 `y_rsq` / `y_mse` 同一实现 |
| `cs_zscore` (公式中简写 `z`) | **截面标准化** | 单日截面上 `(x − mean) / (std + 1e-8)`, 统计量只在 `identity_support` 域内计算 |
| `winsor±5MAD(·)` | **截面截尾** | 域内按中位数 ± 5 倍中位绝对偏差 clip, 见 `cap_winsorize` (SPEC.3.1) |
| `_forward_returns` | **前瞻收益** (记作 `_forward_returns(t,h)`) | `close[t+h+1] / close[t+1] − 1`, 与 abcm r3 同一实现; `h` 取 `short_horizon` 或 `long_horizon` |

---
## 4 因子定义

### 4.0 输入张量

对交易日 `T` 与标的 `i`, 构造 `X(i,T) ∈ R[150, 7]`, 字段顺序**严格固定**为
`[open, high, low, close, volume, ohlc4, logcap_z]`。

四个价格通道由 `gild_us_eq_stock_1d_close` 等名义价矩阵与 `gild_us_eq_stock_1d_adj_factor`
在消费层相乘现算 (matrix 只出名义价与因子两个事实); 日期与标的的可用范围由
`gild_us_eq_stock_1d_is_active` 给出。张量构造如下:

```text
窗口 = 最近 150 个 gild 交易日 [T-149, T] (正序), 按 30 × 5 分块 → [30, 7, 5]
通道 0-3, 5 (open/high/low/close/ohlc4):  除以 T 日复权 close
    复权价 = gild_us_eq_stock_1d_{open,high,low,close} × gild_us_eq_stock_1d_adj_factor
通道 4   (volume):                        gild_us_eq_stock_1d_volume, 保持原值 (不复权, 不缩放)
通道 6   (logcap_z):                      gild_us_eq_stock_1d_market_cap → 逐日截面 z-score, 见 §4.1
窗口的日期轴与股票轴: gild_us_eq_stock_1d_is_active ∩ gild_us_eq_stock_static_is_modelable
                     ∩ gild_us_eq_stock_static_{ipo,delist}_days 给出的支持区间
再经位置级 (150,7) scaler: 均值中心 → MeanAD±7.5·MAD 截尾 → z-score (anchor < 2019)
缺失 → 0
```

### 4.1 规模通道 (第 7 通道) 的构造

对窗口内**每一个日期 `t`** (不只是末日 T) 各自独立计算:

```text
domain(t)   = identity_support(t)                       # abcm r3 宽域, 见 SPEC.3.1
c(t,i)      = market_cap(t,i)                           # as-traded 总市值, 美元
raw(t,i)    = log(c(t,i))                    if c(t,i) > 0 else NaN
w(t,i)      = clip(raw(t,i), m(t) ± 5·MAD(t))           # m/MAD 均在 domain(t) 内的有限值上算
logcap_z(t,i) = (w(t,i) − mean_domain(w(t,·))) / (std_domain(w(t,·)) + 1e-8)
              = 0                            if c(t,i) 缺失                    # ← SPEC.9 R2
```

**方向**: `logcap_z` 越大 = 当日截面里市值越大。缺失填 0 使其落在**截面中位规模**的位置。

**为什么不除以窗口末日值** (与五个价格通道不同): 价格通道除以末日 close 是为了消掉"绝对价位"这个无信息量纲、只留形态; 而规模通道要的**恰恰是绝对位置** —— "这是一只大盘股还是小盘股"。除以末日会把它变成"窗口内市值涨了多少", 而市值变化 ≈ 价格变化 (实测 `marketcap ≡ close × shareost`, 见 `matrix/gild/us_eq_stock_market_cap.py` 局限②), 与 close 通道共线, 增量归零。截面 z-score 同时解决了量纲与时间漂移两个问题。

### 4.2 模型

```text
X [N, 30, 7, 5]
  → ResNet1D(valid k3→ELU→k3 + shortcut k5, out=16, 无 BN/bias)
  → 双向 GRU(hidden=64, layers=2, dropout=0.1)
  → out[:, -1]                                    # [N, 128]
  → Linear(128 → 1)                               # ★ 单打分头
  → score [N]                                     # 当日截面 score, 落盘值
```

### 4.3 目标函数

单日截面 `t`, 在 `train_mask` 内的样本上:

```text
s  = z( score )                                   # 域内截面 z-score
yr = z( y_rank )   ,  y_rank = rank_cdf(fwd_total_ret_20)
ym = z( winsor±5MAD( y_raw ) ) ,  y_raw = fwd_total_ret_10

L_rankic = 1 − ( sᵀ·yr / N )                      # = 1 − Pearson(s, yr)  ∈ [0, 2]
L_mse    = mean( (s − ym)² )
L        = L_rankic + λ · L_mse         ,  λ = 1.0
```

> `sᵀ·yr / N` 即两个已 z-score 向量的 Pearson 相关。由于 `yr` 是**秩变换后**的标签,
> `Pearson(s, rank(y))` 就是 Spearman 相关 (RankIC) 的标准可微代理。

**早停** (用户 2026-09-07 裁定, 与训练损失**同一函数**):

```text
val_loss(epoch) = mean_{t ∈ 验证年, effective}  L(t)          # 同一个 L, 同样的 λ
best_epoch      = argmin val_loss
```

验证年末尾 `LONG_HORIZON + 1 = 21` 个交易日的标签落在验证年之外, 整天跳过。

### 4.4 口径歧义消融 (实现选项与选定理由)

| # | 歧义点 | 候选方案 | 选定 | 理由 |
|---|---|---|---|---|
| D1 | RankIC 如何可微 | (a) 对 label 做秩变换、pred 侧只 z-score, 取 Pearson; (b) soft-rank / 可微排序 (Blondel 2020); (c) pairwise hinge 代理 📖 `1809.09441` Eq.8 | **(a)** | (a) 无额外超参、无 O(N²) 开销、与 abcm 的 `rank_cdf` 标签共用同一份 pack 字段, A/B 可比性最好。(b) 引入正则强度超参且在 N≈5000 的截面上代价高。(c) 是 pairwise 而非 rank 相关, 与用户"目标函数学 rankic"的原话不符, 记为 r2 备选消融。 |
| D2 | MSE 项的标签口径 | (a) 直接对 raw 收益 (不归一); (b) raw → 截面 z-score; (c) raw → winsorize → 截面 z-score | **(c)** | (a) 不可行: raw 收益量级 ~1e-1 而 score 经 z-score 后 ~1e0, MSE 项会把 score 整体压向 0 并支配梯度。(b) 美股截面存在单日 +300% 级别的真实极端值, 不截尾会让 z-score 被少数点决定。(c) 保留 raw 的**分布形状** (厚尾、偏度 —— 这正是秩变换丢掉、而 MSE 项要补回的信息), 只归一化尺度。★ 截尾阈值 ±5·MAD 是 [假设], r1 后需做敏感性回填。 |
| D3 | MSE 项用哪个 horizon | (a) 与 RankIC 同用 long=20; (b) 用 short=10 | **(b)** | 沿用 abcm r3 "短窗学方向/幅度、长窗学解释力" 的双标签设计, 使两项承担不同时间尺度而非同一目标的两种写法; 且 pack 内 `y_mse` 字段已是 short 窗, 无需重算。同用 long 记为 r2 消融项。 |
| D4 | 市值截面 z-score 的域 | (a) 全池 (含域外); (b) `identity_support` 域内 (与标签排名同域) | **(b)** | 与标签 `rank_cdf` 的排名域一致, 否则特征与标签的"截面"指的不是同一群标的。 |
| D5 | 跨 seed 聚合 | (a) 直接对 3 个 seed 的 score 等权平均 (abcm 做法); (b) 各自截面 z-score 后再等权平均 | **(b)** | abcm 的 `alpha.mean` 来自已 `cs_zscore` 的 16 个头, 量级天然可比; 本项目单头 `Linear` 输出无任何归一化约束, 不同 seed 的输出尺度可能相差数倍, 直接平均等于让尺度最大的 seed 支配。 |
| D6 | 市值缺失处理 | (a) fillna=0; (b) 追加 0/1 可得性指示通道 (8 通道); (c) 后移训练年链避开低覆盖年 | **(a)** [用户 2026-09-07 裁定] | agent 已提示 (a) 的伪信号风险 (0 同时编码"中位规模"与"数据缺失", 且 2009-2018 训练期覆盖仅 55-60% 而 2020+ 推理期 98-100%, 训推分布错位), 用户选择 (a) 以与 abcm 的缺失口径完全一致。风险监控方案见 SPEC.9 R2, 该项**必须在 r1 结果出来后复核**。 |

### 4.5 时间对齐 (T 时刻能用哪些数据)

| 环节 | 可用数据 | 声明 |
|---|---|---|
| 特征窗 | `[T-149, T]` 的复权 OHLCV 与市值 | 全部为 `ann_date ≤ T` 的已公开信息; `MatrixAdapter` 的双 index PIT 切片保证 |
| scaler | 拟合窗固定为 `< 2019`, 对 2019+ 的所有年份**冻结不再更新** | 训练与推理共用同一份统计量, 不含推理年信息 |
| 标签 | `fwd_ret(T, h) = close[T+h+1] / close[T+1] − 1` | 只在训练/验证阶段消费; serving 推理**不读任何标签** |
| 模型年切换 | 年度硬切: 第 `Y` 年的每一天都用 `checkpoint(Y)` 推理 | `checkpoint(Y)` 的训练标签终点 `≤ Y-1` 年末, 由 manifest 的 `label_cutoff ≤ train_asof` 强制 |
| score → 交易 | T 日收盘后出 score, **T+1 收盘成交** | P13 铁律, 见 SPEC.7 |

### 4.7 代码组织 (用户 2026-09-07 裁定)

三个文件, 职责单向依赖 `feature → train → factor`, 不反向 import:

| 文件 | 职责 | 边界 (不做什么) |
|---|---|---|
| `exploration/feature.py` | 读 7 个 matrix → 复权价与规模通道派生 (§4.0/§4.1) → pack 扩维 (继承 abcm r3 前 6 维, §5.3) → 位置级 scaler → `_GpuPack` / dataloader (P14 GPU 全调度) | 不含模型、不含损失、不含训练循环; 不写 raw→matrix 逻辑 (那属于 `matrix/gild/`) |
| `exploration/train.py` | 模型定义 (§4.2) + 目标函数 (§4.3) + 年链训练 + 早停 + P14 `.resume.pt` 中继 + 推理出分 | 不重复实现数据加载 (调 `feature.py`); 不做因子评价 (那属于 backtest skill 的标准产物) |
| `exploration/factor.py` | **`BaseFactor` 子类** —— `calc()` 加载 checkpoint 出当日截面 score | ★ **P0 铁律**: 只从 `quant_core.factor` 导入声明符号; **不 import `feature.py` / `train.py`** (P5 standalone —— standard 入库后 research 目录不存在时仍须能独立 import + 运行) |

**为什么 factor.py 不能复用另外两个文件**: P5 standalone 铁律要求 standard 包脱离 research 目录
可独立运行。推理所需的最小逻辑 (读 checkpoint → 构 7 通道张量 → 前向) 必须在 factor.py 内自包含,
或由 `quant_core.factor.ops_inline` 在入库时内联。这与 [[us_abcm_research]] 的 `factor.py` 同一约束。

**因子研究/评价的落点**: IC / 分组 / 净值 / 标准六件套一律走 backtest skill 的
`run_score_backtest` 标准产物, 不在这三个文件里自写。SPEC.8 的 A8 (λ 敏感性) / A9 (规模通道增量) /
A10 (vs abcm 并列) 三项自定义研究另落 `exploration/analysis_*.py`, 与三文件划分不冲突。

### 4.6 代码方向声明 (强制)

| 场景 | SPEC 描述 | pandas/numpy 默认 | 代码必须写成 |
|---|---|---|---|
| score 方向 | score 越大 = 预期未来 20 日收益越高 | — | `L_rankic = 1 − corr(...)` (最小化 → 最大化相关); **不取负号** |
| 分组 | 组 `G20` = score 最高 | `pd.qcut` 升序 (组 0 = 最小) | 直接用升序, 报告里显式写 `G01 = 低分, G20 = 高分` |
| 排名 | 多头 = score 前 N | `rank` 升序 | `rank(ascending=False)` 或 `nlargest` |
| 标签时序 | T 日信号 → T+1 建仓 → T+21 平仓 | 当期无 shift | `_forward_returns`: `out[t] = close[t+h+1] / close[t+1] − 1` |
| 市值方向 | `logcap_z` 越大 = 市值越大 | — | 不取负; 若 r1 发现模型学成"小盘偏好", 那是模型结论不是符号错误 |

---
## 5 数据合约

### 5.1 matrix 依赖

轴: 全部为 `9,235 交易日 × 9,574 chain_id`, MultiIndex `(ann_date, biz_date)` 且 `ann == biz`。
列键是 **chain_id 而非 ticker** —— 判据与实测见 [[us_abcm_research]] SPEC §5.0 (ticker 会变会复用;
ISIN 有 36 处区间重叠撞码; 只有缝合后的 innercode 在区分性上不出错)。

| 字段 | matrix | 用途 | PIT 口径 | 缺失处理 | 状态 |
|---|---|---|---|---|---|
| 名义四价 | `gild_us_eq_stock_1d_{open,high,low,close}` | × 复权因子 → 通道 0-3 | ann==biz; as-traded 未复权 | 量级门 `(1e-6, 1e7)` 已在 matrix 层剔哨兵 | **BUILT** 1990-01-02—2026-09-02 |
| 成交量 | `gild_us_eq_stock_1d_volume` | 通道 4 (不复权) | 同上 | 负值置 NaN | **BUILT** 非空率 99.92% |
| 复权因子 | `gild_us_eq_stock_1d_adj_factor` | 与四价相乘得全收益复权价 | **价格水平非 PIT 安全** (前复权含未来分红), **收益率安全** | 已去瞬态尖峰 + 整链剔 100 条缺陷链 (带前视, 见 SPEC.9 R1) | **BUILT** |
| **总市值** | **`gild_us_eq_stock_1d_market_cap`** | **通道 6 (规模)** | ann==biz; as-traded 未复权; **弱 PIT** (股本回溯修正不可判) | 见 SPEC.9 R2 | **★ 本轮新建 (2026-09-07), BUILT** |
| 活跃掩码 | `gild_us_eq_stock_1d_is_active` | universe 支持区间 | 由 chain 缝合段区间投影 | — | **BUILT** |
| 可建模池 | `gild_us_eq_stock_static_is_modelable` | universe 身份门 | 活跃区间内至少一根复权价有效 | fail-closed | **BUILT** 池内 7,335 |
| 上市/退市端点 | `gild_us_eq_stock_static_{ipo,delist}_days` | 支持区间端点 | 链级常量 | — | **BUILT** |

**不进入本因子的字段** (显式禁止, 防止身份静默漂移): `amount` / `turnovervalue` / provider VWAP /
VWAP proxy / turnover / ADV252。市值**只作为第 7 通道特征**, 不作任何加权 (分组与早停一律等权)。

### 5.2 新建 matrix 的字段语义交叉验证 (Task C)

`gild_us_eq_stock_1d_market_cap` 为本轮新建, 已完成语义验证:

| 检查 | 方法 | 结果 | 判定 |
|---|---|---|---|
| 字段含义 | 读 `.data/raw/gild/FIELD_INDEX.md` 与 `us_eq_stock_quote_1d/README.md`: `US_DailyQuote.MarketCap` = 总市值 (美元), `ShareOST` = 总股本 | 与 SPEC 预期一致 | ✅ |
| 口径自洽 | 三年 (2012/2019/2024) 各 55 万~130 万行实算 `\|marketcap − close×shareost\| / marketcap` | 中位 **0**, p99 **2e-16**, >1% 占比 **0.0000%** | ✅ 源表市值 ≡ 未复权收盘 × 总股本 |
| 轴一致性 | 与 `gild_us_eq_stock_1d_close` 逐项比对 index / columns | `(9235, 9574)`, index 完全一致 **True**, columns 完全一致 **True** | ✅ 可直接与价格面板对齐, 无需 reindex |
| 覆盖率 (raw 全库口径) | 逐年统计「有市值的列数 / 有价格的列数」, 分母含**池外标的** | 2005 55.2% · 2010 55.7% · 2012 56.2% · 2015 60.2% · 2019 85.5% · 2022 98.7% · 2025 100.0% | ℹ️ **不是模型看到的口径** |
| **覆盖率 (域内口径, 0.1.2 勘误)** | pack 构建实测: 「域内有市值 / 域内标的数」, 域 = `identity_support` | 2006 **81.0%** · 2009 **80.9%** · 2012 **87.2%** · 2015 88.9% · 2018 **90.7%** · 2019 93.1% · 2022 98.6% · 2025 99.6% | ✅ **这才是模型实际看到的**; 训练期最低 80.7%, 而非 55% |
| 缺失形态 | 2012 年按 chain 分组算逐链非空率 | **整只链全缺 43.6%** / 全有 55.4% / 部分缺仅 **1.0%** | ⚠️ 不是零星缺格, 是半个池子整只没有 |
| 量级污染 (端点) | 五年扫 `marketcap ≤ 0` / `< 1e5` / `shareost > 5e10` | `≤0` **0 条**; `<1e5` 0.0008%~0.0065%; `shareost>5e10` 仅 **2 条**, 都是 `XRX!ZA` 的 2019-08-02/08-05 | ✅ matrix 层股本侧量级门 |
| **瞬态跳变 (中间)** | 全库 despike: 偏离前后 5 个有效值的中位数 >3 倍 **且** 前后邻域彼此一致 <1.5 倍 | **63 条 / 33 个标的** (基数 19,180,379 stock-day / 7,878 innercode); 含 2020-05-20~22 的批量事故 (7 只票集中跳变 23~141 倍) | ✅ matrix 层 `despike_shares`, 判据在股本侧、掩码施加于市值 |
| 市值上限门 | 扫 `marketcap > 4e12` 的 641 个 stock-day 逐一核对 | AAPL/GOOG/GOOGL/MSFT/NVDA **全部真实** (2025-26 年确实到 4-5 万亿), 仅 XRX!ZA 的 6.75e12 为假 | ✅ **故意不设**市值上限门, 判据只留股本侧 |
| `XRX!ZA` 身份核查 | 查 basicinfo + chain_lineage | 旧 Xerox Corp., `secucategory=74` 普通股 ∩ `secumarket=78` NYSE, 1961 上市, 2019-08-05 因重组为 Xerox Holdings 终止; chain 切成 `g7000084`(旧) / `g7013941`(新) 两条 (两段在 2019-08-05 首尾重叠触发 B1 保守漏缝, 旧段末价 29.34 = 新段首价 29.34) | ✅ **应留在 universe** —— 剔除会引入幸存者偏差; 问题只在那 2 天的股本值 |
| 股本时点性 | 逐链统计 `shareost` 的年内不同取值数 | 全年恒定的链仅 **6~11%**, 中位 4~7 个取值 | ✅ 是真实时序量, 非"当前股本回填全历史"; 但回溯修正不可判 → 弱 PIT |

### 5.3 pack 构建 (★ 与对照组的共享面)

不重建整份 pack, 而是**继承 abcm r3 weekly pack 后增量扩维**:

```text
源 pack: rounds/r3/cache/pack_us_abcm_weekly_r3_ohlcv_ohlc4_ex_atri.pt   (abcm 侧, 只读)
  ├─ 逐字继承 (不重算): dates / symbols / close_adj / y_mse / y_rsq / y_eval /
  │                    base_train_mask / scaler[前6维] / identity 与支持区间口径
  ├─ 新增:            fields 第 7 通道 logcap_z + scaler 第 7 维统计量
  └─ 重算:            feature_eligibility (7 通道后重新判定末日可用性)
落点: factor/panyue/us_rnn_research/rounds/r1/cache/pack_us_rnn_weekly_r1_ohlcv_ohlc4_logcap.pt
```

**为什么继承而非重建**: ① 最贵的 KNN240 同伴门与前 6 维的三遍流式 scaler 拟合不必重跑;
② 训练样本域、标签、股票轴与对照组**逐格相同**, A/B 差异不含数据噪声;
③ 前 6 通道数值逐位相同, 使"结构+损失+第7通道"三项成为仅有的变量。

**校验门** (pack 构建时 fail-closed): 前 6 维 fields 与源 pack 逐元素相等 (allclose, atol=0);
`dates` / `symbols` / `base_train_mask` 逐项相等; 第 7 维有限值占比按年打印并与 §5.2 覆盖率表对账。

**交付重建**: pack 是运行产物不入 git。handoff 时按本节口径 + `matrix_contract` 重建;
源 pack 不可得时, 按 abcm SPEC 0.5.0 §5.0 的宽域定义重建全部 7 通道 (数值等价, 代价是重跑 KNN 门)。

### 5.4 Dependency / Mask 声明

`calc()` 阶段 (推理) 的 `Dependency`:

| field | matrix | window | 频率 | PIT | 缺失处理 |
|---|---|---:|---|---|---|
| `open` / `high` / `low` / `close` | `gild_us_eq_stock_1d_{同名}` | 200 | 1d | ann==biz | 保持 NaN, 由 `feat_day_available` 判准入 |
| `volume` | `gild_us_eq_stock_1d_volume` | 200 | 1d | ann==biz | 同上 |
| `adj_factor` | `gild_us_eq_stock_1d_adj_factor` | 200 | 1d | 收益率安全 | 同上 |
| `market_cap` | `gild_us_eq_stock_1d_market_cap` | 200 | 1d | 弱 PIT | **fillna 0** (在 `logcap_z` 计算后) |

> `window=200` = `LOOKBACK=150` + 余量 (容忍停牌与月初对齐)。**与 §3.1 的 `history_window_bars=3000` 不是一回事**: 后者是 **pack 构建期**的 matrix 拉取窗 (KNN240 同伴门与 scaler 拟合需要更长历史), 前者决定**逐 bar 推理**每次载入多少历史 —— 取 3000 会多载 15 倍数据而不改变任何输出。

**Mask**: 无独立 Mask 声明。universe 门 (`is_modelable` ∩ `[ipo, delist]`) 在 pack 构建期一次性
施加于价格面板, 不走 `BaseFactor.masks` 运行时注入 —— 与对照组同一路径。

---

## 6 因子集声明

单 Factor 类, `origin = self_built`, 架构路径 `single_stage`, **不含 matrix_derived 中间因子**。

| 类名 | factor_code | factor_name | category | frequency | origin |
|---|---|---|---|---|---|
| `Factor` | `US_RNN_WEEKLY` | 美股RNN截面打分因子(周度特征) | other | D | self_built |

> daily 路径 (lookback=30 / 6×5) 属同构扩展, 本轮**不启动**; 若 r2 启动, 将作为第二个 Factor 类
> `US_RNN_DAILY` 加入本节, 届时 SPEC.6 转为多因子模式。

---
## 7 Backtest 参数表

### 7.1 score 计算参数 (`FactorRunner.run_many`)

| 参数 | 值 | 来源 |
|---|---|---|
| `start` | `2020-01-01` | [继承 abcm r3] formal 起点; 2019 是 pre-roll 不发布 |
| `end` | `2026-09-02` | gild 美股行情当前水位 |
| `universe` | abcm r3 宽域 (SPEC.3.1) | [用户 2026-09-07] |
| `close_field` | `gild_us_eq_stock_1d_close` | 名义价, 对齐日期/标的 |
| `adj_factor_field` | `gild_us_eq_stock_1d_adj_factor` | 非米筐默认, 显式指定 |
| `skip_post` | 不设 | 常规路径 |

### 7.2 标准 Backtest 参数 (`FactorScoreBacktestParams`)

| 参数 | 值 | 来源 |
|---|---|---|
| `rebalance_period` | `20` | [继承 abcm r3] 与 `long_horizon` 对齐; 10 日档作为附加分析另跑一次, 见表下注 |
| `entry_lag` | `1` | **P13 铁律**: T0 出信号, T+1 收盘调仓 |
| `n_groups` | `20` | [经验 [[factor-analysis-standard-set]]] 主档 20 组; 10 组档另跑一次, 见表下注 |
| `direction` | `1` (score 高 = 多头) | SPEC.4.6 |
| `winsorize_sigma` | `None` | 显式 no-op — score 已在 §3.5 做截面 z-score, 不重复处理 |
| `standardize` | `none` | 显式 no-op — 同上 |
| `neutralize_industry` | `False` | 美股行业分类未接入 gild chain 轴; 风格剥离在评价层单独做 |
| `benchmark` | `^GSPC` (S&P 500) + `^IXIC` (NASDAQ Composite) | [继承 abcm r3 的相对基准口径] |
| `min_listing_days` | `None` | universe 的 `[ipo, delist]` 支持区间已在 pack 期施加 |
| `exclude_st` | `False` | 字段实现是 A 股 matrix, 美股无 ST 制度 |
| `exclude_suspended` | `False` | 字段实现是 A 股 matrix; 停牌由 `gild_us_eq_stock_1d_is_active` 在 universe 层承担 |
| `exclude_untradeable` | `False` | 字段实现是 A 股 matrix; 可交易性同上由 universe 层承担 |
| 费率 | 单边综合 **0.0015** (含税, 买卖对称, 纯比例) | **P13 铁律**; `RQAlphaPlusRunner(use_flat_rate_cost=True)` |

> **附加分析档**: `rebalance_period=10` + `n_groups=10` 另跑一次, 与主档 (20/20) 并列报告 ——
> 前者对齐 `short_horizon` 与经验 [[factor-analysis-standard-set]] 要求的 10 组档, 后者对齐
> `long_horizon` 与 abcm r3 的可比口径。两档参数除这两项外完全相同。
>
> 费率与时点两项不接受"实现细节"绕过。分层回测同样计费 (P13: 因子分层不再零费率)。

### 7.3 Runtime / artifact 输入 (模型类因子必填)

| 参数 | 值 |
|---|---|
| `training_mode` | `inference_only` |
| training_mode 语义 | `calc()` 只加载 checkpoint 推理, **不得隐式训练**; checkpoint 缺失返回 NaN 并写 warning |
| `runtime_env` | 训练 = `aliyuncs` GPU Pod (2 × 5090 或等价, 3 seed MPS 并行); 推理 = `local` / 同 GPU |
| `artifact_inputs` | `rounds/r1/checkpoints/stage1/us_rnn_weekly_r1_ohlcv_ohlc4_logcap/seed{S}/year{Y}.pt` (S ∈ 3 seed, Y ∈ 2019–2026) + 同变体 scaler |
| `required_env` | 无 (artifact 路径由 `AQH_FACTOR_ROUND_DIR` 派生, 不藏在环境变量里) |
| checkpoint manifest 必录 | `train_asof` / `label_cutoff` / `serving_start` / `serving_end` / `symbol_universe_asof` / `eligibility_policy` / `scaler_path` / `code_sha256` / `pack_sha256`; 强制 `label_end ≤ train_asof` |

---

## 8 Backtest 预期 (锚点)

> **★ 验收原则 (本项目特有)**: 依赖报告 `2510.14156` 的核心实证是 —— 换损失函数时**截面 IC 几乎不动
> (0.0761~0.0767) 而组合收益差 3 个百分点**; 本地经验 [[ic-vs-topn-tail-decoupling]] 独立记录了同一现象
> (Stage-2 树 IC 0.120 / 胜率 83% 但 Top20 超额 −15%)。因此**不得用 IC 单指标判定本项目成败** ——
> 一个以排序为目标的模型必须同时看头部组合表现, 二者背离本身就是结论。

| 锚点 | 判定口径 | 参考值 |
|---|---|---|
| **A1 受控对照有效性** | r1 pack 的前 6 维 fields / dates / symbols / base_train_mask 与 abcm r3 weekly pack **逐元素相等** | 硬门, 不等即 fail-closed; 无参考值 |
| **A2 训练可学习性** | 训练 loss 逐 epoch 下降且 `L_rankic` 分项 < 1.0; `grad_clip_rate` 与 `grad_norm` 有界 | ✅ **PASS** —— 24/24 训练全部收敛, best 时 val_ic 中位 **+0.1323**、train_ic 中位 +0.1232; 合计 761 epoch, best_epoch 中位 8 (分布 1-22), 总 epoch 中位 29 |
| **A3 早停对称性生效** | `best_epoch` 由验证集 `total_loss` 唯一决定; epoch_metrics 中不存在第二个早停口径 | ✅ **PASS**, 且**对称口径没有代价**: best 之后 val IC 还能再涨 >0.005 的 **0/24**, 增量中位 −0.0051 / 最大 −0.0001 —— 用 total loss 选点与用 val IC 选点结论一致 |
| A4 IC 区间 | 20 日 RankIC 均值 (2020-2026 formal 段, 宽域) | ✅ **实测 +0.1066** (预期 0.04~0.12 的**上沿**); ICIR 年化 13.44; 逐年 2020 **+0.024** / 2021 +0.120 / 2022 +0.110 / 2023 +0.126 / 2024 +0.127 / 2025 +0.110 / 2026 +0.147 |
| A5 IC 胜率 | 逐日 RankIC > 0 的比例 | ✅ **实测 80.1%** (预期 > 65%); 逐年 61.7% / 82.1% / 76.1% / 84.4% / **94.0%** / 74.8% / 92.5% |
| **A6 头部组合 (主验收)** | 20 组 G20 多头的**绝对年化 + 相对基准年化 + 最大回撤**, NET 千 1.5 | ⚠️ **勉强 PASS 但实质偏弱**: 绝对年化 **+17.64%**, 回撤 **−51.30%**, Sharpe 0.57; 相对 ^GSPC(价格指数) +3.67% 但相对 **^IXIC 全收益仅 +0.75%**; 10 组档 G10 对全收益基准 **−2.01% (跑输)**。★ 价格指数不含分红, 会高估超额约 1.5pp/年, 结论以全收益口径为准 |
| A7 分组单调性 | 20 组累计收益柱状图的秩相关 ρ | ❌ **未达标**: 20 组 **ρ=+0.447** / 10 组 +0.539, 均低于 0.6 预期 —— 中间组次序噪声大, 信号集中在两端 (G1 年化 −31.85% / G20 +17.64%) |
| **A8 λ 敏感性** | `λ ∈ {0, 0.5, 1.0, 2.0}` 四点的 A4/A6 对比 (λ=0 即纯 RankIC) | 无先验; 本轮唯一超参扫描, 用于回答"MSE 副项有没有用"。★ 按 §3.3 的量纲关系, 四点的**有效配比**是 纯RankIC / 等权 / MSE 2× / MSE 4×, 报告按有效配比解读 |
| **A9 规模通道增量** | 与"同结构同损失但只有 6 通道"的变体对比 A4/A6 | 无先验; 若增量 ≤ 0, 触发 SPEC.9 R2 的伪信号复核 |
| **A10 vs abcm r3 对照** | 同窗口同域同费率下, `US_RNN_WEEKLY` 与 `US_ABCM_RGRU_COMBINED` 的 A4/A6 并列表 | 无先验; 这是本项目的立项问题本身 |

> A8/A9/A10 三项各需一次独立训练集合。A8 与 A9 属于本 SPEC 授权的 r1 消融范围;
> A10 只需读取 abcm 侧已有 r3 产物, 不产生新训练。
>
> **相位检验 (强制附加)**: 依据经验 [[rebalance-phase-sensitivity]], A6/A7 的任何结论必须附
> 20 日步长下起点偏移 `0/5/10/15` 四相位的结果; 单相位格点选出的配置一律不作数。

---

## 9 前视偏差清单

- [ ] **R1 缺陷链剔除带前视 (继承自数据层, 用户已明确接受)**: `gild_us_eq_stock_1d_adj_factor` 用
  **全历史统计**判定 100 条缺陷链再从**全部历史**剔除, 实盘不可能预知哪些标的的供应商复权会出问题。
  故基于本因子的一切回测结果**偏乐观**, 报告中须显式声明。原始 OHLCV 不受此剔除影响。
  (原始裁定见 [[us_abcm_research]] SPEC §9)
- [ ] **R2 ★ 市值通道的缺失伪信号 (本轮新增, 高优先监控项)**: **0.1.2 勘误** —— 立项时引用的
  「训练期覆盖 55-60%」用错了分母 (那是 raw 全库口径, 分母含池外标的)。pack 构建实测的**域内**
  覆盖是: 2009 **80.9%** / 2012 87.2% / 2015 88.9% / 2018 **90.7%**, 推理期 2020-2026 为 95.7%-99.9%。
  训推落差因而是 **~81% → ~98%** 而非 55% → 98%, 风险量级明显低于立项时的估计, 但方向不变。
  缺失形态仍是**整只链全缺**。按 `fillna=0` 口径,
  第 7 通道的 0 在训练期同时编码"中位规模"与"这是一只 2019 年前 gild 没记市值的老票", 后者
  与"老票/小票/低流动"高度相关 —— 模型可能把它学成信号, 而该"信号"在覆盖率补齐的推理期自动失效。
  **用户 2026-09-07 裁定采用 fillna=0**, agent 已提示风险。**必须监控**:
  ① A9 规模通道增量若 ≤ 0, 立即做 6 通道 vs 7 通道的逐年分解;
  ② 按"训练期市值是否缺失"把 formal 段标的分两组, 比较两组的 IC 与头部贡献, 若差异显著则确认伪信号;
  ③ 逐年记录第 7 通道非零值占比, 与 SPEC.5.2 覆盖率表对账。
  三项任一命中 → 停下来 `AskUserQuestion`, 不得自行改口径。
  ★ 监控项 ③ 的对账入口已实现: `feature.cap_coverage_by_year()`, pack 构建时自动打印并
  写入 pack 的 `cap_coverage_by_year` 字段, `feature.py verify-pack` 可复读。
- [ ] **R3 市值弱 PIT**: `shareost` 的历史回溯修正不可判 (本地无历史快照)。若 gild 在股本调整时
  回溯改写历史行, 市值会带轻微前视。已在 matrix 层 `known_limitations ③` 记录; 消费端按弱 PIT 对待,
  不把市值用于任何**当日决策的硬门** (它只是特征之一, 不做筛选)。
- [ ] **R4 scaler 前视**: 拟合窗固定 `< 2019` 且对 2019+ 全部年份冻结, 不含任何推理年信息。✅ 已规避
- [ ] **R5 标签泄漏**: `fwd_ret(T,h) = close[T+h+1]/close[T+1] − 1`; 验证年末尾 `h+1 = 21` 天整天跳过;
  serving 推理路径不加载任何 `y_*` 字段 (由 pack 双加载器分离保证)。✅ 已规避
- [ ] **R6 warm-start 跨年泄漏**: 第 `Y` 年 checkpoint 只能由第 `Y-1` 年同 seed checkpoint 热启,
  且其训练标签终点 `≤ Y-1` 年末; 缺前一年即响亮失败, 不静默降级为冷启。✅ 由 manifest 门保证
- [ ] **R7 调仓时点**: T0 出信号, **T+1 收盘**成交; 禁止信号日当日成交。P13 铁律。✅
- [ ] **R8 universe 幸存者偏差**: 池内**保留已退市证券** (abcm 侧实测占轴 32.8%), 整体剔出会引入
  幸存者偏差。✅ 已规避
- [ ] **R9 多相位假象**: 单一调仓相位的头部结论可能是相位假象 (经验 [[rebalance-phase-sensitivity]]:
  同分数四相位 S&P 超额 +11.4 / −2.4 / +3.8 / +4.4)。SPEC.8 已强制四相位检验。
- [ ] **R10 IC 与头部脱钩**: 见 SPEC.8 验收原则。不以 IC 单指标宣告成功或失败。
- [ ] **R11 公告日 PIT (双 index 切片)**: 全部 7 个输入 matrix 的 `ann_date == biz_date` (行情与
  市值都是当日即公开的交易数据, 无公告滞后)。消费统一走 `MatrixAdapter.get_matrix(name, T=截面日期)`,
  由 `ann_date <= T` 的 PIT 切片保证; **禁止**在 factor.py 内绕过 `Dependency` 直接读 matrix。
  ⚠️ 唯一的例外是 `adj_factor` —— 前复权因子的**价格水平**含未来分红信息 (非 PIT), 但**收益率安全**;
  本因子的价格通道全部除以窗口末日复权 close, 消费的是比值即收益率口径, 故不受影响。✅ 已规避
- [ ] **R13 ★ 位置级 scaler 的退化位置放大浮点误差 (r1 construct 实测发现)**: 窗口末日的
  close 除以自己**恒等于 1.0**, 于是位置级 scaler 在 `[:, 149, close]` 处整个退化 ——
  实测 `lo=hi=mu=1`, `std` 落到 `1e-8` 兜底值, 使该位置标准化的放大倍数达 **5000 万倍**。
  float32 下 `36.68 × (1/36.68) = 0.99999994` 只差半个 ULP, 放大后变成 **−2.98**, 与真实
  特征同量级 —— 等于在 900 个输入位置 (30 块 × 7 通道 × 5 天) 里的 1 个注入确定性伪信号。
  **修法**: GPU 路径用**除法** `x / close` 而非乘倒数 `x * (1/close)` —— IEEE 754 保证
  `x / x` 对有限非零 x 精确返回 1.0。修后两路采样 `max_diff=0` (逐位相同)。
  ✅ 已规避; 由 `feature.py verify-pack` 的"两路采样一致"项作回归测试。
  ⚠️ **同型问题存在于 [[us_abcm_research]]** 的 `train_r1._batch_gpu` (float32 乘倒数),
  而其 CPU 路径 `build_day_sample` 用 float64 未暴露; abcm 正式训练全部走 GPU 路径。
  该项已单独登记, 不在本 SPEC 范围内修改。
- [ ] **R12 横截面时序混用**: 所有截面统计量 (`cs_zscore` / `rank_cdf` / `winsor±5MAD` / 损失里的
  Pearson) 一律**在单日截面内**计算, 不跨日期池化; 时序统计量 (scaler 的位置级均值/MAD) 一律
  **在 `< 2019` 锚定窗内**拟合后冻结, 不随推理年滚动。两类统计量在代码中不得共用同一个函数入口,
  避免"看起来是截面其实混了时序"的静默错误。✅ 已规避

---

## 10 历史经验 (§1.4 前视检索注入)

| 经验条目 | 类别 | 注入位置 | 采纳方式 |
|---|---|---|---|
| [[ml_training_observability]] | 成功 | SPEC.3.3 旁路观测量 | 逐 epoch 记录 loss 分项 / IC / RankIC / grad_norm / clip_rate / effective_days, 只记录不反传 |
| [[ic-vs-topn-tail-decoupling]] | 失败 | SPEC.8 验收原则 + R10 | 禁止 IC 单指标验收; A6 头部组合列为主验收锚点 |
| [[rebalance-phase-sensitivity]] | 失败 | SPEC.8 相位检验 + R9 | Top-N 结论强制附 0/5/10/15 四相位 |
| [[factor-analysis-standard-set]] | 成功 | SPEC.7.2 `n_groups` | 10 组与 20 组各出一份, 覆盖用户指定的标准六件套 |
| [[abcm-heads-unaligned-across-seeds]] | 失败 | SPEC.4.4 D5 | 跨 seed 聚合前先各自截面 z-score, 不假定不同 seed 的输出尺度可比 |
| [[us-abcm-liquidity-alpha-concentration]] | 理论 | SPEC.2 何时失效 | 明确宽域超额主要来自低流动段, 容量受限是持续性来源也是风险 |
| [[us-abcm-r4-liquidity-domain]] | 失败 | SPEC.3.1 universe | abcm 侧流动性域重训判负, 故本项目选宽域而非 0.5.0 域 |
| [[cross-zero-denominator-trap]] | 失败 | SPEC.4.1 | 规模通道不做任何除以截面统计量的操作, 避免分母跨零 |
| [[pt_severity_rankic_leakage_check_pending]] | 失败 | SPEC.9 | 结果过优 (如 RankIC > 0.15) 即触发强制泄漏审计, 不当作成功 |
| [[no-code-variable-jargon]] | 反馈 | 全文 | SPEC 与报告中不使用 `logcap_z` 之类变量名作对话术语, 首次出现即定义为"规模通道" |

---

## 11 版本记录

- `0.3.0` (2026-09-07): **★★★ 结项 — 判为失败, 研究关闭** (用户裁定)。完整理由见 §1 废弃说明。
  一句话: **宽域 IC 0.1066 是真的, 但它长在不可交易的低价微盘空头端; 限制到大盘可交易域后
  方向反转; 且这是同一模型族在美股第三次出现同型现象, 属特征集+训练域的结构性边界,
  而本项目的三处改动都在建模层。**
  经验已沉淀 (3 条 entries + 1 份因子笔记):
  [[us_deep_alpha_smallcap_confined]] / [[us_domain_check_before_training]] /
  [[us_backtest_tooling_traps]] / [[factors/us_rnn_research_r1]]。
  **可复用的附带产出** (不随本项目废弃):
  ① `matrix/gild/us_eq_stock_market_cap.py` (美股 chain 轴市值, 两道互补清洗门);
  ② `matrix/fmp/us_index_membership.py` (S&P500 / NDX100 成分掩码 — **域检验的通用基础设施**);
  ③ `exploration/analysis_backtest.py` (因子分析口径六件套 + 相位检验 + 多域评价, 不依赖 RQAlpha);
  ④ featurize SKILL §6.0.1 Blackwell 适配; ⑤ SPEC §9 R13 的 scaler 退化位置数值陷阱。
- `0.2.2` (2026-09-07): **大盘可交易域检验** (用户要求; 详见 `rounds/r1/BACKTEST_REPORT.md` 附录 A)。
  ① **新建域掩码 matrix** `matrix/fmp/us_index_membership.py` → `fmp_us_eq_index_1d_sp500_member`
  与 `..._ndx100_member` (FMP 历史成分 → gild chain 轴两级区间匹配)。S&P 用表内完整名单快照
  (96 个 / 间隔中位 22 天), NDX 用「当前 102 只 + 444 条变动」反向回溯。域内规模 2020-2026:
  S&P 485→497 (真实的 96-99%) / NDX 94→100 (93-96%)。★ NDX 缺口系统性 —— 未命中的
  ASML/AZN/BIDU/JD/PDD 等基本都是 ADR, 被 gild universe 按设计排除, 故 NDX 域实为
  「NDX 100 ∩ 可建模池」。
  ② **★★ 结论: 不是效果减弱, 是方向反转**。三个独立信号同时翻转 ——
  **空头端** 宽域 −31.85% → S&P **+15.76%** / NDX **+11.50%** (因子判定最差的大盘股反而涨最好);
  **多空** +65.35% → **−5.13% / −2.96%**; **单调 ρ** +0.447 → **−0.091 / −0.100**。
  配合 S&P 域 IC **+0.0037** / 胜率 **49.7%**, 判定: **因子信息完全来自小盘/低流动段,
  大盘可交易域内无效且轻微反向**。NDX 的 IC +0.0410 不构成反例 (单调 −0.100 / 多空 −2.96% /
  3-4 相位负超额, 转化不成组合价值)。
  ③ **这是同一模型族在美股上第三次出现同一现象** (前两次: abcm IC 随流动性单调下降
  ADV 前 1000 名 0.042 vs 3000 名后 0.125; abcm r4 流动性域重训判负 + S&P 域择时判负) ——
  更像 ResNet1D+循环编码器+纯量价特征 在美股上的**结构性边界**, 而非单次训练的偶然。
  ④ **对 r2 的影响**: 排除「限制到大盘域」这条路 (那里没有 alpha 可搬); 流动性域重训的
  先验大幅转差; A9 规模通道消融的意义改为"模型有多依赖规模"。仍值得做的是 A10 vs abcm
  并列 (零成本) 与 2020 年归因; **若目标是做出大盘可用的因子, 需用户裁定是否换特征集/换方向**。
  模型 / 参数 / 训练产物均未改动。
- `0.2.1` (2026-09-07): **r1 回测与因子统计完成** (详见 `rounds/r1/BACKTEST_REPORT.md`)。
  ① **平台工具受限**: `run_score_backtest` 的净值段委托 RQAlpha (A 股引擎), 对 gild `chain_id`
  股票轴建不了仓 —— 实测 20 组净值全程恒 1.0 / sharpe=NaN, 而同次运行的 IC 段正常;
  净值改由 `exploration/analysis_backtest.py` 自算 (因子分析口径, 非交易级, 边界见报告 §0)。
  ② **回填 A6 (勉强 PASS 但偏弱)**: G20 绝对年化 +17.64% / 回撤 −51.30% / Sharpe 0.57;
  相对 ^GSPC 价格指数 +3.67%, 但相对 **^IXIC 全收益仅 +0.75%**, 10 组档更是 −2.01%。
  ③ **回填 A7 (未达标)**: 单调性 ρ 20 组 +0.447 / 10 组 +0.539, 低于 0.6 预期。
  ④ **相位检验全正** (0/5/10/15 → +6.44/+7.31/+9.69/+3.74% 超额), 超额**不是相位假象** ——
  对比 abcm 在 S&P 域有一个相位为负。
  ⑤ **★ 多空纸面 +65.35% / Sharpe 2.73 判定不可用**: 空头端 G1 的股价中位 **$1.97**、
  市值中位 **4,240 万美元**, 美股 <$5 基本不可融券做空、微盘借券成本年化 20-100%;
  收益来自拿不到的一条腿。多头端 G20 反而干净 ($11.11 / 4.68 亿 / ADV 与全池相当)。
  ⑥ **判定: r1 不具备入 standard 条件** —— 排序能力真实 (IC 0.1066 / 胜率 80.1% / 六年稳定),
  但经济价值主要在**不可交易的空头端**, 可交易的多头超额太薄。r2 需回答"能否把 alpha
  从空头端搬到多头端"。模型 / 参数 / 数据口径均未改动。
- `0.2.0` (2026-09-07): **r1 baseline 训练完成** (Featurize RTX 5090, 3 seed MPS 并行, 墙钟约 3.5 h / ¥13.2)。
  ① **产物**: 24/24 checkpoint (0 resume 残留) + 21 份 serving score + 1 份 formal 聚合
  (1,676 日 × 7,335 chain, 2020-01-02 → 2026-09-02, 逐日有分中位 5,080)。
  ② **回填 §8 锚点**: A2/A3 PASS, A4 RankIC **+0.1066** (预期区间上沿), A5 胜率 **80.1%**, ICIR 13.44。
  ③ **★ 证伪「λ=1.0 使早停偏早」假设** —— 训练中途曾据两三行日志 (ep15→ep28 的 val IC 局部回升)
  推测早停砍掉了仍在改善的排序能力; 24 份 epoch_metrics 全量检验显示 best 之后 val IC 再涨 >0.005 的
  **0/24**、增量中位 −0.0051, 即 total loss 与 val IC 的选点**一致**。§3.3 的量纲关系 (λ=1.0 有效权重 2×)
  仍是数学事实, 但它不造成早停偏早; A8 的 λ 扫描动机相应修正为「MSE 副项对**头部组合**有无贡献」。
  ④ **过拟合形态已勘定**: best 时 train_ic +0.1232 / val_ic +0.1323 (val 略高), 停时
  train_ic +0.1663 / val_ic +0.0902 —— 典型的 train 涨 val 跌, 早停正确拦住。
  ⑤ **2020 是异类年** (RankIC +0.024 / 胜率 61.7%, 其余年 0.110-0.147), 它既是第一个 serving 年
  (2019 冷启动 pre-roll 的直接下游) 又是疫情年, 归因待 backtest 阶段。
  ⑥ **2021 是最难训的年** (val_ic 0.0562, best_ep 14.7 vs 其他年 6-9)。
  模型 / 目标函数 / 数据口径 / 参数均未改动。
- `0.1.4` (2026-09-07): construct 完成。补 §3.3「两项的量纲关系」—— 两项都作用在单位方差
  向量上, 故 `L_rankic = 1−ρ` 而 `L_mse = 2(1−ρ)`, **同幅度的相关改善在 MSE 项上的下降量是
  2 倍**, λ=1.0 的有效权重因而是 2×、真正等权是 λ=0.5; A8 扫描须按有效配比解读。
  r1 链路 smoke 实测 total ≈ 2.8-3.2 (0.93 + 1.9~2.2) 与解析值吻合。参数不变 (λ 仍为 1.0)。
- `0.1.3` (2026-09-07): 新增 §9 R13 —— construct 阶段由 `verify-pack` 的"两路采样一致"项
  实测抓到: 位置级 scaler 在窗口末日 close 处退化 (`lo=hi=mu=1`, `std=1e-8` 兜底), 放大倍数
  5000 万倍, 使 float32 的半个 ULP 误差变成 −2.98。GPU 路径改用除法后两路 `max_diff=0`。
  同型问题存在于 abcm 的 `_batch_gpu`, 已单独登记。模型 / 目标函数 / 数据口径均不变。
- `0.1.2` (2026-09-07): ★ **市值覆盖率勘误 + A1 硬门实测通过**。① 立项引用的「训练期覆盖 55-60%」
  分母错了 (raw 全库口径含池外标的); pack 构建实测**域内**覆盖 2009 80.9% / 2012 87.2% /
  2018 90.7%, 推理期 95.7%-99.9% —— SPEC.9 R2 的训推落差从 55%→98% 修正为 ~81%→~98%,
  风险量级下修, 用户的 `fillna=0` 裁定不变。② A1 硬门 7 项全部实测 PASS (106s):
  `dates` / `symbols` / `fields[:6]` (5199×7335×6 逐位相等, max_diff=0) / `close_adj` /
  `raw fwd_long` (max_diff=0) / 两个 rank 标签的有值模式与逐日有效数。③ 勘定 rank 标签**不可**
  逐元素比对 —— `rank_cdf` 的 `np.argsort` 对并列值 tie-break 不稳定, 实测差异 100% 落在并列格
  (并列主要来自 fwd=0 的价格未动标的); 验证 `forward_returns` 实现的正确方式是 raw 标签逐元素相等。
  ④ 勘定 `forward_returns` **不得**再对 t 施加 support (它只依赖 t+1 与 t+h+1 的 close,
  close 已被 support 置空; 多施加会与 r3 差 9,414,073 个元素)。⑤ §5.4 `Dependency.window`
  由 3000 改为 **200** —— 3000 是 pack 构建期的 matrix 拉取窗 (KNN240 与 scaler 需要),
  而逐 bar 推理只需 `LOOKBACK=150` + 余量, 取 3000 会多载 15 倍数据且不改变任何输出。
  模型 / 目标函数 / 特征几何 / universe / 训练年链均不变。
- `0.1.1` (2026-09-07): ① 补 §4.7 代码组织 —— `feature.py` (数据+dataloader) / `train.py` (训练+推理) /
  `factor.py` (BaseFactor 推理壳) 三文件单向依赖, 用户裁定; 明确 factor.py 因 P5 standalone 不得
  import 另外两个。② §5.2 补市值清洗的第二道门: 原固定量级门只抓到端点错误 2 条 (XRX!ZA 2019-08-02/05),
  经全库 despike 扫描发现**中间瞬态错误 63 条 / 33 个标的**为原先漏网, 已在 matrix 层补 `despike_shares`;
  同时核实 `XRX!ZA` 是 NYSE 普通股 (旧 Xerox Corp., 1961 上市 / 2019 重组终止), **应留在 universe**,
  问题只在那 2 天的股本值。③ 勘定市值上限门不可设 (4e12 以上 641 个 stock-day 里五大科技股全真)。
  模型 / 目标函数 / 特征几何 / universe / 训练年链均不变。
- `0.1.0` (2026-09-07): 立项。以 [[us_abcm_research]] r3 weekly 为受控对照基座, 三处差异:
  ① 单标量打分头取代 16α/16risk + ASTGNN; ② 目标函数改 `(1−RankIC) + λ·MSE(raw)`;
  ③ 追加第 7 通道规模 (log 市值截面 z-score)。早停口径由用户裁定为**与训练损失同一函数** (对称),
  不沿用 abcm 的非对称模式。新建 matrix `gild_us_eq_stock_1d_market_cap` (chain 轴, 与价格轴逐项一致)。
  已知并接受的风险: 市值 fillna=0 在训练期半覆盖下的伪信号可能 (SPEC.9 R2, 用户裁定, 强制监控)。
