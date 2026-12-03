# BACKTEST_REPORT — r9

- 生成时间: 2026-11-19T22:06:19
- 因子数量: 10
- rebalance_period: 20

## §1 因子横向汇总

| factor_code | branch | status | long_group | short_group | IC | ICIR | long_ann | rel_ann | max_dd | suspect |
|---|---|---|---|---|---:|---:|---:|---:|---:|---|
| XYHF10_L2_CANCEL_ONSET | single | done | G10 | G1 | +0.0970 | +2.3593 | +0.1385 | +0.1637 | -0.2693 | False |
| XYHF10_L2_CANCEL_QUANTILE_RESID_CORR | single | done | G10 | G1 | +0.1010 | +2.8548 | +0.1306 | +0.1556 | -0.2779 | False |
| XYHF10_L2_DISP_CANCEL_RATIO | single | done | G10 | G1 | -0.0165 | -0.7528 | +0.0065 | +0.0287 | -0.4108 | False |
| XYHF10_L2_DISP_FASTCANCEL_SHARE | single | done | G10 | G1 | -0.0678 | -1.9241 | -0.0260 | -0.0045 | -0.4805 | False |
| XYHF10_L2_DISP_TAKER_IMBALANCE | single | done | G10 | G1 | -0.0201 | -1.0058 | +0.0236 | +0.0462 | -0.3836 | False |
| XYHF10_L2_HIGHVOL_BUY_MINUS_SELL_ONSET | single | done | G10 | G1 | -0.0456 | -2.2660 | -0.0459 | -0.0248 | -0.5193 | False |
| XYHF10_L2_NEWORDER_ONSET | single | done | G10 | G1 | +0.1019 | +2.4402 | +0.1450 | +0.1703 | -0.2782 | False |
| XYHF10_L2_NEWORDER_QUANTILE_RESID_CORR | single | done | G10 | G1 | +0.1101 | +3.1639 | +0.1194 | +0.1441 | -0.3161 | False |
| XYHF10_L2_TAKERBUY_ONSET | single | done | G10 | G1 | +0.1025 | +2.4692 | +0.1420 | +0.1673 | -0.2800 | False |
| XYHF10_L2_TAKERSELL_ONSET | single | done | G10 | G1 | +0.1036 | +2.5369 | +0.1401 | +0.1653 | -0.2773 | False |

## §2 下一步

- 有研报且锚点差距需要解释: /auto-factor-replicate:align --mode full
- 结果可接受或无研报: /auto-factor-replicate:standard
