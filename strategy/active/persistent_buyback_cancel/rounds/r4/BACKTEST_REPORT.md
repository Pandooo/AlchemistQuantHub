# Backtest Report — round r4

- 生成时间: 2026-06-12T09:52:12
- SPEC: `SPEC.md`
- 总体: **✅ PASS**

## §1 策略列表 (横向汇总)

| strategy_code | status | benchmark | annual_return | benchmark_ann | excess_ann | sharpe | max_drawdown | calmar | turnover | trades | suspect |
|---|---|---|---|---|---|---|---|---|---|---|---|
| PERSISTENT_BUYBACK_CANCEL_V1 | PASS | 000985.XSHG | 0.1061 | 0.0484 | 0.0550 | 0.4807 | -0.3078 | 0.3446 | 16.8531 | 409 | — |
| PBC_W12N1_ALLA_V1 | PASS | 000985.XSHG | 0.1037 | 0.0484 | 0.0528 | 0.4996 | -0.2810 | 0.3691 | 20.9413 | 1482 | — |
| PBC_W12N1_CSI300_V1 | PASS | 000300.XSHG | 0.1127 | 0.0208 | 0.0901 | 0.4669 | -0.3677 | 0.3065 | 18.5607 | 126 | — |
| PBC_W12N1_CSI800_V1 | PASS | 000906.XSHG | 0.1739 | 0.0319 | 0.1376 | 0.7099 | -0.2582 | 0.6735 | 23.1194 | 422 | — |
| PBC_W24N2_CSI300_V1 | PASS | 000300.XSHG | 0.0222 | 0.0208 | 0.0014 | 0.2058 | -0.2451 | 0.0906 | 23.9409 | 23 | — |
| PBC_W24N2_CSI800_V1 | PASS | 000906.XSHG | 0.1200 | 0.0319 | 0.0854 | 0.5751 | -0.2302 | 0.5212 | 17.5510 | 117 | — |
| PBC_W36Y3_ALLA_V1 | PASS | 000985.XSHG | -0.0186 | 0.0484 | -0.0639 | -0.1093 | -0.3472 | -0.0537 | 20.3599 | 46 | — |
| PBC_W36Y3_CSI300_V1 | PASS | 000300.XSHG | 0.0000 | 0.0208 | -0.0203 | 0.0000 | 0.0000 | 0.0000 | — | 0 | — |
| PBC_W36Y3_CSI800_V1 | PASS | 000906.XSHG | -0.0017 | 0.0319 | -0.0325 | -0.0114 | -0.2589 | -0.0067 | 9.0485 | 24 | — |

## §2 各策略详细结果

### ✅ PERSISTENT_BUYBACK_CANCEL_V1

详见 [strategies/PERSISTENT_BUYBACK_CANCEL_V1/BACKTEST_REPORT.md](strategies/PERSISTENT_BUYBACK_CANCEL_V1/BACKTEST_REPORT.md)

### ✅ PBC_W12N1_ALLA_V1

详见 [strategies/PBC_W12N1_ALLA_V1/BACKTEST_REPORT.md](strategies/PBC_W12N1_ALLA_V1/BACKTEST_REPORT.md)

### ✅ PBC_W12N1_CSI300_V1

详见 [strategies/PBC_W12N1_CSI300_V1/BACKTEST_REPORT.md](strategies/PBC_W12N1_CSI300_V1/BACKTEST_REPORT.md)

### ✅ PBC_W12N1_CSI800_V1

详见 [strategies/PBC_W12N1_CSI800_V1/BACKTEST_REPORT.md](strategies/PBC_W12N1_CSI800_V1/BACKTEST_REPORT.md)

### ✅ PBC_W24N2_CSI300_V1

详见 [strategies/PBC_W24N2_CSI300_V1/BACKTEST_REPORT.md](strategies/PBC_W24N2_CSI300_V1/BACKTEST_REPORT.md)

### ✅ PBC_W24N2_CSI800_V1

详见 [strategies/PBC_W24N2_CSI800_V1/BACKTEST_REPORT.md](strategies/PBC_W24N2_CSI800_V1/BACKTEST_REPORT.md)

### ✅ PBC_W36Y3_ALLA_V1

详见 [strategies/PBC_W36Y3_ALLA_V1/BACKTEST_REPORT.md](strategies/PBC_W36Y3_ALLA_V1/BACKTEST_REPORT.md)

### ✅ PBC_W36Y3_CSI300_V1

详见 [strategies/PBC_W36Y3_CSI300_V1/BACKTEST_REPORT.md](strategies/PBC_W36Y3_CSI300_V1/BACKTEST_REPORT.md)

### ✅ PBC_W36Y3_CSI800_V1

详见 [strategies/PBC_W36Y3_CSI800_V1/BACKTEST_REPORT.md](strategies/PBC_W36Y3_CSI800_V1/BACKTEST_REPORT.md)

## §3 下一步

- ✅ 无 SUSPECT — 可询问用户进入 `/auto-strategy-replicate:align` (有研报) 或 `/auto-strategy-replicate:standard`