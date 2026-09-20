# BACKTEST_REPORT — r58

- 生成时间: 2026-09-17T23:37:33
- 因子数量: 7
- rebalance_period: 21

## §1 因子横向汇总

| factor_code | branch | status | long_group | short_group | IC | ICIR | long_ann | rel_ann | max_dd | suspect |
|---|---|---|---|---|---:|---:|---:|---:|---:|---|
| L2C3_SV_DIFFAMT_GT30M | single | done | G10 | G1 | -0.0069 | -0.1594 | +0.0030 | -0.0567 | -0.4987 | False |
| L2C3_SV_DIFFAMT_LT1S | single | done | G10 | G1 | -0.0134 | -0.2935 | +0.1186 | +0.0520 | -0.5260 | False |
| L2C3_SV_DIFFAMT_M10_30 | single | done | G10 | G1 | -0.0278 | -0.7430 | -0.0368 | -0.0942 | -0.5500 | False |
| L2C3_SV_DIFFAMT_M1_10 | single | done | G10 | G1 | -0.0218 | -0.6033 | +0.0182 | -0.0425 | -0.4897 | False |
| L2C3_SV_DIFFAMT_S10_30 | single | done | G10 | G1 | -0.0493 | -1.4418 | +0.0652 | +0.0017 | -0.4811 | False |
| L2C3_SV_DIFFAMT_S1_10 | single | done | G10 | G1 | -0.0244 | -0.4718 | +0.1469 | +0.0786 | -0.5165 | False |
| L2C3_SV_DIFFAMT_S30_60 | single | done | G10 | G1 | -0.0180 | -0.6584 | +0.0315 | -0.0300 | -0.4754 | False |

## §2 下一步

- 有研报且锚点差距需要解释: /auto-factor-replicate:align --mode full
- 结果可接受或无研报: /auto-factor-replicate:standard
