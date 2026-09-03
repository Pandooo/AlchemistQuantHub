# BACKTEST_REPORT

## §1 概览

- Phase A 因子数: 5
- 主 horizon: 10d
- Phase B: skipped

## §2 因子核心结果

| factor_code | origin | IC | ICIR | LS 年化 | Sharpe | MaxDD | suspect |
|---|---|---:|---:|---:|---:|---:|---|
| [RNN_DAY_MULTI](factors/RNN_DAY_MULTI/FACTOR_REPORT.md) | research_replication | +0.0849 | +4.0854 | +1.2542 | +4.0811 | -0.1133 | True |
| [RNN_DAY_UNI](factors/RNN_DAY_UNI/FACTOR_REPORT.md) | research_replication | +0.0858 | +4.0973 | +1.3830 | +4.1831 | -0.1596 | True |
| [RNN_MS_MULTI](factors/RNN_MS_MULTI/FACTOR_REPORT.md) | research_replication | +0.1182 | +6.2742 | +1.5266 | +4.4319 | -0.1562 | True |
| [RNN_MS_UNI](factors/RNN_MS_UNI/FACTOR_REPORT.md) | research_replication | +0.1161 | +6.2801 | +1.7191 | +3.9237 | -0.2002 | True |
| [RNN_MULTIFREQ_AVG](factors/RNN_MULTIFREQ_AVG/FACTOR_REPORT.md) | research_replication | +0.1219 | +6.3760 | +2.1676 | +5.2224 | -0.0914 | True |

## §3 业务嗅探

- 共 5 个 HARD (实质 bug 信号) / 0 个 SOFT (high-IC 因子常态)

### 硬异常 (HARD) — 必须修代码或证伪

- **RNN_DAY_MULTI**: ['ls_annual=1.2542 超过硬阈值 0.8 (超出 57%)', 'ls_calmar=11.0678 超过硬阈值 8.0 (超出 38%)']
- **RNN_DAY_UNI**: ['ls_annual=1.3830 超过硬阈值 0.8 (超出 73%)', 'ls_calmar=8.6642 超过硬阈值 8.0 (超出 8%)']
- **RNN_MS_MULTI**: ['ls_annual=1.5266 超过硬阈值 0.8 (超出 91%)', 'ls_calmar=9.7258 超过硬阈值 8.0 (超出 22%)']
- **RNN_MS_UNI**: ['ls_annual=1.7191 超过硬阈值 0.8 (超出 115%)', 'ls_calmar=9.1967 超过硬阈值 8.0 (超出 15%)']
- **RNN_MULTIFREQ_AVG**: ['ls_annual=2.1676 超过硬阈值 0.8 (超出 171%)', 'ls_calmar=23.7178 超过硬阈值 8.0 (超出 196%)']


## §4 策略复现结果

- 无 strategy.py，Phase B 合法跳过。

## §5 下一步

- 含硬异常 (HARD): 必须先修代码或证伪后再进入 align/standard。
