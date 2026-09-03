# BACKTEST_REPORT — r3

- 生成时间: 2026-05-29T00:32:34
- 因子数量: 5
- rebalance_period: 10

## §1 因子横向汇总

| factor_code | IC | ICIR | long_ann | rel_ann | max_dd | suspect |
|---|---:|---:|---:|---:|---:|---|
| RNN_DAY_MULTI | +0.0784 | +3.7789 | +0.1058 | +0.0849 | -0.2867 | False |
| RNN_DAY_UNI | +0.0805 | +3.9380 | +0.1354 | +0.1158 | -0.2729 | False |
| RNN_MS_MULTI | +0.1172 | +6.6810 | +0.1708 | +0.1503 | -0.2604 | False |
| RNN_MS_UNI | +0.1165 | +6.3628 | +0.1716 | +0.1536 | -0.3087 | False |
| RNN_MULTIFREQ_AVG | +0.1151 | +5.4679 | +0.1708 | +0.1509 | -0.3023 | False |

## §2 下一步

- 有研报且锚点差距需要解释: /auto-factor-replicate:align --mode full
- 结果可接受或无研报: /auto-factor-replicate:standard
