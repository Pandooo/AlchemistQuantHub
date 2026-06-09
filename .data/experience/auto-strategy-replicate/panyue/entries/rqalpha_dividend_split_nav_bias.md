---
tags: [failure, exec_constraint, rqalpha, framework]
phase: align
severity: high
strategy: garp_low_vol_dividend_growth
source: align_r6
date: 2026-05-22
---

# rqalpha DividendConfig/SplitConfig=off 导致高分红组合 NAV 系统性偏低

> 导航: [[../SUMMARY|← 经验摘要]] · [[rqalpha_dividend_event_performance|事件流性能]] · [[rqalpha_commission_multiplier_calc|佣金乘数]]

## 现象

GARP 低波红利成长组合 r6 年化 8.30%, 与原文 18.14% 差距 ~10pp. 关闭全部执行约束 (涨跌停/停牌/体量限制) 后年化无变化, 排除执行约束影响.

## 根因

rqalpha 的 NAV 计算基于未复权收盘价 (close) × 持仓股数:
- **分红** (DividendConfig=off): 除权日 close 下跌 (价格扣除分红), 但分红现金不入账到 portfolio.cash → NAV 永久损失
- **送转** (SplitConfig=off): 除权日 close 下跌 (e.g. 10送10 价格减半), 但持仓股数不调整 → NAV 永久损失

对比 DataFrame 风格 (如 AAQ UnifiedBacktestEngine): 使用 adj_close = close × adj_factor, 天然包含分红+送转的总回报, 无需单独处理事件流.

## 量化

对 GARP 低波红利成长组合 (2010-2022, 50只等权月调):
- 分红影响: 年化 +2.24pp (高分红组合, 平均股息率 ~2-3%)
- 送转影响: 年化 +2.33pp (64次送转事件, 每次50%+的价格调整)
- 合计: 年化 +4.57pp, 修正后 12.87% (vs 原始 8.30%)

## 修复

开启 rqalpha 分红/送转事件入账, 需两步:
1. 构建事件流 matrix: `ricequant_cn_eq_stock_dividend_event` (OTIV: ex_dividend_date / payable_date / dividend_cash_before_tax / round_lot) + `ricequant_cn_eq_stock_split_event` (ex_date / split_factor)
2. 回测时配置: `BacktestConstraints(dividend=DividendConfig(mode="matrix", matrix_name=...), split=SplitConfig(mode="matrix", matrix_name=...))`

## 适用范围

- **高影响**: 低波/红利/价值类策略 (高分红股票池, 年均 2-5pp 差异)
- **中影响**: 成长/景气策略 (送转事件较多, 年均 1-3pp)
- **低影响**: 短周期/高换手策略 (持仓期短, 遇到除权除息概率低)
- **零影响**: 期货策略 (无分红送转)

凡对比 adj_close 风格回测与 rqalpha 未复权 close 回测, 必须首先排除此框架差异.
