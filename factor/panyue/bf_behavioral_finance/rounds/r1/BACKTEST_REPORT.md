# BACKTEST_REPORT

## §1 概览

- Phase A 因子数: 18
- 主 horizon: 21d
- Phase B: skipped

## §2 因子核心结果

| factor_code | origin | IC | ICIR | LS 年化 | Sharpe | MaxDD | suspect |
|---|---|---:|---:|---:|---:|---:|---|
| [BF_ANCHOR_CAF_BP](factors/BF_ANCHOR_CAF_BP/FACTOR_REPORT.md) | research_replication | +0.0429 | +1.2499 | +0.0742 | +0.6340 | -0.0876 | True |
| [BF_ANCHOR_CAF_EP](factors/BF_ANCHOR_CAF_EP/FACTOR_REPORT.md) | research_replication | +0.0435 | +1.5196 | +0.1790 | +1.7775 | -0.0679 | True |
| [BF_ANCHOR_LONG_1Y](factors/BF_ANCHOR_LONG_1Y/FACTOR_REPORT.md) | research_replication | +0.0087 | +0.4113 | -0.0366 | -0.4151 | -0.3985 | True |
| [BF_ANCHOR_LONG_2Y](factors/BF_ANCHOR_LONG_2Y/FACTOR_REPORT.md) | research_replication | +0.0040 | +0.1935 | -0.0119 | -0.1106 | -0.2418 | True |
| [BF_ANCHOR_LONG_3Y](factors/BF_ANCHOR_LONG_3Y/FACTOR_REPORT.md) | research_replication | +0.0029 | +0.1329 | -0.0258 | -0.2300 | -0.3634 | True |
| [BF_ANCHOR_SHORT_QOQ](factors/BF_ANCHOR_SHORT_QOQ/FACTOR_REPORT.md) | research_replication | +0.0568 | +2.1889 | +0.2450 | +1.8322 | -0.1276 | True |
| [BF_ANCHOR_SHORT_TSRANK](factors/BF_ANCHOR_SHORT_TSRANK/FACTOR_REPORT.md) | research_replication | +0.0538 | +2.4665 | -0.0699 | -0.1043 | -0.8114 | True |
| [BF_HERDING_SLSV_ALL](factors/BF_HERDING_SLSV_ALL/FACTOR_REPORT.md) | research_replication | -0.0087 | -0.3114 | -0.0995 | -0.5913 | -0.7999 | False |
| [BF_HERDING_SLSV_TOP10](factors/BF_HERDING_SLSV_TOP10/FACTOR_REPORT.md) | research_replication | -0.0070 | -0.2695 | -0.1490 | -0.4128 | -0.9074 | True |
| [BF_HERDING_SLSV_TOP100](factors/BF_HERDING_SLSV_TOP100/FACTOR_REPORT.md) | research_replication | -0.0069 | -0.2417 | -0.1283 | -0.7810 | -0.8281 | False |
| [BF_HERDING_SLSV_TOP20](factors/BF_HERDING_SLSV_TOP20/FACTOR_REPORT.md) | research_replication | -0.0070 | -0.2533 | -0.1840 | -0.6043 | -0.9470 | False |
| [BF_HERDING_SLSV_TOP50](factors/BF_HERDING_SLSV_TOP50/FACTOR_REPORT.md) | research_replication | -0.0073 | -0.2502 | -0.1870 | -1.0009 | -0.9314 | True |
| [BF_PROSPECT_PTV_20D](factors/BF_PROSPECT_PTV_20D/FACTOR_REPORT.md) | research_replication | -0.0318 | -0.7046 | -0.1102 | -0.4983 | -0.7845 | False |
| [BF_PROSPECT_PTV_20M](factors/BF_PROSPECT_PTV_20M/FACTOR_REPORT.md) | research_replication | -0.0504 | -1.4483 | -0.2065 | -1.2576 | -0.9546 | True |
| [BF_PROSPECT_PTV_40D](factors/BF_PROSPECT_PTV_40D/FACTOR_REPORT.md) | research_replication | -0.0305 | -0.6287 | -0.1252 | -0.4953 | -0.8263 | True |
| [BF_PROSPECT_PTV_40M](factors/BF_PROSPECT_PTV_40M/FACTOR_REPORT.md) | research_replication | -0.0532 | -1.8460 | -0.1980 | -1.4670 | -0.9462 | True |
| [BF_PROSPECT_PTV_60D](factors/BF_PROSPECT_PTV_60D/FACTOR_REPORT.md) | research_replication | -0.0206 | -0.4184 | -0.1027 | -0.3468 | -0.7713 | True |
| [BF_PROSPECT_PTV_60M](factors/BF_PROSPECT_PTV_60M/FACTOR_REPORT.md) | research_replication | -0.0429 | -1.6206 | -0.1687 | -1.2962 | -0.9297 | False |

## §3 业务嗅探

- 共 13 个 HARD (实质 bug 信号) / 1 个 SOFT (high-IC 因子常态)

### 硬异常 (HARD) — 必须修代码或证伪

- **BF_ANCHOR_CAF_BP**: ['累计IC年化斜率=0.515 — 超过阈值 0.5, 疑似前视虚高', 'ic_cumulative_slope=0.5147 超过软阈值 0.5 (超出 3%)']
- **BF_ANCHOR_CAF_EP**: ['累计IC年化斜率=0.522 — 超过阈值 0.5, 疑似前视虚高', 'ic_cumulative_slope=0.5216 超过软阈值 0.5 (超出 4%)']
- **BF_ANCHOR_LONG_1Y**: []
- **BF_ANCHOR_LONG_2Y**: []
- **BF_ANCHOR_LONG_3Y**: []
- **BF_ANCHOR_SHORT_QOQ**: ['累计IC年化斜率=0.681 — 超过阈值 0.5, 疑似前视虚高', 'ic_cumulative_slope=0.6814 超过软阈值 0.5 (超出 36%)']
- **BF_ANCHOR_SHORT_TSRANK**: ['累计IC年化斜率=0.645 — 超过阈值 0.5, 疑似前视虚高', 'ic_cumulative_slope=0.6451 超过软阈值 0.5 (超出 29%)']
- **BF_HERDING_SLSV_TOP10**: []
- **BF_HERDING_SLSV_TOP50**: []
- **BF_PROSPECT_PTV_20M**: ['累计IC年化斜率=-0.605 — 超过阈值 0.5, 疑似前视虚高', 'ic_cumulative_slope=0.6049 超过软阈值 0.5 (超出 21%)']
- **BF_PROSPECT_PTV_40D**: []
- **BF_PROSPECT_PTV_40M**: ['累计IC年化斜率=-0.638 — 超过阈值 0.5, 疑似前视虚高', 'ic_cumulative_slope=0.6381 超过软阈值 0.5 (超出 28%)']
- **BF_PROSPECT_PTV_60D**: []

### 软提示 (SOFT) — 排查无实质 bug 后可 audit_status=suspect_overridden 覆盖

- **BF_PROSPECT_PTV_60M**: ['累计IC年化斜率=-0.515 — 超过阈值 0.5, 疑似前视虚高', 'ic_cumulative_slope=0.5154 超过软阈值 0.5 (超出 3%)']


## §4 策略复现结果

- 无 strategy.py，Phase B 合法跳过。

## §5 下一步

- 含硬异常 (HARD): 必须先修代码或证伪后再进入 align/standard。
