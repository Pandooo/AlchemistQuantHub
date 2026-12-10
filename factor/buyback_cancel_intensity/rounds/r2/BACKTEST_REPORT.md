# BACKTEST_REPORT — r2

- 生成时间: 2026-06-11T09:16:47
- 因子数量: 24
- rebalance_period: 20

## §1 因子横向汇总

| factor_code | branch | status | long_group | short_group | IC | ICIR | long_ann | rel_ann | max_dd | suspect |
|---|---|---|---|---|---:|---:|---:|---:|---:|---|
| BBC_W12_FACT_DPB | single | done | G5 | G1 | +0.0538 | +1.2336 | +0.1483 | +0.0106 | -0.3015 | False |
| BBC_W12_FACT_RAW | single | done | G5 | G1 | +0.0322 | +0.8494 | +0.1405 | +0.0065 | -0.3085 | False |
| BBC_W12_FACT_TFC | single | done | G5 | G1 | +0.0140 | +0.3247 | +0.1184 | -0.0357 | -0.3334 | False |
| BBC_W12_FACT_TFD | single | done | G5 | G1 | +0.0347 | +0.7646 | +0.1395 | -0.0178 | -0.3218 | False |
| BBC_W12_FACT_XFCF | single | done | G5 | G1 | +0.0365 | +0.8154 | +0.1444 | -0.0045 | -0.3006 | False |
| BBC_W12_FACT_XFD | single | done | G5 | G1 | +0.0472 | +1.0248 | +0.1716 | +0.0177 | -0.2934 | False |
| BBC_W12_INT_DPB | single | done | G5 | G1 | +0.0751 | +1.7943 | +0.1789 | +0.0729 | -0.2658 | False |
| BBC_W12_INT_RAW | single | done | G5 | G1 | +0.0534 | +1.7308 | +0.1596 | +0.0569 | -0.2964 | False |
| BBC_W12_INT_TFC | single | done | G5 | G1 | +0.0625 | +1.7091 | +0.1664 | +0.0323 | -0.2602 | False |
| BBC_W12_INT_TFD | single | done | G5 | G1 | +0.0766 | +1.7336 | +0.2224 | +0.0808 | -0.2221 | False |
| BBC_W12_INT_XFCF | single | done | G5 | G1 | +0.0510 | +1.2220 | +0.1811 | +0.0576 | -0.2274 | False |
| BBC_W12_INT_XFD | single | done | G5 | G1 | +0.0559 | +1.2802 | +0.1913 | +0.0665 | -0.2277 | False |
| BBC_W24_FACT_DPB | single | done | G5 | G1 | +0.0535 | +1.4640 | +0.1550 | +0.0214 | -0.2686 | False |
| BBC_W24_FACT_RAW | single | done | G5 | G1 | +0.0330 | +1.0572 | +0.1387 | +0.0103 | -0.2849 | False |
| BBC_W24_FACT_TFC | single | done | G5 | G1 | +0.0198 | +0.5753 | +0.1446 | -0.0100 | -0.3040 | False |
| BBC_W24_FACT_TFD | single | done | G5 | G1 | +0.0395 | +1.1006 | +0.1703 | +0.0111 | -0.2640 | False |
| BBC_W24_FACT_XFCF | single | done | G5 | G1 | +0.0437 | +1.0992 | +0.1697 | +0.0218 | -0.2666 | False |
| BBC_W24_FACT_XFD | single | done | G5 | G1 | +0.0518 | +1.2740 | +0.1795 | +0.0292 | -0.2499 | False |
| BBC_W24_INT_DPB | single | done | G5 | G1 | +0.0636 | +1.7371 | +0.1745 | +0.0569 | -0.2832 | False |
| BBC_W24_INT_RAW | single | done | G5 | G1 | +0.0410 | +1.7397 | +0.1655 | +0.0516 | -0.3051 | False |
| BBC_W24_INT_TFC | single | done | G5 | G1 | +0.0374 | +1.4164 | +0.1788 | +0.0368 | -0.2779 | False |
| BBC_W24_INT_TFD | single | done | G5 | G1 | +0.0574 | +1.7324 | +0.1956 | +0.0503 | -0.2579 | False |
| BBC_W24_INT_XFCF | single | done | G5 | G1 | +0.0459 | +1.1594 | +0.1769 | +0.0473 | -0.2494 | False |
| BBC_W24_INT_XFD | single | done | G5 | G1 | +0.0528 | +1.2595 | +0.1803 | +0.0504 | -0.2498 | False |

## §2 下一步

- 有研报且锚点差距需要解释: /auto-factor-replicate:align --mode full
- 结果可接受或无研报: /auto-factor-replicate:standard
