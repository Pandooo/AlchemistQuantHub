# BACKTEST_REPORT — r56

- 生成时间: 2026-09-17T23:05:21
- 因子数量: 7
- rebalance_period: 21

## §1 因子横向汇总

| factor_code | branch | status | long_group | short_group | IC | ICIR | long_ann | rel_ann | max_dd | suspect |
|---|---|---|---|---|---:|---:|---:|---:|---:|---|
| L2C3_SV_DIFFAMT_GT30M | single | done | G10 | G1 | +0.0127 | +0.2925 | +0.0166 | -0.0440 | -0.4123 | False |
| L2C3_SV_DIFFAMT_LT1S | single | done | G10 | G1 | -0.0357 | -0.5931 | +0.0753 | +0.0112 | -0.6163 | False |
| L2C3_SV_DIFFAMT_M10_30 | single | done | G10 | G1 | -0.0132 | -0.3849 | -0.0299 | -0.0877 | -0.5318 | False |
| L2C3_SV_DIFFAMT_M1_10 | single | done | G10 | G1 | -0.0130 | -0.3876 | -0.0208 | -0.0791 | -0.4719 | False |
| L2C3_SV_DIFFAMT_S10_30 | single | done | G10 | G1 | -0.0574 | -1.2047 | -0.0326 | -0.0903 | -0.6577 | False |
| L2C3_SV_DIFFAMT_S1_10 | single | done | G10 | G1 | -0.0452 | -0.7151 | +0.0124 | -0.0479 | -0.6851 | False |
| L2C3_SV_DIFFAMT_S30_60 | single | done | G10 | G1 | -0.0257 | -0.8208 | -0.0684 | -0.1239 | -0.6062 | False |

## §2 下一步

- 有研报且锚点差距需要解释: /auto-factor-replicate:align --mode full
- 结果可接受或无研报: /auto-factor-replicate:standard
