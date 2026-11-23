# BACKTEST_REPORT — r8

- 生成时间: 2026-11-19T22:06:18
- 因子数量: 10
- rebalance_period: 1

## §1 因子横向汇总

| factor_code | branch | status | long_group | short_group | IC | ICIR | long_ann | rel_ann | max_dd | suspect |
|---|---|---|---|---|---:|---:|---:|---:|---:|---|
| XYHF10_L2_CANCEL_ONSET | single | done | G10 | G1 | +0.0498 | +5.7484 | +0.0462 | +0.0693 | -0.3510 | False |
| XYHF10_L2_CANCEL_QUANTILE_RESID_CORR | single | done | G10 | G1 | +0.0524 | +7.0130 | +0.0203 | +0.0428 | -0.3659 | False |
| XYHF10_L2_DISP_CANCEL_RATIO | single | done | G10 | G1 | -0.0044 | -0.9508 | -0.1730 | -0.1548 | -0.6209 | False |
| XYHF10_L2_DISP_FASTCANCEL_SHARE | single | done | G10 | G1 | -0.0366 | -4.9642 | -0.2351 | -0.2182 | -0.7505 | False |
| XYHF10_L2_DISP_TAKER_IMBALANCE | single | done | G10 | G1 | -0.0126 | -2.5848 | -0.1582 | -0.1397 | -0.6313 | False |
| XYHF10_L2_HIGHVOL_BUY_MINUS_SELL_ONSET | single | done | G10 | G1 | -0.0251 | -5.6711 | -0.2643 | -0.2480 | -0.7901 | False |
| XYHF10_L2_NEWORDER_ONSET | single | done | G10 | G1 | +0.0513 | +5.8577 | +0.0640 | +0.0875 | -0.3363 | False |
| XYHF10_L2_NEWORDER_QUANTILE_RESID_CORR | single | done | G10 | G1 | +0.0569 | +7.4617 | +0.0177 | +0.0402 | -0.3851 | False |
| XYHF10_L2_TAKERBUY_ONSET | single | done | G10 | G1 | +0.0515 | +5.8956 | +0.0607 | +0.0841 | -0.3397 | False |
| XYHF10_L2_TAKERSELL_ONSET | single | done | G10 | G1 | +0.0520 | +6.0921 | +0.0496 | +0.0728 | -0.3498 | False |

## §2 下一步

- 有研报且锚点差距需要解释: /auto-factor-replicate:align --mode full
- 结果可接受或无研报: /auto-factor-replicate:standard
