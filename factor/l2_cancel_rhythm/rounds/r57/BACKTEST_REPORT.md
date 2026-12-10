# BACKTEST_REPORT — r57

- 生成时间: 2026-09-17T23:21:26
- 因子数量: 7
- rebalance_period: 21

## §1 因子横向汇总

| factor_code | branch | status | long_group | short_group | IC | ICIR | long_ann | rel_ann | max_dd | suspect |
|---|---|---|---|---|---:|---:|---:|---:|---:|---|
| L2C3_SV_DIFFAMT_GT30M | single | done | G10 | G1 | +0.0086 | +0.2016 | +0.0265 | -0.0347 | -0.4442 | False |
| L2C3_SV_DIFFAMT_LT1S | single | done | G10 | G1 | -0.0337 | -0.6474 | +0.0672 | +0.0036 | -0.5285 | False |
| L2C3_SV_DIFFAMT_M10_30 | single | done | G10 | G1 | -0.0149 | -0.4029 | -0.0258 | -0.0838 | -0.6262 | False |
| L2C3_SV_DIFFAMT_M1_10 | single | done | G10 | G1 | -0.0162 | -0.4351 | -0.0285 | -0.0863 | -0.5472 | False |
| L2C3_SV_DIFFAMT_S10_30 | single | done | G10 | G1 | -0.0436 | -1.2075 | +0.0031 | -0.0566 | -0.5646 | False |
| L2C3_SV_DIFFAMT_S1_10 | single | done | G10 | G1 | -0.0354 | -0.6261 | +0.0635 | +0.0001 | -0.5989 | False |
| L2C3_SV_DIFFAMT_S30_60 | single | done | G10 | G1 | -0.0139 | -0.4557 | -0.0318 | -0.0895 | -0.5169 | False |

## §2 下一步

- 有研报且锚点差距需要解释: /auto-factor-replicate:align --mode full
- 结果可接受或无研报: /auto-factor-replicate:standard
