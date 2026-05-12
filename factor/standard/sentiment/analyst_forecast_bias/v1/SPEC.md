# SPEC — analyst_forecast_bias

> **用途**：人与助理在动代码之前对齐逻辑的"合约文件"。
>
> **★ BaseFactor 注册字段 (必填, 与 factor.py Factor 类一一对应)**:
> - **factor_code**: `ANALYST_FORECAST_BIAS`
> - **factor_name**: `分析师一致预期偏差(基本面模型)`
> - **author**: `panyue`
> - **version**: `0.1.0`
> - **category**: `other`
> - **market**: `CN_STOCK`
> - **frequency**: `M`
> - **description**: `用 EP_SQ/Growth_Ltg/EPS_FY0_CV/EPS_FY0_R1M 月度截面回归估计分析师 EPS 一致预期相对实际盈利的事前偏差`
>
> **★ SPEC 独有字段**:
> - **来源类型**: `research_replication`
> - **来源报告**: `猎金系列之三十一：分析师一致预期偏差研究 (兴业证券, 2018-12-20)`
> - **文献ID**: `manual_20260331_b5036e`
> - **因子族**: `xyzq_liejin_series` (兴业证券猎金系列)

---

## 0. 来源

- **报告标题**: 猎金系列之三十一：分析师一致预期偏差研究
- **中文名**: 分析师一致预期偏差
- **文献ID**: `manual_20260331_b5036e`
- **作者/机构**: 周靖明 / 任瞳 / 徐寅, 兴业证券经济与金融研究院
- **地址**: `.data/literature/docs/manual/猎金系列之三十一：分析师一致预期偏差研究.pdf`
- **复现起止时间**: 2007-12-31 ~ 2018-09-30 (基本面模型, 原文区间) / 2010-12-31 ~ 2018-09-30 (时序模型, 原文区间)
- **实际可复现区间**: 2011-12-31 ~ 2018-09-30 (基本面模型, 受 D4 EPS_FY0_CV raw 起点 2011-01 限制) / 2011-12-31 ~ 2018-09-30 (时序模型, 受 D1 con_eps matrix 起点 + N=5 历史回望共同限制) — 详见 §5.6
- **关键章节摘录**:
  - 第3页 (§2): `ConsensusError = (EPS_FY0 − Actual_EPS) / |Actual_EPS|`, 全样本 203793 条, 平均绝对偏差 131.53%, T 统计量 25.11
  - 第4页 (表1): 全样本统计区间 2006-05 ~ 2018-04; 乐观样本占比 75.76%, 偏差均值 165.31%; 悲观样本占比 24.24% (原文正文笔误写 25.24%, 数学正解 = 49407/203793 = 24.24%), 偏差均值 -25.96%
  - 第6页 (图4): 大幅低估 (FE < -10%) 年报后 60D 累积超额 ≥ +1.5%; 大幅高估 (FE > 10%) 累积超额 ≤ -1.0%
  - 第8页 (§4.2): 时序模型 `FE_{i,j,t} = (1/N) · Σ_{s=1..N} FE_{i,j-s,t}`, N=5, 测试 2010-12 ~ 2018-09
  - 第12页 (§4.3 公式): 基本面回归 `FE_i = α_t + β₁·EP_SQ + β₂·EPS_FY0_CV + β₃·Growth_Ltg + β₄·EPS_FY0_R1M + ε_i` (变量顺序按原文表11 排列: EP_SQ / CV / Growth / R1M)
  - 第13页 (表11, 回归系数): R²=0.1401, β₁(EP_SQ)=-0.2050 (t=-25.72), β₂(CV)=0.1461 (t=22.68), β₃(Growth)=0.0510 (t=8.61), β₄(R1M)=-0.0802 (t=-9.27); 表10 为变量定义表 (本 SPEC §2.2 已引用)
  - 第10页 (表6): 时序中性化 IC=1.26% / IR=0.25 / t=2.44 / 多空年化 3.90% / Sharpe 0.70
  - 第15页 (表14): 基本面中性化 IC=4.23% / IR=0.66 / t=7.55 / 多空年化 15.29% / Sharpe 1.78 / 最大回撤 8.88%
- **暂停推进**: 否
- **暂停原因**: —
- **是否废弃**: 否
- **废弃原因**: —

---

## 1. 经济逻辑

**市场低效来源**: 分析师对 A 股盈利预期系统性偏乐观 — 全样本平均偏差 +118.94%, 75.76% 样本为乐观预测 (📖 p3-4 §2). 该偏差并非随机, 而是与公司基本面 (估值/成长/预期分歧/预期变化) 系统性相关, 可被事前建模。

**为何持续**:
1. **委托代理冲突**: 分析师为维护与上市公司及客户关系, 在公开信息有限时倾向乐观估计以避免开罪 (📖 p13 脚注 3 — 引用 Bradshaw 2016 论文)
2. **认知偏差与分歧加成**: 当 EPS 一致预期分歧度高 (CV 大) 时, 分析师参考的客观信息更少, 更多注入主观判断, 偏差越大 (📖 p13)
3. **成长股高估**: 分析师对高成长预期 (Growth_Ltg 大) 公司给出更乐观估值, 偏离实际更远 (📖 p13)
4. **未被定价的"惯性"**: 历史偏差对未来偏差有预测力 — 时序模型 N=5 年移动均值仍带 0.99% IC (📖 p8 表4)

**何时失效**:
- 分析师覆盖度过低: 一致预期由少数分析师组成, 离散度无意义
- 实际 EPS 接近 0: ConsensusError 分母趋零导致数值爆炸 (📖 p4 表1 最大值 2784%)
- 市场风格剧变: 基本面回归系数滚动估计 — 极端行情下系数稳定性下降 (📖 p17 模型稳健性)

**为何可被市场利用 (事件驱动验证)** (📖 p6 §3 + 图4):
- 事件研究表明: 大幅低估 (FE < -10%) 个股在年报公布日后 60 交易日累积超额收益 ≥ +1.5%; 大幅高估 (FE > 10%) 个股累积超额 ≤ -1.0% — 说明市场对预测偏差的消化存在显著滞后 (60 日窗口仍有定价修正), 偏差因子可被事件驱动策略利用
- 这是偏差**有利可图**的事后证据, 与本因子事前建模的核心动机直接挂钩

**偏差的周期性 (时序模型核心前提)** (📖 p5 图2):
- 全 A 预测偏差的均值/中位数时间序列呈现明显周期性 — 随年报披露日临近 (1-4 月), 偏差逐渐变小; 披露季结束后偏差再次扩大
- 时序模型 `FE_pred = (1/N) · Σ FE(j-s, t)` 取过去 N 年**同月份** FE 的均值, 正是利用此周期性 — 若无该周期性, 历史 FE 对未来无预测力

**行业间偏差异质性 (中性化经济动机)** (📖 p5 图3):
- 不同行业分析师预测偏差差异显著: 有色金属/钢铁/农林牧渔等行业偏乐观 (高估); 商贸零售/医药/银行等偏悲观 (低估)
- 因此对原始因子做行业中性化处理 — 移除行业系统性差异, 保留行业内的相对偏差信息

---

## 2. 参数词汇表

### 2.1 因子与样本参数

| 参数 | 单位 | 含义 | 当前值 | 约束 | 出处 |
|------|------|------|--------|------|------|
| `lookback_years` | 年 | 时序模型同月偏差均值的回溯年数 | 5 | >0 | 📖 p8 §4.2 |
| `regress_window_years` | 年 | 基本面回归系数滚动平均窗口 | 3 | >0 | 📖 p17 模型稳健性 |
| `report_freq` | — | 因子值刷新与调仓频率 | 月度 (M) | enum{D,W,M,Q,Y} | 📖 p4 图2 / p8 §4.2 |
| `rebal_period` | — | 调仓周期 (与刷新同步) | 月度 | 与 report_freq 一致 | 📖 p8 §4.2 |
| `universe_refresh` | — | 品种筛选更新周期 | 月度 | — | [假设] 与调仓同步, 原文未明确 |
| `cash_rebalance` | — | 资金再平衡周期 | 月度 | — | [假设] 与调仓同步, 原文未明确 |
| `min_list_days` | 日 | 上市最短天数 (剔新股) | 180 | >0 | [假设] A 股标准, 原文未指定 |
| `min_data_years` | 年 | 单股至少含 N 年历史偏差才进入时序模型 (严格语义: 满 N 个历史样本才计算均值, 不足则该股当月不入样本) | 5 | = lookback_years | [假设] N=5 时严格 5 个历史样本; 原文 p8 仅给 N=5 未明示最小样本数, 此处选严格语义 |
| `winsorize_q` | 分位 | 横截面去极值分位 | 0.01 / 0.99 | — | [假设] 行业标准 1% 双侧, 原文未指定 |
| `neut_industry_level` | — | 行业中性化粒度 | 中信一级 (zx1) | enum{zx1, sw1} | [假设] 原文仅说"行业中性化", A 股研报默认中信一级 |
| `neut_market_cap_log` | bool | 市值中性化时取对数 | True | — | [假设] 标准做法, 原文未明确 |
| `n_groups` | 组 | 分位数组合数 | 10 | >1 | 📖 p7 表3 (0..9 共 10 组) |
| `benchmark` | — | 多头超额基准 | 万得全A (881001.WI) | — | 📖 p6 §3 + p7 表3 |
| `min_actual_eps_abs` | 元 | 实际 EPS 绝对值下限 (避免分母趋 0) | 0.01 | >0 | [假设] 原文未明确; 全样本最大值 2784% 说明原文未严格过滤. **双模式使用范围**: A1 锚点对账阶段 disable 过滤 (与原文 §4.3 锚点 A1 对齐); 因子值计算阶段 enable 过滤 (防极值污染回归). 详见 §6 [10] |
| `start_date_repro` | 日期 | 因子值复现起点 (FactorRunner.run 入参) | `2011-12-01` | YYYY-MM-DD | 📖 + 修正: r3 起点 = max(wind raw 2005-01, gild raw 1990-12) + LOOKBACK_DAYS (1512 ≈ 6 年) = 2011-01. 原研报区间 2007-12 起, 但受 wind 同源数据 + 6 年 lookback 约束, 实际可复现 2011-12 起 (≈ 82 月, 63% 原文样本量). r2 历史起点 2016-01 是 [假设] 基于 gild .md 错误硬编码 "2010-01", 已修正 |
| `weight_scheme` | — | 分组组合权重方案 | equal (等权) | enum{equal,mv_weighted} | [假设, 原文未明示但分组等权是 A 股研报默认做法; SPEC §4.2 多空 / 多头超额计算均隐含等权] |
| `end_date_repro` | 日期 | 因子值复现截止 (FactorRunner.run 入参) | `2018-09-30` | YYYY-MM-DD | 📖 p8 §4.2 + p13-14 §4.3 (原文测试区间截止) |

### 2.2 基本面模型回归特征 (4 个)

| 特征 | 单位 | 含义 | 计算 | 出处 |
|------|------|------|------|------|
| `EP_SQ` | 1 | 最近单季度净利润 (不含少数股东损益) / 总市值 | NP_q / TotalMV (T 月末快照) | 📖 p12-13 表10 |
| `Growth_Ltg` | 1 | (FY1 一致预期 EPS) / (FY0 一致预期 EPS) - 1 | con_eps_fy1 / con_eps_fy0 - 1 | 📖 p13 表10 |
| `EPS_FY0_CV` | 1 | FY0 一致预期 EPS 标准差 / \|一致预期 EPS\| | con_eps_std / abs(con_eps) | 📖 p13 表10 |
| `EPS_FY0_R1M` | 1 | FY0 一致预期 EPS 过去 20 个交易日的变化率 | (con_eps_t - con_eps_{t-20D}) / abs(con_eps_{t-20D}) | 📖 p13 表10 |

> **回归前标准化**: 所有 4 个特征 + 标签 (FE) 在每月截面上做**分位数变化标准化** (即按截面 rank 转 [0, 1] 区间) 📖 p13 末尾.

---

## 3. 信号定义

### 3.1 事后偏差 ConsensusError (FE, 标签变量)

**定义** (📖 p3 §2):

```
FE(i, j) = (EPS_FY0(i, j) − Actual_EPS(i, j)) / |Actual_EPS(i, j)|
```

其中:
- `i` = 股票
- `j` = 财报年度 (例如 2017 年报)
- `EPS_FY0(i, j)` = 在 j 年度年报披露前最近一个月末, 分析师对 j 年度 EPS 的一致预期 (FY0 in IBES 语言)
- `Actual_EPS(i, j)` = j 年度年报披露的实际 EPS

**FE 的索引方法**:
- 每个 (股票, 财报年度) 一个 FE 值, 在年报公告后该 FE 才可知
- 用于事后回测时, 该 FE 与 j 年报披露日**之后**的收益对齐 (📖 p6 §3 事件研究)
- 用于事前模型训练时, 在 t 月末用该股票对应"最近已可得 FE" (即上一年同月份的 FE) 作为标签 (📖 p12 第2段)

**关键时序约束**:
- 计算 FE 用的 `EPS_FY0(i, j)` 必须取自 j 年年报披露**前**的预期 (即"对应年度即将披露年报"前的最新月末预期)
- 若 j 年年报披露日为 2018-04-30, 则 EPS_FY0(i, 2017) 取自 2017-12-31 或更早, 具体取 j 年年报披露月前最近一个月末

### 3.2 基本面模型 — 月度截面回归预测 FE (主因子, 类名 `Factor`)

**回归方程** (📖 p12 公式):

```
FE(i, t) = α_t + β₁(t)·EP_SQ(i, t) + β₂(t)·EPS_FY0_CV(i, t) + β₃(t)·Growth_Ltg(i, t) + β₄(t)·EPS_FY0_R1M(i, t) + ε(i, t)
```

**训练 (步骤拆分, factor.py calc 一一对应)**:
- **步骤 1 — 截面对齐**: 在 t 月末用上一年同月份 (t - 12M) 的基本面指标作为 X, 与该时点最近预测年度的事后 FE 作为 y (📖 p12 第2段)
- **步骤 2 — 缺失值过滤 (NaN 行)**: 4 个 X 特征中**任一**缺失的股票当月**排除** (dropna), 不参与训练 + 预测; 严禁 ffill/bfill 跨股填充 (此条覆盖 §6 [9] backfill 风险)
- **步骤 3 — 标准化**: 4 个 X 特征 + y 都做截面分位数变化标准化 (cross-sectional rank → [0, 1]); 标准化在 dropna 之后做, 保证 rank 计算无 NaN 干扰
- **步骤 4 — 横截面 OLS**: 对每个 t-12M 截面, 拟合 OLS 得单期回归系数 β_single(t-12M)

**稳健性增强 — 滚动平均 β** (📖 p17 第1段):
- **步骤 5 — 同月份滚动均值**: 取过去 `regress_window_years` = 3 年同月份 (即 (t-12M), (t-24M), (t-36M) 三个截面) 的 β_single 的样本均值 = β_avg(t)
- **步骤 5 关键 walk-forward 约束**: β_avg(t) 的 3 个 β_single 必须**全部** ≤ t-12M, 不含 t 时点信息 (避免 §6 [3] 横截面前视)

**预测 (步骤 6)**:
- 在 t 月末用 t 时点的基本面指标 X_t (做同样的 dropna + rank 标准化处理) 乘 β_avg(t) 得到 FE_pred(t) 作为对未来 1 年 FE 的事前估计
- 因子值 = `-FE_pred` (即 `signal_main = -FE_pred(i, t)`), 大值 = 低估 = 多头

### 3.3 时序模型 — 历史同月偏差均值 (对照因子, 类名 `Factor2`)

**公式** (📖 p8 §4.2):

```
FE_pred(i, j, t) = (1 / N) · Σ_{s=1..N} FE(i, j-s, t)
```

其中:
- `j` = 当前年度 (即 t 时点最近一个 j, 通常未披露年报)
- `t` = 月份
- `FE(i, j-s, t)` = 股票 i 在历史第 (j-s) 年同 t 月份的事后 FE (从 j-s 年的 EPS_FY0 与 actual_EPS 算得)
- `N` = `lookback_years` = 5

**实现**:
- 在 t 月末, 对每只股票, 取过去 N 年中"年报披露后"的同月份 FE, 求均值
- 单股至少有 `min_data_years` = N 个历史样本才可估计
- 因子值 `signal_ts = -FE_pred_ts(i, t)`, 大值 = 低估 = 多头

### 3.4 中性化处理 (两因子共用, 后置)

对原始 `signal_main` / `signal_ts` 在每个月截面上:
1. **去极值** [假设, 原文未描述, A 股行业惯例 ±1%/99% 双侧]: 1%/99% 分位 winsorize — 若 align(full) 发现 IC 漂移可关闭做对照
2. **行业中性化** [假设, 原文 p10/p14 仅说"行业中性化"未指定体系]: 按中信一级 (zx1) 行业组内 demean — **关键决策点**: 原文 Wind 数据源默认申万一级 (sw1), 切到中信存在 ±10~20% IC 漂移风险. align(full) 阶段建议两套各跑一次对比
3. **市值中性化** [假设, 原文仅说"市值中性化", log 处理为 A 股行业惯例]: 与 log(总市值) 单变量回归取残差

可选三步串联或按论文"行业 + 市值同时中性化" → 行业一级 dummy + log(总市值) 联合 OLS 取残差 (推荐). 实现见 §5 数据合约 + 算子 `INDUSTRY_NEUTRALIZE` + `MARKET_CAP_NEUTRALIZE`.

#### 3.4.1 r1 实施约束 (★ 重要: 受 quant_core 当前能力限制)

**r1 实际实现** (factor.py 中): 仅做 winsorize + log(totalmv) 单变量回归取残差, **不**做行业中性化.

**根因**: 行业成分数据 zx1 以 OTV 形态 (index=调整日, columns=股票, value=行业代码) 存储 — 这是**节省资源的稀疏存储**, 只存"行业调整事件"行 (~21 行/3 年), 不冗余存每日成分关系. **消费需求方面**, 多数因子需要日频 dense one-hot dummy 矩阵 (调整日 × 行业 × 股票 → 1/0), 这是消费层的"按需展开"职责, 不是存储层缺陷.

当前问题: `quant_core.factor.execute_factor` 的 `common_idx` 求 dependency 字段 index 交集时, 稀疏 OTV zx1 把交集从 732 干到 34 → 训练截面 OLS 拿不到足够数据.

**quant_core 改进路径** (用户已确认):
1. **MatrixAdapter.get_matrix** 加 `as_industry_dummy=True` 参数 — 拿到稀疏 OTV 后**按需展开**为 OOTV one-hot dummy (column=MultiIndex(industry, stock), value=1.0), 同时 reindex+ffill 到目标日历. 存储不变.
2. **Dependency** 加 `as_industry_dummy=True` 字段 — 让 Factor.calc 通过 dependency 声明拿到 OOTV dense dummy.
3. **Factor.calc**: 通过 OOTV dummy 做行业 dummy 中性化 (无需手动 reindex/ffill).

**r1 → r2 迁移计划**: quant_core 改进完成 + zx1 重 build OOTV 后, 回 construct 创建 r2 加 zx1 dependency 跑完整中性化版本. r1 backtest 结果作为"无行业中性化"的 baseline, 与 r2 完整版对比量化行业中性化的贡献.

**对 §4.2 预期对账影响**: r1 IC/IR 预期与 SPEC §4.2 表(中性化基本面)有偏差 — 仅相当于"中性化前"的部分结果, 接近原始全 A IC 3.63% / IR 0.29 (📖 p14 表12); align(r1) 应使用此对账标尺, 不应与"中性化后" IC=4.23% 直接比对.

### 3.5 代码方向声明 (实现时必须显式)

> 与 quant_core 默认对齐, 避免 pd.qcut 升序陷阱.

| 项 | SPEC 语义 | quant_core 默认 | 实现 |
|---|---|---|---|
| 因子值方向 | 大值 = 低估 = 多头 | 大值 = 多头 (升序 qcut 中组 9) | `signal = -FE_pred`. 若直接用 `FE_pred` 排序, runner 输出的 long_short 收益会反号. |
| 分组方向 | 组 9 = 多头 (最大), 组 0 = 空头 (最小) | 与 quant_core 升序 qcut 一致 | 无需翻转, 默认 `pd.qcut(signal, 10, labels=False)` 即组 9 = 多头 |
| 未来收益对齐 | T 月末 signal → T+1 月收益 | 实现需 `returns.shift(-1)` 后 corr | `returns_next = close.pct_change().shift(-1)` 后取 corr |
| 标准化方向 | 分位数变化 = cross-sectional rank → [0, 1] (升序) | pandas `rank(pct=True)` 升序 | `X_std = X.rank(pct=True)`, 不取负 |

> **历史教训**: analyst_forecast_bias r1 因 SPEC §3 未明示方向 → factor.py 用 `pd.qcut(FE_pred, 10)` 默认升序 → 组 0 是高估 (FE 大) 而非低估 → 多空 spread 算反 → backtest 才发现.

---

## 4. 回测预期

### 4.1 主区间 + 频率

- **基本面模型** (主因子): 原文测试区间 2007-12-31 ~ 2018-09-30, 月频换仓 (注: 受 D4 raw 起点 2011-01 限制, 实际可复现区间 2011-12 ~ 2018-09, 详见 §5.6)
- **时序模型** (对照): 原文测试区间 2010-12-31 ~ 2018-09-30, 月频换仓 (实际可复现区间 2011-12 ~ 2018-09, 详见 §5.6)
- **基准**: 万得全A 指数 (881001.WI) — 复现实现时若无该指数 matrix, 用 gild `cn_eq_index_quote_zz_all_close` 中证全指代理
- **费用/滑点假设** [假设, 原文未提及]: 回测费率 = 0, 滑点 = 0 (与原文同样未设置). 若与实务对账需添加费率, 应记在版本历史

### 4.2 预期 IC / IR / 年化收益 / Sharpe / 回撤

#### 基本面模型 (主, 类名 `Factor`) — 中性化后全 A

| 指标 | 预期值 (📖 p15 表14-15) | 容忍范围 |
|------|--------|----------|
| 月度 IC 均值 | 4.23% | 3.0% ~ 6.0% |
| IC IR | 0.66 | 0.5 ~ 0.85 |
| t 统计量 | 7.55 | >5 |
| 多空年化收益 | 15.29% | 10% ~ 20% |
| 多空 Sharpe | 1.78 | 1.4 ~ 2.2 |
| 最大回撤 | 8.88% | <12% |
| 多头组合 (原文组 0 / 实现组 9) 年化超额 | 8.68% | 5% ~ 12% |
| 空头组合 (原文组 9 / 实现组 0) 年化超额 | -6.09% | -8% ~ -4% |
| 多头 IR | 1.39 | >1.0 |

> **组号方向说明**: 原文表 15 中"组 0 = FE 最小 = 低估 = 多头". SPEC 因子值取 `signal = -FE_pred`, 经 quant_core 升序 qcut 后**实现组 9 对应原文组 0** (多头). 下方所有"组 N"表述均为 **实现代码方向** (取负后), 锚点 A3 在原文方向下注明。

#### 时序模型 (对照, 类名 `Factor2`) — 中性化后全 A

| 指标 | 预期值 (📖 p10 表6-7) | 容忍范围 |
|------|--------|----------|
| 月度 IC 均值 | 1.26% | 0.8% ~ 2.0% |
| IC IR | 0.25 | 0.15 ~ 0.4 |
| 多空年化收益 | 3.90% | 1% ~ 6% |
| 多空 Sharpe | 0.70 | 0.4 ~ 1.0 |
| t 统计量 | 2.44 | >2.0 |
| 多头组合 (原文组 0 / 实现组 9) 年化超额 | 1.10% | 0.5% ~ 2% |
| 多头 IR | 0.36 | >0.2 |
| 空头组合 (原文组 9 / 实现组 0) 年化超额 | -2.90% | -4% ~ -1.5% |
| 空头 IR | -0.69 | < -0.4 |

### 4.3 中间验证锚点

> 锚点用于 align(full) 阶段对账, construct/backtest 阶段不做强行 stop.

#### 锚点索引表

| 锚点 ID | 名称 | 验证阶段 | 出处 | 容忍范围 |
|---------|------|---------|------|---------|
| **A1** | 事后偏差全样本统计 | align(full) FE 计算完 | 📖 p4 表1 | ±30% (数据源切换预期漂移) |
| **A2** | 基本面回归系数 | align(full) FactorRunner 完成后 | 📖 p13 表11 | 系数 ±25%, t 值 ±50% |
| **A3** | 完美预测因子选股效果 | align(full) Pre-flight | 📖 p7 表2-3 | IC ±20%, IR ±30%, Sharpe ±30% |
| **A4** | 子样本回测 (沪深300/中证500) | align(full) 子样本回测后 | 📖 p16-17 表16-17 | IC ±30%, Sharpe ±35% |

#### A1: 事后偏差全样本统计 📖 p4 表1

**验证阶段**: align(full) — 在 FE 计算完成后, 对全样本统计基础描述统计量
**对齐口径**: 样本 = 2006-05 ~ 2018-04 全 A 月末 (EPS_FY0, Actual_EPS) 配对; FE = (EPS_FY0 - Actual_EPS) / |Actual_EPS|
**容忍范围**: ±30% (数据源切换 wind→gogoal 预期带 ±10~30% 漂移)

| 统计指标 | 全样本 | 乐观样本 | 悲观样本 |
|---------|--------|---------|----------|
| 样本数 | 203793 | 154386 (75.76%) | 49407 (24.24%) |
| 平均绝对偏差 | 131.53% | — | — |
| 平均值 | 118.94% | 165.31% | -25.96% |
| 标准差 | 21.39 | 24.54 | 1.04 |
| 中位数 | 0.19 | 0.38 | -0.11 |
| 最大值 | 2784.29 | 2784.29 | 0.00 |
| 最小值 | -51.00 | 0.00 | -51.00 |
| T 检验统计量 | 25.11 | — | — |

**对比方法**: 用 FE 矩阵的 stack 全样本计算上述 8 个统计量, 与表对比.

#### A2: 基本面回归系数 📖 p13 表11

**验证阶段**: align(full) — 基本面模型 r1 完成后导出滚动平均回归系数
**对齐口径**: 测试期内 (2007-12 ~ 2018-09) 月度横截面 OLS 回归系数的样本均值; 4 个解释变量 + y 都做了 cross-sectional rank → [0, 1] 标准化
**容忍范围**: 系数 ±25%, t 值 ±50%

| 变量 | 回归系数 | t 统计量 |
|------|---------|---------|
| EP_SQ | -0.2050 | -25.72 |
| EPS_FY0_CV | 0.1461 | 22.68 |
| Growth_Ltg | 0.0510 | 8.61 |
| EPS_FY0_R1M | -0.0802 | -9.27 |
| R² (回归 R-squared) | 0.1401 | — |

**对比方法**: 用 FactorRunner 跑完后导出每月回归 β, 取均值与表对比.

#### A3: 完美预测 (事后偏差直接当因子) 选股效果 📖 p7 表2-3

**验证阶段**: align(full) — Pre-flight sanity check, 验证数据 + 排序方向无误
**对齐口径**: 用事后 FE 作为完美知识因子, 测试 2006-05 ~ 2018-04, 月度换仓 10 组
**容忍范围**: IC ±20%, IR ±30%, Sharpe ±30%

| 指标 | 预期值 |
|------|--------|
| 月度 IC 均值 | 7.82% |
| IR | 0.78 |
| t 统计量 | 9.35 |
| 多空年化收益 (L-S) | 41.69% |
| 多空 Sharpe | 3.43 |
| 多空最大回撤 | 5.56% |
| 多头组 (组 0, 低估) 总收益 | 13551.92% (年化 51.08%) |
| 多头组 信息比 | 3.00 |

> **注**: 原文表 3 中组 0 = 多头 = 低估 (FE 最小). 本 SPEC 因子值取 `-FE`, 实现时组 9 = 多头.

**对比方法**: 跑 FactorResult.metrics 与表对比.

#### A4: 中性化后子样本 (沪深 300 / 中证 500, 基本面模型) 📖 p16-17 表16-17

**验证阶段**: align(full) — 子样本回测后
**对齐口径**: 基本面中性化因子, 在沪深 300 / 中证 500 成分股内分别测试
**容忍范围**: IC ±30%, Sharpe ±35%

| 股票池 | IC 均值 | IC_IR | t 统计量 | 多空年化 | 多空 Sharpe | 最大回撤 |
|--------|--------|-------|---------|---------|------------|---------|
| 沪深300 | 4.99% | 0.50 | 5.70 | 12.13% | 0.93 | 20.63% |
| 中证500 | 4.74% | 0.59 | 6.76 | 13.30% | 1.24 | 14.52% |

**对比方法**: FactorRunner 加 universe filter 跑子样本.

---

## 5. 数据合约

### 5.1 数据需求清单 (★ r3: wind 同源数据)

| # | 数据需求 | 频率 | 区间 | matrix 名 (HIT) / 待 build (MISS) | 状态 |
|---|---------|------|------|------|------|
| D1 | 分析师一致预期 EPS (FY1, 即原文 EPS_FY0) | 任意 est_dt (稀疏) | matrix **2005-01+** | `wind_cn_eq_stock_consensus_eps_avg_fy1_90d` | **HIT** ★ r3 新 build |
| D2 | 分析师一致预期 EPS (FY2, 即原文 EPS_FY1) | 任意 est_dt | matrix **2005-01+** | `wind_cn_eq_stock_consensus_eps_avg_fy2_90d` | **HIT** ★ r3 新 build |
| D3 | 实际 EPS (年报) | 年报 | matrix 2010+ / raw 1990+ | `gild_cn_eq_stock_fininfo_is_mrq_basiceps_annual` + 同名 `_infopubldate_days_annual` (PIT 配套) | **HIT** |
| D4 | FY0 EPS **90d 标准差** | 任意 est_dt | matrix **2005-01+** | `wind_cn_eq_stock_consensus_eps_dev_fy1_90d` | **HIT** ★ r3 新 build, 与原文 90d 一致 (gogoal 75d 不同) |
| D5 | 单季归母净利润 (不含少数股东损益) | 季报 | matrix 2010+ / raw 1991+ | `gild_cn_eq_stock_fininfo_is_q_npparentcompanyowners` + 同 `_infopubldate_days` (PIT 配套) | **HIT** |
| D6 | 总市值 | 日 | matrix 2010+ / raw 1990+ | `gild_cn_eq_stock_valuation_1d_totalmv` (单位:元) | **HIT** |
| D7 | 收盘价 + 复权因子 | 日 | matrix 2010+ / raw 2007+ | `gild_cn_eq_stock_quote_1d_close_price` + `gild_cn_eq_stock_quote_1d_adj_factor` (因子层合成前复权) | **HIT** |
| D8 | 中信一级行业 (PIT 稀疏) | 日 | matrix 2010+ | `gild_cn_eq_stock_industry_zx1_firstindustrycode` (按 secucode `.ffill()` 展开) | **HIT** |
| D9 | 沪深 300 / 中证 500 成分股 | 日 | raw 1989+ | (待 build) 推荐 `gild_cn_eq_stock_index_member_hs300` + `_zz500`, raw `cn_eq_index_members/all.parquet` 已就位 | **MISS (需 build)** |
| D10 | 上市天数 / ST / 停牌 | 日 | matrix 全期 | `gild_cn_eq_stock_basicinfo_listeddate` (epoch_days int) / `gild_cn_eq_stock_st` (事件稀疏) / `gild_cn_eq_stock_suspension` + 同 `_resumption_epoch_days` (停牌区间展开用) | **HIT** |
| D11 | 万得全A 指数 (基准) | 日 | matrix 2010+ | `gild_cn_eq_index_quote_zz_all_close` 中证全指代理 (881001.WI 不在 matrix) | **PARTIAL** |

### 5.2 字段语义 (从 §3 信号定义解出)

- `con_eps` (FY0): gogoal `consensus.con_eps` where `con_year` 对应"即将披露的财报年度"; 取 t 月末快照
- `con_eps_fy1`: 同表, `con_year = con_eps FY0 对应年 + 1`
- `Actual_EPS(j)`: 第 j 年 年报披露的实际基本 EPS (gild `basiceps_annual`)
- `con_eps_std`: gogoal `sentiment_con_dev.eps_std_xxd` (具体切片字段由 Task C 验证)
- `np_q`: 单季度归属母公司净利润 (gild `npparentcompanyowners`, q 切片)
- `totalmv`: 当日总市值 (元)
- `close_adj`: `close * adj_factor` (前复权收盘)
- `zx1_industry`: 中信一级行业代码, PIT 取数

### 5.3 时间对齐 (T 时点 → 因子值 → T+1 月收益)

- T = t 月末 (交易日)
- 因子值 = `f(信息至 T 闭包)`, 含:
  - con_eps / con_eps_std / con_eps_fy1 ≤ T 月末
  - np_q ≤ T 月已披露 (考虑 90 天财报披露延迟)
  - Actual_EPS(j) ≤ T 月已披露 (用于历史 FE 估算)
- 标签 = `close_adj(T+1月末) / close_adj(T月末) - 1`

### 5.4 数据源 (★ r3: 切换回原研报 Wind 同源数据)

**r3 决策 (2026-05-12, user)**: r2 用 gogoal 一致预期数据 (con_eps_fy0/fy1, eps_std_75d) 实测 Phase A 与 SPEC §4.2 巨大差距 (IC 跌 96%, IR 跌 71%). 切回 **wind cn_eq_stock_consensus** 与原研报同源, 从 spec 重新执行.

| 原研报字段 | r3 实际 matrix | wind FY 切片 | cycle |
|---|---|---|---|
| EPS_FY0 (最近年度一致预期) | `wind_cn_eq_stock_consensus_eps_avg_fy1_90d` | `s_est_yeartype=FY1` (距 est_dt 最近未披露财报年度) | 263002000 (90 天) |
| EPS_FY1 (次年一致预期) | `wind_cn_eq_stock_consensus_eps_avg_fy2_90d` | `s_est_yeartype=FY2` | 263002000 (90 天) |
| EPS_FY0 90d 标准差 | `wind_cn_eq_stock_consensus_eps_dev_fy1_90d` | `s_est_yeartype=FY1` | 263002000 (90 天) |
| EPS_FY0_R1M | 因子层 `eps_avg_fy1.diff(20D) / abs(eps_avg_fy1.shift(20))` | 同上 | 同上 |

**wind FY 语义** (核实于 wind/cn_eq_stock_consensus/2017.parquet):
- **FY1** = 距 est_dt 最近的**未披露**财报年度 (e.g. est_dt=2017-12-29 → est_report_dt=2017-12-31 即当年年报) ≈ 原文 EPS_FY0 "最近年度"
- **FY2** = FY1 + 1 年
- **FY3** = FY1 + 2 年
- **FY0** 在 wind 中罕见 (只在年报披露季节 2-4 月有 ~3.7k 条, 不采用)

**与 gogoal 切换差异 (r2 → r3)**:
- 切换月份: gogoal 静态 5/1 base_year 切换 / wind 按 est_dt 时点动态 (e.g. 6月 est_dt → FY1=当年, 7月 est_dt → 同 FY1)
- 标准差窗口: gogoal 75d / wind 90d (本次切回 90d, 与原文一致)
- 索引覆盖: gogoal 月频快照 (含周末插值) / wind 任意 est_dt 稀疏 (非空率 2.6%, 实际消费时按需 ffill 到月末)
- 时间范围: gogoal D4 raw 2011+ / wind 2005-01-04 ~ 2026-04-28 (前推到 SPEC 原文起点 2007-12)

**历史教训** (CLAUDE.md §raw 字段判断硬约束):
- 早期 (v1.1~v1.3) 误把 `con_year = con_date.year` 当 FY0; gogoal 实际 `con_year = base_year(con_date)` 5/1 硬切换 → β 反向, spec v1.4 修正
- r2 用 gogoal 修正后实测 IC=0.16% 远低于 SPEC 4.23% → 切回 wind 同源数据复现 (r3)

### 5.4.1 §4.4 风格因子相关性数据需求 (align(full) 阶段需要)

原文 §4.4 + 图 12 对本因子与 6 大类风格因子 (价值 / 反转 / 成长 / 情绪 / 交易行为 / 动量) 做相关性分析, 核心结论: 基本面模型与价值风格相关性最高 (-0.33).

本 SPEC §5.1 D1-D11 不列对应风格因子 matrix — 因风格因子值由 `factor/standard/` 标准因子库提供 (本因子族不重复构建). align(full) 阶段按需调取以下 standard 因子的 cache 值:

| 风格 | standard 因子候选 (示例) |
|------|------|
| 价值 | EP_TTM / BP_MRQ / DIVIDEND_RATE (lty 已有) |
| 成长 | NP_TTM_YOY / OP_TTM_YOY / ROE_TTM_YOY (lty 已有) |
| 情绪 | (待补) |
| 反转 | MOMENTUM_1M 反向 |
| 交易行为 | TURNOVER_1M / TURNOVER_2M (lty 已有) |
| 动量 | MOMENTUM_1M (lty 已有) |

> 注: 本 SPEC 不强制要求所有 6 类风格因子齐全 — 仅 align(full) 子任务. 缺失风格在 align 报告中标 unmatched 不阻塞主流程.

### 5.5 字段语义验证记录 (Task A 已确认)

> auto-data-ops subagent 已 cross-check `gogoal_cn_eq_stock_consensus_1d_con_eps_fy0.md` 切片描述 + raw FIELD_INDEX, 验证通过 ✅

| 切片字段 | 验证结论 | 关键规则 |
|---|---|---|
| `con_eps_fy0` (FY0) | ✅ 与 SPEC §3.1 EPS_FY0 语义一致 | `con_year = base_year(con_date)`; 5/1 切换 — 5月前 `base_year = con_date.year - 2`, 5月后 `base_year = con_date.year - 1`. 即 FY0 = 即将披露的最近一个年报会计年度 |
| `con_eps_fy1` (FY1) | ✅ 与 §2.2 Growth_Ltg 分子语义一致 | `con_year = base_year(con_date) + 1` (FY0 的下一年) |
| `eps_std_75d_fy0` (D4) | ⚠️ FY0 切片**推定**同 D1, 5/1 切换尚待实证 | 75d 滚动 EPS 一致预期标准差. **未完成项**: sentiment_con_dev/README.md 中切换月份用占位符 "N", 与 consensus 表 "5月1日" 不明显同步; 建议 construct 前抽 1 个 (stock, date) sample 对比两表 con_year 取值, 确认切换月份一致. 若不一致, EPS_FY0_CV = std / con_eps 会出现 cross-year 错配 |
| `basiceps_annual` (D3) | ✅ enddate 为会计期末 (12-31), infopubldate 为披露日 (次年 3-4月) | ConsensusError 分母 PIT 计算时, 必须用 `infopubldate_days_annual` 作为"知道实际 EPS"的时点 (避免用未来年报倒算) |
| `npparentcompanyowners_q` (D5) | ✅ index 为 enddate (季末), PIT 需配 `infopubldate_days` | EP_SQ 计算时按"最新已公告季报"PIT 对齐 |
| `zx1_firstindustrycode` (D8) | ✅ 中信一级行业代码 (standard=3); 事件型 sparse PIT | 因子层 `.reindex(trading_days).ffill()` 展开为日历 (历史 cache 用申万 sw1, 本因子明确锁中信 zx1, 避免混用) |

### 5.6 时间范围与数据缺口决策

**关键约束**:
- 所有 gild matrix 起点 = 2010-01-01 (raw 实际覆盖 2007+, 可 rebuild 扩展)
- D4 `eps_std_75d_fy0` raw **起点 2011-01-04** (gogoal `der_con_dev_stk` 表本身的限制, 不可扩展)
- 时序模型 N=5 年历史回望 → 因子可用起点 = max(raw 起点) + 5 年

**决策**:

| 模型 | 原文区间 | 实际可复现区间 (路径 A) | 实际可复现区间 (路径 B) | 理由 |
|------|---------|----|----|------|
| 基本面模型 (主, `Factor`) | 2007-12 ~ 2018-09 | **2011-12 ~ 2018-09** | 同 A | D4 raw 起点 2011-01 + 1 年缓冲 (D4 raw 不可前推, 硬瓶颈) |
| 时序模型 (对照, `Factor2`) | 2010-12 ~ 2018-09 | **2015-12 ~ 2018-09** (matrix 未 rebuild) | **2011-12 ~ 2018-09** (matrix rebuild 后) | 路径 A: D1 matrix 起点 2010 + N=5 历史 → 2015-12; 路径 B: 主 agent 调 P3 rebuild 把 D1 matrix 从 2006 raw 前推, 时序模型可达 2011-12 |
| 完美预测 (锚点 A3) | 2006-05 ~ 2018-04 | **2011-12 ~ 2018-04** | 同 A | 同基本面 (受 D3 actual_EPS matrix 限制 + 全样本统计) |

> **决策建议**: 时序模型选**路径 A** (无需 rebuild) 优先做完, 若 IC/Sharpe 显著低于预期, 再走路径 B (matrix rebuild) 前推到 2011-12 复跑确认.

**Pre-construct 待办事项 (主 agent 后续执行, 不阻塞 SPEC)**:

1. **D9 build (P1)**: 调用 `quant_core.data.adapter.raw_to_matrix.convert` 将 `gild/cn_eq_index_members/all.parquet` 转为 `gild_cn_eq_stock_index_member_hs300` + `_zz500` (PIT bool OTV)
2. **gild matrix 扩展 (P2 可选)**: D3/D5/D6/D7 raw 已覆盖 2007+, 调 `MatrixUpdater` rebuild 可前推研报基本面起点至 2007-12 — 但 D4 raw 仍是 2011-01 起的硬瓶颈, 扩展收益有限
3. **gogoal matrix 扩展 (P3 可选)**: D1/D2 raw 已覆盖 2006+, rebuild 后时序模型可前推至 2011-12 (原文起点 2010-12, 与 D4 一致) — 价值不大

---

## 6. 前视偏差清单

> 列表格式 (`- [N]` 开头), 满足回检脚本格式要求 + 覆盖 公告日/未来收益/横截面 三类典型场景.

- [1] **年报公告日穿越 (announce / f_ann_date)**: Actual_EPS 在公告日**之后**才可用, FE(i, j) 不能在 j 年年报公告日前用于标签. 缓解: 基本面模型训练时, 用 (t - 12M) 时点的 FE 作为 y, 此时 y 对应的财报年度已披露 (PIT 滚动训练). 位置: §3.1 FE 定义
- [2] **预期 EPS 未来值穿越 (future / next month)**: T 月末预期 EPS 可能含 T 月末**之后**才更新的研报 (跨月发布). 缓解: con_eps 取 T 月末**当天或前一个交易日** snapshot, 严格 `.shift(0)`. 位置: §3.2 X_t / §5.3 时间对齐
- [3] **回归系数前视 (横截面 / cross-section)**: 用 t-12M 训练得 β, 用 β 在 t 时点预测 — 需保证 β 不含 t 时点信息. 缓解: β(t) 仅用 ≤ t-12M 的 (X, y) 对在横截面 OLS 计算; runner 实现需逐月扩展窗口. 位置: §3.2 训练/预测分离
- [4] **同月份历史 FE 取错样本 (公告日 PIT)**: 时序模型取 j-s 年同月份 FE, 若 j-s 年此时点年报未披露, 则 FE 未知. 缓解: 严格只取 j-s 年"年报公告日之后"的 FE, j-s 年年报披露在 j-s+1 年 4月底以前必完成 → 与 t 间隔至少 (12 + 4) = 16 个月. 位置: §3.3 时序模型
- [5] **未来收益对齐 (T+1 shift)**: corr(signal_T, returns_{T→T+1}) 实现时易写成 corr(signal, returns) 无 shift. 缓解: `returns_next = close.pct_change().shift(-1)`, runner 自动处理时仍需 spec_diff 校验. 位置: §3.5 代码方向声明
- [6] **横截面排序方向反**: pd.qcut 升序与 SPEC 多头方向不一致, 易把空头当多头. 缓解: `signal = -FE_pred`, 不再翻转 qcut; align 时校验组 9 = 多头 (高 signal). 位置: §3.5 代码方向声明
- [7] **新股 IPO 前视**: 上市未满 180 天的股票 con_eps 可能缺失或不可靠, 且 IPO 前数据穿越敏感. 缓解: 加 `listeddate` 过滤 + drop NaN. 位置: §2.1 `min_list_days`
- [8] **ST/停牌 (横截面有效性)**: ST 摘帽前后基本面骤变, 停牌时无法成交, 加入截面会污染分组. 缓解: gild `st` / `suspension` 过滤. 位置: §2.1 universe 过滤
- [9] **回填 (backfill) 前视**: con_eps_std 滚动窗口若用 `bfill` 会引入未来值 — pandas `ffill().bfill()` 极易踩坑. 缓解: 严格 forward-fill 或保持 NaN, 禁 `bfill`. 位置: §5.2 字段语义
- [10] **实际 EPS 分母趋零 (与 A1 锚点的双模式协调)**: Actual_EPS ≈ 0 时 FE 爆炸 (原文最大值 2784%), 横截面异常值主导回归. **关键: 过滤范围拆分以避免与 §4.3 A1 锚点矛盾** — 1) **A1 全样本统计阶段** (锚点对账): **disable** 过滤, 保留全部 2784% 极端值, 与原文表 1 对账; 2) **因子值计算阶段** (训练/预测/截面回归): **enable** `abs(actual_eps) >= 0.01` 过滤, 防止极值污染回归. 实现: factor.py calc 内做过滤, 但 A1 锚点对账脚本 (debug 模式) 跳过过滤. 位置: §2.1 `min_actual_eps_abs`
- [11] **行业代码 PIT 穿越 (zx1 历史追溯调整)**: gild zx1 是 PIT sparse matrix, 但若实现时用"最新行业分类" reindex 而非"T 时点点位有效行业", 会引入未来行业信息 (e.g. 某股 2015 年制造业 → 2018 年计算机, 用 2018 年分类做 2015 年中性化即穿越). 缓解: 严格 `.reindex(trading_days).ffill()` 按 T 时点点位有效分类做中性化, 禁用 bfill. 位置: §3.4 / §5.2 zx1_industry
- [12] **gogoal base_year 5月切换点前视 (PIT 边界)**: gogoal FY0 切片用 `con_year = base_year(con_date)`, 而 base_year 在每年 5/1 硬切换 (5月前 = year-2, 5月后 = year-1). 若代码用 `con_date.year` 替代 gogoal 内置 base_year, 在 1-4 月会错选年度 → β 反向 (历史教训). 缓解: 严格依赖 matrix 已内置切片 (gogoal_*_con_eps_fy0/fy1), 不在因子层重算 base_year. 位置: §5.4 / §5.5
- [13] **EP_SQ 季报披露延迟 PIT (infopubldate)**: 季报披露通常滞后会计期末 60-90 天, 若用 t 月末截面取 enddate=最新季度的 np_q 但该季报尚未披露, 即引入未来信息. 缓解: 严格用 `gild_cn_eq_stock_fininfo_is_q_infopubldate_days` 作为"知道日"过滤, 取 `infopubldate <= t` 的最新季度 np_q. 位置: §5.2 np_q
- [14] **Growth_Ltg FY0/FY1 跨切换月份错配**: Growth = fy1/fy0 - 1, 若分子分母 base_year 不同步 (e.g. 4月底 fy0=year-2, 但 fy1 用 fy0+1=year-1; 5/1 切换后 fy0=year-1, fy1=year), 跨切换边界时分子分母对应的预测年度可能错位. 缓解: 严格从同一 matrix snapshot 同 con_date 取 fy0 + fy1 (gogoal matrix 保证同步). 位置: §5.4 / §2.2 Growth_Ltg

---

## 7. 附录: BaseFactor 字段映射 + 多 Factor 类声明

### 7.1 多因子声明 (本 SPEC 多 Factor 类模式)

| 类名 (factor.py) | factor_code | factor_name | category | frequency | description |
|---|---|---|---|---|---|
| `Factor` (主) | `ANALYST_FORECAST_BIAS` | 分析师一致预期偏差(基本面模型) | other | M | 基本面模型 4 特征截面回归预测 FE_pred, 取负 |
| `Factor2` | `ANALYST_FORECAST_BIAS_TS` | 分析师一致预期偏差(时序模型) | other | M | 时序模型 N=5 年同月偏差均值, 取负 |

> 两类共享 author=`panyue` / market=`CN_STOCK`. SPEC §4 中分别列其预期指标 (4.2.1 主, 4.2.2 对照). 后续 align(full) 各自跑 spec_diff 对账.

### 7.2 factor.py 计算签名 (与 BaseFactor.calc 对齐)

```python
class Factor(BaseFactor):
    factor_code = "ANALYST_FORECAST_BIAS"
    factor_name = "分析师一致预期偏差(基本面模型)"
    author = "panyue"
    version = "0.1.0"
    category = "other"
    market = "CN_STOCK"
    frequency = "M"
    description = "基本面模型 4 特征截面回归预测 FE_pred, 取负"
    dependencies = [
        Dependency(field="con_eps", window=252*7),      # 7 年 con_eps (FY0)
        Dependency(field="con_eps_fy1", window=252*7),
        Dependency(field="con_eps_std", window=252*7),
        Dependency(field="actual_eps_annual", window=252*7),
        Dependency(field="np_q", window=252*7),
        Dependency(field="total_mv", window=252*7),
        Dependency(field="close_adj", window=252*7),
        Dependency(field="zx1_industry", window=252*7),
        Dependency(field="listed_days", window=252),
        Dependency(field="st_flag", window=252),
        Dependency(field="suspension", window=252),
    ]

    def calc(self, data) -> pd.DataFrame:
        # 1. FE 标签计算 (历史样本)
        # 2. 月度截面回归 4 特征 → β
        # 3. β · X_t → FE_pred
        # 4. 去极值 + 行业市值中性化
        # 5. signal = -FE_pred (大值 = 多头)
        ...
```

---

## 历史经验

无相关历史经验匹配记录 — 经验库为空 (检索范围 `.data/experience/`, 扫描条数 0).

后续 backward 阶段写经验时, 重点沉淀:
1. FY0 切片语义 (con_year vs base_year)
2. wind → gogoal 数据源切换在 75d/90d 标准差窗口的影响
3. pd.qcut 升序 vs 多头方向显式声明

---

## 历史经验汇总

| 来源 | 类别 | 注入位置 | 建议 |
|------|------|---------|------|
| (空) | — | — | 经验库为空, 待 backward 阶段沉淀 |
