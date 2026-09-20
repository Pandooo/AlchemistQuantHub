# BACKTEST_REPORT — r46

- 生成时间: 2026-09-15T12:54:27
- 因子数量: 3
- rebalance_period: 21

## §1 因子横向汇总

| factor_code | branch | status | long_group | short_group | IC | ICIR | long_ann | rel_ann | max_dd | suspect |
|---|---|---|---|---|---:|---:|---:|---:|---:|---|
| GF_BUY_CANCEL_ALGO_RATIO | single | done | G10 | G1 | +0.0323 | +0.8016 | +0.1494 | +0.0809 | -0.4456 | False |
| GF_REL_COUNT_PER_ACTIVE_MIN | single | done | G10 | G1 | -0.0760 | -1.5700 | -0.0714 | -0.1267 | -0.7137 | False |
| GF_TIME_CLOSE_MINUS_OPEN_SHARE | single | done | G10 | G1 | +0.0440 | +1.7963 | +0.1172 | +0.0507 | -0.3521 | False |

## §2 下一步

- 有研报且锚点差距需要解释: /auto-factor-replicate:align --mode full
- 结果可接受或无研报: /auto-factor-replicate:standard
