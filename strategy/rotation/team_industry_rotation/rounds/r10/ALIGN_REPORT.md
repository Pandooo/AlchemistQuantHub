# ALIGN REPORT - team_industry_rotation

> 生成日期: 2026-06-04
> 模式: full
> Round: r10
> 原始来源: TEAM行业轮动策略：四主体行为解构与信号合成 (天风证券)

## §0 概览

r10 已补齐 forward 缺口: 在同一 round 下完成三策略 backtest、diagnostics 和 full align, 未创建新 round。

结论: **不建议 standard 入库**。策略一/二已基本进入可解释偏差区间, 但策略三 Wind A 版基金 T 因子仍方向相反, A10/A11/A12 为 flag 级偏差。

| 项 | 结果 |
|---|---:|
| backtest 策略数 | 3 |
| backtest 失败数 | 0 |
| SUSPECT | 0 |
| 自动 spec_diff 可匹配锚点 | 0 |
| 手工 diagnostics 锚点 | 14 |
| flag 锚点 | 3 |
| standard_ready | false |

## §3 结果差距审查

### §3.1 锚点对齐

#### 终态策略指标

| 策略 | 原文/预期 | r10 实际 | 判定 |
|---|---:|---:|---|
| 策略一 年化收益 A4 | 17.03% / 15%-19% | 15.43% | within 区间, 略低于原文点值 |
| 策略一 年化超额 A5 | 8.75% | 7.05% | below, 同方向 |
| 策略一 超额最大回撤 A6 | -20.72% | -16.64% | above, 回撤更小 |
| 策略二 年化收益 A7 | 18.05% / 16%-20% | 14.10% | below |
| 策略二 年化超额 A8 | 9.77% | 5.82% | below |
| 策略二 信息比率 A9 | 1.19 | 0.7090 | below |
| 策略三 年化收益预期 | 10%-15% | 2.82% | flag |

#### 中间诊断锚点

| 锚点 | 原文值 | r10 实际 | 判定 |
|---|---:|---:|---|
| A1 趋势单因子多空年化超额 | 9.43% | 9.27% | within |
| A2 拥挤度单因子多空年化超额 | 4.11% | 1.75% | below |
| A3 趋势+拥挤二因子多空年化超额 | 11.82% | 9.43% | below, 同方向 |
| A10 基金 T top3 多头年化超额 | 9.81% | -6.92% | flag, 方向相反 |
| A11 基金 T top3-bottom3 多空年化 | 13.75% | -8.29% | flag, 方向相反 |
| A12 基金 T 2023以来多空年化 | 16.34% | -19.94% | flag, 方向相反 |

#### 因子 IC

| factor | alpha_rank_ic | t | hit_rate | 判定 |
|---|---:|---:|---:|---|
| trend | 0.0429 | 1.64 | 59.06% | 正向 |
| crowd_alpha | 0.0184 | 0.85 | 53.80% | 弱正向 |
| two_dim | 0.0511 | 2.33 | 60.82% | 正向 |
| financial | 0.0271 | 1.55 | 50.88% | 弱正向 |
| composite | 0.0471 | 2.64 | 55.56% | 正向 |
| fund | -0.0212 | -1.15 | 47.37% | 负向, 需继续排查 |

P36 截面排名: trend Spearman 0.9622, crowd 0.7833, composite 0.5326, fund 0.1500。基金 T 的 p36 截面方向未反, 但排序解释力很弱。

### §3.2 数据合约复审

| 检查项 | 当前口径 | 原文需求 | 判定 |
|---|---|---|---|
| 基金池 | Wind A: 契约型开放式、非指数、初始份额, 股票型/灵活配置/文本偏股 | 公募主动权益基金 | 已按用户确认执行 |
| 重复基金治理 | Wind `f_info_isinitial=1` | 剔除重复基金 | Wind 无 Gild `maincode`; 可解释但仍是差异 |
| 持仓口径 | Wind 持仓表按 `f_prt_stkvaluetonav` 取前十大 | 基金重仓股 | 合理近似; Wind 无 serialnumber |
| 市值占比 | Wind `s_dq_mv`; 已验证等于 `float_a_shr_today * s_dq_close_today` 的流通 A 股市值口径 | Wind 流通市值 | 合格 |
| stock_hot 分母 | 已修正为全市场市值分母 | 全市场市值占比 | 已修复实现偏差 |
| PIT | `ann_date <= T`, `biz_date=f_prt_enddate` | 披露后使用 | 合格 |
| 最新 raw 水位 | Wind raw 到 2026-06-03, T 分数最新完整报告期为 2026Q1 | 季报完整期 | 警告可接受: Q2 未形成下一期 T |

数据层结论: Wind 全历史数据和 A 基金池已补齐, 但策略三方向仍反。下一轮应优先查基金 T 公式细节和 Wind 持仓表语义, 不能继续归因于“没数据”。

### §3.3 显性信息对比

| 环节 | SPEC/代码 | 原文 | 等价性 |
|---|---|---|---|
| 趋势 | 52 周线性加权 IR | p4 | 等价, A1 已贴近 |
| 拥挤度 | turnover/vol/beta 三项 Z-score 等权 | p6 | 主公式等价, 组件代理仍有偏差 |
| 财报景气 | RiceQuant 单季基础 + EMA15 + 4 周边际 | p10 | 原文 EMA 参数未披露, 已按 p36 搜索 |
| 分析师扩散 | GoGoal p14 base + MA7 | p14-p15 | 顶层公式等价, `weight_i` 组合细节原文未披露 |
| 基金 T | `stock_hot = holding_fund_share - mv_share`; `IFL = W(t-1) * delta_stock_hot`; MA3 | p20-p21 | 顶层等价, 但结果反向 |
| 行业映射 | `mean(delta_w * fund_score)` | p20-p22 | 等价, r9/r10 未改符号 |

### §3.4 隐含信息对比

| 隐含决策 | 当前处理 | 判定 |
|---|---|---|
| 财报 EMA15 | 用 p36 中间排名搜索, 不用收益拟合 | 合理但需保留审计标记 |
| 分析师 MA7 | 用 p36 中间排名搜索, 不用收益拟合 | 合理但需保留审计标记 |
| `weight_i=coverage_ratio*star_rating_1ym/5` | 原文只披露覆盖比例和预测准确性两类来源 | 存疑但不解释策略三偏差 |
| Wind A 基金池 | 用户确认保守池, 不扩到混合型大类 | 合理; 若后续改 B 需先改 SPEC |

### §3.5 代码偏差判定

已发现并修复一项实现偏差:

| 位置 | 偏差 | 修复 |
|---|---|---|
| `data/pipeline/sources/wind/cn_fund_stock_portfolio/build_team_fund_factor_matrix.py` | Wind stock_hot 的市值占比分母曾只覆盖被基金持有过的股票集合 | 改为加载 Wind 市值全市场列作为分母, 重建 Wind T 矩阵并重跑 r10 |

修复后 A10/A11/A12 与基金 IC 没有改善, 说明当前主要偏差不在该实现点。

### §3.6 per-anchor 审计意见

#### A10/A11/A12: 基金 T 方向相反

- 偏差: A10 -6.92% vs 9.81%, A11 -8.29% vs 13.75%, A12 -19.94% vs 16.34%.
- 偏差幅度: 方向相反.
- 归因标签: `[FACTOR_SPEC]` + `[DATA_CONSUME]` 待进一步拆分.
- 证据:
  - Wind A 数据、PIT、全市场市值分母均已修复.
  - fund alpha_rank_ic = -0.0212, t=-1.15, hit_rate=47.37%.
  - p36 fund Spearman 仅 0.1500, 中间截面对齐弱.
- 建议方向: 不 standard; 下一轮只排查基金 T 构造链, 包括 Wind 持仓是否应取全持仓还是重仓股、`W(t-1)` 是否使用组合权重或归一化权重、`stock_hot` 的股票池分母、基金样本是否需原文更宽主动权益池.
- 优先级: [高].

#### A2/A3: 拥挤度偏低

- 偏差: A2 1.75% vs 4.11%, A3 9.43% vs 11.82%.
- 偏差幅度: 中.
- 归因标签: `[DATA]`.
- 证据:
  - crowd alpha_rank_ic 仍为正, 方向正确.
  - 深度诊断显示 `crowd_stock_vol_barra_beta` 多空 8.66%, 优于当前 beta_stock_calc 口径.
- 建议方向: 保持当前主策略口径; 若后续追求 p6-p8 更贴近, 优先确认原文 Wind beta 口径而不是调参数.
- 优先级: [中].

#### A7/A8/A9: 策略二偏低

- 偏差: 年化 14.10% vs 18.05%, 年化超额 5.82% vs 9.77%, IR 0.7090 vs 1.19.
- 偏差幅度: 中.
- 归因标签: `[FACTOR_SPEC]` + `[DATA]`.
- 证据:
  - composite IC 为 0.0471, t=2.64, 方向正确.
  - composite p36 Spearman 0.5326, 仍有中间排名偏差.
  - 分析师 `weight_i` 组合细节原文未完全披露.
- 建议方向: 暂不为终态指标做拟合; 等基金 T 分支解决后再统一评估是否需要重读 p14 权重细节.
- 优先级: [中].

## §4 SPEC 审计

### §4.2 SPEC-报告参数对齐

主要参数均有报告页码或用户确认来源。仍需保留审计标记的项:

| 参数 | 状态 | 备注 |
|---|---|---|
| `financial_ema_span=15` | 用户授权搜索 | 原文只写 EMA |
| `analyst_ma_window=7` | 用户授权搜索 | 原文只写 MA |
| `weight_i` | 原文未披露组合细节 | 当前乘法映射 |
| `active_equity_fund_pool` | 用户确认 A | 保守池, 不含 Wind `混合型` 大类 |

### §4.3 实现细节覆盖

`check_impl_details.py` 结果: 数据预处理、参数优化为“部分覆盖”; 标的筛选、调仓执行、资金管理、评价方式为“可能已覆盖”。缺口主要是原文未披露的去噪窗口和分析师权重组合细节。

### §4.4 参数拟合行为审计

`check_fitting_behavior.py` 未发现拟合行为候选: total=0。EMA15/MA7 的搜索目标已写入 SPEC, 且使用 p36 中间排名锚点, 没有使用收益、Sharpe、回撤等终态绩效。

## §5 引擎合规

`check_backtest_engine_compliance.py` 静态扫描结果:

| 项 | 结果 |
|---|---:|
| files_scanned | 1 |
| violations | 0 |

backtest 通过 `StrategyRunner` + `RQAlphaPlusRunner`; `handle_bar` 不直接读取 matrix/parquet, 只消费 prepare 预加载面板。

## §6 经验启示

本轮新增经验:

1. 基金 T 的 stock_hot 市值占比分母必须是全市场, 不能被当前持仓股票集合裁剪。
2. Wind `s_dq_mv` 在样本检查中等于 `float_a_shr_today * s_dq_close_today`, 可作为流通 A 股市值字段候选; 不应误判为总市值。
3. 即便基础数据和基金池修复完成, 若基金 T IC 和 long-short 同时为负, 不应 standard, 也不应反向改符号; 应回到原文公式和持仓表语义重审。

## 下一步

标准化门控: **未通过**。

建议下一轮只聚焦策略三基金 T:

1. 复查原文 p20-p25 中 `stock_hot`、`IFL`、基金池和重仓股定义, 不按结果反推符号。
2. 对 Wind 持仓做两组 read-only 变体: 前十大 vs 全持仓, A 池 vs 宽主动权益池, 仅看 p36 fund rank / IC / A10-A12, 不直接入策略。
3. 若变体有原文支撑, 先改 SPEC, 再重建矩阵和 backtest。
