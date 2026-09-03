# BACKTEST_REPORT

## §1 概览

- Phase A 因子数: 4
- 主 horizon: 10d
- Phase B: skipped

## §2 因子核心结果

| factor_code | origin | IC | ICIR | LS 年化 | Sharpe | MaxDD | suspect |
|---|---|---:|---:|---:|---:|---:|---|
| [ABCM_ALPHA_D1](factors/ABCM_ALPHA_D1/FACTOR_REPORT.md) | research_replication | +0.0395 | +1.2826 | +0.1238 | +0.6837 | -0.3230 | True |
| [ABCM_ALPHA_D2](factors/ABCM_ALPHA_D2/FACTOR_REPORT.md) | research_replication | +0.0327 | +0.9589 | +0.0423 | +0.2898 | -0.4016 | True |
| [ABCM_ALPHA_COMBINED](factors/ABCM_ALPHA_COMBINED/FACTOR_REPORT.md) | research_replication | +0.0321 | +0.9006 | +0.1168 | +0.5502 | -0.1800 | True |
| [ABCM_RISK](factors/ABCM_RISK/FACTOR_REPORT.md) | research_replication | +0.0101 | +0.4138 | +0.1364 | +0.7308 | -0.0984 | True |

## §3 业务嗅探

- 共 4 个 HARD (实质 bug 信号) / 0 个 SOFT (high-IC 因子常态)

### 硬异常 (HARD) — 必须修代码或证伪

- **ABCM_ALPHA_D1**: []
- **ABCM_ALPHA_D2**: []
- **ABCM_ALPHA_COMBINED**: []
- **ABCM_RISK**: []


## §4 策略复现结果

- 无 strategy.py，Phase B 合法跳过。

## §5 下一步

- 含硬异常 (HARD): 必须先修代码或证伪后再进入 align/standard。
