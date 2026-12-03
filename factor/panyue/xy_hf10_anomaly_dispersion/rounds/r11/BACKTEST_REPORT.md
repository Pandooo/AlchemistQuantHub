# BACKTEST_REPORT — r11

- 生成时间: 2026-11-19T23:01:21
- 因子数量: 16
- rebalance_period: 20

## §1 因子横向汇总

| factor_code | branch | status | long_group | short_group | IC | ICIR | long_ann | rel_ann | max_dd | suspect |
|---|---|---|---|---|---:|---:|---:|---:|---:|---|
| XYHF10_BAYES_HIGHVOL_ONSET | single | done | G10 | G1 | +0.1058 | +2.5600 | +0.1330 | +0.1580 | -0.2759 | False |
| XYHF10_CMP_ALL_PAPER | single | done | G10 | G1 | +0.1078 | +2.7226 | +0.1328 | +0.1578 | -0.2791 | False |
| XYHF10_CMP_ALL_PAPER_L2 | single | done | G10 | G1 | +0.1193 | +2.6738 | +0.1553 | +0.1808 | -0.2659 | False |
| XYHF10_CMP_ALL_PAPER_REWEIGHT | single | done | G10 | G1 | +0.1161 | +2.7215 | +0.1367 | +0.1618 | -0.2633 | False |
| XYHF10_CMP_HV_CANCEL | single | done | G10 | G1 | +0.1043 | +2.4666 | +0.1379 | +0.1630 | -0.2761 | False |
| XYHF10_CMP_HV_HIGHVOL_BUY_MINUS_SELL | single | done | G10 | G1 | +0.0933 | +2.5351 | +0.1404 | +0.1656 | -0.2716 | False |
| XYHF10_CMP_HV_NEWORDER | single | done | G10 | G1 | +0.1056 | +2.5039 | +0.1403 | +0.1655 | -0.2809 | False |
| XYHF10_CMP_HV_TAKERBUY | single | done | G10 | G1 | +0.1062 | +2.5276 | +0.1401 | +0.1653 | -0.2782 | False |
| XYHF10_CMP_HV_TAKERSELL | single | done | G10 | G1 | +0.1061 | +2.5496 | +0.1377 | +0.1628 | -0.2805 | False |
| XYHF10_CMP_SR_DISP_CANCEL_RATIO | single | done | G10 | G1 | +0.0526 | +2.1307 | +0.1187 | +0.1434 | -0.2927 | False |
| XYHF10_CMP_SR_DISP_FASTCANCEL_SHARE | single | done | G10 | G1 | +0.0855 | +2.3210 | +0.1294 | +0.1543 | -0.2569 | False |
| XYHF10_CMP_SR_DISP_TAKER_IMBALANCE | single | done | G10 | G1 | +0.0499 | +1.9807 | +0.0639 | +0.0874 | -0.3230 | False |
| XYHF10_CMP_SR_PAPER | single | done | G10 | G1 | +0.0700 | +2.1457 | +0.0573 | +0.0807 | -0.3018 | False |
| XYHF10_CMP_VR_CANCEL_QRC | single | done | G10 | G1 | +0.1157 | +2.9444 | +0.1338 | +0.1588 | -0.2850 | False |
| XYHF10_CMP_VR_NEWORDER_QRC | single | done | G10 | G1 | +0.1162 | +3.0812 | +0.1202 | +0.1450 | -0.3097 | False |
| XYHF10_VR_QUANTILE_RESID_CORR | single | done | G10 | G1 | +0.1140 | +3.0575 | +0.1240 | +0.1489 | -0.2979 | False |

## §2 下一步

- 有研报且锚点差距需要解释: /auto-factor-replicate:align --mode full
- 结果可接受或无研报: /auto-factor-replicate:standard
