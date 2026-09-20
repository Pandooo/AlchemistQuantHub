# BACKTEST_REPORT — r44

- 生成时间: 2026-09-15T12:49:54
- 因子数量: 3
- rebalance_period: 21

## §1 因子横向汇总

| factor_code | branch | status | long_group | short_group | IC | ICIR | long_ann | rel_ann | max_dd | suspect |
|---|---|---|---|---|---:|---:|---:|---:|---:|---|
| GF_BUY_CANCEL_ALGO_RATIO | single | done | G10 | G1 | -0.0014 | -0.0298 | +0.0539 | -0.0089 | -0.5232 | False |
| GF_REL_COUNT_PER_ACTIVE_MIN | single | done | G10 | G1 | -0.0259 | -0.5554 | +0.0728 | +0.0089 | -0.5194 | False |
| GF_TIME_CLOSE_MINUS_OPEN_SHARE | single | done | G10 | G1 | +0.0395 | +1.0947 | +0.0977 | +0.0323 | -0.2919 | False |

## §2 下一步

- 有研报且锚点差距需要解释: /auto-factor-replicate:align --mode full
- 结果可接受或无研报: /auto-factor-replicate:standard
