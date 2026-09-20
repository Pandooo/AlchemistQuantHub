# BACKTEST_REPORT — r47

- 生成时间: 2026-09-16T02:50:44
- 因子数量: 18
- rebalance_period: 5

## §1 因子横向汇总

| factor_code | branch | status | long_group | short_group | IC | ICIR | long_ann | rel_ann | max_dd | suspect |
|---|---|---|---|---|---:|---:|---:|---:|---:|---|
| L2CS_AUC_BIGRATIO | single | done | G10 | G1 | -0.0382 | -3.0195 | -0.0010 | -0.0588 | -0.5217 | False |
| L2CS_AUC_CNT | single | done | G10 | G1 | -0.0682 | -3.8561 | -0.1972 | -0.2721 | -0.8019 | False |
| L2CS_AUC_IMB | single | done | G10 | G1 | +0.0341 | +3.0936 | +0.0966 | +0.1241 | -0.2963 | False |
| L2CS_AUC_INCALL | single | done | G10 | G1 | -0.0691 | -4.4818 | -0.2266 | -0.2838 | -0.8265 | False |
| L2CS_AUC_LE3S | single | done | G10 | G1 | -0.0198 | -2.2359 | +0.0366 | +0.0134 | -0.4199 | False |
| L2CS_OC_INT_SHARE | single | done | G10 | G1 | +0.0105 | +0.9517 | +0.1512 | +0.1142 | -0.3673 | False |
| L2CS_OC_M369_CNT | single | done | G10 | G1 | -0.0331 | -1.7524 | +0.0644 | +0.0326 | -0.4712 | False |
| L2CS_OC_M369_LOG | single | done | G10 | G1 | -0.0290 | -1.8723 | +0.0057 | -0.0104 | -0.4846 | False |
| L2CS_OC_M369_SHARE | single | done | G10 | G1 | +0.0149 | +1.5240 | +0.1562 | +0.1175 | -0.3896 | False |
| L2CS_OC_M369_SHARELOG | single | done | G10 | G1 | -0.0042 | -0.3761 | +0.0605 | +0.0453 | -0.3774 | False |
| L2CS_OC_NONM3_CNT | single | done | G10 | G1 | -0.0493 | -2.4385 | +0.0336 | -0.0095 | -0.5304 | False |
| L2CS_OC_NONM3_LOG | single | done | G10 | G1 | -0.0458 | -2.4528 | -0.0176 | -0.0441 | -0.5898 | False |
| L2CS_OC_NONM3_SHARE | single | done | G10 | G1 | -0.0017 | -0.1573 | +0.1137 | +0.0810 | -0.4254 | False |
| L2CS_OC_NONM3_SHARELOG | single | done | G10 | G1 | -0.0227 | -1.4682 | +0.0539 | +0.0341 | -0.4840 | False |
| L2CS_OC_SUB500_CNT | single | done | G10 | G1 | -0.0539 | -2.7917 | +0.0021 | -0.0429 | -0.6025 | False |
| L2CS_OC_SUB500_LOG | single | done | G10 | G1 | -0.0615 | -3.3563 | -0.1536 | -0.1829 | -0.7712 | False |
| L2CS_OC_SUB500_SHARE | single | done | G10 | G1 | -0.0215 | -1.5234 | +0.0871 | +0.0531 | -0.5057 | False |
| L2CS_OC_SUB500_SHARELOG | single | done | G10 | G1 | -0.0502 | -3.0460 | -0.1123 | -0.1361 | -0.7229 | False |

## §2 下一步

- 有研报且锚点差距需要解释: /auto-factor-replicate:align --mode full
- 结果可接受或无研报: /auto-factor-replicate:standard
