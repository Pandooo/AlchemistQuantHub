# BACKTEST_REPORT — r14

- 生成时间: 2026-06-02T16:13:24
- 因子数量: 13
- rebalance_period: 20

## §1 因子横向汇总

| factor_code | branch | status | long_group | short_group | IC | ICIR | long_ann | rel_ann | max_dd | suspect |
|---|---|---|---|---|---:|---:|---:|---:|---:|---|
| RECON_BP | single | done | G10 | G1 | +0.0532 | +1.7576 | +0.0855 | +0.0482 | -0.4624 | False |
| RECON_CASH_VAL | single | done | G10 | G1 | +0.0383 | +1.9517 | +0.0942 | +0.0581 | -0.4702 | False |
| RECON_CON_EP | single | done | G10 | G1 | +0.0476 | +2.6652 | +0.1067 | +0.0707 | -0.4522 | False |
| RECON_DELTA_ROE | single | done | G10 | G1 | +0.0268 | +1.8826 | +0.0913 | +0.0563 | -0.4761 | False |
| RECON_DIV_YIELD_TTM | single | done | G10 | G1 | +0.0316 | +2.0004 | +0.1096 | +0.0720 | -0.4565 | False |
| RECON_EPTTM | single | done | G10 | G1 | +0.0423 | +2.2049 | +0.1021 | +0.0658 | -0.4515 | False |
| RECON_EPTTM_ZSCORE | single | done | G10 | G1 | +0.0516 | +2.6336 | +0.0914 | +0.0627 | -0.4165 | False |
| RECON_PB_ROE | single | done | G10 | G1 | +0.0630 | +3.0653 | +0.1474 | +0.1091 | -0.4368 | False |
| RECON_QUART_CFP | single | done | G10 | G1 | +0.0274 | +2.7544 | +0.0868 | +0.0510 | -0.4843 | False |
| RECON_QUART_EP | single | done | G10 | G1 | +0.0548 | +3.1820 | +0.1451 | +0.1079 | -0.4346 | False |
| RECON_QUART_NP_YOY | single | done | G10 | G1 | +0.0367 | +2.4460 | +0.0821 | +0.0488 | -0.4624 | False |
| RECON_QUART_ROE | single | done | G10 | G1 | +0.0253 | +1.1726 | +0.0950 | +0.0613 | -0.4444 | False |
| RECON_QUART_SP | single | done | G10 | G1 | +0.0396 | +1.4156 | +0.0864 | +0.0495 | -0.4531 | False |

## §2 下一步

- 有研报且锚点差距需要解释: /auto-factor-replicate:align --mode full
- 结果可接受或无研报: /auto-factor-replicate:standard
