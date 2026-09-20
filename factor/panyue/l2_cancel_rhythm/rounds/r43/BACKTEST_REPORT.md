# BACKTEST_REPORT — r43

- 生成时间: 2026-09-15T12:47:39
- 因子数量: 3
- rebalance_period: 21

## §1 因子横向汇总

| factor_code | branch | status | long_group | short_group | IC | ICIR | long_ann | rel_ann | max_dd | suspect |
|---|---|---|---|---|---:|---:|---:|---:|---:|---|
| GF_BUY_CANCEL_ALGO_RATIO | single | done | G10 | G1 | +0.0442 | +1.2099 | +0.2047 | +0.1329 | -0.3741 | False |
| GF_REL_COUNT_PER_ACTIVE_MIN | single | done | G10 | G1 | -0.1057 | -2.4375 | -0.0749 | -0.1300 | -0.7030 | False |
| GF_TIME_CLOSE_MINUS_OPEN_SHARE | single | done | G10 | G1 | +0.0428 | +1.9264 | +0.1628 | +0.0935 | -0.3221 | False |

## §2 下一步

- 有研报且锚点差距需要解释: /auto-factor-replicate:align --mode full
- 结果可接受或无研报: /auto-factor-replicate:standard
