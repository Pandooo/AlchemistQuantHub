# BACKTEST_REPORT — r13

- 生成时间: 2026-11-19T23:46:47
- 因子数量: 10
- rebalance_period: 20

## §1 因子横向汇总

| factor_code | branch | status | long_group | short_group | IC | ICIR | long_ann | rel_ann | max_dd | suspect |
|---|---|---|---|---|---:|---:|---:|---:|---:|---|
| XYHF10_CMP_ALL_PAPER | single | done | G10 | G1 | +0.0800 | +1.4507 | +0.0340 | +0.0428 | -0.1886 | False |
| XYHF10_CMP_ALL_PAPER_L2 | single | done | G10 | G1 | +0.0923 | +1.5244 | +0.0799 | +0.0890 | -0.1610 | False |
| XYHF10_CMP_ALL_PAPER_REWEIGHT | single | done | G10 | G1 | +0.0895 | +1.5047 | +0.0829 | +0.0920 | -0.1485 | False |
| XYHF10_CMP_SR_DISP_FASTCANCEL_SHARE | single | done | G10 | G1 | +0.0789 | +1.4439 | +0.0496 | +0.0584 | -0.1735 | False |
| XYHF10_CMP_SR_PAPER | single | done | G10 | G1 | +0.0537 | +1.0707 | -0.0181 | -0.0098 | -0.2154 | False |
| XYHF10_CMP_VR_CANCEL_QRC | single | done | G10 | G1 | +0.0872 | +1.6448 | +0.0431 | +0.0519 | -0.2385 | False |
| XYHF10_L2_CANCEL_QUANTILE_RESID_CORR | single | done | G10 | G1 | +0.0710 | +1.5562 | +0.0292 | +0.0379 | -0.2631 | False |
| XYHF10_L2_DISP_FASTCANCEL_SHARE | single | done | G10 | G1 | -0.0697 | -1.4330 | -0.1334 | -0.1261 | -0.5917 | False |
| XYHF10_L2_NEWORDER_QUANTILE_RESID_CORR | single | done | G10 | G1 | +0.0845 | +1.6940 | +0.0256 | +0.0343 | -0.2078 | False |
| XYHF10_VR_QUANTILE_RESID_CORR | single | done | G10 | G1 | +0.0887 | +1.6999 | +0.0362 | +0.0449 | -0.2382 | False |

## §2 下一步

- 有研报且锚点差距需要解释: /auto-factor-replicate:align --mode full
- 结果可接受或无研报: /auto-factor-replicate:standard
