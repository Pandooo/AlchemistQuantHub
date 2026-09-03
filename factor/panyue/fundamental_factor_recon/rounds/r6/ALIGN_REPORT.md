# ALIGN_REPORT — r6 Wind consensus trial

## §1 结论

r6 只重跑唯一失败因子 `RECON_CON_EP`。本轮把 r5 的 GoGoal FY0/FY1 年度 matrix 拼接，替换为新建的 Wind 90D FY1/FY2 日频滚动净利润 matrix:

- `wind_cn_eq_stock_consensus_1d_net_profit_avg_roll_90d`
- raw 来源: `wind.AShareConsensusData`
- 构造: `Con_np_roll = (12-month)/12 * FY1 + month/12 * FY2`
- matrix 覆盖: 2005-01-04 ~ 2026-05-29, shape `5196 × 5201`, 平均非空覆盖约 `54.77%`

结果明显改善, 但仍未完全达到原文锚点:

| anchor | r5 | r6 | 原文 | r6 vs r5 | r6 vs 原文 | 判定 |
|---|---:|---:|---:|---:|---:|---|
| IC | 0.0238 | 0.0399 | 0.0510 | +68.0% | -21.7% | below |
| ICIR | 1.19 | 2.05 | 2.67 | +72.0% | -23.1% | below |
| long_ann | 1.20% | 4.42% | — | +3.23pp | — | improved |
| rel_ann | 5.53% | 8.63% | — | +3.10pp | — | improved |
| max_dd | -60.08% | -49.80% | — | +10.29pp | — | improved |

审计判断: r5 的主要问题确实是 `[DATA_CONSUME]`。Wind 日频 rolling substitute 修复了“只有 21 个 biz_date 行”的错误消费方式, 但 r6 仍与原文有约 22%-23% 差距, 不足以直接进入 standard。

## §2 数据合约审计

| 项 | r5 | r6 | 审计 |
|---|---|---|---|
| 一致预期输入 | `gogoal_cn_eq_stock_consensus_1d_con_np_fy0/fy1` | `wind_cn_eq_stock_consensus_1d_net_profit_avg_roll_90d` | r6 更接近“滚动净利润”日频消费 |
| 时间轴 | FY0/FY1 matrix 展平后仅 21 个 `biz_date` | 日频交易日历 5196 行 | r6 修复年度化/前填风险 |
| 来源贴合度 | 朝阳永续但非原生 roll | Wind 90D FY1/FY2 均值滚动 | 原文写 Wind / 朝阳永续, 仍非 GoGoal 原生 `con_np_roll` |
| 覆盖 | score shape `168 × 4696` | score shape `168 × 4277` | Wind 覆盖更窄, 可能解释剩余差距 |

剩余偏差的高置信来源不是 backtest 预处理, 而是 Wind substitute 与原文实际 `Con_np_roll` 口径仍不等价:

1. Wind 使用 `AShareConsensusData` 的 90D 年度预期均值, 再按 FY1/FY2 线性滚动。
2. 原文 p35 只写“分析师一致预期滚动净利润”, 未披露是 Wind 自带滚动字段、朝阳永续滚动字段, 还是研究员自建 FY rolling。
3. r5 审计发现 GoGoal raw 里存在原生 `consensus_roll.con_np_roll`, 但当前本地只有 2026 年; 因此 r6 还不是最终数据修复。

## §3 参数与引擎合规

| 检查 | 结果 | 证据 |
|---|---|---|
| score 参数 | PASS | `run_params_from_spec.py --require-valid` 通过; start/end/universe 与 SPEC.7 一致 |
| backtest 参数 | PASS | `winsorize_sigma=None`, `standardize=none`, no duplicate preprocess |
| preprocess duplicate | PASS | `preprocess_lineage.json` 无重复项 |
| leakage audit | PASS | `leakage_audit.json` 无 findings, `entry_lag=1` |
| artifact 完整性 | PASS | `validate_artifacts.py rounds/r6 --rebalance 20` 通过 |

## §4 per-anchor 偏差意见

| 锚点 | 偏差 | 归因标签 | 证据 | 建议 |
|---|---|---|---|---|
| `RECON_CON_EP` IC | 中, r6 仍低 21.7% | `[DATA_CONSUME]` | Wind 90D FY1/FY2 substitute 修复大半差距, 但覆盖更窄且非原生 `con_np_roll` | 继续补 GoGoal 原生 `consensus_roll.con_np_roll` 2010-2023 |
| `RECON_CON_EP` ICIR | 中, r6 仍低 23.1% | `[DATA_CONSUME]` | r6 ICIR 从 1.19 升至 2.05, 说明数据口径方向正确但未闭合 | 不做参数拟合; 优先修数据 |

## §5 下一步

1. `RECON_CON_EP` 不建议因 r6 直接 standard。r6 是有效排查: Wind 一致预期可显著改善, 但不是最终口径。
2. 继续走数据修复: 导入 GoGoal `consensus_roll.con_np_roll` 2010-2023, matrix-build 为 `gogoal_cn_eq_stock_consensus_roll_1d_con_np_roll`。
3. 数据到位后新建 r7, 只重跑 `RECON_CON_EP`; 若 IC/ICIR 进一步接近原文, 再合并 13 因子的最终 standard gate。
