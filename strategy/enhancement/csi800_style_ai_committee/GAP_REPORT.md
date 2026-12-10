# GAP_REPORT — csi800_style_ai_committee

## 结论先行

当前 `CSI800_STYLE_AI_COMMITTEE_V1` 只完成了 **工程链路 smoke**:

- 能从 SPEC 生成月末 PIT feature pack。
- 能写 committee report 和 append-only decision ledger。
- 能把因子权重确定性转成 target weights。
- 能用 replay `strategy.py` 跑通 2024-2025 rqalpha 撮合。

但它 **不是一个可评价、可入库、可上线的策略**。r2 的结果不能被解释成“AI 委员会策略有效”。原因是核心信息仍大量缺失, 且 r2 使用了多个 smoke proxy。

## 当前结果的正确解读

| 项目 | 当前状态 | 正确解读 |
|---|---|---|
| r2 ledger | 24 个调仓点全部生成 | 只证明账本/replay链路可跑 |
| r2 optimizer | 24/24 `optimized` | 只证明优化器可求解 |
| r2 回测 | 2024-2025 跑通 | 只证明撮合链路可跑 |
| 年化收益 19.30% | smoke 指标 | 不能作为正式收益结论 |
| 最大回撤 -20.33% | 未达用户目标 | 明确不满足 10% 回撤约束 |
| 基准权重 | `market_cap_proxy_smoke` | 不是官方中证800权重 |
| AI 决策 | `offline/deterministic-fallback` | 不是实际 manager + 研究员辩论 |

## P0 阻断项

这些问题不解决, 不允许进入 standard 入库, 也不应把结果当成策略结论。

| 编号 | 缺口 | 影响 | 补齐动作 | 验收 gate |
|---|---|---|---|---|
| P0-1 | 官方中证800成分权重缺失 | 指数增强的基准偏离、TE、主动权重都不准 | **已补** `gild_cn_eq_stock_index_weight_1d_index_000906_xshg_weight`; 下一步替换 r2 proxy | `benchmark_weight_policy=official_gild_event_snapshot`; 不再出现 `market_cap_proxy_smoke` |
| P0-2 | AI 委员会未真实调用 | 当前是 deterministic fallback, 不是 AI 决策 | prompt 模板 + transcript 注入 direct runner 已接入; 下一步运行首期真实 `codex exec`, 再扩到 24 期 | 每期 ledger 有真实 `llm_provider/model/prompt_hash/response_hash`; rounds 中有 4 研究员发言 |
| P0-3 | 市场状态输入几乎为空 | manager 缺少 regime 判断依据 | **首期已补**: `rounds/r3/feature_packs/2024-01-31.json` 包含估值/FED/换手/收益/行业状态 | 扩展到 24 期, 且每期 `market_state` 无 hard gap |
| P0-4 | 因子状态输入过薄 | 只用了 4 个 proxy 因子, 没有全量因子池状态 | **首期已补**: 186/186 个标准因子 score cache 成功读取, 含 IC/IR/回撤/覆盖/风格暴露/相关性摘要 | 扩展到 24 期; 任一因子缺口必须显式记录 |
| P0-5 | 风格暴露缺失 | 成长/价值/大盘/小盘只是名称, 没有暴露或收益序列 | **首期已补**: CNE5 growth/btop/size/beta/earnyild 暴露与分位; 首版不补 CNE6 | 后续补风格组合收益/拥挤度归因, 不影响首期会议 |
| P0-6 | 回测约束不完整 | ST、停牌、涨跌停、成交量、滑点、费用未被严格审计 | 使用 `BacktestConstraints.realistic()` 或 SPEC 指定 strict matrix 约束 | BACKTEST_REPORT 明示各约束是否开启; 非调仓日执行问题可追踪 |
| P0-7 | 数据水位不一致 | raw 比 matrix 新, 标准入库前数据事实源不一致 | 跑 matrix-build/update 对齐 `universe`, `close`, `market_cap` | align 不再出现 raw watermark > matrix watermark warning |
| P0-8 | 目标风险失败 | 最大回撤 -20.33%, 不满足 10% | 加 volatility/drawdown/TE/行业/个股约束, 或降低主动风险 | 正式回测 max drawdown <= 10%, 且不靠改用户目标实现 |

## P1 重要补齐项

| 编号 | 缺口 | 影响 | 补齐动作 | 验收 gate |
|---|---|---|---|---|
| P1-1 | 风险模型过粗 | r2 只用个股收益对角协方差 | 接入 Barra/CNE 风险模型或至少样本协方差 shrinkage | optimizer report 写明 risk model, TE 可解释 |
| P1-2 | 行业约束缺失 | 可能靠行业偏离赚钱或亏损, 不像指增 | 接入中信/申万行业 matrix, 添加行业偏离约束 | 行业主动权重 <= SPEC 阈值 |
| P1-3 | 交易成本未单独审计 | 回测收益可能偏乐观 | 固化 commission、tax、slippage、volume limit | backtest summary 和报告含成本配置 |
| P1-4 | target_weights 未做可交易性预处理 | replay 时依赖 `filter_tradable`, 目标组合与实际成交组合可能偏离 | 在组合构建阶段提前剔除不可交易/无行情标的 | ledger 中 target universe 与 rqalpha 可交易 universe 一致 |
| P1-5 | 缺少正式 BACKTEST_REPORT | 只有 json smoke, 没有策略级报告 | 按 strategy backtest skill 生成 nav/trades/positions/summary/report/charts | `rounds/rN/strategies/{code}/BACKTEST_REPORT.md` 存在 |
| P1-6 | 缺归因 | 不知道收益来自风格、行业、因子还是代理权重 | 接入 attribution, 输出因子/行业/风格/选股贡献 | attribution report 可解释收益来源 |
| P1-7 | 缺 replay 一致性测试 | 还没证明同 ledger 多次回测完全一致 | 固化 replay hash, 同 ledger 重跑比较 nav/trades | 两次 replay nav/trades hash 一致 |
| P1-8 | prompt 漂移未审计 | 后续真实 AI 决策不可比较 | prompt 模板版本化, prompt_hash 纳入 ledger | prompt 版本变化自动生成 drift 记录 |

## P2 优化项

| 编号 | 缺口 | 影响 | 补齐动作 | 验收 gate |
|---|---|---|---|---|
| P2-1 | 批处理速度慢 | 每月重复读取 matrix, 24 期耗时长 | 预加载 close/market_cap/universe/factor score | r2 构建耗时下降, 逻辑不变 |
| P2-2 | feature pack 过于摘要化 | LLM 看不到足够细节或可能过载 | 设计分层输入: summary + drilldown references | prompt token 可控, 信息覆盖完整 |
| P2-3 | 缺 Web 监控视图 | 难以人工检查每期 AI 决策 | 构建 strategy research 页面展示 ledger/rounds/gates | Web 可按调仓日查看发言、权重、风险 |
| P2-4 | 缺经验沉淀 | 失败不会进入长期经验池 | 写 experience: fallback、proxy、回撤失败、数据水位 | experience 可检索并反哺下一轮 |

## 下一轮 r3 建议

r3 不应该继续美化 r2 结果, 而应该只做两件事:

1. **补数据事实源**
   - 把已补的官方中证800成分权重替换 r2 `market_cap_proxy_smoke`。
   - 首期已把市场状态 matrix 派生成 feature pack; 下一步批量生成全部 24 期。
   - 风格状态首版使用 CNE5 暴露 + 因子/组合收益派生, 不补 CNE6。
   - raw/matrix 水位对齐。

2. **补正式回测约束**
   - 使用真实 benchmark weights。
   - 开启 realistic/strict 回测约束。
   - 加 TE、行业、单票、波动/回撤风险预算。
   - 输出正式 BACKTEST_REPORT。

只有 r3 通过后, 才能讨论“AI 委员会策略是否有效”。在此之前, 所有收益数字都只能标为 `smoke_result`。

## r3 当前新增事实

| 项 | 当前值 |
|---|---|
| 首期 r3 feature pack | `rounds/r3/feature_packs/2024-01-31.json` |
| 首期 hash | `a2e7408480082d5f11ca0387a59647bdee6221ca360f32cdd88f854d6b700a62` |
| 标准因子覆盖 | 186/186 score 成功 |
| 因子 IC 缺口 | `MOMENTUM_TURNOVER` 在 2024-01-30 前 `ic_series` 为空 |
| prompt bundle | `rounds/r3/prompts/2024-01-31/`, 17 个 prompt |
| prompt runner | `run_direct_p_committee.py`, 会注入 transcript 并保存实际发送 prompt |

## 不允许跳过的 standard gate

| Gate | 条件 |
|---|---|
| 数据 gate | 无关键 matrix 水位 warning; 官方 benchmark weights 可用 |
| AI gate | 非 fallback 决策覆盖全部调仓日; prompt/response hash 完整 |
| 前视 gate | 每期 feature pack 所有输入 `max_observed_date <= asof_date` |
| replay gate | 同 ledger 多次 replay 一致 |
| 约束 gate | realistic/strict 回测约束已开启并记录 |
| 目标 gate | 年化相对收益、最大回撤、TE、换手按 SPEC 验收 |
| 异常 gate | high Sharpe / low maxdd / 0 trades / NAV jump 不触发 SUSPECT |
