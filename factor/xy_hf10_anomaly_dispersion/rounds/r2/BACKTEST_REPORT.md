# BACKTEST_REPORT — r2

- 生成时间: 2026-11-19T10:50:06
- 因子数量: 14
- rebalance_period: 1

## §1 因子横向汇总

| factor_code | branch | status | long_group | short_group | IC | ICIR | long_ann | rel_ann | max_dd | suspect |
|---|---|---|---|---|---:|---:|---:|---:|---:|---|
| XYHF10_BAYES_HIGHVOL_ONSET | single | done | G10 | G1 | +0.0434 | +5.4359 | -0.0043 | -0.0196 | -0.4778 | False |
| XYHF10_BAYES_LOWVOL_ONSET | single | done | G10 | G1 | +0.0149 | +3.1491 | -0.2383 | -0.2499 | -0.9139 | False |
| XYHF10_HIGHVOL_ONSET | single | done | G10 | G1 | +0.0330 | +4.6064 | -0.0724 | -0.0866 | -0.6585 | False |
| XYHF10_LOWVOL_ONSET | single | done | G10 | G1 | +0.0304 | +4.8122 | -0.1474 | -0.1605 | -0.8061 | False |
| XYHF10_LR_BETA2_AFT_MINUS_MOR | single | done | G10 | G1 | +0.0199 | +4.9994 | -0.1724 | -0.1850 | -0.8503 | False |
| XYHF10_LR_SCORE_MOR | single | done | G10 | G1 | +0.0188 | +5.0424 | -0.0899 | -0.1038 | -0.7016 | False |
| XYHF10_SR_DISPERSION_MEAN_VWAP | single | done | G10 | G1 | +0.0204 | +3.2358 | -0.3140 | -0.3245 | -0.9644 | False |
| XYHF10_SR_DISPERSION_STDNUMTRADES | single | done | G10 | G1 | +0.0294 | +4.4888 | -0.0417 | -0.0382 | -0.4475 | False |
| XYHF10_SR_DISPERSION_VOLUME_ABSRET_CORR | single | done | G10 | G1 | +0.0362 | +5.6441 | -0.0200 | -0.0350 | -0.5195 | False |
| XYHF10_SR_DISPERSION_VOLUME_ABSRET_CORR_SPEARMAN | single | done | G10 | G1 | +0.0424 | +5.5074 | +0.0078 | -0.0076 | -0.4288 | False |
| XYHF10_VR_Q80_RET_CORR | single | done | G10 | G1 | +0.0138 | +4.2578 | -0.1986 | -0.2109 | -0.8726 | False |
| XYHF10_VR_Q80_RET_CORR_SPEARMAN | single | done | G10 | G1 | -0.0269 | -5.4829 | -0.2668 | -0.2780 | -0.9360 | False |
| XYHF10_VR_QUANTILE_RESID_CORR | single | done | G10 | G1 | +0.0562 | +7.5603 | -0.0273 | -0.0422 | -0.4921 | False |
| XYHF10_VR_QUANTILE_RESID_CORR_SPEARMAN | single | done | G10 | G1 | +0.0429 | +9.0998 | -0.0268 | -0.0417 | -0.5145 | False |

## §2 下一步

- 有研报且锚点差距需要解释: /auto-factor-replicate:align --mode full
- 结果可接受或无研报: /auto-factor-replicate:standard
