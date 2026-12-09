# SPEC — csi800_style_ai_committee

> **用途**: AI 委员会制策略 research 合约。任何代码、回测、ledger replay 或 standard 入库前都必须先按本文件对齐。
>
> **★ StrategyBase 注册字段 (必填, 与 strategy.py Strategy 类一一对应)**:
> - **strategy_code**: `CSI800_STYLE_AI_COMMITTEE_V1`
> - **strategy_name**: `中证800四风格AI委员会量化多头`
> - **author**: `panyue`
> - **version**: `0.1.0`
> - **category**: `active`
> - **horizon**: `M`
> - **asset**: `stock`
> - **turnover**: `mid`
> - **description**: `2024-01 至 2025-12, 中证800样本池, 每月底调仓, 由成长/价值/大盘/小盘四风格研究员与manager动态配置标准因子`
>
> **★ SPEC 独有字段**:
> - **来源类型**: `self_designed`
> - **pipeline_plugin**: `auto-strategy-ai-committee`（注：该插件已于 2026-12-08 卸载，此处仅保留历史研究来源记录）
> - **pipeline_method**: `committee_factor_allocation`
> - **研究类型**: `custom`

---

## SPEC.1 来源

- **策略来源**: 用户自研设想, 首个 AI 委员会制策略 smoke 项目。
- **策略大类**: 量化多头 (`active`); 标的池限定中证800, 中证800仅作评价基准, 不作主动偏离/跟踪误差约束。
- **研究目标**: 构建一个可审计、可 replay、无前视的 AI 驱动月频因子配置策略; research 阶段允许实时 AI 决策, replay / align / standard 阶段只读 `decision_ledger`。
- **当前阶段**: `r4_spec_driven_research_pack`; 已确认研究员输入由 SPEC 的 `research_input_contract` 定义, 初始 feature pack 不再向研究员暴露 benchmark weights、全因子相关性和 symbols sample; 相关性在 manager 形成候选池后由确定性 diagnostics 生成。
- **禁止事项**: standard 入库前不得实时调用 AI; 不得用缺失市场状态指标的替代变量临时凑数; 不得在 `handle_bar()` 读取未来数据或全量 parquet。

## SPEC.2 策略逻辑

策略假设: A 股风格收益和因子有效性具有 regime 切换特征。单一固定因子权重难以及时适应成长/价值/大盘/小盘之间的相对强弱变化; AI 委员会通过结构化输入包读取历史因子状态、风格状态与市场状态, 在调仓日前形成当期因子配置意见。

执行边界:

- 调仓日为每月最后一个交易日。
- 每个调仓日 `rebalance_date` 的 AI 输入截止为前一交易日 `asof_date`; 不允许把调仓日及之后的数据交给 agent。
- 非调仓日不运行委员会, 只处理 ST、停牌、涨跌停、退市、风控清仓等执行问题。
- manager 只能输出因子配置、风格倾斜、风险预算与组合约束; 组合优化与回测撮合必须由 deterministic runner 完成。

## SPEC.3 参数词汇表

| 参数 | 含义 | 当前值 | 约束/说明 |
|---|---|---|---|
| `start_date` | 回测起始 | `2024-01-01` | 用户指定 |
| `end_date` | 回测截止 | `2025-12-31` | 用户指定 |
| `universe` | 样本池 | 中证800 (`000906.XSHG`) | matrix: `ricequant_cn_eq_stock_universe_1d_index_000906_xshg_member` |
| `benchmark` | 比较基准 | `000906.XSHG` | 中证800 |
| `strategy_type` | 策略大类 | `active` | 纯股票量化多头; 中证800只是 universe 和评价基准 |
| `rebalance_frequency` | 调仓周期 | 月频 | 每月底最后一个交易日 |
| `asof_policy` | AI 信息截止 | `previous_trading_day` | 调仓日只能看该 bar 之前历史数据 |
| `target_relative_return_annual` | 目标相对中证800年化收益 | `10%` | 用户指定; align gate |
| `target_max_drawdown` | 目标最大回撤 | `10%` | 用户指定; align gate |
| `tracking_error_target` | 目标跟踪误差 | `N/A` | 当前不是指增, 不作为约束 |
| `max_turnover_monthly` | 单次双边换手上限 | `TBD` | 用户未指定; r1 记录但不 hard gate |
| `rounds_default` | 圆桌默认最大轮数 | `2` | 当前 r3 快速测试协议; 实际轮数由 manager 主动发起 |
| `rounds_max` | 圆桌最多轮数 | `2` | manager 达到该轮次后不得继续发起新轮次, 必须给出配置或 decision_failed |
| `fallback_policy` | 委员会失败 fallback | `reuse_previous_or_cash` | r1 首期无上一期时现金; smoke 脚本可生成 `fallback_no_llm` ledger, 不作为收益声明 |
| `initial_factor_pool_r1` | r1 候选因子 | `NP_TTM_YOY`, `EP_TTM`, `MKT_CAP`, `SM_MKT_CAP` | 成长/价值/大盘/小盘各 1 个, 用于机制 smoke |
| `benchmark_weight_policy_r2` | r2 基准权重 | `market_cap_proxy_smoke` | 官方中证800成分权重 matrix 暂缺; r2 仅用市值权重 proxy 验证组合链路, 不作为正式收益结论 |
| `benchmark_usage_r4` | 基准使用方式 | `evaluation_only` | 研究员输入不看 benchmark weights; 回测结果与中证800净值比较 |
| `max_active_weight_r2` | r2 单票主动权重 | `1%` | smoke 约束; 正式回测需在有官方成分权重后复核 |
| `covariance_lookback_days_r2` | r2 风险模型窗口 | `120` | 使用个股收益对角协方差 smoke |
| `max_holdings_active` | active 多头最大持仓数量 | `100` | 组合优化硬约束 |
| `max_weight_active` | active 多头单票持仓上限 | `5%` | 约束可行性不足时仅放宽到 `1 / n_selected` |
| `active_optimizer_policy` | active 多头组合构建 | `convex_alpha_l2_top_alpha` | 先取 alpha 前 100, 再走 `quant_core.optimizer` CVXPY 通用优化器 |
| `active_l2_reg` | active 多头 L2 正则 | `1e-3` | 防止权重过度集中; 求解失败才 fallback 到旧 alpha 加权 |

## SPEC.4 AI 委员会流程

固定角色:

| 角色 | 标识 | 职责 |
|---|---|---|
| manager | `manager` | 汇总辩论, 输出结构化 JSON 决策 |
| 成长研究员 | `growth` | 评价成长因子、成长风格风险收益与景气位置 |
| 价值研究员 | `value` | 评价价值因子、估值分位与价值陷阱风险 |
| 大盘研究员 | `large_cap` | 评价大盘风格、流动性与基准偏离 |
| 小盘研究员 | `small_cap` | 评价小盘风格、拥挤度与流动性风险 |

流程:

1. 每个研究员读取同一个由 SPEC `research_input_contract` 编译出的 PIT feature pack, 先给初始因子选择、权重建议、风险提示; 可在 `agent_workspace_path` 临时工作区写脚本做数据分析, 但不得写入 ledger / feature pack / resource manifest。
2. 初始研究后先进入 manager gate; manager 必须输出顶层 `next_round_decision`。只有 `next_round_decision.action="continue_discussion"` 且未达 `rounds_max` 时, 才启动下一轮研究讨论。
3. 每轮四位研究员并行发言, 轮次之间串行, 下一轮只能读取初始意见和此前已经完成轮次的全部发言。每轮研究员必须评价其他风格观点并维护自身风格论证。
4. manager 先形成候选因子池; 系统随后对候选池生成 `post_selection_diagnostics` (相关性、覆盖重叠、缺失因子), 再把 diagnostics 交回 manager 做最终取舍。
5. manager 若决定结束, 输出 JSON: `next_round_decision`, `selected_factors`, `factor_weights`, `style_tilts`, `risk_budget`, `portfolio_constraints`, `post_selection_diagnostics_review`, `rejected_factors`, `confidence`, `rationale`。达到 `rounds_max` 时 `next_round_decision.action` 不得继续讨论, 必须是 `final_decision` 或 `decision_failed`。
6. JSON schema 校验失败则重试; 仍失败则该调仓日标 `decision_failed`, 按 `fallback_policy` 处理。
7. 每个调仓日必须生成 `decision_process/<rebalance_date>.json`, 完整串联 feature pack、资源清单、prompt、研究员 raw response、manager raw response、post-selection diagnostics、committee report 和 decision ledger; 缺失该文件不得进入正式 replay。

## SPEC.5 数据合约

### r4 研究输入合约

当前策略的研究员输入由 `rounds/r4/config/research_input_contract.json` 定义:

- `benchmark_weights=false`: 本策略不是指增, 不把中证800权重作为研究员证据。
- `factor_correlation_snapshot=false`: 不在初始研究包中放全因子相关性; 只在候选池形成后做 `post_selection_diagnostics`。
- `symbols_sample=false`: 不给股票样例列表, 只给样本池规模、覆盖率、行业/市值/风格分布等统计。
- `style_views=[growth,value,large_cap,small_cap]`: style_state 只按四个研究员视角投影, 不暴露无关风格。
- agent 可在 `agent_workspace_path` 临时目录写分析脚本和中间结果; 这些路径进入 execution manifest / decision process 审计。

允许输入:

| 类型 | 名称/路径 | 用途 | r1 状态 |
|---|---|---|---|
| `factor_standard` | StateIndex `factor_standard` | 因子池发现与元信息 | 可用 |
| `factor_cache` | `.data/cache/factor/growth/np_ttm_yoy/score.parquet` | 成长风格 r1 score | 可用 |
| `factor_cache` | `.data/cache/factor/value/ep_ttm/score.parquet` | 价值风格 r1 score | 可用 |
| `factor_cache` | `.data/cache/factor/size/mkt_cap/score.parquet` | 大盘风格 r1 score | 可用 |
| `factor_cache` | `.data/cache/factor/size/sm_mkt_cap/score.parquet` | 小盘风格 r1 score | 可用 |
| `matrix` | `.data/matrix/ricequant_cn_eq_stock_universe_1d_index_000906_xshg_member.parquet` | 中证800 PIT 成分 | 已读同名 `.md`, 可用 |
| `matrix` | `.data/matrix/ricequant_cn_eq_stock_quote_1d_close.parquet` | 交易日历/价格回测 | 已读同名 `.md`, 可用 |
| `matrix` | `.data/matrix/ricequant_cn_eq_stock_quote_1d_suspended.parquet` | 停牌处理 | 已读同名 `.md`, 可用 |
| `matrix` | `.data/matrix/ricequant_cn_cs_st.parquet` | ST 处理 | 已读同名 `.md`, 可用 |
| `matrix` | `.data/matrix/ricequant_cn_eq_stock_valuation_1d_market_cap.parquet` | r2 市值权重 proxy | 已读同名 `.md`, 仅 smoke |
| `matrix` | `.data/matrix/gild_cn_eq_stock_index_weight_1d_index_000906_xshg_weight.parquet` | r3 中证800官方权重事件快照 | 已读同名 `.md`, 可用 |
| `matrix` | `.data/matrix/ricequant_cn_eq_index_indicator_1d_pe_ttm.parquet` 等 9 个 RQ 指数指标 | 指数估值分位、市值、股息率 | 已读同名 `.md`, 可用 |
| `matrix` | `.data/matrix/gild_cn_fi_rate_1d_yield_rate.parquet` | FED 模型/股债性价比无风险利率 | 已读同名 `.md`, 可用 |
| `matrix` | `.data/matrix/mkt_cn_eq_stock_barra_cne5_1d_growth.parquet` 等 CNE5 暴露 | 成长/价值/大盘/小盘风格暴露 | 已读同名 `.md`, 可用 |
| `matrix` | `.data/matrix/ricequant_cn_eq_stock_turnover_1d_month.parquet` | 换手率分位/拥挤度 | 已读同名 `.md`, 可用 |
| `matrix` | `.data/matrix/gild_cn_eq_stock_industry_zx1_firstindustrycode.parquet` | 中信一级行业约束/区间统计 | 已读同名 `.md`, 可用 |
| `matrix` | `.data/matrix/wind_cn_eq_stock_market_1d_wanda_return.parquet` | 全A市场收益/情绪派生 | 已读同名 `.md`, 可用 |

数据缺口:

| 缺口 | 影响 | 处理 |
|---|---|---|
| 真实 AI 委员会调用 | prompt 模板和 direct runner 已补, 但尚未用 codex exec / claude `-p` 跑完整会议 | r3 下一步先跑首期 13 次 direct prompt 调用: 初始4 + 两轮8 + manager1 → raw JSON → schema 校验 → ledger |
| 全 24 期 r3 输入包 | 当前仅首期 `2024-01-31` 正式生成 | 首期会议通过后批量生成 2024-02 至 2025-12 输入包 |
| `MOMENTUM_TURNOVER` 历史 IC 空窗 | score 可读, 但 2024-01-30 前 `ic_series` 为空 | 写入 feature pack 的 `data_gaps`, 交由委员会评价, 不做临时替代 |
| 正式风格收益 | CNE5 暴露可用, 但 CNE5 源端不提供 2002+ 风格收益 dret | 首版不补 CNE6; 用 CNE5 暴露 + 因子/组合收益派生风格状态 |

## SPEC.6 回测约束

- 回测引擎: `quant_core.strategy.RQAlphaPlusRunner` / `StrategyRunner`。
- 组合构建: 当前为 long-only active 多头, 先按 universe 内标准化后的因子合成 alpha, 取 alpha 排名前 `max_holdings=100` 的候选标的, 再由 `quant_core.optimizer` 的 CVXPY 通用优化器求解 long-only / fully invested / 单票上限 `max_weight=5%` 约束下的 alpha + L2 目标; 不使用 benchmark weight 主动偏离约束。优化器失败时才 fallback 到旧 alpha 加权方案, 且必须写入 `manager_decision.portfolio_build.optimizer_status`。
- 约束目标:
  - long-only, fully invested。
  - 基准中证800仅用于净值、区间收益、回撤和相对收益对比。
  - 单票最大持仓数量约束: `max_holdings=100`。
  - `target_relative_return_annual=10%` 和 `target_max_drawdown=10%` 为 align gate, 不允许为通过 gate 临时改参数。
- 非调仓日: 不调用委员会, 仅处理 ST、停牌、涨跌停、退市、风控清仓。

## SPEC.7 rqalpha 集成

- `strategy.py` 必须继承 `quant_core.strategy.StrategyBase`。
- `prepare()` 可读取 `decision_ledger` 并建立 `rebalance_date -> decision` 索引。
- `handle_bar()` 不调用 LLM, 不读 parquet, 不调用 MatrixAdapter, 只读取当前 `context.now` 对应 ledger 决策。
- manager 若只输出 `factor_weights` 且尚未生成 `target_weights`, r1 replay 策略不下单; align 会提示组合优化层未完成。

## SPEC.8 ledger schema

每条 ledger 最小字段:

`decision_id`, `asof_date`, `rebalance_date`, `strategy_boundary_hash`, `feature_pack_hash`, `agent_roster`, `rounds`, `manager_decision`, `factor_weights`, `risk_budget`, `portfolio_constraints`, `llm_provider`, `model`, `prompt_hash`, `response_hash`, `created_at`。

不可变规则:

- ledger 采用 append-only; 同 `decision_id` 重写必须内容完全一致。
- replay、align、standard 入库只读 ledger, 不重新调用 AI。
- `feature_pack_hash` 和 `strategy_boundary_hash` 必须能复现。

## SPEC.9 回测区间与预期

- 回测区间: `2024-01-01` 至 `2025-12-31`。
- 调仓: 每月底最后一个交易日; 首个 smoke 决策点为 `rebalance_date=2024-01-31`, `asof_date=2024-01-30`。
- 目标: 年化相对收益 `10%`, 最大回撤 `10%`。
- r1 验收: artifact schema、PIT 安全、ledger 可复现、`handle_bar()` 静态审计通过。
- r2 验收: 接入组合优化后, 至少完成 2024-01 至 2025-12 全调仓点 ledger replay smoke。因 r2 使用市值权重 proxy, 不验收正式收益目标。
- r3 验收: 使用已补 matrix 构建真实市场状态 feature pack, 用 codex/claude `-p` 生成非 fallback 委员会 raw JSON, 经 schema 校验后形成新的 decision ledger。

## SPEC.10 前视偏差清单

| 检查项 | 要求 |
|---|---|
| feature pack | 任一输入 `max_observed_date <= asof_date` |
| universe | 使用 `MatrixAdapter.state_at(universe_matrix, asof_date)` |
| factor score | 只统计 `index <= asof_date` 的 score |
| LLM 调用 | 只允许在 `committee-run` 阶段, 禁止进入 `handle_bar()` |
| replay | 同一 ledger 重跑结果必须一致 |
| standard | standard 策略默认只回放 ledger, 不实时 AI |

## 版本记录

| 版本 | 日期 | 变更 |
|---|---|---|
| 0.1.0 | 2026-05-31 | 初始化中证800四风格 AI 委员会测试策略 SPEC |
| 0.2.0 | 2026-05-31 | 进入 r2 monthly replay smoke; 增加 target_weights、market_cap_proxy_smoke 与风险模型约束说明 |
| 0.3.0 | 2026-05-31 | 进入 r3_data_prompt_build; 补米筐指数指标、Gild 中证800权重事件快照、中债收益率矩阵与 direct -p prompt 口径 |
| 0.3.1 | 2026-05-31 | 将完整决策过程记录设为 r3 hard gate: feature pack / resource manifest / prompts / raw responses / report / ledger 全链路留痕 |
| 0.3.2 | 2026-05-31 | 生成首期 r3 全量标准因子 feature pack、resource manifest、prompt bundle, 并补 transcript 注入 runner |
| 0.3.3 | 2026-05-31 | 按用户确认将 r3 测试会议改为轮内四研究员并行、轮次串行、默认/最多 2 轮 |
| 0.3.4 | 2026-06-02 | active 多头组合构建从旧 alpha 加权升级为 `convex_alpha_l2_top_alpha`; 增加 `max_weight=5%` 与调仓前 ledger gate |
