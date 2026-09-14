# SPEC — us_cmm_research

> **SPEC 版本**: `0.3.0` (2026-09-12) — **r3: 接入会计特征 (用户 2026-09-12 两次裁定: "r3 会计特征: 训练起点后移到 2010" + 数据源 "gild 核心集 + 衍生表")**: 新增主线因子 `US_CMM_MA` (市场 26 + 会计 50 个特征, §3.2b), `US_CMM_MKT` / `US_SM_12_2` 作同期对照 (三者在 r3 同一日程下重训/重算); 训练日程平移: 首窗 2010-01 ~ 2019-11 (标签截止 2019-12), 每 2 年扩窗, 批次 2019-12 / 2021-12 / 2023-12 / 2025-12, 样本外 2019-12-31 ~ 2026-08-31 (§3.4); 会计数据 = gild FactSet 竖表核心科目 (2010 起有值的 bs 5 项 / is 3 项) + 衍生表 7 项 (无公告日, 借同期报表公告日, **[数据妥协: 重述风险]**), 经两层 matrix (`matrix/gild/us_eq_stock_fininfo.py`: PIT 真值层 + 月末 as-of 消费层, 首次公告值, TTM = 4 连续单季) 消费 (§5.1 / §5.5); 标签读法 / 网络 / 损失 / universe / 回测口径与 0.2.0 相同。上一版 `0.2.0` (2026-09-12) — **r2: 训练标签的"截面标准化" (📖 fn4) 读法由 z-score 改为 rank-normal (§4.4 M1 选 (b), 用户 2026-09-12 裁定)**, 其余公式 / 参数 / 日程 / universe / 回测口径全部冻结; 依据 = r1 align(full) 结论 (`rounds/r1/ALIGN_REPORT.md`): 字面 z-score 读法下权重函数退化为等权、CMM 不包容 SM (A3/A4/A6 ❌), 而 r1 登记的 A8 消融 M1b (rank-normal) 使样本外月 RankIC 4.8% → 6.3%、市值加权十分组多空 10.3% → 20.6%、CMM 对 SM 的 α 由 −0.05% 转为 +0.76%/月 (t 1.69)。**披露**: 两种读法均为原文措辞所允许, 但本次选择依据含样本外消融结果, 故 r1 主线 (z-score) 结果不删改、在 r2 报告中并列。checkpoint 落 `rounds/r2/checkpoints/`, 训练 pack 复用 r1 (内容摘要一致, 标签变换在装载时施加)。上一版 `0.1.1` (2026-09-11) — **align spec-only 勘误**: Table 15 Market CMM 锚点 11.9%/MDD −53.2% → **13.7% / MDD −62.6%** (Acc. CMM 18.3%), Table 10 α 跨列拼接订正 (CMM 对 SM 单变量 α 1.4%/月 t 7.53), 季节性特征 seas_1_1an 月份错位订正 (窗口 273 → 274), Market CMM 定义句归属订正, 补 M11 标签/执行错位消融。上一版 `0.1.0` (2026-09-11) — 立项。复现 Beckmeyer & Wiedemann (2025, JBF) 的 **特征管理动量 (Characteristic-Managed Momentum, CMM)**, r1 采用论文 Table 15 的 **Market CMM 变体** (只用市场类特征); 会计特征留 r2 (用户 2026-09-11 裁定)。
>
> **用途**: 人与助理在动代码之前对齐逻辑的合约文件。
>
> **BaseFactor 注册字段 (必填)**:
> - **factor_code**: `US_CMM_MKT`
> - **factor_name**: `特征管理动量(美股·市场特征版)`
> - **author**: `panyue`
> - **version**: `0.3.0`
> - **category**: `momentum`
> - **market**: `US_STOCK`
> - **frequency**: `M`
> - **description**: `公司市场特征经三隐层FFN得标量ẑ, 对过去[22,252]日231个日对数收益做softmax加权得到的动量信号`
>
> **SPEC 独有字段**:
> - **来源类型**: `research_replication`
> - **来源报告**: `All Days Are Not Created Equal: Understanding Momentum by Learning to Weight Past Returns (Beckmeyer & Wiedemann, Journal of Banking and Finance 181, 2025)`
> - **文献ID**: manual_20260911_129136
> - **因子族**: `—` (本仓库首个 CMM 类因子; 兄弟项目 [[us_abcm_research]] / [[us_rnn_research]] 只共享数据底座与 universe, 不共享方法)
> - **风格预分类**: `momentum / machine_learning / us_equity / softmax_weighting`
> - **架构路径**: `single_stage`
> - **架构依据**: `计算拓扑 = gild 日行情/市值 matrix → (calc 内) 26 个市场类特征 + 231 个形成期日收益 → FFN 标量 ẑ → softmax 权重 → 加权平均收益 = 终端因子。26 个特征只是模型输入的中间数组, 不独立评估、不独立复用、不构成独立研究终点, 不满足 matrix_derived 三条件; 模型训练按 construct skill §4.8 以 feature_r1.py / train_r1.py / factor_r1.py 三文件作 sidecar, factor.py 只做 inference_only。`

---

## 1 来源

- **报告标题**: All Days Are Not Created Equal: Understanding Momentum by Learning to Weight Past Returns
- **中文名**: 并非每一天都同等重要: 用学习到的过去收益权重理解动量 (特征管理动量 CMM)
- **文献ID**: manual_20260911_129136
- **作者/机构**: Heiner Beckmeyer, Timo Wiedemann — University of Münster; Journal of Banking and Finance 181 (2025) 107565 (open access, CC BY)
- **地址**: `.data/literature/docs/manual/20251007_JournalOfBankingAndFinance_金融工程_Beckmeyer-Wiedemann_All Days Are Not Created Equal - Understanding Momentum by Learning to Weight Past Returns.pdf` · https://doi.org/10.1016/j.jbankfin.2025.107565 · SSRN 5702162
- **代码/数据可得性**: 论文声明 "The authors do not have permission to share data" (📖 p13 Data availability); 作者主页 (heinerbeckmeyer.com/research) 代码栏 2025-10 为 "Coming soon", 2026-09-11 三次抓取失败 (连接被关), 未取得代码。**所有未披露的实现细节按 §4.4 消融表处理**。
- **复现起止时间**: 2000-01-01 ~ 2026-08-31 (训练自 2000 年起; 样本外 2009-12-31 信号 / 2010-01 首次调仓 ~ 2026-08-31; 论文为 1973–2022, 样本外 1983–2022)
- **复现起始**: 2019-12-31 (0.3.0 / r3: score / 样本外起点, 与 SPEC.7.1 `start` 一致; construct 冒烟窗口从此日起。r1/r2 为 2009-12-31)
- **复现截止**: 2026-08-31 (与 SPEC.7.1 `end` 一致)
- **依赖报告**:
  | doc_id | 标题 | 依赖内容 | 影响章节 | 已读状态 |
  |---|---|---|---|---|
  | — (未入池, 用户 2026-09-11 裁定改为互联网核读) | Gu, Kelly & Xiu (2020, RFS) "Empirical Asset Pricing via Machine Learning" | FFN 架构 NN3 = 三隐层 32/16/8 (几何金字塔), 全连接; 特征逐月截面排名映射到 [−1,1]; 缺失特征填当月截面中位数; 正则化 = L1 + 学习率收缩 (Adam) + 早停 (验证集误差回升即停) + 批归一化 + 多 seed 集成取平均; 训练/验证/测试滚动扩窗 | SPEC.3 / SPEC.4 / SPEC.9 | **主文已读 (在线, RFS 版 PDF, 2026-09-11)**; 互联网附录 (batch size / epochs / patience / λ1 / seed 数) 未取到 → 相应值标 `[借鉴值·待核]` |
  | — (未入池) | Jensen, Kelly & Pedersen (2023, JF) "Is There a Replication Crisis in Finance?" + Global Factor Data 文档 (jkpfactors.com Documentation.pdf) + GitHub `bkelly-lab/ReplicationCrisis/GlobalFactors/market_chars.sas` | 153 个特征中**市场类特征**的构造公式 / 窗口 / 最小观测数 (Table 7–8, §8): rvol/ivol/beta/skew/coskew/betadown/zero_trades/turnover/dolvol/ami/bidaskhl/rmax/prc_highprc/ret_x_y/seas/age/market_equity | SPEC.3 / SPEC.4 | **文档 §7–§8 已读 (在线, 2026-09-11)**; SAS 源码经摘要核对 (最小观测数 `&__min`) |
  | — | Jegadeesh & Titman (1993) | 标准动量 SM 的形成期 [t−12m, t−1m] 等权 (论文 Eq. 1 已完整给出) | SPEC.4 (对照因子) | 无需另读, 论文 Eq.(1) 自足 |
  | — | Kingma & Ba (2014) Adam | 优化器 | SPEC.3 | 无直接参数影响 (PyTorch 默认实现) |
- **关键章节摘录**:
  - 第1页 (§0 摘要): "By flexibly weighting the information contained in past realized returns, we construct a momentum strategy that outperforms and subsumes the performance of traditional stock momentum... We find that the response to earnings announcements, market-wide jumps and large individual returns realized in the formation period are most informative."
  - 第3页 (§2 Eq. 1–4, 图1): 标准动量 SM 对 231 个交易日 (d ∈ [22, 252], 剔最近 21 日) 等权 w̄ = 1/231; CMM 为 E^CMM_t[r_{i,t+1m}] = Σ_{d=22}^{252} w_{i,t−d}·r_{i,t−d}, 约束 Σ w = 1, w ≥ 0; r 为**日对数收益**; "the sorting is the same regardless of whether we use the cumulative returns over the formation period, or the average return within the formation period"。
  - 第4页 (§2 Methodology, Eq. 5–9; 起于第3页末): 权重函数 w = φ(r_{i,t−252:t−22}, z_{i,t}); z 为 C=153 个 JKP 特征; ẑ = FFN(z) 为标量 (三隐层, 沿用 Gu et al. 2020 架构; 脚注 2: 激活函数用 **GELU**, ReLU 结果相近略弱); Score_{i,t−d} = ẑ_i · r_{i,t−d}; w_{i,t−d} = exp(Score_{i,t−d}) / Σ_{d=22}^{252} exp(Score_{i,t−d}); "a large absolute ẑ amplifies differences between returns... a ẑ of 0 collapses to equal weights; a positive (negative) ẑ indicates that the model overweights large positive (negative) returns"。
  - 第4页 (§2 估计与优化器): "The model is estimated by minimizing the squared distance between realized returns r_{i,t+1m} and expected returns shown in Eq. (2). We use the Adam optimizer"; 脚注 4: "we cross-sectionally normalize the target returns in each month"。
  - 第4页 (§3 Data, 训练日程): CRSP 日收益 + JKP 特征 1973–2022; "for the first iteration, we use data from 1973 through 1982 to estimate the model and validate its fit. The validation period comprises the last 30% of months during that period. We then use the fitted model in an out-of-sample test for all months in 1983 and 1984. Next, we expand the training and validation data set to encompass data from 1973–1984 to test... in 1985 through 1986. We iterate forward until all years are exhausted."
  - 第4页 (§2 组合构造, 表1): 月末按 E^CMM 用 **NYSE 断点**分十组, 组内**市值加权**, 高减低美元中性; 脚注 5: 全样本断点结论不变。Table 1: CMM 年化 18.5% / σ 12.6% / SR 1.465 / MDD −27.6%; SM 13.2% / 26.9% / 0.490 / −80.3%; 2003 后 CMM 11.9% / SR 0.934, SM 4.4% / 0.153。
  - 第5页 (表2, 稀疏性): "just two of the 231 days in the formation period, already receive a weight of 30%, 35 days already account for more than half of the weights on average" (第2页同义表述: "a 34-fold increase compared to standard momentum's equal weighting. Just 30 returns already receive more than half of the total weight"); 独立双重分组: SM 各五分组内 CMM 高减低 0.8%–1.7%/月且显著, CMM 各组内 SM 高减低不显著。
  - 第6页 (表3): 财报公告日权重 +115% (t 13.81), 市场跳跃日 (Baker et al.) +127%, FOMC +15%, GDP/CPI 不显著, 形成期前 5 个月与后 6 个月同等重要, |r| > Q95 的日子 +542%。
  - 第7页 (图3, 表4): 63%–87% 的公司权重与 |r| 正相关 (反应不足解释), 过度反应 <10%; 反应不足桶内 CMM 高减低 1.19%/月。
  - 第10页 (表7, 表8): 美股 2003-02~2022-12: CMM 14.5% / σ 14.0% / SR 1.032 / MDD −36.9% vs SM 4.3% / 28.9% / 0.150 / −80.3%。**注意口径**: 表7 (含 US 列) 用 Jensen et al. (2023) 全球数据集与附录 C 的估计流程 (📖 p14 表13 注: 用 2003 年初以前的全部可用数据估计首个模型, 此后每两年扩窗重估; 过滤 common=1 / primary_sec=1 / exch_main=1), 与表1 主结果 (CRSP, 1973 起 10 年首窗) 不同, 故表7 US 14.5% ≠ 表1 Post-2003 11.9%。买卖价差 ≤1% 池 (表8): 毛 16.4% / SR 1.22, 扣半价差后净 13.2% / SR 0.98。
  - 第11页 (§5 Fixing ẑ, 图5 在第12页): 固定 ẑ 的指数加权动量: ẑ=0 即 SM; 小负 ẑ 略优于 SM; 固定 ẑ 各变体均远逊于 CMM。
  - 第15页 (表15 Model variations, 正文见第12页; 数值已按 PDF 文本层核对, 0.1.1 勘误): **CMM 18.5% / σ 12.6% / SR 1.465 / MDD −27.6%; SM 13.2% / 26.9% / 0.490 / −80.3%; Acc. CMM 18.3% / 18.9% / 0.965 / −46.1%; Market CMM 13.7% (t 4.25) / σ 16.2% / SR 0.844 / MDD −62.6% / 偏度 −0.532 / CE 6.4%; Hybrid CMM 11.7% / 16.6% / 0.704 / −66.7%; Ret. CMM (只用过去日收益) 6.3% / 16.6% / 0.383 / −48.1%** — "a model relying solely on past daily returns fails to deliver a performance exceeding standard momentum. Incorporating firm characteristics is essential... both market and accounting information are required to uncover CMM's performance but crucially that accounting information on its own is more informative"。论文只用 "limited to accounting / market / hybrid characteristics" 标签区分三个变体, Hybrid 定义为 "constructed from both accounting and market information (such as the book-to-market ratio)"; **未列明 Market CMM 具体用了哪些特征**。
  - 第12页 (表10, 0.1.1 勘误): 生成回归 (1) CMM 对 SM: α = 1.4%/月 (t 7.53), SM 系数 0.191 (t 2.99), R² 0.055; (2) CMM 对 GKX: α 0.7% (t 4.97); (3) CMM 对 SM+GKX: α 0.7% (t 5.07), SM 系数降至 0.085 (t 1.41) 不显著; (5) SM 对 CMM: 截距 0.1% (t 0.21) 不显著, CMM 系数 0.288 (t 2.41) — CMM 包容 SM, 反之不成立。
  - 第15页 (表14): CMM 对 FF5+Mom 的 α = 1.3%/月 (t 6.87), R² 0.17。
- **暂停推进**: 否
- **暂停原因**: —
- **是否废弃**: 否
- **废弃原因**: —

## 2 经济逻辑

- **市场低效来源**: 投资者对形成期内**特定日子**释放的信息 (财报、市场级跳跃、个股大幅波动) **反应不足** (📖 p2, §4.1, Table 3–4)。标准动量把 231 个交易日视为同等信息量, 混入了大量噪声日; CMM 学习到的权重集中在少数高信息日 (1% 的日子占 30% 权重, 15% 占 50%, 📖 Fig. 2), 并由公司特征 (规模、流动性、波动、历史动量等) 决定"该股票需要多陡的加权", 从而在截面上更准确地区分真趋势与噪声。论文实证: 权重与 |r| 正相关的公司占 63%–87% (反应不足), 过度反应 <10% (📖 Fig. 3)。
- **为何持续**: ① 信息在价格中的扩散是渐进的 (Hong & Stein 1999 型), 对大幅收益日的反应不足是行为性偏差, 不因被记录而消失 (论文 2003 后仍 SR 0.93 vs SM 0.15, 📖 p5 / Table 1); ② CMM 通过识别"会反弹的动量输家"回避了动量崩溃 (📖 Table 2 的 SM-LOW 组内 CMM H−L 1.7%/月; Table 1 / Fig. 4 MDD −27.6% vs −80.3%; §4.2 "Momentum crashes"); 另一独立检验表明时变风险补偿 (IPCA, 📖 Table 5) 也解释不了 CMM 的预测力; ③ 权重函数依赖公司特征的截面异质性, 单一固定加权 (Fig. 5) 复制不出, 套利者需要同样的模型。
- **失效条件**: ① 若某市场投资者对信息的反应转为**过度**, 权重-|r| 相关性会转负, 策略仅在反应不足子样本有效 (📖 Table 4: 过度反应桶 HL −0.10%/月不显著); ② 信息事件日的"可见性"提高 (更多算法交易) 会压缩 Table 3 的溢价; ③ 交易成本: 论文毛 16.4% → 净 13.2% (📖 Table 8), 在低流动性标的上成本可能吞噬 alpha —— 本平台美股同族项目实测 alpha 集中在不可做空的低价微盘 ([历史经验] us_deep_alpha_smallcap_confined), 大盘域方向反转, 必须做域检验 (§8 A9); ④ 本 r1 只用市场特征, 论文 Table 15 显示会计信息贡献更大 (Acc. CMM > Market CMM), 缺会计特征会压低上限。

## 3 参数词汇表

> 标注: 📖 = 原文明确给出 (页码); [借鉴值·待核] = 取自依赖报告 GKX 主文/JKP 文档已核部分或 GKX 附录记忆值 (附录未取到); [假设] = 原文与依赖报告均未指定; [用户裁定] = 2026-09-11 用户决策。

### 3.1 形成期与信号 (CMM 核心)

| 参数 | 含义 | 单位 | 当前值 | 约束 | 来源 |
|---|---|---:|---:|---|---|
| `D_MIN` | 形成期最近端 (剔除最近一个月) | 交易日 | `22` | 固定 | 📖 p3 Eq.(1)–(3) |
| `D_MAX` | 形成期最远端 | 交易日 | `252` | 固定 | 📖 p3 Eq.(1)–(3) |
| `N_FORMATION` | 形成期日收益个数 = D_MAX − D_MIN + 1 | 个 | `231` | 固定 | 📖 p3 |
| `RETURN_TYPE` | 形成期收益类型 | — | `日对数收益 ln(P^adj_d / P^adj_{d−1})`, P^adj = 名义 close × adj_factor | 全收益复权 (含分红) | 📖 p3 "daily log return"; 复权口径 [平台] gild adj_factor 为全收益 (§5) |
| `MIN_VALID_FRACTION` | 形成期有效日收益占比下限 | — | `0.90` (208/231 天) | 低于则该 (T, i) 不出信号 (NaN) | [用户裁定 2026-09-11] 论文 CRSP 缺失极少无此参数; 本地源存在整日缺口 (§5.5), 90% 为 [假设] 阈值 |
| `MISSING_DAY_RULE` | 形成期缺失日处理 | — | `有效日内归一`: softmax 分母只对有效日求和, 缺失日不参与权重与加权和 | — | [用户裁定 2026-09-11]; 论文 (CRSP) 无此情形, 规则本身为 [假设] |
| `SOFTMAX_FORM` | 权重函数 | — | `w_{i,d} = exp(ẑ_i·r_{i,d}) / Σ_{d'∈valid} exp(ẑ_i·r_{i,d'})` | Σw=1, w≥0 | 📖 p4 Eq.(8)–(9) |
| `SIGNAL_FORM` | 因子值 | — | `CMM_i = Σ_{d∈valid} w_{i,d}·r_{i,d}` (加权平均日对数收益, 量级 ~1e-3) | 高值 = 多头 | 📖 p3 Eq.(2) |
| `SM_FORM` | 对照因子 (标准动量) | — | `SM_i = mean_{d∈valid} r_{i,d}` (= ẑ≡0 的 CMM) | 同上 | 📖 p3 Eq.(1), p4 "ẑ of 0 collapses to equal weights" |

### 3.2 特征集 (Market CMM, C = 26)

> 论文特征 = JKP 153 个 (📖 p4); r1 对标 Table 15 的 **Market CMM** 变体。论文对三个变体只给标签 "limited to accounting (Acc. CMM), market (Market CMM) or hybrid (Hybrid CMM) characteristics", 并把 Hybrid 定义为 "constructed from both accounting and market information" (📖 p12) —— 由此**推断** Market CMM = 仅由市场信息构造的特征; **论文未列明 Market CMM 的具体特征清单**, 下表 26 个为 SPEC 依据 JKP 文档 §7 "Market Based Characteristics" 自建 (0.1.1 订正原"📖 p12 引文"归属)。本地无美股会计 matrix (财报 raw 2010 起未建), 会计与混合特征留 r2 (用户裁定)。JKP 文档中的 5 年窗口特征 (ret_60_12 / seas_2_5an / betabab_1260d / corr_1260d / beta_60m) 因 factor.py 价格窗口 273 日无法覆盖, **不纳入**; beta_60m 以日频 252 日 CAPM beta 替代 (标注 [替代])。所有特征只用 ≤ T 的数据 (§4.3)。

| # | 特征 | JKP 名 | 定义 (m 日窗内, 以 T 为末日) | 数据 | 来源 |
|---|---|---|---|---|---|
| 1 | 市值 | `market_equity` | `ln(market_cap_T)` (名义, 美元) | `gild_us_eq_stock_1d_market_cap` | 📖 JKP Table 8 "ME"; ln 为 [假设] 单调变换, 排名后无影响 |
| 2 | 价格 | `prc` | `ln(close_T)` 名义价 | `gild_us_eq_stock_1d_close` | 📖 JKP Table 7 prc = \|PRC\| |
| 3 | 成交额 | `dolvol_126d` | `mean_{126d}(close_d × volume_d)` | close, volume | 📖 JKP Table 8 |
| 4 | 成交额波动 | `dolvol_var_126d` | `std_{126d}(dolvol_d) / mean_{126d}(dolvol_d)` | 同上 | 📖 JKP Table 8 |
| 5 | 换手率 | `turnover_126d` | `mean_{126d}(volume_d / shares_d)`, `shares_d = market_cap_d / close_d` | + market_cap | 📖 JKP Table 8; 股本由市值/名义价反推 [平台] (gild 市值 = close×shareost 恒等, §5) |
| 6 | 换手波动 | `turnover_var_126d` | `std_{126d}(turnover_d) / mean_{126d}(turnover_d)` | 同上 | 📖 JKP Table 8 |
| 7 | 零成交天数 | `zero_trades_252d` | `#{d ∈ 252d: volume_d = 0} + 1/(turnover_252d × 10^6)` (Liu 2006 换手率破并列) | volume, market_cap | 📖 JKP Table 8 (Liu 2006 tie-break); 破并列常数 [假设] |
| 8 | Amihud 非流动性 | `ami_126d` | `mean_{126d}(\|r_d\| / dolvol_d) × 10^6` (dolvol_d=0 的日剔除) | 同上 | 📖 JKP Table 8 |
| 9 | 高低价买卖价差 | `bidaskhl_21d` | Corwin & Schultz (2012) 高低价估计, 21 日均值, 负值截 0 | `gild_us_eq_stock_1d_{high,low}` | 📖 JKP Table 8 (CS 2012 代码) |
| 10 | 21 日波动 | `rvol_21d` | `std_{21d}(r_d)` | close×adj | 📖 JKP Table 8 (JKP 用超额收益, 本地无日无风险利率 [假设] 用原始对数收益, 对波动/beta 影响可忽略) |
| 11 | 252 日波动 | `rvol_252d` | `std_{252d}(r_d)` | 同上 | 📖 JKP Table 8 |
| 12 | CAPM 特质波动 | `ivol_capm_252d` | 252 日 `r_d = α + β·m_d + ε_d` 的 `sqrt(rmse² · edf/(edf+1))` | + 市场代理 m_d | 📖 JKP §8 / market_chars.sas |
| 13 | CAPM beta | `beta_252d` | 上式的 β | 同上 | [替代] JKP 用 60 月月频 beta_60m (📖 Table 8), 窗口不够 → 252 日日频 beta |
| 14 | 下行 beta | `betadown_252d` | 只用 `m_d < 0` 的日子回归的 β | 同上 | 📖 JKP §8 Downside Beta |
| 15 | 收益偏度 | `rskew_21d` | `skew_{21d}(r_d)` | close×adj | 📖 JKP Table 8 |
| 16 | 协偏度 | `coskew_21d` | `mean(ε_d·m̃_d²) / (sqrt(mean(ε_d²))·mean(m̃_d²))`, m̃ = m − mean(m), ε 为 21 日 CAPM 残差 | 同上 | 📖 JKP Table 8 fn11 / market_chars.sas |
| 17 | 最大日收益 | `rmax1_21d` | `max_{21d}(r_d)` | 同上 | 📖 JKP Table 8 |
| 18 | 最大收益/波动 | `rmax5_rvol_21d` | `mean(top5_{21d}(r_d)) / rvol_252d` | 同上 | 📖 JKP Table 8 |
| 19 | 短期反转 | `ret_1_0` | `P^adj_T / P^adj_{T−21} − 1` | 同上 | 📖 JKP Table 8 (月频 RI 比值, 本地以 21 交易日 ≈ 1 月 [假设]) |
| 20 | 1–3 月动量 | `ret_3_1` | `P^adj_{T−21} / P^adj_{T−63} − 1` | 同上 | 📖 JKP Table 8 |
| 21 | 1–6 月动量 | `ret_6_1` | `P^adj_{T−21} / P^adj_{T−126} − 1` | 同上 | 📖 JKP Table 8 |
| 22 | 1–12 月动量 | `ret_12_1` | `P^adj_{T−21} / P^adj_{T−252} − 1` | 同上 | 📖 JKP Table 8 |
| 23 | 7–12 月动量 | `ret_12_7` | `P^adj_{T−147} / P^adj_{T−252} − 1` | 同上 | 📖 JKP Table 8 |
| 24 | 年度季节性 | `seas_1_1an` | `P^adj_{T−252} / P^adj_{T−273} − 1` (12 个月前那个月, 即月 t−12 自身的收益; 月 t−12 的末日 ≈ T−252, 其前一月末 ≈ T−273) | 同上 | 📖 JKP Table 8 "Return in month t−12"; 21 交易日 ≈ 1 月 [假设]; 0.1.1 勘误 (原写成月 t−11 的收益) |
| 25 | 52 周高点比 | `prc_highprc_252d` | `P^adj_T / max_{252d}(P^adj_d)` | 同上 | 📖 JKP Table 8 |
| 26 | 上市年龄 | `age` | `min(自首个活跃日起的月数, 60)` (is_active 窗 1260 日内首个 1 的位置) | `gild_us_eq_stock_1d_is_active` | 📖 JKP Table 6 "Age of the firm in months"; 60 月封顶 [替代] (静态 ipo 表不可在 calc 内 PIT 读取) |

### 3.2b 会计特征 (r3 / 0.3.0, `US_CMM_MA` 追加 C_acc = 50; `US_CMM_MKT` 不用)

> 论文 CMM 用全部 153 个 JKP 特征, 其中会计类约 100 个; 本地 gild FactSet 竖表 **2017 年以前只回填核心科目**, 故只建 2010 起有值的科目能构造的 JKP 会计特征 (用户 2026-09-12 裁定 "gild 核心集 + 衍生表")。缺失的族: 现金流量表明细 (资本开支 / 派息 / 回购 / 发债 → 投资、派息、发行类特征), 营业费用明细 (SG&A / R&D / 折旧 → 经营杠杆、研发类), 现金 (→ 现金比率), 优先股 / 递延税 (→ 详细账面权益调整)。
>
> **记号** (全部为月末 T 的 as-of 值, 首次公告口径, 来源 §5.1 月末消费层 matrix): 存量 `AT` 总资产 / `BE` 普通股权益 (账面权益) / `TE` 总权益 / `REC` 应收 / `INV` 存货 / `LT` 总负债 / `CR` 流动比率 / `QR` 速动比率 / `DBT = total_debt_pct_assets / 100 × AT` (总债务, 由供应商比率还原, [替代]); 流量 TTM `SALE` / `NI` (合并净利润) / `NIX` (含终止经营) / `COGS` / `OCF` / `NIC` (归属普通股); 最新单季 `SALEq` / `NIq`; `GP = SALE − COGS`; `ME` = T 日总市值 (§3.2 #1 同源); `X_{−k}` = 同一月末面板在 T − k 个月 (月末 ≤ T − k 月) 的 as-of 值; `avg(X) = (X + X_{−12}) / 2`; 增长率只在分母 > 0 时计算 (📖 JKP Table 6 fn5), 其余比率分母 ≤ 0 → NaN; `CHG_TO_EXP(X) = X / mean(X_{−12}, X_{−24}) − 1` (📖 JKP Table 4 helper); `SUR(Xq) = (Xq − Xq_{−12} − μ) / σ`, μ / σ 取前 8 个季度同比变化 `d_k = Xq_{−3k} − Xq_{−3k−12}` (k = 1..8, 至少 6 个有效) (📖 JKP Table 6 "SUR", HXZ)。**过期规则**: 对应报表的 `*_age_days` > 400 天 → 该报表派生的特征 NaN; 特征 NaN 经 §3.2 排名映射后为 0 (截面中位), 与市场特征同规则 (📖 GKX 缺失→中位)。

| # | 特征 | JKP 名 | 定义 | 输入 | 来源 |
|---|---|---|---|---|---|
| 27 | 总资产规模 | `assets` | `ln(AT)` | bs | 📖 JKP Table 6 (Accounting Based Size) |
| 28 | 营收规模 | `sales` | `ln(SALE)` (SALE > 0) | is TTM | 📖 同上 |
| 29 | 账面权益规模 | `book_equity` | `ln(BE)` (BE > 0) | bs | 📖 同上 |
| 30 | 净利润规模 | `net_income` | `NI` (水平值, 可负) | is TTM | 📖 同上 |
| 31 | 账面市值比 | `be_me` | `BE / ME` | bs + 市值 | 📖 JKP Table 6 (Balance Sheet Fundamental to ME) |
| 32 | 资产市值比 | `at_me` | `AT / ME` | bs + 市值 | 📖 同上 |
| 33 | 营收市值比 | `sale_me` | `SALE / ME` | is TTM + 市值 | 📖 JKP Table 6 (Income Fundamentals to ME) |
| 34 | 盈利市值比 | `ni_me` | `NI / ME` | is TTM + 市值 | 📖 同上 |
| 35 | 经营现金流市值比 | `ocf_me` | `OCF / ME` | derived TTM + 市值 | 📖 同上 (OCF 借公告日 [数据妥协]) |
| 36 | 含非经常盈利市值比 | `nix_me` | `NIX / ME` | is TTM + 市值 | 📖 同上 |
| 37 | 债务市值比 | `debt_me` | `DBT / ME` | derived + bs + 市值 | 📖 JKP Table 6 (New Variables from HXZ); DBT 由比率还原 [替代] |
| 38 | ROE | `ni_be` | `NI / BE` | is TTM + bs | 📖 JKP Table 6 (Profitability) |
| 39 | ROA | `ni_at` | `NI / AT` | is TTM + bs | 📖 同上 |
| 40 | 毛利/资产 | `gp_at` | `GP / AT` | is + derived TTM + bs | 📖 同上 (Novy-Marx) |
| 41 | 经营现金流/资产 | `ocf_at` | `OCF / AT` | derived TTM + bs | 📖 同上 |
| 42 | 营收/权益 | `sale_be` | `SALE / BE` | is TTM + bs | 📖 JKP Table 6 (Miscellaneous) |
| 43 | 账面杠杆 | `at_be` | `AT / BE` | bs | 📖 JKP Table 6 (Book Leverage) |
| 44 | 毛利/滞后资产 | `gp_atl1` | `GP / AT_{−12}` | 同 #40 | 📖 JKP Table 6 |
| 45 | 经营现金流/资产 1 年变化 | `ocf_at_chg1` | `ocf_at − ocf_at_{−12}` | 同 #41 | 📖 JKP Table 6 |
| 46 | 资产增长 1 年 | `at_gr1` | `AT / AT_{−12} − 1` | bs | 📖 JKP Table 6 (Growth − Percentage) |
| 47 | 营收增长 1 年 | `sale_gr1` | `SALE / SALE_{−12} − 1` | is TTM | 📖 同上 |
| 48 | 账面权益增长 1 年 | `be_gr1` | `BE / BE_{−12} − 1` | bs | 📖 同上 |
| 49 | 总负债增长 1 年 | `lt_gr1` | `LT / LT_{−12} − 1` | derived | 📖 同上 (LT 借公告日 [数据妥协]) |
| 50 | 存货增长 1 年 | `inv_gr1` | `INV / INV_{−12} − 1` | bs | 📖 JKP Table 6 (New Variables from HXZ) |
| 51 | 资产增长 3 年 | `at_gr3` | `AT / AT_{−36} − 1` | bs | 📖 JKP Table 6 |
| 52 | 营收增长 3 年 | `sale_gr3` | `SALE / SALE_{−36} − 1` | is TTM | 📖 同上 |
| 53 | 存货变化/资产 | `inv_gr1a` | `(INV − INV_{−12}) / AT` | bs | 📖 JKP Table 6 (Growth − Changed Scaled by Total Assets) |
| 54 | 应收变化/资产 | `rec_gr1a` | `(REC − REC_{−12}) / AT` | bs | 📖 同上 |
| 55 | 账面权益变化/资产 | `be_gr1a` | `(BE − BE_{−12}) / AT` | bs | 📖 同上 |
| 56 | 毛利变化/资产 | `gp_gr1a` | `(GP − GP_{−12}) / AT` | is + derived TTM + bs | 📖 同上 |
| 57 | 经营现金流变化/资产 | `ocf_gr1a` | `(OCF − OCF_{−12}) / AT` | derived TTM + bs | 📖 同上 |
| 58 | 净利润变化/资产 | `ni_gr1a` | `(NI − NI_{−12}) / AT` | is TTM + bs | 📖 同上 |
| 59 | 经营应计/资产 | `oaccruals_at` | `(NI − OCF) / AT` (Sloan 型) | is + derived TTM + bs | 📖 JKP Table 6 (Accruals); 缺流动资产明细, 用 NI − OCF 直算 [替代] |
| 60 | 资产周转 | `at_turnover` | `SALE / avg(AT)` | is TTM + bs | 📖 JKP Table 6 (Activity/Efficiency) |
| 61 | 存货周转 | `inv_turnover` | `COGS / avg(INV)` | derived TTM + bs | 📖 同上 |
| 62 | 应收周转 | `rec_turnover` | `SALE / avg(REC)` | is TTM + bs | 📖 同上 |
| 63 | 流动比率 | `ca_cl` | `CR` (供应商值) | derived | 📖 JKP Table 6 (Liquidity); 供应商比率 [替代] |
| 64 | 速动比率 | `caliq_cl` | `QR` (供应商值) | derived | 📖 同上 [替代] |
| 65 | 债务/资产 | `debt_at` | `DBT / AT` (= 供应商 % / 100) | derived | 📖 JKP Table 6 (Solvency) [替代] |
| 66 | 债务/权益 | `debt_be` | `DBT / BE` | derived + bs | 📖 同上 [替代] |
| 67 | 单季 ROE | `niq_be` | `NIq / BE_{−3}` | is q + bs | 📖 JKP Table 6 (New Variables from HXZ) |
| 68 | 单季 ROA | `niq_at` | `NIq / AT_{−3}` | is q + bs | 📖 同上 |
| 69 | 单季 ROE 1 年变化 | `niq_be_chg1` | `niq_be − niq_be_{−12}` | 同 #67 | 📖 同上 |
| 70 | 单季营收同比 | `saleq_gr1` | `SALEq / SALEq_{−12} − 1` | is q | 📖 同上 |
| 71 | 盈利惊喜 | `niq_su` | `SUR(NIq)` | is q | 📖 同上 (SUE) |
| 72 | 营收惊喜 | `saleq_su` | `SUR(SALEq)` | is q | 📖 同上 |
| 73 | 连续盈利增长季数 | `ni_inc8q` | 从 k=0 起连续满足 `NIq_{−3k} > NIq_{−3k−12}` 的 k 个数, 上限 8 | is q | 📖 同上 |
| 74 | 营收变化 − 存货变化 | `dsale_dinv` | `CHG_TO_EXP(SALE) − CHG_TO_EXP(INV)` | is TTM + bs | 📖 JKP Table 6 (Abarbanell-Bushee) |
| 75 | 营收变化 − 应收变化 | `dsale_drec` | `CHG_TO_EXP(SALE) − CHG_TO_EXP(REC)` | is TTM + bs | 📖 同上 |
| 76 | 毛利变化 − 营收变化 | `dgp_dsale` | `CHG_TO_EXP(GP) − CHG_TO_EXP(SALE)` | is + derived TTM | 📖 同上 |

> 有效起点: 存量/TTM 特征自 2011 年起完整 (TTM 需 4 季), 12 月滞后类自 2012 年, 36 月滞后与惊喜类 (需 12 个季度点) 自 2014 年; 之前月份对应特征为 NaN → 0。首窗 2010-01 ~ 2019-11 内前 2–4 年这些特征信息量低, 属 [数据边界]。

| 参数 | 含义 | 当前值 | 来源 |
|---|---|---|---|
| `MARKET_PROXY` | CAPM 特征的市场收益 m_d | 当日 universe (§3.4) 内日对数收益的**等权均值** | [假设] JKP 用国家市场超额收益 (CRSP VW); 本地 2010 前无指数全收益 matrix, 等权域均值与兄弟项目 us_abcm r5 `domain_equal_weight` 一致 |
| `MIN_OBS_21 / 126 / 252` | 各窗口特征的最小有效观测数 | `15 / 60 / 120` | [借鉴值·待核] JKP SAS 以 `&__min` 控制, 具体数值未在文档给出, 三个值为 [假设]; 不足则该特征 NaN → 截面中位填充 |
| `CHAR_TRANSFORM` | 特征预处理 | 每个月末 T 在 universe 内**截面排名**后线性映射到 `[−1, 1]`; 缺失 → `0` (= 截面中位) | 📖 GKX fn29 (rank → [−1,1]) 与 fn30 (缺失填截面中位) |
| `CHAR_MISSING_MONITOR` | 缺失率监控 (SPEC.9 R4) | 逐月记录 26 个特征的缺失占比, 重点 `market_equity` / `turnover_*` / `zero_trades` (市值 2000–2009 覆盖 77–84%, 2010–2018 88–91%, 2019 起 ≥96%) | [假设] 监控口径; 动机见 [历史经验] us_rnn_research R2 (fillna 伪信号风险) |

### 3.3 模型与训练

| 参数 | 含义 | 当前值 | 约束 | 来源 |
|---|---|---|---|---|
| `FFN_LAYERS` | 隐层宽度 | `[32, 16, 8]` → 输出 1 (ẑ) | 全连接 | 📖 论文 p4 "three hidden layers" + GKX p2244 NN3 = 32/16/8 (几何金字塔) |
| `ACTIVATION` | 激活函数 | `GELU` | 隐层统一 | 📖 论文 fn2 (ReLU 略弱) |
| `BATCH_NORM` | 批归一化 | 每个隐层 Linear 后接 BatchNorm1d | — | 📖 GKX p2246 |
| `OUTPUT_ACT` | 输出层 | 线性, 无激活, 无偏置约束 | ẑ ∈ ℝ | 📖 论文 p4 "linear combination... without adding a nonlinear activation" |
| `LOSS` | 损失 | `MSE( y_i , CMM_i )`, y = 截面标准化的下月对数收益 (§3.4) | — | 📖 论文 p4 + fn4 |
| `OPTIMIZER` | 优化器 | `Adam` | — | 📖 论文 p4 |
| `LR` | 学习率 | `1e-3` | — | [借鉴值·待核] GKX 附录候选 {0.001, 0.01} 之低档 (取低档为 [假设]); 论文未给 |
| `BATCH_SIZE` | 小批量 | `4096` 个 (公司, 月) 样本, 打乱 | — | [假设] GKX 附录 10,000 为记忆值待核; 本地样本量 (~120–300 万) 取 4096 |
| `MAX_EPOCHS` | 最大轮数 | `100` | — | [借鉴值·待核] GKX 附录 (记忆值, 未核前按 [假设] 对待) |
| `EARLY_STOP` | 早停 | 验证集 MSE 连续 `PATIENCE=5` 轮不改善即停, 回滚最优轮 | — | 📖 GKX p2245 (机制) / patience 5 [借鉴值·待核] |
| `L1_PENALTY` | 权重 L1 | `0` (不用) | — | [假设] 论文未提; GKX 用 λ1 ∈ (1e-5, 1e-3) 调参; r1 靠早停+集成正则, 留 A8 消融 |
| `WEIGHT_DECAY` | L2 | `0` | — | [假设] |
| `N_SEEDS` | 集成 seed 数 | `5` (seed 990201–990205), 最终 CMM 信号 = 5 个模型信号的算术平均 | 全部 seed 必须成功, 缺一即 fail-closed | [假设] 论文未提集成; GKX 主文用多 seed 平均预测 (📖 p2246), 附录 10 个为记忆值; [历史经验] single-seed-lottery-risk |
| `INIT` | 参数初始化 | PyTorch 默认 (Kaiming uniform) | — | [假设] |
| `DTYPE / DEVICE` | 精度与设备 | float32; 本机 Apple MPS (24 GB) 或 CPU; 模型 ~2k 参数, 不上云 | — | [假设] 工程约定 (`runtime_env=local`) |
| `TARGET_NORM` | 标签截面标准化 (代码常量 `TARGET_NORM`, 训练器 `--label-transform` 默认值) | **`rank_normal`** (0.2.0 起): 每个信号月 T 内 `y = Φ⁻¹((rank_T(r) − 0.5) / N_T)`, rank 升序、平均秩处理并列, N_T = 该月有标签的池内标的数, 不 winsorize; 历史值 `zscore` (0.1.x / r1): `y = (r − mean_T)/std_T` | 逐月截面, 只用 ≤ label_cutoff 的月份 | 📖 fn4 "cross-sectionally normalize" 未指明形式, 两种读法均可; [用户裁定 2026-09-12] 选 rank-normal, 依据见 §4.4 M1 (含样本外消融证据的披露) |

### 3.4 样本、universe 与训练日程

| 参数 | 含义 | 当前值 | 约束 | 来源 |
|---|---|---|---|---|
| `SIGNAL_DATES` | 信号日 | 每个自然月的最后一个 gild 美股交易日 (`frequency=M`) | — | 📖 p4 "at the end of month t" |
| `LABEL` | 训练标签 | `r_{i,t+1m} = ln(P^adj_{T_{+1}} / P^adj_T)`, T_{+1} = 下一个月末交易日; 再按 §3.3 TARGET_NORM 截面标准化 | 只在训练用, 推理不读 | 📖 p3–4 (r_{i,t+1m} 为下月对数收益) |
| `UNIVERSE` | 截面池 (训练与推理同一定义, 逐月 PIT) | `is_active(T)=1 ∧ is_active(τ)=1 (τ = ≤ T−365 自然日的最后一个交易日) ∧ 形成期有效日 ≥ 208` | 静态 `is_modelable` 不消费 (在此口径下自动等价); 退市公告门**不施加** | [用户裁定 2026-09-11] 基于 us_abcm r7 宽域 (SPEC 0.9.0 ⑱) 去掉退市门; 论文主样本 = CRSP 日收益 (📖 p4), **未明示**股类/交易所筛选 (NYSE 断点隐含含 NYSE 股; 国际样本才写明 common=1 / primary_sec=1 / exch_main=1, 📖 Table 13 注), 主结果无价格/市值门 (仅 Table 6 回归剔微盘) |
| `MIN_LISTED_DAYS` | 上市年限门 | `365` 自然日 | — | [用户裁定 2026-09-11] (继承 us_abcm 0.9.0); 论文无此门, 数值相对论文为 [假设] |
| `MIN_CROSS_SECTION` | 单月最少有效标的 | `300` | 低于则该月不训练/不出信号并告警 | [假设] |
| `TRAIN_START` | 训练样本起点 (信号月) | **`2010-01`** (0.3.0 / r3; r1/r2 为 `2000-01`) | — | [用户裁定 2026-09-12] "训练起点后移到 2010": gild 美股财务数据自 2010 起 (§5.5); 论文自 1973 起 (📖 p4) |
| `FIRST_WINDOW` | 首个估计窗 (信号月) | **`2010-01 ~ 2019-11`** (标签截止 2019-12; r1/r2 为 2000-01 ~ 2009-11) | 10 年 | 📖 p4 (1973–1982 为 10 年) → 本地平移 |
| `VALIDATION_SHARE` | 验证集 | 当前估计窗内**最后 30% 的月份** (首窗约 36 个月); 训练 = 前 70% | 按月切, 不打散 | 📖 p4 |
| `REFIT_EVERY` | 重估频率 | 每 `2` 年, 估计窗**扩张** (起点固定 TRAIN_START) | — | 📖 p4 |
| `VINTAGES` | 模型批次 | **0.3.0 / r3**: 标签截止 `2019-12, 2021-12, 2023-12, 2025-12` 共 4 个 (每因子 × 5 seed = 20 个 checkpoint); 批次 k 服务信号日 `[其标签截止月末, 下一批次标签截止月末)`, 即 2019-12-31 ~ 2021-11-30 用批次 1, …, 2025-12-31 ~ 2026-08-31 用批次 4。(r1/r2: `2009-12 … 2025-12` 共 9 个) | 信号日 T 只允许使用 `label_cutoff ≤ T` 的最新批次 | 📖 p4 (test 1983–84 用 1973–82 模型) |
| `OOS_START` | 首个样本外信号日 | **`2019-12-31`** (首次调仓 2020-01-02; r1/r2 为 2009-12-31) | — | 派生自 📖 p4 日程 (首窗 10 年 + 2 年测试) 与 TRAIN_START; 样本外仅 2020-01 ~ 2026-08 (约 6.7 年, 统计力弱, 用户已知) |
| `OOS_END` | 末个信号日 | `2026-08-31` | gild 行情水位 2026-09-02 | [数据水位]; 论文样本止于 2022-12 (📖 p4) |

### 3.5 运维与 P14

| 参数 | 含义 | 当前值 | 来源 |
|---|---|---|---|
| `CODE_FILES` | 三文件划分 | `exploration/feature_r1.py` (matrix 装载 / 特征 / 标签 / pack) · `train_r1.py` (训练 / 早停 / resume / 推理) · `factor_r1.py` (FFN 结构 / 损失 / 纯函数算子 / 推理契约) · `factor.py` (BaseFactor 壳) | construct SKILL §4.8 ([假设] 工程约定, 与原文无关) |
| `RESUME` | ep 级中继 | 每 epoch 末原子写 `<ckpt>.resume.pt`, 正式 checkpoint 落盘后删除 | P14 ① ([假设] 工程约定) |
| `GPU_DISPATCH` | 全调度 | 样本张量常驻设备 (MPS/CUDA), CPU 路径仅 selftest | P14 ② ([假设] 工程约定; 本模型极小, 但接口保持) |
| `ROUND_DIR` | 轮次目录解析 (checkpoint 根 / 默认输出) | `AQH_FACTOR_ROUND_DIR` 显式覆盖 > `rounds/` 下编号最大的 `r{N}` > `rounds/r1` (`factor_r1.resolve_round_dir`); checkpoint 根 = `<ROUND_DIR>/checkpoints/us_cmm_mkt`; factor.py 加载时断言 checkpoint 的 `label_transform == TARGET_NORM` (r1 z-score 权重不能被 r2 误用) | [假设] 工程约定 (0.2.0 起; 0.1.x 固定 r1) |
| `PACK_REUSE` | 训练 pack | pack 内容 (特征 / 形成期收益 / 掩码 / z-score 标签 / 月份) 与标签读法无关, rank-normal 在训练装载 (`_GpuPack`) 时逐月由标签的秩重算; 查找顺序 = 当前轮次 cache → 更早轮次 cache (`factor_r1.resolve_pack_path`); checkpoint manifest 记录所用 pack 的 `pack_sha256`。**0.3.0 / r3**: pack 文件名 `pack_us_cmm_r3.pt` (x = 26 市场 + 50 会计特征, 训练月自 2010-01, 与 r1/r2 pack 不通用), `US_CMM_MKT` 变体训练时按 `char_list` 从同一 pack 切出 26 列 | [假设] 工程约定 (0.2.0 起; 0.3.0 扩维) |
| `VARIANTS` | 模型变体 | `mkt` (`US_CMM_MKT`, 26 特征) / `ma` (`US_CMM_MA`, 76 特征); checkpoint 根 `<ROUND_DIR>/checkpoints/us_cmm_<variant>`; manifest 记录 `variant` 与 `char_list`, factor.py 加载时断言 | [假设] 工程约定 (0.3.0 起) |
| `CKPT_MANIFEST` | checkpoint 元数据 | `vintage / label_cutoff / serving_start / serving_end / train_months / val_months / n_train_samples / universe_policy / char_list / code_sha256 / pack_sha256 / seed / best_epoch / val_mse` | [假设] 字段清单; 依据 [历史经验] ml_checkpoint_manifest_audit / ml_factor_dynamic_universe |

## 4 因子定义

### 4.1 数学公式

记 T 为信号日 (月末交易日), i 为 chain, d ∈ {22, …, 252} 为回看天数 (交易日), P^adj_{i,s} = close_{i,s} × adj_factor_{i,s} (全收益复权价, 只用其比值):

1. **形成期日对数收益**: `r_{i,T−d} = ln(P^adj_{i,T−d} / P^adj_{i,T−d−1})`; 有效集 `V_i = {d : r_{i,T−d} 有限}`, 要求 `|V_i| ≥ 208`, 否则 CMM_i = NaN。 (📖 p3; 阈值 [用户裁定])
2. **特征向量**: `z_{i,T} ∈ [−1,1]^26` = §3.2 的 26 个特征在 universe 内截面排名映射 (缺失填 0)。 (📖 GKX fn29–30)
3. **标量温度**: `ẑ_{i,T} = FFN(z_{i,T})`, FFN = Linear(26,32)→BN→GELU→Linear(32,16)→BN→GELU→Linear(16,8)→BN→GELU→Linear(8,1)。 (📖 p4 Eq.(6)–(7))
4. **权重**: `Score_{i,T−d} = ẑ_{i,T} · r_{i,T−d}`; `w_{i,T−d} = exp(Score_{i,T−d}) / Σ_{d'∈V_i} exp(Score_{i,T−d'})` (在 V_i 内 softmax, 数值上先减去最大值)。 (📖 p4 Eq.(8)–(9); 有效日内归一 [用户裁定])
5. **CMM 信号 (主因子 US_CMM_MKT)**: `CMM_{i,T} = Σ_{d∈V_i} w_{i,T−d} · r_{i,T−d}`; 5 个 seed 各算一次后取算术平均。 (📖 p3 Eq.(2); 集成 [假设])
6. **SM 信号 (对照因子 US_SM_12_2)**: `SM_{i,T} = (1/|V_i|) Σ_{d∈V_i} r_{i,T−d}`。 (📖 p3 Eq.(1))
7. **训练目标** (仅 train_r1.py): `min_θ Σ_{(i,T)∈train} ( y_{i,T} − CMM_{i,T}(θ) )²`, `y_{i,T} = ranknorm_T( ln(P^adj_{i,T+1m} / P^adj_{i,T}) ) = Φ⁻¹((rank_T − 0.5)/N_T)` (0.2.0 起, §3.3 TARGET_NORM; 0.1.x 为 `zscore_T(·)`)。 (📖 p4 + fn4)

> 量纲说明: CMM 是加权平均日对数收益 (~1e-3), y 是近似单位方差标签 (rank-normal 的截面方差 ≈ 1), 故 MSE ≈ const − 2·Σ y·CMM, 优化等价于最大化标签与信号的截面协方差; 信号不能自我缩放, 这是论文原设定 (输出尺度 κ 见 §8 A8 消融, r1 已证 κ=50 有害)。rank-normal 与 z-score 的差别只在标签对极端月收益的敏感度: z-score 下单只 +300% 的标的贡献 ≈ 数十倍于中位标的的梯度, rank-normal 下上限 ≈ Φ⁻¹(1 − 0.5/N) ≈ 3.5。

### 4.2 伪代码

```python
# factor.py — Factor.calc (inference_only; 逐 bar 调用, 仅月末 T)
# 常量 → matrix: MX_CLOSE=gild_us_eq_stock_1d_close, MX_ADJ=gild_us_eq_stock_1d_adj_factor,
#   MX_VOLUME=gild_us_eq_stock_1d_volume, MX_HIGH=gild_us_eq_stock_1d_high, MX_LOW=gild_us_eq_stock_1d_low,
#   MX_MARKET_CAP=gild_us_eq_stock_1d_market_cap, MX_IS_ACTIVE=gild_us_eq_stock_1d_is_active
def calc(self, data):
    close, adj, vol, high, low, mcap = (data[k] for k in (MX_CLOSE, MX_ADJ, MX_VOLUME, MX_HIGH, MX_LOW, MX_MARKET_CAP))  # 274 × N (T-273 .. T)
    active = data[MX_IS_ACTIVE]                                                          # 1260 × N (int)
    T = close.index[-1]
    # 1) universe (PIT): 当日活跃 ∧ 365 自然日前活跃 ∧ 形成期有效日 ≥ 208
    tau = active.index[active.index <= T - pd.Timedelta(days=365)][-1]
    padj = close * adj
    lr = np.log(padj).diff()                                                             # 日对数收益
    form = lr.iloc[-253:-22]                                                             # T-252 .. T-22 → 231 行
    valid = form.notna()
    pool = (active.loc[T] == 1) & (active.loc[tau] == 1) & (valid.sum() >= 208)
    # 2) 26 个市场特征 (只用 ≤ T 数据) → universe 内截面 rank → [-1, 1], 缺失填 0
    chars = build_market_characteristics(close, adj, vol, high, low, mcap, active, pool)  # factor_r1.py 纯函数
    z = rank_to_unit_interval(chars[pool])
    # 3) 批次选择: label_cutoff ≤ T 的最新 checkpoint 批次, 5 个 seed
    models = load_vintage_models(T)                                                      # 缺失 → 全 NaN + warning
    out = pd.Series(np.nan, index=close.columns)
    r = form.loc[:, pool].to_numpy().T                                                    # N_pool × 231
    mask = np.isfinite(r)
    sig = []
    for m in models:
        zhat = m(torch.tensor(z.to_numpy(), dtype=torch.float32)).squeeze(-1).numpy()   # N_pool
        score = zhat[:, None] * np.nan_to_num(r)
        score[~mask] = -np.inf                                                           # 缺失日不参与 softmax
        w = softmax(score, axis=1)                                                       # 行内先减 max
        sig.append(np.nansum(w * np.nan_to_num(r), axis=1))
    out.loc[pool.index[pool]] = np.mean(sig, axis=0)
    return out

# FactorSM.calc: 同 1) 后 out[pool] = form.loc[:, pool].mean(skipna=True)
```

```python
# train_r1.py — 扩窗训练 (每批次)
for cutoff in [2009-12, 2011-12, ..., 2025-12]:
    months = signal_months("2000-01", cutoff - 1 month)           # 标签月 ≤ cutoff
    train_m, val_m = months[: int(0.7 * len(months))], months[int(0.7 * len(months)):]   # 最后 30% 验证
    for seed in SEEDS:
        model = FFN(26); opt = Adam(model.parameters(), lr=1e-3)
        for epoch in range(100):                                    # resume-aware
            for batch in shuffle(samples(train_m), 4096): step(mse(y, cmm(model, z, r, mask)))
            val = mse over samples(val_m); early_stop(patience=5); save_resume()
        save_checkpoint(vintage=cutoff, seed=seed, manifest=...)
```

### 4.3 时间对齐

- **输入 matrix (与 SPEC.5.1 一一对应)**: 名义价 `gild_us_eq_stock_1d_close` · 复权因子 `gild_us_eq_stock_1d_adj_factor` · 成交量 `gild_us_eq_stock_1d_volume` · 最高/最低价 `gild_us_eq_stock_1d_high` / `gild_us_eq_stock_1d_low` · 市值 `gild_us_eq_stock_1d_market_cap` · 活跃掩码 `gild_us_eq_stock_1d_is_active`; 基准与域掩码 matrix 只在评价层使用, 不进 calc。
- **T 时刻可见数据**: 行情类 matrix ann_date == biz_date, 取 `≤ T` 的物理切片 (价格/量/市值窗 `[T−273, T]` 共 274 行); 形成期只用 `[T−252, T−22]`, 特征窗口 `[T−251, T]` (252 日) / `[T−125, T]` / `[T−20, T]`, 季节性用 `P_{T−252}/P_{T−273}`; `age` 用 `[T−1259, T]` 的 is_active。
- **复权**: 只用相邻日 (或窗内两日) 复权价**比值**, 从不使用复权价水平 (前复权水平含未来分红, 非 PIT; 比值只依赖两日之间的事件, PIT 安全, 见 `.data/matrix/gild_us_eq_stock_1d_adj_factor.md` 与 raw README §"是不是全收益价")。
- **标签**: 仅训练期使用; 批次 k 的全部训练/验证标签月 ≤ 其 `label_cutoff`, 服务信号日 ≥ `label_cutoff` (信号日 = label_cutoff 当月月末时, 该日标签是下月收益, 未进入训练)。
- **输出截面**: `pd.Series(index=chain_id, value=CMM_T)`; 非 universe 位置 NaN。
- **调仓执行** (P13): T 出信号, T+1 收盘调仓, 由 backtest 参数 `entry_lag=1` 实现; 训练标签 (月末→月末) 与执行 (T+1→T+1m+1) 的一日错位是论文口径与平台铁律的固有差异, 见 §4.4 M11。

### 4.4 口径歧义消融

| # | 歧义点 | 备选方案 | 选定方案 | 影响 | 来源 |
|---|---|---|---|---|---|
| M1 | 标签"截面标准化"的具体形式 (fn4 只说 normalize) | (a) z-score; (b) rank → 标准正态分位; (c) 去均值不除 std | **(b) rank-normal** (0.2.0 / r2); r1 为 (a) | 影响损失对极端月收益的敏感度; (b) 更稳健 | 📖 fn4 措辞两读均可; [用户裁定 2026-09-12] 选 (b)。**披露**: 选择依据 = r1 在 (a) 下权重退化为等权且 CMM 不包容 SM (A3/A4/A6 ❌), 而 A8 登记的 M1b 消融 (b) 样本外月 RankIC 6.3% vs 4.8%、市值加权多空 20.6% vs 10.3%、A6 α +0.76%/月 (t 1.69) vs −0.05%; 属"原文模糊项二选一", 但依据含样本外结果, r1 (a) 结果保留并在 r2 报告并列 |
| M2 | 信号是否在 MSE 前也做截面缩放 | (a) 不缩放 (字面); (b) 对 CMM 截面 z-score 后再 MSE | (a) | (a) 下损失等价于最大化协方差; (b) 会改变梯度尺度 | 📖 p4 字面为 (a) |
| M3 | 形成期缺失日 | (a) 有效日内归一; (b) 全 231 有效; (c) 缺失填 0 | (a) | 见 SPEC.3 MIN_VALID_FRACTION | [用户裁定 2026-09-11] |
| M4 | 特征标准化域 | (a) universe 内排名; (b) 全活跃股排名 | (a) | 排名域 = 训练标签域, 避免 [历史经验] label-neutralization 域错配 | 📖 GKX 全样本排名 (其样本即研究池); 本地 (a) |
| M5 | 集成 | (a) 单模型 (论文字面); (b) 5 seed 平均信号; (c) 5 seed 平均 ẑ | (b) | (b) 降方差, 与 GKX 平均预测一致 | [假设] + [历史经验] single-seed-lottery-risk |
| M6 | 训练样本的 universe | (a) 与推理同定义 (逐月 PIT); (b) 全部有标签的股票 | (a) | 训练域 = 服务域 | [历史经验] ml_factor_dynamic_universe |
| M7 | 市场代理 | (a) universe 等权日均收益; (b) 市值加权; (c) S&P 500 | (a) | (b) 2010 前市值缺失 15–25%; (c) 无 2010 前 matrix | [假设] |
| M8 | beta_60m 不可得 | (a) 剔除; (b) 252 日日频 beta | (b) | 保留低风险类信息 | [替代] |
| M9 | 批次服务边界 | (a) 按标签截止 (本 SPEC); (b) 按自然年 | (a) | (b) 会让 12 月信号用到含该月标签的模型 | 📖 p4 逻辑推演 |
| M10 | 分组回测口径 | 论文 NYSE 断点 + 市值加权十分组, 高减低美元中性 | 平台标准: universe 内等权 10 组 + 20 组 (G10−G1 亦为等金额多空), 千 1.5 费率; 论文口径作为 §8 锚点 A1 由 eval 脚本另算 (需交易所标志, §5.5 缺口) | 绝对收益不可直接比, 只比 CMM vs SM 的相对关系 | P13 + [历史经验] factor-analysis-standard-set |
| M11 | 训练标签与回测执行的一日错位 | (a) 标签 = 月末→月末对数收益 (论文 r_{i,t+1m}), 执行 = T+1 收盘→次月 T+1 收盘 (P13); (b) 把标签改为 T+1→次月 T+1 以对齐执行 | (a) | 训练目标与回测实现收益差一个交易日; 论文自身即 T 收盘信号 + 月末→月末收益, 改标签反而偏离论文 | 📖 p3–4 (a) 为论文口径; P13 决定执行侧 |
| M12 | 会计值的披露版本 | (a) 首次公告值 (as-reported); (b) 截至 T 的最新版本 (含更正) | (a) | (b) 需在消费层保留多版本 as-of, 且更正报告日期不完整; (a) 与 Compustat 未重述口径一致 | 📖 JKP §6 (COMP.FUNDA/FUNDQ 为原始披露); [假设] 0.3.0 |
| M13 | derived 表无公告日 | (a) 借同 (innercode, enddate) 报表最早公告日; (b) 不用 derived | (a) **[数据妥协: 重述风险]** | 衍生值可能按后续重述重算而公告日仍取首次披露 → 轻微前视; 2012 年 98.9% 可借 | [用户裁定 2026-09-12] "gild 核心集 + 衍生表" |
| M14 | TTM 构造 | (a) 最近 4 个连续单季 (季度报告行) 之和, 缺季即 NaN; (b) 用累计报告差分补季; (c) 年度报告值 | (a) | (b) 累计行公告日缺失多; (c) 时效差 | 📖 JKP §6.3 "sum of the item over the last four quarters"; [假设] 连续性判据 首末报告期相距 240–300 天 |
| M15 | 会计数据过期 | (a) 报表龄 > 400 天视为缺失; (b) 不设上限 | (a) | 退市前停报 / 迟报公司的陈旧值不应持续进入特征 | [假设] (JKP 假设 4 个月可见, 年报最长 ~16 个月更新) |
| M16 | 会计特征缺失填充 | (a) 排名映射后置 0 (截面中位), 与市场特征同; (b) 加缺失指示特征 | (a) | (b) 会让网络学到"有无财报"这一样本期依赖的伪信号 (2017 前核心集外科目全缺) | 📖 GKX 缺失→中位; [假设] |

### 4.5 代码方向声明

| 场景 | SPEC 方向 | pandas/numpy 默认 | 代码声明 |
|---|---|---|---|
| 因子排序 | CMM 高 = 预期收益高 = 多头 | 升序 | backtest `direction=high`; 不取负 |
| 特征映射 | rank 升序 → [−1, 1] (最小 = −1) | `rank()` 升序 | `2*(rank-1)/(n-1) - 1`, 缺失 → 0 |
| 形成期切片 | 274 行窗口上 `lr = log(P^adj).diff()`, `lr.iloc[-253:-22]` 取 r_{T−252}…r_{T−22} (含两端, 231 行; 首行需要 T−253 的价格, 在窗内) | — | 明确断言 `len(form) == 231` 且 `form.index[0] == dates[-253]` |
| softmax 稳定化 | 行内减最大值后 exp; 缺失位 −inf | — | `score - score.max(axis=1, keepdims=True)` |
| 标签 | T 月末 → T+1 月末对数收益, 训练期 `shift(-1)` 于月度面板; 再逐月 rank-normal (§3.3 TARGET_NORM) | 当期 | `label = log_padj_month.shift(-1) - log_padj_month`; `y = norm.ppf((rankdata(label) - 0.5) / n)` 逐月 |
| 批次选择 | `label_cutoff ≤ T` 的最新批次 | — | `bisect_right(cutoffs, T) - 1` |

## 5 数据合约

> 全部 matrix 为 gild **chain_id 轴** (列键 `g7xxxxxx`), 消费前已读同名 `.md` (2026-09-11)。除 is_active 外均 274 日窗口 (= 252 + 22: 形成期首个收益 r_{T−252} 需要 T−253 的价格, 季节性特征 seas_1_1an 需要 T−273 的价格)。

### 5.1 Dependency 声明

| field | matrix_name | window | 频率 | PIT 口径 | 缺失处理 | 特殊选项 | 来源 |
|---|---|---:|---|---|---|---|---|
| `close` (名义收盘, symbols 对齐基准) | `gild_us_eq_stock_1d_close` | 274 | D | ann==biz; as-traded | 哨兵价已由 matrix 量级门剔除; NaN 日不产生收益 | — | §3.2 #2/#3/#5 + 复权价分子 |
| `adj_factor` (前复权/原始, 全收益) | `gild_us_eq_stock_1d_adj_factor` | 274 | D | **只用比值** (水平非 PIT) | NaN → 该日收益 NaN → 计入形成期无效日 | — | §4.1 (1) |
| `volume` | `gild_us_eq_stock_1d_volume` | 274 | D | ann==biz | 负值已置 NaN; 0 为真实零成交 | — | §3.2 #3–#8 |
| `high` / `low` | `gild_us_eq_stock_1d_high` / `gild_us_eq_stock_1d_low` | 274 | D | ann==biz; 名义价 | NaN 日 CS 估计跳过 | — | §3.2 #9 |
| `market_cap` (as-traded 总市值) | `gild_us_eq_stock_1d_market_cap` | 274 | D | 弱 PIT (股本回溯不可判, 见 .md ③) | 缺失 → 特征 NaN → 截面中位; 逐月记录缺失率 | — | §3.2 #1/#5/#6/#7 |
| `is_active` | `gild_us_eq_stock_1d_is_active` | 1260 | D | 由 chain 缝合段区间投影 | 0/NaN 视为不活跃 | — | universe + `age` |
| **(0.3.0, 仅 `US_CMM_MA`)** 会计存量 (最新可见值) | `gild_us_eq_stock_fininfo_1m_{total_assets,common_equity,total_equity,receivables,inventories}_last` (bs) / `gild_us_eq_stock_fininfo_1m_{total_liabilities,current_ratio,quick_ratio,total_debt_pct_assets}_last` (derived, 借公告日) | 1 | 1m (美股月末) | 月末 as-of: ann=biz=月末, 值 = 公告日 ≤ 月末的最新报告期**首次公告值** | NaN / 过期 (age>400) → 特征 NaN → 0 | `preserve_pit_history=True` (calc 拿到 ≤ T 的全部月末行, 自行取 T / T−12m / T−36m) | §3.2b #27–#66 |
| 会计流量 TTM | `gild_us_eq_stock_fininfo_1m_{sales,net_income,net_income_incl_disc}_ttm` (is) / `gild_us_eq_stock_fininfo_1m_{cogs,ocf,ni_avail_common}_ttm` (derived) | 1 | 1m | 月末 as-of: 最新可见单季 + 前 3 个连续单季之和 (M14) | 缺季 → NaN | `preserve_pit_history=True` | §3.2b |
| 会计流量 最新单季 | `gild_us_eq_stock_fininfo_1m_{sales,net_income}_q` | 1 | 1m | 月末 as-of: 最新可见单季首次公告值 | — | `preserve_pit_history=True` | §3.2b #67–#73 |
| 报表龄 | `gild_us_eq_stock_fininfo_1m_{bs,is,derived}_age_days` | 1 | 1m | 最新可见报告期距月末天数 | — | `preserve_pit_history=True`; > 400 → 对应报表特征 NaN (M15) | M15 |

> 会计 matrix 由 `matrix/gild/us_eq_stock_fininfo.py` 构建 (PIT 真值层 `*_bs_pit_*` / `*_is_q_*` / `*_derived_pit_*` / `*_derived_q_*` 不直接消费, 供审计与重建); 消费层只取 `currencyunit=1000` 行, innercode → chain_id 经 `gild_us_eq_stock_chain_lineage`; 全部科目按 itemcode 取数 (raw README §5)。

> 不声明 `gild_us_eq_stock_static_is_modelable` / `gild_us_eq_stock_static_ipo_days` / `gild_us_eq_stock_static_delist_announce_days`: 前两者在本 universe 口径下由 is_active + 形成期有效性等价实现 (静态快照表无法逐 bar PIT 读取), 第三者按用户裁定不施加。

### 5.2 Mask 声明

| mask 名 | 用途 | matrix 字段 | rule | value | applies_to | 备注 |
|---|---|---|---|---|---|---|
| — | — | — | — | — | — | 未触发: universe 过滤在 calc 内以 NaN 输出实现 (需要跨字段联合判定, Mask 的单字段规则表达不了"形成期有效日 ≥ 208") |

### 5.3 数据源切换对照

| 原研报数据 | 原字段 | 实际数据源 | 实际字段 | 语义差异 | 影响评估 |
|---|---|---|---|---|---|
| CRSP 日行情 (1973–2022) | RET (含退市收益 DLRET), PRC, VOL, SHROUT | gild `US_DailyQuote` + `US_AdjustedDailyQuote` (1990–2026, 复权 2000 后可用) | `gild_us_eq_stock_1d_{close,adj_factor,volume,high,low}` | ① 起点 2000 vs 1973, 样本外 2010 起 (论文 1983 起); ② gild 无退市收益 DLRET, 退市链末段收益按最后有效价截止 (回测 `delist_liquidate`); ③ 复权链剔除 100 条缺陷链带前视 (matrix .md ③c); ④ 早期 (2000–2009) 池 1,000–1,900 只, 论文 CRSP 约 3,000–5,000 只 | 样本外区间不同 → 绝对收益不可比; 早年小样本使首批次模型方差更大; 退市处理偏乐观 |
| 论文组合口径 | NYSE 断点十分组, 组内市值加权, 高减低**美元中性** (📖 p4) | 平台标准回测 | 等权 10/20 组, G10−G1 等金额多空 | 权重方案与断点不同; 美元中性属性两者一致 | 大盘权重降低 → 平台口径更暴露小盘; A1 用 eval 脚本按论文口径复算 |
| CRSP 市值 (PRC×SHROUT) | ME | gild `US_DailyQuote.MarketCap` | `gild_us_eq_stock_1d_market_cap` | 2000–2009 池内覆盖 77–84%, 2010–2018 88–91%, 2019+ ≥96%, 缺失形态为整链全缺 | `market_equity` / `turnover` / `zero_trades` 三特征早期约 1/5 位置为中位填充 → SPEC.9 R4 监控 |
| JKP 153 特征 (含会计) | 见 JKP 文档 | 本地 calc 自算 26 个市场类特征 | §3.2 | 会计 / 混合类 127 个特征缺失 (r2 补); 5 年窗特征缺失; beta_60m → beta_252d; 超额收益 → 原始收益 | 对应论文 Table 15 Market CMM 变体 (11.9%/SR 0.84), 而非主结果 (18.5%/1.47) |
| CRSP 交易所代码 (NYSE 断点) | EXCHCD | **[缺]** gild secumarket 未建 chain 轴 matrix | — | 论文分组用 NYSE 断点 + 市值加权 | 锚点 A1 需在 backtest/align 阶段补建静态表 (建议名 gild_us_eq_stock_static_secu_market, 走 `/auto-data:matrix`) 或以等权分组对照 SM 替代 |
| 无风险利率 (T30RET) | RF | 无 (不消费) | — | 特征用原始对数收益而非超额收益 | 对波动/beta/偏度类特征影响可忽略 (日频 RF ~1e-4) |
| 基准 (论文 MKT) | CRSP VW 市场 | FMP 指数 | `fmp_global_benchmark_eod_1d_close` (`^GSPC` 价格指数, 2010-01-04 起) + `fmp_global_benchmark_dividend_adjusted_eod_1d_close` (`^IXIC` 全收益, 至 2026-07-16) | 价格指数高估超额约 1.5pp/年 ([历史经验] us_backtest_tooling_traps) | 相对基准结论以 ^IXIC 全收益为主, ^GSPC 为辅并标注 |

### 5.4 字段语义验证记录

| matrix | sample | raw 对照 | 判定 | 备注 |
|---|---|---|---|---|
| `gild_us_eq_stock_1d_adj_factor` | AAPL 2020-08-31 4:1 拆股 | raw README: 前复权因子跨拆股日精确 0.250000; 分红 24 次除息累乘 0.969138 与因子逐位相同 | ✅ | 全收益 (税前, 除息日再投资) 口径, 见 `.data/raw/gild/us_eq_stock_adj_quote_1d/README.md` |
| `gild_us_eq_stock_1d_market_cap` | 全库 | `\|marketcap − close×shareost\|/marketcap` 中位 0 / p99 2e-16 | ✅ | 市值 = 名义价 × 股本恒等, 故 `shares = market_cap / close` 可得股本 (§3.2 #5) |
| `gild_us_eq_stock_1d_is_active` | 全库 | `is_active` 首个 True 日 == 静态 `ipo` 100% (us_abcm SPEC 5.0 验收) | ✅ | 支撑"T−365 日活跃 ⟺ 上市 ≥ 365 天" 的等价实现 |
| 候选池逐年规模 (本 SPEC 实测 2026-09-11) | 年末截面 | 2000: 池 1,236 / 形成期≥208 者 1,001; 2005: 1,823 / 1,576; 2010: 2,268 / 1,984; 2015: 2,994 / 2,621; 2019: 3,812 / 3,724; 2022: 5,211 / 5,189; 2026-09: 4,673 / 4,607 | ✅ | 脚本 `us_universe_coverage_fast.py` (scratch, 不入库) |

### 5.5 已知数据局限与缺口

| 项 | 事实 | 处理 |
|---|---|---|
| 复权因子年代覆盖 | 1990–1999 ≈1%, 2000–2018 ≈63% (活跃链口径), 2019 87%, 2023+ 99.5% | 训练起点 2000; 无复权链自然落在 universe 外 (形成期无效) |
| 源数据整日缺口 (本 SPEC 实测) | 池内日复权收益缺失比例 >10% 的交易日: 2000-01 整月 17–18%、2000-02-01 24%、2000–2001 年零星 10–12%、2016-08-23/24 ≈12%、2023-06-05/06 ≈12%、**2025-05-07/08/09 = 11% / 37% / 37%** | 因子层: 有效日内归一 (M3) 免疫; 数据层: 另报 `/auto-data:gild` 复核 raw 导出 (不阻塞本研究) |
| 缺陷链前视 | 100 条 adj_factor 整链置 NaN 的链 (用全历史判定) | 继承, 回测偏乐观; SPEC.9 R6 |
| 交易所标志 | 无 chain 轴 secumarket 静态 matrix (建议名 gild_us_eq_stock_static_secu_market, 未建) | **[缺]** 锚点 A1 (NYSE 断点) 前补建, 不阻塞 construct |
| ★ 执行器交易日历 (2026-09-11 construct 发现并修复) | `quant_core.factor.execute` 的标准日历此前只有 cn/hk, 美股因子回退 CN 日历: 274 行窗口只含约 255 个真实交易日 (春节/国庆等 CN 休市日的美股交易日被丢, 美股假日插空行), 同月 calc 池 3,705 vs pack 3,724 | 已修 (quant_core 1.3.0a0 提议, align 四项 PASS): 新建 `gild_us_all_market_trading_calendar_1d_is_open` (9,235 日, 与价格轴逐日恒等, 与 FMP 官方日历 2005–2026 零差异) 并登记为 `us` 地区日历; 修后 SM 信号 pack 路径 vs execute_factor 路径 3,724 只逐位一致 (max diff 0)。同批修复: `Universe.all_market` 的全市场成员表也按地区取 (us → `gild_us_eq_stock_1d_is_active`), 否则 FactorRunner 会用 A 股成员表把美股 score 全部抹成 NaN。运维: `gild_us_eq_stock_1d_close` 重建/增量后须重建该日历 |
| 全收益基准 | ^IXIC 全收益止于 2026-07-16; ^GSPC 仅价格指数 | 回测终点按 2026-08-25 行情水位, 基准末段前向填充并标注 |
| 会计特征 (0.3.0 实测) | gild FactSet 竖表 `us_eq_stock_fininfo/{bs,is,cf,derived}` 报告期 2010 起, 公告日齐; 池内总资产 PIT 可见率 2010-12 88% / 2016 85% / 2017 98% / 2019 起 100%; **2017 年以前只回填核心科目** (bs 7 / is 6 / cf 0 / derived 26), 2017 起全科目 (bs 43+ / is 24+ / cf 17+); derived 无公告日 | 只建 2010 起有值的科目 (§5.1); 缺现金流量表明细 → 投资 / 派息 / 发行族特征无法构造 (§3.2b); derived 借公告日 **[数据妥协: 重述风险]** (M13); 更长历史与全科目的替代源 = FMP 三大报表 (filingDate PIT, 未接入) / CRSP-Compustat (无 WRDS 账号) |
| FMP 三大报表 (r4 候选, 2026-09-12 探测) | bulk 端点可用 (年份×期别 ≈17 MB/20 s), 存活公司季度报表回溯至 1985–1999; 但 FMP 退市名单仅自 ~2015 起, **2015 年前退市公司无报表**: gild 主板普通股活跃链中当期 ticker 在 FMP 报表清单的比例 2000–2014 仅 68–75% (缺失偏向失败/被并购者), 2019 89%, 2021 起 97–99%; gild 核心科目同期对池覆盖 88% 反而更高 | [用户裁定 2026-09-13] **不接 FMP** (用其恢复 2000 起日程会引入生存偏差: 缺会计数据 ⇔ 后来失败, 缺失填中位后网络可学到存活伪信号); r4 关闭, 以 r3 为结论 |
| 会计特征 [数据妥协] 登记 | ① derived 借公告日 (M13); ② 总债务由供应商比率 × 总资产还原 (#37 / #65 / #66); ③ 应计用 NI − OCF 直算 (#59) | 用户 2026-09-12 裁定接受; 待 FMP/Compustat 接入后改回 JKP 原口径 |

## 6 因子集声明

### 6.1 多因子声明

| 类名 (factor.py) | factor_code | factor_name | category | frequency | origin | 上游依赖 | 下游消费方 | description |
|---|---|---|---|---|---|---|---|---|
| `Factor` (主) | `US_CMM_MKT` | 特征管理动量(美股·市场特征版) | momentum | M | research_replication | — | — | §4.1 (1)–(5) |
| `FactorSM` (对照) | `US_SM_12_2` | 标准动量12-2(美股·与CMM同池同窗) | momentum | M | research_replication | — | — | §4.1 (6), 论文 SM 基线 (📖 Eq. 1), universe / 形成期 / 缺失规则与主因子完全一致, 用于 A1/A5/A7 对照 |
| `FactorMA` (**0.3.0 / r3 主线**) | `US_CMM_MA` | 特征管理动量(美股·市场+会计特征版) | momentum | M | research_replication | §5.1 会计 matrix (preserve_pit_history) | — | §4.1 (1)–(5) 同 `Factor`, 特征 = §3.2 (26) + §3.2b (50); 独立 checkpoint 根 `checkpoints/us_cmm_ma`; 与 `US_CMM_MKT` 在 r3 同一日程 (2010 起) 下同 pack 训练, 差异只在特征集 → A10 对照 |

> 三类共享 author / market / 价格类 dependencies; `FactorSM` 不依赖 checkpoint。0.3.0 起 SPEC 头部 `factor_code` 保持 `US_CMM_MKT` 作为研究项目标识 (StateIndex 键), r3 主线因子为 `US_CMM_MA`。

## 7 Backtest参数表

### 7.1 score 计算参数 (FactorRunner.run_many)

| 参数 | 当前值 | 是否非默认/必填 | 来源 | 影响 | 备注 |
|---|---:|---|---|---|---|
| `start` | `2019-12-31` | 必填 | 派生 (§3.4 OOS_START, 0.3.0; r1/r2 为 2009-12-31) | 首个样本外信号日 | 形成期/特征窗由 runner 按 max window 自动回溯; 会计 matrix 为 preserve_pit_history 全历史 |
| `end` | `2026-08-31` | 必填 | [数据水位] | 末个月末信号日 | gild 行情至 2026-09-02 |
| `universe` | `all_market` | 非默认时必填 | [用户裁定] + [平台 2026-09-11] | 解析为 `Universe.all_market` → 不裁 ids (全列轴); 成员表按地区取 `gild_us_eq_stock_1d_is_active` (quant_core `ALL_MARKET_MEMBERSHIP_MATRIX_BY_REGION`, 2026-09-11 修复前会被 A 股成员表抹成全 NaN); 真正的研究池约束仍在 calc 内实现 (§3.4) | `ids` 不传 |
| `close_field` | `gild_us_eq_stock_1d_close` | 建议显式 | [平台] | 日期/标的对齐价 | 名义价 |
| `adj_factor_field` | `gild_us_eq_stock_1d_adj_factor` | 非默认必填 | [平台] | 复权口径 | 缺省会落回米筐 A 股因子 |
| `skip_post` | 不设 | — | — | — | 无 post_processing |

### 7.2 标准 Backtest 参数 (FactorScoreBacktestParams)

| 参数 | 当前值 | 默认值 | 是否非默认/必填 | 来源 | 影响 | 备注 |
|---|---:|---:|---|---|---|---|
| `rebalance_mode` | `month_end` | `month_end` | 建议显式 | 📖 p4 月末信号 + P13 | 信号日程 | 月末最后交易日出信号 |
| `rebalance_period` | `21` | `21` | 必填 | 📖 p4 (持有 1 个月) | 收益评价窗口 | calendar 模式下不改官方期末日 |
| `entry_lag` | `1` | `1` | 建议显式 | P13 | T+1 收盘建仓 | 铁律 |
| `n_groups` | `10` | `10` | 建议显式 | 📖 p4 十分组; [历史经验] factor-analysis-standard-set 要求 10 与 20 两档 | 分组数 | **20 组档另跑一次** (只改此项) |
| `direction` | `high` | `high` | 建议显式 | §4.5 | 高分做多 | — |
| `winsorize_sigma` | `None` | `5.0` | 必填 | [显式不做] | 评价层不做极值处理 | 后续 rank_pct 使其无意义; 因子层亦不做 |
| `standardize` | `rank_pct` | `rank_pct` | 必填 | [默认] | 评价层截面排名 | 分组依据 |
| `neutralize_industry` | `false` | `false` | 建议显式 | [平台] 美股行业未接 chain 轴 | — | — |
| `neutralize_size` | `false` | `false` | 建议显式 | 📖 论文不做中性化 | — | 市值暴露留给 A9 域检验 |
| `benchmark` | `^IXIC` | 偏股混合基金指数 | 非默认必填 | [历史经验] us_backtest_tooling_traps (唯一全收益美股基准) | 相对基准 | 取值格只放列名; `^GSPC` 价格指数由 eval 脚本另算并标注 |
| `benchmark_field` | `fmp_global_benchmark_dividend_adjusted_eod_1d_close` | `None` | 非默认必填 | [平台] | 基准取值 matrix | 2010-01-04 ~ 2026-07-16, 末段前向填充 |
| `start` | `2019-12-31` | `None` | 非默认必填 | 同 7.1 (0.3.0) | 回测起点 | — |
| `end` | `2026-08-25` | `None` | 非默认必填 | [数据水位] 基准/行情公共终点 | 回测终点 | 8 月末信号的持有期不完整, 由 runner 截断 |
| `fuzzy_rebalance_start` | `false` | `false` | 建议显式 | [默认] | 单一起点 | 相位检验另做 (A8) |
| `min_listing_days` | `None` | `365` | 非默认必填 | [平台] 上市门已在 calc 内实现 | 不重复施加 | 默认值需 A 股 listed_date matrix |
| `exclude_st` | `false` | `true` | 非默认必填 | [平台] 美股无 ST | — | — |
| `exclude_suspended` | `false` | `true` | 非默认必填 | [平台] 无美股停牌 matrix | — | 由 is_active 承担 |
| `exclude_untradeable` | `true` | `true` | 建议显式 | [平台] | 不可交易剔除 | 用下行 `tradeable_field` |
| `tradeable_field` | `gild_us_eq_stock_1d_is_active` | 米筐全市场成员 | 非默认必填 | [平台] | 可交易掩码 | chain 支持区间 |
| `close_field` | `gild_us_eq_stock_1d_close` | 米筐 close | 非默认必填 | [平台] | 收益计算价 | 名义价 |
| `adj_factor_field` | `gild_us_eq_stock_1d_adj_factor` | 米筐 adj_factor | 非默认必填 | [平台] | 复权 | 全收益 |
| `st_field` | `none` | 米筐 ST | 非默认必填 | [平台] | 显式解析为 None | 否则落回 A 股 matrix |
| `suspended_field` | `none` | 米筐 suspended | 非默认必填 | [平台] | 同上 | — |
| `listed_date_field` | `none` | 米筐 listed_date | 非默认必填 | [平台] | 同上 | — |
| `engine` | `lightbacktest` | `rqalpha` | 非默认必填 | [历史经验] us_backtest_tooling_traps (RQAlpha 对 chain_id 轴建不了仓) + lightbacktest-engine | 执行引擎 | 向量化, 支持任意 symbol 轴 |
| `constraints` | `optimistic` | `optimistic` | 建议显式 | [假设] | 无涨跌停/停牌/成交量约束 | 美股无涨跌停; 实际可交易性由 is_active 承担 |
| 费率 | 单边 `0.0015`, 买卖对称, 含税, 纯比例 | 同左 | 铁律 | P13 | NET 口径 | 引擎常量 `SINGLE_SIDE_COST`, 不由 SPEC 调 |

#### 7.2.2 lightbacktest 行情字段与执行细节覆盖 (由项目层 backtest driver 传入)

> `run_params_from_spec.py` 目前只解析标量参数, 不解析 `market_fields` / `lightbacktest_options` 两个 dict 字段 (2026-09-11 核对); backtest 阶段由 `exploration/run_backtest_r1.py` 读本表构造 `FactorScoreBacktestParams(market_fields=..., lightbacktest_options=...)`。**这是平台缺口, 记入 backtest 阶段待办 (扩展解析器接受 JSON)。**

| 键 | 值 | 来源 | 备注 |
|---|---|---|---|
| `market_fields.close` | `gild_us_eq_stock_1d_close` | [平台] | 名义价 |
| `market_fields.adj_factor` | `gild_us_eq_stock_1d_adj_factor` | [平台] | 全收益复权 |
| `market_fields.volume` | `gild_us_eq_stock_1d_volume` | [平台] | optimistic 下不加载, 备用 |
| `market_fields.open` | `gild_us_eq_stock_1d_open` | [平台] | price_type=close 下不加载, 备用 |
| `lightbacktest_options.lot_rule` | `none` | [美股制度] | 不按 A 股整手取整 (默认 cn_board 会按 688/43 等代码前缀判板, 对 chain_id 无意义) |
| `lightbacktest_options.corporate_actions` | `adj_factor` | [平台] | 用 gild 全收益复权因子处理分红拆股 |
| `lightbacktest_options.delist_liquidate` | `true` | [假设] | 价格序列终止按最后有效价清算 (gild 无退市收益, 偏乐观, SPEC.9 R6) |
| `lightbacktest_options.price_type` | `close` | P13 | 收盘成交 |

### 7.2.1 截面处理阶段声明 (防重复处理)

| 操作 | factor post_process 阶段 | backtest preprocess 阶段 | 处理域/样本池 | 是否重复 | 结论 |
|---|---|---|---|---|---|
| winsorize | 否 | `winsorize_sigma=None` | universe (calc 内 NaN 外全部) | 否 | 显式不做 (排名分组对极值不敏感) |
| standardize | 否 (CMM 为原始加权收益) | `standardize=rank_pct` | 同上 | 否 | 仅评价排序 |
| neutralize | 否 | `neutralize_industry=false`, `neutralize_size=false` | — | 否 | 显式不做 (📖 论文不中性化) |

### 7.3 legacy 参数换算记录

| 原报告写法 | 换算为 Backtest 参数 | 依据 | 备注 |
|---|---|---|---|
| 月末排序、持有下月 (📖 p4) | `rebalance_mode=month_end`, `rebalance_period=21`, `entry_lag=1` | P13 | 论文隐含 T 收盘成交, 平台改 T+1 收盘 |
| NYSE 断点 + 市值加权十分组 (📖 p4) | 平台等权 10 组 (主) + 20 组 (附加); 论文口径由 eval 脚本 `analysis_anchor_r1.py` 另算 (需交易所标志, §5.5) | M10 | 绝对值不可直接对比, 看 CMM 相对 SM |
| 半价差交易成本 (📖 Table 8) | 平台固定千 1.5 单边 | P13 | 不接受论文的价差口径 |

### 7.4 runtime / artifact inputs (模型类因子必填)

| 参数 | 当前值 | 是否必填 | 来源 | 影响 | 备注 |
|---|---:|---|---|---|---|
| `training_mode` | `inference_only` | 必填 | [平台] | calc 只加载 checkpoint 推理; 训练由 `train_r1.py` 显式执行 | checkpoint 缺失 → 全 NaN + warning, 不隐式训练 |
| `runtime_env` | `local` | 非默认必填 | [平台] | 本机 MPS/CPU (模型约 2k 参数, 样本 ~百万级, 单批次训练分钟级) | 不上云 |
| `artifact_inputs` | `rounds/r3/checkpoints/us_cmm_ma/vintage_<标签截止年月>/seed_<S>.pt` 与 `rounds/r3/checkpoints/us_cmm_mkt/vintage_<标签截止年月>/seed_<S>.pt` 各 20 个 (4 批次 × 5 seed) 及同目录 manifest.json (0.3.0 即 r3; r1/r2 权重日程与标签读法不同, 加载时按 `variant`·`char_list`·`label_transform`·`train_start` 断言互斥) | inference_only 必填 | [平台] | 推理权重 | 每个 checkpoint 自带 `char_list` · `label_cutoff` · `serving_start` · `serving_end` · `code_sha256`; 目录名示例 `vintage_2009-12/seed_990201.pt` |
| `required_env` | 无 | — | [平台] | — | checkpoint 根 = `AQH_FACTOR_ROUND_DIR` (显式覆盖) 否则 `rounds/` 下编号最大的轮次 (§3.5 ROUND_DIR), 不藏在环境变量里 |
| `notes` | 批次选择 = `label_cutoff ≤ T` 的最新批次 (M9); 5 seed 缺一即 NaN 并告警 | 可选 | [记录] | — | standard 入库时 45 个 checkpoint (每个 ~10 KB) 落 `v{N}/artifacts/` |

## 8 Backtest预期

### 8.1 终态预期 (样本外 2010-01 ~ 2026-08, universe 内等权分组, NET 千 1.5)

| 指标 | 预期范围 | 来源 | 备注 |
|---|---:|---|---|
| 预期 IC (月频 RankIC, CMM 对次月收益) | `2% ~ 6%` | [假设] 论文不报 IC; 美股 12-1 动量月 RankIC 经验 2–4% | 主验收看 CMM ≥ SM 的 IC 与胜率 |
| 预期 IC_IR (年化, = 月频 ICIR × √12; 平台 `icir` 指标即年化口径) | `1.0 ~ 2.8` | [假设] (对应月频 0.3 ~ 0.8; 0.1.1 勘定单位, 原写月频值会与平台年化指标错配) | — |
| SM 对照 IC | `1% ~ 4%` | [假设] | 同池同窗基线 |
| 多空 年化 (10 组 G10−G1, 等权, NET) | `5% ~ 15%` | 📖 Table 15 Market CMM 13.7% (VW 十分组 1983–2022, 毛) 折算; 等权 + 费率 + 样本期不同 → [假设] 区间 | 论文 SM 同期 13.2% 但 2003 后仅 4.4% (📖 Table 1) |
| Sharpe (多空) | `0.5 ~ 1.2` | 📖 Table 15 Market CMM 0.844; 2003 后全特征 CMM 0.934 (📖 Table 1) | — |
| 最大回撤 (多空) | CMM 回撤幅度 **小于** 同池 SM | 📖 Table 1/15: 全特征 −27.6%, Market 变体 −62.6%, SM −80.3% | 相对关系为硬预期; 注意 Market 变体的回撤优势比全特征小得多 |
| 多头 G10 / G20 绝对与相对 ^IXIC 全收益年化、回撤 | 报告值, 不设区间 | [历史经验] factor-analysis-standard-set | 六件套标准产物 |

### 8.2 中间验证锚点 (align(full) 对账; spec/construct 不验)

| 锚点 | 原文值 | 来源 | 对应产物/metric | 备注 |
|---|---:|---|---|---|
| A1 | Market CMM VW 十分组 H−L (1983–2022): 年化 13.7% (t 4.25) / σ 16.2% / SR 0.844 / MDD −62.6%; SM 13.2% / 26.9% / 0.490 / −80.3%; 全特征 CMM 18.5% / 12.6% / 1.465 / −27.6%; Acc. CMM 18.3% / 18.9% / 0.965 / −46.1%; Hybrid CMM 11.7% / 16.6% / 0.704 / −66.7% (0.3.0 补: r3 `US_CMM_MA` 的参照介于 Market 与全特征之间) | 📖 p15 Table 15, p4 Table 1 (0.1.1 勘误) | `analysis_anchor_r1.py`: NYSE 断点 (待交易所 matrix) 或全池断点 + 市值加权 H−L (📖 fn5 全样本断点结论不变) | 样本期不同, 只判定 **SR(CMM) > SR(SM) 且 |MDD(CMM)| < |MDD(SM)|**; 年化水平上 Market 变体与 SM 接近 (13.7% vs 13.2%), 优势主要在波动与回撤 |
| A2 | 2003 后美股: (i) 📖 Table 1 Post-2003 (CRSP 主流程, 全特征): CMM 11.9% / SR 0.934 / MDD −27.6%, SM 4.4% / 0.153 / −80.3%; (ii) 📖 Table 7 US 列 (JKP 数据 + 附录 C 流程, 2003-02~2022-12): CMM 14.5% / 1.032 / −36.9%, SM 4.3% / 0.150 / −80.3% | 📖 p4 Table 1, p10 Table 7, p14 Table 13 注 | 同 A1 限 2010–2022 | 期间重叠最大的锚; 两个口径的数字不同源于数据集与首窗不同; Market 变体应介于 SM 与全特征之间 |
| A3 | 权重稀疏性: 1% 的形成期日承担 30% 权重, 15% 承担 50%; 均值曲线高于等权 | 📖 p6 Fig. 2, p5 | `weight_sparsity.parquet`: 逐 (i,T) 排序累计权重的截面均值与 Q25/Q75 | 定性锚 (形状) |
| A4 | 权重与 \|r\| 显著正相关的公司占 63%–87%, 显著负相关 <10% | 📖 p7 Fig. 3 | 逐 (i,T) corr(w, \|r\|) 的 1% 显著性分桶占比 | 反应不足解释的核心证据 |
| A5 | 独立双重分组: SM 各五分组内 CMM H−L 0.8%–1.7%/月显著; CMM 各组内 SM H−L 不显著 (LOW 组 0.62%) | 📖 p5 Table 2 | 5×5 双重分组等权月均收益表 | CMM 包容 SM |
| A6 | 生成回归 (0.1.1 勘误): CMM 对 SM 的 α 1.4%/月 (t 7.53), SM 系数 0.191 (t 2.99); 加入 GKX 后 α 仍 0.7%/月 (t 5.07); SM 对 CMM 的截距 0.1% (t 0.21) 不显著 | 📖 p12 Table 10 列 (1)(3)(5) | 两条时序回归 (本地无 GKX 组合, 只做 CMM↔SM 双向) | 与 A5 互证 |
| A7 | 财报公告日权重 +115%, \|r\|>Q95 日 +542%, 市场跳跃日 +127% | 📖 p6 Table 3 | 仅 \|r\|>Q95 可算 (无财报/FOMC 日历 matrix); 其余标 unmatched | 部分对账 |
| A8 | 稳健性: 四相位 (0/5/10/15) 超额同号; 单 seed 极差; M1 标签读法对照 (r1 主线 z-score ↔ r2 主线 rank-normal, 两轮结果并列); 输出尺度 κ / lr / M2b 相关性损失消融 (r1 已做, 均无改善或有害, r2 不重复); L1 消融 | 平台验收纪律 ([历史经验] rebalance-phase-sensitivity / single-seed-lottery-risk); 无原文对应值 (📖 p4 论文只报单一月末相位) | `phase_check.parquet`, `seed_dispersion.parquet` | 平台验收纪律 |
| A9 | 域检验: S&P 500 / NDX 100 域内 IC、单调性、空头端股价/市值画像 | 平台验收纪律 ([历史经验] us_deep_alpha_smallcap_confined / us_domain_check_before_training); 原文最接近的是 📖 p10 表8 的价差 ≤1% 流动池 (毛 16.4% / 净 13.2%) | `fmp_us_eq_index_1d_{sp500,ndx100}_member` 投影 | 若 alpha 全在低价微盘空头端, 不入 standard |
| A10 (0.3.0) | 会计信息的增量: 论文全特征 CMM (18.5% / SR 1.465) ≫ Market CMM (13.7% / 0.844), Acc. CMM (18.3% / 0.965) 单独即优于 Market; 论文结论 "accounting information on its own is more informative" | 📖 p12 §6 + p15 Table 15 | r3 同日程同 pack 下 `US_CMM_MA` vs `US_CMM_MKT`: 月 RankIC / 市值加权十分组 H−L / A6 对 SM 的 α / A3 权重稀疏性 四项并列; 另算 76 特征线性 (Fama-MacBeth) 组合多头收益作参照 ([历史经验] style_channels_into_nn_judged_negative) | 判定 MA 是否在四项上一致优于 MKT; 样本外仅 2020–2026 (约 80 个月), 显著性不足属 [数据边界] |

## 9 前视偏差清单

- [ ] R1 **复权价水平非 PIT**: 前复权锚定最新日, 含未来分红; 全部计算只用相邻日/窗内两日**比值** (收益、prc_highprc、ret_x_y), 禁止使用 P^adj 水平做任何门或特征 (价格门用名义 close)。
- [ ] R2 **标签泄漏**: 训练标签 (下月收益) 只在 train_r1.py 使用; 批次 k 的训练+验证标签月 ≤ `label_cutoff_k`; 服务信号日 T 只用 `label_cutoff ≤ T` 的批次; checkpoint manifest 必录 `label_cutoff / serving_start / serving_end`, factor.py 加载时断言。
- [ ] R3 **截面处理只用 T 日截面**: 特征排名 / 中位填充 / 标签 rank-normal (r1: z-score) 均在同一信号月 T 的 universe 内完成, 不跨月、不用全样本统计量 (GKX 亦逐月排名)。
- [ ] R4 **市值弱 PIT + 缺失填充伪信号**: gild 股本可能回溯修正 (matrix .md ③), 市值早期整链缺失 15–25%; 中位填充 (=0) 同时编码"中位规模"与"无数据"。监控: 逐年缺失率、去掉 market_equity/turnover/zero_trades 三特征的消融 (A8), 分"训练期有无市值"两组比 IC。
- [ ] R5 **universe 的 PIT 性**: 上市年限用 `is_active(T−365d)`, 形成期有效性只看 ≤ T 数据; 不消费带前视的静态 `is_modelable` / 退市公告表; 训练样本域与推理域同一定义 (M6)。
- [ ] R6 **继承的乐观偏差 (已知, 不修)**: ① 100 条缺陷链 adj_factor 整链 NaN (全历史判定) 使其自然出池; ② chain 缝合证据含事后信息; ③ gild 无退市收益 (DLRET), 回测 `delist_liquidate` 按最后有效价清算。结论表述时必须随附。
- [ ] R7 **源数据整日缺口**: 2016-08 / 2023-06 / 2025-05 等日 10%–37% 标的无收益; 有效日内归一 (M3) 使权重与信号不因缺口失真; 训练标签若跨缺口日按月末有效价计算; 缺口清单交数据侧复核。
- [ ] R8 **早停与验证集**: 验证集是估计窗末 30% 月份 (📖), 只用 ≤ label_cutoff 的数据; 不用样本外年份选参 (与 [历史经验] us-abcm-model-year-semantics 的"超参选择年"陷阱区分)。
- [ ] R9 **执行时点**: 平台 T+1 收盘调仓 (P13); 训练标签为月末→月末, 与执行差一日, 不改标签去"对齐"执行 (论文口径), 差异在 align 中说明。
- [ ] R10 **基准口径**: ^GSPC 价格指数不含分红, 超额结论以 ^IXIC 全收益为准并标注; 基准末段前向填充只影响 2026-07-17 后。
- [ ] R11 **市场代理**: 等权域均值只用当日截面 (≤ T), 训练与推理同一算法; 不用指数未来成分。
- [ ] R12 **数据水位**: 行情 2026-09-02 / 基准 2026-08-25 / 市值 2026-09-02; 回测终点取公共水位 2026-08-25, 最后一个持有期不完整。
- [ ] R13 **公告日 PIT** (0.3.0 落地): 会计 matrix 以 `infopubldate` (公告日) 作 ann_date、报告期月末作 biz_date; 消费层月末 as-of 只用公告日 ≤ 月末的首次公告值 (M12), 禁止按报告期对齐 (GKX 亦对季度/年度数据分别滞后 4/6 个月, 📖 GKX fn30); derived 借公告日为唯一已知瑕疵 (M13, [数据妥协])。calc 内 `preserve_pit_history=True` 只给到 ann ≤ T 的行, 滞后取值 (T−12m 等) 用当时的 as-of 行, 不用"事后已知"的报告期序列。
- [ ] R14 **会计特征的样本期依赖伪信号**: 2017 年前只有核心科目, 若引入"有无财报"指示会让网络学到年份效应 (M16 选 (a) 不加指示); 过期规则 (M15) 使停报公司的陈旧值不再进入特征; 逐年记录会计特征缺失率 (A8 消融项)。

## 10 历史经验

| 条目 | 类别 | 注入位置 | 采纳 |
|---|---|---|---|
| `ml_factor_dynamic_universe` (训练 universe 必须随模型更新周期重建) | 失败经验 | §3.4 UNIVERSE 逐月 PIT + M6 + §3.5 CKPT_MANIFEST | ✅ 每批次重建训练池, manifest 记 universe_policy |
| `ml_epoch_resume_checkpoint` | 失败经验 | §3.5 RESUME (P14) | ✅ |
| `ml_checkpoint_manifest_audit` | 方法经验 | §3.5 / §7.4 / SPEC.9 R2 | ✅ 批次边界字段进 manifest 并在加载时断言 |
| `low_vol_dividend_growth_pit_consumption` (双 index 手动消费 PIT 灾难) | 失败经验 | §5.1 (全部经 Dependency/MatrixAdapter, 行情 ann==biz) | ✅ 无手动 PIT 处理 |
| `ml_compute_efficiency_amp_window_reuse` | 方法经验 | §3.3 DTYPE (模型极小, 不需 AMP) | 部分适用 |
| `us_deep_alpha_smallcap_confined` (美股纯量价深度因子小盘禁锢) | 理论经验 | §2 失效条件 / §8 A9 域检验 | ✅ 域检验前置为验收锚 |
| `us_domain_check_before_training` | 方法经验 | §8 A9 | ✅ 训练前先用 SM 基线在 S&P 域算 IC 作为参照 |
| `us_backtest_tooling_traps` (RQAlpha 对 chain 轴无效 / ^GSPC 无全收益) | 失败经验 | §7.2 engine=lightbacktest / benchmark | ✅ |
| `style_channels_into_nn_judged_negative` (风格喂网络不如线性用) | 失败经验 | §8 对照: 同时报告 26 特征线性组合 (Fama-MacBeth) 的多头收益作参照 (r1 可选) | 部分采纳 |
| memory: single-seed-lottery-risk / rebalance-phase-sensitivity / factor-analysis-standard-set / ic-vs-topn-tail-decoupling / model-quality-vs-portfolio-construction | 用户裁定的验收纪律 | §3.3 N_SEEDS / §8 A8 / §7.2 n_groups 两档 / §8.1 | ✅ |

## 11 版本记录

| 版本 | 日期 | 变更 |
|---|---|---|
| 0.3.0 (r4 关闭) | 2026-09-13 | 用户先选 "r4: 接 FMP 三大报表", 探测后发现 FMP 对 2015 年前退市公司无报表 (2000–2014 年活跃链覆盖 68–75%, 偏向存活者), 用户改裁定 "不接 FMP, 回到 r3 结论"; §5.5 登记 FMP 覆盖事实。 |
| 0.3.0 (r3 结论) | 2026-09-12 | r3 construct / backtest / align(full) 完成 (`rounds/r3/ALIGN_REPORT.md`; 样本外 2020-01 ~ 2026-08, 80 月): 同日程同 pack 受控对照下会计特征增量温和且方向一致 — `US_CMM_MA` 月 RankIC **11.64%** (胜率 79.7%) vs `US_CMM_MKT` 10.70% vs SM 6.96%; 等权 10 组多头 23.5% (相对 ^IXIC +5.3%) / 多空 40.7% (Sharpe 1.37) vs MKT 18.9% / 14.2%; 市值加权十分组 H−L 41.4% / SR 1.06 vs MKT 36.9% / 0.91 vs SM 29.2% / 0.76; CMM 对 SM 的 α **+2.30%/月 (t 2.51)** 三轮首次显著 (MKT 1.53%, t 1.53), 反向不显著 ✓; A5 双重分组 4/5 行为正 (1 行显著)。**但** 权重仍≈等权 (前 2 天 1.5% vs 论文 30%, A3/A4 ❌); A10 线性对照: 同 76 特征岭回归 IC 12.61% ≥ CMM 11.66% (系数集中于非流动性 / 成交额 / 波动 / 规模) → FFN+softmax 结构无额外排序贡献; S&P 500 域 IC 1.3%; 4 项终态指标越过 SPEC.8.1 上界 (区间为 2010–2026 全窗设定, 0.3.0 立项时未随窗口重设, 不回改; 下一版 SPEC 立项时重设)。锚点 within 4/14 (above 4) → 不满足 standard 门槛; 入库 / r4 (FMP 报表) / 结项 待用户裁定; 入库前置 = 剔除 derived 派生 16 特征的消融 (M13) + 适用域声明。 |
| 0.3.0 | 2026-09-12 | **r3 立项 (用户裁定 ①"r3 会计特征: 训练起点后移到 2010" ②数据源 "gild 核心集 + 衍生表 (约 35 个特征)")**: 数据盘点发现 gild FactSet 财务竖表 2017 年前只回填核心科目 (bs 7 / is 6 / cf 0 / derived 26), 据此 §3.2b 新增 50 个可构造的 JKP 会计特征 (规模 / 估值 / 盈利 / 增长 / 应计 / 周转 / 流动性与偿债 / 季度惊喜 / 变化-预期), 新增主线因子 `US_CMM_MA` (§6.1), `US_CMM_MKT` 与 `US_SM_12_2` 在同一日程下重算作对照 (A10); §3.4 日程平移 (首窗 2010-01 ~ 2019-11, 4 个批次, 样本外 2019-12-31 起); §3.5 pack 扩维 (`pack_us_cmm_r3.pt`) 与 VARIANTS; §4.4 M12–M16 (首次公告值 / derived 借公告日 [数据妥协] / TTM 4 连续单季 / 过期 400 天 / 缺失填 0); §5.1 新增 20 个月末 as-of 会计 matrix (preserve_pit_history), §5.5 登记数据妥协; §7 start → 2019-12-31, §7.4 双变体权重; §8.2 A1 补全特征 / Acc. / Hybrid 参照, 新增 A10; §9 R13 落地 + R14。数据侧: 建 raw README (`.data/raw/gild/us_eq_stock_fininfo/`), 更新注册声明 (原"待导出"已过期), 新建 `matrix/gild/us_eq_stock_fininfo.py` (3 类 39 产出)。 |
| 0.2.0 (r2 结论) | 2026-09-12 | r2 construct / backtest / align(full) 完成 (`rounds/r2/ALIGN_REPORT.md`): rank-normal 标签使月 RankIC 4.49% → **5.96%** (胜率 68.8%, 年化 ICIR 1.73, 首次高于 SM 4.63%), 市值加权十分组多空 10.3% → **20.6%** (SR 0.69 > SM 0.55, MDD −50% 优于 −62%), CMM 对 SM 的 α −0.05% → **+0.76%/月 (t 1.69)**; 但权重仍≈等权 (A3/A4 ❌), 双重分组不显著 (A5), 等权 10 组多头 15.9% / 多空 7.1% 未随 IC 改善, S&P 500 域 IC 0.5% (与 SM 同)。锚点 within 5/13 → 仍不入 standard; 原文允许的自由度已用尽, 剩余方向只有会计特征 (r3, 受 2010 前无财报数据约束)。同批修复项目 driver 的并行子进程注入缺陷 (首跑净值恒 0)。 |
| 0.2.0 | 2026-09-12 | **r2 立项 (用户裁定: "标签改 rank-normal 读法")**: §3.3 TARGET_NORM `zscore → rank_normal` (§4.4 M1 选 (b)), §4.1 第 7 条训练目标随之改写; 其余公式 / 参数 / 训练日程 / universe / SPEC.7 回测口径 / SPEC.8 预期区间全部冻结不动。工程: §3.5 新增 ROUND_DIR (checkpoint 根随最新轮次, 加载断言 label_transform) 与 PACK_REUSE (复用 r1 pack, 内容摘要校验); §7.4 artifact_inputs → `rounds/r2/checkpoints/`; §8 A8 改为两轮读法对照; §9 R3 措辞。依据与披露见 §4.4 M1 行 (选择依据含 r1 样本外消融, r1 结果保留并列)。会计特征接入顺延为 r3 (用户裁定 "先 rank-normal 再会计")。 |
| 0.1.1 (r1 结论) | 2026-09-12 | r1 construct / backtest / align(full) 完成 (`rounds/r1/ALIGN_REPORT.md`): 论文字面读法下权重函数退化为等权 (A3/A4 ❌), 等权全域回测 CMM 多头 16.7% / L/S 7.8% 优于 SM (13.6% / −0.8%), 但论文口径 VW 十分组下 CMM 不包容 SM (A6 α≈0, A1-VW 10.3% < SM 16.5%); 大盘域两者均无信号 (A9); 锚点 within 4/13 → r1 主线不入 standard。消融 (不入 standard): κ=50 有害 (IC 0.97%), lr 1e-2 / M2b 无改善, **M1b rank-normal 标签 IC 6.3% / VW H−L 20.6% / A6 α 0.76%(t 1.69)** — 待用户裁定是否作 r2。同批修复 quant_core 三处美股缺陷 (SPEC.5.5)。SPEC.8.1 ICIR 改为年化口径 (单位勘定)。 |
| 0.1.1 | 2026-09-11 | align spec-only 勘误 (1 个 quant-spec-auditor 覆盖 A/B/C + 主进程 D 组, 见 ALIGN_REPORT.md): ① Table 15 数字按 PDF 文本层订正 — Market CMM 年化 13.7% (原误 11.9%, 系 Table 1 Post-2003 列) / MDD −62.6% (原误 −53.2%, 系偏度行), Acc. CMM 18.3% (原误 13.7%); ② Table 10 α 跨列拼接订正; ③ seas_1_1an 应为月 t−12 自身收益 (P_{T−252}/P_{T−273}), 价格类窗口 273 → 274; ④ Market CMM 定义句归属订正 (论文未列明特征清单); ⑤ UNIVERSE 来源改为"论文未明示筛选"; ⑥ 补 M11 (标签/执行一日错位) 与组合口径美元中性说明; ⑦ A2 增 Table 1 Post-2003 平行锚并解释与 Table 7 的口径差异。 |
| 0.1.0 | 2026-09-11 | 立项。用户裁定: ① universe = us_abcm 最新轮宽域去退市公告门 (is_active ∧ 上市 ≥365 天), 形成期 ≥90% 有效 + 有效日内归一; ② r1 = Market CMM (26 个市场类特征), 会计特征留 r2; ③ 训练忠于论文: 首窗 10 年 (2000–2009) 扩窗、末 30% 月验证、每 2 年重估, 样本外 2010-01~2026-08; ④ 依赖报告 (GKX / JKP) 改为互联网核读, 附录级超参标 [借鉴值·待核]。主论文入文献池, 文献ID manual_20260911_129136。 |
