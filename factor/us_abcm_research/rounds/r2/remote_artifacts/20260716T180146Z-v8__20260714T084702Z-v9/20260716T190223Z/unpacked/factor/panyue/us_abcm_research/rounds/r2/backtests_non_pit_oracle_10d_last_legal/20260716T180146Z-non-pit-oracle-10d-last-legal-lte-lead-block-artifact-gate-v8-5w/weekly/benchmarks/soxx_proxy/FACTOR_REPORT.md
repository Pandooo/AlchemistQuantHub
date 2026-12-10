# US_ABCM_RGRU_COMBINED — weekly NON_PIT_ORACLE_10D_LAST_LEGAL BACKTEST

- 状态: PASS
- 变体: `NON_PIT_ORACLE_10D_LAST_LEGAL` (`non_pit=true`)
- Oracle: FMP 静态 `delistedDate` + 完整 OHLCV 合法 bar；有 D 取 latest legal <= D-10，缺 D 且 global L 未右删失时取 L。
- formal SHA-256: `3c7c2ed5cbd5ace56954a41cfde113f1fb4c95c9072a938e8b529131027bf4d3`
- 调仓: `week_end` / horizon `5`
- Benchmark: `PHLX Semiconductor/SOX proxy (SOXX ETF)` (`SOXX`, role=`etf_proxy`)
- 成交: T 日信号，下一 US session 收盘；单边费率 0.0015；order_shares 整股交易。
- 生命周期: 这是显式前视 oracle，不是 PIT/可实盘结果；pending sell 逐日重试。
- 数据: FMP US OHLCV + 静态 delistedDate matrix；last-legal 也是未来事实；未修改 quant_core。

## Summary

```json
[
  {
    "index": 0,
    "long_cumulative_return": 6.962152,
    "long_relative_return": 0.21026744539046294,
    "long_annualized_return": 0.37681129496657007,
    "long_relative_annualized_return": 0.029850948790229204,
    "max_drawdown": -0.5733608370690704,
    "relative_max_drawdown": -0.6978779354757692,
    "sharpe": 0.9628791898616085,
    "calmar": 0.6571974760131327,
    "long_short_cumulative_return": -109.54453908927916,
    "ic": 0.07760705095806243,
    "icir": 3.683549386027225,
    "coverage": 1.0,
    "n_periods": 1636,
    "rebalance_period": 5
  }
]
```
