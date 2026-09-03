# BACKTEST_REPORT — r13

- 生成时间: 2026-06-02T11:43:17
- 因子数量: 13
- rebalance_period: 20

## §1 因子横向汇总

| factor_code | branch | status | long_group | short_group | IC | ICIR | long_ann | rel_ann | max_dd | suspect |
|---|---|---|---|---|---:|---:|---:|---:|---:|---|
| RECON_BP | single | done | G10 | G1 | +0.0516 | +1.7096 | +0.0877 | +0.0477 | -0.4592 | False |
| RECON_CASH_VAL | single | done | G10 | G1 | +0.0393 | +1.9713 | +0.1049 | +0.0657 | -0.4754 | False |
| RECON_CON_EP | single | done | G10 | G1 | +0.0465 | +2.6372 | +0.1123 | +0.0736 | -0.4441 | False |
| RECON_DELTA_ROE | single | done | G10 | G1 | +0.0613 | +3.9132 | +0.1269 | +0.0875 | -0.4641 | False |
| RECON_DIV_YIELD_TTM | single | done | G10 | G1 | +0.0345 | +1.7569 | +0.0963 | +0.0560 | -0.4842 | False |
| RECON_EPTTM | single | done | G10 | G1 | +0.0610 | +2.9698 | +0.1664 | +0.1246 | -0.4349 | False |
| RECON_EPTTM_ZSCORE | single | done | G10 | G1 | +0.0876 | +4.2624 | +0.1868 | +0.1520 | -0.4153 | False |
| RECON_PB_ROE | single | done | G10 | G1 | +0.0923 | +3.9785 | +0.2231 | +0.1785 | -0.4315 | False |
| RECON_QUART_CFP | single | done | G10 | G1 | +0.0329 | +2.8720 | +0.0802 | +0.0412 | -0.4781 | False |
| RECON_QUART_EP | single | done | G10 | G1 | +0.0877 | +4.0957 | +0.2441 | +0.1997 | -0.4494 | False |
| RECON_QUART_NP_YOY | single | done | G10 | G1 | +0.0719 | +3.3655 | +0.1896 | +0.1492 | -0.4634 | False |
| RECON_QUART_ROE | single | done | G10 | G1 | +0.0609 | +2.5130 | +0.1926 | +0.1517 | -0.4613 | False |
| RECON_QUART_SP | single | done | G10 | G1 | +0.0478 | +1.7171 | +0.1144 | +0.0740 | -0.4557 | False |

## §2 下一步

- 有研报且锚点差距需要解释: /auto-factor-replicate:align --mode full
- 结果可接受或无研报: /auto-factor-replicate:standard
