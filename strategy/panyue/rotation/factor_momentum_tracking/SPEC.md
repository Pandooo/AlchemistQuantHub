# SPEC — factor_momentum_tracking

> **StrategyBase 注册字段**
> - **strategy_code**: `R9_BLEND30_SW_K15_BM_W20` (r9 挑战档冠军, 33.86%超额/-10.58%回撤/连跌2; 推荐档 R9_COMP_SW_K15_EWM2_BM_W20)
> - **strategy_name**: `因子动量赛马跟踪策略`
> - **author**: `panyue`
> - **version**: `0.8.0`
> - **category**: `rotation`
> - **horizon**: `M`
> - **asset**: `stock`
> - **turnover**: `high`
> - **market**: `CN_STOCK`
> - **frequency**: `1d`
> - **description**: `NN模型因子池(华源为主)月度动量top1切换的沪深300多头策略`
>
> **SPEC 独有字段**
> - **来源类型**: `self_designed`
> - **research_type**: `exploration`
> - **pipeline_method**: `auto-strategy-replicate`
> - **策略族**: `standard_factor_pool` (与 standard_factor_calmar_composite_long 同族, 共享因子池消费口径 / 相关性阈值 / 成本口径)
> - **当前状态**: `draft`

## 1. 来源与目标

自研策略 (self_designed), 无研报来源。用户口述需求 (2026-06-12):

1. 基于底层标准因子池, 使用赛马模式构建沪深300 (扩展中证800) 动态因子策略。
2. 监控全因子池过去一段时间的 IC、多头收益、多头回撤等表现, 挑选最好的 topN 因子买入。
3. 三级跟踪模式: 每月月底按 IC 与 Calmar 混合打分排序, 按排序名次做相关性排他剔除 (top1 绝对保留, 后续候选必须与已入池因子保持低相关), 形成 top20 高打分、低相关候选池。
4. 每周末检查 topN 持有因子的衰减状态; 触发衰减后由竞选池 (候选池中未持有部分) 选择 m 个因子替换, 衰减因子退回竞选池。
5. 持有因子等权; 每个因子取因子值多头前 topI 个标的等权; 穿透个股权重 = Wn × Wi。

**三级跟踪结构**: 全因子池 (554 个 standard score cache, PIT 渐进入池) → 候选池 top20 (月度重排) → 持有池 topN (周度衰减替换)。

**因子池来源**: `.data/factor/result/<cat>/<name>/score.parquet` (standard 因子 result 域 raw score, 日频 date × secucode)。与系列策略 standard_factor_calmar_composite_long 一致, 消费 standard 产物符合 P3/P4; 不接入任何 research 因子。

**r3 口径 (当前)**: 单组合策略, 无扫描矩阵 — NN 16 因子池 / hs300 / 月度动量 top1 切换 / top30 等权 (见确认记录 v0.4.0)。主类 `Strategy` = `FMT_NN_H3_TOP1_M1_V3`。r1 (144 组合) / r2 (64 组合) 矩阵代际产物保留于 rounds/r1, r2。

**确认记录**:
- 2026-06-12 确认门控通过 — D1 打分量纲=截面分位混合; D2 dual=AND; 回测区间 2015-01-01 ~ 2026-06-11 (用户指定); 预期年化 15~30%、最大回撤 <40%; 新增每月候选池 + 每周因子持有池增量快照输出 (SPEC.9)。
- 2026-06-12 (v0.2.0) 用户指令: 相关性排他升级为第 6 个扫描维度 `corr_threshold ∈ {1.0, 0.6}` (1.0 = 不约束相关性, 候选池退化为纯打分 top20; 0.6 = 原排他口径), 参数矩阵 72 → 144 组合。
- 2026-06-12 (v0.2.1) 对抗审计修复 (4 视角 workflow, 7 项确认): ① 移除代码自创的候选扫描 120 上限 (SPEC.4.2 Step4#5 口径); ② 相关性最小样本条款明确 (可得截面平均, 禁止回退 1.0 — 实测曾致 3 个月池坍缩至 1 因子); ③ METRIC_START 对齐 2010 年起滚动 (修复 2015 上半年相关截面不足); ④ SPEC.10 池构成事后性偏差改为如实声明; ⑤ 144 类补 benchmark_code/field 报告层声明; ⑥ 穿透权重 Wn 固定 1/top_n (不足额留现金, 修复仓位放大)。
- 2026-06-12 (v0.3.0, r2 机制迭代) — r1 align 定案 (rounds/r1/ALIGN_REPORT.md): 信号纸面年化 +9.3% 但换手 13×/年 × 千二成本磨损 12.2pp/年 → 全 72 类负收益。用户确认 r2 变更: ① 衰减判定 t 化 — 20 日斜率 t 统计量 < `t_threshold=-1.0` 才触发 (替代 ≤0 噪音即触发); ② 检查频率升维 `check_freq ∈ {W, 2W}`; ③ 矩阵重设 (用户指定): top_n[3,5] / formula[仅ic] / decay[nav,cum_ic] (删 dual) / window[6,12] / corr[0.3,0.6] → 64 组合, 本轮回测范围 hs300 32 类; ④ 不补个股缓冲带 (先看两机制; 换手分解: 月度重排 7.3×/42% + 周度替换 10.0×/58%); ⑤ 标准化口径澄清写入 4.2 (全链路秩口径, 对截面标准化不变)。strategy_code 代际升 V2 (与 r1 V1 产物隔离)。
- 2026-06-12 (v0.4.0, r3 大简化改造) — 用户指令: 暂停 r2 全部计算 (hs300 22/32 已落盘保留于 rounds/r2), 改造为 NN 模型因子月度动量切换: ① 因子池收窄为 16 个神经网络模型因子 (华源 8: remote_hy_scores_v0/v2/v3/v3_fast/v4/v4_style + abcm_v3_long/short; rnn 5; 东方 factorvae 2; 广发 agru 1), 全 NN 池 2020 起回测; ② **移除相关性排他与三级池结构** (无候选池/竞选池/周度衰减检查/t 阈值/冷却); ③ 月度动量切换: 每月末按『因子 top30 多头组合过去 1 个月收益』排序, 持有 top1 因子的 top30 股等权; ④ universe 保持 hs300 + top30; ⑤ 单组合 (无扫描矩阵), 代际 V3; ⑥ 方向验证 (2026-06-12 快验): 16 因子 hs300 内月度 rank IC 全部正向 (华源 v2/v3 ≈0.12), 不做方向调整。
- 2026-06-16 (v0.6.0, r9 AI 因子池受限探索) — 用户指令: **基于 r8 weekly 冠军基座, 在受限 AI 因子池中重探参数边界**。① **因子池受限**: 由 r8 全量 552/581 因子收窄为 **43 个 AI 因子槽位** —— 全部 43 个 `internal_ai_*` 因子, 其中 12 个按替换名单换数据源为外部 remote 版 (slot key 保留 internal 名, 数据指向 remote); 用户确认 **保留 43 槽位含 2 个重复** (V4/V4_HY 两槽都指向 remote_hy_scores_v4, V4_STYLE/V4_STYLE_HY 两槽都指向 remote_hy_scores_v4_style)。替换名单见 §5.1a。② **基座**: r8 weekly 冠军 `R8_COMP_SW_K10_EWM2_BM` (复合打分 COMP=0.4ICIR+0.3EWM夏普+0.3IC均值 / K10 / N30 / LB12 / EWM半衰2月 / SW得分加权 / BM月度缓冲带) + 周度增量微调。③ **r9 挑战**: 因子池由 552 暴跌至 43 且全为 AI 同质因子 (大量 GRU/RNN 变体, 高相关), r8 的 K10 甜点 / LB12 等参数可能不再提供增益 → 重探 K / LB / EWM / scoring / 周度 n% 的 AI 池适配边界。④ **约束**: universe **hs300**; **月底 + 周末 T 计算信号, 下个交易日 T+1 close 调仓** (P13 时点铁律); **周度持仓增量微调比例 n ∈ [10%, 20%]** (r8 峰值 n=30% 被 r9 约束收窄, 因 AI 池高相关换手成本敏感); 拒绝前视风险。⑤ **回测窗口** (用户确认, 数据覆盖强制): **2020-01-01 ~ 2026-06-12** —— AI 因子池 2020 起约 38→43 齐备 (2017-12 仅 14 个, 不足赛马); 注: deep_gru_10d/20d (2024-12 起, <12 月历史) 与 scores_citic1 (30 列=中信一级行业, 非个股) 在面板中自然失效, 有效赛马池约 40 槽位。⑥ **目标** (见 §9): base 月度环比连续相对回撤数 ≤ 2; 三档 相对年化&相对回撤: 挑战 30%&-15% / 推荐 20%&-10% / 稳健 15%&-5%。strategy_code 代际升 **R9_**。
- 2026-06-18 (v0.7.0, r12 标准化网格) — 用户指令: **基于 r10/r11 澄清研究收敛的口径, 固定参数做标准化轮次, 持续跟踪**。前置 r10/r11 (纯回测澄清, 见各 rounds/EVOLUTION.md): **r10** 验证 universe 口径 —— 把因子动量IC/共识从全市场约束到池内 (universe_first) 无稳健增益甚至掉夏普; 唯一有效发现是共识标准化从全市场 rank pct 换成 **全市场 zscore (MKTZ, 保留"强多少"幅度信息)**; **r11** 对比三动量算子 —— ICSHARP(blend, 原BLEND) 显著优于 ICIRSHARP(composite, Memmel z=-2.33), ICCALMAR(新, blend_calmar=0.3·ICIR+0.7·因子多空Calmar) 在近年2024/2025+日度D1最优。r12 = **16 网格标准化**: ① **口径固定** MKTZ 全市场 zscore 共识 (`consensus_mode=mkt_zscore`) + K15 + N30 + LB12 + IC加权 + BM1.5月缓冲 + **CSN截面标准化** (`cs_normalize=True`); ② **变量 4 维**: universe{**沪深300, 中证800**} × 动量{**ICSHARP30, ICCALMAR30**} × SW{得分加权 on/off} × 微调{W20周度n20%, D1日度n3%}; ③ **中证800 universe** = 当日 000300 ∪ 000905 成分 (r9 SPEC §5.1 口径), benchmark **000906.SH**; ④ **微调加权改造** (用户指令): 微调调入个股 **SW=true 时按 consensus score 加权分配腾出的仓位** (freed=n_swap×1/N, ∝score; SW=false 仍等权 1/N); ⑤ **回测窗口** 2020-01-01 ~ 2026-06-12, T+1 close, 费率千1.5 (沿 v0.5.0); ⑥ 复用 r9 panel (因子 score 全市场, universe 仅在共识末端 + IC样本 切片)。strategy_code 代际升 **R12_**, 走 standard 入库持续跟踪。
- 2026-06-22 (v0.8.0, r15 staleness 实盘对齐) — 用户指令: **把 standalone 实盘脚本的 PIT 活跃因子 (staleness) 机制反向移植到 research, 使回测更贴近实际跟踪**。背景: standalone 落地脚本用 22 交易日 staleness 剔除掉队因子 (替代"全因子 min 水位"硬闸, 解决推进卡死); 而 research r9/r12 的 `_score_factors` 资格门**仅**"过去 12 月 IC 点数 ≥ max(3, lb//3)=4", **无 staleness** → 停更 ≤ 8 个月的因子 (仍凑得出 ≥4 个历史 IC 点) 继续占因子打分名额, 影响 top-15 因子选择 + cs z-score 分布, 与实盘 standalone 不一致 (standalone 已剔除这些掉队因子)。① **新增参数** `stale_threshold_days` (§3.2): 调仓月末 T 距某因子 ≤T 最新 score 日的**交易日滞后** > 阈值 → 该时点 stale 剔除 (PIT 安全: 只用 ≤T 的因子日期, 无 look-ahead, 某因子"现在"掉队不改变它在历史活跃时点的参与); 默认 `None`=不过滤 (R12 基线口径不变)。② **阈值 22 交易日** (≈1 月, 对齐 standalone `STALE_THRESHOLD_DAYS=22`)。③ **单配置受控对比** (用户指定): 仅 `ICCALMAR / 沪深300 / W10 / K15` 一个口径 (= `R12_300_ICCALMAR_SW_K15_BM_W10`, 对齐 standalone `300_W10`), 做 staleness **off vs on** 两版 (`R15_..._STALE0` / `R15_..._STALE22`), 控制 R12 其余变量不变, 量化 staleness 对结果的影响。④ **残留 PIT 边界** (§10): staleness 仅对齐"哪些因子参与打分"; score.parquet 是事后回填值, 缺"实盘到达时间"元数据 → "回填值 vs 实盘当时实时值"的更深偏差研究侧无法修复, 全区间收益仍偏乐观。strategy_code 代际 **R15_**。
- 2026-06-16 (v0.5.0, r8 W10 费率修正) — 用户指令"检查综合回测费率是否千1.5"触发审计, 发现 §6.5 `commission_multiplier=3.3333` 实际产生**往返千5.833** (rqalpha base 佣金万8 + 现行印花税万5: 万8×3.3333×2+万5=千5.833), 4×偏离用户口径。根因: 原作者按 base 万4.5 估算 (经验条目 rqalpha_commission_multiplier_calc 亦按旧印花税千一)。**修正**: commission_multiplier `3.3333→0.625` (万8×0.625×2+万5=**千1.5**); r8 全量 88+ 策略在新费率下重跑。注: 此前所有 r8 收益均被 4×过高成本拖累 (高换手周度策略受损最重), 修正后收益整体抬升。

## 2. 策略逻辑

### 2.1 市场低效来源

**因子动量效应 (factor momentum)**: 因子收益存在短期持续性 — 风格周期 (宏观环境/流动性环境驱动的风格行情通常以季度-年度为尺度延续)、资金流惯性 (机构调仓缓慢, 拥挤度逐步累积)、信息扩散滞后 (因子背后基本面逻辑被市场逐步定价)。赛马模式不预判哪类因子长期有效, 只跟踪"当下正在生效"的因子, 属于在因子维度上做动量配置。

### 2.2 为何持续

- 风格切换成本高: 机构投资者调仓存在跟踪误差与冲击成本约束, 风格行情不会瞬间反转;
- 因子拥挤是渐进过程: 因子从有效到拥挤到反转通常跨越数月, 月度动量切换以低频方式跟随;
- 低相关排他保证候选池多样性, 避免单一风格行情结束时整池同时失效。

### 2.3 何时失效

- **动量崩溃 (momentum crash)**: 风格急速反转期 (如 2014-12 价值逆袭、2021-02 抱团瓦解), 月度打分来不及反应, 周度衰减检查为唯一防线但确认本身滞后约 1 个月;
- 因子池整体失效 (全市场 alpha 衰减) 时, 策略退化为高换手的 beta;
- 打分窗口短时噪音驱动的因子排名轮换会推高无效换手 (r1 实证: 13×/年换手 × 千二成本 = 12pp/年磨损, 见 rounds/r1/ALIGN_REPORT.md; r2 据此引入 t 阈值 + 频率降档机制)。

### 2.4 与系列策略的差异

| 维度 | standard_factor_calmar_composite_long | 本策略 |
|---|---|---|
| 因子使用 | 静态月度复合 (Calmar 加权 10 因子合成 score) | 动态赛马 (topN 因子独立持有, 不合成) |
| 调仓结构 | 单一月频 | 月度重排 + 周度/隔周衰减替换双频 |
| 打分窗口 | 12m | 6m / 12m (r2; r1 为 3m/6m) |
| 持仓 | top min(100, 10%) | 每因子 topI=30, 穿透 Wn×Wi |
| r3 简化 | — | NN 16 池 / 月度动量 top1 切换 / 无相关排他与衰减检查 (v0.4.0) |

## 3. 参数词汇表

### 3.1 r3 口径: 单组合固定参数 (无扫描矩阵; r1/r2 矩阵口径见确认记录)

| 参数 | 值 (r3) | 含义 | 备注 |
|---|---|---|---|
| `universe` | `hs300` | 股票池 | 000300 成分 (用户确认保持) |
| `factor_pool` | NN 16 因子 | 因子池 | 显式清单见 5.1; 短历史因子 (2025-01 起) 渐进入池, score 停更因子自然退出评比 |
| `top_n` | `1` | 持有因子数 | 纯动量切换 (用户指定) |
| `momentum_window` | `1` 个月 | 动量回看窗口 | 因子 top30 多头组合过去 1 个月收益 (用户指定) |
| `top_i` | `30` | 每因子多头持股数 | 沿用 |

### 3.2 固定参数

| 参数 | 值 | 含义 | 备注 |
|---|---|---|---|
| `top_i` | `30` | 每因子多头持股数 | 因子值降序前 30 (NN 分数天然正向, 见确认记录 v0.4.0 ⑥); HS300 内约前 10% |
| `min_coverage` | `0.5` | 因子入池覆盖率下限 | 评分日 universe 内非空覆盖率 ≥ 50% [假设] |
| `min_history` | `momentum_window + 1 个月` | 因子参与评比下限 | score 覆盖动量窗口即可参赛; remote_* 2025-01 起渐进入池 |
| `rebal_period` | `M` (月末信号) | 月度重排周期 | 每月最后交易日收盘后评分, 下月首交易日执行 |
| `execution_lag` | `1 trading day` | 建仓滞后 | 信号日后下一交易日下单 [沿用系列值] |
| `execution_price` | `close` | 撮合价格口径 | matching_type=current_bar [沿用系列值] |
| `weighting` | `equal × equal` | 权重方式 | 因子等权 Wn=1/top_n, 因子内个股等权 Wi=1/top_i, 穿透 Wn×Wi, 同股多因子命中时权重累加 |
| `benchmark_hs300` | `000300.SH` | 沪深300 基准 | `ricequant_cn_eq_index_quote_1d_close` 列名口径 |
| `initial_cash` | `100000000` | 初始资金 | [沿用系列值] |
| `stale_threshold_days` | `None` (R12 基线) / `22` (r15) | 因子滞后阈值 (交易日) | [r15 新增] 调仓月末 T 距因子 ≤T 最新 score 日的交易日滞后 > 阈值 → 该时点 stale 剔除出因子打分池; PIT 安全 (只用 ≤T 数据), 对齐 standalone `STALE_THRESHOLD_DAYS`; `None`=不过滤 (退回 R12 仅 IC 点数门口径) |

## 4. 信号定义与调仓流程

### 4.1 日历定义

- **月末截面日** T_m: 每月最后交易日 (交易日历 = `ricequant_cn_eq_stock_quote_1d_close` 日期索引);
- **月度执行日**: T_m 后下一交易日 (下月首交易日)。
- r3 无周度/隔周检查环节 (r1/r2 的衰减替换机制已移除, 见确认记录 v0.4.0)。

### 4.2 月度动量评分与切换 (T_m 收盘后, 只用 ≤ T_m 数据)

**Step 1 — 参赛资格**: 因子池 16 个 (5.1 清单), 满足: score 在 T_m 截面可得 (最近 10 个交易日内有数据, 防 stale) 且上月末 T_{m-1} 截面可得 (动量窗口完整) 且 T_m 截面 hs300 内非空覆盖率 ≥ `min_coverage`。

> **[r9/r12/r15 实际口径]** r9/r12 重写打分链路后, 资格门为代码层 `_score_factors` 的"过去 12 月 IC 点数 ≥ max(3, lb//3)=4"(月末面板 `源score.parquet.index ∩ month_ends` 不 ffill, 停更因子停更后月末自动无值), **未实现** r3 文字描述的"最近 10 交易日防 stale"门 → 停更 ≤8 月的因子仍可凑 ≥4 IC 点占打分名额。**r15 起** 由参数 `stale_threshold_days` (§3.2) 显式化该门并对齐 standalone: 调仓月末 T 距因子 ≤T 最新 score 日滞后 > 阈值 (r15=22 交易日) 即在打分阶段 stale 剔除 (`active_factors_at`, PIT 安全)。`None` 时退回 r9/r12 仅 IC 点数门口径。

**Step 2 — 因子动量**: 对每个参赛因子 f:
- 上月末名单: L_f = T_{m-1} 截面 hs300 成分内 score 降序前 `top_i` (NN 分数天然正向, 不做方向调整);
- 动量 M_f = L_f 等权组合 (T_{m-1}, T_m] 区间收益 = mean over L_f (close_adj[T_m]/close_adj[T_{m-1}] - 1)。

**Step 3 — 切换**: 按 M_f 降序 (代码方向声明: `rank(ascending=False)`, 排名 1 = 动量最强), 选 top1 因子;
- 持仓名单 = top1 因子 T_m 截面 score 降序前 `top_i`, 等权 1/top_i;
- 与上月持有因子相同时仍按 T_m 截面刷新名单 (名单内自然换血)。

**标准化口径** (沿 v0.3.0 澄清): 全链路仅消费截面排序信息, 不做也无需做截面标准化。

### 4.3 组合构建与调仓执行 (执行日 close)

1. 目标组合: top1 因子 top_i 股等权, `w_stock = 1/top_i`;
2. `prepare()` 把 T_m 映射到下一交易日; `handle_bar(T)` 仅在映射执行日动作;
3. `StrategyBase.filter_tradable()` + 当前 bar close 有效性过滤 (NaN/≤0 跳过, 份额留现金) [沿用];
4. 先清退非目标持仓 `order_target_percent(obid, 0.0)`, 再逐只设目标权重;
5. 月度全量刷新, 无月中调仓。

### 4.4 预计算-消费两段架构 (P1, r3 轻量版)

- **预计算** (`exploration/precompute_r3.py`): 16 因子 score + close_adj + 成分 → 月度动量榜单 + top1 切换时间线 + targets (`rounds/r3/results/panel/`); 全程 PIT;
- **消费** (`exploration/strategy.py` V3 单类): prepare() 读 targets 查表, handle_bar 零计算。

## 5. 数据合约

### 5.1 因子分数输入 (standard result 域, r3 显式 16 因子清单)

| 因子 | 名称 | score 覆盖 | 月IC均值 (hs300, 快验 2026-06-12) |
|---|---|---|---|
| `other/remote_hy_scores_v0` | 华源 scores_v0 | 2025-01-02 ~ 至今 | +0.097 |
| `other/remote_hy_scores_v2` | 华源 scores_v2 | 2025-01-02 ~ 至今 | +0.118 |
| `other/remote_hy_scores_v3` | 华源 scores_v3 | 2025-01-02 ~ 至今 | +0.122 |
| `other/remote_hy_scores_v3_fast` | 华源 scores_v3_fast | 2025-01-02 ~ 至今 | +0.083 |
| `other/remote_hy_scores_v4` | 华源 scores_v4 | 2025-01-02 ~ 至今 | +0.112 |
| `other/remote_hy_scores_v4_style` | 华源 scores_v4_style | 2025-01-02 ~ 至今 | +0.039 |
| `other/abcm_v3_long` | 华源 ABCM V3 低频版 | 2017-01-03 ~ 2026-03-25 | +0.092 |
| `other/abcm_v3_short` | 华源 ABCM V3 高频版 | 2017-01-03 ~ 2026-03-25 | +0.092 |
| `other/rnn_day_uni` | RNN日线一元 | 2017-01-03 ~ 至今 | +0.039 |
| `other/rnn_day_multi` | RNN日线多元 | 2017-01-03 ~ 至今 | +0.021 |
| `other/rnn_ms_uni` | RNN分钟一元 | 2017-01-03 ~ 2026-03-13 | +0.074 |
| `other/rnn_ms_multi` | RNN分钟多元 | 2017-01-03 ~ 2026-03-13 | +0.073 |
| `other/rnn_multifreq_avg` | RNN多频率等权合成 | 2017-01-03 ~ 2026-03-13 | +0.075 |
| `other/remote_df_factorvae` | 东方 factorvae | 2025-01-02 ~ 至今 | +0.086 |
| `other/remote_df_factorvae_new` | 东方 factorvae_new | 2025-01-02 ~ 至今 | +0.071 |
| `other/remote_gf_agru_dailyquote` | 广发 agru_dailyquote | 2025-01-02 ~ 至今 | +0.101 |

路径: `.data/factor/result/<cat>/<name>/score.parquet` (standard result 域自由读, P3)。
停更因子 (abcm 2026-03-25 / rnn_ms 2026-03-13 后) 按 4.2 Step1 资格条款自然退出当月评比。

### 5.1a r9 受限 AI 因子池 (43 槽位, 12 替换为 remote)

> r9 口径取代 r3 的 NN 16 池。因子池 = **43 个 `internal_ai_*` 槽位**, slot key 保留 internal 名; 其中 12 个按下表替换 **数据源** 为外部 remote 版 (内部 AI 因子被外部因子替换的存量更新)。用户确认保留 43 槽位 (含 2 对塌缩重复: V4/V4_HY 同指 remote_hy_scores_v4, V4_STYLE/V4_STYLE_HY 同指 remote_hy_scores_v4_style)。全部 score.parquet 已确认存在 (`.data/factor/result/other/`)。

**替换名单 (slot key → 数据源)**:

| internal 槽位 (slot key) | 数据源 (实际读取) |
|---|---|
| `other/internal_ai_scores_v0_hy_public` | `other/remote_hy_scores_v0` |
| `other/internal_ai_scores_v2_hy_public` | `other/remote_hy_scores_v2` |
| `other/internal_ai_scores_v3_hy_public` | `other/remote_hy_scores_v3` |
| `other/internal_ai_scores_v4_public` | `other/remote_hy_scores_v4` |
| `other/internal_ai_scores_v4_hy_public` | `other/remote_hy_scores_v4` (与上同源, 重复槽位) |
| `other/internal_ai_scores_v4_style_public` | `other/remote_hy_scores_v4_style` |
| `other/internal_ai_scores_v4_style_hy_public` | `other/remote_hy_scores_v4_style` (与上同源, 重复槽位) |
| `other/internal_ai_factorgcl_public` | `other/remote_df_factorgcl` |
| `other/internal_ai_factorvae_public` | `other/remote_df_factorvae` |
| `other/internal_ai_factorvae_new_public` | `other/remote_df_factorvae_new` |
| `other/internal_ai_hist_public` | `other/remote_df_hist` |
| `other/internal_ai_tra_public` | `other/remote_df_tra` |

**其余 31 槽位** (数据源 = slot key 自身, 不替换): agru_dailyquote / attn / deep_gru / deep_gru_10d / deep_gru_20d / deep_gru_only_day / dl_1 / fimage / ftrans9 / gru_beta / gru_beta_20d / gru_growth / gru_highdiv_20d / gru_pb / gru_roe / gru_roe_20d / mamba_10 / mdd_gru / rnncombbeta / rnncombhs300sz50 / rnncombzz500zz1000 / rnnfund_beta / rnnfund_momentum / rnnfund / rnnfund_t20 / rnnfundbeta / scores_citic1_hy / scores_v0 / scores_v1 / scores_v2 / scores_v3 (均 `internal_ai_*_public` 或本地变体)。

**自然失效槽位** (保留计数, 但赛马中无贡献, 如实声明): `internal_ai_deep_gru_10d`/`deep_gru_20d` (2024-12 起, <12 月历史, 月度面板 min_avail 过滤) + `internal_ai_scores_citic1_hy_public` (30 列=中信一级行业 `CI0050xx.WI`, 非个股, hs300 截面无重叠 → IC/因子收益 NaN → 退出赛马)。**有效赛马池约 40 槽位**。

> **⚠ 池构成事后性偏差 (沿 §10 如实声明, r9 加重)**: r9 池为纯 AI 因子, score 多为回填, 且 NN 模型训练样本可能与 2020-2026 回测区间重叠 (模型类因子固有) → 全区间收益存在系统性高估风险, 三档目标解读必须计入此偏差。

### 5.2 衍生计算输入

| 用途 | matrix unique_name | 状态 |
|---|---|---|
| IC / 多头 NAV / 收益计算 | `ricequant_cn_eq_stock_quote_1d_close_adj` | 已读 matrix md; 后复权 close, 2000-01-04 ~ 2026-06-11 |
| universe: 沪深300 成分 | `ricequant_cn_eq_stock_universe_1d_index_000300_xshg_member` | 已读 matrix md; date × symbol 0/1, 2000-01-04 ~ 2026-06-11, 交易日历 as-of |
| universe: 中证500 成分 (供 csi800 并集) | `ricequant_cn_eq_stock_universe_1d_index_000905_xshg_member` | 已读 matrix md; 同上结构 |

csi800 universe = 当日 000300 成分 ∪ 000905 成分 (中证800 定义即两者之和, 精确推导)。

### 5.3 rqalpha 股票字段映射 [沿用系列值]

| 用途 | rqalpha field | matrix unique_name | 状态 |
|---|---|---|---|
| stock bar | `open` | `ricequant_cn_eq_stock_quote_1d_open` | 已读 matrix md |
| stock bar | `high` | `ricequant_cn_eq_stock_quote_1d_high` | 已读 matrix md |
| stock bar | `low` | `ricequant_cn_eq_stock_quote_1d_low` | 已读 matrix md |
| stock bar | `close` | `ricequant_cn_eq_stock_quote_1d_close` | 已读 matrix md |
| stock bar | `volume` | `ricequant_cn_eq_stock_quote_1d_volume` | 已读 matrix md |
| stock bar | `total_turnover` | `ricequant_cn_eq_stock_quote_1d_total_turnover` | 已读 matrix md |
| stock bar | `prev_close` | `ricequant_cn_eq_stock_quote_1d_prev_close` | 已读 matrix md |
| stock bar | `adj_factor` | `ricequant_cn_eq_stock_quote_1d_adj_factor` | 已读 matrix md; 策略不直接做复权计算 |

### 5.4 上市日映射 [沿用系列值]

rqalpha bridge 使用 `ricequant_cn_cs_basicinfo_listed_date` (编码 `iso`), 经 6.6 extra_mods 配置注入, 用于证券生命周期识别, 不参与信号排序。

### 5.5 分红 / 送转事件流 [偏离系列值, 依据经验池 high 级条目]

| 用途 | matrix unique_name | 状态 |
|---|---|---|
| 分红事件入账 | `ricequant_cn_eq_stock_dividend_event` | 已确认存在; OTIV 事件流 |
| 送转股数调整 | `ricequant_cn_eq_stock_split_event` | 已确认存在; 事件流 |

> [历史经验] **[rqalpha_dividend_split_nav_bias]** — DividendConfig/SplitConfig=off 时除权日 close 下跌但现金/股数不调整, NAV 永久损失; GARP 案例月调组合年化低估 4.57pp。本策略月调+周调、持有期跨除权除息概率高, 属高影响档 → 开启 matrix 模式。
> 来源: rqalpha_dividend_split_nav_bias | 类别: 失败经验 (high)

### 5.6 基准指数 close

| universe | benchmark | matrix unique_name | 列名 | 状态 |
|---|---|---|---|---|
| hs300 | 沪深300 | `ricequant_cn_eq_index_quote_1d_close` | `000300.SH` | 已读 matrix md; 已确认列存在 |
| csi800 | 中证800 | `ricequant_cn_eq_index_quote_1d_close` | `000906.SH` | 已确认列存在 |

注意: 该 matrix 列名为 `.SH` 后缀口径 (非 `.XSHG`)。基准净值按回测 NAV 日期对齐并归一到 1.0; 相对净值 = strategy_nav / benchmark_nav 再归一 [沿用系列值]。rqalpha 内置 benchmark 模块不启用 [沿用系列值]。

### 5.7 universe 设置

每个策略类在 `prepare()` 中以"回测期内曾入选持有名单的全部股票"设置 `_universe_obids`, 由 StrategyRunner 透传给 matrix data source 缩小加载范围 [沿用系列值]。

## 6. 回测约束

### 6.1 PriceLimitConfig

- mode: `off` [沿用系列值]
- 偏差方向: 涨停无法买入/跌停无法卖出未模拟, 月频低频影响有限, 收益小幅高估 (估 < 1pp/年)

### 6.2 SuspensionConfig / volume / slippage

- suspension.mode: `off` [沿用系列值]; 偏差方向: 停牌股可成交假设, 收益与流动性小幅高估
- volume_limit_pct: `None` [沿用系列值]; HS300/CSI800 大盘票, 1e8 资金体量冲击可忽略
- slippage_bps: `5.0` [沿用系列值]

### 6.3 STConfig / DelistConfig

- st.mode: `off` [沿用系列值]
- delist.mode: `off` [沿用系列值]
- 说明: HS300/CSI800 成分内 ST/退市暴露极低

### 6.4 DividendConfig / SplitConfig [偏离系列值: off → matrix]

- dividend.mode: `matrix`
- dividend.matrix_name: `ricequant_cn_eq_stock_dividend_event`
- split.mode: `matrix`
- split.matrix_name: `ricequant_cn_eq_stock_split_event`
- 依据: 经验池 rqalpha_dividend_split_nav_bias (high); 大盘股池高分红, off 将系统性低估 NAV 2-5pp/年

### 6.5 commission

- commission_multiplier = `0.625`, tax_multiplier = `1.0` [r8 修正, 见 v0.5.0 记录]
- 口径 (综合往返千1.5): rqalpha base 佣金 万8/边, 印花税现行 万5/卖 (rqalpha 已从千一降到万5)。
  `万8 × 0.625 × 2(双边) + 万5(卖) = 千1.5` 综合往返费率。
  买入佣金 万5, 卖出佣金 万5 + 印花税 万5。计算规则见经验条目 rqalpha_commission_multiplier_calc。
- **历史修正**: r1-r9 误用 `3.3333` (作者按 base 万4.5 估算, 实际 base 万8 + 印花税万5 → 往返 **千5.833**, 4×偏高)。
  r8 W10 改回 `0.625` 达成用户口径"综合往返千1.5"; 全量重跑生效。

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

- frequency = `1d`; matching_type = `current_bar`; stock_t1 = `true`
- handle_bar 频率: `1d` 每交易日触发; 仅映射执行日 (月度/周度信号日的下一交易日) 执行调仓, 其余 bar 直接返回
- 调仓时点实现: **B 方案 — handle_bar 内自判** (prepare() 预先生成 执行日 → 目标组合 映射 dict, handle_bar 查表), 不依赖 mod_scheduler [沿用系列值]
- 下单 API: `order_target_percent` — 先清退非目标持仓到 0, 再按穿透权重 w_stock 逐只设置
- 策略类骨架: `class Strategy(StrategyBase)` + 63 个参数变体类 (类工厂循环生成, 见 SPEC.8); 每类按 strategy_code 在 `prepare()` 读取预计算面板中对应组合的 `targets/{strategy_code}.parquet`
- context 自定义状态: `context.fmt_target_map` (执行日 → {obid: weight}), `context.fmt_universe_obids`
- run() 参数清单: `start_date=2015-01-01`, `end_date=2026-06-11`, `initial_cash=100000000`, `frequency=1d`, `matching_type=current_bar`, `commission_multiplier=0.625`, `tax_multiplier=1.0`, `slippage_bps=5.0`, `constraints=BacktestConstraints(dividend=DividendConfig(mode="matrix", ...), split=SplitConfig(mode="matrix", ...))`, `extra_mods` 见 6.6, benchmark 不启用内置模块 (报告层对照)
- 前置预计算: `exploration/precompute_panel.py` 必须先于回测运行, 产出 `rounds/r{N}/results/panel/` (4.5 两段架构); strategy.py 仅消费面板, handle_bar 零计算
- 回测执行计划: 64 个策略类 (V2) 按 universe 分 2 批跑 (共享 matrix 加载), 预估单类全区间数分钟、全矩阵小时级; StrategyRunner 顺序跑全部类

> [历史经验] **[circuit_breaker_deadlock]** — 组合级回撤熔断存在死锁/死亡螺旋风险; 本策略的风险控制全部放在因子层 (衰减替换), 不设组合级 NAV 熔断。
> 来源: circuit_breaker_deadlock | 类别: 失败经验
>
> [历史经验] **[rqalpha_open_execution_timing]** — handle_bar 收盘触发 + current_bar 收盘撮合; 本策略月/周频、T+1 close 建仓, 对执行时点不敏感, 单循环即可。
> 来源: rqalpha_open_execution_timing | 类别: 失败经验

## 8. 策略集声明

**r15 (staleness 实盘对齐) 单配置受控对比**: 基底 = `R12_300_ICCALMAR_SW_K15_BM_W10` (ICCALMAR α=0.3 / 沪深300 / W10 周度微调 10% / K15 / N30 / LB12 / MKTZ / BM1.5 / CSN / SW / IC加权), 唯一变量 `stale_threshold_days`:

| class | strategy_code | stale_threshold_days | 含义 |
|---|---|---|---|
| `R15_300_ICCALMAR_SW_K15_BM_W10_STALE0` | 同名 | `None` | staleness off = R12 基线复现 (仅 IC 点数门) |
| `R15_300_ICCALMAR_SW_K15_BM_W10_STALE22` | 同名 | `22` | staleness on = 22 交易日 PIT 活跃因子门 (对齐 standalone) |

> 对照口径: 两类同批回测 (规避跨批次上下文漂移), STALE0 应与 rounds/r12 同配置结果一致 (回归校验); STALE22 - STALE0 的差异即 staleness 对因子选择/收益的净影响。回测区间 / 基准 / 成本沿 r12 (§9.0)。

**r3 (V3) 单策略声明**:

| class | strategy_code | universe | factor_pool | top_n | momentum_window | top_i |
|---|---|---|---|---|---|---|
| `Strategy` | `FMT_NN_H3_TOP1_M1_V3` | hs300 | NN 16 (5.1 清单) | 1 | 1 个月 | 30 |

报告层基准声明: `benchmark_code=000300.SH`, `benchmark_field=ricequant_cn_eq_index_quote_1d_close`, `benchmark_name=沪深300`。

> r1 (V1, 144 类) / r2 (V2, 64 类) 代际枚举见 git 历史 SPEC v0.2.1 / v0.3.0; 产物保留于 rounds/r1, r2。

## 9. 回测区间与预期

### 9.0 r9 口径 (当前, 取代下方 r3 区间)

- **回测窗口**: `2020-01-01 ~ 2026-06-12` (用户确认, AI 池覆盖强制; 见 v0.6.0 记录)
- **universe**: hs300; **benchmark**: `000300.SH` (报告层超额对照)
- **调仓时点** (P13 铁律): 月底 + 周末 T 计算信号 → **T+1 close** 成交; 周度增量微调 n ∈ [10%, 20%]
- **成本**: 单边千1.5 (`use_flat_rate_cost=True`, StrategyRunner 默认; P13)
- **initial_cash**: 100000000

**r9 目标 (三档 + base)**:

| 档位 | 相对年化 (超额年化) | 相对回撤 (超额 MDD) | base 通用要求 |
|---|---|---|---|
| **挑战 (challenge)** | ≥ 30% | ≥ -15% (回撤 ≤15%) | **月度环比连续相对回撤数 ≤ 2** (超额 NAV 月环比最长连续下跌 ≤ 2 月) |
| **推荐 (recommended)** | ≥ 20% | ≥ -10% | 同上 |
| **稳健 (robust)** | ≥ 15% | ≥ -5% | 同上 |

> base 指标 = `_monthly_excess_smoothness`: 超额 NAV (strategy_nav/benchmark_nav) 月末重采样, 月环比收益 < 0 视为"相对回撤月", 取最长连续 streak; 目标 streak ≤ 2。三档按 (相对年化, 相对回撤) 双门同时满足判定; 越高档越优, 取满足档位最高者为冠军候选。

**r9 异常检测基线** (沿用 §9 下方区间, 仅窗口/池不同):

| 指标 | 合理区间 | 异常触发 (→ align full) |
|---|---|---|
| 年化收益 | 10% ~ 40% (纯 AI 池, 2020+ 强样本) | > 55% 或 < -5% |
| 超额年化 | 10 ~ 35pp | > 45pp (疑过拟合/事后偏差) |
| 超额 Sharpe | 0.5 ~ 2.5 | > 3.5 |
| 超额最大回撤 | -3% ~ -20% | < -30% |
| 年化单边换手 | 2× ~ 16× (含周度微调) | > 25× |

### 9.1 r3 区间 (历史, 保留)

- 起止时间: 2015-01-01 ~ 2026-06-11
- initial_cash: 100000000

| 参数 | 值 |
|---|---|
| `start_date` | `2015-01-01` (r4 全量因子池, 2015 起回测) |
| `end_date` | `2026-06-11` (close_adj 与指数 close 末日) |
| `initial_cash` | `100000000` |
| `frequency` | `1d` |
| `report_benchmark` | hs300=`000300.SH`; csi800=`000906.SH` (报告层对照, 内置 benchmark 不启用) |

**预期范围 (异常检测基线, 用户确认 2026-06-12)**:

| 指标 | 合理区间 | 异常触发 (→ align full) |
|---|---|---|
| 年化收益 | 15% ~ 30% (用户预期) | > 45% 或 < 0% |
| 年化超额 (vs universe 基准) | 5 ~ 22pp | > 30pp |
| Sharpe | 0.3 ~ 1.5 | > 2.5 |
| 最大回撤 | < 40% (用户预期; 区间含 2015 股灾) | > 50% |
| 年化单边换手 | 2× ~ 12× | > 20× (top_n=1 组合预计最高) |

**预期产物**: 单策略类输出 `nav.csv` / `benchmark_nav.csv` / `portfolio.parquet` / `trades.csv` / `positions.parquet` / `summary.json` / `statistic_all.csv` / `statistic_by_year.csv` + BACKTEST_REPORT.md; `charts/` 含 NAV/超额/回撤图 [沿用]。

**增量快照输出 (r3)**:

| 产物 | 落点 | 内容 |
|---|---|---|
| 月度动量榜单 | `rounds/r3/results/panel/monthly_momentum.csv` | 月末 × 参赛因子: 动量 M_f / 排名 / 是否当选 top1 / 资格状态 (stale/覆盖不足标注) |
| 切换时间线 | `rounds/r3/results/panel/switch_timeline.csv` | 月末 × top1 因子 / 是否切换 / 名单换血率 |


**中间验证锚点 (r3)**: (a) 每月当选 top1 因子的动量 M_f 必为当月参赛因子最大值; (b) targets 每个执行日权重和 = 1.0 (top_i 满额) 或按可得标的数等权; (c) 切换时间线中 top1 因子必在当月参赛资格名单内 (score 非 stale)。

## 10. 前视偏差与边界清单

- [x] **动量窗口 PIT**: T_m 评分只用 ≤ T_m 的 score/close_adj; 动量 = (T_{m-1}, T_m] 已实现收益, 名单 L_f 取自 T_{m-1} 截面 (无未来信息)。
- [x] **持仓名单 PIT**: 持仓名单用 T_m 截面 score, T_m+1 交易日执行 (T+1 close)。
- [x] **渐进入池**: 短历史因子 (2025-01 起) 满足动量窗口后才参赛; 停更因子按 stale 条款自然退出, 不回溯剔除。
- [x] **⚠ 池构成事后性偏差 (沿 v0.2.1 如实声明)**: 16 个 NN 因子为今日存量池 (2025-2026 年标准化入库), score 多为回填 — 2020-2024 段的"7 因子池"构成本身含事后选择; 且 NN 模型训练样本可能与回测区间重叠 (模型类因子固有), 全区间收益存在系统性高估风险, 解读时必须计入。
- [x] **score 上游 PIT**: standard FactorRunner 产物自带 PIT (双 index 体系), 策略层不二次加工。
- [x] **预计算 PIT 自检**: precompute_r3.py 输出按信号日索引, 锚点 (a)(c) 自检覆盖。
- [x] **[r15] staleness PIT 安全**: `active_factors_at(T)` 只用因子 ≤T 的日频 score 日期判滞后, 无 look-ahead — 某因子"现在"掉队不改变它在历史活跃时点的参与 (与当前时点/水位解耦)。
- [ ] **⚠ [r15 残留] score 回填值 vs 实盘实时到达值**: score.parquet 为事后回填的日频面板, 缺"实盘到达时间"元数据。staleness 仅能对齐"哪些因子参与打分"(用最新有效 score 日近似可见性), **无法**还原"某因子在历史 T 时点实盘是否已到达" → research 仍可能用了实盘当时未到的回填值, 全区间收益偏乐观。研究侧无解, 需实盘 standalone 落库 PIT 时间戳后才能完全消除。


## 历史经验

| 标签 | 类别 | 注入位置 | 处置 |
|---|---|---|---|
| rqalpha_dividend_split_nav_bias | 失败 (high) | SPEC.5.5 / SPEC.6.4 | 采纳: dividend/split 开 matrix 模式 (偏离系列 off 口径) |
| rqalpha_commission_multiplier_calc | 理论 (medium) | SPEC.6.5 | 采纳: 沿用系列成本口径并标注计算规则出处 |
| circuit_breaker_deadlock | 失败 | SPEC.7 | 采纳: 不设组合级 NAV 熔断, 风控仅在因子层 |
| rqalpha_open_execution_timing | 失败 | SPEC.7 | 评估: 月/周频对执行时点不敏感, 单循环 current_bar 即可 |
| diagnosis_priority_chain | 方法论 (high) | (align 阶段使用) | 记录: 回测偏差诊断按 框架差异→数据→实现 顺序 |

检索记录: 扫描 `.data/experience/auto-strategy-replicate/panyue/` 13 条, 命中 5 条注入; `赛马/因子轮动/衰减` 关键词全池 grep 命中 1 条 (circuit_breaker_deadlock)。
