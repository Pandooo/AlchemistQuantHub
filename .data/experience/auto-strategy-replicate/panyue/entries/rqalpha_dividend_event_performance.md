---
tags: [failure, performance, rqalpha, framework]
phase: backtest
severity: high
strategy: garp_low_vol_dividend_growth
source: backtest_r7
date: 2026-05-23
---

# rqalpha get_dividend/get_split 事件流 order_book_id 未预索引导致 O(N) 全扫描

> 导航: [[../SUMMARY|← 经验摘要]] · [[rqalpha_dividend_split_nav_bias|分红送转偏差]] · [[rqalpha_commission_multiplier_calc|佣金乘数]]

## 现象

r7 回测开启 DividendConfig(mode="matrix") 后, 预估运行时间 322 分钟 (正常应 < 10 分钟). 单次 `get_dividend()` 调用 123.5ms.

## 根因

`MatrixDataSource.get_dividend()` 每次调用都对事件流 DataFrame 的 `order_book_id` 列做 `.map(to_obid)` 全量转换 (50498 行), 再做 `==` 比较. 50 只持仓 × 3134 交易日 = 156700 次调用 × 123.5ms = 322 分钟.

## 修复

在 `_load_dividend_events()` / `_load_split_events()` 加载时一次性 normalize obid 列:
```python
df = df.copy()
df["order_book_id"] = df["order_book_id"].map(to_obid)
```

`get_dividend()` / `get_split()` 改为直接 `==` 比较 (不再调 `.map()`). 修复后单次调用 ~0.02ms, 总耗时从 322 分钟降到 ~3 分钟.

## 适用范围

- **所有启用 DividendConfig/SplitConfig(mode="matrix") 的策略**: 事件流越大 (分红 50498 / 送转 10538 条), 影响越大
- **高持仓数策略**: 50 只 × 13 年 = 灾难级; 10 只 × 3 年 = 可忍受
- 修复位置: `quant_core/data/rqalpha_bridge/data_source.py` `_load_dividend_events()` / `_load_split_events()`
