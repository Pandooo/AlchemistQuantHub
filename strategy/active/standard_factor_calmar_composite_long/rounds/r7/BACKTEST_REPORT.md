# Backtest Report — round r7

- 生成时间: 2026-06-04T09:47:27
- SPEC: `SPEC.md`
- 总体: **❌ FAIL**

## §1 策略列表 (横向汇总)

| strategy_code | status | benchmark | annual_return | benchmark_ann | excess_ann | sharpe | max_drawdown | calmar | turnover | trades | suspect |
|---|---|---|---|---|---|---|---|---|---|---|---|
| STD_FACTOR_CALMAR_LONG_ALL_V1 | FAIL | — | — | — | — | — | — | — | — | — | — |
| STD_FACTOR_CALMAR_LONG_CSI1000_V1 | FAIL | — | — | — | — | — | — | — | — | — | — |
| STD_FACTOR_CALMAR_LONG_CSI500_V1 | FAIL | — | — | — | — | — | — | — | — | — | — |
| STD_FACTOR_CALMAR_LONG_HS300_V1 | FAIL | — | — | — | — | — | — | — | — | — | — |

## §2 各策略详细结果

### ❌ STD_FACTOR_CALMAR_LONG_ALL_V1

详见 [strategies/STD_FACTOR_CALMAR_LONG_ALL_V1/BACKTEST_REPORT.md](strategies/STD_FACTOR_CALMAR_LONG_ALL_V1/BACKTEST_REPORT.md) — error: `ValueError: STD_FACTOR_CALMAR_LONG_ALL_V1 缺少策略净值，无法对齐基准`

### ❌ STD_FACTOR_CALMAR_LONG_CSI1000_V1

详见 [strategies/STD_FACTOR_CALMAR_LONG_CSI1000_V1/BACKTEST_REPORT.md](strategies/STD_FACTOR_CALMAR_LONG_CSI1000_V1/BACKTEST_REPORT.md) — error: `ValueError: STD_FACTOR_CALMAR_LONG_CSI1000_V1 缺少策略净值，无法对齐基准`

### ❌ STD_FACTOR_CALMAR_LONG_CSI500_V1

详见 [strategies/STD_FACTOR_CALMAR_LONG_CSI500_V1/BACKTEST_REPORT.md](strategies/STD_FACTOR_CALMAR_LONG_CSI500_V1/BACKTEST_REPORT.md) — error: `ValueError: STD_FACTOR_CALMAR_LONG_CSI500_V1 缺少策略净值，无法对齐基准`

### ❌ STD_FACTOR_CALMAR_LONG_HS300_V1

详见 [strategies/STD_FACTOR_CALMAR_LONG_HS300_V1/BACKTEST_REPORT.md](strategies/STD_FACTOR_CALMAR_LONG_HS300_V1/BACKTEST_REPORT.md) — error: `ValueError: STD_FACTOR_CALMAR_LONG_HS300_V1 缺少策略净值，无法对齐基准`

## §3 下一步

- ✅ 无 SUSPECT — 可询问用户进入 `/auto-strategy-replicate:align` (有研报) 或 `/auto-strategy-replicate:standard`