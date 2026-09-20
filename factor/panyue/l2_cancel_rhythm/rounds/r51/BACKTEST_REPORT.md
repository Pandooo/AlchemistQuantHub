# BACKTEST_REPORT — r51

- 生成时间: 2026-09-16T08:17:12
- 因子数量: 18
- rebalance_period: 5

## §1 因子横向汇总

| factor_code | branch | status | long_group | short_group | IC | ICIR | long_ann | rel_ann | max_dd | suspect |
|---|---|---|---|---|---:|---:|---:|---:|---:|---|
| L2CS_AUC_BIGRATIO | single | done | G10 | G1 | -0.0142 | -2.3658 | +0.0763 | +0.0370 | -0.3753 | False |
| L2CS_AUC_CNT | single | done | G10 | G1 | -0.0273 | -1.5611 | -0.0754 | -0.1206 | -0.5711 | False |
| L2CS_AUC_IMB | single | done | G10 | G1 | +0.0154 | +2.6885 | +0.0273 | +0.0570 | -0.4589 | False |
| L2CS_AUC_INCALL | single | done | G10 | G1 | -0.0317 | -2.3715 | -0.0633 | -0.0972 | -0.5301 | False |
| L2CS_AUC_LE3S | single | done | G10 | G1 | -0.0057 | -0.9306 | +0.1031 | +0.0837 | -0.3362 | False |
| L2CS_OC_INT_SHARE | single | done | G10 | G1 | +0.0138 | +1.7400 | +0.1226 | +0.0906 | -0.3750 | False |
| L2CS_OC_M369_CNT | single | done | G10 | G1 | +0.0052 | +0.4470 | +0.1748 | +0.1343 | -0.3481 | False |
| L2CS_OC_M369_LOG | single | done | G10 | G1 | -0.0047 | -0.5271 | +0.1115 | +0.0934 | -0.3747 | False |
| L2CS_OC_M369_SHARE | single | done | G10 | G1 | +0.0128 | +1.9772 | +0.1075 | +0.0760 | -0.3892 | False |
| L2CS_OC_M369_SHARELOG | single | done | G10 | G1 | +0.0153 | +2.1514 | +0.1550 | +0.1294 | -0.3557 | False |
| L2CS_OC_NONM3_CNT | single | done | G10 | G1 | -0.0071 | -0.5690 | +0.1453 | +0.1080 | -0.3737 | False |
| L2CS_OC_NONM3_LOG | single | done | G10 | G1 | -0.0120 | -1.0213 | +0.0972 | +0.0767 | -0.3883 | False |
| L2CS_OC_NONM3_SHARE | single | done | G10 | G1 | +0.0071 | +0.8228 | +0.1059 | +0.0767 | -0.3996 | False |
| L2CS_OC_NONM3_SHARELOG | single | done | G10 | G1 | +0.0095 | +1.0202 | +0.1690 | +0.1398 | -0.3651 | False |
| L2CS_OC_SUB500_CNT | single | done | G10 | G1 | -0.0125 | -1.1514 | +0.1043 | +0.0722 | -0.4059 | False |
| L2CS_OC_SUB500_LOG | single | done | G10 | G1 | -0.0312 | -3.0754 | +0.0476 | +0.0241 | -0.4783 | False |
| L2CS_OC_SUB500_SHARE | single | done | G10 | G1 | -0.0047 | -0.4647 | +0.1195 | +0.0873 | -0.4163 | False |
| L2CS_OC_SUB500_SHARELOG | single | done | G10 | G1 | -0.0181 | -2.0773 | +0.0928 | +0.0716 | -0.4300 | False |

## §2 下一步

- 有研报且锚点差距需要解释: /auto-factor-replicate:align --mode full
- 结果可接受或无研报: /auto-factor-replicate:standard
