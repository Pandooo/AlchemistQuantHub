# SPEC — factor_swing_reversal

> **用途**: 人与助理在动代码之前对齐逻辑的"合约文件".
>
> **★ StrategyBase 注册字段 (必填, 与 strategy.py Strategy 类一一对应)**:
> - **strategy_code**: `FSR_300_EXNAV_XS_K15_W20`
> - **strategy_name**: `因子摆动反转轮动策略`
> - **author**: `panyue`
> - **version**: `0.5.0`
> - **category**: `rotation`
> - **horizon**: `M`
> - **asset**: `stock`
> - **turnover**: `high`
> - **description**: `RWPD摆动点检测因子有效性序列, 买入极端下跌因子的均值回归轮动 (hs300多头)`
>
> **★ SPEC 独有字段**:
> - **来源类型**: `self_designed`
> - **来源报告**: (自研, 无研报; 算法来源见 SPEC.1)
> - **文献ID**: (无)
> - **策略族**: `standard_factor_pool` (与 factor_momentum_tracking / standard_factor_calmar_composite_long 同族, 共享因子池消费口径 / 数据合约 / 成本口径)
> - **研究类型 (research_type)**: `exploration`

---

## 1. 来源

- **来源类型**: 自研 (self_designed) — 无原始研报, 不适用 📖 页码溯源; 算法数学描述来自内部 plan 文档, 引用标 `[P]`
- **算法来源**: `tmp/价格摆动点检测算法_5882efe1.plan.md` — RWPD (Rolling Window Pivot Detection, 滚动窗口摆动点检测) 状态机的完整数学描述 `[P]`。原文场景为 AG 期货 30min K 线 (open/close 双点检测 + 换月连续化), 本策略将其迁移到**股票因子策略**: 检测对象从商品价格换成"因子有效性时序序列"。
- **用户研究意图** (2026-07-07 立项指令):
  1. 因子池对齐 `factor_momentum_tracking` r9/r12 口径 (43 AI 因子槽位);
  2. 复现结果与 `R12_300_ICCALMAR_SW_K15_BM_W10` (因子动量方向) 做比较;
  3. 核心逻辑是**因子有效性的均值回归**, 最终反映到"价格摇摆"的幅度中 — **买入极端下跌因子、卖出极端上涨因子** (与 factor_momentum_tracking 的因子动量方向相反);
  4. 做低密度、稳定、有意义的参数空间搜索 (用户确认: **先单配置基线** W20/K15, 消融维度只开 价格序列 × 信号机制)。
- **用户口径澄清** (2026-07-07 AskUser):
  - 价格序列做**多指标消融**: 多头超额 NAV / 多头原始 NAV / 累计 IC / IC 均值序列 等可量化时序;
  - **多头组合 = 池内 (hs300) top N**; **IC = 全 universe (全市场) IC** — 因子做池内 IC 会破坏 IC 合法性;
  - 信号机制三种都试 (横截面排序 / 事件驱动 / 混合);
  - 组合结构**完全对齐 R12 框架**, 仅替换因子打分算子。
- **暂停推进**: 否
- **是否废弃**: 否

## 2. 策略逻辑

### 2.1 市场低效来源

**因子拥挤—出清循环的均值回归**。因子有效性 (以池内多头超额收益 / 全市场 IC 度量) 不是常数, 呈周期性摆动: 因子表现持续走强 → 资金拥挤、标的估值拉伸、alpha 被透支 → 极端上涨后回落; 反之因子深度回撤 → 拥挤出清、错误定价重新积累 → 极端下跌后修复。本策略买入"有效性处于极端下跌摆动"的因子, 收割拥挤度均值回归溢价 — 与同族 factor_momentum_tracking (买最强动量因子) **方向相反**。

学术与实证背景: 短 horizon (1-3 月) 因子动量与长 horizon (1-3 年) 因子反转并存是横截面资产定价的公认现象; 本策略的差异化假设是: **RWPD 摆动结构能自适应地识别"极端"拐点** — 固定窗口反转 (如"过去 N 月收益最差") 无法区分"缓慢阴跌"与"确认的极端摆动", 而 RWPD 通过 H/L 交替确认 + 摆幅归一, 只在结构性拐点后入场。

### 2.2 为何持续

- 机构因子配置行为存在追涨杀跌 (因子动量策略本身即拥挤源), 拥挤后收益透支是结构性的;
- 43 因子池全为 AI/NN 因子, 训练目标同质 (预测截面收益), 因子间轮动 = 模型风格轮动, 有资金面驱动的周期性;
- 摆动确认机制天然滞后 (确认成本), 套利者少 — 该滞后同时是本策略的成本与护城河。

### 2.3 何时失效

- **结构性衰减不回归**: 某因子 alpha 永久衰减 (模型过时/停更), "极端下跌"不再修复 → 买入衰减因子接飞刀; 依赖资格门与 stale 机制部分缓解;
- **全池同质化**: 43 AI 因子高相关, 有效性序列摆动同步 → 横截面区分度不足, 退化为 beta 择时;
- **均值回归 horizon 错配**: 若因子反转周期 >> 月度调仓 horizon, 信号被换仓冲销;
- **动量强趋势期**: 因子动量持续性强的时段 (R12 的盈利来源), 反转方向系统性吃亏 — 本策略与 R12 预期**负相关/低相关**, 此为特性而非缺陷 (对照维度见 SPEC.9)。

> [历史经验] **[adaptive_trend_timing_a_share_defensive_only]** — A股宽基上纯技术面时序趋势/摆动择时是防御型 (只降回撤不增收), 空头腿无 alpha。本策略是**横截面因子选择** (摆动特征只用于因子排序), 非时序仓位择时, 机制不同; 但 EV (事件驱动) 机制含时序门控成分, 若 EV 版本仅表现为"降回撤不增收", 与该经验一致, 应倾向 XS/HY 机制。
> 来源: adaptive_trend_timing_a_share_defensive_only | 类别: 失败经验

## 3. 参数词汇表

### 3.1 沿用 R12 框架参数 (基座 = R12_300_ICCALMAR_SW_K15_BM_W10, 全部 [沿用系列值])

| 参数 | 值 | 含义 | 备注 |
|---|---|---|---|
| `factor_pool` | 43 AI 槽位 | 因子池 | factor_momentum_tracking SPEC §5.1a 口径原样沿用 (12 槽位替换 remote 数据源, 2 对塌缩重复, 有效赛马池约 40) |
| `universe` | hs300 | 选股池 | 当日 000300 成分 as-of |
| `top_k` | r1: `15` (对齐 R12 K15) / r2: `{5, 10, 15}` (搜索维度) | 持有因子数 | r2 网格验证集中度敏感性 (v0.2.0) |
| `top_i` | 30 | 因子内选股数 / 共识组合股数 | 对齐 R12 N30 |
| `eligibility` | 过去12月 IC 点数 ≥ max(3, 12//3)=4 | 因子参赛资格门 | 对齐 R12 基线 (`stale_threshold_days=None`, 不引入 r15 staleness, 保证与 rounds/r12 结果可比) |
| `consensus_mode` | `mkt_zscore` (MKTZ) | 共识标准化 | 因子 score 全市场 zscore, 保留幅度信息 |
| `cs_normalize` | `True` (CSN) | 截面标准化 | 沿用 r12 |
| `consensus_weighting` | IC 加权 | K 因子共识合成权重 | [假设] 沿用 R12 的 IC 加权, 保持"只换选因子算子"最小差异原则; 备选 swing_score 加权留待后续 round |
| `sw` | `True` | 持仓得分加权 | top30 按 consensus score 加权 |
| `buffer` | BM 1.5 | 月度缓冲带 | 沿用 r12 |
| `weekly_adjust` | W10 (周度 n=10%) | 周度增量微调 | 每周末信号 → 下一交易日 T+1 close 微调 10% 仓位, 调入按 consensus score 加权 |
| `rebal_period` | 月末 + 周末 | 调仓周期 | 月末全量信号 + 周末微调信号, 均 T+1 close 执行 (P13) |
| `universe_refresh` | 逐日 as-of | 成分刷新 | 成分 matrix 天然日频 |
| `cash_rebalance` | 与调仓同步 | 资金再平衡 | 无独立现金再平衡 |
| `handle_bar_frequency` | `1d` | bar 频率 | MatrixDataSource 仅 1d |
| `benchmark` | `000300.SH` | 基准 | 报告层对照, 不启用 rqalpha 内置 benchmark 模块 |
| `initial_cash` | `100000000` | 初始资金 | [沿用系列值] |
| `slippage_bps` | `5.0` | 滑点 | [沿用系列值] |

### 3.2 RWPD 与摆动反转打分参数 (本策略新增)

| 参数 | 值 | 含义 | 备注 |
|---|---|---|---|
| `W` | r1: `20` (基线) / r2: `{10, 20, 40}` (搜索维度) | RWPD 确认窗口 (交易日) | `[P]` 原文 W=20 (30min bar); 迁移到日频取 20 交易日 ≈ 1 个月, 与月度调仓 horizon 匹配。r2 网格验证参数稳健性 (v0.2.0) |
| `price_series` | {`EXNAV`, `RAWNAV`, `CUMIC`, `ICMA`} | 因子"价格"序列 (消融维度 1) | 定义见 SPEC.4.1; 用户确认多指标消融 |
| `mechanism` | {`XS`, `EV`, `HY`} | 摆动点 → 信号机制 (消融维度 2) | 定义见 SPEC.4.3; 用户确认三种都试 |
| `nav_rebuild` | 月末刷新 | S1/S2 序列的因子 top30 名单刷新频率 | [假设] 月末 T_m 截面 score 降序 top30 等权, 持有 (T_m, T_{m+1}]; 与 R12 因子动量的月度名单口径同源, 反映该因子组合可实现收益 |
| `ic_ma_window` | `60` | ICMA 序列滚动窗口 (交易日) | [假设] 日度 IC 噪音大, 60 日 ≈ 一季度平滑后摆动结构才有意义 |
| `amp_norm` | expanding 中位数 | 摆幅归一分母 | [假设] swing_score 分母 = 该因子截至 T 的全部历史已确认摆幅 \|H→L\| 的中位数 (expanding, PIT); 序列间量纲不同必须归一 |
| `ev_amp_quantile` | `0.75` | EV 机制"极端"摆幅分位数门 | [假设] H→L 确认摆幅 ≥ 该因子历史摆幅 expanding P75 才算"极端下跌摆动" |
| `min_swing_history` | `4` | 最少已确认摆动数 | [假设] 因子已确认摆动点 < 4 个时 amp_norm 不稳定, 该因子当期不参与摆动打分 (资格门补充) |
| `stale_threshold_days` | `None` | 因子滞后阈值 | 对齐 R12 基线口径 (不过滤), 保证与 rounds/r12 可比 |
| `pivot_time` | (RWPD 输出字段) | 摆动点极值 bar 时间 | 非可调参数; 摆动点表字段, 定义见 4.2 |
| `confirmed_at` | (RWPD 输出字段) | 摆动点确认发生 bar 时间 | 非可调参数; confirmed_at > pivot_time, PIT 过滤唯一合法键, 定义见 4.2 |
| `consensus_weighting` | r1/r2: `ic` (基线) / r3: `{ic, swing}` (消融维度) | 共识合成权重口径 | [r3 #1] swing 口径: w_f = max(swing_score_f, 0.05) 归一 [假设下限 0.05 防非正权重]; 检验反转信念在权重层的信息含量 (v0.3.0) |
| `hveto` | r3: `{off, on}` | H 确认剪除门 | [r3 #4] on: 周末/月末信号日检查持有因子在 (上一信号日, T] 内新确认 H 型摆动点 (confirmed_at ∈ 窗口) → 从 frozen 因子集剔除, 共识重算, 退出速度仍由 BM 缓冲带 + W10 微调管道执行 [假设: 不突破 n_pct 换手上限]。反转持仓语义 = 均值回归完成获利了结; 动量相位语义 = 拥挤到顶逃顶 (crash 保护) |
| `regime_theta` | r3: `0.5` | 相位切换阈值 | [r3 #5] [假设] frac_down ≥ θ → 反转相位, < θ → 动量相位; 0.5 = 自然中点, 不做阈值搜索 (防过拟合) |
| `frac_down` | (状态变量, 月末计算) | 池级摆动相位占比 | [r3 #5] 资格池内"最近确认摆动点为 H 型 (处于 H 后下行段)"因子占比; RWPD 内生定义, 与信号同框架零新自由度; PIT (confirmed_at ≤ T) |
| `momentum_scoring` | r3: `ICCALMAR (α=0.3, LB12)` | 动量相位打分算子 | [r3 #5] 对齐 R12: 0.3·ICIR + 0.7·因子多空Calmar (月度 top20%−bot20% 多空收益, LB12); 复制 factor_momentum_tracking `blend_calmar` 同款口径 |
| `w_h` | r4: `{10, 20}` (20 = 对称基线) | H 型摆动点时间确认窗口 | [r4] H/L 分离依据 (2026-07-07 实测): EXNAV H 点 85% 时间确认 vs L 61%, 涨段 34 日 vs 跌段 18 日 — 缓涨爬顶使 H 确认系统性滞后 ≈1 月, 拖累 HVETO 了结及时性; W_H 短化让 veto 及时化, 代价是缓涨中途误判顶。W_L 保持 20 (L 侧空间确认路径已内生快, 无痛点); 初始化窗口沿用 W_L |
| `score_gate` | r4: `{None, 0.5}` | 分数软门 (掐尖失真修复) | [r4] 实测 42-46% 月份 top15 回撤浅于半个历史摆幅、5-13% 月份买入"不跌"因子 (掐尖退化为买相对弱势)。gate=0.5: swing_score ≥ 0.5 (回撤 ≥ 半个历史摆幅) 门内掐尖; **不足 K15 按 K_eff/K 比例降仓留现金** (软门, 规避 EV 事件硬门的参与度损失败因); K_eff=0 → 空仓。仅作用于 XS 掐尖路径 |

## 4. 信号定义 + 调仓

### 4.1 因子"价格"序列构造 (消融维度 1, 全部 PIT: T 日值只用 ≤T 数据)

对因子池每个槽位 f, 构造日频序列 P_f(t), 四种口径:

**S1 — EXNAV (多头超额 NAV)**:
```
NAV_f(t)   = Π_{s≤t} (1 + r_f(s)),  r_f(s) = 因子 f 池内多头组合日收益
P_f(t)     = NAV_f(t) / NAV_bmk(t)   (NAV_bmk = 000300.SH close 归一净值)
```
池内多头组合: 每月末 T_m, hs300 成分 (as-of) 内 score_f(T_m) 降序 top30 等权, 持有 (T_m, T_{m+1}]; 日收益 = 名单 close_adj 日收益等权均值 (名单内 close_adj 缺失/停牌股当日剔除重归一)。**多头 = 池内 top N** (用户口径)。

**S2 — RAWNAV (多头原始 NAV)**: `P_f(t) = NAV_f(t)` (同 S1 分子, 不除基准)。

**S3 — CUMIC (累计 IC)**:
```
IC_f(t) = spearman( score_f(t-1), ret(t) )   全市场截面 (全 A, 非池内)
P_f(t)  = Σ_{s≤t} IC_f(s)
```
ret(t) = close_adj(t)/close_adj(t-1) − 1。**IC = 全 universe IC** (用户口径: 池内 IC 破坏合法性)。score_f(t-1) 用 t-1 及之前最近可得截面 (≤5 交易日内, 否则该日 IC 记 NaN 跳过)。

**S4 — ICMA (IC 滚动均值)**: `P_f(t) = mean( IC_f(s), s ∈ 最近 60 个有效 IC 交易日 )` [假设窗口 60]。

> 量纲声明: S1/S2 是净值 (比值量纲, 摆幅用对数收益差 `ln(P_H) − ln(P_L)`); S3/S4 是 IC 量纲 (摆幅用差值 `P_H − P_L`)。摆幅归一 (÷ amp_norm) 后跨因子可比。

### 4.2 RWPD 状态机 (算法迁移声明)

照 `[P]` 原文规则迁移, 两处显式适配:

1. **双点 → 单点**: 原文每 30min bar 用 open/close 两点检测; 因子序列日频单点 (P_f(t)), 每 bar 一次检测, 其余规则不变;
2. **无需连续化**: 原文换月赋权因子环节不适用 (因子序列天然连续)。

状态机规则 (与 `[P]` 一致):
- 状态: `anchor` (t_a, P_a, τ_a) 上一确认极值, `pending` (t_p, P_p, τ_p) 待确认候选, τ ∈ {H, L} 且 τ_p ≠ τ_a;
- 初始化: 前 W 根 bar 内 argmax/argmin, 时间靠前者为 anchor、靠后者为 pending;
- 滚动 (当 τ_p = H, 镜像对称): p > P_p → 更新 pending ← (t, p, H); p < P_a **或** bar_index − bar_index_p ≥ W → **确认** (anchor 与 pending 进入稳定列表, anchor ← 刚确认的 pending, 新 pending 按空间/时间确认规则生成);
- 输出: 已确认摆动点交替序列 [..., H_i, L_i, H_{i+1}, ...], 每点带 `pivot_time` (极值 bar 时间) 与 `confirmed_at` (确认发生 bar 时间, confirmed_at > pivot_time)。

**★ PIT 铁则**: 任何 T 时点打分**只允许使用 `confirmed_at ≤ T` 的已确认摆动点** + T 时点的 anchor/pending 实时状态。禁止用 `pivot_time ≤ T` 过滤 (pivot 在 T 前但确认在 T 后 = 未来信息) — 这是本策略最大的前视陷阱。

### 4.3 摆动反转打分与三种信号机制 (消融维度 2)

月末 T_m (及周末 T_w 微调时点), 对每个通过资格门 (IC 点数 ≥4 且已确认摆动数 ≥ `min_swing_history`) 的因子 f 计算:

```
last_H_f     = confirmed_at ≤ T 的最近一个 H 型确认摆动点价格
drawdown_f   = ln(last_H_f) − ln(P_f(T))          # S1/S2 对数口径
             = last_H_f − P_f(T)                   # S3/S4 差值口径
amp_norm_f   = median( 历史已确认摆幅 |H→L|, confirmed_at ≤ T )   # expanding, 同量纲口径
swing_score_f = drawdown_f / amp_norm_f            # 归一回撤深度, 越大 = 下跌越极端
```

**机制 XS — 横截面摆动反转排序**: 全资格池按 swing_score 排序, **降序取 top K15** (排名 1 = 回撤最深 = 最优先买入)。每期恒定 K15 满仓, 结构与 R12 完全对齐, 可比性最强。

**机制 EV — 事件驱动状态门控** (忠实原算法): 候选 = 最近一次确认摆动点为 **L 型** 且该次 H→L 摆幅 ≥ 该因子历史摆幅 expanding P75 (`ev_amp_quantile`) 的因子, 即"刚走完一段确认的极端下跌摆动"; 候选 > 15 个取摆幅最深 15 个, **不足 15 个不补齐** — 实际持有 K_eff ∈ [0, 15], 共识组合按 K_eff 因子构建 (K_eff = 0 时全仓现金) [假设: 不足不补齐, 保持状态纯度, 允许空仓]。

**机制 HY — 状态筛池 + 排序补齐**: EV 候选池优先 (按 swing_score 降序), 不足 15 个由 XS 全池排序 (剔除已选) 补齐至 K15。兼顾算法忠实度与满仓可比性。

**代码方向声明** (强制):
- swing_score 排序: `rank(ascending=False)`, 排名 1 = swing_score 最大 = 回撤最深;
- "卖出极端上涨因子" 的落地: 纯多头框架下 = 处于上涨摆动 (swing_score 低/负) 的因子自然排除出持有池, **无个股/因子做空腿** (A 股融券不可行, 亦与 R12 多头口径对齐);
- score_f 截面本身天然正向 (NN 分数, 沿 R12 方向验证结论), 因子内选股不做方向调整。

### 4.4 共识构建与组合 (完全沿用 R12 链路, 唯一差异 = 上游因子选择算子)

1. 选出 K 因子 (SPEC.4.3, 替换 R12 的 ICCALMAR 动量打分) — **本策略与 R12 的唯一算法差异点**;
2. K 因子 score → 全市场 zscore (MKTZ) → 截面标准化 (CSN) → **IC 加权**合成共识分 [假设沿用];
3. hs300 成分内共识分降序 top30 (N30), **SW 得分加权**;
4. **BM 1.5 缓冲带**: 月度换仓时在位股票排名未跌出 1.5×30=45 名不强制调出 [沿用 r12 口径];
5. **W10 周度微调**: 每周末 T_w 重算共识, 增量替换 10% 仓位, 调入个股按 consensus score 加权分配腾出仓位;
6. EV 机制 K_eff < 15 时: 共识按实际 K_eff 因子构建; K_eff = 0 → 空仓 (全现金) 至下一信号日。

### 4.5 调仓执行 (P13 铁律)

- **T0 出信号, T+1 收盘 (close) 调仓**: 月末/周末 T 收盘后计算信号 (只用 ≤T 数据), 下一交易日 close 成交; 禁止信号日当日成交;
- 执行细节沿用系列: `prepare()` 预生成 执行日 → 目标组合 映射; `StrategyBase.filter_tradable()` + 当前 bar close 有效性过滤 (NaN/≤0 跳过, 份额留现金); 先清退非目标持仓 `order_target_percent(obid, 0.0)`, 再逐只设目标权重。

### 4.6 语义决策表 (自研策略的实现口径消融)

| 决策点 | 候选方案 | 选定 | 理由 |
|---|---|---|---|
| 因子价格序列 | EXNAV / RAWNAV / CUMIC / ICMA | 4 种全消融 | 用户指令; EXNAV 剥离 beta 预期区分度最高 |
| 信号机制 | XS / EV / HY | 3 种全消融 | 用户指令 "都试一下" |
| 共识合成权重 | IC 加权 vs swing_score 加权 | IC 加权 [假设] | 最小差异原则: 与 R12 唯一差异保持在因子选择环节 |
| NAV 名单刷新 | 月末刷新 vs 日度刷新 | 月末刷新 [假设] | 与 R12 因子动量口径同源; 日度刷新序列换手噪音大 |
| EV 不足 K 处理 | 留现金 vs 排序补齐 | EV 留现金 / HY 补齐 [假设] | 两种处理分别由 EV/HY 机制承载, 天然消融 |
| 摆幅归一 | raw 回撤 vs 历史摆幅归一 | 历史摆幅归一 (expanding 中位数) [假设] | 四种序列量纲不同, 不归一无法横截面比较 |

### 4.7 前视清单 (信号定义衍生检查)

- [ ] **RWPD 确认滞后**: 打分只用 `confirmed_at ≤ T` 的摆动点 (见 4.2 PIT 铁则), 禁止 pivot_time 过滤;
- [ ] **序列构造 PIT**: NAV 用 ≤T 的 close_adj 与 ≤T_m 名单; IC 用 score(t-1) × ret(t), 无同日耦合;
- [ ] **amp_norm / ev_amp_quantile 分位数**: expanding (≤T) 历史, 禁止全样本统计量;
- [ ] **T+1 close 执行**: 信号日不成交;
- [ ] **资格门 PIT**: IC 点数 / 摆动数只统计 ≤T 部分。

## 5. 数据合约

> 全部 matrix 沿用 factor_momentum_tracking SPEC §5 (同族共享数据合约, 已读 matrix .md — [沿用系列值]); 本策略无新增数据需求, 无缺口。

### 5.1 因子分数输入 (standard result 域)

- **因子池 = factor_momentum_tracking SPEC §5.1a 的 43 AI 槽位口径原样沿用**: 43 个 `internal_ai_*` slot key, 其中 12 个数据源替换为 `other/remote_*` (替换名单 / 塌缩重复 / 自然失效槽位声明均沿用, 不在本 SPEC 重复维护 — 单源事实见 factor_momentum_tracking SPEC §5.1a);
- 路径: `.data/factor/result/other/<name>/score.parquet` (standard result 域自由读, P3);
- 覆盖: 2020 起约 38→43 槽位齐备, 有效赛马池约 40 (deep_gru_10d/20d 短历史 + scores_citic1 行业截面自然失效)。

### 5.2 衍生计算输入 (序列构造)

| 用途 | matrix unique_name | 状态 |
|---|---|---|
| NAV / IC / ret 计算 | `ricequant_cn_eq_stock_quote_1d_close_adj` | [沿用系列值] 后复权 close, 2000-01-04 起 |
| universe: 沪深300 成分 | `ricequant_cn_eq_stock_universe_1d_index_000300_xshg_member` | [沿用系列值] date × symbol 0/1, as-of |
| 基准指数 close (EXNAV 分母 + 报告对照) | `ricequant_cn_eq_index_quote_1d_close` (列 `000300.SH`) | [沿用系列值] `.SH` 后缀口径 |

注: S3/S4 的全市场 IC 用 close_adj **全 A 截面** (不做成分过滤), 同一 matrix 无新增需求。

### 5.3 rqalpha 股票字段映射 [沿用系列值]

`open/high/low/close/volume/total_turnover/prev_close/adj_factor` ↔ `ricequant_cn_eq_stock_quote_1d_*` 全套沿用 factor_momentum_tracking SPEC §5.3 (已读 matrix md)。

### 5.4 上市日映射 [沿用系列值]

`ricequant_cn_cs_basicinfo_listed_date` (编码 `iso`), 经 §6.6 extra_mods 注入。

### 5.5 分红 / 送转事件流 [沿用系列值]

`ricequant_cn_eq_stock_dividend_event` + `ricequant_cn_eq_stock_split_event` (OTIV 事件流, 已确认存在)。

> [历史经验] **[rqalpha_dividend_split_nav_bias]** — off 时除权日 NAV 永久损失, 大盘股池高分红系统性低估 2-5pp/年; 本策略月调+周调持有期跨除权除息概率高 → 开启 matrix 模式。
> 来源: rqalpha_dividend_split_nav_bias | 类别: 失败经验 (high)

### 5.6 universe 设置

每个策略类 `prepare()` 以"回测期内曾入选持有名单的全部股票"设置 `_universe_obids`, 透传 matrix data source 缩小加载范围 [沿用系列值]。

## 6. 回测约束

> 全套沿用 R12 口径 (与比较基准同约束才可比), BacktestConstraints 各子项如下:

### 6.1 价格约束 (PriceLimitConfig)

- price_limit mode: `off` [沿用系列值]; 偏差方向: 涨跌停不可成交未模拟, 月/周频大盘池影响有限, 收益小幅高估 (< 1pp/年)。

### 6.2 撮合约束 (SuspensionConfig + volume_limit_pct + slippage_bps)

- suspension mode: `off` [沿用系列值]; 偏差: 停牌可成交假设, 小幅高估;
- volume_limit_pct: `None` [沿用系列值]; hs300 大盘票 1e8 资金冲击可忽略;
- slippage_bps: `5.0` [沿用系列值]。

### 6.3 universe 过滤 (STConfig + DelistConfig)

- st mode: `off`; delist mode: `off` [沿用系列值]; hs300 成分内 ST/退市暴露极低。

### 6.4 分红 / 拆股 (DividendConfig + SplitConfig)

- dividend mode: `matrix`, matrix_name: `ricequant_cn_eq_stock_dividend_event`;
- split mode: `matrix`, matrix_name: `ricequant_cn_eq_stock_split_event`;
- 依据: 经验池 rqalpha_dividend_split_nav_bias (high) [沿用系列值 r8+ 口径]。

### 6.5 commission

- 平台铁律 (P13): 单边综合费率千 1.5, 买卖对称、含印花税、纯比例; `RQAlphaPlusRunner(use_flat_rate_cost=True)` 统一注入 (StrategyRunner 默认), SPEC 不声明 commission_multiplier。与 R12 (§9.0 r9 口径起) 一致。

### 6.6 extra_mods

```python
extra_mods = {
    "matrix_data": {
        "listed_date_mapping": {
            "matrix_name": "ricequant_cn_cs_basicinfo_listed_date",
            "encoding": "iso",
        }
    }
}
```

## 7. rqalpha 集成

### 7.1 Strategy 类骨架

- `class Strategy(StrategyBase)` 主类 = `FSR_300_EXNAV_XS_K15_W20`; 其余 11 个消融变体类由类工厂循环生成 (见 SPEC.8), 每类按 strategy_code 在 `prepare()` 读预计算面板 `rounds/r{N}/results/panel/targets/{strategy_code}.parquet`;
- 8 元数据字段从本 SPEC header 提取; tags: category=rotation / horizon=M / asset=stock / turnover=high。

### 7.2 handle_bar 频率

- frequency = `1d`; matching_type = `current_bar`; stock_t1 = `true`;
- handle_bar 每交易日触发, 仅在映射执行日 (月末/周末信号日的下一交易日) 执行调仓, 其余 bar 直接返回。

### 7.3 调仓时点

- **B 方案 — handle_bar 内自判** [沿用系列值]: `prepare()` 预生成 执行日 → 目标组合 dict, handle_bar 查表; 不依赖 mod_scheduler。

### 7.4 下单 API

- `order_target_percent` — 先清退非目标持仓到 0, 再按穿透权重逐只设置 [沿用系列值]。

### 7.5 RQAlphaPlusRunner.run() 参数

- `start_date=2020-01-01`, `end_date=2026-06-12`, `initial_cash=100000000`, `frequency=1d`, `matching_type=current_bar`, `use_flat_rate_cost=True` (默认), `slippage_bps=5.0`, `constraints=BacktestConstraints(dividend=DividendConfig(mode="matrix", matrix_name="ricequant_cn_eq_stock_dividend_event"), split=SplitConfig(mode="matrix", matrix_name="ricequant_cn_eq_stock_split_event"))`, `extra_mods` 见 6.6; benchmark 不启用内置模块 (报告层对照 `000300.SH`);
- **前置预计算** (P1 两段架构, 对齐系列 r8+ "类内计算"形态): `exploration/_build_fsr_panel.py` 产出 ① 月末/周末因子截面 panel ② 序列面板 (4 种 P_f) ③ RWPD 摆动点表 (含 confirmed_at) + 逐月末 swing 打分/EV 面板 (PIT 过滤在预计算内完成), 落 `rounds/r{N}/results/panel/`; strategy.py (`_make_fsr_cls` 工厂) 在 handle_bar 信号日内做 资格门 IC + swing 查表 + 共识 + 微调 (与 R12 `_make_r8_cls` 同款代码路径, 保证框架口径逐行对齐), 非信号日 bar 直接返回;
- **序列 warm-up**: 面板序列从 2017-01-01 起算 (43 池最早覆盖起点), 保证 2020-01-01 回测起点处 RWPD 已初始化 + amp_norm 有 ≥4 个历史摆动; 2020 前数据仅用于序列构造, 不产生交易;
- 回测执行计划: 12 个策略类共享同一 matrix 加载, StrategyRunner 顺序跑。

> [历史经验] **[rqalpha_open_execution_timing]** — handle_bar 收盘触发 + current_bar 收盘撮合; 本策略月/周频 T+1 close 建仓, 对执行时点不敏感, 单循环即可。
> 来源: rqalpha_open_execution_timing | 类别: 失败经验
>
> [历史经验] **[rqalpha_dividend_event_performance]** — get_dividend/get_split 事件流按标的键未预索引导致 O(N) 全扫描, 单次调用 123ms → 回测 5 小时; construct 时必须复用系列已修复的预索引路径。
> 来源: rqalpha_dividend_event_performance | 类别: 失败经验
>
> [历史经验] **[circuit_breaker_deadlock]** — 组合级 NAV 回撤熔断存在死锁/死亡螺旋; 本策略不设组合级熔断 (EV 机制的空仓由因子状态驱动, 有天然恢复路径: 新 L 确认即重新入场, 无死锁结构)。
> 来源: circuit_breaker_deadlock | 类别: 失败经验

## 8. 策略集声明

**r5 三信号融合 (v0.5.0, 用户指令 2026-07-07: "三信号过滤因子+个股共识, 增加周度微调")**: 信号层融合的单一策略 (区别于 NAV 层等权组合) — 月末三个原子信号各自打分选 top15: ① `ICCALMAR` 动量 (R12 算子) ② `RAWNAV` 摆动反转 (swing XS) ③ `EXNAV` 摆动反转; 因子层融合 → 融合因子集做个股共识 (MKTZ + **IC 加权** [沿 r3 结论: swing 加权已证伪, IC 加权是稳定器] + CSN + top30 SW + BM1.5) → **W10 周度微调** (框架默认, frozen 因子集 = 融合集)。融合规则消融 2 类:

| strategy_code | 融合规则 | 语义 |
|---|---|---|
| `FSR_300_TRI_VOTE2_K15_W20` | 多数投票过滤: ≥2 信号共同选中优先 (按票数→平均秩排序), 不足 K15 由并集平均秩补齐满员 [假设: 补齐满仓, 沿 r4 教训不留现金] | "三信号过滤"主形态: 因子须被至少两类信号认可 |
| `FSR_300_TRI_UNION_K15_W20` | 并集平均秩: 因子在各信号内的排名百分位平均 (缺席信号不计), top15 | 软融合对照: 无过滤门, 纯排名平均 |

- 平均秩 = 因子在该信号资格池内的 rank pct (1=最优); hveto/RGM 不叠加 (纯净消融); 其余全套沿 R12 框架 (K15/N30/W20 摆动面板/资格门/成本/区间)。
- 对照: 三策略 NAV 层等权组合 (2026-07-07 分析: 38.9%/夏普1.81/-17.2%/Calmar 2.25) — 检验信号层融合能否优于账户层组合。

**r4 结构修复 + 稳健性 (v0.4.0, 用户确认 2026-07-07)**: 两条终局路线的结构修复 (H/L 不对称分离 + 分数软门) + W 稳健性微扰, 8 类:

| strategy_code | 变更 | 检验目标 |
|---|---|---|
| `FSR_300_RAWNAV_XS_K15_W20_HVETO_WH10` | W_H=10 | veto 及时化增益 (路线 A) |
| `FSR_300_RAWNAV_XS_K15_W20_HVETO_GATE` | score_gate=0.5 | 掐尖失真修复增益 (路线 A) |
| `FSR_300_RAWNAV_XS_K15_W20_HVETO_WH10_GATE` | 两者叠加 | 正交性 |
| `FSR_300_EXNAV_RGM_K15_W20_WH10` | W_H=10 | 动量相位 veto 及时化 (路线 B; 软门被相位门覆盖不做) |
| `FSR_300_RAWNAV_XS_K15_W10_HVETO` / `_W40_HVETO` | W 对称 10/40 | r3 增强结论的 W 邻域方向稳定性 |
| `FSR_300_EXNAV_RGM_K15_W10` / `_W40` | W 对称 10/40 | 同上 (相位占比随 W 变动的鲁棒性) |

判定标准: 稳健性微扰看**方向不变** (HVETO 正贡献 / RGM Calmar 优势保持), 非寻优; WH10/GATE 看 vs r3 基线的边际增益。预计算: (W_L=20, W_H=10) 摆动面板 (`swing/{kind}_*_wh10.parquet`) + w10/w40 state 面板补建。

**r3 单一策略增强 (v0.3.0, 用户确认 2026-07-07: 做 #1/#4/#5/#7, 不做 K边界/静态双腿/多空序列/微调重调)**: 基座 = r2 峰值 (XS / K15 / W20), 序列 {RAWNAV, EXNAV} 双口径对照, 7 类:

| strategy_code | 增强项 | 经济语义 |
|---|---|---|
| `FSR_300_{RAWNAV\|EXNAV}_XS_K15_W20_SWWT` (2 类) | #1 swing 加权共识 | 反转信念贯穿到权重层 (基线 IC 加权 = 动量权重残留, 混血修正) |
| `FSR_300_{RAWNAV\|EXNAV}_XS_K15_W20_HVETO` (2 类) | #4 H 确认剪除 | 反转持仓回归完成 (确认新 H) 即获利了结, 降接飞刀回撤 |
| `FSR_300_RAWNAV_XS_K15_W20_SWHV` (1 类) | #1+#4 组合 | 两增强正交性检验 (仅 RAWNAV 主线) |
| `FSR_300_{RAWNAV\|EXNAV}_RGM_K15_W20` (2 类) | #5 相位硬切换 + 动量相位 H veto | frac_down ≥ 0.5 → 反转 (swing_score, 出清期); < 0.5 → 动量 (ICCALMAR, 拥挤形成期) + H veto 逃顶 (momentum crash 保护); 相位定义 RWPD 内生 |

对照: r2 基线 `FSR_300_{RAWNAV|EXNAV}_XS_K15_W20` (IC 加权 / 无 veto / 纯反转) + R12 (纯动量)。**#7 beta 时机归因** (分析任务, 无策略): ① 000300 指数序列跑 RWPD, 统计因子 RAWNAV 摆动确认与指数摆动确认的时间重合度; ② RAWNAV_XS 与 EXNAV_XS 月收益差的成分拆解 (选因子差异 vs 市场时机), 产出写入 r3 BACKTEST_REPORT 归因节。

**r2 参数网格 (v0.2.0, 用户确认 2026-07-07)**: 基于 r1 消融结论收窄 — 序列 {RAWNAV, EXNAV} × 机制 XS 固定, 搜索 W{10,20,40} × K{5,10,15} = **18 类** `FSR_300_{RAWNAV|EXNAV}_XS_K{5|10|15}_W{10|20|40}` (含 2 个与 r1 重叠配置, r2 重跑作可重现性校验)。其余口径与 r1 共享 (N30 / LB12 / MKTZ / CSN / IC加权 / SW / BM1.5 / W10 微调 / hs300 / 区间 / 约束)。低密度原则: 2 维网格, 每维 3 档, 消融解读看单调性不做 cherry-pick。预计算: swing 面板按 W 分文件 (`swing/{kind}_score_w{W}.parquet`, W=20 沿用 r1 原名文件), 序列/截面面板与 W 无关沿用 r1。

**r1 消融矩阵 (单配置基线 W20/K15, 4 价格序列 × 3 机制 = 12 类)**:

| class (strategy_code) | price_series | mechanism | 满仓性 |
|---|---|---|---|
| `FSR_300_EXNAV_XS_K15_W20` (主类 `Strategy`) | EXNAV | XS | 恒定 K15 |
| `FSR_300_EXNAV_EV_K15_W20` | EXNAV | EV | K_eff ∈ [0,15] |
| `FSR_300_EXNAV_HY_K15_W20` | EXNAV | HY | 恒定 K15 |
| `FSR_300_RAWNAV_XS_K15_W20` | RAWNAV | XS | 恒定 K15 |
| `FSR_300_RAWNAV_EV_K15_W20` | RAWNAV | EV | K_eff ∈ [0,15] |
| `FSR_300_RAWNAV_HY_K15_W20` | RAWNAV | HY | 恒定 K15 |
| `FSR_300_CUMIC_XS_K15_W20` | CUMIC | XS | 恒定 K15 |
| `FSR_300_CUMIC_EV_K15_W20` | CUMIC | EV | K_eff ∈ [0,15] |
| `FSR_300_CUMIC_HY_K15_W20` | CUMIC | HY | 恒定 K15 |
| `FSR_300_ICMA_XS_K15_W20` | ICMA | XS | 恒定 K15 |
| `FSR_300_ICMA_EV_K15_W20` | ICMA | EV | K_eff ∈ [0,15] |
| `FSR_300_ICMA_HY_K15_W20` | ICMA | HY | 恒定 K15 |

- 共享: universe hs300 / W=20 / K15 / N30 / MKTZ / CSN / IC加权 / SW / BM1.5 / W10 / 资格门 / 成本 / 区间;
- 对照基准 (不重跑, 报告层引用): `R12_300_ICCALMAR_SW_K15_BM_W10` @ rounds/r12 (factor_momentum_tracking);
- 报告层基准: `benchmark_code=000300.SH`, `benchmark_field=ricequant_cn_eq_index_quote_1d_close`, `benchmark_name=沪深300`。

## 9. 回测区间与预期

### 9.1 区间与基准

- **回测窗口** 起止时间: 2020-01-01 ~ 2026-06-12 (`start_date`: 2020-01-01, `end_date`: 2026-06-12; 对齐 R12; 序列 warm-up 从 2017 起算, 见 7.5);
- **universe**: hs300; **benchmark**: `000300.SH` (报告层超额对照);
- **initial_cash**: 1e8; **成本**: P13 千 1.5 + 滑点 5bps。

### 9.2 比较基准锚点 (R12 因子动量对照, 来自 rounds/r12 实测)

| 锚点 | R12_300_ICCALMAR_SW_K15_BM_W10 实测 | 用途 |
|---|---|---|
| 年化收益 | 0.3800 | 动量方向天花板参照 |
| 超额年化 (vs 000300) | 0.3490 | 同上 |
| 夏普 | 1.7762 | 同上 |
| 最大回撤 | -0.1780 | 同上 |
| Calmar | 2.1351 | 同上 |
| 年换手 | 68.08 | 换手可比性检查 (FSR 应同量级, 显著超出需归因) |

### 9.3 预期范围 (假说检验性质, 自研无研报锚点)

本策略是**均值回归假说检验**, 与 R12 (动量) 方向相反, 不预期跑赢 R12; 核心判定维度是**方向有效性与互补性**:

- 预期年化: `0% ~ 30%` (宽区间; 反转方向在 AI 因子池上未经验证);
- 预期夏普: `0.3 ~ 1.5`; 预期最大回撤: `-35% ~ 0%`; 预期年换手: `40 ~ 90 倍` (月度全量 + 周度 10% 微调, R12 实测 68 同量级 — 换手为"年换手倍数"口径, 非百分比);
- **假说支撑判定**: 最优消融配置满足 ① 超额年化 > 0 (千 1.5 成本后) 且 ② 与 R12 日收益相关性 < 0.5 (反转与动量确实捕捉不同信息) → 假说有支撑, 进入参数空间搜索轮; 全配置超额 ≤ 0 → 因子有效性均值回归在该池不成立 (或 horizon 错配), 记录负结果走 experience;
- **异常线 (触发 align full)**: 任一配置 夏普 > 2.5 或 年化 > 50% → 优先怀疑 RWPD confirmed_at 前视泄露 (见 4.2); EV 机制长期空仓 (>40% 时间) → 检查 ev_amp_quantile 过严;
- **消融解读维度**: 价格序列间比较 (EXNAV vs RAWNAV 验证"剥离 beta 是否提升区分度"; CUMIC/ICMA vs NAV 验证"IC 口径 vs 收益口径"), 机制间比较 (XS vs EV 验证"状态确认是否优于纯排序")。

> ⚠ 池构成事后性偏差 [沿用系列声明]: 43 AI 因子池 score 多为回填, NN 训练样本可能与回测区间重叠, 全区间收益系统性高估风险, 三档解读必须计入 (同 factor_momentum_tracking SPEC §10)。

## 10. 前视偏差清单

| # | 前视点 | 防御 |
|---|---|---|
| 1 | **RWPD 确认滞后泄露**: 用 pivot_time ≤ T 过滤摆动点 (pivot 在 T 前但 confirmed_at 在 T 后) = 未来信息 | 打分只用 `confirmed_at ≤ T` 的摆动点; precompute 面板摆动表必须带 confirmed_at 列; align 抽查 T 截面用点的 confirmed_at 分布 |
| 2 | **序列构造未来耦合**: IC_f(t) 用 score(t) 与 ret(t) 同日 (score 应 t-1); NAV 名单用 T_m 之后的 score | IC 严格 score(t-1)×ret(t); NAV 名单 T_m 截面构建持有次月; 单测断言 |
| 3 | **expanding 统计量全样本化**: amp_norm / ev_amp_quantile 用全样本摆幅分布 | 一律 expanding (≤T); precompute 逐 T 滚动计算 |
| 4 | **信号日当日成交**: T0 信号 T0 close 成交 (P13 违规) | prepare() 映射 T→下一交易日; align 抽查执行日 = 信号日+1 交易日 |
| 5 | **资格门未来信息**: IC 点数/摆动数统计含 >T 部分 | 资格门逐 T 时点计算 |
| 6 | **池构成事后性** (声明型, 不可修复): 43 池为今日存量, score 回填 + NN 训练区间重叠 | 如实声明于 9.3, 解读计入; 不作为策略缺陷修复项 |
| 7 | **T+1 持仓时序**: rqalpha `stock_t1=true`, 当日买入次日方可卖出; 若周度微调与月度调仓相邻交易日重叠, 禁止假设当日可回转 | 月/周频调仓间隔 ≥ 1 交易日, 执行日映射去重 (同日仅一次调仓动作); construct CP 检查 |

## 历史经验

| 标签 | 类别 | 注入位置 | 采纳 |
|---|---|---|---|
| rqalpha_dividend_split_nav_bias | 失败经验 (high) | SPEC.5.5 / SPEC.6.4 | ✅ dividend/split matrix 模式 |
| rqalpha_dividend_event_performance | 失败经验 (high) | SPEC.7.5 | ✅ construct 复用系列预索引路径 |
| execution_timing_sensitivity | 失败经验 | SPEC.4.5 | ✅ P13 T+1 close 固定, 月/周频低敏感 |
| rqalpha_open_execution_timing | 失败经验 | SPEC.7.2 | ✅ 单循环 current_bar 即可 |
| circuit_breaker_deadlock | 失败经验 | SPEC.7.5 | ✅ 不设组合级熔断; EV 空仓有天然恢复路径 |
| adaptive_trend_timing_a_share_defensive_only | 失败经验 | SPEC.2.3 | ✅ 警示 EV 时序门控或仅防御; 解读维度纳入 9.3 |
| structural_model_coverage_trap | 失败经验 | (未注入) | ➖ 弱相关: 本策略无结构模型/低覆盖字段替换 |
| rqalpha_commission_multiplier_calc | 失败经验 | SPEC.6.5 | ✅ 直接走 P13 use_flat_rate_cost, 规避乘数口径坑 |

## 版本记录

- 2026-07-07 (v0.5.0 补记, standalone 定稿) — 实盘落地脚本 `standalone/factor_swing_r5.py` (用户命名): 单文件双引擎, `TEST_PY004_TRI_300_W10` (TRI_VOTE2) + `TEST_PY004_EW3_300_W10` (EW3 三腿等权, 对应 factor_swing_ew3/v1); alias 后缀 **W10 = 周度微调 10%** (沿 TEST_PY003 惯例, 名实对齐 — 曾短暂定名 W20 后确认口误撤回, RWPD 摆动窗口 20 由参数 RWPD_W 承载不进 alias); 底本 factor_momentum_r12.py (TEST_PY003) 全套运维机制继承; 合成数据双引擎冒烟通过, 待实盘环境联调。
- 2026-07-07 (v0.5.0 补记, standard v1 入库) — `FSR_300_TRI_VOTE2_K15_W20` 定版 `.data/strategy/code/rotation/factor_swing_reversal/v1/` (verify 7/7 PASS, StateIndex 已注册)。入库 strategy.py = **单类自包含版** (`exploration/strategy_standard_v1.py` 存档): RWPD/序列构造/TRI 打分/共识全链路单文件内联, prepare 从 matrix + factor result 域现算 (~25s), 与研究版数值等价 (2020-01~2021-06 optimistic: trades 1092/1092, nav 2.1802/2.180)。注: tags.yaml origin=research_replication 为 standardize.py self_research 分支缺口所致 (derived 简化分支不适配完整流水线研究), 实际来源以 SPEC header `self_designed` 为准。
- 2026-07-07 (v0.5.0, r5 三信号融合完成) — 用户指令"三信号过滤因子+个股共识+周度微调"。TRI 机制 (ICCALMAR + RAWNAV/EXNAV swing 各 top15 → 因子层融合 → IC 加权共识 → W10): **VOTE2 (≥2 票过滤) 42.1%/夏普 2.129 全线新高**, 显著优于 UNION 平均秩 (38.8%/1.978) — 过滤语义有效; vs R12 超额相关 0.48, 选因子交集 6.4/15。但回撤 -24.4%: 信号层融合拿到选因子质量, 未拿到 NAV 层组合的错峰 (等权组合 -17.2%/Calmar 2.25) — 两形态互补: 激进用 TRI_VOTE2, 平衡用 NAV 等权。⚠ 五轮探索赢家含择优偏差, 绝对值保守解读。
- 2026-07-07 (v0.4.0 补记, r4 完成) — 结构修复全部证伪: ① WH10 (H/L 分离) 路线 A -10.3pp / B -5.2pp — "veto 及时化"实为"veto 过度化", H 确认的慢是语义过滤器非缺陷; ② GATE (分数软门) -17.5pp — 降仓机会成本 >> 掐尖失真, 与 EV/SWWT 同构第三败: 结构性多头下纯度过滤无法补偿参与度损失; ③ W 微扰: 路线 B (EXNAV_RGM) 稳健 (Calmar 邻域 1.93-2.22), 路线 A HVETO 增益仅 W20 成立 (±0.05 噪音级) → 降级, 路线 A 稳健形态 = 裸版 RAWNAV_XS。**收敛判定: RWPD 对称形态 + 掐尖 + IC 加权已是局部最优**。定版候选: EXNAV_RGM_K15_W20 (首选) / RAWNAV_XS_K15_W20 (裸版)。跨轮重现 Δ≤0.001 ✓。
- 2026-07-07 (v0.4.0, r4 结构修复) — 用户确认: ① W_H/W_L 分离 (实测 EXNAV H 点 85% 时间确认/涨段 34 日 vs 跌段 18 日, H 确认滞后 ≈1 月拖累 veto; W_H∈{10,20}, W_L 固定 20); ② 分数软门 score_gate∈{None,0.5} (实测 42-46% 月份掐尖回撤浅于半个摆幅, 门内掐尖不足按 K_eff/K 降仓留现金, 区别于 EV 事件硬门); ③ W 稳健性微扰 (终局两配置 @ W10/W40, 判方向不判寻优)。8 类见 SPEC.8。
- 2026-07-07 (v0.3.0 补记, r3 完成) — 7 类无 SUSPECT: ① SWWT 证伪 (-8~-11pp, 反转信念压到权重层 = 双重下注回归时点, IC 加权是稳定器, 混血是特性); ② HVETO 序列依赖 (RAWNAV +1.3pp/夏普 2.02 全场最高; EXNAV -2.2pp — H 语义不同: 市场同步序列 H=反弹到顶可了结, 纯因子序列 H 后有延续); ③ RGM 序列依赖恰相反 (EXNAV Calmar 2.22 超 R12 2.14 / 回撤 -17.3% 追平, RAWNAV 退步 — 相位变量需纯, 市场污染的相位切换踩反); ④ beta 时机证伪 (RAWNAV 摆动 67% 市场镜像但收益差对市场 beta≈0.03, 纯截面 alpha)。终局两路线: A 独立反转 RAWNAV_HVETO (0.39 相关) / B 动量增强 EXNAV_RGM (0.72 相关)。
- 2026-07-07 (v0.3.0, r3 单一策略增强) — 用户决策: 不做 K 边界探索 / 静态双腿组合 / 多空序列消融 / 微调风控重调; 做 ① swing 加权共识 (SWWT, 修正"反转选因子+动量配权"混血) ② H 确认剪除 (HVETO, 回归完成退出) ③ 动量-反转相位硬切换 (RGM, 状态变量 = 池级摆动相位占比 frac_down, RWPD 内生; 动量相位 ICCALMAR + H veto 逃顶) ④ beta 时机归因分析。AskUser 确认: 状态变量选摆动相位占比 / 硬切换 + veto 嵌入动量相位 / HVETO 单独消融。新参数见 SPEC.3.2, 策略集 7 类见 SPEC.8。预计算扩展: swing state 面板 (最近确认点类型) + 000300 指数 RWPD (归因用)。
- 2026-07-07 (v0.2.0 补记, r2 完成) — 18 类网格无 SUSPECT: K 维强单调 (K15 最优, 分散化收益主导), W 维 W20 峰值 (≈月度 horizon 匹配), 基线 W20/K15 即峰值且邻域稳健 (相邻格点夏普 ≥1.4 无断崖); 重叠配置重现性 Δ≤7.7e-4。定版候选 FSR_300_RAWNAV_XS_K15_W20, 稳健备选 EXNAV 同参。
- 2026-07-07 (v0.2.0, r2 参数网格) — r1 基线 12 类完成 (无 SUSPECT; 最优 RAWNAV_XS 年化 39.2%/夏普 1.97, 与 R12 动量 38.0%/1.78 同水平; 月度选因子交集仅 4.5/15 但超额相关 0.39 → 池同质化下共识层是收益主引擎, 反转/动量超额路径互补; EV 状态门控全线负贡献; CUMIC 摆动稀疏退化)。用户确认 r2: 序列 {RAWNAV,EXNAV} × XS 固定, 搜 W{10,20,40} × K{5,10,15} = 18 类 (SPEC.8), 验证参数曲面稳健性。
- 2026-07-07 (v0.1.0, r1 立项) — 用户指令: 基于 RWPD 摆动点检测算法 (tmp/价格摆动点检测算法_5882efe1.plan.md) 构建因子反转轮动策略; 因子池对齐 factor_momentum_tracking r9/r12 43 AI 槽位; 与 R12_300_ICCALMAR_SW_K15_BM_W10 比较; 买入极端下跌因子卖出极端上涨因子 (因子有效性均值回归)。AskUser 确认: ① 价格序列多指标消融 (EXNAV/RAWNAV/CUMIC/ICMA; 多头=池内topN, IC=全市场); ② 信号机制三种全试 (XS/EV/HY); ③ 完全对齐 R12 框架 (仅换因子打分算子); ④ 先单配置基线 (W20/K15), 参数网格留待后续 round。
