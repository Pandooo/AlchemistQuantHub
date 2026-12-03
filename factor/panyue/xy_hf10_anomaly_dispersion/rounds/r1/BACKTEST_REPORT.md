# BACKTEST_REPORT — r1

- 生成时间: 2026-11-18T22:22:41
- 因子数量: 14
- rebalance_period: 1

## §1 因子横向汇总

| factor_code | branch | status | long_group | short_group | IC | ICIR | long_ann | rel_ann | max_dd | suspect |
|---|---|---|---|---|---:|---:|---:|---:|---:|---|
| XYHF10_BAYES_HIGHVOL_ONSET | single | done | G10 | G1 | +0.0436 | +5.4657 | -0.0069 | -0.0221 | -0.4842 | False |
| XYHF10_BAYES_LOWVOL_ONSET | single | done | G10 | G1 | +0.0138 | +2.9711 | -0.2539 | -0.2653 | -0.9278 | False |
| XYHF10_HIGHVOL_ONSET | single | done | G10 | G1 | +0.0335 | +4.6888 | -0.0722 | -0.0864 | -0.6599 | False |
| XYHF10_LOWVOL_ONSET | single | done | G10 | G1 | +0.0295 | +4.6833 | -0.1589 | -0.1717 | -0.8210 | False |
| XYHF10_LR_BETA2_AFT_MINUS_MOR | single | done | G10 | G1 | +0.0085 | +2.8162 | -0.2315 | -0.2433 | -0.9085 | False |
| XYHF10_LR_SCORE_MOR | single | done | G10 | G1 | -0.0007 | -0.2494 | -0.1693 | -0.1820 | -0.8485 | False |
| XYHF10_SR_DISPERSION_MEAN_VWAP | single | done | G10 | G1 | +0.0196 | +3.0921 | -0.3141 | -0.3246 | -0.9645 | False |
| XYHF10_SR_DISPERSION_STDNUMTRADES | single | done | G10 | G1 | +0.0263 | +3.8373 | -0.0416 | -0.0381 | -0.4459 | False |
| XYHF10_SR_DISPERSION_VOLUME_ABSRET_CORR | single | done | G10 | G1 | +0.0415 | +5.4094 | +0.0062 | -0.0092 | -0.4298 | False |
| XYHF10_SR_DISPERSION_VOLUME_ABSRET_CORR_PEARSON | single | done | G10 | G1 | +0.0298 | +4.9267 | -0.0297 | -0.0445 | -0.5395 | False |
| XYHF10_VR_Q80_RET_CORR | single | done | G10 | G1 | -0.0269 | -5.4829 | -0.2668 | -0.2780 | -0.9360 | False |
| XYHF10_VR_Q80_RET_CORR_PEARSON | single | done | G10 | G1 | +0.0138 | +4.2578 | -0.1986 | -0.2109 | -0.8726 | False |
| XYHF10_VR_QUANTILE_RESID_CORR | single | done | G10 | G1 | +0.0429 | +9.0998 | -0.0268 | -0.0417 | -0.5145 | False |
| XYHF10_VR_QUANTILE_RESID_CORR_PEARSON | single | done | G10 | G1 | +0.0562 | +7.5603 | -0.0273 | -0.0422 | -0.4921 | False |

## §2 下一步

- 有研报且锚点差距需要解释: /auto-factor-replicate:align --mode full
- 结果可接受或无研报: /auto-factor-replicate:standard
