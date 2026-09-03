# BACKTEST_REPORT — r1

- 生成时间: 2026-06-11T08:06:56
- 因子数量: 16
- rebalance_period: 20

## §1 因子横向汇总

| factor_code | branch | status | long_group | short_group | IC | ICIR | long_ann | rel_ann | max_dd | suspect |
|---|---|---|---|---|---:|---:|---:|---:|---:|---|
| BBC_W12_FACT_DPB | single | done | G5 | G1 | +0.0554 | +1.2856 | +0.0751 | +0.0294 | -0.3390 | False |
| BBC_W12_FACT_RAW | single | done | G5 | G1 | +0.0327 | +0.8891 | +0.0630 | +0.0198 | -0.3211 | False |
| BBC_W12_FACT_XFCF | single | done | G5 | G1 | +0.0368 | +0.7751 | +0.0574 | -0.0063 | -0.4041 | False |
| BBC_W12_FACT_XFD | single | done | G5 | G1 | +0.0498 | +1.0158 | +0.1044 | +0.0385 | -0.3258 | False |
| BBC_W12_INT_DPB | single | done | G5 | G1 | +0.0757 | +1.8625 | +0.0903 | +0.0692 | -0.3013 | False |
| BBC_W12_INT_RAW | single | done | G5 | G1 | +0.0588 | +1.8184 | +0.0798 | +0.0609 | -0.3505 | False |
| BBC_W12_INT_XFCF | single | done | G5 | G1 | +0.0439 | +1.0262 | +0.1027 | +0.0544 | -0.2682 | False |
| BBC_W12_INT_XFD | single | done | G5 | G1 | +0.0489 | +1.0916 | +0.1246 | +0.0744 | -0.2646 | False |
| BBC_W24_FACT_DPB | single | done | G5 | G1 | +0.0551 | +1.5524 | +0.0826 | +0.0385 | -0.2905 | False |
| BBC_W24_FACT_RAW | single | done | G5 | G1 | +0.0323 | +1.0946 | +0.0646 | +0.0240 | -0.3130 | False |
| BBC_W24_FACT_XFCF | single | done | G5 | G1 | +0.0444 | +1.0938 | +0.1081 | +0.0423 | -0.2773 | False |
| BBC_W24_FACT_XFD | single | done | G5 | G1 | +0.0542 | +1.2985 | +0.1148 | +0.0479 | -0.2681 | False |
| BBC_W24_INT_DPB | single | done | G5 | G1 | +0.0608 | +1.6284 | +0.0945 | +0.0633 | -0.2958 | False |
| BBC_W24_INT_RAW | single | done | G5 | G1 | +0.0388 | +1.5615 | +0.0900 | +0.0622 | -0.3206 | False |
| BBC_W24_INT_XFCF | single | done | G5 | G1 | +0.0402 | +0.9485 | +0.1147 | +0.0649 | -0.2707 | False |
| BBC_W24_INT_XFD | single | done | G5 | G1 | +0.0456 | +1.0214 | +0.1213 | +0.0708 | -0.2687 | False |

## §2 下一步

- 有研报且锚点差距需要解释: /auto-factor-replicate:align --mode full
- 结果可接受或无研报: /auto-factor-replicate:standard
