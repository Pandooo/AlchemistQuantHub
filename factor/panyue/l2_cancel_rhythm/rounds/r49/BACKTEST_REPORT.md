# BACKTEST_REPORT — r49

- 生成时间: 2026-09-16T04:20:00
- 因子数量: 18
- rebalance_period: 5

## §1 因子横向汇总

| factor_code | branch | status | long_group | short_group | IC | ICIR | long_ann | rel_ann | max_dd | suspect |
|---|---|---|---|---|---:|---:|---:|---:|---:|---|
| L2CS_AUC_BIGRATIO | single | done | G10 | G1 | -0.0168 | -1.1269 | +0.0153 | +0.0433 | -0.5161 | False |
| L2CS_AUC_CNT | single | done | G10 | G1 | -0.0286 | -1.4432 | -0.0787 | -0.0891 | -0.6679 | False |
| L2CS_AUC_IMB | single | done | G10 | G1 | +0.0222 | +1.7103 | +0.0169 | +0.0655 | -0.3199 | False |
| L2CS_AUC_INCALL | single | done | G10 | G1 | -0.0344 | -1.8172 | -0.1070 | -0.0984 | -0.7216 | False |
| L2CS_AUC_LE3S | single | done | G10 | G1 | -0.0122 | -1.0483 | +0.0030 | +0.0413 | -0.4934 | False |
| L2CS_OC_INT_SHARE | single | done | G10 | G1 | +0.0012 | +0.0934 | +0.0266 | +0.0582 | -0.4755 | False |
| L2CS_OC_M369_CNT | single | done | G10 | G1 | -0.0330 | -1.2762 | +0.0462 | +0.0687 | -0.5961 | False |
| L2CS_OC_M369_LOG | single | done | G10 | G1 | -0.0281 | -1.7195 | -0.0876 | -0.0502 | -0.6699 | False |
| L2CS_OC_M369_SHARE | single | done | G10 | G1 | +0.0013 | +0.1203 | -0.0209 | +0.0130 | -0.5556 | False |
| L2CS_OC_M369_SHARELOG | single | done | G10 | G1 | -0.0091 | -0.7683 | -0.0601 | -0.0197 | -0.6206 | False |
| L2CS_OC_NONM3_CNT | single | done | G10 | G1 | -0.0314 | -1.1238 | +0.0563 | +0.0722 | -0.6070 | False |
| L2CS_OC_NONM3_LOG | single | done | G10 | G1 | -0.0315 | -1.3220 | -0.0482 | -0.0156 | -0.6504 | False |
| L2CS_OC_NONM3_SHARE | single | done | G10 | G1 | -0.0036 | -0.2223 | +0.0575 | +0.0868 | -0.5170 | False |
| L2CS_OC_NONM3_SHARELOG | single | done | G10 | G1 | -0.0157 | -0.7806 | +0.0046 | +0.0404 | -0.5711 | False |
| L2CS_OC_SUB500_CNT | single | done | G10 | G1 | -0.0401 | -1.4397 | +0.0330 | +0.0492 | -0.6528 | False |
| L2CS_OC_SUB500_LOG | single | done | G10 | G1 | -0.0478 | -1.9093 | -0.1190 | -0.0929 | -0.7923 | False |
| L2CS_OC_SUB500_SHARE | single | done | G10 | G1 | -0.0264 | -1.2205 | +0.0298 | +0.0541 | -0.6120 | False |
| L2CS_OC_SUB500_SHARELOG | single | done | G10 | G1 | -0.0409 | -1.7521 | -0.1103 | -0.0813 | -0.7716 | False |

## §2 下一步

- 有研报且锚点差距需要解释: /auto-factor-replicate:align --mode full
- 结果可接受或无研报: /auto-factor-replicate:standard
