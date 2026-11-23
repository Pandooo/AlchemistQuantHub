# BACKTEST_REPORT — r3

- 生成时间: 2026-11-19T12:12:42
- 因子数量: 14
- rebalance_period: 20

## §1 因子横向汇总

| factor_code | branch | status | long_group | short_group | IC | ICIR | long_ann | rel_ann | max_dd | suspect |
|---|---|---|---|---|---:|---:|---:|---:|---:|---|
| XYHF10_BAYES_HIGHVOL_ONSET | single | done | G10 | G1 | +0.0890 | +2.3249 | +0.0789 | +0.0624 | -0.4125 | False |
| XYHF10_BAYES_LOWVOL_ONSET | single | done | G10 | G1 | +0.0354 | +1.6353 | +0.0107 | -0.0048 | -0.4555 | False |
| XYHF10_HIGHVOL_ONSET | single | done | G10 | G1 | +0.0718 | +2.1115 | +0.0645 | +0.0482 | -0.4250 | False |
| XYHF10_LOWVOL_ONSET | single | done | G10 | G1 | +0.0646 | +2.1955 | +0.0487 | +0.0326 | -0.4328 | False |
| XYHF10_LR_BETA2_AFT_MINUS_MOR | single | done | G10 | G1 | +0.0367 | +1.9614 | +0.0065 | -0.0089 | -0.4612 | False |
| XYHF10_LR_SCORE_MOR | single | done | G10 | G1 | +0.0383 | +2.1541 | +0.0718 | +0.0554 | -0.4295 | False |
| XYHF10_SR_DISPERSION_MEAN_VWAP | single | done | G10 | G1 | +0.0262 | +0.9780 | -0.0939 | -0.1078 | -0.6972 | False |
| XYHF10_SR_DISPERSION_STDNUMTRADES | single | done | G10 | G1 | +0.0416 | +1.3570 | +0.0460 | +0.0498 | -0.3044 | False |
| XYHF10_SR_DISPERSION_VOLUME_ABSRET_CORR | single | done | G10 | G1 | +0.0764 | +2.8177 | +0.0694 | +0.0531 | -0.3808 | False |
| XYHF10_SR_DISPERSION_VOLUME_ABSRET_CORR_SPEARMAN | single | done | G10 | G1 | +0.0888 | +2.6399 | +0.0786 | +0.0621 | -0.3882 | False |
| XYHF10_VR_Q80_RET_CORR | single | done | G10 | G1 | +0.0166 | +1.0938 | -0.0075 | -0.0227 | -0.4739 | False |
| XYHF10_VR_Q80_RET_CORR_SPEARMAN | single | done | G10 | G1 | -0.0409 | -1.8718 | -0.0266 | -0.0415 | -0.5303 | False |
| XYHF10_VR_QUANTILE_RESID_CORR | single | done | G10 | G1 | +0.1108 | +3.3378 | +0.0803 | +0.0638 | -0.4100 | False |
| XYHF10_VR_QUANTILE_RESID_CORR_SPEARMAN | single | done | G10 | G1 | +0.0823 | +3.8430 | +0.0694 | +0.0531 | -0.4003 | False |

## §2 下一步

- 有研报且锚点差距需要解释: /auto-factor-replicate:align --mode full
- 结果可接受或无研报: /auto-factor-replicate:standard
