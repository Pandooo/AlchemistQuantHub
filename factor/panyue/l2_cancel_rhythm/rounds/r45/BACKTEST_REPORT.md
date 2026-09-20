# BACKTEST_REPORT — r45

- 生成时间: 2026-09-15T12:52:12
- 因子数量: 3
- rebalance_period: 21

## §1 因子横向汇总

| factor_code | branch | status | long_group | short_group | IC | ICIR | long_ann | rel_ann | max_dd | suspect |
|---|---|---|---|---|---:|---:|---:|---:|---:|---|
| GF_BUY_CANCEL_ALGO_RATIO | single | done | G10 | G1 | +0.0005 | +0.0097 | +0.0563 | -0.0066 | -0.5306 | False |
| GF_REL_COUNT_PER_ACTIVE_MIN | single | done | G10 | G1 | -0.0582 | -1.0917 | +0.0390 | -0.0229 | -0.6172 | False |
| GF_TIME_CLOSE_MINUS_OPEN_SHARE | single | done | G10 | G1 | +0.0382 | +1.2938 | +0.0930 | +0.0278 | -0.3502 | False |

## §2 下一步

- 有研报且锚点差距需要解释: /auto-factor-replicate:align --mode full
- 结果可接受或无研报: /auto-factor-replicate:standard
