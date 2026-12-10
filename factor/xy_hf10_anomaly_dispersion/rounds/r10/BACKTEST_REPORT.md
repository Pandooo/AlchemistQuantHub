# BACKTEST_REPORT — r10

- 生成时间: 2026-11-19T23:01:20
- 因子数量: 16
- rebalance_period: 1

## §1 因子横向汇总

| factor_code | branch | status | long_group | short_group | IC | ICIR | long_ann | rel_ann | max_dd | suspect |
|---|---|---|---|---|---:|---:|---:|---:|---:|---|
| XYHF10_BAYES_HIGHVOL_ONSET | single | done | G10 | G1 | +0.0524 | +6.0292 | +0.0592 | +0.0826 | -0.3430 | False |
| XYHF10_CMP_ALL_PAPER | single | done | G10 | G1 | +0.0575 | +6.6234 | +0.0181 | +0.0406 | -0.3644 | False |
| XYHF10_CMP_ALL_PAPER_L2 | single | done | G10 | G1 | +0.0624 | +6.5697 | +0.0621 | +0.0855 | -0.3189 | False |
| XYHF10_CMP_ALL_PAPER_REWEIGHT | single | done | G10 | G1 | +0.0614 | +6.6494 | +0.0475 | +0.0706 | -0.3228 | False |
| XYHF10_CMP_HV_CANCEL | single | done | G10 | G1 | +0.0526 | +5.9112 | +0.0615 | +0.0850 | -0.3421 | False |
| XYHF10_CMP_HV_HIGHVOL_BUY_MINUS_SELL | single | done | G10 | G1 | +0.0477 | +6.0953 | +0.0198 | +0.0423 | -0.3466 | False |
| XYHF10_CMP_HV_NEWORDER | single | done | G10 | G1 | +0.0528 | +5.9545 | +0.0709 | +0.0945 | -0.3322 | False |
| XYHF10_CMP_HV_TAKERBUY | single | done | G10 | G1 | +0.0529 | +5.9808 | +0.0690 | +0.0926 | -0.3315 | False |
| XYHF10_CMP_HV_TAKERSELL | single | done | G10 | G1 | +0.0529 | +6.0645 | +0.0625 | +0.0860 | -0.3382 | False |
| XYHF10_CMP_SR_DISP_CANCEL_RATIO | single | done | G10 | G1 | +0.0282 | +5.1687 | -0.0296 | -0.0082 | -0.4240 | False |
| XYHF10_CMP_SR_DISP_FASTCANCEL_SHARE | single | done | G10 | G1 | +0.0486 | +6.1492 | +0.0208 | +0.0434 | -0.3240 | False |
| XYHF10_CMP_SR_DISP_TAKER_IMBALANCE | single | done | G10 | G1 | +0.0315 | +5.3712 | -0.0850 | -0.0648 | -0.4880 | False |
| XYHF10_CMP_SR_PAPER | single | done | G10 | G1 | +0.0443 | +5.9454 | -0.0688 | -0.0482 | -0.4770 | False |
| XYHF10_CMP_VR_CANCEL_QRC | single | done | G10 | G1 | +0.0610 | +7.2375 | +0.0274 | +0.0501 | -0.3665 | False |
| XYHF10_CMP_VR_NEWORDER_QRC | single | done | G10 | G1 | +0.0611 | +7.4083 | +0.0159 | +0.0383 | -0.3838 | False |
| XYHF10_VR_QUANTILE_RESID_CORR | single | done | G10 | G1 | +0.0604 | +7.4229 | -0.0015 | +0.0206 | -0.3989 | False |

## §2 下一步

- 有研报且锚点差距需要解释: /auto-factor-replicate:align --mode full
- 结果可接受或无研报: /auto-factor-replicate:standard
