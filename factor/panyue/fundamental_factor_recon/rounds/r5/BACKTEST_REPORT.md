# BACKTEST_REPORT — r5

- 生成时间: 2026-06-01T18:54:20
- 因子数量: 13
- rebalance_period: 20

## §1 因子横向汇总

| factor_code | branch | status | long_group | short_group | IC | ICIR | long_ann | rel_ann | max_dd | suspect |
|---|---|---|---|---|---:|---:|---:|---:|---:|---|
| RECON_BP | single | done | G10 | G1 | +0.0590 | +2.0631 | +0.0486 | +0.0915 | -0.5120 | False |
| RECON_CASH_VAL | single | done | G10 | G1 | +0.0411 | +2.1109 | +0.0502 | +0.0947 | -0.5460 | False |
| RECON_CON_EP | single | done | G10 | G1 | +0.0238 | +1.1947 | +0.0120 | +0.0553 | -0.6008 | False |
| RECON_DELTA_ROE | single | done | G10 | G1 | +0.0571 | +3.6506 | +0.0528 | +0.0979 | -0.5368 | False |
| RECON_DIV_YIELD_TTM | single | done | G10 | G1 | +0.0345 | +1.7961 | +0.0433 | +0.0863 | -0.5371 | False |
| RECON_EPTTM | single | done | G10 | G1 | +0.0532 | +2.5249 | +0.0928 | +0.1386 | -0.4874 | False |
| RECON_EPTTM_ZSCORE | single | done | G10 | G1 | +0.0889 | +4.4890 | +0.1228 | +0.1781 | -0.4462 | False |
| RECON_PB_ROE | single | done | G10 | G1 | +0.0895 | +3.8714 | +0.1567 | +0.2044 | -0.4395 | False |
| RECON_QUART_CFP | single | done | G10 | G1 | +0.0330 | +2.9034 | +0.0096 | +0.0515 | -0.5648 | False |
| RECON_QUART_EP | single | done | G10 | G1 | +0.0812 | +3.7573 | +0.1648 | +0.2136 | -0.4554 | False |
| RECON_QUART_NP_YOY | single | done | G10 | G1 | +0.0644 | +3.0219 | +0.0985 | +0.1467 | -0.4784 | False |
| RECON_QUART_ROE | single | done | G10 | G1 | +0.0501 | +2.1049 | +0.0773 | +0.1243 | -0.5070 | False |
| RECON_QUART_SP | single | done | G10 | G1 | +0.0559 | +2.1200 | +0.0735 | +0.1179 | -0.4971 | False |

## §2 下一步

- 有研报且锚点差距需要解释: /auto-factor-replicate:align --mode full
- 结果可接受或无研报: /auto-factor-replicate:standard
