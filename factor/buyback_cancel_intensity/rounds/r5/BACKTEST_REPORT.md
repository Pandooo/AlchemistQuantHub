# BACKTEST_REPORT — r5

- 生成时间: 2026-06-11T20:14:45
- 因子数量: 12
- rebalance_period: 20

## §1 因子横向汇总

| factor_code | branch | status | long_group | short_group | IC | ICIR | long_ann | rel_ann | max_dd | suspect |
|---|---|---|---|---|---:|---:|---:|---:|---:|---|
| BBC_W12_FACT_DPB | single | done | G5 | G1 | +0.0538 | +1.2336 | +0.1483 | +0.0106 | -0.3015 | False |
| BBC_W12_FACT_RAW | single | done | G5 | G1 | +0.0322 | +0.8494 | +0.1405 | +0.0065 | -0.3085 | False |
| BBC_W12_FACT_XFCF | single | done | G5 | G1 | +0.0290 | +0.6419 | +0.1151 | -0.0205 | -0.3101 | False |
| BBC_W12_FACT_XFD | single | done | G5 | G1 | +0.0384 | +0.8361 | +0.1423 | +0.0028 | -0.3040 | False |
| BBC_W12_GILD_DPB | single | done | G5 | G1 | +0.0543 | +1.2511 | +0.1337 | +0.0001 | -0.2902 | False |
| BBC_W12_GILD_RAW | single | done | G5 | G1 | +0.0297 | +0.8474 | +0.1309 | +0.0008 | -0.3004 | False |
| BBC_W12_INT_DPB | single | done | G5 | G1 | +0.0751 | +1.7943 | +0.1789 | +0.0729 | -0.2658 | False |
| BBC_W12_INT_RAW | single | done | G5 | G1 | +0.0534 | +1.7308 | +0.1596 | +0.0569 | -0.2964 | False |
| BBC_W12_INT_XFCF | single | done | G5 | G1 | +0.0413 | +0.9757 | +0.1399 | +0.0346 | -0.2372 | False |
| BBC_W12_INT_XFD | single | done | G5 | G1 | +0.0473 | +1.0808 | +0.1516 | +0.0445 | -0.2306 | False |
| BBC_W12_WIND_DPB | single | done | G5 | G1 | +0.0520 | +1.0157 | +0.2469 | +0.0582 | -0.3104 | False |
| BBC_W12_WIND_RAW | single | done | G5 | G1 | +0.0285 | +0.6048 | +0.2113 | +0.0281 | -0.3294 | False |

## §2 下一步

- 有研报且锚点差距需要解释: /auto-factor-replicate:align --mode full
- 结果可接受或无研报: /auto-factor-replicate:standard
