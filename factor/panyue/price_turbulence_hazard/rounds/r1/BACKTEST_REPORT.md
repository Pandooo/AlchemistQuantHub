# BACKTEST_REPORT — r1

- 生成时间: 2026-07-21T23:47:15
- 因子数量: 9
- rebalance_period: 20

## §1 因子横向汇总

| factor_code | branch | status | long_group | short_group | IC | ICIR | long_ann | rel_ann | max_dd | suspect |
|---|---|---|---|---|---:|---:|---:|---:|---:|---|
| PRICE_TURBULENCE_HAZARD | single | done | G10 | G1 | -0.0205 | -0.5018 | -0.0604 | -0.0615 | -0.6564 | False |
| PRICE_TURBULENCE_SEVERITY | single | done | G10 | G1 | +0.0181 | +0.8105 | -0.0198 | -0.0315 | -0.5092 | False |
| PT_EQ_LOG_Q | single | done | G10 | G1 | +0.0104 | +0.2949 | +0.0079 | -0.0134 | -0.5469 | False |
| PT_FLOW_SHOCK | single | done | G10 | G1 | -0.0135 | -0.8479 | -0.0417 | -0.0450 | -0.5586 | False |
| PT_PAST_TURBULENCE | single | done | G10 | G1 | +0.0275 | +0.8621 | -0.0339 | -0.0532 | -0.4930 | False |
| PT_PRICE_IMPACT | single | done | G10 | G1 | -0.0395 | -0.9559 | -0.0877 | -0.1209 | -0.7612 | False |
| PT_RESIDUAL_DAMPING | single | done | G10 | G1 | -0.0270 | -2.4251 | -0.0514 | -0.0917 | -0.6304 | False |
| PT_STYLE_RESIDUAL_RETURN | single | done | G10 | G1 | +0.0157 | +0.6815 | -0.0729 | -0.1051 | -0.7035 | False |
| PT_STYLE_TRANSMISSION | single | done | G10 | G1 | -0.0075 | -0.1375 | -0.0716 | -0.1038 | -0.7733 | False |

## §2 下一步

- 有研报且锚点差距需要解释: /auto-factor-replicate:align --mode full
- 结果可接受或无研报: /auto-factor-replicate:standard
