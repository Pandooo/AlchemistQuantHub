# BACKTEST_REPORT — r37

- 生成时间: 2026-09-15T11:06:25
- 因子数量: 7
- rebalance_period: 21

## §1 因子横向汇总

| factor_code | branch | status | long_group | short_group | IC | ICIR | long_ann | rel_ann | max_dd | suspect |
|---|---|---|---|---|---:|---:|---:|---:|---:|---|
| L2CG_HUGE_M369W | single | done | G10 | G1 | -0.0365 | -1.1711 | +0.0218 | -0.0391 | -0.6134 | False |
| L2CG_MIDBIG_HALF | single | done | G10 | G1 | -0.0595 | -1.1070 | +0.0295 | -0.0318 | -0.6296 | False |
| L2CG_MINUTE | single | done | G10 | G1 | +0.0194 | +0.6222 | +0.0808 | +0.0164 | -0.4134 | False |
| L2CG_SMALL_INT | single | done | G10 | G1 | -0.0599 | -0.8972 | +0.0376 | -0.0242 | -0.6793 | False |
| L2CG_SUBHALF | single | done | G10 | G1 | -0.0319 | -0.6042 | +0.0957 | +0.0304 | -0.5960 | False |
| L2CG_TINY_M369 | single | done | G10 | G1 | -0.0324 | -0.5703 | +0.0987 | +0.0332 | -0.5500 | False |
| L2CG_TINY_QUARTER | single | done | G10 | G1 | -0.0389 | -0.7977 | +0.0434 | -0.0188 | -0.5659 | False |

## §2 下一步

- 有研报且锚点差距需要解释: /auto-factor-replicate:align --mode full
- 结果可接受或无研报: /auto-factor-replicate:standard
