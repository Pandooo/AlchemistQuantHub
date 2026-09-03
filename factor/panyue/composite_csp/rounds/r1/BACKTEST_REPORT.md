# BACKTEST_REPORT

## §1 概览

- Phase A 因子数: 1
- 主 horizon: 20d
- Phase B: skipped

## §2 因子核心结果

| factor_code | origin | IC | ICIR | LS 年化 | Sharpe | MaxDD | suspect |
|---|---|---:|---:|---:|---:|---:|---|
| [COMPOSITE_CSP](factors/COMPOSITE_CSP/FACTOR_REPORT.md) | research_replication | +0.0795 | +3.8942 | +0.4022 | +2.7019 | -0.0700 | False |

## §3 业务嗅探

- 共 0 个 HARD (实质 bug 信号) / 1 个 SOFT (high-IC 因子常态)

### 软提示 (SOFT) — 排查无实质 bug 后可 audit_status=suspect_overridden 覆盖

- **COMPOSITE_CSP**: ['累计IC年化斜率=0.954 — 超过阈值 0.5, 疑似前视虚高', 'rank_icir=3.8942 超过软阈值 2.5 (超出 56%)', 'ls_annual=0.4022 超过软阈值 0.25 (超出 61%)', 'ls_calmar=5.7467 超过软阈值 3.0 (超出 92%)', 'ic_cumulative_slope=0.9537 超过软阈值 0.5 (超出 91%)']


## §4 策略复现结果

- 无 strategy.py，Phase B 合法跳过。

## §5 下一步

- 仅含软提示 (SOFT): 跑 align(full) 验证 IC 容忍 + 单调性 + 0 [CODE] bug 后, audit_status=suspect_overridden 可进 standard。
