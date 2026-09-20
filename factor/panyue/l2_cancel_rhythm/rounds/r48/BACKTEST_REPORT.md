# BACKTEST_REPORT — r48

- 生成时间: 2026-09-16T03:35:12
- 因子数量: 18
- rebalance_period: 5

## §1 因子横向汇总

| factor_code | branch | status | long_group | short_group | IC | ICIR | long_ann | rel_ann | max_dd | suspect |
|---|---|---|---|---|---:|---:|---:|---:|---:|---|
| L2CS_AUC_BIGRATIO | single | done | G10 | G1 | +0.0063 | +0.3359 | +0.0994 | +0.1556 | -0.4531 | False |
| L2CS_AUC_CNT | single | done | G10 | G1 | -0.0010 | -0.0521 | +0.0327 | +0.0497 | -0.4413 | False |
| L2CS_AUC_IMB | single | done | G10 | G1 | +0.0170 | +1.0613 | +0.0240 | +0.1036 | -0.4204 | False |
| L2CS_AUC_INCALL | single | done | G10 | G1 | -0.0074 | -0.4146 | -0.0069 | +0.0313 | -0.5165 | False |
| L2CS_AUC_LE3S | single | done | G10 | G1 | -0.0033 | -0.2242 | +0.0026 | +0.0703 | -0.5380 | False |
| L2CS_OC_INT_SHARE | single | done | G10 | G1 | -0.0184 | -1.2731 | -0.0423 | +0.0176 | -0.5980 | False |
| L2CS_OC_M369_CNT | single | done | G10 | G1 | -0.0242 | -0.9108 | -0.0086 | +0.0532 | -0.6358 | False |
| L2CS_OC_M369_LOG | single | done | G10 | G1 | -0.0364 | -2.0017 | -0.1022 | -0.0386 | -0.7065 | False |
| L2CS_OC_M369_SHARE | single | done | G10 | G1 | -0.0155 | -1.1997 | -0.0847 | -0.0253 | -0.5979 | False |
| L2CS_OC_M369_SHARELOG | single | done | G10 | G1 | -0.0205 | -1.5824 | -0.0954 | -0.0255 | -0.6116 | False |
| L2CS_OC_NONM3_CNT | single | done | G10 | G1 | -0.0192 | -0.6380 | +0.0669 | +0.1165 | -0.5874 | False |
| L2CS_OC_NONM3_LOG | single | done | G10 | G1 | -0.0348 | -1.3301 | -0.0489 | +0.0149 | -0.6822 | False |
| L2CS_OC_NONM3_SHARE | single | done | G10 | G1 | -0.0117 | -0.6397 | +0.0244 | +0.0885 | -0.5711 | False |
| L2CS_OC_NONM3_SHARELOG | single | done | G10 | G1 | -0.0216 | -1.0227 | -0.0264 | +0.0425 | -0.6454 | False |
| L2CS_OC_SUB500_CNT | single | done | G10 | G1 | -0.0249 | -0.8049 | +0.0720 | +0.1175 | -0.6386 | False |
| L2CS_OC_SUB500_LOG | single | done | G10 | G1 | -0.0458 | -1.5192 | -0.1329 | -0.0815 | -0.7962 | False |
| L2CS_OC_SUB500_SHARE | single | done | G10 | G1 | -0.0282 | -0.9822 | -0.0256 | +0.0234 | -0.6924 | False |
| L2CS_OC_SUB500_SHARELOG | single | done | G10 | G1 | -0.0417 | -1.4448 | -0.1305 | -0.0751 | -0.7717 | False |

## §2 下一步

- 有研报且锚点差距需要解释: /auto-factor-replicate:align --mode full
- 结果可接受或无研报: /auto-factor-replicate:standard
