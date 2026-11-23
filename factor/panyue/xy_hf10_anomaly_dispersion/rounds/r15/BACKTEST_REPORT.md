# BACKTEST_REPORT — r15

- 生成时间: 2026-11-19T23:47:11
- 因子数量: 10
- rebalance_period: 20

## §1 因子横向汇总

| factor_code | branch | status | long_group | short_group | IC | ICIR | long_ann | rel_ann | max_dd | suspect |
|---|---|---|---|---|---:|---:|---:|---:|---:|---|
| XYHF10_CMP_ALL_PAPER | single | done | G10 | G1 | +0.0795 | +1.7905 | +0.0665 | +0.0511 | -0.2635 | False |
| XYHF10_CMP_ALL_PAPER_L2 | single | done | G10 | G1 | +0.0897 | +1.8315 | +0.0914 | +0.0757 | -0.2535 | False |
| XYHF10_CMP_ALL_PAPER_REWEIGHT | single | done | G10 | G1 | +0.0876 | +1.8446 | +0.0766 | +0.0611 | -0.2428 | False |
| XYHF10_CMP_SR_DISP_FASTCANCEL_SHARE | single | done | G10 | G1 | +0.0755 | +1.7789 | +0.0838 | +0.0682 | -0.2432 | False |
| XYHF10_CMP_SR_PAPER | single | done | G10 | G1 | +0.0564 | +1.5024 | +0.0146 | -0.0001 | -0.3023 | False |
| XYHF10_CMP_VR_CANCEL_QRC | single | done | G10 | G1 | +0.0879 | +2.0779 | +0.0699 | +0.0545 | -0.2533 | False |
| XYHF10_L2_CANCEL_QUANTILE_RESID_CORR | single | done | G10 | G1 | +0.0775 | +2.1712 | +0.0760 | +0.0605 | -0.2864 | False |
| XYHF10_L2_DISP_FASTCANCEL_SHARE | single | done | G10 | G1 | -0.0629 | -1.5764 | -0.0644 | -0.0779 | -0.5299 | False |
| XYHF10_L2_NEWORDER_QUANTILE_RESID_CORR | single | done | G10 | G1 | +0.0810 | +2.1496 | +0.0627 | +0.0474 | -0.2951 | False |
| XYHF10_VR_QUANTILE_RESID_CORR | single | done | G10 | G1 | +0.0850 | +2.0100 | +0.0582 | +0.0429 | -0.2534 | False |

## §2 下一步

- 有研报且锚点差距需要解释: /auto-factor-replicate:align --mode full
- 结果可接受或无研报: /auto-factor-replicate:standard
