# BACKTEST_REPORT — r4

- 生成时间: 2026-05-28T22:42:57
- 因子数量: 18
- rebalance_period: 20

## §1 因子横向汇总

| factor_code | IC | ICIR | long_ann | rel_ann | max_dd | suspect |
|---|---:|---:|---:|---:|---:|---|
| BF_ANCHOR_CAF_BP | -0.0062 | -0.1975 | +0.0996 | +0.0158 | -0.5341 | False |
| BF_ANCHOR_CAF_EP | +0.0081 | +0.3140 | +0.1025 | +0.0150 | -0.4891 | False |
| BF_ANCHOR_LONG_1Y | +0.0234 | +1.0237 | +0.1288 | +0.0637 | -0.4964 | False |
| BF_ANCHOR_LONG_2Y | +0.0120 | +0.5447 | +0.0626 | +0.0105 | -0.5027 | False |
| BF_ANCHOR_LONG_3Y | +0.0068 | +0.2976 | +0.0556 | -0.0007 | -0.5389 | False |
| BF_ANCHOR_SHORT_QOQ | +0.0536 | +2.0057 | +0.1848 | +0.1142 | -0.4256 | False |
| BF_ANCHOR_SHORT_TSRANK | +0.0482 | +2.1044 | +0.1669 | +0.1000 | -0.3972 | False |
| BF_HERDING_SLSV_ALL | -0.0056 | -0.1968 | +0.0307 | -0.0183 | -0.5630 | False |
| BF_HERDING_SLSV_TOP10 | -0.0021 | -0.0821 | +0.0398 | -0.0067 | -0.5065 | False |
| BF_HERDING_SLSV_TOP100 | -0.0029 | -0.0983 | +0.0331 | -0.0150 | -0.5437 | False |
| BF_HERDING_SLSV_TOP20 | -0.0022 | -0.0812 | +0.0303 | -0.0159 | -0.5273 | False |
| BF_HERDING_SLSV_TOP50 | -0.0033 | -0.1115 | +0.0316 | -0.0161 | -0.5394 | False |
| BF_PROSPECT_PTV_20D | -0.0293 | -0.6728 | -0.0101 | -0.0724 | -0.6241 | False |
| BF_PROSPECT_PTV_20M | -0.0424 | -1.2072 | -0.0453 | -0.0931 | -0.7296 | False |
| BF_PROSPECT_PTV_40D | -0.0279 | -0.5813 | +0.0409 | -0.0289 | -0.5681 | False |
| BF_PROSPECT_PTV_40M | -0.0455 | -1.5780 | -0.0360 | -0.0829 | -0.7237 | False |
| BF_PROSPECT_PTV_60D | -0.0183 | -0.3758 | +0.0810 | +0.0065 | -0.4784 | False |
| BF_PROSPECT_PTV_60M | -0.0386 | -1.4891 | -0.0158 | -0.0628 | -0.6852 | False |

## §2 下一步

- 有研报且锚点差距需要解释: /auto-factor-replicate:align --mode full
- 结果可接受或无研报: /auto-factor-replicate:standard
