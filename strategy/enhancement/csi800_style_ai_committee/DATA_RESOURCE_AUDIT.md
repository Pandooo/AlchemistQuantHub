# DATA_RESOURCE_AUDIT — csi800_style_ai_committee r3

## 结论

r3 不再把市场状态写成抽象缺口。当前已确认并补齐首版所需数据入口:

| 模块 | 数据 | 状态 | 说明 |
|---|---|---|---|
| 样本池 | `ricequant_cn_eq_stock_universe_1d_index_000906_xshg_member` | 已有 | 中证800 PIT 成分, 2000-01-04 至 2026-05-25 |
| 基准行情 | `ricequant_cn_eq_index_quote_1d_close` | 已有 | 中证800及其他指数收盘价 |
| 基准权重 | `gild_cn_eq_stock_index_weight_1d_index_000906_xshg_weight` | r3 新增 | Gild 000906 全历史完整权重事件快照, 非成分显式 0 |
| 指数估值 | `ricequant_cn_eq_index_indicator_1d_*` | r3 新增 | 米筐指数 PE/PB/市值/股息率, 优先 RQ 口径 |
| 无风险利率/FED | `gild_cn_fi_rate_1d_yield_rate` | r3 新增 | 默认取 `curve10_yt1_10y` |
| 换手拥挤度 | `ricequant_cn_eq_stock_turnover_1d_month` 等 | 已有 | 个股换手率, 后续在 feature pack 中聚合为分位 |
| 风格暴露 | `mkt_cn_eq_stock_barra_cne5_1d_growth` 等 | 已有 | 首版使用 CNE5 暴露, 不补 CNE6 |
| 行业状态 | `gild_cn_eq_stock_industry_zx1_firstindustrycode` | 已有 | 中信一级行业事件状态 |
| 市场收益 | `wind_cn_eq_stock_market_1d_wanda_return` | 已有 | 万得全 A 收益广播矩阵 |
| 因子池 | StateIndex `factor_standard=186` + `.data/cache/factor/*/analysis/000906_xshg` | 已有 | 186 个标准因子的中证800分析产物 |

## r3 新增 matrix

| matrix | 覆盖 | 形态 | 验证 |
|---|---|---|---|
| `gild_cn_fi_rate_1d_yield_rate` | 2002-01-04 至 2026-05-28 | 6094 × 82 | CATALOG + StateIndex 已识别 |
| `ricequant_cn_eq_index_indicator_1d_pe_ttm` | 2005-01-04 至 2026-05-06 | 5179 × 158 | 中证800列为 `000906.XSHG` |
| `ricequant_cn_eq_index_indicator_1d_pe_lyr` | 同上 | 同上 | RQ index_indicator |
| `ricequant_cn_eq_index_indicator_1d_pb_ttm` | 同上 | 同上 | RQ index_indicator |
| `ricequant_cn_eq_index_indicator_1d_pb_lyr` | 同上 | 同上 | RQ index_indicator |
| `ricequant_cn_eq_index_indicator_1d_pb_lf` | 同上 | 同上 | RQ index_indicator |
| `ricequant_cn_eq_index_indicator_1d_total_market_value` | 同上 | 同上 | RQ index_indicator |
| `ricequant_cn_eq_index_indicator_1d_circulation_market_value` | 同上 | 同上 | RQ index_indicator |
| `ricequant_cn_eq_index_indicator_1d_dividend_yield_ttm` | 同上 | 同上 | RQ index_indicator |
| `ricequant_cn_eq_index_indicator_1d_free_circulation_market_value` | 同上 | 同上 | RQ index_indicator |
| `gild_cn_eq_stock_index_weight_1d_index_000906_xshg_weight` | 2005-01-31 至 2026-04-30 | 256 × 2120 | 单期权重和 99.82 至 100.14 |

StateIndex 重建后:

| 类型 | 数量 |
|---|---:|
| matrix | 222 |
| factor_standard | 186 |
| strategy_research | 3 |
| strategy_standard | 1 |

## r3 首期 feature pack 验证

首个正式 r3 输入包:

- feature pack: `rounds/r3/feature_packs/2024-01-31.json`
- resource manifest: `rounds/r3/resource_manifests/2024-01-31.json`
- `asof_date`: `2024-01-30`
- `rebalance_date`: `2024-01-31`
- `feature_pack_hash`: `a2e7408480082d5f11ca0387a59647bdee6221ca360f32cdd88f854d6b700a62`
- 中证800成分数: 800
- 标准因子池: 186/186 个 `factor_standard` 均成功读取 score cache
- 资源清单: 391 条, 含 matrix `.md` hash、factor standard 元信息、factor cache 路径

派生状态已包含:

| 模块 | 状态 |
|---|---|
| `market_state.index_indicators` | PE/PB/股息率/市值 5 年分位与多窗口摘要 |
| `market_state.fed_model` | 10Y 收益率、股债收益差、利率分位 |
| `market_state.turnover` | 中证800截面换手统计与 2 年分位 |
| `market_state.returns` | 中证800价格收益/波动、万得全 A 收益窗口 |
| `market_state.industry` | 中信一级行业分布与 20/60/120 日行业收益摘要 |
| `style_state` | CNE5 growth/btop/size/beta/earnyild 暴露截面与 1 年分位 |
| `factor_correlation_snapshot` | 186 因子最新截面相关性摘要, 14706 对 |

已知非阻断缺口:

| 缺口 | 说明 | 处理 |
|---|---|---|
| `MOMENTUM_TURNOVER` IC 空窗 | 该因子的 `ic_series` 在 2024-01-30 前为空, score 本身可读 | 写入 feature pack `analysis.ic_series.status=empty_before_asof`, 交由委员会在 `data_gaps` 中评价 |
| universe matrix 水位提醒 | `cn_indx_component` raw watermark 2026-05-29 晚于 universe matrix 2026-05-25 | 不影响 2024-01-30 截面; standard 前仍需 matrix-build/update 对齐 |

## 仍需实现

| 项 | 状态 | 下一步 |
|---|---|---|
| 真实 AI ledger | 首期 feature pack + prompt bundle 已具备, 尚未调用 codex | 用 direct runner 跑首期 `codex exec`, manager raw JSON 过 schema 后入 ledger |
| 全 24 期输入包 | 当前仅首期 r3 正式生成 | 生成 2024-02 至 2025-12 全部 feature pack/resource manifest/prompt bundle |
| 组合优化约束升级 | 仍需接入官方权重后的 TE/行业/单票约束 | 在 construct/backtest 阶段替换 r2 proxy 并固化 realistic/strict 约束 |
| 数据水位对齐 | universe matrix 存在 raw > matrix warning | standard 前跑 matrix-build/update + align/dq |

## 明确不做

- 首版不补 CNE6。
- 首版不再使用 `market_cap_proxy_smoke` 作为中证800基准权重。
- 不把 raw-only 数据直接交给策略或 LLM; LLM 只能看 feature pack、元数据和允许的资源清单。
