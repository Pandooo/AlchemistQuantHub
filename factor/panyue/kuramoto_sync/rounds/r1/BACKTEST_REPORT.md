# BACKTEST_REPORT

## §1 概览

- Phase A 因子数: 2
- 主 horizon: 21d
- Phase B: skipped

## §2 因子核心结果

| factor_code | origin | IC | ICIR | LS 年化 | Sharpe | MaxDD | suspect |
|---|---|---:|---:|---:|---:|---:|---|
| [KURAMOTO_SYNC_COS](factors/KURAMOTO_SYNC_COS/FACTOR_REPORT.md) | self_built | +0.0709 | +2.2636 | +0.2159 | +1.4239 | -0.2026 | False |
| [KURAMOTO_SYNC_ENERGY](factors/KURAMOTO_SYNC_ENERGY/FACTOR_REPORT.md) | self_built | -0.0738 | -2.3933 | -0.2038 | -1.5025 | -0.9668 | True |

## §3 业务嗅探

- 共 1 个 HARD (实质 bug 信号) / 1 个 SOFT (high-IC 因子常态)

### 硬异常 (HARD) — 必须修代码或证伪

- **KURAMOTO_SYNC_ENERGY**: ['累计IC年化斜率=-0.885 — 超过阈值 0.5, 疑似前视虚高', 'ic_cumulative_slope=0.8852 超过软阈值 0.5 (超出 77%)']

### 软提示 (SOFT) — 排查无实质 bug 后可 audit_status=suspect_overridden 覆盖

- **KURAMOTO_SYNC_COS**: ['累计IC年化斜率=0.851 — 超过阈值 0.5, 疑似前视虚高', 'ic_cumulative_slope=0.8509 超过软阈值 0.5 (超出 70%)']


## §4 策略复现结果

- 无 strategy.py，Phase B 合法跳过。

## §5 下一步

- 含硬异常 (HARD): 必须先修代码或证伪后再进入 align/standard。
