# BACKTEST_REPORT — r55

- 生成时间: 2026-09-17T20:39:02
- 因子数量: 7
- rebalance_period: 21

## §1 因子横向汇总

| factor_code | branch | status | long_group | short_group | IC | ICIR | long_ann | rel_ann | max_dd | suspect |
|---|---|---|---|---|---:|---:|---:|---:|---:|---|
| L2C3_SV_DIFFAMT_GT30M | single | done | G10 | G1 | -0.0176 | -0.4391 | +0.0376 | -0.0242 | -0.4366 | False |
| L2C3_SV_DIFFAMT_LT1S | single | done | G10 | G1 | -0.0168 | -0.4447 | +0.1493 | +0.0808 | -0.4375 | False |
| L2C3_SV_DIFFAMT_M10_30 | single | done | G10 | G1 | -0.0376 | -1.1093 | -0.0192 | -0.0776 | -0.5369 | False |
| L2C3_SV_DIFFAMT_M1_10 | single | done | G10 | G1 | -0.0225 | -0.7278 | +0.0184 | -0.0423 | -0.4718 | False |
| L2C3_SV_DIFFAMT_S10_30 | single | done | G10 | G1 | -0.0408 | -1.0913 | +0.0812 | +0.0167 | -0.4632 | False |
| L2C3_SV_DIFFAMT_S1_10 | single | done | G10 | G1 | -0.0225 | -0.4841 | +0.1729 | +0.1030 | -0.4297 | False |
| L2C3_SV_DIFFAMT_S30_60 | single | done | G10 | G1 | -0.0066 | -0.2414 | +0.0905 | +0.0255 | -0.3667 | False |

## §2 下一步

- 有研报且锚点差距需要解释: /auto-factor-replicate:align --mode full
- 结果可接受或无研报: /auto-factor-replicate:standard
