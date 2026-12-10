# Backtest Report — round r3

- 生成时间: 2026-06-10T18:43:32
- SPEC: `SPEC.md`
- 总体: **✅ PASS**

## §1 策略列表 (横向汇总)

| strategy_code | status | benchmark | annual_return | benchmark_ann | excess_ann | sharpe | max_drawdown | calmar | turnover | trades | suspect |
|---|---|---|---|---|---|---|---|---|---|---|---|
| PERSISTENT_BUYBACK_CANCEL_V1 | PASS | 000985.XSHG | 0.1554 | 0.0484 | 0.1021 | 0.6406 | -0.3023 | 0.5139 | 16.2124 | 471 | — |
| PBC_W12N1_ALLA_V1 | PASS | 000985.XSHG | 0.1262 | 0.0484 | 0.0743 | 0.6271 | -0.2552 | 0.4947 | 19.7213 | 1545 | — |
| PBC_W12N1_CSI300_V1 | PASS | 000300.XSHG | 0.2657 | 0.0208 | 0.2400 | 1.0587 | -0.2885 | 0.9209 | 19.9647 | 161 | — |
| PBC_W12N1_CSI800_V1 | PASS | 000906.XSHG | 0.2420 | 0.0319 | 0.2037 | 0.9758 | -0.2076 | 1.1660 | 23.2957 | 445 | — |
| PBC_W24N2_CSI300_V1 | PASS | 000300.XSHG | 0.0466 | 0.0208 | 0.0253 | 0.4154 | -0.1736 | 0.2681 | 13.6870 | 37 | — |
| PBC_W24N2_CSI800_V1 | PASS | 000906.XSHG | 0.1044 | 0.0319 | 0.0703 | 0.5208 | -0.2302 | 0.4534 | 16.1282 | 131 | — |
| PBC_W36Y3_ALLA_V1 | PASS | 000985.XSHG | 0.0413 | 0.0484 | -0.0068 | 0.2260 | -0.2911 | 0.1418 | 19.6179 | 61 | — |
| PBC_W36Y3_CSI300_V1 | PASS | 000300.XSHG | 0.0097 | 0.0208 | -0.0108 | 0.3033 | -0.0354 | 0.2749 | 30.5480 | 1 | — |
| PBC_W36Y3_CSI800_V1 | PASS | 000906.XSHG | 0.0083 | 0.0319 | -0.0228 | 0.0541 | -0.2589 | 0.0321 | 9.6682 | 26 | — |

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