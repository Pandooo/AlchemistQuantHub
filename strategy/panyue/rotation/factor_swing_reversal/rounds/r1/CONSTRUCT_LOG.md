# Construct CP Log — factor_swing_reversal r1 (12 类消融矩阵)

- 跑时间: 2026-07-07T12:10:02
- 区间: CP1 2020-01-01~2020-01-16 / CP2-3 2020-01-01~2026-06-12
- CP2 = optimistic 全关约束; CP3 = SPEC §6 (dividend/split matrix, 千1.5 flat cost, slippage 5bps)

| strategy_code | CP1 | CP2 | CP2 trades | CP2 nav | CP3 | CP3 trades | CP3 nav |
|---|---|---|---|---|---|---|---|
| FSR_300_CUMIC_EV_K15_W20 | PASS | PASS | 1665 | 1.017 | PASS | 1669 | 1.271 |
| FSR_300_CUMIC_HY_K15_W20 | PASS | PASS | 4464 | 3.163 | PASS | 4467 | 3.916 |
| FSR_300_CUMIC_XS_K15_W20 | PASS | PASS | 4464 | 3.163 | PASS | 4467 | 3.916 |
| FSR_300_EXNAV_EV_K15_W20 | PASS | PASS | 3815 | 3.652 | PASS | 3819 | 4.433 |
| FSR_300_EXNAV_HY_K15_W20 | PASS | PASS | 4858 | 5.314 | PASS | 4861 | 7.001 |
| FSR_300_EXNAV_XS_K15_W20 | PASS | PASS | 4895 | 5.034 | PASS | 4901 | 6.761 |
| FSR_300_ICMA_EV_K15_W20 | PASS | PASS | 4350 | 1.781 | PASS | 4358 | 2.181 |
| FSR_300_ICMA_HY_K15_W20 | PASS | PASS | 4926 | 3.353 | PASS | 4929 | 4.156 |
| FSR_300_ICMA_XS_K15_W20 | PASS | PASS | 4975 | 4.128 | PASS | 4997 | 5.159 |
| FSR_300_RAWNAV_EV_K15_W20 | PASS | PASS | 2824 | 2.124 | PASS | 2836 | 2.577 |
| FSR_300_RAWNAV_HY_K15_W20 | PASS | PASS | 4960 | 5.432 | PASS | 4957 | 7.402 |
| FSR_300_RAWNAV_XS_K15_W20 | PASS | PASS | 4992 | 5.712 | PASS | 4999 | 7.740 |

- 总体: **PASS**
- 备注: CP 仅验结构性 (跑通/区间覆盖/trades>0/约束生效); 数值合理性归 backtest + align (SKILL §4.2 边界)。
- CUMIC 序列摆动稀疏 (累计 IC 强趋势, 283 pivots vs 其他 2000+), 对应 3 类低交易/空仓属预期特征, 非结构失败。