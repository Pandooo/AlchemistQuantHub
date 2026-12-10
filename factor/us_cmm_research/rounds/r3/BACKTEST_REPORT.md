# BACKTEST_REPORT — r3

- 生成时间: 2026-09-12T12:27:38
- 因子数量: 3
- rebalance_period: 21

## §1 因子横向汇总

| factor_code | branch | status | long_group | short_group | IC | ICIR | long_ann | rel_ann | max_dd | suspect |
|---|---|---|---|---|---:|---:|---:|---:|---:|---|
| US_CMM_MA | single | done | G10 | G1 | +0.1164 | +2.8963 | +0.2361 | +0.0535 | -0.4285 | False |
| US_CMM_MKT | single | done | G10 | G1 | +0.1070 | +2.5353 | +0.1892 | +0.0135 | -0.4178 | False |
| US_SM_12_2 | single | done | G10 | G1 | +0.0696 | +1.6502 | +0.1363 | -0.0316 | -0.4281 | False |

## §2 下一步

- 有研报且锚点差距需要解释: /auto-factor-replicate:align --mode full
- 结果可接受或无研报: /auto-factor-replicate:standard
