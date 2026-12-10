# OPTIMIZATION_REPORT — RECON_CON_EP r8-r12 评价域消融

- **生成时间**: 2026-06-02 11:17:37 CST
- **研究对象**: `RECON_CON_EP`
- **优化边界**: 固定 r7 GoGoal 原生 `con_np_roll` score, 不修改 `factor.py` 公式、MAD/WLS/中性化顺序或数据源字段。
- **目标锚点**: 原文 IC=0.051, ICIR=2.67, IC 胜率=80.36%。
- **门控状态**: 所有 r8-r12 产物 duplicate preprocess=PASS, leakage=PASS, suspect=false; standard gate 仍需 full align 后裁决。

## 1. 结论

`adj_factor_field=ricequant_cn_eq_stock_quote_1d_adj_factor` 是本轮最主要的评价域差异来源。r11 (`adj_factor_on`) 将 ICIR 从 r7 的 2.393 提升到 2.637, 与原文 2.67 的偏差收敛到 -1.23%; IC 从 0.04258 提升到 0.04647。

r12 (`adj_factor_on_period_21d`) 的 IC 最高, 但 ICIR 和 IC 胜率弱于 r11, 因此当前推荐候选是 r11, 不是 latest r12。r11 仍有 IC -8.88%、IC 胜率 -6.11% 的锚点偏差, 不能直接进入 standard。

## 2. 消融结果

| round | 变体 | IC | IC gap | ICIR | ICIR gap | IC胜率 | 胜率 gap | long_ann | rel_ann | max_dd | 结论 |
|---|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---|
| `r7` | baseline GoGoal native | 0.04258 | -16.51% | 2.393 | -10.37% | 74.25% | -7.60% | 5.90% | 10.45% | -49.79% | 原生数据修复后仍低于原文 |
| `r8` | `period_21d` | 0.04295 | -15.79% | 2.356 | -11.78% | 72.89% | -9.29% | 5.90% | 10.45% | -49.79% | 21D 仅小幅改善 IC, 不改善稳定性 |
| `r9` | `fuzzy_start` | 0.04258 | -16.51% | 2.393 | -10.37% | 74.25% | -7.60% | 5.96% | 10.52% | -49.80% | 起点平均不解释 IC 差距 |
| `r10` | `loose_pool` | 0.04093 | -19.74% | 2.362 | -11.52% | 73.65% | -8.35% | 9.30% | 12.76% | -44.26% | 放宽股票池改善 NAV, 但压低 IC 锚点 |
| `r11` | `adj_factor_on` | 0.04647 | -8.88% | 2.637 | -1.23% | 75.45% | -6.11% | 11.23% | 7.36% | -44.41% | 当前最佳候选 |
| `r12` | `adj_factor_on_period_21d` | 0.04695 | -7.94% | 2.585 | -3.17% | 74.70% | -7.04% | 11.23% | 7.36% | -44.41% | IC 最高, 但综合弱于 r11 |

## 3. Pearson 诊断

用 r11 `processed_score`、复权 close、`entry_lag=1`、`rebalance_period=20` 重新计算 Pearson/Spearman 月度 IC:

| 方法 | n | IC mean | ICIR | IC胜率 | 解释 |
|---|---:|---:|---:|---:|---|
| Pearson | 168 | 0.03105 | 1.920 | 72.02% | 明显弱于 r11 标准结果, 不支持原文使用 Pearson 的解释 |
| Spearman | 168 | 0.04703 | 2.618 | 76.19% | 与 runner rank IC 结果接近, 原文更可能是 rank IC 口径 |

## 4. 下一步建议

1. 以 r11 (`adj_factor_on`) 作为正式候选重跑 full align, 重点审计收益是否应按复权 close 计算。
2. 若用户接受复权收益评价域, 再将 SPEC.7 `adj_factor_field` 从 `None` 改为 `ricequant_cn_eq_stock_quote_1d_adj_factor`, 并新开正式 round 重跑。
3. 若仍要求 IC 和胜率同时贴近原文, 下一轮应继续查原文未披露的收益窗口/股票池/报告期截面日期口径, 不应调整因子公式参数。
