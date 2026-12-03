# BACKTEST_REPORT — r12

- 生成时间: 2026-11-19T23:47:36
- 因子数量: 10
- rebalance_period: 1

## §1 因子横向汇总

| factor_code | branch | status | long_group | short_group | IC | ICIR | long_ann | rel_ann | max_dd | suspect |
|---|---|---|---|---|---:|---:|---:|---:|---:|---|
| XYHF10_CMP_ALL_PAPER | single | done | G10 | G1 | +0.0446 | +3.5627 | -0.0579 | -0.0499 | -0.3077 | False |
| XYHF10_CMP_ALL_PAPER_L2 | single | done | G10 | G1 | +0.0501 | +3.7347 | -0.0148 | -0.0064 | -0.2298 | False |
| XYHF10_CMP_ALL_PAPER_REWEIGHT | single | done | G10 | G1 | +0.0490 | +3.6855 | -0.0053 | +0.0031 | -0.2000 | False |
| XYHF10_CMP_SR_DISP_FASTCANCEL_SHARE | single | done | G10 | G1 | +0.0470 | +3.7937 | -0.0177 | -0.0094 | -0.2144 | False |
| XYHF10_CMP_SR_PAPER | single | done | G10 | G1 | +0.0349 | +3.0101 | -0.1655 | -0.1585 | -0.5955 | False |
| XYHF10_CMP_VR_CANCEL_QRC | single | done | G10 | G1 | +0.0445 | +3.7431 | -0.0886 | -0.0808 | -0.4354 | False |
| XYHF10_L2_CANCEL_QUANTILE_RESID_CORR | single | done | G10 | G1 | +0.0362 | +3.5358 | -0.0664 | -0.0585 | -0.4095 | False |
| XYHF10_L2_DISP_FASTCANCEL_SHARE | single | done | G10 | G1 | -0.0393 | -3.5805 | -0.2587 | -0.2524 | -0.7628 | False |
| XYHF10_L2_NEWORDER_QUANTILE_RESID_CORR | single | done | G10 | G1 | +0.0417 | +3.7063 | -0.0779 | -0.0701 | -0.4155 | False |
| XYHF10_VR_QUANTILE_RESID_CORR | single | done | G10 | G1 | +0.0448 | +3.7802 | -0.0972 | -0.0896 | -0.4434 | False |

## §2 下一步

- 有研报且锚点差距需要解释: /auto-factor-replicate:align --mode full
- 结果可接受或无研报: /auto-factor-replicate:standard
