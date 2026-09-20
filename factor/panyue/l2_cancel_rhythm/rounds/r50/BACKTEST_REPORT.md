# BACKTEST_REPORT — r50

- 生成时间: 2026-09-16T05:05:19
- 因子数量: 18
- rebalance_period: 5

## §1 因子横向汇总

| factor_code | branch | status | long_group | short_group | IC | ICIR | long_ann | rel_ann | max_dd | suspect |
|---|---|---|---|---|---:|---:|---:|---:|---:|---|
| L2CS_AUC_BIGRATIO | single | done | G10 | G1 | -0.0264 | -2.0137 | -0.0065 | +0.0039 | -0.5560 | False |
| L2CS_AUC_CNT | single | done | G10 | G1 | -0.0480 | -2.7188 | -0.2161 | -0.2361 | -0.8390 | False |
| L2CS_AUC_IMB | single | done | G10 | G1 | +0.0312 | +3.1108 | +0.0600 | +0.1093 | -0.3993 | False |
| L2CS_AUC_INCALL | single | done | G10 | G1 | -0.0516 | -3.1421 | -0.2126 | -0.2171 | -0.8226 | False |
| L2CS_AUC_LE3S | single | done | G10 | G1 | -0.0161 | -1.8330 | -0.0113 | +0.0217 | -0.5754 | False |
| L2CS_OC_INT_SHARE | single | done | G10 | G1 | +0.0083 | +0.6743 | +0.0879 | +0.1074 | -0.4451 | False |
| L2CS_OC_M369_CNT | single | done | G10 | G1 | -0.0215 | -0.9485 | +0.1013 | +0.1143 | -0.4862 | False |
| L2CS_OC_M369_LOG | single | done | G10 | G1 | -0.0231 | -1.3893 | -0.0365 | -0.0047 | -0.6044 | False |
| L2CS_OC_M369_SHARE | single | done | G10 | G1 | +0.0144 | +1.4409 | +0.0756 | +0.0961 | -0.4624 | False |
| L2CS_OC_M369_SHARELOG | single | done | G10 | G1 | -0.0010 | -0.0831 | -0.0110 | +0.0222 | -0.5476 | False |
| L2CS_OC_NONM3_CNT | single | done | G10 | G1 | -0.0363 | -1.4512 | +0.0460 | +0.0548 | -0.5283 | False |
| L2CS_OC_NONM3_LOG | single | done | G10 | G1 | -0.0369 | -1.6392 | -0.0160 | +0.0091 | -0.5996 | False |
| L2CS_OC_NONM3_SHARE | single | done | G10 | G1 | -0.0039 | -0.2857 | +0.0646 | +0.0850 | -0.4899 | False |
| L2CS_OC_NONM3_SHARELOG | single | done | G10 | G1 | -0.0178 | -0.9533 | +0.0414 | +0.0715 | -0.5206 | False |
| L2CS_OC_SUB500_CNT | single | done | G10 | G1 | -0.0418 | -1.6992 | +0.0235 | +0.0352 | -0.6138 | False |
| L2CS_OC_SUB500_LOG | single | done | G10 | G1 | -0.0519 | -2.3674 | -0.1310 | -0.1134 | -0.7641 | False |
| L2CS_OC_SUB500_SHARE | single | done | G10 | G1 | -0.0174 | -0.9618 | +0.0908 | +0.1045 | -0.5461 | False |
| L2CS_OC_SUB500_SHARELOG | single | done | G10 | G1 | -0.0418 | -2.1079 | -0.1137 | -0.0909 | -0.7464 | False |

## §2 下一步

- 有研报且锚点差距需要解释: /auto-factor-replicate:align --mode full
- 结果可接受或无研报: /auto-factor-replicate:standard
