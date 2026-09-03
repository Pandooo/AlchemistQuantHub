# Backtest Report — round r8

- 生成时间: 2026-06-16T20:11:15
- SPEC: `SPEC.md`
- 总体: **✅ PASS**

## §1 策略列表 (横向汇总)

| strategy_code | status | benchmark | annual_return | benchmark_ann | excess_ann | sharpe | max_drawdown | calmar | turnover | trades | suspect |
|---|---|---|---|---|---|---|---|---|---|---|---|
| R8_ROBUST_SW_K15 | PASS | 000300.SH | 0.1861 | 0.0239 | 0.1585 | 0.8129 | -0.4114 | 0.4524 | 100.8155 | 6952 | — |
| R8_SCOMP_SW_K10_EWM2 | PASS | 000300.SH | 0.1382 | 0.0239 | 0.1117 | 0.6160 | -0.3797 | 0.3641 | 99.0434 | 6783 | — |
| R8_SCOMP_SW_K20 | PASS | 000300.SH | 0.1438 | 0.0239 | 0.1171 | 0.6350 | -0.4114 | 0.3494 | 92.9154 | 6586 | — |
| R8_SCOMP_SW_K20_EWM2 | PASS | 000300.SH | 0.1438 | 0.0239 | 0.1171 | 0.6350 | -0.4114 | 0.3494 | 92.9154 | 6586 | — |
| R8_SCOMP_SW_K5 | PASS | 000300.SH | 0.1401 | 0.0239 | 0.1135 | 0.6075 | -0.3856 | 0.3634 | 97.3365 | 6772 | — |
| R8_SLOPE_SW_K20 | PASS | 000300.SH | -0.0655 | 0.0239 | -0.0873 | -0.2545 | -0.7030 | -0.0932 | 90.7098 | 6679 | — |
| R8_TSTAT_SW_K20 | PASS | 000300.SH | -0.0015 | 0.0239 | -0.0247 | -0.0063 | -0.5535 | -0.0026 | 91.5817 | 6577 | — |
| R8_ZTHRESH_SW | PASS | 000300.SH | 0.2286 | 0.0239 | 0.1999 | 1.0203 | -0.3720 | 0.6145 | 97.3401 | 6839 | — |
| R8_ZTHRESH_TIGHT_SW | PASS | 000300.SH | 0.2303 | 0.0239 | 0.2016 | 1.0046 | -0.3551 | 0.6487 | 101.1073 | 6961 | — |
| R8_ZTHRESH_U_SW | PASS | 000300.SH | 0.1759 | 0.0239 | 0.1485 | 0.7353 | -0.4143 | 0.4246 | 90.7519 | 6078 | — |

## §2 各策略详细结果

### ✅ R8_ROBUST_SW_K15

详见 [strategies/R8_ROBUST_SW_K15/BACKTEST_REPORT.md](strategies/R8_ROBUST_SW_K15/BACKTEST_REPORT.md)

### ✅ R8_SCOMP_SW_K10_EWM2

详见 [strategies/R8_SCOMP_SW_K10_EWM2/BACKTEST_REPORT.md](strategies/R8_SCOMP_SW_K10_EWM2/BACKTEST_REPORT.md)

### ✅ R8_SCOMP_SW_K20

详见 [strategies/R8_SCOMP_SW_K20/BACKTEST_REPORT.md](strategies/R8_SCOMP_SW_K20/BACKTEST_REPORT.md)

### ✅ R8_SCOMP_SW_K20_EWM2

详见 [strategies/R8_SCOMP_SW_K20_EWM2/BACKTEST_REPORT.md](strategies/R8_SCOMP_SW_K20_EWM2/BACKTEST_REPORT.md)

### ✅ R8_SCOMP_SW_K5

详见 [strategies/R8_SCOMP_SW_K5/BACKTEST_REPORT.md](strategies/R8_SCOMP_SW_K5/BACKTEST_REPORT.md)

### ✅ R8_SLOPE_SW_K20

详见 [strategies/R8_SLOPE_SW_K20/BACKTEST_REPORT.md](strategies/R8_SLOPE_SW_K20/BACKTEST_REPORT.md)

### ✅ R8_TSTAT_SW_K20

详见 [strategies/R8_TSTAT_SW_K20/BACKTEST_REPORT.md](strategies/R8_TSTAT_SW_K20/BACKTEST_REPORT.md)

### ✅ R8_ZTHRESH_SW

详见 [strategies/R8_ZTHRESH_SW/BACKTEST_REPORT.md](strategies/R8_ZTHRESH_SW/BACKTEST_REPORT.md)

### ✅ R8_ZTHRESH_TIGHT_SW

详见 [strategies/R8_ZTHRESH_TIGHT_SW/BACKTEST_REPORT.md](strategies/R8_ZTHRESH_TIGHT_SW/BACKTEST_REPORT.md)

### ✅ R8_ZTHRESH_U_SW

详见 [strategies/R8_ZTHRESH_U_SW/BACKTEST_REPORT.md](strategies/R8_ZTHRESH_U_SW/BACKTEST_REPORT.md)

## §3 下一步

- ✅ 无 SUSPECT — 可询问用户进入 `/auto-strategy-replicate:align` (有研报) 或 `/auto-strategy-replicate:standard`