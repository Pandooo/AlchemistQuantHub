# SPEC — price_turbulence_hazard

> **用途**: 人与助理在动代码之前对齐逻辑的合约文件。
>
> **★ BaseFactor 注册字段 (必填, 与 factor.py 主类一一对应)**:
> - **factor_code**: `PRICE_TURBULENCE_HAZARD`
> - **factor_name**: `价格湍流转捩概率`
> - **author**: `panyue`
> - **version**: `0.2.0`
> - **category**: `other`
> - **market**: `CN_STOCK`
> - **frequency**: `D`
> - **description**: `估计平稳相对价格在未来20日进入高湍流状态的条件概率`
>
> **★ SPEC 独有字段 (BaseFactor 无)**:
> - **来源类型**: `self_built`
> - **来源报告**: `自研；湍流研究仅提供“稳定态—扰动—传导—耗散—转捩”的研究逻辑启发，不复刻流体方程`
> - **文献ID**: —
> - **因子族**: `PRICE_TURBULENCE`
> - **风格预分类**: `状态转捩 / 波动风险 / 价格坐标 / 市场微观结构`
> - **架构路径**: `multi_stage`
> - **架构依据**: `v0.2.0 纯市场重构：全部指标只用市场交易数据构建；L0-L3 子因子各自定义金融语义并独立过门控 G1-G4 后，再由月度更新的 GBDT 聚合输出连续严重度与20日转捩概率；子项未独立证成前不聚合`

---

## 1 来源

- **来源性质**: 自研。目标不是把 Navier–Stokes 方程逐项映射到股票，而是借用湍流研究的可证伪顺序：先定义普通状态的动力学，再检验外部扰动何时经由个体传导与脆弱状态被放大、何时被耗散。
- **用户原始定义 (v2, 2026-07-22)**:
  1. **纯市场约束**: 整个模型只使用市场交易数据；分析师一致预期、财务报表、机构持仓、公司事件全部移出模型（含特征、标签坐标、universe 过滤三处）。
  2. **价格锚**: 稳定价格坐标为股价对 60 日均值的相对偏离；`P_anchor = MA(P_adj, 60)`，`x = log(P_adj / P_anchor)`。
  3. **子项优先**: 先做子项研究，再做湍流模型；每个子项的金融市场语义定义清晰并独立验证后，才进入聚合。
  4. 市场扰动包括风格风向、风速和风速变化；个股扰动包括超大/大/中/小单资金流。
  5. 市场与个股脆弱性包括拥挤、杠杆、持仓与成交集中状态；个股历史风格暴露是冲击传导通道。
  6. 耗散候选包括交易吸收能力和残差均值回复。
  7. 价格湍流的原始定义为未来20日 `Std(P/P_anchor)`。
- **r1 → r2 修订依据**（详见 [[rounds/r2/ALIGN_FROM_R1|ALIGN_FROM_R1]]）:
  - r1 诊断标签分解证实 `Y_level=Std(P/P_e)` 的高预测 IC 主要来自 `P_e` 中一致预期 EPS 的未来修订（Y_level RankIC 0.417 → Y_rough 0.053，衰减 87%），命中 v0.1.7 §8.4 失败判定 #2 → 锚、标签、universe 三处去预期化。
  - r1 机制增量 M2−M1 / M3−M2 为负且分年不稳 → 深层机制未证成，r2 子项必须先独立过门控再聚合。
  - r1 收益分组呈倒 U（中间分位正、两端负）→ 非单调形态由 GBDT 自动捕捉，不再手工线性 schema。
- **研究区间**: 原始特征从 `2010-03-31` 开始用于初始训练；模型按月更新；本轮严格样本外 score、主要预测评价与次要收益回测区间统一为 `2018-01-02` 至 `2026-06-02`。`[数据妥协]` 原截止日 `2026-06-24`；待上游数据补齐后恢复，不改20日标签期限（延续 v0.1.7 记录）。
- **依赖报告**:

  | doc_id | 标题 | 依赖内容 | 影响章节 | 已读状态 |
  |---|---|---|---|---|
  | — | 无直接复现报告 | 湍流论文只作方法启发，不作为金融变量或参数的证据 | — | — |

- **暂停推进**: 否
- **暂停原因**: —
- **数据妥协记录**: `2026-07-21` 经用户明确批准，本轮 score/主要预测评价/次要收益回测截止日由 `2026-06-24` 缩至 `2026-06-02`；只缩评价区间，不缩 `turbulence_horizon=20`、训练历史、特征窗口或月度服务规则。
- **是否废弃**: 否
- **废弃原因**: —

### 1.1 实施边界

| 层级 | 本轮处理 | 不做的事 |
|---|---|---|
| L0–L3 子因子 | 纯市场锚、状态、扰动、承压/耗散子因子的独立构建与门控 | 不把变量按主观正负号手工加总；不为保层放宽门控 |
| L5 聚合 | 过门控子因子按 M0→M3 顺序聚合，GBDT 双 head | 子项未证成前不建聚合；不建手工 M3 交互清单 |
| 明确排除 | 一致预期/财务/机构持仓/公司事件等一切非市场数据 | 特征、标签坐标、universe 过滤三处同时排除 |
| 对照 | 历史湍流、普通20日收益波动率、60日均线乖离率(BIAS) | 不用对照的静默 fallback 代替主模型 |

---

## 2 经济逻辑

### 2.1 金融对象的自洽定义

对股票 `i` 与交易日 `t`，定义纯市场相对价格坐标：

\[
P^{anchor}_{i,t}=MA\big(P^{adj}_{i,\tau},\ \tau\in[t-60,\ t-1]\big),\qquad
q_{i,t}=\frac{P^{adj}_{i,t}}{P^{anchor}_{i,t}},\qquad
x_{i,t}=\log q_{i,t}.
\]

- MA 严格滞后 1 日：T 日锚只用 `[t-60, t-1]` 的复权收盘价，T 日价格不进入 T 日锚，防机械同日反馈。
- 使用**后复权价格**（`close × adj_factor`）：分红送转不制造伪偏离。
- `x` 即"股价对 60 日均值的相对偏离度"（对数形式 BIAS）。数学性质：`log(P/MA60)` ≈ log 价格的高通滤波分量，坐标天然剔除低频趋势；`Std(q)` 标签因此不含长期趋势与任何预期修订分量。
- 普通环境的局部动力学写为：

\[
\Delta x_{i,t}
=\alpha_{i,t-1}-\kappa_{i,t-1}x_{i,t-1}
+B_{i,t-1}^{\mathsf T}u^f_t+u^{flow}_{i,t}+\epsilon_{i,t}.
\]

`u^f` 与 `u^flow` 是相对过去信息的创新；`B` 是前定风格暴露（传导通道）；脆弱性是冲击前已存在的状态；`κ`、残差衰减和单位换手价格影响描述耗散。

### 2.2 层级与子项可证伪顺序

| 层 | 内容 | 要回答的问题 | 证成方式 |
|---|---|---|---|
| L0 | 纯市场锚与偏离坐标 | 坐标本身是否稳定、不退化为价格的复制？ | 锚窗口消融 + 共线性审计 |
| L1 | 状态子因子（过去湍流/状态分位） | 波动持续性单独能预测多少？ | 子因子门控 G1-G4 |
| L2 | 扰动子因子（风格传导/市场风/资金流） | 外部扰动是否有独立增量？ | 子因子门控 G1-G4 |
| L3 | 承压/耗散子因子（拥挤/杠杆/集中/耗散/吸收） | 相同扰动在不同承压条件下后果是否不同？ | 子因子门控 G1-G4 |
| L5 | 聚合 M0→M3（GBDT） | 过门控子项的层级增量是否样本外稳定？ | ΔAUC/ΔBrier bootstrap CI |

聚合 stage 定义：M0 = L0+L1 子因子集；M1 = M0 + L2；M2 = M1 + L3；M3 = M2 放开交互约束（GBDT 深度/交互限制消融）。只有过门控的子因子进入对应 stage；某子因子淘汰则 stage 特征集缩小，不为保层而保留。

### 2.3 因子方向与用途

- `PRICE_TURBULENCE_HAZARD` 高值表示未来20日从当前平稳状态进入价格湍流的概率更高，是风险因子，不预设能产生正收益 alpha。
- `PRICE_TURBULENCE_SEVERITY` 高值表示未来20日 `Std(P/P_anchor)` 的预测值更高。
- 标准收益回测只检验高风险是否对应较差风险调整后收益，属于次要诊断；主要有效性来自概率校准、事件识别和严重度预测。
- r1 证据（倒 U 收益分组）：转捩概率与事件率单调，但与收益非单调；收益诊断不反向修改概率定义。

### 2.4 失效条件

- MA60 锚与过去湍流高度共线，坐标退化为波动率的复制（锚消融显示窗口增大即失效）。
- 子因子门控大面积淘汰（L1-L3 存活 < 1/3），聚合失去输入基础。
- GBDT 聚合 OOS 表现显著低于其线性对照（相同特征/切分），说明非线性捕获的是噪声。
- 预测提升只来自过去波动率，聚合对 L1 单因子无稳定增量。
- 高概率只识别长期高波股票，不能识别由平稳到高波的转捩。

---

## 3 参数词汇表

| 参数 | 含义 | 单位 | 当前值 | 约束 | 来源 |
|---|---|---|---:|---:|---|
| `anchor_ma_window` | 价格锚均线窗口 | 交易日 | 主值 `60`；消融 `{20,60,120,250}` | `>0` | [用户决策 2026-07-22] 60日均值；消融预注册 |
| `anchor_lag` | 锚相对 T 的滞后 | 交易日 | `1` | `>=1` | [假设] 防机械同日反馈，沿用 r1 PE 中枢口径 |
| `turbulence_horizon` | 过去/未来湍流窗口 | 交易日 | `20` | `>1` | [用户定义] |
| `state_quantile_window` | 平稳/高湍流阈值历史窗口 | 交易日 | `756` | `>=504` | [假设] |
| `state_quantile_min_obs` | 状态阈值最少历史观测 | 交易日 | `504` | `<=state_quantile_window` | [假设] |
| `calm_quantile` | 当前属于风险集的平稳阈值 | 分位 | `0.70` | `(0,1)` | [假设] |
| `high_quantile` | 未来进入高湍流的阈值 | 分位 | `0.90` | `>calm_quantile` | [假设] |
| `style_exposure_lag` | 个股风格暴露滞后 | 交易日 | `1` | `>=1` | [假设] |
| `wind_ema_span` | 风格收益风向平滑跨度 | 交易日 | `5` | `>1` | [假设] |
| `wind_expectation_span` | 风格收益条件均值跨度 | 交易日 | `20` | `>wind_ema_span` | [假设] |
| `style_cov_window` | 风速标准化与相关状态窗口 | 交易日 | `60` | `>=40` | [假设] |
| `style_cov_min_obs` | 风速协方差与风格相关状态最少完整十维观测 | 交易日 | `40` | `<=style_cov_window` | [假设] |
| `wind_rotation_lag` | 风向旋转比较间隔 | 交易日 | `5` | `>0` | [假设] |
| `flow_baseline_window` | 分档资金流创新的稳健基线窗口 | 交易日 | `60` | `>=40` | [假设] |
| `flow_min_obs` | 资金流稳健标准化最少观测 | 交易日 | `40` | `<=flow_baseline_window` | [假设] |
| `turnover_short_window` | 当前个股/市场换手状态 | 交易日 | `5` | `>0` | [用户定义] |
| `turnover_rank_window` | 个股5日换手历史分位窗口 | 交易日 | `252` | `>=126` | [假设] |
| `turnover_rank_min_obs` | 个股换手分位最少历史观测 | 交易日 | `126` | `<=turnover_rank_window` | [假设] |
| `market_state_window` | 市场换手/集中度历史分位窗口 | 交易日 | `756` | `>=504` | [假设] |
| `market_state_min_obs` | 市场换手分位最少历史观测 | 交易日 | `504` | `<=market_state_window` | [假设] |
| `top_n_turnover` | 市场成交集中度头部股票数 | 只 | `50` | `>0` | [假设]；20/100消融 |
| `residual_ar_window` | 风格残差 AR(1) 耗散估计窗口 | 交易日 | `60` | `>=40` | [假设] |
| `residual_ar_min_obs` | 残差 AR 最少观测 | 交易日 | `40` | `<=residual_ar_window` | [假设] |
| `price_impact_window` | 单位换手残差价格冲击窗口 | 交易日 | `20` | `>=15` | [假设] |
| `model_train_window` | 每个服务月的训练历史 | 交易日 | `expanding`，起点 `2010-03-31`，初次拟合不少于1260日 | 不丢弃旧样本 | [用户确认] |
| `model_validation_window` | 月度 artifact 的时间块验证窗口 | 交易日 | `252` | `<已标注训练历史` | [假设] GBDT 超参/早停唯一依据 |
| `model_update_frequency` | 聚合模型参数更新频率 | — | `monthly` | 上月末拟合、下月整月服务 | [用户决策] |
| `label_purge_window` | 训练/验证及服务边界 purge | 交易日 | `20` | `>=turbulence_horizon` | [用户定义推导] |
| `training_anchor_stride` | 训练特征锚点抽样间隔 | 交易日 | `5` | `>=1` | [假设] |
| `gbdt_max_depth_grid` | GBDT 最大深度候选 | — | `{2,3,4}` | 仅过去验证块选择 | [假设] 浅树防过拟合 |
| `gbdt_learning_rate_grid` | GBDT 学习率候选 | — | `{0.01,0.05}` | 仅过去验证块选择 | [假设] |
| `gbdt_n_estimators_max` | GBDT 树数上限（早停） | 棵 | `2000` | 验证块早停 | [假设] |
| `gbdt_subsample` | GBDT 行子采样 | 比例 | `0.7` | `(0,1]` | [假设] |
| `gbdt_colsample` | GBDT 列子采样 | 比例 | `0.7` | `(0,1]` | [假设] |
| `gbdt_min_child_samples` | GBDT 叶最小样本 | 样本 | `200` | `>=50` | [假设] 防小叶过拟合 |
| `gbdt_lambda_l2` | GBDT L2 正则 | — | `1.0` | `>=0` | [假设] |
| `gbdt_early_stopping_rounds` | 早停耐心 | 轮 | `50` | 仅看验证块 | [假设] |
| `training_date_weighting` | 股票日样本权重 | — | `equal_date` | 每个交易日总权重相等 | [用户确认] |
| `min_listing_days` | 样本最短上市时间 | 交易日 | `120` | `>=0` | [假设] |
| `rebalance_period` | 次要收益回测持有/调仓间隔 | 交易日 | `20` | P13: T+1收盘成交 | [假设] |
| `oos_evaluation_end` | 本轮严格样本外共同截止日 | 日期 | `2026-06-02` | 不晚于未来20日标签完整的最后全局锚点 | [用户确认]+`[数据妥协]` |
| `std_ddof` | 所有状态/标签标准差自由度 | — | `0` | 固定 | [用户确认] |
| `quantile_interpolation` | 历史分位插值 | — | `linear` | 固定 | [用户确认] |

---

## 4 因子定义

### 4.1 L0 坐标层：纯市场锚与偏离

\[
P^{anchor}_{i,t}=MA_{60}\big(P^{adj}_{i,\tau}:\tau\in[t-60,t-1]\big),\qquad
x_{i,t}=\log\big(P^{adj}_{i,t}/P^{anchor}_{i,t}\big).
\]

- 复权价格 `P_adj = close × adj_factor`；窗口内有效观测 ≥ `ceil(2W/3)` 才输出，否则 NaN。
- 锚窗口消融 `{20,60,120,250}` 只替换 `anchor_ma_window`，其他特征、训练样本、标签与月度切分保持不变。
- `PT2_EQ_LOG_Q` 输出 `x`。
- **锚稳定性伴随特征**（由终端模型从 `x` 与锚序列推导，不单独注册因子）：
  1. `anchor_vol_60`：锚自身 60 日波动 `Std(Δlog P_anchor)`；
  2. `deviation_run`：`sign(x)` 连续同号天数（截断 ±60）；
  3. `deviation_pct`：`x` 相对自身过去 756 日的经验 CDF（严格先于 T，最少 504 观测）。
- 共线性审计：每个服务月记录 `corr(PAST_TURBULENCE, anchor_vol_60)`，>0.9 记警告，作为锚退化失效条件的判据。

### 4.2 L1 状态层

| 子因子 | 定义 | 金融语义 |
|---|---|---|
| `PT2_PAST_TURBULENCE` | `V_past = Std(q, [t-19,t])`，q 用 §4.1 锚 | 已实现相对波动，湍流持续性来源 |
| `PT2_STATE_PERCENTILE` | `V_past` 相对自身过去 756 个 `V_past` 的经验 CDF `mean(hist<=current)`，严格先于 T，最少 504 观测 | 当前状态在自身历史中的位置（risk_set 连续化） |

窗口 20 点完整才输出 `V_past`。

### 4.3 L2 扰动层

口径同 v0.1.7 §4.3/§4.4（全部为市场数据），仅改为子因子注册：

| 子因子 | 定义 | 金融语义 |
|---|---|---|
| `PT2_STYLE_TRANSMISSION` | `S_style = B(t-1)' u_f(t)`；`u_f = f_t - EWMA20(f)_{t-1}`，暴露滞后1日 | 市场风格创新经个股前定暴露的传导 |
| `PT2_WIND_SPEED` | `speed = sqrt(m' Σ⁺ m)`；`m=EWMA5(u_f)`，`Σ` 为 `u_f` 严格先于 T 的 60 日协方差（ddof=0，≥40 完整十维） | 市场风速，系统扰动强度 |
| `PT2_WIND_ROTATION` | `arccos(direction_t · direction_{t-5})/5`，`speed(t-5)` 按自身时点独立重算 | 市场风向旋转 |
| `PT2_FLOW_Z_XL/L/M/S` | `z_k = (g_k - median60(g_k)_{t-1}) / (1.4826·MAD60(g_k)_{t-1})`；`g_k=(Buy_k-Sell_k)/TurnoverValue` | 四档订单流异常，不作机构身份推断 |

- 风格残差 `e = r_adj - r_mkt - B(t-1)'f_t` 保留为中间计算因子 `PT2_STYLE_RESIDUAL_RETURN`（Damping/Impact 上游，不单独门控）；市场收益用 T-1 流通市值权重。
- `wind_acceleration` 作为 `PT2_WIND_SPEED` 的伴随特征（终端模型直接差分），不单独注册。

### 4.4 L3 承压/耗散层（每变量独立子因子）

| 子因子 | 定义 | 金融语义 | 形态预登记 |
|---|---|---|---|
| `PT2_STOCK_TURNOVER_CROWD` | 个股5日换手均值相对自身252个历史5日均值的经验CDF（严格先于T，≥126观测） | 个股交易拥挤=承压 | 倒 U 待验 |
| `PT2_MKT_TURNOVER_CROWD` | 市场 `sum(turnover)/sum(float_cap)` 5日均值相对756日历史经验CDF（≥504观测） | 系统拥挤 | 倒 U 待验 |
| `PT2_MARGIN_INTENSITY` | 个股 `total_balance/float_cap` + 缺失指示 | 杠杆状态 | 单调待验 |
| `PT2_TOPN_CONCENTRATION` | GILD 动态池成交额 Top50 之和/池总成交额（20/100 消融） | 资金集中度 | 单调待验 |
| `PT2_STYLE_SYNC` | 过去60日10风格相关矩阵最大特征值/10（含 T 的原始 f，≥40 完整十维） | 风格同步=系统耦合 | 单调待验 |
| `PT2_RESIDUAL_DAMPING` | `D = 1-clip(φ,0,0.99)`；残差 60 日含截距 AR(1)，≥40 成对观测 | 冲击消散速度，高=耗散强 | 预期单调负向 |
| `PT2_PRICE_IMPACT` | `median20(|e|/TurnoverFraction)`，换手非正为 NaN，≥15 有效 | 单位换手价格冲击，高=吸收弱 | 预期单调正向 |

市场两融强度（系统级 `sum(total_balance)/sum(float_cap)` 与覆盖比）作为 `PT2_MARGIN_INTENSITY` 的市场伴随特征由终端聚合时计算，不单独注册。

### 4.5 L4 标签层

主标签（纯市场坐标重算）：

\[
Y^{level}_{i,t}=Std\{q_{i,t+1},\ldots,q_{i,t+20}\}.
\]

- `PRICE_TURBULENCE_SEVERITY` 训练目标为 `log1p(Y_level)`，推理后 `expm1`。
- 诊断标签同锚重算：`Y_log / Y_rv / Y_trend / Y_rough`。
- **反向验证标签 `Y_anchor_cons`**：r1 一致预期锚 `log(P_e)` 的未来20日实现波动（仅评价脚本从 r1 冻结缓存重放，不进入任何 Factor 依赖）；纯市场模型对其 RankIC 应 ≈0，显著 ≠0 则存在隐性预期通道，须审计。
- 转捩事件：`RiskSet = 1[V_past <= Q70_hist]`，`Event = RiskSet · 1[Y_level > Q90_hist]`；阈值只用严格先于 T 的 756 个历史窗口（≥504，linear 插值）。不在风险集输出 NaN。
- 标签只存在于训练/评价脚本，不得成为任何 Factor 的 Dependency 或 `calc()` 输入。

### 4.6 L5 聚合层（GBDT 双 head）

- Severity 用 GBDT 回归（目标 `log1p(Y_level)`），Hazard 用 GBDT 二分类（目标 Event，输出概率）；两 head 独立训练、共享同一 stage 特征集，Hazard 不把预测 Severity 当输入。
- 估计器 `lightgbm.LGBMRegressor/LGBMClassifier`；超参网格见 §3，只在末 252 个有标签交易日的过去时间块验证上选择（Severity 比验证 MSE，Hazard 比验证 Brier）；早停只看验证块；选定后以全部可用训练段重拟合。
- **M3 语义**：M0/M1/M2 用 `interaction_constraints` 限制为层内主效应（或 max_depth=2 限定两两内层交互）；M3 放开约束。stage 嵌套样本集合同一 head 内固定。
- 每个服务月按当时 GILD PIT 动态池与可交易过滤重建样本；`label_cutoff <= train_asof < serving_start`，最后训练特征锚点与 `train_asof` 至少相隔 20 个交易日；训练锚固定全局网格 `position % 5 == 0`；每个交易日样本总权重相等。
- **可解释性审计**：每月 artifact 保存 gain 重要性与 top-10 特征偏依赖摘要；重要性集中度（top1 占比 >70%）记警告，回查是否重现 r1 M0 单因子主导。
- checkpoint manifest 字段同 r1（`train_asof/label_cutoff/serving_start/serving_end/symbol_universe_asof/feature_schema/spec_hash/code_hash/input_matrix_watermarks`），外加 GBDT 超参与早停轮数。
- `calc()` 纯推理；缺 artifact、服务月份不符、schema/hash 不符即报错，禁止任何 fallback。

### 4.7 子因子独立门控（G1-G4，用户 2026-07-22 确认全套）

每个 L1-L3 子因子独立 score + 独立回测 + 独立单因子评价，全过才进聚合候选：

| # | 门控 | 通过标准 |
|---|---|---|
| G1 | OOS 预测力 | 全期 \|RankIC(Y_level)\| ≥ 0.03 且 ≥6/9 个服务年同号；U/倒U 形态子因子改用十分位标签均值拟合优度（非线性形态 R² ≥ 0.5 且端点/中点方向与登记形态一致） |
| G2 | 十分位形态登记 | 明确登记为 单调/U/倒U/无形态；登记结果写入本 SPEC §4.2-4.4 对应行；"无形态"=淘汰 |
| G3 | 层内增量 | 加入所属 stage 后，该 stage 对上一 stage ΔAUC 或 ΔBrier 的日期块 bootstrap CI 不含 0（方向为正） |
| G4 | 覆盖率 | 有效截面 ≥ 当日 GILD 动态池的 60% |

任一子因子 G1/G2 不过 → 当场淘汰，不带入后续阶段；淘汰名单与理由写入 round 报告。

### 4.8 口径歧义消融

| 歧义点 | 备选方案 | 主方案 | 判定方式 | 来源 |
|---|---|---|---|---|
| 锚窗口 | `{20,60,120,250}` | 60 | 同一月度切分逐一重训，对比锚稳定性、共线性审计与 OOS；不按收益IC挑窗口 | [用户决策]+[预注册网格] |
| 状态阈值 | 个股历史分位 / 全市场时点分位 | 个股过去756日分位 | 转捩事件率、校准与长高波误判 | [假设] |
| Top-N | 20 / 50 / 100 | 50 | 只做预注册消融 | [假设] |
| 两融缺失 | 0 / 删除样本 / 缺失+覆盖指示 | 缺失+覆盖指示 | 覆盖漂移与OOS增量 | [本地数据约束] |
| 聚合估计器 | GBDT / 线性 Ridge-Logistic | GBDT | 同特征同切分对照，GBDT 须 OOS 不劣于线性 | [用户决策] |
| 非单调处理 | GBDT 自动 / 手工形态项 | GBDT 自动 | 十分位形态复验 | [用户决策] |

### 4.9 代码方向声明

| factor_code | 高值语义 | 因子内截面后处理 | 收益回测方向 |
|---|---|---|---|
| `PRICE_TURBULENCE_HAZARD` | 转捩概率高，风险高 | 无 | `low` |
| `PRICE_TURBULENCE_SEVERITY` | 未来相对价格波动高 | 无 | `low` |
| `PT2_*` 子因子 | 见 §4.1-4.4 各自语义 | 无 | 不预设 |

---

## 5 数据合约

### 5.1 Dependency 声明

| field | matrix_name | 最大 window | 频率 | PIT 口径 | 缺失处理 | 状态 |
|---|---|---:|---|---|---|---|
| `close` | `ricequant_cn_eq_stock_quote_1d_close` | 800 | D | ann=biz<=T | 不填充 | L2 HIT |
| `adj_factor` | `ricequant_cn_eq_stock_quote_1d_adj_factor` | 800 | D | ann=biz<=T | 不填充 | L2 HIT |
| `style_return` | `ricequant_cn_eq_market_risk_factor_return_1d` | 86 | D | ann=biz<=T | 任一核心风格缺失则相关特征NaN | L2 HIT |
| `style_*` (10列暴露) | `ricequant_cn_eq_stock_risk_style_1d_*` | 2 | D | 使用T-1 | 不填充 | L2 HIT |
| `buy/sell_{xl,l,m,s}` | `gild_cn_eq_stock_capflow_1d_*` | 61 | D | ann=biz<=T | 不填0 | L2 HIT |
| `turnover_value` | `ricequant_cn_eq_stock_quote_1d_total_turnover` | 800 | D | ann=biz<=T | 非正为NaN | L2 HIT |
| `turnover_rate` | `ricequant_cn_eq_stock_turnover_1d_today` | 257 | D | ann=biz<=T | 百分数值先除100 | L2 HIT |
| `circulation_a` | `ricequant_cn_eq_stock_shares_1d_circulation_a` | 800 | D | ann=biz<=T | 不填0 | L2 HIT |
| `margin_total` | `ricequant_cn_eq_stock_margin_1d_total_balance` | 757 | D | ann=biz<=T | 缺失保留并加指示 | L2 HIT |
| `industry_sw1` | `ricequant_cn_eq_stock_industry_sw1_firstindustrycode` | PIT state | D | ann_date<=T as-of | 不手工ffill | L2 HIT（仅行业分层报告） |
| `csi800/1000/2000_member` | `gild_cn_eq_stock_universe_1d_*_member` | full range | D | GILD `[indate,outdate)` PIT | 0/NaN均不在池 | L2 HIT |
| `suspended` | `ricequant_cn_eq_stock_quote_1d_suspended` | 1 | D/sparse | 当日行存在=停牌 | 缺失=未停牌 | L2 HIT |
| `is_st` | `ricequant_cn_cs_st` | 1 | D/sparse | 当日行存在=ST | 缺失=非ST | L2 HIT |
| `listed_date` | `ricequant_cn_cs_basicinfo_listed_date` | static | static | 字段本身可用 | 缺失剔除 | L2 HIT |
| `calendar` | `ricequant_cn_all_market_trading_calendar_1d_is_open` | range | D | 开市日列表 | — | L2 HIT |

**v0.2.0 删除的 r1 依赖**: `pe_ttm`、`con_eps_fy0/1/2`、`con_eps_type_fy0/1/2`、`con_eps_roll`（一致预期与估值数据全部移出模型）。`Y_anchor_cons` 反向验证标签只由评价脚本从 r1 冻结缓存重放，不恢复为 Dependency。

### 5.2 资格过滤声明

| mask 名 | 用途 | rule | applies_to | 备注 |
|---|---|---|---|---|
| `gild_csi_regime` | 历史时点结构股票池 | custom OR + date gate | train/infer/backtest | 2014-10-17前仅800；此日起加入1000；2023-08-11起再加2000；北交所恒剔除 |
| `not_st` | 剔除ST | not_true | train/infer/backtest | 稀疏缺失=非ST |
| `not_suspended` | 剔除停牌 | not_true | train/infer/backtest | 稀疏缺失=未停牌 |
| `listed_120d` | 剔除新股 | age_ge 120 trading days | train/infer/backtest | [假设] |
| `risk_set` | 只对平稳状态输出Hazard | `PT2_PAST_TURBULENCE <= Q70` | hazard | 不满足时输出NaN |

**v0.2.0 删除**: `valid_anchor`（有效一致预期过滤）——universe 不再依赖分析师覆盖，预期覆盖率大幅回升（r1 全期约 14%）。

### 5.3 样本覆盖

- 结构候选池为每期 GILD PIT 动态指数池（分段同 r1）；实际训练/推理截面 = `GILD动态池 ∩ 非北交所 ∩ 可交易过滤`。
- 两融缺失指示进入模型，但两融非空不作为资格条件。
- 初始扩展训练历史从 2010-03-31 开始；严格样本外 score/评价/回测 2018-01-02 至 2026-06-02（`[数据妥协]` 同 v0.1.7 记录）。

---

## 6 因子集声明

### 6.1 多因子清单

| 类名 | factor_code | 层 | 上游依赖 | 下游 | description |
|---|---|---|---|---|---|
| `Factor` (主) | `PRICE_TURBULENCE_HAZARD` | 终端 | 过门控子因子+月度artifact | 风险监控/回测 | 平稳条件下未来20日进入高湍流的概率 |
| `PriceTurbulenceSeverityFactor` | `PRICE_TURBULENCE_SEVERITY` | 终端 | 过门控子因子+月度artifact | 主因子/评价 | 未来20日Std(P/MA60)的非负预测 |
| `EquilibriumLogQFactor` | `PT2_EQ_LOG_Q` | L0 | close×adj_factor | L1/标签/聚合 | log(P/MA60) |
| `PastTurbulenceFactor` | `PT2_PAST_TURBULENCE` | L1 | PT2_EQ_LOG_Q | risk-set/聚合 | 过去20日Std(q) |
| `StatePercentileFactor` | `PT2_STATE_PERCENTILE` | L1 | PT2_PAST_TURBULENCE | 聚合 | V_past 历史经验CDF |
| `StyleTransmissionFactor` | `PT2_STYLE_TRANSMISSION` | L2 | 风格收益+T-1暴露 | 聚合 | B(t-1)'u_f(t) |
| `WindSpeedFactor` | `PT2_WIND_SPEED` | L2 | 风格收益 | 聚合 | 市场风速 |
| `WindRotationFactor` | `PT2_WIND_ROTATION` | L2 | 风格收益 | 聚合 | 风向旋转 |
| `FlowZXlFactor` 等×4 | `PT2_FLOW_Z_{XL,L,M,S}` | L2 | 八档资金流+成交额 | 聚合 | 四档订单流稳健创新 |
| `StockTurnoverCrowdFactor` | `PT2_STOCK_TURNOVER_CROWD` | L3 | 换手率 | 聚合 | 个股换手拥挤分位 |
| `MktTurnoverCrowdFactor` | `PT2_MKT_TURNOVER_CROWD` | L3 | 成交额+流通股本 | 聚合 | 市场换手拥挤分位 |
| `MarginIntensityFactor` | `PT2_MARGIN_INTENSITY` | L3 | 两融+流通市值 | 聚合 | 杠杆强度+缺失指示 |
| `TopnConcentrationFactor` | `PT2_TOPN_CONCENTRATION` | L3 | 成交额+GILD membership | 聚合 | Top50 成交集中度 |
| `StyleSyncFactor` | `PT2_STYLE_SYNC` | L3 | 风格收益 | 聚合 | 风格同步度 |
| `ResidualDampingFactor` | `PT2_RESIDUAL_DAMPING` | L3 | PT2_STYLE_RESIDUAL_RETURN | 聚合 | 残差耗散速度 |
| `PriceImpactFactor` | `PT2_PRICE_IMPACT` | L3 | 残差+换手率 | 聚合 | 单位换手价格冲击 |
| `StyleResidualReturnFactor` | `PT2_STYLE_RESIDUAL_RETURN` | 中间 | 复权收益+市场收益+风格 | Damping/Impact | 不单独门控 |

### 6.2 拓扑

```text
close×adj ─→ PT2_EQ_LOG_Q ─→ PT2_PAST_TURBULENCE ─→ PT2_STATE_PERCENTILE ─┐
风格收益+暴露 ─→ PT2_STYLE_TRANSMISSION / WIND_SPEED / WIND_ROTATION ──────┤
八档资金流 ─→ PT2_FLOW_Z_{XL,L,M,S} ───────────────────────────────────────┤
换手/两融/集中/同步 ─→ 4×L3 市场承压子因子 ────────────────────────────────┤
复权收益 ─→ PT2_STYLE_RESIDUAL_RETURN ─→ RESIDUAL_DAMPING / PRICE_IMPACT ──┤
                              （各子因子独立过 G1-G4 门控）                  ↓
              PRICE_TURBULENCE_SEVERITY    PRICE_TURBULENCE_HAZARD
                     （GBDT 双 head，stage M0→M3，无 stacking）
```

### 6.3 训练标签不是因子

`Y_level/Y_log/Y_rv/Y_trend/Y_rough/Y_anchor_cons/Event` 只由训练与评价 runner 生成，不注册 Factor、不落 matrix、不进入 `calc()`。

---

## 7 Backtest参数表

### 7.1 score 计算参数 (FactorRunner.run_many)

| 参数 | 当前值 | 来源 | 备注 |
|---|---:|---|---|
| `start` | `2018-01-02` | [用户决策] | 严格样本外回测起点 |
| `end` | `2026-06-02` | [用户确认]+`[数据妥协]` | 待数据补齐恢复 2026-06-24 |
| `universe` | `custom_gild_csi_history` | [用户决策] | 静态装载三指数历史成员并集，逐bar PIT 资格过滤 |
| `close_field` / `adj_factor_field` | 同 v0.1.7 | [本地数据] | — |

### 7.2 标准 Backtest 参数 (FactorScoreBacktestParams)

> 风险因子的次要收益诊断；主评价见 §7.5。除下表外沿用 v0.1.7 §7.2（`rebalance_mode=fixed_interval, rebalance_period=20, entry_lag=1, n_groups=10, direction=low, benchmark=equal_weight, standardize=rank_pct, winsorize 显式 no-op, 千1.5 单边 P13`）。

| 参数 | 当前值 | 备注 |
|---|---:|---|
| `universe` | `custom_gild_csi_history` | 与 score 一致；不再含预期过滤 |
| `min_listing_days` | `120` | — |
| `exclude_st / exclude_suspended` | `true` | — |

### 7.4 runtime / artifact inputs

| 参数 | 当前值 | 备注 |
|---|---|---|
| `training_mode` | `inference_only` | 训练由显式 runner 完成 |
| `runtime_env` | `local` | CPU GBDT，无 GPU/P14 触发 |
| `artifact_inputs` | `artifacts/monthly_v2/{serving_month}.pt` | v2 artifact 独立目录，不与 r1 混用 |
| `notes` | 缺失、月份或 manifest 不符即失败；禁止 fallback | fail-closed |

### 7.5 主要预测评价参数

本轮评价分两级：

| 级 | 对象 | 指标 | 切分 | 角色 |
|---|---|---|---|---|
| 子因子级 | 每个 L1-L3 子因子 | 分年 RankIC(Y_level) / 十分位标签均值形态 / 覆盖率 | 每服务年 OOS | G1/G2/G4 门控 |
| 聚合级 | Hazard / Severity 各 stage | ROC-AUC、PR-AUC、Brier Skill、校准斜率（logit 空间拟合）、十分位事件率；Pearson/Rank IC、MAE、R² | 每服务年 OOS | 主门控 |
| 机制增量 | M1−M0、M2−M1、M3−M2 | ΔAUC/ΔBrier/ΔRankIC 日期块 bootstrap | 同服务月同样本 | 条件增量门控 |
| 反向验证 | Severity/子因子 对 `Y_anchor_cons` | RankIC ≈ 0 | 全期 | 隐性预期通道审计 |
| 对照 | GBDT vs 线性（同特征同切分） | OOS 差值 | 全期 | 非线性证成 |

---

## 8 Backtest预期

### 8.1 主要预测预期（v0.2.0 重锚：标签接近 Y_rough 口径，预期远低于 r1 Y_level 量级）

| 指标 | 预期范围 | 异常线 | 来源/备注 |
|---|---:|---:|---|
| Hazard OOS ROC-AUC | `0.55 ~ 0.65` | `>0.72`先查前视 | [假设] 纯市场标签更难，预期下调 |
| Hazard Brier Skill | `0.01 ~ 0.08` | `<0`无概率增量 | [假设] |
| Hazard 校准斜率（logit 空间） | `0.80 ~ 1.20` | `<0.5或>1.5` | [评价修复] 低方差退化修复后口径 |
| Severity OOS RankIC(Y_level) | `0.04 ~ 0.15` | `>0.30`查泄漏 | [假设] 按 r1 Y_rough 0.053/Y_rv 0.133 量级锚定 |
| 子因子对 Y_anchor_cons RankIC | `≈0 (|IC|<0.03)` | 显著≠0 查隐性预期通道 | [反向验证] |
| M3−M2 ΔAUC | `>0` 且 CI 不含 0 | `<=0`不支持交互层 | [假设] GBDT 下交互以约束放开体现 |
| 月度方向稳定性 | 至少 `65%` 完整服务月 M3≥M2 | `<50%`不稳定 | [假设] |

### 8.2 次要收益回测预期

沿用 v0.1.7 §8.2（IC 0~2%、ICIR 0~0.5、多空年化 0~15%、Sharpe 0~1.2）；r1 证据提示收益形态倒 U，分组报告必须包含十分位全谱而非只报多空。

### 8.3 中间验证点

| 校验点 | 预期 | 失败含义 |
|---|---|---|
| V1 | `PT2_EQ_LOG_Q` 分红送转日前后无锚伪跳变（复权口径审计） | 复权因子未正确应用 |
| V2 | `PT2_STYLE_TRANSMISSION` 打乱 T-1 暴露后解释力显著下降 | 暴露时点/列对齐错误 |
| V3 | 四档资金流创新各自近中位0 | 单位/分档语义错误 |
| V4 | 每期 score 覆盖 = GILD动态池 ∩ 可交易过滤；覆盖率显著高于 r1 的 14% | universe 过滤实现错误 |
| V5 | 不在 risk-set 时 Hazard 为 NaN；在 risk-set 时值域 [0,1] | 事件定义错误 |
| V6 | 每个服务日只加载同月 v2 artifact | exact-month/PIT 失败 |
| V7 | 锚共线性审计 `corr(PAST_TURBULENCE, anchor_vol_60)` 分月记录，无持续 >0.9 | 锚退化 |

### 8.4 失败判定

满足任一条即不进入 standard：

1. 聚合对 L1 单因子（过去湍流）无稳定 OOS 增量，却仍以"湍流机制"命名结论；
2. 子因子门控存活率 < 1/3 仍强行聚合；
3. GBDT OOS 显著低于同切分线性对照，仍保留非线性结论；
4. checkpoint 时间线、股票池或 matrix 水位无法审计；
5. 缺 artifact 时存在任何静默语义 fallback；
6. 反向验证 `Y_anchor_cons` RankIC 显著≠0 且无法归因（隐性预期通道未封闭）。

---

## 9 前视偏差清单

- [ ] **锚滞后**: MA60 只使用 `[t-60, t-1]` 复权收盘价；T 日价格不进入 T 日锚。
- [ ] **复权口径**: 锚、q、标签全部用后复权价格（close×adj_factor），分红送转不制造伪偏离。
- [ ] **风格传导**: T 日风格收益只乘 T-1 暴露。
- [ ] **风格期望与协方差**: 条件均值与 Σ 只使用 T-1 及更早窗口。
- [ ] **市场聚合**: Top-N、市场换手和市场收益只用 T 日动态池与 T 日可见横截面；市场收益流通市值权重只取 T-1。
- [ ] **两融缺失**: 未报告不填0。
- [ ] **非市场数据隔离**: 任何一致预期/财务/事件字段不得出现在 Dependency、特征、标签坐标与 universe 过滤；`Y_anchor_cons` 只在评价脚本只读重放。
- [ ] **未来标签**: `t+1:t+20` 标签只在训练/评价 runner 生成。
- [ ] **标签尾部**: 评价截止不晚于未来20日标签完整的最后全局锚点（本轮 2026-06-02）。
- [ ] **状态阈值**: 分位阈值只使用严格先于 T 的历史窗口。
- [ ] **模型切分**: 训练/验证/服务至少 purge 20 交易日；GBDT 超参与早停只看过去验证块；禁止用未来全样本统计量做特征缩放或早停。
- [ ] **动态股票池**: 每月度 artifact 按当时 GILD PIT 动态池重建；不用当前成分回填。
- [ ] **artifact manifest**: `label_cutoff<=train_asof<serving_start`；服务月、schema、hash、水位全部一致才推理。
- [ ] **回测交易**: T0 出 score，T+1 收盘成交，单边费率 0.0015。
- [ ] **无 fallback**: 缺 checkpoint/schema 不符直接失败。

---

## 历史经验

| 经验条目 | 注入位置 | 本项目约束 |
|---|---|---|
| `pt_severity_rankic_leakage_check_pending` | 1 / 4.5 / 8.4 | 过优异常线纪律；r2 反向验证 Y_anchor_cons 替代 r1 泄漏审计 |
| `pt_m3_mechanism_negative_increment` | 2.2 / 4.6 | 深层机制未证成不聚合；子项门控先行 |
| `pt_calibration_slope_low_variance_degeneracy` | 8.1 | 校准斜率改 logit 空间拟合 |
| `pt_risk_factor_dual_layer_evaluation` | 7.5 / 8 | 收益诊断与预测门控双层，不互相替代 |
| `pt_multistage_warmup_layer` | 6 / 7.1 | 中间层 score 预热窗口由 construct smoke 的 factor_run_starts 决定 |
| `pt_multistage_execution_calendar_truncation` | 7.1 | factor score 依赖只读已有文件，预热层不进入评价窗口 |
| `ml_factor_dynamic_universe` | 4.6 / 5.3 | 每次更新重建 PIT 股票池 |
| `ml_checkpoint_manifest_audit` | 4.6 | checkpoint 记录完整时间线 |
| `ml_factor_feature_label_contract` | 4.5 / 6.3 | 标签只在训练评价通道 |
| `ml_factor_train_inference_boundary` | 4.6 / 7.4 | calc 纯推理，缺 artifact 不训练不降级 |
| `ml_train_val_overfit_monitor` | 4.6 / 8.4 | GBDT 必须 train/val 对照早停，防容量过拟合 |

> 检索记录: `ExperienceStore(pipeline=auto-factor-replicate)`, `user=panyue`, `phase=spec`, `cross_user=True`；r1 沉淀 7 条全部继承。

---

## 确认前冻结项

本 SPEC v0.2.0 为 r2 重构版，继承 v0.1.7 全部已冻结口径（GILD 动态池分段、T-1 流通市值权重、日期等权、purge 20、月度 exact-month artifact、无 fallback），并记录 2026-07-22 用户三项新决策：①纯市场数据重构——锚改为股价对 MA60 均线偏离（严格滞后1日、后复权），一致预期/估值数据从特征、标签坐标、universe 过滤三处同时移出；②子项优先——L0-L3 子因子独立过门控 G1-G4（分年预测力/十分位形态登记/层内增量/覆盖率），全部通过才进入聚合，淘汰即弃；③聚合估计器改为 GAM/GBDT——非单调形态自动捕捉，超参与早停只看过去验证块，并保留同切分线性对照证成非线性。评价预期按 r1 Y_rough 量级重锚。执行顺序固定为：SPEC 确认 → L0 锚+标签重建（含锚窗口消融）→ L1 子因子门控 → L2 扰动子因子门控 → L3 承压子因子门控 → L5 聚合 M0→M3 → 主预测评价 → align → 经验沉淀。标准化入库另设人工检查点。
