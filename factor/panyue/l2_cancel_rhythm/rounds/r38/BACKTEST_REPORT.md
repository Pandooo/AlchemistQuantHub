# BACKTEST_REPORT — r38

- 生成时间: 2026-09-15T11:16:20
- 因子数量: 7
- rebalance_period: 21

## §1 因子横向汇总

| factor_code | branch | status | long_group | short_group | IC | ICIR | long_ann | rel_ann | max_dd | suspect |
|---|---|---|---|---|---:|---:|---:|---:|---:|---|
| L2CG_HUGE_M369W | single | done | G10 | G1 | -0.0537 | -2.3232 | -0.0426 | -0.0996 | -0.6676 | False |
| L2CG_MIDBIG_HALF | single | done | G10 | G1 | -0.0781 | -1.5094 | +0.0057 | -0.0542 | -0.6502 | False |
| L2CG_MINUTE | single | done | G10 | G1 | +0.0123 | +0.5054 | +0.1193 | +0.0526 | -0.3775 | False |
| L2CG_SMALL_INT | single | done | G10 | G1 | -0.0685 | -1.0995 | +0.0775 | +0.0133 | -0.6134 | False |
| L2CG_SUBHALF | single | done | G10 | G1 | -0.0329 | -0.7132 | +0.1130 | +0.0467 | -0.5302 | False |
| L2CG_TINY_M369 | single | done | G10 | G1 | -0.0232 | -0.4495 | +0.1363 | +0.0685 | -0.4825 | False |
| L2CG_TINY_QUARTER | single | done | G10 | G1 | -0.0577 | -1.2905 | +0.0671 | +0.0035 | -0.5686 | False |

## §2 下一步

- 有研报且锚点差距需要解释: /auto-factor-replicate:align --mode full
- 结果可接受或无研报: /auto-factor-replicate:standard
