# BACKTEST_REPORT — r1

- 生成时间: 2026-07-02T11:21:37
- 因子数量: 6
- rebalance_period: 20

## §1 因子横向汇总

| factor_code | branch | status | long_group | short_group | IC | ICIR | long_ann | rel_ann | max_dd | suspect |
|---|---|---|---|---|---:|---:|---:|---:|---:|---|
| ALPHA_TRANSFORMER | single | done | G10 | G1 | +0.0866 | +3.5831 | +0.1401 | +0.0427 | -0.3175 | False |
| BETA_TCN | single | done | G10 | G1 | +0.0753 | +2.4801 | +0.0942 | +0.0005 | -0.3261 | False |
| DTLC_EQUAL | single | done | G10 | G1 | +0.0877 | +2.5750 | +0.1247 | +0.0286 | -0.3280 | False |
| DTLC_LINEAR | single | done | G10 | G1 | +0.0900 | +2.9315 | +0.1122 | +0.0170 | -0.3260 | False |
| DTLC_RL | single | done | G10 | G1 | +0.0774 | +2.5680 | +0.1026 | +0.0082 | -0.3937 | False |
| THETA_RESMLP | single | done | G10 | G1 | +0.0502 | +1.3241 | +0.1605 | +0.0615 | -0.3321 | False |

## §2 下一步

- 有研报且锚点差距需要解释: /auto-factor-replicate:align --mode full
- 结果可接受或无研报: /auto-factor-replicate:standard
