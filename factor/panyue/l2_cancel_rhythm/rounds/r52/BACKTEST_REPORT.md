# BACKTEST_REPORT — r52

- 生成时间: 2026-09-16T08:54:23
- 因子数量: 18
- rebalance_period: 5

## §1 因子横向汇总

| factor_code | branch | status | long_group | short_group | IC | ICIR | long_ann | rel_ann | max_dd | suspect |
|---|---|---|---|---|---:|---:|---:|---:|---:|---|
| L2CS_AUC_BIGRATIO | single | done | G10 | G1 | +0.0152 | +0.9006 | +0.0285 | +0.0939 | -0.4166 | False |
| L2CS_AUC_CNT | single | done | G10 | G1 | +0.0230 | +0.8154 | +0.0122 | +0.0476 | -0.4123 | False |
| L2CS_AUC_IMB | single | done | G10 | G1 | +0.0026 | +0.2050 | -0.0608 | +0.0223 | -0.6071 | False |
| L2CS_AUC_INCALL | single | done | G10 | G1 | +0.0194 | +0.8585 | -0.0031 | +0.0489 | -0.4464 | False |
| L2CS_AUC_LE3S | single | done | G10 | G1 | +0.0013 | +0.0984 | -0.0111 | +0.0581 | -0.4757 | False |
| L2CS_OC_INT_SHARE | single | done | G10 | G1 | -0.0077 | -0.6122 | -0.0185 | +0.0476 | -0.5302 | False |
| L2CS_OC_M369_CNT | single | done | G10 | G1 | -0.0120 | -0.6322 | -0.0672 | -0.0065 | -0.6146 | False |
| L2CS_OC_M369_LOG | single | done | G10 | G1 | -0.0206 | -1.6573 | -0.1178 | -0.0515 | -0.6628 | False |
| L2CS_OC_M369_SHARE | single | done | G10 | G1 | -0.0076 | -0.5964 | -0.0670 | -0.0006 | -0.5782 | False |
| L2CS_OC_M369_SHARELOG | single | done | G10 | G1 | -0.0074 | -0.5934 | -0.0786 | -0.0069 | -0.5340 | False |
| L2CS_OC_NONM3_CNT | single | done | G10 | G1 | -0.0063 | -0.3038 | -0.0415 | +0.0136 | -0.5944 | False |
| L2CS_OC_NONM3_LOG | single | done | G10 | G1 | -0.0226 | -1.2684 | -0.1258 | -0.0637 | -0.6722 | False |
| L2CS_OC_NONM3_SHARE | single | done | G10 | G1 | -0.0035 | -0.2294 | +0.0078 | +0.0722 | -0.5584 | False |
| L2CS_OC_NONM3_SHARELOG | single | done | G10 | G1 | -0.0098 | -0.6532 | -0.0497 | +0.0183 | -0.5883 | False |
| L2CS_OC_SUB500_CNT | single | done | G10 | G1 | -0.0076 | -0.3472 | -0.0580 | -0.0066 | -0.6452 | False |
| L2CS_OC_SUB500_LOG | single | done | G10 | G1 | -0.0370 | -1.7288 | -0.1719 | -0.1185 | -0.7690 | False |
| L2CS_OC_SUB500_SHARE | single | done | G10 | G1 | -0.0216 | -0.8848 | -0.0568 | -0.0038 | -0.6395 | False |
| L2CS_OC_SUB500_SHARELOG | single | done | G10 | G1 | -0.0311 | -1.5417 | -0.1587 | -0.1014 | -0.7448 | False |

## §2 下一步

- 有研报且锚点差距需要解释: /auto-factor-replicate:align --mode full
- 结果可接受或无研报: /auto-factor-replicate:standard
