# BACKTEST_REPORT

## §1 概览

- Phase A 因子数: 1
- 主 horizon: 10d
- Phase B: skipped

## §2 因子核心结果

| factor_code | origin | IC | ICIR | LS 年化 | Sharpe | MaxDD | suspect |
|---|---|---:|---:|---:|---:|---:|---|
| [ABCM_ALPHA_D1](factors/ABCM_ALPHA_D1/FACTOR_REPORT.md) | research_replication | +0.0932 | +2.8042 | +1.6268 | +3.9112 | -0.1844 | True |

## §3 业务嗅探

- 共 1 个 HARD (实质 bug 信号) / 0 个 SOFT (high-IC 因子常态)

### 硬异常 (HARD) — 必须修代码或证伪

- **ABCM_ALPHA_D1**: ['ls_annual=1.6268 超过硬阈值 0.8 (超出 103%)', 'ls_calmar=8.8212 超过硬阈值 8.0 (超出 10%)']


## §4 策略复现结果

- 无 strategy.py，Phase B 合法跳过。

## §5 下一步

- 含硬异常 (HARD): 必须先修代码或证伪后再进入 align/standard。
