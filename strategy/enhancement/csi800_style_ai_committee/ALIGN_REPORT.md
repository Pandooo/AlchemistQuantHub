# ALIGN_REPORT — csi800_style_ai_committee

## 当前状态

- r1 已完成首个 smoke round: 2024-01-31 调仓点。
- 已生成 PIT feature pack、offline fallback committee report、append-only decision ledger 和 replay `strategy.py`。
- r2 已完成 2024-01 至 2025-12 全部月末 replay smoke: 24 个调仓点, 均生成 `target_weights`。
- r2 已完成 2024-2025 smoke 回测, 但该结果使用 `market_cap_proxy_smoke` 和 `offline/deterministic-fallback`, 不能作为正式策略结论。
- 尚未进入正式回测和 standard 入库。
- r3 已补齐首版关键市场状态数据入口、全量标准因子 feature pack、direct `-p` prompt 模板与 transcript 注入 runner, 但尚未生成真实 AI ledger。
- 完整缺口清单见 `GAP_REPORT.md`。

## 已知 gate

| Gate | 状态 | 说明 |
|---|---|---|
| SPEC 完整性 | PASS | 已固化用户给定边界 |
| 数据缺口披露 | PASS | 市场状态缺口已在 SPEC.5 明示 |
| feature_pack PIT | PASS | `feature_packs/2024-01-31.json`; `asof_date=2024-01-30`, `rebalance_date=2024-01-31` |
| ledger schema | PASS | `decision_ledger/2024-01-31__2024-01-31__e8006bfe4314.json` |
| handle_bar 静态审计 | PASS | `align_audit.py` 未发现 LLM / read_parquet / MatrixAdapter |
| 收益目标 | PENDING | 组合优化和回测接入后审计 |
| r2 全月末 ledger | PASS | 24 个调仓点, 2024-01-31 至 2025-12-31 |
| r2 组合优化 | PASS | 24/24 `optimizer_status=optimized`; 引擎 `index_enhancement` |
| r2 target_weights | PASS | 每期 800 个中证800成分权重, 含 0 权重以便 replay 清仓 |
| r3 市场状态 matrix | PASS | 新增/确认 RQ 指数指标、Gild 中债收益率、Gild 中证800权重事件快照、CNE5 暴露、换手/行业/市场收益 |
| r3 首期 feature pack | PASS | `rounds/r3/feature_packs/2024-01-31.json`; 186/186 标准因子 score 可读, 中证800 800 只 |
| r3 resource manifest | PASS | `rounds/r3/resource_manifests/2024-01-31.json`; 391 条资源, 含 matrix `.md` hash |
| r3 prompt 模板 | PASS | `render_agent_prompts.py` 生成 17 个 codex/claude `-p` prompt |
| r3 transcript runner | PASS | `run_direct_p_committee.py` dry-run/test 通过; 正式会议会注入前序发言 |
| r3 AI raw response | PENDING | 尚未实际运行 `codex exec` |
| standard 入库 | BLOCKED | 见 `GAP_REPORT.md` P0 阻断项 |

## r1 产物摘要

- `feature_pack_hash`: `e8006bfe4314e22a9bc23976c7866efa0010a8cf298c9072abaabe981012471b`
- 中证800成分数: 800
- r1 候选因子: `NP_TTM_YOY`, `EP_TTM`, `MKT_CAP`, `SM_MKT_CAP`
- committee provider/model: `offline` / `deterministic-fallback`

## 数据提醒

- 构建 feature pack 时 MatrixAdapter 提醒: `cn_indx_component` raw watermark `2026-05-29` 晚于中证800 universe matrix watermark `2026-05-25`。
- r1 的 `asof_date=2024-01-30` 在 matrix 覆盖范围内, smoke 可继续; standard 入库前必须通过 `matrix-build` / 数据对齐刷新或确认该 warning 不影响目标区间。
- r2 使用 `market_cap_proxy_smoke` 作为中证800基准权重 proxy; 官方中证800成分权重 matrix 尚未接入, 所以 r2 不验收正式收益目标。
- r2 构建期间 `close`, `market_cap`, `universe` matrix 均出现 raw 水位晚于 matrix 水位的提醒; 目标区间 2024-2025 在 matrix 覆盖内, 但 standard 前仍需数据对齐。
- r3 新增 matrix:
  - `gild_cn_fi_rate_1d_yield_rate`: 2002-01-04 至 2026-05-28, 82 个中债收益率曲线/期限字段。
  - `ricequant_cn_eq_index_indicator_1d_*`: 9 个米筐指数指标字段, 覆盖 PE/PB/市值/股息率。
  - `gild_cn_eq_stock_index_weight_1d_index_000906_xshg_weight`: 2005-01-31 至 2026-04-30, 256 个中证800权重快照, 2120 只曾入选股票, 非成分显式 0。
- r3 首期 feature pack 的非阻断缺口:
  - `MOMENTUM_TURNOVER` score 可读, 但 2024-01-30 前 `ic_series` 为空; 已写入 `analysis.ic_series.status=empty_before_asof`。
  - `cn_indx_component` raw watermark 2026-05-29 晚于 universe matrix watermark 2026-05-25; 2024-01-30 截面可用, standard 前仍需数据对齐。

## r3 首期产物摘要

- feature pack: `rounds/r3/feature_packs/2024-01-31.json`
- resource manifest: `rounds/r3/resource_manifests/2024-01-31.json`
- prompt bundle: `rounds/r3/prompts/2024-01-31/`
- `feature_pack_hash`: `a2e7408480082d5f11ca0387a59647bdee6221ca360f32cdd88f854d6b700a62`
- factor pool: 186 个标准因子, 186 个 score 成功, 14706 对最新截面相关性摘要
- prompt count: 17 (`4 initial + 3 * 4 round + 1 manager`)
- 下一步 gate: 实际运行首期 `codex exec` 会议, 保存 `executed/*.md` 与 `executed/*.json`, 再生成 committee report、ledger、decision process。

## r2 产物摘要

- 调仓点数量: 24
- 首期: `asof_date=2024-01-30`, `rebalance_date=2024-01-31`
- 末期: `asof_date=2025-12-30`, `rebalance_date=2025-12-31`
- feature packs: `rounds/r2/feature_packs/*.json`
- committee reports: `rounds/r2/committee_reports/*.json`
- decision ledger: `rounds/r2/decision_ledger/*.json`
- summary: `rounds/r2/results/monthly_round_summary.json`

## r2 回测 smoke

- 输出: `rounds/r2/results/backtest_smoke_2024_2025.json`
- 区间: 2024-01-01 ~ 2025-12-31
- 组合日数: 485
- 成交笔数: 1882
- 年化收益: 19.30%
- 累计收益: 40.34%
- Sharpe: 0.95
- 最大回撤: -20.33%
- 结论: 撮合链路已跑通, 但 r2 使用 `market_cap_proxy_smoke` 且最大回撤未达 10% 目标, 不允许 standard 入库。
