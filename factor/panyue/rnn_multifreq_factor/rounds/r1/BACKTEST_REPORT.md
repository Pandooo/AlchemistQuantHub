# BACKTEST_REPORT

## §1 概览

- Phase A 因子数: 5
- 主 horizon: 10d
- Phase B: skipped

## §2 因子核心结果

| factor_code | origin | IC | ICIR | LS 年化 | Sharpe | MaxDD | suspect |
|---|---|---:|---:|---:|---:|---:|---|
| [RNN_DAY_MULTI](factors/RNN_DAY_MULTI/FACTOR_REPORT.md) | research_replication | +0.1254 | +6.5027 | +2.1761 | +5.6855 | -0.0572 | True |
| [RNN_DAY_UNI](factors/RNN_DAY_UNI/FACTOR_REPORT.md) | research_replication | +0.1254 | +6.2837 | +2.3425 | +5.6813 | -0.0770 | True |
| [RNN_MS_MULTI](factors/RNN_MS_MULTI/FACTOR_REPORT.md) | research_replication | +0.1290 | +7.2237 | +1.6338 | +5.3687 | -0.0605 | True |
| [RNN_MS_UNI](factors/RNN_MS_UNI/FACTOR_REPORT.md) | research_replication | +0.1246 | +6.7618 | +1.5607 | +5.0118 | -0.0614 | True |
| [RNN_MULTIFREQ_AVG](factors/RNN_MULTIFREQ_AVG/FACTOR_REPORT.md) | research_replication | +0.1386 | +7.1728 | +2.7065 | +5.8538 | -0.0646 | True |

## §3 业务嗅探

- 共 5 个 HARD (实质 bug 信号) / 0 个 SOFT (high-IC 因子常态)

### 硬异常 (HARD) — 必须修代码或证伪

- **RNN_DAY_MULTI**: ['ls_annual=2.1761 超过硬阈值 0.8 (超出 172%)', 'ls_calmar=38.0309 超过硬阈值 8.0 (超出 375%)']
- **RNN_DAY_UNI**: ['ls_annual=2.3425 超过硬阈值 0.8 (超出 193%)', 'ls_calmar=30.4256 超过硬阈值 8.0 (超出 280%)']
- **RNN_MS_MULTI**: ['rank_icir=7.2237 超过硬阈值 7.0 (超出 3%)', 'ls_annual=1.6338 超过硬阈值 0.8 (超出 104%)', 'ls_calmar=26.5406 超过硬阈值 8.0 (超出 232%)']
- **RNN_MS_UNI**: ['ls_annual=1.5607 超过硬阈值 0.8 (超出 95%)', 'ls_calmar=25.6495 超过硬阈值 8.0 (超出 221%)']
- **RNN_MULTIFREQ_AVG**: ['rank_icir=7.1728 超过硬阈值 7.0 (超出 2%)', 'ls_annual=2.7065 超过硬阈值 0.8 (超出 238%)', 'ls_calmar=41.9279 超过硬阈值 8.0 (超出 424%)']


## §4 策略复现结果

- 无 strategy.py，Phase B 合法跳过。

## §5 下一步

- 含硬异常 (HARD): 必须先修代码或证伪后再进入 align/standard。
