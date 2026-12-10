# US_ABCM_RGRU_COMBINED — monthly NON_PIT_ORACLE_10D_LAST_LEGAL BACKTEST

- 状态: PASS
- 变体: `NON_PIT_ORACLE_10D_LAST_LEGAL` (`non_pit=true`)
- Oracle: FMP 静态 `delistedDate` + 完整 OHLCV 合法 bar；有 D 取 latest legal <= D-10，缺 D 且 global L 未右删失时取 L。
- formal SHA-256: `3c7c2ed5cbd5ace56954a41cfde113f1fb4c95c9072a938e8b529131027bf4d3`
- 调仓: `month_end` / horizon `20`
- Benchmark: `PHLX Semiconductor/SOX proxy (SOXX ETF)` (`SOXX`, role=`etf_proxy`)
- 成交: T 日信号，下一 US session 收盘；单边费率 0.0015；order_shares 整股交易。
- 生命周期: 这是显式前视 oracle，不是 PIT/可实盘结果；pending sell 逐日重试。
- 数据: FMP US OHLCV + 静态 delistedDate matrix；last-legal 也是未来事实；未修改 quant_core。

## Summary

```json
[
  {
    "index": 0,
    "long_cumulative_return": 0.921635,
    "long_relative_return": -0.7079065706830387,
    "long_annualized_return": 0.10591501223558941,
    "long_relative_annualized_return": -0.17277870337355594,
    "max_drawdown": -0.5208014419635676,
    "relative_max_drawdown": -0.7703812112701511,
    "sharpe": 0.4964936997097006,
    "calmar": 0.20336927608391422,
    "long_short_cumulative_return": 0.49471516367637824,
    "ic": 0.10855650993064982,
    "icir": 2.435804396935594,
    "coverage": 1.0,
    "n_periods": 1636,
    "rebalance_period": 20
  }
]
```
