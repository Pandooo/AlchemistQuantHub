# Backtest Report — round r2

- 生成时间: 2026-06-10T16:56:05
- SPEC: `SPEC.md`
- 总体: **✅ PASS**

## §1 策略列表 (横向汇总)

| strategy_code | status | benchmark | annual_return | benchmark_ann | excess_ann | sharpe | max_drawdown | calmar | turnover | trades | suspect |
|---|---|---|---|---|---|---|---|---|---|---|---|
| PERSISTENT_BUYBACK_CANCEL_V1 | PASS | 000985.XSHG | 0.1250 | 0.0484 | 0.0731 | 0.5110 | -0.3214 | 0.3890 | 16.3519 | 470 | — |
| PBC_W12N1_ALLA_V1 | PASS | 000985.XSHG | 0.0924 | 0.0484 | 0.0420 | 0.4577 | -0.2590 | 0.3567 | 19.8942 | 1544 | — |
| PBC_W12N1_CSI300_V1 | PASS | 000300.XSHG | 0.2357 | 0.0208 | 0.2105 | 0.9396 | -0.2885 | 0.8168 | 19.8213 | 161 | — |
| PBC_W12N1_CSI800_V1 | PASS | 000906.XSHG | 0.2064 | 0.0319 | 0.1691 | 0.8284 | -0.2241 | 0.9211 | 23.3311 | 444 | — |
| PBC_W24N2_CSI300_V1 | PASS | 000300.XSHG | 0.0248 | 0.0208 | 0.0039 | 0.2158 | -0.1813 | 0.1368 | 13.6851 | 37 | — |
| PBC_W24N2_CSI800_V1 | PASS | 000906.XSHG | 0.0887 | 0.0319 | 0.0551 | 0.4434 | -0.2408 | 0.3684 | 16.1360 | 131 | — |
| PBC_W36Y3_ALLA_V1 | PASS | 000985.XSHG | 0.0345 | 0.0484 | -0.0132 | 0.1888 | -0.2949 | 0.1171 | 19.5761 | 61 | — |
| PBC_W36Y3_CSI300_V1 | PASS | 000300.XSHG | 0.0097 | 0.0208 | -0.0108 | 0.3033 | -0.0354 | 0.2749 | 30.5480 | 1 | — |
| PBC_W36Y3_CSI800_V1 | PASS | 000906.XSHG | 0.0031 | 0.0319 | -0.0278 | 0.0203 | -0.2710 | 0.0115 | 9.5507 | 26 | — |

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