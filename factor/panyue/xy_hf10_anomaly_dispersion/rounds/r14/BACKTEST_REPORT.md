# BACKTEST_REPORT — r14

- 生成时间: 2026-11-19T23:48:00
- 因子数量: 10
- rebalance_period: 1

## §1 因子横向汇总

| factor_code | branch | status | long_group | short_group | IC | ICIR | long_ann | rel_ann | max_dd | suspect |
|---|---|---|---|---|---:|---:|---:|---:|---:|---|
| XYHF10_CMP_ALL_PAPER | single | done | G10 | G1 | +0.0459 | +4.6351 | -0.0514 | -0.0651 | -0.4269 | False |
| XYHF10_CMP_ALL_PAPER_L2 | single | done | G10 | G1 | +0.0504 | +4.6776 | -0.0110 | -0.0252 | -0.3369 | False |
| XYHF10_CMP_ALL_PAPER_REWEIGHT | single | done | G10 | G1 | +0.0495 | +4.6909 | -0.0225 | -0.0366 | -0.3619 | False |
| XYHF10_CMP_SR_DISP_FASTCANCEL_SHARE | single | done | G10 | G1 | +0.0428 | +4.5973 | -0.0345 | -0.0484 | -0.3694 | False |
| XYHF10_CMP_SR_PAPER | single | done | G10 | G1 | +0.0355 | +4.1283 | -0.1391 | -0.1516 | -0.5401 | False |
| XYHF10_CMP_VR_CANCEL_QRC | single | done | G10 | G1 | +0.0477 | +5.0400 | -0.0675 | -0.0809 | -0.4490 | False |
| XYHF10_L2_CANCEL_QUANTILE_RESID_CORR | single | done | G10 | G1 | +0.0406 | +5.0495 | -0.0457 | -0.0594 | -0.4559 | False |
| XYHF10_L2_DISP_FASTCANCEL_SHARE | single | done | G10 | G1 | -0.0342 | -3.9377 | -0.2023 | -0.2138 | -0.6990 | False |
| XYHF10_L2_NEWORDER_QUANTILE_RESID_CORR | single | done | G10 | G1 | +0.0429 | +5.0212 | -0.0481 | -0.0618 | -0.4626 | False |
| XYHF10_VR_QUANTILE_RESID_CORR | single | done | G10 | G1 | +0.0471 | +4.9821 | -0.0727 | -0.0861 | -0.4461 | False |

## §2 下一步

- 有研报且锚点差距需要解释: /auto-factor-replicate:align --mode full
- 结果可接受或无研报: /auto-factor-replicate:standard
