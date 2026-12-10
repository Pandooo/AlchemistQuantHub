# Backtest Report — round r5

- 生成时间: 2026-06-12T10:18:21
- SPEC: `SPEC.md`
- 总体: **✅ PASS**

## §1 策略列表 (横向汇总)

| strategy_code | status | benchmark | annual_return | benchmark_ann | excess_ann | sharpe | max_drawdown | calmar | turnover | trades | suspect |
|---|---|---|---|---|---|---|---|---|---|---|---|
| PERSISTENT_BUYBACK_CANCEL_V1 | PASS | 000985.XSHG | 0.1423 | 0.0484 | 0.0896 | 0.6679 | -0.3014 | 0.4721 | 16.3748 | 508 | — |
| PBC_W12N1_ALLA_V1 | PASS | 000985.XSHG | 0.1203 | 0.0484 | 0.0686 | 0.5855 | -0.2547 | 0.4721 | 20.3001 | 1597 | — |
| PBC_W12N1_CSI300_V1 | PASS | 000300.XSHG | 0.2491 | 0.0208 | 0.2237 | 1.0017 | -0.2885 | 0.8633 | 19.3560 | 180 | — |
| PBC_W12N1_CSI800_V1 | PASS | 000906.XSHG | 0.2128 | 0.0319 | 0.1753 | 0.8853 | -0.2039 | 1.0433 | 21.6514 | 493 | — |
| PBC_W24N2_CSI300_V1 | PASS | 000300.XSHG | 0.0701 | 0.0208 | 0.0484 | 0.6229 | -0.1428 | 0.4910 | 17.1144 | 49 | — |
| PBC_W24N2_CSI800_V1 | PASS | 000906.XSHG | 0.1303 | 0.0319 | 0.0954 | 0.6711 | -0.2078 | 0.6270 | 16.3385 | 162 | — |
| PBC_W36Y3_ALLA_V1 | PASS | 000985.XSHG | 0.0178 | 0.0484 | -0.0292 | 0.0946 | -0.2945 | 0.0604 | 20.9953 | 64 | — |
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