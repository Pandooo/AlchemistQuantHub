# BACKTEST_REPORT — r3

> 2026-06-23: r3 已由原完整训练产物收敛而来，其他 r3 子轮次中间尝试已删除；`rounds/latest` 指向 `r3`。

- 生成时间: 2026-06-22T14:32:19
- 因子数量: 1
- rebalance_period: 20

## §1 因子横向汇总

| factor_code | branch | status | long_group | short_group | IC | ICIR | long_ann | rel_ann | max_dd | suspect |
|---|---|---|---|---|---:|---:|---:|---:|---:|---|
| XLSTM_FVAE_COMBINED | single | done | G20 | G1 | +0.1501 | +5.7921 | +0.0695 | +0.0910 | -0.3365 | False |

## §2 下一步

- 有研报且锚点差距需要解释: /auto-factor-replicate:align --mode full
- 结果可接受或无研报: /auto-factor-replicate:standard
