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
| [BF_ANCHOR_LONG_1Y](factors/BF_ANCHOR_LONG_1Y/FACTOR_REPORT.md) | research_replication | +0.0198 | +0.8682 | +0.0765 | +0.7101 | -0.1624 | True |
| [BF_ANCHOR_LONG_2Y](factors/BF_ANCHOR_LONG_2Y/FACTOR_REPORT.md) | research_replication | +0.0072 | +0.3348 | -0.0114 | -0.0565 | -0.3224 | True |
| [BF_ANCHOR_LONG_3Y](factors/BF_ANCHOR_LONG_3Y/FACTOR_REPORT.md) | research_replication | +0.0028 | +0.1232 | -0.0043 | +0.0163 | -0.3231 | True |
| [BF_ANCHOR_SHORT_QOQ](factors/BF_ANCHOR_SHORT_QOQ/FACTOR_REPORT.md) | research_replication | +0.0568 | +2.1889 | +0.2450 | +1.8322 | -0.1276 | True |
| [BF_ANCHOR_SHORT_TSRANK](factors/BF_ANCHOR_SHORT_TSRANK/FACTOR_REPORT.md) | research_replication | +0.0553 | +2.4860 | -0.0796 | -0.1399 | -0.8270 | True |
| [BF_HERDING_SLSV_ALL](factors/BF_HERDING_SLSV_ALL/FACTOR_REPORT.md) | research_replication | -0.0087 | -0.3114 | -0.0995 | -0.5913 | -0.7999 | False |
| [BF_HERDING_SLSV_TOP10](factors/BF_HERDING_SLSV_TOP10/FACTOR_REPORT.md) | research_replication | -0.0070 | -0.2695 | -0.1490 | -0.4128 | -0.9074 | True |
| [BF_HERDING_SLSV_TOP100](factors/BF_HERDING_SLSV_TOP100/FACTOR_REPORT.md) | research_replication | -0.0069 | -0.2417 | -0.1283 | -0.7810 | -0.8281 | False |
| [BF_HERDING_SLSV_TOP20](factors/BF_HERDING_SLSV_TOP20/FACTOR_REPORT.md) | research_replication | -0.0070 | -0.2533 | -0.1840 | -0.6043 | -0.9470 | False |
| [BF_HERDING_SLSV_TOP50](factors/BF_HERDING_SLSV_TOP50/FACTOR_REPORT.md) | research_replication | -0.0073 | -0.2502 | -0.1870 | -1.0009 | -0.9314 | True |
| [BF_PROSPECT_PTV_20D](factors/BF_PROSPECT_PTV_20D/FACTOR_REPORT.md) | research_replication | -0.0332 | -0.7744 | -0.1312 | -0.5982 | -0.8496 | False |
| [BF_PROSPECT_PTV_20M](factors/BF_PROSPECT_PTV_20M/FACTOR_REPORT.md) | research_replication | -0.0504 | -1.4638 | -0.2185 | -1.3834 | -0.9620 | False |
| [BF_PROSPECT_PTV_40D](factors/BF_PROSPECT_PTV_40D/FACTOR_REPORT.md) | research_replication | -0.0321 | -0.6875 | -0.1349 | -0.5823 | -0.8580 | True |
| [BF_PROSPECT_PTV_40M](factors/BF_PROSPECT_PTV_40M/FACTOR_REPORT.md) | research_replication | -0.0526 | -1.8564 | -0.2041 | -1.6004 | -0.9512 | False |
| [BF_PROSPECT_PTV_60D](factors/BF_PROSPECT_PTV_60D/FACTOR_REPORT.md) | research_replication | -0.0220 | -0.4643 | -0.0916 | -0.3434 | -0.7738 | False |
| [BF_PROSPECT_PTV_60M](factors/BF_PROSPECT_PTV_60M/FACTOR_REPORT.md) | research_replication | -0.0413 | -1.5867 | -0.1560 | -1.2211 | -0.9142 | False |

## §3 业务嗅探

- 共 10 个 HARD (实质 bug 信号) / 2 个 SOFT (high-IC 因子常态)

### 硬异常 (HARD) — 必须修代码或证伪

- **BF_ANCHOR_CAF_BP**: ['累计IC年化斜率=0.515 — 超过阈值 0.5, 疑似前视虚高', 'ic_cumulative_slope=0.5147 超过软阈值 0.5 (超出 3%)']
- **BF_ANCHOR_CAF_EP**: ['累计IC年化斜率=0.522 — 超过阈值 0.5, 疑似前视虚高', 'ic_cumulative_slope=0.5216 超过软阈值 0.5 (超出 4%)']
- **BF_ANCHOR_LONG_1Y**: []
- **BF_ANCHOR_LONG_2Y**: []
- **BF_ANCHOR_LONG_3Y**: []
- **BF_ANCHOR_SHORT_QOQ**: ['累计IC年化斜率=0.681 — 超过阈值 0.5, 疑似前视虚高', 'ic_cumulative_slope=0.6814 超过软阈值 0.5 (超出 36%)']
- **BF_ANCHOR_SHORT_TSRANK**: ['累计IC年化斜率=0.664 — 超过阈值 0.5, 疑似前视虚高', 'ic_cumulative_slope=0.6638 超过软阈值 0.5 (超出 33%)']
- **BF_HERDING_SLSV_TOP10**: []
- **BF_HERDING_SLSV_TOP50**: []
- **BF_PROSPECT_PTV_40D**: []

### 软提示 (SOFT) — 排查无实质 bug 后可 audit_status=suspect_overridden 覆盖

- **BF_PROSPECT_PTV_20M**: ['累计IC年化斜率=-0.605 — 超过阈值 0.5, 疑似前视虚高', 'ic_cumulative_slope=0.6049 超过软阈值 0.5 (超出 21%)']
- **BF_PROSPECT_PTV_40M**: ['累计IC年化斜率=-0.631 — 超过阈值 0.5, 疑似前视虚高', 'ic_cumulative_slope=0.6314 超过软阈值 0.5 (超出 26%)']


## §4 策略复现结果

- 无 strategy.py，Phase B 合法跳过。

## §5 下一步

- 含硬异常 (HARD): 必须先修代码或证伪后再进入 align/standard。
